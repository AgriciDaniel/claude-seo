"""Full-audit v2 visual, section completeness, workbench, XLSX, and WeasyPrint PDF tests."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import zlib
from datetime import datetime
from pathlib import Path

import pytest

_SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import google_report  # noqa: E402
import validate_audit_data  # noqa: E402


def _full_v2_payload(fix_file_ref: str = "fixes/org-schema.json") -> dict:
    return {
        "meta": {
            "canonical_url": "https://acme-saas.example/",
            "pages_crawled": 148,
            "crawl_scope": "Full sitemap + internal link crawl",
            "data_sources": [
                {"name": "Site Crawl", "status": "Complete", "description": "148 HTML pages parsed"},
                {"name": "PageSpeed Insights", "status": "Complete", "description": "Mobile + desktop lab runs"},
            ],
            "unavailable": [
                {"source": "Google Search Console", "reason": "OAuth credentials not configured"},
            ],
        },
        "limitations": [
            {"area": "Search Volume", "detail": "Keyword difficulty and volume bands are directional estimates."},
        ],
        "summary": {
            "health_score": 75,
            "business_type": "B2B SaaS",
            "top_findings": [
                {"title": "Canonical tag points to staging host", "severity": "Critical"},
                {"title": "Missing Organization JSON-LD on homepage", "severity": "High"},
            ],
            "quick_wins": [
                "Deploy Organization and SoftwareApplication JSON-LD on homepage",
                "Compress hero PNG assets to WebP",
            ],
        },
        "categories": [
            {
                "name": "Technical SEO",
                "score": 68,
                "weight": 35,
                "what_works": ["HTTPS enforced with HSTS", "XML sitemap reachable"],
                "findings": [
                    {
                        "title": "Canonical tag points to staging host",
                        "severity": "Critical",
                        "description": "Homepage canonical points to staging.acme-saas.example.",
                        "recommendation": "Update canonical to https://acme-saas.example/.",
                        "affected_urls": ["https://acme-saas.example/"],
                        "code_fix": {
                            "title": "Homepage Canonical Tag",
                            "language": "html",
                            "content": '<link rel="canonical" href="https://acme-saas.example/">',
                        },
                    },
                    {
                        "title": "Minor redirect chain on legacy blog URL",
                        "severity": "Low",
                        "description": "Two-hop 301 redirect detected.",
                    },
                ],
            },
            {
                "name": "Content Quality",
                "score": 84,
                "weight": 55,
                "what_works": ["Clear product documentation", "Named authors with bios"],
                "findings": [
                    {
                        "title": "Pricing FAQ lacks direct concise answers",
                        "severity": "Medium",
                        "description": "Answers exceed 120 words without lead summaries.",
                    },
                ],
            },
            {
                "name": "Schema / Structured Data",
                "score": 52,
                "weight": 10,
                "what_works": ["Valid BreadcrumbList on docs"],
                "findings": [
                    {
                        "title": "Missing Organization JSON-LD",
                        "severity": "High",
                        "description": "No Organization schema found on root domain.",
                    },
                ],
            },
        ],
        "keyword_opportunities": {
            "data_source": "On-page crawl + SERP benchmark",
            "note": "Directional estimates; connect GSC or DataForSEO for exact volume.",
            "items": [
                {
                    "keyword": "automated invoice reconciliation software",
                    "cluster": "Billing Automation",
                    "intent": "Commercial",
                    "difficulty": "Medium",
                    "opportunity": "High",
                    "current_ranking": "Observed #9 (WebSearch)",
                    "recommended_action": "Add dedicated comparison section and customer proof",
                },
                {
                    "keyword": "=SUM(1,2) formula injection test",
                    "cluster": "Security",
                    "intent": "Informational",
                    "difficulty": "Low",
                    "opportunity": "Medium",
                    "current_ranking": "Not ranking",
                    "recommended_action": "Create technical explainer guide",
                },
            ],
        },
        "paa_and_questions": {
            "source": "SERP PAA extraction",
            "questions": [
                {
                    "question": "How long does ERP invoice sync take?",
                    "intent": "Commercial",
                    "funnel_stage": "Consideration",
                    "answered_on_site": False,
                    "target_url": "/integrations/erp",
                    "format": "FAQ block + 2-sentence lead answer",
                },
                {
                    "question": "Is SOC 2 Type II included on the Team plan?",
                    "intent": "Transactional",
                    "funnel_stage": "Decision",
                    "answered_on_site": "Partial",
                    "target_url": "/pricing",
                    "format": "Pricing comparison row",
                },
            ],
        },
        "competitor_comparison": {
            "summary": "Compared against two primary mid-market billing competitors.",
            "competitors": [
                {
                    "domain": "acme-saas.example",
                    "authority": "DR 48",
                    "content_depth": "Good docs, thin comparisons",
                    "schema": "BreadcrumbList only",
                    "gaps": "No pricing FAQ or Organization JSON-LD",
                },
                {
                    "domain": "rival-billing.example",
                    "authority": "DR 67",
                    "content_depth": "28 comparison and integration pages",
                    "schema": "Organization + SoftwareApplication + FAQPage",
                    "gaps": "Slower mobile LCP",
                },
            ],
        },
        "content_gaps": {
            "items": [
                {
                    "topic": "NetSuite vs QuickBooks Reconciliation Guide",
                    "intent": "Commercial",
                    "competitor_coverage": ["rival-billing.example", "finops-hub.example"],
                    "site_status": "Missing",
                    "priority": "High",
                    "recommended_content": "Comparison hub page with architecture diagram",
                },
            ],
        },
        "ai_readiness": {
            "summary": "Site allows primary search crawlers but lacks llms.txt and structured entity definitions.",
            "score": 71,
            "citability_score": 66,
            "agentic_fraction": "7/10",
            "llms_txt": "Missing",
            "crawlers": {
                "GPTBot": "Allowed",
                "ClaudeBot": "Allowed",
                "PerplexityBot": "Blocked",
            },
        },
        "assistant_visibility": {
            "measurement_tool": "DataForSEO AI Optimization",
            "captured_at": "2026-05-14",
            "recheck_date": "2026-06-13",
            "queries": [
                {
                    "query": "best automated invoice reconciliation for NetSuite",
                    "assistant": "Perplexity",
                    "appeared": False,
                    "cited_sources": ["rival-billing.example", "g2.com"],
                    "factual_errors": "None",
                },
                {
                    "query": "acme-saas pricing and SOC 2 compliance",
                    "assistant": "ChatGPT Search",
                    "appeared": True,
                    "cited_sources": ["acme-saas.example/pricing"],
                    "factual_errors": "Cited retired $49 starter tier from 2024 blog post",
                },
            ],
        },
        "offsite_entity": {
            "profiles": [
                {
                    "platform": "LinkedIn",
                    "url": "https://linkedin.com/company/acme-saas",
                    "status": "Verified",
                    "notes": "Description matches homepage positioning",
                },
                {
                    "platform": "Wikidata",
                    "url": "-",
                    "status": "Missing",
                    "notes": "No entity record found",
                },
            ],
            "fact_contradictions": [
                {
                    "fact": "Starter plan price",
                    "onsite": "$99/month on /pricing",
                    "offsite": "$49/month in 2024 launch blog post",
                    "source": "https://acme-saas.example/blog/launch",
                    "severity": "High",
                },
            ],
        },
        "supplementary": {
            "backlinks": {
                "summary": "Healthy referring domain velocity with low spam ratio.",
                "metrics": {"referring_domains": 312, "authority_proxy": "48 / 100"},
            },
            "sxo": {
                "summary": "Pricing CTA sits below the fold on 390px viewports.",
                "findings": ["Move primary demo CTA above the fold on mobile pricing view"],
            },
            "visual": {
                "summary": "Hero contrast passes WCAG AA across desktop and mobile captures.",
            },
        },
        "fix_kit": [
            {
                "title": "Organization JSON-LD from Fix File",
                "target": "Homepage <head>",
                "language": "json",
                "path": fix_file_ref,
                "has_placeholders": True,
                "unconfirmed_facts": ["Verify official support telephone number before deploying"],
            },
        ],
        "fix_blocks": [
            {
                "title": "robots.txt AI Crawler Policy",
                "target": "/robots.txt",
                "language": "text",
                "content": "User-agent: PerplexityBot\nAllow: /\n",
            },
        ],
        "action_plan": {
            "phases": [
                {
                    "name": "Phase 1: Critical Fixes",
                    "timeframe": "Week 1",
                    "items": [
                        {"title": "Fix homepage canonical URL", "priority": "Critical", "effort": "30 min"},
                        "Archive or update 2024 pricing blog post",
                    ],
                },
                {
                    "name": "Phase 2: High-Impact Growth",
                    "timeframe": "Weeks 2-3",
                    "items": [
                        "Deploy Organization JSON-LD and llms.txt",
                        "Publish NetSuite vs QuickBooks reconciliation guide",
                    ],
                },
            ],
        },
        "recheck": {
            "recheck_date": "2026-06-13",
            "cadence": "30-day post-remediation check",
            "items": [
                {
                    "check": "Homepage canonical indexation",
                    "baseline": "Staging URL in canonical",
                    "target": "https://acme-saas.example/ indexed",
                    "method": "URL Inspection API",
                    "due_date": "2026-06-13",
                },
            ],
        },
    }


def test_full_audit_v2_renders_all_sections_svg_and_workbench_without_matplotlib(tmp_path: Path) -> None:
    fixes_dir = tmp_path / "fixes"
    fixes_dir.mkdir()
    (fixes_dir / "org-schema.json").write_text(
        '{"@context":"https://schema.org","@type":"Organization","name":"Acme SaaS"}',
        encoding="utf-8",
    )

    data = _full_v2_payload()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(google_report, "plt", None)
        mp.setattr(google_report, "np", None)
        result = google_report.generate_report(
            "full",
            data,
            "acme-saas.example",
            tmp_path,
            output_format="html",
            generated_at=datetime(2026, 5, 14, 10, 0),
        )

    assert result["error"] is None
    html = Path(result["files"][0]).read_text(encoding="utf-8")

    # SVG chart and weighted table
    assert "<svg " in html
    assert "Category Score Breakdown" in html
    assert "Weighted Overall" in html

    # All v2 sections present
    for expected in (
        "Keyword Opportunities",
        "automated invoice reconciliation software",
        "People Also Ask &amp; Question Queries",
        "How long does ERP invoice sync take?",
        "Competitor Comparison Snapshot",
        "rival-billing.example",
        "Content Gap Matrix",
        "NetSuite vs QuickBooks Reconciliation Guide",
        "AI Search &amp; Agentic Readiness",
        "Live Assistant Visibility Snapshot",
        "Point-in-Time Snapshot Disclaimer",
        "Cited retired $49 starter tier",
        "2026-06-13",
        "Off-Site Entity &amp; Fact Consistency",
        "Starter plan price",
        "Supplementary Findings",
        "Backlinks &amp; Authority",
        "Search Experience Optimization (SXO)",
        "Ready-to-Paste Fix Kit",
        "Acme SaaS",
        "Review Required:",
        "Verify official support telephone number",
        "robots.txt AI Crawler Policy",
        "30-Day Recheck Schedule",
        "Scope, Sources &amp; Data Limitations",
        "OAuth credentials not configured",
    ):
        assert expected in html, f"Missing expected content: {expected}"

    # Interactive workbench controls and strict XSS/no-inline-handler hygiene
    assert 'class="workbench-toolbar no-print"' in html
    assert 'data-filter-severity="critical"' in html
    assert 'data-filter-category' in html
    assert 'data-filter-search' in html
    assert 'data-action="copy-remaining"' in html
    assert 'data-action="toggle-theme"' in html
    assert 'data-action="print-pdf"' in html
    assert 'data-action="copy-code"' in html
    assert 'class="fix-checkbox"' in html
    assert 'prefers-color-scheme: dark' in html
    assert '[data-theme="dark"]' in html
    assert "onclick=" not in html.lower()
    script_body = html.split("<script>", 1)[1].split("</script>", 1)[0]
    assert "innerHTML" not in script_body
    assert "eval(" not in script_body

    # CSS layout rules
    assert "page-break-inside" not in html
    assert "break-inside" not in html
    assert "target-counter(attr(href), page)" in html
    assert '<title>acme-saas.example - SEO Audit Report</title>' in html
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in html


def test_fix_kit_rejects_path_traversal_and_outside_files(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP_SECRET_SHOULD_NOT_APPEAR", encoding="utf-8")
    out_dir = tmp_path / "report_out"
    (out_dir / "fixes").mkdir(parents=True)

    data = {
        "summary": {"health_score": 70},
        "fix_kit": [
            {"title": "Traversal Attack", "path": "../secret.txt"},
            {"title": "Absolute Path Attack", "path": str(secret)},
            {"title": "Parent Escape", "path": "fixes/../../secret.txt"},
        ],
    }
    # Layer 1: validate_audit_data fails closed on traversal/outside paths
    blocked = google_report.generate_report("full", data, "example.com", out_dir, output_format="html")
    assert blocked["files"] == []
    assert blocked["error"] and blocked["error"].startswith("Audit data validation failed:")

    # Layer 2: even with skip_validation=True, _read_confined_fix_file refuses outside paths
    res = google_report.generate_report(
        "full", data, "example.com", out_dir, output_format="html", skip_validation=True,
    )
    assert res["error"] is None
    html = Path(res["files"][0]).read_text(encoding="utf-8")
    assert "TOP_SECRET_SHOULD_NOT_APPEAR" not in html
    assert "Fix file path rejected" in html


def test_full_audit_v2_xlsx_has_all_audit_sheets_and_blocks_formulas(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    data = _full_v2_payload()
    fixed = datetime(2026, 5, 14, 11, 45)
    xlsx_path = google_report.generate_xlsx(
        data, "acme-saas.example", "full", tmp_path, generated_at=fixed,
    )
    assert xlsx_path is not None
    assert Path(xlsx_path).name == "SEO-Audit-Report-acme-saas.example-20260514-1145.xlsx"

    wb = openpyxl.load_workbook(xlsx_path)
    expected_sheets = {
        "Summary",
        "Score Breakdown",
        "Findings",
        "Keyword Opportunities",
        "PAA & Questions",
        "Content Gaps",
        "Action Plan",
        "Limitations",
    }
    assert expected_sheets.issubset(set(wb.sheetnames))
    assert wb["Summary"]["A1"].value == "SEO Audit Report"
    assert wb["Summary"]["B2"].value == "acme-saas.example"

    # Verify formula injection protection on new audit sheets
    kw_ws = wb["Keyword Opportunities"]
    formula_cell = kw_ws["A3"]
    assert formula_cell.value == "=SUM(1,2) formula injection test"
    assert formula_cell.data_type == "s"
    assert formula_cell.quotePrefix is True


def test_full_audit_v2_real_weasyprint_pdf_passes_review(tmp_path: Path) -> None:
    if google_report.HTML is None:
        pytest.skip(f"weasyprint unavailable: {google_report._PDF_IMPORT_ERROR!r}")
    fixes_dir = tmp_path / "fixes"
    fixes_dir.mkdir()
    (fixes_dir / "org-schema.json").write_text(
        '{"@context":"https://schema.org","@type":"Organization","name":"Acme SaaS"}',
        encoding="utf-8",
    )

    data = _full_v2_payload()
    result = google_report.generate_report(
        "full",
        data,
        "acme-saas.example",
        tmp_path,
        output_format="pdf",
        generated_at=datetime(2026, 5, 14, 12, 0),
    )

    assert result["error"] is None
    pdf_path = Path(result["files"][0])
    assert pdf_path.is_file()
    assert pdf_path.read_bytes().startswith(b"%PDF")
    assert result["review"]["status"] == "PASS", result["review"]
    if result["review"]["page_count"] is not None:
        assert result["review"]["page_count"] >= 3


def test_charts_render_cleanly_with_zero_warnings(tmp_path: Path, recwarn: pytest.WarningsRecorder) -> None:
    pytest.importorskip("matplotlib")
    gauges = google_report.chart_lighthouse_gauges(
        {"lighthouse_scores": {"performance": "85", "accessibility": 92, "best-practices": 88, "seo": None}},
        tmp_path,
    )
    assert gauges and Path(gauges).is_file()

    queries = google_report.chart_top_queries(
        {
            "rows": [
                {"query": "enterprise seo audit platform", "impressions": 4200, "clicks": 310},
                {"query": "technical seo checklist", "impressions": 1800, "clicks": 0},
            ]
        },
        tmp_path,
    )
    assert queries and Path(queries).is_file()
    assert len(recwarn) == 0, [str(w.message) for w in recwarn]


def _make_valid_png_bytes() -> bytes:
    """Create a minimal valid 1x1 RGB PNG in memory without PIL."""
    def _chunk(kind: bytes, payload: bytes) -> bytes:
        body = kind + payload
        return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body))

    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + _chunk(b"IDAT", zlib.compress(b"\x00\x1e\x3a\x5f"))
        + _chunk(b"IEND", b"")
    )


def test_executive_summary_renders_inline_svg_effort_impact_quadrant(tmp_path: Path) -> None:
    data = _full_v2_payload()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(google_report, "plt", None)
        mp.setattr(google_report, "np", None)
        res = google_report.generate_report(
            "full",
            data,
            "acme-saas.example",
            tmp_path,
            output_format="html",
            generated_at=datetime(2026, 5, 14, 10, 0),
        )

    assert res["error"] is None
    html = Path(res["files"][0]).read_text(encoding="utf-8")
    assert "Effort vs. Impact Prioritization Quadrant" in html
    assert 'aria-label="Effort vs. Impact Prioritization Quadrant"' in html
    for label in ("Quick Wins", "Strategic Bets", "Fill-Ins", "Low Priority"):
        assert label in html
    assert '<ol class="quadrant-legend">' in html
    assert "<circle " in html


def test_visual_screenshots_embedded_in_html_and_pdf_and_hostile_files_rejected(tmp_path: Path) -> None:
    shots_dir = tmp_path / "screenshots"
    shots_dir.mkdir()
    desktop_png = shots_dir / "desktop_atf.png"
    mobile_png = shots_dir / "mobile_atf.png"
    desktop_png.write_bytes(_make_valid_png_bytes())
    mobile_png.write_bytes(_make_valid_png_bytes())

    # Fake non-PNG file inside screenshots/
    fake_png = shots_dir / "fake_payload.png"
    fake_png.write_bytes(b"NOT_A_PNG_HEADER_AT_ALL")

    # Outside PNG + symlink escape
    outside_png = tmp_path / "outside_secret.png"
    outside_png.write_bytes(_make_valid_png_bytes())
    symlink_png = shots_dir / "escape_link.png"
    has_symlink = True
    try:
        symlink_png.symlink_to(outside_png)
    except (OSError, NotImplementedError):
        has_symlink = False

    # Direct resolver checks: valid PNG passes, fake PNG and outside symlink fail
    assert google_report._resolve_report_resource(
        desktop_png.as_uri(), [(desktop_png, shots_dir)]
    ) == os.path.realpath(desktop_png)
    assert google_report._resolve_report_resource(
        fake_png.as_uri(), [(fake_png, shots_dir)]
    ) is None
    if has_symlink:
        assert google_report._resolve_report_resource(
            symlink_png.as_uri(), [(symlink_png, shots_dir)]
        ) is None

    data = _full_v2_payload()
    data["screenshots"] = [
        {"filename": "desktop_atf.png", "viewport": "Desktop", "caption": "Desktop hero above the fold"},
        {"filename": "mobile_atf.png", "viewport": "Mobile", "caption": "Mobile 390px hero capture"},
        {"filename": "fake_payload.png", "viewport": "Desktop", "caption": "SHOULD_NOT_EMBED_FAKE"},
        {"filename": "../outside_secret.png", "viewport": "Desktop", "caption": "SHOULD_NOT_EMBED_TRAVERSAL"},
        {"filename": "escape_link.png", "viewport": "Desktop", "caption": "SHOULD_NOT_EMBED_SYMLINK"},
    ]

    captured_pdf_html = {}
    if google_report.HTML is not None:
        real_html_cls = google_report.HTML

        def _spy_html(*args, **kwargs):
            captured_pdf_html["string"] = kwargs.get("string", "")
            return real_html_cls(*args, **kwargs)

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(google_report, "HTML", _spy_html)
            res = google_report.generate_report(
                "full",
                data,
                "acme-saas.example",
                tmp_path,
                output_format="both",
                generated_at=datetime(2026, 5, 14, 12, 0),
            )
    else:
        res = google_report.generate_report(
            "full",
            data,
            "acme-saas.example",
            tmp_path,
            output_format="html",
            generated_at=datetime(2026, 5, 14, 12, 0),
        )

    assert res["error"] is None
    html_file = next(Path(p) for p in res["files"] if p.endswith(".html"))
    html_text = html_file.read_text(encoding="utf-8")

    # Standalone HTML embeds base64 PNGs and omits rejected images
    assert "Visual Proof &amp; Above-the-Fold Captures" in html_text
    assert "Desktop hero above the fold" in html_text
    assert "Mobile 390px hero capture" in html_text
    assert 'src="data:image/png;base64,' in html_text
    assert "SHOULD_NOT_EMBED_FAKE" not in html_text
    assert "SHOULD_NOT_EMBED_TRAVERSAL" not in html_text
    assert "SHOULD_NOT_EMBED_SYMLINK" not in html_text

    # PDF receives file:// URLs, NO CSP meta, and embeds image streams cleanly
    if google_report.HTML is not None:
        pdf_file = next(Path(p) for p in res["files"] if p.endswith(".pdf"))
        pdf_bytes = pdf_file.read_bytes()
        assert pdf_bytes.startswith(b"%PDF")
        assert pdf_bytes.count(b"/Subtype /Image") >= 2
        assert "Content-Security-Policy" not in captured_pdf_html["string"]
        assert desktop_png.as_uri() in captured_pdf_html["string"]
        assert "data:image/png;base64," not in captured_pdf_html["string"]
        assert res["review"]["status"] == "PASS", res["review"]


def test_visual_screenshots_cap_and_autodiscovery(tmp_path: Path) -> None:
    shots_dir = tmp_path / "screenshots"
    shots_dir.mkdir()
    names = [f"shot_{i:02d}_desktop.png" for i in range(10)]
    for name in names:
        (shots_dir / name).write_bytes(_make_valid_png_bytes())

    explicit = google_report._discover_visual_screenshots(
        {"screenshots": [{"filename": n} for n in names]}, tmp_path,
    )
    assert len(explicit) == 8

    auto = google_report._discover_visual_screenshots(
        {"artifacts": {"screenshots_dir": "screenshots"}}, tmp_path,
    )
    assert len(auto) == 4


def test_workbench_red_team_csp_safe_href_storage_and_print_overrides(tmp_path: Path) -> None:
    assert google_report._safe_href("https://example.com/path") == "https://example.com/path"
    assert google_report._safe_href("http://example.com") == "http://example.com"
    assert google_report._safe_href("javascript:alert(1)") == ""
    assert google_report._safe_href("  JaVaScRiPt:alert(1)") == ""
    assert google_report._safe_href("data:text/html,<script>alert(1)</script>") == ""
    assert google_report._safe_href("vbscript:msgbox(1)") == ""

    data = _full_v2_payload()
    data["offsite_entity"]["profiles"].append({
        "platform": "Malicious Profile",
        "url": "javascript:alert(1)",
        "status": "Unverified",
        "notes": "XSS probe",
    })
    data["keyword_opportunities"]["items"][0]["target_url"] = "javascript:alert(2)"

    res = google_report.generate_report(
        "full",
        data,
        "acme-saas.example",
        tmp_path,
        output_format="html",
        generated_at=datetime(2026, 5, 14, 10, 0),
    )
    assert res["error"] is None
    html = Path(res["files"][0]).read_text(encoding="utf-8")

    # Strict CSP meta present in standalone HTML with deterministic SHA-256 script hash
    script_body = html.split("<script>", 1)[1].split("</script>", 1)[0]
    expected_hash = base64.b64encode(
        hashlib.sha256(script_body.encode("utf-8")).digest()
    ).decode("ascii")
    expected_csp = (
        '<meta http-equiv="Content-Security-Policy" '
        f'content="default-src \'none\'; style-src \'unsafe-inline\'; '
        f'script-src \'sha256-{expected_hash}\'; img-src data:;">'
    )
    assert expected_csp in html
    csp_match = re.search(
        r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">', html
    )
    assert csp_match is not None
    script_src_dir = re.search(r"script-src\s+([^;]+)", csp_match.group(1))
    assert script_src_dir is not None
    assert "'unsafe-inline'" not in script_src_dir.group(1)
    assert f"'sha256-{expected_hash}'" in script_src_dir.group(1)

    # javascript: URLs never become clickable hrefs, while valid https URL does
    assert 'href="javascript:' not in html.lower()
    assert 'href="https://linkedin.com/company/acme-saas"' in html

    # Namespaced localStorage key + triple backtick escaping in JS
    assert 'data-storage-key="claude-seo:acme-saas-example:2026-05-14:' in html
    assert "replace(/```/g," in script_body

    # @media print overrides dark mode and restores .action-item.wb-hidden rows
    print_css = html.split("@media print", 1)[1].split("@media screen", 1)[0]
    assert '[data-theme="dark"]' in print_css
    assert ".wb-toolbar" in print_css
    assert ".action-item.wb-hidden" in print_css
    assert "display: block !important;" in print_css
    assert "page-break-inside" not in html
    assert "break-inside" not in html


def test_websearch_visibility_uses_honest_proxy_title_in_body_and_toc(tmp_path: Path) -> None:
    data = _full_v2_payload()
    data["assistant_visibility"]["method"] = "Claude WebSearch"

    res = google_report.generate_report(
        "full",
        data,
        "acme-saas.example",
        tmp_path,
        output_format="html",
        generated_at=datetime(2026, 5, 14, 10, 0),
    )
    assert res["error"] is None
    html = Path(res["files"][0]).read_text(encoding="utf-8")

    expected_title = "Search &amp; Entity Grounding Check (WebSearch Proxy)"
    toc_part = html.split("TABLE OF CONTENTS", 1)[1].split("EXECUTIVE SUMMARY", 1)[0]
    assert expected_title in toc_part
    assert expected_title in html
    assert "Live Assistant Visibility Snapshot" not in html

    # Live assistant scraper method preserves Live Assistant Visibility Snapshot
    assert google_report._assistant_visibility_title({"method": "DataForSEO AI Optimization"}) == (
        "Live Assistant Visibility Snapshot"
    )
    assert google_report._assistant_visibility_title({"method": "ChatGPT Scraper"}) == (
        "Live Assistant Visibility Snapshot"
    )
    assert google_report._assistant_visibility_title({"method": "Perplexity API"}) == (
        "Live Assistant Visibility Snapshot"
    )
    assert google_report._assistant_visibility_title(
        {"method": "Live Assistant Visibility Snapshot (ChatGPT & Perplexity)"}
    ) == "Search & Entity Grounding Check (WebSearch Proxy)"


def test_validate_audit_data_gate_blocks_bad_score_math_and_fake_volume(tmp_path: Path) -> None:
    assert google_report.validate_audit_data is not None

    # 1. Bad weighted score math fails closed before writing HTML/PDF
    bad_math = _full_v2_payload()
    bad_math["summary"]["health_score"] = 99
    res_math = google_report.generate_report(
        "full", bad_math, "acme-saas.example", tmp_path / "bad_math", output_format="html",
    )
    assert res_math["files"] == []
    assert res_math["validation"]["status"] == "FAIL"
    assert res_math["error"].startswith("Audit data validation failed:")

    # 2. Fake numeric search_volume on unmeasured WebSearch keyword fails closed
    bad_vol = _full_v2_payload()
    bad_vol["keyword_opportunities"]["data_source"] = "websearch"
    bad_vol["keyword_opportunities"]["items"][0]["search_volume"] = 12400
    res_vol = google_report.generate_report(
        "full", bad_vol, "acme-saas.example", tmp_path / "bad_vol", output_format="html",
    )
    assert res_vol["files"] == []
    assert res_vol["validation"]["status"] == "FAIL"
    assert "search_volume" in res_vol["error"]

    # 3. skip_validation=True bypasses the gate
    res_skip = google_report.generate_report(
        "full",
        bad_math,
        "acme-saas.example",
        tmp_path / "skipped",
        output_format="html",
        skip_validation=True,
    )
    assert res_skip["error"] is None
    assert len(res_skip["files"]) == 1
    assert "validation" not in res_skip

    # 4. strict_validation=True promotes WARN (missing v2 sections) to FAIL, while default passes
    minimal_warn = {"summary": {"health_score": 80}}
    res_warn = google_report.generate_report(
        "full", minimal_warn, "acme-saas.example", tmp_path / "warn_ok", output_format="html",
    )
    assert res_warn["error"] is None
    assert len(res_warn["files"]) == 1

    res_strict = google_report.generate_report(
        "full",
        minimal_warn,
        "acme-saas.example",
        tmp_path / "warn_strict",
        output_format="html",
        strict_validation=True,
    )
    assert res_strict["files"] == []
    assert res_strict["validation"]["status"] == "FAIL"
    assert res_strict["error"].startswith("Audit data validation failed:")


def test_fix_kit_files_filename_and_top_level_unconfirmed_facts_render_everywhere(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    fixes_dir = tmp_path / "fixes"
    fixes_dir.mkdir()
    (fixes_dir / "homepage-org.json").write_text(
        '{"@context":"https://schema.org","@type":"Organization","name":"Acme Labs"}',
        encoding="utf-8",
    )

    data = _full_v2_payload()
    data["fix_kit"] = {
        "unconfirmed_facts": [
            "Confirm headquarters street address before publishing LocalBusiness schema",
        ],
        "files": [
            {
                "title": "Homepage Organization Schema",
                "filename": "homepage-org.json",
                "type": "json-ld",
                "impact": "High",
                "effort": "15 min",
                "ready_to_paste": True,
                "has_placeholders": False,
            },
        ],
    }
    data.pop("fix_blocks", None)

    out_fmt = "all" if google_report.HTML is not None else "html"
    res = google_report.generate_report(
        "full",
        data,
        "acme-saas.example",
        tmp_path,
        output_format=out_fmt,
        generated_at=datetime(2026, 5, 14, 10, 0),
    )
    assert res["error"] is None
    html_file = next(Path(p) for p in res["files"] if p.endswith(".html"))
    html = html_file.read_text(encoding="utf-8")

    assert "Homepage Organization Schema" in html
    assert "Acme Labs" in html
    assert "Type: json-ld" in html
    assert "Impact: High" in html
    assert "Effort: 15 min" in html
    assert "Confirm headquarters street address" in html
    assert 'data-action="copy-code"' in html
    assert 'data-default-label="Copy Snippet"' in html
    assert "page-break-inside" not in html
    assert "break-inside" not in html

    if google_report.HTML is not None:
        pdf_file = next(Path(p) for p in res["files"] if p.endswith(".pdf"))
        assert pdf_file.read_bytes().startswith(b"%PDF")
        assert res["review"]["status"] == "PASS", res["review"]
        xlsx_file = next(Path(p) for p in res["files"] if p.endswith(".xlsx"))
    else:
        xlsx_file = Path(google_report.generate_xlsx(data, "acme-saas.example", "full", tmp_path))

    wb = openpyxl.load_workbook(xlsx_file)
    assert "Fix Kit" in wb.sheetnames
    fix_values = [cell for row in wb["Fix Kit"].iter_rows(values_only=True) for cell in row if cell]
    assert any("Homepage Organization Schema" in str(v) for v in fix_values)
    assert any("Confirm headquarters street address" in str(v) for v in fix_values)


def test_fix_kit_schema_parity_between_renderer_and_validator(tmp_path: Path) -> None:
    """Every FIX_KIT_LIST_KEYS / FIX_KIT_PATH_KEYS shape rendered by google_report is caught by validate_audit_data."""
    assert google_report.FIX_KIT_LIST_KEYS == validate_audit_data.FIX_KIT_LIST_KEYS
    assert google_report.FIX_KIT_PATH_KEYS == validate_audit_data.FIX_KIT_PATH_KEYS

    fixes_dir = tmp_path / "fixes"
    fixes_dir.mkdir()
    placeholder_file = fixes_dir / "snippet-with-placeholder.json"
    placeholder_file.write_text(
        '{"@context":"https://schema.org","telephone":"[INSERT PHONE]"}',
        encoding="utf-8",
    )

    for list_key in google_report.FIX_KIT_LIST_KEYS:
        for path_key in google_report.FIX_KIT_PATH_KEYS:
            payload = {
                "summary": {"health_score": 80},
                "fix_kit": {
                    list_key: [
                        {
                            "title": f"Fix via {list_key}/{path_key}",
                            path_key: "snippet-with-placeholder.json",
                            "ready_to_paste": True,
                            "has_placeholders": False,
                        }
                    ]
                },
            }
            # Renderer discovers and renders the snippet from disk
            rendered = google_report._build_fix_kit_section(payload, tmp_path, section_num=8)
            assert "[INSERT PHONE]" in rendered, f"Renderer missed {list_key}/{path_key}"

            # Validator catches the unflagged placeholder in the exact same shape
            val = validate_audit_data.validate_audit_data(payload, output_dir=tmp_path)
            assert val["status"] == "FAIL", f"Validator missed placeholder in {list_key}/{path_key}: {val}"
            assert any("[INSERT" in err for err in val["errors"])


def test_competitor_dimensions_supplementary_gaps_paa_recheck_and_entity_aliases(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    data = _full_v2_payload()
    data["meta"]["html_pages"] = 112
    data["meta"]["sitemap_urls"] = 148
    data["categories"][0]["findings"][0]["effort"] = "Half day"
    data["keyword_opportunities"]["items"][0].pop("difficulty", None)
    data["keyword_opportunities"]["items"][0]["est_difficulty"] = "Low-Moderate"
    data["keyword_opportunities"]["items"][0]["target_url"] = "https://acme-saas.example/reconciliation"
    data["paa_and_questions"] = {
        "source": "Audit crawl inference",
        "questions": [
            {
                "question": "Does Acme integrate with NetSuite?",
                "intent": "Commercial",
                "funnel_stage": "Consideration",
                "answered_on_site": False,
                "target_url": "https://acme-saas.example/integrations/netsuite",
                "serp_format": "Direct FAQ paragraph",
                "source_type": "inferred_from_content",
            },
        ],
    }
    data["competitor_comparison"] = {
        "selection_method": "Top organic SERP overlap across 12 commercial queries",
        "competitors": ["rival-billing.example", "ledger-pro.example"],
        "dimensions": [
            {
                "dimension": "Structured Data Depth",
                "your_site": "BreadcrumbList only",
                "competitors": {
                    "rival-billing.example": "Organization + FAQPage + SoftwareApplication",
                    "ledger-pro.example": "Organization + Product",
                },
                "winner": "rival-billing.example",
            },
            {
                "dimension": "Mobile LCP",
                "your_site": "1.9s",
                "competitors": {
                    "rival-billing.example": "3.4s",
                    "ledger-pro.example": "2.6s",
                },
                "winner": "acme-saas.example",
            },
        ],
    }
    data["content_gaps"] = {
        "items": [
            {
                "topic": "Multi-currency reconciliation workflow",
                "funnel_stage": "Decision",
                "competitor_coverage": ["rival-billing.example"],
                "gap_type": "Depth gap",
                "why_it_matters": "Enterprise buyers ask about FX gain/loss rules before booking demos",
                "priority": "High",
                "recommended_format": "Interactive workflow guide + schema",
                "effort": "Half day",
            },
        ],
    }
    data["assistant_visibility"] = {
        "method": "WebSearch Proxy (ChatGPT/Perplexity)",
        "tested_date": "2026-05-15",
        "recheck_date": "2026-06-15",
        "queries": [
            {
                "query": "best invoice reconciliation for NetSuite",
                "assistant": "Perplexity",
                "appeared": True,
                "domain_cited": True,
                "cited_sources": ["acme-saas.example/integrations/netsuite"],
                "factual_errors": "None",
            },
        ],
    }
    data["offsite_entity"] = {
        "canonical_name": "Acme SaaS Inc.",
        "alternate_names": ["Acme Billing", "Acme Reconciliation"],
        "profiles": [
            {
                "platform": "Crunchbase",
                "url": "https://www.crunchbase.com/organization/acme-saas",
                "facts_status": "Aligned",
                "name_match": "Exact",
                "notes": "Funding and HQ match About page",
            },
            {
                "platform": "G2",
                "url": "https://www.g2.com/products/acme-saas",
                "status": "Exact",
                "notes": "Category and description aligned",
            },
        ],
    }
    data["supplementary"] = {
        "backlinks": {
            "verdict": "Strong organic link velocity",
            "description": "312 referring domains with clean anchor profile.",
            "recommendation": "Build 3 comparison linkable assets targeting CFO blogs.",
        },
        "visual": {
            "description": "Above-the-fold CTA is visible on desktop and mobile.",
            "recommendation": "Increase button contrast ratio from 4.6:1 to 7:1.",
        },
    }
    data["recheck"] = {
        "recheck_date": "2026-06-15",
        "cadence": "30-day post-remediation check",
        "items": [
            {
                "check": "Schema validation",
                "baseline": "Missing Organization JSON-LD",
                "target": "0 errors in Rich Results Test",
                "method": "Rich Results Test",
            },
        ],
        "queries": [
            "best invoice reconciliation for NetSuite",
            {"query": "acme saas soc 2 compliance", "assistant": "ChatGPT"},
        ],
    }

    out_fmt = "all" if google_report.HTML is not None else "html"
    res = google_report.generate_report(
        "full",
        data,
        "acme-saas.example",
        tmp_path,
        output_format=out_fmt,
        generated_at=datetime(2026, 5, 15, 10, 0),
    )
    assert res["error"] is None
    html_file = next(Path(p) for p in res["files"] if p.endswith(".html"))
    html = html_file.read_text(encoding="utf-8")

    # Competitor comparison dimensions pivoted table
    assert "Top organic SERP overlap across 12 commercial queries" in html
    assert "<th>Dimension</th><th>Your Site</th><th>rival-billing.example</th><th>ledger-pro.example</th><th>Winner</th>" in html
    assert "Structured Data Depth" in html

    # Supplementary body + recommendation (no empty h3 headings)
    assert "Strong organic link velocity" in html
    assert "312 referring domains with clean anchor profile." in html
    assert "<strong>Recommendation:</strong> Build 3 comparison linkable assets" in html
    assert "Above-the-fold CTA is visible on desktop and mobile." in html

    # Content gaps aliases (gap_type does NOT default to Missing)
    assert "Multi-currency reconciliation workflow" in html
    assert "Decision" in html
    assert "<td>Depth gap</td>" in html
    assert "Enterprise buyers ask about FX gain/loss rules" in html
    assert "Interactive workflow guide + schema" in html

    # PAA aliases
    assert "Direct FAQ paragraph" in html
    assert "inferred_from_content" in html

    # Assistant visibility proxy title, tested_date, domain_cited
    assert "Search &amp; Entity Grounding Check (WebSearch Proxy)" in html
    assert "2026-05-15" in html
    assert "<th>Domain Cited</th>" in html

    # Offsite entity canonical/alternate names + Exact/Aligned rendered green (status-pass)
    assert "Acme SaaS Inc." in html
    assert "Acme Billing, Acme Reconciliation" in html
    assert '<td class="status-pass">Aligned</td>' in html
    assert '<td class="status-pass">Exact</td>' in html

    # Recheck queries
    assert "<h4>Queries to Re-Run</h4>" in html
    assert "best invoice reconciliation for NetSuite" in html
    assert "acme saas soc 2 compliance (ChatGPT)" in html

    # Findings effort + meta html_pages / sitemap_urls
    assert "Effort: Half day" in html
    assert "HTML Pages: <strong>112</strong>" in html
    assert "Sitemap URLs: <strong>148</strong>" in html

    # ZERO break-inside / page-break-inside
    assert "page-break-inside" not in html
    assert "break-inside" not in html

    # Review passes cleanly
    assert res["review"]["status"] == "PASS", res["review"]

    # XLSX parity checks
    if google_report.HTML is not None:
        xlsx_file = next(Path(p) for p in res["files"] if p.endswith(".xlsx"))
    else:
        xlsx_file = Path(google_report.generate_xlsx(data, "acme-saas.example", "full", tmp_path))
    wb = openpyxl.load_workbook(xlsx_file)
    assert {"Competitors", "AI Visibility & Entity", "Fix Kit", "Content Gaps", "PAA & Questions", "Keyword Opportunities", "Findings"}.issubset(set(wb.sheetnames))

    comp_rows = list(wb["Competitors"].iter_rows(values_only=True))
    assert comp_rows[0] == ("Dimension", "Your Site", "rival-billing.example", "ledger-pro.example", "Winner")
    assert comp_rows[1][0] == "Structured Data Depth"

    gap_rows = list(wb["Content Gaps"].iter_rows(values_only=True))
    assert "Depth gap" in gap_rows[1]
    assert "Decision" in gap_rows[1]
    assert "Interactive workflow guide + schema" in gap_rows[1]
    assert "Half day" in gap_rows[1]

    kw_rows = list(wb["Keyword Opportunities"].iter_rows(values_only=True))
    assert "Target URL" in kw_rows[0]
    assert "Low-Moderate" in kw_rows[1]
    assert "https://acme-saas.example/reconciliation" in kw_rows[1]

    paa_rows = list(wb["PAA & Questions"].iter_rows(values_only=True))
    assert "Source Type" in paa_rows[0]
    assert "Direct FAQ paragraph" in paa_rows[1]
    assert "inferred_from_content" in paa_rows[1]

    find_rows = list(wb["Findings"].iter_rows(values_only=True))
    assert "Effort" in find_rows[0]
    assert "Half day" in find_rows[1]


def test_standalone_html_inlines_all_charts_and_logo_with_sha256_csp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("matplotlib")
    bundled = tmp_path / "bundled"
    bundled.mkdir()
    logo = bundled / "google_logo.png"
    logo.write_bytes(_make_valid_png_bytes())
    monkeypatch.setattr(google_report, "GOOGLE_LOGO_PATH", logo)

    cwv_data = {
        "psi": {
            "lighthouse_scores": {"performance": 78, "accessibility": 95, "best-practices": 92, "seo": 96},
        },
        "crux": {
            "metrics": {
                "largest_contentful_paint": {
                    "label": "LCP",
                    "p75": 2100,
                    "unit": "ms",
                    "rating": "good",
                    "distribution": {"good": 82, "needs_improvement": 12, "poor": 6},
                }
            }
        },
    }

    for rtype, payload in (("cwv-audit", cwv_data), ("full", {**_full_v2_payload(), **cwv_data})):
        out = tmp_path / rtype
        res = google_report.generate_report(
            rtype,
            payload,
            "acme-saas.example",
            out,
            output_format="html",
            generated_at=datetime(2026, 5, 14, 10, 0),
        )
        assert res["error"] is None
        html = Path(res["files"][0]).read_text(encoding="utf-8")
        assert 'src="file://' not in html
        assert "src='file://" not in html
        assert 'src="data:image/png;base64,' in html
        assert res["review"]["status"] == "PASS", res["review"]

        csp_match = re.search(
            r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">', html
        )
        assert csp_match is not None
        assert "script-src 'sha256-" in csp_match.group(1)
        assert "script-src 'unsafe-inline'" not in csp_match.group(1)
        assert "page-break-inside" not in html
        assert "break-inside" not in html


def test_assistant_visibility_title_checks_proxy_before_live_scraper_names() -> None:
    expected = "Search & Entity Grounding Check (WebSearch Proxy)"
    assert google_report._assistant_visibility_title("WebSearch Proxy (ChatGPT/Perplexity)") == expected
    assert google_report._assistant_visibility_title({"method": "WebSearch Proxy (ChatGPT/Perplexity)"}) == expected
    assert google_report._assistant_visibility_title({"method": "Manual Proxy via ChatGPT"}) == expected
    assert google_report._assistant_visibility_title({"method": "DataForSEO AI Optimization"}) == (
        "Live Assistant Visibility Snapshot"
    )


def _seven_category_editorial_payload() -> dict:
    payload = _full_v2_payload()
    payload["summary"]["health_score"] = 88
    payload["summary"]["verdict"] = (
        "Strong technical foundation and clean Core Web Vitals, but off-site AI citations "
        "bypass the root domain and high-intent comparison pages are missing across core buyer workflows. "
        "Deploying structured Organization schema and closing the top FAQ gaps will lift commercial discovery."
    )
    payload["summary"]["top_findings"] = [
        {"title": "Canonical tag points to staging host on homepage", "severity": "Critical"},
        {"title": "Missing Organization JSON-LD on root domain", "severity": "High"},
        {"title": "Pricing FAQ lacks concise lead answers for AI extraction", "severity": "Medium"},
    ]
    payload["categories"] = [
        {
            "name": "Technical SEO",
            "score": 92,
            "weight": 22,
            "what_works": ["HTTPS with HSTS", "Clean XML sitemap"],
            "findings": [
                {"title": "Staging canonical on homepage", "severity": "Critical", "description": "Points to staging."},
                {"title": "Legacy two-hop redirect", "severity": "Low", "description": "Minor hop."},
            ],
        },
        {
            "name": "Content Quality",
            "score": 80,
            "weight": 23,
            "what_works": ["Named author bios"],
            "findings": [
                {"title": "Thin comparison pages", "severity": "Medium", "description": "Needs deeper tables."},
            ],
        },
        {
            "name": "On-Page SEO",
            "score": 86,
            "weight": 20,
            "what_works": ["Clean heading hierarchy"],
            "findings": [
                {"title": "Duplicate meta descriptions on blog tags", "severity": "Low", "description": "4 tag pages."},
            ],
        },
        {
            "name": "Schema / Structured Data",
            "score": 91,
            "weight": 10,
            "what_works": ["Valid BreadcrumbList"],
            "findings": [
                {"title": "Missing Organization JSON-LD", "severity": "High", "description": "Not present on root."},
            ],
        },
        {
            "name": "Performance (CWV)",
            "score": 97,
            "weight": 10,
            "what_works": ["Sub-1.5s mobile LCP"],
            "findings": [],
        },
        {
            "name": "AI Search Readiness",
            "score": 89,
            "weight": 10,
            "what_works": ["Primary AI crawlers allowed"],
            "findings": [
                {"title": "Missing llms.txt discovery file", "severity": "Medium", "description": "404 at /llms.txt."},
            ],
        },
        {
            "name": "Images",
            "score": 92,
            "weight": 5,
            "what_works": ["Modern WebP delivery"],
            "findings": [],
        },
    ]
    payload["assistant_visibility"] = {
        "method": "Claude WebSearch",
        "captured_at": "2026-05-14",
        "recheck_date": "2026-06-13",
        "queries": [
            {
                "query": "best invoice reconciliation for NetSuite",
                "assistant": "Perplexity",
                "appeared": True,
                "domain_cited": False,
                "cited_sources": ["g2.com", "rival-billing.example"],
                "factual_errors": "None",
            },
            {
                "query": "acme-saas pricing and SOC 2 compliance",
                "assistant": "ChatGPT Search",
                "appeared": True,
                "domain_cited": False,
                "cited_sources": ["capterra.com"],
                "factual_errors": "None",
            },
        ],
    }
    return payload


def test_editorial_cover_svg_ring_radar_kpis_takeaway_and_three_body_charts(tmp_path: Path) -> None:
    fixes_dir = tmp_path / "fixes"
    fixes_dir.mkdir()
    (fixes_dir / "org-schema.json").write_text(
        '{"@context":"https://schema.org","@type":"Organization","name":"Acme SaaS"}',
        encoding="utf-8",
    )

    data = _seven_category_editorial_payload()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(google_report, "plt", None)
        mp.setattr(google_report, "np", None)
        res = google_report.generate_report(
            "full",
            data,
            "acme-saas.example",
            tmp_path,
            output_format="html",
            generated_at=datetime(2026, 5, 14, 10, 0),
        )

    assert res["error"] is None
    html = Path(res["files"][0]).read_text(encoding="utf-8")

    # 1. Cover Radial Score Ring SVG + 7-Axis Radar SVG + 4-Tile KPI Strip + Takeaway Box
    assert 'viewBox="0 0 180 180"' in html
    assert "Strong Foundation" in html
    assert 'viewBox="0 0 420 225"' in html
    assert 'aria-label="Category Score Radar Chart"' in html
    for axis_label in ("Technical", "Content", "On-Page", "Schema", "CWV", "AI Search", "Images"):
        assert axis_label in html
    assert 'class="cover-kpi-strip"' in html
    for kpi_label in ("Pages Crawled", "High / Critical", "Keyword Targets", "Fix Kit Files"):
        assert kpi_label in html
    assert "1C / 1H" in html
    assert 'class="cover-takeaway"' in html
    assert "Executive Takeaway" in html
    assert "Canonical tag points to staging host on homepage" in html

    # 2. All 3 inline SVG body charts (4 chart elements)
    assert 'aria-label="Findings Severity Distribution"' in html
    assert 'aria-label="Keyword Opportunity &amp; Intent Mix"' in html
    assert 'aria-label="On-Site Question Coverage"' in html
    assert 'aria-label="Visibility vs. Domain Citation Gap"' in html
    assert "2 / 2 (100%)" in html
    assert "0 / 2 (0%)" in html

    # 3. Invariants: zero break-inside / em-dash / en-dash
    assert "page-break-inside" not in html
    assert "break-inside" not in html
    assert chr(0x2014) not in html
    assert chr(0x2013) not in html


def test_white_label_flags_and_accent_color_css_injection_rejection(tmp_path: Path) -> None:
    assert google_report._sanitize_hex_color("#0f766e") == "#0f766e"
    assert google_report._sanitize_hex_color("  #ABCDEF  ") == "#ABCDEF"
    assert google_report._sanitize_hex_color("red;}</style><script>alert(1)</script>") == "#1e3a5f"
    assert google_report._sanitize_hex_color("#fff") == "#1e3a5f"
    assert google_report._sanitize_hex_color(None) == "#1e3a5f"

    data = _seven_category_editorial_payload()
    fixes_dir = tmp_path / "good" / "fixes"
    fixes_dir.mkdir(parents=True)
    (fixes_dir / "org-schema.json").write_text('{"@type":"Organization"}', encoding="utf-8")

    res_good = google_report.generate_report(
        "full",
        data,
        "acme-saas.example",
        tmp_path / "good",
        output_format="html",
        generated_at=datetime(2026, 5, 14, 10, 0),
        prepared_by="Northstar Digital",
        client_name="Acme Corp",
        accent_color="#0f766e",
    )
    assert res_good["error"] is None
    good_html = Path(res_good["files"][0]).read_text(encoding="utf-8")
    assert "Prepared for <strong>Acme Corp</strong>" in good_html
    assert "Northstar Digital" in good_html
    assert "--brand-navy: #0f766e;" in good_html
    assert 'fill="#0f766e"' in good_html

    # Hostile CSS injection payload in accent_color must fall back cleanly to #1e3a5f
    bad_fixes = tmp_path / "bad" / "fixes"
    bad_fixes.mkdir(parents=True)
    (bad_fixes / "org-schema.json").write_text('{"@type":"Organization"}', encoding="utf-8")
    res_bad = google_report.generate_report(
        "full",
        data,
        "acme-saas.example",
        tmp_path / "bad",
        output_format="html",
        generated_at=datetime(2026, 5, 14, 10, 0),
        prepared_by="<b>Agency</b>",
        client_name="<script>evil()</script>",
        accent_color="red;}</style><script>alert(1)</script>",
    )
    assert res_bad["error"] is None
    bad_html = Path(res_bad["files"][0]).read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in bad_html
    assert "<script>evil()</script>" not in bad_html
    assert bad_html.count("</style>") == 1
    assert "--brand-navy: #1e3a5f;" in bad_html
    assert "&lt;b&gt;Agency&lt;/b&gt;" in bad_html

    # Verify CLI flags --prepared-by, --client-name, --accent-color
    cli_dir = tmp_path / "cli"
    (cli_dir / "fixes").mkdir(parents=True)
    (cli_dir / "fixes" / "org-schema.json").write_text('{"@type":"Organization"}', encoding="utf-8")
    data_file = cli_dir / "audit.json"
    data_file.write_text(json.dumps(data), encoding="utf-8")
    proc = subprocess.run(
        [
            sys.executable,
            str(Path(google_report.__file__)),
            "--type", "full",
            "--data", str(data_file),
            "--domain", "acme-saas.example",
            "--output-dir", str(cli_dir),
            "--format", "html",
            "--prepared-by", "Summit SEO Studio",
            "--client-name", "Beta Industries",
            "--accent-color", "#0f766e",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    cli_html = (cli_dir / "SEO-Audit-Report-acme-saas.example-full.html").read_text(encoding="utf-8")
    assert "Summit SEO Studio" in cli_html
    assert "Beta Industries" in cli_html
    assert "--brand-navy: #0f766e;" in cli_html


def test_editorial_cover_real_weasyprint_pdf_single_page_and_no_break_inside(tmp_path: Path) -> None:
    src = Path(google_report.__file__).read_text(encoding="utf-8")
    assert "page-break-inside" not in src
    assert "break-inside" not in src

    if google_report.HTML is None:
        pytest.skip(f"weasyprint unavailable: {google_report._PDF_IMPORT_ERROR!r}")

    fixes_dir = tmp_path / "fixes"
    fixes_dir.mkdir()
    (fixes_dir / "org-schema.json").write_text(
        '{"@context":"https://schema.org","@type":"Organization","name":"Acme SaaS"}',
        encoding="utf-8",
    )

    data = _seven_category_editorial_payload()
    result = google_report.generate_report(
        "full",
        data,
        "acme-saas.example",
        tmp_path,
        output_format="pdf",
        generated_at=datetime(2026, 5, 14, 12, 0),
        prepared_by="Northstar Digital",
        client_name="Acme Corp",
        accent_color="#0f766e",
    )

    assert result["error"] is None
    pdf_path = Path(result["files"][0])
    assert pdf_path.is_file()
    assert pdf_path.read_bytes().startswith(b"%PDF")
    assert result["review"]["status"] == "PASS", result["review"]

    try:
        from pypdf import PdfReader
    except ImportError:
        return
    reader = PdfReader(str(pdf_path))
    assert len(reader.pages) >= 3
    page1_text = reader.pages[0].extract_text() or ""
    page2_text = reader.pages[1].extract_text() or ""
    assert "acme-saas.example" in page1_text
    assert "executive takeaway" in page1_text.lower()
    assert "Table of Contents" in page2_text


def test_unlabeled_assistant_visibility_defaults_to_websearch_proxy():
    expected = "Search & Entity Grounding Check (WebSearch Proxy)"
    assert google_report._assistant_visibility_title({}) == expected
    assert google_report._assistant_visibility_title({"captured_at": "2026-11-30"}) == expected
    assert google_report._assistant_visibility_title("") == expected


def test_zero_critical_findings_uses_highlight_not_red_critical_box(tmp_path: Path):
    data = _full_v2_payload()
    data["summary"]["top_findings"] = [
        {"title": "Missing Organization logo dimensions", "severity": "High"},
        {"title": "Blog posts lack FAQPage schema", "severity": "Medium"},
    ]
    data.pop("pagespeed", None)
    data.pop("inspection", None)
    result = google_report.generate_report(
        "full",
        data,
        "acme-saas.example",
        tmp_path,
        output_format="html",
        generated_at=datetime(2026, 11, 30, 12, 0),
    )
    assert result["error"] is None
    html = Path(result["files"][0]).read_text(encoding="utf-8")
    assert "Critical Issues Found:" not in html
    assert "Key Findings &amp; Priority Issues:" in html
    assert '<div class="highlight">' in html
