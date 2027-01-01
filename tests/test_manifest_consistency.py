"""
Tests that ensure the plugin's manifest and user-visible docs claim
counts that match reality on disk.

Background: this guard exists because the v1.9.7 release process suffered
two distinct skill-count drift incidents in a single release window. The
first was caught by manual reconciliation (pre-Phase-A); the second slipped
through when PR #56 merged a 21st core skill but the canonical phrasing
locked in Phase A was not re-run. v1.9.8 closes the systemic gap.

Tests run via `pytest tests/` and are wired into `.github/workflows/ci.yml`.
"""
import json
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_JSON = REPO_ROOT / ".claude-plugin" / "plugin.json"
MARKETPLACE_JSON = REPO_ROOT / ".claude-plugin" / "marketplace.json"
CITATION_CFF = REPO_ROOT / "CITATION.cff"
CODEX_PLUGIN_JSON = REPO_ROOT / ".codex-plugin" / "plugin.json"
AGENTS_MARKETPLACE_JSON = REPO_ROOT / ".agents" / "plugins" / "marketplace.json"


def _count_skill_dirs() -> int:
    """Count subdirectories of skills/ that contain a SKILL.md."""
    skills_dir = REPO_ROOT / "skills"
    return sum(
        1 for d in skills_dir.iterdir()
        if d.is_dir() and (d / "SKILL.md").is_file()
    )


def _count_agent_files() -> int:
    """Count agents/seo-*.md files."""
    agents_dir = REPO_ROOT / "agents"
    return sum(
        1 for f in agents_dir.iterdir()
        if f.is_file() and f.suffix == ".md" and f.name.startswith("seo-")
    )


def _extract_count(text: str, unit: str) -> int:
    """Find the first occurrence of 'N <unit>' in text and return N."""
    match = re.search(rf"(\d+)\s+{re.escape(unit)}", text)
    if not match:
        raise AssertionError(f"No '{unit}' count claim found in text")
    return int(match.group(1))


def test_plugin_json_skill_count_matches_disk():
    """plugin.json description's 'N sub-skills' claim must equal skills/ dir count."""
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    claimed = _extract_count(plugin["description"], "sub-skills")
    actual = _count_skill_dirs()
    assert claimed == actual, (
        f"plugin.json description claims {claimed} sub-skills "
        f"but disk has {actual}. "
        f"Update the description to match the new count."
    )


def test_plugin_json_description_fits_registry_limit():
    """plugin.json description must stay below the Claude plugin registry limit."""
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    assert len(plugin["description"]) < 500


def test_plugin_json_subagent_count_matches_disk():
    """plugin.json description's 'N sub-agents' claim must equal agents/ count."""
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    claimed = _extract_count(plugin["description"], "sub-agents")
    actual = _count_agent_files()
    assert claimed == actual, (
        f"plugin.json description claims {claimed} sub-agents "
        f"but disk has {actual}. "
        f"Update the description to match the new count."
    )


def test_marketplace_json_skill_count_matches_plugin_json():
    """marketplace.json plugin entry must claim the same skill count as plugin.json."""
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    marketplace = json.loads(MARKETPLACE_JSON.read_text(encoding="utf-8"))
    plugin_count = _extract_count(plugin["description"], "sub-skills")
    market_count = _extract_count(
        marketplace["plugins"][0]["description"], "sub-skills"
    )
    assert plugin_count == market_count, (
        f"plugin.json claims {plugin_count} sub-skills, "
        f"marketplace.json plugin entry claims {market_count}. "
        f"They must agree."
    )


def test_marketplace_json_subagent_count_matches_plugin_json():
    """marketplace.json plugin entry must claim the same sub-agent count as plugin.json."""
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    marketplace = json.loads(MARKETPLACE_JSON.read_text(encoding="utf-8"))
    plugin_count = _extract_count(plugin["description"], "sub-agents")
    market_count = _extract_count(
        marketplace["plugins"][0]["description"], "sub-agents"
    )
    assert plugin_count == market_count, (
        f"plugin.json claims {plugin_count} sub-agents, "
        f"marketplace.json plugin entry claims {market_count}. "
        f"They must agree."
    )


