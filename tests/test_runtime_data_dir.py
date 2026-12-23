"""Where the runtime lives, and who may write there (#558, #578, #604).

Another plugin can export CLAUDE_PLUGIN_DATA into every shell of a session.
The Codex plugin does, and setup then built its environment in that plugin's
folder. These tests also cover the setup lock and the choice of interpreter.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("claude_seo_runtime_data", ROOT / "scripts/runtime.py")
assert SPEC and SPEC.loader
runtime = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runtime)

FOREIGN = "codex-openai-codex"


@pytest.fixture()
def plugin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An installed plugin and a throwaway home; returns the plugin root."""
    root = tmp_path / "cache" / "claude-seo"
    (root / "scripts").mkdir(parents=True)
    (root / ".claude-plugin").mkdir()
    (root / ".claude-plugin" / "plugin.json").write_text('{"version": "3.0.0"}', encoding="utf-8")
    (root / "requirements.txt").write_text("requests>=2\n", encoding="utf-8")
    (root / "scripts" / "render_page.py").write_text("print('ok')\n", encoding="utf-8")
    home = tmp_path / "home"
    home.mkdir()
    for name in ("CLAUDE_PLUGIN_DATA", "CLAUDE_PLUGIN_ROOT", "CLAUDE_SEO_DATA_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / "share"))
    monkeypatch.setenv("LOCALAPPDATA", str(home / "share"))
    monkeypatch.setattr(runtime, "_root", lambda: root)
    return root


def _tree(folder: Path) -> dict[str, bytes | None]:
    return {
        str(p.relative_to(folder)): p.read_bytes() if p.is_file() else None
        for p in sorted(folder.rglob("*"))
    }


def _leave_runtime(folder: Path, root: Path) -> None:
    """What an older setup left in another plugin's folder, beside its files."""
    (folder / ".venv" / "bin").mkdir(parents=True)
    (folder / ".venv" / "bin" / "marker").write_text("venv\n", encoding="utf-8")
    (folder / "ms-playwright" / "chromium-1").mkdir(parents=True)
    (folder / "runtime-state.json").write_text(json.dumps(runtime._expected(root)), encoding="utf-8")
    (folder / "state").mkdir()
    (folder / "state" / "jobs.json").write_text("{}\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("name", "ours"),
    [
        ("claude-seo", True),
        ("claude-seo-inline", True),
        ("claude-seo-agricidaniel-claude-seo", True),
        ("claude-seo-some-fork-marketplace", True),
        # Names seen on a real machine, and near misses.
        (FOREIGN, False),
        ("codex-inline", False),
        ("claude-obsidian-agricidaniel-claude-obsidian", False),
        ("banana-claude-banana-claude-marketplace", False),
        ("claude-seoul-inline", False),
        ("my-claude-seo-inline", False),
        ("claude", False),
    ],
)
def test_known_plugin_data_folder_names(
    plugin: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, ours: bool
) -> None:
    folder = tmp_path / "plugins" / "data" / name
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(folder))
    data_dir, mode = runtime._data_dir(plugin)
    if ours:
        assert (data_dir, mode) == (folder.resolve(), "plugin")
    else:
        assert mode == "plugin-fallback"
        assert name not in data_dir.parts
        assert data_dir.name == "claude-seo"


def test_own_folder_kept_on_another_disk_through_a_symlink(
    plugin: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    big_disk = tmp_path / "big-disk"
    big_disk.mkdir()
    link = tmp_path / "claude-seo-inline"
    try:
        link.symlink_to(big_disk, target_is_directory=True)
    except OSError:
        pytest.skip("this system does not allow symlinks")
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(link))
    assert runtime._data_dir(plugin) == (big_disk.resolve(), "plugin")


@pytest.mark.parametrize("variable", ["CLAUDE_PLUGIN_DATA", "CLAUDE_PLUGIN_ROOT"])
def test_foreign_variable_does_not_turn_a_manual_install_into_a_plugin(
    plugin: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, variable: str
) -> None:
    shutil.rmtree(plugin / ".claude-plugin")
    monkeypatch.setenv(variable, str(tmp_path / FOREIGN))
    assert runtime._is_plugin(plugin) is False
    assert runtime._data_dir(plugin) == (plugin, "manual")
    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(plugin))
    assert runtime._is_plugin(plugin) is True


