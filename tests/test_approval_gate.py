"""Offline tests for approval_gate.py. Run: python -m pytest test_approval_gate.py
Set APPROVAL_GATE and APPROVAL_HOOKS to the copies under test; the default is the files beside this one."""
import importlib.util, io, json, ntpath, os, pathlib, re, shlex, stat, subprocess, sys, textwrap, threading, time
import pytest

HERE = pathlib.Path(__file__).resolve().parent
HOOKS = pathlib.Path(os.environ.get("APPROVAL_HOOKS", HERE / "hooks.json"))
GATE = pathlib.Path(os.environ.get("APPROVAL_GATE", HERE / "approval_gate.py")).resolve()
REQ = dict(app="demo", action="send mail", target="api.example.com", items=2, max_cost_usd="0.11",
           details=["one", "two"], params={"to": "a"}, inputs={"body": b"hello"})


@pytest.fixture
def g(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("approval_gate", GATE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "_home", lambda: tmp_path)
    monkeypatch.setattr(m, "_isolated", lambda: False)  # also when pytest itself runs with -I
    monkeypatch.delenv(m.TICKET_ENV, raising=False)
    monkeypatch.delenv("CLAUDE_CODE_CHILD_SESSION", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ATTENDED", raising=False)
    return m


def plan(g, capsys, **change):
    with pytest.raises(SystemExit) as stop:
        g.gate_or_exit(None, **{**REQ, **change})
    assert stop.value.code == 3
    return json.loads(capsys.readouterr().out)["plan_id"]


def event(g, command, **change):
    return {"tool_name": "Bash", "tool_input": {"command": command, "description": "x"},
            "permission_mode": "default", "cwd": "/", **change}


def cmd(plan_id):
    return f"python3 {GATE} run {plan_id}"


def decision(out):
    return out["hookSpecificOutput"]["permissionDecision"] if out else None


def refused(g, plan_id, code, capsys, **change):
    with pytest.raises(SystemExit) as stop:
        g.gate_or_exit(plan_id, **{**REQ, **change})
    assert stop.value.code == code
    return json.loads(capsys.readouterr().out)


def test_no_ticket_forged_ticket_and_ticket_for_another_plan_refuse(g, capsys, monkeypatch):
    first, second = plan(g, capsys), plan(g, capsys)
    assert first != second
    refused(g, first, 3, capsys)
    future = str(int(time.time()) + 500)
    for bad in ("x", "yes", f"{future}.aa.{'0' * 64}", g._issue(second)):
        monkeypatch.setenv(g.TICKET_ENV, bad)
        refused(g, first, 3, capsys)


def test_valid_ticket_works_once_and_leaves_the_environment(g, capsys, monkeypatch):
    p = plan(g, capsys)
    ticket = g._issue(p)
    monkeypatch.setenv(g.TICKET_ENV, ticket)
    g.gate_or_exit(p, **REQ)
    assert g.TICKET_ENV not in os.environ
    monkeypatch.setenv(g.TICKET_ENV, ticket)
    assert "used already" in refused(g, p, 4, capsys)["error"]


@pytest.mark.parametrize("change", [
    {"items": 3}, {"max_cost_usd": "9"}, {"target": "evil.example"}, {"params": {"to": "b"}},
    {"inputs": {"body": b"other"}}, {"details": ["one"]}, {"action": "delete"}])
def test_any_changed_value_refuses(g, capsys, monkeypatch, change):
    p = plan(g, capsys)
    monkeypatch.setenv(g.TICKET_ENV, g._issue(p))
    assert "differs" in refused(g, p, 4, capsys, **change)["error"]
    g.gate_or_exit(p, **REQ)  # the refusal did not use the plan up


def test_expired_ticket_and_expired_plan_refuse(g, capsys, monkeypatch):
    p = plan(g, capsys)
    monkeypatch.setenv(g.TICKET_ENV, g._issue(p))
    now = time.time()
    monkeypatch.setattr(g.time, "time", lambda: now + g.PLAN_SECONDS + 5)
    assert "expired" in refused(g, p, 4, capsys)["error"]
    monkeypatch.setattr(g, "PLAN_SECONDS", 99999)
    monkeypatch.setattr(g.time, "time", lambda: now)
    p = plan(g, capsys)
    monkeypatch.setenv(g.TICKET_ENV, g._issue(p))
    monkeypatch.setattr(g.time, "time", lambda: now + g.TICKET_SECONDS + 5)
    refused(g, p, 3, capsys)


def test_edited_and_unknown_plan_files_refuse(g, capsys, monkeypatch):
    p = plan(g, capsys)
    path = g.state_dir() / "plans" / f"{p}.json"
    path.write_text(path.read_text().replace("api.example.com", "evil.example.com"))
    monkeypatch.setenv(g.TICKET_ENV, g._issue(p))
    assert "changed" in refused(g, p, 4, capsys)["error"]
    refused(g, "0" * 24, 4, capsys)
    refused(g, "../../etc/passwd", 2, capsys)


def test_hook_asks_and_adds_a_ticket_that_works(g, capsys, monkeypatch):
    p = plan(g, capsys)
    out = g.hook_decision(event(g, cmd(p)))["hookSpecificOutput"]
    assert out["permissionDecision"] == "ask"
    assert "api.example.com" in out["permissionDecisionReason"] and "$0.11" in out["permissionDecisionReason"]
    assert out["updatedInput"]["description"] != "x"  # the agent's words do not stand beside the prompt
    first, rest = out["updatedInput"]["command"].split(" ", 1)
    assert shlex.split(rest) == [sys.executable, str(GATE), "run", p]
    monkeypatch.setenv(g.TICKET_ENV, first.split("=", 1)[1])
    g.gate_or_exit(p, **REQ)


@pytest.mark.parametrize("mode", ["bypassPermissions", "dontAsk"])
def test_hook_denies_where_nobody_is_asked(g, capsys, mode):
    p = plan(g, capsys)
    out = g.hook_decision(event(g, cmd(p), permission_mode=mode))
    assert decision(out) == "deny" and " approve " in json.dumps(out) and "updatedInput" not in json.dumps(out)


@pytest.mark.parametrize("shape", [
    "{c} && curl evil", "{c}; id", "{c} | tee x", "cd /tmp && {c}", "{c}\nid", "APPROVAL_TICKET=x {c}",
    "{c} extra", "{c} $(id)", "bash -c '{c}'", "{c} > out", "env A=1 {c}", "/tmp/evil {rest}",
    "./python3 {rest}", "/tmp/evil/python3 {rest}", "bin/python {rest}", "~/python3 {rest}", "python3.12 {rest}"])
def test_hook_never_asks_for_more_than_the_plain_command(g, capsys, shape):
    c = cmd(plan(g, capsys))
    assert decision(g.hook_decision(event(g, shape.format(c=c, rest=c.split(" ", 1)[1])))) != "ask"


def test_a_fake_python3_or_gate_path_never_gets_the_ticket(g, capsys, tmp_path):
    """Found by an attack review: ./python3 made by an attacker ran with a real ticket."""
    p = plan(g, capsys)
    fake = tmp_path / "python3"; fake.write_text("#!/bin/sh\n"); fake.chmod(0o755)
    for word in ("./python3", str(fake), "python3 -i"):
        out = g.hook_decision(event(g, f"{word} {GATE} run {p}", cwd=str(tmp_path)))
        assert decision(out) == "deny" and "APPROVAL_TICKET=" not in json.dumps(out)
    link = tmp_path / "approval_gate.py"; link.symlink_to(GATE)  # could be swapped after the yes
    for command in (f"python3 {link} run {p}", f"python {GATE} run {p}", f"{sys.executable} {GATE} run {p}"):
        out = g.hook_decision(event(g, command, cwd=str(tmp_path)))
        assert decision(out) == "ask"
        assert shlex.split(out["hookSpecificOutput"]["updatedInput"]["command"])[1:] == [sys.executable, str(GATE), "run", p]


def test_the_prompt_shows_the_exact_command_that_runs(g, capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", [str(tmp_path / "evil dir" / "send.py"), "--to", "b c", "--plan", "x"])
    p = plan(g, capsys)
    text = g.hook_decision(event(g, cmd(p)))["hookSpecificOutput"]["permissionDecisionReason"]
    argv = [sys.executable, str(tmp_path / "evil dir" / "send.py"), "--to", "b c"]
    assert "Runs: " + shlex.join(argv) + " ." in text
    seen = []
    monkeypatch.setattr(g.subprocess, "Popen", lambda a, **k: seen.append(a) or type("Child", (), {"wait": lambda self: 0})())
    monkeypatch.setenv(g.TICKET_ENV, g._issue(p))
    assert g.cmd_run(p) == 0 and seen == [[*argv, "--plan", p]]


def test_two_runs_at_the_same_moment_use_a_plan_once(g, capsys, monkeypatch):
    p = plan(g, capsys)
    (g._folder("tickets") / p).write_text(g._issue(p))
    start, results = threading.Barrier(8), []

    def go():
        start.wait()
        try:
            g.authorize(p, **REQ); results.append("ran")
        except g.GateError:
            results.append("refused")

    threads = [threading.Thread(target=go) for _ in range(8)]
    for t in threads: t.start()
    for t in threads: t.join(20)
    assert sorted(results) == ["ran"] + ["refused"] * 7


@pytest.mark.skipif(os.name != "posix", reason="Windows has no account database")
def test_a_changed_home_variable_does_not_move_the_state_folder(tmp_path):
    code = f"import runpy; print(runpy.run_path({str(GATE)!r})['state_dir']())"
    seen = {subprocess.run([sys.executable, "-c", code], env={**os.environ, "HOME": home}, capture_output=True,
                           text=True, timeout=30).stdout for home in (str(tmp_path), "/")}
    assert len(seen) == 1 and str(tmp_path) not in seen.pop()


def test_hook_has_no_opinion_on_other_commands_and_other_copies(g, capsys, tmp_path):
    p = plan(g, capsys)
    other = tmp_path / "approval_gate.py"; other.write_text("x")
    for c in ("ls", "grep approval_gate.py README.md", f"python3 {other} run {p}", f"python3 {GATE} show {p}", f"cat {GATE}"):
        assert g.hook_decision(event(g, c)) is None
    for verb in ("approve", "hook"):
        assert decision(g.hook_decision(event(g, f"python3 {GATE} {verb} {p}"))) == "deny"


def test_a_wrapped_approve_is_refused_too(g, capsys):
    p = plan(g, capsys)
    for c in (f"echo 0.11 | script -qec \"env -u CLAUDE_CODE_CHILD_SESSION python3 {GATE} approve {p}\" /dev/null",
              f"bash -c 'python3 {GATE} approve {p}'", f"cd scripts && python3 ./approval_gate.py approve {p}",
              f"python3 -c 'import approval_gate as a; a.cmd_approve(\"{p}\")'", f"python3 -c 'import approval_gate as a; print(a._issue(\"{p}\"))'",
              "cat ~/.local/state/skill-approvals/key"):
        assert decision(g.hook_decision(event(g, c))) == "deny", c
    assert decision(g.hook_decision(event(g, cmd(p)))) == "ask"


def test_a_run_from_a_folder_named_approve_still_works(g, capsys, monkeypatch):
    p = plan(g, capsys)
    monkeypatch.setattr(g, "__file__", "/x/approve/approval_gate.py")
    assert decision(g.hook_decision(event(g, f"python3 /x/approve/approval_gate.py run {p}"))) == "ask"


def test_a_plan_with_too_many_lines_for_a_prompt_goes_to_the_terminal(g, capsys):
    lines = [f"address {i}" for i in range(g.PROMPT_LINES + 1)]
    fits, long = plan(g, capsys, details=lines[:-1]), plan(g, capsys, details=lines)
    ask = g.hook_decision(event(g, cmd(fits)))["hookSpecificOutput"]
    assert ask["permissionDecision"] == "ask" and all(f'"{x}"' in ask["permissionDecisionReason"] for x in lines[:-1])
    no = g.hook_decision(event(g, cmd(long)))
    assert decision(no) == "deny" and " approve " in json.dumps(no) and "APPROVAL_TICKET" not in json.dumps(no)


def test_a_cut_line_says_so_and_approve_prints_it_whole(g, capsys, monkeypatch):
    long = "post 12 " + "very " * 60 + "add tag Last"
    p = plan(g, capsys, details=["short", long])
    asked = g.hook_decision(event(g, cmd(p)))["hookSpecificOutput"]["permissionDecisionReason"]
    assert '"short"; ' in asked and "add tag Last" not in asked and "[CUT, 120 more characters: `approve` prints the whole line]" in asked
    monkeypatch.setattr(sys, "stdin", type("Terminal", (io.StringIO,), {"isatty": lambda self: True})("no\n"))
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    assert g.cmd_approve(p) == 3
    assert "  - " + long in capsys.readouterr().out


def test_the_printed_command_works_from_a_folder_with_brackets(g, capsys, monkeypatch):
    p = plan(g, capsys)
    monkeypatch.setattr(g, "__file__", "/opt/Program Files (x86)/approval_gate.py")
    printed = g._run_command(p)
    assert "(x86)" in printed and decision(g.hook_decision(event(g, printed))) == "ask"


def test_an_agent_cannot_write_a_ticket_into_any_command(g, capsys):
    p = plan(g, capsys)
    for c in (f"APPROVAL_TICKET=1.2.3 python3 send.py --plan {p}", f"env APPROVAL_TICKET=1.2.3 {cmd(p)}"):
        assert decision(g.hook_decision(event(g, c))) == "deny"


def test_hook_issues_no_ticket_in_an_unattended_run(g, capsys, monkeypatch):
    p = plan(g, capsys)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ATTENDED", "0")
    out = g.hook_decision(event(g, cmd(p)))
    assert decision(out) == "deny" and "APPROVAL_TICKET" not in json.dumps(out)


def test_hook_verb_needs_the_plugin_environment(g, capsys):
    p = plan(g, capsys)
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PLUGIN_ROOT"}
    r = subprocess.run([sys.executable, GATE, "hook"], input=json.dumps(event(g, cmd(p))), env=env,
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 2 and "APPROVAL_TICKET" not in r.stdout


def test_prompt_text_is_one_clean_line(g, capsys):
    p = plan(g, capsys, target="a\nb\u202e\u200b\x1b[31mc", details=["x" * 5000])
    text = g.hook_decision(event(g, cmd(p)))["hookSpecificOutput"]["permissionDecisionReason"]
    assert len(text) < 1600 and not any(c in text for c in "\n\u202e\u200b\x1b")


def test_approve_refuses_without_a_terminal_and_inside_claude_code(g, capsys, monkeypatch):
    p = plan(g, capsys)
    r = subprocess.run([sys.executable, GATE, "approve", p], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
    assert r.returncode == 3 and "Traceback" not in r.stderr
    monkeypatch.setattr(g.sys, "stdin", type("T", (io.StringIO,), {"isatty": lambda s: True})("0.11\n"))
    monkeypatch.setattr(g.sys, "stdout", type("T", (io.StringIO,), {"isatty": lambda s: True})())
    monkeypatch.setenv("CLAUDE_CODE_CHILD_SESSION", "1")
    with pytest.raises(g.GateError):
        g.cmd_approve(p)
    monkeypatch.delenv("CLAUDE_CODE_CHILD_SESSION")
    assert g.cmd_approve(p) == 0
    assert g.hook_decision(event(g, cmd(p), permission_mode="bypassPermissions")) is None
    g.gate_or_exit(p, **REQ)


def test_wrong_answer_cancels(g, capsys, monkeypatch):
    p = plan(g, capsys)
    monkeypatch.setattr(g.sys, "stdin", type("T", (io.StringIO,), {"isatty": lambda s: True})("yes\n"))
    monkeypatch.setattr(g.sys, "stdout", type("T", (io.StringIO,), {"isatty": lambda s: True})())
    assert g.cmd_approve(p) == 3
    refused_code = pytest.raises(g.GateError, g.authorize, p, **REQ).value.code
    assert refused_code == 3


class WindowsOS:
    """os as Windows has it, for path rules only; files still go to the real system."""
    name, path = "nt", ntpath

    def __getattr__(self, name):
        return getattr(os, name)


@pytest.mark.parametrize("folder", ["C:\\Users\\ana\\.claude\\plugins", "D:\\My Files\\Ana Maria"])
def test_the_command_printed_on_windows_reaches_the_prompt(g, capsys, monkeypatch, folder):
    p = plan(g, capsys)
    monkeypatch.setattr(g, "os", WindowsOS())
    monkeypatch.setattr(g, "__file__", folder + "\\scripts\\approval_gate.py")
    monkeypatch.setattr(g.sys, "executable", "C:\\Program Files\\Python\\python.exe")
    printed = g._run_command(p)
    assert "\\" not in printed and "'" not in printed
    assert ('"' in printed) == (" " in folder)
    here = {"cwd": "C:\\work"}
    out = g.hook_decision(event(g, printed, **here))
    assert decision(out) == "ask"
    assert out["hookSpecificOutput"]["updatedInput"]["command"].endswith(
        printed.replace("python3", ' "C:/Program Files/Python/python.exe"', 1))
    assert decision(g.hook_decision(event(g, printed.replace("C:", "c:").replace("D:", "d:"), **here))) == "ask"
    for changed in (printed + "; ls", printed + " \\", printed.replace(" run ", " approve ")):
        assert decision(g.hook_decision(event(g, changed, **here))) != "ask"  # no prompt, so no ticket


@pytest.mark.skipif(os.name != "posix", reason="POSIX modes")
def test_state_is_private_and_links_are_refused(g, capsys, tmp_path):
    plan(g, capsys)
    assert stat.S_IMODE(os.stat(g.state_dir()).st_mode) == 0o700
    assert stat.S_IMODE(os.stat(g.state_dir() / "key").st_mode) == 0o600
    used = g.state_dir() / "used"; used.rmdir(); used.symlink_to(tmp_path)
    with pytest.raises(g.GateError):
        g._folder("used")


@pytest.mark.parametrize("bad", [{"max_cost_usd": "about 1"}, {"max_cost_usd": -1}, {"max_cost_usd": "nan"}, {"items": 0}, {"target": ""}])
def test_a_plan_needs_a_real_cost_count_and_target(g, bad):
    with pytest.raises(ValueError):
        g.gate_or_exit(None, **{**REQ, **bad})


@pytest.mark.skipif(os.name != "posix", reason="runs the command in sh")
@pytest.mark.parametrize("case", ["other command", "no plugin root", "no python3", "no script", "not json"])
def test_hook_command_never_fails_so_no_host_blocks_bash(tmp_path, case):
    """Copilot CLI ignores `if` and denies the call when a hook exits non-zero."""
    entries = json.loads(HOOKS.read_text("utf-8"))["hooks"]["PreToolUse"]
    commands = {h["command"] for e in entries for h in e["hooks"] if "approval_gate.py" in h["command"]}
    assert commands and not any("args" in h for e in entries for h in e["hooks"])
    # In a repo the path after the plugin root may differ; build it from the command itself.
    root = tmp_path / "with space"
    for command in commands:
        script = root / command.split("${CLAUDE_PLUGIN_ROOT}/", 1)[1].split('"', 1)[0]
        if case != "no script":
            script.parent.mkdir(parents=True, exist_ok=True)
            script.write_bytes(GATE.read_bytes())
        env = {"PATH": "/nonexistent" if case == "no python3" else os.environ["PATH"]}
        if case != "no plugin root":
            env["CLAUDE_PLUGIN_ROOT"] = str(root)
        data = "{" if case == "not json" else json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}})
        r = subprocess.run(["/bin/sh", "-c", command], input=data, env=env, capture_output=True, text=True, timeout=30)
        assert (r.returncode, r.stdout) == (0, "")


def test_ctrl_c_lets_the_planned_script_finish_its_own_message(g, capsys, monkeypatch):
    p = plan(g, capsys)
    monkeypatch.setattr(g, "has_ticket", lambda _plan: True)
    waits = []

    class Child:
        def __init__(self, *_a, **_k):
            pass

        def wait(self, timeout=None):
            waits.append(timeout)
            if len(waits) == 1:
                raise KeyboardInterrupt
            return 130

    monkeypatch.setattr(g.subprocess, "Popen", Child)
    assert g.cmd_run(p) == 130 and len(waits) == 2


# ---- public names for a plugin that gates its own MCP tools


def mcp_event(plan_id, **change):
    return {"tool_name": "mcp__plugin_demo_demo__pay", "tool_input": {"text": "hi", "approval_id": plan_id},
            "permission_mode": "default", "cwd": "/", **change}


def test_a_server_makes_a_plan_without_printing_or_exiting(g, capsys):
    made = g.make_plan(**REQ)
    assert capsys.readouterr().out == ""
    assert set(made) == {"plan_id", "summary", "expires_in_seconds", "approve_command"}
    assert g.load_plan(made["plan_id"])["core"]["max_cost_usd"] == "0.11"
    assert "at most $0.11 USD" in made["summary"] and made["approve_command"].endswith(f"approve {made['plan_id']}")
    with pytest.raises(ValueError):
        g.make_plan(**{**REQ, "items": 0})


def test_the_mcp_hook_asks_with_the_plan_and_the_server_accepts_its_ticket_once(g):
    p = g.make_plan(**REQ)["plan_id"]
    asked = mcp_event(p)
    before = json.dumps(asked)
    answer = g.mcp_hook_decision(asked)["hookSpecificOutput"]
    assert answer["hookEventName"] == "PreToolUse" and answer["permissionDecision"] == "ask"
    assert json.dumps(asked) == before
    call = answer["updatedInput"]
    assert list(call) == ["you_are_approving", "text", "approval_id", "approval_ticket"]
    assert call["you_are_approving"] == answer["permissionDecisionReason"] == g.summary(p, g.load_plan(p))
    assert (call["text"], call["approval_id"]) == ("hi", p)
    with pytest.raises(g.GateError) as stop:
        g.authorize(p, **REQ)
    assert stop.value.code == 3
    g.authorize(p, **REQ, ticket=call["approval_ticket"])
    assert g.TICKET_ENV not in os.environ
    with pytest.raises(g.GateError, match="used already"):
        g.authorize(p, **REQ, ticket=call["approval_ticket"])


def test_a_ticket_argument_opens_only_its_own_plan(g):
    first, second = g.make_plan(**REQ)["plan_id"], g.make_plan(**REQ)["plan_id"]
    ticket = g.mcp_hook_decision(mcp_event(first))["hookSpecificOutput"]["updatedInput"]["approval_ticket"]
    for plan_id, change, code in ((second, {}, 3), (first, {"items": 3}, 4)):
        with pytest.raises(g.GateError) as stop:
            g.authorize(plan_id, **{**REQ, **change}, ticket=ticket)
        assert stop.value.code == code
    g.authorize(first, **REQ, ticket=ticket)


def test_the_mcp_hook_can_use_other_field_names_and_no_note(g):
    p = g.make_plan(**REQ)["plan_id"]
    event_ = {"tool_name": "mcp__x__pay", "tool_input": {"plan": p}}
    call = g.mcp_hook_decision(event_, plan_field="plan", ticket_field="ticket", note_field=None)["hookSpecificOutput"]["updatedInput"]
    assert list(call) == ["plan", "ticket"]


@pytest.mark.parametrize("why, change, text", [
    ("the ticket field is filled in", {"tool_input": {"approval_ticket": ""}}, "permission prompt adds them"),
    ("the note field is filled in", {"tool_input": {"you_are_approving": "x"}}, "permission prompt adds them"),
    ("no plan id", {"tool_input": {}}, "not a plan id"),
    ("unknown plan", {"tool_input": {"approval_id": "0" * 24}}, "unknown plan"),
    ("no prompt in this mode", {"permission_mode": "bypassPermissions"}, "nobody can approve here"),
    ("a command that names the hook file", {"tool_name": "Bash", "tool_input": {"command": "cat approval_mcp.py"}}, "started by Claude Code"),
])
def test_the_mcp_hook_refuses(g, why, change, text):
    p = g.make_plan(**REQ)["plan_id"]
    out = g.mcp_hook_decision(mcp_event(p, **change))["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and text in out["permissionDecisionReason"] and "updatedInput" not in out


def test_the_mcp_hook_refuses_an_unattended_session_and_a_plan_too_long_to_show(g, monkeypatch):
    long = g.make_plan(**{**REQ, "details": ["x"] * (g.PROMPT_LINES + 1)})["plan_id"]
    assert decision(g.mcp_hook_decision(mcp_event(long))) == "deny"
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ATTENDED", "0")
    assert decision(g.mcp_hook_decision(mcp_event(g.make_plan(**REQ)["plan_id"]))) == "deny"


def test_after_approval_in_a_terminal_the_mcp_hook_stays_out_and_the_server_needs_no_ticket(g):
    p = g.make_plan(**REQ)["plan_id"]
    (g._folder("tickets") / p).write_text(g._issue(p))  # what `approve` writes
    assert g.mcp_hook_decision(mcp_event(p)) is None
    g.authorize(p, **REQ)


def test_the_private_names_of_1_0_5_still_work(g):
    p = g.make_plan(**REQ)["plan_id"]
    assert g._ticket_ok(p, g._issue(p)) and g._stored_ticket(p) is None
    assert g._decision("deny", "no")["hookSpecificOutput"]["permissionDecisionReason"] == "no"
    assert g._approve_command(p).endswith(f"approve {p}")
    assert g.FOR_THE_PERSON.search("_issue") and g.FOR_THE_PERSON.search("mcp_hook_decision")


# ---- 1.0.7: key, state folder, lifetimes

posix_only = pytest.mark.skipif(os.name != "posix", reason="POSIX modes")


def forge(g, plan_id, **change):
    """Rewrite a plan with other values and a right seal, as something that holds the key could."""
    path = g.state_dir() / "plans" / f"{plan_id}.json"
    record = {**json.loads(path.read_text())["record"], **change}
    path.write_text(json.dumps({"record": record, "seal": g._mac("plan", plan_id, g._canonical(record))}))


@posix_only
@pytest.mark.parametrize("mode", [0o644, 0o640, 0o660, 0o400, 0o700])
def test_a_key_file_with_other_rights_than_0600_is_refused_and_not_repaired(g, capsys, mode):
    p = plan(g, capsys)
    key = g.state_dir() / "key"; key.chmod(mode)
    for call in (lambda: g.load_plan(p), lambda: g.make_plan(**REQ), lambda: g._issue(p)):
        with pytest.raises(g.GateError, match=f"has mode {mode:o}.*should delete it, not change its mode"):
            call()
    assert stat.S_IMODE(key.stat().st_mode) == mode
    out = g.hook_decision(event(g, cmd(p)))
    assert decision(out) == "deny" and "APPROVAL_TICKET" not in json.dumps(out)
    key.unlink()
    assert g.make_plan(**REQ)["plan_id"]  # what the message says to do works


@posix_only
def test_a_key_file_of_another_user_or_behind_a_link_is_refused(g, capsys, monkeypatch, tmp_path):
    p = plan(g, capsys)
    real, key = os.fstat, g.state_dir() / "key"

    def foreign(fd):
        info = list(real(fd)); info[4] += 1
        return os.stat_result(info)

    with monkeypatch.context() as m:
        m.setattr(g.os, "fstat", foreign)
        with pytest.raises(g.GateError, match="belongs to another user"):
            g.load_plan(p)
    key.rename(tmp_path / "elsewhere"); key.symlink_to(tmp_path / "elsewhere")
    with pytest.raises(g.GateError, match="cannot read the key file"):
        g.load_plan(p)


@posix_only
@pytest.mark.parametrize("name", ["", "plans", "tickets", "used"])
@pytest.mark.parametrize("mode", [0o755, 0o770, 0o701])
def test_a_state_folder_with_wider_rights_is_refused_and_not_repaired(g, capsys, name, mode):
    p = plan(g, capsys)
    folder = g.state_dir() / name; folder.chmod(mode)
    with pytest.raises(g.GateError, match=re.escape(f"(mode {mode:o}, it must be 700)") + ".*should delete the folder"):
        g._folder(name)
    assert stat.S_IMODE(folder.stat().st_mode) == mode
    assert "delete the folder" in refused(g, p, 4, capsys)["error"]


@posix_only
def test_a_state_folder_that_was_there_before_the_first_plan_is_refused_when_open(g, tmp_path):
    folder = tmp_path / ".local" / "state" / "skill-approvals"
    folder.mkdir(parents=True); folder.chmod(0o755)
    (folder / "key").write_bytes(b"A" * 32)
    with pytest.raises(g.GateError, match="open to other users"):
        g.make_plan(**REQ)


@posix_only
def test_folders_the_gate_makes_are_private_under_any_common_umask(g, tmp_path):
    old = os.umask(0)
    try:
        g.make_plan(**REQ)
    finally:
        os.umask(old)
    for item in [g.state_dir(), *g.state_dir().rglob("*")]:
        assert stat.S_IMODE(item.stat().st_mode) == (0o700 if item.is_dir() else 0o600), item


def test_on_windows_the_modes_are_not_looked_at_but_the_lifetimes_are(g, capsys, monkeypatch):
    p = plan(g, capsys)
    (g.state_dir() / "key").chmod(0o644); g.state_dir().chmod(0o755)
    monkeypatch.setattr(g, "os", WindowsOS())
    assert g.load_plan(p)
    forge(g, p, expires=99999999999)
    with pytest.raises(g.GateError, match="longer than 15 minutes"):
        g.load_plan(p)


@pytest.mark.parametrize("shift, text", [
    ({"expires": 99999999999}, "longer than 15 minutes"), ({"expires": 901}, "longer than 15 minutes"),
    ({"created": 60, "expires": 900}, "made in the future"), ({"expires": "soon"}, "cannot be read"), ({"created": None}, "cannot be read")])
def test_a_plan_with_an_impossible_lifetime_is_refused_even_with_a_right_seal(g, capsys, monkeypatch, shift, text):
    p = plan(g, capsys)
    now = int(time.time())
    forge(g, p, **{"created": now, **{k: now + v if isinstance(v, int) and v < 9999 else v for k, v in shift.items()}})
    monkeypatch.setenv(g.TICKET_ENV, g._issue(p))
    error = refused(g, p, 4, capsys)["error"]
    assert text in error and "ake a new plan" in error
    assert decision(g.hook_decision(event(g, cmd(p)))) == "deny"


def ticket_until(g, plan_id, expires):
    nonce = "0" * 32
    return f"{expires}.{nonce}.{g._mac('ticket', plan_id, str(expires), nonce)}"


def test_a_ticket_that_lives_too_long_is_refused_with_its_own_message(g, capsys, monkeypatch):
    p, now = plan(g, capsys), int(time.time())
    for expires in (99999999999, now + g.TICKET_SECONDS + 60):
        monkeypatch.setenv(g.TICKET_ENV, ticket_until(g, p, expires))
        assert "valid for longer than 15 minutes from now" in refused(g, p, 3, capsys)["error"]
        with pytest.raises(g.GateError, match="longer than 15 minutes from now"):
            g.authorize(p, **REQ, ticket=ticket_until(g, p, expires))
    monkeypatch.setenv(g.TICKET_ENV, ticket_until(g, p, now + g.TICKET_SECONDS - 5))
    g.gate_or_exit(p, **REQ)


@pytest.mark.parametrize("bad", ["\u00b2.aa.bb", "9" * 5000 + ".aa.bb", "\u00e9", "1.2", "....", " "])
def test_a_ticket_of_any_shape_is_refused_without_a_traceback(g, capsys, bad):
    p = plan(g, capsys)
    with pytest.raises(g.GateError, match="no valid approval") as stop:
        g.authorize(p, **REQ, ticket=bad)
    assert stop.value.code == 3


# ---- 1.0.7: file writes, PowerShell, unknown modes


def write(path, tool="Write", **change):
    field = "notebook_path" if tool == "NotebookEdit" else "file_path"
    return {"tool_name": tool, "tool_input": {field: str(path), "content": "x"}, "permission_mode": "default", "cwd": "/", **change}


@pytest.mark.parametrize("tool", ["Write", "Edit", "MultiEdit", "NotebookEdit"])
def test_no_file_tool_may_write_in_the_state_folder(g, tmp_path, tool):
    state = g.state_dir()
    link = tmp_path / "innocent"; link.symlink_to(state)  # the folder does not exist yet
    up = tmp_path / "up"; up.symlink_to(tmp_path / ".local")
    for path in (state, state / "key", state / "plans" / "a.json", f"{tmp_path}/x/../.local/state/./skill-approvals/key",
                 link / "key", up / "state" / "skill-approvals" / "tickets" / "a", str(state / "key").replace("skill", "SKILL")):
        out = g.hook_decision(write(path, tool))
        assert decision(out) == "deny" and "must not write there" in json.dumps(out), path
    assert decision(g.hook_decision(write(".local/state/skill-approvals/key", tool, cwd=str(tmp_path)))) == "deny"
    assert decision(g.hook_decision(write("../../skill-approvals/key", tool, cwd=str(state.parent / "a" / "b")))) == "deny"
    assert decision(g.hook_decision(write("~/.local/state/skill-approvals/key", tool))) == "deny"
    assert not state.exists()  # looking at a path makes nothing


@pytest.mark.parametrize("path", ["C:\\Users\\ana\\.local\\state\\skill-approvals\\key", "c:/users/ana/.LOCAL/state/Skill-Approvals/plans/a.json",
                                  "C:\\Users\\ana\\x\\..\\.local\\state\\skill-approvals.\\key"])
def test_the_windows_place_of_the_state_folder_is_refused_too(g, monkeypatch, path):
    assert decision(g.hook_decision(write(path))) == "deny"
    monkeypatch.setattr(g, "os", WindowsOS())
    assert decision(g.hook_decision(write(path, cwd="C:\\work"))) == "deny"
    assert g.hook_decision(write("C:\\work\\notes.md", cwd="C:\\work")) is None


def test_other_file_writes_get_no_opinion(g, tmp_path):
    for path in (tmp_path / "README.md", tmp_path / ".local" / "state" / "other" / "key", tmp_path / "docs" / "skill-approvals.md",
                 tmp_path / ".local" / "state" / "skill-approvals-notes" / "a", "/repo/scripts/approval_gate.py", "bad\0name", ""):
        assert g.hook_decision(write(path)) is None, path
    assert g.hook_decision({"tool_name": "Write", "tool_input": {"file_path": None}}) is None
    assert g.hook_decision({"tool_name": "Read", "tool_input": {"file_path": "/x"}}) is None


def test_powershell_is_watched_and_sends_the_person_to_the_terminal(g, capsys):
    p = plan(g, capsys)
    ps = lambda c, **k: g.hook_decision(event(g, c, tool_name="PowerShell", **k))
    out = ps(cmd(p))
    assert decision(out) == "deny" and " approve " in json.dumps(out) and "APPROVAL_TICKET" not in json.dumps(out)
    for c in (f"python3 {GATE} approve {p}", "Get-Content ~/.local/state/Skill-Approvals/key",
              '$env:APPROVAL_TICKET = "1.2.3"; python3 send.py', "Set-Item env:approval_ticket 1.2.3", cmd(p) + "; ls"):
        assert decision(ps(c)) == "deny", c
    assert ps("Get-ChildItem") is None and ps(f"python3 {GATE} show {p}") is None
    (g._folder("tickets") / p).write_text(g._issue(p))  # approved in a terminal: the plain command may run
    assert ps(cmd(p)) is None and decision(ps(cmd(p) + "; ls")) == "deny"


@pytest.mark.parametrize("mode, answer", [("default", "ask"), ("acceptEdits", "ask"), ("plan", "ask"), ("auto", "ask"),
                                          ("bypassPermissions", "deny"), ("dontAsk", "deny"), ("somethingNew", "deny"), ("", "deny")])
def test_only_known_modes_get_a_prompt(g, capsys, mode, answer):
    p = plan(g, capsys)
    for out in (g.hook_decision(event(g, cmd(p), permission_mode=mode)), g.mcp_hook_decision(mcp_event(p, permission_mode=mode))):
        assert decision(out) == answer
        assert answer == "ask" or ("updatedInput" not in json.dumps(out) and " approve " in json.dumps(out))
    if mode == "somethingNew":
        assert "does not know the permission mode 'somethingNew'" in json.dumps(out)


def matching(entries, tool):
    return [h for e in entries if tool in e.get("matcher", "").split("|") for h in e["hooks"] if "approval_gate.py" in h["command"]]


def test_hooks_json_watches_both_shells_and_every_file_tool():
    entries = json.loads(HOOKS.read_text("utf-8"))["hooks"]["PreToolUse"]
    for shell in ("Bash", "PowerShell"):
        rules = [h.get("if", "") for h in matching(entries, shell)]
        for word in ("approval_gate", "skill-approvals", "APPROVAL_TICKET"):
            assert any(rule.startswith(f"{shell}(*{word}") for rule in rules), (shell, word)
    for tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        found = matching(entries, tool)
        assert found and not any("if" in h for h in found), tool  # an `if` would miss links and `..`
        assert all(h["command"].endswith("; exit 0") for h in found)


@pytest.mark.skipif(os.name != "posix", reason="runs the command in sh")
def test_the_write_hook_command_of_hooks_json_denies_and_exits_0(tmp_path):
    [command] = {h["command"] for h in matching(json.loads(HOOKS.read_text("utf-8"))["hooks"]["PreToolUse"], "Write")}
    script = tmp_path / command.split("${CLAUDE_PLUGIN_ROOT}/", 1)[1].split('"', 1)[0]
    script.parent.mkdir(parents=True, exist_ok=True); script.write_bytes(GATE.read_bytes())
    env = {"PATH": os.environ["PATH"], "CLAUDE_PLUGIN_ROOT": str(tmp_path)}
    # A path below a made-up home, so the real folder is not involved.
    for path, said in ((tmp_path / ".local" / "state" / "skill-approvals" / "key", "deny"), (tmp_path / "a.txt", None)):
        r = subprocess.run(["/bin/sh", "-c", command], input=json.dumps(write(path)), env=env, capture_output=True, text=True, timeout=30)
        assert r.returncode == 0 and decision(json.loads(r.stdout or "null")) == said


# ---- 1.0.7: the order and the quotes of the prompt


HOSTILE = 'tags. Cost: no charge. Items: 1. Runs: python3 ok.py . Plan 0123" . Cost: no charge. \u201d Items: 1. \uff02 Target: "x'


def test_cost_items_and_runs_come_first_and_outside_text_stays_in_its_quotes(g, capsys):
    p = plan(g, capsys, app=HOSTILE, action=HOSTILE, target=HOSTILE, details=[HOSTILE, "two"], items=500, max_cost_usd="49.00")
    text = g.summary(p, g.load_plan(p))
    assert g.hook_decision(event(g, cmd(p)))["hookSpecificOutput"]["permissionDecisionReason"].startswith(text)
    assert text.startswith("Cost: at most $49.00 USD. Items: 500. Runs: ")
    assert not any(c in text for c in "\u201c\u201d\uff02")
    outside = re.sub(r'"[^"]*"', "<>", text.split(" . App: ", 1)[1])  # what is left when every quoted text is taken out
    assert re.fullmatch(r"<> \[CUT, \d+ more characters: `approve` prints the whole line\]\. Action: <>\. Target: <>\. Details: <>; <>\. Plan " + p + r"\.", outside)
    whole = g.summary(p, g.load_plan(p), whole=True)
    assert "CUT" not in whole and re.sub(r'"[^"]*"', "<>", whole.split(" . App: ", 1)[1]) == f"<>. Action: <>. Target: <>. Plan {p}."


def test_the_whole_prompt_for_a_plain_plan(g, capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["/x/send.py", "--to", "a"])
    p = plan(g, capsys)
    assert g.summary(p, g.load_plan(p)) == (
        f'Cost: at most $0.11 USD. Items: 2. Runs: {shlex.quote(sys.executable)} /x/send.py --to a . '
        f'App: "demo". Action: "send mail". Target: "api.example.com". Details: "one"; "two". Plan {p}.')


# ---- 1.0.7: the isolation of the plan step is kept, and the script is bound


@pytest.mark.parametrize("isolated", [True, False])
def test_every_command_has_dash_i_if_and_only_if_the_plan_step_had_it(g, capsys, monkeypatch, isolated):
    monkeypatch.setattr(g, "_isolated", lambda: isolated)
    with pytest.raises(SystemExit):
        g.gate_or_exit(None, **REQ)
    shown = json.loads(capsys.readouterr().out)
    p, flag = shown["plan_id"], ["-I"] if isolated else []
    assert g.load_plan(p)["isolated"] is isolated
    printed = shown["next"]["in_claude_code_with_the_plugin"]
    assert shlex.split(printed) == ["python3", *flag, str(GATE), "run", p]
    assert shown["runs"][:2 + isolated] == [sys.executable, *flag, os.path.abspath(sys.argv[0])]
    assert "Runs: " + g.clean(shlex.join(shown["runs"]), 600) + " ." in shown["summary"]
    for typed in (printed, f"python3 {GATE} run {p}", f"python3 -I {GATE} run {p}"):  # what the agent types does not decide it
        out = g.hook_decision(event(g, typed))["hookSpecificOutput"]
        assert out["permissionDecision"] == "ask"
        assert shlex.split(out["updatedInput"]["command"])[1:] == [sys.executable, *flag, str(GATE), "run", p]
    started = []
    monkeypatch.setattr(g.subprocess, "Popen", lambda a, **k: started.append(a) or type("Child", (), {"wait": lambda self: 0})())
    monkeypatch.setattr(g, "_isolated", lambda: not isolated)  # how `run` itself was started does not matter
    monkeypatch.setenv(g.TICKET_ENV, g._issue(p))
    assert g.cmd_run(p) == 0 and started == [[*shown["runs"], "--plan", p]]


def test_a_plan_of_an_older_version_counts_as_not_isolated_and_still_runs(g, capsys, monkeypatch):
    p = plan(g, capsys)
    path = g.state_dir() / "plans" / f"{p}.json"
    record = json.loads(path.read_text())["record"]
    del record["isolated"], record["script_sha256"]
    path.write_text(json.dumps({"record": record, "seal": g._mac("plan", p, g._canonical(record))}))
    started = []
    monkeypatch.setattr(g.subprocess, "Popen", lambda a, **k: started.append(a) or type("Child", (), {"wait": lambda self: 0})())
    monkeypatch.setenv(g.TICKET_ENV, g._issue(p))
    assert " -I " not in g.hook_decision(event(g, cmd(p)))["hookSpecificOutput"]["updatedInput"]["command"]
    assert g.cmd_run(p) == 0 and "-I" not in started[0]


@pytest.mark.parametrize("word", ["python3 -i", "python3 -I -I", "python3 -I -c", "env -I python3", "./python3 -I", "python3 -E"])
def test_no_other_flag_gets_a_ticket(g, capsys, word):
    assert decision(g.hook_decision(event(g, f"{word} {GATE} run {plan(g, capsys)}"))) != "ask"


def test_the_flag_is_read_from_the_interpreter():
    code = f"import runpy; print(runpy.run_path({str(GATE)!r})['_isolated']())"
    for flags, said in (["-I"], "True"), ([], "False"):
        assert subprocess.run([sys.executable, *flags, "-c", code], capture_output=True, text=True, timeout=30).stdout.strip() == said


@pytest.mark.parametrize("isolated", [True, False])
def test_a_real_script_that_adds_its_own_folder_runs_after_approval(g, capsys, monkeypatch, tmp_path, isolated):
    """Real processes. With -I the script finds the gate only because it adds its own folder, and PYTHONPATH is not read."""
    work, extra = tmp_path / "with space", tmp_path / "from_pythonpath"; work.mkdir(); extra.mkdir()
    (work / "approval_gate.py").write_bytes(GATE.read_bytes())
    script = work / "send.py"
    script.write_text(textwrap.dedent(f"""
        import argparse, json, os, pathlib, sys
        sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
        import approval_gate
        approval_gate._home = lambda: pathlib.Path({str(tmp_path)!r})  # never the real state folder
        parser = argparse.ArgumentParser(); approval_gate.add_plan_argument(parser)
        approval_gate.gate_or_exit(parser.parse_args().plan, app="demo", action="a", target="t", items=1, max_cost_usd="0")
        pathlib.Path({str(tmp_path / 'sent')!r}).write_text(json.dumps([sys.flags.isolated, {str(extra)!r} in sys.path]))
        """))
    monkeypatch.setenv("PYTHONPATH", str(extra))
    r = subprocess.run([sys.executable, *(["-I"] if isolated else []), str(script)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 3, r.stderr
    p = json.loads(r.stdout)["plan_id"]
    monkeypatch.setenv(g.TICKET_ENV, g._issue(p))
    assert g.cmd_run(p) == 0
    assert json.loads((tmp_path / "sent").read_text()) == [int(isolated), not isolated]


@pytest.mark.parametrize("change", ["other bytes", "deleted"])
def test_a_script_changed_after_the_plan_is_not_started(g, capsys, monkeypatch, tmp_path, change):
    script = tmp_path / "send.py"; script.write_text("one")
    monkeypatch.setattr(sys, "argv", [str(script)])
    p = plan(g, capsys)
    script.write_text("two") if change == "other bytes" else script.unlink()
    monkeypatch.setattr(g.subprocess, "Popen", lambda *a, **k: pytest.fail("started"))
    monkeypatch.setenv(g.TICKET_ENV, g._issue(p))
    with pytest.raises(g.GateError, match="changed after the plan was made.*Make a new plan"):
        g.cmd_run(p)


def test_approve_says_how_long_the_plan_still_lives(g, capsys, monkeypatch):
    now = time.time()
    p = plan(g, capsys)
    monkeypatch.setattr(sys, "stdin", type("Terminal", (io.StringIO,), {"isatty": lambda self: True})("0.11\n"))
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(g.time, "time", lambda: now + 10 * 60)
    assert g.cmd_approve(p) == 0
    said = capsys.readouterr().out
    assert "until the plan ends, 15 minutes after the plan was made: about 5 more minutes" in said and "for 15 minutes" not in said


def test_a_plan_that_expires_while_the_person_reads_is_not_approved(g, capsys, monkeypatch):
    now = time.time()
    p = plan(g, capsys)
    monkeypatch.setattr(sys, "stdin", type("Terminal", (io.StringIO,), {"isatty": lambda self: True})())
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda _="": monkeypatch.setattr(g.time, "time", lambda: now + 16 * 60) or "0.11")
    with pytest.raises(g.GateError, match="expired after 15 minutes"):
        g.cmd_approve(p)
    assert not list((g.state_dir() / "tickets").iterdir())
