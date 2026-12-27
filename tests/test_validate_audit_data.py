"""Offline unit tests for scripts/validate_audit_data.py."""

from __future__ import annotations

import json
import os
import sys

import pytest

_SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import validate_audit_data as vad  # noqa: E402


def _clean_v2_payload() -> dict:
    return {
        "meta": {"url": "https://example.com", "unavailable": ["live_serp_paa"]},
        "summary": {"health_score": 81},
        "categories": [
            {"name": "Technical SEO", "weight": 0.25, "score": 80},
            {"name": "Content Quality", "weight": 0.25, "score": 84},
            {"name": "On-Page SEO", "weight": 0.20, "score": 80},
            {"name": "Schema", "weight": 0.15, "score": 75},
            {"name": "Performance", "weight": 0.15, "score": 85},
        ],
        "keyword_opportunities": {
            "data_source": "unmeasured_discovery",
            "items": [
                {
                    "keyword": "technical seo audit",
                    "source_type": "onsite_ngram",
                    "search_volume": None,
                    "difficulty_score": None,
                    "current_position": None,
                }
            ],
        },
        "paa_and_questions": {
            "data_source": "unmeasured_discovery",
            "items": [
                {"question": "What is a technical SEO audit?", "source_type": "inferred_question"}
            ],
        },
        "limitations": ["GSC not connected; search volume is unmeasured."],
        "assistant_visibility": {
            "status": "not_measured",
            "visibility_score": None,
            "platform_scores": {},
        },
        "fix_kit": {
            "files": [
                {
                    "filename": "org-schema.json",
                    "ready_to_paste": True,
                    "content": '{"@context":"https://schema.org","@type":"Organization","name":"Example Inc"}',
                }
            ]
        },
    }


def test_non_dict_input_fails_closed() -> None:
    for bad in ([], "not a dict", 123, None):
        res = vad.validate_audit_data(bad)
        assert res["status"] == "FAIL"
        assert len(res["errors"]) == 1
        assert res["checks_run"] >= 1


def test_legacy_minimal_payloads_have_zero_errors_in_default_mode() -> None:
    for payload in (
        {"summary": {"health_score": 80}},
        {"lighthouse_scores": {"performance": 90}},
    ):
        res = vad.validate_audit_data(payload)
        assert res["status"] in ("PASS", "WARN")
        assert res["errors"] == []


def test_clean_v2_payload_passes_even_in_strict_mode() -> None:
    res = vad.validate_audit_data(_clean_v2_payload(), strict=True)
    assert res["status"] == "PASS"
    assert res["errors"] == []
    assert res["warnings"] == []
    assert res["checks_run"] >= 7


def test_weighted_score_math_supports_float_and_percentage_weights_and_catches_errors() -> None:
    pct_payload = {
        "summary": {"health_score": 80},
        "categories": [
            {"name": "A", "weight": 60, "score": 80},
            {"name": "B", "weight": 40, "score": 80},
        ],
    }
    res_ok = vad.validate_audit_data(pct_payload)
    assert res_ok["errors"] == []

    bad_weights = {
        "summary": {"health_score": 80},
        "categories": [
            {"name": "A", "weight": 0.4, "score": 80},
            {"name": "B", "weight": 0.4, "score": 80},
        ],
    }
    res_bad_w = vad.validate_audit_data(bad_weights)
    assert res_bad_w["status"] == "FAIL"
    assert any("weights sum" in err.lower() for err in res_bad_w["errors"])

    bad_score = {
        "summary": {"health_score": 95},
        "categories": [
            {"name": "A", "weight": 0.5, "score": 70},
            {"name": "B", "weight": 0.5, "score": 80},
        ],
    }
    res_bad_s = vad.validate_audit_data(bad_score)
    assert res_bad_s["status"] == "FAIL"
    assert any("75" in err and "95" in err for err in res_bad_s["errors"])


@pytest.mark.parametrize("source", ["websearch", "estimated", "unmeasured_discovery", "autocomplete"])
@pytest.mark.parametrize("field,val", [("search_volume", 2400), ("difficulty_score", 42), ("current_position", "8")])
def test_unmeasured_keyword_with_numeric_metric_fails(source: str, field: str, val) -> None:
    payload = {
        "keyword_opportunities": {
            "data_source": source,
            "items": [{"keyword": "seo audit", field: val}],
        }
    }
    res = vad.validate_audit_data(payload)
    assert res["status"] == "FAIL"
    assert any(field in err for err in res["errors"])


