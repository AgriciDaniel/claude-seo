#!/usr/bin/env python3
"""
Build a product comparison matrix from data the user already has.

GEO context: AI search engines often answer "X vs Y" and "best X for Y"
questions from pages that compare options side by side. A clear comparison
table (one header row, units in the header, one product per row or column)
is easy for them to extract and cite. This script builds that table from
real data only. It never looks anything up and never invents a value.

Inputs (one or more files, mixed freely):

  .csv            one product per row. A ``name`` (or ``product``) column is
                  required. Reserved columns: url, brand, sku, mpn, gtin
                  (gtin8/12/13/14, ean, upc), price, currency, availability,
                  rating, review count. Every other column is an attribute.
                  A unit goes in the header: ``Range (km)`` or
                  ``Weight [kg]``.
  .json           a list of product objects, or ``{"products": [...]}``.
                  Keys work like CSV columns; an ``attributes`` object is
                  read too. A value may be ``{"value": 400, "unit": "km",
                  "source": "https://..."}`` to carry its own unit and source.
  .json / .jsonld JSON-LD holding Schema.org Product nodes (Product and its
                  subtypes such as Car), or the JSON output of
                  ``parse_html.py --json`` or ``render_page.py --json``.
  .html / .htm    a saved page (for example from ``render_page.py
                  --output``). Its JSON-LD is read with ``parse_html.py``.

No network access: to read a live page, fetch it first with
``render_page.py`` or ``parse_html.py --url`` (both go through
``url_safety.py``) and pass the saved output here.

Rules:
  - A value the source does not state stays empty: ``value`` is null and
    ``status`` is ``unknown``. Missing markers ("", "n/a", "-", "?",
    "unknown", "tbd" and the like) count as not stated.
  - Every cell keeps its ``source``: the input file plus a locator (CSV row
    and column, or a JSON pointer into the file).
  - Units are never converted. A cell whose unit differs from its column's
    header unit keeps its own unit and adds a ``unit_mismatch`` warning; a
    column with mixed units shows the unit in each cell instead of the
    header.
  - Prices keep the currency the source gives. A bare symbol such as "$" is
    kept as written and is not mapped to a currency code.
  - JSON-LD output (ItemList of Product) carries only known values. Google
    product rich results only support pages that focus on a single product,
    so this markup is for entity clarity on a comparison page, not a rich
    result, and it must match the table visible on that page.

Usage::

    python scripts/product_matrix.py products.csv
    python scripts/product_matrix.py products.csv page-a.json page-b.html \\
        --format markdown --caption "Compact EVs compared" --as-of 2026-12-01
    python scripts/product_matrix.py products.json --format html --orientation columns
    python scripts/product_matrix.py products.csv --format jsonld --output matrix.jsonld

Output: JSON by default (``--format json``) with keys ``ok``, ``inputs``,
``columns``, ``products``, ``warnings`` and ``summary``. ``--format
markdown``, ``html`` and ``jsonld`` print the rendered table or markup.
Exit code 0 on success, 2 when no product could be read or an input is
invalid.
"""

from __future__ import annotations

import argparse
import csv
import html
import io
import json
import os
import re
import sys
import unicodedata
from typing import Any, Optional

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from schema_ecommerce_validate import (  # noqa: E402
    _as_dicts,
    _node_types,
    _reference_resolver,
)

MAX_INPUT_BYTES = 5 * 1024 * 1024
MAX_PRODUCTS = 200
MAX_ATTRIBUTES = 100
MAX_CELL_CHARS = 300

UNKNOWN_LABEL = "Unknown"

# Lower-cased, whitespace-collapsed cell text that means "not stated". A cell
# made only of dash punctuation ("-", "--" and the typographic dashes) is
# treated the same way, see _is_missing.
_MISSING_MARKERS = frozenset({
    "", "n/a", "na", "n.a.", "?", "unknown",
    "null", "nil", "tbd", "tbc", "not available", "not stated",
})

# Schema.org Product and the subtypes a product page commonly uses.
_PRODUCT_TYPES = frozenset({
    "Product", "ProductModel", "IndividualProduct", "SomeProducts",
    "Vehicle", "Car", "Motorcycle", "BusOrCoach", "MotorizedBicycle",
})

_SCHEMA_AVAILABILITY = frozenset({
    "BackOrder", "Discontinued", "InStock", "InStoreOnly", "LimitedAvailability",
    "MadeToOrder", "OnlineOnly", "OutOfStock", "PreOrder", "PreSale",
    "Reserved", "SoldOut",
})

# Core columns: key -> (display label, aliases accepted in CSV/JSON headers).
_CORE_COLUMNS: dict[str, tuple[str, tuple[str, ...]]] = {
    "brand": ("Brand", ("brand", "manufacturer", "make")),
    "price": ("Price", ("price",)),
    "availability": ("Availability", ("availability", "stock")),
    "rating": ("Rating", ("rating", "rating value", "ratingvalue")),
    "review_count": ("Reviews", ("review count", "reviewcount", "reviews")),
}
_NAME_ALIASES = ("name", "product", "product name")
_URL_ALIASES = ("url", "link", "product url")
_CURRENCY_ALIASES = ("currency", "pricecurrency", "price currency")
_IDENTIFIER_ALIASES = {
    "sku": "sku", "mpn": "mpn", "gtin": "gtin", "gtin8": "gtin8",
    "gtin12": "gtin12", "gtin13": "gtin13", "gtin14": "gtin14",
    "ean": "gtin13", "upc": "gtin12",
}

