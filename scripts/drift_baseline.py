#!/usr/bin/env python3
"""
Capture an SEO baseline snapshot of a page's critical elements.

Stores title, meta tags, canonical, headings, schema/JSON-LD, OG tags,
and Core Web Vitals as a "known good" state in SQLite.

Usage:
    python drift_baseline.py <url> [--skip-cwv]

Output: JSON with baseline ID, timestamp, and captured elements.
Storage: ~/.cache/claude-seo/drift/baselines.db
"""

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

# ---------------------------------------------------------------------------
# Path setup: resolve scripts/ directory relative to this file
# ---------------------------------------------------------------------------
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
PYTHON = (sys.executable, "-I", "-X", "utf8")  # as the launcher starts a script: nothing is imported from the current folder
sys.path.insert(0, SCRIPTS_DIR)

from google_auth import validate_url  # noqa: E402

DB_DIR = os.path.expanduser("~/.cache/claude-seo/drift")
DB_PATH = os.path.join(DB_DIR, "baselines.db")

# UTM parameters to strip during URL normalization
UTM_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content"}


# ---------------------------------------------------------------------------
# URL normalization
# ---------------------------------------------------------------------------

def normalize_url(url: str) -> str:
    """
    Normalize a URL for consistent baseline matching.

    - Lowercase scheme and host
    - Strip default ports (80 for http, 443 for https)
    - Sort query parameters
    - Remove UTM parameters
    - Strip trailing slash (except bare domain)
    """
    parsed = urlparse(url)

    scheme = parsed.scheme.lower()
    hostname = (parsed.hostname or "").lower()

    # Strip default ports
    port = parsed.port
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        port = None

    netloc = f"[{hostname}]" if ":" in hostname else hostname
    if port:
        netloc = f"{netloc}:{port}"

    # Sort query params and strip UTM
    query_params = parse_qs(parsed.query, keep_blank_values=True)
    filtered = {k: v for k, v in sorted(query_params.items()) if k not in UTM_PARAMS}
    query = urlencode(filtered, doseq=True)

    # Strip trailing slash (but keep "/" for bare domain)
    path = parsed.path.rstrip("/") or "/"

    return urlunparse((scheme, netloc, path, parsed.params, query, ""))


