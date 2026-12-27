#!/usr/bin/env python3
"""
GBP feature-deprecation linter.

Google sunset two long-running Google Business Profile features:

  - **GBP chat + call history**: fully wound down 2024-07-31. Any page
    that still surfaces a "Message us via Google" CTA or wires up a
    GBP-chat widget is broken.
  - **`*.business.site` and `*.negocio.site` GBP websites**: turned off
    2024-03-05. They redirected to the Business Profile until 2024-06-10 and
    show "Page not found" since then. Google's help page, archived 2024-06-20:
    https://web.archive.org/web/20240620152702/https://support.google.com/business/answer/14368911

This script scans HTML for both patterns and emits a structured report
so the seo-local audit can include "remove deprecated GBP references"
with the severity provided by each finding.

Usage::

    python scripts/gbp_deprecation_lint.py https://example.com
    python scripts/gbp_deprecation_lint.py page.html --file
    python scripts/gbp_deprecation_lint.py https://example.com --json

Exit code 0 if no deprecated patterns were found, 1 if some were, 2 if the page
could not be read (not checked, so neither clean nor broken).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import requests

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
from url_safety import URLSafetyError, decode_response_text, safe_requests_get  # noqa: E402

# Patterns for retired GBP chat. The "Message" / "Chat" CTAs alone are
# common on commercial sites; we only flag when they appear NEAR a
# Google-business-related signal in the same DOM neighbourhood.
_GBP_CHAT_CTAS = re.compile(
    r"\bmessage\s+us\s+(?:on|via|through)\s+google\b"
    r"|\bchat\s+(?:on|via|with)\s+google\s+(?:business|maps)\b"
    r"|\bgoogle\s+business\s+chat\b"
    r"|\bgoogle[-\s]?business[-\s]?messages?\b",
    re.IGNORECASE,
)


# Retired GBP-hosted websites. Matches anywhere in HTML (links, citations,
# schema sameAs). The lookahead keeps x.business.site.example.com out.
_BUSINESS_SITE_URL = re.compile(
    r"https?://[^/?#\s\"'<>]+\.(?:business|negocio)\.site(?![\w.-])(?:/[^\s\"'<>]*)?",
    re.IGNORECASE,
)


def scan(html: str) -> dict:
    """Find every deprecated GBP feature reference in the HTML."""
    chat_matches = sorted(set(_GBP_CHAT_CTAS.findall(html)))
    business_site_matches = sorted(set(_BUSINESS_SITE_URL.findall(html)))

    findings: list[dict] = []
    for hit in chat_matches:
        findings.append({
            "severity": "Critical",
            "feature": "gbp-chat",
            "match": hit[:200],
            "message": "GBP chat / call-history features were fully sunset "
                       "2024-07-31. The CTA does nothing and breaks user "
                       "trust. Remove it or use a working channel: phone, web "
                       "form, or the WhatsApp, text message or Facebook "
                       "Messenger option a verified profile can add in select "
                       "regions (support.google.com/business/answer/15013580).",
        })
    for url in business_site_matches:
        findings.append({
            "severity": "High",
            "feature": "business-site-url",
            "match": url,
            "message": "Dead link: Google turned off Business Profile websites "
                       "(business.site, negocio.site) on 2024-03-05 and their "
                       "redirects ended 2024-06-10. Replace it with the real "
                       "website URL.",
        })

    return {
        "ok": not findings,
        "findings": findings,
        "summary": {
            "critical": sum(1 for f in findings if f["severity"] == "Critical"),
            "high":     sum(1 for f in findings if f["severity"] == "High"),
            "medium":   sum(1 for f in findings if f["severity"] == "Medium"),
        },
    }


def _load(source: str, is_file: bool) -> str:
    """Return the page HTML, or raise ValueError when it could not be read."""
    if is_file:
        try:
            return Path(source).read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise ValueError(f"could not read the file: {exc}") from exc
    try:
        resp = safe_requests_get(source, timeout=20)
    except URLSafetyError as exc:
        raise ValueError(f"url_safety: {exc}") from exc
    except requests.exceptions.RequestException as exc:
        raise ValueError(f"request failed: {exc}") from exc
    if resp.status_code >= 400:
        raise ValueError(f"the page answered HTTP {resp.status_code}, so it was not checked")
    return decode_response_text(resp)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="GBP deprecation linter (chat + business.site)."
    )
    parser.add_argument("source", help="URL, or file path with --file.")
    parser.add_argument("--file", action="store_true",
                        help="Treat source as a local file path, not a URL.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    try:
        html = _load(args.source, args.file)
    except ValueError as exc:
        if args.json:
            json.dump({"ok": None, "error": str(exc)}, sys.stdout, indent=2)
            sys.stdout.write("\n")
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    result = scan(html)

    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        status = "PASS" if result["ok"] else "FAIL"
        s = result["summary"]
        print(f"GBP deprecation lint: {status} "
              f"({s['critical']} critical, {s['high']} high, {s['medium']} medium)")
        for f in result["findings"]:
            print(f"  [{f['severity']:<8}] {f['feature']}: {f['match']!r}")
            print(f"           {f['message']}")

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
