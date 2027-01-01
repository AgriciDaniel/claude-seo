"""Unique visitors are distinct over the report period, not additive by day."""

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import matomo_report as report  # noqa: E402

ARGS = ("7", "https://analytics.example.com", "token")
RETURNING = [{"ann"}] * 7
# Monday ann+bob, Tuesday nobody, Wednesday ann+cyd: 4 daily visitors, 3 people.
MIXED = [{"ann", "bob"}, set(), {"ann", "cyd"}]


class FakeMatomo:
    """Answers from a visit log (one set of visitor names per day).

    Response shapes follow Matomo's JSON renderer: a day without visits is an
    empty list, and an object with one remaining column becomes {"value": n}.
    ``range_uniques`` stands for enable_processing_unique_visitors_range.
    """

    def __init__(self, log, range_uniques=True, range_override=None):
        self.log, self.range_uniques = log, range_uniques
        self.range_override = range_override
        self.calls = []

    def __call__(self, url, token, params, timeout=0):
        self.calls.append(dict(params))
        visits = sum(len(day) for day in self.log)
        people = len(set().union(*self.log))
        if params["method"] == "API.get" and params["period"] == "day":
            start = date.fromisoformat(params["date"].split(",")[0])
            return report._envelope("success", {
                str(start + timedelta(days=i)): {
                    "nb_visits": len(day), "nb_uniq_visitors": len(day),
                    "nb_pageviews": len(day), "nb_actions": len(day),
                    "bounce_count": 0, "sum_visit_length": 10 * len(day),
                } if day else []
                for i, day in enumerate(self.log)
            })
        if params["method"] == "API.get":
            if self.range_override is not None:
                return self.range_override
            assert set(params["columns"].split(",")) >= {"nb_visits", "nb_uniq_visitors"}
            return report._envelope("success", {
                "nb_uniq_visitors": people, "nb_visits": visits,
            } if self.range_uniques else {"value": visits})
        key = "entry_" if params["method"] == "Actions.getEntryPageUrls" else ""
        one_day = len(self.log) == 1
        return report._envelope("success", [{
            "label": "row", f"{key}nb_visits": visits,
            (f"{key}nb_uniq_visitors" if one_day
             else f"sum_daily_{key}nb_uniq_visitors"): visits,
        }])


def install(monkeypatch, *args, **kwargs):
    matomo = FakeMatomo(*args, **kwargs)
    monkeypatch.setattr(report, "_request", matomo)
    return matomo


def organic(log):
    return report.organic_traffic_report(*ARGS, days=len(log))["data"]


@pytest.mark.parametrize("log,expected", [(RETURNING, 1), (MIXED, 3)])
def test_total_is_the_distinct_count_of_the_range(monkeypatch, log, expected):
    matomo = install(monkeypatch, log)
    data = organic(log)
    assert data["totals"]["unique_visitors"] == expected
    assert "enable_processing" not in data["unique_visitors_note"]  # landing pages only
    daily, total = matomo.calls[0], matomo.calls[1]
    assert (daily["period"], total["period"]) == ("day", "range")
    for key in ("idSite", "date", "segment"):
        assert total[key] == daily[key]


def test_total_is_null_with_a_note_when_matomo_does_not_count_ranges(monkeypatch):
    install(monkeypatch, RETURNING, range_uniques=False)
    data = organic(RETURNING)
    assert data["totals"]["unique_visitors"] is None
    assert "enable_processing_unique_visitors_range" in data["unique_visitors_note"]
    assert data["totals"]["visits"] == 7
    assert [day["unique_visitors"] for day in data["daily_data"]] == [1] * 7


@pytest.mark.parametrize("payload", [
    [], {}, {"nb_visits": 7}, {"nb_visits": 7, "nb_uniq_visitors": None},
    # Before 6.1 Matomo could return 0 for a period it never counted.
    {"nb_visits": 7, "nb_uniq_visitors": 0},
])
def test_missing_range_count_is_never_replaced(monkeypatch, payload):
    install(monkeypatch, RETURNING, range_override=report._envelope("success", payload))
    data = organic(RETURNING)
    assert data["totals"]["unique_visitors"] is None
    assert "unique_visitors_note" in data
    assert "unique_visitors_error" not in data


