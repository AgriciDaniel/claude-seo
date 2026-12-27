#!/usr/bin/env python3
"""
GA4 Data API v1beta - traffic reporting for one channel.

Queries the Google Analytics Data API for organic search traffic (or another
default channel group, such as AI Assistant), top landing pages, and session
metrics.

Usage:
    python ga4_report.py --property 123456789
    python ga4_report.py --property 123456789 --days 90 --report top-pages
    python ga4_report.py --property 123456789 --report organic --json
    python ga4_report.py --property 123456789 --channel "AI Assistant" --json
"""

import argparse
import json
import sys
from datetime import datetime, timedelta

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
        "Error: google-analytics-data required. "
        "Install with: pip install google-analytics-data",
        file=sys.stderr,
    )
    sys.exit(1)


GA4_SCOPES = ["https://www.googleapis.com/auth/analytics.readonly"]


ORGANIC_CHANNEL = "Organic Search"


def _report_types():
    try:
        from google.analytics.data_v1beta import types
    except ImportError:
        _missing_sdk()
    return types


def _channel_filter(channel: str):
    """Keep only sessions of one default channel group (exact name)."""
    types = _report_types()
    return types.FilterExpression(
        filter=types.Filter(
            field_name="sessionDefaultChannelGroup",
            string_filter=types.Filter.StringFilter(
                match_type=types.Filter.StringFilter.MatchType.EXACT,
                value=channel,
            ),
        )
    )


def _no_rows_note(channel: str) -> str:
    """Zero rows can mean no traffic or a name GA4 does not know."""
    return (
        f"GA4 returned no rows for the channel '{channel}'. Either it had no sessions in "
        "this period or the name does not match a default channel group exactly."
    )


def _data_warnings(result: dict, response) -> None:
    """Add what Google says about missing data in this answer, each note once."""
    metadata = response.metadata
    notes = [
        (metadata.data_loss_from_other_row,
         "GA4 put some rows together as (other), so single pages, countries or days can be missing."),
        (metadata.subject_to_thresholding,
         "GA4 applied a data threshold: rows with few users can be left out."),
        # Not in the oldest client library that requirements.txt allows.
        (getattr(metadata, "data_truncation_reasons", None),
         "GA4 cut the data of this report, so it does not cover everything that was asked for."),
    ]
    for found, note in notes:
        if found and note not in result["warnings"]:
            result["warnings"].append(note)


def _api_status(error: Exception) -> int | None:
    """HTTP status carried by a Google API exception, or None.

    The status comes from the exception itself, never from its text: with the
    REST transport the message includes the request URL, so a property ID
    such as 314040392 would read as a 403 or a 404 to a substring test.
    """
    code = getattr(error, "code", None)
    try:
        return int(code)
    except (TypeError, ValueError):
        return None


def _build_ga4_client():
    """Build the GA4 BetaAnalyticsDataClient."""
    credentials = get_oauth_credentials(GA4_SCOPES)
    if not credentials:
        return None
    try:
        from google.analytics.data_v1beta import BetaAnalyticsDataClient
    except ImportError:
        _missing_sdk()
    try:
        # gRPC reaches an HTTP proxy through a dual-stack IPv6 socket, which the
        # macOS sandbox refuses; REST connects over plain IPv4.
        return BetaAnalyticsDataClient(credentials=credentials, transport="rest")
    except Exception as e:
        print(f"Error building GA4 client: {e}", file=sys.stderr)
        return None


def _resolve_property(property_id: str) -> str:
    """Ensure property ID is in the correct format."""
    if not property_id:
        return ""
    if property_id.startswith("properties/"):
        return property_id
    return f"properties/{property_id}"


