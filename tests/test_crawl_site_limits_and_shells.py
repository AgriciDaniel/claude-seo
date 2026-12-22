"""Crawl limits, empty-shell warning and the opt-in User-Agent of crawl_site.py.

Covers issues #615 and #616 (robots-blocked links filled the queue and ended the
crawl early) and #571 and #575 (sites that serve an empty shell, --user-agent).
All tests run offline.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import crawl_site  # noqa: E402

SHELL = '<html><head></head><body><div id="root"></div><script src="/app.js"></script></body></html>'


@pytest.fixture(autouse=True)
def _offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(crawl_site, "validate_url", lambda *_a, **_k: True)


def _page(body: str, title: str = "A page title") -> str:
    return f"<html><head><title>{title}</title></head><body><h1>Heading</h1>{body}</body></html>"


def _links(paths) -> str:
    return "".join(f'<a href="{p}">{p}</a>' for p in paths)


def _crawl(pages: dict[str, str], robots: str = "", redirects: dict[str, str] | None = None, **kw):
    fetched: list[str] = []

    def fetcher(url: str) -> dict:
        path = "/" + url.split("//", 1)[1].partition("/")[2]
        fetched.append(path)
        if path == "/robots.txt":
            return {"status": 200, "headers": {"Content-Type": "text/plain"}, "body": robots, "url": url}
        if redirects and path in redirects:
            return {"status": 301, "headers": {"Location": redirects[path]}, "body": "", "url": url}
        if path in pages:
            return {"status": 200, "headers": {"Content-Type": "text/html"}, "body": pages[path], "url": url}
        return {"status": 404, "headers": {"Content-Type": "text/html"}, "body": "", "url": url}

    kw.setdefault("include_sitemap", False)
    result = crawl_site.crawl_site("https://site.example/", fetcher=fetcher, **kw)
    return result, fetched


def test_robots_blocked_links_do_not_use_queue_slots() -> None:
    ok = [f"/ok/{i}" for i in range(40)]
    blocked = [f"/blocked/{i}" for i in range(1500)]
    pages = {p: _page("text") for p in ok}
    pages["/"] = _page(_links(blocked) + _links(ok))
    result, fetched = _crawl(pages, "User-agent: *\nDisallow: /blocked/\n", max_pages=150)
    meta = result["meta"]
    assert meta["pages_crawled"] == 41
    assert meta["robots_skipped"] == 1500
    assert meta["queue_capped"] is False
    assert meta["truncated"] is False and meta["crawl_complete"] is True
    assert not [p for p in fetched if p.startswith("/blocked/")]


def test_outlink_cap_applies_after_the_robots_filter() -> None:
    blocked = [f"/blocked/{i}" for i in range(crawl_site.MAX_OUTLINKS_PER_PAGE + 100)]
    pages = {"/": _page(_links(blocked) + _links(["/z-allowed"])), "/z-allowed": _page("text")}
    result, _ = _crawl(pages, "User-agent: *\nDisallow: /blocked/\n")
    assert result["meta"]["pages_crawled"] == 2
    assert result["meta"]["outlinks_capped"] is False


def test_each_blocked_url_is_counted_once() -> None:
    pages = {p: _page(_links(["/", "/a", "/b", "/private/x", "/private/x#top"])) for p in ("/", "/a", "/b")}
    result, _ = _crawl(pages, "User-agent: *\nDisallow: /private/\n")
    assert result["meta"]["pages_crawled"] == 3
    assert result["meta"]["robots_skipped"] == 1


def test_a_redirect_to_a_blocked_url_is_still_refused() -> None:
    pages = {"/": _page(_links(["/moved"])), "/private/x": _page("secret")}
    result, fetched = _crawl(
        pages, "User-agent: *\nDisallow: /private/\n", redirects={"/moved": "/private/x"}
    )
    assert "/private/x" not in fetched
    assert result["meta"]["pages_crawled"] == 1
    assert result["meta"]["robots_skipped"] == 1


def test_a_full_queue_is_reported() -> None:
    pages = {"/": _page(_links(f"/p/{i}" for i in range(1200)))}
    result, _ = _crawl(pages, max_pages=2)
    assert result["meta"]["queue_capped"] is True
    assert result["meta"]["truncated"] is True and result["meta"]["crawl_complete"] is False


@pytest.mark.parametrize("name", ["MAX_OUTLINKS_PER_PAGE", "MAX_LINKS_SCANNED_PER_PAGE"])
def test_a_page_over_the_link_cap_is_reported(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setattr(crawl_site, name, 3)
    paths = [f"/p/{i}" for i in range(5)]
    pages = {"/": _page(_links(paths)), **{p: _page("text") for p in paths}}
    result, _ = _crawl(pages)
    assert result["meta"]["outlinks_capped"] is True
    assert result["meta"]["truncated"] is True and result["meta"]["crawl_complete"] is False


def test_a_linked_but_blocked_sitemap_url_is_not_an_orphan() -> None:
    pages = {"/": _page(_links(["/private/x"]))}
    sitemap = "<urlset><url><loc>https://site.example/private/x</loc></url></urlset>"
    pages["/sitemap.xml"] = sitemap
    result, _ = _crawl(pages, "User-agent: *\nDisallow: /private/\n", include_sitemap=True)
    assert result["meta"]["sitemap_urls_count"] == 1
    assert result["summary"]["orphan_urls"] == []


def test_mostly_empty_shells_raise_a_warning() -> None:
    pages = {"/": SHELL.replace("</body>", _links(["/a", "/b"]) + "</body>"), "/a": SHELL, "/b": _page("text")}
    result, _ = _crawl(pages)
    warning = result["meta"]["empty_shell_warning"]
    assert warning.startswith("2 of 3 crawled HTML pages are empty shells")
    assert "render_page.py" in warning
    assert result["summary"]["empty_shell_pages"] == ["https://site.example/", "https://site.example/a"]


def test_a_minority_of_shells_is_listed_without_the_warning() -> None:
    pages = {"/": _page(_links(["/a", "/b"])), "/a": SHELL, "/b": _page("text")}
    result, _ = _crawl(pages)
    assert result["meta"]["empty_shell_warning"] is None
    assert result["summary"]["empty_shell_pages"] == ["https://site.example/a"]


@pytest.mark.parametrize("body", ["", "text"])
def test_a_page_with_title_and_h1_is_never_a_shell(body: str) -> None:
    result, _ = _crawl({"/": _page(body)})
    assert result["meta"]["empty_shell_warning"] is None


def _live(monkeypatch: pytest.MonkeyPatch, robots: str = "") -> list[dict]:
    calls: list[dict] = []

    def fake_get(url: str, **kwargs):
        calls.append({"url": url, **kwargs})
        body = robots.encode() if url.endswith("/robots.txt") else _page("text").encode()
        kind = "text/plain" if url.endswith("/robots.txt") else "text/html"
        return SimpleNamespace(status_code=200, headers={"Content-Type": kind}, url=url, body=body, close=lambda: None)

    monkeypatch.setattr(crawl_site, "safe_requests_get", fake_get)
    monkeypatch.setattr(crawl_site, "read_bounded_until", lambda resp, *_a: (resp.body, False, False))
    return calls


def test_user_agent_is_sent_on_every_request_and_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _live(monkeypatch)
    result = crawl_site.crawl_site("https://site.example/", user_agent=" ExampleAuditBot/1.0 ")
    assert len(calls) >= 3  # robots.txt, the page, the sitemap
    assert {c["extra_headers"]["User-Agent"] for c in calls} == {"ExampleAuditBot/1.0"}
    assert result["meta"]["user_agent"] == "ExampleAuditBot/1.0"
    assert result["meta"]["custom_user_agent"] is True


def test_the_default_user_agent_is_unchanged_and_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _live(monkeypatch)
    result = crawl_site.crawl_site("https://site.example/")
    assert not any("extra_headers" in c for c in calls)
    assert result["meta"]["user_agent"] == crawl_site.DEFAULT_USER_AGENT
    assert result["meta"]["custom_user_agent"] is False


@pytest.mark.parametrize("value", ["", "  ", "Bad\r\nX-Injected: 1", "Bad\x00", "B\u00f6t/1.0", "x" * 513])
def test_an_invalid_user_agent_is_refused_before_any_request(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    calls = _live(monkeypatch)
    with pytest.raises(ValueError):
        crawl_site.crawl_site("https://site.example/", user_agent=value)
    assert calls == []


@pytest.mark.parametrize(
    "robots",
    [
        "User-agent: ClaudeSEO\nDisallow: /\n",
        "User-agent: ExampleAuditBot\nDisallow: /\n",
        "User-agent: *\nDisallow: /\n\nUser-agent: ExampleAuditBot\nAllow: /\n",
    ],
)
def test_a_custom_user_agent_never_lifts_a_robots_rule(monkeypatch: pytest.MonkeyPatch, robots: str) -> None:
    calls = _live(monkeypatch, robots)
    result = crawl_site.crawl_site(
        "https://site.example/", user_agent="Mozilla/5.0 (compatible; ExampleAuditBot/1.0)"
    )
    assert [c["url"] for c in calls] == ["https://site.example/robots.txt"]
    assert result["meta"]["pages_crawled"] == 0 and result["meta"]["robots_skipped"] == 1


def test_cli_passes_the_user_agent_and_states_the_rule(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    _live(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["crawl_site.py", "https://site.example/", "--user-agent", "ExampleAuditBot/1.0", "--json"])
    assert crawl_site.main() == 0
    assert json.loads(capsys.readouterr().out)["meta"]["user_agent"] == "ExampleAuditBot/1.0"

    monkeypatch.setattr(sys, "argv", ["crawl_site.py", "--help"])
    with pytest.raises(SystemExit):
        crawl_site.main()
    text = " ".join(capsys.readouterr().out.split())
    assert "you are authorised to audit; never use it to get past a block" in text
    assert "googlebot" not in text.lower()


@pytest.mark.parametrize("redirects", [None, {"/": "/home"}], ids=["blocked", "redirect-to-blocked"])
def test_a_robots_txt_that_blocks_the_start_page_is_a_blocked_crawl(redirects) -> None:
    robots = "User-agent: *\nDisallow: /home\n" if redirects else "User-agent: *\nDisallow: /\n"
    result, fetched = _crawl({"/": _page("text")}, robots, redirects=redirects)
    meta = result["meta"]
    assert meta["pages_crawled"] == 0 and meta["crawl_complete"] is False
    assert meta["robots_status"] == "ok"
    assert "robots.txt" in meta["crawl_blocked_reason"]
    assert "blocked crawl, not an empty site" in meta["crawl_blocked_reason"]
    assert "/home" not in fetched


def test_a_partly_blocked_site_has_no_blocked_reason() -> None:
    result, _ = _crawl({"/": _page(_links(["/private/x"]))}, "User-agent: *\nDisallow: /private/\n")
    assert result["meta"]["crawl_blocked_reason"] is None
