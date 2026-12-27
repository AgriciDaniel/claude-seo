#!/usr/bin/env python3
"""
Google Indexing API v3 - notify Google of URL updates and removals.

Publishes URL_UPDATED or URL_DELETED notifications. Supports single URL
and batch mode (up to 200 URLs/day). Includes quota tracking.

IMPORTANT: The Indexing API is restricted to pages with JobPosting or
BroadcastEvent embedded in a VideoObject. Do not submit ordinary URLs.
URL_UPDATED is not an indexing guarantee; abuse can revoke access. Use
URL Inspection or sitemaps for ordinary URLs.

A notification is public and cannot be taken back. The script checks the input
and the sign-in, makes one plan for the whole list and stops (exit 3). It sends
only after a person approved that plan (scripts/approval_gate.py). `--status`
only reads and needs no approval.

Usage:
    python indexing_notify.py https://example.com/jobs/123
    python indexing_notify.py https://example.com/jobs/123 --action URL_DELETED
    python indexing_notify.py --batch urls.txt
    python indexing_notify.py --status https://example.com/jobs/123

Exit codes: 0 done, 1 when the sign-in or at least one URL failed, 3 when the
plan waits for approval, 4 when an approval does not fit the request.
"""

import argparse
import json
import re
import sys
import time

try:
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
except ImportError:
    print(
        "Error: google-api-python-client required. "
        "Install with: pip install google-api-python-client",
        file=sys.stderr,
    )
    sys.exit(1)

try:
    from google_auth import (
        INDEXING_AUTH_COMMAND,
        get_oauth_credentials,
        indexing_scope_error,
        validate_url,
    )
except ImportError:
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from google_auth import (
        INDEXING_AUTH_COMMAND,
        get_oauth_credentials,
        indexing_scope_error,
        validate_url,
    )

import approval_gate

INDEXING_SCOPES = ["https://www.googleapis.com/auth/indexing"]
DAILY_QUOTA = 200

SCOPE_WARNING = (
    "NOTE: The Indexing API is for JobPosting and BroadcastEvent embedded "
    "in a VideoObject only. Do not submit ordinary URLs. URL_UPDATED is not "
    "an indexing guarantee; abuse can revoke access. Use URL Inspection or "
    "sitemaps for ordinary URLs."
)


# How Google words a 403 caused by a token without the needed scope.
_SCOPE_403_MARKERS = (
    "access_token_scope_insufficient",
    "insufficient authentication scopes",
    "insufficientpermissions",
)


def _http_status(error: Exception) -> int | None:
    if isinstance(error, HttpError):
        return error.resp.status
    # Some callers wrap permission and metadata errors in RuntimeError.
    # Accept only a leading HttpError status. Quota stops require a real 429.
    if isinstance(error, RuntimeError):
        match = re.match(r"<?HttpError (403|404) ", str(error))
        if match:
            return int(match[1])
    return None


def _is_missing_scope_error(error_str: str) -> bool:
    """True when an API error says the token lacks the scope, as opposed to
    the account lacking Owner access to the property."""
    lowered = error_str.lower()
    return any(marker in lowered for marker in _SCOPE_403_MARKERS)


def _missing_scope_message() -> str:
    return (
        "The Google credentials in use were not granted the Indexing API scope "
        f"({INDEXING_SCOPES[0]}). With the OAuth sign-in, grant it with:\n"
        f"  {INDEXING_AUTH_COMMAND}\n"
        "With a gcloud sign-in, add that scope to --scopes when you run "
        "gcloud auth application-default login."
    )


def _build_indexing_service():
    """Build the Indexing API v3 service."""
    credentials = get_oauth_credentials(INDEXING_SCOPES)
    if not credentials:
        return None
    try:
        return build("indexing", "v3", credentials=credentials)
    except Exception as e:
        print(f"Error building Indexing service: {e}", file=sys.stderr)
        return None


def _connect() -> tuple[object, dict]:
    """Return (service, {}) or (None, error fields)."""
    scope_error = indexing_scope_error()
    if scope_error:
        return None, {"error_code": "missing_indexing_scope", "error": scope_error}
    service = _build_indexing_service()
    if not service:
        return None, {"error": (
            "Could not build Indexing service. Ensure the service account has "
            "'https://www.googleapis.com/auth/indexing' scope and is added as "
            "Owner in Google Search Console for the target domain."
        )}
    return service, {}


def _approve(urls: list, action: str, plan_id: str | None) -> None:
    """Return only when a person approved exactly this list and action."""
    what = "were removed" if action == "URL_DELETED" else "were added or updated"
    approval_gate.gate_or_exit(
        plan_id,
        app="claude-seo",
        action=f"tell Google through the Indexing API that {len(urls)} URLs {what} ({action})",
        target="indexing.googleapis.com",
        items=len(urls),
        max_cost_usd="0",
        details=[
            "this is public and cannot be taken back",
            "only for pages with JobPosting, or BroadcastEvent in a VideoObject",
            *urls,
        ],
        params={"action": action},
        inputs={"requests": json.dumps([{"url": u, "type": action} for u in urls])},
    )


