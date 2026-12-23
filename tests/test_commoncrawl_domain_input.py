"""What commoncrawl_graph.py looks up for a given input.

The graph holds registrable domains only. An input that can never match a row must
not come back as "not found in this Common Crawl release". All tests run offline.
"""

from __future__ import annotations

import gzip
import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import commoncrawl_graph as ccg  # noqa: E402

RELEASE = "cc-main-2026-jul-aug-sep"
DOMAINS = ("com.example", "de.xn--mnchen-3ya", "com.mywww", "org.httpbin", "uk.co.example",
           "io.example", "fr.asso.example", "uk.gov.www", "com.www")


class _Response:
    headers: dict = {}

    def __init__(self, text: str):
        self.raw = io.BytesIO(gzip.compress(text.encode()))

    def raise_for_status(self) -> None:
        pass

    def close(self) -> None:
        pass


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list:
    urls: list[str] = []

    def get(url: str, **_kwargs):
        urls.append(url)
        if url.endswith(ccg.VERTICES_SUFFIX):
            return _Response("".join(f"{i}\t{d}\n" for i, d in enumerate(DOMAINS)))
        return _Response("".join(f"{i}\t0.4\t{i}\t0.2\t{d}\t3\n" for i, d in enumerate(DOMAINS, 1)))

    monkeypatch.setattr(ccg, "get_cache_dir", lambda: str(tmp_path))
    monkeypatch.setattr(ccg, "validate_url", lambda _url: True)
    monkeypatch.setattr(ccg.requests, "get", get)
    return urls


@pytest.mark.parametrize(
    "value, expected",
    [
        ("example.com", "example.com"),
        ("example.com/", "example.com"),
        ("https://www.Example.com:443/page?x=1", "example.com"),
        ("example.com.", "example.com"),
        ("m\u00fcnchen.de", "xn--mnchen-3ya.de"),
        ("www.m\u00fcnchen.de", "xn--mnchen-3ya.de"),
        ("mywww.com", "mywww.com"),
        ("www.com", "www.com"),
        ("httpbin.org", "httpbin.org"),
        ("www.example.co.uk", "example.co.uk"),
        ("www.gov.uk", "www.gov.uk"),
        ("www.example.io", "example.io"),
        ("example.asso.fr", "example.asso.fr"),
    ],
)
def test_the_input_is_reduced_to_the_domain_in_the_graph(calls, value, expected) -> None:
    result = ccg.get_domain_metrics(value, release=RELEASE)
    assert result["status"] == "success", result["error"]
    assert result["data"]["domain"] == expected
    assert result["data"]["in_crawl"] is True and result["data"]["in_rankings"] is True


@pytest.mark.parametrize(
    "value, instead",
    [
        ("blog.example.com", "example.com"),
        ("https://www.blog.example.com/x", "example.com"),
        ("blog.example.co.uk", "example.co.uk"),
        ("shop.m\u00fcnchen.de", "xn--mnchen-3ya.de"),
    ],
)
def test_a_subdomain_is_an_error_that_names_the_domain_to_enter(calls, value, instead) -> None:
    result = ccg.get_domain_metrics(value, release=RELEASE)
    assert result["status"] == "error" and result["data"] is None
    assert f"Enter {instead} instead" in result["error"]
    assert calls == []


@pytest.mark.parametrize("value", ["myshop.myshopify.com", "client.vercel.app", "someone.github.io"])
def test_a_site_on_a_shared_platform_does_not_get_the_platforms_numbers(calls, value) -> None:
    error = ccg.get_domain_metrics(value, release=RELEASE)["error"]
    assert "shared platform" in error and "report 'Not Assessed'" in error


def test_agents_and_skills_know_the_shared_platform_rule() -> None:
    root = Path(__file__).resolve().parents[1]
    for rel in ("agents/seo-backlinks.md", "skills/seo-backlinks/SKILL.md", "skills/seo/references/free-backlink-sources.md"):
        text = (root / rel).read_text(encoding="utf-8")
        assert "shared platform (myshopify.com," in text and "do not run it again" in text, rel


def test_a_possible_subdomain_that_is_not_in_the_graph_is_no_finding(calls, tmp_path) -> None:
    result = ccg.get_domain_metrics("blog.example.io", release=RELEASE)
    assert result["status"] == "error" and result["data"] is None
    assert "subdomain" in result["error"] and "for example example.io. " in result["error"]
    assert list(tmp_path.iterdir()) == []


def test_a_possible_subdomain_below_the_scanned_range_says_so(calls, monkeypatch) -> None:
    def capped(*_args, **_kwargs):
        raise ccg.ScanCapReached(1000)

    monkeypatch.setattr(ccg, "_stream_gz_chunked", capped)
    result = ccg.get_domain_metrics("blog.example.io", release=RELEASE)
    assert result["status"] == "below_scanned_range"
    assert "subdomain" in result["data"]["note"]
    assert "subdomain" not in ccg.get_domain_metrics("other.io", release=RELEASE)["data"]["note"]


def test_an_old_cached_absence_of_a_possible_subdomain_is_not_reused(calls) -> None:
    ccg._save_cache("blog.example.io", RELEASE, {
        "status": "success", "data": {"in_crawl": False}, "metadata": {"lookup_complete": True}})
    assert ccg.get_domain_metrics("blog.example.io", release=RELEASE)["status"] == "error"


def test_a_registrable_domain_that_is_absent_is_still_a_finding(calls) -> None:
    result = ccg.get_domain_metrics("missing.com", release=RELEASE)
    assert result["status"] == "success" and result["data"]["in_crawl"] is False


@pytest.mark.parametrize("value", ["", "localhost", "not a domain.com", "192.0.2.1", "http://[2001:db8::1]/"])
def test_an_input_without_a_domain_name_is_an_error(calls, value) -> None:
    result = ccg.get_domain_metrics(value, release=RELEASE)
    assert result["status"] == "error" and "domain" in result["error"]
    assert calls == []
