#!/usr/bin/env python3
"""
Common Crawl Web Graph parser for Claude SEO.

Downloads and parses Common Crawl's domain-level web graph ranking data to
extract PageRank, harmonic centrality, crawl/ranking presence, and host counts.
No API key needed (public data).

Data source: s3://commoncrawl/projects/hyperlinkgraph/
Releases: Monthly, each built from three crawls (cc-main-YYYY-mon-mon-mon)

The rank file lists the domains with the highest harmonic centrality first and
is about 2.4 GB. By default the scan stops after 500 MiB. A domain that was not
found by then gets status "below_scanned_range" with the number of domains read:
it may be ranked further down, and nothing was proven about its absence.

The graph holds registrable domains (example.com, example.co.uk), not hosts. The
input may be a URL or an international name. A subdomain is an error that names the
domain to enter. Where the script cannot tell, it looks the name up and reports an
error, not an absence, when there is no row.

Status values:
    success              Exact row found, or the whole graph was read.
    below_scanned_range  Not among the first `domains_scanned` domains. Not an
                         error, not a zero, and not "missing from Common Crawl".
    error                The lookup failed. See the error field.

Usage:
    python commoncrawl_graph.py example.com --json
    python commoncrawl_graph.py example.com --full-download --json
    python commoncrawl_graph.py example.com --update --json
    python commoncrawl_graph.py --info --json
    python commoncrawl_graph.py example.com --release cc-main-2026-jul-aug-sep --json
"""

import argparse
import gzip
import io
import json
import os
import re
import sys
import time
from typing import Optional

try:
    import idna  # a dependency of requests
    import requests
except ImportError:
    print("Error: requests library required. Install with: pip install requests")
    sys.exit(1)

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _SCRIPTS_DIR)
try:
    from backlinks_auth import get_cache_dir
    from google_auth import validate_url
    from validate_backlink_report import _host
except ImportError:
    print("Error: backlinks_auth.py, google_auth.py and validate_backlink_report.py required in scripts/",
          file=sys.stderr)
    sys.exit(1)

# Common Crawl web graph base URL (HTTP access to S3 bucket)
CC_GRAPH_BASE = "https://data.commoncrawl.org/projects/hyperlinkgraph"

# Common Crawl's own list of published web graphs, newest first. Read at
# run time so a new release is picked up without editing this file.
CC_GRAPHINFO_URL = "https://index.commoncrawl.org/graphinfo.json"

# Fallback when graphinfo.json cannot be read (newest first).
# Naming convention: cc-main-YYYY-mon-mon-mon (lowercase month abbreviations).
# Common Crawl now publishes a graph every month from three consecutive
# crawls; this fallback keeps one release per quarter.
KNOWN_RELEASES = [
    "cc-main-2026-oct-nov-dec",
    "cc-main-2026-jul-aug-sep",
    "cc-main-2026-apr-may-jun",
    "cc-main-2026-jan-feb-mar",
    "cc-main-2025-oct-nov-dec",
    "cc-main-2025-jul-aug-sep",
    "cc-main-2025-apr-may-jun",
    "cc-main-2025-jan-feb-mar",
    "cc-main-2024-oct-nov-dec",
]

# Graph file types: filenames include the release name as prefix
# e.g., domain/cc-main-2026-jan-feb-mar-domain-vertices.txt.gz
VERTICES_SUFFIX = "-domain-vertices.txt.gz"
EDGES_SUFFIX = "-domain-edges.txt.gz"
RANKINGS_SUFFIX = "-domain-ranks.txt.gz"
MAX_COMPRESSED_BYTES = 500 * 1024 * 1024  # 500 MiB safety cap


class ScanCapReached(Exception):
    """The scan stopped at the download cap before the file ended."""

    def __init__(self, domains_scanned: int):
        super().__init__(
            f"scan stopped at the {MAX_COMPRESSED_BYTES // (1024 * 1024)} MiB download limit "
            f"after {domains_scanned:,} domains"
        )
        self.domains_scanned = domains_scanned


def _graph_file_url(release: str, suffix: str) -> str:
    """Build the full URL for a CC web graph file."""
    return f"{CC_GRAPH_BASE}/{release}/domain/{release}{suffix}"


def _safe_float(s: str) -> Optional[float]:
    """Safely parse a float from a string, returning None on failure."""
    try:
        return float(s)
    except (ValueError, TypeError):
        return None


