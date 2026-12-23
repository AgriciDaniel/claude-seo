"""Cross-platform hook configuration regressions."""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
HOOKS_JSON = REPO_ROOT / "hooks" / "hooks.json"
HOOK_LAUNCHER = REPO_ROOT / "hooks" / "run-python-hook.js"
INSTALL_PS1 = REPO_ROOT / "install.ps1"

LAUNCHER_ARG = "${CLAUDE_PLUGIN_ROOT}/hooks/run-python-hook.js"
ROOT_VARIABLES = ("COPILOT_PLUGIN_ROOT", "CLAUDE_PLUGIN_ROOT", "PLUGIN_ROOT")


def _post_tool_handler() -> dict:
    config = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    return config["hooks"]["PostToolUse"][0]["hooks"][0]


# The approval gate's own hook is shared by several plugins and copied as it is.
# It is one shell string, because Copilot CLI ignores `args` and would deny every
# Bash call if the hook failed; `; exit 0` keeps it from failing. This is the only
# exception to the exec form that every hook of ours has to keep.
APPROVAL_GATE_COMMAND = 'python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/approval_gate.py" hook; exit 0'


def _handlers() -> list[tuple[str, str, dict]]:
    config = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    return [
        (event, entry["matcher"], handler)
        for event, entries in config["hooks"].items()
        for entry in entries
        for handler in entry["hooks"]
    ]


def _all_handlers() -> list[tuple[str, str, dict]]:
    """Every hook except the approval gate's own entries."""
    return [row for row in _handlers() if row[2]["command"] != APPROVAL_GATE_COMMAND]


def _hook_script(handler: dict) -> str:
    return Path(handler["args"][1]).name


def _handler_for(event: str, alternative: str) -> dict:
    # Found by one of main's matcher alternatives, so added Copilot tool names
    # (#565) still match.
    (handler,) = [
        handler
        for ev, matcher, handler in _all_handlers()
        if ev == event and (alternative in matcher.split("|") or ("(" in alternative and alternative in matcher))
    ]
    return handler


# What main shipped before #564, plus the guard for the other paid MCP servers:
# every hook runs one of these two scripts with these matchers and timeouts. Adding the Copilot variants must not narrow a
# matcher, swap a script or change a timeout. A later change may add matcher
# alternatives (for example Copilot CLI tool names), so a matcher is compared by
# the set of its `|` alternatives, which must still contain all of these.
GUARDS_ON_MAIN = [
    ("PreToolUse", "mcp__[Pp][Oo][Ss][Tt][Hh][Oo][Gg]__exec", "pretool-guard.py", 15),
    ("PreToolUse", "mcp__[Dd][Aa][Tt][Aa][Ff][Oo][Rr][Ss][Ee][Oo]__.*", "pretool-guard.py", 15),
    ("PreToolUse", "Read|Write|Edit|MultiEdit|NotebookEdit|Grep|Glob", "pretool-guard.py", 15),
    ("PreToolUse", "mcp__(firecrawl(-mcp)?|nanobanana-mcp)__.*", "pretool-guard.py", 15),
    ("PostToolUse", "Edit|Write", "validate-schema.py", 30),
    ("PostToolUse", "mcp__[Dd][Aa][Tt][Aa][Ff][Oo][Rr][Ss][Ee][Oo]__.*", "pretool-guard.py", 15),
]

# GitHub Copilot CLI ignores `args` beside `command` and runs bare `node`,
# which then evaluates the stdin event as JavaScript and fails; a failing
# PreToolUse hook denies every file tool there (#564). Copilot runs an explicit
# `bash` field on macOS and Linux and an explicit `powershell` field on Windows
# in place of `command`, so each hook carries both. They read the plugin root
# from the environment only: a variable's value is never parsed again, and no
# `${...}` text is left for a host to paste a path into. With no root and no
# node they exit 1, which Copilot treats as a deny for a PreToolUse hook.
BASH_TEMPLATE = (
    'r="$COPILOT_PLUGIN_ROOT"; [ -n "$r" ] || r="$CLAUDE_PLUGIN_ROOT"; '
    '[ -n "$r" ] || r="$PLUGIN_ROOT"; [ -n "$r" ] || exit 1; '
    "command -v node >/dev/null 2>&1 || exit 1; "
    'exec node "$r/hooks/run-python-hook.js" "$r/hooks/{script}"{flag}'
)
POWERSHELL_TEMPLATE = (
    "$r = @($env:COPILOT_PLUGIN_ROOT, $env:CLAUDE_PLUGIN_ROOT, $env:PLUGIN_ROOT) "
    "| Where-Object {{ $_ }} | Select-Object -First 1; "
    "if (-not $r) {{ exit 1 }}; $global:LASTEXITCODE = $null; "
    'try {{ & node "$r/hooks/run-python-hook.js" "$r/hooks/{script}"{flag} }} catch {{ exit 1 }}; '
    "if ($LASTEXITCODE -isnot [int]) {{ exit 1 }}; exit $LASTEXITCODE"
)

