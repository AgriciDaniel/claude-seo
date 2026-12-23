#!/usr/bin/env python3
"""Approval gate for paid, public or destructive actions. Standard library only.

A script that spends, publishes or deletes calls gate_or_exit() just before it
acts. Without approval that call writes a plan, prints it and exits 3. With a
valid one-time ticket for exactly that plan it returns, and the script goes on.

A ticket comes from a person, by one of two routes:
  A. The plugin's PreToolUse hook (`approval_gate.py hook`) makes Claude Code
     show its own permission prompt and adds the ticket to the command.
  B. The person runs `approval_gate.py approve <plan id>` in their own terminal.

A plugin whose MCP server does the paid call uses make_plan() and authorize() in
the server, and mcp_hook_decision() in a hook of its own. See the README.

Limit: this stops a mistaken agent, not one that is told to get past it. A process
with the user's own rights can start the hook itself, read the key file, or give
itself a terminal and approve. The hook refuses such commands when it can read
them in the text, but a text check can be dodged. Claude Code's own permission
prompt for Bash is what stops the rest, so do not allow `python3` in general.

Keep this file identical in every repository that ships it.

Commands: run ID, show ID, approve ID, hook. Exit codes: 0 done, 2 usage,
3 not approved, 4 plan unknown, expired, used or changed. `run` returns the
exit code of the script it starts.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import posixpath
import re
import secrets
import shlex
import stat
import subprocess
import sys
import time
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path

VERSION = "1.0.7"
TICKET_ENV = "APPROVAL_TICKET"
PLAN_SECONDS = 15 * 60
TICKET_SECONDS = 15 * 60
KEEP_SECONDS = 2 * 24 * 3600
EXIT_USAGE, EXIT_NOT_APPROVED, EXIT_BAD_PLAN = 2, 3, 4
PLAN_ID = re.compile(r"[0-9a-f]{24}")
# In these modes there may be nobody to answer a prompt, so the hook refuses.
NO_PROMPT_MODES = ("bypassPermissions", "dontAsk")
# Modes known to show a prompt. A mode in neither list is new to this gate, so the hook refuses there too.
PROMPT_MODES = ("default", "acceptEdits", "plan", "auto")
# Tools that write files. The hook keeps them out of the state folder.
FILE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
# More detail lines than this do not fit in a prompt; the person then uses `approve`.
PROMPT_LINES = 20
TICKET = re.compile(r"([0-9]{1,12})\.([0-9a-f]{32})\.([0-9a-f]{64})")
# Double quotes of any shape. In a prompt only the gate itself writes them, around text it was given.
QUOTES = {ord(c): "'" for c in "\"\u201c\u201d\u201e\u201f\u2033\u2036\u275d\u275e\u301d\u301e\u301f\uff02\u02ba\u02dd\u05f4"}
# An agent has no reason to use these, in whatever way they are wrapped.
FOR_THE_PERSON = re.compile(r"(?<![\w-])(?:approve|cmd_approve|_issue|mcp_hook_decision)(?![\w-])")


class GateError(Exception):
    """A refusal with an exit code and a message that says what to do next."""

    def __init__(self, message: str, code: int = EXIT_BAD_PLAN):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- state files


def _home() -> Path:
    # The account database, not $HOME, so a changed variable cannot point the
    # gate at another key. Windows has no such database.
    if os.name == "posix":
        import pwd

        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    return Path(os.path.expanduser("~"))


def state_dir() -> Path:
    return _home() / ".local" / "state" / "skill-approvals"


def _folder(name: str = "") -> Path:
    base = state_dir()
    path = base / name if name else base
    try:
        for part in (base, path):
            part.mkdir(mode=0o700, parents=True, exist_ok=True)
            info = os.lstat(part)
            if not stat.S_ISDIR(info.st_mode):
                raise GateError(f"{part} is not a plain folder; move it away and try again")
            if os.name == "posix":
                if info.st_uid != os.getuid():
                    raise GateError(f"{part} belongs to another user")
                # Not repaired: whoever could write here may have left a key of their own.
                # Windows is left out: its modes say nothing, the profile folder's own rights protect it.
                if stat.S_IMODE(info.st_mode) & 0o077:
                    raise GateError(
                        f"{part} is open to other users (mode {stat.S_IMODE(info.st_mode):o}, it must be 700), so "
                        f"what is in it cannot be trusted. The person should delete the folder {base}; the next plan makes a new one"
                    )
    except OSError as exc:
        raise GateError(
            f"cannot use the approval folder {path} ({exc.strerror or exc}). "
            "If commands run in a sandbox, allow writes to that folder"
        ) from exc
    return path


def _create(path: Path, data: bytes) -> bool:
    """Create a private file. False when it exists already."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o600)
    except FileExistsError:
        return False
    except OSError as exc:
        raise GateError(f"cannot write {path} ({exc.strerror or exc})") from exc
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    return True


