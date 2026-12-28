"""Regressions in merchant data, CrUX, product CSV, drafts, reports and the schema hook."""
from __future__ import annotations

import runpy
import sys
import time
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import content_humanize  # noqa: E402
import crux_history  # noqa: E402
import dataforseo_normalize as normalize  # noqa: E402
import google_report  # noqa: E402
import product_matrix  # noqa: E402

validate_jsonld = runpy.run_path(str(ROOT / "hooks" / "validate-schema.py"))["validate_jsonld"]


# --- merchant availability ---------------------------------------------------


@pytest.mark.parametrize("label", [
    "In stock on Amazon", "In stock by the counter", "In stock in 3 stores", "In stock in 3-5 stores",
    "In stock on 3 shelves", "In stock next to the till", "Back in stock on Amazon", "in_stock_on_amazon",
    "In stock on Marketplace", "In stock in 2000 stores",
])
def test_a_place_after_in_stock_is_not_a_date(label):
    assert normalize._normalize_availability(label) == "in_stock"


@pytest.mark.parametrize("label", [
    "In stock on May 5", "In stock on 5 May", "In stock on the 5th", "In stock on: Jan. 3", "In stock by Friday",
    "In stock by the end of May", "In stock by mid-March", "In stock on 2027-01-05", "In stock on 05/01/2027",
    "In stock by Q2", "In stock by next week", "Back in stock by Christmas", "In stock by 5pm",
    "In stock in 3 days", "In stock in 3-5 days", "In stock in 3\u20135 business days", "In stock in 2 to 3 weeks",
    "In stock in 48h", "In stock in 1 month", "In stock in 2027", "In stock next week", "in_stock_on_may_5",
])
def test_a_date_or_delay_after_in_stock_is_not_stock_now(label):
    # All but "48h" pass before the repair as well: they keep it from going too far.
    assert normalize._normalize_availability(label) == "unknown"


# --- merchant prices ---------------------------------------------------------


@pytest.mark.parametrize(("raw", "price"), [
    ("1,23,456.00", 123456.0), ("1,29,999", 129999.0), ("1,23,45,678.50", 12345678.5),
])
def test_indian_digit_groups_are_a_price(raw, price):
    row = normalize.normalize_merchant([{"price": raw, "currency": "INR"}])[0]
    assert (row["price"], row["currency"]) == (price, "INR")


@pytest.mark.parametrize("raw", ["1,23,4567", "123,45,678", "1,2,345", "12,3456"])
def test_other_comma_groups_are_still_no_price(raw):
    assert normalize._price_parts(raw) == (None, None)


@pytest.mark.parametrize("raw", ["Buy 2", "2 pcs", "$2 pcs", "Top 3", "2 cup"])
def test_a_quantity_is_not_a_price(raw):
    row = normalize.normalize_merchant([{"price": raw}])[0]
    assert (row["price"], row["currency"]) == (None, "USD")


@pytest.mark.parametrize(("raw", "price", "currency"), [
    ("TRY 199", 199.0, "TRY"), ("eur 19,99", 19.99, "EUR"), ("$19.99 CAD", 19.99, "CAD"), ("5 \u00a3", 5.0, "GBP"),
])
def test_known_currency_markers_still_count(raw, price, currency):
    row = normalize.normalize_merchant([{"price": raw}])[0]
    assert (row["price"], row["currency"]) == (price, currency)


# --- CrUX history ------------------------------------------------------------


@pytest.mark.parametrize("metric", ["cumulative_layout_shift", "largest_contentful_paint"])
@pytest.mark.parametrize("flag", [False, True])
def test_a_boolean_in_crux_data_is_a_gap(monkeypatch, metric, flag):
    response = Mock(status_code=200)
    response.json.return_value = {"record": {"metrics": {metric: {
        "percentilesTimeseries": {"p75s": ["0.10"] * 7 + [flag]},
        "histogramTimeseries": [{"densities": [0.5, flag]}] * 3,
    }}}}
    monkeypatch.setattr(crux_history.requests, "post", lambda *_a, **_k: response)
    data = crux_history.query_history("https://example.com", "fixture")["metrics"][metric]
    assert data["p75_values"] == [0.1] * 7 + [None]
    assert data["latest_p75"] is None
    for key in ("good_percentages", "needs_improvement_percentages", "poor_percentages"):
        assert data[key] == [50.0, None]


