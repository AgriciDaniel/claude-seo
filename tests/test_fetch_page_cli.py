"""CLI output contracts for raw and rendered page fetching.

``--json`` routes both the raw (``--render never``) and rendered
(``--render auto``/``--render always``) fetch paths through
``render_page._json_summary`` so the emitted JSON has one shared key
set and one shared ``--max-text`` truncation contract, regardless of
which path produced the fetch. The raw path is mapped onto the
render_page result shape by ``fetch_page._as_render_result`` first.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
pytest.importorskip("requests")
import fetch_page  # noqa: E402
import render_page  # noqa: E402

_CONTENT = '<p>Café "hello"\n世界</p>' + "x" * 12000

RAW_RESULT = {
    "url": "https://example.com/final",
    "status_code": 200,
    "content": _CONTENT,
    "headers": {"Content-Type": "text/html; charset=utf-8"},
    "redirect_chain": ["https://example.com"],
    "redirect_details": [{"url": "https://example.com", "status_code": 301}],
    "error": None,
}

# A complete render_page() result contract (every key render_page() promises
# in its module docstring), so the "rendered" fixture branch matches the raw
# branch's key set once both go through fetch_page._as_render_result /
# render_page._json_summary.
RENDERED_RESULT = {
    "url": "https://example.com/final",
    "status_code": 200,
    "content": _CONTENT,
    "raw_content": _CONTENT,
    "is_spa": True,
    "extracted_text": "Cafe hello",
    "publication_date": None,
    "accessibility_tree": None,
    "accessibility_error": None,
    "accessibility_partial": False,
    "headers": {"Content-Type": "text/html; charset=utf-8"},
    "redirect_chain": [{"url": "https://example.com", "status_code": 301}],
    "console_errors": [],
    "render_diagnostics": [],
    "render_engine": "playwright-chromium",
    "render_ms": 12.5,
    "mode_used": "rendered",
    "too_large": False,
    "error": None,
}


@pytest.fixture(params=["never", "auto", "always"])
def fetch_result(request, monkeypatch):
    """Mock the raw or rendered fetcher (no network, no browser)."""
    if request.param == "never":
        result = dict(RAW_RESULT)
        monkeypatch.setattr(fetch_page, "fetch_page", lambda *a, **kw: dict(result))
    else:
        result = dict(RENDERED_RESULT)
        monkeypatch.setattr(render_page, "render_page", lambda *a, **kw: dict(result))
    monkeypatch.setattr(
        sys, "argv", ["fetch_page.py", "https://example.com", "--render", request.param]
    )
    return result


def _expected_json(raw_source: dict, *, mode: str, output_written: bool, max_text: int = 0) -> dict:
    """Compute the exact JSON the CLI must emit for a given mocked result."""
    normalized = (
        raw_source if mode != "never" else fetch_page._as_render_result(raw_source, mode_used="raw")
    )
    summary = render_page._json_summary(normalized, max_text=max_text)
    # Raw-only keys: null on a rendered result, so both paths share keys.
    for key in fetch_page._RAW_ONLY_KEYS:
        summary.setdefault(key, None)
    summary["output_written"] = output_written
    return json.loads(json.dumps(summary, default=str))


@pytest.mark.parametrize("save_html", [False, True])
def test_json_preserves_full_result(fetch_result, save_html, tmp_path, capsys, monkeypatch):
    sys.argv += ["--json"]
    output = tmp_path / "page.html"
    if save_html:
        sys.argv += ["--output", str(output)]
    mode = [a for a in sys.argv if a in ("never", "auto", "always")][-1]
    with pytest.raises(SystemExit) as exc:
        fetch_page.main()
    assert exc.value.code == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out) == _expected_json(
        fetch_result, mode=mode, output_written=save_html
    )
    assert captured.err == ""
    assert output.exists() == save_html
    if save_html:
        assert output.read_text(encoding="utf-8") == fetch_result["content"]


def test_json_output_keys_match_between_raw_and_rendered(monkeypatch, capsys):
    """The headline contract: raw and rendered --json share one key set."""
    monkeypatch.setattr(fetch_page, "fetch_page", lambda *a, **kw: dict(RAW_RESULT))
    monkeypatch.setattr(sys, "argv", ["fetch_page.py", "https://example.com", "--json"])
    with pytest.raises(SystemExit):
        fetch_page.main()
    raw_keys = set(json.loads(capsys.readouterr().out).keys())

    monkeypatch.setattr(render_page, "render_page", lambda *a, **kw: dict(RENDERED_RESULT))
    monkeypatch.setattr(
        sys, "argv", ["fetch_page.py", "https://example.com", "--render", "always", "--json"]
    )
    with pytest.raises(SystemExit):
        fetch_page.main()
    rendered_keys = set(json.loads(capsys.readouterr().out).keys())

    assert raw_keys == rendered_keys


@pytest.mark.parametrize("mode", ["never", "always"])
def test_json_max_text_truncates_content_fields(mode, monkeypatch, capsys):
    if mode == "never":
        monkeypatch.setattr(fetch_page, "fetch_page", lambda *a, **kw: dict(RAW_RESULT))
    else:
        monkeypatch.setattr(render_page, "render_page", lambda *a, **kw: dict(RENDERED_RESULT))
    monkeypatch.setattr(
        sys,
        "argv",
        ["fetch_page.py", "https://example.com", "--render", mode, "--json", "--max-text", "10"],
    )
    with pytest.raises(SystemExit) as exc:
        fetch_page.main()
    assert exc.value.code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["content"] == _CONTENT[:10]
    assert payload["truncation"]["fields"]["content"]["truncated"] is True
    assert payload["truncation"]["fields"]["content"]["original_chars"] == len(_CONTENT)


def test_json_fetch_error_preserves_existing_file(fetch_result, tmp_path, capsys):
    fetch_result.update(error="Request timed out", content=None, status_code=None)
    output = tmp_path / "page.html"
    output.write_text("existing", encoding="utf-8")
    sys.argv += ["--json", "--output", str(output), "--overwrite"]
    mode = [a for a in sys.argv if a in ("never", "auto", "always")][-1]
    with pytest.raises(SystemExit) as exc:
        fetch_page.main()
    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out) == _expected_json(fetch_result, mode=mode, output_written=False)
    assert captured.err == ""
    assert output.read_text(encoding="utf-8") == "existing"


def test_json_http_error_status_is_still_a_completed_fetch(fetch_result, capsys):
    fetch_result["status_code"] = 404
    sys.argv += ["--json"]
    with pytest.raises(SystemExit) as exc:
        fetch_page.main()
    assert exc.value.code == 0
    assert json.loads(capsys.readouterr().out)["status_code"] == 404


@pytest.mark.parametrize("save_html", [False, True])
def test_text_output_is_unchanged(fetch_result, save_html, tmp_path, capsys):
    output = tmp_path / "page.html"
    if save_html:
        sys.argv += ["--output", str(output)]
    fetch_page.main()
    captured = capsys.readouterr()
    expected = f"Saved to {output}" if save_html else fetch_result["content"]
    assert captured.out == expected + "\n"
    assert "URL: https://example.com/final" in captured.err
    assert "Status: 200" in captured.err


def test_fetch_page_custom_headers_merged(monkeypatch):
    captured_headers = {}

    import datetime

    class DummyResponse:
        url = "https://example.com"
        status_code = 200
        headers = {"Content-Type": "text/html"}
        history = []
        elapsed = datetime.timedelta(seconds=0.1)
        def close(self): pass

    class DummySession:
        max_redirects = 5
        def get(self, url, headers=None, **kwargs):
            nonlocal captured_headers
            captured_headers = headers
            return DummyResponse()
        def __enter__(self): return self
        def __exit__(self, *args): pass

    monkeypatch.setattr(fetch_page, "validate_url_strict", lambda u: (u, "93.184.216.34"))
    monkeypatch.setattr(fetch_page, "safe_requests_session", lambda u, **kw: DummySession())
    monkeypatch.setattr(fetch_page, "read_bounded_until", lambda r, cap, dl: (b"<html></html>", False, False))

    res = fetch_page.fetch_page(
        "https://example.com",
        extra_headers={"X-SEO-Beta": "secret-key", "Authorization": "Bearer abc"},
    )
    assert res["status_code"] == 200
    assert captured_headers.get("X-SEO-Beta") == "secret-key"
    assert captured_headers.get("Authorization") == "Bearer abc"
    assert "User-Agent" in captured_headers


def test_fetch_page_cli_parses_header_flags(monkeypatch, capsys):
    called_with = {}

    def mock_fetch(url, **kwargs):
        called_with.update(kwargs)
        return {
            "url": url,
            "status_code": 200,
            "content": "ok",
            "headers": {},
            "redirect_chain": [],
            "redirect_details": [],
            "too_large": False,
            "error": None,
        }

    monkeypatch.setattr(fetch_page, "fetch_page", mock_fetch)
    monkeypatch.setattr(sys, "argv", [
        "fetch_page.py",
        "https://example.com",
        "--header", "X-Custom-Auth: key123",
        "-H", "X-Env: staging",
    ])

    fetch_page.main()
    assert called_with["extra_headers"] == {
        "X-Custom-Auth": "key123",
        "X-Env": "staging",
    }


def test_fetch_page_cli_refuses_malformed_header(monkeypatch, capsys):
    """A header without a colon is refused, not dropped: sending the request
    without the credential the operator meant to pass would fetch the
    staging gate instead of the page."""
    def must_not_fetch(*_a, **_k):
        raise AssertionError("no fetch for a refused header")

    monkeypatch.setattr(fetch_page, "fetch_page", must_not_fetch)
    monkeypatch.setattr(sys, "argv", [
        "fetch_page.py", "https://example.com", "-H", "malformed_header",
    ])
    with pytest.raises(SystemExit) as exc:
        fetch_page.main()
    assert exc.value.code == 2
    assert "'Name: Value' format" in capsys.readouterr().err


def test_validate_custom_headers_rules():
    import url_safety

    # Valid
    assert url_safety.validate_custom_headers({"X-Test": "123"}) == {"X-Test": "123"}
    assert url_safety.validate_custom_headers({"  X-Spaced  ": "  val  "}) == {"X-Spaced": "val"}
    assert url_safety.validate_custom_headers(None) == {}
    assert url_safety.validate_custom_headers({}) == {}

    # Reject Host (case-insensitive)
    for host_variant in ("Host", "host", "HOST", "  Host  "):
        with pytest.raises(ValueError, match="Custom 'Host' header is not allowed"):
            url_safety.validate_custom_headers({host_variant: "evil.com"})

    # Reject CR and LF
    with pytest.raises(ValueError, match="illegal newline"):
        url_safety.validate_custom_headers({"X-Bad\rName": "val"})
    with pytest.raises(ValueError, match="illegal newline"):
        url_safety.validate_custom_headers({"X-Bad\nName": "val"})
    with pytest.raises(ValueError, match="illegal newline"):
        url_safety.validate_custom_headers({"X-Good": "val\r\nInjected: evil"})
    with pytest.raises(ValueError, match="illegal newline"):
        url_safety.validate_custom_headers({"X-Good": "val\ninjected"})


def test_fetch_page_cli_rejects_host_header(capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", [
        "fetch_page.py", "https://example.com", "-H", "Host: evil.com"
    ])
    with pytest.raises(SystemExit) as exc:
        fetch_page.main()
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert "Custom 'Host' header is not allowed" in captured.err


def test_fetch_page_cli_rejects_crlf_header(capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", [
        "fetch_page.py", "https://example.com", "-H", "X-Key: val\r\nX-Injected: 1"
    ])
    with pytest.raises(SystemExit) as exc:
        fetch_page.main()
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert "illegal newline characters" in captured.err


def test_session_redirect_strips_custom_headers_on_cross_origin():
    import url_safety

    extra = {"X-Secret": "abc123", "Authorization": "Bearer token"}
    session = url_safety._ProxyGuardSession("https://example.com/target", extra_headers=extra)

    class DummyReq:
        def __init__(self, url, headers):
            self.url = url
            self.headers = dict(headers)

    class DummyOrigReq:
        def __init__(self, url):
            self.url = url

    class DummyResp:
        def __init__(self, url):
            self.request = DummyOrigReq(url)

    # Same origin redirect: headers kept
    req_same = DummyReq("https://example.com/other-page", extra)
    session.rebuild_auth(req_same, DummyResp("https://example.com/target"))
    assert req_same.headers.get("X-Secret") == "abc123"

    # Cross origin redirect: extra headers stripped!
    req_diff = DummyReq("https://evil.com/landing", extra)
    session.rebuild_auth(req_diff, DummyResp("https://example.com/target"))
    assert "X-Secret" not in req_diff.headers
    assert "Authorization" not in req_diff.headers

    # Port change: extra headers stripped!
    req_port = DummyReq("https://example.com:8443/page", extra)
    session.rebuild_auth(req_port, DummyResp("https://example.com/target"))
    assert "X-Secret" not in req_port.headers


def _redirecting_adapter(seen):
    from requests.adapters import BaseAdapter
    from requests.models import Response

    chain = {
        "https://example.com/a": "https://example.com/b",
        "https://example.com/b": "https://other.example.net/c",
        "https://other.example.net/c": "https://example.com/d",
    }

    class Adapter(BaseAdapter):
        def send(self, request, **_kwargs):
            seen.append((request.url, dict(request.headers)))
            response = Response()
            response.request = request
            response.url = request.url
            response._content = b""
            if request.url in chain:
                response.status_code = 302
                response.headers["Location"] = chain[request.url]
            else:
                response.status_code = 200
            return response

        def close(self):
            pass

    return Adapter()


def test_session_redirect_chain_sends_headers_to_origin_only():
    """Drive real requests redirect handling: the headers reach the audited
    origin, are dropped on the hop to another host, and stay dropped after
    the chain comes back (fail closed)."""
    import url_safety

    extra = {"X-Secret": "abc123", "Authorization": "Bearer token"}
    seen = []
    session = url_safety._ProxyGuardSession("https://example.com/a", extra_headers=extra)
    session.trust_env = False
    session.mount("https://", _redirecting_adapter(seen))
    response = session.get("https://example.com/a", headers=dict(extra))
    assert response.status_code == 200
    urls = [url for url, _ in seen]
    assert urls == [
        "https://example.com/a",
        "https://example.com/b",
        "https://other.example.net/c",
        "https://example.com/d",
    ]
    sent = {url: headers for url, headers in seen}
    assert sent["https://example.com/a"]["X-Secret"] == "abc123"
    assert sent["https://example.com/b"]["X-Secret"] == "abc123"
    assert "X-Secret" not in sent["https://other.example.net/c"]
    assert "Authorization" not in sent["https://other.example.net/c"]
    assert "X-Secret" not in sent["https://example.com/d"]


def test_validate_custom_headers_refuses_framing_proxy_and_bad_names():
    import url_safety

    for name in (
        "Content-Length",
        "transfer-encoding",
        "Connection",
        "Proxy-Authorization",
        "Upgrade",
        "TE",
    ):
        with pytest.raises(ValueError, match="is not allowed"):
            url_safety.validate_custom_headers({name: "1"})
    for name in ("X Bad", "X:Bad", "X-Bad\x00", "Ünicode"):
        with pytest.raises(ValueError, match="not a valid HTTP token"):
            url_safety.validate_custom_headers({name: "1"})
    with pytest.raises(ValueError, match="control characters"):
        url_safety.validate_custom_headers({"X-Key": "abc\x00def"})
    # Tabs inside a value are legal field content.
    assert url_safety.validate_custom_headers({"X-Key": "a\tb"}) == {"X-Key": "a\tb"}


def test_header_errors_never_echo_the_value():
    import url_safety

    secret = "s3cr3t-token-value"
    for bad in (
        {"X-Key": secret + "\r\nX-Injected: 1"},
        {"X-Key": secret + "\x01"},
    ):
        with pytest.raises(ValueError) as exc:
            url_safety.validate_custom_headers(bad)
        assert secret not in str(exc.value)


def test_parse_header_option_splits_on_first_colon():
    import url_safety

    assert url_safety.parse_header_option("Authorization: Bearer a:b") == (
        "Authorization",
        "Bearer a:b",
    )
    with pytest.raises(ValueError, match="'Name: Value' format"):
        url_safety.parse_header_option("no-colon")


@pytest.mark.parametrize("render", ["auto", "always"])
def test_fetch_page_render_mode_refuses_headers_with_json_error(
    monkeypatch, capsys, render
):
    """The browser path does not send custom headers, so a render with them
    is refused before any request, as a JSON error under --json."""
    def no_network(*_a, **_k):
        raise AssertionError("no request may be made")

    monkeypatch.setattr(render_page, "safe_requests_get", no_network)
    monkeypatch.setattr(render_page, "validate_url_strict", no_network)
    monkeypatch.setattr(sys, "argv", [
        "fetch_page.py", "https://staging.example.com", "--render", render,
        "-H", "X-Access: token", "--json",
    ])
    with pytest.raises(SystemExit) as exc:
        fetch_page.main()
    assert exc.value.code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["error"] == render_page.HEADERS_NEED_RAW_MODE
    assert payload["output_written"] is False


def test_route_handler_never_fetches_from_the_driver():
    """The Playwright route handler takes no custom headers: a route.fetch
    from the driver would bypass the browser egress guard and the size cap."""
    import inspect

    import url_safety

    params = inspect.signature(url_safety.make_safe_playwright_route_handler).parameters
    assert "extra_headers" not in params
    assert "route.fetch" not in inspect.getsource(url_safety.make_safe_playwright_route_handler)


def test_is_same_origin_treats_a_malformed_port_as_another_origin():
    import url_safety

    assert url_safety.is_same_origin("https://example.com/", "https://example.com:443/x")
    assert not url_safety.is_same_origin("https://example.com/", "https://example.com:99999/")
    assert not url_safety.is_same_origin("https://example.com/", "https://example.com:abc/")
    assert not url_safety.is_same_origin("https://example.com/", "http://example.com/")


def test_is_same_origin_compares_idn_hosts_in_their_wire_form():
    """validate_url_strict keeps a Unicode host, requests sends punycode:
    both forms name one origin. A host that cannot be IDNA-encoded is never
    the same origin (fail closed)."""
    import url_safety

    assert url_safety.is_same_origin(
        "https://Bücher.example/x", "https://xn--bcher-kva.example/y"
    )
    assert url_safety.is_same_origin(
        "https://xn--bcher-kva.example/", "https://bücher.example/"
    )
    assert not url_safety.is_same_origin(
        "https://bücher.example/", "https://bucher.example/"
    )
    assert not url_safety.is_same_origin(
        "https://bücher.example/", "http://xn--bcher-kva.example/"
    )
    # U+2024 is disallowed by IDNA: no wire form, so not the same origin,
    # not even as itself.
    assert not url_safety.is_same_origin(
        "https://a․b.example/", "https://a․b.example/"
    )


def test_session_sends_custom_headers_to_an_idn_origin():
    """Drive real requests preparation: the first hop to an IDN host goes out
    as punycode and must still carry the headers; a redirect to another IDN
    host drops them."""
    import url_safety
    from requests.adapters import BaseAdapter
    from requests.models import Response

    chain = {
        "https://xn--bcher-kva.example/a": "https://xn--bcher-kva.example/b",
        "https://xn--bcher-kva.example/b": "https://xn--mnchen-3ya.example/c",
    }
    seen = []

    class Adapter(BaseAdapter):
        def send(self, request, **_kwargs):
            seen.append((request.url, dict(request.headers)))
            response = Response()
            response.request = request
            response.url = request.url
            response._content = b""
            if request.url in chain:
                response.status_code = 302
                response.headers["Location"] = chain[request.url]
            else:
                response.status_code = 200
            return response

        def close(self):
            pass

    extra = {"X-Access": "token"}
    validated = "https://bücher.example/a"
    session = url_safety._ProxyGuardSession(validated, extra_headers=extra)
    session.trust_env = False
    session.mount("https://", Adapter())
    response = session.get(validated, headers=dict(extra))
    assert response.status_code == 200
    sent = dict(seen)
    assert list(sent) == [
        "https://xn--bcher-kva.example/a",
        "https://xn--bcher-kva.example/b",
        "https://xn--mnchen-3ya.example/c",
    ]
    assert sent["https://xn--bcher-kva.example/a"].get("X-Access") == "token"
    assert sent["https://xn--bcher-kva.example/b"].get("X-Access") == "token"
    assert "X-Access" not in sent["https://xn--mnchen-3ya.example/c"]


def test_header_user_agent_overrides_user_agent_and_googlebot(monkeypatch):
    """-H 'User-Agent: ...' wins over --user-agent and --googlebot on the
    audited origin, as the help text and docs say."""
    real_fetch = fetch_page.fetch_page
    called_with = {}

    def mock_fetch(url, **kwargs):
        called_with.update(kwargs)
        return {
            "url": url,
            "status_code": 200,
            "content": "ok",
            "headers": {},
            "redirect_chain": [],
            "redirect_details": [],
            "too_large": False,
            "error": None,
        }

    monkeypatch.setattr(fetch_page, "fetch_page", mock_fetch)
    monkeypatch.setattr(sys, "argv", [
        "fetch_page.py", "https://example.com", "--googlebot",
        "-H", "User-Agent: StagingBot/1.0",
    ])
    fetch_page.main()
    assert called_with["user_agent"] == fetch_page.GOOGLEBOT_USER_AGENT
    assert called_with["extra_headers"] == {"User-Agent": "StagingBot/1.0"}

    import requests

    captured = {}

    class DummySession:
        max_redirects = 5

        def get(self, url, headers=None, **kwargs):
            captured.update(headers or {})
            raise requests.exceptions.ConnectionError("stop after the request is built")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(fetch_page, "validate_url_strict", lambda u: (u, "93.184.216.34"))
    monkeypatch.setattr(fetch_page, "safe_requests_session", lambda u, **kw: DummySession())
    real_fetch(
        "https://example.com",
        user_agent=fetch_page.GOOGLEBOT_USER_AGENT,
        extra_headers={"User-Agent": "StagingBot/1.0"},
    )
    assert captured["User-Agent"] == "StagingBot/1.0"


def test_session_restores_the_default_user_agent_off_origin():
    """A -H User-Agent is a custom header like any other: dropped on a hop to
    another origin, which then gets the public default User-Agent rather
    than the HTTP library's own."""
    import url_safety

    seen = []
    extra = {"User-Agent": "SecretGateUA/1.0"}
    session = url_safety._ProxyGuardSession("https://example.com/a", extra_headers=extra)
    session.trust_env = False
    session.mount("https://", _redirecting_adapter(seen))
    session.get("https://example.com/a", headers=dict(extra))
    sent = dict(seen)
    assert sent["https://example.com/a"]["User-Agent"] == "SecretGateUA/1.0"
    assert sent["https://example.com/b"]["User-Agent"] == "SecretGateUA/1.0"
    assert (
        sent["https://other.example.net/c"]["User-Agent"]
        == url_safety.DEFAULT_USER_AGENT
    )
    assert sent["https://example.com/d"]["User-Agent"] == url_safety.DEFAULT_USER_AGENT
