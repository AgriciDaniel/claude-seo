#!/usr/bin/env python3
"""
Fetch Google Shopping and Amazon marketplace data via DataForSEO API.

Supports product search, seller analysis, and cross-marketplace comparison.
Posts tasks to the standard queue and polls for the results. Prices are in
scripts/dataforseo_costs.py.

Usage:
    python dataforseo_merchant.py search <keyword> [--marketplace google|amazon] [--location 2840]
    python dataforseo_merchant.py sellers --product-id ID [--data-docid ID] [--gid ID]
    python dataforseo_merchant.py compare <keyword> [--location 2840]

`sellers` looks up one Google Shopping product. Take the ids from the output of
`search`; any one is enough, and DataForSEO recommends all three.

Every command spends money. Inside a DataForSEO budget that a person approved
(dataforseo_costs.py config) and under its threshold it runs. Otherwise it makes
a plan and stops (exit 3) until a person approves that plan. Over the daily
limit it refuses. The billed cost is written to the spend ledger.

Environment: DATAFORSEO_USERNAME, DATAFORSEO_PASSWORD
Output: JSON with normalized product data.

Original concept: Matej Marjanovic (Pro Hub Challenge)
"""

import argparse
import base64
import json
import os
import sys
import time
from typing import Any, Optional

# Add scripts directory to path for sibling imports
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import approval_gate  # noqa: E402
import dataforseo_costs  # noqa: E402
from dataforseo_normalize import _normalize_availability, normalize_merchant  # noqa: E402

try:
    import requests
except ImportError:
    print(
        json.dumps({"error": "requests library required. Install with: pip install requests"}),
        file=sys.stdout,
    )
    sys.exit(1)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

API_BASE = "https://api.dataforseo.com/v3"

ENDPOINTS = {
    "google_products": "/merchant/google/products/task_post",
    "google_products_get": "/merchant/google/products/task_get/advanced",
    "google_sellers": "/merchant/google/sellers/task_post",
    "google_sellers_get": "/merchant/google/sellers/task_get/advanced",
    "amazon_products": "/merchant/amazon/products/task_post",
    "amazon_products_get": "/merchant/amazon/products/task_get/advanced",
}

# Largest `depth` of one request, and the documented `sort_by` values. Checked 2026-12-22:
# https://docs.dataforseo.com/v3/merchant/google/products/task_post/
# https://docs.dataforseo.com/v3/merchant/amazon/products/task_post/
# https://docs.dataforseo.com/v3/merchant/amazon/languages/ (all 19 codes)
AMAZON_LANGUAGES = (
    "ar_AE", "cs_CZ", "de_DE", "en_AU", "en_GB", "en_IN", "en_US", "es_ES", "es_MX", "es_US", "fr_FR", "it_IT",
    "ja_JP", "nl_NL", "pl_PL", "pt_BR", "tr_TR", "zh_CN", "zh_TW",
)
# DataForSEO's country codes are 2000 plus the ISO 3166-1 number of the country.
AMAZON_COUNTRIES = {
    2036: "AU", 2076: "BR", 2203: "CZ", 2250: "FR", 2276: "DE", 2356: "IN", 2380: "IT", 2392: "JP", 2484: "MX",
    2528: "NL", 2616: "PL", 2724: "ES", 2784: "AE", 2792: "TR", 2826: "GB", 2840: "US",
}
MAX_DEPTH = {"google": 120, "amazon": 700}
SORT_VALUES = {
    "google": ("review_score", "price_low_to_high", "price_high_to_low"),
    "amazon": (
        "relevance", "price_low_to_high", "price_high_to_low", "featured", "avg_customer_review", "newest_arrival",
    ),
}

# Default polling configuration
POLL_INITIAL_DELAY = 2.0
POLL_MAX_DELAY = 60.0
POLL_MULTIPLIER = 2.0
POLL_MAX_ATTEMPTS = 15


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------

