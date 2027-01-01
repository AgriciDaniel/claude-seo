"""Offline regressions for the core scripts, reports, Banana and shell installers."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import content_humanize
import content_quality
import gbp_deprecation_lint
import google_properties
import google_report as report
import iptc_ai_label as iptc
import metadata_template
import product_matrix as matrix
import profile_paths
import runtime
import schema_ecommerce_validate
import seo_updates
import url_safety

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
BANANA = ROOT / "extensions" / "banana" / "scripts"


def _write(path, text):
    path.write_text(text, encoding="utf-8", newline="")  # the same bytes on Windows
    return str(path)


def _product(tmp_path, **properties):
    raw = {"@type": "Product", "name": "Bag", **properties}
    result = matrix.build_matrix([_write(tmp_path / "bag.json", json.dumps(raw))])
    return result, matrix.build_jsonld(result)[0]["itemListElement"][0]["item"]


@pytest.mark.parametrize("reverse", [False, True])
def test_m1_header_units_belong_to_each_file(tmp_path, reverse):
    inputs = [
        _write(tmp_path / "a.csv", "Name,Price (USD),Weight (kg)\nA,9,3\n"),
        _write(tmp_path / "b.csv", "Name,Price (EUR),Weight (lb)\nB,8,5\n"),
        _write(tmp_path / "c.csv", "Name,Price,Weight\nC,7,4\n"),
    ]
    result = matrix.build_matrix(inputs[::-1] if reverse else inputs)
    cells = {p["name"]: p["cells"] for p in result["products"]}
    items = {row["item"]["name"]: row["item"] for row in matrix.build_jsonld(result)[0]["itemListElement"]}
    html = matrix.render_html(result)
    markdown = matrix.render_markdown(result)
    for name, currency, weight in [("A", "USD", "kg"), ("B", "EUR", "lb"), ("C", None, None)]:
        assert cells[name]["price"]["unit"] == currency
        assert cells[name]["weight"]["unit"] == weight
        assert items[name].get("offers", {}).get("priceCurrency") == currency
    assert "offers" not in items["C"]
    for value in ("9 USD", "8 EUR", "3 kg", "5 lb"):
        assert value in markdown and value in html
    assert "| C | 7 | 4 |" in markdown and ">7</td>" in html and ">4</td>" in html


def test_m1_text_keeps_only_agreed_display_unit(tmp_path):
    a, b, c = [_write(tmp_path / f"{i}.csv", f"Name,Preis ({unit})\nBag{i},39.990\n")
               for i, unit in enumerate(["EUR", "EUR", "USD"])]
    assert matrix.build_matrix([a, b])["columns"][0]["label"] == "Preis (EUR)"
    assert matrix.build_matrix([a, c, b])["columns"][0]["label"] == "Preis"


@pytest.mark.parametrize("prices", [(7, 10), (10, 7), (7,)])
def test_m2_member_price_is_never_the_public_price(tmp_path, prices):
    specs = [{"@type": "UnitPriceSpecification", "price": p, "priceCurrency": "USD",
              **({"validForMemberTier": {"@id": "#members"}} if p == 7 else {})} for p in prices]
    _, item = _product(tmp_path, offers={"@type": "Offer", "priceSpecification": specs})
    if 10 in prices:
        assert item["offers"]["price"] == 10
    else:
        assert "offers" not in item


def test_m3_multiline_csv_must_close_the_field(tmp_path):
    path = tmp_path / "bags.csv"
    with pytest.raises(matrix.InputError, match="CSV"):
        matrix.build_matrix([_write(path, 'Name,Color\nA,"blue\nB,red\n')])
    result = matrix.build_matrix([_write(path, 'Name,Color\nA,"blue\nsky"\nB,red\n')])
    assert [p["cells"]["color"]["value"] for p in result["products"]] == ["blue sky", "red"]


@pytest.mark.parametrize("key,label", [("lowPrice", "from"), ("highPrice", "up to")])
def test_m4_aggregate_bound_stays_descriptive_and_rating_count_survives(tmp_path, key, label):
    rating = {"@type": "AggregateRating", "ratingValue": 4, "ratingCount": 23}
    result, item = _product(tmp_path, aggregateRating=rating, offers={
        "@type": "AggregateOffer", key: 99, "priceCurrency": "USD", "offerCount": 3,
    })
    assert "offers" not in item and item["aggregateRating"] == rating
    assert f"{label} 99 USD" in matrix.render_markdown(result)


def _html(tmp_path, kind, data):
    result = report.generate_report(kind, data, "shop.example", tmp_path, "html")
    assert not result["error"]
    return Path(result["files"][0]).read_text(encoding="utf-8")


def _book(tmp_path, kind, data, when=None):
    openpyxl = pytest.importorskip("openpyxl")
    return openpyxl.load_workbook(report.generate_xlsx(data, "shop.example", kind, tmp_path, when))


@pytest.mark.parametrize("row,sheet,label", [
    ({"keys": ["coats"], "ctr": 0.05}, "Queries", "coats"),
    ({"page": "https://shop.example/winter", "ctr": 5}, "Pages", "https://shop.example/winter"),
    ({"country": "fra", "ctr": 5}, "Countries", "fra"),
])
def test_r1_r2_ctr_and_dimension_match_across_outputs(tmp_path, row, sheet, label):
    data = {"rows": [dict(row, clicks=5, impressions=100)]}
    html, _ = report._build_gsc_section(data, {})
    assert f">{label}</td>" in html and ">5.00%</td>" in html
    book = _book(tmp_path, "gsc-performance", data)
    assert book[sheet]["A2"].value == label and book[sheet]["D2"].value == "5.00%"


@pytest.mark.parametrize("wrapped", [False, True])
def test_r3_r6_raw_inspection_and_summary_agree(tmp_path, monkeypatch, wrapped):
    monkeypatch.setattr(report, "chart_index_status", lambda *_: "")
    result = {"inspectedUrl": "https://shop.example/coat", "indexStatusResult": {
        "verdict": "FAIL", "coverageState": "Missing marker", "lastCrawlTime": "2025-01-02T12:00:00Z",
    }}
    inspection = {"total": 1, "summary": {"fail": 1, "pass": 0}, "results": [{"inspectionResult": result}]}
    data = {"inspection": inspection} if wrapped else inspection
    html = _html(tmp_path, "indexation", data)
    assert "Missing marker" in html and "2025-01-02" in html and result["inspectedUrl"] in html
    assert "Resolve 1 Non-Indexed" in html and "No critical issues detected" not in html
    sheet = _book(tmp_path, "indexation", data)["Indexation"]
    assert list(sheet.values)[1][:3] == (result["inspectedUrl"], "FAIL", "Missing marker")


@pytest.mark.parametrize("strategy,score,points", [(None, 0.29, 29), (None, 1.0, 100),
                                                    ("mobile", 1, 1), ("desktop", 1, 1)])
def test_r4_lighthouse_score_units(tmp_path, monkeypatch, strategy, score, points):
    monkeypatch.setattr(report, "chart_lighthouse_gauges", lambda *_: "")
    data = {"strategy": strategy, "lighthouse_scores": {"performance": score}}
    html = _html(tmp_path, "cwv-audit", data)
    assert f">{points}/100</div>" in html
    sheet = _book(tmp_path, "cwv-audit", data)["Summary"]
    assert next(row[1] for row in sheet.values if row[0] == "Performance") == points
    assert data["lighthouse_scores"]["performance"] == score


@pytest.mark.parametrize("count", [500, 501])
def test_r5_all_capped_sheets_disclose_truncation_after_metadata(tmp_path, count):
    rows = [{"query": f"boots{i}"} for i in range(count)]
    data = {"gsc": {"queries": rows, "pages": [{"page": "/"}] * count},
            "inspection": {"results": [{"verdict": "FAIL"}] * count}}
    when = datetime(2025, 1, 2, 12, 34)
    book = _book(tmp_path, "full", data, when)
    summary = book["Summary"]
    assert summary["B4"].value == "2025-01-02 12:34"
    notes = {r[0]: r[1] for r in list(summary.values)[4:] if r[0]}
    for name in ("Queries", "Pages", "Indexation"):
        assert book[name].max_row == 501
        if count > 500:
            assert notes[f"{name} truncated"] == "First 500 of 501 returned rows"
        else:
            assert not notes


def test_r7_workbooks_never_overwrite_same_minute_outputs(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    when = datetime(2025, 1, 2, 12, 34)

    def save(kind, data):
        return Path(report.generate_xlsx(data, "shop.example", kind, tmp_path, when))

    first = save("gsc-performance", {"rows": [{"query": "boots"}]})
    second = save("indexation", {"results": [{"verdict": "PASS"}]})
    third = save("gsc-performance", {"rows": [{"query": "hats"}]})
    audit = save("full", {"summary": {"health_score": 80}})
    duplicate = save("full", {"summary": {"health_score": 81}})
    assert len({first, second, third, audit, duplicate}) == 5
    assert "-gsc-performance-" in first.name and "-indexation-" in second.name
    assert audit.name == "SEO-Audit-Report-shop.example-20250102-1234.xlsx"
    assert openpyxl.load_workbook(first)["Queries"]["A2"].value == "boots"


@pytest.mark.parametrize("totals,expected", [(None, "N/A"), ({"clicks": None}, "N/A"), ({"clicks": 0}, "0")])
def test_r8_missing_clicks_and_zero_are_distinct(tmp_path, monkeypatch, totals, expected):
    monkeypatch.setattr(report, "chart_top_queries", lambda *_: "")
    data = {"rows": [{"query": "boots", "clicks": 5}]}
    if totals is not None:
        data["totals"] = totals
    assert f"Total Clicks: {expected}" in _html(tmp_path, "gsc-performance", data)


@pytest.mark.parametrize("native", [True, False])
def test_r9_crux_native_fields_win_over_legacy(tmp_path, native):
    metric = {"percentile_p75": 2150, "category": "good"}
    if native:
        metric.update(p75=4500, rating="poor")
    value, rating = (4500, "poor") if native else (2150, "good")
    data = {"crux": {"metrics": {"largest_contentful_paint": metric}}}
    html, _ = report._build_cwv_section({}, data["crux"], {})
    assert f">{value}</td>" in html and f">{rating.upper()}</td>" in html
    sheet = _book(tmp_path, "cwv-audit", data)["Summary"]
    assert ("largest_contentful_paint", value, rating) in list(sheet.values)


@pytest.mark.parametrize("mode", ["help", "invalid", "html", "xlsx"])
def test_fresh_process_defers_unused_renderers(tmp_path, mode):
    if mode == "xlsx":
        pytest.importorskip("openpyxl")
    code = """
