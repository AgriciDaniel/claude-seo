"""setup_key.py: stores the image API key and retires our old MCP server.

Releases up to v3.0.0 registered @ycse/nanobanana-mcp, which can only call
models that Google shut down. The replacement keeps the user's key, removes
only the entry our installer wrote, and never truncates a shared config file.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import stat
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "extensions/banana/scripts/setup_key.py"
OURS = {"command": "npx", "args": ["-y", "@ycse/nanobanana-mcp@1.1.1"], "env": {"GOOGLE_AI_API_KEY": "old-key"}}


@pytest.fixture()
def banana(tmp_path, monkeypatch):
    """The module, loaded with an isolated home (its paths are fixed at import)."""
    for name in ("GOOGLE_AI_API_KEY", "GOOGLE_API_KEY", "CLAUDE_SEO_PROFILE_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    spec = importlib.util.spec_from_file_location("banana_setup_key", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(module, monkeypatch, *args, stdin=""):
    monkeypatch.setattr(sys, "argv", ["setup_key.py", *args])
    monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
    return module.main()


def _config(home: Path) -> Path:
    return home / ".config" / "claude-seo" / "banana.json"


def _write(path: Path, data) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data)
    path.write_text(text, encoding="utf-8")
    return text


def test_key_from_stdin_is_stored_literally_and_privately(banana, tmp_path, monkeypatch, capsys):
    key = "x'''; open('PWNED', 'w'); y='''"
    assert _run(banana, monkeypatch, "--key-stdin", stdin=key + "\n") == 0
    assert banana.stored_key() == key
    assert key not in capsys.readouterr().out
    if os.name == "posix":
        assert stat.S_IMODE(_config(tmp_path).stat().st_mode) == 0o600
    assert [p.name for p in _config(tmp_path).parent.iterdir()] == ["banana.json"]


def test_an_empty_key_and_a_missing_terminal_change_nothing(banana, tmp_path, monkeypatch):
    assert _run(banana, monkeypatch, "--key-stdin", stdin="\n") == 1
    assert _run(banana, monkeypatch) == 1
    assert not _config(tmp_path).exists()


def test_a_person_types_the_key_without_echo(banana, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["setup_key.py"])
    monkeypatch.setattr(sys, "stdin", type("Tty", (io.StringIO,), {"isatty": lambda self: True})())
    monkeypatch.setattr(banana.getpass, "getpass", lambda prompt="": "typed-key")
    assert banana.main() == 0
    assert banana.stored_key() == "typed-key"
    assert "typed-key" not in capsys.readouterr().out


def test_the_profile_folder_is_used(banana, tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_SEO_PROFILE_DIR", str(tmp_path / "client"))
    assert _run(banana, monkeypatch, "--key-stdin", stdin="k") == 0
    assert (tmp_path / "client" / "banana.json").is_file()


@pytest.mark.parametrize("name", [".claude.json", ".claude/settings.json"])
@pytest.mark.parametrize("package", ["@ycse/nanobanana-mcp", "@ycse/nanobanana-mcp@latest", "@ycse/nanobanana-mcp@1.1.1"])
def test_migrate_moves_the_key_and_keeps_everything_else(banana, tmp_path, monkeypatch, name, package):
    other = {"command": "x"}
    entry = {**OURS, "args": ["-y", package]}
    _write(tmp_path / name, {"note": "caf\u00e9", "mcpServers": {"other": other, "nanobanana-mcp": entry}})
    assert _run(banana, monkeypatch, "--migrate") == 0
    assert banana.stored_key() == "old-key"
    assert json.loads((tmp_path / name).read_text(encoding="utf-8")) == {"note": "caf\u00e9", "mcpServers": {"other": other}}
    # A second run has nothing to do.
    before = (tmp_path / name).read_bytes()
    assert _run(banana, monkeypatch, "--migrate") == 0
    assert (tmp_path / name).read_bytes() == before


@pytest.mark.parametrize("entry", [
    {**OURS, "args": ["-y", "@someone/nanobanana-mcp"]},
    {**OURS, "args": ["-y", "@ycse/nanobanana-mcp-fork"]},
    {**OURS, "args": ["-y", "@ycse/nanobanana-mcp", "--verbose"]},
    {**OURS, "command": "node"},
    {**OURS, "type": "stdio"},
    {**OURS, "env": {"GOOGLE_AI_API_KEY": "k", "MY_SETTING": "1"}},
    {"url": "https://example.com/mcp"},
])
def test_a_server_we_did_not_write_stays(banana, tmp_path, monkeypatch, capsys, entry):
    text = _write(tmp_path / ".claude.json", {"mcpServers": {"nanobanana-mcp": entry}})
    assert _run(banana, monkeypatch, "--migrate") == 0
    assert (tmp_path / ".claude.json").read_text(encoding="utf-8") == text
    assert "Left in place" in capsys.readouterr().out
    assert not _config(tmp_path).exists()


def test_two_different_keys_are_both_kept(banana, tmp_path, monkeypatch, capsys):
    _write(_config(tmp_path), {"GOOGLE_AI_API_KEY": "new-key"})
    text = _write(tmp_path / ".claude.json", {"mcpServers": {"nanobanana-mcp": OURS}})
    assert _run(banana, monkeypatch, "--migrate") == 0
    assert banana.stored_key() == "new-key"
    assert (tmp_path / ".claude.json").read_text(encoding="utf-8") == text
    out = capsys.readouterr().out
    assert "different API key" in out and "new-key" not in out and "old-key" not in out


@pytest.mark.parametrize("target, args", [
    (".claude.json", ["--migrate"]),
    (".config/claude-seo/banana.json", ["--key-stdin"]),
])
def test_an_unreadable_config_is_never_overwritten(banana, tmp_path, monkeypatch, capsys, target, args):
    text = _write(tmp_path / target, '{"mcpServers": {"mine": {}}, oops')
    assert _run(banana, monkeypatch, *args, stdin="k") == 1
    assert (tmp_path / target).read_text(encoding="utf-8") == text
    assert "Nothing was changed" in capsys.readouterr().err


def test_a_failed_write_leaves_the_original_and_no_temp_file(banana, tmp_path):
    path = tmp_path / ".claude.json"
    text = _write(path, {"keep": "value"})
    with pytest.raises(TypeError):
        banana._write_object(path, {"bad": object()})
    assert path.read_text(encoding="utf-8") == text
    assert [p.name for p in tmp_path.iterdir()] == [".claude.json"]


@pytest.mark.skipif(os.name != "posix", reason="symlinks need extra rights on Windows")
def test_a_linked_config_stays_a_link(banana, tmp_path, monkeypatch):
    _write(tmp_path / "dotfiles" / "claude.json", {"mcpServers": {"nanobanana-mcp": OURS}})
    (tmp_path / ".claude.json").symlink_to(tmp_path / "dotfiles" / "claude.json")
    assert _run(banana, monkeypatch, "--migrate") == 0
    assert (tmp_path / ".claude.json").is_symlink()
    assert json.loads((tmp_path / "dotfiles" / "claude.json").read_text(encoding="utf-8")) == {}
