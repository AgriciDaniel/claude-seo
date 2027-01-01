#!/usr/bin/env python3
"""
IndexNow submitter.

POSTs a list of URLs to the IndexNow open API. The seven engines in ENGINES
below consume the same endpoint. Google does not participate per the IndexNow FAQ, so this is specifically a non-Google
indexing signal.

Setup
=====
1. Generate a host key: 8 to 128 characters, only letters, digits and dashes.
2. Place the key in a file named ``<key>.txt`` at the root of your
   site, served at ``https://example.com/<key>.txt``; the file body
   is the key itself. IndexNow crawls this once to prove host ownership.
3. Pass the key + the key-location URL to this script (or set the
   ``INDEXNOW_KEY`` and ``INDEXNOW_KEY_LOCATION`` env vars).

Approval
========
A submission is public and cannot be taken back. The script checks the input and
the key file, makes a plan and stops (exit 3). It submits only after a person
approved that plan (scripts/approval_gate.py). ``--verify-only`` needs no approval.

Usage
=====
::

    python scripts/indexnow_submit.py \\
        --host example.com \\
        --key abcd1234… \\
        --key-location https://example.com/abcd1234.txt \\
        --urls https://example.com/new-post https://example.com/updated-page

    # Or read URLs from a file (one per line):
    python scripts/indexnow_submit.py \\
        --host example.com --key abcd1234… --key-location https://… \\
        --urls-file changed.txt

Spec: https://www.indexnow.org/documentation
FAQ: https://www.indexnow.org/faq
"""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import re
import sys
from pathlib import Path
from typing import Iterable
from urllib.parse import unquote, urlparse

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
import approval_gate  # noqa: E402
from profile_paths import profile_dir_or_exit  # noqa: E402
from url_safety import URLSafetyError, safe_requests_get, validate_url_strict  # noqa: E402

BING_CONFIG_PATH = str(profile_dir_or_exit() / "bing-webmaster.json")

# The umbrella endpoint forwards to every participating engine. Individual
# engine endpoints exist, but api.indexnow.org dispatches automatically.
# One POST covers all seven listed IndexNow participants.
INDEXNOW_ENDPOINT = "https://api.indexnow.org/indexnow"
# https://www.indexnow.org/searchengines.json, checked 2026-12-22
ENGINES = ("Amazon", "Bing", "Internet Archive", "Naver", "Seznam.cz", "Yandex", "Yep")


def load_indexnow_config() -> dict:
    """Load IndexNow settings from ~/.config/claude-seo/bing-webmaster.json if present."""
    if not os.path.exists(BING_CONFIG_PATH):
        return {}
    try:
        os.chmod(BING_CONFIG_PATH, 0o600)
    except OSError:
        pass
    try:
        with open(BING_CONFIG_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError) as exc:
        print(f"Warning: Could not read {BING_CONFIG_PATH}: {exc}", file=sys.stderr)
        return {}


def resolve_indexnow_credentials(
    cli_key: str | None = None,
    cli_key_location: str | None = None,
) -> tuple[str | None, str | None]:
    """Resolve IndexNow key and keyLocation: CLI arg > env var > bing-webmaster.json."""
    key = (cli_key or "").strip() or os.environ.get("INDEXNOW_KEY", "").strip()
    key_location = (
        (cli_key_location or "").strip()
        or os.environ.get("INDEXNOW_KEY_LOCATION", "").strip()
    )
    if not key or not key_location:
        cfg = load_indexnow_config()
        if not key:
            for field in ("INDEXNOW_KEY", "indexnow_key"):
                val = cfg.get(field)
                if isinstance(val, str) and val.strip():
                    key = val.strip()
                    break
        if not key_location:
            for field in ("INDEXNOW_KEY_LOCATION", "indexnow_key_location"):
                val = cfg.get(field)
                if isinstance(val, str) and val.strip():
                    key_location = val.strip()
                    break
    return (key or None, key_location or None)


def _normalized_host(value: str) -> str:
    parsed = urlparse(value if "://" in value else f"//{value}")
    return (parsed.hostname or value).lower().rstrip(".")


