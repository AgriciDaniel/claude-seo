#!/usr/bin/env python3
"""Deterministic BFS static site crawler for Stage 0 of /seo audit.

Crawls a target site within strict safety and size bounds, reusing
scripts/url_safety.py for all network requests and scripts/parse_html.py
for HTML extraction. Produces a deterministic, sorted crawl summary JSON
suitable for downstream audit stages and offline keyword discovery.

``meta.crawl_complete`` is true only when every page reachable by links was read
without an error or a limit, and every sitemap the site names was read in full.
``meta.sitemap_status`` is ``ok``, ``partial`` (some URLs were read), ``failed`` (no
URL was read), ``not_found`` (the site has none, which is not a failure) or
``not_checked``. ``meta.sitemap_errors`` lists what was not read, and
``meta.sitemap_capped`` says that a sitemap limit cut the list of URLs.

Usage:
    python crawl_site.py https://example.com --json
    python crawl_site.py https://example.com --max-pages 50 --max-depth 3 --output crawl-summary.json
    python crawl_site.py https://example.com --no-sitemap --json
    python crawl_site.py https://example.com --user-agent 'ExampleAuditBot/1.0' --json

``--user-agent`` is only for sites you are authorised to audit, for example a
site that allowlists your audit crawler by name. Never use it to get past a
block: a 403, a challenge page or a robots.txt rule stays the answer.
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import re
import sys
import time
import urllib.robotparser
import zlib
from collections import Counter, deque
from typing import Any, Callable, Optional, Union
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

try:
    from lxml import etree
except ImportError:
    etree = None  # type: ignore[assignment]

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import output_file  # noqa: E402
import parse_html as _parse_html  # noqa: E402
import requests  # noqa: E402
from url_safety import (  # noqa: E402
    DEFAULT_USER_AGENT,
    MAX_PAGE_BYTES,
    URLSafetyError,
    decode_body,
    read_bounded_until,
    safe_requests_get,
    validate_custom_headers,
    validate_url,
)

MAX_PAGES_CEILING = 500
MAX_REDIRECTS = 3
MAX_ROBOTS_BYTES = 1024 * 1024
MAX_SITEMAP_BYTES = 10 * 1024 * 1024
MAX_DECLARED_SITEMAPS = 10
MAX_SITEMAP_CHILDREN = 10
MAX_SITEMAP_URLS = 50_000
MAX_SITEMAP_ERROR_CHARS = 200
MAX_OUTLINKS_PER_PAGE = 2000
# Links looked at per page before robots.txt and the outlink cap. It bounds the
# robots.txt work a hostile page can cause; a page that hits it is reported.
MAX_LINKS_SCANNED_PER_PAGE = 20_000
THIN_WORD_THRESHOLD = 300
# A page with no title, no H1 and fewer words than this is an empty shell.
SHELL_WORD_THRESHOLD = 50
MAX_USER_AGENT_CHARS = 512
# Page-controlled strings are capped before they reach crawl-summary.json and stdout.
MAX_TITLE_CHARS = 512
MAX_DESCRIPTION_CHARS = 1024
MAX_H1_CHARS = 512
MAX_H1_COUNT = 10
MAX_ROBOTS_ERROR_CHARS = 200
ROBOTS_OK = "ok"
ROBOTS_RATE_LIMITED = "rate_limited"
ROBOTS_UNAVAILABLE_4XX = "unavailable_4xx"
ROBOTS_UNREACHABLE = "unreachable_disallow_all"
ROBOTS_SERVER_ERROR = "server_error_disallow_all"
ROBOTS_USER_AGENT = "ClaudeSEO"
SITEMAP_OK = "ok"
SITEMAP_PARTIAL = "partial"
SITEMAP_FAILED = "failed"
SITEMAP_NOT_FOUND = "not_found"
SITEMAP_NOT_CHECKED = "not_checked"

_UA_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
_TRACKING_PARAMS = frozenset({"fbclid", "gclid", "ref", "mc_cid", "mc_eid"})
# Session ids that servers write into the path for clients without cookies. A
# short "sid" can name a story or a station, so only a long value counts there.
_SESSION_PATH_PARAM_RE = re.compile(
    r";(?:(?:j|php)?sess(?:ion)?[_-]?id|aspsessionid[a-z]*|sid(?==[\w.!:~-]{16}))=[^;/]*", re.IGNORECASE
)
_SITEMAP_LINE_RE = re.compile(r"^\s*sitemap\s*:\s*(\S+)\s*$", re.IGNORECASE)
_SCHEME_PREFIX_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_NON_HTML_EXTENSIONS = frozenset(
    {
        ".jpg",
        ".jpeg",
        ".png",
        ".gif",
        ".webp",
        ".avif",
        ".svg",
        ".ico",
        ".bmp",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".rar",
        ".7z",
        ".mp4",
        ".mp3",
        ".webm",
        ".ogg",
        ".wav",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
        ".otf",
        ".css",
        ".js",
        ".mjs",
        ".map",
        ".xml",
        ".json",
        ".rss",
        ".atom",
        ".vtt",
        ".srt",
    }
)


def _strip_www(host: str) -> str:
    """Return lowercase host without a single leading 'www.'."""
    h = host.lower().rstrip(".")
    return h[4:] if h.startswith("www.") else h


def _norm_host(url: str) -> str:
    """Return lowercase hostname without trailing dot, or empty string."""
    try:
        return (urlparse(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def is_same_site_host(candidate_host: str, canonical_host: str) -> bool:
    """Allow exact match or apex <-> www equivalence only.

    Subdomains such as blog.example.com vs example.com return False, and
    third-party domains always return False.
    """
    cand = candidate_host.lower().rstrip(".")
    canon = canonical_host.lower().rstrip(".")
    if not cand or not canon:
        return False
    if cand == canon:
        return True
    return _strip_www(cand) == _strip_www(canon)


def _url_scheme_and_port(url: str) -> tuple[str, int]:
    """Return (scheme, effective_port) for an HTTP(S) URL."""
    parsed = urlparse(url)
    scheme = parsed.scheme.lower()
    try:
        port = parsed.port
    except ValueError:
        port = None
    eff_port = port if port is not None else (443 if scheme == "https" else 80)
    return scheme, eff_port


def _is_same_site_url(
    candidate_url: str,
    canonical_host: str,
    *,
    allowed_scheme: str,
    allowed_port: int,
    allow_https_upgrade: bool = False,
) -> bool:
    """Enforce same-site host, matching port, and no HTTPS->HTTP downgrade."""
    if not candidate_url or not isinstance(candidate_url, str):
        return False
    try:
        parsed = urlparse(candidate_url.strip())
        cand_port = parsed.port
    except ValueError:
        return False
    cand_scheme = parsed.scheme.lower()
    if cand_scheme not in ("http", "https"):
        return False
    cand_host = (parsed.hostname or "").lower().rstrip(".")
    if not is_same_site_host(cand_host, canonical_host):
        return False
    eff_port = cand_port if cand_port is not None else (443 if cand_scheme == "https" else 80)

    if allowed_scheme == "https" and cand_scheme == "http":
        return False

    if cand_scheme == allowed_scheme:
        return eff_port == allowed_port

    if allow_https_upgrade and allowed_scheme == "http" and cand_scheme == "https":
        return (allowed_port == 80 and eff_port == 443) or eff_port == allowed_port

    return False


def _normalize_url_impl(url: str, *, preserve_trailing_slash: bool) -> Optional[str]:
    """Normalize an HTTP(S) URL, optionally preserving a single trailing slash."""
    if not url or not isinstance(url, str):
        return None
    try:
        parsed = urlparse(url.strip())
        port = parsed.port
    except ValueError:
        return None

    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        return None
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return None

    display_host = f"[{host}]" if ":" in host else host
    default_port = 443 if scheme == "https" else 80
    netloc = f"{display_host}:{port}" if port and port != default_port else display_host

    params = _SESSION_PATH_PARAM_RE.sub("", f";{parsed.params}")[1:]
    path = re.sub(r"/{2,}", "/", _SESSION_PATH_PARAM_RE.sub("", parsed.path) or "/")
    if not path.startswith("/"):
        path = "/" + path
    if not preserve_trailing_slash and len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/") or "/"

    kept_params: list[tuple[str, str]] = []
    if parsed.query:
        for key, value in parse_qsl(parsed.query, keep_blank_values=True):
            lower_key = key.lower()
            if lower_key.startswith("utm_") or lower_key in _TRACKING_PARAMS:
                continue
            kept_params.append((key, value))
    kept_params.sort(key=lambda item: (item[0], item[1]))
    query = urlencode(kept_params, doseq=True)

    return urlunparse((scheme, netloc, path, params, query, ""))


def normalize_url(url: str) -> Optional[str]:
    """Deterministically normalize an HTTP(S) URL for deduplication.

    Strips fragments, drops tracking parameters (utm_*, fbclid, gclid, ref,
    mc_cid, mc_eid) and session ids in the path, sorts remaining query
    parameters, collapses repeated path slashes, and strips trailing slashes on
    non-root paths while preserving '/'.
    """
    return _normalize_url_impl(url, preserve_trailing_slash=False)


def _prepare_fetch_url(url: str) -> Optional[str]:
    """Prepare a resolved HTTP(S) URL for fetching while preserving trailing slashes."""
    return _normalize_url_impl(url, preserve_trailing_slash=True)


def _origin_of(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    display_host = f"[{host}]" if ":" in host else host
    default_port = 443 if parsed.scheme.lower() == "https" else 80
    try:
        port = parsed.port
    except ValueError:
        port = None
    netloc = f"{display_host}:{port}" if port and port != default_port else display_host
    return f"{parsed.scheme.lower()}://{netloc}"


def _looks_like_non_html_path(url: str) -> bool:
    try:
        path = urlparse(url).path.lower()
    except ValueError:
        return False
    _, ext = os.path.splitext(path)
    return ext in _NON_HTML_EXTENSIONS


def _is_html_response(content_type: str, body_bytes: bytes) -> bool:
    ct = (content_type or "").split(";", 1)[0].strip().lower()
    if ct in ("text/html", "application/xhtml+xml"):
        return True
    if ct and not ct.startswith("text/html"):
        return False
    head = body_bytes[:256].lstrip().lower()
    return head.startswith((b"<!doctype html", b"<html", b"<head", b"<body", b"<title"))


def _extract_schema_types(schema_items: list[Any]) -> list[str]:
    types: set[str] = set()
    for item in schema_items:
        if not isinstance(item, dict):
            continue
        raw_type = item.get("@type")
        if isinstance(raw_type, str) and raw_type.strip():
            types.add(raw_type.strip())
        elif isinstance(raw_type, list):
            for entry in raw_type:
                if isinstance(entry, str) and entry.strip():
                    types.add(entry.strip())
    return sorted(types)


class _LiveFetcher:
    """Marks a live crawl that sends extra request headers (``--user-agent``)."""

    def __init__(self, extra_headers: dict[str, str]) -> None:
        self.extra_headers = extra_headers


class _RobotsGate:
    """robots.txt rules for this crawler plus the names in a custom User-Agent.

    A URL must be allowed for ``ClaudeSEO`` and also for every group that names
    a token of the custom User-Agent, so the option can only add rules, never
    lift one.
    """

    def __init__(self, parser: urllib.robotparser.RobotFileParser, user_agent: Optional[str]) -> None:
        self._parser = parser
        tokens = dict.fromkeys(_UA_TOKEN_RE.findall(user_agent or ""))
        self._named = [t for t in tokens if any(entry.applies_to(t) for entry in parser.entries)]

    def can_fetch(self, user_agent: str, url: str) -> bool:
        return all(self._parser.can_fetch(agent, url) for agent in [user_agent, *self._named])


Fetcher = Union[Callable[..., dict[str, Any]], _LiveFetcher, None]


def _validated_user_agent(user_agent: Optional[str]) -> Optional[str]:
    """Return a clean custom User-Agent, or None when the option is not used."""
    if user_agent is None:
        return None
    clean = validate_custom_headers({"User-Agent": user_agent})["User-Agent"]
    if not clean:
        raise ValueError("--user-agent must not be empty")
    if not clean.isascii():
        raise ValueError("--user-agent must contain ASCII characters only")
    if len(clean) > MAX_USER_AGENT_CHARS:
        raise ValueError(f"--user-agent must be at most {MAX_USER_AGENT_CHARS} characters")
    return clean


def _live_fetch(
    url: str,
    timeout: int,
    max_bytes: int,
    deadline: float,
    extra_headers: Optional[dict[str, str]] = None,
) -> dict[str, Any]:
    """Perform a single non-redirecting bounded GET through url_safety."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return {"status": None, "headers": {}, "body": b"", "url": url, "error": "crawl timeout exceeded"}

    req_timeout = max(1.0, min(float(timeout), remaining))
    req_deadline = min(deadline, time.monotonic() + max(req_timeout * 2.0, 5.0))
    header_kwargs: dict[str, Any] = {"extra_headers": extra_headers} if extra_headers else {}
    resp = safe_requests_get(
        url,
        timeout=req_timeout,
        allow_redirects=False,
        stream=True,
        **header_kwargs,
    )
    try:
        raw, too_large, timed_out = read_bounded_until(resp, max_bytes, req_deadline)
        headers = {k: v for k, v in resp.headers.items()}
        return {
            "status": resp.status_code,
            "headers": headers,
            "body": raw,
            "url": resp.url or url,
            "too_large": too_large,
            "timed_out": timed_out,
            "error": "read deadline exceeded" if timed_out else None,
        }
    finally:
        resp.close()


