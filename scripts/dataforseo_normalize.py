#!/usr/bin/env python3
"""
Normalize DataForSEO API responses for consistent consumption by claude-seo skills.

Provides generic helpers (extract_items, truncate_for_context, format_table) and
per-module normalizers (merchant, social, reviews, etc.).

Usage:
    python dataforseo_normalize.py <input.json> [--module merchant|social|reviews]

Can also be imported as a library:
    from dataforseo_normalize import extract_items, normalize_merchant, truncate_for_context

Original concept: Matej Marjanovic (Pro Hub Challenge)
"""

import argparse
import json
import math
import os
import re
import sys
from typing import Any, Optional

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from product_matrix import CURRENCY_CODES  # noqa: E402

# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def extract_items(response: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Extract data items from a DataForSEO response envelope.

    DataForSEO responses follow a consistent structure:
        { "tasks": [ { "result": [ { "items": [...] } ] } ] }

    This function walks the envelope and collects all items into a flat list.

    Args:
        response: Raw DataForSEO JSON response.

    Returns:
        Flat list of item dicts.

    Raises:
        ValueError: a task, a result or an item is not an object.
    """
    def objects(rows: Any, name: str) -> list[dict[str, Any]]:
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError(f"unexpected response: {name} must be a list of objects")
        return rows

    items: list[dict[str, Any]] = []
    for task in objects(response.get("tasks") or [], "tasks"):
        if task.get("status_code") != 20000:
            continue
        for result in objects(task.get("result") or [], "result"):
            result_items = result.get("items")
            if result_items and isinstance(result_items, list):
                items.extend(objects(result_items, "items"))
    return items


def task_errors(response: dict[str, Any]) -> list[str]:
    """Describe the tasks DataForSEO did not complete. Their items are missing."""
    return [
        f"task {n} returned no items: {task.get('status_code')} {task.get('status_message') or ''}".rstrip()
        for n, task in enumerate(response.get("tasks") or [], 1)
        if task.get("status_code") != 20000
    ]


def truncate_for_context(
    data: list[dict[str, Any]],
    max_tokens: int = 4000,
    chars_per_token: float = 3.5,
) -> list[dict[str, Any]]:
    """
    Truncate a list of result items to fit within an LLM context budget.

    Uses a simple character-based estimation (avg ~3.5 chars/token for JSON).
    Items are kept in order; the list is sliced when the budget is exceeded.

    Args:
        data: List of normalized item dicts.
        max_tokens: Approximate token budget.
        chars_per_token: Average characters per token for estimation.

    Returns:
        Truncated list that fits within the budget.
    """
    max_chars = int(max_tokens * chars_per_token)
    total_chars = 0
    truncated: list[dict[str, Any]] = []

    for item in data:
        item_str = json.dumps(item, ensure_ascii=False)
        item_chars = len(item_str)
        if total_chars + item_chars > max_chars:
            break
        truncated.append(item)
        total_chars += item_chars

    return truncated


def format_markdown_table(
    items: list[dict[str, Any]],
    columns: list[str],
    headers: Optional[list[str]] = None,
    max_rows: int = 50,
) -> str:
    """
    Format a list of dicts as a Markdown table.

    Args:
        items: List of dicts to tabulate.
        columns: Dict keys to include as columns.
        headers: Human-readable column headers (defaults to column keys).
        max_rows: Maximum number of rows to include.

    Returns:
        Markdown-formatted table string.
    """
    if not items:
        return "_No data available._"

    display_headers = headers or [col.replace("_", " ").title() for col in columns]

    def escape_cell(value: str) -> str:
        return (value.replace("\\", "\\\\").replace("|", "\\|")
                .replace("\r\n", " ").replace("\r", " ").replace("\n", " "))

    # Header row
    lines = [
        "| " + " | ".join(escape_cell(header) for header in display_headers) + " |",
        "| " + " | ".join(["---"] * len(columns)) + " |",
    ]

    # Data rows
    for item in items[:max_rows]:
        row_values = []
        for col in columns:
            val = item.get(col, "")
            if val is None:
                val = "--"
            elif isinstance(val, float):
                val = f"{val:.2f}" if not val.is_integer() else f"{int(val)}"
            else:
                val = str(val)
            row_values.append(escape_cell(val))
        lines.append("| " + " | ".join(row_values) + " |")

    if len(items) > max_rows:
        lines.append(f"\n_...and {len(items) - max_rows} more rows (truncated)._")

    return "\n".join(lines)


def compute_statistics(values: list[float]) -> dict[str, Optional[float]]:
    """
    Compute basic descriptive statistics for a list of numeric values.

    Args:
        values: List of floats.

    Returns:
        Dict with min, max, mean, median, p25, p75, std_dev.
    """
    if not values:
        return {
            "min": None,
            "max": None,
            "mean": None,
            "median": None,
            "p25": None,
            "p75": None,
            "std_dev": None,
            "count": 0,
        }

    sorted_vals = sorted(values)
    n = len(sorted_vals)
    mean = sum(sorted_vals) / n

    def _percentile(data: list[float], p: float) -> float:
        idx = (p / 100) * (len(data) - 1)
        lower = int(math.floor(idx))
        upper = int(math.ceil(idx))
        if lower == upper:
            return data[lower]
        frac = idx - lower
        return data[lower] * (1 - frac) + data[upper] * frac

    variance = sum((x - mean) ** 2 for x in sorted_vals) / n
    std_dev = math.sqrt(variance)

    return {
        "min": round(sorted_vals[0], 2),
        "max": round(sorted_vals[-1], 2),
        "mean": round(mean, 2),
        "median": round(_percentile(sorted_vals, 50), 2),
        "p25": round(_percentile(sorted_vals, 25), 2),
        "p75": round(_percentile(sorted_vals, 75), 2),
        "std_dev": round(std_dev, 2),
        "count": n,
    }


# ---------------------------------------------------------------------------
# Merchant normalizer
# ---------------------------------------------------------------------------

_PRICE_TEXT = re.compile(
    r"(?P<prefix>[A-Za-z]{3}|[$€£¥])?(?P<amount>[+-]?[\d.,]+)(?P<suffix>[A-Za-z]{3}|[$€£¥])?"
)
# Codes that are also ordinary words: "Top 3" and "2 cup" are not money.
_WORD_CODES = frozenset({"ALL", "CUP", "GEL", "MOP", "PEN", "TOP", "TRY"})


def _is_currency_marker(marker: Optional[str], currency: Any = None) -> bool:
    """True for no marker, a symbol or an ISO 4217 code; False for "Buy" or "pcs".

    ``currency`` is the currency given beside the price; it settles "199.50 try".
    """
    if not marker or len(marker) == 1:
        return True
    code = marker.upper()
    return code in CURRENCY_CODES and (
        marker == code or code not in _WORD_CODES or code == str(currency or "").strip().upper())


def _price_parts(raw: Any, currency: Any = None) -> tuple[Optional[float], Optional[str]]:
    """Return the amount and any currency marker embedded in its text."""
    if isinstance(raw, dict):
        raw = raw.get("current")
    if isinstance(raw, bool):
        return None, None
    if isinstance(raw, (int, float)):
        return round(float(raw), 2), None
    if not isinstance(raw, str):
        return None, None
    match = _PRICE_TEXT.fullmatch("".join(raw.split()))
    if not match or not all(
            _is_currency_marker(marker, currency) for marker in match.group("prefix", "suffix")):
        return None, None
    amount = match["amount"]
    # A final comma followed by one or two digits is a decimal separator.
    # Otherwise commas must delimit groups of three, as in 1,299.99, or Indian
    # groups of two before a last group of three, as in 1,29,999.00.
    if re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:\.\d{3})+),\d{1,2}", amount):
        amount = amount.replace(".", "").replace(",", ".")
    elif "," in amount:
        if not re.fullmatch(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?:\.\d+)?", amount):
            return None, None
        amount = amount.replace(",", "")
    try:
        prefix, suffix = match["prefix"], match["suffix"]
        currency = suffix if (suffix and len(suffix) == 3) else (prefix or suffix)
        return round(float(amount), 2), currency
    except ValueError:
        return None, None


def _normalize_price(raw: Any) -> Optional[float]:
    return _price_parts(raw)[0]


def _normalize_currency(raw: Any) -> str:
    """Normalize currency to ISO 4217 code."""
    if not raw:
        return "USD"
    text = str(raw).upper().strip()
    # Map common currency symbols to their ISO 4217 code. ISO codes already in
    # the text pass through via the fallback below, so only symbols need listing.
    symbol_map = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY"}
    return symbol_map.get(text, text[:3] if len(text) >= 3 else "USD")


# A negative reading is tested before a positive one, so "not in stock",
# "no longer in stock", "out of stock" and "unavailable" never read as in stock.
_NEGATIVE_AVAILABILITY_RE = re.compile(
    r"out of stock|outofstock|sold out|unavailable"
    r"|\b(?:not|no longer|never)(?: \w+){0,3} (?:in stock|available)\b"
)

# "In stock" followed by a date or a delay is not stock now. "on", "by" and
# "in 3" also introduce places ("on Amazon", "in 3 stores"), so only a time
# word, a written date or a unit of time after them counts.
_FUTURE_STOCK_RE = re.compile(
    r"\b(?:coming soon|available soon|will be in stock)\b"
    r"|\bin stock (?:soon\b|tomorrow\b|next\b(?! to\b| door\b)"
    r"|in (?:(?:about|around|approximately|approx|roughly|under|over|(?:less|more) than|up to|at least|within)\W+)?"
    r"\d+(?:\W+(?:(?:to|or|and) )?\d+)?\W*(?:(?:more|business|working|calendar) )*"
    r"(?:minutes?|mins?|hours?|hrs?|h|days?|d|weeks?|wks?|months?|years?|yrs?)\b"
    r"|in 20[2-9]\d\b(?! [a-z])"
    r"|(?:on|by)\W+(?:(?:the|this|next|about|around|or|before|after|early|mid|middle|late|start|beginning|end|of)\W+)*"
    r"(?:today|tonight|tomorrow|noon|midnight|day|weekend|week|month|quarter|year"
    r"|spring|summer|autumn|fall|winter|christmas|easter|black friday|q[1-4]"
    r"|(?:mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?"
    r"|(?:\d{1,2}\W+)?(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    r"|\d{1,2}(?:st|nd|rd|th)|20[2-9]\d(?! [a-z])"
    r"|\d{1,4}[./]\d{1,4}|\d{1,4} \d{1,2} \d{1,4}|\d{1,2}(?::\d{2}| ?[ap]m))\b)"
)


def _normalize_availability(raw: Any) -> str:
    """Normalize legacy labels while retaining distinct Merchant stock states."""
    if not raw:
        return "unknown"
    text = str(raw).lower().strip()
    if text in {"limited_stock", "backordered", "on_display_to_order"}:
        return text
    # Underscores, hyphens and runs of whitespace all read as one space.
    flat = re.sub(r"[\s_\-]+", " ", text)
    if _NEGATIVE_AVAILABILITY_RE.search(flat):
        return "out_of_stock"
    if "preorder" in flat or "pre order" in flat:
        return "preorder"
    if _FUTURE_STOCK_RE.search(flat):
        return "unknown"
    if "in stock" in flat or "instock" in flat:
        return "in_stock"
    return "unknown"


def _safe_float(val: Any, default: float = 0.0) -> float:
    """Safely convert a value to float."""
    if val is None:
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    """Safely convert a value to int."""
    if val is None:
        return default
    try:
        return int(val)
    except (ValueError, TypeError):
        return default


def normalize_merchant(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Normalize Google Shopping and Amazon product data.

    Handles variations in DataForSEO response format:
    - Price as a structured current/currency object, string or number
    - Rating as nested dict or flat float
    - Availability as various string formats

    Args:
        items: Raw item dicts from DataForSEO Merchant API.

    Returns:
        List of normalized product dicts.
    """
    if not items:
        return []
    normalized = []
    for item in items:
        # Handle rating as dict or scalar
        rating_raw = item.get("rating")
        reviews = item.get("reviews_count")
        if isinstance(rating_raw, dict):
            rating_value = rating_raw.get("value")
            rating_val = _safe_float(rating_raw.get("rating_value") if rating_value is None else rating_value)
            if reviews is None:
                reviews = rating_raw.get("votes_count")
        else:
            rating_val = _safe_float(rating_raw)

        price = item.get("price")
        currency = item.get("currency")
        if not currency and isinstance(price, dict):
            currency = price.get("currency")
        amount, price_currency = _price_parts(price, currency)

        product = {
            "title": str(item.get("title", "")),
            "price": amount,
            "currency": _normalize_currency(currency or price_currency),
            "seller": str(item.get("seller", item.get("seller_name", ""))),
            "rating": round(rating_val, 1),
            "reviews_count": _safe_int(reviews),
            "url": str(item.get("url", "")),
            "image_url": str(item.get("image_url", item.get("marketplace_url", ""))),
            "availability": _normalize_availability(
                item.get("availability") or item.get("product_availability")
            ),
        }

        # Amazon-specific fields
        if "asin" in item:
            product["asin"] = item["asin"]
        if "is_prime" in item:
            product["is_prime"] = bool(item["is_prime"])
        if "is_best_seller" in item:
            product["is_best_seller"] = bool(item["is_best_seller"])

        # Google-specific fields
        # The sellers lookup needs one of these ids.
        for key in ("product_id", "data_docid", "gid"):
            if key in item:
                product[key] = item[key]
        if "delivery_info" in item:
            product["delivery_info"] = str(item["delivery_info"])

        normalized.append(product)
    return normalized


