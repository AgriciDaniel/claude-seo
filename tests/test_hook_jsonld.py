"""Standalone .jsonld and TO CONFIRM placeholder regressions for the schema hook."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "hooks" / "validate-schema.py"
RUNNER = ROOT / "hooks" / "run-python-hook.js"

VALID_JSONLD = json.dumps(
    {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": "Example Studio",
        "url": "https://example.com/",
    },
    indent=2,
)


def _run_hook(target: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(HOOK), str(target)],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )


def test_valid_jsonld_file_exits_zero(tmp_path: Path) -> None:
    target = tmp_path / "01-organization-schema.jsonld"
    target.write_text(VALID_JSONLD, encoding="utf-8")
    result = _run_hook(target)
    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""


def test_jsonld_with_to_confirm_exits_two_with_placeholder_error(tmp_path: Path) -> None:
    payload = {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": "Example App",
        "offers": {"@type": "Offer", "price": "TO CONFIRM"},
    }
    target = tmp_path / "02-software-schema.jsonld"
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    result = _run_hook(target)
    assert result.returncode == 2
    assert "placeholder" in result.stderr.lower()
    assert "TO CONFIRM" in result.stderr
    assert result.stdout == ""


def test_html_script_with_to_confirm_exits_two(tmp_path: Path) -> None:
    html = (
        '<html><head><script type="application/ld+json">'
        '{"@context":"https://schema.org","@type":"Organization","foundingDate":"TO CONFIRM"}'
        "</script></head><body></body></html>"
    )
    target = tmp_path / "page.html"
    target.write_text(html, encoding="utf-8")
    result = _run_hook(target)
    assert result.returncode == 2
    assert "placeholder" in result.stderr.lower()
    assert "TO CONFIRM" in result.stderr


def test_jsonld_with_normal_lowercase_to_confirm_phrase_is_allowed(tmp_path: Path) -> None:
    payload = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": "Example Clinic",
        "description": "Call our front desk to confirm your appointment time.",
    }
    target = tmp_path / "clinic.jsonld"
    target.write_text(json.dumps(payload), encoding="utf-8")
    result = _run_hook(target)
    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""


def test_jsonld_with_deprecated_howto_exits_two(tmp_path: Path) -> None:
    payload = {
        "@context": "https://schema.org",
        "@type": "HowTo",
        "name": "How to roast beans",
    }
    target = tmp_path / "howto.jsonld"
    target.write_text(json.dumps(payload), encoding="utf-8")
    result = _run_hook(target)
    assert result.returncode == 2
    assert "HowTo" in result.stderr
    assert "deprecated" in result.stderr.lower()
    assert result.stdout == ""


def test_jsonld_with_invalid_json_exits_two(tmp_path: Path) -> None:
    target = tmp_path / "broken.jsonld"
    target.write_text('{"@context": "https://schema.org", ', encoding="utf-8")
    result = _run_hook(target)
    assert result.returncode == 2
    assert "Invalid JSON" in result.stderr
    assert result.stdout == ""


def test_run_python_hook_js_does_not_skip_jsonld(tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")

    bad = tmp_path / "01-schema.jsonld"
    bad.write_text(
        json.dumps(
            {
                "@context": "https://schema.org",
                "@type": "Organization",
                "name": "TO CONFIRM",
            }
        ),
        encoding="utf-8",
    )
    res_bad = subprocess.run(
        [node, str(RUNNER), str(HOOK), str(bad)],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    assert res_bad.returncode == 2
    assert "TO CONFIRM" in res_bad.stderr

    good = tmp_path / "valid.jsonld"
    good.write_text(VALID_JSONLD, encoding="utf-8")
    res_good = subprocess.run(
        [node, str(RUNNER), str(HOOK), str(good)],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    assert res_good.returncode == 0
    assert res_good.stdout == ""
    assert res_good.stderr == ""


def test_jsonld_with_utf8_bom_validates_cleanly(tmp_path: Path) -> None:
    target = tmp_path / "bom.jsonld"
    target.write_text(VALID_JSONLD, encoding="utf-8-sig")
    result = _run_hook(target)
    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""


def test_jsonld_with_alphanumeric_replace_placeholder_exits_two(tmp_path: Path) -> None:
    payload = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": "Example Studio",
        "url": "https://example.com/REPLACE_URL_2",
    }
    target = tmp_path / "replace_alnum.jsonld"
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    result = _run_hook(target)
    assert result.returncode == 2
    assert "placeholder" in result.stderr.lower()
    assert "REPLACE_URL_2" in result.stderr


def test_jsonld_rejects_nan_constant(tmp_path: Path) -> None:
    target = tmp_path / "nan.jsonld"
    target.write_text(
        '{"@context": "https://schema.org", "@type": "Product", "name": "Widget", "price": NaN}',
        encoding="utf-8",
    )
    result = _run_hook(target)
    assert result.returncode == 2
    assert "Invalid JSON" in result.stderr
    assert result.stdout == ""


def test_empty_jsonld_emits_warning(tmp_path: Path) -> None:
    target = tmp_path / "empty.jsonld"
    target.write_text("   \n", encoding="utf-8")
    result = _run_hook(target)
    assert result.returncode == 0
    out = json.loads(result.stdout)
    assert "Empty .jsonld file" in out["hookSpecificOutput"]["additionalContext"]


def test_empty_top_level_array_and_empty_graph_emit_warnings(tmp_path: Path) -> None:
    empty_arr = tmp_path / "arr.jsonld"
    empty_arr.write_text("[]", encoding="utf-8")
    res_arr = _run_hook(empty_arr)
    assert res_arr.returncode == 0
    out_arr = json.loads(res_arr.stdout)
    assert "Empty JSON-LD array" in out_arr["hookSpecificOutput"]["additionalContext"]

    empty_graph = tmp_path / "graph.jsonld"
    empty_graph.write_text(
        json.dumps({"@context": "https://schema.org", "@graph": []}),
        encoding="utf-8",
    )
    res_graph = _run_hook(empty_graph)
    assert res_graph.returncode == 0
    out_graph = json.loads(res_graph.stdout)
    assert "@graph is empty" in out_graph["hookSpecificOutput"]["additionalContext"]


def test_non_dict_stdin_json_does_not_crash() -> None:
    for payload in ("[]", '"not-a-dict"', "123", '{"tool_input": ["not-a-dict"]}'):
        result = subprocess.run(
            [sys.executable, str(HOOK)],
            input=payload,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
        assert result.returncode == 0
        assert result.stderr == ""


def test_malformed_jsonld_with_to_confirm_exits_two(tmp_path: Path) -> None:
    target = tmp_path / "malformed_placeholder.jsonld"
    target.write_text(
        '{"@context": "https://schema.org", "@type": "Organization", "name": "TO CONFIRM", ',
        encoding="utf-8",
    )
    result = _run_hook(target)
    assert result.returncode == 2
    assert "placeholder" in result.stderr.lower()
    assert "TO CONFIRM" in result.stderr
    assert "Invalid JSON" in result.stderr
    assert result.stdout == ""


def test_jsonld_script_tag_breakout_payloads_exit_two(tmp_path: Path) -> None:
    payloads = [
        ("breakout.jsonld", '{"@context":"https://schema.org","@type":"Organization","name":"Foo</script><script>alert(1)</script>"}'),
        ("breakout_slash.jsonld", '{"@context":"https://schema.org","@type":"Organization","name":"Foo</script/>"}'),
        ("breakout_comment.jsonld", '{"@context":"https://schema.org","@type":"Organization","name":"Foo<!--comment"}'),
        ("breakout_upper.jsonld", '{"@context":"https://schema.org","@type":"Organization","name":"Foo</SCRIPT>"}'),
    ]
    for filename, content in payloads:
        target = tmp_path / filename
        target.write_text(content, encoding="utf-8")
        result = _run_hook(target)
        assert result.returncode == 2, f"{filename} should block with exit 2"
        assert "unsafe html sequence" in result.stderr.lower()
        assert result.stdout == ""


def test_html_script_tag_breakout_and_html5_close_tags_exit_two(tmp_path: Path) -> None:
    cases = [
        (
            "xss.html",
            '<html><head><script type="application/ld+json">'
            '{"@context":"https://schema.org","@type":"Organization","name":"Foo</script><script>alert(1)</script>"}'
            "</script></head></html>",
        ),
        (
            "html5_slash_close.html",
            '<html><head><script type="application/ld+json">'
            '{"@context":"https://schema.org","@type":"HowTo","name":"Roast"}'
            "</script/></head></html>",
        ),
        (
            "html5_tab_close.html",
            '<html><head><script type="application/ld+json">'
            '{"@context":"https://schema.org","@type":"HowTo","name":"Roast"}'
            "</script\t></head></html>",
        ),
        (
            "html_comment_open.html",
            '<html><head><script type="application/ld+json">'
            '{"@context":"https://schema.org","@type":"Organization","name":"Foo<!--bar"}'
            "</script></head></html>",
        ),
    ]
    for filename, html in cases:
        target = tmp_path / filename
        target.write_text(html, encoding="utf-8")
        result = _run_hook(target)
        assert result.returncode == 2, f"{filename} should exit 2, got {result.returncode}"
        assert result.stdout == ""
