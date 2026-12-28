#!/usr/bin/env python3
"""
Lighthouse Agentic Browsing category reader.

Runs the ``agentic-browsing`` category through the PageSpeed Insights v5 API
(or reads a saved Lighthouse / PSI JSON file) and explains the result the way
the Lighthouse report renderer computes it.

The category uses ``categoryScoreDisplayMode: "fraction"``: the report shows
"X of N passed", not a 0-100 score. The fraction below reproduces
``ReportUtils.calculateCategoryFraction`` from Lighthouse 13.9.1
(report/renderer/report-utils.js, unchanged since 13.5.0):

- ``notApplicable``, ``manual`` and hidden-group audits are skipped.
- ``informative`` audits are never counted; a failing one only raises
  ``numInformative``.
- Every other audit (``binary``, ``numeric``, ``error``) counts toward N and
  passes when its score is at least 0.9.

Category audits in Lighthouse 13.9.1 (core/config/default-config.js):
``agent-accessibility-tree``, ``webmcp-form-coverage``,
``webmcp-registered-tools``, ``webmcp-schema-validity``,
``cumulative-layout-shift``, ``llms-txt``, ``ard-schema``. The script never
assumes that list: it reads ``auditRefs`` from the result, so a renamed or new
audit is reported rather than dropped.

Source-verified behaviour the explanations rely on (Lighthouse 13.9.1):

- ``webmcp-form-coverage`` is informative while any form lacks both
  ``toolname`` and ``tooldescription``, and becomes a counted binary pass once
  every form has one of them. It is N/A with no forms or no WebMCP support.
- ``webmcp-registered-tools`` is always informative (never counted).
- ``webmcp-schema-validity`` is N/A without WebMCP support, or when no tools
  and no schema issues exist.
- ``llms-txt`` is N/A on a 4xx other than 429, fails on a 429, a 5xx, a
  body-less response or a fetch error, fails an HTML page (13.8.0: a body that
  starts like an HTML document, or an HTML start tag served as text/html), and
  otherwise needs an H1, at least one Markdown link, and 50 or more characters.
- ``ard-schema`` tries advertised locations first (robots.txt ``Agentmap:``,
  then an HTTP ``Link`` header, then ``<link>``; in each, ``ai-catalog`` before
  ``ard``, and only the first link of each kind). If none loads it reads both
  ``/.well-known/ai-catalog.json`` and ``/.well-known/ard.json``. Neither name
  costs points since 13.9.0; two different manifests there score 0.9. A 4xx
  with no explicit signal is N/A; a 5xx or failed fetch is a failure.

CLI
===
    python lighthouse_agentic.py https://example.com --json
    python lighthouse_agentic.py https://example.com --strategy both --json
    python lighthouse_agentic.py --from-json lighthouse-report.json --json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

CATEGORY_ID = "agentic-browsing"
PSI_ENDPOINT = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
PASS_MIN_SCORE = 0.9  # RATINGS.PASS.minScore in the Lighthouse report renderer
# The release whose source the notes and the agentic_check.py ports were checked
# against (source tag, read 2026-12-22).
VERIFIED_LIGHTHOUSE = "13.9.1"
# The exact version ``--local`` runs. Kept as its own literal so that moving the
# pin is a visible change, never a side effect of re-verifying the notes.
LOCAL_LIGHTHOUSE_PIN = "13.9.1"
MIN_NODE_MAJOR = 22
_CATEGORY_TOKEN_RE = re.compile(r"^[a-z0-9-]+$")

AUDIT_NOTES = {
    "agent-accessibility-tree": (
        "Binary. Fails when any of 33 axe rules fails (names and labels, ARIA "
        "validity, tree structure, tabindex, autocomplete). Fix the listed rules."
    ),
    "webmcp-form-coverage": (
        "Informative while any form lacks both toolname and tooldescription; "
        "counts as a binary pass once every form has one. N/A with no forms or "
        "no WebMCP support in the testing browser."
    ),
    "webmcp-registered-tools": (
        "Always informative. Lists declarative and imperative tools seen during "
        "the page load. Never changes the fraction."
    ),
    "webmcp-schema-validity": (
        "Scores 0 on errors (missing tool name or description, a required "
        "parameter without a name) and 0.5 on warnings, so both count as a "
        "failure. N/A when no tools and no issues exist."
    ),
    "cumulative-layout-shift": (
        "Numeric lab CLS. Passes at score 0.9 or higher (about CLS 0.1 or less)."
    ),
    "llms-txt": (
        "Binary. /llms.txt needs an H1, one Markdown link, and 50+ characters. "
        "A 4xx other than 429 makes it N/A; a 429, 5xx, body-less response, "
        "fetch error or an HTML page (a soft 404 or bot challenge) fails it."
    ),
    "ard-schema": (
        "Validates the Agentic Resource Discovery manifest. Advertised "
        "locations are tried first (only the first link of each kind), then "
        "/.well-known/ai-catalog.json and /.well-known/ard.json. Warnings, "
        "failed signals and different content at the two paths score 0.9, "
        "which passes. A 4xx with no signal is N/A."
    ),
}


def classify_audit(audit_ref: dict, audit: dict) -> str:
    """Return how one auditRef contributes to the fraction.

    One of ``pass``, ``fail`` (both counted), ``informative`` (never
    counted, whatever it lists), ``not-applicable``, ``manual``, ``hidden``,
    ``missing``.
    """
    if not audit:
        return "missing"
    mode = audit.get("scoreDisplayMode")
    if audit_ref.get("group") == "hidden":
        return "hidden"
    if mode == "manual":
        return "manual"
    if mode == "notApplicable":
        return "not-applicable"
    if mode == "informative":
        # showAsPassed() returns False for every informative audit, so the
        # renderer counts each one in numInformative regardless of score.
        return "informative"
    score = audit.get("score")
    if mode == "error" or score is None:
        return "fail"
    try:
        return "pass" if float(score) >= PASS_MIN_SCORE else "fail"
    except (TypeError, ValueError):
        return "fail"


def calculate_fraction(lhr: dict) -> dict:
    """Reproduce ReportUtils.calculateCategoryFraction for agentic-browsing."""
    category = (lhr.get("categories") or {}).get(CATEGORY_ID)
    if not category:
        return {"available": False}
    audits = lhr.get("audits") or {}
    num_passed = num_passable = num_informative = 0
    for ref in category.get("auditRefs", []):
        audit = audits.get(ref.get("id"), {})
        mode = audit.get("scoreDisplayMode")
        if ref.get("group") == "hidden" or mode in ("manual", "notApplicable") or not audit:
            continue
        if mode == "informative":
            num_informative += 1
            continue
        num_passable += 1
        if classify_audit(ref, audit) == "pass":
            num_passed += 1
    return {
        "available": True,
        "passed": num_passed,
        "counted": num_passable,
        "informative": num_informative,
        "display": f"{num_passed}/{num_passable}",
        "category_score": category.get("score"),
    }


def _detail_items(audit: dict) -> list:
    """The rows of an audit, or none when the saved report holds something else there."""
    details = audit.get("details")
    items = details.get("items") if isinstance(details, dict) else None
    return items if isinstance(items, list) else []


def _failed_axe_rules(audit: dict) -> list:
    rules = []
    for section in _detail_items(audit):
        value = section.get("value") if isinstance(section, dict) else None
        for item in (value or {}).get("items", []) if isinstance(value, dict) else []:
            node = item.get("node") or {}
            rules.append({
                "rule": item.get("description", ""),
                "selector": node.get("selector", ""),
                "snippet": (node.get("snippet") or "")[:200],
            })
    return rules


def _registered_tools(audit: dict) -> list:
    tools = []
    for section in _detail_items(audit):
        if not isinstance(section, dict):
            continue
        kind = "imperative" if "Imperative" in str(section.get("title", "")) else "declarative"
        value = section.get("value")
        for item in value.get("items", []) if isinstance(value, dict) else []:
            tools.append({
                "name": item.get("tool"),
                "kind": kind,
                "description": item.get("description"),
            })
    return tools


def _table_rows(audit: dict, keys: tuple) -> list:
    rows = []
    for item in _detail_items(audit):
        if not isinstance(item, dict):
            continue
        row = {}
        for key in keys:
            val = item.get(key)
            if isinstance(val, dict):
                val = val.get("selector") or val.get("snippet") or val.get("nodeLabel")
            if val is not None:
                row[key] = val
        if row:
            rows.append(row)
    return rows


def explain(lhr: dict) -> dict:
    """Build a per-audit explanation plus the paths that change the fraction."""
    category = (lhr.get("categories") or {}).get(CATEGORY_ID) or {}
    audits = lhr.get("audits") or {}
    rows = []
    for ref in category.get("auditRefs", []):
        audit_id = ref.get("id")
        audit = audits.get(audit_id, {})
        status = classify_audit(ref, audit)
        row = {
            "id": audit_id,
            "group": ref.get("group"),
            "title": audit.get("title"),
            "mode": audit.get("scoreDisplayMode"),
            "score": audit.get("score"),
            "status": status,
            "counted": status in ("pass", "fail"),
            "display_value": audit.get("displayValue"),
            "explanation": audit.get("explanation"),
            "note": AUDIT_NOTES.get(audit_id, "Audit not documented for "
                                    f"Lighthouse {VERIFIED_LIGHTHOUSE}; read its description."),
        }
        if audit_id == "agent-accessibility-tree":
            row["failed_rules"] = _failed_axe_rules(audit)
        elif audit_id == "webmcp-registered-tools":
            row["tools"] = _registered_tools(audit)
        elif audit_id == "webmcp-form-coverage":
            row["forms_missing_annotations"] = _table_rows(audit, ("node",))
        elif audit_id in ("webmcp-schema-validity", "ard-schema"):
            row["issues"] = _table_rows(audit, ("element", "issue", "severity"))
        elif audit_id == "llms-txt":
            row["issues"] = _table_rows(audit, ("message",))
        rows.append(row)
    return {"audits": rows, "paths": denominator_paths(rows)}


def denominator_paths(rows: list) -> list:
    """Describe what would add a counted audit or turn a failure into a pass."""
    by_id = {r["id"]: r for r in rows}
    paths = []
    for row in rows:
        if row["status"] == "fail":
            paths.append({"audit": row["id"], "change": "fail -> pass",
                          "how": row["note"]})
    form = by_id.get("webmcp-form-coverage")
    if form and form["status"] == "informative":
        paths.append({
            "audit": "webmcp-form-coverage",
            "change": "adds one counted audit",
            "how": "Give every <form> a toolname or tooldescription attribute. "
                   "Only annotate forms whose submission is safe for an agent to "
                   "trigger; the declarative API is a draft (Chrome trial, ChatGPT desktop). "
                   "Annotated forms become tools, so webmcp-schema-validity may start "
                   "counting too, and it fails if any parameter lacks a description.",
        })
    ard = by_id.get("ard-schema")
    if ard and ard["status"] == "not-applicable":
        paths.append({
            "audit": "ard-schema",
            "change": "adds one counted audit",
            "how": "Publish a valid /.well-known/ai-catalog.json only if you have "
                   "agent resources to list (MCP server, A2A agent, skills). An "
                   "invalid catalog adds a counted failure instead.",
        })
    llms = by_id.get("llms-txt")
    if llms and llms["status"] == "not-applicable":
        paths.append({
            "audit": "llms-txt",
            "change": "adds one counted audit",
            "how": "Serve /llms.txt with an H1, a summary, and Markdown links.",
        })
    return paths


def summarize(
    lhr: dict, source: str, *, categories: Optional[list[str]] = None
) -> dict:
    """Return the full structured report for one Lighthouse result."""
    settings, environment = (value if isinstance(value, dict) else {}
                             for value in (lhr.get("configSettings"), lhr.get("environment")))
    requested_cats = categories or [CATEGORY_ID]
    want_agentic = CATEGORY_ID in requested_cats
    other_cats = [cid for cid in requested_cats if cid != CATEGORY_ID]
    fraction = calculate_fraction(lhr) if want_agentic else {"available": False}
    result = {
        "source": source,
        "requested_url": lhr.get("requestedUrl"),
        "final_url": lhr.get("finalDisplayedUrl") or lhr.get("finalUrl"),
        "lighthouse_version": lhr.get("lighthouseVersion"),
        "fetch_time": lhr.get("fetchTime"),
        "form_factor": settings.get("formFactor"),
        "host_user_agent": environment.get("hostUserAgent"),
        "fraction": fraction,
        "error": None,
    }
    lhr_categories = lhr.get("categories") or {}
    if other_cats:
        cat_scores = {}
        for cid in other_cats:
            cat = lhr_categories.get(cid)
            if isinstance(cat, dict):
                cat_scores[cid] = {
                    "title": cat.get("title"),
                    "score": cat.get("score"),
                }
        result["categories"] = cat_scores

    runtime_error = lhr.get("runtimeError")
    if isinstance(runtime_error, dict):
        code = runtime_error.get("code")
        if code not in (None, "", "NO_ERROR"):
            message = str(runtime_error.get("message") or "").strip()
            result["error"] = f"{code}: {message}" if message else str(code)
            return result

    if not want_agentic:
        if not result.get("categories"):
            result["error"] = (
                "None of the requested Lighthouse categories were present in this result: "
                + ", ".join(requested_cats)
            )
        return result
    if not fraction.get("available"):
        result["error"] = ("No agentic-browsing category in this result. Lighthouse "
                           "13.2+ is required; rerun with the category enabled.")
        return result
    result.update(explain(lhr))
    version = str(lhr.get("lighthouseVersion") or "")
    if version and version != VERIFIED_LIGHTHOUSE:
        result["version_note"] = (
            f"Audit notes were verified against Lighthouse {VERIFIED_LIGHTHOUSE}; "
            f"this result is {version}. The fraction is still read from auditRefs.")
    return result


def extract_lhr(data: dict) -> dict:
    """Accept either a raw Lighthouse result or a PSI v5 response.

    Anything malformed (a null lighthouseResult, non-object audits) is reduced
    to what can be read, so callers report "no category" instead of crashing.
    """
    lhr = data.get("lighthouseResult", data) if isinstance(data, dict) else {}
    if not isinstance(lhr, dict):
        return {}
    audits = lhr.get("audits")
    categories = lhr.get("categories")
    clean_categories = {}
    for cid, cat in (categories or {}).items() if isinstance(categories, dict) else []:
        if not isinstance(cat, dict):
            continue
        refs = cat.get("auditRefs")
        clean_categories[cid] = {**cat, "auditRefs": [
            r for r in refs if isinstance(r, dict) and isinstance(r.get("id"), str)]
            if isinstance(refs, list) else []}
    return {**lhr,
            "audits": {k: v for k, v in (audits or {}).items() if isinstance(v, dict)}
            if isinstance(audits, dict) else {},
            "categories": clean_categories}


def run_psi(url: str, strategy: str, api_key: Optional[str], timeout: int = 180) -> dict:
    """Run the agentic-browsing category through PSI v5 and return the LHR."""
    import requests
    from google_auth import google_api_key_headers, redact_google_api_key, validate_url

    if not validate_url(url):
        raise ValueError("Invalid URL. Only http/https URLs to public hosts are accepted.")
    params = {"url": url, "strategy": strategy.upper(), "category": "AGENTIC_BROWSING"}
    headers = google_api_key_headers(api_key) if api_key else None
    try:
        resp = requests.get(PSI_ENDPOINT, params=params, headers=headers, timeout=timeout)
    except requests.exceptions.RequestException as exc:
        raise RuntimeError(redact_google_api_key(f"PSI request failed: {exc}")) from None
    if resp.status_code != 200:
        try:
            body = resp.json()
            error = body.get("error") if isinstance(body, dict) else None
            message = error.get("message", "") if isinstance(error, dict) else str(body)[:300]
        except (ValueError, RecursionError):
            message = resp.text[:300]
        hint = ""
        if resp.status_code == 429 or "Quota" in message:
            hint = " Configure a Google API key (see /seo google setup)."
        raise RuntimeError(redact_google_api_key(
            f"PSI returned HTTP {resp.status_code}: {message[:300]}{hint}"))
    try:
        data = resp.json()
    except (ValueError, RecursionError):
        raise RuntimeError("PSI returned a body that is not usable JSON.") from None
    return extract_lhr(data)


def _parse_categories(raw: str) -> list[str]:
    """Validate and split a comma-separated list of Lighthouse category IDs."""
    cats = [part.strip().lower() for part in (raw or "").split(",") if part.strip()]
    if not cats:
        raise ValueError("--categories must name at least one Lighthouse category.")
    for cat in cats:
        if not _CATEGORY_TOKEN_RE.match(cat):
            raise ValueError(f"Invalid Lighthouse category name: {cat!r}")
    return cats


def _check_node() -> Optional[str]:
    """Return None when Node 22+ and npx are available, else an error message."""
    npx = shutil.which("npx")
    node = shutil.which("node")
    if not npx or not node:
        return (
            f"node/npx not found on PATH. Install Node.js {MIN_NODE_MAJOR}+ "
            "(https://nodejs.org) to use --local mode."
        )
    try:
        proc = subprocess.run(
            [node, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"Could not check Node.js version: {exc}"
    raw = (proc.stdout or "").strip().lstrip("vV")
    major_str = raw.split(".", 1)[0]
    if proc.returncode != 0 or not major_str.isdigit():
        return (
            f"Could not determine Node.js version (got {proc.stdout!r}). "
            f"Install Node.js {MIN_NODE_MAJOR}+ (https://nodejs.org)."
        )
    if int(major_str) < MIN_NODE_MAJOR:
        return (
            f"Node.js {MIN_NODE_MAJOR}+ is required for Lighthouse {LOCAL_LIGHTHOUSE_PIN} "
            f"(found v{raw}). Upgrade Node.js (https://nodejs.org)."
        )
    return None


def build_local_cmd(
    url: str,
    *,
    strategy: str,
    categories: list[str],
    proxy_url: str,
    output_path: str,
) -> list[str]:
    """Build the pinned local Lighthouse argv with guarded Chromium proxy flags."""
    from browser_proxy import chromium_sandbox_enabled

    chrome_flags = [
        "--headless=new",
        f"--proxy-server={proxy_url}",
        "--proxy-bypass-list=<-loopback>",
        "--disable-quic",
        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    ]
    if not chromium_sandbox_enabled():
        chrome_flags.append("--no-sandbox")

    cmd = [
        shutil.which("npx") or "npx",
        "--yes",
        f"lighthouse@{LOCAL_LIGHTHOUSE_PIN}",
        url,
        f"--only-categories={','.join(categories)}",
        "--output=json",
        f"--output-path={output_path}",
        "--quiet",
        f"--chrome-flags={' '.join(chrome_flags)}",
    ]
    if strategy == "desktop":
        cmd.append("--preset=desktop")
    return cmd


def run_local(
    url: str,
    strategy: str = "mobile",
    *,
    categories: Optional[list[str]] = None,
    timeout: int = 180,
) -> dict:
    """Run pinned local Lighthouse behind the SSRF egress guard and return the LHR."""
    from browser_proxy import guarded_proxy
    from url_safety import URLSafetyError, validate_url_strict

    try:
        validated_url, _ = validate_url_strict(url)
    except URLSafetyError as exc:
        raise ValueError(f"url_safety: {exc}") from None

    node_err = _check_node()
    if node_err:
        raise RuntimeError(node_err)

    selected_categories = categories or [CATEGORY_ID]
    with tempfile.TemporaryDirectory(prefix="claude-seo-lighthouse-") as tmpdir:
        out_path = Path(tmpdir) / "lhr.json"
        with guarded_proxy() as proxy_url:
            cmd = build_local_cmd(
                validated_url,
                strategy=strategy,
                categories=selected_categories,
                proxy_url=proxy_url,
                output_path=str(out_path),
            )
            try:
                proc = subprocess.run(
                    cmd,
                    # npx prefers a package of that name in the current project, so
                    # start it in this empty folder.
                    cwd=tmpdir,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                raise RuntimeError(f"Local Lighthouse timed out after {timeout}s.") from None
            except FileNotFoundError as exc:
                raise RuntimeError(f"npx invocation failed: {exc}") from None

        if not out_path.is_file():
            detail = (proc.stderr or proc.stdout or "").strip()[-400:]
            raise RuntimeError(
                f"Local Lighthouse exited with code {proc.returncode} without writing JSON"
                + (f": {detail}" if detail else ".")
            )
        try:
            data = json.loads(out_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError) as exc:
            raise RuntimeError(f"Local Lighthouse returned invalid JSON: {exc}") from None
        return extract_lhr(data)


def _print_text(report: dict) -> None:
    print(f"URL: {report.get('final_url') or report.get('requested_url')}")
    print(f"Lighthouse {report.get('lighthouse_version')} "
          f"({report.get('form_factor') or report.get('source')})")
    if report.get("error"):
        print(f"Error: {report['error']}")
        return
    if report.get("categories"):
        print("Categories:")
        for cid, info in report["categories"].items():
            score = info.get("score")
            pct = f"{round(score * 100)}/100" if isinstance(score, (int, float)) else "N/A"
            print(f"  {cid}: {pct}")
    frac = report.get("fraction") or {}
    if not frac.get("available"):
        return
    print(f"Agentic Browsing: {frac['display']} passed "
          f"({frac['informative']} informative, not counted)")
    for row in report.get("audits", []):
        print(f"  [{row['status']:>19}] {row['id']}: {row.get('display_value') or ''}")
    if report.get("paths"):
        print("What changes the fraction:")
        for path in report["paths"]:
            print(f"  - {path['audit']} ({path['change']}): {path['how']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Lighthouse Agentic Browsing reader")
    parser.add_argument("url", nargs="?", help="URL to test through PSI or --local")
    parser.add_argument("--from-json", help="Read a saved Lighthouse or PSI JSON file instead")
    parser.add_argument("--strategy", choices=["mobile", "desktop", "both"], default="mobile")
    parser.add_argument(
        "--local",
        action="store_true",
        help=f"Run pinned local Lighthouse ({LOCAL_LIGHTHOUSE_PIN}) behind the SSRF egress guard",
    )
    parser.add_argument(
        "--categories",
        default=CATEGORY_ID,
        help=f"Comma-separated Lighthouse categories for --local mode (default: {CATEGORY_ID})",
    )
    parser.add_argument(
        "--api-key",
        help="Google API key (deprecated on CLI argv; prefer GOOGLE_API_KEY or --api-key-stdin)",
    )
    parser.add_argument(
        "--api-key-stdin",
        action="store_true",
        help="Read Google API key from stdin (avoids exposing key in process list)",
    )
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args()

    if not args.url and not args.from_json:
        parser.error("give a URL or --from-json")
    if args.api_key and args.api_key_stdin:
        parser.error("use either --api-key or --api-key-stdin, not both")

    try:
        categories = _parse_categories(args.categories)
    except ValueError as exc:
        parser.error(str(exc))

    reports = []
    if args.from_json:
        try:
            with open(args.from_json, encoding="utf-8-sig") as fh:  # PowerShell writes a BOM
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            parser.exit(1, f"Could not read {args.from_json}: {exc}\n")
        if not isinstance(data, dict):
            parser.exit(1, f"{args.from_json} is not a Lighthouse or PSI JSON object\n")
        reports.append(summarize(extract_lhr(data), "file", categories=categories))
    elif args.local:
        strategies = ["mobile", "desktop"] if args.strategy == "both" else [args.strategy]
        for strategy in strategies:
            try:
                lhr = run_local(args.url, strategy, categories=categories)
                reports.append(summarize(lhr, f"local-{strategy}", categories=categories))
            except (RuntimeError, ValueError) as exc:
                reports.append({"source": f"local-{strategy}", "requested_url": args.url,
                                "error": str(exc)})
    else:
        from google_auth import get_api_key
        cli_key: Optional[str] = None
        if args.api_key_stdin:
            cli_key = sys.stdin.readline().strip() or None
        elif args.api_key:
            print(
                "Warning: --api-key on the command line is deprecated and visible in "
                "process listings; prefer GOOGLE_API_KEY, ~/.config/claude-seo/google-api.json, "
                "or --api-key-stdin.",
                file=sys.stderr,
            )
            cli_key = args.api_key
        api_key = cli_key or get_api_key()
        strategies = ["mobile", "desktop"] if args.strategy == "both" else [args.strategy]
        for strategy in strategies:
            try:
                reports.append(summarize(run_psi(args.url, strategy, api_key), f"psi-{strategy}"))
            except (RuntimeError, ValueError) as exc:
                reports.append({"source": f"psi-{strategy}", "requested_url": args.url,
                                "error": str(exc)})

    output = reports[0] if len(reports) == 1 else {"results": reports}
    if args.json:
        print(json.dumps(output, indent=2))
    else:
        for report in reports:
            _print_text(report)
            print()
    sys.exit(1 if all(r.get("error") for r in reports) else 0)


if __name__ == "__main__":
    main()