# Install paths a user name or `--plugin-dir` can produce. Under a shell the
# last four would be parsed again; none of them may stop the guard or run code.
_POSIX_ONLY = pytest.mark.skipif(os.name == "nt", reason='Windows paths cannot hold "')
ODD_ROOTS = [
    "plugin root",
    "it's",
    "semi;colon",
    "a$HOME",
    "back`touch PWNED`tick",
    pytest.param('dq"q', marks=_POSIX_ONLY),
    "$(touch PWNED2)",
]


def test_schema_hook_uses_exec_form_args_and_tool_input_placeholder() -> None:
    handler = _post_tool_handler()
    serialized = json.dumps(handler)

    assert handler["type"] == "command"
    assert handler["command"] == "node"
    assert "args" in handler
    assert handler["args"][0] == "${CLAUDE_PLUGIN_ROOT}/hooks/run-python-hook.js"
    assert handler["args"][1] == "${CLAUDE_PLUGIN_ROOT}/hooks/validate-schema.py"
    assert handler["args"][2] == "${tool_input.file_path}"
    # Seconds. The hook runs one local Python validator; a hung interpreter
    # probe must not stall every Edit or Write for the default 10 minutes.
    assert handler["timeout"] == 30
    assert "$FILE_PATH" not in serialized
    assert "$" not in handler["command"]
    assert handler["command"] != "sh"


def test_claude_code_runs_every_hook_in_exec_form() -> None:
    # Claude Code spawns `command` with `args` directly, with no shell, so the
    # substituted plugin path is never parsed and cannot break out of its
    # argument. Shell form would paste the path into a shell string.
    handlers = _all_handlers()
    assert handlers
    for event, matcher, handler in handlers:
        where = f"{event} {matcher}"
        assert set(handler) == {"type", "command", "args", "bash", "powershell", "timeout", "onFailure"}, where
        assert handler["type"] == "command", where
        assert handler["command"] == "node", where
        assert "$" not in handler["command"], where
        args = handler["args"]
        assert args[0] == LAUNCHER_ARG, where
        script = args[1]
        assert script.startswith("${CLAUDE_PLUGIN_ROOT}/hooks/"), where
        assert (REPO_ROOT / "hooks" / Path(script).name).is_file(), where
        extra = ["${tool_input.file_path}"] if Path(script).name == "validate-schema.py" else []
        if _must_fail_closed(event, matcher):
            extra = ["--fail-closed"]
        assert args[2:] == extra, where


def _must_fail_closed(event: str, matcher: str) -> bool:
    return event == "PreToolUse" and "mcp__" in matcher


def test_guards_of_paid_and_read_only_tools_block_when_the_hook_fails() -> None:
    # Claude Code lets a call through when a hook cannot start or crashes, unless
    # onFailure is "block". The file guard and the schema hook must not stop
    # normal work when Node or Python is missing.
    policy = {matcher: h["onFailure"] for event, matcher, h in _all_handlers() if event == "PreToolUse"}
    assert sorted(policy.values()) == ["block", "block", "block", "continue"]
    assert policy["Read|Write|Edit|MultiEdit|NotebookEdit|Grep|Glob"] == "continue"
    for name in ("mcp__dataforseo__x", "mcp__firecrawl-mcp__x", "mcp__nanobanana-mcp__x", "mcp__posthog__exec"):
        assert [v for m, v in policy.items() if re.fullmatch(m, name)] == ["block"], name
    assert {h["onFailure"] for event, _, h in _all_handlers() if event == "PostToolUse"} == {"continue"}


