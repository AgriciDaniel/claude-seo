"""PageSpeed savings and diagnostics follow the Lighthouse 13 audit ids.

The fixture is a trimmed copy of Lighthouse's own sample report. Lighthouse 13
removed dom-size, render-blocking-resources and others, and moved the savings
from details.overallSavingsMs to metricSavings, so the list came out empty.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
pytest.importorskip("requests")

import pagespeed_check  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "lighthouse_13_9_sample_performance.json"


def _run(monkeypatch, lighthouse: dict) -> dict:
    response = Mock(status_code=200)
    response.json.return_value = {"lighthouseResult": lighthouse}
    monkeypatch.setattr(pagespeed_check, "validate_url", lambda url: True)
    monkeypatch.setattr(pagespeed_check.requests, "get", lambda *a, **k: response)
    result = pagespeed_check.run_pagespeed("https://example.com")
    assert result["error"] is None
    return result


@pytest.fixture
def sample() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_savings_come_from_the_insight_audits(monkeypatch, sample) -> None:
    result = _run(monkeypatch, sample)
    assert [(o["id"], o["savings_ms"], o["savings_metric"]) for o in result["opportunities"]] == [
        ("render-blocking-insight", 850, "FCP"),
        ("cache-insight", 600, "LCP"),
    ]
    # The keys google_report.py reads.
    for item in result["opportunities"]:
        assert item["title"] and isinstance(item["savings_ms"], (int, float))


def test_whole_page_blocking_time_is_not_called_a_saving(monkeypatch, sample) -> None:
    # The sample gives mainthread-work-breakdown metricSavings of all the page's TBT.
    assert sample["audits"]["mainthread-work-breakdown"]["metricSavings"] == {"TBT": 1050}
    result = _run(monkeypatch, sample)
    assert "mainthread-work-breakdown" not in {o["id"] for o in result["opportunities"]}
    # It is still reported as a failed audit.
    assert "mainthread-work-breakdown" in {a["id"] for a in result["failed_audits"]}


def test_every_listed_diagnostic_exists_in_the_sample(monkeypatch, sample) -> None:
    result = _run(monkeypatch, sample)
    assert {d["id"] for d in result["diagnostics"]} == set(pagespeed_check.DIAGNOSTIC_AUDIT_IDS)
    insights = {audit_id for audit_id in sample["audits"] if audit_id.endswith("-insight")}
    assert insights <= set(pagespeed_check.DIAGNOSTIC_AUDIT_IDS)


def test_passed_and_unscored_audits_give_no_savings(monkeypatch) -> None:
    result = _run(monkeypatch, {"audits": {
        "cache-insight": {"score": 1, "metricSavings": {"LCP": 600}},
        "image-delivery-insight": {"score": None, "metricSavings": {"LCP": 600}},
        "cls-culprits-insight": {"score": 0, "metricSavings": {"CLS": 0.4}},
    }})
    assert result["opportunities"] == []


def test_older_overall_savings_still_work(monkeypatch) -> None:
    result = _run(monkeypatch, {"audits": {"unused-javascript": {
        "title": "Reduce unused JavaScript", "score": 0.5,
        "details": {"type": "opportunity", "overallSavingsMs": 300},
    }}})
    assert [(o["id"], o["savings_ms"]) for o in result["opportunities"]] == [("unused-javascript", 300)]