def _full_download_sizes(release: str) -> Optional[tuple]:
    """Return the byte sizes of the (rank, vertices) files, or None if unknown."""
    sizes = []
    for suffix in (RANKINGS_SUFFIX, VERTICES_SUFFIX):
        try:
            resp = requests.head(_graph_file_url(release, suffix), timeout=10, allow_redirects=True)
            resp.raise_for_status()
            sizes.append(int(resp.headers["Content-Length"]))
        except (requests.exceptions.RequestException, KeyError, ValueError):
            return None
    return tuple(sizes)


def _published_releases(limit: int = 3) -> list:
    """Return up to `limit` release ids from graphinfo.json, newest first.

    Returns [] on any network or format problem, so callers fall back to
    KNOWN_RELEASES. Ids that fail _RELEASE_RE are skipped, because a release
    id is interpolated into a download URL and a cache path.
    """
    try:
        resp = requests.get(CC_GRAPHINFO_URL, timeout=10)
        resp.raise_for_status()
        graphs = resp.json()
    except (requests.exceptions.RequestException, ValueError):
        return []
    if not isinstance(graphs, list):
        return []
    releases = []
    for graph in graphs:
        release = graph.get("id") if isinstance(graph, dict) else None
        if isinstance(release, str) and _RELEASE_RE.match(release):
            releases.append(release)
        if len(releases) >= limit:
            break
    return releases


def _get_latest_release() -> Optional[str]:
    """
    Discover the latest available CC web graph release.

    Asks Common Crawl's graphinfo.json for the newest graph first, then
    falls back to KNOWN_RELEASES. Returns the first release whose domain
    vertices file exists.

    Returns:
        Release name (e.g., 'cc-main-2026-jul-aug-sep') or None.
    """
    for release in _published_releases() + KNOWN_RELEASES:
        url = _graph_file_url(release, VERTICES_SUFFIX)
        try:
            resp = requests.head(url, timeout=10, allow_redirects=True)
            if resp.status_code == 200:
                return release
        except requests.exceptions.RequestException:
            continue
    return None


_CACHE_COMPONENT_RE = re.compile(r"[^A-Za-z0-9._-]")

# A Common Crawl release id, e.g. cc-main-2026-jan-feb-mar. Anchored, and no
# '..' anywhere, because this value lands in a filesystem path and a URL path.
# \Z, not $: $ also matches before a trailing newline.
_RELEASE_RE = re.compile(r"^(?!.*\.\.)[A-Za-z0-9._-]+\Z")


def _safe_cache_component(value: str) -> str:
    """Reduce one path component to a conservative charset.

    Everything outside [A-Za-z0-9._-] becomes '_', then any run of dots is
    collapsed so '..' can never survive. Both halves matter: stripping
    separators alone still lets '..' through on a caller that joins
    differently, and collapsing dots alone still lets a separator through.
    """
    cleaned = _CACHE_COMPONENT_RE.sub("_", value)
    while ".." in cleaned:
        cleaned = cleaned.replace("..", "_")
    return cleaned.strip("._") or "_"


def _get_cache_path(domain: str, release: str, data_type: str) -> str:
    """Get the cache file path for a domain's data.

    Both `domain` and `release` reach this from the CLI. `release` used to be
    interpolated raw, so `--release ../../../../tmp/x` escaped the cache
    directory and `_save_cache`'s open(..., "w") wrote outside it. Every
    component is now sanitised, and the joined result is asserted to stay
    inside the cache directory as defence in depth.
    """
    cache_dir = get_cache_dir()
    safe_domain = _safe_cache_component(domain)
    safe_release = _safe_cache_component(release)
    safe_type = _safe_cache_component(data_type)
    path = os.path.join(cache_dir, f"{safe_domain}-{safe_release}-{safe_type}.json")

    resolved = os.path.realpath(path)
    root = os.path.realpath(cache_dir)
    if not (resolved == root or resolved.startswith(root + os.sep)):
        raise ValueError(f"refusing to build a cache path outside {root}")
    return path


def _is_cached(domain: str, release: str) -> Optional[dict]:
    """Check if domain data is cached for a given release."""
    cache_path = _get_cache_path(domain, release, "combined")
    if os.path.exists(cache_path):
        try:
            with open(cache_path, "r") as f:
                cached = json.load(f)
            # Check cache age (90 days max)
            cached_time = cached.get("metadata", {}).get("cached_at", 0)
            if (cached.get("metadata", {}).get("lookup_complete") is True
                    and time.time() - cached_time < 90 * 86400):
                return cached
        except (json.JSONDecodeError, IOError):
            pass
    return None