def _belongs_to_host(url: str, host: str) -> bool:
    parsed_host = _normalized_host(url)
    declared_host = _normalized_host(host)
    return parsed_host == declared_host


def _within_key_directory(url: str, key_location: str) -> bool:
    """A non-root key only covers URLs under the directory containing it."""
    key_path = posixpath.normpath(unquote(urlparse(key_location).path))
    directory = posixpath.dirname(key_path).rstrip("/") + "/"
    raw_path = unquote(urlparse(url).path) or "/"
    path = posixpath.normpath(raw_path)
    if raw_path.endswith("/") and not path.endswith("/"):
        path += "/"
    return path.startswith(directory)


def submit(
    host: str,
    key: str,
    key_location: str,
    urls: Iterable[str],
    *,
    timeout: int = 30,
    plan_id: str | None = None,
) -> dict:
    """Submit a batch of URLs to IndexNow, after approval. Returns a result dict.

    Without an approved plan_id this makes a plan, prints it and exits with code 3.
    """
    import requests

    url_list = list(urls)
    if not url_list:
        return {"ok": False, "error": "empty url list", "submitted": 0}
    if len(url_list) > 10000:
        return {"ok": False, "error": "IndexNow spec caps batch at 10000 URLs", "submitted": 0}
    if not re.fullmatch(r"[A-Za-z0-9-]{8,128}", key):
        return {"ok": False, "error": "key must be 8-128 letters, digits or dashes per IndexNow spec",
                "submitted": 0}

    # Every submitted URL must belong to the declared host. IndexNow rejects
    # cross-host submissions to prevent abuse.
    bad = [u for u in url_list if not _belongs_to_host(u, host)]
    if bad:
        return {
            "ok": False,
            "error": f"{len(bad)} URLs don't belong to host {host!r}",
            "examples": bad[:3],
            "submitted": 0,
        }

    # Validate every submitted URL through url_safety so we don't ship
    # private-IP links to the API by accident.
    for u in url_list:
        try:
            validate_url_strict(u)
        except URLSafetyError as exc:
            return {"ok": False, "error": f"url_safety refused {u!r}: {exc}",
                    "submitted": 0}

    if _normalized_host(key_location) != _normalized_host(host):
        return {"ok": False, "error": "keyLocation host does not match declared host", "submitted": 0}
    outside = [u for u in url_list if not _within_key_directory(u, key_location)]
    if outside:
        return {
            "ok": False,
            "error": f"{len(outside)} URLs are outside the keyLocation directory scope",
            "examples": outside[:3],
            "submitted": 0,
        }

    payload = {
        "host": host,
        "key": key,
        "keyLocation": key_location,
        "urlList": url_list,
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    shown = 20
    more = [f"and {len(url_list) - shown} more URLs of the same host"] if len(url_list) > shown else []
    approval_gate.gate_or_exit(
        plan_id,
        app="claude-seo",
        action=f"tell search engines about {len(url_list)} URLs through IndexNow ({', '.join(ENGINES)})",
        target=host,
        items=len(url_list),
        max_cost_usd="0",
        details=["this is public and cannot be taken back", *url_list[:shown], *more],
        params={"endpoint": INDEXNOW_ENDPOINT, "host": host, "key_location": key_location},
        inputs={"request": body},
    )

    try:
        resp = requests.post(
            INDEXNOW_ENDPOINT,
            data=body,
            timeout=timeout,
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
    except requests.exceptions.RequestException as exc:
        return {"ok": False, "error": f"HTTP error: {exc}", "submitted": 0}

    return {
        "ok": resp.status_code in (200, 202),
        "status_code": resp.status_code,
        "submitted": len(url_list),
        "endpoint": INDEXNOW_ENDPOINT,
        "engines": list(ENGINES),
        "response_body_preview": (resp.text or "")[:200],
    }


def verify_key_published(
    host: str, key: str, key_location: str
) -> dict:
    """Fetch the published key file and confirm it matches.

    IndexNow requires the key to be retrievable at the keyLocation URL.
    Missing or wrong content silently rejects every later submission, so
    this pre-flight catches the common ownership-setup mistake.

    The key file host has to be the declared host. A substring check accepts
    ``example.com`` inside ``notexample.com`` and rejects a matching host
    written with different case.
    """
    if _normalized_host(key_location) != _normalized_host(host):
        return {"ok": False, "error": "keyLocation host does not match declared host"}
    try:
        resp = safe_requests_get(key_location, timeout=15)
    except URLSafetyError as exc:
        return {"ok": False, "error": f"url_safety: {exc}"}
    except Exception as exc:  # noqa: BLE001 (surface every transport error verbatim)
        return {"ok": False, "error": f"fetch failed: {exc}"}
    if resp.status_code != 200:
        return {"ok": False, "status_code": resp.status_code,
                "error": "keyLocation returned non-200"}
    if resp.text.strip() != key:
        return {
            "ok": False,
            "status_code": 200,
            "error": "keyLocation contents do not match key",
            "expected_length": len(key),
            "actual_length": len(resp.text.strip()),
        }
    return {"ok": True, "status_code": 200}


def _load_urls(arg_urls: list[str], urls_file: str | None) -> list[str]:
    items: list[str] = list(arg_urls or [])
    if urls_file:
        for line in Path(urls_file).read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                items.append(line)
    return items


def main() -> int:
    parser = argparse.ArgumentParser(description="Submit URLs to IndexNow.")
    parser.add_argument(
        "--host", required=True,
        help="Site host (without scheme), e.g. example.com",
    )
    parser.add_argument(
        "--key",
        default=None,
        help="IndexNow host key (or set INDEXNOW_KEY / ~/.config/claude-seo/bing-webmaster.json).",
    )
    parser.add_argument(
        "--key-location",
        default=None,
        help="Public URL that serves the key file "
             "(or set INDEXNOW_KEY_LOCATION / ~/.config/claude-seo/bing-webmaster.json).",
    )
    parser.add_argument(
        "--urls", nargs="*", default=[],
        help="URLs to submit (space-separated).",
    )
    parser.add_argument(
        "--urls-file",
        help="File path with one URL per line (lines starting with # ignored).",
    )
    parser.add_argument(
        "--verify-only", action="store_true",
        help="Check that the key file is published correctly; do not submit.",
    )
    parser.add_argument("--json", action="store_true")
    approval_gate.add_plan_argument(parser)
    args = parser.parse_args()

    key, key_location = resolve_indexnow_credentials(args.key, args.key_location)
    if not key or not key_location:
        print(
            "Error: --key and --key-location required (or set env vars / "
            "~/.config/claude-seo/bing-webmaster.json).",
            file=sys.stderr,
        )
        return 2

    if args.verify_only:
        result = verify_key_published(args.host, key, key_location)
        if args.json:
            json.dump(result, sys.stdout, indent=2)
            sys.stdout.write("\n")
        else:
            status = "OK" if result["ok"] else "FAIL"
            print(f"Key verification: {status}")
            if "error" in result:
                print(f"  {result['error']}")
        return 0 if result["ok"] else 1

    try:
        urls = _load_urls(args.urls, args.urls_file)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"Error: cannot read {args.urls_file} as UTF-8 text: {exc}", file=sys.stderr)
        return 2
    if not urls:
        print("Error: pass at least one URL via --urls or --urls-file.",
              file=sys.stderr)
        return 2

    # Pre-flight: verify key publication before sending the batch.
    verify = verify_key_published(args.host, key, key_location)
    if not verify["ok"]:
        print(f"Pre-flight failed: {verify.get('error', 'unknown')}",
              file=sys.stderr)
        if args.json:
            json.dump({"ok": False, "verify": verify}, sys.stdout, indent=2)
            sys.stdout.write("\n")
        return 1

    result = submit(args.host, key, key_location, urls, plan_id=args.plan)
    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        status = "OK" if result["ok"] else "FAIL"
        print(f"IndexNow: {status} (status={result.get('status_code')})")
        endpoint = result.get("endpoint")
        destination = f" to {endpoint}" if endpoint else ""
        print(f"  Submitted: {result['submitted']} URLs{destination}")
        if result.get("engines"):
            print(f"  Engines:   {', '.join(result['engines'])}")
        if not result["ok"]:
            print(f"  Error: {result.get('error', 'see response_body_preview')}")

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