# JSON-LD properties read as attributes: (path, label). A path is a list of
# property names walked through nested objects.
_JSONLD_ATTRIBUTES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("model",), "Model"),
    (("category",), "Category"),
    (("color",), "Color"),
    (("material",), "Material"),
    (("size",), "Size"),
    (("weight",), "Weight"),
    (("width",), "Width"),
    (("height",), "Height"),
    (("depth",), "Depth"),
    (("itemCondition",), "Condition"),
    (("aggregateRating", "ratingCount"), "Rating count"),
    (("bodyType",), "Body type"),
    (("fuelType",), "Fuel type"),
    (("vehicleEngine", "enginePower"), "Engine power"),
    (("vehicleEngine", "engineDisplacement"), "Engine displacement"),
    (("vehicleEngine", "engineType"), "Engine type"),
    (("vehicleTransmission",), "Transmission"),
    (("driveWheelConfiguration",), "Drive"),
    (("fuelConsumption",), "Fuel consumption"),
    (("fuelEfficiency",), "Fuel efficiency"),
    (("emissionsCO2",), "CO2 emissions"),
    (("accelerationTime",), "Acceleration time"),
    (("speed",), "Top speed"),
    (("cargoVolume",), "Cargo volume"),
    (("seatingCapacity",), "Seats"),
    (("numberOfDoors",), "Doors"),
    (("mileageFromOdometer",), "Mileage"),
    (("vehicleModelDate",), "Model year"),
)

_HEADER_UNIT = re.compile(r"^(?P<label>.*?)\s*(?:\((?P<p>[^()]{1,20})\)|\[(?P<b>[^\[\]]{1,20})\])\s*$")
_UNIT = r"[^\W\d_][\w/%°²³·.\-]{0,11}(?: [\w/%°²³·.\-]{1,11})?|%|°[CF]?|\"|'|[$€£¥]"
_CURRENCY_SYMBOLS = "$€£¥"


class InputError(ValueError):
    """An input file could not be read as product data."""


# ---------------------------------------------------------------------------
# Value parsing
# ---------------------------------------------------------------------------

def clean_text(value: Any) -> str:
    """Collapse whitespace, drop control and format characters, cap length."""
    text = "".join(
        " " if ch.isspace() else ch
        for ch in str(value)
        if ch.isspace() or unicodedata.category(ch) not in ("Cc", "Cf")
    )
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > MAX_CELL_CHARS:
        text = text[:MAX_CELL_CHARS].rstrip() + "..."
    return text


def _is_missing(text: str) -> bool:
    """True for a missing marker or a cell made only of dash characters."""
    return text.casefold() in _MISSING_MARKERS or all(unicodedata.category(ch) == "Pd" for ch in text)


def norm_key(label: str) -> str:
    """Matching key for a column label: case-folded, single spaces."""
    return re.sub(r"[\s_]+", " ", clean_text(label)).strip().casefold()


def split_header_unit(header: str) -> tuple[str, Optional[str]]:
    """``"Range (km)"`` -> ``("Range", "km")``; no unit -> ``(header, None)``."""
    header = clean_text(header)
    match = _HEADER_UNIT.match(header)
    if match and match.group("label"):
        return match.group("label"), (match.group("p") or match.group("b")).strip()
    return header, None


def _number_pattern(decimal_comma: bool) -> re.Pattern:
    if decimal_comma:
        num = r"[-+]?(?:\d{1,3}(?:[.  ]\d{3})+|\d+)(?:,\d+)?"
    else:
        num = r"[-+]?(?:\d{1,3}(?:[,  ]\d{3})+|\d+)(?:\.\d+)?"
    return re.compile(
        rf"^(?:(?P<pre>[{_CURRENCY_SYMBOLS}])\s?)?(?P<num>{num})(?:\s?(?P<unit>{_UNIT}))?$"
    )


def _to_number(text: str, decimal_comma: bool) -> int | float:
    if decimal_comma:
        text = text.replace(".", "").replace(" ", "").replace(" ", "").replace(",", ".")
    else:
        text = text.replace(",", "").replace(" ", "").replace(" ", "")
    return float(text) if "." in text else int(text)


def parse_value(raw: Any, decimal_comma: bool = False) -> tuple[Any, Optional[str], Optional[str]]:
    """Parse one cell. Returns ``(value, unit, raw_text)``.

    ``value`` is None when the source does not state a value. Numbers come back
    as int or float with the unit written next to them (or a leading currency
    symbol); anything else is kept as cleaned text with no unit. Booleans stay
    booleans.
    """
    if raw is None:
        return None, None, None
    if isinstance(raw, bool):
        return raw, None, "yes" if raw else "no"
    if isinstance(raw, (int, float)):
        if raw != raw or raw in (float("inf"), float("-inf")):
            return None, None, str(raw)
        return raw, None, str(raw)
    text = clean_text(raw)
    if _is_missing(text):
        return None, None, text or None
    match = _number_pattern(decimal_comma).match(text)
    if match:
        unit = match.group("pre") or match.group("unit")
        return _to_number(match.group("num"), decimal_comma), (unit.strip() if unit else None), text
    return text, None, text


def make_cell(value: Any, unit: Optional[str], raw: Optional[str], source: str) -> dict:
    """A matrix cell. Unknown when value is None; the source is always kept."""
    known = value is not None
    return {
        "value": value,
        "unit": unit if known else None,
        "raw": raw,
        "status": "known" if known else "unknown",
        "source": source,
    }


# ---------------------------------------------------------------------------
# Product records
# ---------------------------------------------------------------------------

