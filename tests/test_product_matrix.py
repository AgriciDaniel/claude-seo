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
    'Model A,Acme,"34,990",410,58,DC 135 kW,https://example.com/a\n'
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
    ("34,990", 34990, None),
    ("1,299.50 EUR", 1299.5, "EUR"),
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
    assert data["inputs"] == [{"path": path, "products": 3}]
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
