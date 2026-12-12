"""Offline unit tests for scripts/keyword_discover.py."""

from __future__ import annotations

import json
import os
import sys
from urllib.parse import urlparse

import pytest

_SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import keyword_discover as kd  # noqa: E402
from url_safety import URLSafetyError  # noqa: E402


def _sample_crawl_data() -> dict:
    return {
        "meta": {"start_url": "https://example.com/", "canonical_host": "example.com"},
        "pages": [
            {
                "url": "https://example.com/technical-seo-audit",
                "title": "Technical SEO Audit Checklist for SaaS Sites",
                "h1": ["Technical SEO Audit Checklist"],
                "meta_description": "Run a technical SEO audit to fix crawl errors and Core Web Vitals.",
            },
            {
                "url": "https://example.com/blog/technical-seo-audit-guide",
                "title": "Complete Technical SEO Audit Guide 2026",
                "h1": ["How to Run a Technical SEO Audit"],
                "meta_description": "Step by step technical SEO audit workflow for growing teams.",
            },
            {
                "url": "https://example.com/schema-markup-generator",
                "title": "JSON-LD Schema Markup Generator",
                "h1": ["Schema Markup Generator"],
                "meta_description": "Generate validated schema markup for articles, products, and local business pages.",
            },
        ],
    }


def test_offline_discovery_extracts_ngrams_cannibalization_and_honest_stamps() -> None:
    result = kd.discover_keywords(_sample_crawl_data())

    assert result["data_source"] == "unmeasured_discovery"
    assert "Search volume and difficulty are unmeasured" in result["note"]
    assert result["autocomplete_status"] == "disabled"
    assert len(result["keywords"]) > 0

    phrases = [row["keyword"] for row in result["keywords"]]
    assert "technical seo" in phrases
    assert "technical seo audit" in phrases

    for row in result["keywords"]:
        assert row["data_source"] == "unmeasured_discovery"
        assert row["source_type"] == "onsite_ngram"
        assert row["search_volume"] is None
        assert row["difficulty_score"] is None
        assert row["current_position"] is None

    cannib_phrases = {item["phrase"]: item for item in result["cannibalization_candidates"]}
    assert "technical seo" in cannib_phrases
    assert cannib_phrases["technical seo"]["page_count"] == 2
    assert len(cannib_phrases["technical seo"]["urls"]) == 2

    assert len(result["questions"]) > 0
    for q in result["questions"]:
        assert q["source_type"] == "inferred_question"
        assert q["source_type"] != "live_serp_paa"
        assert q["data_source"] == "unmeasured_discovery"


def test_autocomplete_uses_allowlisted_hosts_caps_queries_and_stamps_results() -> None:
    seen_endpoints: list[str] = []

    def mock_fetcher(url: str, timeout: int) -> dict:
        seen_endpoints.append(url)
        host = urlparse(url).hostname
        assert host in kd.AUTOCOMPLETE_ALLOWED_HOSTS
        if host == "suggestqueries.google.com":
            return {
                "status": 200,
                "body": json.dumps(["q", ["how to run technical seo audit", "technical seo tools"]]),
                "error": None,
            }
        return {
            "status": 200,
            "body": json.dumps([{"phrase": "what is schema markup"}, {"phrase": "seo vs sem"}]),
            "error": None,
        }

    result = kd.discover_keywords(
        _sample_crawl_data(),
        seeds=["technical seo", "schema markup", "core web vitals", "crawl budget"],
        autocomplete=True,
        max_queries=50,  # exceeds hard cap of 15
        delay=0.0,
        fetcher=mock_fetcher,
    )

    assert len(seen_endpoints) == 15
    assert result["autocomplete_status"] == "ok"

    ac_keywords = [k for k in result["keywords"] if k["source_type"] == "autocomplete_suggestion"]
    assert len(ac_keywords) > 0
    for row in ac_keywords:
        assert row["data_source"] == "unmeasured_discovery"
        assert row["search_volume"] is None
        assert row["difficulty_score"] is None
        assert row["current_position"] is None

    ac_questions = [q for q in result["questions"] if q["source_type"] == "autocomplete_or_forum"]
    assert len(ac_questions) >= 2
    assert all(q["source_type"] != "live_serp_paa" for q in result["questions"])


