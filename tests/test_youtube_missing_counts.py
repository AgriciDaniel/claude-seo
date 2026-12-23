"""A number that YouTube does not send is unknown, not 0.

https://youtube.googleapis.com/$discovery/rest?version=v3 (read 2026-12-23), subscriberCount:
"If hiddenSubscriberCount is true, this value is returned only to the channel owner."
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
pytest.importorskip("googleapiclient")

import youtube_search  # noqa: E402

THREAD = {"snippet": {"topLevelComment": {"snippet": {"authorDisplayName": "A", "textDisplay": "Hi"}}}}


@pytest.fixture
def youtube(monkeypatch):
    """Answers every call with one item that has the given statistics."""
    def start(statistics):
        class Service:
            def __getattr__(self, name):
                self.name = name if name != "list" else self.name
                return lambda *a, **k: self

            def execute(self):
                if self.name == "search":
                    return {"items": [{"id": {"videoId": "v"}, "snippet": {}}]}
                if self.name == "commentThreads":
                    return {"items": [THREAD]}
                return {"items": [{"id": "v", "snippet": {}, "statistics": statistics}]}

        monkeypatch.setattr(youtube_search, "build", lambda *a, **k: Service())
    return start


def _text(monkeypatch, capsys, command) -> str:
    monkeypatch.setattr(sys, "argv", ["youtube_search.py", command, "x"])
    monkeypatch.setenv("GOOGLE_API_KEY", "DUMMY")
    youtube_search.main()
    return capsys.readouterr().out


def test_missing_counts_are_null_in_every_command(youtube) -> None:
    youtube({"viewCount": "7"})
    video = youtube_search.search_videos("q", api_key="DUMMY")["videos"][0]
    assert (video["views"], video["likes"], video["comments"]) == (7, None, None)
    result = youtube_search.get_video_details("v", api_key="DUMMY")
    details = result["details"]
    assert (details["views"], details["likes"], details["comments_count"], details["favorites"]) == (7, None, None, None)
    assert result["comments"][0]["likes"] is None


@pytest.mark.parametrize("statistics", [
    {"viewCount": "7", "videoCount": "2", "hiddenSubscriberCount": True},
    {"viewCount": "7", "videoCount": "2", "hiddenSubscriberCount": True, "subscriberCount": "0"},
])
def test_a_hidden_subscriber_count_is_null(youtube, statistics) -> None:
    youtube(statistics)
    channel = youtube_search.get_channel_info("c", api_key="DUMMY")["channel"]
    assert (channel["subscribers"], channel["videos"], channel["views"]) == (None, 2, 7)


def test_a_real_zero_stays_zero(youtube) -> None:
    youtube({"viewCount": "0", "likeCount": "0", "subscriberCount": "0", "hiddenSubscriberCount": False})
    assert youtube_search.get_video_details("v", api_key="DUMMY")["details"]["likes"] == 0
    assert youtube_search.get_channel_info("c", api_key="DUMMY")["channel"]["subscribers"] == 0


def test_the_text_output_says_not_given(youtube, monkeypatch, capsys) -> None:
    youtube({"viewCount": "1234", "hiddenSubscriberCount": True})
    assert "1,234 views | not given likes" in _text(monkeypatch, capsys, "search")
    video = _text(monkeypatch, capsys, "video")
    assert "Views: 1,234 | Likes: not given | Comments: not given" in video and "[not given likes] A: Hi" in video
    assert "Subscribers: not given | Videos: not given | Views: 1,234" in _text(monkeypatch, capsys, "channel")