def test_canonical_phrasing_in_user_visible_docs():
    """.claude/CLAUDE.md and AGENTS.md must reference the canonical sub-skills count."""
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    canonical_count = _extract_count(plugin["description"], "sub-skills")
    target_phrase = f"{canonical_count} sub-skills"
    for filename in [".claude/CLAUDE.md", "AGENTS.md"]:
        path = REPO_ROOT / filename
        head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:120])
        assert target_phrase in head, (
            f"{filename} does not reference '{target_phrase}' in its first "
            f"120 lines. Update it to match plugin.json's canonical phrasing."
        )


def test_readme_gives_no_counts_of_skills_or_agents():
    """The numbers drift with every release and tell a reader nothing."""
    text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert not re.findall(r"\b\d+\s+(?:sub-|specialist )?(?:skills|agents)\b(?! at a time| work)", text)


def test_readme_and_privacy_name_every_declared_host():
    hosts = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))["network"]["hosts"]
    assert hosts == list(dict.fromkeys(hosts))
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    missing = [host for host in hosts if f"`{host}`" not in readme]
    assert not missing, f"README.md does not name {missing}"


def test_version_triangulation():
    """plugin.json version must equal CITATION.cff version."""
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    citation_text = CITATION_CFF.read_text(encoding="utf-8")
    citation_match = re.search(r"^version:\s*(\S+)", citation_text, re.MULTILINE)
    assert citation_match, "CITATION.cff has no 'version:' line"
    plugin_version = plugin["version"]
    citation_version = citation_match.group(1)
    assert plugin_version == citation_version, (
        f"plugin.json version is {plugin_version} but CITATION.cff has "
        f"{citation_version}. They must match every release."
    )


def test_pyproject_version_matches_plugin_json():
    """pyproject.toml version must equal plugin.json version.

    Background: pyproject.toml drifted to 1.9.6 while plugin.json was at
    1.9.8. The original triangulation test only covered CITATION.cff,
    so pyproject.toml drift slipped past CI. This guard closes that gap.
    """
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    pyproject_match = re.search(
        r'^version\s*=\s*"([^"]+)"', pyproject_text, re.MULTILINE
    )
    assert pyproject_match, "pyproject.toml has no 'version = \"...\"' line"
    plugin_version = plugin["version"]
    pyproject_version = pyproject_match.group(1)
    assert plugin_version == pyproject_version, (
        f"plugin.json version is {plugin_version} but pyproject.toml has "
        f"{pyproject_version}. Bump pyproject.toml on every release."
    )


def test_codex_manifest_version_matches_plugin_json():
    """.codex-plugin/plugin.json version must equal .claude-plugin/plugin.json.

    The Codex manifest (#567) is a second copy of the release version. Codex
    caches installs per version, so a missed bump would serve Codex users a
    stale label. This guard makes every release bump it with the others.
    """
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    codex = json.loads(CODEX_PLUGIN_JSON.read_text(encoding="utf-8"))
    assert codex.get("version") == plugin["version"], (
        f".codex-plugin/plugin.json version is {codex.get('version')!r} but "
        f".claude-plugin/plugin.json is {plugin['version']!r}. Bump "
        f".codex-plugin/plugin.json on every release."
    )


def test_install_scripts_default_tag_matches_plugin_version():
    """install.sh and install.ps1 default REPO_TAG must equal v{plugin version}.

    Background: install.sh and install.ps1 default tag was v1.9.0 while
    plugin.json shipped at 1.9.8 (4 missed bumps across v1.9.5/.6/.7/.8).
    Manual-install users via curl | bash got 8 versions stale. This guard
    forces the default tag to track plugin.json on every release.
    """
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    expected_tag = f"v{plugin['version']}"

    sh_text = (REPO_ROOT / "install.sh").read_text(encoding="utf-8")
    sh_match = re.search(
        r'REPO_TAG="\$\{CLAUDE_SEO_TAG:-([^}]+)\}"', sh_text
    )
    assert sh_match, "install.sh has no recognizable REPO_TAG default"
    sh_tag = sh_match.group(1)
    assert sh_tag == expected_tag, (
        f"install.sh default tag is {sh_tag} but plugin.json is at "
        f"version {plugin['version']} (expected {expected_tag}). "
        f"Bump install.sh's CLAUDE_SEO_TAG default on every release."
    )

    ps_text = (REPO_ROOT / "install.ps1").read_text(encoding="utf-8")
    ps_match = re.search(r"else\s*\{\s*'([^']+)'\s*\}", ps_text)
    assert ps_match, "install.ps1 has no recognizable RepoTag default"
    ps_tag = ps_match.group(1)
    assert ps_tag == expected_tag, (
        f"install.ps1 default tag is {ps_tag} but plugin.json is at "
        f"version {plugin['version']} (expected {expected_tag}). "
        f"Bump install.ps1's RepoTag default on every release."
    )


