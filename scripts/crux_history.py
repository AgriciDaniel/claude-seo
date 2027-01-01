#!/usr/bin/env python3
"""
CrUX History API for Core Web Vitals trends over time.

Fetches weekly data points from the Chrome UX Report History API (25 by
default, up to 40 with --weeks) and identifies improving, stable, or degrading trends per metric.

Usage:
    python crux_history.py https://example.com
    python crux_history.py https://example.com --form-factor PHONE --json
    python crux_history.py https://example.com --origin
    python crux_history.py https://example.com --weeks 40
"""

import argparse
import json
import math
import sys
from typing import Optional
from urllib.parse import urlparse

try:
    import requests
except ImportError:
    print("Error: requests library required. Install with: pip install requests")
    sys.exit(1)

try:
    from google_auth import (
        get_api_key,
        google_api_key_headers,
        redact_google_api_key,
        validate_url,
    )
except ImportError:
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from google_auth import (
        get_api_key,
        google_api_key_headers,
        redact_google_api_key,
        validate_url,
    )

CRUX_HISTORY_ENDPOINT = "https://chromeuxreport.googleapis.com/v1/records:queryHistoryRecord"

CWV_THRESHOLDS = {
    "largest_contentful_paint": {"good": 2500, "poor": 4000, "label": "LCP", "unit": "ms"},
    "interaction_to_next_paint": {"good": 200, "poor": 500, "label": "INP", "unit": "ms"},
    "cumulative_layout_shift": {"good": 0.1, "poor": 0.25, "label": "CLS", "unit": ""},
    "first_contentful_paint": {"good": 1800, "poor": 3000, "label": "FCP", "unit": "ms"},
    "experimental_time_to_first_byte": {"good": 800, "poor": 1800, "label": "TTFB", "unit": "ms"},
}

# Experimental: hard and soft navigations together (single-page apps). Reported
# under their own keys, because they are not the Core Web Vitals. See
# skills/seo/references/cwv-thresholds.md.
SOFT_NAVIGATION_METRICS = {
    f"experimental_{name}_with_softnavs": {
        **CWV_THRESHOLDS[name],
        "label": f"{CWV_THRESHOLDS[name]['label']} with soft navigations (experimental)",
    }
    for name in (
        "largest_contentful_paint", "interaction_to_next_paint",
        "cumulative_layout_shift", "first_contentful_paint",
    )
}
MAX_WEEKS = 40