# ---------------------------------------------------------------------------
# Social normalizer (placeholder for future seo-social skill)
# ---------------------------------------------------------------------------

def normalize_social(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Normalize social signal data from DataForSEO.

    Placeholder for future seo-social skill integration. Handles social
    media engagement metrics, share counts, and platform-specific data.

    Args:
        items: Raw item dicts from DataForSEO social endpoints.

    Returns:
        List of normalized social signal dicts.
    """
    if not items:
        return []
    normalized = []
    for item in items:
        signal = {
            "url": str(item.get("url", "")),
            "title": str(item.get("title", "")),
            "platform": str(item.get("platform", item.get("source", "unknown"))),
            "engagement_count": _safe_int(
                item.get("engagement_count", item.get("social_count", 0))
            ),
            "likes": _safe_int(item.get("likes")),
            "shares": _safe_int(item.get("shares")),
            "comments": _safe_int(item.get("comments")),
            "date": str(item.get("date", item.get("datetime", ""))),
            "sentiment": str(item.get("sentiment", "neutral")),
        }
        normalized.append(signal)
    return normalized


# ---------------------------------------------------------------------------
# Reviews normalizer (placeholder for future expansion)
# ---------------------------------------------------------------------------

def normalize_reviews(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Normalize review data from DataForSEO.

    Handles business listing reviews, product reviews, and Google Maps reviews.

    Args:
        items: Raw item dicts from DataForSEO review endpoints.

    Returns:
        List of normalized review dicts.
    """
    if not items:
        return []
    normalized = []
    for item in items:
        review = {
            "author": str(item.get("author", item.get("profile_name", "Anonymous"))),
            "rating": round(_safe_float(item.get("rating")), 1),
            "text": str(item.get("text", item.get("review_text", ""))),
            "date": str(item.get("date", item.get("time_ago", ""))),
            "source": str(item.get("source", "")),
            "verified": bool(item.get("is_verified", False)),
            "helpful_count": _safe_int(item.get("helpful_count", item.get("likes", 0))),
        }
        normalized.append(review)
    return normalized


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def read_input(source: str) -> Any:
    """Load the JSON input (- for stdin). Raises ValueError with a clear message."""
    name = "stdin" if source == "-" else source
    try:
        if source == "-":
            raw = sys.stdin.buffer.read()
        else:
            with open(source, "rb") as f:
                raw = f.read()
    except OSError as exc:
        raise ValueError(f"cannot read {name}: {exc.strerror or exc}") from exc
    try:
        # utf-8-sig: Windows tools put a byte order mark at the start.
        data = json.loads(raw.decode("utf-8-sig"))
    except UnicodeDecodeError as exc:
        raise ValueError(f"{name} is not UTF-8 text. Save it as UTF-8 and try again.") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"{name} is not valid JSON ({exc}).") from exc
    if isinstance(data, dict):
        tasks = data.get("tasks", [])
        ok = tasks is None or (isinstance(tasks, list) and all(isinstance(t, dict) for t in tasks))
    else:
        ok = isinstance(data, list) and all(isinstance(item, dict) for item in data)
    if not ok:
        raise ValueError(f"{name} is not a DataForSEO response or a list of items.")
    return data


