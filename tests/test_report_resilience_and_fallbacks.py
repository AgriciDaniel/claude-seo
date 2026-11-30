"""Resilience, error surfacing, defensive parsing, and fallback tests for google_report.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

_SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import google_report  # noqa: E402


def test_upstream_errors_render_warning_callouts_and_prevent_false_green_banner(tmp_path: Path) -> None:
    data = {
        "psi": {
            "error": "PSI 429 Too Many Requests <script>alert(1)</script>",
            "mobile": {"error": "Mobile timeout after 30s"},
            "desktop": {"error": "Desktop quota exhausted"},
        },
        "gsc": {"error": "GSC 403 User does not have sufficient permission"},
        "inspection": {"error": "URL Inspection daily quota exceeded"},
    }

    result = google_report.generate_report(
        "full", data, "example.com", tmp_path, output_format="html",
    )

    assert result["error"] is None
    html = Path(result["files"][0]).read_text(encoding="utf-8")
    assert "PSI 429 Too Many Requests &lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script>alert(1)</script>" not in html
    assert "Mobile timeout after 30s" in html
    assert "Desktop quota exhausted" in html
    assert "GSC 403 User does not have sufficient permission" in html
    assert "URL Inspection daily quota exceeded" in html
    assert "No critical issues detected." not in html
    assert "Data unavailable:" in html


def test_empty_payload_never_shows_false_green_banner(tmp_path: Path) -> None:
    result = google_report.generate_report(
        "full", {}, "example.com", tmp_path, output_format="html",
    )
    assert result["error"] is None
    html = Path(result["files"][0]).read_text(encoding="utf-8")
    assert "No critical issues detected." not in html
    assert "Data unavailable:" in html


def test_healthy_metrics_without_errors_still_show_green_banner() -> None:
    data = {
        "psi": {
            "lighthouse_scores": {
                "performance": 96,
                "accessibility": 98,
                "best-practices": 100,
                "seo": 100,
            }
        }
    }
    html = google_report._build_recommendations(data, section_num=3)
    assert "No critical issues detected." in html


def test_explicit_null_optional_sections_survive_html_pdf_and_xlsx(tmp_path: Path) -> None:
    data = {
        "summary": {"health_score": 78, "business_type": "SaaS"},
        "psi": None,
        "crux": None,
        "crux_history": None,
        "gsc": None,
        "inspection": None,
    }
    out_fmt = "all" if google_report.HTML is not None else "html"
    result = google_report.generate_report(
        "full", data, "example.com", tmp_path, output_format=out_fmt,
    )
    assert result["error"] is None
    assert len(result["files"]) >= 1
    if out_fmt == "html":
        openpyxl = pytest.importorskip("openpyxl")
        xlsx = google_report.generate_xlsx(data, "example.com", "full", tmp_path)
        assert xlsx and Path(xlsx).is_file()
        assert "Summary" in openpyxl.load_workbook(xlsx).sheetnames


def test_string_and_null_scores_do_not_crash_html_charts_or_xlsx(tmp_path: Path) -> None:
    data = {
        "summary": {"health_score": "N/A"},
        "psi": {
            "lighthouse_scores": {
                "performance": "85",
                "accessibility": "N/A",
                "best-practices": None,
                "seo": None,
            },
            "lab_metrics": {
                "largest-contentful-paint": {"score": None, "display": "2.4 s"},
            },
        },
        "crux": {
            "metrics": {
                "cumulative_layout_shift": {
                    "label": "CLS",
                    "p75": "0.08",
                    "rating": "good",
                    "distribution": {"good": "90", "needs_improvement": 8, "poor": None},
                },
                "largest_contentful_paint": {
                    "label": "LCP",
                    "p75": None,
                    "unit": "ms",
                    "rating": "good",
                    "distribution": {"good": 80, "needs_improvement": 15, "poor": 5},
                },
                "interaction_to_next_paint": {
                    "label": "INP",
                    "rating": "needs-improvement",
                },
            }
        },
    }

    result = google_report.generate_report(
        "full", data, "example.com", tmp_path, output_format="html",
    )
    assert result["error"] is None
    html = Path(result["files"][0]).read_text(encoding="utf-8")
    assert "0.080" in html
    assert "N/A/100" not in html
    assert "85/100" in html

    openpyxl = pytest.importorskip("openpyxl")
    xlsx = google_report.generate_xlsx(data, "example.com", "full", tmp_path)
    assert xlsx and Path(xlsx).is_file()
    wb = openpyxl.load_workbook(xlsx)
    assert "Summary" in wb.sheetnames


def test_gsc_null_fields_and_empty_keys_do_not_crash(tmp_path: Path) -> None:
    data = {
        "property": "sc-domain:example.com",
        "totals": {"clicks": None, "impressions": None, "ctr": None},
        "rows": [
            {"keys": [], "clicks": None, "impressions": None, "ctr": None, "position": None},
            {"keys": ["valid query"], "clicks": 4, "impressions": 120, "ctr": 3.3, "position": 5.2},
        ],
        "quick_wins": [
            {"keys": [], "clicks": None, "impressions": None, "position": None},
        ],
    }

    result = google_report.generate_report(
        "gsc-performance", data, "example.com", tmp_path, output_format="html",
    )
    assert result["error"] is None
    html = Path(result["files"][0]).read_text(encoding="utf-8")
    assert "valid query" in html
    assert "N/A" in html


def test_inspection_null_total_and_null_pass_do_not_crash(tmp_path: Path) -> None:
    data = {
        "total": None,
        "summary": {"pass": None, "fail": None},
        "results": [],
    }
    result = google_report.generate_report(
        "indexation", data, "example.com", tmp_path, output_format="html",
    )
    assert result["error"] is None
    html = Path(result["files"][0]).read_text(encoding="utf-8")
    assert "Indexation Status" in html
    assert "N/A/100" not in html


def test_title_page_score_suffix_subtitle_and_audited_url(tmp_path: Path) -> None:
    gsc = {
        "totals": {"clicks": 1240, "impressions": 45000, "ctr": 2.75},
        "rows": [{"query": "brand", "clicks": 1240, "impressions": 45000, "ctr": 2.75, "position": 1.2}],
    }
    res_gsc = google_report.generate_report(
        "gsc-performance", gsc, "example.com", tmp_path / "gsc", output_format="html",
    )
    gsc_html = Path(res_gsc["files"][0]).read_text(encoding="utf-8")
    assert "1,240" in gsc_html
    assert "1,240<span" not in gsc_html
    assert "/100</span></div>\n    <div class=\"score-label\">Total Clicks" not in gsc_html
    assert "Google Search Analytics Report" in gsc_html

    idx = {"total": 42, "summary": {"pass": 40, "fail": 2}}
    res_idx = google_report.generate_report(
        "indexation", idx, "example.com", tmp_path / "idx", output_format="html",
    )
    idx_html = Path(res_idx["files"][0]).read_text(encoding="utf-8")
    assert "URL Index Coverage Analysis" in idx_html
    assert '42</div>' in idx_html

    title_html = google_report._build_title_page(
        "example.com",
        "Full SEO Audit Report",
        "Custom Executive Subtitle",
        score=88,
        score_label="SEO Health Score",
        audited_url="https://example.com/",
    )
    assert '<div class="subtitle">Custom Executive Subtitle</div>' in title_html
    assert '<div class="url">https://example.com/</div>' in title_html


def test_toc_matches_body_when_action_plan_has_empty_phases(tmp_path: Path) -> None:
    data = {
        "summary": {"health_score": 75},
        "action_plan": {"phases": []},
    }
    result = google_report.generate_report(
        "full", data, "example.com", tmp_path, output_format="html",
    )
    assert result["error"] is None
    html = Path(result["files"][0]).read_text(encoding="utf-8")
    toc_part = html.split("TABLE OF CONTENTS", 1)[1].split("EXECUTIVE SUMMARY", 1)[0]
    assert "Recommendations" in toc_part
    assert "Action Plan" not in toc_part


def test_full_report_does_not_leak_top_level_rows_into_gsc_or_inspection_charts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = []
    monkeypatch.setattr(google_report, "chart_top_queries", lambda d, p: called.append("gsc") or "")
    monkeypatch.setattr(google_report, "chart_index_status", lambda d, p: called.append("idx") or "")

    data = {
        "summary": {"health_score": 81},
        "rows": [{"query": "should not chart", "impressions": 500, "clicks": 10}],
    }
    result = google_report.generate_report(
        "full", data, "example.com", tmp_path, output_format="html",
    )
    assert result["error"] is None
    assert called == []


def test_cli_exits_nonzero_on_non_dict_json_and_failed_generation(tmp_path: Path) -> None:
    bad_json = tmp_path / "list.json"
    bad_json.write_text(json.dumps([1, 2, 3]), encoding="utf-8")

    proc = subprocess.run(
        [
            sys.executable,
            str(Path(google_report.__file__)),
            "--type", "full",
            "--data", str(bad_json),
            "--domain", "example.com",
            "--output-dir", str(tmp_path),
            "--format", "html",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "top-level object" in proc.stderr


def test_corrupt_pdf_returns_structured_issue_without_raising(tmp_path: Path) -> None:
    pytest.importorskip("pypdf")
    corrupt = tmp_path / "corrupt.pdf"
    corrupt.write_bytes(b"NOT A REAL PDF FILE AT ALL")
    html = '<div class="section">' + ("Enough real text for review check. " * 4) + "</div>"

    review = google_report._review_pdf(str(corrupt), html)

    assert review["status"].startswith("WARN")
    assert any("unreadable by pypdf" in issue for issue in review["issues"])


def test_deterministic_generated_at_for_html_and_xlsx(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    fixed_dt = datetime(2026, 5, 14, 9, 30)
    data = {"summary": {"health_score": 84, "business_type": "SaaS"}}

    res = google_report.generate_report(
        "full", data, "example.com", tmp_path, output_format="html", generated_at=fixed_dt,
    )
    assert res["error"] is None
    html = Path(res["files"][0]).read_text(encoding="utf-8")
    assert "May 14, 2026" in html

    xlsx_path = google_report.generate_xlsx(
        data, "example.com", "full", tmp_path, generated_at=fixed_dt,
    )
    assert Path(xlsx_path).name == "SEO-Audit-Report-example.com-20260514-0930.xlsx"
    wb = openpyxl.load_workbook(xlsx_path)
    assert wb["Summary"]["B4"].value == "2026-05-14 09:30"


def test_css_forbids_break_inside_avoid_and_no_em_en_dashes(tmp_path: Path) -> None:
    res = google_report.generate_report(
        "full", {"summary": {"health_score": 80}}, "example.com", tmp_path, output_format="html",
    )
    html = Path(res["files"][0]).read_text(encoding="utf-8")
    assert "page-break-inside" not in html
    assert "break-inside" not in html
    assert chr(0x2014) not in html
    assert chr(0x2013) not in html


def test_quadrant_effort_buckets_and_informational_bullet_filtering() -> None:
    for effort_label in ("Moderate", "Medium", "Half day", "1 day"):
        score = google_report._quadrant_effort_score({"effort": effort_label}, "Refactor templates", "High", None)
        assert score >= 58.0, f"{effort_label} should map to Strategic Bets (>=58), got {score}"

    data = {
        "categories": [
            {
                "name": "Technical SEO",
                "score": 88,
                "findings": [
                    {"title": "No critical crawl errors detected", "severity": "Low"},
                    {"title": "None found in sitemap", "severity": "Low"},
                    {"title": "0 critical redirect loops", "severity": "Low"},
                    {"title": "Consolidate duplicate service hubs", "severity": "High", "effort": "Half day"},
                    {"title": "Add missing canonical tag", "severity": "Critical", "effort": "15 min"},
                ],
            }
        ],
        "action_plan": {
            "phases": [
                {
                    "name": "Phase 1",
                    "items": [
                        "No critical indexation blockers",
                        {"title": "Fix canonical tag", "priority": "Critical", "effort": "15 min"},
                    ],
                }
            ]
        },
    }
    items = google_report._collect_quadrant_items(data)
    titles = [it["title"] for it in items]
    assert not any("no critical" in t.lower() or "none found" in t.lower() or "0 critical" in t.lower() for t in titles)
    by_title = {it["title"]: it for it in items}
    assert by_title["Consolidate duplicate service hubs"]["quadrant"] == "Strategic Bets"
    assert by_title["Add missing canonical tag"]["quadrant"] == "Quick Wins"

    cat_html = google_report._build_full_audit_categories(data)
    assert 'data-title="No critical crawl errors detected"' not in cat_html
    assert 'data-title="Consolidate duplicate service hubs"' in cat_html
    assert 'class="category-block"' in cat_html
    assert 'data-wb-empty' in cat_html

    plan_html = google_report._build_audit_action_plan(data)
    assert 'data-title="No critical indexation blockers"' not in plan_html
    assert 'data-title="Fix canonical tag"' in plan_html


def test_executive_summary_health_score_uses_audit_score_color() -> None:
    html = google_report._build_executive_summary(
        "example.com", "May 14, 2026", {"summary": {"health_score": 84}}, "full",
    )
    assert f'style="color: {google_report.BRAND["success"]};">84/100' in html


def test_mobile_screenshot_css_dark_mode_and_atf_caption(tmp_path: Path) -> None:
    assert google_report._default_screenshot_caption("mobile_atf.png", "Mobile") == "Mobile (Above the Fold)"
    assert google_report._default_screenshot_caption("desktop_atf.png", "Desktop") == "Desktop (Above the Fold)"

    res = google_report.generate_report(
        "full", {"summary": {"health_score": 82}}, "example.com", tmp_path, output_format="html",
    )
    html = Path(res["files"][0]).read_text(encoding="utf-8")
    assert "object-fit: contain;" in html
    assert "width: auto;" in html
    assert "max-width: 100%;" in html
    assert ".svg-chart-wrap {\n    background: #ffffff;\n    color: #1e293b;" in html
    assert "a {\n      color: var(--brand-navy);" in html
    assert "matchMedia(\"(prefers-color-scheme: dark)\")" in html
    assert "\\u2028\\u2029" in html
    assert "Object.prototype.hasOwnProperty.call(state.checked, id)" in html


def test_review_html_catches_file_images_under_csp_and_empty_h3() -> None:
    bad_html = (
        '<html><head><meta http-equiv="Content-Security-Policy" '
        'content="default-src \'none\'; img-src data:;"></head><body>'
        '<div class="section"><h3>Empty Subsection</h3><h3>Real Subsection</h3>'
        '<p>Enough text content inside this section to clear fifty characters easily.</p>'
        '<img src="file:///tmp/chart.png" alt="chart"></div></body></html>'
    )
    review = google_report._review_html(bad_html)
    assert review["status"].startswith("WARN")
    assert any("file:// image" in i for i in review["issues"])
    assert any("empty subsection heading" in i for i in review["issues"])


def test_review_pdf_strips_running_footer_fragments_for_blank_page_check(tmp_path: Path) -> None:
    if google_report.HTML is None:
        pytest.skip("weasyprint unavailable")
    pytest.importorskip("pypdf")

    # Build a PDF whose page 2 has ONLY the @page running footer (no body text).
    css = google_report._build_css("example.com", "SEO Audit Report")
    html = (
        f"<!DOCTYPE html><html><head><meta charset='UTF-8'><style>{css}</style></head><body>"
        "<div class='section'><p>" + ("Substantial body content for page one. " * 6) + "</p></div>"
        "<div class='section' style='page-break-before: always;'>&nbsp;</div>"
        "</body></html>"
    )
    pdf_path = tmp_path / "blank_page.pdf"
    google_report.HTML(string=html).write_pdf(str(pdf_path))
    review = google_report._review_pdf(str(pdf_path), html)
    assert review["status"].startswith("WARN")
    assert any("Blank or sparse PDF page(s) detected: 2" in i for i in review["issues"]), review