def test_doctor_reports_a_leftover_runtime_and_deletes_nothing(
    plugin: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    foreign = Path.home() / ".claude" / "plugins" / "data" / FOREIGN
    _leave_runtime(foreign, plugin)
    before = _tree(foreign)
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(foreign))

    assert runtime.command_doctor(SimpleNamespace(json=True)) == 3
    out, err = capsys.readouterr()
    payload = json.loads(out)
    assert payload["leftover_runtime"] is True
    assert payload["mode"] == "plugin-fallback"
    assert err.count("CLAUDE_PLUGIN_DATA names another plugin's folder") == 1
    for item in (".venv", "ms-playwright", "runtime-state.json"):
        assert f"~/.claude/plugins/data/{FOREIGN}/{item}\n" in err
    assert "jobs.json" not in err and f"{FOREIGN}/state" not in err
    assert str(Path.home()) not in out + err
    assert _tree(foreign) == before


def test_blocked_run_reports_and_a_working_run_stays_quiet(
    plugin: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    foreign = Path.home() / FOREIGN
    _leave_runtime(foreign, plugin)
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(foreign))
    args = SimpleNamespace(script="render_page.py", extension=None, script_args=[])
    assert runtime.command_run(args) == 3
    err = capsys.readouterr().err
    assert "left its runtime in" in err and "/seo setup" in err

    data_dir, _mode = runtime._data_dir(plugin)
    python = runtime._venv_python(data_dir / ".venv")
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    (data_dir / "runtime-state.json").write_text(json.dumps(runtime._expected(plugin)), encoding="utf-8")
    monkeypatch.setattr(runtime.subprocess, "run", lambda argv, **_kw: subprocess.CompletedProcess(argv, 0))
    assert runtime.command_run(args) == 0
    assert capsys.readouterr().err == ""


