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
                  required; with neither, a ``Model`` column is the name
                  (``name_column`` warning). Reserved columns: url, brand, sku, mpn, gtin
                  (gtin8/12/13/14, ean, upc), price, currency, availability,
                  rating, review count. Every other column is an attribute.
                  A unit goes in the header: ``Range (km)`` or
                  ``Weight [kg]``. A bracket that is not a known unit or
                  currency (``Range (WLTP)``, ``Price (MSRP)``) is a
                  qualifier and stays part of the header. A header or cell
                  that holds the delimiter must be quoted
                  (``"Price (MSRP, EUR)"``). A row whose cell count differs
                  from the header is skipped (``row_length`` warning), never
                  shifted; with no row that matches, the file exits 2.
  .json           a list of product objects, or the list under a top-level
                  ``products``, ``items`` or ``itemListElement`` key. Any
                  other wrapper exits 2 and lists the candidate paths; pass
                  ``--path data.products`` to read exactly that list.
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
  - A value is split into a number and a unit only when the unit is a real
    unit (a listed unit such as km, kWh or %, an ISO 4217 currency code or
    symbol) or the unit the source states for that column or value.
    Otherwise the whole value stays text: "4WD", "4x4", "4K", "1e3" and
    "2nd row" are text, never 4 plus a made-up unit. A short unit glued to
    the number ("5g", "3d", "5A") is read only when the header or the value
    states it, or the column agrees on it and at least one value writes it
    with a space ("5g" next to "10 g"); otherwise it stays text
    (``glued_unit`` warning), so "5A"/"7A" or "5s"/"6s" stay codes. Ordinals ("1st",
    "21st") and numbers with a leading zero ("0420", "00123") are always
    text.
  - Units are never converted. A cell whose unit differs from its column's
    header unit keeps its own unit and adds a ``unit_mismatch`` warning; a
    column with mixed units, or with numbers next to text, shows the unit
    in each cell instead of the header.
  - No guessing on numbers: "1,598" and "1.299" could each be a thousands
    group or a decimal part, so they stay text with an ``ambiguous_number``
    warning unless ``--decimal point`` or ``--decimal comma`` says which.
  - Prices keep the currency the source gives. A bare symbol such as "$" is
    kept as written and is not mapped to a currency code; "$1,299.00 USD"
    keeps USD. Differently qualified price headers ("Price", "Price
    (MSRP)", "Price (sale)") stay separate columns. Only the plain price or
    one whose qualifier means the current selling price becomes the JSON-LD
    Offer.price; an MSRP or list price is left out with a
    ``list_price_not_emitted`` note, any other qualifier with
    ``price_qualifier_not_selling``. A selling price that cannot be read
    gives no Offer (``price_unreadable``); no other price column stands in.
    A JSON-LD priceSpecification typed StrikethroughPrice or ListPrice (or
    MSRP, SRP, InvoicePrice, MinimumAdvertisedPrice) is never the price.
  - A Product-typed value inside a product (``model``, ``isSimilarTo``,
    ``offers.itemOffered`` and the like) is that product's attribute, never
    a row of its own (``nested_product_skipped`` warning).
  - A JSON file is JSON-LD when its top level says so: an object with
    ``@type``, ``@graph`` or ``@context``, or a list (or ``products`` list)
    whose members carry ``@type``. Otherwise it is plain product JSON, and a
    ``@type`` nested inside a plain product never turns the file into
    JSON-LD. A list that mixes both is read member by member
    (``mixed_input`` warning); no row is dropped. A JSON-LD top level with
    no Product node falls back only to a plain ``products`` list
    (``wrapped_input`` warning); an untyped ``itemListElement`` or
    ``items`` there (a BreadcrumbList looks the same) exits 2 with that
    path as a candidate. A wrapper the top-level
    rule does not cover (``{"data": {"items": [...]}}``) is never searched
    for a list that looks like products: the error lists the candidate
    paths and ``--path`` names the one to read.
  - Input is decoded strictly (byte order mark, else UTF-8, or
    ``--encoding``); undecodable bytes are an error, never replaced. The CSV
    delimiter (comma, semicolon or tab) is detected, or set with
    ``--delimiter``.
  - Output is bounded: at most 200 products, 100 attributes and 300
    characters per text cell (a cut cell is warned about; URLs are never
    cut), and at most 20 examples per warning kind plus a count per kind.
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
    python scripts/product_matrix.py api-export.json --path data.products

Output: JSON by default (``--format json``) with keys ``ok``, ``inputs``,
``columns``, ``products``, ``warnings``, ``warning_counts``,
``warnings_omitted``, ``summary`` and ``jsonld_notes`` (what the JSON-LD
output would leave out, and why). ``--format
markdown``, ``html`` and ``jsonld`` print the rendered table or markup.
Exit code 0 on success, 2 when no product could be read or an input is
invalid (then ``{"ok": false, "error": ...}`` in JSON mode, plus
``candidates`` when a JSON file's product list is not at the top level).
Path candidates include a nested JSON-LD Product or ``@graph`` wrapper.
"""

from __future__ import annotations

import argparse
import codecs
import csv
import html
import io
import json
import os
import re
import sys
import unicodedata
from typing import Any, Iterator, Optional

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import output_file  # noqa: E402
from schema_ecommerce_validate import (  # noqa: E402
    _as_dicts,
    _node_types,
    _reference_resolver,
)

MAX_INPUT_BYTES = 5 * 1024 * 1024
MAX_PRODUCTS = 200
MAX_ATTRIBUTES = 100
MAX_CELL_CHARS = 300
MAX_URL_CHARS = 2048
MAX_DIGITS = 30
MAX_WARNING_EXAMPLES = 20
MAX_JSON_DEPTH = 200

UNKNOWN_LABEL = "Unknown"
DECIMAL_MODES = ("auto", "point", "comma")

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
# A CSV with no name column may head it "Model" instead (common in vehicle sheets).
_CSV_NAME_FALLBACK = "model"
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
    (("vehicleSeatingCapacity",), "Seats"),
    (("numberOfDoors",), "Doors"),
    (("mileageFromOdometer",), "Mileage"),
    (("vehicleModelDate",), "Model year"),
)

# ISO 4217 currency codes. A three-letter word outside this list is not a
# currency, so "3 TBD" stays text.
CURRENCY_CODES = frozenset("""
AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BOV
BRL BSD BTN BWP BYN BZD CAD CDF CHE CHF CHW CLF CLP CNY COP COU CRC CUP CVE CZK
DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD HKD HNL
HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD KZT
LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MXV MYR
MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF
SAR SBD SCR SDG SEK SGD SHP SLE SLL SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND
TOP TRY TTD TWD TZS UAH UGX USD USN UYI UYU UYW UZS VED VES VND VUV WST XAF XCD
XCG XOF XPF YER ZAR ZMW ZWG ZWL
""".split())

# Units a number may carry in the same cell ("410 km", "60kWh", "45%").
# Anything else written next to a number ("4WD", "4x4", "4K", "1e3",
# "2nd row", "1080p") is not a unit, and the whole value stays text. A unit
# the source states for the value (a JSON "unit", JSON-LD unitText/unitCode)
# is accepted for that value too, even when it is not listed. A CSV or JSON
# header bracket counts as a unit only when it is listed here or is a
# currency ("Range (km)"); "Range (WLTP)" is a qualifier, not a unit.
# Matching is case-sensitive on purpose: "K" is not listed, so "4K" is text.
UNITS = frozenset("""
mm cm dm m km um µm nm in inch inches ft feet foot yd mi mile miles " ' ″ ′
m2 m3 cm2 cm3 ft2 ft3 sqft cc ccm l L ml mL cl dl gal qt pt
mg g kg Kg KG t lb lbs Lbs LBS oz st ct
W kW KW MW mW hp HP bhp PS kWh KWh MWh Wh mAh Ah J kJ cal kcal Cal BTU
V kV mV A mA Ω ohm ohms N Nm N·m kNm lb-ft lbft
kmh kph mph kn knots
s sec secs ms µs min mins h hr hrs hour hours d day days wk week weeks
mo month months yr year years
B kB KB MB GB TB PB bit kbit Mbit Gbit kbps Kbps Mbps Gbps
Hz kHz MHz GHz rpm RPM fps
°C °F ° % ‰ dB dBA lm lx lux px dpi ppi MP Mpx
bar mbar psi Pa kPa hPa MPa atm mpg MPG
""".split()) | frozenset({"sq ft", "cu ft", "fl oz", "g CO2/km"})

# Listed units that also read as a letter, a grade or a suffix when glued to
# a number: "5g" (5G), "3d" (3D), "5A" and "4B" (grades), "5s" (a model),
# "1st". Glued to a number they are read only when the header or the value
# states the unit, or every value in the column has it and at least one
# writes it with a space ("10 g"); "5 g" (with a space) is always read.
_AMBIGUOUS_GLUED_UNITS = frozenset("m l L g t W V A N J B s h d st ct pt".split())
_RATING_SCALE = re.compile(r"out of [0-9]+(?:\.[0-9]+)?")
_ORDINAL = re.compile(r"[0-9]+(?:st|nd|rd|th)", re.I)
# A float with more significant digits than this would print digits the
# source does not have, so such a value stays text.
MAX_FLOAT_DIGITS = 15

_HEADER_UNIT = re.compile(r"^(?P<label>.*?)\s*(?:\((?P<p>[^()]{1,20})\)|\[(?P<b>[^\[\]]{1,20})\])\s*$")
_CURRENCY_SYMBOLS = "$€£¥"
# Codes a symbol can stand for, so "$1,299.00 USD" is one price and
# "€5 USD" is not.
_SYMBOL_CODES = {
    "€": frozenset({"EUR"}),
    "£": frozenset({"GBP", "GIP", "FKP", "SHP", "EGP", "SYP", "LBP", "SSP", "SDG"}),
    "¥": frozenset({"JPY", "CNY"}),
    "$": frozenset({"USD", "CAD", "AUD", "NZD", "HKD", "SGD", "TWD", "BSD", "BBD", "BZD", "BMD", "BND",
                    "KYD", "FJD", "GYD", "JMD", "LRD", "NAD", "SBD", "SRD", "TTD", "XCD", "MXN", "ARS",
                    "CLP", "COP", "CUP", "DOP", "UYU"}),
}
# Optional currency (symbol, or ISO code and a space), the number, then
# whatever follows. What follows is a unit only if _is_unit accepts it.
_VALUE_RE = re.compile(
    r"^(?:(?P<sym>[$€£¥])\s?|(?P<code>[A-Z]{3})\s)?"
    r"(?P<num>[-+]?[0-9](?:[0-9., ]*[0-9])?)"
    r"(?:(?P<space>\s)?(?P<unit>[^\s0-9].{0,23}))?$"
)


NO_PRODUCT_ERROR = "no product could be read from the inputs"


class InputError(ValueError):
    """An input file could not be read as product data.

    ``candidates`` lists the ``--path`` values to choose from when the
    product list is not at the top level of a JSON file.
    """

    def __init__(self, message: str, candidates: Optional[list[str]] = None):
        super().__init__(message)
        self.candidates = list(candidates or [])


# ---------------------------------------------------------------------------
# Value parsing
# ---------------------------------------------------------------------------

def _collapse(value: Any) -> str:
    """Collapse whitespace and drop control and format characters (no cap)."""
    text = "".join(
        " " if ch.isspace() else ch
        for ch in str(value)
        if ch.isspace() or unicodedata.category(ch) not in ("Cc", "Cf")
    )
    return re.sub(r"\s+", " ", text).strip()


def _cap(text: str) -> str:
    return text[:MAX_CELL_CHARS].rstrip() + "..." if len(text) > MAX_CELL_CHARS else text


def clean_text(value: Any) -> str:
    """Collapse whitespace, drop control and format characters, cap length.

    Never use this for URLs: a cut URL is a different URL. See _clean_url.
    """
    return _cap(_collapse(value))


def _clean_url(value: Any) -> Optional[str]:
    """A whole http(s) URL, or None. URLs are never shortened."""
    if not isinstance(value, str):
        return None
    url = _collapse(value)
    if len(url) <= MAX_URL_CHARS and re.match(r"^https?://[^\s/]+", url, re.I) and " " not in url:
        return url
    return None


def _is_missing(text: str) -> bool:
    """True for a missing marker or a cell made only of dash characters."""
    return text.casefold() in _MISSING_MARKERS or all(unicodedata.category(ch) == "Pd" for ch in text)


def norm_key(label: str) -> str:
    """Matching key for a column label: case-folded, single spaces."""
    return re.sub(r"[\s_]+", " ", clean_text(label)).strip().casefold()


def _header_bracket(header: str) -> tuple[str, Optional[str]]:
    """``"Range (WLTP)"`` -> ``("Range", "WLTP")``: the label before a final bracket, and the bracket."""
    match = _HEADER_UNIT.match(header)
    if match and match.group("label"):
        return match.group("label"), (match.group("p") or match.group("b")).strip()
    return header, None


def split_header_unit(header: str) -> tuple[str, Optional[str]]:
    """``"Range (km)"`` -> ``("Range", "km")``; no unit -> ``(header, None)``.

    The final bracket is a unit only when it is a listed unit, an ISO 4217
    code, a currency symbol, a compound of listed units (``km/h``) or a
    rating scale (``Rating (out of 5)``).
    Anything else is a qualifier and stays in the label: ``"Range (WLTP)"``,
    ``"Price (MSRP)"`` and ``"Model (2024)"`` come back whole with no unit.
    """
    header = clean_text(header)
    label, bracket = _header_bracket(header)
    if bracket and (_is_unit(bracket) or _RATING_SCALE.fullmatch(bracket)):
        return label, bracket
    return header, None


def _header_base(header: str) -> str:
    """The header without its final bracket, unit or qualifier, for matching reserved names."""
    return _header_bracket(clean_text(header))[0]


# Price qualifiers that mean the current selling price. A qualified price
# header ("Price (sale)") is read into a column of its own; only an
# unqualified price or one of these may become the JSON-LD Offer.price. An
# MSRP, list, regular or "was" price is not the price the product sells at.
_SELLING_PRICE_QUALIFIERS = frozenset({
    "sale", "on sale", "sale price", "selling", "selling price", "current", "current price",
    "now", "price now", "offer", "offer price", "our price", "today", "actual", "actual price",
})
# Qualifiers that name a list, recommended or former price: the price a
# strikethrough would show, never the current selling price.
_LIST_PRICE_QUALIFIERS = frozenset({
    "msrp", "rrp", "srp", "uvp", "list", "list price", "was", "was price", "strikethrough",
    "strikethrough price", "regular", "regular price", "original", "original price",
    "recommended retail price",
})
_TAX_INCLUSIVE = re.compile(r"(?:incl\.?|inc\.?|including|inkl\.?)\s*(?:vat|tax|taxes|gst|mwst\.?|iva|tva|btw)")
_CURRENCY_WORD = re.compile(r"[A-Z]{0,2}[$€£¥]")


def _price_role(qualifier: Optional[str]) -> str:
    """The role of a price header qualifier: ``selling``, ``list`` or ``other``.

    Each comma-separated part is a currency (``EUR``, ``US$``), a
    tax-inclusive note (``incl. VAT``), a selling word (``sale``,
    ``current``), a list-price word (``MSRP``, ``RRP``, ``list``, ``was``,
    ``strikethrough``) or something else (``excl. VAT``, ``2024``,
    ``from``). ``selling`` when every part is one of the first three;
    ``list`` when a part is a list-price word and none is something else;
    otherwise ``other``.
    """
    if not qualifier:
        return "selling"
    role = "selling"
    for part in re.split(r"[,;]", qualifier):
        words = [w for w in part.split() if w not in CURRENCY_CODES and not _CURRENCY_WORD.fullmatch(w)]
        rest = " ".join(words).casefold()
        if not rest or rest in _SELLING_PRICE_QUALIFIERS or _TAX_INCLUSIVE.fullmatch(rest):
            continue
        if rest in _LIST_PRICE_QUALIFIERS:
            role = "list"
            continue
        return "other"
    return role


def _with_unit(label: str, unit: str) -> str:
    """``"Price (MSRP)"`` and ``"EUR"`` -> ``"Price (MSRP, EUR)"``; ``"Range"`` -> ``"Range (km)"``."""
    if _header_bracket(label)[1] is not None:
        return f"{label[:-1]}, {unit}{label[-1]}"
    return f"{label} ({unit})"


def _is_unit(unit: str, stated: Optional[set] = None) -> bool:
    """True when ``unit`` is a real unit: listed, a currency code, or stated by the source."""
    if stated and unit in stated:
        return True
    if unit in UNITS or unit in CURRENCY_CODES or (len(unit) == 1 and unit in _CURRENCY_SYMBOLS):
        return True
    if unit[-1:] in "²³" and unit[:-1] in UNITS:
        return True
    parts = unit.split("/")
    if len(parts) == 2 and all(parts):
        # km/h, l/100 km, kWh/100km, Wh/kg: each side a listed unit, the
        # divisor optionally preceded by a quantity such as "100".
        top = parts[0].strip()
        bottom = re.sub(r"^[0-9]+\s?", "", parts[1].strip())
        return top in UNITS and bottom in UNITS
    return False


def _number(token: str, decimal: str) -> tuple[Optional[int | float], Optional[str]]:
    """Read a number token. Returns ``(number or None, ambiguity)``.

    ``decimal`` is ``point`` (1,299.50), ``comma`` (1.299,50) or ``auto``.
    In ``auto`` mode a single group of three digits after one separator
    (``1,598``, ``1.299``) could be a thousands group or a decimal part, so
    it is not read and ``ambiguity`` is ``group``. A decimal comma is read
    in ``auto`` mode only when a thousands separator shows it (``1.299,50``,
    ``1 299,50``); ``4,5`` and ``29,90`` stay text with ``ambiguity``
    ``comma``, so the caller can point to ``--decimal comma``.
    """
    text = token
    sign = ""
    if text[:1] in "+-":
        sign, text = text[0], text[1:]
    if sum(ch.isdigit() for ch in text) > MAX_DIGITS:
        return None, None
    if decimal == "point":
        dec, thousands = ".", {",", " "}
    elif decimal == "comma":
        dec, thousands = ",", {".", " "}
    else:
        has_comma, has_point = "," in text, "." in text
        if has_comma and has_point:
            dec = "," if text.rfind(",") > text.rfind(".") else "."
            thousands = {"." if dec == "," else ","}
        elif has_comma or has_point:
            sep = "." if has_point else ","
            if re.fullmatch(r"[1-9][0-9]{0,2}[.,][0-9]{3}", text):
                return None, "group"
            if text.count(sep) > 1:
                dec, thousands = None, {sep}
            elif sep == "." or " " in text:
                dec, thousands = sep, {" "}
            else:
                return None, "comma" if re.fullmatch(r"[0-9]+,[0-9]+", text) else None
        else:
            dec, thousands = None, {" "}
    if dec is not None and text.count(dec) > 1:
        return None, None
    if dec is not None and dec in text:
        whole, _, frac = text.partition(dec)
        if not re.fullmatch(r"[0-9]+", frac):
            return None, None
    else:
        whole, frac = text, ""
    seps = set(re.sub(r"[0-9]", "", whole))
    if seps:
        sep = seps.pop()
        if seps or sep not in thousands or not re.fullmatch(r"[0-9]{1,3}(?:" + re.escape(sep) + r"[0-9]{3})+", whole):
            return None, None
        whole = whole.replace(sep, "")
    elif not re.fullmatch(r"[0-9]+", whole):
        return None, None
    if len(whole) > 1 and whole[0] == "0":
        return None, None  # "0420", "00123": a code, not a number; the zeros would be lost
    if frac:
        if len((whole + frac).lstrip("0")) > MAX_FLOAT_DIGITS:
            return None, None  # a float would show digits the source does not have
        return float(f"{sign}{whole}.{frac}") + 0, None  # "+ 0": -0.0 is shown as 0
    return int(f"{sign}{whole}"), None


_AMBIGUITY_ISSUES = {"group": "ambiguous_number", "comma": "ambiguous_decimal"}


def _parse(raw: Any, decimal: str = "auto", stated: Optional[set] = None
           ) -> tuple[Any, Optional[str], Optional[str], Optional[str]]:
    """Parse one cell. Returns ``(value, unit, raw_text, issue)``.

    ``issue`` is ``ambiguous_number`` (``1,598``), ``ambiguous_decimal``
    (``29,90`` in ``auto`` mode) or ``text_truncated`` when the caller
    should warn, else None.
    """
    if raw is None:
        return None, None, None, None
    if isinstance(raw, bool):
        return raw, None, "yes" if raw else "no", None
    if isinstance(raw, (int, float)):
        if raw != raw or raw in (float("inf"), float("-inf")):
            return None, None, str(raw), None
        return raw + 0, None, str(raw), None  # "+ 0" turns -0.0 into 0.0
    full = _collapse(raw)
    text = _cap(full)
    issue = "text_truncated" if len(full) > MAX_CELL_CHARS else None
    if _is_missing(text):
        return None, None, text or None, None
    match = _VALUE_RE.match(text)
    if not match:
        return text, None, text, issue
    unit = match.group("unit")
    unit = unit.strip() if unit else None
    glued = bool(unit) and not match.group("space")
    if glued and _ORDINAL.fullmatch(text):
        return text, None, text, issue  # "1st", "21st", "3rd": an ordinal, never a number and a unit
    if unit and not _is_unit(unit, stated):
        return text, None, text, issue
    if glued and unit in _AMBIGUOUS_GLUED_UNITS and not (stated and unit in stated):
        # "5g", "3d", "5A": text for now; _settle_glued reads it as a number
        # and unit only if another cell in the column writes the unit spaced.
        if match.group("sym") or match.group("code"):
            return text, None, text, issue
        number, ambiguous = _number(match.group("num"), decimal)
        if number is None:
            return text, None, text, _AMBIGUITY_ISSUES.get(ambiguous, issue)
        return text, unit, text, "glued_unit"
    code = match.group("code")
    if code and code not in CURRENCY_CODES:
        return text, None, text, issue
    prefix = match.group("sym") or code
    if prefix and unit:
        # "$1,299.00 USD": the code names the currency, the symbol agrees.
        # A second unit that is not a currency code, or two different
        # codes, cannot be read as one price.
        sym = match.group("sym")
        if unit not in CURRENCY_CODES or (code and code != unit) or (sym and unit not in _SYMBOL_CODES[sym]):
            return text, None, text, issue
    elif prefix:
        unit = prefix
    number, ambiguous = _number(match.group("num"), decimal)
    if number is None:
        return text, None, text, _AMBIGUITY_ISSUES.get(ambiguous, issue)
    return number, unit, text, None


def parse_value(raw: Any, decimal_comma: bool = False, decimal: Optional[str] = None,
                stated: Optional[set] = None) -> tuple[Any, Optional[str], Optional[str]]:
    """Parse one cell. Returns ``(value, unit, raw_text)``.

    ``value`` is None when the source does not state a value. Numbers come back
    as int or float with a unit only when that unit is a real unit (see
    ``UNITS``, ``CURRENCY_CODES``) or one the source states (``stated``);
    anything else is kept as cleaned text with no unit. Booleans stay
    booleans. ``decimal`` is ``auto`` (default), ``point`` or ``comma``;
    ``decimal_comma=True`` is the same as ``decimal="comma"``.
    """
    mode = decimal or ("comma" if decimal_comma else "auto")
    value, unit, raw_text, issue = _parse(raw, mode, stated)
    if issue == "glued_unit":
        return value, None, raw_text  # "5g" alone: text, see _settle_glued for the column rule
    return value, unit, raw_text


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

    def __init__(self, decimal: str = "auto"):
        self.decimal = decimal
        self.products: list[dict] = []
        self.columns: dict[str, dict] = {}
        self.warnings: list[dict] = []
        self.warning_counts: dict[str, int] = {}
        self.attribute_count = 0
        self.dropped_attributes: dict[str, None] = {}
        self.products_over_cap = 0
        self._headers: dict[str, tuple[str, Any, Optional[str]]] = {}
        for key, (label, _aliases) in _CORE_COLUMNS.items():
            self.columns[key] = {"key": key, "label": label, "kind": "core", "header_units": {}}

    def warn(self, code: str, message: str, source: Optional[str] = None) -> None:
        """Count every warning; keep the first MAX_WARNING_EXAMPLES of each kind."""
        count = self.warning_counts.get(code, 0) + 1
        self.warning_counts[code] = count
        if count > MAX_WARNING_EXAMPLES:
            return
        entry = {"code": code, "message": message}
        if source:
            entry["source"] = source
        self.warnings.append(entry)

    @property
    def full(self) -> bool:
        return len(self.products) >= MAX_PRODUCTS

    def column_for(self, label: str, plain: bool = False) -> Optional[str]:
        """Column key for an attribute label, creating the column if needed.

        ``plain`` skips the core-column aliases (a qualified header such as
        "Price (MSRP)" gets a column of its own).
        """
        key = norm_key(label)
        for core_key, (_label, aliases) in _CORE_COLUMNS.items():
            if not plain and key in aliases:
                key = core_key
                break
        if key not in self.columns:
            if self.attribute_count >= MAX_ATTRIBUTES:
                self.dropped_attributes.setdefault(key, None)
                return None
            self.attribute_count += 1
            self.columns[key] = {"key": key, "label": clean_text(label), "kind": "attribute",
                                 "header_units": {}}
        return key

    def classify(self, header: str) -> tuple[str, Any, Optional[str]]:
        """What a CSV/JSON field header means, cached: (kind, target, header_unit).

        kind is name, url, currency, identifier (target: property) or column
        (target: column key, None when the attribute cap dropped it).
        """
        cached = self._headers.get(header)
        if cached is not None:
            return cached
        label, header_unit = split_header_unit(header)
        # Reserved names match without a qualifier bracket: "Name (model)" is
        # still the name, and "Price (MSRP)" is a price, in a column of its
        # own (see below).
        base_label, qualifier = _header_bracket(label)
        key = norm_key(base_label)
        core = next((k for k, (_lbl, aliases) in _CORE_COLUMNS.items() if key in aliases), None)
        if key in _NAME_ALIASES:
            result: tuple[str, Any, Optional[str]] = ("name", None, None)
        elif key in _URL_ALIASES:
            result = ("url", None, None)
        elif key in _CURRENCY_ALIASES:
            result = ("currency", None, None)
        elif key in _IDENTIFIER_ALIASES:
            result = ("identifier", _IDENTIFIER_ALIASES[key], None)
        elif core and qualifier:
            # A qualified core header keeps its own column, so one input's
            # "Price (MSRP)" never relabels another input's plain "Price".
            # A qualified price is a price column (kind "price") with a role:
            # "selling" when the qualifier means the current selling price
            # ("sale", "incl. VAT", "US$"), "list" for an MSRP, list or former
            # price, else "other" ("2024", "from").
            # Other qualified core headers are plain attributes.
            target = self.column_for(label, plain=True)
            if target is not None and core == "price":
                column = self.columns[target]
                column["kind"] = "price"
                column["price_role"] = _price_role(qualifier)
            result = ("column", target, header_unit)
        else:
            result = ("column", self.column_for(label), header_unit)
        self._headers[header] = result
        return result

    def add_product(self, name: Any, source: str, page: Optional[str] = None) -> Optional[dict]:
        if self.full:
            self.products_over_cap += 1
            return None
        name_full = _collapse(name) if isinstance(name, (str, int, float)) and not isinstance(name, bool) else ""
        if not name_full or _is_missing(name_full):
            self.warn("missing_name", "Product skipped: it has no name, and a name is never invented.", source)
            return None
        name_text = _cap(name_full)
        if len(name_full) > MAX_CELL_CHARS:
            self.warn("text_truncated", f"Product name {name_text!r} cut to {MAX_CELL_CHARS} characters.", source)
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
        field header, JSON value object, or PropertyValue unitText). A unit written in the
        value itself wins over the column header unit; neither is converted.
        """
        if column_key is None:
            return
        label = self.columns[column_key]["label"]
        if column_key in product["cells"] and product["cells"][column_key]["status"] == "known":
            self.warn("duplicate_value", f"{product['name']!r}: second value for {label!r} ignored.", source)
            return
        expected = clean_text(unit) if isinstance(unit, str) and unit.strip() else None
        if isinstance(raw, (dict, list)):
            self.warn("unsupported_value", f"{product['name']!r}: nested value for {label!r} not read.", source)
            value, cell_unit, raw_text, issue = None, None, None, None
        else:
            value, cell_unit, raw_text, issue = _parse(raw, self.decimal, {expected} if expected else None)
        glued = None
        if issue == "glued_unit":
            # "5g": kept as text; _settle_glued reads it as 5 g only if the
            # column shows that g is meant (see _AMBIGUOUS_GLUED_UNITS).
            glued = (_parse(raw_text, self.decimal, {cell_unit})[0], cell_unit)
            cell_unit = None
        if issue == "ambiguous_number":
            self.warn("ambiguous_number", f"{product['name']!r}: {label!r} is {raw_text!r}, which could be a "
                      "thousands group or a decimal part; kept as text. Pass --decimal point or "
                      "--decimal comma to say which.", source)
        elif issue == "ambiguous_decimal":
            self.warn("ambiguous_number", f"{product['name']!r}: {label!r} is {raw_text!r}; a decimal comma is "
                      "not read unless --decimal comma says so, so it is kept as text. Pass --decimal comma "
                      "if the comma is the decimal separator.", source)
        elif issue == "text_truncated":
            self.warn("text_truncated", f"{product['name']!r}: {label!r} cut to {MAX_CELL_CHARS} characters.",
                      source)
        if value is not None and isinstance(value, (int, float)) and not isinstance(value, bool):
            if cell_unit and expected and cell_unit != expected:
                self.warn("unit_mismatch", f"{product['name']!r}: {label!r} is {raw_text!r} but the expected "
                          f"unit is {expected!r}; kept as written, not converted.", source)
            cell_unit = cell_unit or expected
        else:
            cell_unit = None
        cell = make_cell(value, cell_unit, raw_text, source)
        if glued and expected is None:
            cell["_glued"] = glued
        elif glued:
            self.warn("glued_unit", f"{product['name']!r}: {label!r} is {raw_text!r}, which does not match the "
                      f"column unit {expected!r}; kept as text.", source)
        if unit_is_code and cell_unit and cell_unit == expected:
            # A UN/CEFACT unitCode such as KGM, shown as written, never translated.
            cell["unit_code"] = True
        product["cells"][column_key] = cell

    def finish_warnings(self) -> None:
        """One warning per cap that was hit, with a count."""
        if self.products_over_cap:
            self.warn("too_many_products", f"{self.products_over_cap} more products skipped: only the first "
                      f"{MAX_PRODUCTS} are read.")
        if self.dropped_attributes:
            names = list(self.dropped_attributes)
            sample = ", ".join(repr(n) for n in names[:5])
            self.warn("too_many_attributes", f"{len(names)} attributes dropped: only the first {MAX_ATTRIBUTES} "
                      f"are read (dropped: {sample}{', ...' if len(names) > 5 else ''}).")


def _set_url(builder: _Builder, product: dict, raw: Any, source: str) -> None:
    if not isinstance(raw, str) or _is_missing(_collapse(raw)):
        return
    url = _clean_url(raw)
    if url:
        product["url"] = url
        return
    shown = _cap(_collapse(raw))
    if len(_collapse(raw)) > MAX_URL_CHARS:
        builder.warn("invalid_url", f"{product['name']!r}: url longer than {MAX_URL_CHARS} characters; "
                     "not used (a URL is never shortened).", source)
    elif re.match(r"^https?://", shown, re.I):
        builder.warn("invalid_url", f"{product['name']!r}: url {shown!r} is not a valid http(s) URL (it has "
                     "a space or no host); not used.", source)
    else:
        builder.warn("invalid_url", f"{product['name']!r}: url {shown!r} is not http(s); not used.", source)


def _record_fields(builder: _Builder, product: dict, fields: list[tuple[str, Any, str, Optional[str]]]) -> None:
    """Apply (header, raw, source, explicit_unit) fields from a CSV row or JSON object."""
    currency = None
    currency_source = None
    for header, raw, source, explicit_unit in fields:
        kind, target, header_unit = builder.classify(header)
        if kind == "name":
            continue
        if kind == "url":
            _set_url(builder, product, raw, source)
            continue
        if kind == "currency":
            value = parse_value(raw)[0]
            if value is not None:
                currency, currency_source = clean_text(value), source
            continue
        if kind == "identifier":
            if isinstance(raw, (int, str)) and not isinstance(raw, bool):
                text = clean_text(raw)
                if text and not _is_missing(text):
                    product["identifiers"][target] = text
            continue
        builder.set_cell(product, target, raw, source, explicit_unit or header_unit)
        # An empty cell says nothing about the unit of the column.
        if target and header_unit and not isinstance(raw, (dict, list)) and parse_value(raw)[0] is not None:
            builder.columns[target]["header_units"].setdefault(id(product), header_unit)
    if not currency:
        return
    for key, price in product["cells"].items():
        if key != "price" and builder.columns[key]["kind"] != "price":
            continue
        if price["status"] == "known" and _is_number(price["value"]):
            if price["unit"] and price["unit"] != currency:
                builder.warn("unit_mismatch", f"{product['name']!r}: {builder.columns[key]['label']!r} unit "
                             f"{price['unit']!r} differs from currency {currency!r}; kept as written.",
                             currency_source)
            elif not price["unit"]:
                price["unit"] = currency


# ---------------------------------------------------------------------------
# Readers
# ---------------------------------------------------------------------------

def _pointer(parts: list) -> str:
    return "#/" + "/".join(str(p).replace("~", "~0").replace("/", "~1") for p in parts) if parts else "#"


def _has_name_column(headers: list[str]) -> Optional[int]:
    """The name column: ``name``, ``product`` or ``product name``, else a ``Model`` column."""
    keys = [norm_key(_header_base(h)) for h in headers]
    found = next((i for i, key in enumerate(keys) if key in _NAME_ALIASES), None)
    if found is None:
        found = next((i for i, key in enumerate(keys) if key == _CSV_NAME_FALLBACK), None)
    return found


def _csv_rows(text: str, delimiter: str) -> Iterator[list[str]]:
    """Rows of a strict CSV. An error names the lines of the row it is in.

    A wrong quote can swallow the lines after it, so the csv module may notice
    it far below: the row's first line is where to look.
    """
    reader = csv.reader(io.StringIO(text), delimiter=delimiter, strict=True)
    first = 1
    try:
        for row in reader:
            yield row
            first = reader.line_num + 1
    except csv.Error as exc:
        last = reader.line_num
        where = f"lines {first} to {last}" if last > first else f"line {first}"
        raise csv.Error(f"{where}: {exc}") from None


def _pick_delimiter(text: str, label: str, delimiter: Optional[str]) -> tuple[str, list[str], int]:
    """The delimiter whose header row has a name column: given, sniffed, then , ; tab."""
    candidates: list[str] = []
    if delimiter:
        candidates = [delimiter]
    else:
        try:
            candidates.append(csv.Sniffer().sniff(text[:65536], delimiters=",;\t").delimiter)
        except csv.Error:
            pass
        candidates += [d for d in (",", ";", "\t") if d not in candidates]
    first_error: Optional[csv.Error] = None
    parsed_any = False
    for candidate in candidates:
        try:
            header_row = next(_csv_rows(text, candidate), None)
        except csv.Error as exc:
            if delimiter is not None:
                raise
            first_error = first_error or exc
            continue
        parsed_any = True
        if not header_row:
            raise InputError(f"{label}: empty CSV")
        headers = [clean_text(h) for h in header_row]
        name_index = _has_name_column(headers)
        if name_index is not None:
            return candidate, headers, name_index
    if not parsed_any and first_error is not None:
        raise first_error
    tried = " ".join(repr(d) for d in candidates)
    raise InputError(f"{label}: CSV needs a 'name', 'product' or 'model' column (delimiters tried: {tried})"
                     + (f"; {first_error}" if first_error else ""))


def read_csv(builder: _Builder, text: str, label: str, delimiter: Optional[str] = None) -> tuple[int, str]:
    """Read one product per CSV row. Returns (products added, delimiter used)."""
    if not text.strip():
        raise InputError(f"{label}: empty CSV")
    # A cell can be as large as the file; the cell itself is then capped.
    # The limit is process-wide, so it is put back after this read.
    saved_limit = csv.field_size_limit()
    if saved_limit < MAX_INPUT_BYTES + 1:
        csv.field_size_limit(MAX_INPUT_BYTES + 1)
    try:
        return _read_csv_rows(builder, text, label, delimiter)
    finally:
        csv.field_size_limit(saved_limit)


def _read_csv_rows(builder: _Builder, text: str, label: str, delimiter: Optional[str]) -> tuple[int, str]:
    delimiter, headers, name_index = _pick_delimiter(text, label, delimiter)
    reader = _csv_rows(text, delimiter)
    next(reader, None)
    # Classify each header once; fields dropped by the attribute cap are skipped.
    active = [(i, h) for i, h in enumerate(headers)
              if i != name_index and h and builder.classify(h)[0:2] != ("column", None)]
    if norm_key(_header_base(headers[name_index])) == _CSV_NAME_FALLBACK:
        builder.warn("name_column", f"No name or product column; the {headers[name_index]!r} column is read "
                     "as the product name.", label)
    added = 0
    data_rows = matching = 0
    for line_no, row in enumerate(reader, start=2):
        if not any(cell.strip() for cell in row):
            continue
        data_rows += 1
        if len(row) != len(headers):
            # Reading such a row would put values under the wrong headers (an
            # unquoted "1,299" or "Price (MSRP, EUR)" shifts every later cell),
            # and a short row may be the shifted one, so it is not read at all.
            builder.warn("row_length", f"Row {line_no} has {len(row)} cells but the header has {len(headers)}; "
                         "the row is not read. Quote any header or cell that contains the delimiter "
                         f"({delimiter!r}).", f"{label}#row={line_no}")
            continue
        matching += 1
        if builder.full:
            builder.products_over_cap += 1
            continue
        row_source = f"{label}#row={line_no}"
        product = builder.add_product(row[name_index] if name_index < len(row) else "", row_source)
        if product is None:
            continue
        added += 1
        fields = [(h, row[i], f"{row_source};column={h}", None) for i, h in active]
        _record_fields(builder, product, fields)
    if data_rows and not matching:
        raise InputError(_row_length_error(label, headers, delimiter))
    return added, delimiter


def _row_length_error(label: str, headers: list[str], delimiter: str) -> str:
    """The error for a CSV where no row has as many cells as the header."""
    message = (f"{label}: no row has the header's {len(headers)} cells, so no row is read (cells would land "
               f"under the wrong headers). Quote any header or cell that contains the delimiter ({delimiter!r})")
    split = [h for h in headers if h.count("(") > h.count(")") or h.count("[") > h.count("]")]
    if split:
        message += f"; the header {split[0]!r} looks cut at a delimiter, for example write \"Price (MSRP, EUR)\""
    return message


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


# Top-level keys that hold the product list in plain product JSON. Any other
# shape needs --path: the reader never guesses which nested list holds the
# products (a "breadcrumbs" or "filters" list looks just like one).
_LIST_KEYS = ("products", "items", "itemListElement")
MAX_PATH_CHARS = 256
MAX_CANDIDATES = 10
_PATH_FORBIDDEN = re.compile(r"[*?\[\]]")
_INDEX = re.compile(r"[0-9]+")  # ASCII digits only: str.isdigit() also accepts "²", which int() rejects


def _product_list(data: Any) -> tuple[Optional[list], list]:
    """The product list by the top-level rule and its pointer base, or (None, []).

    A top-level list, or the one list under a known key (``products``,
    ``items``, ``itemListElement``). Two known keys that both hold a list
    are not chosen between: (None, []).
    """
    if isinstance(data, list):
        return data, []
    if isinstance(data, dict):
        keys = [key for key in _LIST_KEYS if isinstance(data.get(key), list)]
        if len(keys) == 1:
            return data[keys[0]], [keys[0]]
    return None, []


def parse_json_path(text: str) -> list[str]:
    """Split a ``--path`` value (``data.products``) into its keys, or raise InputError.

    A dot path only: no wildcards (``*``, ``?``), no brackets and no empty
    key. A key that is a whole number also indexes a list (``pages.0.items``).
    """
    if not isinstance(text, str) or not text.strip():
        raise InputError("--path must name a list, for example --path data.products")
    text = text.strip()
    if len(text) > MAX_PATH_CHARS:
        raise InputError(f"--path is longer than {MAX_PATH_CHARS} characters")
    parts = text.split(".")
    if parts[0] == "$":
        raise InputError("--path is a plain dot path: write data.products, not $.data.products")
    if any(not part or _PATH_FORBIDDEN.search(part) for part in parts):
        raise InputError(f"--path {text!r} is not a dot path such as data.products (no wildcards, brackets "
                         "or empty keys)")
    return parts


def _resolve_path(data: Any, parts: list[str], label: str) -> tuple[Any, list]:
    """The value at a dot path and its JSON pointer parts, or raise InputError naming the step that failed."""
    node, pointer = data, []
    for depth, part in enumerate(parts):
        where = ".".join(parts[:depth]) or "the top level"
        if isinstance(node, dict) and part in node:
            node = node[part]
            pointer.append(part)
        elif isinstance(node, list) and _INDEX.fullmatch(part) and int(part) < len(node):
            node = node[int(part)]
            pointer.append(int(part))
        else:
            raise InputError(f"{label}: --path {'.'.join(parts)!r}: {where} has no {part!r}")
    return node, pointer


def _candidate_paths(data: Any) -> list[str]:
    """Dot paths a user could pass to ``--path``: lists of objects, and JSON-LD Product objects.

    Only object keys are followed. A list is not searched inside (a list
    nested in a product, such as its variants, is never offered), and
    neither is a JSON-LD object: it is offered when it is a Product or holds
    one (an ``@graph`` or ItemList wrapper). Keys that a dot path cannot
    spell (empty, or with a dot, wildcard, bracket or control character)
    are skipped. No recursion.
    """
    found: list[str] = []
    stack: list[tuple[Any, list[str]]] = [(data, [])]
    while stack:
        node, path = stack.pop()
        if isinstance(node, list):
            if path and any(isinstance(item, dict) for item in node):
                found.append(".".join(path))
            continue
        if not isinstance(node, dict):
            continue
        if path and _is_jsonld_node(node):
            # A Product, or a wrapper (@graph, ItemList) that holds one.
            if _find_products(node, [])[0]:
                found.append(".".join(path))
            continue
        stack.extend((child, path + [str(key)]) for key, child in reversed(list(node.items()))
                     if _spellable_key(str(key)))
    return found


def _spellable_key(key: str) -> bool:
    """A key a dot path can name and a terminal can show: not empty, no dot, wildcard, bracket,
    leading @, or control character."""
    return (bool(key) and "." not in key and not _PATH_FORBIDDEN.search(key) and not key.startswith("@")
            and not any(unicodedata.category(ch) in ("Cc", "Cf") for ch in key))


def _shape_error(data: Any, label: str) -> InputError:
    """The error for JSON whose product list is not at the top level, naming the paths to choose from."""
    base = f"{label}: expected a list of products, {{\"products\": [...]}}, JSON-LD, or parse_html/render_page " \
           "JSON output"
    if isinstance(data, dict):
        known = [key for key in _LIST_KEYS if isinstance(data.get(key), list)]
        if len(known) > 1:
            return InputError(f"{label}: both {' and '.join(known)} hold a list; pass --path with the one "
                              f"that holds the products, for example --path {known[0]}", known)
        candidates = _candidate_paths(data)
        if candidates:
            shown = ", ".join(candidates[:MAX_CANDIDATES])
            more = f" (and {len(candidates) - MAX_CANDIDATES} more)" if len(candidates) > MAX_CANDIDATES else ""
            return InputError(f"{base}. The product list is not at the top level, and it is not guessed. "
                              f"Candidates: {shown}{more}. Pass --path with the one that holds the products, "
                              f"for example --path {candidates[0]}", candidates[:MAX_CANDIDATES])
    return InputError(base)


def read_json_at(builder: _Builder, data: Any, label: str, parts: list[str]) -> int:
    """Read exactly the list (or JSON-LD object) at a ``--path`` dot path."""
    node, pointer = _resolve_path(data, parts, label)
    if isinstance(node, list):
        return _read_list(builder, node, label, pointer)
    if _is_jsonld_node(node):
        return read_jsonld(builder, node, label, base=pointer)
    kind = "an object" if isinstance(node, dict) else type(node).__name__
    raise InputError(f"{label}: --path {'.'.join(parts)!r} is {kind}, not a list of products")


def _read_plain_item(builder: _Builder, item: Any, label: str, path: list) -> int:
    """Read one plain product object. Returns 1 when a product was added."""
    item_source = f"{label}{_pointer(path)}"
    if not isinstance(item, dict):
        builder.warn("invalid_product", "Entry is not an object; skipped.", item_source)
        return 0
    if builder.full:
        builder.products_over_cap += 1
        return 0
    name = next((v for k, v in item.items() if norm_key(k) in _NAME_ALIASES), None)
    product = builder.add_product(name, item_source)
    if product is None:
        return 0
    fields = []
    for key, raw, fpath, unit, custom in _json_fields(item, path):
        source = f"{label}{_pointer(fpath)}"
        if isinstance(custom, str) and _collapse(custom):
            custom_url = _clean_url(custom)
            if custom_url or len(_collapse(custom)) <= MAX_CELL_CHARS:
                source = f"{source} ({custom_url or _collapse(custom)})"
            else:
                builder.warn("invalid_source", f"{product['name']!r}: source for {key!r} is too long or "
                             "not an http(s) URL; the file locator is kept instead.", source)
        fields.append((key, raw, source, unit))
    _record_fields(builder, product, fields)
    return 1


def read_product_json(builder: _Builder, data: Any, label: str) -> int:
    """Read a list of plain product objects (not JSON-LD) by the top-level rule."""
    items, base = _product_list(data)
    if items is None:
        raise _shape_error(data, label)
    return _read_plain_list(builder, items, label, base)


def _read_plain_list(builder: _Builder, items: list, label: str, base: list) -> int:
    added = 0
    for index, item in enumerate(items):
        if builder.full:
            builder.products_over_cap += sum(1 for rest in items[index:] if isinstance(rest, dict))
            break
        added += _read_plain_item(builder, item, label, base + [index])
    return added


def _is_jsonld_node(value: Any) -> bool:
    """A JSON object that is JSON-LD by its own keys: @type, @graph or @context."""
    return isinstance(value, dict) and any(k in value for k in ("@type", "@graph", "@context"))


def _read_list(builder: _Builder, items: list, label: str, base: list) -> int:
    """Read a product list: JSON-LD, plain, or mixed entry by entry (``mixed_input``)."""
    members = [item for item in items if isinstance(item, dict)]
    linked = [item for item in members if _is_jsonld_node(item)]
    if not linked:
        return _read_plain_list(builder, items, label, base)
    if len(linked) == len(members):
        return read_jsonld(builder, items, label, base=base)
    builder.warn("mixed_input", f"{len(linked)} of {len(members)} entries are JSON-LD nodes and the rest are "
                 "plain product objects; each entry is read as what it is. Check that no product is listed "
                 "twice.", f"{label}{_pointer(base)}")
    added = 0
    for index, item in enumerate(items):
        if _is_jsonld_node(item):
            added += read_jsonld(builder, item, label, base=base + [index])
        else:
            added += _read_plain_item(builder, item, label, base + [index])
    return added


def read_json(builder: _Builder, data: Any, label: str, path: Optional[list[str]] = None) -> int:
    """Read JSON as JSON-LD or plain products, decided by the top level only.

    JSON-LD: an object with @type, @graph or @context, or a list (or
    known-key list) whose object members all carry one. Plain products: a
    top-level list, or the list under ``products``, ``items`` or
    ``itemListElement``; a ``@type`` nested inside a plain product is a
    value of that product and never makes the file JSON-LD. A list that
    mixes the two is read member by member, each as what it is, with a
    ``mixed_input`` warning, so no row is dropped. A top-level JSON-LD
    object with no Product node reads only a plain ``products`` list
    (``wrapped_input`` warning); see ``_read_jsonld_top``.

    Any other shape (``{"data": {"products": [...]}}``) is not guessed at:
    InputError names the lists found, and ``path`` (``--path
    data.products``, split by ``parse_json_path``) reads exactly that list.
    """
    if path:
        return read_json_at(builder, data, label, path)
    if _is_jsonld_node(data):
        return _read_jsonld_top(builder, data, label)
    items, base = _product_list(data)
    if items is not None:
        return _read_list(builder, items, label, base)
    raise _shape_error(data, label)


def _has_plain_member(items: Any) -> bool:
    return isinstance(items, list) and any(isinstance(i, dict) and not _is_jsonld_node(i) for i in items)


def _read_jsonld_top(builder: _Builder, data: dict, label: str) -> int:
    """Read a JSON-LD top-level object.

    Its Product nodes when it has any. With none, the only fallback is a
    plain ``products`` list (a ``@context`` wrapped around plain products,
    ``wrapped_input`` warning). A plain ``items`` or ``itemListElement``
    list under a JSON-LD node is a BreadcrumbList or ItemList of links as
    often as a product list, so it is never read as rows: InputError names
    it as a candidate and ``--path itemListElement`` reads it on purpose.
    """
    if _find_products(data, [])[0]:
        return read_jsonld(builder, data, label)
    if _has_plain_member(data.get("products")):
        builder.warn("wrapped_input", "The top level has @type, @graph or @context but holds no Product "
                     "node; its plain product list (#/products) is read instead.", label)
        return _read_list(builder, data["products"], label, ["products"])
    lists = [key for key in ("items", "itemListElement") if _has_plain_member(data.get(key))]
    if lists:
        kind = ", ".join(_collapse(t)[:60] for t in _node_types(data)[:3]) or "JSON-LD"
        raise InputError(f"{label}: the top level is {kind} with no Product node, and the members of its "
                         f"{' and '.join(lists)} list have no Product @type (a breadcrumb or a list of links "
                         "looks the same), so they are not read as products. If that list does hold the "
                         f"products, pass --path {lists[0]}", lists)
    return read_jsonld(builder, data, label)


def _is_product(node: dict) -> bool:
    types = set(_node_types(node))
    if not types & _PRODUCT_TYPES:
        return False
    # A ProductGroup co-typed as Product is a container: its variants are the rows.
    return not ("ProductGroup" in types and node.get("hasVariant") is not None)


def _find_products(payload: Any, base: list) -> tuple[list[tuple[dict, list]], list[tuple[dict, list, list]]]:
    """Product nodes in document order, without recursion.

    Returns ``(rows, nested)``. ``rows`` are top-level products: members of
    the payload, an ``@graph``, an ``ItemList`` or a ``ProductGroup``'s
    ``hasVariant``. A Product-typed object inside a product (``model``,
    ``isSimilarTo``, ``isRelatedTo``, ``offers.itemOffered`` and the like) is
    an attribute of that product, never a row of its own; it is listed in
    ``nested`` as ``(node, path, parent_path)`` so the caller can warn.
    """
    rows: list[tuple[dict, list]] = []
    nested: list[tuple[dict, list, list]] = []
    seen: set[int] = set()
    stack: list[tuple[Any, list]] = [(payload, list(base))]
    while stack:
        node, path = stack.pop()
        if isinstance(node, list):
            stack.extend((child, path + [i]) for i, child in reversed(list(enumerate(node))))
            continue
        if not isinstance(node, dict) or id(node) in seen:
            continue
        seen.add(id(node))
        if _is_product(node):
            rows.append((node, path))
            inner: list[tuple[Any, list]] = [(child, path + [k]) for k, child in node.items() if k != "@context"]
            while inner:
                child, cpath = inner.pop()
                if isinstance(child, list):
                    inner.extend((c, cpath + [i]) for i, c in enumerate(child))
                elif isinstance(child, dict) and id(child) not in seen:
                    seen.add(id(child))
                    if set(_node_types(child)) & _PRODUCT_TYPES:
                        nested.append((child, cpath, path))
                    inner.extend((c, cpath + [k]) for k, c in child.items() if k != "@context")
            continue
        stack.extend((child, path + [k]) for k, child in reversed(list(node.items())) if k != "@context")
    nested.sort(key=lambda item: [str(p) for p in item[1]])
    return rows, nested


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


# Schema.org PriceTypeEnumeration members that are not the current selling
# price. Google marks a strikethrough price with priceType StrikethroughPrice
# (ListPrice during a transition), and says not to put a priceType on the
# active price.
_NOT_SELLING_PRICE_TYPES = frozenset({
    "strikethroughprice", "listprice", "msrp", "srp", "invoiceprice", "minimumadvertisedprice"})


def _not_selling_price_type(value: Any) -> Optional[str]:
    """The priceType name when it marks a price that is not the selling price, else None.

    Full URLs (https://schema.org/StrikethroughPrice) and short forms
    (StrikethroughPrice, schema:ListPrice) match alike.
    """
    for item in value if isinstance(value, list) else [value]:
        if isinstance(item, dict):
            item = item.get("@id")
        if isinstance(item, str):
            name = _schema_enum(item.strip()).rsplit("/", 1)[-1]
            if name.casefold() in _NOT_SELLING_PRICE_TYPES:
                return name
    return None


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
    # Schema.org numbers always use a decimal point, whatever --decimal says.
    saved, builder.decimal = builder.decimal, "point"
    try:
        return _read_jsonld_products(builder, payload, label, page, base)
    finally:
        builder.decimal = saved


def _read_jsonld_products(builder: _Builder, payload: Any, label: str, page: Optional[str],
                          base: Optional[list]) -> int:
    resolve = _reference_resolver(payload)
    rows, nested = _find_products(payload, list(base or []))
    for child, cpath, parent_path in nested:
        kinds = "/".join(t for t in _node_types(child) if t in _PRODUCT_TYPES)
        name = child.get("name")
        shown = f" {clean_text(name)!r}" if isinstance(name, (str, int, float)) and not isinstance(name, bool) else ""
        builder.warn("nested_product_skipped", f"{kinds}{shown} inside the product at "
                     f"{_pointer(parent_path)} is read as that product's attribute, not as a separate "
                     "product row.", f"{label}{_pointer(cpath)}")
    added = 0
    for node, path in rows:
        if builder.full:
            builder.products_over_cap += 1
            continue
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
                    if low is None:
                        text = f"up to {high}"
                    elif high is None:
                        text = f"from {low}"
                    else:
                        text = f"{low} to {high}"
                    builder.set_cell(product, "price", f"{text} {currency}".strip() if currency else text, osrc)
            else:
                price, pcur = offer.get("price"), currency
                if price is None:
                    for spec in _as_dicts(offer.get("priceSpecification")):
                        spec = resolve(spec)
                        if spec.get("price") is None or spec.get("validForMemberTier"):
                            continue
                        kind = _not_selling_price_type(spec.get("priceType"))
                        if kind:
                            # A strikethrough or list price is not what the product sells at.
                            builder.warn("list_price_skipped", f"{product['name']!r}: a priceSpecification "
                                         f"with priceType {kind} is not the selling price; not read as the "
                                         "price.", osrc)
                            continue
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
    return _clean_url(value)


def _decode(raw: bytes, path: str, encoding: Optional[str]) -> tuple[str, str]:
    """Decode input bytes strictly. Returns (text, encoding used).

    With no ``encoding`` given: a UTF-32, UTF-16 or UTF-8 byte order mark
    decides, else the bytes must be valid UTF-8. Bytes that do not decode
    are an input error, never silently replaced.
    """
    if encoding:
        name = encoding
    elif raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        name = "utf-32"
    elif raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        name = "utf-16"
    elif raw.startswith(codecs.BOM_UTF8):
        name = "utf-8-sig"
    else:
        name = "utf-8"
    if not encoding and name == "utf-8" and b"\x00" in raw:
        raise InputError(f"{path}: contains NUL bytes; it may be UTF-16 without a byte order mark. "
                         "Pass --encoding utf-16-le (or utf-16-be).")
    try:
        text = raw.decode(name)
    except LookupError as exc:
        raise InputError(f"{path}: unknown encoding {encoding!r}") from exc
    except UnicodeDecodeError as exc:
        hint = "" if encoding else " Save it as UTF-8, or pass --encoding (for example --encoding cp1252)."
        raise InputError(f"{path}: not valid {name} text (bad byte at offset {exc.start}).{hint}") from exc
    if text.startswith("﻿"):
        text = text[1:]
    if "\x00" in text:
        raise InputError(f"{path}: contains NUL characters; it may be UTF-16 without a byte order mark. "
                         "Pass --encoding utf-16-le (or utf-16-be).")
    return text, name




def _json_depth(data: Any) -> int:
    """Return the deepest list/dict nesting of parsed JSON, without recursion.

    Some Python versions parse very deep JSON without a RecursionError, so the
    depth limit is checked here instead of relying on one.
    """
    deepest = 0
    stack = [(data, 1)]
    while stack:
        node, depth = stack.pop()
        if isinstance(node, dict):
            children = node.values()
        elif isinstance(node, list):
            children = node
        else:
            continue
        deepest = max(deepest, depth)
        stack.extend((child, depth + 1) for child in children if isinstance(child, (dict, list)))
    return deepest


def read_input(builder: _Builder, path: str, encoding: Optional[str] = None,
               delimiter: Optional[str] = None, json_path: Optional[list[str]] = None) -> tuple[int, dict]:
    """Read one input file. Returns (products added, details about the read).

    ``json_path`` (from ``--path``) applies to .json and .jsonld inputs: the
    list at that path is read and nothing else.
    """
    if not os.path.isfile(path):
        raise InputError(f"{path}: file not found")
    with open(path, "rb") as handle:
        raw = handle.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise InputError(f"{path}: larger than {MAX_INPUT_BYTES} bytes")
    text, used = _decode(raw, path, encoding)
    meta: dict[str, Any] = {"encoding": used}
    ext = os.path.splitext(path)[1].lower()
    if ext == ".csv":
        count, meta["delimiter"] = read_csv(builder, text, path, delimiter)
        return count, meta
    if ext in (".html", ".htm"):
        parsed = _parse_html_payload(text, None)
        return read_jsonld(builder, parsed["schema"], path, _web_url(parsed.get("canonical")), ["schema"]), meta
    if ext not in (".json", ".jsonld"):
        raise InputError(f"{path}: unsupported file type {ext or '(none)'}; use .csv, .json, .jsonld or .html")
    try:
        data = json.loads(text)
    except ValueError as exc:  # JSONDecodeError, or a number too long to read
        raise InputError(f"{path}: invalid JSON ({exc})") from exc
    if _json_depth(data) > MAX_JSON_DEPTH:
        raise InputError(f"{path}: nested too deeply to read (more than {MAX_JSON_DEPTH} levels)")
    if json_path:
        return read_json_at(builder, data, path, json_path), meta
    if isinstance(data, dict) and isinstance(data.get("schema"), list) and "title" in data:
        # parse_html.py --json output.
        return read_jsonld(builder, data["schema"], path, _web_url(data.get("canonical")), ["schema"]), meta
    if isinstance(data, dict) and isinstance(data.get("content"), str) and "mode_used" in data:
        # render_page.py --json output: read the rendered DOM's JSON-LD.
        page = _web_url(data.get("url"))
        parsed = _parse_html_payload(data["content"], page)
        return read_jsonld(builder, parsed["schema"], path, page, ["content", "schema"]), meta
    return read_json(builder, data, path), meta


# ---------------------------------------------------------------------------
# Matrix
# ---------------------------------------------------------------------------

def _settle_glued(builder: _Builder) -> None:
    """Read "5g"-style cells as number and unit only where the column shows the unit is meant.

    A glued short unit (see ``_AMBIGUOUS_GLUED_UNITS``) is read only when
    every known cell in the column is that unit and at least one of them
    writes it with a space: "5g" next to "10 g" and "12g". Glued cells are
    never each other's evidence, because product codes come in sets ("5A"
    and "7A" drumsticks, "3d" and "5d" bodies, "5s" and "6s" phones). "1st"
    never gets here. Otherwise the cell stays text with a ``glued_unit``
    warning.
    """
    for column in builder.columns.values():
        key = column["key"]
        cells = [(p, p["cells"][key]) for p in builder.products
                 if key in p["cells"] and p["cells"][key]["status"] == "known"]
        units = {c["_glued"][1] if "_glued" in c else (c["unit"] if _is_number(c["value"]) else None)
                 for _p, c in cells}
        spaced = any("_glued" not in c and _is_number(c["value"]) and c["unit"] for _p, c in cells)
        agreed = spaced and len(units) == 1 and None not in units
        for product, cell in cells:
            glued = cell.pop("_glued", None)
            if glued is None:
                continue
            if agreed:
                cell["value"], cell["unit"] = glued
            else:
                builder.warn("glued_unit", f"{product['name']!r}: {column['label']!r} is {cell['raw']!r}; "
                             f"{glued[1]!r} right after a number is not clearly a unit, so it is kept as text. "
                             f"Write '{_format_number(glued[0])} {glued[1]}' or put the unit in the header.",
                             cell["source"])


def _finalise(builder: _Builder, wanted: Optional[list[str]]) -> tuple[list[dict], list[dict]]:
    """Fill unknown cells, pick columns and settle each column's display unit."""
    _settle_glued(builder)
    columns = [c for c in builder.columns.values()
               if any(p["cells"].get(c["key"], {}).get("status") == "known" for p in builder.products)]
    if wanted:
        by_key = {c["key"]: c for c in columns}
        picked = []
        for label in wanted:
            key = norm_key(split_header_unit(label)[0])
            base = norm_key(_header_base(label))
            if key not in by_key:
                key = next((k for k, (lbl, aliases) in _CORE_COLUMNS.items()
                            if key in aliases or key == norm_key(lbl)), key)
            matches: list[str] = []
            if key not in by_key:
                # "Range" picks the column "Range (WLTP)" when it is the only one with that base.
                matches = [k for k, c in by_key.items() if norm_key(_header_base(c["label"])) == base]
                key = matches[0] if len(matches) == 1 else key
            if key in by_key and by_key[key] not in picked:
                picked.append(by_key[key])
            elif len(matches) > 1:
                shown = ", ".join(repr(by_key[k]["label"]) for k in matches)
                builder.warn("unknown_column", f"Requested column {label!r} matches several columns ({shown}); "
                             "not added. Name the one you want.")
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
        # The label may name a unit only when every cell with a figure has it,
        # from its own value or from the header of its own file.
        stated = [column["header_units"].get(id(p)) for p in builder.products]
        pairs = [(c, c["unit"] or s) for c, s in zip(cells, stated) if c["status"] == "known"]
        figures = [p for p in pairs if re.search(r"\d", str(p[0]["value"]))] or pairs
        agreed = {unit for _cell, unit in figures}
        header_unit = next(iter(agreed)) if len(agreed) == 1 else None
        if len(agreed) > 1:
            for cell, own in figures:
                if own and not cell["unit"] and own.casefold() not in str(cell["value"]).casefold():
                    cell["unit"] = own  # kept as text, "39.990": show the unit in the cell
        units = {c["unit"] for c in numeric}
        unit = None
        if numeric and len(units) == 1 and None not in units:
            # The unit moves into the header only when every numeric cell
            # agrees on it, and either every known cell is numeric or the
            # column definition itself (CSV header, JSON unit) states it.
            # Otherwise each cell keeps its own unit next to its value.
            only = next(iter(units))
            if len(numeric) == len(known) or only == header_unit:
                unit = only
        if len(units) > 1:
            builder.warn("mixed_units", f"Column {column['label']!r} mixes units "
                         f"{sorted(u or 'none' for u in units)}; each cell shows its own unit, nothing converted.")
        label = column["label"]
        if unit is None and header_unit and any(not _is_number(c["value"]) for c in known):
            # The header states a unit but the cells are not all numbers in
            # it ("39.990" under "Preis (EUR)"): keep the stated unit visible.
            label = _with_unit(label, header_unit)
        out_column = {
            "key": column["key"],
            "label": label,
            "unit": unit,
            "kind": column["kind"],
            "numeric": bool(known) and len(numeric) == len(known),
            "known": len(known),
            "unknown": len(cells) - len(known),
        }
        if column["kind"] == "price":
            out_column["price_role"] = column["price_role"]
        out_columns.append(out_column)
    for product in builder.products:
        keep = {c["key"] for c in out_columns}
        product["cells"] = {k: v for k, v in product["cells"].items() if k in keep}
    return out_columns, builder.products


def build_matrix(paths: list[str], decimal_comma: bool = False,
                 columns: Optional[list[str]] = None, decimal: Optional[str] = None,
                 encoding: Optional[str] = None, delimiter: Optional[str] = None,
                 json_path: Optional[str] = None) -> dict:
    """Read every input and return the comparison matrix as a dict.

    ``decimal`` is ``auto`` (default), ``point`` or ``comma``;
    ``decimal_comma=True`` is the same as ``decimal="comma"``. ``json_path``
    is a dot path (``data.products``) to the product list in every JSON
    input whose list is not at the top level. Raises
    InputError for an input that cannot be read, including JSON nested too
    deeply and CSV the csv module rejects.
    """
    mode = decimal or ("comma" if decimal_comma else "auto")
    if mode not in DECIMAL_MODES:
        raise InputError(f"decimal must be one of {', '.join(DECIMAL_MODES)}")
    path_parts = parse_json_path(json_path) if json_path is not None else None
    builder = _Builder(decimal=mode)
    inputs = []
    for path in paths:
        try:
            count, meta = read_input(builder, path, encoding, delimiter, path_parts)
        except RecursionError:
            raise InputError(f"{path}: nested too deeply to read") from None
        except csv.Error as exc:
            raise InputError(f"{path}: CSV could not be read ({exc})") from None
        inputs.append({"path": path, "products": count, **meta})
        if count == 0:
            builder.warn("no_products", "No product could be read from this input.", path)
    builder.finish_warnings()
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
    failure = {} if products else {"error": NO_PRODUCT_ERROR}
    return {
        "ok": bool(products),
        **failure,
        "inputs": inputs,
        "columns": out_columns,
        "products": [
            {"id": p["id"], "name": p["name"], "url": p["url"], "identifiers": p["identifiers"],
             "source": p["source"], "page": p["page"],
             "cells": {c["key"]: p["cells"][c["key"]] for c in out_columns}}
            for p in products
        ],
        "warnings": builder.warnings,
        "warning_counts": dict(builder.warning_counts),
        "warnings_omitted": sum(max(0, n - MAX_WARNING_EXAMPLES) for n in builder.warning_counts.values()),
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
    return f"{value} {cell['unit']}" if cell["unit"] and cell["unit"] != column["unit"] else str(value)


def column_header(column: dict) -> str:
    return _with_unit(column["label"], column["unit"]) if column["unit"] else column["label"]


_MD_SPECIAL = re.compile(r"([\\`*_\[\]<>|#&~@])")
# GFM turns a bare "https://...", "www." or an email address into a link; an
# escaped ":", "." or "@" stops that, so source text never becomes a link on
# the page.
_MD_AUTOLINK = re.compile(r"(?i)\b(https?|ftp)://|\b(www)\.")


def _md(text: str) -> str:
    escaped = _MD_SPECIAL.sub(r"\\\1", text.replace("\n", " "))
    return _MD_AUTOLINK.sub(lambda m: f"{m.group(1)}\\://" if m.group(1) else f"{m.group(2)}\\.", escaped)


_MD_URL_ESCAPES = {" ": "%20", "(": "%28", ")": "%29", "<": "%3C", ">": "%3E", "|": "%7C",
                   "\\": "%5C", "`": "%60", "[": "%5B", "]": "%5D"}


def _md_url(url: str) -> str:
    """Link target safe inside a Markdown table cell (``|`` would split the cell)."""
    return "".join(_MD_URL_ESCAPES.get(ch, ch) for ch in url)


def _md_row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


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
        lines.append(_md_row(["Attribute"] + [name_cell(p) for p in products]))
        lines.append(_md_row(["---"] * (len(products) + 1)))
        for column in columns:
            lines.append(_md_row([_md(column_header(column))]
                                 + [_md(cell_text(p["cells"][column["key"]], column)) for p in products]))
    else:
        lines.append(_md_row(["Product"] + [_md(column_header(c)) for c in columns]))
        lines.append(_md_row(["---"] + ["---:" if c["numeric"] else "---" for c in columns]))
        for product in products:
            lines.append(_md_row([name_cell(product)]
                                 + [_md(cell_text(product["cells"][c["key"]], c)) for c in columns]))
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


def _offer(product: dict, price_columns: list[dict], notes: list[dict]) -> Optional[dict]:
    """The Offer for a product, from its current selling price only, or None (with a note).

    The selling price is the unqualified Price column or a price column whose
    qualifier means the current selling price (``price_role`` ``selling``).
    Every selling price the product states must be a number with an ISO 4217
    currency code, and they must agree: one that cannot be read
    (``price_unreadable``) or two that differ (``price_ambiguous``) give no
    Offer, and no other price column is used in its place. A price with
    another qualifier is never Offer.price: an MSRP or list price
    (``list_price_not_emitted``; Google marks a strikethrough price with
    ``priceSpecification`` and ``priceType``
    ``https://schema.org/StrikethroughPrice``, which is only right for the
    price the shop itself normally charges) or any other qualifier
    (``price_qualifier_not_selling``).
    """
    name = product["name"]
    selling, usable, unreadable = [], {}, []
    for column in price_columns:
        cell = _known(product, column["key"])
        if not cell:
            continue
        role = column.get("price_role", "selling") if column["kind"] == "price" else "selling"
        if role == "list":
            notes.append({"code": "list_price_not_emitted", "message": f"{name!r}: {column['label']!r} "
                          f"({cell['raw']!r}) is a list or recommended price, not the current selling price, "
                          "so it is not emitted as Offer.price. Google marks a strikethrough (regular) price "
                          "with priceSpecification priceType https://schema.org/StrikethroughPrice, which is "
                          "only right for the price the shop itself normally charges; add it by hand if that "
                          "is the case."})
            continue
        if role != "selling":
            notes.append({"code": "price_qualifier_not_selling", "message": f"{name!r}: {column['label']!r} "
                          f"({cell['raw']!r}) has a qualifier that is not known to mean the current selling "
                          "price, so it is not emitted as Offer.price. Name the column Price, or Price (sale), "
                          "if it is the price the product sells at."})
            continue
        selling.append((column, cell))
        if _is_number(cell["value"]) and (cell["unit"] or "") in CURRENCY_CODES:
            usable.setdefault((cell["value"], cell["unit"]), column["label"])
        else:
            unreadable.append((column, cell))
    if unreadable and usable:
        for column, cell in unreadable:
            notes.append({"code": "price_unreadable", "message": f"{name!r}: {column['label']!r} is "
                          f"{cell['raw']!r}, which is not a number with an ISO 4217 currency code. No Offer "
                          "emitted: another price column is not used in its place, since this one may be the "
                          "current price."})
        return None
    if len(usable) > 1:
        shown = ", ".join(f"{label!r}" for label in usable.values())
        notes.append({"code": "price_ambiguous", "message": f"{name!r}: {shown} give different selling "
                      "prices; no Offer emitted, since it is not clear which one is current."})
        return None
    if usable:
        (value, currency), _label = next(iter(usable.items()))
        offer: dict[str, Any] = {"@type": "Offer", "price": value, "priceCurrency": currency}
        availability = _schema_availability(_known(product, "availability"))
        if availability:
            offer["availability"] = f"https://schema.org/{availability}"
        return offer
    for column, cell in selling:
        notes.append({"code": "price_not_emitted", "message": f"{name!r}: {column['label']!r} "
                      f"{cell['raw']!r} has no numeric value with an ISO 4217 currency code; no Offer emitted."})
    return None


def build_jsonld(matrix: dict, caption: Optional[str] = None) -> tuple[dict, list[dict]]:
    """ItemList of Product with known values only. Returns (jsonld, notes)."""
    notes: list[dict] = []
    elements = []
    price_columns = [c for c in matrix["columns"] if c["key"] == "price" or c["kind"] == "price"]
    for position, product in enumerate(matrix["products"], start=1):
        item: dict[str, Any] = {"@type": "Product", "name": product["name"]}
        if product["url"]:
            item["url"] = product["url"]
        for prop, value in product["identifiers"].items():
            item[prop] = value
        brand = _known(product, "brand")
        if brand:
            item["brand"] = {"@type": "Brand", "name": str(brand["value"])}
        offer = _offer(product, price_columns, notes)
        if offer:
            item["offers"] = offer
        rating = _known(product, "rating")
        reviews = _known(product, "review_count")
        ratings = _known(product, "rating count")
        counts = {name: cell["value"] for name, cell in (("reviewCount", reviews), ("ratingCount", ratings))
                  if cell and _is_number(cell["value"])}
        if rating and _is_number(rating["value"]) and counts:
            agg: dict[str, Any] = {"@type": "AggregateRating", "ratingValue": rating["value"]}
            best = re.fullmatch(r"out of (\d+(?:\.\d+)?)", rating["unit"] or "")
            if best:
                agg["bestRating"] = float(best.group(1)) if "." in best.group(1) else int(best.group(1))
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
    parser.add_argument("--decimal", choices=DECIMAL_MODES, default=None,
                        help="Decimal separator in CSV and plain JSON: auto (default; 1,598 and 1.299 are "
                             "ambiguous and stay text), point (1,299.50) or comma (1.299,50). JSON-LD always "
                             "uses a decimal point.")
    parser.add_argument("--decimal-comma", action="store_true",
                        help="Same as --decimal comma.")
    parser.add_argument("--encoding",
                        help="Input encoding, for example cp1252 or utf-16-le (default: byte order mark, "
                             "else strict UTF-8).")
    parser.add_argument("--delimiter",
                        help="CSV delimiter: ',', ';', 'tab' or another single character (default: detected).")
    parser.add_argument("--path", dest="json_path",
                        help="Dot path to the product list in JSON input whose list is not at the top level, "
                             "for example data.products (no wildcards). Applies to every .json/.jsonld input; "
                             "the error for such a file lists the paths found.")
    parser.add_argument("--output", "-o",
                        help="Write to this .md, .html, .txt, .json or .jsonld file in the working or temporary "
                             "folder instead of stdout.")
    output_file.add_overwrite_argument(parser)
    args = parser.parse_args(argv)
    output = output_file.target_or_error(parser, args.output, output_file.TEXT + output_file.DATA, args.overwrite)

    def fail(message: str) -> int:
        if args.format == "json":
            print(json.dumps({"ok": False, "error": message}, indent=2))
        print(f"Error: {message}", file=sys.stderr)
        return 2

    if args.decimal and args.decimal_comma and args.decimal != "comma":
        return fail("--decimal-comma conflicts with --decimal " + args.decimal)
    delimiter = args.delimiter
    if delimiter is not None:
        delimiter = "\t" if delimiter.lower() in ("tab", "\\t") else delimiter
        if len(delimiter) != 1 or delimiter in "\"\r\n" or delimiter.isalnum():
            return fail("--delimiter must be one character such as ',', ';' or 'tab'")
    wanted = [c for c in (s.strip() for s in args.columns.split(","))] if args.columns else None
    try:
        matrix = build_matrix(args.inputs, decimal_comma=args.decimal_comma, decimal=args.decimal,
                              columns=[c for c in wanted if c] if wanted else None,
                              encoding=args.encoding, delimiter=delimiter, json_path=args.json_path)
    except InputError as exc:
        if args.format == "json":
            failure: dict[str, Any] = {"ok": False, "error": str(exc)}
            if exc.candidates:
                failure["candidates"] = exc.candidates
            print(json.dumps(failure, indent=2))
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.format != "json":
        for warning in matrix["warnings"]:
            where = f" [{warning['source']}]" if warning.get("source") else ""
            print(f"Warning: {warning['message']}{where}", file=sys.stderr)
        for code, count in matrix["warning_counts"].items():
            if count > MAX_WARNING_EXAMPLES:
                print(f"Warning: {count - MAX_WARNING_EXAMPLES} more {code} warnings not shown.", file=sys.stderr)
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

    if output:
        output_file.write_text(output, text, args.overwrite)
    else:
        sys.stdout.write(text)
    if not matrix["ok"]:
        print(f"Error: {NO_PRODUCT_ERROR}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
