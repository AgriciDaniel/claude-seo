"""Offline regressions for URL identity and report generation."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import audit_score  # noqa: E402
import crawl_site  # noqa: E402
import drift_compare  # noqa: E402
import google_report  # noqa: E402
import keyword_discover  # noqa: E402
import parse_html  # noqa: E402
import validate_backlink_report  # noqa: E402

URL = "https://example.com/p"


@pytest.mark.parametrize("normalize", [crawl_site.normalize_url, crawl_site._prepare_fetch_url])
def test_crawler_keeps_path_parameters_distinct(normalize):
    for color in ("red", "blue"):
        url = f"{URL};{color}?size=L"
        assert normalize(url + "&utm_source=test#fragment") == url


def test_keyword_dedup_folds_host_and_scheme_only():
    urls = [URL, "https://example.com/P", URL + "?q=Tea", URL + "?q=tea"]
    pages = [{"final_url": u, "title": "Fresh tea leaves", "status": 200}
             for u in [*urls, "HTTPS://EXAMPLE.COM/p"]]
    keywords, _, _ = keyword_discover._extract_onsite_keywords(pages)
    assert {url for row in keywords for url in row["urls"]} == set(urls)


def test_findings_footer_includes_unmeasured_rows_without_scoring_them():
    html = google_report._build_weighted_score_table([
        {"name": "A", "weight": 80, "score": 80, "findings": []},
        {"name": "B", "weight": 20, "score": None, "findings": ["x", "y"]},
    ])
    plain = html.replace("<strong>", "").replace("</strong>", "")
    assert re.findall(r'<td class="num">(\d+)</td></tr>', plain) == ["0", "2", "2"]
    assert "<strong>80/100</strong>" in html and "<strong>80%</strong>" in html


def test_robots_for_another_crawler_do_not_trigger_google_drift():
    parsed = parse_html.parse_html('<meta name="bingbot" content="noindex">', URL)
    assert not drift_compare.rule_04_noindex_added({}, parsed)["triggered"]


def _report(payload):
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPTS / "drift_report.py"), "--stdin"],
        input=json.dumps(payload), text=True, capture_output=True, timeout=10,
    )


@pytest.mark.parametrize("payload", [
    {}, None, [], {"url": URL, "baselines": [], "comparisons": []},
    {"url": URL, "summary": {}, "triggered_findings": [], "untriggered_findings": []},
    {"url": URL, "summary": {"critical": 0, "warning": 0, "info": 0, "triggered": 0},
     "triggered_findings": [None], "untriggered_findings": []},
    {"url": URL, "summary": {"critical": 0, "warning": 0, "info": 0, "triggered": 1},
     "triggered_findings": [{"severity": "CRITICAL", "rule": "noindex_added"}],
     "untriggered_findings": []},
])
def test_drift_report_rejects_non_comparisons(payload):
    run = _report(payload)
    assert run.returncode == 1 and not run.stdout
    assert "comparison" in run.stderr.lower() and "Traceback" not in run.stderr


@pytest.mark.parametrize("blocked", [True, False])
def test_drift_report_accepts_comparisons_with_and_without_changes(blocked):
    finding = drift_compare.rule_04_noindex_added({}, {"meta_robots": "noindex" if blocked else "index"})
    run = _report({
        "url": URL,
        "summary": {"critical": int(blocked), "warning": 0, "info": 0,
                    "triggered": int(blocked), "total_rules": 1},
        "triggered_findings": [finding] if blocked else [],
        "untriggered_findings": [] if blocked else [finding],
    })
    assert run.returncode == 0
    assert ("DRIFT DETECTED" if blocked else "NO DRIFT") in run.stdout


def test_compact_drift_input_never_implies_passed_checks():
    empty = _report({"url": URL, "changes": []})
    assert empty.returncode == 0
    assert "NO CHECK RESULTS" in empty.stdout and "NO DRIFT" not in empty.stdout
    finding = drift_compare.rule_04_noindex_added({}, {"meta_robots": "noindex"})
    changed = _report({"url": URL, "changes": [finding]})
    assert changed.returncode == 0 and "DRIFT DETECTED" in changed.stdout


def test_crawl_fetches_parameterized_start_and_sibling_separately():
    red, blue = URL + ";red", URL + ";blue"
    pages = {red: b'<a href="/p;blue">Blue</a>', blue: b"<title>Blue</title>"}
    fetched = []

    def fetch(url):
        fetched.append(url)
        return {"url": url, "status": 200 if url in pages else 404,
                "headers": {"Content-Type": "text/html"}, "body": pages.get(url, b"")}

    result = crawl_site.crawl_site(red, include_sitemap=False, fetcher=fetch)
    assert fetched.count(red) == fetched.count(blue) == 1
    assert {page["url"] for page in result["pages"]} == {red, blue}


def test_drift_report_stdin_accepts_utf8_bom():
    run = subprocess.run(
        [sys.executable, "-B", str(SCRIPTS / "drift_report.py"), "--stdin"],
        input=("\ufeff" + json.dumps({"url": URL, "changes": []})).encode("utf-8"),
        capture_output=True, timeout=10, env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},  # as scripts/runtime.py
    )
    assert run.returncode == 0, run.stderr
    assert b"NO CHECK RESULTS" in run.stdout


def test_audit_score_rejects_duplicate_canonical_with_custom_category():
    with pytest.raises(audit_score.ScoreError, match="appears twice"):
        audit_score.apply_score({
            "categories": [
                {"name": "Schema", "weight": 30, "score": 80},
                {"name": "Structured Data", "weight": 30, "score": 80},
                {"name": "Custom", "weight": 40, "score": 90},
            ]
        })


def test_backlink_summary_rejects_boolean_counts():
    issues = validate_backlink_report.validate_verification_results({
        "data": {
            "results": [{"source_url": URL, "status": "verified"}],
            "summary": {"total": True, "verified": True},
        }
    })
    assert len(issues) == 2
