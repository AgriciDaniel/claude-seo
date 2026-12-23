"""CrUX scripts report the experimental soft navigation metrics, marked as such."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
pytest.importorskip("requests")

import crux_history  # noqa: E402
import pagespeed_check  # noqa: E402

LCP = "largest_contentful_paint"
SOFT_LCP = "experimental_largest_contentful_paint_with_softnavs"
SOFT_CLS = "experimental_cumulative_layout_shift_with_softnavs"


@pytest.fixture
def api(monkeypatch):
    sent = []

    def install(module, metrics):
        response = Mock(status_code=200)
        response.json.return_value = {"record": {"metrics": metrics}}
        monkeypatch.setattr(module, "validate_url", lambda url: True)
        monkeypatch.setattr(
            module.requests, "post", lambda *a, **k: sent.append(k["json"]) or response
        )
        return sent

    return install


def test_history_keeps_soft_navigations_apart(api) -> None:
    api(crux_history, {
        LCP: {"percentilesTimeseries": {"p75s": [3000] * 8}},
        SOFT_LCP: {"percentilesTimeseries": {"p75s": [2000] * 4 + [1000] * 4}},
        SOFT_CLS: {"percentilesTimeseries": {"p75s": ["0.05"] * 8}},
    })
    result = crux_history.query_history("https://example.com", "DUMMY")
    assert set(result["metrics"]) == set(result["trends"]) == {LCP}
    assert result["soft_navigation_metrics"][SOFT_LCP]["latest_p75"] == 1000
    assert result["soft_navigation_metrics"][SOFT_CLS]["latest_p75"] == 0.05
    assert result["soft_navigation_trends"][SOFT_LCP]["direction"] == "improving"
    assert "experimental" in result["soft_navigation_trends"][SOFT_LCP]["label"]


def test_weeks_are_sent_only_when_asked_for(api) -> None:
    sent = api(crux_history, {})
    crux_history.query_history("https://example.com", "DUMMY")
    crux_history.query_history("https://example.com", "DUMMY", weeks=40)
    assert "collectionPeriodCount" not in sent[0]
    assert sent[1]["collectionPeriodCount"] == 40
    assert "between 1 and 40" in crux_history.query_history(
        "https://example.com", "DUMMY", weeks=41)["error"]
    assert len(sent) == 2


def test_daily_values_are_rated_and_marked_experimental(api) -> None:
    api(pagespeed_check, {
        LCP: {"percentiles": {"p75": 3000}},
        SOFT_LCP: {"percentiles": {"p75": 2000}},
        SOFT_CLS: {"percentiles": {"p75": "0.30"}},
    })
    metrics = pagespeed_check.query_crux("https://example.com", "DUMMY")["metrics"]
    assert "experimental" not in metrics[LCP]
    assert metrics[SOFT_LCP]["rating"] == "good" and metrics[SOFT_LCP]["experimental"]
    assert "experimental" in metrics[SOFT_LCP]["label"]
    assert metrics[SOFT_CLS]["p75"] == 0.3 and metrics[SOFT_CLS]["rating"] == "poor"


def test_an_unreadable_cls_is_left_out_not_zero(api) -> None:
    api(pagespeed_check, {"cumulative_layout_shift": {"percentiles": {"p75": "n/a"}}})
    assert pagespeed_check.query_crux("https://example.com", "DUMMY")["metrics"] == {}
