#!/usr/bin/env python3
"""
Sitemap-driven Shopify storefront crawler with Crawler Access signatures.

Shopify publishes a complete nested sitemap for every storefront, so the URL
set comes from sitemap.xml instead of link following. When `.shopify-env`
(see shopify_env.py) holds a Crawler Access signature for the target host,
its three headers are attached to every request, Shopify identifies the
crawler as one the merchant authorized, and no page cap applies by default.
The signature is sent to that one https origin only, never over plain http.
A block that fails shopify_env's validation or is expired is never sent: the
crawl then runs unsigned. An unsigned crawl stops at UNSIGNED_MAX_PAGES with
concurrency 2 and a 1 s delay; `.shopify-env` can only make an unsigned crawl
gentler, lifting those limits takes an explicit command-line flag.

robots.txt is respected by default (disallowed URLs are dropped, a larger
Crawl-delay is honoured, and a robots.txt that answers with a server error
stops the crawl). Only the --ignore-robots command-line flag turns that off.

Sustained rate limiting stops the crawl early: after RATE_LIMIT_ABORT_STREAK
consecutive 429, 430 or 503 responses with no other response in between
(each one already followed by a growing backoff), no further request is
sent, the partial artifacts are written and the exit code is 5.

Every request goes through url_safety: the root is validated with
validate_url_strict, DNS is pinned for the crawl, only URLs on the root's
scheme and host are fetched, response bodies are read up to a byte limit,
and redirects are recorded but never followed. The sitemap walk is bounded
in depth, sitemap count and URL count.

Outputs in --out:
    pages.jsonl   one record per URL (machine input; never hand this to a model)
    summary.json  aggregate counts, issue tallies, latency percentiles
    sample.json   a stratified sample of pages per template type
    html/        optional page HTML; each record's html_file names its artifact

Usage:
    python shopify_crawl.py https://shop.example --out ./crawl
    python shopify_crawl.py https://shop.example --max-pages 2000 --concurrency 4
    python shopify_crawl.py https://shop.example --resume --json

Exit codes: 0 ok, 1 nothing crawled, 2 bad arguments or filters that match
no URL, 5 rate limited on a signed request or stopped early for sustained
rate limiting (summary.json then has "aborted": "rate_limited").
"""

from __future__ import annotations

import argparse
import concurrent.futures as futures
import hashlib
import json
import os
import random
import re
import sys
import threading
import time
from collections import Counter, defaultdict
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

try:
    import requests
    from lxml import etree
except ImportError:
    print("Error: requests and lxml required. Install with: pip install requests lxml", file=sys.stderr)
    sys.exit(1)

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
import output_file  # noqa: E402
import shopify_env  # noqa: E402
from url_safety import URLSafetyError, safe_requests_session, validate_url_strict  # noqa: E402

USER_AGENT = "ClaudeSEO-ShopifyCrawler (+https://github.com/AgriciDaniel/claude-seo)"
BASE_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.8,*;q=0.5",
    "Accept-Encoding": "gzip, deflate",
}
RATE_LIMIT_STATUSES = (429, 430, 503)

# The early-stop rule: this many rate-limit responses in a row, across all
# workers and with no other response in between, end the crawl. Every one of
# them has already been answered with a doubled delay and a backoff sleep.
RATE_LIMIT_ABORT_STREAK = 8
# One sitemap is fetched at most 1 + this many times when it is rate limited.
SITEMAP_RATE_LIMIT_RETRIES = 3

# Bounds on what one crawl will read. Shopify's own sitemap index nests two
# levels deep; the depth cap leaves room for a store that puts a proxy in
# front of it without letting a hostile chain run forever.
MAX_SITEMAP_DEPTH = 5
MAX_SITEMAPS = 500
MAX_DISCOVERED_URLS = 250_000
MAX_ROBOTS_BYTES = 1024 * 1024
MAX_SITEMAP_BYTES = 50 * 1024 * 1024
MAX_PAGE_BYTES = 10 * 1024 * 1024
# Per-record caps, so a hostile page cannot grow pages.jsonl or the in-memory
# record list through one enormous title, header or JSON-LD block.
MAX_FIELD_CHARS = 2048
MAX_LIST_ITEMS = 100

# Shopify storefront URL shapes, in match order. Everything else is "page".
TEMPLATE_PATTERNS = [
    ("product", re.compile(r"/products/")),
    ("collection", re.compile(r"/collections/[^/?]+/?$")),
    ("collection_filtered", re.compile(r"/collections/.+\?")),
    ("blog_article", re.compile(r"/blogs/[^/]+/[^/]+")),
    ("blog_index", re.compile(r"/blogs/[^/]+/?$")),
    ("policy", re.compile(r"/policies/")),
    ("account", re.compile(r"/account")),
    ("home", re.compile(r"^https?://[^/]+/?$")),
]

# An unsigned crawl gets the same page budget as seo-audit's link crawl.
UNSIGNED_MAX_PAGES = 500
UNSIGNED_CONCURRENCY = 2
UNSIGNED_DELAY = 1.0

BUILTIN_DEFAULTS = {
    "max_pages": 0,
    "timeout": 30,
    "sample_per_template": 6,
    "include": None,
    "exclude": None,
    "save_html": False,
}


