"""
Tests for scripts/product_matrix.py, the product comparison matrix builder
(issue #363).

The script's promise is that every value in the matrix, the rendered tables
and the JSON-LD comes from an input, with its source, and that a value the
input does not state stays unknown. Most tests below check that promise from
a different side: missing values, unit handling, CSV and JSON input, page
JSON-LD, and the CLI.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unicodedata

import pytest

_SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import product_matrix as pm  # noqa: E402

SCRIPT = os.path.join(_SCRIPTS, "product_matrix.py")

CARS_CSV = (
    "Product,Brand,Price (EUR),Range (km),Battery [kWh],Charging,url\n"
    'Model A,Acme,"34,990.00",410,58,DC 135 kW,https://example.com/a\n'
    "Model B,Bolt,35990 EUR,n/a,60 kWh,,https://example.com/b\n"
    "Model C,,$39000,380 mi,,-,ftp://example.com/c\n"
)

PRODUCT_JSONLD = {
    "@context": "https://schema.org",
    "@graph": [
        {
            "@type": "Car",
            "name": "Model D",
            "url": "https://example.com/d",
            "brand": {"@id": "#delta"},
            "sku": "D-01",
            "offers": {
                "@type": "Offer",
                "price": "41990.00",
                "priceCurrency": "EUR",
                "availability": "https://schema.org/InStock",
            },
            "vehicleEngine": {
                "@type": "EngineSpecification",
                "enginePower": {"@type": "QuantitativeValue", "value": 150, "unitText": "kW"},
            },
            "weight": {"@type": "QuantitativeValue", "value": "1.7", "unitCode": "TNE"},
            "aggregateRating": {
                "@type": "AggregateRating", "ratingValue": "4.4", "bestRating": "5", "reviewCount": "87",
            },
            "additionalProperty": [
                {"@type": "PropertyValue", "name": "Range", "value": "450", "unitText": "km"},
                {"@type": "PropertyValue", "name": "Towing", "value": "unknown"},
            ],
        },
        {"@type": "Brand", "@id": "#delta", "name": "Delta"},
    ],
}


def _write(tmp_path, name, content):
    path = tmp_path / name
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8")
    else:
        path.write_text(json.dumps(content), encoding="utf-8")
    return str(path)


def _product(matrix, name):
    return next(p for p in matrix["products"] if p["name"] == name)


def _all_scalars(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _all_scalars(v)
    elif isinstance(value, list):
        for v in value:
            yield from _all_scalars(v)
    else:
        yield value


# ---------------------------------------------------------------------------
# Value parsing and units
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw", ["", "  ", "n/a", "N/A", "-", "--", "?", "unknown", "TBD", None,
                                 unicodedata.lookup("EN DASH"), unicodedata.lookup("EM DASH")])
def test_missing_markers_are_unknown(raw):
    value, unit, _raw = pm.parse_value(raw)
    assert value is None and unit is None


@pytest.mark.parametrize("raw, value, unit", [
    ("410", 410, None),
    ("410 km", 410, "km"),
    ("34,990.00", 34990, None),
    ("1,299,000", 1299000, None),
    ("1.299,50", 1299.5, None),
    ("1 299", 1299, None),
    ("0.125", 0.125, None),
    ("1,299.50 EUR", 1299.5, "EUR"),
    ("EUR 1299", 1299, "EUR"),
    ("$1,299.00 USD", 1299.0, "USD"),
    ("410km", 410, "km"),
    ("100 km/h", 100, "km/h"),
    ("12 m²", 12, "m²"),
    ("-12.5 °C", -12.5, "°C"),
    ("$39000", 39000, "$"),
    ("1299 €", 1299, "€"),
    ("6.2 l/100 km", 6.2, "l/100 km"),
    ("45%", 45, "%"),
])
def test_numbers_and_units_are_split_not_converted(raw, value, unit):
    assert pm.parse_value(raw)[:2] == (value, unit)


@pytest.mark.parametrize("raw", ["4,5", "DC 135 kW", "120 kW (163 hp)", "approx. 400"])
def test_ambiguous_or_descriptive_text_stays_text(raw):
    value, unit, _raw = pm.parse_value(raw)
    assert value == raw and unit is None


def test_decimal_comma_is_opt_in():
    assert pm.parse_value("1.299,50", decimal_comma=True)[0] == 1299.5
    assert pm.parse_value("4,5", decimal_comma=True)[0] == 4.5
    assert pm.parse_value("4,5")[0] == "4,5"


def test_header_units():
    assert pm.split_header_unit("Range (km)") == ("Range", "km")
    assert pm.split_header_unit("Battery [kWh]") == ("Battery", "kWh")
    assert pm.split_header_unit("Charging") == ("Charging", None)


def test_text_is_cleaned_and_capped():
    raw = "Red​\x07  and\nblue" + "x" * 400
    value = pm.parse_value(raw)[0]
    assert value.startswith("Red and blue")
    assert len(value) <= pm.MAX_CELL_CHARS + 3


# ---------------------------------------------------------------------------
# CSV input and normalisation
# ---------------------------------------------------------------------------

def test_csv_normalisation_sources_and_units(tmp_path):
    matrix = pm.build_matrix([_write(tmp_path, "cars.csv", CARS_CSV)])
    assert matrix["ok"] and matrix["summary"]["products"] == 3
    a = _product(matrix, "Model A")
    assert a["url"] == "https://example.com/a"
    assert a["cells"]["price"]["value"] == 34990 and a["cells"]["price"]["unit"] == "EUR"
    assert a["cells"]["range"]["value"] == 410 and a["cells"]["range"]["unit"] == "km"
    assert a["cells"]["range"]["source"].endswith("cars.csv#row=2;column=Range (km)")
    assert a["cells"]["charging"]["value"] == "DC 135 kW" and a["cells"]["charging"]["unit"] is None
    columns = {c["key"]: c for c in matrix["columns"]}
    assert columns["battery"]["unit"] == "kWh"  # "60 kWh" agrees with the header unit
    assert columns["range"]["unit"] is None  # km and mi: no single unit
    assert columns["price"]["unit"] is None  # EUR and $
    codes = [w["code"] for w in matrix["warnings"]]
    assert codes.count("unit_mismatch") == 2 and codes.count("mixed_units") == 2
    assert "invalid_url" in codes
    c = _product(matrix, "Model C")
    assert c["url"] is None
    assert c["cells"]["range"]["value"] == 380 and c["cells"]["range"]["unit"] == "mi"


def test_missing_values_stay_unknown_with_source(tmp_path):
    matrix = pm.build_matrix([_write(tmp_path, "cars.csv", CARS_CSV)])
    b = _product(matrix, "Model B")
    assert b["cells"]["range"] == {
        "value": None, "unit": None, "raw": "n/a", "status": "unknown",
        "source": b["cells"]["range"]["source"],
    }
    assert "row=3" in b["cells"]["range"]["source"]
    c = _product(matrix, "Model C")
    for key in ("brand", "battery", "charging"):
        assert c["cells"][key]["status"] == "unknown" and c["cells"][key]["value"] is None
        assert c["cells"][key]["source"]
    for product in matrix["products"]:
        for cell in product["cells"].values():
            assert cell["source"], cell
    assert matrix["summary"]["cells_unknown"] == 5  # B: range, charging; C: brand, battery, charging


def test_csv_without_name_column_is_an_input_error(tmp_path):
    path = _write(tmp_path, "x.csv", "Brand,Price\nAcme,10\n")
    with pytest.raises(pm.InputError):
        pm.build_matrix([path])


def test_row_without_name_is_skipped_not_invented(tmp_path):
    path = _write(tmp_path, "x.csv", "name,Price (EUR)\n,10\nReal,12\n")
    matrix = pm.build_matrix([path])
    assert [p["name"] for p in matrix["products"]] == ["Real"]
    assert any(w["code"] == "missing_name" for w in matrix["warnings"])


def test_currency_column_supplies_price_unit(tmp_path):
    path = _write(tmp_path, "x.csv", "name,price,currency,ean\nA,10.50,EUR,0012345678905\nB,12,,\n")
    matrix = pm.build_matrix([path])
    a, b = _product(matrix, "A"), _product(matrix, "B")
    assert a["cells"]["price"]["unit"] == "EUR"
    assert a["identifiers"] == {"gtin13": "0012345678905"}  # leading zeros kept
    assert b["cells"]["price"]["value"] == 12 and b["cells"]["price"]["unit"] is None


def test_columns_option_selects_and_orders(tmp_path):
    matrix = pm.build_matrix([_write(tmp_path, "cars.csv", CARS_CSV)], columns=["Range", "Price", "Nope"])
    assert [c["key"] for c in matrix["columns"]] == ["range", "price"]
    assert any(w["code"] == "unknown_column" for w in matrix["warnings"])


# ---------------------------------------------------------------------------
# JSON input
# ---------------------------------------------------------------------------

def test_plain_json_with_value_objects(tmp_path):
    data = {"products": [
        {"name": "P1", "brand": "Acme", "attributes": {
            "Range (km)": 400,
            "Weight": {"value": 1.2, "unit": "kg", "source": "https://example.com/spec"},
            "Waterproof": True,
            "Colours": ["red", "blue"],
        }},
        {"name": "P2", "attributes": {"Range (km)": None, "Weight": "1300 g"}},
    ]}
    matrix = pm.build_matrix([_write(tmp_path, "p.json", data)])
    p1, p2 = _product(matrix, "P1"), _product(matrix, "P2")
    assert p1["cells"]["range"]["value"] == 400 and p1["cells"]["range"]["unit"] == "km"
    assert p1["cells"]["weight"]["unit"] == "kg"
    assert p1["cells"]["weight"]["source"].endswith("#/products/0/attributes/Weight (https://example.com/spec)")
    assert p1["cells"]["waterproof"]["value"] is True
    assert "colours" not in p1["cells"]  # nested list: not read, never stringified
    assert any(w["code"] == "unsupported_value" for w in matrix["warnings"])
    assert p2["cells"]["range"]["status"] == "unknown"
    assert p2["cells"]["weight"]["unit"] == "g"
    assert any(w["code"] == "mixed_units" for w in matrix["warnings"])


def test_jsonld_products_are_read_with_resolved_refs(tmp_path):
    matrix = pm.build_matrix([_write(tmp_path, "d.jsonld", PRODUCT_JSONLD)])
    d = _product(matrix, "Model D")
    assert d["cells"]["brand"]["value"] == "Delta"
    assert d["cells"]["price"]["value"] == 41990.0 and d["cells"]["price"]["unit"] == "EUR"
    assert d["cells"]["availability"]["value"] == "InStock"
    assert d["cells"]["rating"]["unit"] == "out of 5" and d["cells"]["review_count"]["value"] == 87
    assert d["cells"]["engine power"]["value"] == 150 and d["cells"]["engine power"]["unit"] == "kW"
    assert d["cells"]["weight"]["unit"] == "TNE" and d["cells"]["weight"].get("unit_code") is True
    assert d["cells"]["range"]["source"].endswith("d.jsonld#/@graph/0/additionalProperty/0")
    assert d["identifiers"] == {"sku": "D-01"}
    assert "towing" not in d["cells"]  # "unknown" is not a value: column dropped


def test_jsonld_decimal_point_ignores_decimal_comma_flag(tmp_path):
    matrix = pm.build_matrix([_write(tmp_path, "d.json", PRODUCT_JSONLD)], decimal_comma=True)
    assert _product(matrix, "Model D")["cells"]["price"]["value"] == 41990.0


def test_parse_html_and_render_page_outputs_and_saved_html(tmp_path):
    html = (
        '<html><head><link rel="canonical" href="https://shop.example.com/p/x">'
        '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Product",'
        '"name":"Widget","offers":{"@type":"AggregateOffer","lowPrice":"9.99","highPrice":"19.99",'
        '"priceCurrency":"USD"}}</script></head><body></body></html>'
    )
    html_path = _write(tmp_path, "page.html", html)
    render_json = _write(tmp_path, "render.json", {
        "url": "https://shop.example.com/p/y", "content": html.replace("Widget", "Gadget"), "mode_used": "raw",
    })
    from parse_html import parse_html
    parsed = parse_html(html.replace("Widget", "Gizmo"), "https://shop.example.com/p/z")
    parsed_path = _write(tmp_path, "parsed.json", parsed)
    matrix = pm.build_matrix([html_path, render_json, parsed_path])
    assert [p["name"] for p in matrix["products"]] == ["Widget", "Gadget", "Gizmo"]
    widget = _product(matrix, "Widget")
    assert widget["page"] == "https://shop.example.com/p/x"
    assert widget["cells"]["price"]["value"] == "9.99 to 19.99 USD"  # a range stays text
    assert _product(matrix, "Gadget")["page"] == "https://shop.example.com/p/y"


def test_invalid_json_and_unknown_type_raise(tmp_path):
    with pytest.raises(pm.InputError):
        pm.build_matrix([_write(tmp_path, "bad.json", "{not json")])
    with pytest.raises(pm.InputError):
        pm.build_matrix([_write(tmp_path, "x.txt", "name\nA\n")])
    with pytest.raises(pm.InputError):
        pm.build_matrix([_write(tmp_path, "obj.json", {"x": 1})])


def test_duplicate_products_are_flagged_not_merged(tmp_path):
    csv_path = _write(tmp_path, "a.csv", "name,Range (km)\nModel D,400\n")
    matrix = pm.build_matrix([csv_path, _write(tmp_path, "d.json", PRODUCT_JSONLD)])
    assert [p["name"] for p in matrix["products"]] == ["Model D", "Model D"]
    assert any(w["code"] == "duplicate_product" for w in matrix["warnings"])


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def test_markdown_table_rows_and_columns(tmp_path):
    matrix = pm.build_matrix([_write(tmp_path, "cars.csv", CARS_CSV)])
    md = pm.render_markdown(matrix, caption="EVs | compared", as_of="2026-12-01")
    lines = md.splitlines()
    assert lines[0] == "**EVs \\| compared**"
    header = lines[2]
    assert header.startswith("| Product | Brand | Price | Range | Battery (kWh) | Charging |")
    assert "| [Model A](https://example.com/a) | Acme | 34990 EUR | 410 km | 58 | DC 135 kW |" in md
    assert "| Model C | Unknown | $39000 | 380 mi | Unknown | Unknown |" in md
    assert "Data as of 2026-12-01." in md and "- cars.csv" in md
    cols = pm.render_markdown(matrix, orientation="columns")
    assert cols.splitlines()[0].startswith("| Attribute | [Model A]")
    assert "| Battery (kWh) | 58 | 60 | Unknown |" in cols


def test_html_escapes_page_text(tmp_path):
    data = [{"name": "<script>x</script>", "url": "https://example.com/\"q", "Note": "a & b"}]
    matrix = pm.build_matrix([_write(tmp_path, "p.json", data)])
    out = pm.render_html(matrix, caption="T")
    assert "<script>" not in out and "&lt;script&gt;" in out
    assert 'href="https://example.com/&quot;q"' in out
    assert '<th scope="col">Note</th>' in out and "a &amp; b" in out


# ---------------------------------------------------------------------------
# JSON-LD: known values only
# ---------------------------------------------------------------------------

def test_jsonld_contains_no_invented_values(tmp_path):
    inputs = [_write(tmp_path, "cars.csv", CARS_CSV), _write(tmp_path, "d.json", PRODUCT_JSONLD)]
    matrix = pm.build_matrix(inputs)
    payload, notes = pm.build_jsonld(matrix, caption="EVs")
    assert payload["@type"] == "ItemList" and payload["numberOfItems"] == 4
    items = {e["item"]["name"]: e["item"] for e in payload["itemListElement"]}

    # Every emitted value is a value some input stated (or a fixed vocabulary term).
    stated = set()
    for product in matrix["products"]:
        stated |= {product["name"], product["url"], *product["identifiers"].values()}
        for cell in product["cells"].values():
            if cell["status"] == "known":
                stated |= {cell["value"], cell["unit"]}
        stated |= {c["label"] for c in matrix["columns"]}
    vocabulary = {"https://schema.org", "ItemList", "ListItem", "Product", "Brand", "Offer",
                  "AggregateRating", "PropertyValue", "EVs", "https://schema.org/InStock",
                  5}  # bestRating, read from the stated "out of 5" rating unit
    positions = set(range(1, 5))  # ListItem positions and numberOfItems
    for value in _all_scalars(payload):
        assert value in stated or value in vocabulary or value in positions, value

    b = items["Model B"]
    assert "Range" not in {p["name"] for p in b.get("additionalProperty", [])}  # n/a stays out
    c = items["Model C"]
    assert "brand" not in c and "offers" not in c and "url" not in c  # "$" is not a currency code
    assert any(n["code"] == "price_not_emitted" for n in notes)
    d = items["Model D"]
    assert d["offers"] == {"@type": "Offer", "price": 41990.0, "priceCurrency": "EUR",
                           "availability": "https://schema.org/InStock"}
    assert d["aggregateRating"] == {"@type": "AggregateRating", "ratingValue": 4.4, "bestRating": 5,
                                    "reviewCount": 87}
    weight = next(p for p in d["additionalProperty"] if p["name"] == "Weight")
    assert weight == {"@type": "PropertyValue", "name": "Weight", "value": 1.7, "unitCode": "TNE"}
    assert "Towing" not in {p["name"] for p in d["additionalProperty"]}


def test_jsonld_text_is_script_safe():
    text = pm.jsonld_text({"name": "</script><b>&"})
    assert "<" not in text and ">" not in text and "&" not in text
    assert json.loads(text)["name"] == "</script><b>&"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _run(*args, cwd=None):
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, cwd=cwd, timeout=60)


def test_cli_json_output(tmp_path):
    path = _write(tmp_path, "cars.csv", CARS_CSV)
    result = _run(path)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["ok"] is True
    assert set(data) >= {"ok", "inputs", "columns", "products", "warnings", "summary", "jsonld_notes"}
    assert data["inputs"] == [{"path": path, "products": 3, "encoding": "utf-8", "delimiter": ","}]
    assert data["summary"]["products"] == 3


def test_cli_markdown_html_jsonld_and_output_file(tmp_path):
    path = _write(tmp_path, "cars.csv", CARS_CSV)
    md = _run(path, "--format", "markdown", "--orientation", "columns")
    assert md.returncode == 0 and md.stdout.startswith("| Attribute |")
    assert "Warning:" in md.stderr  # unit mismatches are reported, not hidden
    html_out = _run(path, "--format", "html")
    assert html_out.stdout.startswith('<table class="product-matrix">')
    target = tmp_path / "m.jsonld"
    ld = _run(path, "--format", "jsonld", "--output", str(target))
    assert ld.returncode == 0 and ld.stdout == ""
    assert json.loads(target.read_text(encoding="utf-8"))["@type"] == "ItemList"
    assert "single product" in ld.stderr


def test_cli_errors_exit_2(tmp_path):
    missing = _run(str(tmp_path / "nope.csv"))
    assert missing.returncode == 2
    assert json.loads(missing.stdout) == {"ok": False, "error": f"{tmp_path / 'nope.csv'}: file not found"}
    empty = _run(_write(tmp_path, "e.json", []))
    assert empty.returncode == 2 and json.loads(empty.stdout)["ok"] is False


def test_jsonld_rating_needs_a_stated_count(tmp_path):
    path = _write(tmp_path, "r.csv", "name,Rating (out of 5),Reviews\nA,4.5,\nB,4.0,12\n")
    payload, notes = pm.build_jsonld(pm.build_matrix([path]))
    items = {e["item"]["name"]: e["item"] for e in payload["itemListElement"]}
    assert "aggregateRating" not in items["A"]
    assert items["B"]["aggregateRating"] == {"@type": "AggregateRating", "ratingValue": 4.0,
                                             "bestRating": 5, "reviewCount": 12}
    assert any(n["code"] == "rating_not_emitted" for n in notes)


# ---------------------------------------------------------------------------
# Fix-up after review: values that only look like a number plus a unit
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw", ["4WD", "4x4", "4K", "1e3", "0x1F", "2nd row", "1080p", "5G", "3 TBD",
                                 "5 seats", "€5 USD", "$5 km"])
def test_alphanumeric_values_stay_whole_text(raw):
    assert pm.parse_value(raw) == (raw, None, raw)


def test_unit_stated_by_the_source_is_accepted():
    assert pm.parse_value("3 furlongs") == ("3 furlongs", None, "3 furlongs")
    assert pm.parse_value("3 furlongs", stated={"furlongs"})[:2] == (3, "furlongs")


def test_car_jsonld_drive_4wd_stays_text(tmp_path):
    car = {"@context": "https://schema.org", "@type": "Car", "name": "VW Golf GTI",
           "brand": {"@type": "Brand", "name": "VW"}, "driveWheelConfiguration": "4WD",
           "offers": {"@type": "Offer", "price": "39000", "priceCurrency": "EUR"}}
    matrix = pm.build_matrix([_write(tmp_path, "car.jsonld", car)])
    drive = _product(matrix, "VW Golf GTI")["cells"]["drive"]
    assert (drive["value"], drive["unit"]) == ("4WD", None)
    column = next(c for c in matrix["columns"] if c["key"] == "drive")
    assert column["unit"] is None and column["numeric"] is False
    md = pm.render_markdown(matrix)
    assert "| Product | Brand | Price (EUR) | Drive |" in md and "| VW Golf GTI | VW | 39000 | 4WD |" in md
    payload, _notes = pm.build_jsonld(matrix)
    props = payload["itemListElement"][0]["item"]["additionalProperty"]
    assert props == [{"@type": "PropertyValue", "name": "Drive", "value": "4WD"}]


def test_csv_alphanumeric_cell_under_unit_header_is_text(tmp_path):
    path = _write(tmp_path, "r.csv", "name,Range (km),Drive\nA,410,4WD\nB,4x4,AWD\nC,380,FWD\n")
    matrix = pm.build_matrix([path])
    b = _product(matrix, "B")["cells"]
    assert (b["range"]["value"], b["range"]["unit"]) == ("4x4", None)
    assert not any(w["code"] == "unit_mismatch" for w in matrix["warnings"])
    columns = {c["key"]: c for c in matrix["columns"]}
    assert columns["drive"]["unit"] is None  # never "Drive (WD)"
    assert [p["cells"]["drive"]["value"] for p in matrix["products"]] == ["4WD", "AWD", "FWD"]
    assert columns["range"]["unit"] == "km"  # stated by the header, every number agrees


def test_unit_is_not_hoisted_when_numbers_share_the_column_with_text(tmp_path):
    data = [{"name": "A", "Power": "110 kW"}, {"name": "B", "Power": "approx. 120 kW"},
            {"name": "C", "Power": "4 kW"}]
    matrix = pm.build_matrix([_write(tmp_path, "p.json", data)])
    power = next(c for c in matrix["columns"] if c["key"] == "power")
    assert power["unit"] is None
    md = pm.render_markdown(matrix)
    assert "| Product | Power |" in md
    assert "| A | 110 kW |" in md and "| B | approx. 120 kW |" in md


def test_header_bracket_with_only_digits_is_not_a_unit():
    assert pm.split_header_unit("Model (2024)") == ("Model (2024)", None)


# ---------------------------------------------------------------------------
# Fix-up after review: nested products are attributes, not rows
# ---------------------------------------------------------------------------

def test_nested_products_are_attributes_not_rows(tmp_path):
    car = {"@context": "https://schema.org", "@type": "Car", "name": "VW Golf GTI",
           "model": {"@type": "ProductModel", "name": "Golf"},
           "isSimilarTo": {"@type": "Product", "name": "Ford Focus ST"},
           "isRelatedTo": [{"@type": "Product", "name": "Roof box"}],
           "offers": {"@type": "Offer", "price": "39000", "priceCurrency": "EUR",
                      "itemOffered": {"@type": "Product", "name": "VW Golf GTI"}}}
    matrix = pm.build_matrix([_write(tmp_path, "car.jsonld", car)])
    assert [p["name"] for p in matrix["products"]] == ["VW Golf GTI"]
    assert _product(matrix, "VW Golf GTI")["cells"]["model"]["value"] == "Golf"
    assert matrix["warning_counts"]["nested_product_skipped"] == 4
    assert not any(w["code"] == "duplicate_product" for w in matrix["warnings"])
    payload, _notes = pm.build_jsonld(matrix)
    assert payload["numberOfItems"] == 1


def test_graph_itemlist_and_variants_stay_rows(tmp_path):
    graph = {"@context": "https://schema.org", "@graph": [
        {"@type": "Product", "name": "A", "isSimilarTo": {"@id": "#b"}},
        {"@type": "Product", "@id": "#b", "name": "B"},
        {"@type": "ItemList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "item": {"@type": "Product", "name": "C"}}]},
        {"@type": "ProductGroup", "name": "Shirt", "hasVariant": [
            {"@type": "Product", "name": "Shirt S"}, {"@type": "Product", "name": "Shirt M"}]},
        {"@type": ["ProductGroup", "Product"], "name": "Shoe", "hasVariant": [
            {"@type": "Product", "name": "Shoe 42"}]},
    ]}
    matrix = pm.build_matrix([_write(tmp_path, "g.jsonld", graph)])
    assert [p["name"] for p in matrix["products"]] == ["A", "B", "C", "Shirt S", "Shirt M", "Shoe 42"]
    assert "nested_product_skipped" not in matrix["warning_counts"]


# ---------------------------------------------------------------------------
# Fix-up after review: ambiguous numbers and currencies
# ---------------------------------------------------------------------------

def test_ambiguous_numbers_stay_text_with_a_warning(tmp_path):
    path = _write(tmp_path, "a.csv", 'name,Engine (l),Price\nA,"1,598",1.299 EUR\n')
    matrix = pm.build_matrix([path])
    cells = _product(matrix, "A")["cells"]
    assert cells["engine"]["value"] == "1,598" and cells["engine"]["unit"] is None
    assert cells["price"]["value"] == "1.299 EUR" and cells["price"]["unit"] is None
    assert matrix["warning_counts"]["ambiguous_number"] == 2
    payload, notes = pm.build_jsonld(matrix)
    assert "offers" not in payload["itemListElement"][0]["item"]
    assert any(n["code"] == "price_not_emitted" for n in notes)

    point = _product(pm.build_matrix([path], decimal="point"), "A")["cells"]
    assert (point["engine"]["value"], point["price"]["value"], point["price"]["unit"]) == (1598, 1.299, "EUR")
    comma = _product(pm.build_matrix([path], decimal="comma"), "A")["cells"]
    assert (comma["engine"]["value"], comma["price"]["value"]) == (1.598, 1299)
    assert _product(pm.build_matrix([path], decimal_comma=True), "A")["cells"]["price"]["value"] == 1299


def test_dollar_with_currency_code_keeps_the_code(tmp_path):
    path = _write(tmp_path, "d.csv", 'name,price,currency\nA,"$1,299.00 USD",USD\nB,"$1,299 USD",USD\n')
    matrix = pm.build_matrix([path])
    a, b = _product(matrix, "A")["cells"]["price"], _product(matrix, "B")["cells"]["price"]
    assert (a["value"], a["unit"]) == (1299.0, "USD")
    assert b["value"] == "$1,299 USD"  # ambiguous: the raw text, currency and all, is kept
    assert "unit_mismatch" not in matrix["warning_counts"]
    offer = pm.build_jsonld(matrix)[0]["itemListElement"][0]["item"]["offers"]
    assert offer == {"@type": "Offer", "price": 1299.0, "priceCurrency": "USD"}
    b_point = _product(pm.build_matrix([path], decimal="point"), "B")["cells"]["price"]
    assert (b_point["value"], b_point["unit"]) == (1299, "USD")


# ---------------------------------------------------------------------------
# Fix-up after review: bounded output and clean failures
# ---------------------------------------------------------------------------

def test_product_cap_warns_once_with_a_count(tmp_path):
    rows = "".join(f"p{i}\n" for i in range(pm.MAX_PRODUCTS + 500))
    matrix = pm.build_matrix([_write(tmp_path, "m.csv", "name\n" + rows)])
    assert matrix["summary"]["products"] == pm.MAX_PRODUCTS
    capped = [w for w in matrix["warnings"] if w["code"] == "too_many_products"]
    assert len(capped) == 1 and capped[0]["message"].startswith("500 more products")


def test_attribute_cap_warns_once_with_a_count(tmp_path):
    headers = ",".join(f"c{i}" for i in range(pm.MAX_ATTRIBUTES + 50))
    values = ",".join("1" for _ in range(pm.MAX_ATTRIBUTES + 50))
    matrix = pm.build_matrix([_write(tmp_path, "w.csv", f"name,{headers}\nA,{values}\nB,{values}\n")])
    assert matrix["summary"]["columns"] == pm.MAX_ATTRIBUTES
    capped = [w for w in matrix["warnings"] if w["code"] == "too_many_attributes"]
    assert len(capped) == 1 and capped[0]["message"].startswith("50 attributes dropped")


def test_warning_examples_are_capped_but_counted(tmp_path):
    rows = "".join(f",{i}\n" for i in range(60)) + "Real,1\n"
    matrix = pm.build_matrix([_write(tmp_path, "n.csv", "name,Size\n" + rows)])
    assert matrix["warning_counts"]["missing_name"] == 60
    assert sum(1 for w in matrix["warnings"] if w["code"] == "missing_name") == pm.MAX_WARNING_EXAMPLES
    assert matrix["warnings_omitted"] == 60 - pm.MAX_WARNING_EXAMPLES


def test_deeply_nested_json_is_an_input_error(tmp_path):
    deep = _write(tmp_path, "deep.json", "[" * 100000 + "]" * 100000)
    with pytest.raises(pm.InputError, match="nested too deeply"):
        pm.build_matrix([deep])
    result = _run(deep)
    assert result.returncode == 2 and json.loads(result.stdout)["ok"] is False
    assert "Traceback" not in result.stderr



def test_json_depth_limit_does_not_depend_on_the_python_version(tmp_path):
    # Python 3.14 parses 100000 levels without a RecursionError, so the limit
    # is checked on the parsed data, not left to the recursion limit.
    limit = pm.MAX_JSON_DEPTH
    too_deep = _write(tmp_path, "too_deep.json", "[" * (limit + 1) + "]" * (limit + 1))
    with pytest.raises(pm.InputError, match="nested too deeply"):
        pm.build_matrix([too_deep])
    result = _run(too_deep)
    assert result.returncode == 2 and json.loads(result.stdout)["ok"] is False
    at_limit = "[" * limit + "]" * limit
    assert pm._json_depth(json.loads(at_limit)) == limit
    ok = '{"products": [{"name": "A", "note": "' + "[" * 500 + '"}]}'
    assert pm._json_depth(json.loads(ok)) == 3
    assert pm.build_matrix([_write(tmp_path, "ok.json", ok)])["products"][0]["name"] == "A"


def test_json_depth_helper_handles_very_deep_data_without_recursion():
    deep: list = []
    node = deep
    for _ in range(100000):
        child: list = []
        node.append(child)
        node = child
    assert pm._json_depth(deep) == 100001

def test_huge_csv_cell_is_read_and_cut_with_a_warning(tmp_path):
    path = _write(tmp_path, "big.csv", "name,Note\nA," + "x" * 200000 + "\n")
    result = _run(path)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert len(data["products"][0]["cells"]["note"]["value"]) == pm.MAX_CELL_CHARS + 3
    assert data["warning_counts"] == {"text_truncated": 1}


def test_malformed_csv_is_an_input_error_not_a_traceback(tmp_path, monkeypatch):
    def broken(*_args, **_kwargs):
        raise pm.csv.Error("line contains NUL")
    monkeypatch.setattr(pm, "read_csv", broken)
    with pytest.raises(pm.InputError, match="CSV could not be read"):
        pm.build_matrix([_write(tmp_path, "x.csv", "name\nA\n")])


# ---------------------------------------------------------------------------
# Fix-up after review: encodings and delimiters
# ---------------------------------------------------------------------------

def test_non_utf8_input_is_an_error_not_replaced(tmp_path):
    path = tmp_path / "latin1.csv"
    path.write_bytes("name,Größe (cm)\nCafé,12\n".encode("latin-1"))
    with pytest.raises(pm.InputError, match="not valid utf-8"):
        pm.build_matrix([str(path)])
    matrix = pm.build_matrix([str(path)], encoding="cp1252")
    assert matrix["products"][0]["name"] == "Café"
    assert matrix["columns"][0]["label"] == "Größe" and matrix["columns"][0]["unit"] == "cm"
    cli = _run(str(path), "--format", "markdown")
    assert cli.returncode == 2 and "�" not in cli.stdout + cli.stderr


@pytest.mark.parametrize("encoding", ["utf-16", "utf-8-sig", "utf-32"])
def test_byte_order_marks_pick_the_encoding(tmp_path, encoding):
    path = tmp_path / "bom.csv"
    path.write_bytes("name,Range (km)\nÄ,410\n".encode(encoding))
    matrix = pm.build_matrix([str(path)])
    assert matrix["products"][0]["name"] == "Ä"
    assert matrix["products"][0]["cells"]["range"]["value"] == 410


def test_utf16_without_bom_is_reported(tmp_path):
    path = tmp_path / "le.csv"
    path.write_bytes("name,Range\nA,1\n".encode("utf-16-le"))
    with pytest.raises(pm.InputError, match="NUL"):
        pm.build_matrix([str(path)])
    assert pm.build_matrix([str(path)], encoding="utf-16-le")["summary"]["products"] == 1


@pytest.mark.parametrize("text, delimiter", [
    ("name;Price (EUR);Range (km)\nA;1.299,50;410\nB;35990;380\n", ";"),
    ("name\tRange (km)\nA\t410\n", "\t"),
    ("name,Note\nA,\"x;y;z\"\nB,\"p;q\"\n", ","),
])
def test_csv_delimiter_is_detected(tmp_path, text, delimiter):
    matrix = pm.build_matrix([_write(tmp_path, "d.csv", text)])
    assert matrix["inputs"][0]["delimiter"] == delimiter
    assert matrix["summary"]["products"] == text.count("\n") - 1


def test_cli_delimiter_option(tmp_path):
    path = _write(tmp_path, "p.csv", "name|Range (km)\nA|410\n")
    result = _run(path, "--delimiter", "|")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["products"][0]["cells"]["range"]["value"] == 410
    assert _run(path, "--delimiter", "ab").returncode == 2


# ---------------------------------------------------------------------------
# Fix-up after review: Markdown tables, URLs and truncation
# ---------------------------------------------------------------------------

def test_markdown_escapes_pipes_in_urls_and_cells(tmp_path):
    data = [{"name": "P", "url": "https://a.example/x|y\\z", "Note": "a|b"}]
    md = pm.render_markdown(pm.build_matrix([_write(tmp_path, "p.json", data)]))
    row = next(line for line in md.splitlines() if line.startswith("| [P]"))
    assert row == "| [P](https://a.example/x%7Cy%5Cz) | a\\|b |"
    # Two cells: no unescaped pipe inside a cell.
    assert len([part for part in row.replace("\\|", "").split("|") if part.strip()]) == 2


def test_markdown_table_with_no_attribute_columns_is_valid(tmp_path):
    matrix = pm.build_matrix([_write(tmp_path, "n.csv", "name\nOnly\n")])
    assert pm.render_markdown(matrix).splitlines()[:3] == ["| Product |", "| --- |", "| Only |"]
    cols = pm.render_markdown(matrix, orientation="columns").splitlines()
    assert cols[:2] == ["| Attribute | Only |", "| --- | --- |"]


def test_long_urls_are_never_cut(tmp_path):
    long_url = "https://a.example/" + "y" * 500
    too_long = "https://a.example/" + "z" * pm.MAX_URL_CHARS
    path = _write(tmp_path, "u.csv", f"name,url\nA,{long_url}\nB,{too_long}\n")
    matrix = pm.build_matrix([path])
    assert _product(matrix, "A")["url"] == long_url
    assert _product(matrix, "B")["url"] is None
    assert any(w["code"] == "invalid_url" and "never shortened" in w["message"] for w in matrix["warnings"])
    for product in matrix["products"]:
        assert not (product["url"] or "").endswith("...")


def test_cut_text_is_warned_about(tmp_path):
    data = [{"name": "N" * 400, "Note": "x" * 400}]
    matrix = pm.build_matrix([_write(tmp_path, "t.json", data)])
    assert matrix["warning_counts"]["text_truncated"] == 2


# ---------------------------------------------------------------------------
# Second fix-up after recheck: glued short units, leading zeros, header
# qualifiers, plain JSON with a nested @type, and smaller points
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw", ["1st", "21st", "2nd", "3rd", "4th", "3d", "5A", "4B", "5g", "5s", "14st"])
def test_glued_short_units_and_ordinals_stay_text(raw):
    assert pm.parse_value(raw) == (raw, None, raw)


def test_glued_unit_is_read_when_stated_or_spaced_but_ordinals_never():
    assert pm.parse_value("5g", stated={"g"})[:2] == (5, "g")
    assert pm.parse_value("5 g")[:2] == (5, "g")
    assert pm.parse_value("60kWh")[:2] == (60, "kWh")  # not an ambiguous unit
    assert pm.parse_value("1st", stated={"st"}) == ("1st", None, "1st")


def test_car_generation_ordinals_stay_text(tmp_path):
    car = {"@context": "https://schema.org", "@type": "Car", "name": "Golf",
           "additionalProperty": [{"@type": "PropertyValue", "name": "Generation", "value": "1st"}]}
    car2 = dict(car, name="Born", additionalProperty=[{"@type": "PropertyValue", "name": "Generation",
                                                       "value": "2nd"}])
    matrix = pm.build_matrix([_write(tmp_path, "c.json", [car, car2])])
    assert [p["cells"]["generation"]["value"] for p in matrix["products"]] == ["1st", "2nd"]
    assert "| Golf | 1st |" in pm.render_markdown(matrix)
    payload, _notes = pm.build_jsonld(matrix)
    prop = payload["itemListElement"][0]["item"]["additionalProperty"][0]
    assert prop == {"@type": "PropertyValue", "name": "Generation", "value": "1st"}


def test_glued_unit_is_read_only_when_the_column_agrees(tmp_path):
    path = _write(tmp_path, "g.csv", "name,Weight,Network,Grade,Pack (g)\nA,5g,5g,5A,7g\nB,10 g,LTE,4B,12g\nC,12g,4g,5A,9g\n")
    matrix = pm.build_matrix([path])
    cells = {p["name"]: p["cells"] for p in matrix["products"]}
    assert [(cells[n]["weight"]["value"], cells[n]["weight"]["unit"]) for n in "ABC"] == [(5, "g"), (10, "g"), (12, "g")]
    assert [cells[n]["network"]["value"] for n in "ABC"] == ["5g", "LTE", "4g"]
    assert [cells[n]["grade"]["value"] for n in "ABC"] == ["5A", "4B", "5A"]
    assert [cells[n]["pack"]["value"] for n in "ABC"] == [7, 12, 9]  # the header states g
    assert matrix["warning_counts"]["glued_unit"] == 5
    assert all("_glued" not in c for p in matrix["products"] for c in p["cells"].values())


def test_glued_unit_alone_in_its_column_stays_text(tmp_path):
    matrix = pm.build_matrix([_write(tmp_path, "one.csv", "name,Size\nA,3d\nB,\n")])
    assert _product(matrix, "A")["cells"]["size"]["value"] == "3d"
    assert any(w["code"] == "glued_unit" for w in matrix["warnings"])


@pytest.mark.parametrize("raw", ["0420", "00123", "007", "010.5", "0 123"])
def test_leading_zeros_stay_text(raw):
    assert pm.parse_value(raw) == (raw, None, raw)


@pytest.mark.parametrize("raw, value", [("0", 0), ("0.5", 0.5), ("-0.5", -0.5), ("10", 10)])
def test_zero_and_zero_point_are_numbers(raw, value):
    assert pm.parse_value(raw)[0] == value


def test_leading_zero_codes_keep_their_zeros(tmp_path):
    path = _write(tmp_path, "z.csv", "name,Part no\nA,00123\n")
    car = {"@context": "https://schema.org", "@type": "Car", "name": "B",
           "additionalProperty": {"@type": "PropertyValue", "name": "Engine code", "value": "0420"}}
    matrix = pm.build_matrix([path, _write(tmp_path, "b.jsonld", car)])
    assert _product(matrix, "A")["cells"]["part no"]["value"] == "00123"
    assert _product(matrix, "B")["cells"]["engine code"]["value"] == "0420"
    payload, _notes = pm.build_jsonld(matrix)
    props = payload["itemListElement"][1]["item"]["additionalProperty"]
    assert {"@type": "PropertyValue", "name": "Engine code", "value": "0420"} in props


def test_float_beyond_precision_stays_text():
    assert pm.parse_value("12345678901234567.5")[0] == "12345678901234567.5"
    assert pm.parse_value("0.1234567890123456789 kg")[1] is None
    assert pm.parse_value("1234.56789")[0] == 1234.56789


@pytest.mark.parametrize("header, expected", [
    ("Range (WLTP)", ("Range (WLTP)", None)),
    ("Price (MSRP)", ("Price (MSRP)", None)),
    ("Consumption (combined)", ("Consumption (combined)", None)),
    ("Range (furlongs)", ("Range (furlongs)", None)),
    ("Range (WLTP) (km)", ("Range (WLTP)", "km")),
    ("Speed (km/h)", ("Speed", "km/h")),
    ("Price ($)", ("Price", "$")),
    ("Preis (EUR)", ("Preis", "EUR")),
    ("Rating (out of 5)", ("Rating", "out of 5")),
])
def test_header_bracket_is_a_unit_only_when_known(header, expected):
    assert pm.split_header_unit(header) == expected


def test_header_qualifiers_stay_in_the_header(tmp_path):
    path = _write(tmp_path, "q.csv", "name,Range (WLTP),Price (MSRP),Currency,Consumption (combined)\n"
                                     "Golf,410 km,39000,EUR,5.6\nBorn,420,41000,EUR,15.1 kWh/100km\n")
    matrix = pm.build_matrix([path])
    labels = {c["key"]: c["label"] for c in matrix["columns"]}
    assert labels["range (wltp)"] == "Range (WLTP)" and labels["price (msrp)"] == "Price (MSRP)"
    assert "price" not in labels
    golf, born = _product(matrix, "Golf")["cells"], _product(matrix, "Born")["cells"]
    assert (born["range (wltp)"]["value"], born["range (wltp)"]["unit"]) == (420, None)
    assert (golf["consumption (combined)"]["value"], golf["consumption (combined)"]["unit"]) == (5.6, None)
    assert not any(w["code"] == "unit_mismatch" for w in matrix["warnings"])
    payload, notes = pm.build_jsonld(matrix)
    items = [e["item"] for e in payload["itemListElement"]]
    # An MSRP is not the selling price: no Offer, a note instead, and not an attribute either.
    assert not any("offers" in i for i in items)
    assert [n["code"] for n in notes] == ["list_price_not_emitted"] * 2
    assert "StrikethroughPrice" in notes[0]["message"]
    names = [p["name"] for i in items for p in i["additionalProperty"]]
    assert "Price (MSRP)" not in names
    units = [p.get("unitText") for i in items for p in i["additionalProperty"]]
    assert "WLTP" not in units and "combined" not in units
    md = pm.render_markdown(matrix)
    assert "| Product | Range (WLTP) | Price (MSRP, EUR) | Consumption (combined) |" in md


def test_stated_header_unit_stays_visible_when_cells_are_text(tmp_path):
    path = _write(tmp_path, "s.csv", "Name;Preis (EUR);Größe (cm)\nGolf;39.990;12,5\nBorn;41.990;13,5\n")
    matrix = pm.build_matrix([path])
    labels = [c["label"] for c in matrix["columns"]]
    assert labels == ["Preis (EUR)", "Größe (cm)"]
    assert "| Product | Preis (EUR) | Größe (cm) |" in pm.render_markdown(matrix)
    assert all(c["unit"] is None for c in matrix["columns"])


def test_requested_column_matches_a_qualified_header(tmp_path):
    path = _write(tmp_path, "q.csv", "name,Range (WLTP),Note\nA,410,x\n")
    matrix = pm.build_matrix([path], columns=["Range"])
    assert [c["label"] for c in matrix["columns"]] == ["Range (WLTP)"]


def test_plain_json_with_nested_type_keeps_every_row(tmp_path):
    data = {"products": [{"name": "Golf", "Range (km)": 410,
                          "similar": {"@type": "Product", "name": "Injected Row"}},
                         {"name": "Born", "Range (km)": 420}]}
    matrix = pm.build_matrix([_write(tmp_path, "plain.json", data)])
    assert [p["name"] for p in matrix["products"]] == ["Golf", "Born"]
    assert [p["cells"]["range"]["value"] for p in matrix["products"]] == [410, 420]
    assert matrix["warnings"]  # the nested object is reported, never silently dropped
    assert "Injected Row" not in json.dumps(matrix["products"])


def test_list_of_jsonld_nodes_is_jsonld(tmp_path):
    data = [{"@context": "https://schema.org", "@type": "Product", "name": "A",
             "offers": {"@type": "Offer", "price": "10", "priceCurrency": "EUR"}},
            {"@type": "Product", "name": "B"}]
    matrix = pm.build_matrix([_write(tmp_path, "l.json", data)])
    assert [p["name"] for p in matrix["products"]] == ["A", "B"]
    assert _product(matrix, "A")["cells"]["price"]["unit"] == "EUR"
    assert "@type" not in {c["key"] for c in matrix["columns"]}


def test_mixed_list_reads_every_entry_with_a_warning(tmp_path):
    data = [{"name": "Plain", "Range (km)": 400}, {"@type": "Product", "name": "Linked"}]
    matrix = pm.build_matrix([_write(tmp_path, "m.json", data)])
    assert [p["name"] for p in matrix["products"]] == ["Plain", "Linked"]
    assert matrix["warning_counts"]["mixed_input"] == 1
    assert _product(matrix, "Linked")["source"].endswith("m.json#/1")


def test_jsonld_products_inside_an_unknown_wrapper_are_read_with_path(tmp_path):
    path = _write(tmp_path, "w.json", {"data": {"items": [{"@type": "Product", "name": "W"}]}})
    with pytest.raises(pm.InputError) as caught:
        pm.build_matrix([path])
    assert caught.value.candidates == ["data.items"]
    matrix = pm.build_matrix([path], json_path="data.items")
    assert [p["name"] for p in matrix["products"]] == ["W"]
    assert matrix["products"][0]["source"].endswith("w.json#/data/items/0")


def test_markdown_neutralises_entities_strikethrough_and_bare_urls(tmp_path):
    data = [{"name": "&lt;img&gt; ~~x~~ https://auto.example/a", "Note": "see www.example.com & more"}]
    md = pm.render_markdown(pm.build_matrix([_write(tmp_path, "m.json", data)]))
    row = next(line for line in md.splitlines() if line.startswith("| \\&lt;"))
    assert "\\&lt;img\\&gt;" in row and "\\~\\~x\\~\\~" in row
    assert "https\\://auto.example/a" in row and "www\\.example.com \\& more" in row
    assert "https://" not in row and "www." not in row.replace("www\\.", "")


def test_invalid_https_url_message_names_the_real_problem(tmp_path):
    data = [{"name": "A", "url": "https://a.example/has space"}, {"name": "B", "url": "ftp://b.example/"}]
    messages = [w["message"] for w in pm.build_matrix([_write(tmp_path, "u.json", data)])["warnings"]
                if w["code"] == "invalid_url"]
    assert any("not a valid http(s) URL" in m and "'A'" in m for m in messages)
    assert any("is not http(s)" in m and "'B'" in m for m in messages)


def test_csv_field_size_limit_is_restored(tmp_path):
    import csv
    original = csv.field_size_limit(131072)  # the stdlib default
    try:
        pm.build_matrix([_write(tmp_path, "a.csv", "name,Note\nA,x\n")])
        assert csv.field_size_limit() == 131072
    finally:
        csv.field_size_limit(original)


def test_utf16_without_bom_with_non_ascii_text_gets_the_nul_hint(tmp_path):
    path = tmp_path / "le.csv"
    path.write_bytes("name,Range\nÄ,1\nŽ,2\n".encode("utf-16-le"))
    with pytest.raises(pm.InputError, match="NUL"):
        pm.build_matrix([str(path)])


def test_module_docstring_lists_jsonld_notes():
    assert "jsonld_notes" in pm.__doc__


# ---------------------------------------------------------------------------
# Third fix-up after the second recheck: glued codes in sets, qualified
# prices, unknown JSON wrappers, and smaller points
# ---------------------------------------------------------------------------

def test_glued_codes_in_a_set_stay_text(tmp_path):
    # Drumstick sizes, 3/5-door bodies, iPhone models and pencil grades.
    path = _write(tmp_path, "s.csv", "name,Size,Body,Model,Grade\nOne,5A,3d,5s,2B\nTwo,7A,5d,6s,4B\n")
    matrix = pm.build_matrix([path])
    cells = {p["name"]: p["cells"] for p in matrix["products"]}
    assert [cells[n]["size"]["value"] for n in ("One", "Two")] == ["5A", "7A"]
    assert [cells[n]["body"]["value"] for n in ("One", "Two")] == ["3d", "5d"]
    assert [cells[n]["model"]["value"] for n in ("One", "Two")] == ["5s", "6s"]
    assert [cells[n]["grade"]["value"] for n in ("One", "Two")] == ["2B", "4B"]
    assert all(c["unit"] is None for c in matrix["columns"])
    assert matrix["warning_counts"]["glued_unit"] == 8
    md = pm.render_markdown(matrix)
    assert "| Product | Size | Body | Model | Grade |" in md and "| One | 5A | 3d | 5s | 2B |" in md
    payload, _notes = pm.build_jsonld(matrix)
    assert "unitText" not in json.dumps(payload)


def test_glued_unit_needs_a_spaced_or_stated_unit_in_the_column(tmp_path):
    path = _write(tmp_path, "g.csv", "name,Weight,Cable,Charge,Pack\nA,5g,2m,3h,5g\nB,10 g,1.8m,4h,7g\n"
                                     "C,12g,2 m,,\n")
    matrix = pm.build_matrix([path])
    cells = {p["name"]: p["cells"] for p in matrix["products"]}
    assert [(cells[n]["weight"]["value"], cells[n]["weight"]["unit"]) for n in "ABC"] == [
        (5, "g"), (10, "g"), (12, "g")]
    assert [cells[n]["cable"]["value"] for n in "ABC"] == [2, 1.8, 2]
    assert [cells[n]["charge"]["value"] for n in "AB"] == ["3h", "4h"]
    assert [cells[n]["pack"]["value"] for n in "AB"] == ["5g", "7g"]  # two glued cells are no evidence
    data = [{"name": "X", "Weight": {"value": "5g", "unit": "g"}}, {"name": "Y", "Weight": "7g"}]
    matrix = pm.build_matrix([_write(tmp_path, "w.json", data)])
    assert [_product(matrix, n)["cells"]["weight"]["value"] for n in "XY"] == [5, 7]  # X states g


def test_differently_qualified_prices_keep_their_own_columns(tmp_path):
    p3 = _write(tmp_path, "p3.csv", "name,Price,Currency\nPolo,25000,EUR\n")
    p1 = _write(tmp_path, "p1.csv", "name,Price (MSRP),Currency\nGolf,39000,EUR\n")
    p2 = _write(tmp_path, "p2.csv", "name,Price (sale),Currency\nBorn,35000,EUR\n")
    matrix = pm.build_matrix([p3, p1, p2])
    columns = {c["key"]: c for c in matrix["columns"]}
    assert [c["label"] for c in matrix["columns"]] == ["Price", "Price (MSRP)", "Price (sale)"]
    assert columns["price (msrp)"]["price_role"] == "list"
    assert columns["price (sale)"]["price_role"] == "selling"
    assert _product(matrix, "Polo")["cells"]["price"]["value"] == 25000
    assert _product(matrix, "Polo")["cells"]["price (msrp)"]["status"] == "unknown"
    md = pm.render_markdown(matrix)
    assert "| Product | Price (EUR) | Price (MSRP, EUR) | Price (sale, EUR) |" in md
    assert "| Polo | 25000 | Unknown | Unknown |" in md
    payload, notes = pm.build_jsonld(matrix)
    offers = {e["item"]["name"]: e["item"].get("offers") for e in payload["itemListElement"]}
    assert offers == {"Polo": {"@type": "Offer", "price": 25000, "priceCurrency": "EUR"},
                      "Golf": None,
                      "Born": {"@type": "Offer", "price": 35000, "priceCurrency": "EUR"}}
    assert [n["code"] for n in notes] == ["list_price_not_emitted"]


def test_msrp_and_sale_in_one_row_emit_the_sale_price_only(tmp_path):
    path = _write(tmp_path, "p4.csv", "name,Price (MSRP),Price (sale),Currency\nGolf,39000,35000,EUR\n")
    matrix = pm.build_matrix([path])
    assert "duplicate_value" not in matrix["warning_counts"]
    payload, notes = pm.build_jsonld(matrix)
    item = payload["itemListElement"][0]["item"]
    assert item["offers"] == {"@type": "Offer", "price": 35000, "priceCurrency": "EUR"}
    assert "39000" not in json.dumps(item)
    assert [n["code"] for n in notes] == ["list_price_not_emitted"]


def test_two_different_selling_prices_are_not_guessed_between(tmp_path):
    path = _write(tmp_path, "p.csv", "name,Price,Price (sale),Currency\nGolf,39000,35000,EUR\n"
                                     "Born,30000,30000,EUR\n")
    payload, notes = pm.build_jsonld(pm.build_matrix([path]))
    offers = {e["item"]["name"]: e["item"].get("offers") for e in payload["itemListElement"]}
    assert offers["Golf"] is None
    assert offers["Born"] == {"@type": "Offer", "price": 30000, "priceCurrency": "EUR"}
    assert [n["code"] for n in notes] == ["price_ambiguous"]


@pytest.mark.parametrize("qualifier, role", [
    ("sale", "selling"), ("current", "selling"), ("US$", "selling"), ("EUR incl. VAT", "selling"),
    ("EUR, incl. VAT", "selling"), ("inkl. MwSt.", "selling"),
    ("MSRP", "list"), ("RRP", "list"), ("list", "list"), ("was", "list"), ("MSRP, EUR", "list"),
    ("strikethrough", "list"), ("RRP, incl. VAT", "list"),
    ("excl. VAT", "other"), ("2024", "other"), ("from", "other"), ("each", "other"), ("usd", "other"),
    ("MSRP, 2024", "other"),
])
def test_price_qualifier_role(qualifier, role):
    assert pm._price_role(qualifier) == role


def test_qualifier_and_unit_share_one_bracket(tmp_path):
    path = _write(tmp_path, "r.csv", "name,Range (WLTP) (km),Price (MSRP) (EUR)\nA,410,39000\nB,420,41000\n")
    matrix = pm.build_matrix([path])
    assert [pm.column_header(c) for c in matrix["columns"]] == ["Range (WLTP, km)", "Price (MSRP, EUR)"]
    assert "(MSRP) (EUR)" not in pm.render_html(matrix)


def test_requested_qualified_price_column_is_not_the_plain_price(tmp_path):
    path = _write(tmp_path, "p.csv", "name,Price,Price (MSRP),Currency\nGolf,35000,39000,EUR\n")
    matrix = pm.build_matrix([path], columns=["Price (MSRP)"])
    assert [c["key"] for c in matrix["columns"]] == ["price (msrp)"]


def test_unknown_wrapper_with_path_keeps_plain_rows_over_a_nested_product(tmp_path):
    data = {"data": {"items": [{"name": "Golf", "Range (km)": 410,
                                "similar": {"@type": "Product", "name": "Injected Row"}},
                               {"name": "Born", "Range (km)": 420}]}}
    path = _write(tmp_path, "wrap.json", data)
    with pytest.raises(pm.InputError, match="--path data.items"):
        pm.build_matrix([path])
    matrix = pm.build_matrix([path], json_path="data.items")
    assert [p["name"] for p in matrix["products"]] == ["Golf", "Born"]
    assert [p["cells"]["range"]["value"] for p in matrix["products"]] == [410, 420]
    assert "Injected Row" not in json.dumps(matrix["products"])
    assert "wrapped_input" not in matrix["warning_counts"]
    assert _product(matrix, "Born")["source"].endswith("wrap.json#/data/items/1")


def test_unknown_wrapper_with_only_a_nested_product_is_read_with_path(tmp_path):
    path = _write(tmp_path, "w.json", {"data": {"page": {"@type": "Product", "name": "W"}}})
    with pytest.raises(pm.InputError) as caught:
        pm.build_matrix([path])
    assert caught.value.candidates == ["data.page"]
    matrix = pm.build_matrix([path], json_path="data.page")
    assert [p["name"] for p in matrix["products"]] == ["W"]


@pytest.mark.parametrize("top", [{"@context": "https://schema.org"}, {"@type": "ItemList"}])
def test_plain_products_under_a_jsonld_top_level_are_read(tmp_path, top):
    data = dict(top, products=[{"name": "Golf", "Range (km)": 410}, {"name": "Born", "Range (km)": 420}])
    matrix = pm.build_matrix([_write(tmp_path, "c.json", data)])
    assert [p["name"] for p in matrix["products"]] == ["Golf", "Born"]
    assert matrix["warning_counts"]["wrapped_input"] == 1
    assert _product(matrix, "Golf")["source"].endswith("c.json#/products/0")


def test_jsonld_top_level_with_no_product_still_reports_nothing_read(tmp_path):
    data = {"@context": "https://schema.org", "@graph": [{"@type": "Organization", "name": "Org"}]}
    matrix = pm.build_matrix([_write(tmp_path, "o.json", data)])
    assert not matrix["ok"] and "wrapped_input" not in matrix["warning_counts"]


def test_markdown_stops_email_autolinks(tmp_path):
    data = [{"name": "A", "Note": "mail me@evil.example now"}]
    md = pm.render_markdown(pm.build_matrix([_write(tmp_path, "e.json", data)]))
    assert "me\\@evil" in md and "me@evil" not in md


@pytest.mark.parametrize("raw", ["-0", "-0.0", "-0 kg", -0.0])
def test_negative_zero_is_plain_zero(tmp_path, raw):
    value = pm.parse_value(raw)[0]
    assert value == 0 and str(value) in ("0", "0.0")
    matrix = pm.build_matrix([_write(tmp_path, "z.json", [{"name": "A", "Z": raw}])])
    assert "-0" not in json.dumps(matrix["products"][0]["cells"]["z"]["value"])
    assert "-0" not in json.dumps(pm.build_jsonld(matrix)[0])


# ---------------------------------------------------------------------------
# Fourth fix-up: no wrapper guessing (--path), unreadable and strikethrough prices
# ---------------------------------------------------------------------------

MULTI_LISTS = {"data": {"products": [{"name": "Golf", "price": 30}, {"name": "Born", "price": 35}],
                        "breadcrumbs": [{"name": "Home", "url": "/"}, {"name": "Cars", "url": "/cars"}],
                        "filters": [{"name": "Color", "options": ["red"]}]}}


def test_wrapper_with_several_lists_is_not_guessed(tmp_path):
    path = _write(tmp_path, "multi_lists.json", MULTI_LISTS)
    with pytest.raises(pm.InputError) as caught:
        pm.build_matrix([path])
    assert caught.value.candidates == ["data.products", "data.breadcrumbs", "data.filters"]
    assert "--path data.products" in str(caught.value)
    result = _run(path)
    assert result.returncode == 2
    data = json.loads(result.stdout)
    assert data["ok"] is False and data["candidates"] == ["data.products", "data.breadcrumbs", "data.filters"]
    assert "Home" not in result.stdout
    matrix = pm.build_matrix([path], json_path="data.products")
    assert [p["name"] for p in matrix["products"]] == ["Golf", "Born"]
    result = _run(path, "--path", "data.products", "--format", "jsonld")
    assert result.returncode == 0, result.stderr
    names = [e["item"]["name"] for e in json.loads(result.stdout)["itemListElement"]]
    assert names == ["Golf", "Born"]


def test_unnamed_entry_never_turns_a_sub_list_into_rows(tmp_path):
    data = {"data": {"items": [{"name": "Golf", "variants": [{"name": "Red", "price": 1},
                                                             {"name": "Blue", "price": 2}]},
                               {"title": "Born", "price": 35}]}}
    path = _write(tmp_path, "unnamed.json", data)
    with pytest.raises(pm.InputError) as caught:
        pm.build_matrix([path])
    assert caught.value.candidates == ["data.items"]  # the variants list is never offered
    matrix = pm.build_matrix([path], json_path="data.items")
    assert [p["name"] for p in matrix["products"]] == ["Golf"]
    assert matrix["warning_counts"]["missing_name"] == 1
    assert "Red" not in json.dumps(matrix["products"])


def test_top_level_items_key_is_read_and_two_known_keys_are_not_chosen_between(tmp_path):
    matrix = pm.build_matrix([_write(tmp_path, "i.json", {"items": [{"name": "A", "x": 1}]})])
    assert [p["name"] for p in matrix["products"]] == ["A"]
    assert "wrapped_input" not in matrix["warning_counts"]
    both = _write(tmp_path, "b.json", {"products": [{"name": "A"}], "items": [{"name": "B"}]})
    with pytest.raises(pm.InputError) as caught:
        pm.build_matrix([both])
    assert caught.value.candidates == ["products", "items"]
    assert [p["name"] for p in pm.build_matrix([both], json_path="items")["products"]] == ["B"]


@pytest.mark.parametrize("bad", ["data.*", "data..products", "data[0]", "$.data.products", "", " ", ".data"])
def test_path_must_be_a_plain_dot_path(tmp_path, bad):
    path = _write(tmp_path, "m.json", MULTI_LISTS)
    with pytest.raises(pm.InputError):
        pm.build_matrix([path], json_path=bad)


def test_path_errors_name_the_missing_key_and_non_lists(tmp_path):
    path = _write(tmp_path, "m.json", MULTI_LISTS)
    with pytest.raises(pm.InputError, match="data has no 'product'"):
        pm.build_matrix([path], json_path="data.product")
    with pytest.raises(pm.InputError, match="not a list of products"):
        pm.build_matrix([path], json_path="data")
    with pytest.raises(pm.InputError, match="not a list of products"):
        pm.build_matrix([path], json_path="data.products.0.name")
    pages = _write(tmp_path, "p.json", {"pages": [{"items": [{"name": "A"}]}]})
    matrix = pm.build_matrix([pages], json_path="pages.0.items")
    assert [p["name"] for p in matrix["products"]] == ["A"]
    assert matrix["products"][0]["source"].endswith("p.json#/pages/0/items/0")
    result = _run(path, "--path", "data.*")
    assert result.returncode == 2 and json.loads(result.stdout)["ok"] is False


def test_unreadable_selling_price_gives_no_offer_and_no_fallback(tmp_path):
    path = _write(tmp_path, "eu.csv", "name;Price;Price (sale);Currency\nGolf;35;29,90;EUR\nBorn;40;;EUR\n")
    matrix = pm.build_matrix([path])
    assert _product(matrix, "Golf")["cells"]["price (sale)"]["value"] == "29,90"
    assert any(w["code"] == "ambiguous_number" and "--decimal comma" in w["message"]
               for w in matrix["warnings"])
    payload, notes = pm.build_jsonld(matrix)
    offers = {e["item"]["name"]: e["item"].get("offers") for e in payload["itemListElement"]}
    assert offers == {"Golf": None, "Born": {"@type": "Offer", "price": 40, "priceCurrency": "EUR"}}
    assert [n["code"] for n in notes] == ["price_unreadable"]
    assert "'Price (sale)'" in notes[0]["message"]
    comma = pm.build_jsonld(pm.build_matrix([path], decimal="comma"))[0]
    assert comma["itemListElement"][0]["item"].get("offers") is None  # 35 vs 29.9: price_ambiguous


@pytest.mark.parametrize("sale", ["$30", "35.000", "thirty"])
def test_sale_price_without_a_readable_value_blocks_the_plain_price(tmp_path, sale):
    path = _write(tmp_path, "s.csv", f"name,Price,Price (sale),Currency\nA,35,{sale},EUR\n")
    payload, notes = pm.build_jsonld(pm.build_matrix([path]))
    assert "offers" not in payload["itemListElement"][0]["item"]
    assert "price_unreadable" in [n["code"] for n in notes]


def _offer_ld(specs, price=None):
    offer = {"@type": "Offer", "priceCurrency": "EUR", "priceSpecification": specs}
    if price is not None:
        offer["price"] = price
    return {"@context": "https://schema.org", "@type": "Product", "name": "Golf", "offers": offer}


@pytest.mark.parametrize("price_type", ["https://schema.org/StrikethroughPrice", "StrikethroughPrice",
                                        "http://schema.org/ListPrice", "ListPrice", "schema:ListPrice",
                                        {"@id": "https://schema.org/StrikethroughPrice"}])
def test_jsonld_strikethrough_price_specification_is_not_the_price(tmp_path, price_type):
    data = _offer_ld([{"@type": "UnitPriceSpecification", "priceType": price_type, "price": 39000},
                      {"@type": "UnitPriceSpecification", "price": 35000, "priceCurrency": "EUR"}])
    matrix = pm.build_matrix([_write(tmp_path, "specld.json", data)])
    assert matrix["products"][0]["cells"]["price"]["value"] == 35000
    assert matrix["warning_counts"]["list_price_skipped"] == 1
    item = pm.build_jsonld(matrix)[0]["itemListElement"][0]["item"]
    assert item["offers"]["price"] == 35000 and "39000" not in json.dumps(item)


def test_jsonld_only_a_strikethrough_price_gives_no_price(tmp_path):
    data = _offer_ld([{"@type": "UnitPriceSpecification", "priceType": "StrikethroughPrice", "price": 39000}])
    matrix = pm.build_matrix([_write(tmp_path, "s.json", data)])
    assert matrix["products"][0]["cells"].get("price", {"status": "unknown"})["status"] == "unknown"
    assert "offers" not in pm.build_jsonld(matrix)[0]["itemListElement"][0]["item"]
    sale = _offer_ld([{"@type": "UnitPriceSpecification", "priceType": "SalePrice", "price": 30000}])
    sale_matrix = pm.build_matrix([_write(tmp_path, "sale.json", sale)])
    assert sale_matrix["products"][0]["cells"]["price"]["value"] == 30000


def test_list_price_note_only_for_list_price_qualifiers(tmp_path):
    path = _write(tmp_path, "w.csv", "name,Price (from),Price (each),Price (was),Price (MSRP),Price (2024),"
                                     "Currency\nA,10,11,13,15,14,EUR\n")
    notes = pm.build_jsonld(pm.build_matrix([path]))[1]
    assert [n["code"] for n in notes] == ["price_qualifier_not_selling", "price_qualifier_not_selling",
                                          "list_price_not_emitted", "list_price_not_emitted",
                                          "price_qualifier_not_selling"]
    assert all("Strikethrough" not in n["message"] for n in notes if n["code"] == "price_qualifier_not_selling")


def test_requested_price_names_the_qualified_candidates(tmp_path):
    path = _write(tmp_path, "p4.csv", "name,Price (MSRP),Price (sale),Currency\nGolf,39000,35000,EUR\n")
    matrix = pm.build_matrix([path], columns=["Price"])
    message = next(w["message"] for w in matrix["warnings"] if w["code"] == "unknown_column")
    assert "'Price (MSRP)'" in message and "'Price (sale)'" in message and "not in the data" not in message


# ---------------------------------------------------------------------------
# Fifth fix-up: ragged CSV rows, untyped JSON-LD lists, path and seat nits
# ---------------------------------------------------------------------------

RAGGED_HEADER_CSV = "name,Price (MSRP, EUR),Price (EUR),Range (km)\nGolf,39000,35000,410\n"
RAGGED_ROW_CSV = "name,Price (EUR),Range (km),Seats\nGolf,35,490,410,5\nBorn,37990,424,5\n"


def test_csv_with_an_unquoted_comma_header_is_not_shifted(tmp_path):
    path = _write(tmp_path, "ragged2.csv", RAGGED_HEADER_CSV)
    with pytest.raises(pm.InputError, match=r"no row has the header's 5 cells.*'Price \(MSRP'"):
        pm.build_matrix([path])
    result = _run(path, "--format", "jsonld")
    assert result.returncode == 2 and "410" not in result.stdout
    data = json.loads(_run(path).stdout)
    assert data["ok"] is False and "Quote any header" in data["error"]


def test_csv_row_with_extra_cells_is_skipped_with_a_warning(tmp_path):
    path = _write(tmp_path, "ragged.csv", RAGGED_ROW_CSV)
    matrix = pm.build_matrix([path])
    assert [p["name"] for p in matrix["products"]] == ["Born"]
    assert matrix["warning_counts"]["row_length"] == 1
    warning = next(w for w in matrix["warnings"] if w["code"] == "row_length")
    assert "Row 2 has 5 cells but the header has 4" in warning["message"]
    assert warning["source"].endswith("ragged.csv#row=2")
    assert _product(matrix, "Born")["cells"]["seats"]["value"] == 5
    names = [e["item"]["name"] for e in pm.build_jsonld(matrix)[0]["itemListElement"]]
    assert names == ["Born"]


def test_csv_short_row_is_skipped_not_padded(tmp_path):
    path = _write(tmp_path, "short.csv", "name,Price (EUR),Range (km)\nGolf,410\nBorn,37990,424\n")
    matrix = pm.build_matrix([path])
    assert [p["name"] for p in matrix["products"]] == ["Born"]
    assert "Row 2 has 2 cells but the header has 3" in matrix["warnings"][0]["message"]


def test_quoted_comma_header_reads_back_as_the_script_prints_it(tmp_path):
    import csv
    import io
    first = pm.build_matrix([_write(tmp_path, "q.csv", "name,Price (MSRP) (EUR),Range (km)\nGolf,39000,410\n")])
    headers = [pm.column_header(c) for c in first["columns"]]
    assert headers == ["Price (MSRP, EUR)", "Range (km)"]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["name", *headers])
    writer.writerow(["Golf", 39000, 410])
    assert '"Price (MSRP, EUR)"' in buffer.getvalue()
    again = pm.build_matrix([_write(tmp_path, "q2.csv", buffer.getvalue())])
    assert "row_length" not in again["warning_counts"]
    assert [pm.column_header(c) for c in again["columns"]] == headers
    assert [c["value"] for c in again["products"][0]["cells"].values()] == [39000, 410]


def test_csv_model_column_is_the_name_only_without_a_name_column(tmp_path):
    matrix = pm.build_matrix([_write(tmp_path, "m.csv", "Model,Range (km)\nID.3,426\n")])
    assert [p["name"] for p in matrix["products"]] == ["ID.3"]
    assert matrix["warning_counts"]["name_column"] == 1
    both = pm.build_matrix([_write(tmp_path, "b.csv", "Name,Model,Range (km)\nGolf,GTI,410\n")])
    assert [p["name"] for p in both["products"]] == ["Golf"]
    assert both["products"][0]["cells"]["model"]["value"] == "GTI"
    assert "name_column" not in both["warning_counts"]


BREADCRUMB_LD = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
    {"position": 1, "name": "Home", "item": "https://e.com/"},
    {"position": 2, "name": "Cars", "item": "https://e.com/cars"}]}


@pytest.mark.parametrize("data", [
    BREADCRUMB_LD,
    {"@context": "https://schema.org", "@type": "ItemList",
     "itemListElement": [{"position": 1, "name": "A", "url": "https://e.com/a"}]},
    {"@context": "https://schema.org", "items": [{"name": "A"}]},
])
def test_untyped_jsonld_list_never_becomes_rows(tmp_path, data):
    path = _write(tmp_path, "bc.json", data)
    key = "items" if "items" in data else "itemListElement"
    with pytest.raises(pm.InputError) as caught:
        pm.build_matrix([path])
    assert caught.value.candidates == [key]
    result = _run(path)
    assert result.returncode == 2
    out = json.loads(result.stdout)
    assert out["ok"] is False and out["candidates"] == [key] and f"--path {key}" in out["error"]
    assert "products" not in out
    # The user can still read it on purpose.
    named = pm.build_matrix([path], json_path=key)
    assert named["ok"] and "wrapped_input" not in named["warning_counts"]


def test_breadcrumb_list_gives_no_home_or_cars_rows(tmp_path):
    result = _run(_write(tmp_path, "bc.json", BREADCRUMB_LD), "--format", "jsonld")
    assert result.returncode == 2 and "Home" not in result.stdout and "Cars" not in result.stdout


def test_jsonld_typed_list_items_are_still_read(tmp_path):
    data = {"@context": "https://schema.org", "@type": "ItemList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "item": {"@type": "Product", "name": "Golf"}}]}
    matrix = pm.build_matrix([_write(tmp_path, "il.json", data)])
    assert [p["name"] for p in matrix["products"]] == ["Golf"]


def test_nested_graph_wrapper_is_a_candidate(tmp_path):
    path = _write(tmp_path, "g.json", {"data": {"@graph": [{"@type": "Product", "name": "G"}]},
                                       "meta": {"@graph": [{"@type": "Organization", "name": "O"}]}})
    with pytest.raises(pm.InputError) as caught:
        pm.build_matrix([path])
    assert caught.value.candidates == ["data"]
    assert [p["name"] for p in pm.build_matrix([path], json_path="data")["products"]] == ["G"]


@pytest.mark.parametrize("index", ["²", "０", "٠"])
def test_path_index_is_ascii_digits_only(tmp_path, index):
    path = _write(tmp_path, "p.json", {"data": {"pages": [[{"name": "A"}]]}})
    with pytest.raises(pm.InputError, match="has no"):
        pm.build_matrix([path], json_path=f"data.pages.{index}")
    result = _run(path, "--path", f"data.pages.{index}")
    assert result.returncode == 2 and "Traceback" not in result.stderr
    assert [p["name"] for p in pm.build_matrix([path], json_path="data.pages.0")["products"]] == ["A"]


def test_candidate_keys_with_control_characters_are_not_offered(tmp_path):
    path = _write(tmp_path, "c.json", {"data": {"x\u001bq\u200by": [{"name": "A"}], "ok": [{"name": "B"}]}})
    with pytest.raises(pm.InputError) as caught:
        pm.build_matrix([path])
    assert caught.value.candidates == ["data.ok"]


def test_vehicle_seating_capacity_is_read_as_seats(tmp_path):
    data = {"@context": "https://schema.org", "@type": "Car", "name": "ID.3", "vehicleSeatingCapacity": 5}
    matrix = pm.build_matrix([_write(tmp_path, "car.json", data)])
    assert matrix["products"][0]["cells"]["seats"]["value"] == 5


def test_no_product_output_has_an_error_key(tmp_path):
    path = _write(tmp_path, "o.json", {"@context": "https://schema.org",
                                       "@graph": [{"@type": "Organization", "name": "Org"}]})
    matrix = pm.build_matrix([path])
    assert matrix["ok"] is False and matrix["error"] == pm.NO_PRODUCT_ERROR
    result = _run(path)
    assert result.returncode == 2 and json.loads(result.stdout)["error"] == pm.NO_PRODUCT_ERROR
    ok = pm.build_matrix([_write(tmp_path, "a.json", [{"name": "A"}])])
    assert "error" not in ok