def _get_credentials() -> tuple[str, str]:
    """Read DataForSEO credentials from environment variables."""
    username = os.environ.get("DATAFORSEO_USERNAME", "")
    password = os.environ.get("DATAFORSEO_PASSWORD", "")
    if not username or not password:
        print(
            "Error: DATAFORSEO_USERNAME and DATAFORSEO_PASSWORD environment "
            "variables must be set.",
            file=sys.stderr,
        )
        result = {
            "error": "missing_credentials",
            "message": (
                "DataForSEO credentials not found. Set DATAFORSEO_USERNAME and "
                "DATAFORSEO_PASSWORD environment variables."
            ),
        }
        json.dump(result, sys.stdout, indent=2)
        sys.exit(1)
    return username, password


def _auth_header(username: str, password: str) -> dict[str, str]:
    """Build HTTP Basic Auth header."""
    token = base64.b64encode(f"{username}:{password}".encode()).decode()
    return {
        "Authorization": f"Basic {token}",
        "Content-Type": "application/json",
    }


# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------

def _language(args, marketplace: str) -> str:
    """The language code this marketplace takes, or stop before anything is spent.

    Google takes `en`. Amazon takes only codes with a country, such as `en_US`;
    a short code gets the country of --location, or the only country there is.
    """
    given = args.language
    language, _, country = given.replace("-", "_").partition("_")
    language = language.lower()
    if marketplace == "google":
        # The Amazon form also works here, so one value fits `compare`.
        return language if "_" in given else given
    if country:
        code = f"{language}_{country.upper()}"
        if code in AMAZON_LANGUAGES:
            return code
    else:
        codes = [c for c in AMAZON_LANGUAGES if c.startswith(language + "_")]
        local = f"{language}_{AMAZON_COUNTRIES.get(args.location, '')}"
        if local in codes:
            return local
        if len(codes) == 1:
            return codes[0]
    _fail("invalid_language", f"--language for amazon must be one of: {', '.join(AMAZON_LANGUAGES)}.")


def _body(task: dict[str, Any]) -> bytes:
    """The exact bytes of one request with one task."""
    return json.dumps([task], ensure_ascii=False, sort_keys=True).encode("utf-8")


def _shown(body: bytes) -> str:
    """The request for the plan, longest value last: the prompt cuts a long line at its end."""
    tasks = [dict(sorted(task.items(), key=lambda field: len(str(field[1])))) for task in json.loads(body)]
    return json.dumps(tasks, ensure_ascii=False)


def _fail(code: str, message: str) -> None:
    json.dump({"error": code, "message": message}, sys.stdout, indent=2)
    sys.exit(1)


def _approve(args, requests_to_send: list[tuple[str, bytes, int | None]], what: str) -> None:
    """Return when these requests may be sent: inside the approved budget, or with an approved plan."""
    total, reasons, limit = 0.0, [], None
    try:
        for endpoint_key, _, depth in requests_to_send:
            check = dataforseo_costs.check_call("/v3" + ENDPOINTS[endpoint_key], 1, depth)
            if check["status"] == "blocked":
                _fail("daily_limit_exceeded", check["message"])
            total += check["total_cost_usd"]
            limit = check["daily_remaining_usd"]
            if check["status"] != "approved":
                reasons.append(check.get("approval_reason", "unknown"))
        cfg = dataforseo_costs._load_config()
    except (dataforseo_costs.LedgerError, OSError) as exc:
        _fail("spend_ledger_unavailable", str(exc))
    if total > limit:
        _fail("daily_limit_exceeded", f"These {len(requests_to_send)} calls cost ${total:.4f}, but only ${limit:.4f} of today's limit is left.")
    if cfg["mode"] == "threshold" and total >= cfg["threshold"]:
        reasons.append("above_threshold")
    if not reasons and not args.plan:
        return
    approval_gate.gate_or_exit(
        args.plan,
        app="claude-seo",
        action=what,
        target="api.dataforseo.com",
        items=len(requests_to_send),
        max_cost_usd=dataforseo_costs._usd(round(total, 6)),
        details=[f"{ENDPOINTS[key]}: {_shown(body)}" for key, body, _ in requests_to_send]
        + [f"asks because: {', '.join(dict.fromkeys(reasons)) or 'a plan was given'}"],
        params={"command": args.command},
        inputs={f"{i} {ENDPOINTS[key]}": body for i, (key, body, _) in enumerate(requests_to_send)},
    )