def notify_url(
    url: str,
    action: str = "URL_UPDATED",
    plan_id: str | None = None,
) -> dict:
    """
    Publish a single URL notification to the Indexing API, after approval.

    Args:
        url: The URL to notify about.
        action: 'URL_UPDATED' or 'URL_DELETED'.
        plan_id: An approved plan. Without it this only makes a plan, prints
            it and exits with code 3.

    Returns:
        Dictionary with notification result.
    """
    if not validate_url(url):
        return _result(url, action, error=URL_REJECTED)
    service, problem = _connect()
    if problem:
        return _result(url, action, **problem)
    _approve([url], action, plan_id)
    return _publish(service, url, action)


URL_REJECTED = "URL rejected: only public http/https URLs are accepted (SSRF protection)"


def _result(url: str, action: str, **fields) -> dict:
    return {"url": url, "action": action, "notify_time": None, "error": None, **fields}


def _publish(service, url: str, action: str) -> dict:
    """Send one notification that was approved already."""
    result = _result(url, action)
    body = {
        "url": url,
        "type": action,
    }

    try:
        response = service.urlNotifications().publish(body=body).execute()
        metadata = response.get("urlNotificationMetadata", {})
        notification_field = "latestRemove" if action == "URL_DELETED" else "latestUpdate"
        latest = metadata.get(notification_field, {})
        result["notify_time"] = latest.get("notifyTime")
    except Exception as e:
        status = _http_status(e)
        error_str = str(e)
        if _is_missing_scope_error(error_str):
            result["error_code"] = "missing_indexing_scope"
            result["error"] = _missing_scope_message()
        elif status == 403:
            result["error"] = (
                "Permission denied. The service account must be added as an "
                "Owner in Google Search Console for this domain. "
                "Also ensure the Indexing API is enabled in your GCP project."
            )
        elif status == 429:
            result["error_code"] = "quota_exceeded"
            result["error"] = (
                f"Quota exceeded. Daily limit: {DAILY_QUOTA} publish requests. "
                "Check your quota in the Google API Console "
                "(https://console.cloud.google.com/apis/api/indexing.googleapis.com/quotas); "
                "see https://developers.google.com/search/apis/indexing-api/v3/quota-pricing"
            )
        elif status == 400:
            result["error"] = f"Invalid URL or request: {e}"
        else:
            result["error"] = f"Indexing API error: {e}"

    return result


def get_notification_metadata(url: str) -> dict:
    """
    Get the latest notification metadata for a URL.

    Args:
        url: The URL to check.

    Returns:
        Dictionary with latest update and remove timestamps.
    """
    result = {
        "url": url,
        "latest_update": None,
        "latest_remove": None,
        "error": None,
    }

    if not validate_url(url):
        result["error"] = "URL rejected: only public http/https URLs are accepted (SSRF protection)"
        return result

    scope_error = indexing_scope_error()
    if scope_error:
        result["error_code"] = "missing_indexing_scope"
        result["error"] = scope_error
        return result

    service = _build_indexing_service()
    if not service:
        result["error"] = "Could not build Indexing service."
        return result

    try:
        response = service.urlNotifications().getMetadata(url=url).execute()
        update = response.get("latestUpdate", {})
        remove = response.get("latestRemove", {})

        if update:
            result["latest_update"] = {
                "url": update.get("url"),
                "type": update.get("type"),
                "notify_time": update.get("notifyTime"),
            }
        if remove:
            result["latest_remove"] = {
                "url": remove.get("url"),
                "type": remove.get("type"),
                "notify_time": remove.get("notifyTime"),
            }
    except Exception as e:
        if _is_missing_scope_error(str(e)):
            result["error_code"] = "missing_indexing_scope"
            result["error"] = _missing_scope_message()
        elif _http_status(e) == 404:
            result["error_code"] = "no_notification"
            result["error"] = "No notification metadata found for this URL."
        else:
            result["error"] = f"Error fetching metadata: {e}"

    return result


