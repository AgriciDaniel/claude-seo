"""Extension installers and uninstallers touch only what they wrote.

Every script runs for real against a throwaway HOME. Stub node, npx and claude
commands on PATH keep the tests offline. PowerShell is not available here, so
the .ps1 scripts are covered by the static checks at the end only.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "extensions"
BASH = shutil.which("bash")
MANIFEST = ".claude-seo-manifest"

needs_bash = pytest.mark.skipif(sys.platform == "win32" or BASH is None, reason="needs a POSIX bash")

# extension -> (skill, agent or None, answers for the prompts)
EXTENSIONS = {
    "bing-webmaster": ("seo-bing", None, "bing-key\nindex-key\nhttps://e.test/k.txt\n"),
    "dataforseo": ("seo-dataforseo", "seo-dataforseo", "user@example.test\napi-password\n"),
    "firecrawl": ("seo-firecrawl", None, "fc-key\n"),
    "matomo": ("seo-matomo", "seo-matomo", "https://analytics.example.com\ntoken\n1\n"),
    "posthog": ("seo-posthog", "seo-posthog", "n\n"),
    "shopify": ("seo-shopify", None, "n\n"),
    "unlighthouse": ("seo-unlighthouse", None, ""),
}
MCP = {"dataforseo": "dataforseo", "firecrawl": "firecrawl-mcp"}
OTHER_SERVERS = {
    "numStartups": 7,
    "mcpServers": {"mine": {"type": "stdio", "command": "node", "args": ["server.js"], "env": {}}},
    "projects": {"/work": {"mcpServers": {"dataforseo": {"command": "local"}}, "note": "caf\u00e9"}},
}


@pytest.fixture()
def sandbox(tmp_path: Path):
    home = tmp_path / "home"
    (home / ".claude" / "skills" / "seo").mkdir(parents=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, body in {"node": "echo v22.18.0", "npx": "exit 0", "claude": "exit 0"}.items():
        stub = bindir / name
        stub.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        stub.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE_", "XDG_"))}
    env.update(HOME=str(home), PATH=f"{bindir}{os.pathsep}{env.get('PATH', '')}")
    return home, env


def _run(ext: str, script: str, env: dict[str, str], answers: str = "", root: Path = ROOT):
    return subprocess.run(
        [BASH, str(root / "extensions" / ext / script)],
        input=answers, env=env, capture_output=True, text=True, timeout=120, cwd=env["HOME"],
    )


def _paths(home: Path, ext: str) -> tuple[Path, Path | None]:
    skill, agent, _answers = EXTENSIONS[ext]
    claude = home / ".claude"
    return claude / "skills" / skill, claude / "agents" / f"{agent}.md" if agent else None


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@needs_bash
@pytest.mark.parametrize("ext", EXTENSIONS)
def test_install_reinstall_and_uninstall_leave_no_trace(sandbox, ext: str) -> None:
    home, env = sandbox
    skill, agent = _paths(home, ext)
    main = home / ".claude" / "skills" / "seo" / MANIFEST
    main.write_text("skills/seo\n", encoding="utf-8")
    for _ in range(2):
        done = _run(ext, "install.sh", env, EXTENSIONS[ext][2])
        assert done.returncode == 0, done.stdout + done.stderr
        assert "Backed up" not in done.stdout
    assert (skill / "SKILL.md").is_file()
    keys = [f"skills/{skill.name}"] + ([f"agents/{agent.name}"] if agent else [])
    assert (skill / MANIFEST).read_text(encoding="utf-8").split() == keys
    # uninstall.sh of the main package can remove them too.
    assert main.read_text(encoding="utf-8").split() == ["skills/seo", *keys]

    gone = _run(ext, "uninstall.sh", env)
    assert gone.returncode == 0, gone.stdout + gone.stderr
    assert not skill.exists()
    assert agent is None or not agent.exists()
    assert main.read_text(encoding="utf-8").split() == ["skills/seo"]
    assert list((home / ".claude").glob("claude-seo-backup-*")) == []


@needs_bash
@pytest.mark.parametrize("ext", EXTENSIONS)
def test_a_users_own_files_with_our_names_survive(sandbox, ext: str) -> None:
    home, env = sandbox
    skill, agent = _paths(home, ext)
    mine = f"---\nname: {skill.name}\ndescription: mine\n---\nI use claude-seo too.\n"
    _write(skill / "SKILL.md", mine)
    _write(skill / "notes.txt", "my notes\n")
    if agent:
        _write(agent, mine)

    # Uninstalling first must not touch them.
    gone = _run(ext, "uninstall.sh", env)
    assert gone.returncode == 0, gone.stdout + gone.stderr
    assert gone.stdout.count("Left in place (not installed by Claude SEO)") == (2 if agent else 1)
    assert (skill / "SKILL.md").read_text(encoding="utf-8") == mine

    done = _run(ext, "install.sh", env, EXTENSIONS[ext][2])
    assert done.returncode == 0, done.stdout + done.stderr
    assert (skill / "SKILL.md").read_text(encoding="utf-8") != mine
    saved = {p.name: p.read_text(encoding="utf-8")
             for p in (home / ".claude").glob("claude-seo-backup-*/**/*") if p.is_file()}
    assert saved.pop("SKILL.md") == mine and saved.pop("notes.txt") == "my notes\n"
    assert saved == ({agent.name: mine} if agent else {})

    assert _run(ext, "uninstall.sh", env).returncode == 0
    assert not skill.exists()
    assert list((home / ".claude").glob("claude-seo-backup-*/**/SKILL.md"))


@needs_bash
@pytest.mark.parametrize("ext", EXTENSIONS)
def test_a_linked_skill_is_never_written_through_or_deleted(sandbox, ext: str) -> None:
    home, env = sandbox
    skill, _agent = _paths(home, ext)
    _write(home / "dotfiles" / "SKILL.md", "mine\n")
    skill.symlink_to(home / "dotfiles", target_is_directory=True)
    assert _run(ext, "uninstall.sh", env).returncode == 0
    assert skill.is_symlink()
    assert _run(ext, "install.sh", env, EXTENSIONS[ext][2]).returncode == 0
    assert not skill.is_symlink()
    assert [p.name for p in (home / "dotfiles").iterdir()] == ["SKILL.md"]
    assert (home / "dotfiles" / "SKILL.md").read_text(encoding="utf-8") == "mine\n"


@needs_bash
@pytest.mark.parametrize("ext", EXTENSIONS)
def test_files_from_a_release_without_a_record_are_ours(sandbox, ext: str) -> None:
    """Releases up to v3.0.0 wrote no record; their text identifies the files."""
    home, env = sandbox
    skill, agent = _paths(home, ext)
    signature = subprocess.run(
        [BASH, "-c", '. "$1"; ext_signature "$2"; [ -z "$3" ] || ext_signature "$3"', "_", str(EXT / "common.sh"),
         f"skills/{skill.name}", f"agents/{agent.name}" if agent else ""],
        env=env, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    for path, line in zip([skill / "SKILL.md", *([agent] if agent else [])], signature, strict=True):
        _write(path, f'---\nname: "{skill.name}"\n---\n{line} more text\n')
    gone = _run(ext, "uninstall.sh", env)
    assert gone.returncode == 0, gone.stdout + gone.stderr
    assert not skill.exists()
    assert agent is None or not agent.exists()


@needs_bash
@pytest.mark.parametrize("ext", MCP)
def test_mcp_entry_round_trip_keeps_everything_else(sandbox, ext: str) -> None:
    home, env = sandbox
    config = home / "dotfiles" / "claude.json"
    _write(config, json.dumps(OTHER_SERVERS))
    link = home / ".claude.json"
    link.symlink_to(config)

    done = _run(ext, "install.sh", env, EXTENSIONS[ext][2])
    assert done.returncode == 0, done.stdout + done.stderr
    data = json.loads(link.read_text(encoding="utf-8"))
    entry = data["mcpServers"].pop(MCP[ext])
    assert set(entry) == {"command", "args", "env"}
    assert data == OTHER_SERVERS
    assert link.is_symlink(), "a linked ~/.claude.json must stay a link"

    gone = _run(ext, "uninstall.sh", env)
    assert gone.returncode == 0, gone.stdout + gone.stderr
    assert "Removed " + MCP[ext] in gone.stdout
    assert json.loads(link.read_text(encoding="utf-8")) == OTHER_SERVERS
    assert link.is_symlink() and config.stat().st_mode & 0o777 == 0o600
    assert [p.name for p in config.parent.iterdir()] == ["claude.json"], "temp file left behind"


FOREIGN_ENTRIES = {
    "http": {"type": "http", "url": "https://mcp.example.test"},
    "claude mcp add": {"type": "stdio", "command": "npx", "args": ["-y", "{package}"], "env": {"{key}": "k"}},
    "other command": {"command": "node", "args": ["-y", "{package}"], "env": {"{key}": "k"}},
    "other package": {"command": "npx", "args": ["-y", "{package}-fork"], "env": {"{key}": "k"}},
    "extra variable": {"command": "npx", "args": ["-y", "{package}@1.0.0"], "env": {"{key}": "k", "MY_URL": "u"}},
}


@needs_bash
@pytest.mark.parametrize("kind", FOREIGN_ENTRIES)
@pytest.mark.parametrize("ext", MCP)
def test_a_users_own_mcp_server_with_our_name_survives(sandbox, ext: str, kind: str) -> None:
    home, env = sandbox
    package, key = {
        "dataforseo": ("dataforseo-mcp-server", "DATAFORSEO_PASSWORD"),
        "firecrawl": ("firecrawl-mcp", "FIRECRAWL_API_KEY"),
    }[ext]
    text = json.dumps({"mcpServers": {MCP[ext]: FOREIGN_ENTRIES[kind]}})
    text = text.replace("{package}", package).replace("{key}", key)
    config = home / ".claude.json"
    config.write_text(text, encoding="utf-8")

    done = _run(ext, "install.sh", env, EXTENSIONS[ext][2])
    assert done.returncode == 0, done.stdout + done.stderr
    assert "this installer did not write" in done.stdout
    assert config.read_text(encoding="utf-8") == text

    gone = _run(ext, "uninstall.sh", env)
    assert gone.returncode == 0, gone.stdout + gone.stderr
    assert "Left in place (not written by this installer)" in gone.stdout
    assert config.read_text(encoding="utf-8") == text


@needs_bash
@pytest.mark.parametrize("ext", MCP)
@pytest.mark.parametrize("text", ['{"mcpServers": {broken', "[1, 2]", '{"mcpServers": ["x"]}'])
def test_an_unreadable_config_stops_the_installer_before_any_change(sandbox, ext: str, text: str) -> None:
    home, env = sandbox
    config = home / ".claude.json"
    config.write_text(text, encoding="utf-8")
    done = _run(ext, "install.sh", env, EXTENSIONS[ext][2])
    assert done.returncode != 0
    assert "Nothing was changed" in done.stderr
    assert not _paths(home, ext)[0].exists()
    assert _run(ext, "uninstall.sh", env).returncode == 0
    assert config.read_text(encoding="utf-8") == text


@needs_bash
@pytest.mark.parametrize("ext", MCP)
def test_uninstall_writes_the_config_atomically(sandbox, tmp_path: Path, ext: str) -> None:
    """A write that fails must leave the old file whole and no temp file."""
    home, env = sandbox
    assert _run(ext, "install.sh", env, EXTENSIONS[ext][2]).returncode == 0
    config = home / ".claude.json"
    before = config.read_bytes()
    hook = tmp_path / "hook"
    # json.dump fails halfway, as it does on a full disk.
    _write(hook / "full_disk.py", "import json\n"
           "def dump(obj, fh, **kw):\n    fh.write('{\"half')\n    fh.flush()\n    raise OSError(28, 'No space left')\n"
           "json.dump = dump\n")
    # The script comes on stdin, so a stand-in python3 can put those lines before it.
    _write(hook / "python3", f'#!/bin/sh\ncat "{(hook / "full_disk.py").as_posix()}" - | "{Path(sys.executable).as_posix()}" "$@"\n')
    (hook / "python3").chmod(0o755)
    gone = _run(ext, "uninstall.sh", {**env, "PATH": f"{hook}{os.pathsep}{env['PATH']}"})
    assert "~/.claude.json was not changed" in gone.stdout
    assert config.read_bytes() == before
    assert [p.name for p in home.iterdir() if p.name.startswith(".claude.json")] == [".claude.json"]


@needs_bash
@pytest.mark.parametrize("ext", ["dataforseo", "firecrawl"])
@pytest.mark.parametrize("where", ["checkout", "plugin root variable", "plugin cache"])
def test_installers_find_a_plugin_install(sandbox, tmp_path: Path, ext: str, where: str) -> None:
    home, env = sandbox
    shutil.rmtree(home / ".claude")
    root = ROOT
    if where != "checkout":
        # Outside a checkout, so only the variable or the cache can match.
        root = tmp_path / "loose"
        shutil.copytree(EXT / ext, root / "extensions" / ext)
        shutil.copy(EXT / "common.sh", root / "extensions")
        absent = _run(ext, "install.sh", env, EXTENSIONS[ext][2], root)
        assert absent.returncode == 1 and "Claude SEO is not installed" in absent.stdout
        plugin = home / ".claude" / "plugins" / "cache" / "market" / "claude-seo" / "3.0.0"
        if where == "plugin root variable":
            plugin = tmp_path / "elsewhere"
            env["CLAUDE_PLUGIN_ROOT"] = str(plugin)
        (plugin / "skills" / "seo").mkdir(parents=True)
    done = _run(ext, "install.sh", env, EXTENSIONS[ext][2], root)
    assert done.returncode == 0, done.stdout + done.stderr
    assert MCP[ext] in json.loads((home / ".claude.json").read_text(encoding="utf-8"))["mcpServers"]
    # Creating this folder would make the next installer see a manual install.
    assert not (home / ".claude" / "skills" / "seo").exists()
    # The plugin ships the DataForSEO skill, but not the Firecrawl one.
    assert _paths(home, ext)[0].exists() is (ext == "firecrawl")


@needs_bash
def test_dataforseo_on_a_plugin_install_retires_the_copies_of_older_releases(sandbox) -> None:
    """v3.0.0 copied its skill and agent there; they call a launcher that a plugin install lacks."""
    home, env = sandbox
    (home / ".claude" / "skills" / "seo").rmdir()
    skill, agent = _paths(home, "dataforseo")
    old = {
        skill / "SKILL.md": "---\nname: seo-dataforseo\n---\nBefore using any DataForSEO tool, verify the MCP server\n",
        agent: "---\nname: seo-dataforseo\n---\nFormat output to match claude-seo conventions\nmy own line\n",
    }
    for path, text in old.items():
        _write(path, text)
    done = _run("dataforseo", "install.sh", env, EXTENSIONS["dataforseo"][2])
    assert done.returncode == 0, done.stdout + done.stderr
    assert not skill.exists() and not agent.exists()
    # An edited copy cannot be told from an older release, so nothing is deleted.
    saved = {p.name: p.read_text(encoding="utf-8")
             for p in (home / ".claude").glob("claude-seo-backup-*/**/*") if p.is_file()}
    assert saved == {path.name: text for path, text in old.items()}
    assert done.stdout.count("Moved the copy of an older Claude SEO release") == 2


@needs_bash
def test_dataforseo_on_a_plugin_install_keeps_a_users_own_files(sandbox) -> None:
    home, env = sandbox
    (home / ".claude" / "skills" / "seo").rmdir()
    skill, agent = _paths(home, "dataforseo")
    mine = "---\nname: seo-dataforseo\n---\nmine\n"
    for path in (skill / "SKILL.md", agent):
        _write(path, mine)
    done = _run("dataforseo", "install.sh", env, EXTENSIONS["dataforseo"][2])
    assert done.returncode == 0, done.stdout + done.stderr
    assert [p.read_text(encoding="utf-8") for p in (skill / "SKILL.md", agent)] == [mine, mine]
    assert done.stdout.count("Left in place (not installed by Claude SEO)") == 2
    assert list((home / ".claude").glob("claude-seo-backup-*")) == []


@needs_bash
@pytest.mark.parametrize("ext", ["matomo", "unlighthouse"])
def test_installers_whose_skill_needs_a_script_install_refuse_a_plugin_install(sandbox, ext: str) -> None:
    """Their skill is not in the plugin, and a copy calls ~/.claude/skills/seo/scripts/claude-seo."""
    home, env = sandbox
    (home / ".claude" / "skills" / "seo").rmdir()
    done = _run(ext, "install.sh", env, EXTENSIONS[ext][2])
    assert done.returncode == 1, done.stdout + done.stderr
    assert "needs a script install of Claude SEO" in done.stdout
    assert "Nothing was installed" in done.stdout
    assert not _paths(home, ext)[0].exists()
    assert not (home / ".config").exists()


@needs_bash
@pytest.mark.parametrize("ext", EXTENSIONS)
def test_installed_docs_point_into_the_script_install(sandbox, ext: str) -> None:
    """A script install has no ${CLAUDE_PLUGIN_ROOT}, and the Read tool expands no variables."""
    home, env = sandbox
    done = _run(ext, "install.sh", env, EXTENSIONS[ext][2])
    assert done.returncode == 0, done.stdout + done.stderr
    skill, agent = _paths(home, ext)
    docs = {path: path.read_text(encoding="utf-8") for path in [*skill.rglob("*.md"), *([agent] if agent else [])]}
    assert [str(path) for path, text in docs.items() if "${CLAUDE_PLUGIN_ROOT}" in text] == []
    # Every reference file the skill ships with is there too.
    shipped = {p.name for p in (EXT / ext / "skills" / skill.name).glob("references/*")}
    assert {p.name for p in skill.glob("references/*")} == shipped
    if ext == "bing-webmaster":
        path = f"{home}/.claude/skills/seo-geo/references/google-and-bing-controls.md"
        assert path in docs[skill / "SKILL.md"]


@needs_bash
@pytest.mark.parametrize("ext, key", [("bing-webmaster", "BING_WEBMASTER_API_KEY"), ("matomo", "MATOMO_API_TOKEN")])
def test_uninstall_clears_an_old_key_from_a_linked_settings_file(sandbox, ext: str, key: str) -> None:
    home, env = sandbox
    real = home / "dotfiles" / "settings.json"
    _write(real, json.dumps({"model": "opus", "env": {key: "old-secret", "MINE": "1"}}))
    link = home / ".claude" / "settings.json"
    link.symlink_to(real)
    gone = _run(ext, "uninstall.sh", env)
    assert gone.returncode == 0, gone.stdout + gone.stderr
    assert "Cleared" in gone.stdout and key in gone.stdout
    assert json.loads(real.read_text(encoding="utf-8")) == {"model": "opus", "env": {"MINE": "1"}}
    assert link.is_symlink(), "a linked settings.json must stay a link"
    assert [p.name for p in real.parent.iterdir()] == ["settings.json"], "temp file left behind"


def test_posthog_is_registered_read_only() -> None:
    command = 'mcp add --transport http posthog "https://mcp.posthog.com/mcp?readonly=true"'
    for name in ("install.sh", "install.ps1"):
        text = (EXT / "posthog" / name).read_text(encoding="utf-8")
        # Once run, once printed. The quotes matter: zsh treats ? as a pattern.
        assert text.count(command) == 2, name
        assert text.count("mcp add --transport") == 2, name


@needs_bash
def test_posthog_passes_the_read_only_url_to_claude(sandbox, tmp_path: Path) -> None:
    _home, env = sandbox
    log = tmp_path / "claude.log"
    (tmp_path / "bin" / "claude").write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{log}"\n', encoding="utf-8")
    assert _run("posthog", "install.sh", env, "y\n").returncode == 0
    assert log.read_text(encoding="utf-8").split() == [
        "mcp", "add", "--transport", "http", "posthog", "https://mcp.posthog.com/mcp?readonly=true",
    ]


# --- Windows: text checks only, nothing below runs PowerShell ---


def _ps1(name: str) -> str:
    return (EXT / name).read_text(encoding="utf-8")


def test_windows_helper_has_the_same_signatures() -> None:
    sh = (EXT / "common.sh").read_text(encoding="utf-8")
    pairs = re.findall(r"^    '([a-z/.-]+)' = '(.*)'$", _ps1("common.ps1"), re.M)
    assert len(pairs) == 10
    for key, signature in pairs:
        assert key in sh
        assert signature.replace("`", "\\`").replace('"', '\\"') in sh, key


@pytest.mark.parametrize("ext", EXTENSIONS)
def test_windows_installers_protect_and_record(ext: str) -> None:
    text = _ps1(f"{ext}/install.ps1")
    skill, agent, _answers = EXTENSIONS[ext]
    keys = [f"skills/{skill}"] + ([f"agents/{agent}.md"] if agent else [])
    record = f'Save-ExtRecord "{skill}" @({", ".join(chr(34) + k + chr(34) for k in keys)})'
    assert '"common.ps1")' in text
    assert record in text
    created = text.index("New-Item -ItemType Directory")
    if ext == "bing-webmaster":
        created = text.index("New-Item -ItemType Directory -Path $SkillTarget")
    for key in keys:
        protect = f'Protect-ExtItem "{key}" "{skill}"'
        assert text.index('"common.ps1")') < text.index(protect) < created < text.index(record)


def test_windows_bing_installer_rewrites_reference_paths() -> None:
    text = _ps1("bing-webmaster/install.ps1")
    rewrite = "$Doc.Replace('${CLAUDE_PLUGIN_ROOT}/skills/', (($SkillDir -replace '\\\\', '/') + '/'))"
    assert text.index(rewrite) < text.index("WriteAllText((Join-Path $SkillTarget")


def test_windows_dataforseo_installer_copies_the_references() -> None:
    text = _ps1("dataforseo/install.ps1")
    assert r'Get-ChildItem -File -Path "$SourceDir\skills\seo-dataforseo\references"' in text
    assert text.index(r"$SkillDir\references\$($_.Name)") < text.index('Save-ExtRecord "seo-dataforseo"')


def test_windows_dataforseo_installer_retires_old_copies_on_a_plugin_install() -> None:
    plugin = _ps1("dataforseo/install.ps1").split("nothing to copy.", 1)[1]
    agent = plugin.index('Move-ExtOldCopy "agents/seo-dataforseo.md" "seo-dataforseo"')
    assert agent < plugin.index('Move-ExtOldCopy "skills/seo-dataforseo" "seo-dataforseo"')
    helper = _ps1("common.ps1").split("function Move-ExtOldCopy", 1)[1].split("\n}\n", 1)[0]
    assert helper.index("Test-ExtOwned $Key $Skill") < helper.index("Move-Item")


@pytest.mark.parametrize("ext", ["matomo", "unlighthouse"])
def test_script_install_requirement_is_stated(ext: str) -> None:
    text = _ps1(f"{ext}/install.ps1")
    assert text.index("needs a script install of Claude SEO") < text.index("Protect-ExtItem")
    guide = (ROOT / "docs" / "INSTALLATION.md").read_text(encoding="utf-8")
    assert "The Unlighthouse and Matomo extensions need a script install" in guide
    setup = (EXT / ext / "docs" / f"{ext.upper()}-SETUP.md").read_text(encoding="utf-8")
    assert "needs a script install of Claude SEO" in setup


def test_matomo_installer_prints_commands_that_work_on_a_script_install() -> None:
    printed = [line for line in (EXT / "matomo" / "install.sh").read_text(encoding="utf-8").splitlines()
               if "echo" in line and " run matomo_" in line]
    assert len(printed) == 2
    assert all(r"\"\$HOME/.claude/skills/seo/scripts/claude-seo\"" in line for line in printed), printed
    guide = (EXT / "matomo" / "docs" / "MATOMO-SETUP.md").read_text(encoding="utf-8")
    assert "${CLAUDE_PLUGIN_ROOT}" not in guide


@pytest.mark.parametrize("ext", MCP)
def test_windows_scripts_check_the_mcp_entry_before_changing_it(ext: str) -> None:
    install, uninstall = _ps1(f"{ext}/install.ps1"), _ps1(f"{ext}/uninstall.ps1")
    assert install.index("Test-ExtMcpEntry $existing") < install.index("Add-Member -NotePropertyName '")
    assert "Find-ClaudeSeo $SourceDir" in install
    assert "Left in place (not written by this installer)" in uninstall
    assert f'Remove-ExtItem "skills/{EXTENSIONS[ext][0]}"' in uninstall
    assert "Remove-Item -Recurse" not in uninstall


def test_dataforseo_windows_uninstall_keeps_a_users_own_entry(tmp_path: Path) -> None:
    """The Python inside uninstall.ps1 does run here."""
    match = re.search(r"@'\n(.*?)\n'@", _ps1("dataforseo/uninstall.ps1"), re.DOTALL)
    assert match
    config = tmp_path / "claude.json"
    text = json.dumps({"mcpServers": {"dataforseo": {"type": "http", "url": "https://mcp.example.test"}}})
    config.write_text(text, encoding="utf-8")
    done = subprocess.run([sys.executable, "-c", match.group(1), str(config)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert "Left in place" in done.stdout
    assert config.read_text(encoding="utf-8") == text
