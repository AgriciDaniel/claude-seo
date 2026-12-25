"""Places that said more than Google's documentation does (pages read 2026-12-25)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = "https://developers.google.com/"


def _flat(rel: str) -> str:
    return " ".join((ROOT / rel).read_text(encoding="utf-8").split())


def test_hreflang_on_canonical_urls_is_a_recommendation_with_its_source():
    text = _flat("skills/seo-hreflang/SKILL.md")
    section = text[text.index("### 6. Canonical URL Alignment"):text.index("### 7.")]
    assert not re.search(r"\bmust\b|on that page is ignored", section)
    assert "must exactly match the page's canonical URL" not in text
    assert "Recommended" in section and "mixed signals" in section
    assert DOCS + "search/docs/crawling-indexing/consolidate-duplicate-urls" in section
    # The table of common mistakes repeats the rule.
    assert "| Hreflang on non-canonical URL | Recommended | Put hreflang on canonical URLs," in text


def test_drift_says_that_nothing_runs_on_a_schedule():
    intro = _flat("skills/seo-drift/SKILL.md").split("## Commands")[0]
    assert "no scheduler" in intro and "`/seo drift compare`" in intro


def test_drift_rules_wait_for_the_next_crawl_not_for_days():
    text = _flat("skills/seo-drift/references/comparison-rules.md")
    assert "within days" not in text
    assert text.count("after the next crawl") == 3
    assert "no scheduler" in text
    assert DOCS + "search/docs/crawling-indexing/block-indexing" in text
    assert DOCS + "crawling/docs/troubleshooting/http-status-codes" in text


def test_the_drift_script_says_the_same_as_its_rules():
    sys.path.insert(0, str(ROOT / "scripts"))
    import drift_compare

    assert "within days" not in _flat("scripts/drift_compare.py")
    noindex = drift_compare.rule_04_noindex_added({"robots": "index"}, {"meta_robots": "noindex"})
    assert noindex["triggered"] and "after the next crawl" in noindex["message"]
    for status, persists in ((404, False), (410, False), (429, True), (500, True), (503, True)):
        found = drift_compare.rule_08_status_code_error({"status_code": 200}, status)
        assert found["triggered"] and f"HTTP {status}" in found["message"]
        assert ("at first and drops it if the error persists" in found["message"]) is persists, status
        assert ("after the next crawl" in found["message"]) is not persists, status
    for status in (None, 200, 301):
        assert not drift_compare.rule_08_status_code_error({"status_code": 200}, status)["triggered"]


def test_the_link_numbers_of_the_quality_gates_are_a_check_not_a_target():
    text = _flat("skills/seo/references/quality-gates.md")
    section = text[text.index("## Internal Linking Guidelines"):text.index("### Anchor Text Rules")]
    assert "check to look at, not a target" in section and "Links Target" not in section
    assert DOCS + "search/docs/crawling-indexing/links-crawlable" in section


@pytest.mark.parametrize("skill", ["seo-content", "seo-programmatic", "seo-local"])
def test_links_per_1000_words_is_a_check_not_a_target(skill):
    lines = [line for line in (ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8").splitlines()
             if re.search(r"links? per 1,?000 words", line)]
    assert len(lines) == 1
    assert "check" in lines[0] and "not a target" in lines[0]
