"""Generative AI scope, missing positions, hourly data and known data problems."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
pytest.importorskip("googleapiclient")

import gsc_query  # noqa: E402

PROPERTY = "sc-domain:example.com"
OLD = {"start_date": "2026-11-20", "end_date": "2026-11-25"}


@pytest.fixture
def api(monkeypatch):
    """Records request bodies; answers the way Google does without a position."""
    bodies = []

    class Service:
        def searchanalytics(self):
            return self

        def query(self, siteUrl=None, body=None):
            bodies.append(json.loads(json.dumps(body)))
            row = {"clicks": 420, "impressions": 12500, "ctr": 0.0336}
            if body["dimensions"]:
                row["keys"] = ["https://example.com/guide"] * len(body["dimensions"])
            if body.get("scope") != "generativeAi" and body["type"] == "web":
                row["position"] = 5.04
            self.row = row
            return self

        def execute(self):
            return {"rows": [self.row]}

    monkeypatch.setattr(gsc_query, "_build_gsc_service", Service)
    return bodies


def test_generative_ai_scope_reaches_both_requests_without_a_position(api) -> None:
    result = gsc_query.query_search_analytics(PROPERTY, scope="generativeAi", **OLD)
    assert result["error"] is None and result["scope"] == "generativeAi"
    assert [b["scope"] for b in api] == ["generativeAi", "generativeAi"]
    assert api[0]["dimensions"] == ["page"]
    assert result["rows"][0]["position"] is None and result["totals"]["position"] is None
    assert result["totals"]["clicks"] == 420 and result["quick_wins"] == []


def test_default_scope_is_not_sent_and_position_is_kept(api) -> None:
    result = gsc_query.query_search_analytics(PROPERTY, **OLD)
    assert all("scope" not in b for b in api)
    assert api[0]["dimensions"] == ["query", "page"]
    assert result["rows"][0]["position"] == 5.0 and len(result["quick_wins"]) == 1


@pytest.mark.parametrize("search_type", ["discover", "googleNews"])
def test_types_without_position_do_not_report_zero(api, search_type) -> None:
    result = gsc_query.query_search_analytics(PROPERTY, search_type=search_type, **OLD)
    assert api[0]["dimensions"] == ["page"]
    assert result["rows"][0]["position"] is None and result["totals"]["position"] is None


@pytest.mark.parametrize("kwargs", [
    {"dimensions": ["query"]},
    {"dimensions": ["page"], "filters": [{"dimension": "query", "expression": "x"}]},
    {"dimensions": ["page"], "search_type": "image"},
])
def test_unsupported_generative_ai_requests_are_refused_before_the_api(api, kwargs) -> None:
    result = gsc_query.query_search_analytics(PROPERTY, scope="generativeAi", **OLD, **kwargs)
    assert "generativeAi" in result["error"] and api == []


def test_hour_dimension_uses_hourly_all_and_a_short_window(api) -> None:
    result = gsc_query.query_search_analytics(PROPERTY, dimensions=["hour"])
    assert [b["dataState"] for b in api] == ["hourly_all", "hourly_all"]
    today = gsc_query._pacific_today().strftime("%Y-%m-%d")
    assert result["date_range"]["end"] == today
    assert not any("probably missing" in w for w in result["warnings"])
    old = gsc_query.query_search_analytics(PROPERTY, dimensions=["hour"], **OLD)
    assert any("probably missing, not zero" in w for w in old["warnings"])


def test_hour_with_final_data_is_refused(api) -> None:
    result = gsc_query.query_search_analytics(PROPERTY, dimensions=["hour"], data_state="final", **OLD)
    assert "hourly_all" in result["error"] and api == []


def _warnings(search_type, scope, start, end):
    return gsc_query._period_warnings(search_type, scope, "final", start, end)


def test_known_data_problems_warn_only_for_their_report() -> None:
    november = ("2026-11-10", "2026-11-10")
    assert len(_warnings("web", "generativeAi", *november)) == 1
    assert _warnings("web", "overall", *november) == []
    assert _warnings("discover", "generativeAi", *november) == []
    june = ("2026-06-24", "2026-06-24")
    assert len(_warnings("discover", "overall", *june)) == 1
    assert len(_warnings("discover", "generativeAi", *june)) == 1
    assert _warnings("web", "overall", *june) == []
    # Google restored the Search data of 2026-08-13 to 2026-08-17.
    assert _warnings("web", "generativeAi", "2026-08-13", "2026-08-17") == []


def test_dates_before_the_generative_ai_data_are_named(api) -> None:
    result = gsc_query.query_search_analytics(
        PROPERTY, scope="generativeAi", start_date="2026-05-01", end_date="2026-06-01")
    assert any("2026-05-18" in w for w in result["warnings"])


def test_the_query_passes_its_dimensions_to_the_data_warnings(api) -> None:
    """Only the inner function was tested, so the query could forget to pass them on."""
    def device_notes(dimensions):
        result = gsc_query.query_search_analytics(
            PROPERTY, scope="generativeAi", search_type="discover", dimensions=dimensions, **OLD)
        return [w for w in result["warnings"] if "device" in w.lower()]

    assert len(device_notes(["device"])) == 1 and device_notes(["page"]) == []


def test_a_reached_row_limit_is_reported(api) -> None:
    assert gsc_query.query_search_analytics(PROPERTY, row_limit=1, **OLD)["row_limit_reached"] is True
    assert gsc_query.query_search_analytics(PROPERTY, row_limit=5, **OLD)["row_limit_reached"] is False


@pytest.mark.parametrize("argv, dimensions", [
    (["--scope", "generativeAi"], ["page"]),
    (["--scope", "generativeAi", "--dimensions", "country"], ["country"]),
    ([], ["query", "page"]),
])
def test_cli_passes_scope_and_picks_dimensions(api, monkeypatch, capsys, argv, dimensions) -> None:
    monkeypatch.setattr(sys, "argv", ["gsc_query.py", "--property", PROPERTY, "--json", *argv])
    gsc_query.main()
    assert json.loads(capsys.readouterr().out)["error"] is None
    assert api[0]["dimensions"] == dimensions
    assert api[0].get("scope") == ("generativeAi" if argv else None)


def test_report_repeats_the_data_errors_found_by_the_query():
    import google_report

    known = {"warnings": ["GSC logging error reduced Discover clicks.", "row note"],
             "date_range": {"start": "2026-05-01", "end": "2026-05-31"}}
    assert google_report._gsc_anomaly_warning(known) == "GSC logging error reduced Discover clicks."
    old_export = {"date_range": {"start": google_report.GSC_ANOMALY_START, "end": google_report.GSC_ANOMALY_END}}
    assert google_report._gsc_anomaly_warning(old_export) == google_report.GSC_ANOMALY_WARNING