def _log_cost(endpoint_key: str, data: dict[str, Any], depth: int | None) -> dict[str, Any]:
    """Write what DataForSEO billed to the ledger, or the estimate when it does not say."""
    endpoint = "/v3" + ENDPOINTS[endpoint_key]
    cost = data.get("cost") if isinstance(data, dict) else None
    billed = isinstance(cost, (int, float)) and not isinstance(cost, bool) and cost >= 0
    if not billed:
        _, cost = dataforseo_costs.estimate_cost(endpoint, items=depth)
    spend = {"cost_usd": cost, "cost_source": "billed" if billed else "estimate"}
    try:
        dataforseo_costs.log_spend(endpoint, cost, f"dataforseo_merchant.py, {spend['cost_source']}")
    except (dataforseo_costs.LedgerError, OSError) as exc:
        spend["not_logged"] = str(exc)
        print(f"Warning: this call cost ${cost}, but the spend ledger could not be written: {exc}", file=sys.stderr)
    return spend


def _post_task(
    endpoint_key: str,
    body: bytes,
    headers: dict[str, str],
) -> dict[str, Any]:
    """POST an approved request body to DataForSEO and return the response."""
    url = f"{API_BASE}{ENDPOINTS[endpoint_key]}"
    print(f"Posting task to {endpoint_key}...", file=sys.stderr)

    resp = requests.post(url, data=body, headers=headers, timeout=30, verify=True)
    try:
        data = resp.json()
    except ValueError:
        resp.raise_for_status()  # an HTTP error without a JSON body has no cost to read
        raise
    if not isinstance(data, dict):
        raise ValueError("the answer is not a JSON object")

    if data.get("status_code") != 20000:
        return {
            "error": "api_error",
            "status_code": data.get("status_code"),
            "message": data.get("status_message", "Unknown API error"),
            "cost": data.get("cost"),
        }
    return data


