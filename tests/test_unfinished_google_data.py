"""Google says when a report is unfinished or cut. The scripts pass that on.

Search Console: https://developers.google.com/webmaster-tools/v1/searchanalytics/query and
https://searchconsole.googleapis.com/$discovery/rest?version=v1 (they spell the field differently).
Analytics: https://analyticsdata.googleapis.com/$discovery/rest?version=v1beta. Read 2026-12-23.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
pytest.importorskip("googleapiclient")
pytest.importorskip("google.analytics.data_v1beta")

import ga4_report  # noqa: E402
import google_report  # noqa: E402
import gsc_query  # noqa: E402
from google.analytics.data_v1beta.types import ResponseMetaData, RunReportResponse  # noqa: E402

PERIOD = {"start_date": "2026-12-10", "end_date": "2026-12-22"}


def _gsc(monkeypatch, metadata, **kwargs) -> dict:
    service = Mock()
    answer = {"rows": [{"keys": ["2026-12-10"], "clicks": 1, "impressions": 2, "ctr": 0.5, "position": 1.0}]}
    service.searchanalytics().query().execute.return_value = {**answer, **({"metadata": metadata} if metadata else {})}
    monkeypatch.setattr(gsc_query, "_build_gsc_service", lambda: service)
    return gsc_query.query_search_analytics("sc-domain:example.com", **PERIOD, **kwargs)


@pytest.mark.parametrize("name", ["first_incomplete_date", "firstIncompleteDate"])
def test_the_first_unfinished_day_is_named(monkeypatch, name) -> None:
    result = _gsc(monkeypatch, {name: "2026-12-21"}, dimensions=["date"], data_state="all")
    notes = [w for w in result["warnings"] if "2026-12-21" in w]
    assert len(notes) == 1 and "still being collected" in notes[0] and "not a fall" in notes[0]
    assert google_report._gsc_anomaly_warning(result) == notes[0]


@pytest.mark.parametrize("name", ["first_incomplete_hour", "firstIncompleteHour"])
def test_the_first_unfinished_hour_is_named(monkeypatch, name) -> None:
    result = _gsc(monkeypatch, {name: "2026-12-22T09:00:00-08:00"}, dimensions=["hour"])
    assert any("2026-12-22T09:00:00-08:00" in w for w in result["warnings"])


def test_finished_search_data_has_no_such_note(monkeypatch) -> None:
    for metadata in (None, {}):
        result = _gsc(monkeypatch, metadata, dimensions=["date"])
        assert not any("still being collected" in w for w in result["warnings"])


REPORTS = ("organic", "top-pages", "device", "country")


def _ga4(monkeypatch, capsys, report, metadata) -> tuple[dict, str]:
    client = Mock()
    client.run_report.return_value = RunReportResponse(metadata=metadata)
    monkeypatch.setattr(ga4_report, "_build_ga4_client", lambda: client)
    monkeypatch.setattr(sys, "argv", ["ga4_report.py", "--property", "1", "--report", report, "--json"])
    ga4_report.main()
    captured = capsys.readouterr()
    return json.loads(captured.out), captured.err


@pytest.mark.parametrize("report", REPORTS)
@pytest.mark.parametrize(("field", "word"), [
    ({"data_loss_from_other_row": True}, "(other)"),
    ({"subject_to_thresholding": True}, "threshold"),
    ({"data_truncation_reasons": [{}]}, "cut"),
])
def test_every_analytics_report_names_missing_data_once(monkeypatch, capsys, report, field, word) -> None:
    result, err = _ga4(monkeypatch, capsys, report, ResponseMetaData(**field))
    assert len(result["warnings"]) == 1 and word in result["warnings"][0]
    assert result["warnings"][0] in err


@pytest.mark.parametrize("request_number", [0, 1, 2], ids=["daily", "totals", "top pages"])
def test_each_answer_of_the_organic_report_is_read(monkeypatch, capsys, request_number) -> None:
    """The report asks three times. Rows under (other) are likeliest in the answer on top pages."""
    client = Mock()
    answers = [RunReportResponse() for _ in range(3)]
    answers[request_number] = RunReportResponse(metadata=ResponseMetaData(data_loss_from_other_row=True))
    client.run_report.side_effect = answers
    monkeypatch.setattr(ga4_report, "_build_ga4_client", lambda: client)
    monkeypatch.setattr(sys, "argv", ["ga4_report.py", "--property", "1", "--report", "organic", "--json"])
    ga4_report.main()
    captured = capsys.readouterr()
    asked = client.run_report.call_args_list[2].args[0]
    assert client.run_report.call_count == 3 and "landingPage" in asked.dimensions[0].name
    assert len(json.loads(captured.out)["warnings"]) == 1 and "(other)" in captured.err


@pytest.mark.parametrize("report", REPORTS)
def test_complete_analytics_data_has_no_warning(monkeypatch, capsys, report) -> None:
    assert _ga4(monkeypatch, capsys, report, ResponseMetaData())[0]["warnings"] == []
