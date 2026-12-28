"""install.sh must not overwrite, and uninstall.sh must not delete, skills or
agents that a claude-seo install did not create.

Each test runs the real installer against a throwaway HOME. A stub `git` on
PATH "clones" this checkout, and the copied runtime launcher is replaced with
a no-op so no Python environment or browser is downloaded.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASH = shutil.which("bash")

pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or BASH is None, reason="install.sh is the macOS and Linux installer"
)

FAKE_GIT = """#!/usr/bin/env bash
if [ "$1" = clone ]; then
    if [ -n "${FAKE_GIT_FAIL:-}" ]; then
        echo "fatal: Remote branch v0.0.0 not found in upstream origin" >&2
        exit 128
    fi
    dest="${@: -1}"
    mkdir -p "$dest"
    cp -R "$FAKE_GIT_SOURCE"/. "$dest"/
    printf '#!/usr/bin/env bash\\nexit 0\\n' > "$dest/scripts/claude-seo"
    exit 0
fi
[ "$1" = hash-object ] && exec "$REAL_GIT" "$@"
echo "unexpected git call: $*" >&2
exit 1
"""


@pytest.fixture()
def sandbox(tmp_path: Path):
    source = tmp_path / "source"
    shutil.copytree(
        ROOT, source,
        ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", ".pytest_cache", "node_modules"),
    )
    bindir = tmp_path / "bin"
    bindir.mkdir()
    git = bindir / "git"
    git.write_text(FAKE_GIT, encoding="utf-8")
    git.chmod(0o755)
    home = tmp_path / "home"
    (home / ".claude" / "skills").mkdir(parents=True)
    (home / ".claude" / "agents").mkdir(parents=True)
    env = {
        **os.environ,
        "HOME": str(home),
        "PATH": f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}",
        "FAKE_GIT_SOURCE": str(source),
        "REAL_GIT": shutil.which("git") or "git",
    }
    env.pop("CLAUDE_SEO_TAG", None)
    return home, env, source


def _run(script: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [BASH, str(ROOT / script)], env=env, capture_output=True, text=True, timeout=300
    )


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_failed_download_shows_the_error_and_changes_nothing(sandbox):
    home, env, _source = sandbox
    result = _run("install.sh", {**env, "FAKE_GIT_FAIL": "1"})
    assert result.returncode != 0
    assert "Remote branch v0.0.0 not found" in result.stderr
    assert "Nothing was installed" in result.stderr
    assert list((home / ".claude" / "skills").iterdir()) == []
    assert list((home / ".claude" / "agents").iterdir()) == []


def test_install_backs_up_same_named_user_files_and_writes_a_manifest(sandbox):
    home, env, _source = sandbox
    claude = home / ".claude"
    _write(claude / "skills" / "seo-geo" / "SKILL.md", "my own seo-geo\n")
    _write(claude / "agents" / "seo-technical.md", "my own agent\n")
    _write(claude / "skills" / "seo-custom" / "SKILL.md", "unrelated user skill\n")

    result = _run("install.sh", env)
    assert result.returncode == 0, result.stdout + result.stderr

    backups = list(claude.glob("claude-seo-backup-*"))
    assert len(backups) == 1
    assert (backups[0] / "skills" / "seo-geo" / "SKILL.md").read_text(encoding="utf-8") == "my own seo-geo\n"
    assert (backups[0] / "agents" / "seo-technical.md").read_text(encoding="utf-8") == "my own agent\n"
    assert (claude / "skills" / "seo-geo" / "SKILL.md").read_text(encoding="utf-8") != "my own seo-geo\n"
    assert (claude / "skills" / "seo-custom" / "SKILL.md").read_text(encoding="utf-8") == "unrelated user skill\n"

    manifest = (claude / "skills" / "seo" / ".claude-seo-manifest").read_text(encoding="utf-8").split()
    assert "skills/seo" in manifest
    assert "skills/seo-geo" in manifest
    assert "agents/seo-technical.md" in manifest
    assert "skills/seo-custom" not in manifest
    assert len(manifest) == len(set(manifest))


def test_reinstall_does_not_back_up_its_own_files(sandbox):
    home, env, _source = sandbox
    assert _run("install.sh", env).returncode == 0
    second = _run("install.sh", env)
    assert second.returncode == 0, second.stdout + second.stderr
    assert "Backed up" not in second.stdout
    assert list((home / ".claude").glob("claude-seo-backup-*")) == []


def test_uninstall_removes_only_manifest_entries(sandbox):
    home, env, _source = sandbox
    claude = home / ".claude"
    _write(claude / "skills" / "seo-custom" / "SKILL.md", "unrelated user skill\n")
    _write(claude / "agents" / "seo-mine.md", "unrelated user agent\n")
    assert _run("install.sh", env).returncode == 0

    result = _run("uninstall.sh", env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert sorted(p.name for p in (claude / "skills").iterdir()) == ["seo-custom"]
    assert sorted(p.name for p in (claude / "agents").iterdir()) == ["seo-mine.md"]


def test_uninstall_ignores_manifest_entries_outside_its_folders(sandbox):
    home, env, _source = sandbox
    claude = home / ".claude"
    _write(claude / "keep.txt", "keep\n")
    _write(claude / "skills" / "other" / "SKILL.md", "keep\n")
    _write(claude / "skills" / "seo" / ".claude-seo-manifest",
           "skills/seo\n../keep.txt\nskills/../keep.txt\nskills/other\nagents/notes.txt\n")

    result = _run("uninstall.sh", env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (claude / "keep.txt").exists()
    assert (claude / "skills" / "other" / "SKILL.md").exists()
    assert not (claude / "skills" / "seo").exists()
    assert result.stdout.count("Skipped unexpected manifest entry") == 4


def _shipped_keys() -> set[str]:
    """Manifest keys for every skill and agent this checkout installs."""
    keys = {f"skills/{p.name}" for p in (ROOT / "skills").iterdir() if p.is_dir()}
    keys |= {f"skills/{p.name}" for p in ROOT.glob("extensions/*/skills/*") if p.is_dir()}
    keys |= {f"agents/{p.name}" for p in (ROOT / "agents").glob("*.md")}
    keys |= {f"agents/{p.name}" for p in ROOT.glob("extensions/*/agents/*.md")}
    return keys


def _legacy_keys() -> set[str]:
    """Manifest keys for every name a pre-manifest release (v2.7.1 or earlier) shipped."""
    skills, agents = _legacy_lists("install.sh")
    return {f"skills/{n}" for n in skills} | {f"agents/{n}.md" for n in agents}


def _manifest(claude: Path) -> list[str]:
    return (claude / "skills" / "seo" / ".claude-seo-manifest").read_text(encoding="utf-8").split()


def _make_pre_manifest_install(home: Path, env: dict[str, str]) -> Path:
    """Leave the layout an install from v2.7.1 or earlier leaves: every file in
    place, a runtime in skills/seo/.venv, and no manifest."""
    claude = home / ".claude"
    first = _run("install.sh", env)
    assert first.returncode == 0, first.stdout + first.stderr
    (claude / "skills" / "seo" / ".claude-seo-manifest").unlink()
    # An old release never installed a skill or agent this checkout ships for the first time.
    for key in _shipped_keys() - _legacy_keys():
        path = claude / key
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    _write(claude / "skills" / "seo" / ".venv" / "bin" / "marker", "existing runtime\n")
    _write(claude / "skills" / "seo" / "runtime-state.json", "{}\n")
    return claude


def test_fresh_install_records_every_shipped_item_and_backs_up_nothing(sandbox):
    home, env, _source = sandbox
    claude = home / ".claude"
    result = _run("install.sh", env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Backed up" not in result.stdout
    assert "earlier Claude SEO install" not in result.stdout
    assert list(claude.glob("claude-seo-backup-*")) == []
    manifest = _manifest(claude)
    assert set(manifest) == _shipped_keys()
    assert len(manifest) == len(set(manifest))


def test_upgrade_from_pre_manifest_install_keeps_everything_in_place(sandbox):
    home, env, _source = sandbox
    claude = _make_pre_manifest_install(home, env)
    _write(claude / "agents" / "seo-mine.md", "---\nname: seo-mine\n---\nmy agent\n")

    result = _run("install.sh", env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "upgrading it in place" in result.stdout
    assert "Backed up" not in result.stdout
    assert list(claude.glob("claude-seo-backup-*")) == []
    # The runtime survives, so setup does not rebuild it from scratch.
    assert (claude / "skills" / "seo" / ".venv" / "bin" / "marker").read_text(encoding="utf-8") == (
        "existing runtime\n"
    )
    assert (claude / "skills" / "seo" / "runtime-state.json").exists()
    assert set(_manifest(claude)) == _shipped_keys()
    # A user agent that claude-seo never shipped is neither moved nor claimed.
    assert (claude / "agents" / "seo-mine.md").exists()
    assert not any(key.endswith("seo-mine.md") for key in _manifest(claude))


def test_upgrade_from_pre_manifest_install_backs_up_items_that_are_not_ours(sandbox):
    home, env, source = sandbox
    claude = _make_pre_manifest_install(home, env)
    # A name this release ships for the first time: no earlier install wrote it.
    _write(source / "skills" / "seo-brand-new" / "SKILL.md", "---\nname: seo-brand-new\n---\nnew\n")
    _write(claude / "skills" / "seo-brand-new" / "SKILL.md", "---\nname: seo-brand-new\n---\nmine\n")
    # A shipped name whose file the user replaced with their own agent.
    _write(claude / "agents" / "seo-geo.md", "---\nname: my-geo-helper\n---\nmine\n")
    # A symlink: the installer never creates one, so it is the user's.
    elsewhere = home / "my-skills" / "seo-local"
    _write(elsewhere / "SKILL.md", "---\nname: seo-local\n---\nmine\n")
    shutil.rmtree(claude / "skills" / "seo-local")
    (claude / "skills" / "seo-local").symlink_to(elsewhere, target_is_directory=True)

    result = _run("install.sh", env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("Backed up") == 3
    backups = list(claude.glob("claude-seo-backup-*"))
    assert len(backups) == 1
    backup = backups[0]
    assert (backup / "skills" / "seo-brand-new" / "SKILL.md").read_text(encoding="utf-8").endswith("mine\n")
    assert (backup / "agents" / "seo-geo.md").read_text(encoding="utf-8").endswith("mine\n")
    assert (backup / "skills" / "seo-local").is_symlink()
    # The symlink target is never written to.
    assert (elsewhere / "SKILL.md").read_text(encoding="utf-8").endswith("mine\n")
    assert sorted(p.name for p in elsewhere.iterdir()) == ["SKILL.md"]
    # Everything else, the runtime included, was upgraded in place.
    assert (claude / "skills" / "seo" / ".venv" / "bin" / "marker").exists()
    assert not (backup / "skills" / "seo").exists()
    assert not (claude / "skills" / "seo-local").is_symlink()


def test_foreign_seo_folder_is_not_taken_for_an_earlier_install(sandbox):
    home, env, _source = sandbox
    claude = home / ".claude"
    _write(claude / "skills" / "seo" / "SKILL.md", "---\nname: seo\n---\nmy own seo skill\n")
    _write(claude / "skills" / "seo-geo" / "SKILL.md", "---\nname: seo-geo\n---\nmine\n")

    result = _run("install.sh", env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "earlier Claude SEO install" not in result.stdout
    backup = next(claude.glob("claude-seo-backup-*"))
    assert (backup / "skills" / "seo" / "SKILL.md").read_text(encoding="utf-8").endswith("my own seo skill\n")
    assert (backup / "skills" / "seo-geo" / "SKILL.md").read_text(encoding="utf-8").endswith("mine\n")


def test_uninstall_after_upgrade_removes_only_what_was_installed(sandbox):
    home, env, _source = sandbox
    claude = _make_pre_manifest_install(home, env)
    _write(claude / "skills" / "seo-custom" / "SKILL.md", "---\nname: seo-custom\n---\n")
    _write(claude / "agents" / "seo-mine.md", "---\nname: seo-mine\n---\n")
    assert _run("install.sh", env).returncode == 0

    result = _run("uninstall.sh", env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert sorted(p.name for p in (claude / "skills").iterdir()) == ["seo-custom"]
    assert sorted(p.name for p in (claude / "agents").iterdir()) == ["seo-mine.md"]


def test_legacy_name_lists_are_frozen_at_the_pre_manifest_releases():
    text = (ROOT / "install.sh").read_text(encoding="utf-8")
    skills = re.search(r'^\s*LEGACY_SKILLS=" (.*) "$', text, re.M)
    agents = re.search(r'^\s*LEGACY_AGENTS=" (.*) "$', text, re.M)
    assert skills and agents
    skill_names = skills.group(1).split()
    agent_names = agents.group(1).split()
    # Every name v1.2.0 through v2.7.1 shipped: 35 skills, 21 agents.
    assert len(skill_names) == len(set(skill_names)) == 35
    assert len(agent_names) == len(set(agent_names)) == 21
    assert all(re.fullmatch(r"seo(-[a-z0-9-]+)?", n) for n in skill_names)
    assert all(re.fullmatch(r"seo-[a-z0-9-]+", n) for n in agent_names)


def _legacy_lists(script: str) -> tuple[list[str], list[str]]:
    text = (ROOT / script).read_text(encoding="utf-8")
    skills = re.search(r'^\s*LEGACY_SKILLS=" (.*) "$', text, re.M)
    agents = re.search(r'^\s*LEGACY_AGENTS=" (.*) "$', text, re.M)
    assert skills and agents, script
    return skills.group(1).split(), agents.group(1).split()


def test_uninstall_uses_the_same_frozen_lists_as_install():
    assert _legacy_lists("uninstall.sh") == _legacy_lists("install.sh")


def test_uninstall_without_manifest_removes_only_what_old_releases_shipped(sandbox):
    """A v2.7.1-or-earlier install has no manifest. Uninstalling it must not
    delete a seo-* skill or agent the user wrote, which the old glob did."""
    home, env, _source = sandbox
    claude = _make_pre_manifest_install(home, env)
    shipped = _shipped_keys() & _legacy_keys()
    _write(claude / "skills" / "seo-custom" / "SKILL.md", "---\nname: seo-custom\n---\nmine\n")
    _write(claude / "agents" / "seo-mine.md", "---\nname: seo-mine\n---\nmine\n")
    # A shipped name whose file the user replaced with their own agent.
    _write(claude / "agents" / "seo-geo.md", "---\nname: my-geo-helper\n---\nmine\n")
    # A symlinked skill: the installer never creates one, so it is the user's.
    elsewhere = home / "my-skills" / "seo-local"
    _write(elsewhere / "SKILL.md", "---\nname: seo-local\n---\nmine\n")
    shutil.rmtree(claude / "skills" / "seo-local")
    (claude / "skills" / "seo-local").symlink_to(elsewhere, target_is_directory=True)

    result = _run("uninstall.sh", env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "No install manifest found" in result.stdout
    assert sorted(p.name for p in (claude / "skills").iterdir()) == ["seo-custom", "seo-local"]
    assert sorted(p.name for p in (claude / "agents").iterdir()) == ["seo-geo.md", "seo-mine.md"]
    assert (claude / "skills" / "seo-local").is_symlink()
    assert (elsewhere / "SKILL.md").exists()
    assert result.stdout.count("Left in place") == 4
    removed = result.stdout.count("Removed:")
    assert removed == len(shipped) - 2  # all but the replaced agent and the symlinked skill


def test_upgrade_keeps_manifest_entries_a_newer_release_no_longer_ships(sandbox):
    home, env, source = sandbox
    claude = home / ".claude"
    retired = {"skills/seo-retired", "/".join(("agents", "seo-retired.md"))}
    _write(source / "skills" / "seo-retired" / "SKILL.md", "---\nname: seo-retired\n---\nold\n")
    _write(source / "agents" / "seo-retired.md", "---\nname: seo-retired\n---\nold\n")
    assert _run("install.sh", env).returncode == 0
    assert retired <= set(_manifest(claude))

    # The next release drops both; the files from the earlier install remain.
    shutil.rmtree(source / "skills" / "seo-retired")
    (source / "agents" / "seo-retired.md").unlink()
    result = _run("install.sh", env)
    assert result.returncode == 0, result.stdout + result.stderr
    manifest = _manifest(claude)
    assert retired <= set(manifest)
    assert len(manifest) == len(set(manifest))

    assert _run("uninstall.sh", env).returncode == 0
    assert not (claude / "skills" / "seo-retired").exists()
    assert not (claude / "agents" / "seo-retired.md").exists()


def test_uninstall_leaves_a_link_that_replaced_an_installed_item(sandbox):
    """install.sh creates real folders, so a link listed in the manifest is the user's."""
    home, env, _source = sandbox
    claude = home / ".claude"
    assert _run("install.sh", env).returncode == 0
    elsewhere = home / "my-skills" / "seo-local"
    _write(elsewhere / "SKILL.md", "mine\n")
    shutil.rmtree(claude / "skills" / "seo-local")
    (claude / "skills" / "seo-local").symlink_to(elsewhere, target_is_directory=True)
    (claude / "agents" / "seo-geo.md").unlink()
    (claude / "agents" / "seo-geo.md").symlink_to(elsewhere / "SKILL.md")

    result = _run("uninstall.sh", env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("Left in place") == 2
    assert [p.name for p in (claude / "skills").iterdir()] == ["seo-local"]
    assert [p.name for p in (claude / "agents").iterdir()] == ["seo-geo.md"]
    assert (elsewhere / "SKILL.md").read_text(encoding="utf-8") == "mine\n"


def _retired() -> dict[str, list[str]]:
    """data/retired-files.txt: path below ~/.claude -> short blob ids of the shipped texts."""
    lines = (ROOT / "data" / "retired-files.txt").read_text(encoding="utf-8").splitlines()
    rows = [line.split() for line in lines if not line.startswith("#")]
    assert len({row[0] for row in rows}) == len(rows)
    return {row[0]: row[1:] for row in rows}


def test_retired_list_is_well_formed_and_names_nothing_that_ships(sandbox):
    home, env, _source = sandbox
    retired = _retired()
    assert "skills/seo/extensions/banana/scripts/setup_mcp.py" in retired
    for path, blobs in retired.items():
        assert re.fullmatch(r"skills/seo(-[a-z-]+)?/[A-Za-z0-9_./-]+", path) and ".." not in path
        assert blobs and all(re.fullmatch(r"[0-9a-f]{12}", blob) for blob in blobs), path
    assert _run("install.sh", env).returncode == 0
    assert [path for path in retired if (home / ".claude" / path).exists()] == []


def test_upgrade_removes_a_retired_file_only_when_it_is_unchanged(sandbox):
    home, env, source = sandbox
    claude = home / ".claude"
    text = "print('old tool')\n"
    blob = hashlib.sha1(f"blob {len(text)}\0{text}".encode()).hexdigest()[:12]
    names = ["old/tool.py", "changed.py", "linked.py"]
    with (source / "data" / "retired-files.txt").open("a", encoding="utf-8") as listing:
        listing.writelines(f"skills/seo/scripts/{name} 000000000000 {blob}\n" for name in names)
    assert _run("install.sh", env).returncode == 0
    scripts = claude / "skills" / "seo" / "scripts"
    _write(scripts / "old" / "tool.py", text)
    _write(scripts / "changed.py", text + "# mine\n")
    _write(home / "mine.py", text)
    (scripts / "linked.py").symlink_to(home / "mine.py")

    result = _run("install.sh", env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (scripts / "old").exists(), "the unchanged file and its empty folder go"
    assert (scripts / "changed.py").read_text(encoding="utf-8").endswith("# mine\n")
    assert (scripts / "linked.py").is_symlink() and (home / "mine.py").exists()
    assert "Removed 1 file(s) of an older release" in result.stdout
    left = [line for line in result.stdout.splitlines() if "Left in place (changed" in line]
    assert len(left) == 1 and left[0].endswith("skills/seo/scripts/changed.py")


def test_windows_installer_uses_the_same_retired_list():
    """Text check only: PowerShell does not run here."""
    text = (ROOT / "install.ps1").read_text(encoding="utf-8")
    block = text.split(r"'data\retired-files.txt'", 1)[1].split("# Keep the earlier manifest", 1)[0]
    assert "git hash-object --no-filters" in block
    assert block.index("Test-IsLink $path") < block.index("Remove-Item -LiteralPath $path -Force")
    assert "Left in place (changed since it was installed, no longer used)" in block


@pytest.mark.parametrize("tag", ["v2.7.1", "v3.0.0", "v3.0.1"])
def test_upgrade_over_a_real_release_then_uninstall(sandbox, tmp_path, tag):
    """The released installer and files, not a reconstruction of them. v2.7.1 is
    the last release without a manifest, v3.0.0 the first with one."""
    home, env, _source = sandbox
    claude = home / ".claude"
    archive = subprocess.run(["git", "archive", tag], cwd=ROOT, capture_output=True)
    if archive.returncode:
        pytest.skip(f"no {tag} tag in this checkout")
    release = tmp_path / "release"
    release.mkdir()
    subprocess.run(["tar", "-x", "-C", str(release)], input=archive.stdout, check=True)
    old = subprocess.run([BASH, str(release / "install.sh")], env={**env, "FAKE_GIT_SOURCE": str(release)},
                         capture_output=True, text=True, timeout=300)
    assert old.returncode == 0, old.stdout + old.stderr
    assert (claude / "skills" / "seo" / ".claude-seo-manifest").exists() is (tag != "v2.7.1")
    _write(claude / "skills" / "seo" / ".venv" / "bin" / "marker", "existing runtime\n")
    _write(claude / "skills" / "seo-custom" / "SKILL.md", "---\nname: seo-custom\n---\nmine\n")
    _write(claude / "agents" / "seo-mine.md", "---\nname: seo-mine\n---\nmine\n")
    old_files = [path for path in _retired() if (claude / path).exists()]
    assert "skills/seo/extensions/banana/scripts/setup_mcp.py" in old_files

    result = _run("install.sh", env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Backed up" not in result.stdout
    assert [path for path in old_files if (claude / path).exists()] == []
    assert f"Removed {len(old_files)} file(s) of an older release" in result.stdout
    assert (claude / "skills" / "seo" / ".venv" / "bin" / "marker").exists()
    assert _shipped_keys() <= set(_manifest(claude))

    assert _run("uninstall.sh", env).returncode == 0
    assert (claude / "skills" / "seo-custom" / "SKILL.md").read_text(encoding="utf-8").endswith("mine\n")
    assert (claude / "agents" / "seo-mine.md").exists()
    left = {p.name for p in (claude / "skills").iterdir()} | {p.name for p in (claude / "agents").iterdir()}
    assert left == {"seo-custom", "seo-mine.md"}