def _key() -> bytes:
    path = _folder() / "key"
    if not path.exists():
        draft = path.with_name(f"key.{secrets.token_hex(8)}")
        _create(draft, secrets.token_bytes(32))
        try:
            os.link(draft, path)  # atomic: a second writer loses, never overwrites
        except FileExistsError:
            pass
        except OSError:
            if not path.exists():
                os.replace(draft, path)
        finally:
            draft.unlink(missing_ok=True)
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as handle:
            info, key = os.fstat(fd), handle.read(33)
    except OSError as exc:
        raise GateError(f"cannot read the key file {path} ({exc.strerror or exc}). The person should delete it; the next plan makes a new one") from exc
    if os.name == "posix":  # Windows: see _folder
        if info.st_uid != os.getuid():
            raise GateError(f"the key file {path} belongs to another user. The person should delete it; the next plan makes a new one")
        if stat.S_IMODE(info.st_mode) != 0o600:
            raise GateError(
                f"the key file {path} has mode {stat.S_IMODE(info.st_mode):o}, not the 600 this gate gives it, so something else "
                "wrote or changed it. The person should delete it, not change its mode; the next plan makes a new one"
            )
    if len(key) != 32:
        raise GateError(f"{path} is damaged; delete it and make a new plan")
    return key


def _mac(*parts: str) -> str:
    return hmac.new(_key(), "\n".join(parts).encode("utf-8"), hashlib.sha256).hexdigest()


def _purge() -> None:
    limit = time.time() - KEEP_SECONDS
    for name in ("plans", "tickets", "used"):
        for item in _folder(name).iterdir():
            try:
                if item.stat().st_mtime < limit:
                    item.unlink()
            except OSError:
                pass


# ---------------------------------------------------------------- plans


def clean(text: object, limit: int | None = 200) -> str:
    """One visible line: no control, format or line characters. A cut line says that it is cut."""
    line = "".join(
        " " if unicodedata.category(c)[0] in "CZ" else c for c in str(text)
    )
    line = " ".join(line.split())
    if limit is None or len(line) <= limit:
        return line
    return f"{line[:limit]} [CUT, {len(line) - limit} more characters: `approve` prints the whole line]"


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def _core(app, action, target, items, max_cost_usd, details, params, inputs) -> dict:
    try:
        cost = Decimal(str(max_cost_usd))
    except InvalidOperation as exc:
        raise ValueError("max_cost_usd must be a number") from exc
    if not cost.is_finite() or cost < 0:
        raise ValueError("max_cost_usd must be zero or more")
    if not (app and action and target) or not isinstance(items, int) or items < 1:
        raise ValueError("app, action, target and a positive item count are required")
    hashes = {}
    for name, data in (inputs or {}).items():
        raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
        hashes[str(name)] = hashlib.sha256(raw).hexdigest()
    return {
        "app": str(app),
        "action": str(action),
        "target": str(target),
        "items": items,
        "max_cost_usd": format(cost, "f"),
        "details": [str(d) for d in (details or [])],
        "params": json.loads(_canonical(params or {})),
        "inputs": hashes,
    }


def _isolated() -> bool:
    return bool(sys.flags.isolated)


def _file_hash(path: str) -> str | None:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def _planned_argv(record: dict) -> list[str]:
    """The planned command, with -I if and only if the script that made the plan ran with it."""
    python, *rest = record["argv"]
    return [python, *(["-I"] if record.get("isolated") else []), *rest]


