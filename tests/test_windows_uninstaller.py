"""Static contracts for the Windows manual uninstaller."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_uninstaller_counts_removed_items_in_main_scope() -> None:
    """Pipeline child scopes must not lose counts before the summary is printed."""
    text = (ROOT / "uninstall.ps1").read_text(encoding="utf-8")

    assert "foreach ($subSkill in @(Get-ChildItem" in text
    assert "foreach ($agentFile in @(Get-ChildItem" in text
    assert "$removedSkills++" in text
    assert "$removedAgents++" in text
    assert "$script:removedSkills++" not in text
    assert "$script:removedAgents++" not in text


def test_windows_smoke_checks_full_partial_and_empty_uninstalls() -> None:
    text = (ROOT / ".github/workflows/windows-smoke.yml").read_text(encoding="utf-8")

    assert "$expectedSummary" in text
    assert "-Filter \"seo\" -ErrorAction SilentlyContinue) +" not in text
    assert "Partial-install summary was incorrect" in text
    assert "Nothing to remove" in text


# The checks below read text. No test here runs PowerShell; the windows-smoke
# workflow does.


def _legacy(script: str, variable: str) -> list[str]:
    match = re.search(rf"^\${variable} = ' (.*) '$", (ROOT / script).read_text(encoding="utf-8"), re.M)
    assert match, script
    return match.group(1).split()


def test_windows_scripts_hold_the_frozen_names_of_the_releases_without_a_manifest() -> None:
    """install.sh wrote its first manifest in v3.0.0, install.ps1 did not, so the
    Windows list also has the one skill that v3.0.0 added."""
    shell = (ROOT / "install.sh").read_text(encoding="utf-8")
    for name, variable, extra in (("LEGACY_SKILLS", "LegacySkills", {"seo-publish"}), ("LEGACY_AGENTS", "LegacyAgents", set())):
        match = re.search(rf'^\s*{name}=" (.*) "$', shell, re.M)
        assert match
        names = _legacy("install.ps1", variable)
        assert names == _legacy("uninstall.ps1", variable)
        assert len(names) == len(set(names))
        assert set(names) == set(match.group(1).split()) | extra


def test_windows_installer_claims_every_target_before_it_writes() -> None:
    text = (ROOT / "install.ps1").read_text(encoding="utf-8")
    body = text[text.index("# Clone to temp directory"):]
    before_clone = text[:text.index("'clone'")]
    assert "New-Item -ItemType Directory -Force -Path $SkillDir" not in before_clone, "a failed clone must change nothing"
    assert body.index("Add-Claim 'skills/seo'") < body.index("New-Item -ItemType Directory -Force -Path $SkillDir")
    assert body.count('Add-Claim "skills/$($_.Name)"\n') == 2
    assert body.count('Add-Claim "agents/$($_.Name)"\n') == 2
    for claim, write in re.findall(r'(Add-Claim "[^\n]+)\n(?:\s+\$target = [^\n]+\n)?\s+([^\n]+)', body):
        assert write.startswith(("New-Item", "Copy-Item")), (claim, write)
    assert "'*.md') $AgentDir" not in body, "a wildcard copy would skip the claim"
    assert "if ($script:LegacyInstall) {\n        $legacyKeys" in body, "retired skills of an older install must be recorded"
    assert body.index("Join-Path $SkillDir $ManifestName), (($script:NewManifest") < body.index("Creating isolated Python runtime")


def test_windows_installer_moves_a_users_item_and_never_deletes_it() -> None:
    text = (ROOT / "install.ps1").read_text(encoding="utf-8")
    claim = text[text.index("function Add-Claim"):text.index("# Clone to temp directory")]
    assert "Move-Item -LiteralPath $path -Destination $saved" in claim
    assert "Remove-Item" not in claim
    # The only deletions in the installer are its own download folder, and the
    # unchanged files of older releases (with the folder they leave empty).
    retired = text[text.index("$retiredList = "):text.index("# Keep the earlier manifest")]
    assert set(re.findall(r"Remove-Item[^\n]*", text.replace(retired, ""))) == {"Remove-Item -Recurse -Force $TempDir"}
    assert re.findall(r"Remove-Item[^\n]*", retired) == [
        "Remove-Item -LiteralPath $path -Force", "Remove-Item -LiteralPath $folder -Force"]


def test_windows_uninstaller_follows_the_manifest_and_the_same_key_shapes() -> None:
    text = (ROOT / "uninstall.ps1").read_text(encoding="utf-8")
    shell = (ROOT / "uninstall.sh").read_text(encoding="utf-8")
    for shape in (r"^skills/seo(-[A-Za-z0-9_-]+)?$", r"^agents/seo-[A-Za-z0-9_-]+\.md$"):
        assert shape in text and shape in shell
    assert '".claude-seo-manifest"' in text
    # Every deletion sits behind a manifest entry or a name and frontmatter match.
    assert text.count("Remove-Item") == 5  # four calls and one comment
    assert text.count("Left in place (not installed by Claude SEO)") == 3
    legacy = text[text.index("No install manifest found"):]
    assert legacy.count("-ceq $name)) {") == 2 == legacy.count(".Contains(\" $name \")")


def test_windows_helpers_are_the_same_in_both_scripts() -> None:
    def helpers(script: str) -> str:
        text = (ROOT / script).read_text(encoding="utf-8")
        start = text.index("# Every skill and agent name")
        return text[start:text.index("    return ''\n}\n", start)]

    assert helpers("install.ps1") == helpers("uninstall.ps1")


@pytest.mark.parametrize(
    "script", [ROOT / "install.ps1", ROOT / "uninstall.ps1", *sorted(ROOT.glob("extensions/**/*.ps1"))],
    ids=lambda p: str(p.relative_to(ROOT)),
)
def test_powershell_brackets_balance(script: Path) -> None:
    """A rough stand-in for a parser: strings and comments out, then count."""
    text = re.sub(r"@'\n.*?\n'@|@\"\n.*?\n\"@", "''", script.read_text(encoding="utf-8"), flags=re.S)
    text = re.sub(r"'[^'\n]*'|\"(?:[^\"`$\n]|`.|\$\((?:[^()\n]|\([^()\n]*\))*\)|\$(?!\())*\"|(?m:(?<!\S)#.*$)", "", text)
    for opening, closing in ("{}", "()", "[]"):
        assert text.count(opening) == text.count(closing), (script.name, opening)
