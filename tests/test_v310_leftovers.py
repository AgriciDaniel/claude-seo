"""The last open points of the 3.1.0 list: broken input files and small misreadings."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import drift_compare  # noqa: E402
import page_checks  # noqa: E402
import render_page  # noqa: E402

URL = "https://example.com/news/roast"
ARTICLE = '<meta property="og:type" content="article">'


@pytest.mark.parametrize(("args", "text", "code"), [
    (["dataforseo_normalize.py", "FILE"], '{"tasks":[{"status_code":20000,"result":[{"items":[null]}]}]}', 1),
    (["dataforseo_normalize.py", "FILE"], '{"tasks":[null]}', 1),
    (["dataforseo_normalize.py", "FILE"], '{"tasks":[{"status_code":20000,"result":["x"]}]}', 1),
    (["dataforseo_normalize.py", "FILE"], '["x"]', 1),
    (["metadata_template.py", "--pairs-file", "FILE", "--json"], '{"pages":[null]}', 2),
    (["metadata_template.py", "--pairs-file", "FILE"], '{"pages":7}', 2),
    (["metadata_template.py", "--pairs-file", "FILE"], "{broken", 2),
    (["lighthouse_agentic.py", "--from-json", "FILE", "--json"], '{"categories":{},"configSettings":"mobile"}', 1),
    (["lighthouse_agentic.py", "--from-json", "FILE", "--json"], '{"categories":{},"environment":["x"]}', 1),
    (["dataforseo_normalize.py", "FILE"], '{"tasks":[{"status_code":20000,"result":[{"items":{"title":"Coffee"}}]}]}', 1),
    (["metadata_template.py", "--pairs-file", "FILE"], '[{"title":2026,"description":"Year in review"}]', 2),
    (["lighthouse_agentic.py", "--from-json", "FILE", "--json"], '{"categories":{"agentic-browsing":{"auditRefs":'
     '[{"id":"llms-txt"}]}},"audits":{"llms-txt":{"score":0,"details":{"items":null}}}}', 0),
])
def test_a_broken_file_gives_a_message_and_no_traceback(tmp_path, args, text, code):
    path = tmp_path / "in.json"
    path.write_text(text, encoding="utf-8")
    script, *rest = [str(path) if arg == "FILE" else arg for arg in args]
    result = subprocess.run([sys.executable, str(ROOT / "scripts" / script), *rest],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == code, result.stderr
    assert "Traceback" not in result.stderr
    assert result.stderr.strip() or result.stdout.strip()


def test_a_canonical_inside_a_template_is_not_a_change():
    page = '<template><title>x</title><link rel="canonical" href="/x"></template>'
    assert render_page.js_gap("", page)["diff"]["canonical_changed"] is False


@pytest.mark.parametrize(("new", "worse"), [(0.42, False), (0.43, True)])
def test_exactly_twenty_percent_is_not_a_regression(new, worse):
    def field(value):
        return {"field_metrics": {"url_cumulative_layout_shift": {"p75": value}}}

    result = drift_compare.rule_11_cwv_regressed({"cwv_json": json.dumps(field(0.35))}, field(new))
    assert result["triggered"] is worse


def _preview(head, headers=None, body="x"):
    result = page_checks.run_checks(f"<html><head>{head}</head><body>{body}</body></html>", URL, headers or {})
    return next((f for f in result["findings"] if f["id"] == "image-preview-not-large"), None)


@pytest.mark.parametrize("head", [
    ARTICLE,
    ARTICLE + '<meta name="robots" content="index, max-image-preview:standard">',
    ARTICLE + '<meta name="robots" content="max-image-preview:large"><meta name="googlebot" content="max-image-preview:none">',
    ARTICLE + '<meta name="robots" content="otherbot: max-image-preview:large">',
])
def test_an_article_without_large_previews_is_named(head):
    found = _preview(head)
    assert found and found["severity"] == "Low"


@pytest.mark.parametrize(("head", "headers"), [
    ("", {}),
    ('<meta property="og:type" content="website">', {}),
    (ARTICLE + '<meta name="robots" content="max-snippet:-1, max-image-preview: large">', {}),
    (ARTICLE, {"X-Robots-Tag": "max-image-preview:large"}),
    (ARTICLE + '<meta name="robots" content="noindex">', {}),
])
def test_other_pages_and_allowed_previews_are_quiet(head, headers):
    assert _preview(head, headers) is None


def test_a_permission_inside_a_template_does_not_count():
    body = '<template><meta name="robots" content="max-image-preview:large"></template>'
    assert _preview(ARTICLE, body=body)


def test_without_headers_the_preview_check_is_open_not_failed():
    page = f"<html><head>{ARTICLE}</head><body>x</body></html>"
    result = page_checks.run_checks(page, URL, None)
    assert "image-preview-not-large" in {row["id"] for row in result["not_checked"]}
    assert "image-preview-not-large" not in {f["id"] for f in result["findings"]}
    strict = page.replace(ARTICLE, ARTICLE + '<meta name="robots" content="max-image-preview:none">')
    assert "image-preview-not-large" in {f["id"] for f in page_checks.run_checks(strict, URL, None)["findings"]}
