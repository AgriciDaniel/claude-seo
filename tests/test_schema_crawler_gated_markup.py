"""Regression guards for crawler-gated structured data guidance (issue #518).

Some platforms serve Product/Offer structured data only to verified
search-engine crawlers (checked by IP / reverse DNS), so browser fetches,
third-party validators, and spoofed Googlebot/YandexBot User-Agent headers see
navigation markup only.

The seo-schema skill and agent, seo-audit's Schema & Structured Data section,
and seo-ecommerce's schema-completeness scoring must limit the "unverified"
result to cases with evidence of crawler gating (a vendor statement or blocked
or stripped responses), name gsc_inspect.py as the automated check and the Rich
Results Test as the manual check, and note that user-agent spoofing is not a
substitute.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

SEO_SCHEMA_SKILL = REPO_ROOT / "skills" / "seo-schema" / "SKILL.md"
SEO_SCHEMA_AGENT = REPO_ROOT / "agents" / "seo-schema.md"
SEO_AUDIT_SKILL = REPO_ROOT / "skills" / "seo-audit" / "SKILL.md"
SEO_ECOMMERCE_SKILL = REPO_ROOT / "skills" / "seo-ecommerce" / "SKILL.md"
SEO_ECOMMERCE_AGENT = REPO_ROOT / "agents" / "seo-ecommerce.md"

UNVERIFIED_STATUS = "not visible to non-crawler fetches; unverified for crawlers"


def _norm(text: str) -> str:
    """Collapse whitespace runs so prose rewraps do not break assertions."""
    return re.sub(r"\s+", " ", text).lower()


def _section(text: str, heading: str, next_heading: str) -> str:
    start = text.index(heading)
    end = text.index(next_heading, start + len(heading))
    return _norm(text[start:end])


def _assert_crawler_gating_guidance(block: str) -> None:
    assert "evidence of crawler gating" in block
    assert "vendor statement" in block
    assert "blocked or stripped responses" in block
    assert "gsc_inspect.py" in block
    assert "automated check" in block
    assert "rich results test" in block
    assert "manual check" in block
    assert UNVERIFIED_STATUS in block
    assert "user-agent spoofing is not a substitute" in block
    assert "hosted store" in block
    assert "on a hosted e-commerce platform" not in block
    assert "on hosted e-commerce platforms" not in block


def test_seo_schema_detection_guards_against_crawler_gated_false_positives() -> None:
    raw = SEO_SCHEMA_SKILL.read_text(encoding="utf-8")
    detection = _section(raw, "## Detection", "## Validation")
    _assert_crawler_gating_guidance(detection)
    assert '"${claude_plugin_root}/scripts/claude-seo" run gsc_inspect.py' in detection


def test_seo_schema_error_handling_mirrors_crawler_gated_caveat() -> None:
    raw = SEO_SCHEMA_SKILL.read_text(encoding="utf-8")
    error_handling = _section(raw, "## Error Handling", "## Security")
    _assert_crawler_gating_guidance(error_handling)


def test_seo_schema_agent_mirrors_crawler_gated_caveat() -> None:
    raw = SEO_SCHEMA_AGENT.read_text(encoding="utf-8")
    section = _section(raw, "### Crawler-Gated Markup:", "## Validation Checklist")
    _assert_crawler_gating_guidance(section)
    assert '"${claude_plugin_root}/scripts/claude-seo" run gsc_inspect.py' in section


def test_seo_audit_schema_category_mirrors_crawler_gated_caveat() -> None:
    raw = SEO_AUDIT_SKILL.read_text(encoding="utf-8")
    schema_section = _section(raw, "### Schema & Structured Data", "### Performance")
    _assert_crawler_gating_guidance(schema_section)


def test_seo_ecommerce_schema_scoring_mirrors_crawler_gated_caveat() -> None:
    raw = SEO_ECOMMERCE_SKILL.read_text(encoding="utf-8")
    scoring_table = _section(raw, "### Scoring", "## 2. Google Shopping Intelligence")
    assert "unverified only when evidence of crawler gating exists" in scoring_table

    scoring = _section(raw, "### Schema Scoring", "## Cross-Skill Integration")
    _assert_crawler_gating_guidance(scoring)

    error_handling = _section(raw, "## Error Handling", "## Output Template")
    _assert_crawler_gating_guidance(error_handling)


def test_seo_ecommerce_agent_mirrors_crawler_gated_caveat() -> None:
    raw = SEO_ECOMMERCE_AGENT.read_text(encoding="utf-8")
    priorities = _section(raw, "## Analysis Priorities", "## Output Format")
    _assert_crawler_gating_guidance(priorities)