class _Builder:
    """Collects products, columns and warnings across all inputs."""

    def __init__(self, decimal_comma: bool = False):
        self.decimal_comma = decimal_comma
        self.products: list[dict] = []
        self.columns: dict[str, dict] = {}
        self.warnings: list[dict] = []
        for key, (label, _aliases) in _CORE_COLUMNS.items():
            self.columns[key] = {"key": key, "label": label, "kind": "core", "header_unit": None}

    def warn(self, code: str, message: str, source: Optional[str] = None) -> None:
        entry = {"code": code, "message": message}
        if source:
            entry["source"] = source
        self.warnings.append(entry)

    def column_for(self, label: str, header_unit: Optional[str] = None) -> Optional[str]:
        """Column key for an attribute label, creating the column if needed."""
        key = norm_key(label)
        for core_key, (_label, aliases) in _CORE_COLUMNS.items():
            if key in aliases:
                if header_unit and not self.columns[core_key]["header_unit"]:
                    self.columns[core_key]["header_unit"] = header_unit
                return core_key
        if key not in self.columns:
            attributes = sum(1 for c in self.columns.values() if c["kind"] == "attribute")
            if attributes >= MAX_ATTRIBUTES:
                self.warn("too_many_attributes", f"Attribute {label!r} dropped: more than {MAX_ATTRIBUTES} attributes.")
                return None
            self.columns[key] = {"key": key, "label": clean_text(label), "kind": "attribute",
                                 "header_unit": header_unit}
        elif header_unit and not self.columns[key]["header_unit"]:
            self.columns[key]["header_unit"] = header_unit
        return key

    def add_product(self, name: Any, source: str, page: Optional[str] = None) -> Optional[dict]:
        name_text = clean_text(name) if isinstance(name, (str, int, float)) and not isinstance(name, bool) else ""
        if not name_text or _is_missing(name_text):
            self.warn("missing_name", "Product skipped: it has no name, and a name is never invented.", source)
            return None
        if len(self.products) >= MAX_PRODUCTS:
            self.warn("too_many_products", f"Product {name_text!r} skipped: more than {MAX_PRODUCTS} products.", source)
            return None
        product = {
            "id": f"p{len(self.products) + 1}",
            "name": name_text,
            "url": None,
            "identifiers": {},
            "source": source,
            "page": page,
            "cells": {},
        }
        self.products.append(product)
        return product

    def set_cell(self, product: dict, column_key: Optional[str], raw: Any, source: str,
                 unit: Optional[str] = None, unit_is_code: bool = False) -> None:
        """Parse ``raw`` into the product's cell for ``column_key``.

        ``unit`` is a unit the source states explicitly for this value (a
        JSON value object, a PropertyValue unitText). A unit written in the
        value itself wins over the column header unit; neither is converted.
        """
        if column_key is None:
            return
        if column_key in product["cells"] and product["cells"][column_key]["status"] == "known":
            self.warn("duplicate_value", f"{product['name']!r}: second value for "
                      f"{self.columns[column_key]['label']!r} ignored.", source)
            return
        if isinstance(raw, (dict, list)):
            self.warn("unsupported_value", f"{product['name']!r}: nested value for "
                      f"{self.columns[column_key]['label']!r} not read.", source)
            value, cell_unit, raw_text = None, None, None
        else:
            value, cell_unit, raw_text = parse_value(raw, self.decimal_comma)
        expected = clean_text(unit) if unit else self.columns[column_key]["header_unit"]
        if value is not None and isinstance(value, (int, float)) and not isinstance(value, bool):
            if cell_unit and expected and cell_unit != expected:
                self.warn("unit_mismatch", f"{product['name']!r}: {self.columns[column_key]['label']!r} "
                          f"is {raw_text!r} but the expected unit is {expected!r}; kept as written, "
                          "not converted.", source)
            cell_unit = cell_unit or expected
        else:
            cell_unit = None
        cell = make_cell(value, cell_unit, raw_text, source)
        if unit_is_code and cell_unit and cell_unit == clean_text(unit or ""):
            # A UN/CEFACT unitCode such as KGM, shown as written, never translated.
            cell["unit_code"] = True
        product["cells"][column_key] = cell


def _matches(key: str, aliases: tuple[str, ...]) -> bool:
    return key in aliases


def _set_url(builder: _Builder, product: dict, raw: Any, source: str) -> None:
    if isinstance(raw, str):
        url = clean_text(raw)
        if re.match(r"^https?://[^\s/]+", url, re.I):
            product["url"] = url
            return
        if not _is_missing(url):
            builder.warn("invalid_url", f"{product['name']!r}: url {url!r} is not http(s); not used.", source)


def _record_fields(builder: _Builder, product: dict, fields: list[tuple[str, Any, str, Optional[str]]]) -> None:
    """Apply (header, raw, source, explicit_unit) fields from a CSV row or JSON object."""
    currency = None
    currency_source = None
    for header, raw, source, explicit_unit in fields:
        label, header_unit = split_header_unit(header)
        key = norm_key(label)
        if _matches(key, _NAME_ALIASES):
            continue
        if _matches(key, _URL_ALIASES):
            _set_url(builder, product, raw, source)
            continue
        if _matches(key, _CURRENCY_ALIASES):
            value, _unit, _raw = parse_value(raw)
            if value is not None:
                currency, currency_source = clean_text(value), source
            continue
        if key in _IDENTIFIER_ALIASES:
            value, _unit, raw_text = parse_value(raw) if not isinstance(raw, (int, float)) else (raw, None, str(raw))
            if value is not None:
                product["identifiers"][_IDENTIFIER_ALIASES[key]] = raw_text
            continue
        builder.set_cell(product, builder.column_for(label, header_unit), raw, source, explicit_unit)
    price = product["cells"].get("price")
    if currency and price and price["status"] == "known" and isinstance(price["value"], (int, float)):
        if price["unit"] and price["unit"] != currency:
            builder.warn("unit_mismatch", f"{product['name']!r}: price unit {price['unit']!r} differs from "
                         f"currency {currency!r}; kept as written.", currency_source)
        elif not price["unit"]:
            price["unit"] = currency