@pytest.mark.parametrize(
    "response,expected_status",
    [
        ({"status": 429, "body": "Too Many Requests", "error": None}, "rate_limited"),
        ({"status": 403, "body": "Forbidden", "error": None}, "rate_limited"),
        ({"status": 200, "body": "<html>Please complete the CAPTCHA</html>", "error": None}, "rate_limited"),
        ({"status": 503, "body": "Service Unavailable", "error": None}, "unavailable"),
    ],
)
def test_autocomplete_degrades_with_zero_retries_and_preserves_offline_results(
    response: dict, expected_status: str
) -> None:
    calls = 0

    def mock_fetcher(url: str, timeout: int) -> dict:
        nonlocal calls
        calls += 1
        return response

    result = kd.discover_keywords(
        _sample_crawl_data(),
        seeds=["technical seo"],
        autocomplete=True,
        max_queries=10,
        delay=0.0,
        fetcher=mock_fetcher,
    )

    # Zero retries per provider: at most 1 attempt for Google + 1 for DuckDuckGo.
    assert calls == 2
    assert result["autocomplete_status"] == expected_status
    onsite = [k for k in result["keywords"] if k["source_type"] == "onsite_ngram"]
    assert len(onsite) > 0


def test_autocomplete_allowlist_rejects_other_hosts() -> None:
    with pytest.raises(URLSafetyError):
        kd._assert_allowed_autocomplete_url("https://evil.example.com/ac?q=seo")
    with pytest.raises(URLSafetyError):
        kd._assert_allowed_autocomplete_url("http://suggestqueries.google.com/complete/search?q=seo")
    with pytest.raises(URLSafetyError):
        kd._assert_allowed_autocomplete_url("https://suggestqueries.google.com:8443/complete/search?q=seo")
    with pytest.raises(URLSafetyError):
        kd._assert_allowed_autocomplete_url("https://user:pass@suggestqueries.google.com/complete/search?q=seo")


def test_onsite_filtering_dedup_delimiter_splitting_and_brand_suffix_stripping() -> None:
    crawl_data = {
        "pages": [
            {
                "url": "https://example.com/404-page",
                "final_url": "https://example.com/404-page",
                "status": 404,
                "title": "Not Found Error | Acme Cloud",
                "h1": ["Missing Page Error"],
                "meta_description": "Broken page text. Never index this.",
            },
            {
                "url": "https://example.com/old-seo",
                "final_url": "https://example.com/seo-audit",
                "status": 200,
                "title": "Technical SEO Audit | Acme Cloud",
                "h1": ["What is technical seo audit?"],
                "meta_description": "Audit crawl budget. Improve Core Web Vitals.",
            },
            {
                "url": "https://example.com/seo-audit",
                "final_url": "https://example.com/seo-audit",
                "status": 200,
                "title": "Technical SEO Audit | Acme Cloud",
                "h1": ["WHAT IS TECHNICAL SEO AUDIT?"],
                "meta_description": "Audit crawl budget. Improve Core Web Vitals.",
            },
            {
                "url": "https://example.com/schema-guide",
                "final_url": "https://example.com/schema-guide",
                "status": 200,
                "title": "Schema Markup Guide - Acme Cloud",
                "h1": ["Schema Markup Guide"],
                "meta_description": "Validate JSON-LD schema: boost rich results.",
            },
            {
                "url": "https://example.com/speed-tips",
                "final_url": "https://example.com/speed-tips",
                "status": 200,
                "title": "Page Speed Optimization | Acme Cloud",
                "h1": ["Page Speed Optimization"],
                "meta_description": "Reduce layout shift; optimize hero images.",
            },
            {
                "url": "https://example.com/pricing",
                "final_url": "https://example.com/pricing",
                "status": 200,
                "title": "Transparent Pricing Plans | Acme Cloud",
                "h1": ["Transparent Pricing Plans"],
                "meta_description": "Flexible pricing tiers, no hidden fees.",
            },
        ]
    }

    res = kd.discover_keywords(crawl_data)
    phrases = {row["keyword"] for row in res["keywords"]}
    cannib_phrases = {row["phrase"] for row in res["cannibalization_candidates"]}

    # 404 page excluded.
    assert "missing page" not in phrases
    assert "not found" not in phrases
    # Cross-delimiter phantom n-grams excluded ("budget improve", "audit acme", "schema boost").
    assert "budget improve" not in phrases
    assert "audit acme" not in phrases
    assert "schema boost" not in phrases
    # Site-wide repeated brand suffix (>50% of >=4 titled pages) excluded.
    assert "acme cloud" not in phrases
    assert "acme cloud" not in cannib_phrases
    # Deduplicated by final_url so /old-seo + /seo-audit do not create false cannibalization.
    assert "technical seo" not in cannib_phrases
    # Case-insensitive question deduplication.
    q_lowers = [q["question"].lower() for q in res["questions"]]
    assert len(q_lowers) == len(set(q_lowers))


