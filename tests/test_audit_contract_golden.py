"""Golden end-to-end contract tests for audit-deliverables.md -> validate_audit_data.py -> google_report.py.

Covers the documented full-audit envelope plus focused regressions for C1-C3,
H2-H6, M1-M5, L2-L5, AG6/AG8/AG9, and cover/Page-4 polish.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

_SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import google_report  # noqa: E402
import validate_audit_data as vad  # noqa: E402


def _golden_deliverables_envelope() -> dict:
    """Exact audit-deliverables.md envelope with all contract shapes exercised."""
    return {
        "meta": {
            "domain": "example.com",
            "url": "https://example.com/",
            "audit_date": "2026-05-01",
            "pages_crawled": 18,
            "html_pages": 16,
            "sitemap_urls": 20,
            "data_sources": ["render_page", "transport_check", "page_checks", "WebSearch"],
            "unavailable": ["GSC", "GA4", "CrUX", "DataForSEO"],
            "prepared_by": "Meridian Search Advisory",
            "client_name": "Example Corp",
            "accent_color": "#0f766e",
        },
        "summary": {
            "health_score": 78,
            "business_type": "B2B SaaS",
            "verdict": (
                "Strong technical architecture and fast Core Web Vitals keep crawlability healthy. "
                "However, high-intent commercial landing pages are thin and third-party profiles still carry stale facts "
                "that override direct domain citations across AI answers."
            ),
            "top_findings": [
                {"title": "Missing Organization JSON-LD on homepage", "severity": "High"},
                {"title": "Thin commercial use-case pages", "severity": "High"},
                {"title": "Stale tool count across GitHub README", "severity": "Medium"},
            ],
            "quick_wins": [
                "Deploy verified Organization JSON-LD on homepage",
                "Align GitHub README tool count with homepage",
            ],
        },
        "categories": [
            {
                "name": "Technical SEO",
                "score": 84,
                "weight": "22%",
                "what_works": ["HTTPS enforced on single hop"],
                "findings": [
                    {
                        "title": "Legacy /docs redirect chain",
                        "severity": "Medium",
                        "description": "Two-hop 301 redirect on /docs/v1.",
                        "recommendation": "Collapse into a single 301 rule in .htaccess.",
                        "effort": "Low",
                        "surface": "Hosting/DNS",
                        "verify_check": "curl -I https://example.com/docs/v1 returns single 301",
                        "code_fix": [
                            "Redirect 301 /docs/v1 /docs/latest",
                            {
                                "title": "Security header companion",
                                "content": "Header always set X-Content-Type-Options nosniff",
                            },
                        ],
                    }
                ],
            },
            {
                "name": "Content Quality",
                "score": 72,
                "weight": "23%",
                "what_works": ["Original engineering benchmarks"],
                "findings": [
                    {
                        "title": "Thin commercial use-case pages",
                        "severity": "High",
                        "description": "Single generic product page instead of use-case pages.",
                        "recommendation": "Publish 3 dedicated use-case landing pages.",
                        "effort": "High",
                    }
                ],
            },
            {
                "name": "On-Page SEO",
                "score": 76,
                "weight": "20%",
                "what_works": ["Clean H1 structure"],
                "findings": [
                    {
                        "title": "Generic homepage title tag",
                        "severity": "Medium",
                        "description": "Homepage title omits core category phrase.",
                        "effort": "Low",
                    }
                ],
            },
            {
                "name": "Schema / Structured Data",
                "score": 68,
                "weight": "10%",
                "what_works": ["Valid BreadcrumbList on docs"],
                "findings": [
                    {
                        "title": "Missing Organization JSON-LD on homepage",
                        "severity": "High",
                        "description": "No Organization block in homepage head.",
                        "effort": "Low",
                    }
                ],
            },
            {
                "name": "Performance (CWV)",
                "score": 90,
                "weight": "10%",
                "what_works": ["Sub-1.8s LCP on desktop"],
                "findings": [],
            },
            {
                "name": "AI Search Readiness",
                "score": 74,
                "weight": "10%",
                "what_works": ["Primary AI crawlers allowed"],
                "findings": [
                    {
                        "title": "Missing /llms.txt discovery file",
                        "severity": "Low",
                        "description": "/llms.txt returns 404.",
                        "effort": "Low",
                    }
                ],
            },
            {
                "name": "Images",
                "score": 88,
                "weight": "5%",
                "what_works": ["WebP delivery enabled"],
                "findings": [],
            },
        ],
        "keyword_opportunities": {
            "data_source": "WebSearch (zero-paid-tool fallback)",
            "note": "Monthly search volume is unmeasured without a paid keyword tool or GSC.",
            "items": [
                {
                    "keyword": "workflow automation audit tool",
                    "cluster": "Core Topic",
                    "intent": "Commercial",
                    "est_difficulty": "Medium (SERP-inferred)",
                    "opportunity": "High",
                    "search_volume": None,
                    "difficulty_score": None,
                    "current_position": None,
                    "current_ranking": "Not in top 10 (WebSearch)",
                    "serp_features": ["AI Overview", "PAA"],
                    "recommended_action": "Create dedicated use-case page",
                    "target_url": "https://example.com/workflow-audit",
                },
                {
                    "keyword": "example corp api docs",
                    "cluster": "Brand",
                    "intent": "Navigational",
                    "est_difficulty": "Low (SERP-inferred)",
                    "opportunity": "Medium",
                    "search_volume": None,
                    "difficulty_score": None,
                    "current_position": None,
                    "current_ranking": "Observed #4 (WebSearch)",
                    "serp_features": ["Sitelinks"],
                    "recommended_action": "Optimize title and lead summary",
                    "target_url": "https://example.com/docs",
                },
            ],
        },
        "paa_and_questions": {
            "data_source": "Question-mining fallback (live Google PAA box hidden in WebSearch)",
            "items": [
                {
                    "question": "How does workflow audit scoring work?",
                    "source_type": "inferred_question",
                    "intent": "Informational",
                    "funnel_stage": "TOFU",
                    "answered_on_site": False,
                    "target_url": "https://example.com/guide",
                    "serp_format": "Direct answer block",
                },
                {
                    "question": "Does Example Corp support SSO?",
                    "source_type": "autocomplete_or_forum",
                    "intent": "Commercial",
                    "funnel_stage": "BOFU",
                    "answered_on_site": True,
                    "target_url": "https://example.com/security",
                    "serp_format": "Comparison table",
                },
            ],
        },
        "competitor_comparison": {
            "selection_method": "Top organic SERP overlap on 3 core category queries",
            "competitors": ["comp1.com", "comp2.com", "comp3.com"],
            "dimensions": [
                {
                    "dimension": "Commercial landing pages",
                    "your_site": "1 generic page",
                    "competitors": "3-6 dedicated use-case pages",
                    "winner": "Competitors",
                },
                {
                    "dimension": "Core Web Vitals speed",
                    "your_site": "1.6s LCP",
                    "competitors": "2.4s-3.1s LCP",
                    "winner": "Your Site",
                },
            ],
        },
        "content_gaps": [
            {
                "topic": "Enterprise SSO integration guide",
                "gap_type": "Missing page",
                "funnel_stage": "BOFU",
                "why_it_matters": "Captured by 3/3 SERP competitors for commercial intent",
                "recommended_format": "Guide",
                "priority": "High",
                "effort": "Medium",
            }
        ],
        "ai_readiness": {
            "summary": "Crawlers permitted; needs llms.txt and verified entity schema.",
            "score": 74,
            "citability_score": 68,
            "agentic_fraction": "6/10",
            "llms_txt": "Missing",
            "crawlers": {"GPTBot": "Allowed", "ClaudeBot": "Allowed"},
            "checks": [
                {"name": "SSR HTML availability", "status": "Pass", "detail": "Main copy present without JS"},
                "Markdown headers structured cleanly",
            ],
        },
        "assistant_visibility": {
            "tested_date": "2026-05-01",
            "recheck_date": "2026-05-31",
            "method": "Search & Entity Grounding Check (WebSearch Proxy)",
            "disclaimer": "Point-in-time directional snapshot; LLM answers vary by model, session, and location.",
            "queries": [
                {
                    "query": "example corp workflow automation",
                    "query_type": "Brand",
                    "appeared": True,
                    "domain_cited": False,
                    "sources_cited": ["github.com/example-org", "notexample.com/review"],
                    "factual_errors": "None",
                },
                {
                    "query": "best workflow audit platform",
                    "query_type": "Category",
                    "appeared": True,
                    "domain_cited": True,
                    "sources_cited": ["https://docs.example.com/overview"],
                    "factual_errors": "None",
                },
            ],
        },
        "offsite_entity": {
            "canonical_name": "Example Corp",
            "alternate_names": ["ExampleCloud"],
            "profiles": [
                {
                    "platform": "GitHub",
                    "url": "https://github.com/example-org",
                    "links_to_site": True,
                    "name_match": "Exact",
                    "facts_status": "Stale",
                    "notes": "README says 8 tools instead of 12",
                }
            ],
            "fact_contradictions": [
                "Homepage says 12 tools; GitHub README says 8 tools",
            ],
        },
        "fix_kit": {
            "fixes_dir": "fixes/",
            "unconfirmed_facts": ["TO CONFIRM: Exact pricing tier and founding year"],
            "files": [
                {
                    "filename": "01-organization-schema.jsonld",
                    "type": "jsonld",
                    "title": "Organization JSON-LD",
                    "target": "Homepage <head>",
                    "impact": "High",
                    "effort": "Low",
                    "ready_to_paste": True,
                    "content": "",
                },
                {
                    "filename": ".htaccess",
                    "type": "txt",
                    "title": "Single-hop redirect rule",
                    "target": "/.htaccess",
                    "impact": "Medium",
                    "effort": "Low",
                    "ready_to_paste": True,
                },
                {
                    "filename": "04-titles-and-descriptions.csv",
                    "type": "csv",
                    "title": "Title and meta updates",
                    "target": "CMS metadata",
                    "impact": "Medium",
                    "effort": "Low",
                    "ready_to_paste": True,
                },
                {
                    "filename": "README.md",
                    "type": "md",
                    "title": "Deployment checklist",
                    "target": "fixes/README.md",
                    "impact": "Low",
                    "effort": "Low",
                    "ready_to_paste": False,
                },
            ],
        },
        "supplementary": {
            "backlinks": {"summary": "Baseline link profile pending paid tool export."},
        },
        "limitations": ["No GSC/GA4 credentials configured; traffic and click data unavailable."],
        "recheck": {
            "target_date": "2026-05-31",
            "checks": [
                "Re-run 5-6 assistant visibility queries",
                "Validate JSON-LD in Rich Results Test",
            ],
        },
        "action_plan": {
            "phases": [
                {
                    "name": "Quick Wins (Days 1-7)",
                    "timeframe": "Days 1-7",
                    "items": [
                        {"title": "Deploy Organization JSON-LD", "priority": "High", "effort": "Low"},
                        {"title": "Collapse /docs/v1 redirect chain", "priority": "Medium", "effort": "Low"},
                    ],
                },
                {
                    "name": "Strategic Investments (Weeks 2-8)",
                    "timeframe": "Weeks 2-8",
                    "items": [
                        {"title": "Build 3 dedicated use-case pages", "priority": "High", "effort": "High"},
                    ],
                },
            ]
        },
        "artifacts": {"findings_dir": "findings/", "screenshots_dir": "screenshots/", "fixes_dir": "fixes/"},
    }


def _write_golden_fixes(output_dir: Path) -> None:
    fixes = output_dir / "fixes"
    fixes.mkdir(parents=True, exist_ok=True)
    (fixes / "01-organization-schema.jsonld").write_text(
        json.dumps(
            {
                "@context": "https://schema.org",
                "@type": "Organization",
                "name": "Example Corp",
                "url": "https://example.com/",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (fixes / ".htaccess").write_text(
        "Redirect 301 /docs/v1 https://example.com/docs/latest\n",
        encoding="utf-8",
    )
    (fixes / "04-titles-and-descriptions.csv").write_text(
        "url,current_title,proposed_title,delta\n"
        "https://example.com/,Example,Example Workflow Audit Platform,-12\n",
        encoding="utf-8",
    )
    (fixes / "README.md").write_text(
        "# Deployment Checklist\n\n- TO CONFIRM: Exact pricing tier before adding Offer schema.\n",
        encoding="utf-8",
    )


def test_golden_deliverables_envelope_end_to_end(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    _write_golden_fixes(tmp_path)
    payload = _golden_deliverables_envelope()

    # Step 1: validate_audit_data.py passes strictly with zero errors and zero warnings.
    val = vad.validate_audit_data(payload, strict=True, output_dir=tmp_path)
    assert val["status"] == "PASS", val
    assert val["errors"] == []
    assert val["warnings"] == []

    # Step 2: google_report.py generates HTML + PDF + XLSX from the exact envelope.
    out_fmt = "all" if google_report.HTML is not None else "html"
    res = google_report.generate_report(
        "full",
        payload,
        "example.com",
        tmp_path,
        output_format=out_fmt,
        generated_at=datetime(2026, 6, 15, 9, 30),
    )
    assert res["error"] is None, res
    html_path = next(Path(p) for p in res["files"] if p.endswith(".html"))
    html = html_path.read_text(encoding="utf-8")

    # C1: summary-string competitor dimensions render cleanly as 4-column table (no wiped cells)
    assert "<th>Dimension</th><th>Your Site</th><th>Competitors</th><th>Winner</th>" in html
    assert "3-6 dedicated use-case pages" in html
    assert "2.4s-3.1s LCP" in html

    # C2: WebSearch qualified rankings render cleanly
    assert "Not in top 10 (WebSearch)" in html
    assert "Observed #4 (WebSearch)" in html

    # C3: WebSearch Proxy title applied
    assert "Search &amp; Entity Grounding Check (WebSearch Proxy)" in html

    # H4: meta white-label fallback applied to HTML, CSS, and body SVGs
    assert "Prepared for <strong>Example Corp</strong>" in html
    assert "Meridian Search Advisory" in html
    assert "--brand-navy: #0f766e;" in html
    assert "#1e3a5f" not in html.lower()

    # H6: dotfile .htaccess, empty-content filename fallback, and list code_fix all rendered
    assert "Redirect 301 /docs/v1 https://example.com/docs/latest" in html
    assert "Example Corp" in html
    assert "Header always set X-Content-Type-Options nosniff" in html

    # Visual polish: cover prefers meta.audit_date over datetime.now() and truncates on sentence boundary
    assert "Audited May 01, 2026" in html
    assert "Recheck: May 31, 2026" in html
    assert "Strong technical architecture and fast Core Web Vitals keep crawlability healthy." in html

    # Invariants: zero break-inside / page-break-inside / em-dash / en-dash
    assert "page-break-inside" not in html
    assert "break-inside" not in html
    assert chr(0x2014) not in html
    assert chr(0x2013) not in html

    # PDF + XLSX verification
    if google_report.HTML is not None:
        pdf_path = next(Path(p) for p in res["files"] if p.endswith(".pdf"))
        assert pdf_path.read_bytes().startswith(b"%PDF")
        assert res["review"]["status"] == "PASS", res["review"]
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(pdf_path))
            cat_pages = [
                i for i, pg in enumerate(reader.pages)
                if "Category Score Breakdown" in (pg.extract_text() or "")
            ]
            assert cat_pages, "Category Score Breakdown missing from PDF"
            assert "Weighted Overall" in (reader.pages[cat_pages[0]].extract_text() or ""), (
                "Weighted Overall wrapped onto a separate page from Category Score Breakdown"
            )
        except ImportError:
            pass
        xlsx_path = next(Path(p) for p in res["files"] if p.endswith(".xlsx"))
    else:
        xlsx_path = Path(
            google_report.generate_xlsx(
                payload, "example.com", "full", tmp_path, generated_at=datetime(2026, 6, 15, 9, 30)
            )
        )

    wb = openpyxl.load_workbook(xlsx_path)
    assert {"Summary", "Competitors", "AI Visibility & Entity", "Recheck"}.issubset(set(wb.sheetnames))

    # H4 XLSX white-label rows and accent fill
    summary_pairs = [(r[0], r[1]) for r in wb["Summary"].iter_rows(values_only=True)]
    assert ("Prepared By", "Meridian Search Advisory") in summary_pairs
    assert ("Client", "Example Corp") in summary_pairs
    assert wb["Competitors"]["A1"].fill.start_color.rgb.endswith("0F766E")

    # C1 XLSX summary-string competitors
    comp_rows = list(wb["Competitors"].iter_rows(values_only=True))
    assert comp_rows[0] == ("Dimension", "Your Site", "Competitors", "Winner")
    assert comp_rows[1] == ("Commercial landing pages", "1 generic page", "3-6 dedicated use-case pages", "Competitors")

    # M5 XLSX string fact_contradictions, ai_readiness details, and Recheck sheet
    ai_rows = list(wb["AI Visibility & Entity"].iter_rows(values_only=True))
    assert any(r[0] == "Fact Contradiction" and "12 tools" in str(r[1]) for r in ai_rows)
    assert any(r[1] == "Agentic Browsing" and r[2] == "6/10" for r in ai_rows)
    assert any(r[1] == "llms.txt" and r[2] == "Missing" for r in ai_rows)
    assert any(r[0] == "AI Check" and r[1] == "SSR HTML availability" for r in ai_rows)

    recheck_rows = list(wb["Recheck"].iter_rows(values_only=True))
    assert any("Re-run 5-6 assistant visibility queries" in str(r[1]) for r in recheck_rows)
    assert any("Validate JSON-LD in Rich Results Test" in str(r[1]) for r in recheck_rows)


# --- Focused Regressions for C1-C3, H2-H6, M1-M5, AG6/AG8/AG9, L2 ---


def test_c1_competitor_dimensions_mixed_dict_and_string_rows(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    data = {
        "summary": {"health_score": 75},
        "competitor_comparison": {
            "competitors": ["alpha.example", "beta.example"],
            "dimensions": [
                {
                    "dimension": "Schema",
                    "your_site": "Basic",
                    "competitors": {"alpha.example": "Rich", "beta.example": "Full"},
                    "winner": "beta.example",
                },
                {
                    "dimension": "Editorial velocity",
                    "your_site": "1 post/month",
                    "competitors": "4-8 posts/month across SERP leaders",
                    "winner": "Competitors",
                },
            ],
        },
    }
    html, _ = google_report._build_competitive_and_gaps_section(data, section_num=5)
    assert "<th>Dimension</th><th>Your Site</th><th>alpha.example</th><th>beta.example</th><th>Competitors</th><th>Winner</th>" in html
    assert "4-8 posts/month across SERP leaders" in html
    assert "Rich" in html

    xlsx_path = google_report.generate_xlsx(data, "example.com", "full", tmp_path)
    wb = openpyxl.load_workbook(xlsx_path)
    rows = list(wb["Competitors"].iter_rows(values_only=True))
    assert rows[0] == ("Dimension", "Your Site", "alpha.example", "beta.example", "Competitors", "Winner")
    assert rows[1] == ("Schema", "Basic", "Rich", "Full", None, "beta.example")
    assert rows[2] == ("Editorial velocity", "1 post/month", None, None, "4-8 posts/month across SERP leaders", "Competitors")


def test_c2_websearch_current_ranking_qualified_allowed_bare_rejected() -> None:
    ok_payload = {
        "keyword_opportunities": {
            "data_source": "WebSearch (zero-paid-tool fallback)",
            "items": [
                {
                    "keyword": "seo audit checklist",
                    "search_volume": None,
                    "difficulty_score": None,
                    "current_position": None,
                    "current_ranking": "Observed #4 (WebSearch)",
                },
                {
                    "keyword": "technical seo guide",
                    "search_volume": None,
                    "difficulty_score": None,
                    "current_position": None,
                    "current_ranking": "#7 (WebSearch)",
                },
                {
                    "keyword": "schema audit",
                    "search_volume": None,
                    "difficulty_score": None,
                    "current_position": None,
                    "current_ranking": "Not in top 10 (WebSearch)",
                },
            ],
        }
    }
    assert vad.validate_audit_data(ok_payload)["errors"] == []

    for bad_field, bad_val in (
        ("current_ranking", "#4"),
        ("current_ranking", 4),
        ("current_position", 4),
        ("search_volume", 1500),
        ("difficulty_score", 45),
    ):
        bad_payload = {
            "keyword_opportunities": {
                "data_source": "WebSearch (zero-paid-tool fallback)",
                "items": [{"keyword": "seo audit", bad_field: bad_val}],
            }
        }
        res = vad.validate_audit_data(bad_payload)
        assert res["status"] == "FAIL", f"Expected FAIL for {bad_field}={bad_val!r}"


def test_c3_unified_live_visibility_allowlist_shared_between_validator_and_report() -> None:
    assert vad.is_live_assistant_visibility_source("DataForSEO Search", "") is True
    assert vad.is_live_assistant_visibility_source("", "ChatGPT Scraper") is True
    assert vad.is_live_assistant_visibility_source("", "Perplexity API") is True
    assert vad.is_live_assistant_visibility_source("DataForSEO", "WebSearch Proxy") is False
    assert vad.is_live_assistant_visibility_source("", "manual ChatGPT search") is False
    assert vad.is_live_assistant_visibility_source("", "generic search") is False
    assert (
        vad.is_live_assistant_visibility_source(
            "", "Live Assistant Visibility Snapshot (ChatGPT & Perplexity)"
        )
        is False
    )

    assert google_report._assistant_visibility_title({"measurement_tool": "DataForSEO Search"}) == (
        "Live Assistant Visibility Snapshot"
    )
    assert google_report._assistant_visibility_title({"method": "Generic Search"}) == (
        "Search & Entity Grounding Check (WebSearch Proxy)"
    )
    assert google_report._assistant_visibility_title(
        {"method": "Live Assistant Visibility Snapshot (ChatGPT & Perplexity)"}
    ) == "Search & Entity Grounding Check (WebSearch Proxy)"
    assert google_report._assistant_visibility_title(
        {"measurement_tool": "DataForSEO", "method": "WebSearch Proxy"}
    ) == "Search & Entity Grounding Check (WebSearch Proxy)"


def test_h2_l3_ai_citation_gap_exact_hostname_matching_and_omitted_domain() -> None:
    assert google_report._source_matches_domain("https://example.com/page", "example.com") is True
    assert google_report._source_matches_domain("docs.example.com/guide", "example.com") is True
    assert google_report._source_matches_domain("www.example.com", "example.com") is True
    assert google_report._source_matches_domain("https://notexample.com/page", "example.com") is False
    assert google_report._source_matches_domain("https://evil.com/example.com", "example.com") is False
    assert google_report._source_matches_domain("example.com.evil.org/post", "example.com") is False

    vis = {
        "queries": [
            {"query": "q1", "appeared": True, "cited_sources": ["https://notexample.com/a", "evil.com/example.com"]},
            {"query": "q2", "appeared": True, "cited_sources": ["https://docs.example.com/b"]},
        ]
    }
    svg_with_domain = google_report._build_ai_citation_gap_svg(vis, domain="example.com", accent_color="#0f766e")
    assert "1 / 2 (50%)" in svg_with_domain
    assert 'fill="#0f766e"' in svg_with_domain

    svg_no_domain = google_report._build_ai_citation_gap_svg(vis, domain="")
    assert "Not measured (domain omitted)" in svg_no_domain
    assert "0 / 2 (0%)" not in svg_no_domain


def test_h3_keyword_mix_svg_numeric_opportunity_scores_100_and_5_scales() -> None:
    items_100 = [
        {"keyword": "k1", "intent": "Commercial", "opportunity_score": 85},
        {"keyword": "k2", "intent": "Informational", "opportunity_score": 52},
        {"keyword": "k3", "intent": "Transactional", "opportunity_score": 20},
    ]
    svg_100 = google_report._build_keyword_mix_svg(items_100, accent_color="#0f766e")
    assert "High: <tspan font-weight=\"bold\" fill=\"#0f766e\"" not in svg_100
    assert "High: <tspan font-weight=\"bold\" fill=\"#0f172a\">1</tspan>" in svg_100
    assert "Medium: <tspan font-weight=\"bold\" fill=\"#0f172a\">1</tspan>" in svg_100
    assert "Low: <tspan font-weight=\"bold\" fill=\"#0f172a\">1</tspan>" in svg_100
    assert 'fill="#0f766e"' in svg_100

    items_5 = [
        {"keyword": "k1", "intent": "Commercial", "opportunity_score": 4.5},
        {"keyword": "k2", "intent": "Informational", "opportunity_score": 3.0},
        {"keyword": "k3", "intent": "Transactional", "opportunity_score": 1.5},
    ]
    svg_5 = google_report._build_keyword_mix_svg(items_5)
    assert "High: <tspan font-weight=\"bold\" fill=\"#0f172a\">1</tspan>" in svg_5
    assert "Medium: <tspan font-weight=\"bold\" fill=\"#0f172a\">1</tspan>" in svg_5
    assert "Low: <tspan font-weight=\"bold\" fill=\"#0f172a\">1</tspan>" in svg_5


def test_h4_l5_contrast_helper_meta_override_and_invalid_accent_warning(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    assert google_report._contrast_text_color("#1e3a5f") == "#ffffff"
    assert google_report._contrast_text_color("#0f766e") == "#ffffff"
    assert google_report._contrast_text_color("#facc15") == "#111827"
    assert google_report._contrast_text_color("#ffffff") == "#111827"

    # CLI flags override meta fields; invalid accent emits stderr warning.
    data = {
        "meta": {
            "prepared_by": "Meta Agency",
            "client_name": "Meta Client",
            "accent_color": "#0f766e",
        },
        "summary": {"health_score": 82},
    }
    res_override = google_report.generate_report(
        "full",
        data,
        "example.com",
        tmp_path / "override",
        output_format="html",
        prepared_by="CLI Agency",
        client_name="CLI Client",
        accent_color="#facc15",
    )
    assert res_override["error"] is None
    html = Path(res_override["files"][0]).read_text(encoding="utf-8")
    assert "CLI Agency" in html
    assert "CLI Client" in html
    assert "--brand-navy: #facc15;" in html
    assert "color: #111827;" in html

    # Invalid accent emits warning on stderr and falls back cleanly.
    res_bad = google_report.generate_report(
        "full",
        {"summary": {"health_score": 82}},
        "example.com",
        tmp_path / "bad_accent",
        output_format="html",
        accent_color="not-a-color",
    )
    assert res_bad["error"] is None
    assert "invalid accent_color" in capsys.readouterr().err


def test_h6_ag6_ag8_ag9_security_gates_and_skip_validation_banner(tmp_path: Path) -> None:
    fixes = tmp_path / "fixes"
    fixes.mkdir()
    (fixes / ".htaccess").write_text("Header set X-Test TO CONFIRM\n", encoding="utf-8")
    (fixes / ".well-known").mkdir()
    (fixes / ".well-known" / "llms.txt").write_text("# Site\n[Phone]\n", encoding="utf-8")

    # Dotfiles inside fixes/ must be read and validated (not mangled by lstrip('./')).
    dot_payload = {
        "fix_kit": {
            "files": [
                {"filename": ".htaccess", "ready_to_paste": True},
                {"filename": ".well-known/llms.txt", "ready_to_paste": True},
            ]
        }
    }
    res_dot = vad.validate_audit_data(dot_payload, output_dir=tmp_path)
    assert res_dot["status"] == "FAIL"
    assert len(res_dot["errors"]) == 2

    # Dict-shaped fix_blocks and bare string entries are validated too.
    dict_fb = {"fix_blocks": {"items": ["TODO: fill canonical URL"]}}
    assert vad.validate_audit_data(dict_fb)["status"] == "FAIL"

    # AG6: </script and <!-- rejected in JSON-LD even with ready_to_paste=False / has_placeholders=True.
    for bad_ld in (
        '{"@context":"https://schema.org","name":"x</script><script>alert(1)</script>"}',
        '{"@context":"https://schema.org","name":"<!-- comment"}',
    ):
        ld_payload = {
            "fix_kit": {
                "files": [
                    {
                        "filename": "org.jsonld",
                        "ready_to_paste": False,
                        "has_placeholders": True,
                        "content": bad_ld,
                    }
                ]
            }
        }
        res_ld = vad.validate_audit_data(ld_payload)
        assert res_ld["status"] == "FAIL", bad_ld

    # Valid wrapped <script type="application/ld+json">...</script> without breakout passes.
    clean_wrapped = {
        "fix_kit": {
            "files": [
                {
                    "filename": "org.html",
                    "type": "jsonld",
                    "content": '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization","name":"Acme"}</script>',
                }
            ]
        }
    }
    assert vad.validate_audit_data(clean_wrapped)["errors"] == []

    # AG8: CSV formula prefixes rejected even when ready_to_paste=False; plain negative numbers pass.
    for bad_csv in (
        "url,title\nhttps://example.com/,=cmd|' /C calc'!A0\n",
        "url,title\nhttps://example.com/,+2+3\n",
        "url,title\nhttps://example.com/,-cmd|calc\n",
        "url,title\nhttps://example.com/,@SUM(1,2)\n",
        "url,title\nhttps://example.com/,\t=1+1\n",
    ):
        csv_payload = {
            "fix_kit": {
                "files": [
                    {
                        "filename": "meta.csv",
                        "ready_to_paste": False,
                        "has_placeholders": True,
                        "content": bad_csv,
                    }
                ]
            }
        }
        res_csv = vad.validate_audit_data(csv_payload)
        assert res_csv["status"] == "FAIL", bad_csv

    ok_csv = {
        "fix_kit": {
            "files": [
                {
                    "filename": "meta.csv",
                    "content": "url,delta,score\nhttps://example.com/,-12,-0.5\n",
                }
            ]
        }
    }
    assert vad.validate_audit_data(ok_csv)["errors"] == []

    # AG9: meta.unavailable contradictions fail in both keyword_opportunities and assistant_visibility.
    ag9_kw = {
        "meta": {"unavailable": ["Google Search Console", "DataForSEO"]},
        "keyword_opportunities": {
            "data_source": "GSC",
            "items": [{"keyword": "seo audit", "search_volume": 1000}],
        },
    }
    assert vad.validate_audit_data(ag9_kw)["status"] == "FAIL"

    ag9_av = {
        "meta": {"unavailable": ["DataForSEO"]},
        "assistant_visibility": {
            "measurement_tool": "DataForSEO",
            "visibility_score": 55,
        },
    }
    assert vad.validate_audit_data(ag9_av)["status"] == "FAIL"

    # 200 KB truncation notice in google_report fix file display
    big_file = fixes / "big-snippet.txt"
    big_file.write_text("A" * 210_000, encoding="utf-8")
    snippet, err = google_report._read_confined_fix_file("big-snippet.txt", tmp_path)
    assert err is None and snippet is not None
    assert "Truncated at 200 KB" in snippet

    # --skip-validation renders visible warning banner
    res_skip = google_report.generate_report(
        "full",
        {"summary": {"health_score": 80}},
        "example.com",
        tmp_path / "skip_out",
        output_format="html",
        skip_validation=True,
    )
    assert res_skip["error"] is None
    skip_html = Path(res_skip["files"][0]).read_text(encoding="utf-8")
    assert (
        "<strong>Validation Skipped:</strong> Metrics and fix-kit files were not verified "
        "by validate_audit_data.py (--skip-validation)."
    ) in skip_html


def test_m1_m2_m3_m4_l2_chart_and_pdf_review_regressions(tmp_path: Path) -> None:
    # M1: collection-level weight sum treats weight=1 as 1% (not 100%) when weights sum > 2.0
    cats = [
        {"name": "Major", "weight": 99, "score": 80},
        {"name": "Minor", "weight": 1, "score": 80},
    ]
    assert google_report._categories_use_fraction_weights(cats) is False
    assert google_report._category_weight_pct(cats[1], is_fraction_scale=False) == 1.0
    table_html = google_report._build_weighted_score_table(cats)
    assert "1%" in table_html
    assert "100%" in table_html

    # M1 validator accepts string percentage weights like "22%"
    pct_str_payload = {
        "summary": {"health_score": 80},
        "categories": [
            {"name": "A", "weight": "60%", "score": 80},
            {"name": "B", "weight": "40%", "score": 80},
        ],
    }
    assert vad.validate_audit_data(pct_str_payload)["errors"] == []

    # M2: cover radar viewBox 420x225 and inter-spoke ring labels (x != 184)
    radar_svg = google_report._build_cover_radar_svg(
        [
            {"name": "Technical SEO", "score": 80},
            {"name": "Content Quality", "score": 75},
            {"name": "On-Page SEO", "score": 90},
            {"name": "Schema", "score": 60},
        ]
    )
    assert 'viewBox="0 0 420 225"' in radar_svg
    assert 'x="214.0"' not in radar_svg

    # M3: word-boundary effort scoring prevents admin/slow/21 hours -> Quick Win
    assert google_report._quadrant_effort_score({"effort": "admin"}, "Workflow", "High", None) >= 50.0
    assert google_report._quadrant_effort_score({"effort": "slow"}, "Workflow", "High", None) >= 50.0
    assert google_report._quadrant_effort_score({"effort": "21 hours"}, "Workflow", "High", None) >= 50.0
    assert google_report._quadrant_effort_score({"effort": "30 min"}, "Workflow", "High", None) < 50.0
    assert google_report._quadrant_effort_score({"effort": "1 hour"}, "Workflow", "High", None) < 50.0

    # M3: deterministic grid fallback avoids stacking when 6 items share the exact same quadrant point
    stacked_data = {
        "categories": [
            {
                "name": "Technical SEO",
                "findings": [
                    {"title": f"Quick fix item {i}", "severity": "Critical", "effort": "Low"}
                    for i in range(6)
                ],
            }
        ]
    }
    quad_svg = google_report._build_effort_impact_quadrant_svg(stacked_data)
    coords = re.findall(r'<circle cx="([^"]+)" cy="([^"]+)"', quad_svg)
    assert len(coords) == 6
    assert len(set(coords)) == 6

    # M4: severity distribution chart includes Unassigned bucket so Total matches all findings
    unassigned_data = {
        "categories": [
            {
                "name": "Technical SEO",
                "findings": [
                    {"title": "Explicit high", "severity": "High"},
                    "Plain string finding without severity",
                ],
            }
        ]
    }
    sev_svg = google_report._build_severity_distribution_svg(unassigned_data)
    assert "Unassigned:" in sev_svg
    assert "Total: 2" in sev_svg

    # L2: _review_pdf does not flag a low-text page when page.images is non-empty
    pdf_path = tmp_path / "img_only.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")
    fake_page_with_img = SimpleNamespace(
        extract_text=lambda: "Page 1 of 1",
        images=[object()],
    )
    fake_page_blank = SimpleNamespace(
        extract_text=lambda: "Page 2 of 2",
        images=[],
    )
    fake_reader_img = SimpleNamespace(pages=[fake_page_with_img])
    fake_reader_blank = SimpleNamespace(pages=[fake_page_blank])
    html_ok = '<div class="section">' + "Enough real content for review pass. " * 3 + "</div>"

    with patch.dict("sys.modules", {"pypdf": SimpleNamespace(PdfReader=lambda _p: fake_reader_img)}):
        rev_img = google_report._review_pdf(str(pdf_path), html_ok)
    assert rev_img["status"] == "PASS", rev_img

    with patch.dict("sys.modules", {"pypdf": SimpleNamespace(PdfReader=lambda _p: fake_reader_blank)}):
        rev_blank = google_report._review_pdf(str(pdf_path), html_ok)
    assert any("Blank or sparse PDF page" in issue for issue in rev_blank["issues"])


def test_cli_pipeline_validate_then_report_golden(tmp_path: Path) -> None:
    _write_golden_fixes(tmp_path)
    payload = _golden_deliverables_envelope()
    data_file = tmp_path / "audit-data.json"
    data_file.write_text(json.dumps(payload), encoding="utf-8")

    val_proc = subprocess.run(
        [
            sys.executable,
            str(Path(vad.__file__)),
            str(data_file),
            "--output-dir",
            str(tmp_path),
            "--strict",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert val_proc.returncode == 0, val_proc.stdout + val_proc.stderr
    assert json.loads(val_proc.stdout)["status"] == "PASS"

    rep_proc = subprocess.run(
        [
            sys.executable,
            str(Path(google_report.__file__)),
            "--type",
            "full",
            "--data",
            str(data_file),
            "--domain",
            "example.com",
            "--output-dir",
            str(tmp_path),
            "--format",
            "html",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert rep_proc.returncode == 0, rep_proc.stdout + rep_proc.stderr
    meta_out = json.loads(rep_proc.stdout)
    assert meta_out["error"] is None
    assert meta_out["validation"]["status"] == "PASS"