# ---------------------------------------------------------------------------
# Readers
# ---------------------------------------------------------------------------

def _pointer(parts: list) -> str:
    return "#/" + "/".join(str(p).replace("~", "~0").replace("/", "~1") for p in parts) if parts else "#"


def read_csv(builder: _Builder, text: str, label: str) -> int:
    """Read one product per CSV row. Returns the number of products added."""
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        raise InputError(f"{label}: empty CSV")
    headers = [clean_text(h) for h in rows[0]]
    name_index = next((i for i, h in enumerate(headers)
                       if norm_key(split_header_unit(h)[0]) in _NAME_ALIASES), None)
    if name_index is None:
        raise InputError(f"{label}: CSV needs a 'name' or 'product' column")
    added = 0
    for line_no, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue
        row_source = f"{label}#row={line_no}"
        product = builder.add_product(row[name_index] if name_index < len(row) else "", row_source)
        if product is None:
            continue
        added += 1
        fields = []
        for i, header in enumerate(headers):
            if i == name_index or not header:
                continue
            raw = row[i] if i < len(row) else ""
            fields.append((header, raw, f"{row_source};column={header}", None))
        _record_fields(builder, product, fields)
    return added


def _json_fields(obj: dict, base: list) -> list[tuple[str, Any, list, Optional[str], Any]]:
    fields = []
    for key, raw in obj.items():
        if key == "attributes" and isinstance(raw, dict):
            fields.extend(_json_fields(raw, base + ["attributes"]))
            continue
        source = base + [key]
        unit = None
        if isinstance(raw, dict) and "value" in raw:
            unit = raw.get("unit") if isinstance(raw.get("unit"), str) else None
            custom = raw.get("source")
            raw = raw["value"]
            fields.append((key, raw, source, unit, custom))
            continue
        fields.append((key, raw, source, unit, None))
    return fields


def read_product_json(builder: _Builder, data: Any, label: str) -> int:
    """Read a list of plain product objects (not JSON-LD)."""
    base: list = []
    if isinstance(data, dict) and isinstance(data.get("products"), list):
        items, base = data["products"], ["products"]
    elif isinstance(data, list):
        items = data
    else:
        raise InputError(f"{label}: expected a list of products, {{\"products\": [...]}}, JSON-LD, "
                         "or parse_html/render_page JSON output")
    added = 0
    for index, item in enumerate(items):
        item_source = f"{label}{_pointer(base + [index])}"
        if not isinstance(item, dict):
            builder.warn("invalid_product", "Entry is not an object; skipped.", item_source)
            continue
        name = next((v for k, v in item.items() if norm_key(k) in _NAME_ALIASES), None)
        product = builder.add_product(name, item_source)
        if product is None:
            continue
        added += 1
        fields = []
        for key, raw, path, unit, custom in _json_fields(item, base + [index]):
            source = f"{label}{_pointer(path)}"
            if isinstance(custom, str) and clean_text(custom):
                source = f"{source} ({clean_text(custom)})"
            fields.append((key, raw, source, unit))
        _record_fields(builder, product, fields)
    return added


def _walk_products(node: Any, path: list, seen: set):
    """Yield (product_node, path) for every Product-typed object."""
    if isinstance(node, dict):
        if id(node) in seen:
            return
        seen.add(id(node))
        if set(_node_types(node)) & _PRODUCT_TYPES:
            yield node, path
        for key, child in node.items():
            if key in ("@context",):
                continue
            yield from _walk_products(child, path + [key], seen)
    elif isinstance(node, list):
        for index, child in enumerate(node):
            yield from _walk_products(child, path + [index], seen)


def _text_of(value: Any, resolve) -> Any:
    """Scalar text of a JSON-LD value: a string, a number, or an object's name."""
    value = resolve(value) if isinstance(value, dict) else value
    if isinstance(value, list):
        value = next((v for v in value if v not in (None, "", [])), None)
        value = resolve(value) if isinstance(value, dict) else value
    if isinstance(value, dict):
        if "name" in value and isinstance(value["name"], (str, int, float)):
            return value["name"]
        return None
    return value


def _schema_enum(value: Any) -> Any:
    if isinstance(value, str):
        for prefix in ("https://schema.org/", "http://schema.org/", "schema:"):
            if value.startswith(prefix):
                return value[len(prefix):]
    return value


def _quantity(builder: _Builder, product: dict, key: Optional[str], value: Any, source: str, resolve) -> None:
    """Set a cell from a JSON-LD scalar, a QuantitativeValue, or a named object."""
    value = resolve(value) if isinstance(value, dict) else value
    if isinstance(value, list):
        value = next((v for v in value if v not in (None, "", [])), None)
        value = resolve(value) if isinstance(value, dict) else value
    if isinstance(value, dict):
        text_unit, code_unit = value.get("unitText"), value.get("unitCode")
        text_unit = text_unit if isinstance(text_unit, str) and text_unit.strip() else None
        code_unit = code_unit if isinstance(code_unit, str) and code_unit.strip() else None
        unit = text_unit or code_unit
        if "value" in value:
            builder.set_cell(product, key, value["value"], source, unit, unit_is_code=not text_unit and bool(code_unit))
            return
        low, high = value.get("minValue"), value.get("maxValue")
        if low is not None or high is not None:
            text = " to ".join(str(v) for v in (low, high) if v is not None)
            builder.set_cell(product, key, f"{text} {unit}".strip() if unit else text, source)
            return
        builder.set_cell(product, key, _text_of(value, resolve), source)
        return
    builder.set_cell(product, key, _schema_enum(value), source)


