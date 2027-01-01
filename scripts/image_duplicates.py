#!/usr/bin/env python3
"""Find exact and near-duplicate images on one page.

Exact duplicates are the same bytes at more than one URL (SHA-256).
Near duplicates are different bytes whose difference hash is within
``NEAR_DISTANCE``. Flat images (solid colors, spacers) are not compared
that way, because a difference hash cannot tell two flat colors apart.
Decorative images, tracking pixels, and files that are not images are
left out.

This does not search Google's image index. That needs an external API
the maintainer parked with the DataForSEO v3 work. The check here is the
page's own images.

Usage:
    python image_duplicates.py --url https://example.com --json
    python image_duplicates.py --images images.json --json

``--images`` is a JSON list, or an object with an ``images`` list, in the
shape ``parse_html.py`` writes (``resolved_src``, ``src``, ``decorative``,
``image_class``, ``width``, ``height``).

Every image fetch goes through ``url_safety.safe_requests_get``. A body
over 8 MiB is not hashed. A partial body is never treated as the file. An
image that declares more than ``MAX_DECODE_PIXELS`` (25 million) pixels is
not decoded: it keeps its SHA-256 for the exact-duplicate check but gets no
difference hash. JPEGs are decoded at reduced scale.

An image URL comes from page markup, so it is fetched with
``public_only=True`` unless it has the same origin as the page that was
given with ``--url`` (the rule ``parse_html.probe_image_format`` follows). Each image fetch,
body included, stops at the ``--timeout`` wall-clock deadline.

Exit codes:
    0  the check ran, including when nothing was duplicated
    1  a page or the images file could not be read
    2  bad arguments or invalid JSON
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import time
import warnings
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

MAX_IMAGE_BYTES = 8 * 1024 * 1024
# A small file can declare a huge canvas (a decompression bomb). A 9x8
# difference hash needs nothing near this, so an image that declares more
# pixels keeps its SHA-256 (exact duplicates still count) but is not decoded.
MAX_DECODE_PIXELS = 25_000_000
DEFAULT_LIMIT = 50
MIN_CONTENT_BYTES = 64
TINY_DIMENSION = 2
NEAR_DISTANCE = 6
_DHASH_WIDTH = 9
_DHASH_HEIGHT = 8
_FLAT_VARIANCE = 4.0


def _dimension(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        text = value.strip().rstrip("px")
        if text.isdigit():
            return int(text)
    return None


def image_url(image: dict) -> str:
    for key in ("resolved_src", "src"):
        value = image.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def skip_reason(image: dict) -> str | None:
    """Why this tag is not a content image, or None when it should be fetched."""
    if image.get("decorative") is True or image.get("image_class") == "decorative":
        return "decorative"
    width = _dimension(image.get("width"))
    height = _dimension(image.get("height"))
    if (
        width is not None
        and height is not None
        and width <= TINY_DIMENSION
        and height <= TINY_DIMENSION
    ):
        return "tracking pixel"
    url = image_url(image)
    if not url:
        return "no url"
    if url.lower().startswith("data:"):
        return "data url"
    try:
        scheme = urlparse(url).scheme.lower()
    except ValueError:
        return "malformed url"
    if scheme not in ("http", "https"):
        return "not an http(s) url"
    return None


def collect_candidates(images: list, limit: int) -> tuple[list[dict], list[dict]]:
    """Unique content URLs, in order, plus everything that was left out."""
    if not isinstance(images, list):
        raise ValueError("images must be a list")
    if limit < 1:
        raise ValueError("limit must be at least 1")
    skipped: list[dict] = []
    chosen: list[dict] = []
    seen: dict[str, dict] = {}
    for image in images:
        if not isinstance(image, dict):
            skipped.append({"url": "", "reason": "not an image object"})
            continue
        url = image_url(image)
        reason = skip_reason(image)
        if reason:
            skipped.append({"url": url, "reason": reason})
            continue
        if url in seen:
            seen[url]["references"] += 1
            continue
        if len(chosen) >= limit:
            skipped.append({"url": url, "reason": f"limit of {limit} images"})
            continue
        item = {"url": url, "references": 1}
        seen[url] = item
        chosen.append(item)
    return chosen, skipped


def _sniff(body: bytes) -> str | None:
    from parse_html import _sniff_image_format

    return _sniff_image_format(body)


def _perceptual(body: bytes) -> dict:
    """64-bit difference hash, or a reason it could not be computed."""
    try:
        from PIL import Image
    except ImportError:
        return {"hash": None, "flat": None, "reason": "pillow is not installed"}
    try:
        with warnings.catch_warnings():
            # The pixel cap below refuses these before any decode, so
            # Pillow's own bomb warning adds nothing.
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(body)) as img:
                # Image.open only reads the header, so the declared size is
                # known before a single pixel is decoded.
                width, height = img.size
                if width * height > MAX_DECODE_PIXELS:
                    return {
                        "hash": None,
                        "flat": None,
                        "reason": f"more than {MAX_DECODE_PIXELS} pixels, not decoded",
                    }
                if img.format == "JPEG":
                    # Let the JPEG decoder scale down while it reads.
                    img.draft("L", (_DHASH_WIDTH * 8, _DHASH_HEIGHT * 8))
                gray = img.convert("L").resize(
                    (_DHASH_WIDTH, _DHASH_HEIGHT),
                    Image.Resampling.LANCZOS,
                )
                pixels = list(gray.tobytes())
    except Image.DecompressionBombError:
        return {
            "hash": None,
            "flat": None,
            "reason": f"more than {MAX_DECODE_PIXELS} pixels, not decoded",
        }
    except Exception:
        return {"hash": None, "flat": None, "reason": "image could not be decoded"}
    if len(pixels) != _DHASH_WIDTH * _DHASH_HEIGHT:
        return {"hash": None, "flat": None, "reason": "image could not be decoded"}
    mean = sum(pixels) / len(pixels)
    variance = sum((pixel - mean) ** 2 for pixel in pixels) / len(pixels)
    bits = 0
    for y in range(_DHASH_HEIGHT):
        row = y * _DHASH_WIDTH
        for x in range(_DHASH_WIDTH - 1):
            bits = (bits << 1) | (1 if pixels[row + x] > pixels[row + x + 1] else 0)
    return {"hash": bits, "flat": variance < _FLAT_VARIANCE, "reason": None}


def hamming(left: int, right: int) -> int:
    return (left ^ right).bit_count()


def describe_body(body: bytes) -> dict:
    """Classify one downloaded body. Does not fetch."""
    if not body:
        return {"error": "empty body"}
    if len(body) < MIN_CONTENT_BYTES:
        return {"skipped": "smaller than a content image"}
    kind = _sniff(body)
    if kind is None:
        return {"error": "not a recognized image"}
    perceptual = _perceptual(body)
    described = {
        "sha256": hashlib.sha256(body).hexdigest(),
        "bytes": len(body),
        "format": kind,
        "dhash": None if perceptual["hash"] is None else f"{perceptual['hash']:016x}",
        "flat": perceptual["flat"],
    }
    if perceptual["reason"]:
        described["dhash_reason"] = perceptual["reason"]
    return described


def fetch_image(url: str, timeout: int = 15, base_url: str | None = None) -> dict:
    """Download one image through the SSRF-safe client. Never returns a partial body.

    ``base_url`` is the page the image was found on. Only an image with the
    same origin as that page may use a ``CLAUDE_SEO_LOCAL_TARGETS`` host;
    every other image URL must resolve to a public address.
    """
    import requests
    from parse_html import IMAGE_ACCEPT, _origin_key, _pinned_transport
    from url_safety import URLSafetyError, read_bounded_until, safe_requests_get

    origin = _origin_key(url)
    same_origin = (
        bool(base_url)
        and origin[0] in ("http", "https")
        and origin == _origin_key(base_url)
    )
    try:
        with _pinned_transport:
            deadline = time.monotonic() + timeout
            response = safe_requests_get(
                url,
                timeout=timeout,
                allow_redirects=True,
                stream=True,
                headers={"Accept": IMAGE_ACCEPT, "Accept-Encoding": "identity"},
                public_only=not same_origin,
            )
    except URLSafetyError as exc:
        return {"error": f"url_safety: {exc}"}
    except requests.exceptions.RequestException as exc:
        return {"error": f"request failed: {exc}"}
    try:
        if response.status_code != 200:
            return {"error": f"HTTP {response.status_code}"}
        if "Content-Range" in response.headers:
            return {"error": "Partial image response (Content-Range)"}
        length = response.headers.get("Content-Length")
        if length and length.isdigit() and int(length) > MAX_IMAGE_BYTES:
            return {"error": f"larger than {MAX_IMAGE_BYTES} bytes"}
        body, too_large, timed_out = read_bounded_until(response, MAX_IMAGE_BYTES, deadline)
        if too_large:
            return {"error": f"larger than {MAX_IMAGE_BYTES} bytes"}
        if timed_out:
            return {"error": f"took longer than {timeout} seconds"}
    except requests.exceptions.RequestException as exc:
        return {"error": f"request failed: {exc}"}
    finally:
        response.close()
    return {"body": body}


def _union_find(size: int) -> tuple[list[int], object, object]:
    parent = list(range(size))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        parent[find(left)] = find(right)

    return parent, find, union


def report(fetched: list[dict], skipped: list[dict] | None = None) -> dict:
    """Build the duplicate report from already-downloaded results.

    Each item carries a URL, reference count and body, description or error.
    """
    skipped = list(skipped or [])
    failed: list[dict] = []
    measured: list[dict] = []
    for item in fetched:
        url = item.get("url", "")
        if item.get("error"):
            failed.append({"url": url, "error": item["error"]})
            continue
        described = item.get("description") or describe_body(item.get("body") or b"")
        if described.get("skipped"):
            skipped.append({"url": url, "reason": described["skipped"]})
            continue
        if described.get("error"):
            failed.append({"url": url, "error": described["error"]})
            continue
        measured.append({
            "url": url,
            "references": item.get("references", 1),
            **described,
        })

    by_hash: dict[str, list[dict]] = defaultdict(list)
    for item in measured:
        by_hash[item["sha256"]].append(item)
    exact = []
    for digest, group in by_hash.items():
        if len(group) < 2:
            continue
        exact.append({
            "sha256": digest,
            "bytes": group[0]["bytes"],
            "format": group[0]["format"],
            "urls": [item["url"] for item in group],
        })
    exact.sort(key=lambda group: (-len(group["urls"]), group["sha256"]))

    representatives = [
        group[0]
        for group in by_hash.values()
        if group[0].get("dhash") and not group[0].get("flat")
    ]
    _parent, find, union = _union_find(len(representatives))
    distances: dict[tuple[int, int], int] = {}
    for left in range(len(representatives)):
        for right in range(left + 1, len(representatives)):
            distance = hamming(
                int(representatives[left]["dhash"], 16),
                int(representatives[right]["dhash"], 16),
            )
            distances[(left, right)] = distance
            if distance <= NEAR_DISTANCE:
                union(left, right)
    clusters: dict[int, list[int]] = defaultdict(list)
    for index in range(len(representatives)):
        clusters[find(index)].append(index)
    near = []
    for members in clusters.values():
        if len(members) < 2:
            continue
        member_ids = set(members)
        urls: list[str] = []
        for index in members:
            digest = representatives[index]["sha256"]
            urls.extend(item["url"] for item in by_hash[digest])
        pair_distances = [
            distance
            for (left, right), distance in distances.items()
            if left in member_ids and right in member_ids
        ]
        near.append({
            "distance": min(pair_distances) if pair_distances else 0,
            # Groups chain (A~B and B~C), so two members can be further apart.
            "max_distance": max(pair_distances) if pair_distances else 0,
            "urls": urls,
        })
    near.sort(key=lambda group: (group["distance"], group["urls"]))

    pillow_missing = any(
        item.get("dhash_reason") == "pillow is not installed" for item in measured
    )
    not_hashed = [
        {"url": item["url"], "reason": item.get("dhash_reason") or "no difference hash"}
        for item in measured
        if item.get("dhash") is None
    ]
    if pillow_missing:
        near_status = "not_checked"
        near_reason = "Pillow is not installed, so only exact duplicates were compared."
    elif measured and len(not_hashed) == len(measured):
        near_status = "not_checked"
        near_reason = (
            "No image could be given a difference hash (see not_hashed), "
            "so only exact duplicates were compared."
        )
    elif not_hashed:
        near_status = "partial"
        near_reason = (
            f"{len(not_hashed)} image(s) could not be given a difference hash "
            "(see not_hashed) and were left out of the near-duplicate check; "
            "they were still compared for exact duplicates."
        )
    else:
        near_status = "checked"
        near_reason = None

    exact_count = sum(len(group["urls"]) for group in exact)
    if exact or near:
        presentation = (
            f"{len(exact)} exact duplicate group(s) ({exact_count} URLs) and "
            f"{len(near)} near-duplicate group(s). "
            "Exact means the same bytes. Near means a difference hash within "
            f"{NEAR_DISTANCE}; review those, do not call them identical."
        )
    elif not measured and failed:
        presentation = "No image body could be checked. See failed."
    else:
        presentation = "No exact or near-duplicate content images."
    if near_reason:
        presentation += " " + near_reason

    result = {
        "status": "ok",
        "checked": len(measured),
        "skipped": skipped,
        "failed": failed,
        "exact_duplicates": exact,
        "near_duplicates": near,
        "near_distance": NEAR_DISTANCE,
        "near_status": near_status,
        "indexed_image_search": "not performed",
        "presentation": presentation,
    }
    if near_reason:
        result["near_reason"] = near_reason
    if not_hashed and not pillow_missing:
        result["not_hashed"] = not_hashed
    return result


def load_images_document(path: Path) -> list:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise OSError(f"could not read {path}: {exc.strerror or exc}") from exc
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON: {exc.msg}") from exc
    if isinstance(document, list):
        return document
    if isinstance(document, dict) and isinstance(document.get("images"), list):
        return document["images"]
    raise ValueError("images JSON must be a list or an object with an images list")


def images_from_url(url: str, timeout: int) -> tuple[list, str]:
    """Return the page's image records and the final page URL after redirects."""
    from fetch_page import fetch_page
    from parse_html import parse_html

    page = fetch_page(url, timeout=timeout)
    if page.get("error"):
        raise OSError(str(page["error"]))
    status = page.get("status_code")
    if status is not None and not 200 <= status < 300:
        raise OSError(f"Page returned HTTP {status}")
    html = page.get("content") or ""
    final_url = page.get("url") or url
    return parse_html(html, base_url=final_url).get("images") or [], final_url