# --- product CSV -------------------------------------------------------------


def _csv(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


@pytest.mark.parametrize(("text", "where"), [
    ('name,desc,price\nA,"24" monitor",100 EUR\nB,ok,200 EUR\n', "line 2:"),
    # A quoted line break and a blank line count: the number is the one an editor shows.
    ('name,desc,price\nZ,"a\nb",1\n\nA,"24" monitor",100 EUR\n', "line 5:"),
    # A quote that is never closed is noticed at the end; the message starts where its row does.
    ('name,desc,price\nA,"24 monitor,100 EUR\nB,ok,200 EUR\nC,ok,1\n', "lines 2 to 4:"),
    ('name,"de"sc,price\nA,ok,100 EUR\n', "line 1:"),
])
def test_a_broken_quote_in_a_csv_names_its_line(tmp_path, text, where):
    with pytest.raises(product_matrix.InputError) as caught:
        product_matrix.build_matrix([_csv(tmp_path, "a.csv", text)])
    assert where in str(caught.value)


@pytest.mark.parametrize("reverse", [False, True])
def test_an_empty_price_column_keeps_the_currency_of_the_only_price(tmp_path, reverse):
    paths = [_csv(tmp_path, "a.csv", "Name,Price (EUR)\nA,39.990\n"),
             _csv(tmp_path, "b.csv", "Name,Price (USD)\nB,\nC,n/a\n")]
    matrix = product_matrix.build_matrix(paths[::-1] if reverse else paths)
    assert [c["label"] for c in matrix["columns"]] == ["Price (EUR)"]
    assert "USD" not in product_matrix.render_markdown(matrix)


def test_an_empty_price_column_in_the_same_file_does_not_count(tmp_path):
    path = _csv(tmp_path, "a.csv", "Name,Price (EUR),Price (USD)\nA,39.990,\n")
    assert product_matrix.build_matrix([path])["columns"][0]["label"] == "Price (EUR)"


def test_two_filled_currencies_still_share_no_label(tmp_path):
    # Passes before the repair as well.
    paths = [_csv(tmp_path, "a.csv", "Name,Price (EUR)\nA,39.990\n"),
             _csv(tmp_path, "b.csv", "Name,Price (USD)\nB,49.990\n")]
    assert product_matrix.build_matrix(paths)["columns"][0]["label"] == "Price"


# --- drafts ------------------------------------------------------------------

PHRASE = "We grow by leveraging data."


@pytest.mark.parametrize("draft", [
    "<article>\n\n      <p>%s</p>\n</article>\n",
    "<article>\r\n\r\n      <p>%s</p>\r\n</article>\r\n",
    "<!-- draft -->\n<!DOCTYPE html>\n<html>\n<body>\n\n    <p>\n\n        %s\n    </p>\n</body>\n</html>\n",
    "<style>\n\nbody { margin: 0 }\n</style>\n<div>\n\n\t<p>%s</p>\n</div>\n",
    "---\ntitle: Data\n---\n\n<article>\n\n      <p>%s</p>\n</article>\n",
])
def test_indented_html_is_cleaned(draft):
    result = content_humanize.humanize(draft % PHRASE)
    assert result["cleaned"] == draft % "We grow by using data."


@pytest.mark.parametrize("draft", [
    "Example:\n\n    <p>%s</p>\n",
    "<h1 align='center'>Tool</h1>\n\nInstall:\n\n    %s\n",
    "<h1>Tool</h1>\nInstall:\n\n    %s\n",
    "<a id='top'></a>\n## Install\n\n    %s\n",
    "<details>\n<summary>More</summary>\n\nRun:\n\n    %s\n\n</details>\n",
    "<!-- note -->\n# Install\n\n    %s\n",
    "---\ntitle: Data\n---\n# Install\n\n    <b>%s</b>\n",
])
def test_indented_markdown_code_stays_as_written(draft):
    # Passes before the repair as well.
    text = draft % PHRASE
    result = content_humanize.humanize(text)
    assert result["cleaned"] == text and result["change_count"] == 0


# --- indexation report -------------------------------------------------------


def _section(html, start, end):
    return html[html.index(f"{start}</h2>"):html.index(f"{end}</h2>")]


def _indexation_html(tmp_path, monkeypatch, data):
    monkeypatch.setattr(google_report, "chart_index_status", lambda *_: "")
    result = google_report.generate_report(
        "indexation", data, "example.com", tmp_path, output_format="html", skip_validation=True)
    return Path(result["files"][0]).read_text(encoding="utf-8")


AUDIT = {
    "summary": {"health_score": 71, "business_type": "Bakery", "top_findings": ["Slow oven page"]},
    "categories": [{"name": "Technical SEO", "score": 60, "weight": 22, "findings": []}],
    "gsc": {"totals": {"clicks": 1234, "impressions": 9000}, "quick_wins": [{"query": "bread"}]},
}
INSPECTION = {"total": 3, "summary": {"pass": 1, "fail": 2}, "results": [
    {"url": "https://example.com/", "verdict": "PASS", "index_status": {"coverage_state": "Indexed"}}]}


@pytest.mark.parametrize("inspection", [INSPECTION, None])
def test_indexation_report_keeps_the_audit_summary_and_recommendations(tmp_path, monkeypatch, inspection):
    html = _indexation_html(tmp_path, monkeypatch, {**AUDIT, "inspection": inspection})
    summary = _section(html, "1. Executive Summary", "2. Indexation Status")
    for text in ("71/100", "Bakery", "Slow oven page", "1,234", "Technical SEO"):
        assert text in summary
    advice = html[html.index("3. Recommendations</h2>"):]
    assert "Optimize 1 Quick-Win Queries" in advice
    assert ("Resolve 2 Non-Indexed" in advice) is bool(inspection)


def test_raw_inspection_output_is_not_read_as_an_audit(tmp_path, monkeypatch):
    # Passes before the repair as well: verdict counts are not an audit summary.
    html = _indexation_html(tmp_path, monkeypatch, INSPECTION)
    assert "comprehensive SEO audit" not in _section(html, "1. Executive Summary", "2. Indexation Status")
    assert "Resolve 2 Non-Indexed" in html


# --- schema hook -------------------------------------------------------------

BROKEN = '<script type="application/ld+json">{broken}</script>'


@pytest.mark.parametrize("before", [
    "<textarea>Start a comment with <!--</textarea>",
    '<TEXTAREA rows="2"\nclass="x">a < b, <b>, <!-- </TEXTAREA >',
    "<title>How to use <!-- in HTML</title>",
    "<style>/* <!-- */</style>",
    '<textarea placeholder="Start with <!--"></textarea>',
])
def test_comment_opener_in_a_text_element_hides_nothing(before):
    assert any("Invalid JSON" in error for error in validate_jsonld(before + BROKEN, "page.html"))


@pytest.mark.parametrize("html", [
    f"<!-- {BROKEN} -->",
    f"<!-- {BROKEN}",
    f"<!-- <textarea> {BROKEN} --><textarea></textarea>",
    f"<textarea></textarea><!-- {BROKEN} -->",
    f"<textarea><!-- {BROKEN} --></textarea>",
])
def test_comments_still_hide_what_is_in_them(html):
    # Passes before the repair as well.
    assert validate_jsonld(html, "page.html") == []


def test_self_closing_textarea_does_not_hide_jsonld():
    # Passes before the repair as well: JSX closes a textarea without an end tag.
    block = BROKEN.replace("{broken}", '{"@type": broken}')
    page = f"<textarea onChange={{() => save()}} />{block}<textarea>x</textarea>"
    assert any("Invalid JSON" in error for error in validate_jsonld(page, "Page.tsx"))


@pytest.mark.parametrize("filler", [
    "<textarea>" * 30000,
    "<textarea " * 30000,
    "<textarea><title><style>" * 10000,
    "<textarea>" + "<" * 300000,
    "<textarea><!--</textarea>" * 15000,
    "<style>" + "a > b { color: red }\n" * 60000 + "</style>",
    "<p class=\"a\">it's text</p>\n" * 40000,
])
def test_hook_stays_fast_on_large_and_malformed_pages(filler):
    # Linear work takes well under 0.1 s here; a scan per tag takes minutes.
    started = time.monotonic()
    assert validate_jsonld(BROKEN + filler, "page.html")
    assert time.monotonic() - started < 5