def _invoke_fetcher(
    url: str,
    *,
    timeout: int,
    max_bytes: int,
    deadline: float,
    fetcher: Fetcher,
) -> dict[str, Any]:
    """Validate URL safety and fetch one HTTP response without auto-redirects."""
    if not validate_url(url):
        return {
            "status": None,
            "headers": {},
            "body": b"",
            "url": url,
            "error": "url_safety: blocked or invalid URL",
        }
    if time.monotonic() >= deadline:
        return {
            "status": None,
            "headers": {},
            "body": b"",
            "url": url,
            "error": "crawl timeout exceeded",
        }
    try:
        if fetcher is None:
            return _live_fetch(url, timeout, max_bytes, deadline)
        if isinstance(fetcher, _LiveFetcher):
            return _live_fetch(url, timeout, max_bytes, deadline, fetcher.extra_headers)
        raw_res = fetcher(url)
        if not isinstance(raw_res, dict):
            return {"status": None, "headers": {}, "body": b"", "url": url, "error": "invalid fetcher response"}
        body = raw_res.get("body", b"")
        if isinstance(body, str):
            body = body.encode("utf-8")
        too_large = len(body) > max_bytes
        if too_large:
            body = body[:max_bytes]
        return {
            "status": raw_res.get("status"),
            "headers": dict(raw_res.get("headers") or {}),
            "body": body,
            "url": raw_res.get("url") or url,
            "too_large": too_large,
            "error": raw_res.get("error"),
        }
    except URLSafetyError as exc:
        return {"status": None, "headers": {}, "body": b"", "url": url, "error": f"url_safety: {exc}"}
    except requests.exceptions.RequestException as exc:
        return {"status": None, "headers": {}, "body": b"", "url": url, "error": str(exc)}
    except Exception as exc:  # pragma: no cover - defensive guard for custom fetchers
        return {"status": None, "headers": {}, "body": b"", "url": url, "error": str(exc)}


def _header_get(headers: dict[str, str], name: str) -> str:
    lower_name = name.lower()
    for key, val in headers.items():
        if key.lower() == lower_name:
            return val
    return ""


