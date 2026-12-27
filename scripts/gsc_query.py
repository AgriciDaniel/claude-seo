#!/usr/bin/env python3
"""
Google Search Console Search Analytics query helper.

Queries the GSC Search Analytics API for clicks, impressions, CTR, and position
data. Supports filtering by dimensions, auto-pagination, and quick-win detection.

Usage:
    python gsc_query.py --property sc-domain:example.com
    python gsc_query.py --property sc-domain:example.com --days 90 --dimensions query
    python gsc_query.py --property sc-domain:example.com --scope generativeAi --dimensions page
    python gsc_query.py --property sc-domain:example.com --dimensions hour
    python gsc_query.py sitemaps --property sc-domain:example.com
    python gsc_query.py sites
"""

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from typing import Optional

try:
    from google_properties import resolve_site_property
except ImportError:
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from google_properties import resolve_site_property


def get_oauth_credentials(scopes):
    from google_auth import get_oauth_credentials as credentials

    return credentials(scopes)


def load_config():
    from google_auth import load_config as config

    return config()


def _missing_sdk():
    print(
        "Error: google-api-python-client required. "
        "Install with: pip install google-api-python-client",
        file=sys.stderr,
    )
    sys.exit(1)


GSC_SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]
INDEXATION_NOTE = (
    "Sitemaps API contents[].submitted reflects submitted URL counts only. "
    "Use the URL Inspection API as the indexation truth for whether specific "
    "URLs are indexed."
)
GSC_ANOMALY_START = "2025-05-13"
GSC_ANOMALY_END = "2026-04-27"
GSC_ANOMALY_WARNING = (
    "GSC impressions logging error affected impressions, CTR, and average "
    "position from 2025-05-13 through 2026-04-27; clicks were not affected."
)
# Google's list of known data problems, checked 2026-12-22:
# https://support.google.com/webmasters/answer/6211453
# (first day, last day, report, text). The generative AI gap of 2026-08-13 to
# 2026-08-17 in Search is left out: Google restored that data on 2026-08-21.
_DISCOVER_ANOMALY = "GSC logging error reduced Discover clicks and impressions"
_GENAI_DISCOVER_ANOMALY = "GSC logging error reduced generative AI impressions in Discover"
GSC_ANOMALIES = (
    (GSC_ANOMALY_START, GSC_ANOMALY_END, "performance", GSC_ANOMALY_WARNING),
    ("2026-05-07", "2026-05-08", "discover", f"{_DISCOVER_ANOMALY} on 2026-05-07 and 2026-05-08."),
    ("2026-05-21", "2026-05-21", "discover", f"{_DISCOVER_ANOMALY} on 2026-05-21."),
    ("2026-06-24", "2026-06-24", "discover", f"{_DISCOVER_ANOMALY} on 2026-06-24."),
    ("2026-06-24", "2026-06-24", "genai-discover", f"{_GENAI_DISCOVER_ANOMALY} on 2026-06-24."),
    ("2026-08-13", "2026-08-13", "discover", f"{_DISCOVER_ANOMALY} on 2026-08-13."),
    ("2026-08-13", "2026-08-13", "genai-discover", f"{_GENAI_DISCOVER_ANOMALY} on 2026-08-13."),
    (
        "2026-11-09", "2026-11-11", "genai-search",
        "GSC logging error reduced generative AI impressions in Search from "
        "2026-11-09 through 2026-11-11.",
    ),
)
# https://developers.google.com/webmaster-tools/v1/searchanalytics/query (2026-12-09)
GENERATIVE_AI_SCOPE = "generativeAi"
SCOPES = ("overall", GENERATIVE_AI_SCOPE)
GENERATIVE_AI_TYPES = ("web", "webMultimodal", "discover")
GENERATIVE_AI_START = "2026-05-18"
TYPES_WITHOUT_QUERY = ("discover", "googleNews")
DATA_STATES = ("final", "all", "hourly_all")
HOURLY_MAX_DAYS = 10
MAX_TOTAL_ROWS = 100000
VALID_DIMENSIONS = {
    "query", "page", "country", "device", "date", "hour", "searchAppearance",
}