def read_jsonld(builder: _Builder, payload: Any, label: str, page: Optional[str] = None,
                base: Optional[list] = None) -> int:
    """Read Schema.org Product nodes (and subtypes) from JSON-LD."""
    # Schema.org numbers always use a decimal point, whatever --decimal-comma says.
    saved, builder.decimal_comma = builder.decimal_comma, False
    try:
        return _read_jsonld_products(builder, payload, label, page, base)
    finally:
        builder.decimal_comma = saved


def _read_jsonld_products(builder: _Builder, payload: Any, label: str, page: Optional[str],
                          base: Optional[list]) -> int:
    resolve = _reference_resolver(payload)
    added = 0
    for node, path in _walk_products(payload, list(base or []), set()):
        src = f"{label}{_pointer(path)}"
        product = builder.add_product(node.get("name"), src, page)
        if product is None:
            continue
        added += 1
        if node.get("url"):
            _set_url(builder, product, node.get("url"), f"{src}/url")
        for prop in ("sku", "mpn", "gtin", "gtin8", "gtin12", "gtin13", "gtin14"):
            value = node.get(prop)
            if isinstance(value, (str, int)) and not isinstance(value, bool) and clean_text(value):
                product["identifiers"][prop] = clean_text(value)
        if node.get("brand") is not None:
            builder.set_cell(product, "brand", _text_of(node["brand"], resolve), f"{src}/brand")

        offers = [resolve(o) for o in _as_dicts(node.get("offers"))]
        if len(offers) > 1:
            builder.warn("multiple_offers", f"{product['name']!r}: {len(offers)} offers; the first is used.", src)
        if offers:
            offer, osrc = offers[0], f"{src}/offers"
            currency = offer.get("priceCurrency")
            currency = clean_text(currency) if isinstance(currency, str) else None
            if "AggregateOffer" in _node_types(offer) and offer.get("price") is None:
                low, high = offer.get("lowPrice"), offer.get("highPrice")
                if low is not None or high is not None:
                    text = " to ".join(str(v) for v in (low, high) if v is not None)
                    builder.set_cell(product, "price", f"{text} {currency}".strip() if currency else text, osrc)
            else:
                price, pcur = offer.get("price"), currency
                if price is None:
                    for spec in _as_dicts(offer.get("priceSpecification")):
                        spec = resolve(spec)
                        if spec.get("price") is not None:
                            price = spec["price"]
                            pcur = spec.get("priceCurrency") if isinstance(spec.get("priceCurrency"), str) else pcur
                            break
                if price is not None:
                    builder.set_cell(product, "price", price, osrc, pcur)
            if offer.get("availability") is not None:
                builder.set_cell(product, "availability", _schema_enum(_text_of(offer["availability"], resolve)),
                                 f"{osrc}/availability")

        rating = resolve(node["aggregateRating"]) if isinstance(node.get("aggregateRating"), dict) else None
        if rating:
            best = rating.get("bestRating")
            unit = f"out of {best}" if isinstance(best, (int, float, str)) and str(best).strip() else None
            if rating.get("ratingValue") is not None:
                builder.set_cell(product, "rating", rating["ratingValue"], f"{src}/aggregateRating", unit)
            if rating.get("reviewCount") is not None:
                builder.set_cell(product, "review_count", rating["reviewCount"],
                                 f"{src}/aggregateRating/reviewCount")

        for prop_path, attr_label in _JSONLD_ATTRIBUTES:
            value: Any = node
            for step in prop_path:
                value = resolve(value) if isinstance(value, dict) else value
                value = value.get(step) if isinstance(value, dict) else None
            if value is None:
                continue
            _quantity(builder, product, builder.column_for(attr_label), value,
                      f"{src}/{'/'.join(prop_path)}", resolve)

        for index, prop in enumerate(_as_dicts(node.get("additionalProperty"))):
            prop = resolve(prop)
            name = prop.get("name")
            if not isinstance(name, str) or not clean_text(name):
                continue
            psrc = f"{src}/additionalProperty/{index}"
            _quantity(builder, product, builder.column_for(clean_text(name)),
                      {k: v for k, v in prop.items() if k != "name"}, psrc, resolve)
    return added


def _parse_html_payload(html_text: str, base_url: Optional[str]) -> dict:
    from parse_html import parse_html  # Lazy: only HTML inputs need bs4.
    return parse_html(html_text, base_url)


def _web_url(value: Any) -> Optional[str]:
    if isinstance(value, str) and re.match(r"^https?://[^\s/]+", value, re.I):
        return clean_text(value)
    return None