class RateLimitGovernor:
    """Grow the per-request delay when the storefront pushes back and shrink
    it again after successes. Concurrency stays fixed for the run.

    Also holds the early-stop rule: RATE_LIMIT_ABORT_STREAK rate-limit
    responses in a row set `aborted`, after which no request is started."""

    def __init__(self, delay: float):
        self.lock = threading.Lock()
        self.base_delay = delay
        self.delay = delay
        self.hits = 0
        self.streak = 0
        self.aborted = False

    def penalize(self) -> float:
        with self.lock:
            self.hits += 1
            self.streak += 1
            if self.streak >= RATE_LIMIT_ABORT_STREAK:
                self.aborted = True
            self.delay = min(self.delay * 2 if self.delay else 1.0, 30.0)
            return self.delay * (1 + random.random())

    def reward(self) -> None:
        with self.lock:
            self.streak = 0
            if self.delay > self.base_delay:
                self.delay = max(self.base_delay, self.delay / 1.5)

    def raise_base_delay(self, delay: float) -> None:
        with self.lock:
            self.base_delay = max(self.base_delay, delay)
            self.delay = max(self.delay, self.base_delay)

    def wait(self) -> None:
        if self.delay and not self.aborted:
            time.sleep(self.delay)

    def backoff(self) -> None:
        """Count one rate-limit response and sleep it off, unless that
        response was the one that ended the crawl."""
        seconds = self.penalize()
        if not self.aborted:
            time.sleep(seconds)


class Origin:
    """The one scheme and host this crawl talks to."""

    def __init__(self, scheme: str, authority: str):
        self.scheme = scheme
        self.authority = authority.lower()
        self.root = f"{scheme}://{self.authority}"

    def owns(self, url: str) -> bool:
        parsed = urlparse(url)
        return parsed.scheme == self.scheme and parsed.netloc.lower() == self.authority


def classify(url: str) -> str:
    for name, pattern in TEMPLATE_PATTERNS:
        if pattern.search(url):
            return name
    return "page"


def headers_for(url: str, origin: Origin, sig_headers: dict | None) -> dict:
    """Base headers, plus the signature only for the origin it was issued for.

    Scheme is part of the check: an http:// entry for an https:// store would
    otherwise carry the signature in cleartext, and an http:// origin is never
    signed at all."""
    headers = dict(BASE_HEADERS)
    if sig_headers and origin.scheme == "https" and origin.owns(url):
        headers.update(sig_headers)
    return headers


def scrub(text: str, sig_headers: dict | None) -> str:
    """Remove the signature values from text bound for a log or an artifact.

    Nothing here writes them on purpose; this covers an HTTP client error
    that quotes a request header and a server that echoes request headers
    into its response."""
    if sig_headers and text:
        for name in ("Signature", "Signature-Input"):
            value = sig_headers.get(name)
            if value:
                text = text.replace(value, "[signature removed]")
    return text


def describe_redirect(origin: Origin, location: str | None) -> str:
    """One safe sentence about where a redirect points. The Location header
    is untrusted, so only a well-formed host or path is repeated."""
    try:
        target = urlparse(urljoin(f"{origin.root}/", location or ""))
    except ValueError:
        return "redirects to a target that could not be read"
    host = target.netloc.lower()
    if target.scheme not in ("http", "https") or not re.fullmatch(r"[a-z0-9.-]{1,253}(:\d{1,5})?", host):
        return "redirects to a target that could not be read"
    if host != origin.authority:
        return (f"redirects to the host {host}. Redirects are not followed and a signature is "
                f"bound to one host, so audit https://{host} instead")
    path = re.sub(r"[^A-Za-z0-9/._~-]", "", target.path)[:80] or "/"
    if target.scheme != origin.scheme:
        return f"redirects to {target.scheme}://{host}{path}; audit that scheme instead"
    return (f"redirects to {path} on the same host. A redirect to /password means the store "
            f"is password-protected")


def read_bounded(response, max_bytes: int) -> tuple[bytes, bool]:
    """Read a streamed response up to max_bytes after decompression.

    Returns (content, too_large). Mirrors sitemap_discovery._bounded_fetch so
    a multi-megabyte body never lands in memory in full, times the crawl's
    concurrency."""
    chunks: list[bytes] = []
    size = 0
    too_large = False
    try:
        for chunk in response.iter_content(chunk_size=65536):
            if not chunk:
                continue
            size += len(chunk)
            if size > max_bytes:
                too_large = True
                break
            chunks.append(chunk)
    finally:
        response.close()
    return b"".join(chunks), too_large


def decode_body(content: bytes, response) -> str:
    encoding = response.encoding or "utf-8"
    try:
        return content.decode(encoding, errors="replace")
    except LookupError:
        return content.decode("utf-8", errors="replace")


