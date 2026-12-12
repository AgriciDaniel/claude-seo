#!/usr/bin/env python3
"""SE Ranking REST API request helper for Claude SEO.

Loads the API key with seranking_auth.load_api_key (SERANKING_API_KEY in the
environment first, then ~/.config/claude-seo/seranking.json), sends one HTTPS
request to the official SE Ranking API host and prints the JSON response.
The key is never printed, logged, or accepted as an argument.

Usage:
    python3 seranking_api.py GET /v1/account/subscription
    python3 seranking_api.py GET /v1/domain/competitors --param source=us --param domain=example.com --param type=organic
    python3 seranking_api.py POST /v1/backlinks/summary --data '{"target": "example.com", "mode": "host"}'

Exit codes: 0 success, 1 request failed or refused, 2 no API key or bad arguments.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode, urlsplit

_HERE = Path(__file__).resolve().parent
# Core scripts sit at <root>/scripts next to <root>/extensions/seranking/scripts
# (plugin and manual installs), or at ../../seo/scripts for the personal skill
# copy in ~/.claude/skills/seo-seranking/scripts.
for _candidate in (_HERE, _HERE.parents[2] / "scripts", _HERE.parents[1] / "seo" / "scripts"):
    if _candidate.is_dir() and str(_candidate) not in sys.path:
        sys.path.append(str(_candidate))
try:
    from seranking_auth import load_api_key
    from url_safety import (
        URLSafetyError,
        decode_body,
        json_depth_exceeds,
        read_bounded,
        safe_requests_session,
    )
except ImportError:
    print("Error: seranking_auth.py and the claude-seo scripts/url_safety.py are required.", file=sys.stderr)
    sys.exit(1)

# Base URL and auth ("Authorization: Token <key>", the recommended method):
# https://seranking.com/api/data/getting-started/
# The docs also allow an apikey query parameter; it is never used here because
# query strings end up in logs.
API_HOST = "api.seranking.com"
API_BASE = f"https://{API_HOST}"
AUTH_HEADER = "Authorization"
AUTH_SCHEME = "Token "
INSTALL_HINT = "extensions/seranking/install.sh (or install.ps1)"

# POST is limited to the Data API queries that take a JSON body
# (https://seranking.com/api/data/backlinks/ and
# https://seranking.com/api/data/ai-search/); POST elsewhere on this host
# creates or edits projects.
PATH_RE = re.compile(r"^/v1(?:/[A-Za-z0-9][A-Za-z0-9._~-]*)+$")
POST_PREFIXES = ("/v1/backlinks/", "/v1/ai-search/")
PARAM_KEY_RE = re.compile(r"^[A-Za-z0-9_.\[\]-]{1,64}$")
SECRET_PARAM_NAMES = frozenset({"apikey", "api_key", "key", "token"})

TIMEOUT_SECONDS = 30
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_BODY_BYTES = 64 * 1024


class RequestRefused(ValueError):
    """The request was not sent, or its response was not accepted."""


def build_url(method: str, path: str, params: Optional[list[tuple[str, str]]] = None) -> str:
    """Validate method, path and query parameters; return the full API URL."""
    if method not in ("GET", "POST"):
        raise RequestRefused("method must be GET or POST")
    if not PATH_RE.fullmatch(path):
        raise RequestRefused("path must be an API path such as /v1/domain/competitors (no host, query or '..')")
    if method == "POST" and not path.startswith(POST_PREFIXES):
        raise RequestRefused("POST is limited to backlinks and AI search queries: " + ", ".join(POST_PREFIXES))
    for key, _value in params or []:
        if not PARAM_KEY_RE.fullmatch(key) or key.lower() in SECRET_PARAM_NAMES:
            raise RequestRefused(f"query parameter {key!r} is not allowed")
    url = API_BASE + path
    if params:
        url += "?" + urlencode(params)
    assert_allowed_url(url)
    return url


def assert_allowed_url(url: str) -> None:
    """Refuse anything that is not HTTPS to the official API host."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != API_HOST or parts.port not in (None, 443) or parts.username or parts.password:
        raise RequestRefused(f"refused: requests go only to https://{API_HOST}")


def _redact(text: object, key: str) -> str:
    out = str(text)
    return out.replace(key, "<redacted>") if key else out