def test_measured_keyword_with_numeric_metrics_passes() -> None:
    payload = {
        "keyword_opportunities": {
            "data_source": "gsc",
            "items": [{"keyword": "seo audit", "search_volume": 1200, "difficulty_score": 35, "current_position": 4}],
        }
    }
    res = vad.validate_audit_data(payload)
    assert res["errors"] == []


def test_fake_google_paa_label_fails_when_unavailable_or_unmeasured() -> None:
    payload_meta = {
        "meta": {"unavailable": ["Live SERP / PAA"]},
        "paa_and_questions": {
            "items": [{"question": "How does SEO work?", "source_type": "live_serp_paa"}]
        },
    }
    res_meta = vad.validate_audit_data(payload_meta)
    assert res_meta["status"] == "FAIL"
    assert any("live_serp_paa" in err for err in res_meta["errors"])

    payload_parent = {
        "paa_and_questions": {
            "data_source": "websearch",
            "items": [{"question": "Why SEO matters?", "source_type": "live_serp_paa"}],
        }
    }
    res_parent = vad.validate_audit_data(payload_parent)
    assert res_parent["status"] == "FAIL"


def test_unmeasured_numeric_ai_visibility_scores_fail_without_tool() -> None:
    bad_vis = {
        "assistant_visibility": {
            "visibility_score": 68,
            "platform_scores": {"chatgpt": 72, "perplexity": 64},
        }
    }
    res_bad = vad.validate_audit_data(bad_vis)
    assert res_bad["status"] == "FAIL"
    assert len(res_bad["errors"]) == 3

    good_vis = {
        "assistant_visibility": {
            "measurement_tool": "DataForSEO",
            "visibility_score": 68,
            "platform_scores": {"chatgpt": 72, "perplexity": 64},
        }
    }
    res_good = vad.validate_audit_data(good_vis)
    assert res_good["errors"] == []


@pytest.mark.parametrize(
    "bad_content",
    [
        '{"name": "TO CONFIRM"}',
        '{"url": "[INSERT DOMAIN HERE]"}',
        '{"id": "REPLACE_WITH_ID"}',
        '{"name": "[Business Name]"}',
        '{"email": "[Your Email]"}',
        '{"note": "TODO: verify address"}',
        '{"note": "[TODO] add phone"}',
        '{"clip": "00:00 placeholder timestamp"}',
    ],
)
def test_fix_kit_placeholder_gate_blocks_unflagged_ready_to_paste(bad_content: str) -> None:
    payload = {
        "fix_kit": {
            "files": [
                {"filename": "schema.json", "ready_to_paste": True, "content": bad_content}
            ]
        }
    }
    res = vad.validate_audit_data(payload)
    assert res["status"] == "FAIL"
    assert len(res["errors"]) == 1

    flagged = {
        "fix_kit": {
            "files": [
                {
                    "filename": "schema.json",
                    "ready_to_paste": True,
                    "has_placeholders": True,
                    "content": bad_content,
                }
            ]
        }
    }
    res_flagged = vad.validate_audit_data(flagged)
    assert res_flagged["errors"] == []


def test_fix_kit_reads_disk_inside_fixes_dir_and_blocks_path_traversal(tmp_path) -> None:
    fixes_dir = tmp_path / "fixes"
    fixes_dir.mkdir()
    (fixes_dir / "bad.json").write_text('{"name": "[Business Name]"}', encoding="utf-8")
    (tmp_path / "outside.txt").write_text("TO CONFIRM secret outside", encoding="utf-8")

    payload = {
        "fix_kit": {
            "files": [
                {"filename": "bad.json", "ready_to_paste": True},
            ]
        }
    }
    res = vad.validate_audit_data(payload, output_dir=tmp_path)
    assert res["status"] == "FAIL"
    assert any("bad.json" in err for err in res["errors"])

    # Traversal attempt must FAIL with an explicit error and never read outside fixes/.
    traversal = {
        "fix_blocks": [
            {"filename": "../outside.txt", "ready_to_paste": True},
        ]
    }
    res_trav = vad.validate_audit_data(traversal, output_dir=tmp_path)
    assert res_trav["status"] == "FAIL"
    assert any("traversal" in err.lower() for err in res_trav["errors"])
    assert not any("TO CONFIRM" in err for err in res_trav["errors"])

    # NUL byte in filename must also fail explicitly.
    nul_payload = {
        "fix_kit": {
            "files": [
                {"file_path": "bad\x00.json", "ready_to_paste": True},
            ]
        }
    }
    res_nul = vad.validate_audit_data(nul_payload, output_dir=tmp_path)
    assert res_nul["status"] == "FAIL"
    assert any("nul" in err.lower() for err in res_nul["errors"])