def sitemap_locs(content: bytes) -> tuple[str, list[str]]:
    """Return (kind, locs) for a sitemap document; kind is 'sitemapindex' or 'urlset'.

    Only <loc> directly under <url> or <sitemap> counts. Shopify product
    sitemaps also carry <image:loc>; those are assets, not pages.
    """
    if b"<!DOCTYPE" in content[:512].upper():
        raise ValueError("DOCTYPE is not allowed in sitemap XML")
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False,
                             recover=False, huge_tree=False)
    tree = etree.fromstring(content, parser=parser)
    kind = etree.QName(tree).localname.lower()
    locs = []
    for entry in tree:
        if not isinstance(entry.tag, str) or etree.QName(entry).localname not in ("url", "sitemap"):
            continue
        for child in entry:
            if isinstance(child.tag, str) and etree.QName(child).localname == "loc" and child.text:
                locs.append(child.text.strip())
                break
    return kind, locs


def fetch_sitemap_urls(session, origin: Origin, governor: RateLimitGovernor,
                       sig_headers: dict | None = None, target: int = 0,
                       robots_text: str | None = None, log=print) -> tuple[list[str], dict]:
    """Walk sitemap.xml and sitemap indexes recursively, same origin only.

    `target` > 0 stops the walk once that many URLs are collected so a capped
    crawl does not open every child sitemap of a large store. Independently
    of `target`, the walk stops at MAX_SITEMAP_DEPTH, MAX_SITEMAPS and
    MAX_DISCOVERED_URLS. Returns (urls, stats).
    """
    seen_maps: set[str] = set()
    queue: list[tuple[str, int]] = []
    urls: list[str] = []
    stats = {"sitemaps_fetched": 0, "skipped_foreign": 0, "discovery_capped": None,
             "rate_limited": 0, "redirects": []}
    retries: Counter = Counter()

    if robots_text:
        queue += [(loc, 1) for loc in re.findall(r"(?im)^\s*sitemap:\s*(\S+)", robots_text)]
    queue.append((f"{origin.root}/sitemap.xml", 1))

    while queue:
        if governor.aborted:
            break
        if target and len(urls) >= target:
            log(f"  stopping sitemap walk at {len(urls)} URLs ({len(queue)} sitemaps not opened)")
            break
        if stats["sitemaps_fetched"] >= MAX_SITEMAPS:
            stats["discovery_capped"] = f"more than {MAX_SITEMAPS} sitemaps"
            break
        if len(urls) >= MAX_DISCOVERED_URLS:
            stats["discovery_capped"] = f"more than {MAX_DISCOVERED_URLS} URLs"
            break
        current, depth = queue.pop(0)
        if current in seen_maps:
            continue
        if not origin.owns(current):
            stats["skipped_foreign"] += 1
            continue
        if depth > MAX_SITEMAP_DEPTH:
            stats["discovery_capped"] = f"sitemap index nested deeper than {MAX_SITEMAP_DEPTH}"
            break
        seen_maps.add(current)
        try:
            response = session.get(current, timeout=30, allow_redirects=False, stream=True,
                                   headers=headers_for(current, origin, sig_headers))
        except requests.RequestException as exc:
            log(f"  sitemap failed {current}: {scrub(str(exc), sig_headers)[:300]}")
            continue
        stats["sitemaps_fetched"] += 1
        if response.status_code in RATE_LIMIT_STATUSES:
            response.close()
            stats["rate_limited"] += 1
            retries[current] += 1
            if retries[current] <= SITEMAP_RATE_LIMIT_RETRIES:
                queue.append((current, depth))
                seen_maps.discard(current)
            else:
                log(f"  sitemap given up after {retries[current]} rate-limit responses: {current}")
            governor.backoff()
            continue
        governor.reward()
        if 300 <= response.status_code < 400:
            if len(stats["redirects"]) < 20:
                stats["redirects"].append((current, response.headers.get("Location")))
            response.close()
            continue
        if response.status_code != 200:
            response.close()
            continue
        try:
            content, too_large = read_bounded(response, MAX_SITEMAP_BYTES)
        except requests.RequestException as exc:
            # With stream=True the request can fail after headers arrive.
            # A broken child must not prevent discovery from its siblings.
            log(f"  sitemap failed {current}: {scrub(str(exc), sig_headers)[:300]}")
            continue
        if too_large:
            log(f"  sitemap skipped, larger than {MAX_SITEMAP_BYTES} bytes: {current}")
            continue
        if not content.strip():
            continue
        try:
            kind, locs = sitemap_locs(content)
        except (etree.XMLSyntaxError, ValueError):
            continue
        if kind == "sitemapindex":
            queue += [(loc, depth + 1) for loc in locs]
        else:
            for loc in locs:
                if origin.owns(loc):
                    urls.append(loc)
                else:
                    stats["skipped_foreign"] += 1
        log(f"  {current}: {len(locs)} entries ({kind})")

    if stats["skipped_foreign"]:
        log(f"  skipped {stats['skipped_foreign']} sitemap entries outside {origin.root}")
    unique = list(dict.fromkeys(urls))
    if len(unique) > MAX_DISCOVERED_URLS:
        # One large sitemap can overshoot the cap that is checked between sitemaps.
        unique = unique[:MAX_DISCOVERED_URLS]
        stats["discovery_capped"] = f"more than {MAX_DISCOVERED_URLS} URLs"
    if stats["discovery_capped"]:
        log(f"  discovery stopped: {stats['discovery_capped']}")
    return unique, stats