def _validate_dimensions(dimensions: Optional[list]) -> list[str]:
    """Validate API dimensions before credentials or a service are loaded."""
    if dimensions is None:
        return ["query", "page"]
    if not isinstance(dimensions, list):
        raise ValueError("GSC dimensions must be a list or None")
    if any(not isinstance(item, str) for item in dimensions):
        raise ValueError("GSC dimensions must contain only strings")
    invalid = sorted(set(dimensions) - VALID_DIMENSIONS)
    if invalid:
        raise ValueError(f"Unsupported GSC dimensions: {', '.join(invalid)}")
    if len(dimensions) != len(set(dimensions)):
        raise ValueError("GSC dimensions cannot contain duplicates")
    return list(dimensions)


def _parse_dimensions(raw: str) -> list[str]:
    """Parse a comma-separated CLI dimension list, preserving an empty list."""
    return _validate_dimensions([item.strip() for item in raw.split(",") if item.strip()])


def _default_dimensions(search_type: str, scope: str) -> list[str]:
    """query and page, or page alone where Google returns no queries."""
    if scope == GENERATIVE_AI_SCOPE or search_type in TYPES_WITHOUT_QUERY:
        return ["page"]
    return ["query", "page"]


def _validate_scope(
    scope: str, search_type: str, dimensions: list, filters: Optional[list],
) -> None:
    """Refuse combinations the generative AI scope does not support."""
    if scope not in SCOPES:
        raise ValueError(f"Unsupported GSC scope: {scope}. Use one of: {', '.join(SCOPES)}")
    if scope != GENERATIVE_AI_SCOPE:
        return
    if search_type not in GENERATIVE_AI_TYPES:
        raise ValueError(
            f"scope generativeAi works only with type {', '.join(GENERATIVE_AI_TYPES)}"
        )
    if "query" in dimensions or any(f.get("dimension") == "query" for f in filters or []):
        raise ValueError(
            "scope generativeAi has no query data: Google does not report queries for "
            "generative AI features. Use page, country or date, and device except for Discover."
        )


def _resolve_data_state(data_state: Optional[str], dimensions: list) -> str:
    """final by default; the hour dimension needs hourly_all."""
    if "hour" in dimensions:
        if data_state not in (None, "hourly_all"):
            raise ValueError("The hour dimension needs data state hourly_all")
        return "hourly_all"
    data_state = data_state or "final"
    if data_state not in DATA_STATES:
        raise ValueError(f"Unsupported GSC data state: {data_state}")
    return data_state


def _pacific_today() -> datetime:
    """Today by UTC-8, so never later than Search Console's Pacific date."""
    return datetime.now(timezone.utc) - timedelta(hours=8)


def _period_warnings(
    search_type: str, scope: str, data_state: str, start_date: str, end_date: str,
    dimensions: Optional[list] = None,
) -> list[str]:
    """What the reader must know about the requested dates."""
    if scope == GENERATIVE_AI_SCOPE:
        report = "genai-discover" if search_type == "discover" else "genai-search"
        reports = {report}
    else:
        reports = {"performance", search_type}
    warnings = [
        text for first, last, report, text in GSC_ANOMALIES
        if report in reports and _date_range_overlaps(start_date, end_date, first, last)
    ]
    if scope == GENERATIVE_AI_SCOPE and start_date < GENERATIVE_AI_START:
        warnings.append(
            f"Generative AI data starts on {GENERATIVE_AI_START}. Earlier dates in this "
            "period have no data; that is not the same as zero traffic."
        )
    if scope == GENERATIVE_AI_SCOPE and search_type == "discover" and "device" in (dimensions or []):
        warnings.append(
            "Google's generative AI report for Discover has no device dimension, only pages, "
            "countries and dates. Do not read missing device rows as zero."
        )
    if data_state == "hourly_all":
        oldest = (_pacific_today() - timedelta(days=HOURLY_MAX_DAYS)).strftime("%Y-%m-%d")
        warnings.append("Hourly data is preliminary: the newest hours can still change.")
        if start_date < oldest:
            warnings.append(
                f"Hourly data goes back about {HOURLY_MAX_DAYS} days. Hours before "
                f"{oldest} are probably missing, not zero."
            )
    return warnings