import sys
import google_report as report
mode = sys.argv[1]
if mode in ("help", "invalid"):
    sys.argv = ["google_report.py", "--help" if mode == "help" else "--invalid"]
    try:
        report.main()
    except SystemExit as exc:
        assert exc.code == (0 if mode == "help" else 2)
    else:
        raise AssertionError("expected argparse exit")
else:
    result = report.generate_report("full", {"summary": {"health_score": 80}}, "example.org", ".", mode)
    assert not result["error"], result
assert not {"matplotlib", "weasyprint"}.intersection(sys.modules)
if mode != "xlsx":
    assert not {"openpyxl", "numpy"}.intersection(sys.modules)
"""
    subprocess.run([sys.executable, "-B", "-c", code, mode], cwd=tmp_path, check=True,
                   env={**os.environ, "PYTHONPATH": str(SCRIPTS)}, timeout=20)


def test_pdf_only_skips_standalone_encoding(tmp_path, monkeypatch):
    # A stand-in isolates document assembly from native renderer internals.
    renderer = Mock()
    monkeypatch.setitem(vars(report), "HTML", renderer)
    monkeypatch.setattr(report, "_make_report_url_fetcher", lambda *_: None)
    monkeypatch.setattr(report, "_review_pdf", lambda *a, **kw: {})
    image = tmp_path / "charts" / "status.png"

    def chart(data, directory):
        assert directory == image.parent
        image.write_bytes(b"\x89PNG\r\n\x1a\nfixture")
        return str(image)

    monkeypatch.setattr(report, "chart_index_status", chart)
    encode = Mock(wraps=report.base64.b64encode)
    monkeypatch.setattr(report.base64, "b64encode", encode)
    data = {"total": 1, "summary": {"pass": 1}}
    result = report.generate_report("indexation", data, "shop.example", tmp_path, "pdf")
    assert not result["error"]
    pdf_html = renderer.call_args.kwargs["string"]
    assert image.as_uri() in pdf_html and "Content-Security-Policy" not in pdf_html
    encode.assert_not_called()
    html = _html(tmp_path, "indexation", data)
    assert "Content-Security-Policy" in html and "data:image/png;base64," in html
    encode.assert_any_call(image.read_bytes())
    renderer.assert_called_once()


def test_xlsx_append_tracks_blank_rows_without_scanning(monkeypatch):
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["Header"])
    sheet.append([])
    with monkeypatch.context() as patch:
        patch.setattr(type(sheet), "max_row", property(lambda _: pytest.fail("scanned sheet")))
        for n in range(1000):
            assert report._xlsx_append_row(sheet, [n, "=1+1"]) == n + 3
    assert sheet["A1002"].value == 999
    assert sheet["B1002"].quotePrefix and sheet["B1002"].data_type == "s"


@pytest.mark.parametrize("reverse", [True, False])
def test_g1_apex_wins_even_when_www_covers_the_same_third_host(reverse):
    entries = [("example.org", "10"), ("www.example.org", "20")]
    sites = {host: {"gsc_property": "sc-domain:example.org", "ga4_property_id": value}
             for host, value in (entries[::-1] if reverse else entries)}
    resolve = google_properties.resolve_site_property
    assert resolve({"sites": sites}, "gsc", "fr.example.org") == "sc-domain:example.org"
    assert resolve({"sites": sites}, "ga4", "fr.example.org") == "10"
    del sites["example.org"]["ga4_property_id"]
    with pytest.raises(ValueError, match="No ga4_property_id"):
        resolve({"sites": sites}, "ga4", "fr.example.org")


@pytest.mark.parametrize("hosts", [("a.example.org", "b.example.org"), ("EXAMPLE.ORG", "example.org")])
def test_g1_ambiguous_aliases_or_duplicate_apex_still_fail(hosts):
    sites = {host: {"gsc_property": "sc-domain:example.org"} for host in hosts}
    with pytest.raises(ValueError, match="Multiple sites"):
        google_properties.resolve_site_property({"sites": sites}, "gsc", "fr.example.org")


def test_i1_mixed_iptc_directory(tmp_path, monkeypatch):
    label = "trainedAlgorithmicMedia"
    uri = iptc.IPTC_VOCAB[label]
    values = [label, uri, uri.replace("http:", "https:"), f"https://example.org/{label}", ""]
    outputs = [subprocess.CompletedProcess([], 0, value, "") for value in values]
    outputs.append(subprocess.TimeoutExpired("exiftool", 15))
    for i in range(len(outputs)):
        (tmp_path / f"{i}.jpg").touch()
    monkeypatch.setattr(iptc, "exiftool_available", lambda: True)
    monkeypatch.setattr(iptc.subprocess, "run", Mock(side_effect=outputs))
    result = iptc.audit(tmp_path)
    assert [im["label"] for im in result["images"]] == [label] * 3 + ["other", "missing", "not_checked"]
    assert result["images"][-1]["error"] == "exiftool-timeout"
    assert result["summary"] == {**dict.fromkeys(iptc.IPTC_VOCAB, 0), label: 3, "other": 1,
                                 "missing": 1, "not_checked": 1, "total": 6}


@pytest.mark.parametrize("error", ["exiftool-timeout", "write failed"])
def test_iptc_write_errors_reach_json_cli(tmp_path, monkeypatch, capsys, error):
    image = tmp_path / "test.jpg"
    image.touch()
    monkeypatch.setattr(sys, "argv", ["iptc_ai_label.py", "inject", str(image), "--json"])
    monkeypatch.setattr(iptc, "exiftool_available", lambda: True)
    failure = (Mock(side_effect=subprocess.TimeoutExpired("exiftool", 30)) if error == "exiftool-timeout"
               else Mock(return_value=subprocess.CompletedProcess([], 1, "", error)))
    monkeypatch.setattr(iptc.subprocess, "run", failure)
    with pytest.raises(SystemExit) as exc:
        iptc._cli()
    result = json.loads(capsys.readouterr().out)
    assert exc.value.code == 2 and result["error"] == error and not result["ok"]


@pytest.mark.parametrize("likes", [[], ["--likes", "0"]])
def test_s1_zero_likes_survive_only_when_supplied(likes):
    proc = subprocess.run([sys.executable, "-B", SCRIPTS / "schema_generate.py", "discussion",
                           "--headline", "Coats", "--author", "Amy", "--url", "https://example.org",
                           "--date", "2025-01-01", "--text", "Hi", *likes],
                          text=True, capture_output=True, check=True, timeout=10)
    data = json.loads(proc.stdout)
    if likes:
        assert data["interactionStatistic"][0]["userInteractionCount"] == 0
    else:
        assert "interactionStatistic" not in data


def test_s2_overflowing_offer_is_unreadable():
    data = {"@type": "Product", "name": "Coat", "image": "https://example.org/i.jpg",
            "offers": {"@type": "Offer", "priceCurrency": "USD", "price": 10**400}}
    result = schema_ecommerce_validate.validate(data)
    assert "offer-price-unreadable" in {item["rule"] for item in result["findings"]}


def test_h1_code_survives_swaps_and_deletions_but_list_prose_changes():
    code = '    label = "delve into"\n    In essence, keep this.\n\n\tDelve into the details.\n'
    draft = code + "\n- Roofing\n    - Delve into gutters.\n      Delve into roofs.\n"
    expected = code + "\n- Roofing\n    - Explore gutters.\n      Explore roofs.\n"
    assert content_humanize.humanize(draft)["cleaned"] == expected
    after_heading = "# Sample\n    const a = 1\n    - Delve into literal code\n"
    assert content_humanize.humanize(after_heading)["cleaned"] == after_heading
    nested = "- Outer\n    - Inner\n\n    Delve into outer prose.\n"
    assert content_humanize.humanize(nested)["cleaned"] == nested.replace("Delve into", "Explore")
    assert content_humanize.humanize("Prose\n    delve into plans.")["cleaned"] == "Prose\n    explore plans."


@pytest.mark.parametrize("separator", ["    ", " / ", "\t"])
def test_t1_cta_after_normalized_prefix(separator):
    title = "Complete guide to winter coats"
    variant = title.replace(" ", separator)
    for a, b in [(variant, title), (title, variant)]:
        assert metadata_template.analyse(a, b + ". Shop now!")["cta_phrase"] == "shop now"
        assert not metadata_template.analyse(a, b + ". See photos.")["templated"]


def test_q1_halfwidth_kana_count_like_fullwidth():
    result = content_quality.analyse("ｶﾀｶﾅ")
    assert result["tokens"] == 4 and result["coverage"]["script"] == "cjk"
    assert content_quality.analyse("ｶﾀｶﾅ カタカナ")["unique_tokens"] == 3


@pytest.mark.parametrize("separator", ["?", "#", "/"])
def test_l1_retired_domain_must_be_in_hostname(separator):
    for domain in ("business.site", "negocio.site"):
        url = f"https://example.org{separator}source=shop.{domain}"
        assert gbp_deprecation_lint.scan(url)["summary"]["high"] == 0
        assert gbp_deprecation_lint.scan(f"https://shop.{domain}/")["summary"]["high"] == 1


def test_u1_bom_http_meta_and_utf8_precedence():
    text = "<meta charset=windows-1252>café"
    invalid = "text/html; charset=unknown-encoding"
    assert url_safety.decode_body(text.encode("cp1252"), invalid) == text
    assert url_safety.decode_body(text.encode(), "text/html; charset=utf-8") == text
    assert url_safety.decode_body(text.encode("utf-8-sig"), "text/html; charset=cp1252") == text
    assert url_safety.decode_body("café".encode(), invalid) == "café"


@pytest.mark.parametrize("bad", ["25-12", "２０２６", "2025-001", "2025-1-010", "+025"])
def test_e1_since_requires_four_ascii_year_digits(bad):
    with pytest.raises(ValueError, match="invalid --since"):
        seo_updates._parse_since(bad)
    assert seo_updates._parse_since("2025-1-2").isoformat() == "2025-01-02"


@pytest.mark.parametrize("manifest", ["[]", "null", '"text"', "1"])
def test_d1_non_object_manifest_uses_project_version(tmp_path, manifest):
    _write(tmp_path / "runtime-plugin.json", manifest)
    _write(tmp_path / "pyproject.toml", 'version = "1.2.3"')
    assert runtime._plugin_version(tmp_path) == "1.2.3"


@pytest.fixture
def banana(monkeypatch, tmp_path):
    # The extension uses sibling imports and binds paths when imported.
    monkeypatch.syspath_prepend(str(BANANA))
    monkeypatch.setenv("BANANA_HOME", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    from unittest.mock import patch

    with patch.dict(sys.modules):
        for name in ("generate", "presets", "batch", "cost_tracker"):
            sys.modules.pop(name, None)
        import batch
        import cost_tracker

        yield batch, cost_tracker


def test_b1_batch_rejects_incomplete_csv_but_keeps_multiline_prompts(banana, tmp_path, capsys):
    batch, _ = banana
    path = tmp_path / "jobs.csv"
    model = "gemini-nano-banana-3"
    with pytest.raises(SystemExit) as exc:
        batch.read_rows(_write(path, 'prompt\n"blue coat\nred coat\n'), model)
    assert exc.value.code != 0 and "Failed to parse CSV" in capsys.readouterr().out
    rows, errors = batch.read_rows(_write(path, 'prompt\n"blue\ncoat"\nred coat\n'), model)
    assert not errors and [row["prompt"] for row in rows] == ["blue\ncoat", "red coat"]


@pytest.mark.parametrize("invalid", ["!!!!", " \r\n\t", "", "YQ==!", "\u00a0YQ==", None])
def test_b2_rejects_invalid_image_and_keeps_previous_files(banana, tmp_path, monkeypatch, invalid):
    batch, _ = banana
    gen = batch.banana
    monkeypatch.setattr(gen, "OUTPUT_DIR", tmp_path)
    parts = [{"inlineData": {"mimeType": "image/png", "data": value}}
             for value in ("Y \tQ\r\n==", invalid)]
    body = json.dumps({"candidates": [{"content": {"parts": parts}}]}).encode()
    monkeypatch.setattr(gen.urllib.request, "urlopen", Mock(return_value=io.BytesIO(body)))
    with pytest.raises(gen.RequestFailed) as exc:
        gen.send("offline", b"{}", "")
    saved = list(tmp_path.iterdir())
    assert len(saved) == 1 and saved[0].read_bytes() == b"a"
    assert exc.value.fields["saved"] == [str(saved[0])]


def test_b3_missing_aggregates_survive_next_log(banana, monkeypatch):
    from types import SimpleNamespace

    _, tracker = banana
    entries = [{"ts": "2025-01-01T00:00:00", "cost": 1.0},
               {"ts": "2025-01-01T01:00:00", "cost": 0.125},
               {"ts": "2025-01-02T01:00:00", "cost": 0.25}]
    _write(tracker.LEDGER_PATH, json.dumps({"entries": entries}))
    expected = {"2025-01-01": {"count": 2, "cost": 1.125}, "2025-01-02": {"count": 1, "cost": 0.25}}
    assert tracker._ledger_snapshot()["daily"] == expected
    monkeypatch.setattr(tracker, "_lookup_cost", lambda *_: (0.5, "fixture"))
    tracker.cmd_log(SimpleNamespace(model="fixture", resolution="1K", prompt="fixture"))
    ledger = json.loads(tracker.LEDGER_PATH.read_text())
    assert ledger["entries"][:3] == entries
    assert ledger["total_images"] == 4 and ledger["total_cost"] == 1.875
    assert sum(day["count"] for day in ledger["daily"].values()) == 4
    assert sum(day["cost"] for day in ledger["daily"].values()) == 1.875


@pytest.mark.parametrize("entry", [{}, {"ts": "bad", "cost": 1}, {"ts": "2025-01-01", "cost": "bad"},
                                   {"ts": "2025-01-01", "cost": True}])
def test_b3_refuses_unrecoverable_ledger_under_lock(banana, entry):
    _, tracker = banana
    raw = json.dumps({"entries": [entry]})
    _write(tracker.LEDGER_PATH, raw)
    with pytest.raises(tracker.LedgerError), tracker._locked_ledger(write=True):
        pytest.fail("handed out a partial ledger")
    assert tracker.LEDGER_PATH.read_text() == raw


def test_b4_create_and_read_share_name_rules(banana, monkeypatch):
    batch, _ = banana
    presets = batch.presets
    monkeypatch.setattr(sys, "argv", ["presets.py", "create", "winter coat"])
    with pytest.raises(SystemExit) as exc:
        presets.main()
    assert exc.value.code != 0 and not list(presets.PRESETS_DIR.glob("*.json"))
    with pytest.raises(presets.PresetError):
        presets.read_preset("winter coat")
    monkeypatch.setattr(sys, "argv", ["presets.py", "create", "winter-coat_2"])
    presets.main()
    assert presets.read_preset("winter-coat_2")["name"] == "winter-coat_2"


@pytest.mark.skipif(not shutil.which("bash") or os.name == "nt", reason="Bash fixture")
def test_w1_manifest_crlf_in_fake_home(tmp_path):
    skill = tmp_path / ".claude" / "skills" / "seo"
    skill.mkdir(parents=True)
    (skill / ".claude-seo-manifest").write_bytes(b"skills/seo\r\n")
    command = 'rm() { echo "requested $*"; }; source "$1"'
    proc = subprocess.run(["bash", "-c", command, "fixture", ROOT / "uninstall.sh"],
                          env={"HOME": str(tmp_path), "PATH": os.defpath},
                          text=True, capture_output=True, check=True, timeout=5)
    assert f"requested -rf {skill}" in proc.stdout and skill.exists()
    assert "Nothing to remove" not in proc.stdout


@pytest.mark.skipif(not shutil.which("bash") or os.name == "nt", reason="Bash fixture")
@pytest.mark.parametrize("profile", ["~/team", "~/my team", ""])
def test_w2_bing_assignments_use_profile_path(monkeypatch, tmp_path, profile):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CLAUDE_SEO_PROFILE_DIR", profile)
    script = (ROOT / "extensions/bing-webmaster/install.sh").read_text(encoding="utf-8")
    assignments = [line for line in script.splitlines() if line.strip().startswith(("CONFIG_DIR=", "CONFIG_JSON="))]
    proc = subprocess.run(["bash", "-ec", "\n".join(assignments + ['printf "%s" "$CONFIG_JSON"'])],
                          text=True, capture_output=True, check=True, cwd=tmp_path, timeout=5)
    assert Path(proc.stdout) == profile_paths.profile_dir() / "bing-webmaster.json"


def test_profile_warning_once_per_resolved_directory(tmp_path, monkeypatch, capsys):
    (tmp_path / ".git").mkdir()
    real, alias, second = (tmp_path / name for name in ("one", "alias", "two"))
    real.mkdir()
    second.mkdir()
    try:
        alias.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks unavailable")
    for path in (alias, real, second, alias, second):
        monkeypatch.setenv("CLAUDE_SEO_PROFILE_DIR", str(path))
        assert profile_paths.profile_dir_or_exit() == path.resolve()
    stderr = capsys.readouterr().err
    assert stderr.count("Warning: CLAUDE_SEO_PROFILE_DIR") == 2
    assert str(real.resolve()) in stderr and str(second.resolve()) in stderr


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        (
            "semi.csv",
            '"Name";Notes\nBag;\'red\', \'blue\', \'green\'\nHat;\'small\', \'medium\', \'large\'\n',
        ),
        (
            "tabs.csv",
            '"Name"\tNotes\nBag\t\'red\', \'blue\', \'green\'\nHat\t\'small\', \'medium\', \'large\'\n',
        ),
    ],
)
def test_p4_product_matrix_quoted_header_delimiter_fallback(tmp_path, filename, content):
    csv_path = tmp_path / filename
    csv_path.write_text(content, encoding="utf-8")
    result = matrix.build_matrix([str(csv_path)])
    assert [p["name"] for p in result["products"]] == ["Bag", "Hat"]


def test_p4_content_humanize_preserves_indented_code_after_crlf_fence():
    crlf = "```\r\nx = 1\r\n```\r\n    delve into code\r\n"
    assert content_humanize.humanize(crlf)["cleaned"] == crlf


def test_p4_content_quality_analyse_halfwidth_katakana_counts_each_kana():
    assert content_quality.analyse("ｶﾀｶﾅ")["tokens"] == 4
    assert content_quality.analyse("ｶﾞｷﾞ")["tokens"] == 2