class _PageSignals(HTMLParser):
    """Collect aggregate page signals without building a full DOM."""

    def __init__(self):
        super().__init__()
        self.inert_depth = 0
        self.in_raw_text = False
        self.in_schema = False
        self.in_title = False
        self.in_h1 = False
        self.title: list[str] = []
        self.description = None
        self.canonical = None
        self.robots: list[str] = []
        self.h1_count = 0
        self.first_h1: list[str] = []
        self.hreflang: list[str] = []
        self.schema_types: list[str] = []
        self.images = self.without_alt = self.words = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("template", "noscript"):
            self.inert_depth += 1
        if self.inert_depth:
            return
        attributes = dict(attrs)
        if tag == "meta":
            name = (attributes.get("name") or "").strip().lower()
            content = " ".join((attributes.get("content") or "").split())
            if name in ("robots", "googlebot") and content:
                self.robots.append(content.lower())
            elif name == "description" and not self.description:
                self.description = content
        elif tag == "link":
            rels = (attributes.get("rel") or "").lower().split()
            if "canonical" in rels and not self.canonical:
                self.canonical = (attributes.get("href") or "").strip()
            if "alternate" in rels and attributes.get("hreflang"):
                self.hreflang.append(attributes["hreflang"])
        elif tag == "img":
            self.images += 1
            if "alt" not in attributes:
                self.without_alt += 1
        elif tag == "title":
            self.in_title = not self.title
        elif tag == "h1":
            self.h1_count += 1
            self.in_h1 = self.h1_count == 1
        elif tag in ("style", "script"):
            self.in_raw_text = True
            mime = (attributes.get("type") or "").partition(";")[0]
            self.in_schema = tag == "script" and mime.strip().lower() == "application/ld+json"

    def handle_endtag(self, tag):
        if tag in ("template", "noscript"):
            self.inert_depth = max(0, self.inert_depth - 1)
        elif not self.inert_depth:
            if tag == "title":
                self.in_title = False
            elif tag == "h1":
                self.in_h1 = False
            elif tag in ("style", "script"):
                self.in_raw_text = False
                self.in_schema = False

    def handle_data(self, data):
        if self.inert_depth:
            return
        if self.in_schema:
            self.schema_types.extend(re.findall(r'"@type"\s*:\s*"([^"]+)"', data))
        if self.in_raw_text:
            return
        self.words += len(data.split())
        if self.in_title:
            self.title.append(data)
        if self.in_h1:
            self.first_h1.append(data)


def _robots_restrictions(value: str | None) -> set[str]:
    return set(re.findall(r"(?:^|[\s,])(noindex|nofollow)(?=[\s,]|$)", (value or "").lower()))


def analyze_html(html: str) -> dict:
    """Extract visible page signals and keep stored strings bounded."""
    page = _PageSignals()
    page.feed(html)
    page.close()
    title = " ".join("".join(page.title).split()) or None
    description = page.description
    robots_meta = ", ".join(page.robots) or None
    if robots_meta and len(robots_meta) > MAX_FIELD_CHARS:
        # Keep restrictive directives visible even when the record is capped.
        restrictions = sorted(_robots_restrictions(robots_meta))
        # Avoid cutting a longer token into a false match at the boundary.
        robots_meta = ", ".join([*restrictions, robots_meta])[:MAX_FIELD_CHARS - 3] + "..."

    def cap(value: str | None) -> str | None:
        return value[:MAX_FIELD_CHARS] if value else value

    def cap_list(values: list[str]) -> list[str]:
        return sorted({value[:100] for value in values})[:MAX_LIST_ITEMS]

    # Lengths are the real ones; the stored strings are capped.
    return {
        "title": cap(title),
        "title_length": len(title) if title else 0,
        "meta_description": cap(description),
        "meta_description_length": len(description) if description else 0,
        "canonical": cap(page.canonical),
        "robots_meta": cap(robots_meta),
        "h1_count": page.h1_count,
        "h1_first": " ".join("".join(page.first_h1).split())[:200] if page.h1_count else None,
        "hreflang": cap_list(page.hreflang),
        "schema_types": cap_list(page.schema_types),
        "image_count": page.images,
        "images_without_alt": page.without_alt,
        "word_count": page.words,
    }