def read_input(builder: _Builder, path: str) -> int:
    """Read one input file. Returns the number of products added."""
    if not os.path.isfile(path):
        raise InputError(f"{path}: file not found")
    with open(path, "rb") as handle:
        raw = handle.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise InputError(f"{path}: larger than {MAX_INPUT_BYTES} bytes")
    text = raw.decode("utf-8-sig", errors="replace")
    ext = os.path.splitext(path)[1].lower()
    if ext == ".csv":
        return read_csv(builder, text, path)
    if ext in (".html", ".htm"):
        parsed = _parse_html_payload(text, None)
        return read_jsonld(builder, parsed["schema"], path, _web_url(parsed.get("canonical")), ["schema"])
    if ext not in (".json", ".jsonld"):
        raise InputError(f"{path}: unsupported file type {ext or '(none)'}; use .csv, .json, .jsonld or .html")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path}: invalid JSON ({exc})") from exc
    if isinstance(data, dict) and isinstance(data.get("schema"), list) and "title" in data:
        # parse_html.py --json output.
        return read_jsonld(builder, data["schema"], path, _web_url(data.get("canonical")), ["schema"])
    if isinstance(data, dict) and isinstance(data.get("content"), str) and "mode_used" in data:
        # render_page.py --json output: read the rendered DOM's JSON-LD.
        page = _web_url(data.get("url"))
        parsed = _parse_html_payload(data["content"], page)
        return read_jsonld(builder, parsed["schema"], path, page, ["content", "schema"])
    if any(set(_node_types(node)) & _PRODUCT_TYPES for node, _ in _walk_products(data, [], set())):
        return read_jsonld(builder, data, path)
    return read_product_json(builder, data, path)


# ---------------------------------------------------------------------------
# Matrix
# ---------------------------------------------------------------------------

def _finalise(builder: _Builder, wanted: Optional[list[str]]) -> tuple[list[dict], list[dict]]:
    """Fill unknown cells, pick columns and settle each column's display unit."""
    columns = [c for c in builder.columns.values()
               if any(p["cells"].get(c["key"], {}).get("status") == "known" for p in builder.products)]
    if wanted:
        by_key = {c["key"]: c for c in builder.columns.values()}
        picked = []
        for label in wanted:
            key = norm_key(split_header_unit(label)[0])
            key = next((k for k, (lbl, aliases) in _CORE_COLUMNS.items() if key in aliases or key == norm_key(lbl)), key)
            if key in by_key and by_key[key] not in picked:
                picked.append(by_key[key])
            else:
                builder.warn("unknown_column", f"Requested column {label!r} is not in the data; not added.")
        columns = picked
    out_columns = []
    for column in columns:
        cells = []
        for product in builder.products:
            cell = product["cells"].get(column["key"])
            if cell is None:
                cell = make_cell(None, None, None, product["source"])
                product["cells"][column["key"]] = cell
            cells.append(cell)
        known = [c for c in cells if c["status"] == "known"]
        numeric = [c for c in known if isinstance(c["value"], (int, float)) and not isinstance(c["value"], bool)]
        units = {c["unit"] for c in numeric}
        unit = None
        if numeric and len(units) == 1:
            unit = next(iter(units))
        elif len(units) > 1:
            builder.warn("mixed_units", f"Column {column['label']!r} mixes units "
                         f"{sorted(u or 'none' for u in units)}; each cell shows its own unit, nothing converted.")
        out_columns.append({
            "key": column["key"],
            "label": column["label"],
            "unit": unit,
            "kind": column["kind"],
            "numeric": bool(known) and len(numeric) == len(known),
            "known": len(known),
            "unknown": len(cells) - len(known),
        })
    for product in builder.products:
        keep = {c["key"] for c in out_columns}
        product["cells"] = {k: v for k, v in product["cells"].items() if k in keep}
    return out_columns, builder.products


def build_matrix(paths: list[str], decimal_comma: bool = False,
                 columns: Optional[list[str]] = None) -> dict:
    """Read every input and return the comparison matrix as a dict."""
    builder = _Builder(decimal_comma=decimal_comma)
    inputs = []
    for path in paths:
        count = read_input(builder, path)
        inputs.append({"path": path, "products": count})
        if count == 0:
            builder.warn("no_products", "No product could be read from this input.", path)
    seen: dict[str, str] = {}
    for product in builder.products:
        key = product["name"].casefold()
        if key in seen:
            builder.warn("duplicate_product", f"{product['name']!r} appears more than once; rows are kept "
                         "separate, not merged.", product["source"])
        seen.setdefault(key, product["source"])
    out_columns, products = _finalise(builder, columns)
    known = sum(c["known"] for c in out_columns)
    unknown = sum(c["unknown"] for c in out_columns)
    return {
        "ok": bool(products),
        "inputs": inputs,
        "columns": out_columns,
        "products": [
            {"id": p["id"], "name": p["name"], "url": p["url"], "identifiers": p["identifiers"],
             "source": p["source"], "page": p["page"],
             "cells": {c["key"]: p["cells"][c["key"]] for c in out_columns}}
            for p in products
        ],
        "warnings": builder.warnings,
        "summary": {
            "products": len(products),
            "columns": len(out_columns),
            "cells_known": known,
            "cells_unknown": unknown,
        },
    }


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _format_number(value: int | float) -> str:
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return repr(value) if isinstance(value, float) else str(value)


def cell_text(cell: dict, column: dict) -> str:
    """Display text of a cell: the value, its unit when the header has none."""
    if cell["status"] != "known":
        return UNKNOWN_LABEL
    value = cell["value"]
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (int, float)):
        text = _format_number(value)
        if cell["unit"] and cell["unit"] != column["unit"]:
            text = f"{cell['unit']}{text}" if cell["unit"] in _CURRENCY_SYMBOLS else f"{text} {cell['unit']}"
        return text
    if column["key"] == "availability" and isinstance(value, str) and value in _SCHEMA_AVAILABILITY:
        return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", value).capitalize()
    return str(value)