def _fetch_with_redirects(
    url: str,
    *,
    allowed_host: str,
    allowed_scheme: str = "",
    allowed_port: Optional[int] = None,
    robots_allow: Optional[Callable[[str], bool]] = None,
    timeout: int,
    max_bytes: int,
    deadline: float,
    fetcher: Fetcher,
    max_redirects: int = MAX_REDIRECTS,
) -> dict[str, Any]:
    """Follow up to max_redirects hops safely within allowed_host, scheme/port, and robots.txt."""
    current = url
    chain = [url]
    hops = 0
    inferred_scheme, inferred_port = _url_scheme_and_port(url)
    current_scheme = allowed_scheme or inferred_scheme
    current_port = allowed_port if allowed_port is not None else inferred_port

    while True:
        res = _invoke_fetcher(
            current,
            timeout=timeout,
            max_bytes=max_bytes,
            deadline=deadline,
            fetcher=fetcher,
        )
        status = res.get("status")
        if res.get("error") or status is None:
            return {
                "status": status,
                "final_url": current,
                "headers": res.get("headers", {}),
                "body": res.get("body", b""),
                "redirect_hops": hops,
                "chain": chain,
                "error": res.get("error") or "no status returned",
            }

        if status in (301, 302, 303, 307, 308):
            location = _header_get(res.get("headers", {}), "location").strip()
            if not location:
                return {
                    "status": status,
                    "final_url": current,
                    "headers": res.get("headers", {}),
                    "body": res.get("body", b""),
                    "redirect_hops": hops,
                    "chain": chain,
                    "error": None,
                }
            try:
                next_url = urljoin(current, location)
            except ValueError as exc:
                return {
                    "status": status, "final_url": current, "headers": res.get("headers", {}),
                    "body": b"", "redirect_hops": hops, "chain": chain,
                    "error": f"invalid redirect location: {exc}",
                }
            next_host = _norm_host(next_url)
            if not _is_same_site_url(
                next_url,
                allowed_host,
                allowed_scheme=current_scheme,
                allowed_port=current_port,
                allow_https_upgrade=True,
            ):
                return {
                    "status": status,
                    "final_url": current,
                    "headers": res.get("headers", {}),
                    "body": b"",
                    "redirect_hops": hops,
                    "chain": chain + [next_url],
                    "error": f"cross-origin or scheme/port redirect refused: {next_host or next_url}",
                }
            if hops < max_redirects and robots_allow is not None and not robots_allow(next_url):
                return {
                    "status": status,
                    "final_url": current,
                    "headers": res.get("headers", {}),
                    "body": b"",
                    "redirect_hops": hops,
                    "chain": chain + [next_url],
                    "robots_blocked": True,
                    "error": f"robots.txt disallowed redirect target: {next_url}",
                }
            if hops >= max_redirects:
                return {
                    "status": status,
                    "final_url": current,
                    "headers": res.get("headers", {}),
                    "body": b"",
                    "redirect_hops": hops + 1,
                    "chain": chain + [next_url],
                    "error": f"redirect limit exceeded ({max_redirects})",
                }
            hops += 1
            chain.append(next_url)
            current = next_url
            current_scheme, current_port = _url_scheme_and_port(next_url)
            continue

        return {
            "status": status,
            "final_url": res.get("url") or current,
            "headers": res.get("headers", {}),
            "body": res.get("body", b""),
            "redirect_hops": hops,
            "chain": chain,
            "too_large": bool(res.get("too_large")),
            "error": None,
        }


def _cap_text(value: Any, limit: int) -> tuple[Optional[str], bool]:
    """Return (value cut to limit characters, whether it was cut); non-strings become None."""
    if not isinstance(value, str):
        return None, False
    if len(value) <= limit:
        return value, False
    return value[:limit], True


def _parse_robots(
    origin: str,
    *,
    canonical_host: str,
    canonical_scheme: str,
    canonical_port: int,
    timeout: int,
    deadline: float,
    fetcher: Fetcher,
) -> tuple[urllib.robotparser.RobotFileParser, list[str], dict[str, Any]]:
    """Fetch and parse /robots.txt, returning (RobotFileParser, declared_sitemaps, outcome).

    A 429 pauses this origin. Other 4xx responses mean no rules (allow), while an
    HTTP 5xx response or an unreachable file (network error, timeout, refused or
    excessive redirects) fails closed (disallow crawling). ``outcome`` records
    which case applied as {"status", "http_status", "error"}, and
    "sitemaps_capped" when the file names more than MAX_DECLARED_SITEMAPS.
    """
    rp = urllib.robotparser.RobotFileParser()
    robots_url = f"{origin}/robots.txt"
    rp.set_url(robots_url)
    declared_sitemaps: list[str] = []

    res = _fetch_with_redirects(
        robots_url,
        allowed_host=canonical_host,
        allowed_scheme=canonical_scheme,
        allowed_port=canonical_port,
        timeout=timeout,
        max_bytes=MAX_ROBOTS_BYTES,
        deadline=deadline,
        fetcher=fetcher,
    )
    status = res.get("status")
    if isinstance(status, bool) or not isinstance(status, int):
        status = None
    error = res.get("error")
    outcome: dict[str, Any] = {
        "status": ROBOTS_OK,
        "http_status": status,
        "error": str(error)[:MAX_ROBOTS_ERROR_CHARS] if error else None,
        "sitemaps_capped": False,
    }
    if status == 429:
        outcome["status"] = ROBOTS_RATE_LIMITED
        outcome["retry_after"] = _header_get(res.get("headers", {}), "Retry-After")[:MAX_ROBOTS_ERROR_CHARS] or None
        rp.parse(["User-agent: *", "Disallow: /"])
        return rp, declared_sitemaps, outcome
    if status is not None and 500 <= status <= 599:
        outcome["status"] = ROBOTS_SERVER_ERROR
        rp.parse(["User-agent: *", "Disallow: /"])
        return rp, declared_sitemaps, outcome
    if error or status is None or not (200 <= status <= 299 or 400 <= status <= 499):
        # Unreachable: network error, timeout, read deadline, refused or excessive
        # redirects, or a response that is neither a success nor a 4xx.
        outcome["status"] = ROBOTS_UNREACHABLE
        if not outcome["error"]:
            outcome["error"] = f"unexpected robots.txt response status {status}"
        rp.parse(["User-agent: *", "Disallow: /"])
        return rp, declared_sitemaps, outcome
    if status != 200:
        if status >= 400:
            outcome["status"] = ROBOTS_UNAVAILABLE_4XX
        rp.parse([])
        return rp, declared_sitemaps, outcome

    text = decode_body(res.get("body", b""), _header_get(res.get("headers", {}), "content-type"))
    if text.startswith("\ufeff"):
        text = text[1:]
    lines = text.splitlines()
    rp.parse(lines)

    for raw_line in lines:
        line = raw_line.split("#", 1)[0]
        match = _SITEMAP_LINE_RE.match(line)
        if match:
            sm_url = match.group(1).strip()
            if sm_url not in declared_sitemaps:
                if len(declared_sitemaps) >= MAX_DECLARED_SITEMAPS:
                    outcome["sitemaps_capped"] = True
                    break
                declared_sitemaps.append(sm_url)
    return rp, declared_sitemaps, outcome


def _decompress_gzip_bounded(
    data: bytes, max_bytes: int = MAX_SITEMAP_BYTES
) -> Optional[bytes]:
    """Stream-decompress gzipped bytes up to max_bytes, refusing zip bombs."""
    chunks: list[bytes] = []
    total = 0
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb") as gz:
            while True:
                chunk = gz.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    return None
                chunks.append(chunk)
    except (OSError, EOFError, ValueError, zlib.error):
        return None
    return b"".join(chunks)