def crawl_one(session_for: Callable[[], requests.Session], url: str, origin: Origin,
              sig_headers: dict | None, governor: RateLimitGovernor, timeout: int,
              save_html_dir: Path | None) -> dict:
    session = session_for()
    headers = headers_for(url, origin, sig_headers)
    record: dict = {"url": url, "template": classify(url), "signed": bool(sig_headers)}
    for attempt in range(4):
        governor.wait()
        if governor.aborted:
            # The crawl was stopped for sustained rate limiting. A URL that
            # never got a request is not written, so --resume picks it up.
            record["aborted"] = True
            break
        started = time.time()
        try:
            response = session.get(url, headers=headers, timeout=timeout,
                                   allow_redirects=False, stream=True)
        except requests.RequestException as exc:
            record["error"] = scrub(str(exc), sig_headers)[:300]
            time.sleep(1 + attempt)
            continue

        record["status"] = response.status_code
        record["elapsed_ms"] = int((time.time() - started) * 1000)
        if 300 <= response.status_code < 400:
            record["redirect_to"] = (response.headers.get("Location") or "")[:MAX_FIELD_CHARS]

        if response.status_code in RATE_LIMIT_STATUSES:
            response.close()
            record["rate_limited"] = True
            governor.backoff()
            continue

        governor.reward()
        record.pop("error", None)
        content_type = response.headers.get("Content-Type", "").split(";")[0].strip()[:100]
        record["content_type"] = content_type
        record["html"] = response.status_code == 200 and "html" in content_type
        if record["html"]:
            try:
                content, too_large = read_bounded(response, MAX_PAGE_BYTES)
            except requests.RequestException as exc:
                # read_bounded closes the response even when iter_content
                # fails. Retry without parsing or saving the partial body.
                record["html"] = False
                record["error"] = scrub(str(exc), sig_headers)[:300]
                time.sleep(1 + attempt)
                continue
            if too_large:
                record["html"] = False
                record["too_large"] = True
                return record
            text = scrub(decode_body(content, response), sig_headers)
            record.update(analyze_html(text))
            if save_html_dir:
                # Slugs alone collide after punctuation removal/truncation,
                # and omit query variants. Keep a readable prefix, but key
                # the artifact by the full URL, including path case.
                name = re.sub(r"[^A-Za-z0-9]+", "_", urlparse(url).path)[:48] or "index"
                digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
                filename = f"{name}-{digest}.html"
                (save_html_dir / filename).write_text(text, encoding="utf-8")
                record["html_file"] = filename
        else:
            response.close()
        return record

    record["failed"] = True
    return record