def request(method: str, path: str, *, params: Optional[list[tuple[str, str]]] = None,
            body: Optional[dict] = None, api_key: str) -> object:
    """Send one request and return the decoded JSON response."""
    url = build_url(method, path, params)
    if not api_key or any(ord(ch) < 33 or ord(ch) > 126 for ch in api_key):
        raise RequestRefused(f"the stored SE Ranking API key contains spaces or control characters; rerun {INSTALL_HINT}")
    headers = {AUTH_HEADER: AUTH_SCHEME + api_key, "Accept": "application/json"}
    kwargs: dict = {"headers": headers, "timeout": TIMEOUT_SECONDS, "allow_redirects": False, "stream": True}
    if body is not None:
        kwargs["json"] = body
    try:
        with safe_requests_session(url, public_only=True) as session:
            response = session.request(method, url, **kwargs)
            try:
                status = response.status_code
                if 300 <= status < 400:
                    raise RequestRefused(f"refused: {API_HOST} answered with a redirect (HTTP {status}); redirects are never followed")
                raw, too_large = read_bounded(response, MAX_RESPONSE_BYTES)
                content_type = response.headers.get("Content-Type", "")
            finally:
                response.close()
    except RequestRefused:
        raise
    except URLSafetyError as exc:
        raise RequestRefused(_redact(f"refused by url_safety: {exc}", api_key)) from None
    except Exception as exc:  # requests errors can quote the request; never echo the key
        raise RequestRefused(_redact(f"request failed: {type(exc).__name__}: {exc}", api_key)[:500]) from None
    if too_large:
        raise RequestRefused(f"response exceeded {MAX_RESPONSE_BYTES} bytes; narrow the query (limit, cols)")
    text = decode_body(raw, content_type)
    if status >= 400:
        raise RequestRefused(_redact(f"SE Ranking API returned HTTP {status}: {text[:500]}", api_key))
    if json_depth_exceeds(text):
        raise RequestRefused("response JSON is nested too deeply")
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        raise RequestRefused(f"SE Ranking API returned HTTP {status} with a non-JSON body") from None


def _parse_params(items: list[str]) -> list[tuple[str, str]]:
    params = []
    for item in items:
        key, sep, value = item.partition("=")
        if not sep:
            raise RequestRefused(f"--param expects key=value, got {item!r}")
        params.append((key, value))
    return params


def _parse_body(raw: Optional[str]) -> Optional[dict]:
    if raw is None:
        return None
    if len(raw.encode("utf-8")) > MAX_BODY_BYTES:
        raise RequestRefused(f"--data is larger than {MAX_BODY_BYTES} bytes")
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):
        raise RequestRefused("--data must be valid JSON") from None
    if not isinstance(body, dict):
        raise RequestRefused("--data must be a JSON object")
    return body


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Send one request to the SE Ranking REST API and print the JSON response. "
        "The API key is read from SERANKING_API_KEY or the claude-seo config file, never from arguments."
    )
    parser.add_argument("method", type=str.upper, choices=("GET", "POST"))
    parser.add_argument("path", help="API path, for example /v1/domain/competitors")
    parser.add_argument("--param", action="append", default=[], metavar="KEY=VALUE", help="Query parameter (repeatable)")
    parser.add_argument("--data", help="JSON object request body (POST only)")
    args = parser.parse_args(argv)

    try:
        params = _parse_params(args.param)
        body = _parse_body(args.data)
        if body is not None and args.method != "POST":
            raise RequestRefused("--data is only valid with POST")
        build_url(args.method, args.path, params)
    except RequestRefused as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    try:
        api_key, _source = load_api_key()
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if not api_key:
        print(f"Error: no SE Ranking API key is configured. Run {INSTALL_HINT} or set SERANKING_API_KEY.", file=sys.stderr)
        return 2
    try:
        result = request(args.method, args.path, params=params, body=body, api_key=api_key)
    except RequestRefused as exc:
        print(f"Error: {_redact(exc, api_key)}", file=sys.stderr)
        return 1
    print(_redact(json.dumps(result, indent=2, ensure_ascii=False), api_key))
    return 0


if __name__ == "__main__":
    sys.exit(main())