def test_the_approval_gate_hook_is_the_shared_one() -> None:
    entries = [(event, matcher, h) for event, matcher, h in _handlers() if "approval_gate" in json.dumps(h)]
    base = {"type": "command", "command": APPROVAL_GATE_COMMAND, "timeout": 10, "onFailure": "continue"}
    commands = [
        "Bash(*approval_gate*)", "Bash(*skill-approvals*)", "Bash(*--plan*)", "Bash(*APPROVAL_TICKET=*)",
        "PowerShell(*approval_gate*)", "PowerShell(*skill-approvals*)", "PowerShell(*--plan*)", "PowerShell(*APPROVAL_TICKET*)",
    ]
    assert entries == [
        *(("PreToolUse", "Bash|PowerShell", {**base, "if": pattern}) for pattern in commands),
        ("PreToolUse", "Write|Edit|MultiEdit|NotebookEdit", base),
    ]


@pytest.mark.parametrize("host", ["exec form", "bash field"])
@pytest.mark.parametrize("stdin", ["", " \n"])
def test_an_empty_event_blocks_only_the_paid_and_read_only_gates(tmp_path: Path, host: str, stdin: str) -> None:
    node = shutil.which("node")
    if not node or os.name == "nt":
        pytest.skip("needs node and a POSIX shell")
    plugin_root, _, workspace, env = _plugin_fixture(tmp_path, "plugin root")
    env["CLAUDE_PLUGIN_ROOT"] = str(plugin_root)
    seen = []
    for event, matcher, handler in _all_handlers():
        if event != "PreToolUse":
            continue
        args = [a.replace("${CLAUDE_PLUGIN_ROOT}", str(plugin_root)) for a in handler["args"]]
        command = [node, *args] if host == "exec form" else ["bash", "-c", handler["bash"]]
        proc = subprocess.run(command, input=stdin, cwd=workspace, env=env, capture_output=True, text=True, timeout=30)
        seen.append((handler["onFailure"], proc.returncode))
    assert sorted(seen) == [("block", 2), ("block", 2), ("block", 2), ("continue", 0)]


@pytest.mark.parametrize("broken", ["guard script", "node launcher", "node"])
def test_a_broken_paid_guard_never_reports_success(tmp_path: Path, broken: str) -> None:
    """Every failure is an exit code other than 0, which onFailure "block" turns into a block."""
    if os.name == "nt" or not shutil.which("node"):
        pytest.skip("needs node and a POSIX shell")
    plugin_root, _, workspace, env = _plugin_fixture(tmp_path, "plugin root")
    env["CLAUDE_PLUGIN_ROOT"] = str(plugin_root)
    if broken == "node":
        (tmp_path / "bin").mkdir()
        env["PATH"] = str(tmp_path / "bin")
    else:
        (plugin_root / "hooks" / ("pretool-guard.py" if broken == "guard script" else "run-python-hook.js")).unlink()
    handler = _handler_for("PreToolUse", "mcp__(firecrawl(-mcp)?|nanobanana-mcp)__.*")
    proc = subprocess.run(
        [shutil.which("bash"), "-c", handler["bash"]], env=env, cwd=workspace, capture_output=True, text=True, timeout=30,
        input=json.dumps({"tool_name": "mcp__firecrawl-mcp__firecrawl_scrape", "tool_input": {}}),
    )
    assert proc.returncode != 0
    assert "permissionDecision" not in proc.stdout


def test_copilot_variants_read_the_plugin_root_from_the_environment() -> None:
    for event, matcher, handler in _all_handlers():
        where = f"{event} {matcher}"
        script = _hook_script(handler)
        flag = " --fail-closed" if _must_fail_closed(event, matcher) else ""
        assert handler["bash"] == BASH_TEMPLATE.format(script=script, flag=flag), where
        assert handler["powershell"] == POWERSHELL_TEMPLATE.format(script=script, flag=flag), where
        for variant in (handler["bash"], handler["powershell"]):
            # No placeholder a host could replace with the path as text.
            assert "${" not in variant, where
            assert "'" not in variant, where


def test_hook_scripts_matchers_and_timeouts_match_main() -> None:
    handlers = _all_handlers()
    assert len(handlers) == len(GUARDS_ON_MAIN)
    for event, matcher, script, timeout in GUARDS_ON_MAIN:
        wanted = set(matcher.split("|"))
        found = [
            handler
            for ev, m, handler in handlers
            if ev == event and (matcher in m if "(" in matcher else wanted <= set(m.split("|")))
        ]
        assert len(found) == 1, (event, matcher)
        assert _hook_script(found[0]) == script, (event, matcher)
        assert found[0]["timeout"] == timeout, (event, matcher)


