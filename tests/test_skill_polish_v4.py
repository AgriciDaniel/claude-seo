"""Layer-1 static CI guardrails for all 33 unique Claude SEO skills and agents."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN_VERSION = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["version"]

UNIQUE_SKILLS: list[Path] = sorted((ROOT / "skills").glob("*/SKILL.md")) + [
    ROOT / "extensions/firecrawl/skills/seo-firecrawl/SKILL.md",
    ROOT / "extensions/matomo/skills/seo-matomo/SKILL.md",
    ROOT / "extensions/unlighthouse/skills/seo-unlighthouse/SKILL.md",
]

ALL_SKILLS_AND_AGENTS: list[Path] = (
    sorted((ROOT / "skills").glob("*/SKILL.md"))
    + sorted((ROOT / "extensions").glob("*/skills/*/SKILL.md"))
    + sorted((ROOT / "agents").glob("*.md"))
    + sorted((ROOT / "extensions").glob("*/agents/*.md"))
)


def _frontmatter(text: str) -> str:
    match = re.match(r"^---\n(.*?)\n---\n", text, flags=re.DOTALL)
    assert match is not None, "missing YAML frontmatter"
    return match.group(1)


def test_unique_skill_inventory_covers_all_33_skills() -> None:
    assert len(UNIQUE_SKILLS) == 33


@pytest.mark.parametrize("path", UNIQUE_SKILLS, ids=lambda p: p.parent.name)
def test_every_unique_skill_has_aligned_metadata_and_top_security(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    fm = _frontmatter(text)
    version = re.search(r'^\s+version:\s*["\']?([^"\'\n]+)["\']?', fm, flags=re.MULTILINE)
    author = re.search(r"^\s+author:\s*(.+)$", fm, flags=re.MULTILINE)
    category = re.search(r"^\s+category:\s*(.+)$", fm, flags=re.MULTILINE)

    assert version and version.group(1).strip() == PLUGIN_VERSION, f"{path}: version mismatch"
    assert author and author.group(1).strip(), f"{path}: missing metadata.author"
    assert category and category.group(1).strip() == "seo", f"{path}: metadata.category != seo"

    sec_lines = [i for i, line in enumerate(text.splitlines(), 1) if line.strip() == "## Security"]
    assert len(sec_lines) == 1, f"{path}: expected one ## Security section, found {sec_lines}"
    assert sec_lines[0] <= 35, f"{path}: ## Security starts at line {sec_lines[0]} (>35)"


def test_no_leaked_internal_jargon_in_skills_or_agents() -> None:
    jargon = re.compile(r"\bIssue #\d+\b|\(Phase [A-E]\)|\(v2\.0\.0\)")
    hits = [
        (p.relative_to(ROOT).as_posix(), m.group(0))
        for p in ALL_SKILLS_AND_AGENTS
        for m in jargon.finditer(p.read_text(encoding="utf-8"))
    ]
    assert hits == [], hits


def test_no_word_count_or_domain_authority_estimation_contradictions() -> None:
    bad = re.compile(r"Estimate their domain authority|below minimum word counts", re.IGNORECASE)
    hits = [
        (p.relative_to(ROOT).as_posix(), m.group(0))
        for p in ALL_SKILLS_AND_AGENTS
        for m in bad.finditer(p.read_text(encoding="utf-8"))
    ]
    assert hits == [], hits


def test_google_skill_workflow_and_reference_only_commands() -> None:
    text = " ".join((ROOT / "skills/seo-google/SKILL.md").read_text(encoding="utf-8").split())
    assert "--type cwv-audit --data data.json" in text
    assert "--type gsc-performance" in text
    assert "--type indexation" in text
    assert "--type full --data {domain}-audit/audit-data.json --domain <domain> --output-dir {domain}-audit/" in text
    assert "`/seo google report <type>`" in text
    assert text.count("Reference-only (no bundled CLI script yet)") == 2


def test_image_gen_agent_is_reply_only_and_uses_aligned_thumbnail_threshold() -> None:
    for rel in ("agents/seo-image-gen.md", "extensions/banana/agents/seo-image-gen.md"):
        text = " ".join((ROOT / rel).read_text(encoding="utf-8").split())
        assert "create the report only inside it with Bash" not in text
        assert "never write untrusted page text through Bash" in text
        assert "under 50KB for thumbnails" in text


@pytest.mark.parametrize("rel", [
    "skills/seo-maps/SKILL.md",
    "skills/seo-local/SKILL.md",
    "extensions/firecrawl/skills/seo-firecrawl/SKILL.md",
])
def test_website_fetching_skills_do_not_recommend_unguarded_webfetch(rel: str) -> None:
    text = (ROOT / rel).read_text(encoding="utf-8")
    assert "WebFetch" not in text, rel


def test_seo_maps_agent_does_not_recommend_webfetch_checks() -> None:
    text = (ROOT / "agents/seo-maps.md").read_text(encoding="utf-8")
    assert "WebFetch checks" not in text


def test_seo_maps_spawn_rule_allows_tier0_free_in_audit() -> None:
    hub = " ".join((ROOT / "skills/seo/SKILL.md").read_text(encoding="utf-8").split())
    audit = " ".join((ROOT / "skills/seo-audit/SKILL.md").read_text(encoding="utf-8").split())
    assert "local business detected and DataForSEO MCP available" not in hub
    assert "local business AND DataForSEO MCP available" not in audit
    assert "otherwise runs Tier 0 free" in hub
    assert "otherwise it runs Tier 0 free" in audit