def summarize(records: list[dict]) -> dict:
    by_template = Counter(r["template"] for r in records)
    statuses = Counter(r.get("status") for r in records)
    # A 200 header does not make an exhausted body-read failure a success.
    ok = [r for r in records if r.get("status") == 200 and not r.get("failed")]
    # Sitemaps list agents.md, feeds and other non-HTML resources too; issue
    # counts only make sense for HTML documents.
    html_pages = [r for r in ok if r.get("html")]
    directives = Counter(token for r in html_pages for token in _robots_restrictions(r.get("robots_meta")))
    titles = Counter(r.get("title") for r in html_pages if r.get("title"))

    def count(predicate) -> int:
        return sum(1 for r in html_pages if predicate(r))

    schema_coverage: dict[str, int] = defaultdict(int)
    for record in html_pages:
        for schema_type in record.get("schema_types", []):
            schema_coverage[schema_type] += 1

    latencies = sorted(r["elapsed_ms"] for r in ok if r.get("elapsed_ms"))
    return {
        "pages_crawled": len(records),
        "pages_ok": len(ok),
        "html_documents": len(html_pages),
        "non_html_resources": len(ok) - len(html_pages),
        "redirects": sum(1 for r in records if r.get("redirect_to")),
        "too_large": sum(1 for r in records if r.get("too_large")),
        "content_types": {str(k): v for k, v in Counter(r.get("content_type") for r in ok).most_common()},
        "status_distribution": {str(k): v for k, v in statuses.most_common()},
        "template_distribution": dict(by_template.most_common()),
        "rate_limited_requests": sum(1 for r in records if r.get("rate_limited")),
        "issues": {
            "missing_title": count(lambda r: not r.get("title")),
            "title_over_60": count(lambda r: r.get("title_length", 0) > 60),
            "missing_meta_description": count(lambda r: not r.get("meta_description")),
            "meta_description_out_of_range": count(
                lambda r: r.get("meta_description")
                and not 150 <= r.get("meta_description_length", 0) <= 160),
            "duplicate_titles": sum(c for c in titles.values() if c > 1),
            "missing_canonical": count(lambda r: not r.get("canonical")),
            "noindex": directives["noindex"],
            "nofollow": directives["nofollow"],
            "h1_missing": count(lambda r: r.get("h1_count") == 0),
            "h1_multiple": count(lambda r: r.get("h1_count", 0) > 1),
            "thin_content_under_250_words": count(lambda r: r.get("word_count", 0) < 250),
            "images_without_alt": sum(r.get("images_without_alt", 0) for r in html_pages),
        },
        "schema_coverage": dict(sorted(schema_coverage.items(), key=lambda kv: -kv[1])),
        "latency_ms": {
            "p50": latencies[len(latencies) // 2] if latencies else None,
            "p95": latencies[int(len(latencies) * 0.95)] if latencies else None,
        },
        "duplicate_title_examples": [t for t, c in titles.most_common(10) if c > 1],
    }


def stratified_sample(records: list[dict], per_template: int) -> list[dict]:
    buckets: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        buckets[record["template"]].append(record)
    sample: list[dict] = []
    for items in buckets.values():
        ok = [r for r in items if r.get("html")] or items
        step = max(1, len(ok) // per_template)
        sample += ok[::step][:per_template]
    return sample


def _harder_than_unsigned(field: str, value) -> bool:
    """True when an env-file value would push an unsigned crawl past its limits."""
    if field == "max_pages":
        return value == 0 or value > UNSIGNED_MAX_PAGES
    if field == "concurrency":
        return value > UNSIGNED_CONCURRENCY
    if field == "delay":
        return value < UNSIGNED_DELAY
    return False


def resolve_settings(args: argparse.Namespace, env: dict, entry: dict | None, signed: bool) -> list[str]:
    """CLI flag beats the domain block, which beats the global keys, which beat
    the built-in defaults. Unset attributes on `args` are filled in place.

    The numeric settings end up inside shopify_env.CRAWL_BOUNDS whatever
    their source; the env parser already drops out-of-range values, this
    also clamps the command line.

    For an unsigned crawl the env file may only make the crawl gentler: a
    value that would lift the page cap, raise concurrency or shorten the
    delay is ignored, because the file is not proof of the merchant's
    consent. Returns one note per ignored value."""
    notes: list[str] = []
    builtin = dict(BUILTIN_DEFAULTS)
    builtin["max_pages"] = 0 if signed else UNSIGNED_MAX_PAGES
    builtin["concurrency"] = 6 if signed else UNSIGNED_CONCURRENCY
    builtin["delay"] = 0.2 if signed else UNSIGNED_DELAY
    layers = [builtin, env.get("crawl", {}), (entry or {}).get("crawl", {})]
    for field, fallback in builtin.items():
        if getattr(args, field, None) is None:
            value = fallback
            for layer in layers:
                if layer.get(field) is None or shopify_env.out_of_bounds(field, layer[field]):
                    continue
                if not signed and layer is not builtin and _harder_than_unsigned(field, layer[field]):
                    notes.append(f"{field.replace('_', '-')} = {layer[field]} from "
                                 f"{shopify_env.ENV_FILENAME} is ignored for an unsigned crawl; "
                                 f"pass it on the command line to override the unsigned limit")
                    continue
                value = layer[field]
            setattr(args, field, value)
    for field, (low, high) in shopify_env.CRAWL_BOUNDS.items():
        value = getattr(args, field)
        if value != value:  # NaN from the command line
            value = builtin[field]
        setattr(args, field, min(max(value, low), high))
    return notes


class ThreadSessions:
    """One requests.Session per worker thread. Sessions are not documented as
    thread-safe; DNS pinning is process-wide, so every session stays pinned."""

    def __init__(self):
        self._local = threading.local()
        self._all: list[requests.Session] = []
        self._lock = threading.Lock()

    def get(self) -> requests.Session:
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers.update(BASE_HEADERS)
            self._local.session = session
            with self._lock:
                self._all.append(session)
        return session

    def close(self) -> None:
        with self._lock:
            for session in self._all:
                session.close()
            self._all.clear()


def _log(message: str) -> None:
    print(message, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sitemap-driven Shopify storefront crawler")
    parser.add_argument("url", help="storefront root, e.g. https://shop.example")
    parser.add_argument("--out", default="./crawl", help="output directory in the working or temporary folder")
    # Defaults stay None so .shopify-env can fill them; the command line still wins.
    parser.add_argument("--max-pages", type=int,
                        help=f"0 = no cap; default no cap signed, {UNSIGNED_MAX_PAGES} unsigned")
    parser.add_argument("--concurrency", type=int, help="1-16; default 6 signed, 2 unsigned")
    parser.add_argument("--delay", type=float, help="0-60 s base delay per request; grows on 429")
    parser.add_argument("--timeout", type=int)
    parser.add_argument("--sample-per-template", type=int)
    parser.add_argument("--include", help="regex; crawl only matching URLs")
    parser.add_argument("--exclude", help="regex; skip matching URLs")
    parser.add_argument("--save-html", action="store_true", default=None)
    parser.add_argument("--resume", action="store_true", help="skip URLs already in pages.jsonl")
    parser.add_argument("--ignore-robots", action="store_true",
                        help="also crawl URLs that robots.txt disallows and skip its Crawl-delay. "
                             "Off by default: robots.txt is respected. Command line only; "
                             ".shopify-env cannot set it")
    parser.add_argument("--no-signature", action="store_true",
                        help="crawl unsigned even when a signature exists")
    parser.add_argument("--json", action="store_true", help="print the full summary as JSON")
    args = parser.parse_args(argv)
    if args.max_pages is not None and args.max_pages < 0:
        parser.error("--max-pages must be 0 (no cap) or a positive number")
    out_dir = output_file.folder_or_error(parser, args.out, "pages.jsonl", "summary.json", "sample.json", "html", "html/*")

    raw = args.url if "://" in args.url else f"https://{args.url}"
    try:
        norm_url, _ = validate_url_strict(raw)
    except URLSafetyError as exc:
        _log(f"Error: {exc}")
        return 1
    parsed = urlparse(norm_url)
    origin = Origin(parsed.scheme, parsed.netloc)
    authority = origin.authority

    env = shopify_env.load()
    if env["path"]:
        _log(f"Using crawl settings from {env['path']}")
        warning = shopify_env.gitignore_warning(env["path"])
        if warning:
            _log(warning)
        for problem in env["problems"]:
            _log(f"  {problem}")

    # Only a block that passes shopify_env.signing_state is sent and gets the
    # signed limits. Every other case crawls unsigned, with the reason logged.
    entry = env["authorities"].get(authority)
    sig_headers = None
    unsigned_reason = None
    unsigned_limits = (f"{UNSIGNED_MAX_PAGES} pages, concurrency {UNSIGNED_CONCURRENCY}, "
                       f"{UNSIGNED_DELAY:g} s delay")
    if args.no_signature:
        unsigned_reason = "no_signature_flag"
        entry = None
    elif entry and origin.scheme != "https":
        _log(f"WARNING: {origin.root} is not https; the signature for {authority} is never sent "
             f"over plain http. Crawling unsigned; use https://{authority} for a signed crawl.")
        unsigned_reason = "insecure_scheme"
        entry = None
    elif entry:
        state, detail = shopify_env.signing_state(entry)
        if state == "valid":
            sig_headers = shopify_env.signature_headers(entry)
            _log(f"Crawler Access signature active for {authority} ({detail})")
        else:
            if state == "invalid":
                _log(f"WARNING: the signature block for {authority} is not usable ({detail}). "
                     f"It is not sent; crawling unsigned at the unsigned limits ({unsigned_limits}).")
            else:
                _log(f"WARNING: signature for {authority} is expired. It is not sent; crawling "
                     f"unsigned at the unsigned limits ({unsigned_limits}).")
            unsigned_reason = f"signature_{state}"
            entry = None
    else:
        unsigned_reason = "no_signature"
        _log(f"No signature for {authority}; crawling unsigned.")

    for note in resolve_settings(args, env, entry, bool(sig_headers)):
        _log(f"  {note}")

    try:
        include = re.compile(args.include) if args.include else None
        exclude = re.compile(args.exclude) if args.exclude else None
    except re.error as exc:
        _log(f"Error: the include or exclude pattern is not a valid regular expression: {exc}")
        return 2

    out_dir.mkdir(parents=True, exist_ok=True)
    pages_file = out_dir / "pages.jsonl"
    html_dir = None
    if args.save_html:
        html_dir = out_dir / "html"
        html_dir.mkdir(exist_ok=True)

    governor = RateLimitGovernor(args.delay)
    sessions = ThreadSessions()
    records: list[dict] = []
    previous: dict[str, dict] = {}
    with safe_requests_session(origin.root) as session:
        session.headers.update(BASE_HEADERS)

        # robots.txt: 200 gives the rules (an oversized file is used up to the
        # byte limit), another 3xx/4xx answer means there are none, and a
        # server error or no answer means the rules are unknown.
        robots_url = f"{origin.root}/robots.txt"
        robots_text = None
        robots_unknown = None
        robots_throttled = False
        try:
            robots_response = session.get(robots_url, timeout=15, allow_redirects=False, stream=True,
                                          headers=headers_for(robots_url, origin, sig_headers))
            if robots_response.status_code == 200:
                content, _ = read_bounded(robots_response, MAX_ROBOTS_BYTES)
                robots_text = content.decode("utf-8", errors="replace")
            else:
                robots_response.close()
                if robots_response.status_code in RATE_LIMIT_STATUSES or robots_response.status_code >= 500:
                    robots_unknown = f"answered {robots_response.status_code}"
                    robots_throttled = robots_response.status_code in RATE_LIMIT_STATUSES
        except requests.RequestException:
            robots_unknown = "could not be fetched"

        robots = None
        if args.ignore_robots:
            _log("WARNING: --ignore-robots is set. URLs that robots.txt disallows are crawled "
                 "and its Crawl-delay is not applied.")
        elif robots_unknown:
            _log(f"Error: {robots_url} {robots_unknown}, so its rules are unknown and nothing "
                 f"was crawled. Try again later."
                 + (" Shopify treats a rate-limit answer to a signed request as an invalid "
                    "signature." if sig_headers and robots_throttled else ""))
            return 1
        elif robots_text:
            robots = RobotFileParser()
            robots.parse(robots_text.splitlines())
            try:
                crawl_delay = float(robots.crawl_delay(USER_AGENT) or 0)
            except (TypeError, ValueError):
                crawl_delay = 0.0
            if crawl_delay > args.delay:
                args.delay = min(crawl_delay, shopify_env.CRAWL_BOUNDS["delay"][1])
                governor.raise_base_delay(args.delay)
                _log(f"robots.txt asks for a Crawl-delay; using {args.delay:g} s between requests")

        _log(f"Discovering URLs from sitemaps of {origin.root} ...")
        urls, discovery = fetch_sitemap_urls(session, origin, governor, sig_headers=sig_headers,
                                             target=args.max_pages, robots_text=robots_text, log=_log)
        if governor.aborted:
            urls = []
        elif not urls:
            root_sitemap = f"{origin.root}/sitemap.xml"
            redirects = dict(reversed(discovery["redirects"]))
            if redirects:
                source = root_sitemap if root_sitemap in redirects else next(iter(redirects))
                _log(f"Error: no sitemap URLs found. {source} "
                     f"{describe_redirect(origin, redirects[source])}.")
            elif discovery["rate_limited"]:
                _log("Error: no sitemap URLs found; the sitemap requests were rate limited. "
                     "Try again later.")
            else:
                _log("Error: no sitemap URLs found. Shopify storefronts always expose /sitemap.xml; "
                     "check the host, or whether the store is password-protected.")
            return 1

        found = len(urls)
        if include:
            urls = [u for u in urls if include.search(u)]
        if exclude:
            urls = [u for u in urls if not exclude.search(u)]
        if found and not urls:
            _log(f"Error: the include and exclude patterns left none of the {found} discovered "
                 f"URLs; nothing was crawled. Check the patterns"
                 + (f" (discovery stops at --max-pages {args.max_pages} URLs before they apply)."
                    if args.max_pages else "."))
            return 2

        if robots:
            allowed = [u for u in urls if robots.can_fetch(USER_AGENT, u)]
            if len(allowed) < len(urls):
                _log(f"  robots.txt disallows {len(urls) - len(allowed)} of {len(urls)} URLs; skipped")
            if urls and not allowed:
                _log("Error: robots.txt disallows every discovered URL for this crawler; "
                     "nothing was crawled.")
                return 1
            urls = allowed

        if args.resume and pages_file.exists():
            # A URL counts as done once it has a record that is not a failure;
            # failed and rate-limited URLs are fetched again.
            # Reusing an output directory must not import another store's
            # records, or pages outside this run's sitemap/filter/robots scope.
            eligible_urls = set(urls)
            with pages_file.open(encoding="utf-8") as earlier:
                for line in earlier:
                    try:
                        record = json.loads(line)
                        if record.get("url") not in eligible_urls:
                            continue
                        if record.get("failed"):
                            previous.pop(record["url"], None)
                        else:
                            previous[record["url"]] = record
                    except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
                        continue
            urls = [u for u in urls if u not in previous]
            _log(f"Resuming: {len(previous)} already crawled, {len(urls)} left")

        discovered = len(urls) + len(previous)
        if args.max_pages and len(urls) > args.max_pages:
            _log(f"Capping at --max-pages {args.max_pages} of {len(urls)} discovered URLs; "
                 f"report this truncation in the audit.")
            urls = urls[:args.max_pages]

        if urls and not governor.aborted:
            _log(f"Crawling {len(urls)} URLs, concurrency {args.concurrency}, delay {args.delay}s"
                 + ("" if args.max_pages else " (no page cap)"))
            progress_every = max(25, min(500, len(urls) // 50 or 25))
            started_at = time.time()
            mode = "a" if (args.resume and pages_file.exists()) else "w"
            cancelled = False
            index = 0

            try:
                with pages_file.open(mode, encoding="utf-8") as sink:
                    with futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:
                        pending = {pool.submit(crawl_one, sessions.get, url, origin, sig_headers,
                                               governor, args.timeout, html_dir): url for url in urls}
                        for future in futures.as_completed(pending):
                            if governor.aborted and not cancelled:
                                cancelled = True
                                for waiting in pending:
                                    waiting.cancel()
                                _log(f"  stopping: {RATE_LIMIT_ABORT_STREAK} rate-limit responses in a row")
                            if future.cancelled():
                                continue
                            record = future.result()
                            if record.pop("aborted", False) and "status" not in record and "error" not in record:
                                continue
                            index += 1
                            sink.write(json.dumps(record, ensure_ascii=False) + "\n")
                            sink.flush()
                            records.append(record)
                            if index % progress_every == 0 or index == len(urls):
                                elapsed = time.time() - started_at
                                eta = elapsed / (index / len(urls)) - elapsed
                                _log(f"  {index}/{len(urls)} ({index / len(urls):.0%}) ETA {eta / 60:.0f} min, "
                                     f"delay {governor.delay:.2f}s, {governor.hits} rate-limit hits")
            finally:
                sessions.close()

    records += previous.values()

    summary = summarize(records)
    summary["authority"] = authority
    summary["signed"] = bool(sig_headers)
    summary["unsigned_reason"] = unsigned_reason
    summary["urls_discovered"] = discovered
    summary["discovery_capped"] = discovery["discovery_capped"]
    summary["rate_limit_hits"] = governor.hits
    summary["aborted"] = "rate_limited" if governor.aborted else None
    summary["truncated"] = governor.aborted or bool(discovery["discovery_capped"]) or (
        bool(args.max_pages) and discovered > summary["pages_crawled"])
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "sample.json").write_text(
        json.dumps(stratified_sample(records, args.sample_per_template), indent=2, ensure_ascii=False),
        encoding="utf-8")

    _log(f"Done. {summary['pages_crawled']} pages -> {out_dir}")
    print(json.dumps(summary if args.json else summary["issues"], indent=2, ensure_ascii=False))

    signature_hint = ("Shopify treats a rate-limit answer to a signed request as an invalid "
                      "signature; check its expiry and that the host matches the one it was "
                      "issued for.")
    if governor.aborted:
        _log(f"WARNING: crawl stopped early after {RATE_LIMIT_ABORT_STREAK} rate-limit responses "
             f"in a row. The artifacts are partial ({summary['pages_crawled']} pages); run again "
             f"later with --resume." + (f" {signature_hint}" if sig_headers else ""))
        return 5
    if governor.hits and sig_headers:
        _log(f"WARNING: rate limited despite a signature. {signature_hint}")
        return 5
    return 0


if __name__ == "__main__":
    sys.exit(main())
