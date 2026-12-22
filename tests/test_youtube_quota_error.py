"""A spent YouTube quota is not reported as a disabled API (both are HTTP 403)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
pytest.importorskip("googleapiclient")

import youtube_search  # noqa: E402
from googleapiclient.errors import HttpError  # noqa: E402
from httplib2 import Response  # noqa: E402

CALLS = [
    lambda: youtube_search.search_videos("seo", api_key="DUMMY"),
    lambda: youtube_search.get_video_details("abc", api_key="DUMMY"),
    lambda: youtube_search.get_channel_info("UC1", api_key="DUMMY"),
]


def _fail_with(monkeypatch, status: int, reason: str, uri: str = "https://youtube.googleapis.com/x") -> None:
    body = {"error": {"code": status, "message": "m", "errors": [{"reason": reason}]}}

    class Service:
        def __getattr__(self, _name):
            return lambda *a, **k: self

        def execute(self):
            raise HttpError(Response({"status": status}), json.dumps(body).encode(), uri=uri)

    monkeypatch.setattr(youtube_search, "build", lambda *a, **k: Service())


@pytest.mark.parametrize("call", CALLS)
def test_quota_exceeded_names_both_limits(monkeypatch, call) -> None:
    _fail_with(monkeypatch, 403, "quotaExceeded")
    error = call()["error"]
    assert "quota exceeded" in error and "100 searches" in error and "10,000 units" in error
    assert "Ensure the API is enabled" not in error


@pytest.mark.parametrize("call", CALLS)
def test_a_disabled_api_keeps_its_message(monkeypatch, call) -> None:
    _fail_with(monkeypatch, 403, "accessNotConfigured")
    assert "Ensure the API is enabled" in call()["error"]


def test_a_rate_limit_is_not_a_spent_quota(monkeypatch) -> None:
    _fail_with(monkeypatch, 403, "rateLimitExceeded")
    assert "rate limit" in CALLS[0]()["error"]


def test_403_in_the_address_is_not_a_status(monkeypatch) -> None:
    _fail_with(monkeypatch, 500, "backendError", uri="https://youtube.googleapis.com/x?q=403+429")
    assert CALLS[0]()["error"].startswith("YouTube API error:")