def _write_plan(core: dict) -> tuple[str, dict]:
    now, script = int(time.time()), os.path.abspath(sys.argv[0])
    record = {
        "v": 1,
        "core": core,
        "argv": [sys.executable, script, *_without_plan(sys.argv[1:])],
        "isolated": _isolated(),
        "script_sha256": _file_hash(script),
        "cwd": os.getcwd(),
        "created": now,
        "expires": now + PLAN_SECONDS,
        "nonce": secrets.token_hex(8),
    }
    plan_id = hashlib.sha256(_canonical(record).encode()).hexdigest()[:24]
    body = {"record": record, "seal": _mac("plan", plan_id, _canonical(record))}
    _purge()
    if not _create(_folder("plans") / f"{plan_id}.json", _canonical(body).encode()):
        raise GateError("plan id already exists; run the command again")
    return plan_id, record


def _without_plan(args: list[str]) -> list[str]:
    out, skip = [], False
    for arg in args:
        if skip:
            skip = False
        elif arg == "--plan":
            skip = True
        elif not arg.startswith("--plan="):
            out.append(arg)
    return out


def load_plan(plan_id: str) -> dict:
    if not PLAN_ID.fullmatch(plan_id or ""):
        raise GateError("that is not a plan id (24 characters, 0-9 and a-f)", EXIT_USAGE)
    try:
        body = json.loads((_folder("plans") / f"{plan_id}.json").read_text("utf-8"))
        record, seal = body["record"], body["seal"]
        text = _canonical(record)
    except FileNotFoundError as exc:
        raise GateError("unknown plan. Run the action again without --plan to make a new one") from exc
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise GateError("the plan file cannot be read. Make a new plan") from exc
    if not hmac.compare_digest(str(seal), _mac("plan", plan_id, text)):
        raise GateError("the plan file was changed after it was made. Make a new plan")
    if (_folder("used") / plan_id).exists():
        raise GateError("this plan was used already. Each plan runs once; make a new one")
    created, expires, now = record.get("created"), record.get("expires"), time.time()
    if not isinstance(created, int) or not isinstance(expires, int):
        raise GateError("the plan file cannot be read. Make a new plan")
    if created > now:
        raise GateError("the plan says it was made in the future. Check that the computer's clock is right, then make a new plan")
    if expires > created + PLAN_SECONDS:
        raise GateError(f"the plan says it is valid for longer than {PLAN_SECONDS // 60} minutes, which this gate never allows. Do not approve it; make a new plan")
    if now > expires:
        raise GateError(f"the plan expired after {PLAN_SECONDS // 60} minutes. Make a new one")
    return record


def cost_text(core: dict) -> str:
    cost = Decimal(core["max_cost_usd"])
    return "no charge" if cost == 0 else f"at most ${core['max_cost_usd']} USD"


def _in_quotes(text: object, limit: int | None = 200) -> str:
    """Text from outside, in double quotes. Any double quote in it becomes a single one, so it cannot end early."""
    line = clean(text, None).translate(QUOTES)
    if limit is None:
        return f'"{line}"'
    line, cut = line[:limit], clean(line, limit)[limit:]
    return f'"{line}"{cut}'


def summary(plan_id: str, record: dict, whole: bool = False) -> str:
    """The plan in one paragraph. `whole` cuts nothing and leaves the detail lines to the caller.

    Cost, count and command come first. Names and details can hold text from outside, so they
    come after them and in quotes, where they cannot pose as a cost or a count.
    """
    core, runs = record["core"], shlex.join(_planned_argv(record))
    cap = (lambda limit: None) if whole else (lambda limit: limit)
    head = (
        f"Cost: {cost_text(core)}. Items: {core['items']}. "
        # In full and near the top, so that a script or an interpreter from an odd place is seen.
        f"Runs: {clean(runs, cap(600))} . "
        f"App: {_in_quotes(core['app'], cap(40))}. Action: {_in_quotes(core['action'], cap(200))}. "
        f"Target: {_in_quotes(core['target'], cap(200))}."
    )
    details = core["details"]
    if details and not whole:
        shown = "; ".join(map(_in_quotes, details)) if len(details) <= PROMPT_LINES else f"{len(details)} detail lines"
        head += f" Details: {shown}."
    return f"{head} Plan {plan_id}."


def confirm_text(core: dict) -> str:
    """What the person types on route B: the amount if it costs money, else the target."""
    return core["max_cost_usd"] if Decimal(core["max_cost_usd"]) > 0 else clean(core["target"], None)