def _parse_sitemap_xml(
    content: bytes, source_url: str = "", problems: Optional[list[str]] = None
) -> tuple[list[str], list[str]]:
    """Safely parse sitemap XML (or bounded .xml.gz) bytes into (page_urls, child_sitemap_urls).

    ``problems`` collects why a file could not be read, because an empty result
    also stands for a valid sitemap without entries. One URL more than
    MAX_SITEMAP_URLS may come back, so the caller can tell that the file was cut.
    """

    def unreadable(reason: str) -> tuple[list[str], list[str]]:
        if problems is not None:
            problems.append(reason)
        return [], []

    if not content:
        return unreadable("empty response")
    is_gzip = content.startswith(b"\x1f\x8b") or (
        bool(source_url) and source_url.lower().split("?", 1)[0].endswith(".gz")
    )
    if is_gzip:
        if not content.startswith(b"\x1f\x8b"):
            # Declared .gz URL that did not return gzip magic bytes; try raw XML fallback below.
            pass
        else:
            decompressed = _decompress_gzip_bounded(content, MAX_SITEMAP_BYTES)
            if decompressed is None:
                return unreadable("gzip data is damaged or too large")
            content = decompressed
    if not content or not content.strip():
        return unreadable("empty response")
    if b"<!DOCTYPE" in content[:4096].upper():
        return unreadable("not a sitemap (it has a DOCTYPE)")
    stripped = content.removeprefix(b"\xef\xbb\xbf").lstrip()
    if not stripped.startswith(b"<"):
        lines = [ln.strip() for ln in stripped.decode("utf-8", errors="replace").splitlines() if ln.strip()]
        urls = [ln for ln in lines if ln.startswith(("http://", "https://"))]
        if not urls:
            return unreadable("not a sitemap (no URL in the text)")
        return urls[: MAX_SITEMAP_URLS + 1], []

    if etree is None:
        return unreadable("lxml is not installed")

    try:
        parser = etree.XMLParser(
            resolve_entities=False,
            no_network=True,
            load_dtd=False,
            recover=False,
            huge_tree=False,
        )
        root = etree.fromstring(content, parser=parser)
    except (etree.XMLSyntaxError, ValueError):
        return unreadable("not valid XML")

    local = etree.QName(root).localname.lower()
    pages: list[str] = []
    children: list[str] = []
    if local == "urlset":
        for node in root:
            if not isinstance(node.tag, str) or node.tag.rsplit("}", 1)[-1].lower() != "url":
                continue
            for child in node:
                if isinstance(child.tag, str) and child.tag.rsplit("}", 1)[-1].lower() == "loc":
                    loc = (child.text or "").strip()
                    if loc:
                        pages.append(loc)
                    break
            if len(pages) > MAX_SITEMAP_URLS:
                break
    elif local == "sitemapindex":
        for node in root:
            if not isinstance(node.tag, str) or node.tag.rsplit("}", 1)[-1].lower() != "sitemap":
                continue
            for child in node:
                if isinstance(child.tag, str) and child.tag.rsplit("}", 1)[-1].lower() == "loc":
                    loc = (child.text or "").strip()
                    if loc:
                        children.append(loc)
                    break
    else:
        return unreadable("not a sitemap (unknown root element)")
    return pages, children


def _discover_sitemap_urls(
    origin: str,
    *,
    canonical_host: str,
    canonical_scheme: str,
    canonical_port: int,
    declared_sitemaps: list[str],
    timeout: int,
    deadline: float,
    fetcher: Fetcher,
) -> tuple[set[str], dict[str, Any]]:
    """Fetch sitemaps from robots.txt declarations or /sitemap.xml.

    Returns (normalized same-site URLs, {"status", "capped", "errors"}). A sitemap
    that robots.txt or an index names and that was not read is an error.
    /sitemap.xml is only a guess: a 404, a 410 or an HTML page there means that the
    site has no sitemap, and when robots.txt names one the guess is not judged.
    """

    def on_https(sitemap_url: str) -> str:
        # An http:// line on an https:// site names the same file.
        if canonical_scheme == "https" and sitemap_url.lower().startswith("http://"):
            return "https://" + sitemap_url[len("http://"):]
        return sitemap_url

    candidates: list[str] = list(dict.fromkeys(map(on_https, declared_sitemaps[:MAX_DECLARED_SITEMAPS])))
    default_sm = f"{origin}/sitemap.xml"
    guess = None if default_sm in candidates else default_sm
    if guess:
        candidates.append(guess)
    errors: list[dict[str, str]] = []
    read_count = 0
    capped = False

    def failed(sitemap_url: str, reason: str) -> None:
        if sitemap_url == guess and declared_sitemaps:
            return
        errors.append(
            {"url": sitemap_url[:MAX_SITEMAP_ERROR_CHARS], "error": reason[:MAX_SITEMAP_ERROR_CHARS]}
        )

    seen_sitemaps: set[str] = set()
    page_urls: set[str] = set()
    child_queue: list[str] = []

    for candidate in candidates:
        if len(page_urls) >= MAX_SITEMAP_URLS:
            capped = True
            break
        if candidate in seen_sitemaps:
            continue
        if not _is_same_site_url(
            candidate,
            canonical_host,
            allowed_scheme=canonical_scheme,
            allowed_port=canonical_port,
            allow_https_upgrade=True,
        ):
            failed(candidate, "not fetched: another host, scheme or port")
            continue
        seen_sitemaps.add(candidate)
        res = _fetch_with_redirects(
            candidate,
            allowed_host=canonical_host,
            allowed_scheme=canonical_scheme,
            allowed_port=canonical_port,
            timeout=timeout,
            max_bytes=MAX_SITEMAP_BYTES,
            deadline=deadline,
            fetcher=fetcher,
        )
        if candidate == guess and res.get("status") in (404, 410):
            continue
        if res.get("error") or res.get("status") != 200:
            failed(candidate, str(res.get("error") or f"HTTP {res.get('status')}"))
            continue
        problems: list[str] = []
        pages, children = _parse_sitemap_xml(res.get("body", b""), source_url=candidate, problems=problems)
        if problems:
            content_type = _header_get(res.get("headers", {}), "content-type")
            if candidate == guess and _is_html_response(content_type, res.get("body", b"")):
                continue  # a site without a sitemap that answers every address with a page
            failed(candidate, problems[0])
            capped = capped or bool(res.get("too_large"))
            continue
        read_count += 1
        capped = capped or bool(res.get("too_large"))
        for loc in pages:
            if len(page_urls) >= MAX_SITEMAP_URLS:
                capped = True
                break
            if _is_same_site_url(
                loc,
                canonical_host,
                allowed_scheme=canonical_scheme,
                allowed_port=canonical_port,
                allow_https_upgrade=True,
            ):
                norm = normalize_url(loc)
                if norm:
                    page_urls.add(norm)
        for child in map(on_https, children):
            if child in seen_sitemaps or child in child_queue:
                continue
            if len(child_queue) >= MAX_SITEMAP_CHILDREN:
                capped = True
                break
            child_queue.append(child)

    for child in child_queue[:MAX_SITEMAP_CHILDREN]:
        if len(page_urls) >= MAX_SITEMAP_URLS:
            capped = True
            break
        if child in seen_sitemaps:
            continue
        if not _is_same_site_url(
            child,
            canonical_host,
            allowed_scheme=canonical_scheme,
            allowed_port=canonical_port,
            allow_https_upgrade=True,
        ):
            failed(child, "not fetched: another host, scheme or port")
            continue
        seen_sitemaps.add(child)
        res = _fetch_with_redirects(
            child,
            allowed_host=canonical_host,
            allowed_scheme=canonical_scheme,
            allowed_port=canonical_port,
            timeout=timeout,
            max_bytes=MAX_SITEMAP_BYTES,
            deadline=deadline,
            fetcher=fetcher,
        )
        if res.get("error") or res.get("status") != 200:
            failed(child, str(res.get("error") or f"HTTP {res.get('status')}"))
            continue
        problems: list[str] = []
        pages, nested = _parse_sitemap_xml(res.get("body", b""), source_url=child, problems=problems)
        if nested:
            problems.append("a sitemap index inside a sitemap index is not read")
        if res.get("too_large"):
            capped = True
        if problems:
            failed(child, problems[0])
            continue
        read_count += 1
        for loc in pages:
            if len(page_urls) >= MAX_SITEMAP_URLS:
                capped = True
                break
            if _is_same_site_url(
                loc,
                canonical_host,
                allowed_scheme=canonical_scheme,
                allowed_port=canonical_port,
                allow_https_upgrade=True,
            ):
                norm = normalize_url(loc)
                if norm:
                    page_urls.add(norm)

    if errors:
        status = SITEMAP_PARTIAL if page_urls else SITEMAP_FAILED
    else:
        status = SITEMAP_OK if read_count else SITEMAP_NOT_FOUND
    return page_urls, {"status": status, "capped": capped, "errors": errors}