def _emit(payload: dict) -> None:
    json.dump(payload, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Find exact and near-duplicate images.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--url", help="Page whose images are checked")
    source.add_argument("--images", help="JSON file of image records")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    parser.add_argument("--timeout", type=int, default=15)
    parser.add_argument(
        "--json",
        action="store_true",
        help="Accepted for compatibility. Output is always JSON.",
    )
    args = parser.parse_args(argv)
    if args.limit < 1 or args.timeout < 1:
        _emit({"status": "error", "error": "limit and timeout must be at least 1"})
        return 2

    base_url = None
    try:
        if args.url:
            images, base_url = images_from_url(args.url, args.timeout)
        else:
            images = load_images_document(Path(args.images))
        chosen, skipped = collect_candidates(images, args.limit)
    except ValueError as exc:
        _emit({"status": "error", "error": str(exc)})
        return 2
    except OSError as exc:
        _emit({"status": "error", "error": str(exc)})
        return 1

    from parse_html import _map_by_host

    def download(url):
        try:
            return fetch_image(url, timeout=args.timeout, base_url=base_url)
        except Exception as exc:  # one bad image must not end the JSON report
            return {"error": f"unexpected error: {type(exc).__name__}"}

    def describe(downloaded):
        if downloaded.get("error"):
            return {"error": downloaded["error"]}
        return {"description": describe_body(downloaded.pop("body", b""))}

    descriptions = _map_by_host([item["url"] for item in chosen], download, 4, finish=describe)
    fetched = [{**item, **result} for item, result in zip(chosen, descriptions)]
    _emit(report(fetched, skipped))
    return 0


if __name__ == "__main__":
    sys.exit(main())