def main():
    parser = argparse.ArgumentParser(
        description="Normalize DataForSEO API responses for claude-seo skills"
    )
    parser.add_argument("input", help="Input JSON file (use - for stdin)")
    parser.add_argument(
        "--module",
        choices=["merchant", "social", "reviews"],
        default="merchant",
        help="Normalizer module to use (default: merchant)",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=0,
        dest="max_tokens",
        help="Truncate output to fit token budget (0 = no truncation)",
    )
    parser.add_argument(
        "--table",
        action="store_true",
        help="Output as Markdown table instead of JSON",
    )
    parser.add_argument(
        "--columns",
        help="Comma-separated column names for table output",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Include price/rating statistics in output",
    )

    args = parser.parse_args()

    # Read input
    try:
        data = read_input(args.input)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    # Extract items from response envelope
    errors: list[str] = []
    if isinstance(data, dict) and "tasks" in data:
        data["tasks"] = data["tasks"] or []
        try:
            items = extract_items(data)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            sys.exit(1)
        errors = task_errors(data)
        if not data["tasks"]:
            status = f"{data.get('status_code')} {data.get('status_message') or ''}".rstrip()
            errors.append(f"the response has no tasks: {status}")
        for error in errors:
            print(f"Warning: {error}", file=sys.stderr)
    else:
        items = [data] if isinstance(data, dict) else data

    # Normalize
    normalizers = {
        "merchant": normalize_merchant,
        "social": normalize_social,
        "reviews": normalize_reviews,
    }
    normalized = normalizers[args.module](items)

    # Truncate if requested
    if args.max_tokens > 0:
        normalized = truncate_for_context(normalized, max_tokens=args.max_tokens)
        if len(normalized) < len(items):
            print(f"Warning: {len(normalized)} of {len(items)} items fit in --max-tokens.",
                  file=sys.stderr)

    # Output
    if args.table:
        columns = (
            args.columns.split(",")
            if args.columns
            else _default_columns(args.module)
        )
        print(format_markdown_table(normalized, columns))
    else:
        output: dict[str, Any] = {
            "module": args.module,
            "total_items": len(normalized),
            "items": normalized,
        }
        if errors:
            output["task_errors"] = errors
        if len(normalized) < len(items):
            output["truncated_from"] = len(items)

        if args.stats and args.module == "merchant":
            prices: dict[str, list[float]] = {}
            for product in normalized:
                if product["price"] is not None:
                    prices.setdefault(product["currency"], []).append(product["price"])
            ratings = [p["rating"] for p in normalized if p.get("rating", 0) > 0]
            if len(prices) > 1:
                output["price_stats"] = {
                    **compute_statistics([]),
                    "count": sum(map(len, prices.values())),
                    "by_currency": {code: compute_statistics(group) for code, group in prices.items()},
                    "note": "Mixed currencies. Prices are summarized separately without conversion.",
                }
            else:
                output["price_stats"] = compute_statistics(next(iter(prices.values()), []))
            output["rating_stats"] = compute_statistics(ratings)

        json.dump(output, sys.stdout, indent=2)


def _default_columns(module: str) -> list[str]:
    """Return default table columns for each module."""
    defaults = {
        "merchant": ["title", "price", "currency", "seller", "rating", "reviews_count", "availability"],
        "social": ["platform", "title", "engagement_count", "likes", "shares", "date"],
        "reviews": ["author", "rating", "text", "date", "source", "verified"],
    }
    return defaults.get(module, ["title"])


if __name__ == "__main__":
    main()