def batch_notify(
    urls: list,
    action: str = "URL_UPDATED",
    delay: float = 0.5,
    plan_id: str | None = None,
) -> dict:
    """
    Batch notify multiple URLs with quota awareness, after one approval for all.

    Args:
        urls: List of URLs.
        action: 'URL_UPDATED' or 'URL_DELETED'.
        delay: Seconds between requests.
        plan_id: An approved plan, see notify_url.

    Returns:
        Dictionary with results and quota usage.
    """
    urls = [url.strip() for url in urls if url.strip()]
    result = {
        "action": action,
        "total": len(urls),
        "results": [],
        "summary": {"success": 0, "error": 0},
        "quota_warning": None,
        "error": None,
    }

    if len(urls) > DAILY_QUOTA:
        result["quota_warning"] = (
            f"Batch size ({len(urls)}) exceeds daily quota ({DAILY_QUOTA}). "
            f"Only the first {DAILY_QUOTA} URLs will be submitted."
        )
        urls = urls[:DAILY_QUOTA]
    elif len(urls) > 50:
        result["quota_warning"] = (
            f"Submitting {len(urls)} URLs will use {len(urls)}/{DAILY_QUOTA} "
            f"of your daily quota."
        )

    rejected = [url for url in urls if not validate_url(url)]
    service = None
    if not urls:
        result["error"] = "The list has no URLs."
    elif rejected:
        result["results"] = [_result(url, action, error=URL_REJECTED) for url in rejected]
        result["error"] = f"{len(rejected)} URLs were rejected, so nothing was sent. First: {rejected[0]}"
    else:
        service, problem = _connect()
        if problem:
            result["results"] = [_result(urls[0], action, **problem)]
            result["error"] = problem["error"]
    result["summary"]["error"] = len(result["results"])
    if result["error"]:
        result["estimated_remaining_quota"] = DAILY_QUOTA
        return result
    if result["quota_warning"]:
        print(f"Note: {result['quota_warning']}", file=sys.stderr)
    _approve(urls, action, plan_id)

    for i, url in enumerate(urls):
        print(f"Notifying [{i + 1}/{len(urls)}]: {url}", file=sys.stderr)

        notification = _publish(service, url, action)
        result["results"].append(notification)

        if notification.get("error"):
            result["summary"]["error"] += 1
            # Stop on quota errors
            if notification.get("error_code") == "quota_exceeded":
                result["error"] = "Stopped: daily quota exceeded."
                break
            # No point repeating a request the credentials cannot make.
            if notification.get("error_code") == "missing_indexing_scope":
                result["error"] = notification["error"]
                break
        else:
            result["summary"]["success"] += 1

        if i < len(urls) - 1:
            time.sleep(delay)

    remaining = DAILY_QUOTA - result["summary"]["success"]
    result["estimated_remaining_quota"] = max(0, remaining)

    return result


def main():
    parser = argparse.ArgumentParser(
        description="Google Indexing API v3 - URL notification helper"
    )
    parser.add_argument("url", nargs="?", help="URL to notify")
    parser.add_argument(
        "--action", "-a",
        choices=["URL_UPDATED", "URL_DELETED"],
        default="URL_UPDATED",
        help="Notification type (default: URL_UPDATED)",
    )
    parser.add_argument("--batch", "-b", help="File with URLs (one per line)")
    parser.add_argument("--status", help="Check notification status for a URL")
    parser.add_argument(
        "--delay",
        type=float,
        default=0.5,
        help="Delay between batch requests in seconds (default: 0.5)",
    )
    parser.add_argument("--json", "-j", action="store_true", help="Output as JSON")
    approval_gate.add_plan_argument(parser)

    args = parser.parse_args()

    if args.status:
        result = get_notification_metadata(args.status)
    elif args.batch:
        print(SCOPE_WARNING, file=sys.stderr)
        try:
            with open(args.batch, "r", encoding="utf-8-sig") as f:
                urls = [line.strip() for line in f if line.strip()]
        except (OSError, UnicodeDecodeError) as e:
            print(f"Error: cannot read {args.batch} as UTF-8 text: {e}", file=sys.stderr)
            sys.exit(1)
        result = batch_notify(urls, args.action, delay=args.delay, plan_id=args.plan)
    elif args.url:
        print(SCOPE_WARNING, file=sys.stderr)
        result = notify_url(args.url, args.action, plan_id=args.plan)
    else:
        parser.print_help()
        sys.exit(1)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result.get("error"):
            print(f"Error: {result['error']}", file=sys.stderr)

        if args.status:
            print(f"=== Notification Status: {args.status} ===")
            update = result.get("latest_update")
            remove = result.get("latest_remove")
            if update:
                print(f"  Latest Update: {update.get('notify_time')} ({update.get('type')})")
            if remove:
                print(f"  Latest Remove: {remove.get('notify_time')} ({remove.get('type')})")
            if not update and not remove and not result.get("error"):
                print("  No notifications found.")
        elif args.batch:
            summary = result.get("summary", {})
            print("=== Batch Indexing Notification ===")
            print(f"Action: {args.action}")
            print(f"Total: {result.get('total', 0)} | Success: {summary.get('success', 0)} | Errors: {summary.get('error', 0)}")
            print(f"Estimated remaining daily quota: {result.get('estimated_remaining_quota', '?')}")
            if result.get("quota_warning"):
                print(f"Warning: {result['quota_warning']}")
        else:
            if result.get("notify_time"):
                print(f"Notified: {result['url']} ({result['action']}) at {result['notify_time']}")
            elif not result.get("error"):
                print(f"Notification sent for: {result['url']} ({result['action']})")

    # "Google was never told about this URL" is an answer to --status, not a failure.
    failed = result.get("error") and result.get("error_code") != "no_notification"
    if failed or result.get("summary", {}).get("error"):
        sys.exit(1)


if __name__ == "__main__":
    main()