def test_autocomplete_parses_json_before_captcha_and_handles_302_sorry_and_long_queries() -> None:
    # 1. Valid JSON containing "captcha" as a search topic must NOT trigger rate_limited.
    suggestions, err = kd._parse_autocomplete_payload(
        "google", json.dumps(["captcha", ["captcha accessibility", "recaptcha v3 seo"]])
    )
    assert err is None
    assert suggestions == ["captcha accessibility", "recaptcha v3 seo"]

    # 2. HTTP 302 redirect to /sorry/index triggers rate_limited.
    def sorry_fetcher(url: str, timeout: int) -> dict:
        return {
            "status": 302,
            "headers": {"Location": "https://www.google.com/sorry/index?continue=x"},
            "body": "",
            "error": None,
        }

    res_302 = kd.discover_keywords(
        _sample_crawl_data(),
        seeds=["technical seo"],
        autocomplete=True,
        delay=0.0,
        fetcher=sorry_fetcher,
    )
    assert res_302["autocomplete_status"] == "rate_limited"

    # 3. Non-dict fetcher response degrades cleanly to unavailable.
    res_bad = kd.discover_keywords(
        _sample_crawl_data(),
        seeds=["technical seo"],
        autocomplete=True,
        delay=0.0,
        fetcher=lambda url, timeout: None,  # type: ignore[arg-type, return-value]
    )
    assert res_bad["autocomplete_status"] == "unavailable"

    # 4. Query length capped at 120 chars.
    long_seed = "word " * 60
    queries = kd._build_autocomplete_queries([long_seed], [], max_queries=5)
    assert all(len(q) <= kd.MAX_AUTOCOMPLETE_QUERY_CHARS for q in queries)


def test_cli_reads_crawl_json_and_writes_output(tmp_path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    crawl_file = tmp_path / "crawl-summary.json"
    out_file = tmp_path / "keywords.json"
    crawl_file.write_text(json.dumps(_sample_crawl_data()), encoding="utf-8")

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "keyword_discover.py",
            "--crawl",
            str(crawl_file),
            "--seeds",
            "technical seo",
            "--output",
            str(out_file),
            "--json",
        ],
    )

    rc = kd.main()
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["data_source"] == "unmeasured_discovery"
    assert payload["autocomplete_status"] == "disabled"
    assert json.loads(out_file.read_text(encoding="utf-8")) == payload


def test_offline_mode1_does_not_require_requests_package(tmp_path):
    """Mode 1 (offline n-gram extraction) must run on Python stdlib without requests."""
    import subprocess
    from pathlib import Path

    crawl_file = tmp_path / "crawl-summary.json"
    crawl_file.write_text(json.dumps(_sample_crawl_data()), encoding="utf-8")
    script_path = Path(kd.__file__).resolve()

    code = (
        "import sys; sys.modules['requests'] = None; "
        f"import runpy; sys.argv = [{str(script_path)!r}, '--crawl', {str(crawl_file)!r}, '--json']; "
        "runpy.run_path(sys.argv[0], run_name='__main__')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["data_source"] == "unmeasured_discovery"
    assert payload["autocomplete_status"] == "disabled"
    assert len(payload["keywords"]) > 0