def test_single_day_uses_the_exact_daily_count(monkeypatch):
    """Matomo omits the range metric for a one-day range as well."""
    log = [{"ann", "bob"}]
    matomo = install(monkeypatch, log, range_uniques=False)
    data = organic(log)
    assert data["totals"]["unique_visitors"] == 2
    assert data["top_pages"][0]["unique_visitors"] == 2
    assert "unique_visitors_note" not in data
    assert len(matomo.calls) == 2


def test_period_without_visits_has_zero_visitors(monkeypatch):
    install(monkeypatch, [set(), set()], range_uniques=False)
    data = organic([set(), set()])
    assert data["totals"]["unique_visitors"] == 0
    assert data["totals"]["avg_daily_visits"] == 0.0


def test_daily_count_stays_unknown_when_matomo_omits_it(monkeypatch):
    def request(url, token, params):
        if params["period"] == "day":
            return report._envelope("success", {"2026-12-01": {"nb_visits": 5}})
        return report._envelope("success", [])

    monkeypatch.setattr(report, "_request", request)
    data = report.organic_traffic_report(*ARGS, days=1)["data"]
    assert data["daily_data"][0]["unique_visitors"] is None
    assert data["totals"]["unique_visitors"] is None


def test_averages_weight_days_by_visits_and_include_quiet_days(monkeypatch):
    daily = {
        "2026-12-01": {"nb_visits": 90, "nb_uniq_visitors": 80,
                       "bounce_count": 9, "sum_visit_length": 900},
        "2026-12-02": [],
        "2026-12-03": {"nb_visits": 10, "nb_uniq_visitors": 10,
                       "bounce_count": 9, "sum_visit_length": 1100},
    }

    def request(url, token, params):
        if params["period"] == "day":
            return report._envelope("success", daily)
        return report._envelope("success", [])

    monkeypatch.setattr(report, "_request", request)
    totals = report.organic_traffic_report(*ARGS, days=4)["data"]["totals"]
    assert totals["avg_daily_visits"] == 25.0  # 100 visits / 4 days
    assert totals["bounce_rate"] == 18.0  # 18 / 100, not the mean of 10% and 90%
    assert totals["avg_time_on_site"] == 20.0  # 2000 s / 100


@pytest.mark.parametrize("run,key", [
    (report.top_pages_report, "pages"),
    (report.device_breakdown, "devices"),
    (report.country_breakdown, "countries"),
    (report.referrers_report, "channels"),
])
def test_breakdown_rows_do_not_call_the_daily_sum_unique(monkeypatch, run, key):
    matomo = install(monkeypatch, RETURNING)
    data = run(*ARGS, days=7)["data"]
    assert data[key][0]["unique_visitors"] is None
    assert data[key][0]["sum_daily_unique_visitors"] == 7
    # No Matomo setting adds this count, so the note must not suggest one.
    assert "enable_processing" not in data["unique_visitors_note"]
    # The slow distinct count is only requested where it is reported.
    assert not [c for c in matomo.calls if c["method"] == "API.get" and c["period"] == "range"]

    install(monkeypatch, [{"ann", "bob"}])
    data = run(*ARGS, days=1)["data"]
    assert data[key][0]["unique_visitors"] == 2
    assert "unique_visitors_note" not in data


@pytest.mark.parametrize("json_output", [False, True])
def test_failed_range_query_keeps_the_rest_of_the_report(monkeypatch, capsys, json_output):
    install(monkeypatch, RETURNING,
            range_override=report._envelope("error", None, "Matomo request timed out after 30s"))
    monkeypatch.setenv("MATOMO_URL", ARGS[1])
    monkeypatch.setenv("MATOMO_API_TOKEN", "token")
    monkeypatch.setattr(sys, "argv", [
        "matomo_report.py", "organic", "--site-id", "7", "--days", "7",
    ] + (["--json"] if json_output else []))

    assert report.main() == 0

    out = capsys.readouterr().out
    if json_output:
        data = json.loads(out)["data"]
        assert data["totals"]["unique_visitors"] is None
        assert data["totals"]["visits"] == 7
        assert data["top_pages"][0]["visits"] == 7
        assert "timed out" in data["unique_visitors_error"]
    else:
        assert "Visits: 7 | Unique Visitors: unavailable" in out
        assert "timed out" in out
