"""Points that the second pair of readers found in the 3.1.0 repairs."""

import sys
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import agentic_check  # noqa: E402
import content_humanize  # noqa: E402
import crawl_site  # noqa: E402
import dataforseo_normalize as normalize  # noqa: E402
import google_report  # noqa: E402
import product_matrix  # noqa: E402

CODE = 'print("We grow by leveraging data.")'


@pytest.mark.parametrize("draft", [
    "<https://example.com>\n\n    %s\n",
    "<h2>Example</h2>\n\n    %s\n",
    "    <p>%s</p>\n",
])
def test_code_after_a_tag_or_an_address_stays_as_written(draft):
    text = draft % CODE
    assert content_humanize.humanize(text)["cleaned"] == text


def _matrix(tmp_path, *texts):
    paths = []
    for i, text in enumerate(texts):
        path = tmp_path / f"{i}.csv"
        path.write_text(text, encoding="utf-8")
        paths.append(str(path))
    return product_matrix.column_header(product_matrix.build_matrix(paths)["columns"][0])


@pytest.mark.parametrize("bare", ["49", "49.990"])
def test_a_price_without_a_currency_gets_none_from_another_file(tmp_path, bare):
    assert _matrix(tmp_path, "Name,Price (EUR)\nA,39.990\n", f"Name,Price\nB,{bare}\n") == "Price"


def test_a_currency_column_agrees_with_the_header_of_another_file(tmp_path):
    label = _matrix(tmp_path, "Name,Price (EUR)\nA,39.990\n", "Name,Price,Currency\nB,49,EUR\n")
    assert label == "Price (EUR)"


@pytest.mark.parametrize("label", [
    "Back in stock in 2 more days", "In stock in about 3 weeks", "In stock by end of day tomorrow",
    "In stock by end of day", "Back in stock on 01/2027",
])
def test_later_stock_is_not_stock_now(label):
    assert normalize._normalize_availability(label) == "unknown"


@pytest.mark.parametrize(("raw", "currency"), [("199.50 try", "TRY"), ("199.50 pen", "PEN")])
def test_a_marker_that_is_also_a_word_counts_when_the_currency_is_given(raw, currency):
    row = normalize.normalize_merchant([{"price": raw, "currency": currency}])[0]
    assert (row["price"], row["currency"]) == (199.5, currency)
    assert normalize.normalize_merchant([{"price": raw}])[0]["price"] is None


def test_a_malformed_script_address_does_not_stop_the_agent_check(monkeypatch):
    page = BeautifulSoup('<script src="https://[broken/a.js"></script><script src="/b.js"></script>', "html.parser")
    seen = []

    def fetch(url, **_kwargs):
        seen.append(url)
        return {"status": 200, "text": ""}

    monkeypatch.setattr(agentic_check, "fetch", fetch)
    agentic_check._webmcp_markup(page, "https://example.com/", {})
    assert seen == ["https://example.com/b.js"]


def test_the_crawl_summary_names_a_robots_file_that_failed(monkeypatch, capsys):
    result = crawl_site.crawl_site("https://example.com/", include_sitemap=False, fetcher=lambda url: {
        "status": 503 if "www." in url else 404 if url.endswith("robots.txt") else 200,
        "headers": {"content-type": "text/html"}, "body": b'<title>t</title><a href="https://www.example.com/x">x</a>'})
    assert result["meta"]["crawl_complete"] is False and not result["meta"]["truncated"]
    monkeypatch.setattr(crawl_site, "crawl_site", lambda *a, **k: result)
    monkeypatch.setattr(sys, "argv", ["crawl_site.py", "https://example.com/"])
    assert crawl_site.main() == 0
    out = capsys.readouterr().out
    assert "PARTIAL CRAWL" in out and "www.example.com" in out


def test_an_audit_without_inspections_does_not_report_zero_indexed_pages(tmp_path):
    audit = {"summary": {"health_score": 71}, "categories": [{"name": "Technical SEO", "score": 60, "weight": 22}]}
    result = google_report.generate_report("indexation", audit, "example.com", tmp_path, output_format="html",
                                           skip_validation=True)
    html = Path(result["files"][0]).read_text(encoding="utf-8")
    assert "71/100" in html and "Not Indexed" not in html


def test_mixed_currencies_stay_with_their_cells(tmp_path):
    paths = []
    for i, text in enumerate(("Name,Price (EUR)\nA,39.990\n", "Name,Price\nB,49\n")):
        (tmp_path / f"{i}.csv").write_text(text, encoding="utf-8")
        paths.append(str(tmp_path / f"{i}.csv"))
    matrix = product_matrix.build_matrix(paths)
    first, second = (p["cells"]["price"] for p in matrix["products"])
    assert product_matrix.cell_text(first, matrix["columns"][0]) == "39.990 EUR"
    assert (first["value"], first["unit"]) == ("39.990", "EUR")
    assert (second["value"], second["unit"]) == (49, None)