def _extract_section(text: str, heading: str) -> str:
    """Return the body of a `## <heading>` section, up to the next H2 heading or EOF."""
    pattern = rf"^## {re.escape(heading)}\b.*?(?=^## |\Z)"
    m = re.search(pattern, text, re.MULTILINE | re.DOTALL)
    return m.group(0) if m else ""


def test_orchestrator_sub_skills_list_matches_disk():
    """skills/seo/SKILL.md Sub-Skills numbered list must equal set(skills/*) minus orchestrator itself.

    Background: v1.9.8 CI guard checks README/CLAUDE/AGENTS but not the orchestrator's
    own canonical-phrasing source. PR #92 surfaced that the orchestrator had stale "21
    specialized" claims and the list included seo-firecrawl (extension-only). This
    guard closes that gap.
    """
    text = (REPO_ROOT / "skills" / "seo" / "SKILL.md").read_text(encoding="utf-8")
    section = _extract_section(text, "Sub-Skills")
    listed_list = re.findall(r"^\d+\.\s+\*\*(seo-[a-z-]+)\*\*", section, re.MULTILINE)
    assert len(listed_list) == len(set(listed_list)), (
        f"Duplicate entries in Sub-Skills list: "
        f"{[n for n in listed_list if listed_list.count(n) > 1]}"
    )
    listed = set(listed_list)
    on_disk = {
        d.name for d in (REPO_ROOT / "skills").iterdir()
        if d.is_dir() and (d / "SKILL.md").is_file()
    }
    # The orchestrator (`seo`) does not list itself.
    # seo-firecrawl is documented separately in an Optional Extensions subsection
    # because it lives only in extensions/, not in skills/.
    expected = on_disk - {"seo"}
    assert listed == expected, (
        f"Sub-Skills list != skills/ dir. "
        f"Missing from list: {sorted(expected - listed)}. "
        f"Extra in list: {sorted(listed - expected)}."
    )


def test_orchestrator_subagents_list_matches_disk():
    """skills/seo/SKILL.md Subagents bullet list must equal set(agents/seo-*.md), no duplicates.

    Background: same drift pattern as Sub-Skills. Codex round 3 review surfaced that
    the Subagents list was missing seo-flow (file on disk) and included seo-firecrawl
    (no agent file on disk).
    """
    text = (REPO_ROOT / "skills" / "seo" / "SKILL.md").read_text(encoding="utf-8")
    section = _extract_section(text, "Subagents")
    listed_list = re.findall(r"^- `(seo-[a-z-]+)`", section, re.MULTILINE)
    assert len(listed_list) == len(set(listed_list)), (
        f"Duplicate entries in Subagents list: "
        f"{[n for n in listed_list if listed_list.count(n) > 1]}"
    )
    listed = set(listed_list)
    on_disk = {
        p.stem for p in (REPO_ROOT / "agents").iterdir()
        if p.is_file() and p.suffix == ".md" and p.name.startswith("seo-")
    }
    assert listed == on_disk, (
        f"Subagents list != agents/ dir. "
        f"Missing from list: {sorted(on_disk - listed)}. "
        f"Extra in list: {sorted(listed - on_disk)}."
    )


def _extract_frontmatter(text: str) -> str:
    """Return the YAML frontmatter block (between the first two `---` lines).

    Returns the body between the delimiters (exclusive), or empty string if no
    frontmatter present. Scoping the regex search to this block prevents a
    fenced code example or later doc snippet from satisfying a metadata check.
    """
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.DOTALL)
    return m.group(1) if m else ""


