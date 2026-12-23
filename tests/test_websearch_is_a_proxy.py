"""WebSearch is not Google's results page, so no skill may read SERP features from it.

Claude Code docs, read 2026-12-23: "WebSearch runs a query against Anthropic's web
search backend and returns result titles and URLs."
https://code.claude.com/docs/en/tools-reference
"""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FILES = ("skills/seo-sxo/SKILL.md", "skills/seo-cluster/SKILL.md", "agents/seo-sxo.md", "agents/seo-cluster.md")


def _flat(path: str) -> str:
    return " ".join((ROOT / path).read_text(encoding="utf-8").split())


@pytest.mark.parametrize("path", FILES)
def test_it_says_what_websearch_is_and_what_stays_not_measured(path: str) -> None:
    text = _flat(path)
    assert "WebSearch is a proxy, not Google's results page: it returns titles and URLs" in text
    rule = text[text.index("WebSearch is a proxy"):][:700]
    for feature in ("ads", "People Also Ask", "related searches", "AI Overview"):
        assert feature in rule, feature
    assert "not measured" in rule


@pytest.mark.parametrize(("path", "rule"), [
    ("skills/seo-sxo/SKILL.md", "3. Record SERP features, only from DataForSEO or the user:"),
    ("skills/seo-cluster/SKILL.md", "Without it use step 4 and tag them `inferred_question`, never `live_serp_paa`"),
    ("agents/seo-cluster.md", "no PAA question or SERP feature was reported from WebSearch"),
    ("agents/seo-sxo.md", "Use Google results from your prompt (DataForSEO or the user) when they are there."),
    ("agents/seo-sxo.md", 'table covering, measured or marked "not measured": AI Overview, Featured Snippet'),
    ("agents/seo-sxo.md", "featured snippet, packs and AI Overview, and never guess them."),
])
def test_the_step_itself_names_the_only_sources(path: str, rule: str) -> None:
    """The validator rejects `live_serp_paa` from WebSearch, but only a full audit runs it."""
    assert rule in _flat(path)


def test_the_old_instructions_are_gone() -> None:
    sxo, cluster = _flat("skills/seo-sxo/SKILL.md"), _flat("skills/seo-cluster/SKILL.md")
    assert "Search Google for the target keyword (WebSearch)" not in sxo
    assert "using WebSearch" not in _flat("agents/seo-sxo.md").split("### 3.")[0]
    assert "by how Google actually ranks them" not in cluster
    assert "Extract all PAA questions from SERP results" not in cluster


def test_a_cluster_plan_names_the_source_of_its_results() -> None:
    text = _flat("skills/seo-cluster/references/serp-overlap-methodology.md")
    assert "WebSearch results are not Google rankings" in text
