"""The Search Console report names what its rows are: queries, pages or both.

A ``--scope generativeAi`` export holds pages and no queries, but the client
report said "3 unique search queries" and put page addresses under "Query".
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import google_report  # noqa: E402


def _gsc(dimensions, keys, **extra):
    rows = [{"keys": list(k), "clicks": 4, "impressions": 90 - i, "ctr": 4.4, "position": 6.0,
             **dict(zip(dimensions, k))} for i, k in enumerate(keys)]
    return {
        "property": "sc-domain:example.com", "search_type": "web", "scope": "overall",
        "date_range": {"start": "2026-11-20", "end": "2026-12-17"},
        "totals": {"clicks": 12, "impressions": 300, "ctr": 4.0, "position": None},
        "totals_complete": True, "row_count": len(rows), "rows": rows,
        "quick_wins": [], "warnings": [], "error": None, **extra,
    }


def _ai_pages():
    gsc = _gsc(["page"], [(f"https://example.com/p{i}",) for i in range(3)], scope="generativeAi")
    for row in gsc["rows"]:
        row["position"] = None
    return gsc


def _html(tmp_path, gsc, report_type="gsc-performance"):
    data = {"gsc": gsc} if report_type == "full" else gsc
    result = google_report.generate_report(report_type, data, "example.com", tmp_path, "html")
    assert result["error"] is None
    text = Path(result["files"][0]).read_text(encoding="utf-8")
    # Only what a reader sees: no styles, scripts, comments, tags or embedded charts.
    text = re.sub(r"(?s)<(style|script)\b.*?</\1>|<!--.*?-->|<[^>]+>", " ", text)
    return " ".join(text.split())


@pytest.mark.parametrize("report_type", ["gsc-performance", "full"])
def test_generative_ai_pages_are_not_called_queries(tmp_path, report_type):
    text = _html(tmp_path, _ai_pages(), report_type)
    assert not re.search(r"(?i)\bquer(y|ies)\b", text), re.findall(r"(?i).{40}\bquer(?:y|ies)\b.{20}", text)
    assert "Pages Found" in text and "Page Detail Table" in text
    assert "https://example.com/p0" in text


@pytest.mark.parametrize("report_type", ["gsc-performance", "full"])
def test_scope_and_search_type_stand_beside_the_period(tmp_path, report_type):
    text = _html(tmp_path, _ai_pages(), report_type)
    assert ("Period: 2026-11-20 to 2026-12-17 | Scope: generative AI features only | "
            "Search type: web |") in text
    assert "Total Clicks (Generative AI)" in text


def test_overall_scope_is_named_too(tmp_path):
    text = _html(tmp_path, _gsc(["query"], [("mug",)], search_type="image"))
    assert "Scope: all results | Search type: image |" in text
    assert "(Generative AI)" not in text


def test_query_export_keeps_its_wording(tmp_path):
    text = _html(tmp_path, _gsc(["query"], [("mug",), ("cup",)]))
    assert "appeared in 2 unique search queries" in text
    assert "Queries Found" in text and "Query Detail Table" in text and "Queries in Top 10" in text


def test_query_and_page_rows_are_not_counted_as_unique_queries(tmp_path):
    keys = [("mug", "https://example.com/a"), ("mug", "https://example.com/b")]
    text = _html(tmp_path, _gsc(["query", "page"], keys))
    assert "unique search queries" not in text and "Queries Found" not in text
    assert "2 rows (query and page combinations)" in text
    assert "Rows Found" in text and "Query Detail Table" in text


def test_quick_win_names_the_query_when_the_page_comes_first(tmp_path):
    gsc = _gsc(["page", "query"], [("https://example.com/a", "mug")], quick_wins=[
        {"keys": ["https://example.com/a", "mug"], "position": 5.0, "impressions": 90, "clicks": 4}])
    wins = _html(tmp_path, gsc).split("Quick Wins (1 opportunities)")[1]
    assert "Query Position Impressions Clicks mug 5.0" in wins


def test_old_export_without_scope_or_names_still_reads_as_queries(tmp_path):
    gsc = _gsc([], [("mug",)])
    del gsc["scope"], gsc["search_type"]
    text = _html(tmp_path, gsc)
    assert "Query Detail Table" in text and "Scope:" not in text and "Search type:" not in text


def test_workbook_sheet_is_named_after_the_rows(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    result = google_report.generate_report("gsc-performance", _ai_pages(), "example.com", tmp_path, "xlsx")
    book = openpyxl.load_workbook(next(f for f in result["files"] if f.endswith(".xlsx")))
    assert "Queries" not in book.sheetnames
    assert [c.value for c in book["Pages"]["A"]][:2] == ["Page", "https://example.com/p0"]
