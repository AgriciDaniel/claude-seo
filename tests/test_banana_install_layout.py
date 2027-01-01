"""The banana extension: one skill text, real scripts, and safe installers.

The installers run for real against a throwaway HOME. They must keep the
user's API key and other MCP servers, replace what older releases installed,
and leave a user's own files alone.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "seo-image-gen"
EXTENSION = ROOT / "extensions" / "banana"
BASH = shutil.which("bash")
needs_bash = pytest.mark.skipif(sys.platform == "win32" or BASH is None, reason="needs a POSIX bash")
OLD_SERVER = {"command": "npx", "args": ["-y", "@ycse/nanobanana-mcp@1.1.1"], "env": {"GOOGLE_AI_API_KEY": "old-key"}}
OLD_SKILL = "---\nname: seo-image-gen\n---\nGenerate images\nvia the banana Creative Director pipeline. Maps\n"
# Relative to the skill folder: (folder, file)
DEAD_FILES = (("scripts", "setup_mcp.py"), ("scripts", "validate_setup.py"), ("references", "mcp-tools.md"))
OLD_AGENT = "---\nname: seo-image-gen\n---\nMatch existing claude-seo patterns:\n"


def _docs() -> list[Path]:
    return [SKILL / "SKILL.md", *(SKILL / "references").glob("*.md"), ROOT / "agents/seo-image-gen.md",
            EXTENSION / "README.md", *(EXTENSION / "docs").glob("*.md")]


def test_every_banana_command_in_the_docs_runs_a_bundled_script():
    named = set()
    for path in _docs():
        text = path.read_text(encoding="utf-8")
        assert "${CLAUDE_SKILL_DIR}/scripts/" not in text, path
        assert "~/.claude/skills/seo-image-gen/scripts/" not in text, path
        named |= set(re.findall(r'claude-seo"? run --extension banana (\S+\.py)', text))
    assert {"generate.py", "edit.py", "batch.py", "setup_key.py", "cost_tracker.py", "presets.py"} == named
    for script in named:
        assert (EXTENSION / "scripts" / script).is_file()


def test_the_dead_server_is_named_only_where_it_is_retired():
    """No doc or script may send a user back to the retired server."""
    allowed = {"extensions/banana/install.sh", "extensions/banana/uninstall.sh", "extensions/banana/README.md",
               "extensions/banana/docs/BANANA-SETUP.md", "extensions/banana/scripts/setup_key.py"}
    found = set()
    for folder in ("skills/seo-image-gen", "extensions/banana"):
        for path in (ROOT / folder).rglob("*"):
            if path.is_file() and path.suffix in {".md", ".sh", ".py"}:
                # The description line is owned by the release, not by this test.
                lines = [x for x in path.read_text(encoding="utf-8").splitlines() if not x.startswith("description:")]
                if any("nanobanana-mcp" in line for line in lines):
                    found.add(path.relative_to(ROOT).as_posix())
    assert found <= allowed
    assert "npx" not in (EXTENSION / "install.sh").read_text(encoding="utf-8")


def test_prices_have_one_home():
    price = re.compile(r"\$0\.\d{2,}")
    for path in _docs():
        if path.name != "gemini-models.md":
            assert not price.search(path.read_text(encoding="utf-8")), path
    table = (SKILL / "references/gemini-models.md").read_text(encoding="utf-8")
    assert "gemini-nano-banana-3" in table and "No image model has a free tier" in table


def test_top_level_installer_keeps_extension_scripts_under_core_extension_tree():
    installer = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert 'mkdir -p "${SKILL_DIR}/extensions/${ext_name}/scripts"' in installer
    assert 'cp -r "${ext_dir}scripts/"* "${SKILL_DIR}/extensions/${ext_name}/scripts/"' in installer


@pytest.fixture()
def sandbox(tmp_path):
    home = tmp_path / "home"
    (home / ".claude/skills/seo").mkdir(parents=True)
    drop = ("CLAUDE_", "XDG_", "GOOGLE_", "NANOBANANA_")
    env = {k: v for k, v in os.environ.items() if not k.startswith(drop)}
    env["HOME"] = str(home)
    return home, env


def _run(script: str, env: dict, answers: str = ""):
    done = subprocess.run([BASH, str(EXTENSION / script)], input=answers, env=env, cwd=env["HOME"],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _key(home: Path):
    return json.loads((home / ".config/claude-seo/banana.json").read_text(encoding="utf-8"))["GOOGLE_AI_API_KEY"]


@needs_bash
def test_new_manual_install_and_uninstall(sandbox):
    home, env = sandbox
    out = _run("install.sh", env, "my-key\n")
    assert "my-key" not in out and _key(home) == "my-key"
    skill = home / ".claude/skills/seo-image-gen"
    assert {p.name for p in (skill / "references").iterdir()} == {p.name for p in (SKILL / "references").iterdir()}
    assert {p.name for p in (skill / "scripts").iterdir()} == {p.name for p in (EXTENSION / "scripts").glob("*.py")}
    for doc in [*skill.rglob("*.md"), home / ".claude/agents/seo-image-gen.md"]:
        assert "${CLAUDE_PLUGIN_ROOT}" not in doc.read_text(encoding="utf-8"), doc
    agent = (home / ".claude/agents/seo-image-gen.md").read_text(encoding="utf-8")
    for name in ("SKILL.md", "references/gemini-models.md"):
        assert f"`{skill}/{name}`" in agent and (skill / name).is_file(), "the agent names an existing file"
    assert not (home / ".claude.json").exists()

    # The key is known now, so a second run asks nothing.
    assert "Enter to skip" not in _run("install.sh", env)
    out = _run("uninstall.sh", env)
    assert not skill.exists() and not (home / ".claude/agents/seo-image-gen.md").exists()
    assert "Your API key is kept in" in out and _key(home) == "my-key"
    assert not list((home / ".claude").glob("claude-seo-backup-*"))


@needs_bash
def test_the_key_can_be_skipped(sandbox):
    home, env = sandbox
    assert "Skipped" in _run("install.sh", env, "\n")
    assert not (home / ".config").exists()
    assert (home / ".claude/skills/seo-image-gen/SKILL.md").is_file()


@needs_bash
def test_plugin_install_copies_nothing(sandbox, tmp_path):
    home, env = sandbox
    shutil.rmtree(home / ".claude/skills")
    (tmp_path / "plugin/skills/seo").mkdir(parents=True)
    env["CLAUDE_PLUGIN_ROOT"] = str(tmp_path / "plugin")
    assert "nothing to copy" in _run("install.sh", env, "my-key\n")
    assert _key(home) == "my-key"
    assert not (home / ".claude/skills").exists() and not (home / ".claude/agents").exists()


def _old_install(home: Path) -> Path:
    """What v3.0.0 and older left behind, without a record of the files."""
    skill = home / ".claude/skills/seo-image-gen"
    _write(skill / "SKILL.md", OLD_SKILL)
    for folder, name in DEAD_FILES:
        _write(skill / folder / name, "old\n")
    _write(home / ".claude/agents/seo-image-gen.md", OLD_AGENT)
    _write(home / ".claude.json", json.dumps({"n": 1, "mcpServers": {"mine": {"command": "x"}, "nanobanana-mcp": OLD_SERVER}}))
    return skill


@needs_bash
def test_upgrade_moves_the_key_and_drops_the_dead_files(sandbox):
    home, env = sandbox
    skill = _old_install(home)
    assert "Backed up" not in _run("install.sh", env)
    assert _key(home) == "old-key"
    assert json.loads((home / ".claude.json").read_text(encoding="utf-8")) == {"n": 1, "mcpServers": {"mine": {"command": "x"}}}
    for folder, name in DEAD_FILES:
        assert not (skill / folder / name).exists()


@needs_bash
def test_uninstall_removes_an_old_install_and_keeps_the_key(sandbox):
    home, env = sandbox
    skill = _old_install(home)
    _run("uninstall.sh", env)
    assert not skill.exists() and not (home / ".claude/agents/seo-image-gen.md").exists()
    assert "nanobanana-mcp" not in (home / ".claude.json").read_text(encoding="utf-8")
    assert _key(home) == "old-key"


@needs_bash
def test_a_users_own_skill_and_server_survive(sandbox):
    home, env = sandbox
    mine = "---\nname: seo-image-gen\n---\nMy own skill.\n"
    _write(home / ".claude/skills/seo-image-gen/SKILL.md", mine)
    _write(home / ".claude/agents/seo-image-gen.md", mine)
    server = json.dumps({"mcpServers": {"nanobanana-mcp": {**OLD_SERVER, "type": "stdio"}}})
    _write(home / ".claude.json", server)
    _run("uninstall.sh", env)
    assert (home / ".claude/skills/seo-image-gen/SKILL.md").read_text(encoding="utf-8") == mine
    assert (home / ".claude/agents/seo-image-gen.md").read_text(encoding="utf-8") == mine
    _run("install.sh", env, "\n")
    saved = list((home / ".claude").glob("claude-seo-backup-*/**/*.md"))
    assert sorted(p.name for p in saved) == ["SKILL.md", "seo-image-gen.md"]
    assert all(p.read_text(encoding="utf-8") == mine for p in saved)
    assert (home / ".claude.json").read_text(encoding="utf-8") == server
