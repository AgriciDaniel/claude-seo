"""Managed runtime and safe-dispatch regressions."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("claude_seo_runtime", ROOT / "scripts/runtime.py")
assert SPEC and SPEC.loader
runtime = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runtime)


def _fixture_root(tmp_path: Path) -> Path:
    root = tmp_path / "plugin root"
    (root / "scripts").mkdir(parents=True)
    (root / "extensions" / "banana" / "scripts").mkdir(parents=True)
    (root / ".claude-plugin").mkdir()
    (root / "requirements.txt").write_text("requests>=2\n", encoding="utf-8")
    (root / ".claude-plugin" / "plugin.json").write_text('{"version":"2.2.4"}\n', encoding="utf-8")
    (root / "scripts" / "render_page.py").write_text("print('ok')\n", encoding="utf-8")
    (root / "extensions" / "banana" / "scripts" / "generate.py").write_text("print('ok')\n", encoding="utf-8")
    return root


def test_dispatch_is_allowlisted_and_rejects_traversal(tmp_path: Path) -> None:
    root = _fixture_root(tmp_path)
    assert runtime._resolve_script(root, "render_page.py", None).name == "render_page.py"
    assert runtime._resolve_script(root, "generate.py", "banana").name == "generate.py"
    with pytest.raises(ValueError):
        runtime._resolve_script(root, "../render_page.py", None)
    with pytest.raises(ValueError):
        runtime._resolve_script(root, "runtime.py", None)
    with pytest.raises(ValueError):
        runtime._resolve_script(root, "generate.py", "../banana")


def test_manual_extension_fallback_stays_inside_installed_skill(tmp_path: Path) -> None:
    root = tmp_path / "skills" / "seo"
    scripts = tmp_path / "skills" / "seo-image-gen" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "generate.py").write_text("print('ok')\n", encoding="utf-8")
    assert runtime._resolve_script(root, "generate.py", "banana") == (
        scripts / "generate.py"
    ).resolve()


def test_status_uses_plugin_data_and_hash_marker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _fixture_root(tmp_path)
    data = tmp_path / "claude-seo-persistent data"
    python = data / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(data))
    expected = runtime._expected(root)
    (data / "runtime-state.json").write_text(json.dumps({**expected, "browser_ready": True}), encoding="utf-8")
    status = runtime._status(root)
    assert status["ready"] is True
    assert status["mode"] == "plugin"
    (root / "requirements.txt").write_text("requests>=3\n", encoding="utf-8")
    assert runtime._status(root)["ready"] is False


def test_source_checkout_uses_repository_venv_without_plugin_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _fixture_root(tmp_path)
    (root / ".git").mkdir()
    monkeypatch.delenv("CLAUDE_PLUGIN_DATA", raising=False)
    monkeypatch.delenv("CLAUDE_PLUGIN_ROOT", raising=False)
    monkeypatch.delenv("CLAUDE_SEO_DATA_DIR", raising=False)
    data_dir, mode = runtime._data_dir(root)
    assert data_dir == root
    assert mode == "manual"


def _isolate_platform_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_PLUGIN_ROOT", raising=False)
    monkeypatch.delenv("CLAUDE_SEO_DATA_DIR", raising=False)
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("LOCALAPPDATA", str(home / "local"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / "share"))


def test_plugin_data_of_another_plugin_is_ignored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Claude Code gives each plugin ~/.claude/plugins/data/<name>-<marketplace>. A SessionStart
    # hook of another plugin can export its own directory to every shell of the session
    # (openai/codex-plugin-cc#562); the runtime must not install into that directory.
    _isolate_platform_data_dir(tmp_path, monkeypatch)
    foreign = tmp_path / "plugins" / "data" / "codex-openai-codex"
    foreign.mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(foreign))

    installed = _fixture_root(tmp_path)
    data_dir, mode = runtime._data_dir(installed)
    assert mode == "plugin-fallback"
    assert data_dir.name == "claude-seo"
    assert foreign.resolve() not in (data_dir, *data_dir.parents)

    (installed / ".git").mkdir()
    assert runtime._data_dir(installed) == (installed, "manual")


def test_plugin_data_scoped_to_this_plugin_is_used(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_platform_data_dir(tmp_path, monkeypatch)
    own = tmp_path / "plugins" / "data" / "claude-seo-agricidaniel-claude-seo"
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(own))
    root = _fixture_root(tmp_path)
    (root / ".git").mkdir()
    assert runtime._data_dir(root) == (own.resolve(), "plugin")


def test_doctor_json_omits_paths_and_environment_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _fixture_root(tmp_path)
    sensitive_path = tmp_path / "person-name" / "claude-seo-private"
    monkeypatch.setattr(runtime, "_root", lambda: root)
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(sensitive_path))
    rc = runtime.command_doctor(SimpleNamespace(json=True))
    output = capsys.readouterr().out
    payload = json.loads(output)
    assert rc == 3
    assert str(sensitive_path) not in output
    assert set(payload) == {
        "browser_ready", "mode", "plugin_version", "python_version", "ready", "reasons"
    }


def test_child_environment_forces_utf8_and_persistent_browser_path(tmp_path: Path) -> None:
    env = runtime._safe_env({"data_dir": tmp_path})
    assert env["PYTHONUTF8"] == "1"
    assert env["PYTHONIOENCODING"] == "utf-8"
    assert env["PLAYWRIGHT_BROWSERS_PATH"] == str(tmp_path / "ms-playwright")


def test_macos_child_environment_finds_homebrew_libraries(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A macOS-style directory, not tmp_path: on a Windows runner tmp_path holds
    # "C:", which the ":"-separated dyld list would split.
    brew = "/opt/fake-homebrew/lib"
    real_isdir = runtime.os.path.isdir
    monkeypatch.setattr(runtime.sys, "platform", "darwin")
    monkeypatch.setattr(runtime, "_HOMEBREW_LIB_DIRS", (brew,))
    monkeypatch.setattr(runtime.os.path, "isdir", lambda d: d == brew or real_isdir(d))
    monkeypatch.delenv("DYLD_FALLBACK_LIBRARY_PATH", raising=False)
    parts = runtime._safe_env({"data_dir": tmp_path})["DYLD_FALLBACK_LIBRARY_PATH"].split(":")
    assert parts[0] == brew
    # Setting the variable replaces dyld's default list, so the defaults stay.
    assert "/usr/lib" in parts and "/usr/local/lib" in parts

    monkeypatch.setenv("DYLD_FALLBACK_LIBRARY_PATH", "/custom/lib")
    env = runtime._safe_env({"data_dir": tmp_path})
    assert env["DYLD_FALLBACK_LIBRARY_PATH"] == f"{brew}:/custom/lib"

    monkeypatch.setenv("DYLD_FALLBACK_LIBRARY_PATH", f"/custom/lib:{brew}")
    env = runtime._safe_env({"data_dir": tmp_path})
    assert env["DYLD_FALLBACK_LIBRARY_PATH"] == f"/custom/lib:{brew}"


def test_child_environment_leaves_library_path_alone_off_macos(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(runtime.sys, "platform", "linux")
    monkeypatch.setattr(runtime, "_HOMEBREW_LIB_DIRS", (str(tmp_path),))
    monkeypatch.delenv("DYLD_FALLBACK_LIBRARY_PATH", raising=False)
    assert "DYLD_FALLBACK_LIBRARY_PATH" not in runtime._safe_env({"data_dir": tmp_path})


def test_configured_data_dir_rejects_filesystem_root_and_user_home(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError):
        runtime._configured_data_dir(str(Path(Path.cwd().anchor)))
    monkeypatch.setattr(runtime.Path, "home", classmethod(lambda cls: Path.cwd()))
    with pytest.raises(ValueError):
        runtime._configured_data_dir(str(Path.cwd()))


def test_version_only_change_does_not_stale_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _fixture_root(tmp_path)
    data = tmp_path / "claude-seo-data"
    python = data / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(data))
    expected = runtime._expected(root)
    expected["plugin_version"] = "2.2.2"
    (data / "runtime-state.json").write_text(json.dumps(expected), encoding="utf-8")
    assert runtime._status(root)["ready"] is True


def test_error_redaction_hides_credentials_and_tokens() -> None:
    text = (
        f"{Path.home()}/private user@example.test "
        "https://user:password@example.test/path?token=visible token=abc123 api_key: xyz"
    )
    redacted = runtime._redact(text)
    assert str(Path.home()) not in redacted
    assert "user@example.test" not in redacted
    assert "password@example" not in redacted
    assert "visible" not in redacted
    assert "abc123" not in redacted
    assert " xyz" not in redacted


def test_browser_marker_requires_browser_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _fixture_root(tmp_path)
    data = tmp_path / "claude-seo-data"
    python = data / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(data))
    expected = runtime._expected(root)
    (data / "runtime-state.json").write_text(
        json.dumps({**expected, "browser_ready": True}), encoding="utf-8"
    )
    assert runtime._status(root)["browser_ready"] is False
    (data / "ms-playwright" / "chromium-123").mkdir(parents=True)
    assert runtime._status(root)["browser_ready"] is True


def test_setup_restores_previous_environment_when_staged_swap_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _fixture_root(tmp_path)
    data = tmp_path / "claude-seo-data"
    final = data / ".venv"
    old_python = final / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    old_python.parent.mkdir(parents=True)
    old_python.write_text("old", encoding="utf-8")
    (final / "old-sentinel").write_text("keep", encoding="utf-8")
    data.mkdir(parents=True, exist_ok=True)
    (data / "runtime-state.json").write_text(
        json.dumps(runtime._expected(root)), encoding="utf-8"
    )
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(data))
    monkeypatch.setattr(runtime, "_root", lambda: root)

    def fake_checked(argv: list[str], *, env: dict[str, str], stage: str) -> subprocess.CompletedProcess[str]:
        if stage == "virtual environment creation":
            staged = Path(argv[-1])
            staged_python = runtime._venv_python(staged)
            staged_python.parent.mkdir(parents=True)
            staged_python.write_text("new", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, "", "")

    original_replace = Path.replace

    def fail_staged_replace(self: Path, target: Path) -> Path:
        if self.name.startswith(".venv.next-"):
            raise OSError("injected staged swap failure")
        return original_replace(self, target)

    monkeypatch.setattr(runtime, "_run_checked", fake_checked)
    monkeypatch.setattr(Path, "replace", fail_staged_replace)
    rc = runtime.command_setup(SimpleNamespace(skip_browser=True))
    assert rc == 1
    assert (final / "old-sentinel").read_text(encoding="utf-8") == "keep"
    assert not (data / ".venv.previous").exists()
    assert not (data / ".runtime-state.next").exists()


def _setup_with_previous_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path]:
    root = _fixture_root(tmp_path)
    data = tmp_path / "claude-seo-data"
    final = data / ".venv"
    old_python = final / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    old_python.parent.mkdir(parents=True)
    old_python.write_text("old", encoding="utf-8")
    (final / "old-sentinel").write_text("keep", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(data))
    monkeypatch.setattr(runtime, "_root", lambda: root)

    def fake_checked(argv: list[str], *, env: dict[str, str], stage: str) -> subprocess.CompletedProcess[str]:
        if stage == "virtual environment creation":
            staged_python = runtime._venv_python(Path(argv[-1]))
            staged_python.parent.mkdir(parents=True)
            staged_python.write_text("new", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(runtime, "_run_checked", fake_checked)
    monkeypatch.setattr(runtime.time, "sleep", lambda _seconds: None)
    return data, final


def test_setup_retries_venv_swaps_denied_while_windows_releases_handles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data, final = _setup_with_previous_environment(tmp_path, monkeypatch)
    original_replace = Path.replace
    denied: set[str] = set()

    def deny_first_venv_swap(self: Path, target: Path) -> Path:
        if self.name.startswith(".venv") and self.name not in denied:
            denied.add(self.name)
            raise PermissionError(5, "Access is denied")
        return original_replace(self, target)

    monkeypatch.setattr(Path, "replace", deny_first_venv_swap)
    rc = runtime.command_setup(SimpleNamespace(skip_browser=True))
    assert rc == 0
    assert len(denied) == 2
    assert runtime._venv_python(final).read_text(encoding="utf-8") == "new"
    assert not (data / ".venv.previous").exists()


def test_setup_rollback_retries_a_denied_restore_of_the_previous_venv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data, final = _setup_with_previous_environment(tmp_path, monkeypatch)
    original_replace = Path.replace
    restore_denied = False

    def fail_staged_then_deny_restore(self: Path, target: Path) -> Path:
        nonlocal restore_denied
        if self.name.startswith(".venv.next-"):
            raise OSError("injected staged swap failure")
        if self.name == ".venv.previous" and not restore_denied:
            restore_denied = True
            raise PermissionError(5, "Access is denied")
        return original_replace(self, target)

    monkeypatch.setattr(Path, "replace", fail_staged_then_deny_restore)
    rc = runtime.command_setup(SimpleNamespace(skip_browser=True))
    assert rc == 1
    assert restore_denied
    assert (final / "old-sentinel").read_text(encoding="utf-8") == "keep"
    assert not (data / ".venv.previous").exists()


def test_run_propagates_child_signal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _fixture_root(tmp_path)
    managed_python = tmp_path / "python"
    managed_python.write_text("", encoding="utf-8")
    status = {
        "ready": True,
        "python_path": managed_python,
        "data_dir": tmp_path,
    }
    delivered: list[tuple[int, int]] = []
    monkeypatch.setattr(runtime, "_root", lambda: root)
    monkeypatch.setattr(runtime, "_status", lambda _: status)
    monkeypatch.setattr(
        runtime.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], -signal.SIGTERM),
    )
    monkeypatch.setattr(runtime.os, "kill", lambda pid, sig: delivered.append((pid, sig)))
    rc = runtime.command_run(
        SimpleNamespace(script="render_page.py", extension=None, script_args=[])
    )
    assert rc == 128 + signal.SIGTERM
    assert delivered == [(os.getpid(), signal.SIGTERM)]


# Scripts run without an --extension flag are dispatched straight from the
# core scripts/ directory, so they must be listed in ALLOWED_CORE_SCRIPTS or
# `claude-seo run` refuses them at runtime, even though the SKILL.md/agent
# instructions look correct. This regression was caught by hand for
# keywordseverywhere_api.py (SKILL.md wired it up, ALLOWED_CORE_SCRIPTS did
# not list it) -- this test makes sure the next one doesn't ship silently.
_RUN_INVOCATION = re.compile(r'run\s+([A-Za-z0-9_]+\.py)(?!["\']?\s*--extension)')
_EXTENSION_FLAG = re.compile(r'run\s+[A-Za-z0-9_]+\.py[^\n]*--extension\b')


def _instruction_files() -> list[Path]:
    files: list[Path] = []
    for pattern in ("skills/**/SKILL.md", "agents/*.md"):
        files.extend(sorted(ROOT.glob(pattern)))
    return files


def test_every_skill_invoked_script_is_runtime_allowlisted() -> None:
    missing: list[str] = []
    for path in _instruction_files():
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT).as_posix()
        for line in text.splitlines():
            if _EXTENSION_FLAG.search(line):
                # Extension scripts are dispatched via extensions/<name>/scripts/
                # and are not, and should not be, in ALLOWED_CORE_SCRIPTS.
                continue
            for match in _RUN_INVOCATION.finditer(line):
                script = match.group(1)
                if script not in runtime.ALLOWED_CORE_SCRIPTS:
                    missing.append(f"{rel}: {script}")
    assert not missing, (
        "scripts invoked from SKILL.md/agent instructions but missing from "
        "ALLOWED_CORE_SCRIPTS in scripts/runtime.py (claude-seo run would "
        "refuse them): " + "; ".join(missing)
    )

def test_failed_stage_reports_child_diagnostics(monkeypatch: pytest.MonkeyPatch) -> None:
    stderr = "\n".join(
        [
            "Looking in links: /tmp/tmp8b58vt29",
            "ERROR: Could not install packages due to an OSError: [WinError 206] "
            "Der Dateiname oder die Erweiterung ist zu lang",
            "",
        ]
    )
    monkeypatch.setattr(
        runtime.subprocess,
        "run",
        lambda argv, **kwargs: subprocess.CompletedProcess(argv, 1, "", stderr),
    )
    with pytest.raises(RuntimeError) as excinfo:
        runtime._run_checked(["python", "-m", "venv", "x"], env={}, stage="virtual environment creation")
    message = str(excinfo.value)
    assert message.startswith("virtual environment creation failed with exit code 1")
    assert "[WinError 206]" in message


def test_failed_stage_falls_back_to_stdout_and_bounds_the_tail(monkeypatch: pytest.MonkeyPatch) -> None:
    stdout = "\n".join(f"line {index}" for index in range(40))
    monkeypatch.setattr(
        runtime.subprocess,
        "run",
        lambda argv, **kwargs: subprocess.CompletedProcess(argv, 2, stdout, ""),
    )
    with pytest.raises(RuntimeError) as excinfo:
        runtime._run_checked(["pip"], env={}, stage="dependency installation")
    message = str(excinfo.value)
    assert "line 39" in message
    assert "line 10" in message
    assert "line 9" not in message


def test_successful_stage_returns_the_completed_process(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        runtime.subprocess,
        "run",
        lambda argv, **kwargs: subprocess.CompletedProcess(argv, 0, "ok", "warning noise"),
    )
    assert runtime._run_checked(["pip"], env={}, stage="dependency installation").stdout == "ok"


def test_redaction_covers_repr_quoted_home(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runtime.Path, "home", classmethod(lambda cls: Path(r"C:\Users\someone")))
    quoted = repr(r"C:\Users\someone\.claude\skills\seo\.venv.next-1\Scripts\python.exe")
    nested = repr(f"sys.path = [{quoted}]")
    redacted = runtime._redact(
        f"Command '[{quoted}, '-c', {nested}]' returned non-zero exit status 1.\n"
        "Looking in links: c:\\users\\someone\\AppData\\Local\\Temp\\tmp1"
    )
    assert "someone" not in redacted
    assert redacted.count("<home>") == 3


def test_browser_setup_warning_is_redacted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # _run_checked now embeds the child's own stderr tail (#300), so a failed
    # Chromium install can carry the home directory (playwright's cache path,
    # a download URL, ...). That message is printed as a non-fatal warning
    # rather than routed through the fatal-error handler, so it must be
    # redacted at its own print site instead of relying on the one at the
    # bottom of command_setup.
    root = _fixture_root(tmp_path)
    data = tmp_path / "claude-seo-data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "runtime-state.json").write_text(
        json.dumps(runtime._expected(root)), encoding="utf-8"
    )
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(data))
    monkeypatch.setattr(runtime, "_root", lambda: root)
    fake_home = tmp_path / "home" / "someone"
    monkeypatch.setattr(runtime.Path, "home", classmethod(lambda cls: fake_home))

    def fake_checked(argv: list[str], *, env: dict[str, str], stage: str) -> subprocess.CompletedProcess[str]:
        if stage == "virtual environment creation":
            staged = Path(argv[-1])
            staged_python = runtime._venv_python(staged)
            staged_python.parent.mkdir(parents=True)
            staged_python.write_text("new", encoding="utf-8")
        if stage == "Chromium installation":
            raise RuntimeError(
                "Chromium installation failed with exit code 1\n"
                f"  Failed to download to {fake_home}/.cache/ms-playwright/chromium"
            )
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(runtime, "_run_checked", fake_checked)
    rc = runtime.command_setup(SimpleNamespace(skip_browser=False))
    assert rc == 10
    captured = capsys.readouterr()
    assert str(fake_home) not in captured.err
    assert "<home>" in captured.err


# Issue #578: a runtime that an older claude-seo installed into another plugin's
# CLAUDE_PLUGIN_DATA is reported on stderr and never touched.


def _foreign_with_old_runtime(tmp_path: Path, root: Path) -> Path:
    foreign = tmp_path / "home" / ".claude" / "plugins" / "data" / "codex-openai-codex"
    python = foreign / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    python.parent.mkdir(parents=True)
    python.write_text("old", encoding="utf-8")
    (foreign / "ms-playwright" / "chromium-1200").mkdir(parents=True)
    (foreign / "runtime-state.json").write_text(
        json.dumps({**runtime._expected(root), "browser_ready": True}), encoding="utf-8"
    )
    (foreign / "codex-own-state.json").write_text("{}", encoding="utf-8")
    return foreign


def _tree_snapshot(directory: Path) -> dict[str, tuple[bool, bytes, int]]:
    snapshot = {".": (True, b"", directory.stat().st_mtime_ns)}
    for path in sorted(directory.rglob("*")):
        stat = path.stat()
        content = path.read_bytes() if path.is_file() else b""
        snapshot[path.relative_to(directory).as_posix()] = (path.is_dir(), content, stat.st_mtime_ns)
    return snapshot


def _foreign_case(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, footprint: bool = True
) -> tuple[Path, Path]:
    _isolate_platform_data_dir(tmp_path, monkeypatch)
    root = _fixture_root(tmp_path)
    monkeypatch.setattr(runtime, "_root", lambda: root)
    if footprint:
        foreign = _foreign_with_old_runtime(tmp_path, root)
    else:
        foreign = tmp_path / "home" / ".claude" / "plugins" / "data" / "codex-openai-codex"
        (foreign / ".venv" / "bin").mkdir(parents=True)
        (foreign / "ms-playwright").mkdir()
        (foreign / "runtime-state.json").write_text('{"session": "codex"}', encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(foreign))
    return root, foreign


def test_doctor_reports_leftover_runtime_in_foreign_plugin_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _root, foreign = _foreign_case(tmp_path, monkeypatch)
    before = _tree_snapshot(foreign)
    rc = runtime.command_doctor(SimpleNamespace(json=True))
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert rc == 3
    assert payload["leftover_runtime"] is True
    assert str(foreign) not in captured.out
    notice = [line for line in captured.err.splitlines() if line.strip()]
    assert len(notice) == 1
    assert "~/.claude/plugins/data/codex-openai-codex" in notice[0].replace("\\", "/")
    assert ".venv, ms-playwright, runtime-state.json" in notice[0]
    assert "codex-own-state.json" not in notice[0]
    assert _tree_snapshot(foreign) == before


def test_no_leftover_notice_without_claude_seo_footprint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # A bare .venv, a browser folder and an unrelated runtime-state.json are not enough.
    _foreign_case(tmp_path, monkeypatch, footprint=False)
    runtime.command_doctor(SimpleNamespace(json=True))
    captured = capsys.readouterr()
    assert "leftover_runtime" not in json.loads(captured.out)
    assert captured.err == ""


@pytest.mark.parametrize(
    "change",
    [
        {"requirements_sha256": "abc"},
        {"requirements_sha256": "A" * 64},
        {"python": "3"},
        {"python": 3.12},
        {"python": None},
        {"runtime_schema": "1"},
    ],
)
def test_leftover_footprint_needs_every_state_field_in_setup_form(tmp_path: Path, change: dict[str, Any]) -> None:
    root = _fixture_root(tmp_path)
    state = tmp_path / "runtime-state.json"
    good = runtime._expected(root)
    state.write_text(json.dumps(good), encoding="utf-8")
    assert runtime._looks_like_runtime_state(state)
    state.write_text(json.dumps({**good, "requirements_sha256": "missing"}), encoding="utf-8")
    assert runtime._looks_like_runtime_state(state)
    state.write_text(json.dumps({**good, **change}), encoding="utf-8")
    assert not runtime._looks_like_runtime_state(state)
    state.write_text(json.dumps({k: v for k, v in good.items() if k != "python"}), encoding="utf-8")
    assert not runtime._looks_like_runtime_state(state)


def test_no_leftover_notice_for_own_or_configured_data_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root, foreign = _foreign_case(tmp_path, monkeypatch)
    # CLAUDE_SEO_DATA_DIR pointing at the same directory means it is in use.
    monkeypatch.setenv("CLAUDE_SEO_DATA_DIR", str(foreign))
    runtime.command_doctor(SimpleNamespace(json=True))
    captured = capsys.readouterr()
    assert "leftover_runtime" not in json.loads(captured.out)
    assert captured.err == ""
    monkeypatch.delenv("CLAUDE_SEO_DATA_DIR")
    own = tmp_path / "plugins" / "data" / "claude-seo-agricidaniel-claude-seo"
    own.mkdir(parents=True)
    (own / "runtime-state.json").write_text(json.dumps(runtime._expected(root)), encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(own))
    runtime.command_doctor(SimpleNamespace(json=True))
    assert capsys.readouterr().err == ""


def test_run_reports_leftover_runtime_only_when_setup_is_required(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _root, foreign = _foreign_case(tmp_path, monkeypatch)
    before = _tree_snapshot(foreign)
    rc = runtime.command_run(SimpleNamespace(script="render_page.py", extension=None, script_args=[]))
    captured = capsys.readouterr()
    assert rc == 3
    assert captured.out == ""
    assert "runtime left by an older Claude SEO" in captured.err
    assert _tree_snapshot(foreign) == before

    # A ready runtime runs scripts quietly: no notice on every call.
    real_status = runtime._status
    monkeypatch.setattr(runtime, "_status", lambda root: {**real_status(root), "ready": True})
    monkeypatch.setattr(
        runtime.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", "")
    )
    assert runtime.command_run(SimpleNamespace(script="render_page.py", extension=None, script_args=[])) == 0
    assert capsys.readouterr().err == ""


def test_setup_reports_leftover_runtime_and_installs_elsewhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root, foreign = _foreign_case(tmp_path, monkeypatch)
    before = _tree_snapshot(foreign)

    def fake_checked(argv: list[str], *, env: dict[str, str], stage: str) -> subprocess.CompletedProcess[str]:
        if stage == "virtual environment creation":
            staged_python = runtime._venv_python(Path(argv[-1]))
            staged_python.parent.mkdir(parents=True)
            staged_python.write_text("new", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(runtime, "_run_checked", fake_checked)
    rc = runtime.command_setup(SimpleNamespace(skip_browser=True))
    captured = capsys.readouterr()
    assert rc == 0
    assert captured.err.count("runtime left by an older Claude SEO") == 1
    assert _tree_snapshot(foreign) == before
    # Installed in claude-seo's own platform data directory, never in the foreign one.
    data_dir, mode = runtime._data_dir(root)
    assert mode == "plugin-fallback"
    assert data_dir.is_relative_to((tmp_path / "home").resolve())
    assert (data_dir / "runtime-state.json").is_file()


def test_doctor_json_stdout_stays_clean_with_leftover_runtime(tmp_path: Path) -> None:
    # End to end through the real entry point: the notice goes to stderr only.
    foreign = _foreign_with_old_runtime(tmp_path, ROOT)
    home = tmp_path / "home"
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"CLAUDE_PLUGIN_ROOT", "CLAUDE_SEO_DATA_DIR"}
    }
    env.update(
        CLAUDE_PLUGIN_DATA=str(foreign), HOME=str(home), USERPROFILE=str(home),
        XDG_DATA_HOME=str(home / "share"), LOCALAPPDATA=str(home / "local"),
    )
    before = _tree_snapshot(foreign)
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "runtime.py"), "doctor", "--json"],
        env=env, capture_output=True, text=True, encoding="utf-8", check=False,
    )
    payload = json.loads(result.stdout)
    assert payload["leftover_runtime"] is True
    assert "runtime left by an older Claude SEO" in result.stderr
    assert _tree_snapshot(foreign) == before