def _save_cache(domain: str, release: str, data: dict) -> None:
    """Save domain data to cache."""
    cache_path = _get_cache_path(domain, release, "combined")
    data.setdefault("metadata", {})["cached_at"] = time.time()
    with open(cache_path, "w") as f:
        json.dump(data, f, indent=2)


def _stream_gz_chunked(url: str, target_domain: str, timeout: int = 120,
                        max_lines: int = 0, domain_column: int = 4,
                        required_fields: int = 6, capped: bool = True) -> list:
    """
    Stream a gzipped file and filter for lines matching the target domain.

    Reads and decompresses large files incrementally. Matches exact domain
    fields and stops once enough records are found. An incomplete scan raises
    instead of returning an empty list that could be mistaken for absence:
    ScanCapReached at the download cap, another exception on a failure.

    Args:
        url: URL of the gzipped file.
        target_domain: Domain to filter for (may be reversed, e.g., com.google).
        timeout: Request timeout in seconds.
        max_lines: Maximum matching lines to return (0 = unlimited).
        domain_column: Column containing the exact reversed domain.
        required_fields: Minimum number of fields in each data row.
        capped: Stop at MAX_COMPRESSED_BYTES. False reads the whole file.

    Returns:
        List of matching lines (tab-separated field lists).
    """
    matches = []
    total_downloaded = 0
    rows_read = 0
    response = requests.get(
        url, stream=True, timeout=timeout, headers={"Accept-Encoding": "identity"},
    )

    class BoundedReader:
        def read(self, size=-1):
            nonlocal total_downloaded
            if not capped:
                chunk = response.raw.read(size)
                total_downloaded += len(chunk)
                return chunk
            remaining = MAX_COMPRESSED_BYTES - total_downloaded
            requested = min(size, remaining + 1) if size >= 0 else remaining + 1
            chunk = response.raw.read(requested)
            total_downloaded += len(chunk)
            if total_downloaded > MAX_COMPRESSED_BYTES:
                raise ScanCapReached(rows_read)
            return chunk

    try:
        response.raise_for_status()
        if getattr(response, "status_code", 200) != 200 or "Content-Range" in response.headers:
            raise ValueError("Common Crawl did not return a complete HTTP 200 response")
        # GzipFile checks stream completion and handles concatenated members;
        # TextIOWrapper preserves UTF-8 sequences and a final unterminated row.
        # A failed or capped scan raises instead of establishing absence.
        with gzip.GzipFile(fileobj=BoundedReader()) as compressed:
            prefix = compressed.peek(2)
            if total_downloaded == 0:
                raise ValueError("Common Crawl returned an empty HTTP response")
            # A .gz representation may also have an HTTP gzip encoding. Some
            # servers label the single file layer as Content-Encoding: gzip,
            # so unwrap a second layer only when it is actually present.
            if (response.headers.get("Content-Encoding", "").lower() in {"gzip", "x-gzip"}
                    and prefix.startswith(b"\x1f\x8b")):
                text_stream = gzip.GzipFile(fileobj=compressed, mode="rb")
            else:
                text_stream = compressed
            with io.TextIOWrapper(text_stream, encoding="utf-8") as text:
                for line in text:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    fields = line.split("\t")
                    if len(fields) < required_fields:
                        raise ValueError("Common Crawl returned a malformed graph row")
                    rows_read += 1
                    if fields[domain_column] == target_domain:
                        matches.append(fields)
                        if max_lines and len(matches) >= max_lines:
                            return matches
    finally:
        response.close()

    return matches


_HOST_RE = re.compile(r"(?:[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]")

# No public suffix list is among the dependencies, so these three sets cover the
# common cases and everything else counts as unknown, never as a subdomain.
_SECOND_LEVEL = frozenset({
    "ac", "co", "com", "edu", "gob", "gouv", "gov", "govt", "ltd", "mil", "ne", "net", "nhs",
    "or", "org", "plc", "sch",
})
_FLAT_COUNTRY_TLDS = frozenset({"ch", "de", "dk", "eu", "nl"})  # registered directly under the TLD
_TLDS_WITH_SUFFIXES = frozenset({"aero", "name", "pro"})
_SHARED_NOTE = (
    "Not on a shared platform such as myshopify.com, vercel.app or github.io: those numbers "
    "belong to the platform, so report 'Not Assessed' for the site."
)