def organic_traffic_report(
    property_id: str,
    days: int = 28,
    limit: int = 100,
    channel: str = ORGANIC_CHANNEL,
) -> dict:
    """
    Generate a traffic report for one channel from GA4 (default: organic).

    Filters by sessionDefaultChannelGroup == channel and returns
    daily sessions, top landing pages, and key metrics.

    Args:
        property_id: GA4 property ID (numeric or 'properties/123456789').
        days: Number of days to query (default: 28).
        limit: Max rows (default: 100).
        channel: Default channel group, exact name (default: Organic Search).

    Returns:
        Dictionary with daily_data, top_pages, totals, and quota usage.
    """
    result = {
        "property": property_id,
        "report": "organic_traffic" if channel == ORGANIC_CHANNEL else "channel_traffic",
        "channel": channel,
        "date_range": None,
        "totals": {},
        "daily_data": [],
        "top_pages": [],
        "quota_tokens_used": None,
        "warnings": [],
        "error": None,
    }

    client = _build_ga4_client()
    if not client:
        result["error"] = (
            "Could not build GA4 client. Ensure the service account has "
            "Viewer access in GA4 Admin > Property Access Management."
        )
        return result

    types = _report_types()
    prop = _resolve_property(property_id)
    start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    end_date = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    result["date_range"] = {"start": start_date, "end": end_date}

    # Daily organic sessions
    try:
        daily_request = types.RunReportRequest(
            property=prop,
            dimensions=[types.Dimension(name="date")],
            metrics=[
                types.Metric(name="sessions"),
                types.Metric(name="totalUsers"),
                types.Metric(name="screenPageViews"),
                types.Metric(name="bounceRate"),
                types.Metric(name="averageSessionDuration"),
                types.Metric(name="engagementRate"),
            ],
            date_ranges=[types.DateRange(start_date=start_date, end_date=end_date)],
            dimension_filter=_channel_filter(channel),
            order_bys=[types.OrderBy(dimension=types.OrderBy.DimensionOrderBy(dimension_name="date"))],
            limit=days + 5,
            return_property_quota=True,
        )

        daily_response = client.run_report(daily_request)
        _data_warnings(result, daily_response)

        for row in daily_response.rows:
            result["daily_data"].append({
                "date": row.dimension_values[0].value,
                "sessions": int(row.metric_values[0].value),
                "users": int(row.metric_values[1].value),
                "pageviews": int(row.metric_values[2].value),
                "bounce_rate": round(float(row.metric_values[3].value) * 100, 1),
                "avg_session_duration": round(float(row.metric_values[4].value), 1),
                "engagement_rate": round(float(row.metric_values[5].value) * 100, 1),
            })

        # Quota info
        if daily_response.property_quota:
            pq = daily_response.property_quota
            result["quota_tokens_used"] = {
                "daily_consumed": pq.tokens_per_day.consumed if pq.tokens_per_day else None,
                "daily_remaining": pq.tokens_per_day.remaining if pq.tokens_per_day else None,
                "hourly_consumed": pq.tokens_per_hour.consumed if pq.tokens_per_hour else None,
                "hourly_remaining": pq.tokens_per_hour.remaining if pq.tokens_per_hour else None,
            }

    except Exception as e:
        error_str = str(e)
        status = _api_status(e)
        if status == 403 or "PERMISSION_DENIED" in error_str:
            result["error"] = (
                f"Permission denied for property '{property_id}'. "
                "Add the service account email as Viewer in "
                "GA4 Admin > Property Access Management."
            )
        elif status == 404 or "NOT_FOUND" in error_str:
            result["error"] = (
                f"Property '{property_id}' not found. "
                "Verify the numeric property ID in GA4 Admin > Property Details."
            )
        else:
            result["error"] = f"GA4 API error: {e}"
        return result

    if not result["daily_data"]:
        result["note"] = _no_rows_note(channel)

    # Users are distinct across the requested period, not additive across
    # dates. Ask GA4 to aggregate without the date dimension rather than
    # counting a returning user once for every day they visited.
    total_sessions = sum(d["sessions"] for d in result["daily_data"])
    result["totals"] = {
        "sessions": total_sessions,
        "users": None,
        "pageviews": sum(d["pageviews"] for d in result["daily_data"]),
        "avg_daily_sessions": round(total_sessions / max(1, days), 1),
    }
    try:
        totals_request = types.RunReportRequest(
            property=prop,
            metrics=[
                types.Metric(name="sessions"),
                types.Metric(name="totalUsers"),
                types.Metric(name="screenPageViews"),
            ],
            date_ranges=daily_request.date_ranges,
            dimension_filter=daily_request.dimension_filter,
            limit=1,
        )
        totals_response = client.run_report(totals_request)
        _data_warnings(result, totals_response)
        values = totals_response.rows[0].metric_values if totals_response.rows else None
        sessions, users, pageviews = (int(v.value) for v in values) if values else (0, 0, 0)
        result["totals"] = {
            "sessions": sessions,
            "users": users,
            "pageviews": pageviews,
            "avg_daily_sessions": round(sessions / max(1, days), 1),
        }
    except Exception as e:
        # Keep the daily and landing-page reports useful, but never present
        # summed daily users as a period-wide distinct count.
        result["totals_error"] = f"Error fetching period totals: {e}"

    # Top landing pages by organic sessions
    try:
        pages_request = types.RunReportRequest(
            property=prop,
            dimensions=[types.Dimension(name="landingPage")],
            metrics=[
                types.Metric(name="sessions"),
                types.Metric(name="totalUsers"),
                types.Metric(name="screenPageViews"),
                types.Metric(name="bounceRate"),
                types.Metric(name="engagementRate"),
            ],
            date_ranges=[types.DateRange(start_date=start_date, end_date=end_date)],
            dimension_filter=_channel_filter(channel),
            order_bys=[
                types.OrderBy(
                    metric=types.OrderBy.MetricOrderBy(metric_name="sessions"),
                    desc=True,
                )
            ],
            limit=limit,
        )

        pages_response = client.run_report(pages_request)
        _data_warnings(result, pages_response)

        for row in pages_response.rows:
            result["top_pages"].append({
                "landing_page": row.dimension_values[0].value,
                "sessions": int(row.metric_values[0].value),
                "users": int(row.metric_values[1].value),
                "pageviews": int(row.metric_values[2].value),
                "bounce_rate": round(float(row.metric_values[3].value) * 100, 1),
                "engagement_rate": round(float(row.metric_values[4].value) * 100, 1),
            })

    except Exception as e:
        # Non-fatal: daily data succeeded, pages failed
        result["pages_error"] = f"Error fetching top pages: {e}"

    return result


