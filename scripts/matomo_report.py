#!/usr/bin/env python3
"""
Matomo Reporting API client for Claude SEO.

Queries the Matomo Reporting API for organic traffic, top landing pages,
device and country breakdowns, and referrer analysis. Self-hosted Matomo
is supported alongside Matomo Cloud.

Usage:
    python matomo_report.py organic
    python matomo_report.py top-pages --site-id 1 --days 28 --limit 50 --json
    python matomo_report.py device
    python matomo_report.py country
    python matomo_report.py referrers
    python matomo_report.py keywords
    python matomo_report.py check
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

try:
    import requests
except ImportError:
    print("Error: requests library required. Install with: pip install requests",
          file=sys.stderr)
    sys.exit(1)

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
try:
    from matomo_auth import (
        MatomoRequestRefused,
        get_matomo_site_id,
        get_matomo_token,
        get_matomo_url,
        instance_endpoint,
        load_config,
        post_to_instance,
    )
except ImportError:
    print("Error: matomo_auth.py required in scripts/", file=sys.stderr)
    sys.exit(1)

DEFAULT_TIMEOUT = 30
DEFAULT_DAYS = 28
DEFAULT_LIMIT = 50
MAX_LIMIT = 500

_TOKEN_REDACTION_RE = re.compile(r"(token_auth=|token=|password=)[^\s&]+", re.IGNORECASE)


def _redact(text: str) -> str:
    """Strip token_auth and password query values from any error string."""
    return _TOKEN_REDACTION_RE.sub(r"\1<redacted>", text)


def _envelope(status: str, data: Any = None, error: Optional[str] = None,
              method: Optional[str] = None) -> dict:
    """Build a standard response envelope matching repo-wide contract."""
    metadata = {
        "source": "matomo_report",
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if method:
        metadata["method"] = method
    return {
        "status": status,
        "data": data,
        "error": error,
        "metadata": metadata,
    }


def _request(url: str, token: str, params: dict, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """
    POST to Matomo with token_auth in body, through the url_safety pinned helpers.

    Matomo accepts both GET and POST. POST keeps the token out of URLs and
    access logs. ``matomo_auth.post_to_instance`` applies the SSRF guard: the
    endpoint is validated and DNS-pinned, ``CLAUDE_SEO_LOCAL_TARGETS`` is the
    only way a private instance is reached, and a redirect off the instance is
    refused rather than followed.

    Returns:
        Standard response envelope; on Matomo API ``result=error`` payloads,
        the envelope is ``status=error``.
    """
    body = dict(params)
    body["module"] = "API"
    body["format"] = "JSON"
    body["token_auth"] = token

    try:
        resp = post_to_instance(instance_endpoint(url), body, timeout=timeout)
    except MatomoRequestRefused as e:
        return _envelope("error", None, _redact(str(e)),
                         method=params.get("method"))
    except requests.exceptions.Timeout:
        return _envelope("error", None,
                         f"Matomo request timed out after {timeout}s")
    except requests.exceptions.SSLError as e:
        return _envelope("error", None,
                         f"SSL error contacting Matomo: {type(e).__name__}")
    except requests.exceptions.ConnectionError as e:
        return _envelope("error", None,
                         f"Connection error contacting Matomo: {type(e).__name__}")
    except requests.exceptions.RequestException as e:
        return _envelope("error", None,
                         f"Matomo request failed ({type(e).__name__})")

    if resp.status_code == 401 or resp.status_code == 403:
        return _envelope("error", None,
                         "Matomo authentication failed. Verify token_auth and that the "
                         "API token has view access to the site.",
                         method=params.get("method"))
    if resp.status_code >= 400:
        return _envelope("error", None,
                         f"Matomo HTTP {resp.status_code}",
                         method=params.get("method"))

    try:
        payload = resp.json()
    except ValueError:
        return _envelope("error", None,
                         "Matomo returned a non-JSON response. "
                         "Check that MATOMO_URL points at the Matomo root.",
                         method=params.get("method"))

    if isinstance(payload, dict) and payload.get("result") == "error":
        msg = str(payload.get("message", "Matomo API error"))
        return _envelope("error", None, _redact(msg), method=params.get("method"))

    return _envelope("success", payload, None, method=params.get("method"))


def _bounded_int(value: Any, default: int = 0) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return default


def _rows(data: Any) -> list:
    """
    Normalize a Matomo DataTable into a list of row dicts.

    Multi-row tables arrive as JSON arrays. Date-indexed summaries (e.g.
    VisitsSummary.get with period=day) arrive as objects keyed by date;
    the key is preserved on each row as ``row_key``. Non-dict values are
    skipped so flat single-object responses yield no rows instead of
    crashing.
    """
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        rows = []
        for key, val in data.items():
            if isinstance(val, dict):
                row = dict(val)
                row.setdefault("row_key", key)
                rows.append(row)
        return rows
    return []


# https://matomo.org/faq/how-to/faq_113/
_UNIQUE_VISITORS_NOTE = (
    "unique_visitors is null where Matomo returned no distinct count for the "
    "period. Do not add up daily unique visitors instead: a visitor who returns "
    "on several days is counted once per day."
)
# The setting covers the site total only. Reports with a dimension (pages,
# devices, countries, channels) have no distinct count over several days.
_RANGE_TOTAL_HINT = (
    " Self-hosted Matomo can count the total for the whole period with "
    "enable_processing_unique_visitors_range = 1."
)


def _uniq(row: dict, visits: int, metric: str = "nb_uniq_visitors") -> Optional[int]:
    """Distinct visitors for the row's period, or None when Matomo has no count.

    A period with visits has at least one visitor, so a zero there means the
    metric was never processed, not that nobody came.
    """
    count = _bounded_int(row.get(metric))
    if count == 0 and (visits > 0 or row.get(metric) is None):
        return None
    return count


def _uniq_fields(row: dict, visits: int, metric: str = "nb_uniq_visitors") -> dict:
    """Unique-visitor fields of one breakdown row.

    Over several days Matomo has no distinct count for reports with a
    dimension, only ``sum_daily_*``. That sum keeps its own name.
    """
    fields = {"unique_visitors": _uniq(row, visits, metric)}
    daily_sum = row.get(f"sum_daily_{metric}")
    if daily_sum is not None:
        fields["sum_daily_unique_visitors"] = _bounded_int(daily_sum)
    return fields


def _uniq_note(rows: list) -> dict:
    """The explanation to merge into a report when any row has no count."""
    if any(row["unique_visitors"] is None for row in rows):
        return {"unique_visitors_note": _UNIQUE_VISITORS_NOTE}
    return {}


def _range_unique_visitors(site_id: str, url: str, token: str, date_arg: str,
                           visits: int) -> tuple:
    """Ask Matomo for the distinct organic visitors of the whole range.

    Returns ``(count or None, request error or None)``.
    """
    resp = _request(url, token, {
        "method": "API.get",
        "columns": "nb_visits,nb_uniq_visitors",
        "idSite": site_id,
        "period": "range",
        "date": date_arg,
        "segment": "referrerType==search",
    })
    if resp["status"] != "success":
        return None, resp.get("error")
    # A single period is one flat object. Matomo collapses an object with one
    # column to {"value": n}, so nb_visits is requested too: the count keeps its
    # name, and a bare "value" (the visits) is never read as visitors.
    row = resp["data"] if isinstance(resp["data"], dict) else {}
    return _uniq(row, visits), None


def _bounce_rate_pct(bounce_count: Any, visits: int) -> float:
    """Matomo ships bounce counts, not rates; compute the percentage."""
    count = _bounded_int(bounce_count)
    if visits <= 0:
        return 0.0
    return round(count / visits * 100.0, 1)


def _segment_value(row: dict, name: str) -> str:
    """Extract the value of ``name==value`` from a row's segment string."""
    segment = row.get("segment") or ""
    for part in segment.split(";"):
        if part.startswith(f"{name}=="):
            return part[len(name) + 2:]
    return ""