def test_another_plugins_own_files_are_not_called_a_leftover(
    plugin: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    foreign = Path.home() / FOREIGN
    (foreign / ".venv").mkdir(parents=True)
    (foreign / "runtime-state.json").write_text('{"jobs": 1}', encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(foreign))
    runtime.command_doctor(SimpleNamespace(json=True))
    out, err = capsys.readouterr()
    assert json.loads(out)["leftover_runtime"] is False
    assert "left its runtime" not in err


def _fake_stages(monkeypatch: pytest.MonkeyPatch, fail_at: str | None = None) -> list[str]:
    stages: list[str] = []

    def fake(argv: list[str], *, env: dict[str, str], stage: str) -> subprocess.CompletedProcess[str]:
        stages.append(stage)
        if stage == fail_at:
            raise RuntimeError(f"{stage} failed")
        if stage == "virtual environment creation":
            python = runtime._venv_python(Path(argv[-1]))
            python.parent.mkdir(parents=True)
            python.write_text("new", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(runtime, "_run_checked", fake)
    return stages


def test_setup_writes_nothing_into_the_foreign_folder(
    plugin: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    foreign = Path.home() / FOREIGN
    _leave_runtime(foreign, plugin)
    before = _tree(foreign)
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(foreign))
    _fake_stages(monkeypatch)
    assert runtime.command_setup(SimpleNamespace(skip_browser=True)) == 0
    assert _tree(foreign) == before
    data_dir, _mode = runtime._data_dir(plugin)
    assert runtime._venv_python(data_dir / ".venv").is_file()
    assert "left its runtime in" in capsys.readouterr().err


def test_refused_second_setup_touches_nothing(plugin: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir, _mode = runtime._data_dir(plugin)
    (data_dir / ".venv.previous").mkdir(parents=True)
    (data_dir / ".venv.previous" / "marker").write_text("active setup\n", encoding="utf-8")
    (data_dir / f".venv.next-{os.getpid()}").mkdir()
    (data_dir / ".runtime-state.next").write_text("{}", encoding="utf-8")
    stages = _fake_stages(monkeypatch)
    with runtime.SetupLock(data_dir / ".setup.lock"):
        before = _tree(data_dir)
        assert runtime.command_setup(SimpleNamespace(skip_browser=True)) == 1
        assert _tree(data_dir) == before
    assert stages == []


@pytest.mark.parametrize("error", [OSError("injected"), KeyboardInterrupt()])
def test_lock_is_held_until_rollback_and_cleanup_are_done(
    plugin: Path, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    data_dir, _mode = runtime._data_dir(plugin)
    lock = data_dir / ".setup.lock"
    old = data_dir / ".venv" / "old-sentinel"
    old.parent.mkdir(parents=True)
    old.write_text("keep", encoding="utf-8")
    _fake_stages(monkeypatch)
    locked: dict[str, bool] = {}
    real_replace, real_rmtree = Path.replace, shutil.rmtree

    def replace(self: Path, target: Path) -> Path:
        if self.name.startswith(".venv.next-"):
            raise error
        if self.name == ".venv.previous":
            locked["restore"] = lock.exists()
        return real_replace(self, target)

    def rmtree(path: Path, *args: object, **kwargs: object) -> None:
        if Path(path).name.startswith(".venv.next-"):
            locked["cleanup"] = lock.exists()
        real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(Path, "replace", replace)
    monkeypatch.setattr(runtime.shutil, "rmtree", rmtree)
    if isinstance(error, KeyboardInterrupt):
        with pytest.raises(KeyboardInterrupt):
            runtime.command_setup(SimpleNamespace(skip_browser=True))
    else:
        assert runtime.command_setup(SimpleNamespace(skip_browser=True)) == 1
    assert locked == {"restore": True, "cleanup": True}
    assert old.read_text(encoding="utf-8") == "keep"
    assert sorted(p.name for p in data_dir.iterdir()) == [".venv"]


def test_a_setup_that_lost_a_stale_lock_does_not_remove_the_new_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The clock of Windows can stand still for 16 ms, so the time does not tell two locks apart.
    now = time.time_ns()
    monkeypatch.setattr(runtime.time, "time_ns", lambda: now)
    path = tmp_path / ".setup.lock"
    slow = runtime.SetupLock(path).__enter__()
    os.utime(path, (1, 1))
    with runtime.SetupLock(path) as second:
        slow.__exit__(None, None, None)
        assert path.read_text(encoding="utf-8") == second.token
    assert not path.exists()


def test_venv_falls_back_to_the_resolved_interpreter(
    plugin: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A uv link makes a venv whose Python cannot find its standard library."""
    monkeypatch.setattr(runtime, "_interpreter_candidates", lambda: ["/link/python3.13", "/real/python3.13"])
    used: list[str] = []

    def fake(argv: list[str], *, env: dict[str, str], stage: str) -> subprocess.CompletedProcess[str]:
        if stage == "virtual environment creation":
            used.append(argv[0])
        elif used[-1].startswith("/link"):
            raise RuntimeError("No module named 'encodings'")
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(runtime, "_run_checked", fake)
    staged = tmp_path / "staged"
    assert runtime._create_venv(staged, {}) == runtime._venv_python(staged)
    assert used == ["/link/python3.13", "/real/python3.13"]

    monkeypatch.setattr(runtime, "_interpreter_candidates", lambda: ["/link/python3.13"])
    with pytest.raises(RuntimeError, match="encodings(.|\n)*CLAUDE_SEO_PYTHON"):
        runtime._create_venv(staged, {})


@pytest.mark.skipif(os.name != "posix", reason="uv links its interpreters this way on macOS and Linux")
def test_a_linked_interpreter_builds_an_environment_that_starts(tmp_path: Path) -> None:
    """End to end with a link like uv's, from outside and from inside a venv.

    Whether the plain link fails depends on the Python build; the environment
    must start either way.
    """
    link = tmp_path / "bin" / f"python3.{sys.version_info.minor}"
    link.parent.mkdir()
    link.symlink_to(os.path.realpath(getattr(sys, "_base_executable", sys.executable)))
    code = (
        "import os, sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import runtime; "
        "print(runtime._create_venv(Path(sys.argv[2]), dict(os.environ)))"
    )
    interpreter = str(link)
    for name in ("first", "nested"):
        built = subprocess.run(
            [interpreter, "-B", "-c", code, str(ROOT / "scripts"), str(tmp_path / name)],
            capture_output=True, text=True, timeout=120,
        )
        assert built.returncode == 0, built.stderr
        interpreter = built.stdout.strip()
        started = subprocess.run([interpreter, "-c", "print('ok')"], capture_output=True, text=True, timeout=60)
        assert started.stdout.strip() == "ok", started.stderr


def test_help_documents_the_exit_codes(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as done:
        runtime.main(["--help"])
    assert done.value.code == 0
    text = " ".join(capsys.readouterr().out.split())
    for code in ("0 success", "1 setup failed", "2 usage error", "3 setup required", "10 setup finished"):
        assert code in text