def test_canonical_constants_and_container_keys_and_numeric_aliases() -> None:
    assert vad.FIX_KIT_LIST_KEYS == ("files", "fix_blocks", "items", "fixes", "blocks", "rows")
    assert vad.FIX_KIT_PATH_KEYS == ("filename", "path", "file", "file_path")

    # Container aliases: rows / keywords + source fallback + formatted numeric strings.
    bad_kw = {
        "keyword_opportunities": {
            "source": "websearch",
            "rows": [
                {"keyword": "k1", "volume": "2,400"},
                {"keyword": "k2", "volume": "2.4k"},
                {"keyword": "k3", "rank": "#4"},
                {"keyword": "k4", "kd": "42/100"},
                {"keyword": "k5", "current_ranking": 7},
                {"keyword": "k6", "difficulty": 55},
                {"keyword": "k7", "position": "12"},
            ],
        }
    }
    res_bad = vad.validate_audit_data(bad_kw)
    assert res_bad["status"] == "FAIL"
    assert len(res_bad["errors"]) == 7

    # Qualitative labels must still pass on unmeasured keywords.
    ok_kw = {
        "keyword_opportunities": {
            "source": "unmeasured_discovery",
            "keywords": [
                {
                    "keyword": "seo audit",
                    "volume": "Unknown",
                    "difficulty": "Easy",
                    "kd": "Moderate",
                    "current_ranking": "Not seen (GitHub ranks)",
                },
                {
                    "keyword": "schema markup",
                    "difficulty": "Hard",
                    "search_volume": None,
                },
            ],
        }
    }
    assert vad.validate_audit_data(ok_kw)["errors"] == []

    # Hybrid sources naming a paid/measured tool are allowed.
    for hybrid in ("GSC + WebSearch", "DataForSEO (estimated monthly volume)"):
        hybrid_payload = {
            "keyword_opportunities": {
                "data_source": hybrid,
                "items": [{"keyword": "seo audit", "search_volume": 1200, "current_position": 4}],
            }
        }
        assert vad.validate_audit_data(hybrid_payload)["errors"] == []


def test_assistant_visibility_method_allowlist_proxy_rejection_and_shapes() -> None:
    # Proxy strings and bare assistant names without an explicit scraper/API must fail.
    for proxy_desc in (
        "WebSearch proxy for ChatGPT and Perplexity",
        "manual ChatGPT search",
        "Live Assistant Visibility Snapshot (ChatGPT & Perplexity)",
        "ChatGPT",
        "Perplexity",
        "unmeasured",
        "none",
        "generic search",
    ):
        assert vad.is_live_assistant_visibility_source("", proxy_desc) is False
        payload = {
            "assistant_visibility": {
                "method": proxy_desc,
                "visibility_score": "68%",
                "platform_scores": [
                    {"platform": "ChatGPT", "score": "68/100"},
                ],
            }
        }
        res = vad.validate_audit_data(payload)
        assert res["status"] == "FAIL"
        expected_errs = 3 if "live assistant visibility" in proxy_desc.lower() else 2
        assert len(res["errors"]) == expected_errs

    # Allowlisted live tools (including DataForSEO Search, ChatGPT Scraper, Perplexity API) pass.
    for tool in (
        "DataForSEO",
        "DataForSEO Search",
        "ChatGPT Scraper",
        "chatgpt_scraper",
        "Perplexity API",
        "perplexity_api",
    ):
        assert vad.is_live_assistant_visibility_source("", tool) is True
        ok_payload = {
            "assistant_visibility": {
                "method": tool,
                "visibility_score": "68%",
                "platform_scores": [{"platform": "ChatGPT", "score": "72/100"}],
            }
        }
        assert vad.validate_audit_data(ok_payload)["errors"] == []