def test_skill_metadata_versions_match_plugin_json():
    """Every SKILL.md metadata.version must equal plugin.json version (with community allowlist).

    Covers in-tree skills/*/SKILL.md and extension-mirror copies under
    extensions/*/skills/*/SKILL.md. Community contributions can be allowlisted
    to keep their own version cadence.

    Implementation note: parses the YAML frontmatter block specifically so that
    a fenced code example or later doc snippet showing `version: "x"` cannot
    satisfy the assertion after metadata.version has been removed from frontmatter.
    """
    # Community-contributed skills that maintain their own version cadence.
    # Each entry: skill name -> expected literal version string.
    # seo-content-brief was aligned to plugin.json (3.1.0) in the v3.1.0 polish pass.
    COMMUNITY_OVERRIDES: dict[str, str] = {}

    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    expected_default = plugin["version"]
    errors = []

    candidates = list((REPO_ROOT / "skills").glob("*/SKILL.md")) + list(
        (REPO_ROOT / "extensions").glob("*/skills/*/SKILL.md")
    )
    for skill_md in candidates:
        skill_name = skill_md.parent.name
        rel = skill_md.relative_to(REPO_ROOT)
        text = skill_md.read_text(encoding="utf-8")
        frontmatter = _extract_frontmatter(text)
        if not frontmatter:
            errors.append(f"{rel} has no YAML frontmatter block")
            continue
        # metadata.version is nested under `metadata:` and indented by 2 spaces
        match = re.search(
            r'^  version:\s*"([^"]+)"', frontmatter, re.MULTILINE
        )
        if not match:
            errors.append(f"{rel} has no metadata.version in frontmatter")
            continue
        actual = match.group(1)
        expected = COMMUNITY_OVERRIDES.get(skill_name, expected_default)
        if actual != expected:
            errors.append(f"{rel}: version is {actual}, expected {expected}")

    assert not errors, "Skill metadata.version drift:\n  " + "\n  ".join(errors)


def test_marketplace_metadata_and_author_parity():
    """marketplace.json metadata.description includes both counts; plugin entry author parities plugin.json.

    Author metadata is public, non-sensitive identity information. Keep the
    marketplace entry aligned with the plugin manifest without requiring an
    email address.
    """
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    mp = json.loads(MARKETPLACE_JSON.read_text(encoding="utf-8"))

    desc = mp["metadata"]["description"]
    desc_sub_skills = re.search(r"(\d+)\s+sub-skills", desc)
    desc_sub_agents = re.search(r"(\d+)\s+sub-agents", desc)
    assert desc_sub_skills, (
        f"marketplace.json metadata.description missing sub-skills count: {desc!r}"
    )
    assert desc_sub_agents, (
        f"marketplace.json metadata.description missing sub-agents count: {desc!r}"
    )

    plugin_desc = plugin["description"]
    plugin_sub_skills_match = re.search(r"(\d+)\s+sub-skills", plugin_desc)
    plugin_sub_agents_match = re.search(r"(\d+)\s+sub-agents", plugin_desc)
    assert plugin_sub_skills_match, "plugin.json description has no sub-skills count"
    assert plugin_sub_agents_match, "plugin.json description has no sub-agents count"

    assert desc_sub_skills.group(1) == plugin_sub_skills_match.group(1), (
        f"marketplace.json metadata.description claims {desc_sub_skills.group(1)} "
        f"sub-skills but plugin.json claims {plugin_sub_skills_match.group(1)}"
    )
    assert desc_sub_agents.group(1) == plugin_sub_agents_match.group(1), (
        f"marketplace.json metadata.description claims {desc_sub_agents.group(1)} "
        f"sub-agents but plugin.json claims {plugin_sub_agents_match.group(1)}"
    )

    plugin_entry = mp["plugins"][0]
    assert "author" in plugin_entry, (
        "marketplace.json plugin entry must have an author object"
    )
    p_author = plugin["author"]
    m_author = plugin_entry["author"]
    # Exact parity for the public fields. Email addresses are intentionally not
    # shipped in either manifest.
    assert "email" not in p_author
    assert "email" not in m_author
    for field in ("name", "url"):
        p_val = p_author.get(field)
        m_val = m_author.get(field)
        assert p_val, f"plugin.json author.{field} must be non-empty (was: {p_val!r})"
        assert m_val == p_val, (
            f"marketplace plugin entry author.{field} {m_val!r} != "
            f"plugin.json author.{field} {p_val!r}"
        )