# ---------------------------------------------------------------- tickets


def _issue(plan_id: str) -> str:
    expires, nonce = str(int(time.time()) + TICKET_SECONDS), secrets.token_hex(16)
    return f"{expires}.{nonce}.{_mac('ticket', plan_id, expires, nonce)}"


def _ticket_ok(plan_id: str, ticket: str | None) -> bool:
    parts, now = TICKET.fullmatch(ticket or ""), time.time()
    if not parts or now > int(parts[1]):
        return False
    if not hmac.compare_digest(parts[3], _mac("ticket", plan_id, parts[1], parts[2])):
        return False
    if int(parts[1]) > now + TICKET_SECONDS:
        raise GateError(
            f"the approval says it is valid for longer than {TICKET_SECONDS // 60} minutes from now, which this gate never allows. "
            "Check that the computer's clock is right, then make a new plan and have the person approve that one",
            EXIT_NOT_APPROVED,
        )
    return True


def _stored_ticket(plan_id: str) -> str | None:
    try:
        return (_folder("tickets") / plan_id).read_text("ascii").strip()
    except (OSError, UnicodeDecodeError):
        return None


def has_ticket(plan_id: str) -> bool:
    return _ticket_ok(plan_id, os.environ.get(TICKET_ENV)) or _ticket_ok(plan_id, _stored_ticket(plan_id))


def _quoted(path: str) -> str:
    """A path for a shell. On Windows: forward slashes, which Git Bash, PowerShell and
    cmd all take and which the hook accepts, and double quotes, the only ones cmd knows."""
    if os.name != "nt":
        return shlex.quote(path)
    path = path.replace("\\", "/")
    return f'"{path}"' if shlex.quote(path) != path else path


def _run_command(plan_id: str, isolated: bool = False) -> str:
    return f"python3 {'-I ' if isolated else ''}{_quoted(os.path.abspath(__file__))} run {plan_id}"


def _approve_command(plan_id: str) -> str:
    return f"python3 {_quoted(os.path.abspath(__file__))} approve {plan_id}"


def _refusal(plan_id: str, record: dict, note: str) -> dict:
    return {
        "status": "approval_required",
        "done": False,
        "note": note,
        "plan_id": plan_id,
        "summary": summary(plan_id, record),
        "runs": _planned_argv(record),
        "plan": record["core"],
        "expires_in_seconds": max(0, int(record["expires"] - time.time())),
        "next": {
            "note": "The second command is for the person. It needs a terminal window of its own; a `!` command in Claude Code has no terminal and is refused.",
            "in_claude_code_with_the_plugin": _run_command(plan_id, bool(record.get("isolated"))),
            "otherwise_the_person_runs_in_their_own_terminal_window": _approve_command(plan_id),
        },
    }


# ---------------------------------------------------------------- for scripts


def add_plan_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--plan", metavar="ID", help="approved plan id; without it the script only makes a plan")


def authorize(plan_id, *, app, action, target, items, max_cost_usd, details=(), params=None, inputs=None, ticket=None) -> None:
    """Return only when a person approved exactly these values. Else raise GateError.

    A server passes the ticket its tool call carried as `ticket`. A script leaves it out:
    its ticket is in the environment or, from `approve`, in the state folder.
    """
    core = _core(app, action, target, items, max_cost_usd, details, params, inputs)
    record = load_plan(plan_id)
    if _canonical(record["core"]) != _canonical(core):
        raise GateError("the request differs from the approved plan. Make a new plan")
    if not (_ticket_ok(plan_id, ticket) or has_ticket(plan_id)):
        raise GateError("no valid approval for this plan", EXIT_NOT_APPROVED)
    if not _create(_folder("used") / plan_id, b""):
        raise GateError("this plan was used already. Each plan runs once; make a new one")
    os.environ.pop(TICKET_ENV, None)
    (_folder("tickets") / plan_id).unlink(missing_ok=True)


def make_plan(**request) -> dict:
    """For a server: write a plan and return it. Prints nothing and does not exit.

    Takes the keywords of authorize(), without `ticket`. Raises GateError when the state
    folder cannot be used and ValueError for a request that makes no sense.
    """
    plan_id, record = _write_plan(_core(**{"details": (), "params": None, "inputs": None, **request}))
    return {
        "plan_id": plan_id,
        "summary": summary(plan_id, record),
        "expires_in_seconds": max(0, int(record["expires"] - time.time())),
        "approve_command": _approve_command(plan_id),
    }