def _resolve_site_id(args: argparse.Namespace) -> Optional[str]:
    sid = args.site_id or get_matomo_site_id()
    if sid is None:
        return None
    return str(sid).strip() or None


def _date_range(days: int) -> tuple:
    end = datetime.now(timezone.utc).date() - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")


def organic_traffic_report(site_id: str, url: str, token: str,
                           days: int = DEFAULT_DAYS,
                           limit: int = DEFAULT_LIMIT,
                           range_uniques: bool = True) -> dict:
    """
    Organic traffic trend from Matomo using the ``referrerType==search`` segment.

    Combines daily VisitsSummary and Actions metrics via API.get with the
    top organic landing pages. Page views stay unknown if the metric is absent.
    Unique visitors are distinct over the whole range, so the total comes from a
    separate ``period=range`` query and is None when Matomo does not count them.
    ``range_uniques=False`` skips that query, which can be slow.
    Returns an envelope with date_range, totals, daily_data, and top_pages.
    """
    start, end = _date_range(days)
    date_arg = f"{start},{end}"

    summary_resp = _request(url, token, {
        # API.get combines the selected VisitsSummary and Actions metrics.
        # nb_actions includes downloads/outlinks and cannot stand in for views.
        "method": "API.get",
        "columns": "nb_visits,nb_uniq_visitors,nb_actions,nb_pageviews,"
                   "bounce_count,sum_visit_length",
        "idSite": site_id,
        "period": "day",
        "date": date_arg,
        "segment": "referrerType==search",
    })
    if summary_resp["status"] != "success":
        return summary_resp

    raw = summary_resp["data"] or {}
    daily_data = []
    totals = {"visits": 0, "unique_visitors": None, "pageviews": 0,
              "bounce_count": 0, "sum_visit_length": 0, "actions": 0}
    for row in sorted(_rows(raw), key=lambda r: r.get("row_key", "")):
        date_str = row.get("row_key", "")
        visits = _bounded_int(row.get("nb_visits"))
        uniq = _uniq(row, visits)
        actions = _bounded_int(row.get("nb_actions"))
        pageviews = (_bounded_int(row["nb_pageviews"])
                     if row.get("nb_pageviews") is not None else None)
        bounce_count = _bounded_int(row.get("bounce_count"))
        sum_visit_length = _bounded_int(row.get("sum_visit_length"))
        daily_data.append({
            "date": date_str,
            "visits": visits,
            "unique_visitors": uniq,
            "pageviews": pageviews,
            "actions": actions,
            "bounce_rate": _bounce_rate_pct(bounce_count, visits),
            "avg_time_on_site": round(sum_visit_length / visits, 1) if visits else 0.0,
        })
        totals["visits"] += visits
        if pageviews is None:
            totals["pageviews"] = None
        elif totals["pageviews"] is not None:
            totals["pageviews"] += pageviews
        totals["bounce_count"] += bounce_count
        totals["sum_visit_length"] += sum_visit_length
        totals["actions"] += actions

    if totals["visits"]:
        totals["bounce_rate"] = round(totals["bounce_count"] / totals["visits"] * 100.0, 1)
        totals["avg_time_on_site"] = round(totals["sum_visit_length"] / totals["visits"], 1)
        # Matomo returns an empty list for a day without visits, so daily_data
        # can be shorter than the period.
        totals["avg_daily_visits"] = round(totals["visits"] / max(1, days), 1)
    else:
        totals["bounce_rate"] = 0.0
        totals["avg_time_on_site"] = 0.0
        totals["avg_daily_visits"] = 0.0

    uniques_error: Optional[str] = None
    if not totals["visits"]:
        totals["unique_visitors"] = 0
    elif days == 1:
        totals["unique_visitors"] = daily_data[0]["unique_visitors"]
    elif range_uniques:
        totals["unique_visitors"], uniques_error = _range_unique_visitors(
            site_id, url, token, date_arg, totals["visits"])

    pages_resp = _request(url, token, {
        "method": "Actions.getEntryPageUrls",
        "idSite": site_id,
        "period": "range",
        "date": date_arg,
        "segment": "referrerType==search",
        "filter_limit": str(min(limit, MAX_LIMIT)),
        "filter_sort_column": "entry_nb_visits",
        "filter_sort_order": "desc",
    })
    top_pages = []
    pages_error: Optional[str] = None
    if pages_resp["status"] == "success":
        # Real shape (verified against Matomo 5): JSON array of rows with
        # entry_nb_visits / entry_bounce_count / entry_nb_actions and no
        # precomputed bounce_rate. Bounce rate is derived from the counts.
        for row in _rows(pages_resp["data"]):
            entry_visits = _bounded_int(row.get("entry_nb_visits"))
            top_pages.append({
                "url": row.get("label", ""),
                "visits": entry_visits,
                **_uniq_fields(row, entry_visits, "entry_nb_uniq_visitors"),
                "actions": _bounded_int(row.get("entry_nb_actions")),
                "bounce_rate": _bounce_rate_pct(
                    row.get("entry_bounce_count"), entry_visits),
                "hits": _bounded_int(row.get("nb_hits")),
            })
        top_pages.sort(key=lambda p: p["visits"], reverse=True)
    else:
        pages_error = pages_resp.get("error")

    result = {
        "site_id": site_id,
        "date_range": {"start": start, "end": end},
        "segment": "referrerType==search",
        "totals": totals,
        "daily_data": daily_data,
        "top_pages": top_pages,
        **_uniq_note([totals, *daily_data, *top_pages]),
    }
    if totals["unique_visitors"] is None:
        result["unique_visitors_note"] += _RANGE_TOTAL_HINT
    if uniques_error:
        result["unique_visitors_error"] = uniques_error
    if pages_error:
        result["pages_error"] = pages_error

    return _envelope("success", result, None, method="API.get")