def _resolve_date_range(
    start_date: Optional[str], end_date: Optional[str], days: Optional[int] = None,
    hourly: bool = False,
) -> tuple[str, str]:
    """Count inclusive dates back from the explicit or data-lag end date.

    Hourly data exists only for the last days, so it ends today and covers
    ``HOURLY_MAX_DAYS`` days unless the caller asks for something else.
    """
    if days is None:
        days = HOURLY_MAX_DAYS if hourly else 28
    if not end_date:
        newest = _pacific_today() if hourly else datetime.now() - timedelta(days=3)
        end_date = newest.strftime("%Y-%m-%d")
    if not start_date:
        if days < 1:
            raise ValueError("days must be a positive integer")
        try:
            end = datetime.strptime(end_date, "%Y-%m-%d")
        except (TypeError, ValueError) as exc:
            raise ValueError("end_date must use YYYY-MM-DD") from exc
        start_date = (end - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    return start_date, end_date


def _position(row: dict) -> Optional[float]:
    """Average position, or None when Google sent none.

    Discover, Google News and the generative AI scope have no position. A 0
    there would read as a real rank.
    """
    position = row.get("position")
    return None if position is None else round(position, 1)


def _totals_from_row(row: dict) -> dict:
    """Normalize a Search Analytics aggregate row for public output."""
    return {
        "clicks": row.get("clicks", 0),
        "impressions": row.get("impressions", 0),
        "ctr": round(row.get("ctr", 0) * 100, 2),
        "position": _position(row),
    }


def _date_range_overlaps(start_date: str, end_date: str, overlap_start: str, overlap_end: str) -> bool:
    try:
        start = datetime.strptime(start_date, "%Y-%m-%d").date()
        end = datetime.strptime(end_date, "%Y-%m-%d").date()
        window_start = datetime.strptime(overlap_start, "%Y-%m-%d").date()
        window_end = datetime.strptime(overlap_end, "%Y-%m-%d").date()
    except ValueError:
        return False
    return start <= window_end and end >= window_start


def _build_gsc_service():
    """Build the Search Console API service."""
    credentials = get_oauth_credentials(GSC_SCOPES)
    if not credentials:
        return None
    try:
        from googleapiclient.discovery import build
    except ImportError:
        _missing_sdk()
    try:
        return build("searchconsole", "v1", credentials=credentials)
    except Exception as e:
        print(f"Error building GSC service: {e}", file=sys.stderr)
        return None


def _query_site_totals(
    service,
    site_url: str,
    start_date: str,
    end_date: str,
    search_type: str,
    data_state: str,
    filters: Optional[list],
    scope: str = "overall",
) -> Optional[dict]:
    """Fetch true site-wide totals via a dimensionless query.

    GSC anonymizes click data for low-volume ("rare") queries, so summing
    the per-query rows undercounts clicks (often to exactly 0) and
    impressions. A query with an empty ``dimensions`` array returns a
    single aggregate row carrying the real site totals (issue #130).
    Returns ``None`` if the aggregate query fails (caller falls back).
    """
    body = {
        "startDate": start_date,
        "endDate": end_date,
        "dimensions": [],
        "type": search_type,
        "rowLimit": 1,
        "dataState": data_state,
    }
    if scope != "overall":
        body["scope"] = scope
    if filters:
        body["dimensionFilterGroups"] = [{"filters": filters}]
    try:
        response = service.searchanalytics().query(siteUrl=site_url, body=body).execute()
    except Exception:
        return None
    rows = response.get("rows", [])
    if not rows:
        return {"clicks": 0, "impressions": 0, "ctr": 0, "position": None}
    return _totals_from_row(rows[0])


def _unfinished_warning(response: dict) -> Optional[str]:
    """Google's note on the first day or hour whose data can still change.

    The reference spells the fields first_incomplete_date and first_incomplete_hour, the
    discovery document firstIncompleteDate and firstIncompleteHour.
    """
    metadata = response.get("metadata") or {}
    for name in ("first_incomplete_date", "firstIncompleteDate", "first_incomplete_hour", "firstIncompleteHour"):
        if metadata.get(name):
            return (f"Google says that data from {metadata[name]} on is still being collected and can change "
                    "noticeably. Lower numbers there are not a fall in traffic.")
    return None


def query_search_analytics(
    site_url: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    dimensions: Optional[list] = None,
    search_type: str = "web",
    row_limit: int = 1000,
    filters: Optional[list] = None,
    data_state: Optional[str] = None,
    scope: str = "overall",
) -> dict:
    """
    Query GSC Search Analytics API.

    Args:
        site_url: GSC property (e.g., 'sc-domain:example.com' or 'https://example.com/').
        start_date: Start date (YYYY-MM-DD). Default: 27 days before end_date
            for an inclusive 28-day period.
        end_date: End date (YYYY-MM-DD). Default: 3 days ago (data lag).
        dimensions: List of dimensions: query, page, country, device, date, hour,
            searchAppearance. Default: query and page, or page alone for
            discover, googleNews and the generativeAi scope.
        search_type: web, webMultimodal, image, video, news, discover, googleNews.
        row_limit: Maximum total rows to return. Requests are internally paged
            at up to 25,000 rows and the public result is capped at 100,000.
        filters: List of filter dicts with dimension, operator, expression.
        data_state: 'final' (default), 'all' (includes fresh, unfinalized data)
            or 'hourly_all' (set automatically with the hour dimension).
        scope: 'overall' (default) or 'generativeAi' (AI Overviews, AI Mode and
            generative AI features in Discover; no query and no position).

    Returns:
        Dictionary with rows, totals, and quick_wins. position is None where
        Google reports no position.
    """
    result = {
        "property": site_url,
        "search_type": search_type,
        "scope": scope,
        "rows": [],
        "totals": {"clicks": 0, "impressions": 0, "ctr": 0, "position": None},
        "totals_source": None,
        "totals_complete": False,
        "quick_wins": [],
        "warnings": [],
        "row_count": 0,
        "row_limit_reached": False,
        "error": None,
    }

    if not isinstance(row_limit, int) or isinstance(row_limit, bool) or row_limit < 1:
        result["error"] = "row_limit must be a positive integer"
        return result

    try:
        if dimensions is None:
            dimensions = _default_dimensions(search_type, scope)
        dimensions = _validate_dimensions(dimensions)
        _validate_scope(scope, search_type, dimensions, filters)
        data_state = _resolve_data_state(data_state, dimensions)
        start_date, end_date = _resolve_date_range(
            start_date, end_date, hourly="hour" in dimensions,
        )
    except ValueError as exc:
        result["error"] = str(exc)
        return result

    service = _build_gsc_service()
    if not service:
        result["error"] = "Could not build GSC service. Check service account credentials."
        return result

    result["date_range"] = {"start": start_date, "end": end_date}
    result["data_state"] = data_state
    result["warnings"].extend(
        _period_warnings(search_type, scope, data_state, start_date, end_date, dimensions)
    )

    total_cap = min(row_limit, MAX_TOTAL_ROWS)
    if row_limit > MAX_TOTAL_ROWS:
        result["warnings"].append(
            f"Requested row limit {row_limit:,} was capped at {MAX_TOTAL_ROWS:,}."
        )

    body = {
        "startDate": start_date,
        "endDate": end_date,
        "dimensions": dimensions,
        "type": search_type,
        "rowLimit": min(total_cap, 25000),
        "dataState": data_state,
    }
    if scope != "overall":
        body["scope"] = scope

    if filters:
        body["dimensionFilterGroups"] = [{"filters": filters}]

    # Auto-paginate
    all_rows = []
    start_row = 0

    try:
        while len(all_rows) < total_cap:
            remaining = total_cap - len(all_rows)
            page_size = min(remaining, 25000)
            body["startRow"] = start_row
            body["rowLimit"] = page_size

            response = service.searchanalytics().query(
                siteUrl=site_url, body=body
            ).execute()

            unfinished = _unfinished_warning(response)
            if unfinished and unfinished not in result["warnings"]:
                result["warnings"].append(unfinished)

            rows = response.get("rows", [])
            all_rows.extend(rows[:remaining])

            if len(rows) < page_size or len(all_rows) >= total_cap:
                break

            start_row += len(rows)

            # Safety: cap at 100,000 rows
            if start_row >= MAX_TOTAL_ROWS:
                break

    except Exception as e:
        try:
            from googleapiclient.errors import HttpError
        except ImportError:
            HttpError = ()
        status = e.resp.status if isinstance(e, HttpError) else None
        if status == 403:
            hint = (
                " A domain property is written sc-domain:example.com."
                if not site_url.startswith(("sc-domain:", "sc-creator-profile:", "http://", "https://"))
                else ""
            )
            result["error"] = (
                f"Permission denied for property '{site_url}'.{hint} "
                "The signed-in Google account has no access to it: add that account "
                "(a service account email, or your own) in Google Search Console > "
                "Settings > Users and permissions, or use your own account with "
                "CLAUDE_SEO_GOOGLE_AUTH=adc after gcloud auth application-default login "
                "(google_auth.py --setup shows the full command, with --client-id-file)."
            )
        elif status == 404:
            result["error"] = (
                f"Property '{site_url}' not found. "
                "Use 'sc-domain:example.com' for domain properties or "
                "'https://example.com/' for URL-prefix properties."
            )
        else:
            result["error"] = f"GSC API error: {e}"
        return result

    # Process rows
    total_clicks = 0
    total_impressions = 0

    for row in all_rows:
        keys = row.get("keys", [])
        clicks = row.get("clicks", 0)
        impressions = row.get("impressions", 0)
        ctr = row.get("ctr", 0)

        processed = {
            "keys": keys,
            "clicks": clicks,
            "impressions": impressions,
            "ctr": round(ctr * 100, 2),
            "position": _position(row),
        }

        # Label keys by dimension name
        for i, dim in enumerate(dimensions):
            if i < len(keys):
                processed[dim] = keys[i]

        result["rows"].append(processed)
        total_clicks += clicks
        total_impressions += impressions

    result["row_count"] = len(all_rows)
    # At the limit Google may have more rows than were asked for.
    result["row_limit_reached"] = len(all_rows) >= total_cap

    # Site totals come from a dimensionless aggregate query, NOT from summing
    # the per-dimension rows. Summing query-dimension rows undercounts clicks
    # because GSC anonymizes low-volume queries, producing a false "0 clicks"
    # site total (issue #130). Fall back to the row sum only if the aggregate
    # query fails.
    if dimensions == []:
        result["totals"] = (
            _totals_from_row(all_rows[0]) if all_rows
            else {"clicks": 0, "impressions": 0, "ctr": 0, "position": None}
        )
        result["totals_source"] = "dimensionless_query"
        result["totals_complete"] = True
    else:
        site_totals = _query_site_totals(
            service, site_url, start_date, end_date, search_type, data_state, filters,
            scope,
        )
        if site_totals is not None:
            result["totals"] = site_totals
            result["totals_source"] = "dimensionless_aggregate"
            result["totals_complete"] = True
        else:
            result["totals"]["clicks"] = total_clicks
            result["totals"]["impressions"] = total_impressions
            if total_impressions > 0:
                result["totals"]["ctr"] = round((total_clicks / total_impressions) * 100, 2)
            result["totals_source"] = "partial_row_sum"
            result["warnings"].append(
                "The dimensionless totals query failed. Reported totals are an "
                "incomplete sum of returned rows and must not be presented as site-wide totals."
            )

    # Quick wins: position 4-10 with high impressions
    if "query" in dimensions:
        sorted_by_impressions = sorted(all_rows, key=lambda r: r.get("impressions", 0), reverse=True)
        for row in sorted_by_impressions:
            pos = row.get("position")
            if pos is not None and 4 <= pos <= 10 and row.get("impressions", 0) > 50:
                result["quick_wins"].append({
                    "keys": row.get("keys", []),
                    "position": round(pos, 1),
                    "impressions": row.get("impressions", 0),
                    "clicks": row.get("clicks", 0),
                    "ctr": round(row.get("ctr", 0) * 100, 2),
                    "opportunity": "Position 4-10 with high impressions -- small ranking improvement yields significant traffic gain",
                })
                # Limit eligible opportunities, not the rows searched for them.
                if len(result["quick_wins"]) == 20:
                    break

    return result


def list_sitemaps(site_url: str) -> dict:
    """
    List sitemaps for a GSC property.

    Args:
        site_url: GSC property URL.

    Returns:
        Dictionary with sitemaps list.
    """
    result = {"property": site_url, "sitemaps": [], "error": None}

    service = _build_gsc_service()
    if not service:
        result["error"] = "Could not build GSC service."
        return result

    try:
        response = service.sitemaps().list(siteUrl=site_url).execute()
        for sm in response.get("sitemap", []):
            contents = [
                {k: v for k, v in item.items() if k != "indexed"}
                for item in sm.get("contents", [])
            ]
            result["sitemaps"].append({
                "path": sm.get("path"),
                "last_submitted": sm.get("lastSubmitted"),
                "is_pending": sm.get("isPending"),
                "is_index": sm.get("isSitemapsIndex"),
                "type": sm.get("type"),
                "warnings": sm.get("warnings", 0),
                "errors": sm.get("errors", 0),
                "contents": contents,
                "indexation_note": INDEXATION_NOTE,
            })
    except Exception as e:
        result["error"] = f"Error listing sitemaps: {e}"

    return result


def list_sites() -> dict:
    """
    List all verified GSC properties.

    Returns:
        Dictionary with sites list.
    """
    result = {"sites": [], "error": None}

    service = _build_gsc_service()
    if not service:
        result["error"] = "Could not build GSC service."
        return result

    try:
        response = service.sites().list().execute()
        for site in response.get("siteEntry", []):
            result["sites"].append({
                "url": site.get("siteUrl"),
                "permission": site.get("permissionLevel"),
            })
    except Exception as e:
        result["error"] = f"Error listing sites: {e}"

    return result


def main():
    parser = argparse.ArgumentParser(
        description="Google Search Console Search Analytics query helper"
    )
    parser.add_argument(
        "command",
        nargs="?",
        default="query",
        choices=["query", "sitemaps", "sites"],
        help="Command: query (default), sitemaps, sites",
    )
    property_group = parser.add_mutually_exclusive_group()
    property_group.add_argument(
        "--property", "-p",
        help="Explicit GSC property (e.g., sc-domain:example.com). Without --property or --domain the config default is used, unless a sites mapping is configured.",
    )
    property_group.add_argument(
        "--domain",
        help="Audited site domain/URL; resolves its sites entry and refuses another site's default.",
    )
    parser.add_argument(
        "--days", "-d", type=int,
        help="Inclusive days ending at --end-date or 3 days ago (default: 28; with the hour dimension 10 days ending today); ignored when --start-date is set",
    )
    parser.add_argument("--start-date", help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end-date", help="End date (YYYY-MM-DD)")
    parser.add_argument(
        "--dimensions",
        help="Comma-separated: query, page, country, device, date, hour, searchAppearance (default: query,page; page alone for discover, googleNews and --scope generativeAi)",
    )
    parser.add_argument(
        "--type", default="web",
        help="Search type: web, webMultimodal, image, video, news, discover, googleNews (default: web)",
    )
    parser.add_argument(
        "--scope", choices=SCOPES, default="overall",
        help="generativeAi: clicks, impressions and CTR from AI Overviews, AI Mode and generative AI in Discover only (types web, webMultimodal, discover; no query, no position; data from 2026-05-18)",
    )
    parser.add_argument(
        "--data-state", choices=DATA_STATES,
        help="final (default), all (adds fresh data that can still change) or hourly_all (used automatically with the hour dimension)",
    )
    parser.add_argument("--limit", type=int, default=1000, help="Row limit (default: 1000)")
    parser.add_argument(
        "--device",
        choices=["desktop", "mobile", "tablet"],
        help="Filter by device type",
    )
    parser.add_argument("--country", help="Filter by country (ISO 3166-1 alpha-3, e.g., USA)")
    parser.add_argument("--json", "-j", action="store_true", help="Output as JSON")

    args = parser.parse_args()

    # Resolve property. An empty flag value (an unset shell variable, say) must
    # not fall through to the global default and report another site's data.
    for flag, value in (("--property", args.property), ("--domain", args.domain)):
        if value is not None and not value.strip():
            print(f"Error: {flag} was given an empty value.", file=sys.stderr)
            sys.exit(1)
    prop = args.property
    if prop is None and args.command != "sites":
        config = load_config()
        if args.domain is not None:
            try:
                prop = resolve_site_property(config, "gsc", args.domain)
            except ValueError as error:
                print(f"Error: {error}", file=sys.stderr)
                sys.exit(1)
        elif config.get("sites"):
            print(
                "Error: A sites mapping is configured, so the default property is "
                "not assumed. Pass --domain <audited-domain> or --property <property>.",
                file=sys.stderr,
            )
            sys.exit(1)
        else:
            prop = config.get("default_property")
            if prop:
                print(
                    f"Note: no --domain or --property given; using the default GSC "
                    f"property {prop} from config. Pass --domain <audited-domain> to "
                    "bind the query to the audited site.",
                    file=sys.stderr,
                )
    if not prop and args.command != "sites":
        print("Error: No property specified. Use --property or set default_property in config.", file=sys.stderr)
        sys.exit(1)

    if args.command == "sites":
        result = list_sites()
    elif args.command == "sitemaps":
        result = list_sitemaps(prop)
    else:
        try:
            if args.dimensions is None:
                dims = _default_dimensions(args.type, args.scope)
            else:
                dims = _parse_dimensions(args.dimensions)
            start, end = _resolve_date_range(
                args.start_date, args.end_date, args.days, hourly="hour" in dims,
            )
        except ValueError as exc:
            parser.error(str(exc))
        filters = []
        if args.device:
            filters.append({
                "dimension": "device",
                "operator": "equals",
                "expression": args.device.upper(),
            })
        if args.country:
            filters.append({
                "dimension": "country",
                "operator": "equals",
                "expression": args.country.upper(),
            })
        result = query_search_analytics(
            prop, start_date=start, end_date=end,
            dimensions=dims, search_type=args.type, row_limit=args.limit,
            filters=filters if filters else None,
            data_state=args.data_state, scope=args.scope,
        )

    if result.get("error"):
        print(f"Error: {result['error']}", file=sys.stderr)
        if not args.json:
            sys.exit(1)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if args.command == "sites":
            print("=== Verified GSC Properties ===")
            for site in result.get("sites", []):
                print(f"  {site['url']} ({site['permission']})")
        elif args.command == "sitemaps":
            print(f"=== Sitemaps for {prop} ===")
            for sm in result.get("sitemaps", []):
                status = "pending" if sm.get("is_pending") else "processed"
                print(f"  {sm['path']} [{status}] errors={sm.get('errors', 0)} warnings={sm.get('warnings', 0)}")
            if result.get("sitemaps"):
                print(f"\nNote: {INDEXATION_NOTE}")
        else:
            totals = result.get("totals", {})
            print(f"=== Search Analytics: {prop} ===")
            print(f"Period: {result.get('date_range', {}).get('start')} to {result.get('date_range', {}).get('end')}")
            if result.get("scope") == GENERATIVE_AI_SCOPE:
                print("Scope: generative AI features only (Google reports no queries and no position)")
            if result.get("row_limit_reached"):
                print("Note: the row limit was reached, so there may be more rows. Raise --limit to get them.")
            for warning in result.get("warnings", []):
                print(f"Warning: {warning}")
            print(f"Clicks: {totals.get('clicks', 0):,} | Impressions: {totals.get('impressions', 0):,} | CTR: {totals.get('ctr', 0)}% | Rows: {result.get('row_count', 0)}")

            qw = result.get("quick_wins", [])
            if qw:
                print(f"\nQuick Wins ({len(qw)} found):")
                for w in qw[:10]:
                    keys = " | ".join(w.get("keys", []))
                    print(f"  Pos {w['position']} | {w['impressions']:,} imp | {w['clicks']} clicks | {keys}")


if __name__ == "__main__":
    main()