def query_history(
    url_or_origin: str,
    api_key: str,
    form_factor: Optional[str] = None,
    weeks: Optional[int] = None,
) -> dict:
    """
    Query CrUX History API for weekly CWV trends.

    Args:
        url_or_origin: Full URL or origin.
        api_key: Google API key.
        form_factor: DESKTOP, PHONE, or TABLET. None for all.
        weeks: Weekly periods to ask for (1-40). None uses the API default, 25.

    Returns:
        Dictionary with metrics timeseries, collection periods, and trend analysis.
        The experimental soft navigation metrics are kept apart in
        soft_navigation_metrics and soft_navigation_trends.
    """
    result = {
        "target": url_or_origin,
        "form_factor": form_factor or "ALL",
        "metrics": {},
        "collection_periods": [],
        "trends": {},
        "soft_navigation_metrics": {},
        "soft_navigation_trends": {},
        "error": None,
    }

    if weeks is not None and not 1 <= weeks <= MAX_WEEKS:
        result["error"] = f"weeks must be between 1 and {MAX_WEEKS}"
        return result

    if not validate_url(url_or_origin):
        result["error"] = "Invalid URL. Only http/https URLs to public hosts are accepted."
        return result

    parsed = urlparse(url_or_origin)
    is_origin = parsed.path in ("", "/") and not parsed.query

    body = {}
    if is_origin:
        body["origin"] = f"{parsed.scheme}://{parsed.netloc}"
    else:
        body["url"] = url_or_origin

    if form_factor:
        body["formFactor"] = form_factor.upper()
    if weeks is not None:
        body["collectionPeriodCount"] = weeks

    try:
        resp = requests.post(
            CRUX_HISTORY_ENDPOINT,
            headers=google_api_key_headers(api_key),
            json=body,
            timeout=30,
        )

        if resp.status_code == 404:
            target_type = "origin" if is_origin else "URL"
            result["error"] = (
                f"No CrUX history data for this {target_type}. "
                "Insufficient Chrome traffic volume for eligibility."
            )
            return result

        if resp.status_code == 429:
            result["error"] = "CrUX API rate limit exceeded (150 QPM shared). Wait and retry."
            return result

        resp.raise_for_status()
        data = resp.json()
    except requests.exceptions.RequestException as e:
        result["error"] = f"CrUX History API request failed: {redact_google_api_key(e)}"
        return result

    record = data.get("record", {})

    # Collection periods
    periods = record.get("collectionPeriods", [])
    for period in periods:
        first = period.get("firstDate", {})
        last = period.get("lastDate", {})
        result["collection_periods"].append({
            "first": f"{first.get('year')}-{first.get('month', 0):02d}-{first.get('day', 0):02d}",
            "last": f"{last.get('year')}-{last.get('month', 0):02d}-{last.get('day', 0):02d}",
        })

    # Metrics timeseries
    for metric_name, metric_data in record.get("metrics", {}).items():
        if metric_name in CWV_THRESHOLDS:
            thresholds, target = CWV_THRESHOLDS[metric_name], result["metrics"]
        elif metric_name in SOFT_NAVIGATION_METRICS:
            thresholds = SOFT_NAVIGATION_METRICS[metric_name]
            target = result["soft_navigation_metrics"]
        else:
            continue
        p75s_data = metric_data.get("percentilesTimeseries", {})
        p75s_raw = p75s_data.get("p75s", [])

        # Parse p75 values (CLS is string-encoded)
        p75s = []
        for val in p75s_raw:
            try:
                # float(False) is 0.0, but a boolean is no measurement.
                value = math.nan if isinstance(val, bool) else float(val)
                if not math.isfinite(value):
                    value = None
                elif "cumulative_layout_shift" not in metric_name and value.is_integer():
                    value = int(value)
            except (ValueError, TypeError, OverflowError):
                value = None
            p75s.append(value)

        # Distributions timeseries
        histogram_ts = metric_data.get("histogramTimeseries", [])
        good_pcts = []
        if len(histogram_ts) >= 3:
            good_densities = histogram_ts[0].get("densities", [])
            for d in good_densities:
                if d is None or isinstance(d, bool) or str(d).lower() == "nan":
                    good_pcts.append(None)
                else:
                    try:
                        val = float(d)
                        good_pcts.append(round(val * 100, 1) if math.isfinite(val) else None)
                    except (ValueError, TypeError, OverflowError):
                        good_pcts.append(None)

        # Extract needs_improvement (bin 1) and poor (bin 2) percentages
        ni_pcts = []
        poor_pcts = []
        if len(histogram_ts) >= 3:
            for bin_idx, target_list in [(1, ni_pcts), (2, poor_pcts)]:
                bin_densities = histogram_ts[bin_idx].get("densities", [])
                for d in bin_densities:
                    if d is None or isinstance(d, bool) or str(d).lower() == "nan":
                        target_list.append(None)
                    else:
                        try:
                            val = float(d)
                            target_list.append(round(val * 100, 1) if math.isfinite(val) else None)
                        except (ValueError, TypeError, OverflowError):
                            target_list.append(None)

        target[metric_name] = {
            "label": thresholds["label"],
            "unit": thresholds["unit"],
            "p75_values": p75s,
            "good_percentages": good_pcts,
            "needs_improvement_percentages": ni_pcts,
            "poor_percentages": poor_pcts,
            "latest_p75": p75s[-1] if p75s and p75s[-1] is not None else None,
            "good_threshold": thresholds["good"],
            "poor_threshold": thresholds["poor"],
        }

    # Trend analysis
    result["trends"] = detect_trends(result["metrics"])
    result["soft_navigation_trends"] = detect_trends(result["soft_navigation_metrics"])

    return result


# Trend windows: calendar weeks per window and the values each one needs.
TREND_WINDOW_WEEKS = 4
TREND_WINDOW_MIN_VALUES = 3