def _registrable(host: str) -> Optional[str]:
    """Return the registrable domain of an ASCII host, or None when it is not known."""
    labels = host.split(".")
    tld = labels[-1]
    if len(labels) == 2:
        return host
    if len(tld) == 2 and tld not in _FLAT_COUNTRY_TLDS:
        return ".".join(labels[-3:]) if labels[-2] in _SECOND_LEVEL else None
    if tld.startswith("xn--") or tld in _TLDS_WITH_SUFFIXES:
        return None
    return ".".join(labels[-2:])


def _graph_domain(value: str) -> tuple:
    """Reduce an input to (domain as the graph writes it, whether it is surely registrable).

    Raises ValueError for an input that is no domain name, and for a subdomain.
    """
    host = _host(value)
    if not host.isascii():
        try:
            host = idna.encode(host, uts46=True).decode("ascii")
        except idna.IDNAError as exc:
            raise ValueError(f"Not a valid domain name: {value[:100]!r} ({exc})") from exc
    if len(host) > 253 or not _HOST_RE.fullmatch(host):
        raise ValueError(f"Not a domain name: {value[:100]!r}. Enter a domain such as example.com.")
    registrable = _registrable(host)
    if host.startswith("www.") and registrable != host:
        host = host[4:]
        registrable = _registrable(host)
    if registrable and registrable != host:
        raise ValueError(
            f"{host} is a subdomain, and the Common Crawl domain graph holds registrable domains "
            f"only. Enter {registrable} instead; the result then covers that whole domain. {_SHARED_NOTE}"
        )
    return host, registrable is not None