def crawl_site(
    start_url: str,
    *,
    max_pages: int = 100,
    max_depth: int = 4,
    timeout: int = 15,
    include_sitemap: bool = True,
    fetcher: Fetcher = None,
    user_agent: Optional[str] = None,
) -> dict[str, Any]:
    """Run a deterministic BFS static crawl of start_url.

    Args:
        start_url: Entry URL to crawl.
        max_pages: Maximum pages to fetch (hard-capped at 500).
        max_depth: Maximum BFS link depth from start_url.
        timeout: Per-request timeout in seconds.
        include_sitemap: Discover sitemap URLs to detect orphans and uncrawled URLs.
        fetcher: Optional mock callable(url) -> {"status", "headers", "body", "url"}
            for offline tests without network access.
        user_agent: Opt-in User-Agent for every request of this crawl. Only for
            sites you are authorised to audit, never to get past a block.

    Raises:
        URLSafetyError: the start URL is unsafe or invalid.
        ValueError: the user agent is empty or not a valid header value.
    """
    custom_user_agent = _validated_user_agent(user_agent)
    if custom_user_agent and fetcher is None:
        fetcher = _LiveFetcher({"User-Agent": custom_user_agent})

    raw_start = (start_url or "").strip()
    if raw_start and not _SCHEME_PREFIX_RE.match(raw_start):
        raw_start = f"https://{raw_start}"

    if not validate_url(raw_start):
        raise URLSafetyError(f"Unsafe or invalid start URL: {start_url!r}")

    norm_start = normalize_url(raw_start)
    fetch_start = _prepare_fetch_url(raw_start)
    if not norm_start or not fetch_start:
        raise URLSafetyError(f"Could not normalize start URL: {start_url!r}")

    bounded_max_pages = max(1, min(int(max_pages), MAX_PAGES_CEILING))
    bounded_max_depth = max(0, int(max_depth))
    bounded_timeout = max(1, int(timeout))
    crawl_budget_seconds = max(float(bounded_timeout) * 4.0, min(float(bounded_max_pages) * 3.0, 300.0))
    deadline = time.monotonic() + crawl_budget_seconds
    max_queue_size = max(bounded_max_pages * 10, 1000)

    start_host = _norm_host(norm_start)
    start_scheme, start_port = _url_scheme_and_port(fetch_start)
    start_origin = _origin_of(fetch_start)

    # Only page requests consult this cache. Fetching robots.txt itself must
    # never recurse into the page redirect policy.
    gates: dict[str, tuple[_RobotsGate, list[str], dict[str, Any]]] = {}

    def _rules(origin: str):
        if origin not in gates:
            scheme, port = _url_scheme_and_port(origin)
            parser, sitemaps, outcome = _parse_robots(
                origin,
                canonical_host=_norm_host(origin),
                canonical_scheme=scheme,
                canonical_port=port,
                timeout=bounded_timeout,
                deadline=deadline,
                fetcher=fetcher,
            )
            gates[origin] = _RobotsGate(parser, custom_user_agent), sitemaps, outcome
        return gates[origin]

    def _allowed_by_origin(url: str) -> bool:
        gate, _, _ = _rules(_origin_of(url))
        norm = normalize_url(url)
        return gate.can_fetch(ROBOTS_USER_AGENT, url) and (
            not norm or norm == url or gate.can_fetch(ROBOTS_USER_AGENT, norm)
        )

    robots, declared_sitemaps, robots_outcome = _rules(start_origin)
    first_res: Optional[dict[str, Any]] = None
    if robots.can_fetch(ROBOTS_USER_AGENT, fetch_start) and robots.can_fetch(ROBOTS_USER_AGENT, norm_start):
        # Probe the entry URL so apex <-> www canonical host is established.
        first_res = _fetch_with_redirects(
            fetch_start,
            allowed_host=start_host,
            allowed_scheme=start_scheme,
            allowed_port=start_port,
            robots_allow=_allowed_by_origin,
            timeout=bounded_timeout,
            max_bytes=MAX_PAGE_BYTES,
            deadline=deadline,
            fetcher=fetcher,
        )
        initial_final_norm = normalize_url(first_res["final_url"]) or norm_start
        canonical_host = _norm_host(initial_final_norm) or start_host
        canonical_scheme, canonical_port = _url_scheme_and_port(initial_final_norm)
        canonical_origin = _origin_of(initial_final_norm)
        if first_res.get("robots_blocked"):
            _, _, robots_outcome = _rules(_origin_of(first_res["chain"][-1]))
        elif canonical_origin != start_origin:
            _, declared_sitemaps, robots_outcome = _rules(canonical_origin)
    else:
        initial_final_norm = norm_start
        canonical_host = start_host
        canonical_scheme, canonical_port = start_scheme, start_port
        canonical_origin = start_origin

    sitemap_urls: set[str] = set()
    sitemap_outcome: dict[str, Any] = {"status": SITEMAP_NOT_CHECKED, "capped": False, "errors": []}
    if include_sitemap and first_res is not None and not first_res.get("robots_blocked"):
        sitemap_urls, sitemap_outcome = _discover_sitemap_urls(
            canonical_origin,
            canonical_host=canonical_host,
            canonical_scheme=canonical_scheme,
            canonical_port=canonical_port,
            declared_sitemaps=declared_sitemaps,
            timeout=bounded_timeout,
            deadline=deadline,
            fetcher=fetcher,
        )
        sitemap_outcome["capped"] = sitemap_outcome["capped"] or robots_outcome["sitemaps_capped"]

    queue: deque[tuple[str, str, int]] = deque()
    queued: set[str] = set()
    visited: set[str] = set()
    pages_by_url: dict[str, dict[str, Any]] = {}
    inlinks_map: dict[str, set[str]] = {}
    link_edges: list[tuple[str, str]] = []
    redirect_chains: list[dict[str, Any]] = []
    robots_blocked: set[str] = set()  # each URL once, however many pages link to it
    robots_decisions: dict[tuple[str, str], bool] = {}
    errors_count = 0
    queue_capped = False
    outlinks_capped = False
    pages_cut = 0  # pages over MAX_PAGE_BYTES: links behind the cut were not seen
    depth_limited = False
    timed_out = bool(first_res and first_res.get("error") == "crawl timeout exceeded")

    def _robots_allows(target_norm: str, target_fetch: str) -> bool:
        key = (target_norm, target_fetch)
        if key not in robots_decisions:
            robots_decisions[key] = _allowed_by_origin(target_fetch)
        return robots_decisions[key]

    def _record_and_expand(page_url: str, depth: int, res: dict[str, Any]) -> None:
        nonlocal errors_count, queue_capped, outlinks_capped, pages_cut, depth_limited, timed_out
        visited.add(page_url)
        final_norm = normalize_url(res["final_url"]) or page_url
        already_seen_final = final_norm in visited and final_norm != page_url
        visited.add(final_norm)
        queued.add(final_norm)

        status = res.get("status")
        err_msg = res.get("error")
        if err_msg:
            errors_count += 1

        hops = int(res.get("redirect_hops") or 0)
        chain = list(res.get("chain") or [page_url])
        if hops >= 2 or (err_msg and "redirect limit exceeded" in str(err_msg)):
            redirect_chains.append(
                {
                    "url": page_url,
                    "final_url": final_norm,
                    "hops": hops,
                    "chain": chain,
                }
            )

        title: Optional[str] = None
        meta_description: Optional[str] = None
        h1_list: list[str] = []
        h1_count = 0
        title_len = 0
        desc_len = 0
        truncated_fields: list[str] = []
        word_count = 0
        canonical: Optional[str] = None
        images_total = 0
        images_content_total = 0
        images_missing_alt = 0
        images_control_missing_alt = 0
        schema_types: list[str] = []
        ai_directives_count = 0
        outlink_targets: set[str] = set()
        outlink_fetch_urls: dict[str, str] = {}
        blocked_targets: set[str] = set()
        is_html = False

        headers = res.get("headers") or {}
        body_bytes = res.get("body") or b""
        content_type = _header_get(headers, "content-type")

        if (
            status is not None
            and 200 <= status < 300
            and not err_msg
            and _is_html_response(content_type, body_bytes)
        ):
            try:
                html_text = decode_body(body_bytes, content_type)
                parsed = _parse_html.parse_html(html_text, base_url=res["final_url"])
                is_html = True
            except Exception as exc:
                parsed = None
                err_msg = f"html parse error: {exc}"
                errors_count += 1

            if res.get("too_large"):
                pages_cut += 1
                truncated_fields.append("body")

            if parsed is not None:
                title_len = len(parsed.get("title") or "")
                desc_len = len(parsed.get("meta_description") or "")
                title, title_cut = _cap_text(parsed.get("title"), MAX_TITLE_CHARS)
                meta_description, desc_cut = _cap_text(
                    parsed.get("meta_description"), MAX_DESCRIPTION_CHARS
                )
                raw_h1 = list(parsed.get("h1") or [])
                h1_count = len(raw_h1)
                h1_capped = [_cap_text(h, MAX_H1_CHARS) for h in raw_h1[:MAX_H1_COUNT]]
                h1_list = [h for h, _ in h1_capped if h is not None]
                if title_cut:
                    truncated_fields.append("title")
                if desc_cut:
                    truncated_fields.append("meta_description")
                if h1_count > MAX_H1_COUNT or any(cut for _, cut in h1_capped):
                    truncated_fields.append("h1")
                word_count = int(parsed.get("word_count") or 0)
                canonical = parsed.get("canonical")

                images = parsed.get("images") or []
                images_total = len(images)
                # Count alt gaps the way page_checks.py does: content images with no
                # alt attribute, over content images only, with control images (whose
                # name can also come from a label) reported apart. Tracking pixels and
                # UI icons no longer sit in the numerator or the ratio's denominator.
                images_summary = parsed.get("images_summary") or {}
                content_images = images_summary.get("content") or {}
                control_images = images_summary.get("control") or {}
                images_content_total = int(content_images.get("total") or 0)
                images_missing_alt = int(content_images.get("missing_alt") or 0)
                images_control_missing_alt = int(control_images.get("missing_alt") or 0)
                schema_types = _extract_schema_types(parsed.get("schema") or [])
                ai_directives_count = len((parsed.get("hidden_text") or {}).get("ai_directives") or [])

                for link_index, link in enumerate((parsed.get("links") or {}).get("internal") or []):
                    if link_index >= MAX_LINKS_SCANNED_PER_PAGE:
                        outlinks_capped = True
                        break
                    if time.monotonic() >= deadline:
                        timed_out = True
                        break
                    href = link.get("href", "")
                    if not href:
                        continue
                    if not _is_same_site_url(
                        href,
                        canonical_host,
                        allowed_scheme=canonical_scheme,
                        allowed_port=canonical_port,
                        allow_https_upgrade=True,
                    ):
                        continue
                    target_norm = normalize_url(href)
                    target_fetch = _prepare_fetch_url(href)
                    if not target_norm or not target_fetch or _looks_like_non_html_path(target_norm):
                        continue
                    if target_norm in (page_url, final_norm) or target_norm in outlink_targets:
                        continue
                    # robots.txt comes before both caps, so blocked links never use up
                    # an outlink or queue slot that an allowed page needs.
                    if not _robots_allows(target_norm, target_fetch):
                        blocked_targets.add(target_norm)
                        continue
                    if len(outlink_targets) >= MAX_OUTLINKS_PER_PAGE:
                        outlinks_capped = True
                        break
                    outlink_targets.add(target_norm)
                    outlink_fetch_urls[target_norm] = target_fetch
                blocked_targets -= outlink_targets
                robots_blocked.update(blocked_targets)

                if not already_seen_final:
                    for target_norm in sorted(outlink_targets):
                        if target_norm not in queued and target_norm not in visited:
                            if depth + 1 <= bounded_max_depth:
                                if len(queued) < max_queue_size:
                                    queued.add(target_norm)
                                    queue.append((target_norm, outlink_fetch_urls[target_norm], depth + 1))
                                else:
                                    queue_capped = True
                            else:
                                depth_limited = True

                        if target_norm in queued or target_norm in visited or target_norm in sitemap_urls:
                            inlinks_map.setdefault(target_norm, set()).add(page_url)
                            link_edges.append((page_url, target_norm))
                    # A blocked sitemap URL that has a link pointing to it is not an orphan.
                    for target_norm in sorted(blocked_targets & sitemap_urls):
                        inlinks_map.setdefault(target_norm, set()).add(page_url)

        record: dict[str, Any] = {
            "url": page_url,
            "final_url": final_norm,
            "status": status,
            "depth": depth,
            "redirect_hops": hops,
            "title": title,
            "title_len": title_len,
            "meta_description": meta_description,
            "desc_len": desc_len,
            "h1": h1_list,
            "h1_count": h1_count,
            "word_count": word_count,
            "canonical": canonical,
            "inlinks": 0,
            "outlinks": len(outlink_targets) + len(blocked_targets),
            "images_total": images_total,
            "images_content_total": images_content_total,
            "images_missing_alt": images_missing_alt,
            "images_control_missing_alt": images_control_missing_alt,
            "schema_types": schema_types,
            "ai_directives_count": ai_directives_count,
            "_is_html": is_html,
        }
        if truncated_fields:
            record["truncated_fields"] = truncated_fields
        if err_msg:
            record["error"] = err_msg
        pages_by_url[page_url] = record

    # Process the initial entry page (respecting robots.txt on entry and final target).
    if first_res is None or first_res.get("robots_blocked"):
        robots_blocked.add(norm_start)
    else:
        if _allowed_by_origin(initial_final_norm):
            queued.add(norm_start)
            queued.add(initial_final_norm)
            _record_and_expand(norm_start, 0, first_res)
        else:
            robots_blocked.add(norm_start)

    # BFS loop up to bounded_max_pages (with consecutive 429/503 circuit breaker).
    consecutive_rate_limits = 0
    rate_limited = False
    while queue and len(pages_by_url) < bounded_max_pages:
        if time.monotonic() >= deadline:
            timed_out = True
            break
        next_norm, next_fetch, depth = queue.popleft()
        if next_norm in visited:
            continue
        if not _robots_allows(next_norm, next_fetch):
            robots_blocked.add(next_norm)
            visited.add(next_norm)
            continue
        res = _fetch_with_redirects(
            next_fetch,
            allowed_host=canonical_host,
            allowed_scheme=canonical_scheme,
            allowed_port=canonical_port,
            robots_allow=_allowed_by_origin,
            timeout=bounded_timeout,
            max_bytes=MAX_PAGE_BYTES,
            deadline=deadline,
            fetcher=fetcher,
        )
        if res.get("robots_blocked"):
            # The link itself was allowed; it redirects to a blocked URL.
            robots_blocked.add(next_norm)
            visited.add(next_norm)
            chain_tail = (res.get("chain") or [])[-1:]
            for blocked_u in chain_tail:
                blocked_norm = normalize_url(blocked_u)
                if blocked_norm:
                    visited.add(blocked_norm)
            continue
        if res.get("error") == "crawl timeout exceeded":
            timed_out = True
        _record_and_expand(next_norm, depth, res)
        if res.get("status") in (429, 503):
            consecutive_rate_limits += 1
            if consecutive_rate_limits >= 6:
                rate_limited = True
                break
        else:
            consecutive_rate_limits = 0

    # Populate final inlink counts on every crawled page.
    for url_key, record in pages_by_url.items():
        final_u = record["final_url"]
        sources = set(inlinks_map.get(url_key, set()))
        if final_u and final_u != url_key:
            sources |= inlinks_map.get(final_u, set())
        sources.discard(url_key)
        sources.discard(final_u)
        record["inlinks"] = len(sources)

    # Deduplicate summary aggregation by final_norm so redirect aliases never double-count.
    reps_by_final: dict[str, dict[str, Any]] = {}
    for url_key in sorted(pages_by_url.keys()):
        rec = pages_by_url[url_key]
        dedup_key = rec.get("final_url") or url_key
        existing = reps_by_final.get(dedup_key)
        if existing is None:
            reps_by_final[dedup_key] = rec
        else:
            rec_rank = (0 if rec["url"] == dedup_key else 1, rec["redirect_hops"], rec["depth"], rec["url"])
            cur_rank = (
                0 if existing["url"] == dedup_key else 1,
                existing["redirect_hops"],
                existing["depth"],
                existing["url"],
            )
            if rec_rank < cur_rank:
                reps_by_final[dedup_key] = rec

    status_counts: Counter[str] = Counter()
    title_groups: dict[str, list[str]] = {}
    desc_groups: dict[str, list[str]] = {}
    h1_groups: dict[str, list[str]] = {}
    missing_titles: list[str] = []
    missing_descriptions: list[str] = []
    thin_pages: list[str] = []
    ai_directive_pages: list[str] = []
    empty_shell_pages: list[str] = []

    for rec in sorted(reps_by_final.values(), key=lambda r: r["url"]):
        url_key = rec["url"]
        status = rec["status"]
        status_key = str(status) if status is not None else "error"
        status_counts[status_key] += 1

        is_2xx_html = bool(rec["_is_html"]) and status is not None and 200 <= status < 300
        if is_2xx_html:
            if rec["title"] and rec["title"].strip():
                title_groups.setdefault(rec["title"].strip(), []).append(url_key)
            else:
                missing_titles.append(url_key)

            if rec["meta_description"] and rec["meta_description"].strip():
                desc_groups.setdefault(rec["meta_description"].strip(), []).append(url_key)
            else:
                missing_descriptions.append(url_key)

            if rec["h1"]:
                first_h1 = rec["h1"][0].strip()
                if first_h1:
                    h1_groups.setdefault(first_h1, []).append(url_key)

            if rec["word_count"] < THIN_WORD_THRESHOLD:
                thin_pages.append(url_key)

            if (
                not (rec["title"] or "").strip()
                and not any(h.strip() for h in rec["h1"])
                and rec["word_count"] < SHELL_WORD_THRESHOLD
            ):
                empty_shell_pages.append(url_key)

        if rec["ai_directives_count"] > 0:
            ai_directive_pages.append(url_key)

    duplicate_titles = [
        {"title": t, "urls": sorted(urls)}
        for t, urls in sorted(title_groups.items())
        if len(urls) > 1
    ]
    duplicate_descriptions = [
        {"meta_description": d, "urls": sorted(urls)}
        for d, urls in sorted(desc_groups.items())
        if len(urls) > 1
    ]
    duplicate_h1s = [
        {"h1": h, "urls": sorted(urls)}
        for h, urls in sorted(h1_groups.items())
        if len(urls) > 1
    ]

    broken_internal_links_set: set[tuple[str, str, int]] = set()
    for src, tgt in link_edges:
        target_rec = pages_by_url.get(tgt)
        if target_rec is not None:
            tgt_status = target_rec["status"]
            if tgt_status is not None and 400 <= tgt_status < 500 and tgt_status != 429:
                broken_internal_links_set.add((src, tgt, tgt_status))
    broken_internal_links = [
        {"source_url": src, "target_url": tgt, "status": code}
        for src, tgt, code in sorted(broken_internal_links_set)
    ]

    html_2xx_count = sum(
        1
        for rec in reps_by_final.values()
        if bool(rec["_is_html"]) and rec["status"] is not None and 200 <= rec["status"] < 300
    )
    inaccessible_pages = sum(rec["status"] in (401, 403) for rec in pages_by_url.values())
    robots_limit = next((o for _, _, o in gates.values() if o["status"] == ROBOTS_RATE_LIMITED), None)
    rate_limited = rate_limited or robots_limit is not None
    robots_failed_origins = sorted(
        origin for origin, (_, _, o) in gates.items() if o["status"] in (ROBOTS_UNREACHABLE, ROBOTS_SERVER_ERROR)
    )
    has_rate_limit_or_5xx = any(
        rec["status"] is not None and (rec["status"] == 429 or rec["status"] >= 500)
        for rec in pages_by_url.values()
    )
    has_pending = any(u not in visited for u, _, _ in queue)
    truncated = bool(
        timed_out
        or queue_capped
        or outlinks_capped
        or pages_cut
        or has_pending
        or depth_limited
        or rate_limited
        or sitemap_outcome["capped"]
    )
    crawl_complete = bool(
        not truncated
        and errors_count == 0
        and not inaccessible_pages
        and not robots_failed_origins
        and not has_rate_limit_or_5xx
        and html_2xx_count > 0
        and not sitemap_outcome["errors"]
    )

    empty_shell_warning: Optional[str] = None
    if len(empty_shell_pages) * 2 > html_2xx_count:
        empty_shell_warning = (
            f"{len(empty_shell_pages)} of {html_2xx_count} crawled HTML pages are empty shells: no title, "
            f"no H1 and under {SHELL_WORD_THRESHOLD} words in the raw HTML. The content is probably rendered "
            "with JavaScript or served only to some visitors, so missing titles, thin pages and low link "
            "counts here describe the shell, not the site. Check a few pages with render_page.py before "
            "you report any of them as a defect."
        )

    entry_urls = {norm_start, initial_final_norm}
    crawled_url_set = set(pages_by_url.keys()) | {
        rec["final_url"] for rec in pages_by_url.values() if rec.get("final_url")
    }
    observed_unlinked = sorted(
        u for u in sitemap_urls if u not in entry_urls and len(inlinks_map.get(u, set())) == 0
    )
    orphans_verified = crawl_complete and sitemap_outcome["status"] != SITEMAP_NOT_CHECKED
    if orphans_verified:
        orphan_urls = observed_unlinked
        unverified_orphan_candidates: list[str] = []
    else:
        orphan_urls = []
        unverified_orphan_candidates = observed_unlinked
    uncrawled_sitemap_urls = sorted(u for u in sitemap_urls if u not in crawled_url_set)

    redirect_chains.sort(key=lambda item: (item["url"], item["final_url"], item["hops"]))

    sorted_pages: list[dict[str, Any]] = []
    for url_key in sorted(pages_by_url.keys()):
        rec = dict(pages_by_url[url_key])
        rec.pop("_is_html", None)
        sorted_pages.append(rec)

    top_linked = [
        {"url": p["url"], "inlinks": p["inlinks"]}
        for p in sorted(sorted_pages, key=lambda p: (-p["inlinks"], p["url"]))[:10]
    ]
    least_linked = [
        {"url": p["url"], "inlinks": p["inlinks"]}
        for p in sorted(sorted_pages, key=lambda p: (p["inlinks"], p["url"]))[:10]
    ]

    crawl_blocked_reason: Optional[str] = None
    if robots_outcome["status"] == ROBOTS_RATE_LIMITED:
        crawl_blocked_reason = "robots.txt returned HTTP 429. Crawling this origin stopped."
    elif robots_outcome["status"] in (ROBOTS_UNREACHABLE, ROBOTS_SERVER_ERROR):
        http_note = (
            f"HTTP {robots_outcome['http_status']}"
            if robots_outcome["http_status"] is not None
            else "no HTTP response"
        )
        detail = f": {robots_outcome['error']}" if robots_outcome["error"] else ""
        crawl_blocked_reason = (
            f"robots.txt could not be read ({robots_outcome['status']}, {http_note}{detail}). "
            "Per RFC 9309 the crawler assumed complete disallow and crawled no pages. "
            "This is a blocked crawl, not an empty site."
        )
    elif not sorted_pages and robots_blocked:
        crawler = ROBOTS_USER_AGENT + (" (or a name in the custom User-Agent)" if custom_user_agent else "")
        crawl_blocked_reason = (
            f"robots.txt was read and does not allow {crawler} to fetch the start page or the "
            "page it redirects to, so no page was crawled. This is a blocked crawl, not an empty site. "
            "Rules for other crawlers, such as Googlebot, can differ: check them in robots.txt."
        )

    return {
        "meta": {
            "start_url": norm_start,
            "canonical_host": canonical_host,
            "pages_crawled": len(sorted_pages),
            "max_pages": bounded_max_pages,
            "user_agent": custom_user_agent or DEFAULT_USER_AGENT,
            "custom_user_agent": custom_user_agent is not None,
            "robots_skipped": len(robots_blocked - set(pages_by_url)),
            "robots_status": robots_outcome["status"],
            "robots_http_status": robots_outcome["http_status"],
            "robots_retry_after": robots_limit.get("retry_after") if robots_limit else None,
            "robots_failed_origins": robots_failed_origins,
            "inaccessible_pages": inaccessible_pages,
            "robots_error": robots_outcome["error"],
            "crawl_blocked_reason": crawl_blocked_reason,
            "errors_count": errors_count,
            "sitemap_urls_count": len(sitemap_urls),
            "sitemap_status": sitemap_outcome["status"],
            "sitemap_capped": sitemap_outcome["capped"],
            "sitemap_errors": sitemap_outcome["errors"],
            "empty_shell_warning": empty_shell_warning,
            "queue_capped": queue_capped,
            "outlinks_capped": outlinks_capped,
            "pages_cut": pages_cut,
            "depth_limited": depth_limited,
            "rate_limited": rate_limited,
            "truncated": truncated,
            "crawl_complete": crawl_complete,
        },
        "summary": {
            "status_counts": {k: status_counts[k] for k in sorted(status_counts.keys())},
            "duplicate_titles": duplicate_titles,
            "duplicate_descriptions": duplicate_descriptions,
            "duplicate_h1s": duplicate_h1s,
            "missing_titles": sorted(missing_titles),
            "missing_descriptions": sorted(missing_descriptions),
            "thin_pages_under_300w": sorted(thin_pages),
            "redirect_chains": redirect_chains,
            "broken_internal_links": broken_internal_links,
            "orphan_urls": orphan_urls,
            "orphans_verified": orphans_verified,
            "unverified_orphan_candidates": unverified_orphan_candidates,
            "uncrawled_sitemap_urls": uncrawled_sitemap_urls,
            "ai_directive_pages": sorted(ai_directive_pages),
            "empty_shell_pages": sorted(empty_shell_pages),
            "top_linked_pages": top_linked,
            "least_linked_pages": least_linked,
        },
        "pages": sorted_pages,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic BFS static site crawler for Stage 0 of /seo audit"
    )
    parser.add_argument("url", help="Target site URL to crawl")
    parser.add_argument(
        "--max-pages",
        type=int,
        default=100,
        help="Maximum pages to crawl (default: 100, hard ceiling: 500)",
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=4,
        help="Maximum BFS depth from start URL (default: 4)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=15,
        help="Per-request timeout in seconds (default: 15)",
    )
    parser.add_argument(
        "--sitemap",
        dest="include_sitemap",
        action="store_true",
        default=True,
        help="Discover sitemap URLs to compute orphans and uncrawled URLs (default: enabled)",
    )
    parser.add_argument(
        "--no-sitemap",
        dest="include_sitemap",
        action="store_false",
        help="Disable sitemap discovery",
    )
    parser.add_argument(
        "--user-agent",
        help=(
            "Send this User-Agent on every request, for example 'ExampleAuditBot/1.0'. Only for sites "
            "you are authorised to audit; never use it to get past a block. robots.txt rules for "
            "ClaudeSEO still apply, plus any group that names this agent. Recorded in the output."
        ),
    )
    parser.add_argument(
        "--output",
        "-o",
        help="Write crawl summary JSON to this .json file in the working or temporary folder",
    )
    output_file.add_overwrite_argument(parser)
    parser.add_argument(
        "--json",
        "-j",
        action="store_true",
        help="Output JSON to stdout",
    )

    args = parser.parse_args()
    output = output_file.target_or_error(parser, args.output, output_file.DATA, args.overwrite)

    if etree is None:
        err = {"error": "lxml is required for crawl_site.py. Install with: pip install lxml"}
        if args.json:
            print(json.dumps(err, indent=2))
        else:
            print(f"Error: {err['error']}", file=sys.stderr)
        return 1

    try:
        result = crawl_site(
            args.url,
            max_pages=args.max_pages,
            max_depth=args.max_depth,
            timeout=args.timeout,
            include_sitemap=args.include_sitemap,
            user_agent=args.user_agent,
        )
    except (URLSafetyError, ValueError) as exc:
        prefix = "url_safety: " if isinstance(exc, URLSafetyError) else ""
        err = {"error": f"{prefix}{exc}"}
        if args.json:
            print(json.dumps(err, indent=2))
        else:
            print(f"Error: {err['error']}", file=sys.stderr)
        return 1

    if output:
        output_file.write_text(output, json.dumps(result, indent=2), args.overwrite)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        meta = result["meta"]
        summary = result["summary"]
        if meta.get("crawl_blocked_reason"):
            print(f"CRAWL BLOCKED: {meta['crawl_blocked_reason']}")
        if meta.get("empty_shell_warning"):
            print(f"WARNING: {meta['empty_shell_warning']}")
        cap_fields = ("queue_capped", "outlinks_capped", "depth_limited", "rate_limited", "sitemap_capped")
        caps = [k for k in cap_fields if meta.get(k)]
        if meta.get("truncated"):
            print(f"PARTIAL CRAWL: {', '.join(caps) or 'page or time limit reached'}")
        elif not meta.get("crawl_complete", True):
            reasons = [f"robots.txt could not be read on {origin}" for origin in meta.get("robots_failed_origins", [])]
            if meta.get("inaccessible_pages"):
                reasons.append(f"{meta['inaccessible_pages']} page(s) answered 401 or 403")
            print(f"PARTIAL CRAWL: {', '.join(reasons + caps) or 'some pages or sitemaps could not be read'}")
        if meta.get("sitemap_errors"):
            print(f"SITEMAP NOT FULLY READ ({meta['sitemap_status']}):")
            for item in meta["sitemap_errors"]:
                print(f"  {item['url']}: {item['error']}")
        if meta.get("custom_user_agent"):
            print(f"Custom User-Agent: {meta['user_agent']}")
        print(f"Crawled {meta['pages_crawled']} page(s) on {meta['canonical_host']}")
        print(f"  Status counts:         {summary['status_counts']}")
        print(f"  Robots skipped:        {meta['robots_skipped']}")
        if meta.get("robots_status"):
            print(f"  Robots.txt fetch:      {meta['robots_status']}")
        print(f"  Errors:                {meta['errors_count']}")
        print(f"  Missing titles:        {len(summary['missing_titles'])}")
        print(f"  Missing descriptions:  {len(summary['missing_descriptions'])}")
        print(f"  Thin pages (<300w):    {len(summary['thin_pages_under_300w'])}")
        print(f"  Broken internal links: {len(summary['broken_internal_links'])}")
        orphans = len(summary["orphan_urls"])
        print(f"  Orphan sitemap URLs:   {orphans if summary.get('orphans_verified') else 'not verified'}")
        print(f"  AI directive pages:    {len(summary['ai_directive_pages'])}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