def detect_trends(metrics: dict) -> dict:
    """
    Analyze p75 timeseries to detect trends.

    Compares the average of the last 4 calendar weeks to the average of the
    first 4 calendar weeks that follow any leading weeks without data (a page
    or origin that became CrUX-eligible partway through the window). Each
    window needs at least 3 values and is averaged over the values present.
    The windows must not overlap, so fewer than 8 calendar weeks after the
    trim, or a window with 2 or more missing weeks, is insufficient_data.

    Returns:
        Dictionary mapping metric names to trend info:
        direction (improving/stable/degrading), change_pct, latest, earliest.
        change_pct is None for an increase from zero, where a percentage is undefined.
    """
    trends = {}

    for metric_name, data in metrics.items():
        p75s = data.get("p75_values", [])
        valid = [v for v in p75s if v is not None]

        # Keep the calendar positions. Dropping every missing week first can
        # label old measurements as the latest four-week window. Only the
        # leading gap is trimmed: the series starts at the first week with data.
        start = next((i for i, v in enumerate(p75s) if v is not None), len(p75s))
        series = p75s[start:]
        first_4 = [v for v in series[:TREND_WINDOW_WEEKS] if v is not None]
        last_4 = [v for v in series[-TREND_WINDOW_WEEKS:] if v is not None]
        if (
            len(series) < 2 * TREND_WINDOW_WEEKS
            or len(first_4) < TREND_WINDOW_MIN_VALUES
            or len(last_4) < TREND_WINDOW_MIN_VALUES
        ):
            trends[metric_name] = {
                "direction": "insufficient_data",
                "label": data.get("label", metric_name),
            }
            continue

        avg_first = sum(first_4) / len(first_4)
        avg_last = sum(last_4) / len(last_4)

        if avg_first == 0:
            change_pct = 0 if avg_last == 0 else None
        else:
            change_pct = ((avg_last - avg_first) / avg_first) * 100

        # For CWV, lower is better (except CLS where lower is also better)
        # So a negative change_pct means improvement
        if change_pct is None:
            direction = "degrading"
        elif abs(change_pct) < 5:
            direction = "stable"
        elif change_pct < 0:
            direction = "improving"
        else:
            direction = "degrading"

        trends[metric_name] = {
            "direction": direction,
            "change_pct": round(change_pct, 1) if change_pct is not None else None,
            "earliest_avg": round(avg_first, 3) if data.get("unit") == "" else round(avg_first),
            "latest_avg": round(avg_last, 3) if data.get("unit") == "" else round(avg_last),
            "label": data.get("label", metric_name),
            "data_points": len(valid),
        }

    return trends


def main():
    parser = argparse.ArgumentParser(
        description="CrUX History API - Core Web Vitals trends over time"
    )
    parser.add_argument("url", help="URL or origin to analyze")
    parser.add_argument(
        "--form-factor",
        choices=["PHONE", "DESKTOP", "TABLET"],
        help="Filter by form factor",
    )
    parser.add_argument(
        "--api-key",
        help="Google API key (deprecated on argv; use GOOGLE_API_KEY or --api-key-stdin)",
    )
    parser.add_argument(
        "--api-key-stdin",
        action="store_true",
        help="Read Google API key from stdin",
    )
    parser.add_argument(
        "--origin",
        action="store_true",
        help="Force origin-level query (strip path/query)",
    )
    parser.add_argument(
        "--weeks",
        type=int,
        choices=range(1, MAX_WEEKS + 1),
        metavar=f"1-{MAX_WEEKS}",
        help=f"Weekly periods to fetch, 1 to {MAX_WEEKS} (default: 25). Trends compare the first and last 4 weeks of this window",
    )
    parser.add_argument(
        "--json", "-j",
        action="store_true",
        help="Output as JSON",
    )

    args = parser.parse_args()

    cli_key = None
    if args.api_key:
        print(
            "Warning: --api-key on the command line is deprecated (visible in process listings); "
            "use GOOGLE_API_KEY or --api-key-stdin instead.",
            file=sys.stderr,
        )
        cli_key = args.api_key
    elif args.api_key_stdin:
        cli_key = sys.stdin.read().strip() or None

    api_key = cli_key or get_api_key()
    if not api_key:
        print("Error: API key required. Use --api-key or configure GOOGLE_API_KEY.", file=sys.stderr)
        sys.exit(1)

    target = args.url
    if args.origin:
        parsed = urlparse(target)
        target = f"{parsed.scheme}://{parsed.netloc}"

    result = query_history(target, api_key, form_factor=args.form_factor, weeks=args.weeks)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result.get("error"):
            print(f"Error: {result['error']}", file=sys.stderr)
            sys.exit(1)

        print(f"=== CrUX History ({result.get('form_factor', 'ALL')}) ===")
        print(f"Target: {result.get('target')}")

        periods = result.get("collection_periods", [])
        if periods:
            print(f"Range: {periods[0]['first']} to {periods[-1]['last']} ({len(periods)} weeks)")

        print("\nTrend Analysis:")
        trends = {**result.get("trends", {}), **result.get("soft_navigation_trends", {})}
        for name, trend in trends.items():
            label = trend.get("label", name)
            direction = trend.get("direction", "?")
            if direction == "insufficient_data":
                print(f"  {label}: Insufficient data")
                continue

            arrow = {"improving": "IMPROVING", "stable": "STABLE", "degrading": "DEGRADING"}.get(direction, "?")
            change = trend.get("change_pct", 0)
            earliest = trend.get("earliest_avg")
            latest = trend.get("latest_avg")
            change_text = f"{change:+.1f}%" if change is not None else "n/a: zero baseline"
            print(f"  {label}: {arrow} ({change_text}) | {earliest} -> {latest}")


if __name__ == "__main__":
    main()