def column_header(column: dict) -> str:
    return f"{column['label']} ({column['unit']})" if column["unit"] else column["label"]


_MD_SPECIAL = re.compile(r"([\\`*_\[\]<>|#])")


def _md(text: str) -> str:
    return _MD_SPECIAL.sub(r"\\\1", text.replace("\n", " "))


def _md_url(url: str) -> str:
    return url.replace(" ", "%20").replace("(", "%28").replace(")", "%29").replace("<", "%3C").replace(">", "%3E")


def _source_origins(matrix: dict) -> list[str]:
    origins: list[str] = []
    for product in matrix["products"]:
        origin = product["page"] or os.path.basename(product["source"].split("#", 1)[0])
        if origin not in origins:
            origins.append(origin)
    return origins


def _notes(matrix: dict, as_of: Optional[str]) -> list[str]:
    notes = [f"\"{UNKNOWN_LABEL}\" means the source data did not state a value."]
    if as_of:
        notes.append(f"Data as of {clean_text(as_of)}.")
    return notes


def render_markdown(matrix: dict, orientation: str = "rows", caption: Optional[str] = None,
                    as_of: Optional[str] = None) -> str:
    """Markdown table plus notes and a source list."""
    columns, products = matrix["columns"], matrix["products"]

    def name_cell(product: dict) -> str:
        if product["url"]:
            return f"[{_md(product['name'])}]({_md_url(product['url'])})"
        return _md(product["name"])

    lines = []
    if caption:
        lines += [f"**{_md(clean_text(caption))}**", ""]
    if orientation == "columns":
        lines.append("| Attribute | " + " | ".join(name_cell(p) for p in products) + " |")
        lines.append("| --- | " + " | ".join("---" for _ in products) + " |")
        for column in columns:
            row = [_md(cell_text(p["cells"][column["key"]], column)) for p in products]
            lines.append(f"| {_md(column_header(column))} | " + " | ".join(row) + " |")
    else:
        lines.append("| Product | " + " | ".join(_md(column_header(c)) for c in columns) + " |")
        lines.append("| --- | " + " | ".join("---:" if c["numeric"] else "---" for c in columns) + " |")
        for product in products:
            row = [_md(cell_text(product["cells"][c["key"]], c)) for c in columns]
            lines.append(f"| {name_cell(product)} | " + " | ".join(row) + " |")
    lines.append("")
    lines += _notes(matrix, as_of)
    lines += ["", "Sources:"] + [f"- {_md(origin)}" for origin in _source_origins(matrix)]
    return "\n".join(lines) + "\n"


def render_html(matrix: dict, orientation: str = "rows", caption: Optional[str] = None,
                as_of: Optional[str] = None) -> str:
    """HTML table fragment (caption, thead, th scope) plus notes and sources."""
    esc = html.escape
    columns, products = matrix["columns"], matrix["products"]

    def name_html(product: dict) -> str:
        if product["url"]:
            return f'<a href="{esc(product["url"], quote=True)}">{esc(product["name"])}</a>'
        return esc(product["name"])

    def td(cell: dict, column: dict) -> str:
        attrs = ' class="unknown" data-status="unknown"' if cell["status"] != "known" else ""
        return f"<td{attrs}>{esc(cell_text(cell, column))}</td>"

    out = ['<table class="product-matrix">']
    if caption:
        out.append(f"  <caption>{esc(clean_text(caption))}</caption>")
    if orientation == "columns":
        out.append('  <thead><tr><th scope="col">Attribute</th>'
                   + "".join(f'<th scope="col">{name_html(p)}</th>' for p in products) + "</tr></thead>")
        out.append("  <tbody>")
        for column in columns:
            out.append(f'    <tr><th scope="row">{esc(column_header(column))}</th>'
                       + "".join(td(p["cells"][column["key"]], column) for p in products) + "</tr>")
    else:
        out.append('  <thead><tr><th scope="col">Product</th>'
                   + "".join(f'<th scope="col">{esc(column_header(c))}</th>' for c in columns) + "</tr></thead>")
        out.append("  <tbody>")
        for product in products:
            out.append(f'    <tr><th scope="row">{name_html(product)}</th>'
                       + "".join(td(product["cells"][c["key"]], c) for c in columns) + "</tr>")
    out.append("  </tbody>")
    out.append("</table>")
    for note in _notes(matrix, as_of):
        out.append(f"<p>{esc(note)}</p>")
    out.append("<p>Sources:</p>")
    out.append("<ul>" + "".join(f"<li>{esc(o)}</li>" for o in _source_origins(matrix)) + "</ul>")
    return "\n".join(out) + "\n"


def _known(product: dict, key: str) -> Optional[dict]:
    cell = product["cells"].get(key)
    return cell if cell and cell["status"] == "known" else None


