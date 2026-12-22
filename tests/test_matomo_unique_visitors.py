"""Unique visitors of a date range are never the sum of the daily counts (#613).

One person who comes on seven days is one unique visitor. Matomo has no such
count for a date range by default (https://matomo.org/faq/how-to/faq_113/), so
the report says null and why, and keeps the daily sum under its own name.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import matomo_report as report  # noqa: E402

SEVEN_DAYS = {f"2026-12-{day:02d}": {"nb_visits": 1, "nb_uniq_visitors": 1} for day in range(1, 8)}


def _organic(monkeypatch, daily, range_reply, days=7):
    def request(url, token, params, **kwargs):
        if params["method"] != "API.get":
            return report._envelope("success", [])
        if params["period"] == "range":
            assert params["segment"] == "referrerType==search"
            assert "nb_uniq_visitors" in params["columns"].split(",")
            return range_reply
        return report._envelope("success", daily)

    monkeypatch.setattr(report, "_request", request)
    result = report.organic_traffic_report("1", "https://m.example", "t", days=days)
    assert result["status"] == "success"
    return result["data"]


def test_one_person_on_seven_days_is_one_unique_visitor(monkeypatch):
    data = _organic(monkeypatch, SEVEN_DAYS,
                    report._envelope("success", {"nb_visits": 7, "nb_uniq_visitors": 1}))
    assert data["totals"]["unique_visitors"] == 1
    assert data["totals"]["daily_unique_visitors_sum"] == 7
    assert "unique_visitors_note" not in data


@pytest.mark.parametrize("reply", [{"nb_visits": 7}, {"value": 7}, [], None])
def test_no_range_count_is_null_with_a_note(monkeypatch, reply):
    data = _organic(monkeypatch, SEVEN_DAYS, report._envelope("success", reply))
    assert data["totals"]["unique_visitors"] is None
    assert data["totals"]["daily_unique_visitors_sum"] == 7
    assert "enable_processing_unique_visitors_range" in data["unique_visitors_note"]


def test_a_failed_range_query_keeps_the_report_and_says_why(monkeypatch):
    data = _organic(monkeypatch, SEVEN_DAYS, report._envelope("error", None, "Matomo HTTP 500"))
    assert data["totals"]["visits"] == 7
    assert data["totals"]["unique_visitors"] is None
    assert "Matomo HTTP 500" in data["unique_visitors_note"]


def test_a_real_zero_stays_zero(monkeypatch):
    data = _organic(monkeypatch, {}, report._envelope("success", {"nb_uniq_visitors": 0}))
    assert data["totals"]["unique_visitors"] == 0
    assert "unique_visitors_note" not in data


def test_a_day_without_a_visitor_count_is_unknown(monkeypatch):
    daily = {**SEVEN_DAYS, "2026-12-03": {"nb_visits": 1}}
    data = _organic(monkeypatch, daily, report._envelope("success", {}))
    assert data["daily_data"][2]["unique_visitors"] is None
    assert data["totals"]["daily_unique_visitors_sum"] is None


def test_average_divides_by_the_requested_days(monkeypatch):
    # Matomo sends an empty list for a day without visits, and that day counts.
    daily = {"2026-12-01": {"nb_visits": 7}, **{f"2026-12-{d:02d}": [] for d in range(2, 15)}}
    data = _organic(monkeypatch, daily, report._envelope("success", {}), days=14)
    assert data["totals"]["avg_daily_visits"] == 0.5


def test_human_output_says_not_available(monkeypatch, capsys):
    data = _organic(monkeypatch, SEVEN_DAYS, report._envelope("success", {}))
    report._print_human({"data": data}, "organic")
    out = capsys.readouterr().out
    assert "Unique Visitors: not available" in out
    assert "Note: Matomo returned no unique visitor count" in out