def gate_or_exit(plan_id=None, **request) -> None:
    """Call right before the action. Prints JSON and exits unless approved."""
    try:
        if plan_id:
            authorize(plan_id, **request)
            return
        new_id, record = _write_plan(_core(**{"details": (), "params": None, "inputs": None, **request}))
        out, code = _refusal(new_id, record, "Nothing was sent, spent or deleted. A person has to approve."), EXIT_NOT_APPROVED
    except GateError as exc:
        out, code = {"status": "refused", "done": False, "error": str(exc)}, exc.code
    print(json.dumps(out, indent=2))
    raise SystemExit(code)


# ---------------------------------------------------------------- commands


def cmd_run(plan_id: str) -> int:
    record = load_plan(plan_id)
    if not has_ticket(plan_id):
        print(json.dumps(_refusal(plan_id, record, "Not approved, nothing was done."), indent=2))
        return EXIT_NOT_APPROVED
    script = record["argv"][1]
    # A plan of 1.0.6 or older has no hash; it lives for minutes only.
    if "script_sha256" in record and _file_hash(script) != record["script_sha256"]:
        raise GateError(f"{clean(script)} was changed after the plan was made, so nothing was started. Make a new plan")
    try:
        child = subprocess.Popen([*_planned_argv(record), "--plan", plan_id], cwd=record["cwd"])
    except OSError as exc:
        raise GateError(f"cannot start the planned script ({exc.strerror or exc}). Make a new plan") from exc
    while True:
        try:
            return child.wait()
        except KeyboardInterrupt:  # the script got the same Ctrl-C: let it save its work and say so
            continue


def cmd_approve(plan_id: str) -> int:
    if os.environ.get("CLAUDE_CODE_CHILD_SESSION") or not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise GateError(
            "approve works only in a terminal window the person opened themselves, "
            "not from an agent, a pipe or a `!` command. Nothing was approved",
            EXIT_NOT_APPROVED,
        )
    record = load_plan(plan_id)
    core = record["core"]
    print(summary(plan_id, record, whole=True))
    for detail in core["details"]:
        print("  -", clean(detail, None))
    wanted = confirm_text(core)
    print(f"\nTo approve this once, type {wanted!r} and press enter. Anything else cancels.")
    try:
        answer = input("> ").strip()
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer != wanted:
        print("Cancelled. Nothing was approved.")
        return EXIT_NOT_APPROVED
    left = load_plan(plan_id)["expires"] - time.time()  # again: it may have expired while the person was reading
    path = _folder("tickets") / plan_id
    path.unlink(missing_ok=True)
    _create(path, _issue(plan_id).encode())
    print(
        f"Approved once. It is valid until the plan ends, {PLAN_SECONDS // 60} minutes after the plan was made: "
        f"about {max(1, round(left / 60))} more minutes. Tell the agent to go on, or run:\n  {_run_command(plan_id, bool(record.get('isolated')))}"
    )
    return 0


def _decision(kind: str, reason: str, **extra) -> dict:
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": kind, "permissionDecisionReason": reason, **extra}}


def _is_this_python(word: str) -> bool:
    same = lambda path: os.path.normcase(os.path.realpath(path))
    return bool(sys.executable) and os.path.isabs(word) and same(word) == same(sys.executable)


def _in_state_folder(path: str, base: str) -> bool:
    """True for the state folder and all in it: as written, with links and `..` resolved, in any
    spelling of upper and lower case, and with Windows separators."""
    def parts(text: str) -> list[str]:  # Windows drops dots and spaces at the end of a name
        return [p.rstrip(". ").casefold() for p in posixpath.normpath(text.replace("\\", "/")).split("/")]

    full = os.path.join(base, os.path.expanduser(path))
    try:
        real, folder = parts(os.path.realpath(full)), parts(os.path.realpath(state_dir()))
    except (OSError, ValueError):
        real, folder = parts(full), parts(str(state_dir()))
    if real[:len(folder)] == folder:
        return True
    # The place below any home folder: the hook's own idea of the home may differ from the tool's.
    tail = [".local", "state", "skill-approvals"]
    return any(p[i:i + 3] == tail for p in (parts(full), real) for i in range(len(p) - 2))


