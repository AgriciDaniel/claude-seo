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


# What each file must not say again, in any case and any line break. A match is an overstatement
# unless the sentence is one of ALLOWED, which says the opposite.
_LINK_RULE = (r"\b(?:target|require[sd]?|must|need|google)\b[^.|]{0,60}\blinks?\b[^.|]{0,20}\bper\b[^.|]{0,12}\bwords"
              r"|\blinks?\b[^.|]{0,20}\bper\b[^.|]{0,12}\bwords\b(?! is a check to look at, not a target)")
_CLOCK = (r"\b(?:with)?in (?:a few |a couple of |\d+(?: ?(?:-|to) ?\d+)? )?(?:hours?|days?)\b"
          r"|\bwill (?:drop|lose|fall|be (?:dropped|removed|deindexed))\b|\bimmediately (?:drops?|removes?|loses?)\b")
OVERSTATED = {
    "skills/seo-hreflang/SKILL.md": (
        r"\bcanonical\b[^.|]{0,80}\bignore[sd]?\b|\bignore[sd]?\b[^.|]{0,80}\bcanonical\b|google (?:ignores|requires)[^.|]{0,40}\b(?:hreflang|canonical)\b"
        r"|\bmust\b[^.|]{0,60}\bcanonical\b|hreflang on canonical urls[^|]{0,40}\b(?:or|otherwise)\b"),
    "skills/seo-content/SKILL.md": _LINK_RULE,
    "skills/seo-programmatic/SKILL.md": _LINK_RULE,
    "skills/seo-local/SKILL.md": _LINK_RULE,
    "skills/seo/references/quality-gates.md": (
        r"\blinks?\b[^.|]{0,20}\btargets?\b|\b(?:required|minimum|mandatory)\b[^.|]{0,30}\blinks\b|\blinks?\b[^.|]{0,40}google rule"),
    "skills/seo-drift/references/comparison-rules.md": _CLOCK,
    "scripts/drift_compare.py": _CLOCK,
}
ALLOWED = (
    "Google's guides to hreflang and to canonical URLs do not say that such tags are ignored",
    "Google will drop that page entirely",  # quoted from Google's page on noindex
)


def _overstatements(rel: str, text: str) -> list[str]:
    text = " ".join(text.split())
    for sentence in ALLOWED:
        text = text.replace(sentence, "")
    return [match[0] for match in re.finditer(OVERSTATED[rel], text, re.IGNORECASE)]


@pytest.mark.parametrize("rel", OVERSTATED)
def test_no_file_says_more_than_google(rel):
    assert _overstatements(rel, (ROOT / rel).read_text(encoding="utf-8")) == []


HREFLANG, LOCAL = "skills/seo-hreflang/SKILL.md", "skills/seo-local/SKILL.md"
GATES, DRIFT = "skills/seo/references/quality-gates.md", "scripts/drift_compare.py"
ROW = "| Hreflang on non-canonical URL | Recommended | Put hreflang on canonical URLs"
# (file, text that is there now or None to append, text that says too much). The first six are
# the ones that the second reader put back on 2026-12-25 while every test passed.
PUT_BACK = [
    (HREFLANG, "- Recommended: put hreflang on canonical URLs, and list only canonical URLs in a set",
     "- Recommended: put hreflang on canonical URLs. Must only appear on canonical URLs or Google ignores hreflang on "
     "non-canonical pages"),
    (HREFLANG, ROW + ", and list only canonical URLs in a set |", ROW + ", or Google ignores it |"),
    (LOCAL, None, "\n- Target 3-5 internal Links per 1,000 words as required by Google\n"),
    (GATES, "| Page Type | Usual internal links |", "| Page Type | Required internal links target (Google rule) |"),
    (DRIFT, "Google can drop the page from search results after the next crawl.",
     "Within days, Google drops the page from search results after the next crawl."),
    (DRIFT, "Rankings can drop after the next crawl.", "Rankings will drop within 48 hours after the next crawl."),
    (HREFLANG, None, "\n- hreflang MUST point to the canonical\n  URL\n"),
    (LOCAL, None, "\n- 3-5 internal\n  links per 1000 words\n"),
    ("skills/seo-content/SKILL.md", "is a check to look at, not a target", "is what Google wants"),
    ("skills/seo-programmatic/SKILL.md", "is a check to look at, not a target", "is the target"),
    (GATES, "| Page Type | Usual internal links |", "| Page Type | Internal Links Target |"),
    ("skills/seo-drift/references/comparison-rules.md", "after the next crawl of the page", "within a few days"),
]


@pytest.mark.parametrize("rel,now,stronger", PUT_BACK)
def test_each_overstatement_is_found_when_it_is_put_back(rel, now, stronger):
    text = (ROOT / rel).read_text(encoding="utf-8")
    assert now is None or text.count(now) == 1, "the text changed: update this case"
    assert _overstatements(rel, text) == []
    assert _overstatements(rel, text + stronger if now is None else text.replace(now, stronger))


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