def _plugin_fixture(tmp_path: Path, root_name: str) -> tuple[Path, Path, Path, dict]:
    plugin_root = tmp_path / root_name
    shutil.copytree(REPO_ROOT / "hooks", plugin_root / "hooks")
    store = tmp_path / "seo config"
    store.mkdir()
    (store / "tokens.json").write_text("{}", encoding="utf-8")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "notes.md").write_text("notes\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ROOT_VARIABLES}
    env["CLAUDE_SEO_PYTHON"] = os.environ["CLAUDE_SEO_TEST_HOOK_PYTHON"]
    env["CLAUDE_SEO_CONFIG_DIR"] = str(store)
    return plugin_root, store, workspace, env


def _read_event(path: Path) -> str:
    return json.dumps(
        {"hook_event_name": "PreToolUse", "tool_name": "Read", "tool_input": {"file_path": str(path)}}
    )


def _write_event(path: Path) -> str:
    return json.dumps(
        {"hook_event_name": "PostToolUse", "tool_name": "Write", "tool_input": {"file_path": str(path)}}
    )


def _check_hooks(run, store: Path, workspace: Path) -> None:
    """Drive the file gate, the PostHog gate and the schema hook through `run`.

    `run(event_name, matcher_alternative, stdin)` starts one hook the way a host
    would and returns the CompletedProcess.
    """
    file_gate = ("PreToolUse", "Read")
    allowed = run(*file_gate, _read_event(workspace / "notes.md"))
    assert allowed.returncode == 0, allowed.stderr
    # Exit 2 needs the event: the launcher allows a call with empty stdin, so
    # this also proves the host's stdin reached node.
    blocked = run(*file_gate, _read_event(store / "tokens.json"))
    assert blocked.returncode == 2, blocked.stderr
    assert "Blocked by claude-seo PreToolUse guard" in blocked.stderr

    posthog = run("PreToolUse", "mcp__[Pp][Oo][Ss][Tt][Hh][Oo][Gg]__exec", POSTHOG_EVENT)
    assert posthog.returncode == 2, posthog.stderr

    # The schema hook gets the edited file from the stdin event; a page with
    # broken JSON-LD is reported (exit 2), anything else passes.
    good_page = workspace / "good.html"
    good_page.write_text("<html><body>no schema</body></html>\n", encoding="utf-8")
    bad_page = workspace / "bad.html"
    bad_page.write_text(
        '<script type="application/ld+json">{"@context": "https://schema.org", </script>\n',
        encoding="utf-8",
    )
    for path, expected in ((workspace / "notes.md", 0), (good_page, 0), (bad_page, 2)):
        proc = run("PostToolUse", "Edit", _write_event(path))
        assert proc.returncode == expected, (path.name, proc.stderr)


def _no_command_ran(tmp_path: Path) -> None:
    assert not [p.name for p in tmp_path.rglob("PWNED*")]


@pytest.mark.parametrize("root_name", ODD_ROOTS)
def test_claude_code_exec_form_guards_any_install_path(tmp_path: Path, root_name: str) -> None:
    # Claude Code replaces ${CLAUDE_PLUGIN_ROOT} in each argument and spawns
    # node with no shell. A path with quotes, `$` or backticks stays one
    # argument: the guard still blocks and nothing in the path runs.
    node = shutil.which("node")
    if not node:
        pytest.skip("node is required")
    plugin_root, store, workspace, env = _plugin_fixture(tmp_path, root_name)
    env["CLAUDE_PLUGIN_ROOT"] = str(plugin_root)

    def run(event: str, alternative: str, stdin: str) -> subprocess.CompletedProcess:
        handler = _handler_for(event, alternative)
        args = [a.replace("${CLAUDE_PLUGIN_ROOT}", str(plugin_root)) for a in handler["args"]]
        return subprocess.run(
            [node, *args],
            input=stdin,
            cwd=workspace,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )

    _check_hooks(run, store, workspace)
    _no_command_ran(tmp_path)


def _posix_shell(name: str) -> str:
    if os.name == "nt":
        pytest.skip("Copilot CLI runs the powershell variant on Windows")
    shell = shutil.which(name)
    if not shell or not shutil.which("node"):
        pytest.skip(f"{name} and node are required")
    return shell


@pytest.mark.parametrize("root_variable", ROOT_VARIABLES)
@pytest.mark.parametrize("shell_name", ["sh", "bash"])
@pytest.mark.parametrize("root_name", ODD_ROOTS)
def test_copilot_bash_variant_guards_any_install_path(
    tmp_path: Path, root_name: str, shell_name: str, root_variable: str
) -> None:
    # Copilot CLI exports the plugin root as an environment variable and runs
    # the `bash` field through a shell. The path is only ever expanded inside
    # double quotes, so it is never parsed again.
    shell = _posix_shell(shell_name)
    plugin_root, store, workspace, env = _plugin_fixture(tmp_path, root_name)
    env[root_variable] = str(plugin_root)

    def run(event: str, alternative: str, stdin: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [shell, "-c", _handler_for(event, alternative)["bash"]],
            input=stdin,
            cwd=workspace,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )

    _check_hooks(run, store, workspace)
    _no_command_ran(tmp_path)


@pytest.mark.parametrize("shell_name", ["sh", "bash"])
def test_copilot_bash_variant_fails_closed(tmp_path: Path, shell_name: str) -> None:
    shell = _posix_shell(shell_name)
    plugin_root, store, workspace, env = _plugin_fixture(tmp_path, "plugin root")
    command = _handler_for("PreToolUse", "Read")["bash"]

    def run(run_env: dict) -> subprocess.CompletedProcess:
        return subprocess.run(
            [shell, "-c", command],
            input=_read_event(workspace / "notes.md"),
            cwd=workspace,
            env=run_env,
            capture_output=True,
            text=True,
            timeout=30,
        )

    # No plugin root in the environment: a non-zero exit, which Copilot
    # treats as a deny, never a silent allow.
    assert run(env).returncode == 1
    # The first variable wins, even when a later one names another root.
    env["COPILOT_PLUGIN_ROOT"] = str(tmp_path / "missing")
    env["CLAUDE_PLUGIN_ROOT"] = str(plugin_root)
    assert run(env).returncode != 0
    del env["COPILOT_PLUGIN_ROOT"]
    assert run(env).returncode == 0
    # node missing from PATH.
    empty = tmp_path / "empty"
    empty.mkdir()
    assert run({**env, "PATH": str(empty)}).returncode == 1


def _powershell(name: str) -> str:
    shell = shutil.which(name)
    if not shell or not shutil.which("node"):
        pytest.skip(f"{name} and node are required")
    return shell


def _run_powershell(shell: str, script: str, **kwargs) -> subprocess.CompletedProcess:
    # -EncodedCommand keeps the script's quotes intact on every platform.
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return subprocess.run(
        [shell, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True,
        text=True,
        timeout=90,
        **kwargs,
    )


# Windows PowerShell 5.1 (`powershell`) is Copilot's fallback when pwsh is not
# installed; GitHub's Windows runners have both, the Linux and macOS ones pwsh.
@pytest.mark.parametrize("shell_name", ["pwsh", "powershell"])
@pytest.mark.parametrize(
    "root_name", ["plugin root", "a$HOME", "back`tick", "$(New-Item PWNED3)"]
)
def test_copilot_powershell_variant_runs_the_guard(
    tmp_path: Path, root_name: str, shell_name: str
) -> None:
    shell = _powershell(shell_name)
    plugin_root, store, workspace, env = _plugin_fixture(tmp_path, root_name)
    env["COPILOT_PLUGIN_ROOT"] = str(plugin_root)

    def run(event: str, alternative: str, stdin: str) -> subprocess.CompletedProcess:
        script = _handler_for(event, alternative)["powershell"]
        return _run_powershell(shell, script, input=stdin, cwd=workspace, env=env)

    _check_hooks(run, store, workspace)
    _no_command_ran(tmp_path)


@pytest.mark.parametrize("shell_name", ["pwsh", "powershell"])
def test_copilot_powershell_variant_fails_closed(tmp_path: Path, shell_name: str) -> None:
    shell = _powershell(shell_name)
    plugin_root, store, workspace, env = _plugin_fixture(tmp_path, "plugin root")
    script = _handler_for("PreToolUse", "Read")["powershell"]
    event = _read_event(workspace / "notes.md")

    def run(run_env: dict, prefix: str = "") -> int:
        return _run_powershell(
            shell, prefix + script, input=event, cwd=workspace, env=run_env
        ).returncode

    # No plugin root in the environment.
    assert run(env) == 1
    env["CLAUDE_PLUGIN_ROOT"] = str(plugin_root)
    assert run(env) == 0
    # node missing from PATH, also after a profile ran a native program that
    # left $LASTEXITCODE at 0 (oh-my-posh, starship or conda init do that).
    empty = tmp_path / "empty"
    empty.mkdir()
    no_node = {**env, "PATH": str(empty), "SEO_TEST_PYTHON": sys.executable}
    assert run(no_node) == 1
    assert run(no_node, prefix="& $env:SEO_TEST_PYTHON -c 'pass'; ") == 1


def test_hook_launcher_documents_python_probe_order() -> None:
    text = HOOK_LAUNCHER.read_text(encoding="utf-8")
    for marker in ("CLAUDE_SEO_PYTHON", "py", "-3", "python3", "python"):
        assert marker in text


def test_hook_launcher_preserves_blocking_exit_code_two(tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not available in this test environment")

    script = tmp_path / "block.py"
    script.write_text(
        "import sys\n"
        "assert sys.argv[1] == 'payload'\n"
        "sys.exit(2)\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    env["CLAUDE_SEO_PYTHON"] = os.environ["CLAUDE_SEO_TEST_HOOK_PYTHON"]

    proc = subprocess.run(
        [node, str(HOOK_LAUNCHER), str(script), "payload"],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )

    assert proc.returncode == 2


def test_hook_launcher_skips_files_that_cannot_hold_schema(tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not available in this test environment")

    # The skip is keyed on the script's basename, so the stand-in carries the
    # schema hook's name.
    script = tmp_path / "validate-schema.py"
    script.write_text("import sys\nsys.exit(2)\n", encoding="utf-8")
    env = os.environ.copy()
    env["CLAUDE_SEO_PYTHON"] = os.environ["CLAUDE_SEO_TEST_HOOK_PYTHON"]

    def run(path_arg: str) -> int:
        return subprocess.run(
            [node, str(HOOK_LAUNCHER), str(script), path_arg],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        ).returncode

    # Python never starts for files the validator would ignore anyway.
    assert run("notes.md") == 0
    assert run("app/main.py") == 0
    # Schema-bearing files, and an unsubstituted placeholder, still reach Python.
    assert run("Page.HTML") == 2
    assert run("${tool_input.file_path}") == 2


def test_hook_launcher_extension_skip_applies_only_to_schema_hook(tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not available in this test environment")

    script = tmp_path / "other-hook.py"
    script.write_text("import sys\nsys.exit(2)\n", encoding="utf-8")
    env = os.environ.copy()
    env["CLAUDE_SEO_PYTHON"] = os.environ["CLAUDE_SEO_TEST_HOOK_PYTHON"]

    # Any other hook script runs whatever the file argument looks like.
    for path_arg in ("notes.md", "app/main.py", "page.html"):
        proc = subprocess.run(
            [node, str(HOOK_LAUNCHER), str(script), path_arg],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert proc.returncode == 2, path_arg


def test_hook_launcher_extensions_match_validator() -> None:
    launcher = HOOK_LAUNCHER.read_text(encoding="utf-8")
    validator = (REPO_ROOT / "hooks" / "validate-schema.py").read_text(encoding="utf-8")
    js_list = re.search(r"SCHEMA_FILE_EXTENSIONS = \[([^\]]*)\]", launcher).group(1)
    py_list = re.search(r"valid_extensions = \(([^)]*)\)", validator).group(1)

    assert re.findall(r'"([^"]+)"', js_list) == re.findall(r'"([^"]+)"', py_list)


def test_windows_installer_prefers_py_launcher_and_rejects_store_stubs() -> None:
    text = INSTALL_PS1.read_text(encoding="utf-8")
    py_pos = text.index("Exe = 'py'; Args = @('-3')")
    python3_pos = text.index("Exe = 'python3'; Args = @()")
    python_pos = text.index("Exe = 'python'; Args = @()")

    assert py_pos < python3_pos < python_pos
    assert "Microsoft Store|WindowsApps|App execution alias|was not found" in text


POSTHOG_EVENT = json.dumps(
    {"tool_name": "mcp__posthog__exec", "tool_input": {"command": "call dashboard-delete {}"}}
)


def _run_launcher(script: Path, *args: str, env: dict[str, str], stdin: str = "") -> subprocess.CompletedProcess:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not available in this test environment")
    return subprocess.run(
        [node, str(HOOK_LAUNCHER), str(script), *args],
        input=stdin,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("import sys\nsys.exit(0)\n", 0),
        ("import sys\nsys.exit(2)\n", 2),
        ("import sys\nsys.exit(1)\n", 2),
        ("import sys\nsys.exit(3)\n", 2),
        ("raise RuntimeError('boom')\n", 2),
        ("def broken(:\n", 2),
    ],
)
def test_fail_closed_gate_maps_unexpected_exit_codes_to_blocking_two(
    tmp_path: Path, body: str, expected: int
) -> None:
    # The gate is keyed on the script's basename, so the stand-in carries the guard's name.
    script = tmp_path / "pretool-guard.py"
    script.write_text(body, encoding="utf-8")
    env = os.environ.copy()
    env["CLAUDE_SEO_PYTHON"] = os.environ["CLAUDE_SEO_TEST_HOOK_PYTHON"]

    proc = _run_launcher(script, env=env, stdin=POSTHOG_EVENT)

    assert proc.returncode == expected, proc.stderr
    if expected == 2 and "sys.exit(2)" not in body:
        assert "failing closed" in proc.stderr

    # The ~user delegation from the file-tool fast path fails closed the same way.
    tilde_event = json.dumps({"tool_name": "Read", "tool_input": {"file_path": "~someone/notes.md"}})
    assert _run_launcher(script, env=env, stdin=tilde_event).returncode == expected


def test_schema_validator_exit_codes_stay_non_blocking(tmp_path: Path) -> None:
    script = tmp_path / "validate-schema.py"
    env = os.environ.copy()
    env["CLAUDE_SEO_PYTHON"] = os.environ["CLAUDE_SEO_TEST_HOOK_PYTHON"]

    for code in (0, 1, 2, 3):
        script.write_text(f"import sys\nsys.exit({code})\n", encoding="utf-8")
        assert _run_launcher(script, "page.html", env=env).returncode == code


@pytest.mark.skipif(os.name == "nt", reason="uses a POSIX shell stand-in interpreter")
def test_probe_skips_python_too_old_for_the_guard(tmp_path: Path) -> None:
    # Stand-in for an old interpreter: reports 3.6 to the probe and dies with a
    # syntax error (exit 1) on any script, as a real one does on the guard.
    old_dir = tmp_path / "old"
    old_dir.mkdir()
    old_python = old_dir / "python3"
    old_python.write_text(
        "#!/bin/sh\n"
        'if [ "$1 $2" = "-I -c" ]; then\n'
        f'  exec "{sys.executable}" -c "import sys\n'
        "sys.version_info = (3, 6, 15, 'final', 0)\n"
        '$3"\n'
        "fi\n"
        "echo 'SyntaxError: future feature annotations is not defined' >&2\n"
        "exit 1\n",
        encoding="utf-8",
    )
    old_python.chmod(0o755)
    script = tmp_path / "pretool-guard.py"
    script.write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    env = os.environ.copy()
    env["CLAUDE_SEO_PYTHON"] = str(old_python)

    # No other interpreter: the gate blocks and says why, without running the script.
    env["PATH"] = str(old_dir)
    proc = _run_launcher(script, env=env, stdin=POSTHOG_EVENT)
    assert proc.returncode == 2
    assert "could not find Python" in proc.stderr
    assert "SyntaxError" not in proc.stderr

    # A suitable interpreter later in the probe order is used instead.
    good_dir = tmp_path / "good"
    good_dir.mkdir()
    (good_dir / "python3").symlink_to(sys.executable)
    env["PATH"] = str(good_dir)
    proc = _run_launcher(script, env=env, stdin=POSTHOG_EVENT)
    assert proc.returncode == 0, proc.stderr
    assert proc.stderr == ""


def test_launcher_starts_hooks_isolated_and_in_utf8_mode(tmp_path):
    """Isolated mode ignores PYTHONPATH, the user site folder and PYTHONUTF8, so UTF-8 needs its own option."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    hook = tmp_path / "report.py"
    hook.write_text("import sys\nprint(sys.flags.isolated, sys.flags.no_user_site, sys.flags.utf8_mode, sys.argv[1])\n")
    proc = subprocess.run([node, str(HOOK_LAUNCHER), str(hook), "é"], capture_output=True, encoding="utf-8", timeout=30,
                          env={**os.environ, "CLAUDE_SEO_PYTHON": sys.executable, "LC_ALL": "C"})
    assert (proc.returncode, proc.stdout.split()) == (0, ["1", "1", "1", "é"]), proc.stderr