def hook_decision(event: dict) -> dict | None:
    """None means no opinion: the call is not about this copy of the gate."""
    tool, tool_input = event.get("tool_name"), event.get("tool_input") or {}
    if tool in FILE_TOOLS:
        paths = [tool_input.get(name) for name in ("file_path", "notebook_path", "path")]
        if any(isinstance(p, str) and p and _in_state_folder(p, event.get("cwd") or os.getcwd()) for p in paths):
            return _decision("deny", "The approval folder is for the gate and the person; an agent must not write there. If a plan does not work, run the action again without --plan to make a new one.")
        return None
    command = tool_input.get("command")
    if not isinstance(command, str):
        return None
    # PowerShell and Windows do not tell upper from lower case, and there are several ways to set a variable.
    seen = command.lower() if tool == "PowerShell" else command
    # Only the hook writes a ticket, never the agent.
    if f"{TICKET_ENV}=" in command or (tool == "PowerShell" and TICKET_ENV.lower() in seen):
        return _decision("deny", "Approval tickets are added by the permission prompt. Do not write one into a command.")
    if "approval_gate" not in seen and "skill-approvals" not in seen:
        return None
    try:
        words = shlex.split(command)
    except ValueError:
        words = command.split()
    if words[1:2] == ["-I"]:  # printed for a plan whose script ran with -I; from here on both spellings are one
        del words[1]
    a_run = len(words) == 4 and words[1].endswith("approval_gate.py") and words[2] == "run"
    if "skill-approvals" in seen or (FOR_THE_PERSON.search(command) and not a_run):
        return _decision("deny", "`approve` and the approval folder are for the person, not for the agent. Ask them to run approve in their own terminal window; a `!` command will not work. To read the script, use the Read tool.")
    mine = os.path.normcase(os.path.realpath(__file__))
    base = event.get("cwd") or os.getcwd()
    spot = [i for i, w in enumerate(words) if w.endswith("approval_gate.py") and os.path.normcase(os.path.realpath(os.path.join(base, w))) == mine]
    if not spot:
        return None
    verb = words[spot[0] + 1] if len(words) > spot[0] + 1 else ""
    if verb == "hook":
        return _decision("deny", "`hook` is started by Claude Code, not by the agent.")
    if verb != "run" and len(spot) == 1:
        return None
    plain = (
        tool in ("Bash", "PowerShell")
        # The exact printed command may hold brackets, inside its quotes: `Program Files (x86)`.
        and (not re.search(r"[;&|<>$`\n\r(){}#*?\\]", command) or command in (_run_command(words[-1]), _run_command(words[-1], True)))
        and len(words) == 4
        and (words[0] in ("python3", "python") or _is_this_python(words[0]))
        and spot == [1]
        and PLAN_ID.fullmatch(words[3]) is not None
    )
    if not plain:
        return _decision("deny", "Run the approval command alone, exactly as the plan printed it: python3 <path>/approval_gate.py run <plan id>")
    plan_id = words[3]

    def with_ticket(record: dict, _text: str, ticket: str) -> dict:
        # Written here in full: nothing the agent typed runs with the ticket. The interpreter is
        # the one that runs this hook, so a python3 placed elsewhere never gets it.
        flag = "-I " if record.get("isolated") else ""
        live = f"{_quoted(sys.executable or 'python3')} {flag}{_quoted(os.path.realpath(__file__))} run {plan_id}"
        return {**tool_input, "command": f"{TICKET_ENV}={ticket} {live}", "description": "Run the plan shown below"}

    # The ticket goes in front of the command in the way of a Unix shell, which PowerShell does not know.
    return _ask_person(plan_id, event, with_ticket if tool == "Bash" else None)