def top_pages_report(site_id: str, url: str, token: str,
                     days: int = DEFAULT_DAYS,
                     limit: int = DEFAULT_LIMIT) -> dict:
    """Top organic landing pages only."""
    full = organic_traffic_report(site_id, url, token, days=days, limit=limit,
                                  range_uniques=False)
    if full["status"] != "success":
        return full
    if pages_error := full["data"].get("pages_error"):
        return _envelope("error", None, pages_error,
                         method="Actions.getEntryPageUrls")
    return _envelope("success", {
        "site_id": site_id,
        "date_range": full["data"]["date_range"],
        "segment": full["data"]["segment"],
        "total_organic_visits": full["data"]["totals"]["visits"],
        "pages": full["data"]["top_pages"],
        **_uniq_note(full["data"]["top_pages"]),
    }, None, method="Actions.getEntryPageUrls")


def device_breakdown(site_id: str, url: str, token: str,
                     days: int = DEFAULT_DAYS) -> dict:
    """Visits by device type (Desktop / Smartphone / Tablet / ...)."""
    start, end = _date_range(days)
    date_arg = f"{start},{end}"

    resp = _request(url, token, {
        "method": "DevicesDetection.getType",
        "idSite": site_id,
        "period": "range",
        "date": date_arg,
        "segment": "referrerType==search",
    })
    if resp["status"] != "success":
        return resp

    raw = resp["data"]
    devices = []
    for row in _rows(raw):
        visits = _bounded_int(row.get("nb_visits"))
        devices.append({
            "device_type": row.get("label") or row.get("row_key", ""),
            "visits": visits,
            **_uniq_fields(row, visits),
            "bounce_rate": _bounce_rate_pct(row.get("bounce_count"), visits),
        })
    devices.sort(key=lambda d: d["visits"], reverse=True)

    return _envelope("success", {
        "site_id": site_id,
        "date_range": {"start": start, "end": end},
        "segment": "referrerType==search",
        "devices": devices,
        **_uniq_note(devices),
    }, None, method="DevicesDetection.getType")