def test_fix_kit_placeholder_precision_and_all_shapes() -> None:
    # Separated 00:00 and HTML placeholder attribute without placeholder tokens must pass.
    clean_payload = {
        "fix_kit": [
            {
                "filename": "clean.js",
                "content": (
                    "// Confirm booking details via customer portal.\n"
                    "const out = str.replaceAll('a', 'b');\n"
                    "const open = '00:00';\n"
                    "<input placeholder='Search'>\n"
                ),
            }
        ]
    }
    assert vad.validate_audit_data(clean_payload)["errors"] == []

    # Case-insensitive TO CONFIRM / REPLACE_ and bracketed placeholders are caught.
    for marker_sample in (
        '{"note": "To Confirm: pricing"}',
        '{"id": "replace_with_id"}',
        '{"tel": "[Phone]"}',
        '{"addr": "[Address]"}',
        '{"url": "[URL]"}',
        '{"email": "[Email]"}',
    ):
        res_m = vad.validate_audit_data(
            {"fix_kit": [{"filename": "x.json", "content": marker_sample}]}
        )
        assert res_m["status"] == "FAIL", marker_sample

    # Omitted ready_to_paste (default publishable) and categories[*].findings[*].code_fix must be scanned.
    dirty_shapes = {
        "fix_kit": {
            "rows": [
                {"file": "a.json", "content": '{"name": "TO CONFIRM"}'},
            ]
        },
        "categories": [
            {
                "name": "Schema",
                "findings": [
                    {"title": "Org schema", "code_fix": '{"id": "REPLACE_ORG_ID"}'},
                ],
            }
        ],
    }
    res_dirty = vad.validate_audit_data(dirty_shapes)
    assert res_dirty["status"] == "FAIL"
    assert len(res_dirty["errors"]) == 2

    # ready_to_paste=False skips placeholder failure.
    draft_payload = {
        "fix_kit": [{"filename": "draft.json", "ready_to_paste": False, "content": "TO CONFIRM"}]
    }
    assert vad.validate_audit_data(draft_payload)["errors"] == []


def test_nan_infinity_bounds_and_partial_categories_fail_closed() -> None:
    nan_cat = {
        "summary": {"health_score": float("nan")},
        "categories": [
            {"name": "A", "weight": 0.5, "score": float("inf")},
            {"name": "B", "weight": -0.5, "score": 150},
        ],
    }
    res_nan = vad.validate_audit_data(nan_cat)
    assert res_nan["status"] == "FAIL"
    assert len(res_nan["errors"]) >= 4

    partial_cat = {
        "summary": {"health_score": 80},
        "categories": [
            {"name": "A", "weight": 0.5, "score": 80},
            {"name": "B", "weight": "bad", "score": 80},
        ],
    }
    res_partial = vad.validate_audit_data(partial_cat)
    assert res_partial["status"] == "FAIL"
    assert any("non-numeric weight" in err.lower() for err in res_partial["errors"])


def test_paa_word_boundaries_unavailable_serp_tool_and_crux_ga4_warnings() -> None:
    # Word boundaries: HIPAA and Serpstat must NOT false-positive as PAA/SERP unavailable.
    no_fp = {
        "meta": {"unavailable": ["HIPAA audit", "Serpstat"]},
        "paa_and_questions": {
            "data_source": "DataForSEO SERP API",
            "questions": [{"question": "What is SEO?", "source_type": "live_serp_paa"}],
        },
    }
    assert vad.validate_audit_data(no_fp)["errors"] == []

    # Unavailable DataForSEO paired with fallback PAA source must fail.
    fallback_paa = {
        "meta": {"unavailable": ["DataForSEO"]},
        "paa_and_questions": {
            "source": "fallback",
            "questions": [{"question": "What is SEO?", "source_type": "live_serp_paa"}],
        },
    }
    res_fb = vad.validate_audit_data(fallback_paa)
    assert res_fb["status"] == "FAIL"

    # crux and ga4 API errors trigger missing limitations warning.
    api_warn = vad.validate_audit_data({"crux": {"error": "404"}, "ga4": {"error": "auth"}})
    assert any("crux" in w and "ga4" in w for w in api_warn["warnings"])