def test_canonical_math_adds_up():
    """The canonical phrasing's parenthetical breakdown must sum to the headline count."""
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    desc = plugin["description"]
    headline_match = re.search(r"(\d+)\s+sub-skills\s+\(([^)]+)\)", desc)
    assert headline_match, (
        "plugin.json description must use the canonical 'N sub-skills (...)' "
        "phrasing with a parenthetical breakdown"
    )
    headline = int(headline_match.group(1))
    breakdown = headline_match.group(2)
    parts = [int(n) for n in re.findall(r"(\d+)\s+(?:core|orchestrator|framework|extension)", breakdown)]
    assert sum(parts) == headline, (
        f"plugin.json canonical phrasing breakdown {breakdown!r} sums to "
        f"{sum(parts)} but headline claims {headline}. Math must add up."
    )


def test_reference_files_have_at_least_one_link():
    """Every skills/*/references/*.md file must be cited somewhere in the repo.

    Guards against orphan reference files — docs on disk that no SKILL.md,
    agent, top-level doc, or other reference file actually links to. Catches
    drift like the v2.0.0-era incident where llmstxt-evidence.md landed in
    references/ but was reachable only through a sibling cross-link, not
    through its parent SKILL.md.

    Cross-skill references are legitimate (e.g. skills/seo/references/
    backlink-quality.md is cited from seo-backlinks/SKILL.md) so the search
    is repo-wide rather than per-parent-skill.

    Searches the full filename (`name.md`) and the Obsidian-style wikilink
    form (`[[name]]`) across: every SKILL.md, every agent .md, every doc/*.md,
    top-level README/CHANGELOG/CLAUDE/AGENTS/CONTRIBUTING, and every other
    reference file. Each reference is excluded from its own search.
    """
    ref_files = list((REPO_ROOT / "skills").glob("*/references/*.md"))
    if not ref_files:
        return  # no references at all — nothing to check

    search_paths: list[Path] = []
    search_paths += list((REPO_ROOT / "skills").glob("*/SKILL.md"))
    search_paths += list((REPO_ROOT / "agents").glob("*.md"))
    search_paths += list((REPO_ROOT / "docs").glob("*.md"))
    for doc in ("README.md", "CHANGELOG.md", ".claude/CLAUDE.md",
                "AGENTS.md", "CONTRIBUTING.md"):
        candidate = REPO_ROOT / doc
        if candidate.exists():
            search_paths.append(candidate)
    # Reference files can cite each other (e.g. via [[wikilink]]).
    search_paths += ref_files

    text_by_path = {p: p.read_text(encoding="utf-8") for p in search_paths}

    orphans = []
    for ref in ref_files:
        slug = ref.stem  # 'llmstxt-evidence'
        filename = ref.name  # 'llmstxt-evidence.md'
        wikilink = f"[[{slug}]]"
        found = False
        for other_path, text in text_by_path.items():
            if other_path == ref:
                continue
            if filename in text or wikilink in text:
                found = True
                break
        if not found:
            orphans.append(str(ref.relative_to(REPO_ROOT)))

    assert not orphans, (
        "Orphan reference files (on disk, not cited anywhere repo-wide):\n  "
        + "\n  ".join(orphans)
        + "\n\nFix: link the file from its parent SKILL.md, a related "
          "reference doc, or a top-level doc — or delete if obsolete."
    )


