"""Offline tests for protocol parsing, API boundaries and script references."""

import sys
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import agentic_check  # noqa: E402
import agentic_fix  # noqa: E402
import consistency_check  # noqa: E402
import keyword_planner  # noqa: E402
import lcp_subparts  # noqa: E402


def test_link_header_keeps_quoted_and_uri_commas():
    value = (r'</guide,a.md>; title="Intro, \"examples\", <x>; rel=fake"; '
             'rel="Alternate next"; type="Text/Markdown", </b>; rel=ard')
    assert agentic_check.parse_link_header(value) == [
        {"uri": "/guide,a.md", "rel": ["alternate", "next"], "type": "text/markdown"},
        {"uri": "/b", "rel": ["ard"], "type": ""},
    ]


def test_link_header_ignores_valueless_parameter_before_rel():
    value = '</a.md>; rel; rel="alternate"; type="text/markdown"'
    assert agentic_check.parse_link_header(value) == [
        {"uri": "/a.md", "rel": ["alternate"], "type": "text/markdown"},
    ]


@pytest.mark.parametrize("signal", ["", "  ", " , , "])
def test_content_signal_requires_a_directive(signal):
    assert agentic_check.parse_content_signal(signal)["issues"]
    with pytest.raises(ValueError, match="invalid signal"):
        agentic_fix.add_content_signal("User-agent: *\nAllow: /\n", signal)


def test_invalid_signal_cli_stops_without_writing(tmp_path, monkeypatch, capsys):
    source, target = tmp_path / "robots.txt", tmp_path / "draft.txt"
    source.write_text("User-agent: *\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["agentic_fix.py", "robots", "--file", str(source),
                                      "--signal", "  ", "--output", str(target)])
    with pytest.raises(SystemExit) as exc:
        agentic_fix.main()
    assert exc.value.code == 2
    assert "invalid signal" in capsys.readouterr().err
    assert not target.exists()


@pytest.mark.parametrize("payload", [b"<html>Unavailable</html>", b"\xff", b"null", b"[]", b'"oops"', b"42"])
def test_crux_response_must_be_a_json_object(monkeypatch, payload):
    monkeypatch.setattr(lcp_subparts, "google_api_key_headers", lambda _: {})
    monkeypatch.setattr(lcp_subparts.urllib.request, "urlopen", lambda *a, **kw: BytesIO(payload))
    result = lcp_subparts._query_crux("https://example.com/", "PHONE", "")
    assert isinstance(result, dict) and result.get("error")


@pytest.mark.parametrize("limit", [0, -1])
def test_nonpositive_limits_never_construct_an_ads_client(monkeypatch, limit):
    client = Mock(side_effect=AssertionError("unexpected API setup"))
    monkeypatch.setattr(keyword_planner, "_build_ads_client", client)
    result = keyword_planner.generate_keyword_ideas(["cup"], limit=limit)
    client.assert_not_called()
    assert result["ideas"] == []
    assert bool(result["error"]) == (limit < 0)


def test_hyphenated_references_are_checked_by_path(monkeypatch):
    present, absent = (f"scripts/{name}-tool.py" for name in ("present", "retired"))
    guide = f"{absent} {present}"
    monkeypatch.setattr(consistency_check, "read", lambda path: guide if path == "guide.md" else "")
    errors, _ = consistency_check.check_script_refs({"guide.md", present}, ["guide.md"])
    assert len(errors) == 1 and "retired-tool.py" in errors[0]
