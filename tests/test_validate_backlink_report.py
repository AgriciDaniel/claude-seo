"""Backlink report validation regressions."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

_SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import validate_backlink_report as vbr  # noqa: E402


def test_unflattened_graph_schema_is_flagged_as_error() -> None:
    issues = vbr.validate_schema_claims({"schema": [{"@graph": [{"@type": "Product"}]}]})

    assert len(issues) == 1
    assert issues[0]["severity"] == "error"
    assert "@graph" in issues[0]["message"]


def test_deprecated_howto_schema_is_flagged_as_error() -> None:
    issues = vbr.validate_schema_claims({"schema": [{"@type": "HowTo"}]})

    assert len(issues) == 1
    assert issues[0]["severity"] == "error"
    assert "HowTo" in issues[0]["message"]


def test_schema_type_array_is_not_flagged() -> None:
    issues = vbr.validate_schema_claims({"schema": [{"@type": ["Product", "ItemPage"]}]})

    assert issues == []


def test_deprecated_howto_inside_type_array_is_flagged_as_error() -> None:
    issues = vbr.validate_schema_claims({"schema": [{"@type": ["Article", "HowTo"]}]})

    assert len(issues) == 1
    assert issues[0]["severity"] == "error"
    assert "HowTo" in issues[0]["message"]


def test_verification_summary_mismatch_is_flagged_as_error() -> None:
    verify_data = {
        "data": {
            "results": [{"status": "verified"}, {"status": "verified"}],
            "summary": {"total": 2, "verified": 1},
        }
    }

    issues = vbr.validate_verification_results(verify_data)

    assert len(issues) == 1
    assert issues[0]["severity"] == "error"
    assert "verified=1" in issues[0]["message"]


def test_social_media_link_removed_with_200_is_flagged_as_error() -> None:
    verify_data = {
        "data": {
            "results": [{
                "source_url": "https://www.instagram.com/somepage",
                "status": "link_removed",
                "http_status": 200,
            }],
            "summary": {"total": 1, "link_removed": 1},
        }
    }

    issues = vbr.validate_verification_results(verify_data)

    assert any(i["severity"] == "error" and "unverifiable_js" in i["message"] for i in issues)


def test_health_score_with_insufficient_data_is_flagged_as_error() -> None:
    issues = vbr.validate_health_score({"total_factors": 7, "factors_with_data": 2, "score": 82})

    assert len(issues) == 1
    assert issues[0]["severity"] == "error"
    assert "INSUFFICIENT DATA" in issues[0]["message"]


def test_health_score_with_sufficient_data_is_not_flagged() -> None:
    issues = vbr.validate_health_score({"total_factors": 7, "factors_with_data": 6, "score": 82})

    assert issues == []


def test_validate_report_status_is_fail_when_errors_present() -> None:
    result = vbr.validate_report({"parsed_data": {"schema": [{"@type": "HowTo"}]}})

    assert result["status"] == "FAIL"
    assert result["data"]["errors"] == 1


def test_validate_report_status_is_pass_when_no_issues() -> None:
    result = vbr.validate_report({"parsed_data": {"schema": [{"@type": "Organization"}]}})

    assert result["status"] == "PASS"
    assert result["data"]["total_issues"] == 0


def _social_issues(source_url: str) -> list:
    return vbr.validate_verification_results({"data": {
        "results": [{"source_url": source_url, "status": "link_removed", "http_status": 200}],
        "summary": {"total": 1, "link_removed": 1},
    }})


@pytest.mark.parametrize("host", ["netflix.com", "fedex.com", "wix.com", "notfacebook.com", "x.com.example.org"])
def test_host_that_only_contains_a_social_name_is_not_flagged(host: str) -> None:
    """#612: "x.com" is a substring of netflix.com."""
    assert _social_issues(f"https://{host}/p") == []


@pytest.mark.parametrize("source", [
    "https://x.com/p", "https://mobile.x.com/p", "https://X.com:443/p", "www.instagram.com/p/1",
    "//www.facebook.com/p", "youtube.com",
])
def test_social_host_is_flagged_with_or_without_a_scheme(source: str) -> None:
    assert len(_social_issues(source)) == 1


def test_reciprocal_link_is_found_when_the_source_has_no_scheme() -> None:
    issues = vbr.validate_reciprocal_links(
        {"links": {"external": [{"href": "https://www.partner.example/a"}]}},
        {"data": {"results": [{"status": "verified", "source_url": "partner.example/b"}]}},
    )
    assert issues and issues[0]["domains"] == ["partner.example"]


def test_capped_common_crawl_scan_is_not_reported_as_absence() -> None:
    issues = vbr.validate_cc_claims({"status": "below_scanned_range", "data": {
        "in_crawl": None, "in_rankings": None, "domains_scanned": 22185879}})
    assert len(issues) == 1
    assert "22,185,879" in issues[0]["message"]
    assert "never 'not in Common Crawl'" in issues[0]["message"]


def _run(args: list, stdin: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, os.path.join(_SCRIPTS, "validate_backlink_report.py"), *args],
                          input=stdin, capture_output=True, timeout=60)


@pytest.mark.parametrize("via_stdin", [False, True])
def test_report_with_a_byte_order_mark_is_read(tmp_path, via_stdin: bool) -> None:
    """#619: Windows tools save UTF-8 with a BOM."""
    content = b"\xef\xbb\xbf" + "{\"note\": \"caf\u00e9\"}".encode()
    path = tmp_path / "report.json"
    path.write_bytes(content)
    result = _run(["--report", "-", "--json"], content) if via_stdin else _run(["--report", str(path), "--json"])
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "PASS"


def test_report_that_is_not_utf8_gives_a_clean_error(tmp_path) -> None:
    path = tmp_path / "report.json"
    path.write_bytes(b'{"note": "caf\xe9"}')
    result = _run(["--report", str(path), "--json"])
    assert result.returncode == 1
    assert b"not UTF-8" in result.stderr
    assert b"Traceback" not in result.stderr


@pytest.mark.parametrize("summary, expected", [
    ({"total": 3, "verified": 1, "lost": 2}, ["lost=2", "total=3"]),
    ({"total": 1, "verified": 1, "lost": 2}, ["lost=2"]),
    ({"total": 2, "verified": 1}, ["total=2"]),
    ({"verified": 1}, ["total="]),
    ({"total": 1}, ["verified=0"]),
    ({"total": 1, "verified": 1, "lost": 0}, []),
])
def test_verification_counts_match_rows_in_both_directions(summary, expected):
    issues = vbr.validate_verification_results({
        "data": {"results": [{"status": "verified"}], "summary": summary},
    })
    assert len(issues) == len(expected)
    for mismatch in expected:
        assert any(i["severity"] == "error" and mismatch in i["message"] for i in issues)