def get_domain_metrics(domain: str, release: Optional[str] = None,
                       force_update: bool = False, timeout: int = 120,
                       top_referrers: int = 20, full_download: bool = False) -> dict:
    """
    Get domain-level ranking metrics from Common Crawl web graph.

    Args:
        domain: Target domain (e.g., 'example.com') or a URL on it. Not a subdomain.
        release: CC release name. Auto-detects latest if None.
        force_update: Force re-download, bypassing cache.
        timeout: Download timeout in seconds.
        top_referrers: Legacy no-op; referring domains are not extracted.
        full_download: Read past the 500 MiB cap (about 2.4 GB). The size goes
            to stderr before the download starts.

    Returns:
        Standard response dict with domain metrics. Status is "success",
        "below_scanned_range" (cap reached without a hit) or "error".
    """
    # Clean domain
    domain = domain.strip()
    if domain.lower().startswith(("http://", "https://")) and not validate_url(domain):
        return {
            "status": "error",
            "data": None,
            "error": f"Invalid or blocked URL: {domain}",
            "metadata": {"source": "commoncrawl"},
        }
    try:
        domain, surely_registrable = _graph_domain(domain)
    except ValueError as exc:
        return {
            "status": "error",
            "data": None,
            "error": str(exc),
            "metadata": {"source": "commoncrawl"},
        }
    subdomain_note = "" if surely_registrable else (
        f" {domain} may be a subdomain, and the graph holds registrable domains only: if it is one, "
        f"enter the domain itself, for example {domain.split('.', 1)[1]}. {_SHARED_NOTE}"
    )

    # Find release
    if not release:
        release = _get_latest_release()
        if not release:
            return {
                "status": "error",
                "data": None,
                "error": "Could not find any Common Crawl web graph release. Check connectivity.",
                "metadata": {"source": "commoncrawl"},
            }

    # Check cache
    if not force_update:
        cached = _is_cached(domain, release)
        data = cached.get("data") if cached else None
        # Older versions also cached the "absence" of subdomains.
        if cached and (surely_registrable or (isinstance(data, dict) and data.get("in_crawl"))):
            if isinstance(data, dict):
                data.pop("top_referring_domains", None)
                data.pop("referring_domains_sample", None)
            cached["metadata"]["from_cache"] = True
            return cached

    if full_download:
        sizes = _full_download_sizes(release)
        if sizes is None:
            return {
                "status": "error", "data": None,
                "error": "Could not read the Common Crawl file sizes, so the full download was not started.",
                "metadata": {"source": "commoncrawl", "release": release},
            }
        print(
            f"Full Common Crawl download for {release}: up to {sizes[0] / 1e9:.2f} GB for the rank "
            f"file, plus {sizes[1] / 1e9:.2f} GB if the domain has no rank row. The files are "
            "streamed, not kept on disk; only the result is cached.",
            file=sys.stderr, flush=True,
        )

    # Fetch rankings file (has PageRank + harmonic centrality + reversed domain names)
    # Format: harmonicc_pos \t harmonicc_val \t pr_pos \t pr_val \t host_rev \t n_hosts
    # Domains are reversed: com.google = google.com
    rankings_url = _graph_file_url(release, RANKINGS_SUFFIX)
    rankings_data = {}

    # Reverse domain for matching: google.com -> com.google
    reversed_domain = ".".join(reversed(domain.split(".")))

    try:
        ranking_matches = _stream_gz_chunked(rankings_url, reversed_domain,
                                              timeout=timeout, max_lines=1,
                                              capped=not full_download)
        for fields in ranking_matches:
            if len(fields) >= 6:
                # fields[4] is the reversed hostname (e.g., com.google)
                if fields[4] == reversed_domain:
                    rankings_data = {
                        "harmonic_centrality_rank": int(fields[0]) if fields[0].isdigit() else None,
                        "harmonic_centrality": _safe_float(fields[1]),
                        "pagerank_rank": int(fields[2]) if fields[2].isdigit() else None,
                        "pagerank": _safe_float(fields[3]),
                        "n_hosts": int(fields[5]) if fields[5].isdigit() else None,
                    }
                    break
    except ScanCapReached as cap:
        # Unknown, not absent: every metric stays null and nothing is cached.
        return {
            "status": "below_scanned_range",
            "data": {
                "domain": domain,
                "in_crawl": None,
                "in_rankings": None,
                "pagerank": None,
                "pagerank_rank": None,
                "harmonic_centrality": None,
                "harmonic_centrality_rank": None,
                "n_hosts": None,
                "domains_scanned": cap.domains_scanned,
                "note": (
                    f"Not among the first {cap.domains_scanned:,} domains of the rank file (highest "
                    f"harmonic centrality first). The {cap}, so the domain may still be ranked "
                    "further down. Do not report it as missing from Common Crawl or as zero. "
                    f"--full-download reads the whole file (about 2.4 GB).{subdomain_note}"
                ),
            },
            "error": None,
            "metadata": {
                "source": "commoncrawl",
                "release": release,
                "from_cache": False,
                "lookup_complete": False,
                "scan_limit_bytes": MAX_COMPRESSED_BYTES,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            },
        }
    except Exception as e:
        return {
            "status": "error", "data": None,
            "error": f"Common Crawl ranking lookup was incomplete: {e}",
            "metadata": {"source": "commoncrawl", "release": release},
        }

    # A matching row establishes presence even when its PageRank is zero.
    in_rankings = bool(rankings_data)
    in_crawl = in_rankings  # If in rankings, definitely in crawl

    if not in_rankings:
        vertices_url = _graph_file_url(release, VERTICES_SUFFIX)
        try:
            vertex_matches = _stream_gz_chunked(vertices_url, reversed_domain,
                                                 timeout=min(timeout, 60), max_lines=1,
                                                 domain_column=1, required_fields=2,
                                                 capped=not full_download)
            in_crawl = len(vertex_matches) > 0
        except Exception as e:
            return {
                "status": "error", "data": None,
                "error": f"Common Crawl vertex lookup was incomplete: {e}",
                "metadata": {"source": "commoncrawl", "release": release},
            }

    if not in_crawl and not surely_registrable:
        return {
            "status": "error", "data": None,
            "error": f"No row for {domain} in this Common Crawl release.{subdomain_note}",
            "metadata": {"source": "commoncrawl", "release": release},
        }

    # Build appropriate note based on what we found
    if in_rankings:
        note = "Domain-level metrics from CC web graph. A new graph comes out monthly."
    elif in_crawl:
        # Ranks cover every domain of the graph, so this means the two files
        # disagree. Common Crawl has no ranking threshold.
        note = ("Domain is in the CC graph but has no row in the rank file. The two files disagree; "
                "this says nothing about the domain's authority.")
    else:
        note = ("Domain not found in this Common Crawl release (the whole graph was read). It may be "
                "too new or not yet crawled.")

    result = {
        "status": "success",
        "data": {
            "domain": domain,
            "in_crawl": in_crawl,
            "in_rankings": in_rankings,
            "pagerank": rankings_data.get("pagerank"),
            "pagerank_rank": rankings_data.get("pagerank_rank"),
            "harmonic_centrality": rankings_data.get("harmonic_centrality"),
            "harmonic_centrality_rank": rankings_data.get("harmonic_centrality_rank"),
            "n_hosts": rankings_data.get("n_hosts"),
            "note": note,
        },
        "error": None,
        "metadata": {
            "source": "commoncrawl",
            "release": release,
            "from_cache": False,
            "lookup_complete": True,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
    }

    # Cache the result
    _save_cache(domain, release, result)

    return result


def get_graph_info() -> dict:
    """
    Get information about available CC web graph releases and cache status.

    Returns:
        Standard response dict with release info.
    """
    latest = _get_latest_release()
    cache_dir = get_cache_dir()
    cached_files = []
    if os.path.exists(cache_dir):
        cached_files = [f for f in os.listdir(cache_dir) if f.endswith(".json")]

    return {
        "status": "success",
        "data": {
            "latest_release": latest,
            "known_releases": KNOWN_RELEASES,
            "cache_dir": cache_dir,
            "cached_files": len(cached_files),
            "cached_domains": [f.split("-cc-main")[0] for f in cached_files],
        },
        "error": None,
        "metadata": {
            "source": "commoncrawl",
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
    }


def main():
    parser = argparse.ArgumentParser(
        description="Common Crawl Web Graph parser for Claude SEO"
    )
    parser.add_argument(
        "domain",
        nargs="?",
        default=None,
        help="Target domain to look up (e.g., example.com)",
    )
    parser.add_argument(
        "--info",
        action="store_true",
        help="Show available releases and cache status",
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="Force re-download, bypassing cache",
    )
    parser.add_argument(
        "--release",
        default=None,
        help="Specific CC release to query (e.g., cc-main-2026-jan-feb-mar)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=120,
        help="Download timeout in seconds (default: 120)",
    )
    parser.add_argument(
        "--full-download",
        action="store_true",
        help="Read the whole rank file (about 2.4 GB) instead of stopping at 500 MiB. "
             "Prints the size first",
    )
    parser.add_argument(
        "--top-referrers",
        type=int,
        default=20,
        help="Legacy no-op; referring domains are not extracted",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output as JSON",
    )

    args = parser.parse_args()

    if args.info:
        result = get_graph_info()
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            data = result["data"]
            print("Common Crawl Web Graph Info")
            print(f"  Latest release: {data.get('latest_release', 'unknown')}")
            print(f"  Known releases: {', '.join(data.get('known_releases', []))}")
            print(f"  Cache dir:      {data.get('cache_dir', 'N/A')}")
            print(f"  Cached domains: {data.get('cached_files', 0)}")
        return

    if not args.domain:
        print("Error: domain argument required (or use --info)", file=sys.stderr)
        sys.exit(1)

    # Reject a malformed release rather than silently sanitising it. The value
    # is interpolated into both a cache filename and a download URL
    # (_graph_file_url), so quietly rewriting it for one and not the other
    # would make the cache key disagree with what was actually fetched.
    if args.release is not None and not _RELEASE_RE.match(args.release):
        print(
            f"Error: invalid --release {args.release!r}. Expected a release id "
            "such as cc-main-2026-jan-feb-mar (letters, digits, dot, dash, "
            "underscore only).",
            file=sys.stderr,
        )
        sys.exit(1)

    result = get_domain_metrics(
        domain=args.domain,
        release=args.release,
        force_update=args.update,
        timeout=args.timeout,
        top_referrers=args.top_referrers,
        full_download=args.full_download,
    )

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["status"] == "success" and result["data"]:
            data = result["data"]
            cached = result.get("metadata", {}).get("from_cache", False)
            release = result.get("metadata", {}).get("release", "unknown")
            print(f"Common Crawl Domain Metrics: {data.get('domain', args.domain)}")
            print(f"  Release:                   {release} {'(cached)' if cached else ''}")
            print(f"  PageRank:                  {data.get('pagerank', 'N/A')} (rank #{data.get('pagerank_rank', 'N/A')})")
            print(f"  Harmonic Centrality:       {data.get('harmonic_centrality', 'N/A')} (rank #{data.get('harmonic_centrality_rank', 'N/A')})")
            print(f"  Number of hosts:           {data.get('n_hosts', 'N/A')}")
        elif result["status"] == "below_scanned_range":
            print(f"Common Crawl Domain Metrics: {result['data']['domain']}")
            print(f"  Release:                   {result['metadata']['release']}")
            print(f"  Below the scanned range:   {result['data']['note']}")
        elif result.get("error"):
            print(f"Error: {result['error']}", file=sys.stderr)
    return 1 if result.get("status") == "error" else 0


if __name__ == "__main__":
    sys.exit(main())