def url_hash(url: str) -> str:
    """SHA-256 hash of normalized URL, truncated to 16 hex chars."""
    normalized = normalize_url(url)
    return hashlib.sha256(normalized.encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Database setup
# ---------------------------------------------------------------------------

def init_db() -> sqlite3.Connection:
    """Initialize the SQLite database and return a connection."""
    os.makedirs(DB_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    try:
        _init_schema(conn)
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS baselines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            url TEXT NOT NULL,
            url_hash TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            title TEXT,
            meta_description TEXT,
            canonical TEXT,
            robots TEXT,
            h1 TEXT,
            h2_json TEXT,
            h3_json TEXT,
            schema_json TEXT,
            og_json TEXT,
            cwv_json TEXT,
            html_hash TEXT,
            schema_hash TEXT,
            status_code INTEGER
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_url_hash ON baselines(url_hash)
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS comparisons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            url TEXT NOT NULL,
            url_hash TEXT NOT NULL,
            baseline_id INTEGER NOT NULL,
            timestamp TEXT NOT NULL,
            results_json TEXT NOT NULL,
            critical_count INTEGER DEFAULT 0,
            warning_count INTEGER DEFAULT 0,
            info_count INTEGER DEFAULT 0,
            FOREIGN KEY (baseline_id) REFERENCES baselines(id)
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_comp_url_hash ON comparisons(url_hash)
    """)
    conn.commit()


# ---------------------------------------------------------------------------
# Page fetching via existing scripts (SSRF-protected)
# ---------------------------------------------------------------------------

def fetch_page_data(url: str) -> dict:
    """
    Fetch and parse a page using the project's existing scripts.

    Returns dict with keys: status_code, html, parsed, error
    """
    result = {"status_code": None, "html": None, "parsed": None, "error": None}

    # Step 1: Fetch the page via fetch_page.py
    fetch_script = os.path.join(SCRIPTS_DIR, "fetch_page.py")
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".html",
            prefix="claude-seo-drift-",
            delete=False,
        ) as tmp:
            tmp_path = tmp.name

        proc = subprocess.run(
            [*PYTHON, fetch_script, url, "--output", tmp_path, "--overwrite", "--json", "--max-text", "1"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )

        try:
            metadata = json.loads(proc.stdout)
        except json.JSONDecodeError:
            metadata = None
        fetch_error = metadata.get("error") if isinstance(metadata, dict) else None
        if proc.returncode != 0 or fetch_error:
            error_msg = fetch_error or (proc.stderr or "").strip() or "Unknown fetch error"
            result["error"] = f"Fetch failed: {error_msg}"
            return result
        if not isinstance(metadata, dict):
            result["error"] = "Fetch did not return valid JSON metadata"
            return result
        result["status_code"] = metadata.get("status_code")
        # A size-limited fetch exits successfully so callers can inspect its
        # prefix. Drift requires the complete page before comparing or saving
        # it as a known-good baseline. JSON preview truncation is unrelated:
        # --output holds the full fetched HTML even with --max-text 1.
        if metadata.get("too_large"):
            result["error"] = "Fetch returned incomplete HTML: response exceeded the body size limit"
            return result
        if metadata.get("too_large") is not False or metadata.get("output_written") is not True:
            result["error"] = "Fetch did not confirm a complete saved HTML document"
            return result

        with open(tmp_path, "r", encoding="utf-8", errors="replace") as f:
            html_content = f.read()

        result["html"] = html_content

        # Relative resources belong to the final document after redirects,
        # not the originally requested URL.
        final_url = metadata.get("url") or url

        # Step 2: Parse the HTML via parse_html.py
        parse_script = os.path.join(SCRIPTS_DIR, "parse_html.py")
        proc = subprocess.run(
            [*PYTHON, parse_script, tmp_path, "--url", final_url, "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        result["error"] = "Page fetch or HTML parsing timed out"
        return result
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    if proc.returncode != 0:
        error_msg = proc.stderr.strip() if proc.stderr else "Unknown parse error"
        result["error"] = f"Parse failed: {error_msg}"
        return result

    try:
        result["parsed"] = json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        result["error"] = f"Failed to parse JSON output: {e}"

    return result


def fetch_cwv_data(url: str) -> dict | None:
    """
    Fetch Core Web Vitals via pagespeed_check.py.

    Returns CWV dict or None on failure.
    """
    psi_script = os.path.join(SCRIPTS_DIR, "pagespeed_check.py")
    try:
        proc = subprocess.run(
            [*PYTHON, psi_script, url, "--psi-only", "--strategy", "mobile", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
    except subprocess.TimeoutExpired:
        return None

    if proc.returncode != 0:
        return None

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None

    # Extract the key metrics
    psi = data.get("psi", {}).get("mobile", {})
    if psi.get("error"):
        return None

    cwv = {
        "performance_score": psi.get("lighthouse_scores", {}).get("performance"),
        "lab_metrics": psi.get("lab_metrics", {}),
        "field_metrics": psi.get("field_metrics", {}),
    }
    return cwv


# ---------------------------------------------------------------------------
# Hashing
# ---------------------------------------------------------------------------

def hash_content(content: str) -> str:
    """SHA-256 hash of content string."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Main baseline capture
# ---------------------------------------------------------------------------

def effective_robots(parsed: dict) -> str | None:
    """Combine generic and Googlebot directives for both sides of a comparison."""
    generic = parsed.get("meta_robots")
    googlebot = parsed.get("meta_googlebot")
    if not googlebot:
        return generic
    return f"{generic}, {googlebot}" if generic else googlebot


def capture_baseline(url: str, skip_cwv: bool = False) -> dict:
    """
    Capture a full SEO baseline for a URL.

    Args:
        url: The URL to baseline.
        skip_cwv: If True, skip Core Web Vitals fetch.

    Returns:
        Dict with baseline data or error.
    """
    # Validate URL (SSRF protection)
    if not validate_url(url):
        return {"error": "URL rejected: only public http/https URLs are accepted (SSRF protection)"}

    # Fetch and parse the page
    page_data = fetch_page_data(url)
    if page_data["error"]:
        return {"error": page_data["error"]}
    status = page_data["status_code"]
    if status is not None and status >= 400:
        return {"error": f"Cannot capture a baseline from HTTP {status}", "status_code": status}

    parsed = page_data["parsed"]
    if not parsed:
        return {"error": "No parsed data returned from HTML parser"}

    # Fetch CWV (optional)
    cwv_data = None
    if not skip_cwv:
        cwv_data = fetch_cwv_data(url)

    # Compute hashes
    html_content_hash = hash_content(page_data["html"]) if page_data["html"] else None
    schema_content = json.dumps(parsed.get("schema", []), sort_keys=True)
    schema_content_hash = hash_content(schema_content) if parsed.get("schema") else None

    # Prepare baseline record
    now = datetime.now(timezone.utc).isoformat()
    norm_url = normalize_url(url)
    uhash = url_hash(url)

    h1_list = parsed.get("h1", [])
    h1_text = h1_list[0] if h1_list else None

    baseline = {
        "url": norm_url,
        "url_hash": uhash,
        "timestamp": now,
        "title": parsed.get("title"),
        "meta_description": parsed.get("meta_description"),
        "canonical": parsed.get("canonical"),
        "robots": effective_robots(parsed),
        "h1": h1_text,
        "h2_json": json.dumps(parsed.get("h2", [])),
        "h3_json": json.dumps(parsed.get("h3", [])),
        "schema_json": json.dumps(parsed.get("schema", [])),
        "og_json": json.dumps(parsed.get("open_graph", {})),
        "cwv_json": json.dumps(cwv_data) if cwv_data else None,
        "html_hash": html_content_hash,
        "schema_hash": schema_content_hash,
        "status_code": page_data["status_code"],
    }

    # Store in SQLite
    conn = init_db()
    try:
        cursor = conn.execute(
            """
            INSERT INTO baselines (
                url, url_hash, timestamp, title, meta_description, canonical,
                robots, h1, h2_json, h3_json, schema_json, og_json, cwv_json,
                html_hash, schema_hash, status_code
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                baseline["url"],
                baseline["url_hash"],
                baseline["timestamp"],
                baseline["title"],
                baseline["meta_description"],
                baseline["canonical"],
                baseline["robots"],
                baseline["h1"],
                baseline["h2_json"],
                baseline["h3_json"],
                baseline["schema_json"],
                baseline["og_json"],
                baseline["cwv_json"],
                baseline["html_hash"],
                baseline["schema_hash"],
                baseline["status_code"],
            ),
        )
        conn.commit()
        baseline_id = cursor.lastrowid
    finally:
        conn.close()

    # Build summary output
    h2_count = len(parsed.get("h2", []))
    h3_count = len(parsed.get("h3", []))
    schema_count = len(parsed.get("schema", []))
    og_count = len(parsed.get("open_graph", {}))

    output = {
        "status": "ok",
        "baseline_id": baseline_id,
        "url": norm_url,
        "timestamp": now,
        "summary": {
            "title": baseline["title"],
            "meta_description": (
                baseline["meta_description"][:80] + "..."
                if baseline["meta_description"] and len(baseline["meta_description"]) > 80
                else baseline["meta_description"]
            ),
            "canonical": baseline["canonical"],
            "robots": baseline["robots"],
            "h1": baseline["h1"],
            "h2_count": h2_count,
            "h3_count": h3_count,
            "schema_count": schema_count,
            "og_tag_count": og_count,
            "cwv_captured": cwv_data is not None,
            "status_code": baseline["status_code"],
            "html_hash": html_content_hash[:12] + "..." if html_content_hash else None,
        },
    }

    return output


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Capture an SEO baseline snapshot for drift monitoring"
    )
    parser.add_argument("url", help="URL to baseline")
    parser.add_argument(
        "--skip-cwv",
        action="store_true",
        help="Skip Core Web Vitals fetch (faster, uses less API quota)",
    )

    args = parser.parse_args()
    result = capture_baseline(args.url, skip_cwv=args.skip_cwv)

    print(json.dumps(result, indent=2))

    if result.get("error"):
        sys.exit(1)


if __name__ == "__main__":
    main()
