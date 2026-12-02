"""Cross-platform hook configuration regressions."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
HOOKS_JSON = REPO_ROOT / "hooks" / "hooks.json"
HOOK_LAUNCHER = REPO_ROOT / "hooks" / "run-python-hook.js"
INSTALL_PS1 = REPO_ROOT / "install.ps1"


def _post_tool_handler() -> dict:
    config = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    return config["hooks"]["PostToolUse"][0]["hooks"][0]


def _all_handlers() -> list[tuple[str, str, dict]]:
    config = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    return [
        (event, entry["matcher"], handler)
        for event, entries in config["hooks"].items()
        for entry in entries
        for handler in entry["hooks"]
    ]


def test_every_hook_is_a_single_command_string() -> None:
    # Copilot CLI ignores `args` next to `command` and runs bare `node`, which
    # then evaluates the stdin event as JavaScript and fails; a failing
    # PreToolUse hook denies every file tool there (#564). Claude Code and
    # Copilot CLI both run a lone `command` string through a shell.
    handlers = _all_handlers()
    assert handlers
    for event, matcher, handler in handlers:
        where = f"{event} {matcher}"
        assert handler["type"] == "command", where
        assert isinstance(handler["command"], str), where
        for key in ("args", "exec", "bash", "powershell"):
            assert key not in handler, f"{where}: unexpected {key!r}"

        command = handler["command"]
        argv = shlex.split(command)
        assert len(argv) == 3, where
        assert argv[0] == "node", where
        assert argv[1] == "${CLAUDE_PLUGIN_ROOT}/hooks/run-python-hook.js", where
        script = argv[2]
        assert script.startswith("${CLAUDE_PLUGIN_ROOT}/hooks/"), where
        assert (REPO_ROOT / "hooks" / Path(script).name).is_file(), where

        # Each plugin-root path is one double-quoted word, so an install path
        # with spaces survives sh, Git Bash and PowerShell alike.
        quoted = re.findall(r'"\$\{CLAUDE_PLUGIN_ROOT\}/[^"\s]+"', command)
        assert len(quoted) == command.count("${CLAUDE_PLUGIN_ROOT}") == 2, where
        # No other placeholder: `${tool_input.file_path}` is a "bad
        # substitution" in sh, and the scripts read the event from stdin.
        assert re.findall(r"\$\{([^}]*)\}", command) == ["CLAUDE_PLUGIN_ROOT"] * 2, where


def test_schema_hook_reads_the_file_path_from_stdin() -> None:
    handler = _post_tool_handler()

    assert shlex.split(handler["command"])[2] == "${CLAUDE_PLUGIN_ROOT}/hooks/validate-schema.py"
    # Seconds. The hook runs one local Python validator; a hung interpreter
    # probe must not stall every Edit or Write for the default 10 minutes.
    assert handler["timeout"] == 30
    assert "tool_input" not in handler["command"]
    assert "$FILE_PATH" not in handler["command"]


@pytest.mark.skipif(os.name == "nt", reason="runs the hook commands through a POSIX shell")
@pytest.mark.parametrize("host_substitutes", [True, False], ids=["substituted", "env-var"])
def test_hook_commands_run_through_a_shell(tmp_path: Path, host_substitutes: bool) -> None:
    # Claude Code substitutes ${CLAUDE_PLUGIN_ROOT} into the string before the
    # shell runs it; Copilot CLI exposes it as an environment variable. Either
    # way the shell must hand node the launcher and the hook script.
    node = shutil.which("node")
    sh = shutil.which("sh")
    if not node or not sh:
        pytest.skip("node and sh are required")

    plugin_root = tmp_path / "plugin root"
    shutil.copytree(REPO_ROOT / "hooks", plugin_root / "hooks")
    store = tmp_path / "seo config"
    store.mkdir()
    (store / "tokens.json").write_text("{}", encoding="utf-8")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "notes.md").write_text("notes\n", encoding="utf-8")

    env = os.environ.copy()
    env["CLAUDE_SEO_PYTHON"] = sys.executable
    env["CLAUDE_SEO_CONFIG_DIR"] = str(store)
    env["CLAUDE_PLUGIN_ROOT"] = str(plugin_root)

    def run(command: str, event: dict) -> subprocess.CompletedProcess:
        if host_substitutes:
            command = command.replace("${CLAUDE_PLUGIN_ROOT}", str(plugin_root))
        return subprocess.run(
            [sh, "-c", command],
            input=json.dumps(event),
            cwd=workspace,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )

    handlers = {(event, matcher): h["command"] for event, matcher, h in _all_handlers()}
    file_gate = handlers[("PreToolUse", "Read|Write|Edit|MultiEdit|NotebookEdit|Grep|Glob")]

    def read_event(path: Path) -> dict:
        return {
            "hook_event_name": "PreToolUse",
            "tool_name": "Read",
            "tool_input": {"file_path": str(path)},
        }

    allowed = run(file_gate, read_event(workspace / "notes.md"))
    assert allowed.returncode == 0, allowed.stderr
    blocked = run(file_gate, read_event(store / "tokens.json"))
    assert blocked.returncode == 2, blocked.stderr
    assert "Blocked by claude-seo PreToolUse guard" in blocked.stderr

    posthog_gate = handlers[("PreToolUse", "mcp__[Pp][Oo][Ss][Tt][Hh][Oo][Gg]__exec")]
    assert run(posthog_gate, json.loads(POSTHOG_EVENT)).returncode == 2

    # The schema hook gets the edited file from the stdin event; a page with
    # broken JSON-LD is reported (exit 2), anything else passes.
    schema_hook = handlers[("PostToolUse", "Edit|Write")]
    good_page = workspace / "good.html"
    good_page.write_text("<html><body>no schema</body></html>\n", encoding="utf-8")
    bad_page = workspace / "bad.html"
    bad_page.write_text(
        '<script type="application/ld+json">{"@context": "https://schema.org", </script>\n',
        encoding="utf-8",
    )
    for path, expected in ((workspace / "notes.md", 0), (good_page, 0), (bad_page, 2)):
        event = {
            "hook_event_name": "PostToolUse",
            "tool_name": "Write",
            "tool_input": {"file_path": str(path)},
        }
        proc = run(schema_hook, event)
        assert proc.returncode == expected, (path.name, proc.stderr)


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
    env["CLAUDE_SEO_PYTHON"] = sys.executable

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
    env["CLAUDE_SEO_PYTHON"] = sys.executable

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
    env["CLAUDE_SEO_PYTHON"] = sys.executable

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
    env["CLAUDE_SEO_PYTHON"] = sys.executable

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
    env["CLAUDE_SEO_PYTHON"] = sys.executable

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
        'if [ "$1" = "-c" ]; then\n'
        f'  exec "{sys.executable}" -c "import sys\n'
        "sys.version_info = (3, 6, 15, 'final', 0)\n"
        '$2"\n'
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
