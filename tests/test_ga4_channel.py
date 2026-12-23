"""ga4_report.py can report another channel, such as AI Assistant."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
pytest.importorskip("google.analytics.data_v1beta")

import ga4_report  # noqa: E402
from google.analytics.data_v1beta.types import RunReportResponse  # noqa: E402


@pytest.fixture
def client(monkeypatch):
    client = Mock()
    client.run_report.return_value = RunReportResponse()
    monkeypatch.setattr(ga4_report, "_build_ga4_client", lambda: client)
    return client


def _channels(client) -> set:
    return {
        call.args[0].dimension_filter.filter.string_filter.value
        for call in client.run_report.call_args_list
    }


@pytest.mark.parametrize("report", ["organic", "top-pages", "device", "country"])
@pytest.mark.parametrize("channel", [None, "AI Assistant"])
def test_every_report_filters_on_the_chosen_channel(client, monkeypatch, capsys, report, channel) -> None:
    argv = ["ga4_report.py", "--property", "1", "--report", report, "--json"]
    monkeypatch.setattr(sys, "argv", argv + (["--channel", channel] if channel else []))
    ga4_report.main()
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    expected = channel or "Organic Search"
    assert _channels(client) == {expected} and result["channel"] == expected
    # No rows is not proof of no traffic: the name may be wrong.
    assert "no rows" in result["note"] and expected in captured.err
    if channel:
        assert "organic" not in json.dumps(result).lower()


def test_text_output_names_the_channel(client, monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "argv", [
        "ga4_report.py", "--property", "1", "--channel", "AI Assistant"])
    ga4_report.main()
    out = capsys.readouterr().out
    assert "GA4 AI Assistant Traffic Report" in out and "Organic" not in out