def test_tiered_warnings_become_errors_only_in_strict_mode() -> None:
    payload = {
        "meta": {"url": "https://example.com"},
        "psi": {"error": "quota exceeded"},
        "keyword_opportunities": {"items": [{"keyword": "seo audit"}]},
    }
    res_default = vad.validate_audit_data(payload, strict=False)
    assert res_default["status"] == "WARN"
    assert res_default["errors"] == []
    assert len(res_default["warnings"]) == 3

    res_strict = vad.validate_audit_data(payload, strict=True)
    assert res_strict["status"] == "FAIL"
    assert len(res_strict["errors"]) == 3
    assert res_strict["warnings"] == []


def test_cli_exit_codes_for_pass_warn_and_fail(tmp_path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    pass_file = tmp_path / "pass.json"
    pass_file.write_text(json.dumps({"summary": {"health_score": 85}}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["validate_audit_data.py", str(pass_file), "--json"])
    assert vad.main() == 0
    assert json.loads(capsys.readouterr().out)["status"] == "PASS"

    fail_file = tmp_path / "fail.json"
    fail_file.write_text(
        json.dumps({"assistant_visibility": {"visibility_score": 90}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "argv", ["validate_audit_data.py", str(fail_file), "--json"])
    assert vad.main() == 1
    assert json.loads(capsys.readouterr().out)["status"] == "FAIL"


def test_jsonld_security_multi_block_markdown_escaped_and_breakout_cases() -> None:
    # 1. Valid 2-block HTML passes.
    two_block_html = {
        "fix_kit": {
            "files": [
                {
                    "filename": "schema-blocks.html",
                    "content": (
                        '<script type="application/ld+json">{"@type":"Organization"}</script>\n'
                        '<script type="application/ld+json">{"@type":"WebSite"}</script>'
                    ),
                }
            ]
        }
    }
    assert vad.validate_audit_data(two_block_html)["errors"] == []

    # 2. Valid Markdown file with fenced HTML <script type="application/ld+json"> passes.
    md_fenced = {
        "fix_kit": {
            "files": [
                {
                    "filename": "05-copy-and-offsite.md",
                    "content": (
                        "# Copy and Offsite\n\n"
                        "```html\n"
                        '<script type="application/ld+json">{"@type":"Person"}</script>\n'
                        "```\n"
                    ),
                }
            ]
        }
    }
    assert vad.validate_audit_data(md_fenced)["errors"] == []

    # 3. Escaped \u003c/script\u003e inside <script type="application/ld+json"> passes.
    escaped_script = {
        "fix_kit": {
            "files": [
                {
                    "filename": "escaped.html",
                    "content": (
                        '<script type="application/ld+json">'
                        r'{"@type":"Person","name":"\u003c/script\u003e"}'
                        "</script>"
                    ),
                }
            ]
        }
    }
    assert vad.validate_audit_data(escaped_script)["errors"] == []

    # 4. Hostile </script><script>alert(1)</script> fails in both .jsonld and wrapped HTML.
    hostile_json = '{"@type":"Person","name":"</script><script>alert(1)</script>"}'
    for fname, content in (
        ("person.jsonld", hostile_json),
        ("person.html", f'<script type="application/ld+json">{hostile_json}</script>'),
    ):
        res = vad.validate_audit_data(
            {"fix_kit": {"files": [{"filename": fname, "content": content}]}}
        )
        assert res["status"] == "FAIL", fname
        assert any("</script" in err for err in res["errors"]), res["errors"]

    # 5. Hostile <!-- fails in both .jsonld and wrapped HTML.
    hostile_comment = '{"@type":"Person","name":"<!-- injected"}'
    for fname, content in (
        ("comment.jsonld", hostile_comment),
        ("comment.html", f'<script type="application/ld+json">{hostile_comment}</script>'),
    ):
        res = vad.validate_audit_data(
            {"fix_kit": {"files": [{"filename": fname, "content": content}]}}
        )
        assert res["status"] == "FAIL", fname
        assert any("<!--" in err for err in res["errors"]), res["errors"]


def test_csv_formula_security_allows_seo_prose_and_blocks_formulas_and_dde() -> None:
    safe_cells = (
        "-",
        "- Best Guide",
        "+15% Faster CI Tool",
        "-15% bounce rate",
        "-42",
        "+25",
        "@brand | Official Site",
    )
    for cell in safe_cells:
        payload = {
            "fix_kit": {
                "files": [
                    {
                        "filename": "metadata.csv",
                        "content": f'url,value\nhttps://example.com/,"{cell}"\n',
                    }
                ]
            }
        }
        res = vad.validate_audit_data(payload)
        assert res["errors"] == [], f"Unexpected error for safe CSV cell {cell!r}: {res['errors']}"

    hostile_cells = (
        "=HYPERLINK(\"https://evil.example\",\"click\")",
        "=1+1",
        "@SUM(1+1)",
        "+cmd|' /C calc'!A0",
        "-IMPORTXML(\"https://evil.example\",\"//a\")",
        "\t=1+1",
        "\r+2+3",
    )
    for cell in hostile_cells:
        escaped_csv_cell = cell.replace('"', '""')
        payload = {
            "fix_kit": {
                "files": [
                    {
                        "filename": "metadata.csv",
                        "content": f'url,value\nhttps://example.com/,"{escaped_csv_cell}"\n',
                    }
                ]
            }
        }
        res = vad.validate_audit_data(payload)
        assert res["status"] == "FAIL", f"Expected FAIL for hostile CSV cell {cell!r}"


def test_meta_unavailable_disclaimers_and_unmeasured_source_classification() -> None:
    # 1. Disclaimer naming unavailable tools with null numerics passes.
    fallback_null = {
        "meta": {"unavailable": ["GSC", "DataForSEO"]},
        "keyword_opportunities": {
            "data_source": "WebSearch fallback (GSC and DataForSEO unavailable)",
            "items": [
                {
                    "keyword": "technical seo audit",
                    "search_volume": None,
                    "difficulty_score": None,
                    "current_position": None,
                }
            ],
        },
    }
    assert vad.validate_audit_data(fallback_null)["errors"] == []

    # 2. Disclaimer naming GSC with numeric search_volume fails (no allow_measured_override bypass).
    fallback_numeric = {
        "meta": {"unavailable": []},
        "keyword_opportunities": {
            "data_source": "WebSearch fallback (GSC unavailable)",
            "items": [{"keyword": "technical seo audit", "search_volume": 5000}],
        },
    }
    res_num = vad.validate_audit_data(fallback_numeric)
    assert res_num["status"] == "FAIL"
    assert any("search_volume" in err for err in res_num["errors"])

    # 3. Assistant visibility measurement_tool disclaimer naming unavailable tools passes.
    av_disclaimer = {
        "meta": {"unavailable": ["DataForSEO", "Perplexity API"]},
        "assistant_visibility": {
            "measurement_tool": "None (DataForSEO/Perplexity API unavailable)",
            "visibility_score": None,
            "platform_scores": {},
        },
    }
    assert vad.validate_audit_data(av_disclaimer)["errors"] == []

    # 4. Claiming DataForSEO as live keyword source when listed in meta.unavailable fails.
    av_contradiction = {
        "meta": {"unavailable": ["DataForSEO"]},
        "keyword_opportunities": {
            "data_source": "DataForSEO Keyword Overview",
            "items": [{"keyword": "technical seo audit", "search_volume": 1200}],
        },
    }
    res_contra = vad.validate_audit_data(av_contradiction)
    assert res_contra["status"] == "FAIL"
    assert any("unavailable" in err.lower() for err in res_contra["errors"])


def test_v270_blocker_regressions_jsonld_csv_and_honesty_gates() -> None:
    # 1. JSON-LD breakout with a space after </script> must FAIL.
    res_space_xss = vad.validate_audit_data(
        {
            "fix_kit": {
                "files": [
                    {
                        "filename": "x.html",
                        "content": '<script type="application/ld+json">{"@type":"Person","name":"</script> <img src=x onerror=1>"}',
                    }
                ]
            }
        }
    )
    assert res_space_xss["status"] == "FAIL"

    # 2. CSV leading space, leading newline, and cell-reference arithmetic must FAIL.
    for cell in (" =1+1", "\n=1+1", "+A1+B1", "-B2*3"):
        res_csv = vad.validate_audit_data(
            {
                "fix_kit": {
                    "files": [
                        {
                            "filename": "meta.csv",
                            "content": f'url,value\nhttps://example.com/,"{cell}"\n',
                        }
                    ]
                }
            }
        )
        assert res_csv["status"] == "FAIL", f"Expected FAIL for CSV cell {cell!r}"

    # 3. Missing keyword_opportunities.data_source with numeric metrics must FAIL even in default mode.
    res_unlabeled = vad.validate_audit_data(
        {
            "meta": {"unavailable": ["GSC", "DataForSEO"]},
            "keyword_opportunities": {
                "items": [{"keyword": "seo audit", "search_volume": 14500, "current_position": 3}]
            },
        },
        strict=False,
    )
    assert res_unlabeled["status"] == "FAIL"

    # 4. Truthful hybrid measured source "GSC (DataForSEO unavailable)" must NOT false-fail.
    res_gsc = vad.validate_audit_data(
        {
            "meta": {"unavailable": ["DataForSEO"]},
            "keyword_opportunities": {
                "data_source": "GSC (DataForSEO unavailable)",
                "items": [{"keyword": "seo audit", "search_volume": 1200, "current_position": 4}],
            },
        },
        strict=False,
    )
    assert res_gsc["errors"] == [], res_gsc["errors"]

    # 5. Mislabeled "Live Assistant Visibility Snapshot" without allowlisted live scraper must FAIL.
    res_av = vad.validate_audit_data(
        {
            "meta": {"data_sources": ["WebSearch"], "unavailable": ["DataForSEO", "Perplexity API", "ChatGPT Scraper"]},
            "assistant_visibility": {
                "method": "Live Assistant Visibility Snapshot",
                "queries": [{"query": "best seo tool", "appeared": True, "domain_cited": False}],
            },
        },
        strict=False,
    )
    assert res_av["status"] == "FAIL"

    # 6. Non-list categories dict must FAIL instead of silently skipping weighted score math.
    res_cat_dict = vad.validate_audit_data(
        {"summary": {"health_score": 95}, "categories": {"technical": {"score": 10, "weight": 100}}},
        strict=False,
    )
    assert res_cat_dict["status"] == "FAIL"

    # 7. CSV NUL byte (csv.Error) and parenthesized/quoted +/-/@ formulas must FAIL closed.
    for hostile_csv in (
        'a,b\n\x00=CMD|" /C calc"!A0,1\n',
        'url,val\nhttps://example.com/,"+(HYPERLINK(""https://evil.example"",""Click""))"\n',
        'url,val\nhttps://example.com/,"-(WEBSERVICE(""https://evil.example""))"\n',
        'url,val\nhttps://example.com/,"+""""&HYPERLINK(""https://evil.example"",""Click"")"\n',
        'url,val\nhttps://example.com/,"@(""x"")"\n',
    ):
        res_csv = vad.validate_audit_data(
            {"fix_kit": {"files": [{"filename": "fixes/04.csv", "content": hostile_csv}]}},
            strict=False,
        )
        assert res_csv["status"] == "FAIL", f"Expected FAIL for CSV {hostile_csv!r}"


def test_category_aliases_cannot_consume_two_weights():
    categories = [{"name": n, "weight": 50, "score": 80} for n in ("Schema", "Structured Data")]
    result = vad.validate_audit_data({"categories": categories, "summary": {"health_score": 80}})
    assert any("duplicate" in error.lower() and "Schema" in error for error in result["errors"])


@pytest.mark.parametrize("score, coverage", [(80, 101), (None, -1)])
def test_coverage_cannot_cross_percentage_bounds_even_with_rounding(score, coverage):
    result = vad.validate_audit_data({
        "categories": [{"name": "Custom", "weight": 100, "score": score}],
        "summary": {"health_score": score, "score_coverage_pct": coverage},
    })
    assert any("score_coverage_pct" in error for error in result["errors"])


def test_full_category_score_and_coverage_are_valid():
    result = vad.validate_audit_data({
        "categories": [{"name": "Custom", "weight": 100, "score": 100}],
        "summary": {"health_score": 100, "score_coverage_pct": 100},
    })
    assert result["errors"] == []