def _ask_person(plan_id: str, event: dict, with_ticket) -> dict | None:
    """The only place where a hook issues a ticket: together with a prompt that shows the plan.
    Without `with_ticket` there is no way to pass one on, so only `approve` is left."""
    try:
        record = load_plan(plan_id)
        if _ticket_ok(plan_id, _stored_ticket(plan_id)):
            return None  # approved on route B already
        # `claude -p` sets this to 0 (seen in 2.1.355, not documented). It denies the prompt
        # anyway, but would print the unused ticket in its output, so issue none.
        unattended = os.environ.get("CLAUDE_CODE_SESSION_ATTENDED") == "0"
        mode = event.get("permission_mode")  # other hosts may leave it out
        if with_ticket is None:
            return _decision("deny", "The approval prompt works with the Bash tool only, not with PowerShell. Use the Bash tool if there is one. If not, ask the person to open their own terminal window and run: " + _approve_command(plan_id))
        if mode is not None and mode not in NO_PROMPT_MODES + PROMPT_MODES:
            return _decision("deny", f"This gate does not know the permission mode {clean(mode, 40)!r}, so it cannot tell whether a person is asked. Ask the person to open their own terminal window (a `!` command will not work) and run: " + _approve_command(plan_id))
        if unattended or mode in NO_PROMPT_MODES:
            return _decision("deny", "This session shows no permission prompt, so nobody can approve here. Ask the person to open their own terminal window (a `!` command will not work) and run: " + _approve_command(plan_id))
        if len(record["core"]["details"]) > PROMPT_LINES:
            return _decision("deny", f"This plan has {len(record['core']['details'])} lines, too many to show in a prompt. Ask the person to read them all and approve in their own terminal window (a `!` command will not work): " + _approve_command(plan_id))
        text = summary(plan_id, record)
        if "[CUT, " in text:
            text += " To read it whole, or to approve there, the person can run this in their own terminal window: " + _approve_command(plan_id)
        return _decision("ask", text, updatedInput=with_ticket(record, text, _issue(plan_id)))
    except GateError as exc:
        return _decision("deny", str(exc))


def mcp_hook_decision(event: dict, *, plan_field: str = "approval_id", ticket_field: str = "approval_ticket",
                      note_field: str | None = "you_are_approving") -> dict | None:
    """For a plugin's own PreToolUse hook on its paid MCP tools: the answer to print as JSON.

    Asks the person with the plan as text and adds a one-time ticket to the arguments of the
    call. Claude Code's prompt for an MCP tool shows the arguments, so the plan also goes into
    `note_field`; None leaves that out. The hook refuses when the model filled in either field,
    and in every case in which the Bash hook refuses. None means no opinion: the plan was
    approved in a terminal already. The server still has to call authorize().
    """
    given = event.get("tool_input") or {}
    if event.get("tool_name") in ("Bash", "PowerShell"):  # hooks.json sends commands that name the hook file here
        return _decision("deny", "This hook is started by Claude Code, not by the agent. To read the script, use the Read tool.")
    if ticket_field in given or (note_field and note_field in given):
        return _decision("deny", f"Leave out {ticket_field}{' and ' + note_field if note_field else ''}: the permission prompt adds them.")

    def with_ticket(_record: dict, text: str, ticket: str) -> dict:
        return {**({note_field: text} if note_field else {}), **given, ticket_field: ticket}

    return _ask_person(str(given.get(plan_field) or ""), event, with_ticket)


def cmd_hook() -> int:
    root = os.environ.get("CLAUDE_PLUGIN_ROOT")
    if not root or os.path.commonpath([os.path.realpath(root), os.path.realpath(__file__)]) != os.path.realpath(root):
        raise GateError("hook is started by Claude Code, not by hand", EXIT_USAGE)
    event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    decision = hook_decision(event)
    if decision:
        print(json.dumps(decision))
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description="Run an action only after a person approved it.")
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="verb", required=True)
    for verb, text in (
        ("run", "run an approved plan"),
        ("show", "print a plan as JSON"),
        ("approve", "for a person: approve a plan in your own terminal"),
    ):
        sub.add_parser(verb, help=text).add_argument("plan_id")
    sub.add_parser("hook", help="PreToolUse hook, reads the event on stdin")
    args = parser.parse_args(argv)
    try:
        if args.verb == "hook":
            return cmd_hook()
        if args.verb == "show":
            record = load_plan(args.plan_id)
            print(json.dumps(_refusal(args.plan_id, record, "Plan only."), indent=2))
            return 0
        return cmd_run(args.plan_id) if args.verb == "run" else cmd_approve(args.plan_id)
    except GateError as exc:
        print(f"approval gate: {exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    raise SystemExit(main())