def top_pages_report(
    property_id: str,
    days: int = 28,
    limit: int = 50,
    channel: str = ORGANIC_CHANNEL,
) -> dict:
    """
    Get the top landing pages of one channel from GA4 (default: organic).

    Args:
        property_id: GA4 property ID.
        days: Number of days.
        limit: Max pages to return.
        channel: Default channel group, exact name.

    Returns:
        Dictionary with top pages ranked by sessions of that channel.
        total_organic_sessions is present only for Organic Search.
    """
    report = organic_traffic_report(property_id, days, limit, channel)
    organic = channel == ORGANIC_CHANNEL
    total = report.get("totals", {}).get("sessions", 0)
    # Slim it down to just pages
    result = {
        "property": property_id,
        "report": "top_organic_pages" if organic else "top_channel_pages",
        "channel": channel,
        "date_range": report.get("date_range"),
        "pages": report.get("top_pages", []),
        "total_sessions": total,
        **({"total_organic_sessions": total} if organic else {}),
        "quota_tokens_used": report.get("quota_tokens_used"),
        "warnings": report.get("warnings", []),
        "error": report.get("error") or report.get("pages_error"),
    }
    if report.get("totals_error"):
        result["totals_error"] = report["totals_error"]
    if report.get("note"):
        result["note"] = report["note"]
    return result


def device_breakdown(
    property_id: str,
    days: int = 28,
    channel: str = ORGANIC_CHANNEL,
) -> dict:
    """
    Sessions of one channel broken down by device category.

    Args:
        property_id: GA4 property ID.
        days: Number of days.
        channel: Default channel group, exact name (default: Organic Search).

    Returns:
        Dictionary with device breakdown data.
    """
    result = {"property": property_id, "report": "device_breakdown", "channel": channel, "devices": [],
              "warnings": [], "error": None}

    client = _build_ga4_client()
    if not client:
        result["error"] = "Could not build GA4 client."
        return result

    types = _report_types()
    prop = _resolve_property(property_id)
    start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    end_date = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    result["date_range"] = {"start": start_date, "end": end_date}

    try:
        request = types.RunReportRequest(
            property=prop,
            dimensions=[types.Dimension(name="deviceCategory")],
            metrics=[
                types.Metric(name="sessions"),
                types.Metric(name="totalUsers"),
                types.Metric(name="bounceRate"),
                types.Metric(name="engagementRate"),
            ],
            date_ranges=[types.DateRange(start_date=start_date, end_date=end_date)],
            dimension_filter=_channel_filter(channel),
            order_bys=[types.OrderBy(metric=types.OrderBy.MetricOrderBy(metric_name="sessions"), desc=True)],
        )
        response = client.run_report(request)
        _data_warnings(result, response)
        for row in response.rows:
            result["devices"].append({
                "category": row.dimension_values[0].value,
                "sessions": int(row.metric_values[0].value),
                "users": int(row.metric_values[1].value),
                "bounce_rate": round(float(row.metric_values[2].value) * 100, 1),
                "engagement_rate": round(float(row.metric_values[3].value) * 100, 1),
            })
    except Exception as e:
        result["error"] = f"GA4 device breakdown error: {e}"
    if not result["devices"] and not result["error"]:
        result["note"] = _no_rows_note(channel)

    return result