def _schema_availability(cell: Optional[dict]) -> Optional[str]:
    """Schema.org ItemAvailability name for a known cell ("in stock" -> InStock)."""
    if not cell or not isinstance(cell["value"], str):
        return None
    wanted = re.sub(r"[\s_-]+", "", cell["value"]).casefold()
    return next((name for name in _SCHEMA_AVAILABILITY if name.casefold() == wanted), None)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def build_jsonld(matrix: dict, caption: Optional[str] = None) -> tuple[dict, list[dict]]:
    """ItemList of Product with known values only. Returns (jsonld, notes)."""
    notes: list[dict] = []
    elements = []
    for position, product in enumerate(matrix["products"], start=1):
        item: dict[str, Any] = {"@type": "Product", "name": product["name"]}
        if product["url"]:
            item["url"] = product["url"]
        for prop, value in product["identifiers"].items():
            item[prop] = value
        brand = _known(product, "brand")
        if brand:
            item["brand"] = {"@type": "Brand", "name": str(brand["value"])}
        price = _known(product, "price")
        if price:
            currency = price["unit"] or ""
            if _is_number(price["value"]) and re.fullmatch(r"[A-Z]{3}", currency):
                offer: dict[str, Any] = {"@type": "Offer", "price": price["value"], "priceCurrency": currency}
                availability = _schema_availability(_known(product, "availability"))
                if availability:
                    offer["availability"] = f"https://schema.org/{availability}"
                item["offers"] = offer
            else:
                notes.append({"code": "price_not_emitted", "message": f"{product['name']!r}: price "
                              f"{price['raw']!r} has no numeric value with an ISO 4217 currency code; "
                              "no Offer emitted."})
        rating = _known(product, "rating")
        reviews = _known(product, "review_count")
        ratings = _known(product, "rating count")
        counts = {name: cell["value"] for name, cell in (("reviewCount", reviews), ("ratingCount", ratings))
                  if cell and _is_number(cell["value"])}
        if rating and _is_number(rating["value"]) and counts:
            agg: dict[str, Any] = {"@type": "AggregateRating", "ratingValue": rating["value"]}
            best = re.fullmatch(r"out of (\d+(?:\.\d+)?)", rating["unit"] or "")
            if best:
                agg["bestRating"] = _to_number(best.group(1), False)
            agg.update(counts)
            item["aggregateRating"] = agg
        elif rating:
            notes.append({"code": "rating_not_emitted", "message": f"{product['name']!r}: rating has no "
                          "numeric value with a stated review or rating count; no AggregateRating emitted."})
        props = []
        for column in matrix["columns"]:
            if column["kind"] != "attribute":
                continue
            if column["key"] == "rating count" and "ratingCount" in item.get("aggregateRating", {}):
                continue  # already stated in aggregateRating
            cell = _known(product, column["key"])
            if not cell:
                continue
            prop: dict[str, Any] = {"@type": "PropertyValue", "name": column["label"], "value": cell["value"]}
            if cell["unit"] and _is_number(cell["value"]):
                prop["unitCode" if cell.get("unit_code") else "unitText"] = cell["unit"]
            props.append(prop)
        if props:
            item["additionalProperty"] = props
        elements.append({"@type": "ListItem", "position": position, "item": item})
    payload: dict[str, Any] = {"@context": "https://schema.org", "@type": "ItemList"}
    if caption:
        payload["name"] = clean_text(caption)
    payload["numberOfItems"] = len(elements)
    payload["itemListElement"] = elements
    return payload, notes


def jsonld_text(payload: dict) -> str:
    """JSON-LD safe to place inside <script type="application/ld+json">."""
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026") + "\n"


JSONLD_NOTE = ("Google product rich results only support pages that focus on a single product, so this "
               "ItemList does not earn a rich result. Use it only on a page that shows the same table, "
               "and keep each product's own page as the home of its Product markup.")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build a product comparison matrix (JSON, Markdown, HTML, JSON-LD) from real data only."
    )
    parser.add_argument("inputs", nargs="+",
                        help="CSV, JSON, JSON-LD, parse_html/render_page JSON, or saved HTML files.")
    parser.add_argument("--format", choices=("json", "markdown", "html", "jsonld"), default="json",
                        help="Output format (default json).")
    parser.add_argument("--orientation", choices=("rows", "columns"), default="rows",
                        help="One product per row (default) or one product per column.")
    parser.add_argument("--caption", help="Table caption / ItemList name.")
    parser.add_argument("--as-of", dest="as_of", help="Date the data was collected, shown under the table.")
    parser.add_argument("--columns", help="Comma-separated column labels to show, in order.")
    parser.add_argument("--decimal-comma", action="store_true",
                        help="Read 1.299,50 and 4,5 as decimal-comma numbers (CSV and plain JSON).")
    parser.add_argument("--output", "-o", help="Write to this file instead of stdout.")
    args = parser.parse_args(argv)

    wanted = [c for c in (s.strip() for s in args.columns.split(","))] if args.columns else None
    try:
        matrix = build_matrix(args.inputs, decimal_comma=args.decimal_comma,
                              columns=[c for c in wanted if c] if wanted else None)
    except InputError as exc:
        if args.format == "json":
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.format != "json":
        for warning in matrix["warnings"]:
            where = f" [{warning['source']}]" if warning.get("source") else ""
            print(f"Warning: {warning['message']}{where}", file=sys.stderr)
    if args.format == "markdown":
        text = render_markdown(matrix, args.orientation, args.caption, args.as_of)
    elif args.format == "html":
        text = render_html(matrix, args.orientation, args.caption, args.as_of)
    elif args.format == "jsonld":
        payload, notes = build_jsonld(matrix, args.caption)
        for note in notes:
            print(f"Note: {note['message']}", file=sys.stderr)
        print(f"Note: {JSONLD_NOTE}", file=sys.stderr)
        text = jsonld_text(payload)
    else:
        payload, notes = build_jsonld(matrix, args.caption)
        matrix["jsonld_notes"] = notes + [{"code": "jsonld_scope", "message": JSONLD_NOTE}]
        text = json.dumps(matrix, indent=2, ensure_ascii=False) + "\n"

    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            handle.write(text)
    else:
        sys.stdout.write(text)
    if not matrix["ok"]:
        print("Error: no product could be read from the inputs.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
