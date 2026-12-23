"""A position in WebSearch results is no Google ranking, from the agent's text to the report.

Claude Code docs, read 2026-12-23: "WebSearch runs a query against Anthropic's web search
backend and returns result titles and URLs." https://code.claude.com/docs/en/tools-reference
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import google_report  # noqa: E402
import validate_audit_data as vad  # noqa: E402

WEB = "WebSearch (zero-paid-tool fallback)"
PROXY_RANKS = ["Observed #4 (WebSearch)", "#7 (WebSearch)", "Not in top 10 (WebSearch)",
               "Position 4 via web search", "not found (web-search)"]
SHAPE = "skills/seo-audit/references/audit-deliverables.md"


def _data(section, /, **row) -> dict:
    return {"keyword_opportunities": {"data_source": section, "items": [{"keyword": "blue widgets", **row}]}}


def _errors(section, /, **row) -> list[str]:
    return vad.validate_audit_data(_data(section, **row))["errors"]


def _html_rank(section, /, **row) -> str:
    html = google_report._build_keyword_opportunities_section(_data(section, **row), 1)
    header = re.findall(r"<th>(.*?)</th>", html)
    cells = re.findall(r"<td>(.*?)</td>", html.split("<tbody>")[1])
    return cells[header.index("Current Ranking")]


def _xlsx_rank(tmp_path, section, /, **row):
    openpyxl = pytest.importorskip("openpyxl")
    path = google_report.generate_xlsx(_data(section, **row), "example.com", "full", tmp_path)
    header, first = list(openpyxl.load_workbook(path)["Keyword Opportunities"].iter_rows(values_only=True))[:2]
    return first[header.index("Current Ranking")]


@pytest.mark.parametrize("rank", PROXY_RANKS)
@pytest.mark.parametrize("source", [WEB, "GSC", "GSC + WebSearch", "SERP analysis", None])
def test_the_validator_rejects_a_websearch_position(source, rank: str) -> None:
    """Also under a measured source: the label on the value says where it came from."""
    for field in ("current_ranking", "current_position", "position", "rank"):
        assert any("not a Google ranking" in e and field in e for e in _errors(source, **{field: rank})), field


@pytest.mark.parametrize("rank", ["Observed #4", "Not in top 10", "Page 2", "#4"])
def test_a_rank_without_its_label_needs_a_measured_source(rank: str) -> None:
    assert _errors(WEB, current_ranking=rank) and _errors("SERP analysis", current_ranking=rank)
    assert _errors("GSC", current_ranking=rank) == []


def test_nothing_measured_is_valid_and_so_is_a_measured_rank() -> None:
    assert _errors(WEB, current_ranking=None, current_position=None) == []
    assert _errors(WEB, current_ranking="Not measured") == []
    assert _errors("DataForSEO", current_ranking=4) == []


def test_a_labelled_position_is_rejected_in_any_text_of_the_audit() -> None:
    data = {"categories": [{"name": "Content Quality", "score": None, "weight": 23, "findings": [
        {"title": "Weak page", "severity": "Low", "description": "The guide ranks #6 (WebSearch) for the term."}]}]}
    assert any("not a Google ranking" in e and "categories" in e for e in vad.validate_audit_data(data)["errors"])
    data["categories"][0]["findings"][0]["description"] = "WebSearch returned 7 results; #6 is a forum."
    assert not any("not a Google ranking" in e for e in vad.validate_audit_data(data)["errors"])


@pytest.mark.parametrize(("source", "row"), [
    *[(WEB, {"current_ranking": rank}) for rank in PROXY_RANKS],
    ("GSC", {"current_ranking": "Observed #4 (WebSearch)"}),
    (WEB, {"current_ranking": None, "position": 4}), (WEB, {"rank": "#4"}), (WEB, {}),
    ("GSC", {"current_ranking": 4, "source": "WebSearch"}),
    ("SERP analysis", {"current_ranking": "Not ranking"}), (None, {}), ("GSC", {}),
])
def test_both_reports_say_not_measured(tmp_path, source, row) -> None:
    """The reports can run with --skip-validation, so they need the rule too."""
    assert _html_rank(source, **row) == "Not measured"
    assert _xlsx_rank(tmp_path, source, **row) == "Not measured"


@pytest.mark.parametrize(("row", "shown"), [
    ({"current_ranking": 4}, "4"), ({"position": 7.2}, "7.2"), ({"current_position": 7}, "7"), ({"rank": "#3"}, "#3"),
    ({"current_ranking": "Not in top 100"}, "Not in top 100"),
])
def test_a_measured_rank_is_still_shown(tmp_path, row, shown: str) -> None:
    assert _html_rank("DataForSEO", **row) == shown
    assert str(_xlsx_rank(tmp_path, "DataForSEO", **row)) == shown
    assert _html_rank(WEB, source="GSC", **row) == shown, "the row's own source counts first"


def test_the_shape_that_agents_fill_in_offers_no_websearch_rank() -> None:
    text = (ROOT / SHAPE).read_text(encoding="utf-8")
    assert not re.search(r"(?i)(#\d+|top \d+)\s*\(\s*websearch", text)
    assert '"current_ranking": null' in text and '"serp_features": null' in text
    assert "hides live Google PAA boxes" not in text


@pytest.mark.parametrize("path", ["skills/seo-cluster/SKILL.md", "agents/seo-cluster.md", SHAPE])
def test_the_fallback_sets_every_ranking_field_to_null(path: str) -> None:
    text = " ".join((ROOT / path).read_text(encoding="utf-8").split())
    rule = text[text.index("WebSearch position is not a Google ranking") - 420:][:700]
    for field in ("`current_position`", "`current_ranking`", "`serp_features`"):
        assert field in rule, field
    assert "null" in rule and "top-10 SERP competition" not in text