def country_breakdown(
    property_id: str,
    days: int = 28,
    limit: int = 20,
    channel: str = ORGANIC_CHANNEL,
) -> dict:
    """
    Sessions of one channel broken down by country.

    Args:
        property_id: GA4 property ID.
        days: Number of days.
        limit: Max countries to return.
        channel: Default channel group, exact name (default: Organic Search).

    Returns:
        Dictionary with country breakdown data.
    """
    result = {"property": property_id, "report": "country_breakdown", "channel": channel, "countries": [],
              "warnings": [], "error": None}

    client = _build_ga4_client()
    if not client:
        result["error"] = "Could not build GA4 client."
        return result

    types = _report_types()
    prop = _resolve_property(property_id)
    start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    end_date = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    result["date_range"] = {"start": start_date, "end": end_date}

    try:
        request = types.RunReportRequest(
            property=prop,
            dimensions=[types.Dimension(name="country")],
            metrics=[
                types.Metric(name="sessions"),
                types.Metric(name="totalUsers"),
            ],
            date_ranges=[types.DateRange(start_date=start_date, end_date=end_date)],
            dimension_filter=_channel_filter(channel),
            order_bys=[types.OrderBy(metric=types.OrderBy.MetricOrderBy(metric_name="sessions"), desc=True)],
            limit=limit,
        )
        response = client.run_report(request)
        _data_warnings(result, response)
        for row in response.rows:
            result["countries"].append({
                "country": row.dimension_values[0].value,
                "sessions": int(row.metric_values[0].value),
                "users": int(row.metric_values[1].value),
            })
    except Exception as e:
        result["error"] = f"GA4 country breakdown error: {e}"
    if not result["countries"] and not result["error"]:
        result["note"] = _no_rows_note(channel)

    return result