def test_claude_md_script_inventory_lists_every_tracked_script():
    import subprocess
    tracked = {
        path.rsplit("/", 1)[1]
        for path in subprocess.run(
            ["git", "-C", str(REPO_ROOT), "ls-files", "scripts/*.py"],
            capture_output=True, text=True, check=True,
        ).stdout.split()
    }
    listed = set(re.findall(r"^\s{4}([a-z0-9_]+\.py)\s", (REPO_ROOT / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"), re.M))
    assert tracked - listed == set(), f"unlisted scripts: {sorted(tracked - listed)}"
    assert listed - tracked == set(), f"listed but not shipped: {sorted(listed - tracked)}"


def test_no_nested_plugin_manifest_inside_the_plugin_root():
    """Claude Desktop skips a plugin whose folder holds another plugin.json (#344).

    The claude-seo marketplace entry uses ``source: "./"``, so the whole
    repository is the plugin folder. Only the root manifest may exist.
    """
    root_manifest = (REPO_ROOT / ".claude-plugin" / "plugin.json").resolve()
    nested = [
        p.relative_to(REPO_ROOT).as_posix()
        for p in REPO_ROOT.rglob("plugin.json")
        if p.parent.name == ".claude-plugin"
        and p.resolve() != root_manifest
        and not {".git", ".venv", "node_modules"} & set(p.relative_to(REPO_ROOT).parts)
    ]
    assert not nested, f"nested plugin manifests break Claude Desktop installs: {nested}"


def _offer_problems(market: dict) -> list[str]:
    """Say what a marketplace offers or retires beyond one plugin, claude-seo."""
    problems = []
    names = [entry["name"] for entry in market["plugins"]]
    if names != ["claude-seo"]:
        problems.append(f"offers {names}")
    for old, new in market.get("renames", {}).items():
        if (old, new) != ("seo-cockpit", None):
            problems.append(f"renames {old} to {new}")
    return problems


def test_marketplaces_offer_only_claude_seo():
    """One repository, one plugin. A second plugin broke Claude Desktop (#344).

    Several skills in one plugin are fine. A second entry is not, wherever its
    source points: another branch or repository counts too.
    """
    for path in (MARKETPLACE_JSON, AGENTS_MARKETPLACE_JSON):
        problems = _offer_problems(json.loads(path.read_text(encoding="utf-8")))
        assert not problems, f"{path.relative_to(REPO_ROOT)}: {problems}"
    entry = json.loads(MARKETPLACE_JSON.read_text(encoding="utf-8"))["plugins"][0]
    assert entry["source"] == "./"


def test_the_marketplace_retires_seo_cockpit():
    """Without this entry its users get a load error after a marketplace update.

    Keep it for good: Claude Code reads ``renames`` as a history that only grows
    (code.claude.com/docs/en/plugins/host-marketplace, read 2026-12-24).
    """
    market = json.loads(MARKETPLACE_JSON.read_text(encoding="utf-8"))
    assert market.get("renames") == {"seo-cockpit": None}


@pytest.mark.parametrize(("change", "problem"), [
    ({"plugins": [{"name": "claude-seo"}, {"name": "seo-cockpit"}]}, "offers ['claude-seo', 'seo-cockpit']"),
    ({"plugins": [{"name": "claude-seo"}, {"name": "other"}]}, "offers ['claude-seo', 'other']"),
    ({"renames": {"seo-cockpit": "claude-seo"}}, "renames seo-cockpit to claude-seo"),
    ({"renames": {"seo-cockpit": None, "claude-seo": None}}, "renames claude-seo to None"),
])
def test_a_second_plugin_or_another_rename_is_refused(change, problem):
    good = {"plugins": [{"name": "claude-seo"}], "renames": {"seo-cockpit": None}}
    assert _offer_problems(good) == []
    assert _offer_problems(good | change) == [problem]


def test_only_one_plugin_manifest_per_product():
    """One plugin.json for Claude Code and one for Codex, in any folder."""
    found = sorted(
        p.relative_to(REPO_ROOT).as_posix()
        for p in REPO_ROOT.rglob("plugin.json")
        if not {".git", ".venv", "node_modules"} & set(p.relative_to(REPO_ROOT).parts)
    )
    assert found == [".claude-plugin/plugin.json", ".codex-plugin/plugin.json"], found


def _second_plugin_in_text(name: str, text: str) -> list[str]:
    """Say where the text of one tracked file names or installs a second plugin."""
    if name == ".claude-plugin/marketplace.json":
        # The one allowed place: the key that retires it, with the value null.
        market = json.loads(text)
        if market.get("renames", {}).get("seo-cockpit", "") is None:
            del market["renames"]["seo-cockpit"]
        text = json.dumps(market)
    wrong = [f"{name}: names seo-cockpit"] if re.search(r"seo[-_ ]cockpit", text, re.I) else []
    return wrong + [f"{name}: installs {plugin}"
                    for plugin in re.findall(r"plugin install\s+([\w.-]+)@agricidaniel-claude-seo", text)
                    if plugin != "claude-seo"]


def test_no_text_offers_a_second_plugin():
    """No shipped text installs or names another plugin of this marketplace.

    The changelog and the contributor list may name the retired seo-cockpit:
    they are history. marketplace.json names it once, to retire it.
    """
    import subprocess
    tracked = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", "-z"],
        capture_output=True, text=True, check=True,
    ).stdout.split("\0")
    history = {"CHANGELOG.md", "CONTRIBUTORS.md"}
    wrong = []
    for name in filter(None, tracked):
        path = REPO_ROOT / name
        if name in history or name.startswith("tests/") or not path.is_file():
            continue
        wrong += _second_plugin_in_text(name, path.read_text(encoding="utf-8", errors="ignore"))
    assert not wrong, wrong


@pytest.mark.parametrize(("name", "text", "found"), [
    (".claude-plugin/marketplace.json", '{"renames": {"seo-cockpit": null}}', 0),
    (".claude-plugin/marketplace.json", '{"renames": {"seo-cockpit": "claude-seo"}}', 1),
    (".claude-plugin/marketplace.json", '{"plugins": [{"name": "seo-cockpit"}], "renames": {"seo-cockpit": null}}', 1),
    (".claude-plugin/marketplace.json", '{"metadata": {"description": "SEO Cockpit"}}', 1),
    (".agents/plugins/marketplace.json", '{"renames": {"seo-cockpit": null}}', 1),
    ("README.md", '"renames": {"seo-cockpit": null}', 1),
    ("README.md", "claude plugin install other@agricidaniel-claude-seo", 1),
    ("README.md", "claude plugin install claude-seo@agricidaniel-claude-seo", 0),
])
def test_the_old_name_is_allowed_only_where_it_is_retired(name, text, found):
    assert len(_second_plugin_in_text(name, text)) == found


def test_codex_manifest_identity_matches_plugin_json():
    """The Codex listing shows the same public identity as the Claude manifest.

    name, author (no email), homepage, repository and license are published
    under the owner's name in a second ecosystem, so they must not drift from
    .claude-plugin/plugin.json. Keywords may be a shorter list: OpenAI's
    submission page (developers.openai.com/plugins/deploy/submission) allows
    at most 25 keywords for public distribution, so the Codex list must be a
    subset of the Claude list, without duplicates, and within that limit.
    """
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    codex = json.loads(CODEX_PLUGIN_JSON.read_text(encoding="utf-8"))
    keywords = codex.get("keywords")
    assert isinstance(keywords, list) and keywords, "Codex keywords are missing"
    assert len(keywords) <= 25, (
        f".codex-plugin/plugin.json has {len(keywords)} keywords; "
        "OpenAI allows at most 25 for public submissions"
    )
    assert len(set(keywords)) == len(keywords), "duplicate Codex keywords"
    extra = sorted(set(keywords) - set(plugin["keywords"]))
    assert not extra, (
        f".codex-plugin/plugin.json keywords not in .claude-plugin/plugin.json: {extra}"
    )
    for field in ("name", "homepage", "repository", "license"):
        assert codex.get(field) == plugin.get(field), (
            f".codex-plugin/plugin.json {field} {codex.get(field)!r} != "
            f".claude-plugin/plugin.json {field} {plugin.get(field)!r}"
        )
    assert codex.get("author") == plugin["author"], (
        f".codex-plugin/plugin.json author {codex.get('author')!r} != "
        f".claude-plugin/plugin.json author {plugin['author']!r}"
    )
    assert "email" not in codex["author"]
    assert codex["interface"]["developerName"] == plugin["author"]["name"]


def test_codex_manifest_counts_match_plugin_json():
    """Every skill or agent count in the Codex text matches plugin.json.

    Catches "29 sub-skills", "29 skills", "20 sub-agents", "20 subagents" and
    "20 specialist agents" style wording alike.
    """
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    codex = json.loads(CODEX_PLUGIN_JSON.read_text(encoding="utf-8"))
    want = {
        "sub-skills": _extract_count(plugin["description"], "sub-skills"),
        "sub-agents": _extract_count(plugin["description"], "sub-agents"),
    }
    texts = {
        "description": codex["description"],
        "interface.longDescription": codex["interface"]["longDescription"],
    }
    found = 0
    for where, text in texts.items():
        for n, kind in re.findall(
            r"(\d+)\s+(?:specialist\s+)?(?:sub-?)?(skills|agents)\b", text, re.IGNORECASE
        ):
            found += 1
            unit = "sub-" + kind.lower()
            assert int(n) == want[unit], (
                f".codex-plugin/plugin.json {where} claims {n} {unit}, "
                f"plugin.json says {want[unit]}"
            )
    assert found, ".codex-plugin/plugin.json makes no count claim to check"


def test_codex_manifest_listing_fields_are_publishable():
    """Listing fields stay within OpenAI's documented limits and carry no placeholders.

    Limits from developers.openai.com/plugins/deploy/submission: displayName and
    shortDescription at most 30 characters, longDescription at most 4000,
    at most three defaultPrompt entries of at most 128 characters, https URLs,
    square icons of at least 48 px in PNG, JPEG, WebP or SVG.
    """
    codex = json.loads(CODEX_PLUGIN_JSON.read_text(encoding="utf-8"))
    iface = codex["interface"]
    for field in ("displayName", "shortDescription", "longDescription",
                  "developerName", "category", "capabilities",
                  "composerIcon", "logo"):
        assert iface.get(field), f"interface.{field} is required for Codex"
    assert len(iface["displayName"]) <= 30
    assert len(iface["shortDescription"]) <= 30
    assert len(iface["longDescription"]) <= 4000
    assert len(iface["developerName"]) <= 80
    prompts = iface.get("defaultPrompt", [])
    assert len(prompts) <= 3 and all(len(p) <= 128 for p in prompts)
    assert re.fullmatch(r"#[0-9A-Fa-f]{6}", iface.get("brandColor", "#000000"))

    blob = json.dumps(codex)
    placeholders = re.findall(r"example\.(?:com|org|net)|\.test\b|localhost", blob)
    assert not placeholders, f"placeholder hosts in the Codex listing: {placeholders}"
    urls = re.findall(r"https?://[^\s\"]+", blob)
    assert urls and all(u.startswith("https://") for u in urls), urls

    for field in ("composerIcon", "logo"):
        rel = iface[field]
        assert rel.startswith("./"), f"interface.{field} must be a ./ path"
        path = (REPO_ROOT / rel).resolve()
        assert path.is_relative_to(REPO_ROOT.resolve()) and path.is_file(), rel
        data = path.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{rel} is not a PNG"
        width, height = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        assert width == height and width >= 48, f"{rel} is {width}x{height}"
        assert data.endswith(b"IEND\xaeB`\x82"), f"{rel} has data after IEND"


def test_codex_manifest_does_not_load_claude_code_hooks():
    """Codex must not pick up hooks/hooks.json.

    Codex discovers hooks/hooks.json unless the manifest sets ``hooks``. Ours
    is written for Claude Code (tool-name matchers, exec-form ``args``), so the
    Codex manifest overrides discovery with an empty object and the README says
    the guards do not run under Codex.
    """
    codex = json.loads(CODEX_PLUGIN_JSON.read_text(encoding="utf-8"))
    assert codex.get("hooks") == {}, codex.get("hooks")
    assert codex.get("skills") == "./skills/"
    assert "mcpServers" not in codex and "apps" not in codex


def test_agents_marketplace_matches_claude_marketplace():
    """.agents/plugins/marketplace.json lists claude-seo from the repository root.

    It must use the same marketplace and plugin names as the Claude marketplace,
    so ``claude-seo@agricidaniel-claude-seo`` means the same thing everywhere,
    and carry the fields the Codex docs require on every entry.
    """
    claude_mp = json.loads(MARKETPLACE_JSON.read_text(encoding="utf-8"))
    agents_mp = json.loads(AGENTS_MARKETPLACE_JSON.read_text(encoding="utf-8"))
    codex = json.loads(CODEX_PLUGIN_JSON.read_text(encoding="utf-8"))
    assert agents_mp["name"] == claude_mp["name"]
    assert agents_mp["interface"]["displayName"] == codex["interface"]["displayName"]
    entries = {e["name"]: e for e in agents_mp["plugins"]}
    assert set(entries) == {"claude-seo"}, sorted(entries)
    entry = entries["claude-seo"]
    assert entry["source"] == {"source": "local", "path": "./"}
    assert entry["policy"]["installation"] in {"AVAILABLE", "INSTALLED_BY_DEFAULT", "NOT_AVAILABLE"}
    assert entry["policy"]["authentication"] in {"ON_INSTALL", "ON_USE"}
    assert entry["category"] == codex["interface"]["category"]
    claude_entry = next(e for e in claude_mp["plugins"] if e["name"] == "claude-seo")
    assert claude_entry.get("displayName") == codex["interface"]["displayName"]