def country_breakdown(site_id: str, url: str, token: str,
                      days: int = DEFAULT_DAYS,
                      limit: int = 20) -> dict:
    """Visits by country (ISO-3166-1 alpha-2)."""
    start, end = _date_range(days)
    date_arg = f"{start},{end}"

    resp = _request(url, token, {
        "method": "UserCountry.getCountry",
        "idSite": site_id,
        "period": "range",
        "date": date_arg,
        "segment": "referrerType==search",
        "filter_limit": str(min(limit, MAX_LIMIT)),
    })
    if resp["status"] != "success":
        return resp

    raw = resp["data"]
    countries = []
    for row in _rows(raw):
        visits = _bounded_int(row.get("nb_visits"))
        countries.append({
            "country_code": row.get("code") or _segment_value(row, "countryCode") \
                or row.get("row_key", ""),
            "country": row.get("label", ""),
            "visits": visits,
            **_uniq_fields(row, visits),
        })
    countries.sort(key=lambda c: c["visits"], reverse=True)

    return _envelope("success", {
        "site_id": site_id,
        "date_range": {"start": start, "end": end},
        "segment": "referrerType==search",
        "countries": countries[:limit],
        **_uniq_note(countries[:limit]),
    }, None, method="UserCountry.getCountry")


def referrers_report(site_id: str, url: str, token: str,
                     days: int = DEFAULT_DAYS) -> dict:
    """
    Channel breakdown: direct, search, websites, social, campaigns.
    Plus top search engines for the search channel.

    Method note: ``Referrers.getReferrerType`` (singular "Referrer") is the
    correct Reporting API method in Matomo 4 and 5; ``getReferrersType``
    does not exist. Labels are localized on non-English instances, so the
    machine-readable channel code comes from the row's ``segment`` field.
    """
    start, end = _date_range(days)
    date_arg = f"{start},{end}"

    types_resp = _request(url, token, {
        "method": "Referrers.getReferrerType",
        "idSite": site_id,
        "period": "range",
        "date": date_arg,
    })
    if types_resp["status"] != "success":
        return types_resp

    channels = []
    for row in _rows(types_resp["data"]):
        visits = _bounded_int(row.get("nb_visits"))
        channels.append({
            "channel_code": _segment_value(row, "referrerType") \
                or row.get("referrer_type", ""),
            "channel": row.get("label", ""),
            "visits": visits,
            **_uniq_fields(row, visits),
            "actions": _bounded_int(row.get("nb_actions")),
        })
    channels.sort(key=lambda c: c["visits"], reverse=True)

    engines_resp = _request(url, token, {
        "method": "Referrers.getSearchEngines",
        "idSite": site_id,
        "period": "range",
        "date": date_arg,
    })
    engines: list = []
    engines_error: Optional[str] = None
    if engines_resp["status"] == "success":
        for row in _rows(engines_resp["data"]):
            engines.append({
                "search_engine": row.get("label", ""),
                "visits": _bounded_int(row.get("nb_visits")),
            })
        engines.sort(key=lambda e: e["visits"], reverse=True)
    else:
        engines_error = engines_resp.get("error")

    return _envelope("success", {
        "site_id": site_id,
        "date_range": {"start": start, "end": end},
        "channels": channels,
        **_uniq_note(channels),
        "search_engines": engines,
    }, engines_error, method="Referrers.getReferrersType")


