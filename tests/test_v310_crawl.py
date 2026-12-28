"""Offline regressions for crawl, drift and backlink fixes in 3.1.0.

The network tests replace only the socket layer (``HTTPAdapter.send`` and the
resolver), so the real redirect, cookie and DNS pin code runs.
"""

import io
import socket
import sys
from email.message import Message
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests
from urllib3 import HTTPResponse

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "scripts"))

import crawl_site as crawl  # noqa: E402
import drift_baseline as capture  # noqa: E402
import drift_compare as compare  # noqa: E402
import parse_html as html  # noqa: E402
import url_safety  # noqa: E402
import verify_backlinks as links  # noqa: E402

ROOT = "https://example.com"
OTHER = "https://www.example.com"
TARGET = "https://target.example.org/x"
PAGE = f'<html><a href="{TARGET}">t</a></html>'
SPECIAL_BOTS = ["googlebot-news", "googlebot-image", "googlebot-video"]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def resolve(host, port, *args, **kwargs):
        address = "10.0.0.5" if host.startswith("internal") else "93.184.216.34"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port or 0))]

    def refuse(*args, **kwargs):
        pytest.fail("Unexpected network access")

    for name in ("http_proxy", "https_proxy", "all_proxy", "CLAUDE_SEO_LOCAL_TARGETS"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(socket.socket, "connect", refuse)


def reply(adapter, request, status=200, body=b"", **headers):
    message = Message()
    for name, value in headers.items():
        message[name.replace("_", "-")] = value
    raw = HTTPResponse(
        body=io.BytesIO(body), headers=dict(message.items()), status=status, preload_content=False,
        original_response=Mock(msg=message, isclosed=lambda: True),
    )
    return adapter.build_response(request, raw)


# Googlebot variants (F3, M1)

@pytest.mark.parametrize("bot", SPECIAL_BOTS)
def test_special_google_crawler_noindex_is_not_a_search_noindex(bot):
    page = html.parse_html(f'<meta name="robots" content="index"><meta name="{bot}" content="noindex">')
    assert not compare.rule_04_noindex_added({"robots": "index"}, page)["triggered"]
    page = html.parse_html(f'<meta name="{bot}" content="noindex"><meta name="googlebot" content="noindex">')
    assert compare.rule_04_noindex_added({"robots": "index"}, page)["triggered"]


@pytest.fixture
def drift_page(monkeypatch, tmp_path):
    state = {}
    monkeypatch.setattr(capture, "DB_DIR", str(tmp_path))
    monkeypatch.setattr(capture, "DB_PATH", str(tmp_path / "baselines.db"))
    for module in (capture, compare):
        monkeypatch.setattr(module, "fetch_page_data", lambda url: {
            "html": state["html"], "parsed": html.parse_html(state["html"], url), "status_code": 200, "error": None,
        })
    return state


def triggered_rules():
    return [finding["rule"] for finding in compare.run_comparison(ROOT, skip_cwv=True)["triggered_findings"]]


@pytest.mark.parametrize("bot", SPECIAL_BOTS)
@pytest.mark.parametrize("scope", ["robots", "googlebot"])
def test_special_restriction_in_a_baseline_does_not_hide_a_page_wide_noindex(drift_page, bot, scope):
    drift_page["html"] = f'<meta name="{bot}" content="noindex">'
    assert capture.capture_baseline(ROOT, skip_cwv=True)["status"] == "ok"
    drift_page["html"] += f'<meta name="{scope}" content="noindex">'
    assert "noindex_added" in triggered_rules()


def test_baseline_from_before_googlebot_support_does_not_report_an_old_noindex_as_added(drift_page):
    drift_page["html"] = '<meta name="robots" content="index"><meta name="googlebot" content="noindex">'
    capture.capture_baseline(ROOT, skip_cwv=True)
    with capture.init_db() as conn:  # 3.0 saved only the generic value
        conn.execute("UPDATE baselines SET robots = 'index'")
    assert triggered_rules() == []
    drift_page["html"] = '<meta name="robots" content="noindex">'
    assert "noindex_added" in triggered_rules()


# Session ids in the path (F4)

@pytest.mark.parametrize("session", [
    ";jsessionid=S{}", ";JSESSIONID=0A1B{}.node1!42", ";phpsessid={}", ";sessionid={}", ";session_id={}",
    ";ASPSESSIONIDQQABCD={}", ";sid=0123456789abcdef{}",
])
def test_session_ids_in_the_path_do_not_multiply_pages(monkeypatch, session):
    monkeypatch.setattr(crawl, "validate_url", lambda url: True)
    served = []

    def fetch(url):
        if url.endswith("/robots.txt"):
            return {"status": 404}
        served.append(url)
        mark = session.format(len(served))
        body = (f"<title>{url}</title>" + "".join(f'<a href="/p{i}{mark}">x</a>' for i in range(3))
                + f'<a href="/shop{mark}/item">x</a><a href="/car;color=red{mark}">x</a><a href="/car;color=blue">x</a>')
        return {"status": 200, "headers": {"content-type": "text/html"}, "body": body.encode()}

    result = crawl.crawl_site(ROOT, include_sitemap=False, fetcher=fetch)
    paths = {page["url"].removeprefix(ROOT) for page in result["pages"]}
    assert paths == {"/", "/p0", "/p1", "/p2", "/shop/item", "/car;color=red", "/car;color=blue"}
    assert len(served) == 7 and result["meta"]["crawl_complete"]


def test_path_parameters_that_are_not_sessions_stay():
    assert crawl.normalize_url(ROOT + "/a;jsessionid=1;v=2;w=3") == ROOT + "/a;v=2;w=3"
    for path in ("/a;sid=42", "/a;session=morning", "/a;v=1", "/a;v=1/b;w=2"):
        assert crawl.normalize_url(ROOT + path) == ROOT + path


# robots.txt of a second origin (M2)

@pytest.mark.parametrize("failure", [{"status": 503}, {"status": None, "error": "connection refused"}])
@pytest.mark.parametrize("hub", ["/next", OTHER + "/hub"])
def test_failed_robots_of_a_second_origin_makes_the_crawl_incomplete(failure, hub):
    pages = {
        ROOT + "/": {"status": 200, "body": f'<html><a href="{hub}">more</a></html>'},
        ROOT + "/next": {"status": 301, "headers": {"Location": OTHER + "/hub"}},
        OTHER + "/robots.txt": failure,
        ROOT + "/sitemap.xml": {"status": 200, "body": f"<urlset><url><loc>{ROOT}/leaf</loc></url></urlset>"},
    }
    result = crawl.crawl_site(ROOT, fetcher=lambda url: pages.get(url, {"status": 404}))
    meta, summary = result["meta"], result["summary"]
    assert not meta["crawl_complete"] and meta["robots_failed_origins"] == [OTHER]
    assert meta["crawl_blocked_reason"] is None and meta["pages_crawled"] == 1
    assert not summary["orphans_verified"] and not summary["orphan_urls"]
    assert summary["unverified_orphan_candidates"] == [ROOT + "/leaf"]


# Pauses for redirects (F5)

@pytest.fixture
def web(monkeypatch):
    """Serve ``routes`` on a clock that only moves when the code sleeps."""
    state = Mock(now=0.0, sent=[], pauses=[], routes={})

    def sleep(seconds):
        state.pauses.append((html._pinned_transport.locked(), url_safety._dns_patch_lock.locked()))
        state.now += seconds

    def send(adapter, request, **kwargs):
        state.sent.append((state.now, request.method, request.url, request.headers.get("Cookie")))
        route = state.routes.get(request.url, {"body": PAGE.encode()})
        return reply(adapter, request, **route)

    monkeypatch.setattr(links, "time", Mock(monotonic=lambda: state.now, sleep=sleep))
    monkeypatch.setattr(links, "_domain_last_request", {})
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    return state


def test_a_redirect_is_followed_at_once_and_never_blocks_other_hosts(web):
    web.routes["http://example.com/a"] = {"status": 301, "Location": OTHER + "/a"}
    result = links.verify_single_backlink("http://example.com/a", TARGET)
    assert result["status"] == "verified" and result["redirect_url"] == OTHER + "/a"
    assert [(at, method, url) for at, method, url, _ in web.sent] == [
        (0, "HEAD", "http://example.com/a"), (0, "HEAD", OTHER + "/a"),
        (1, "GET", "http://example.com/a"), (1, "GET", OTHER + "/a"),
    ]
    # The next request to the host that a redirect visited waits, outside both locks.
    links.verify_single_backlink(OTHER + "/b", TARGET, head_only=True)
    assert web.sent[-1][0] == 2
    assert web.pauses == [(False, False)] * 2


# Reasons for a partial crawl (F10)

def test_audit_skill_names_the_reasons_for_a_partial_crawl():
    text = (ROOT_DIR / "skills/seo-audit/SKILL.md").read_text(encoding="utf-8")
    line = next(line for line in text.splitlines() if "`crawl_complete` false" in line)
    for reason in ("inaccessible_pages", "robots_failed_origins"):
        assert f"`{reason}`" in line