def _run_task(endpoint_key: str, body: bytes, depth: int | None, headers: dict[str, str]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Post one task, log its cost and wait for the result. Returns (result or error, spend)."""
    try:
        posted = _post_task(endpoint_key, body, headers)
    except (requests.exceptions.ConnectTimeout, requests.exceptions.HTTPError) as exc:
        message = f"DataForSEO did not accept the task ({type(exc).__name__})."
        return {"error": "request_failed", "message": message}, {"cost_usd": 0, "cost_source": "not accepted"}
    except (requests.exceptions.RequestException, ValueError) as exc:
        # The task may have arrived and may be billed, so the estimate counts as spent.
        message = f"The answer to the task was lost ({type(exc).__name__}). The task may still be billed."
        return {"error": "request_failed", "message": message}, _log_cost(endpoint_key, {}, depth)
    if "error" in posted:
        if not posted["cost"]:
            del posted["cost"]
            return posted, {"cost_usd": 0, "cost_source": "refused by the API"}
        return posted, _log_cost(endpoint_key, posted, depth)
    spend = _log_cost(endpoint_key, posted, depth)
    task_id = _extract_task_id(posted)
    if not task_id:
        return {"error": "no_task_id", "message": "No task ID in response."}, spend
    try:
        return _poll_results(endpoint_key, task_id, headers), spend
    except (requests.exceptions.RequestException, ValueError) as exc:
        message = f"Task {task_id} is paid, but its result could not be fetched ({type(exc).__name__})."
        return {"error": "poll_failed", "message": message}, spend


def _poll_results(
    endpoint_key: str,
    task_id: str,
    headers: dict[str, str],
) -> dict[str, Any]:
    """Poll for task results with exponential backoff."""
    get_key = f"{endpoint_key}_get"
    url = f"{API_BASE}{ENDPOINTS[get_key]}/{task_id}"

    delay = POLL_INITIAL_DELAY
    for attempt in range(1, POLL_MAX_ATTEMPTS + 1):
        print(
            f"Polling attempt {attempt}/{POLL_MAX_ATTEMPTS} "
            f"(waiting {delay:.1f}s)...",
            file=sys.stderr,
        )
        time.sleep(delay)

        resp = requests.get(url, headers=headers, timeout=30, verify=True)
        resp.raise_for_status()
        data = resp.json()

        status = data.get("status_code")
        if status == 20000:
            tasks = data.get("tasks", [])
            if tasks and tasks[0].get("status_code") == 20000:
                return data
            # Task not ready yet
            task_status = tasks[0].get("status_code") if tasks else None
            if task_status and task_status not in (40601, 40602):
                # 40601 = "Task Handed", 40602 = "Task In Queue" -- keep polling
                # Any other code is terminal. Return it as an error so callers
                # do not read a failed task (result: null) as zero results.
                return {
                    "error": "task_error",
                    "status_code": task_status,
                    "message": tasks[0].get("status_message") or "Task failed",
                }

        delay = min(delay * POLL_MULTIPLIER, POLL_MAX_DELAY)

    return {
        "error": "poll_timeout",
        "message": f"Task {task_id} did not complete after {POLL_MAX_ATTEMPTS} attempts.",
    }


def _extract_task_id(response: dict[str, Any]) -> Optional[str]:
    """Extract task ID from POST response."""
    tasks = response.get("tasks", [])
    if tasks and "id" in tasks[0]:
        return tasks[0]["id"]
    return None


def _extract_items(response: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract result items from DataForSEO response envelope."""
    items = []
    for task in response.get("tasks", []):
        for result in task.get("result") or []:
            task_items = result.get("items")
            if task_items:
                items.extend(task_items)
    return items


# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------

def _normalize_price(raw_price: Any) -> Optional[float]:
    """Normalize price to float."""
    if raw_price is None:
        return None
    if isinstance(raw_price, (int, float)):
        return round(float(raw_price), 2)
    if isinstance(raw_price, str):
        cleaned = raw_price.replace("$", "").replace(",", "").replace(" ", "").strip()
        try:
            return round(float(cleaned), 2)
        except ValueError:
            return None
    return None


def _normalize_product(item: dict[str, Any], marketplace: str) -> dict[str, Any]:
    """Normalize a single product item."""
    normalized = normalize_merchant([item])[0]
    return {
        "marketplace": marketplace,
        "title": item.get("title", ""),
        # `sellers` needs one of these ids to look the product up.
        **{key: item[key] for key in ("product_id", "data_docid", "gid") if item.get(key)},
        "price": normalized["price"],
        "currency": normalized["currency"],
        "seller": item.get("seller", item.get("seller_name", "")),
        "rating": normalized["rating"],
        "reviews_count": normalized["reviews_count"],
        "url": item.get("url", ""),
        "image_url": item.get("image_url", item.get("marketplace_url", "")),
        "availability": _normalize_availability(item.get("availability") or item.get("product_availability")),
    }


def _normalize_seller(item: dict[str, Any]) -> dict[str, Any]:
    """Normalize a single seller item."""
    rating = item.get("rating") if isinstance(item.get("rating"), dict) else {}
    price = item.get("base_price", item.get("price"))
    return {
        "seller_name": item.get("seller_name", item.get("title", "")),
        "seller_rating": round(float(rating.get("value", item.get("seller_rating")) or 0), 1),
        "seller_reviews_count": int(rating.get("votes_count", item.get("seller_reviews_count")) or 0),
        "price": _normalize_price(price),
        "total_price": _normalize_price(item.get("total_price")),
        "currency": item.get("currency") or "",
        "delivery_info": item.get("delivery_info", ""),
        "url": item.get("url", ""),
        # Sellers items carry the native product_availability field.
        "availability": _normalize_availability(item.get("availability") or item.get("product_availability")),
    }


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def _product_task(args, marketplace: str) -> dict[str, Any]:
    """Build one products task, or stop when a value is not allowed."""
    if not 1 <= args.depth <= MAX_DEPTH[marketplace]:
        _fail("invalid_depth", f"--depth must be 1 to {MAX_DEPTH[marketplace]} for {marketplace}.")
    task: dict[str, Any] = {
        "keyword": args.keyword,
        "location_code": args.location,
        "language_code": _language(args, marketplace),
        "depth": args.depth,
    }
    sort_by = getattr(args, "sort_by", None)
    if sort_by:
        if sort_by not in SORT_VALUES[marketplace]:
            _fail("invalid_sort", f"--sort-by for {marketplace} must be one of: {', '.join(SORT_VALUES[marketplace])}.")
        task["sort_by"] = sort_by
    low, high = getattr(args, "price_min", None), getattr(args, "price_max", None)
    if (low or 0) < 0 or (high or 0) < 0 or (low is not None and high is not None and low > high):
        _fail("invalid_price", "Prices must be 0 or more, and --price-min must not be above --price-max.")
    if low is not None:
        task["price_min"] = low
    if high is not None:
        task["price_max"] = high
    return task


def cmd_search(args):
    """Search for products on Google Shopping or Amazon."""
    marketplace = args.marketplace
    endpoint_key = f"{marketplace}_products"
    body = _body(_product_task(args, marketplace))
    headers = _auth_header(*_get_credentials())
    _approve(args, [(endpoint_key, body, args.depth)], f"search {marketplace} products with DataForSEO")

    result_resp, spend = _run_task(endpoint_key, body, args.depth, headers)
    if "error" in result_resp:
        json.dump({**result_resp, "spend": spend}, sys.stdout, indent=2)
        return

    # Extract and normalize
    items = _extract_items(result_resp)
    normalized = [_normalize_product(item, marketplace) for item in items]

    # Compute summary statistics
    prices = [p["price"] for p in normalized if p["price"] is not None]
    ratings = [p["rating"] for p in normalized if p["rating"] > 0]

    output = {
        "status": "success",
        "marketplace": marketplace,
        "keyword": args.keyword,
        "location_code": args.location,
        "spend": spend,
        "total_results": len(normalized),
        "summary": {
            "price_min": min(prices) if prices else None,
            "price_max": max(prices) if prices else None,
            "price_median": sorted(prices)[len(prices) // 2] if prices else None,
            "avg_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
            "avg_reviews": (
                round(
                    sum(p["reviews_count"] for p in normalized) / len(normalized), 1
                )
                if normalized
                else None
            ),
        },
        "products": normalized,
    }
    json.dump(output, sys.stdout, indent=2)


def cmd_sellers(args):
    """List the sellers of one Google Shopping product."""
    ids = {k: v.strip() for k, v in (
        ("product_id", args.product_id), ("data_docid", args.data_docid), ("gid", args.gid),
    ) if v and v.strip()}
    if not ids:
        _fail(
            "missing_product",
            "sellers needs --product-id, --data-docid or --gid. Run `search` first and copy the ids of the product.",
        )
    if not all(v.isascii() and v.replace("-", "").isalnum() for v in ids.values()):
        _fail("invalid_product", "A product id holds only letters, digits and hyphens.")
    body = _body({**ids, "location_code": args.location, "language_code": _language(args, "google")})
    headers = _auth_header(*_get_credentials())
    _approve(args, [("google_sellers", body, None)], "list the sellers of one Google Shopping product with DataForSEO")

    result_resp, spend = _run_task("google_sellers", body, None, headers)
    if "error" in result_resp:
        json.dump({**result_resp, "spend": spend}, sys.stdout, indent=2)
        return

    items = _extract_items(result_resp)
    normalized = [_normalize_seller(item) for item in items]

    # Seller dominance analysis
    seller_counts: dict[str, int] = {}
    for s in normalized:
        name = s["seller_name"]
        seller_counts[name] = seller_counts.get(name, 0) + 1

    top_sellers = sorted(seller_counts.items(), key=lambda x: x[1], reverse=True)[:10]

    output = {
        "status": "success",
        "product": ids,
        "location_code": args.location,
        "spend": spend,
        "total_sellers": len(normalized),
        "top_sellers": [{"name": n, "listings": c} for n, c in top_sellers],
        "sellers": normalized,
    }
    json.dump(output, sys.stdout, indent=2)


def cmd_compare(args):
    """Cross-marketplace comparison: Google Shopping vs Amazon."""
    calls = {m: (f"{m}_products", _body(_product_task(args, m)), args.depth) for m in ("google", "amazon")}
    headers = _auth_header(*_get_credentials())
    _approve(args, list(calls.values()), "compare Google Shopping and Amazon products with DataForSEO")

    results = {}

    for marketplace, call in calls.items():
        print(f"Fetching {marketplace} data...", file=sys.stderr)
        result_resp, spend = _run_task(*call, headers)
        if "error" in result_resp:
            results[marketplace] = {"error": result_resp.get("message", "API error"), "spend": spend}
            continue

        items = _extract_items(result_resp)
        normalized = [_normalize_product(item, marketplace) for item in items]
        prices = [p["price"] for p in normalized if p["price"] is not None]
        ratings = [p["rating"] for p in normalized if p["rating"] > 0]

        results[marketplace] = {
            "spend": spend,
            "total_results": len(normalized),
            "price_min": min(prices) if prices else None,
            "price_max": max(prices) if prices else None,
            "price_median": sorted(prices)[len(prices) // 2] if prices else None,
            "avg_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
            "avg_reviews": (
                round(sum(p["reviews_count"] for p in normalized) / len(normalized), 1)
                if normalized
                else None
            ),
            "products": normalized[:20],  # Top 20 per marketplace for context size
        }

    output = {
        "status": "success",
        "keyword": args.keyword,
        "location_code": args.location,
        "comparison": results,
    }
    json.dump(output, sys.stdout, indent=2)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Fetch marketplace data via DataForSEO Merchant API"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # Shared arguments
    def add_common(p):
        approval_gate.add_plan_argument(p)
        p.add_argument(
            "--location", type=int, default=2840, help="Location code (default: 2840 = US)"
        )
        p.add_argument(
            "--language", default="en", help="Language code (default: en). Amazon gets the form with a country, such as en_US"
        )

    # search
    p_search = sub.add_parser("search", help="Search products on a marketplace")
    p_search.add_argument("keyword", help="Product search keyword")
    add_common(p_search)
    p_search.add_argument(
        "--marketplace",
        choices=["google", "amazon"],
        default="google",
        help="Marketplace to search (default: google)",
    )
    depth_help = "Number of results: at most 120 for Google, 700 for Amazon (default: 100)"
    p_search.add_argument("--depth", type=int, default=100, help=depth_help)
    p_search.add_argument("--sort-by", dest="sort_by", help="Sort order: " + "; ".join(
        f"{name}: {', '.join(values)}" for name, values in SORT_VALUES.items()))
    p_search.add_argument("--price-min", dest="price_min", type=int, help="Minimum price, a whole number")
    p_search.add_argument("--price-max", dest="price_max", type=int, help="Maximum price, a whole number")

    # sellers
    p_sellers = sub.add_parser("sellers", help="List the sellers of one Google Shopping product")
    p_sellers.add_argument("--product-id", dest="product_id", help="product_id from the search output")
    p_sellers.add_argument("--data-docid", dest="data_docid", help="data_docid from the search output")
    p_sellers.add_argument("--gid", help="gid from the search output")
    add_common(p_sellers)

    # compare
    p_compare = sub.add_parser(
        "compare", help="Cross-marketplace comparison (Google vs Amazon)"
    )
    p_compare.add_argument("keyword", help="Product search keyword")
    add_common(p_compare)
    p_compare.add_argument("--depth", type=int, default=100, help="Number of results per marketplace, at most 120")

    args = parser.parse_args()

    dispatch = {
        "search": cmd_search,
        "sellers": cmd_sellers,
        "compare": cmd_compare,
    }
    dispatch[args.command](args)


if __name__ == "__main__":
    main()