# Matomo labels anonymized keywords with localized strings; the row's
# ``segment`` field (``referrerKeyword==`` with empty value) is the
# locale-independent signal and takes precedence.
_ANONYMIZED_LABELS = {
    "",
    "(not provided)",
    "(no keyword)",
    "Keyword not defined",
    "Keyword (not defined)",
    "Keyword nicht definiert",
    "Suchbegriff nicht definiert",
}


def _is_anonymized_keyword(row: dict, label: str) -> bool:
    if label in _ANONYMIZED_LABELS:
        return True
    segment = row.get("segment") or ""
    return any(part == "referrerKeyword==" for part in segment.split(";"))


def keywords_report(site_id: str, url: str, token: str,
                    days: int = DEFAULT_DAYS,
                    limit: int = 50) -> dict:
    """
    Organic search keywords. Most traffic surfaces as anonymized
    ("Keyword not defined" / "Suchbegriff nicht definiert" / ...) due to
    browser privacy and Matomo's keyword anonymization rules. The report
    collapses all anonymized variants into one "(not provided)" row and
    flags when >50% of visits are anonymized, which is the norm on
    modern browsers.
    """
    start, end = _date_range(days)
    date_arg = f"{start},{end}"

    resp = _request(url, token, {
        "method": "Referrers.getKeywords",
        "idSite": site_id,
        "period": "range",
        "date": date_arg,
        "segment": "referrerType==search",
        "filter_limit": str(min(limit, MAX_LIMIT)),
    })
    if resp["status"] != "success":
        return resp

    keywords_by_label: dict[str, dict] = {}
    anonymized_count = 0
    for row in _rows(resp["data"]):
        visits = _bounded_int(row.get("nb_visits"))
        label = row.get("label", "")
        if _is_anonymized_keyword(row, label):
            anonymized_count += visits
            label = "(not provided)"
        bucket = keywords_by_label.setdefault(label, {"keyword": label, "visits": 0})
        bucket["visits"] += visits
    keywords = list(keywords_by_label.values())
    keywords.sort(key=lambda k: k["visits"], reverse=True)
    total_visits = sum(k["visits"] for k in keywords)
    anonymized_share = (
        round(anonymized_count / total_visits * 100, 1) if total_visits else 0.0
    )

    return _envelope("success", {
        "site_id": site_id,
        "date_range": {"start": start, "end": end},
        "segment": "referrerType==search",
        "keywords": keywords,
        "anonymized_share_pct": anonymized_share,
        "note": (
            "Many keywords surface as '(not provided)' due to browser and "
            "Matomo privacy anonymization. High anonymized_share_pct is normal."
        ),
    }, None, method="Referrers.getKeywords")


