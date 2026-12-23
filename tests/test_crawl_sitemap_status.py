"""A sitemap that failed or was cut must not look like a complete crawl (crawl_site.py).

All tests run offline with a stub site.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import crawl_site  # noqa: E402

SITE = "https://site.example"


@pytest.fixture(autouse=True)
def _offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(crawl_site, "validate_url", lambda *_a, **_k: True)


def _urlset(*paths: str) -> str:
    return "<urlset>" + "".join(f"<url><loc>{SITE}{p}</loc></url>" for p in paths) + "</urlset>"


def _index(*urls: str) -> str:
    return "<sitemapindex>" + "".join(f"<sitemap><loc>{u}</loc></sitemap>" for u in urls) + "</sitemapindex>"


def _crawl(files: dict, robots: str = "", **kw) -> tuple[dict, dict]:
    """files maps a path to a body (200) or to a (status, body) pair; the rest is 404."""
    files = {"/robots.txt": robots, "/": "<html><head><title>Home</title></head><body>x</body></html>", **files}

    def fetcher(url: str) -> dict:
        found = files.get("/" + url.split("//", 1)[1].partition("/")[2], (404, ""))
        status, body = found if isinstance(found, tuple) else (200, found)
        kind = "text/html" if body.startswith("<html") else "application/xml"
        return {"status": status, "headers": {"Content-Type": kind}, "body": body, "url": url}

    result = crawl_site.crawl_site(f"{SITE}/", fetcher=fetcher, **kw)
    return result["meta"], result["summary"]


def _assert_partial(meta: dict, summary: dict) -> None:
    assert meta["crawl_complete"] is False
    assert summary["orphans_verified"] is False
    assert summary["orphan_urls"] == []


@pytest.mark.parametrize("robots", ["", f"Sitemap: {SITE}/sitemap.xml\n"])
def test_a_sitemap_that_answers_503_is_reported(robots: str) -> None:
    meta, summary = _crawl({"/sitemap.xml": (503, "")}, robots)
    _assert_partial(meta, summary)
    assert meta["sitemap_status"] == "failed"
    assert meta["sitemap_errors"] == [{"url": f"{SITE}/sitemap.xml", "error": "HTTP 503"}]
    assert meta["sitemap_capped"] is False


def test_an_index_with_more_children_than_the_cap_is_reported() -> None:
    files = {f"/s{i}.xml": _urlset(f"/p{i}") for i in range(30)}
    files["/sitemap.xml"] = _index(*(f"{SITE}/s{i}.xml" for i in range(30)))
    meta, summary = _crawl(files)
    _assert_partial(meta, summary)
    assert meta["sitemap_urls_count"] == 10
    assert meta["sitemap_capped"] is True and meta["truncated"] is True
    assert meta["sitemap_status"] == "ok"
    assert len(summary["unverified_orphan_candidates"]) == 10


def test_more_declared_sitemaps_than_the_cap_are_reported() -> None:
    files = {f"/s{i}.xml": _urlset(f"/p{i}") for i in range(11)}
    meta, summary = _crawl(files, "".join(f"Sitemap: {SITE}/s{i}.xml\n" for i in range(11)))
    _assert_partial(meta, summary)
    assert meta["sitemap_capped"] is True


def test_more_sitemap_urls_than_the_cap_are_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(crawl_site, "MAX_SITEMAP_URLS", 3)
    meta, _ = _crawl({"/sitemap.xml": _urlset("/a", "/b", "/c")})
    assert (meta["sitemap_urls_count"], meta["sitemap_capped"]) == (3, False)
    meta, summary = _crawl({"/sitemap.xml": _urlset("/a", "/b", "/c", "/d")})
    assert (meta["sitemap_urls_count"], meta["sitemap_capped"]) == (3, True)
    _assert_partial(meta, summary)


@pytest.mark.parametrize(
    "child",
    [(500, ""), (404, ""), "not xml <", _index(f"{SITE}/deeper.xml")],
    ids=["500", "404", "unreadable", "nested-index"],
)
def test_one_failed_child_makes_the_status_partial(child) -> None:
    files = {
        "/sitemap.xml": _index(f"{SITE}/good.xml", f"{SITE}/bad.xml"),
        "/good.xml": _urlset("/a"),
        "/bad.xml": child,
    }
    meta, summary = _crawl(files)
    _assert_partial(meta, summary)
    assert meta["sitemap_status"] == "partial"
    assert [e["url"] for e in meta["sitemap_errors"]] == [f"{SITE}/bad.xml"]
    assert summary["unverified_orphan_candidates"] == [f"{SITE}/a"]


def test_a_declared_sitemap_on_another_host_is_not_counted_as_read() -> None:
    meta, summary = _crawl({}, "Sitemap: https://cdn.example/sitemap.xml\n")
    _assert_partial(meta, summary)
    assert meta["sitemap_status"] == "failed"


@pytest.mark.parametrize(
    "answer",
    [(404, ""), (410, ""), "<html><body>app shell</body></html>"],
    ids=["404", "410", "html-page"],
)
def test_a_site_without_a_sitemap_is_not_a_failure(answer) -> None:
    meta, _ = _crawl({"/sitemap.xml": answer})
    assert meta["sitemap_status"] == "not_found"
    assert meta["sitemap_errors"] == []
    assert meta["crawl_complete"] is True and meta["truncated"] is False


def test_the_guessed_address_is_ignored_when_robots_txt_names_the_sitemap() -> None:
    files = {"/sitemap.xml": (403, ""), "/map.xml": _urlset("/", "/orphan")}
    meta, summary = _crawl(files, f"Sitemap: {SITE}/map.xml\n")
    assert meta["sitemap_status"] == "ok" and meta["crawl_complete"] is True
    assert summary["orphans_verified"] is True
    assert summary["orphan_urls"] == [f"{SITE}/orphan"]


def test_an_http_sitemap_line_is_read_at_its_https_address() -> None:
    meta, _ = _crawl({"/sitemap.xml": _urlset("/")}, "Sitemap: http://site.example/sitemap.xml\n")
    assert meta["sitemap_status"] == "ok" and meta["crawl_complete"] is True


def test_an_empty_sitemap_is_read_and_not_failed() -> None:
    meta, _ = _crawl({"/sitemap.xml": "<urlset></urlset>"})
    assert meta["sitemap_status"] == "ok" and meta["crawl_complete"] is True


def test_without_a_sitemap_check_no_orphan_result_is_verified() -> None:
    meta, summary = _crawl({}, include_sitemap=False)
    assert meta["sitemap_status"] == "not_checked"
    assert meta["crawl_complete"] is True
    assert summary["orphans_verified"] is False


def test_the_text_output_names_the_sitemap_problem(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    meta, summary = _crawl({"/sitemap.xml": (503, "")})
    monkeypatch.setattr(crawl_site, "crawl_site", lambda *a, **k: {"meta": meta, "summary": summary, "pages": []})
    monkeypatch.setattr(sys, "argv", ["crawl_site.py", f"{SITE}/"])
    assert crawl_site.main() == 0
    out = capsys.readouterr().out
    assert "SITEMAP NOT FULLY READ" in out and "HTTP 503" in out
    assert "not verified" in out


def test_the_audit_skill_names_the_sitemap_fields() -> None:
    text = (ROOT / "skills" / "seo-audit" / "SKILL.md").read_text(encoding="utf-8")
    for field in ("sitemap_status", "sitemap_capped", "sitemap_errors", "orphans_verified"):
        assert field in text


def test_a_page_cut_at_the_size_limit_makes_the_crawl_partial(monkeypatch: pytest.MonkeyPatch) -> None:
    """The links behind the cut were never seen, so the page must not pass as read in full."""
    monkeypatch.setattr(crawl_site, "MAX_PAGE_BYTES", 2000)
    long_page = "<html><head><title>Home</title></head><body>" + "x " * 2000 + '<a href="/late">late</a></body></html>'
    meta, _ = _crawl({"/": long_page})
    assert meta["pages_cut"] == 1
    assert meta["truncated"] is True and meta["crawl_complete"] is False
    skill = (Path(__file__).resolve().parents[1] / "skills/seo-audit/SKILL.md").read_text(encoding="utf-8")
    assert "`pages_cut`" in skill