def main():
    parser = argparse.ArgumentParser(
        description="GA4 Data API - organic traffic reporting, or another channel with --channel"
    )
    property_group = parser.add_mutually_exclusive_group()
    property_group.add_argument(
        "--property", "-p",
        help="GA4 property ID (numeric, e.g., 123456789). Without --property or --domain the config default is used, unless a sites mapping is configured.",
    )
    property_group.add_argument(
        "--domain",
        help="Audited site domain/URL; resolves its sites entry and refuses another site's default.",
    )
    parser.add_argument("--days", "-d", type=int, default=28, help="Number of days (default: 28)")
    parser.add_argument(
        "--report", "-r",
        choices=["organic", "top-pages", "device", "country"],
        default="organic",
        help="Report type (default: organic)",
    )
    parser.add_argument(
        "--channel",
        default=ORGANIC_CHANNEL,
        help='GA4 default channel group, exact name, for example "AI Assistant" (default: "Organic Search")',
    )
    parser.add_argument("--limit", type=int, default=50, help="Max rows (default: 50)")
    parser.add_argument("--json", "-j", action="store_true", help="Output as JSON")

    args = parser.parse_args()

    # Resolve property. An empty flag value (an unset shell variable, say) must
    # not fall through to the global default and report another site's data.
    for flag, value in (("--property", args.property), ("--domain", args.domain), ("--channel", args.channel)):
        if value is not None and not value.strip():
            print(f"Error: {flag} was given an empty value.", file=sys.stderr)
            sys.exit(1)
    prop = args.property
    if prop is None:
        config = load_config()
        if args.domain is not None:
            try:
                prop = resolve_site_property(config, "ga4", args.domain)
            except ValueError as error:
                print(f"Error: {error}", file=sys.stderr)
                sys.exit(1)
        elif config.get("sites"):
            print(
                "Error: A sites mapping is configured, so the default GA4 property is "
                "not assumed. Pass --domain <audited-domain> or --property <id>.",
                file=sys.stderr,
            )
            sys.exit(1)
        else:
            prop = config.get("ga4_property_id") or ""
        # Strip 'properties/' prefix if present for consistency
        if prop and prop.startswith("properties/"):
            prop = prop[len("properties/"):]
        if prop and args.domain is None:
            print(
                f"Note: no --domain or --property given; using the default GA4 "
                f"property {prop} from config. Pass --domain <audited-domain> to "
                "bind the report to the audited site.",
                file=sys.stderr,
            )
    if not prop:
        print(
            "Error: No GA4 property specified. Use --property or set ga4_property_id in config.",
            file=sys.stderr,
        )
        sys.exit(1)

    if args.report == "top-pages":
        result = top_pages_report(prop, args.days, args.limit, args.channel)
    elif args.report == "device":
        result = device_breakdown(prop, args.days, args.channel)
    elif args.report == "country":
        result = country_breakdown(prop, args.days, args.limit, args.channel)
    else:
        result = organic_traffic_report(prop, args.days, args.limit, args.channel)

    if result.get("error"):
        print(f"Error: {result['error']}", file=sys.stderr)
        if not args.json:
            sys.exit(1)

    if result.get("totals_error"):
        print(f"Warning: {result['totals_error']}", file=sys.stderr)
    for warning in result.get("warnings", []):
        print(f"Warning: {warning}", file=sys.stderr)
    if result.get("note"):
        print(f"Note: {result['note']}", file=sys.stderr)
    # Text output: "Organic" for the default channel, else the channel name.
    title = "Organic" if args.channel == ORGANIC_CHANNEL else args.channel

    if args.json:
        print(json.dumps(result, indent=2, default=str))
    else:
        if args.report == "top-pages":
            print(f"=== Top {title} Landing Pages ===")
            print(f"Property: {prop} | Period: {result.get('date_range', {}).get('start')} to {result.get('date_range', {}).get('end')}")
            print(f"Total {title.lower() if title == 'Organic' else title} sessions: {result.get('total_sessions', 0):,}")
            print()
            for i, page in enumerate(result.get("pages", [])[:20], 1):
                print(f"  {i:2d}. {page['landing_page']}")
                print(f"      Sessions: {page['sessions']:,} | Users: {page['users']:,} | Bounce: {page['bounce_rate']}%")
        elif args.report in {"device", "country"}:
            is_device = args.report == "device"
            print(f"=== {title} Traffic by {'Device' if is_device else 'Country'} ===")
            print(f"Property: {prop}")
            dr = result.get("date_range", {})
            print(f"Period: {dr.get('start')} to {dr.get('end')}")
            rows = result.get("devices" if is_device else "countries", [])
            if not rows:
                print(f"\nNo {title.lower() if title == 'Organic' else title} traffic data for this period.")
            for row in rows:
                label = row["category" if is_device else "country"]
                print(f"\n  {label}: {row['sessions']:,} sessions | {row['users']:,} users")
                if is_device:
                    print(f"    Bounce: {row['bounce_rate']}% | Engagement: {row['engagement_rate']}%")
        else:
            totals = result.get("totals", {})
            print(f"=== GA4 {title} Traffic Report ===")
            print(f"Property: {prop}")
            dr = result.get("date_range", {})
            print(f"Period: {dr.get('start')} to {dr.get('end')}")
            users = totals.get("users")
            users_text = f"{users:,}" if users is not None else "unavailable"
            print(f"\nSessions: {totals.get('sessions', 0):,} | Users: {users_text} | Pageviews: {totals.get('pageviews', 0):,}")
            print(f"Avg Daily Sessions: {totals.get('avg_daily_sessions', 0):,.0f}")

            quota = result.get("quota_tokens_used")
            if quota and quota.get("daily_remaining") is not None:
                print(f"\nQuota: {quota['daily_consumed']} tokens used / {quota['daily_remaining']} remaining (daily)")

            pages = result.get("top_pages", [])
            if pages:
                print(f"\nTop {min(10, len(pages))} {title} Landing Pages:")
                for i, page in enumerate(pages[:10], 1):
                    print(f"  {i:2d}. {page['landing_page']} ({page['sessions']:,} sessions)")


if __name__ == "__main__":
    main()