def check_command(site_id_override: Optional[str] = None) -> dict:
    """Lightweight probe: who am I + version, used by --check subcommand."""
    from matomo_auth import _normalize_instance_url, _probe_version

    config = load_config()
    url = _normalize_instance_url(config.get("matomo_url") or "")
    token = config.get("matomo_token")
    site_id = site_id_override or config.get("matomo_site_id")

    if not url or not token:
        return _envelope("error", None,
                         "Matomo credentials incomplete. Run python matomo_auth.py --setup.")

    probe = _probe_version(url, token)
    if not probe["ok"]:
        return _envelope("error", None, probe.get("error"), method="API.getMatomoVersion")
    return _envelope("success", {
        "instance": url,
        "site_id": site_id,
        "version": probe.get("version"),
    }, None, method="API.getMatomoVersion")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Matomo Reporting API - traffic reports (GA4 alternative)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--site-id", "-s",
                        help="Matomo idSite (overrides config default)")
    common.add_argument("--days", "-d", type=int, default=DEFAULT_DAYS,
                        help=f"Number of days (default: {DEFAULT_DAYS})")
    common.add_argument("--limit", type=int, default=DEFAULT_LIMIT,
                        help=f"Max rows (default: {DEFAULT_LIMIT})")
    common.add_argument("--json", "-j", action="store_true",
                        help="Output as JSON")

    sub.add_parser("check", parents=[common],
                   help="Verify Matomo credentials and connectivity")
    sub.add_parser("organic", parents=[common],
                   help="Organic traffic trend + top landing pages")
    sub.add_parser("top-pages", parents=[common],
                   help="Top organic landing pages only")
    sub.add_parser("device", parents=[common],
                   help="Visits broken down by device type")
    sub.add_parser("country", parents=[common],
                   help="Visits broken down by country")
    sub.add_parser("referrers", parents=[common],
                   help="Channel breakdown (direct / search / website / social) + search engines")
    sub.add_parser("keywords", parents=[common],
                   help="Organic search keywords (often '(not provided)')")

    args = parser.parse_args()

    if args.command == "check":
        result = check_command(site_id_override=args.site_id)
    else:
        url = get_matomo_url()
        token = get_matomo_token()
        site_id = _resolve_site_id(args)

        if not url:
            print("Error: MATOMO_URL is not configured. "
                  "Set MATOMO_URL env or add 'matomo_url' to "
                  f"{_SCRIPTS_DIR}/../../scripts/matomo_auth.py config.",
                  file=sys.stderr)
            return 1
        if not token:
            print("Error: MATOMO_API_TOKEN (or MATOMO_TOKEN) is not configured.",
                  file=sys.stderr)
            return 1
        if not site_id:
            print("Error: --site-id or MATOMO_SITE_ID is required.", file=sys.stderr)
            return 1

        if args.command == "organic":
            result = organic_traffic_report(site_id, url, token,
                                            days=args.days, limit=args.limit)
        elif args.command == "top-pages":
            result = top_pages_report(site_id, url, token,
                                      days=args.days, limit=args.limit)
        elif args.command == "device":
            result = device_breakdown(site_id, url, token, days=args.days)
        elif args.command == "country":
            result = country_breakdown(site_id, url, token,
                                       days=args.days, limit=args.limit)
        elif args.command == "referrers":
            result = referrers_report(site_id, url, token, days=args.days)
        elif args.command == "keywords":
            result = keywords_report(site_id, url, token,
                                    days=args.days, limit=args.limit)
        else:
            parser.error(f"Unknown command: {args.command}")
            return 2

    if result.get("error") and not args.json:
        print(f"Error: {result['error']}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, indent=2, default=str))
    else:
        _print_human(result, args.command)

    return 0 if result.get("status") == "success" else 1


def _print_human(result: dict, command: str) -> None:
    data = result.get("data") or {}
    if command == "check":
        print("=== Matomo Connectivity Check ===")
        print(f"Instance: {data.get('instance')}")
        print(f"Site ID:  {data.get('site_id')}")
        print(f"Version:  {data.get('version')}")
        return

    dr = data.get("date_range", {})
    print(f"=== Matomo {command} Report ===")
    if "site_id" in data:
        print(f"Site ID: {data['site_id']}")
    if dr:
        print(f"Period: {dr.get('start')} to {dr.get('end')}")

    if command == "organic":
        totals = data.get("totals", {})
        uniques = totals.get("unique_visitors")
        uniques_text = "unavailable" if uniques is None else f"{uniques:,}"
        print(f"\nVisits: {totals.get('visits', 0):,} | "
              f"Unique Visitors: {uniques_text}")
        if uniques is None:
            reason = data.get("unique_visitors_error") or data.get("unique_visitors_note")
            print(f"Note: {reason}")
        print(f"Avg Daily Visits: {totals.get('avg_daily_visits', 0):,.0f} | "
              f"Bounce: {totals.get('bounce_rate', 0)}%")
        print(f"Avg Time on Site: {totals.get('avg_time_on_site', 0):.1f}s")
        pages = data.get("top_pages", [])
        if pages:
            print(f"\nTop {min(10, len(pages))} Organic Landing Pages:")
            for i, p in enumerate(pages[:10], 1):
                print(f"  {i:2d}. {p['url']} ({p['visits']:,} visits)")
    elif command == "top-pages":
        print(f"Total organic visits: {data.get('total_organic_visits', 0):,}")
        for i, p in enumerate(data.get("pages", [])[:20], 1):
            print(f"  {i:2d}. {p['url']} ({p['visits']:,})")
    elif command == "device":
        for d in data.get("devices", []):
            print(f"  {d['device_type']}: {d['visits']:,} visits "
                  f"(bounce {d['bounce_rate']}%)")
    elif command == "country":
        for c in data.get("countries", [])[:20]:
            print(f"  {c['country']} ({c['country_code']}): {c['visits']:,}")
    elif command == "referrers":
        for ch in data.get("channels", []):
            print(f"  {ch['channel']}: {ch['visits']:,} visits")
        engines = data.get("search_engines", [])
        if engines:
            print("\nSearch Engines:")
            for e in engines[:10]:
                print(f"  {e['search_engine']}: {e['visits']:,}")
    elif command == "keywords":
        note = data.get("note")
        share = data.get("anonymized_share_pct", 0)
        print(f"\nAnonymized share: {share}%")
        if note:
            print(f"Note: {note}")
        for k in data.get("keywords", [])[:20]:
            print(f"  {k['keyword']}: {k['visits']:,}")


if __name__ == "__main__":
    sys.exit(main())
