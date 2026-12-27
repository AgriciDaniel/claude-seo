#!/usr/bin/env python3
"""Zero-paid-tool deterministic keyword and question-query discovery.

Mode 1 (default, 100% offline) reads crawl-summary.json produced by
scripts/crawl_site.py and extracts ranked candidate 2-gram and 3-gram
phrases, topic clusters, cannibalization candidates, and site-grounded
inferred questions using pure Python stdlib.

Mode 2 (opt-in --autocomplete) queries a strict static host allowlist
(suggestqueries.google.com and ac.duckduckgo.com) via url_safety.safe_requests_get
with hard query caps, pacing, and zero retries on 429/403/CAPTCHA/network
errors. All output rows are stamped honestly as unmeasured_discovery with
null search_volume, difficulty_score, and current_position.

Usage:
    python keyword_discover.py --crawl crawl-summary.json --json
    python keyword_discover.py --crawl crawl-summary.json --seeds "technical seo,site audit" --autocomplete --json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from typing import Any, Callable, Optional
from urllib.parse import quote_plus, urlparse

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
import output_file  # noqa: E402

DISCOVERY_NOTE = (
    "Free discovery (on-site n-grams + optional autocomplete). "
    "Search volume and difficulty are unmeasured; connect GSC or "
    "DataForSEO for measured metrics."
)

AUTOCOMPLETE_ALLOWED_HOSTS = frozenset(
    {
        "suggestqueries.google.com",
        "ac.duckduckgo.com",
    }
)
MAX_AUTOCOMPLETE_QUERIES = 15
MAX_AUTOCOMPLETE_QUERY_CHARS = 120
MAX_AUTOCOMPLETE_BYTES = 256 * 1024
DEFAULT_AUTOCOMPLETE_DELAY = 1.0
DEFAULT_AUTOCOMPLETE_TIMEOUT = 5
QUESTION_PREFIXES = ("how ", "what ", "why ", "best ", "vs ")
_QUESTION_STARTERS = (
    "how ",
    "what ",
    "why ",
    "when ",
    "where ",
    "who ",
    "which ",
    "can ",
    "does ",
    "do ",
    "is ",
    "are ",
    "should ",
    "will ",
)
_CAPTCHA_MARKERS = ("captcha", "unusual traffic", "verify you are human", "sorry/index")

_STOPWORDS = frozenset(
    {
        "a",
        "about",
        "above",
        "after",
        "again",
        "against",
        "all",
        "also",
        "am",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "but",
        "by",
        "can",
        "com",
        "could",
        "did",
        "do",
        "does",
        "doing",
        "down",
        "during",
        "each",
        "few",
        "for",
        "from",
        "further",
        "get",
        "had",
        "has",
        "have",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "herself",
        "him",
        "himself",
        "his",
        "home",
        "how",
        "htm",
        "html",
        "http",
        "https",
        "i",
        "if",
        "in",
        "index",
        "into",
        "is",
        "it",
        "its",
        "itself",
        "just",
        "may",
        "me",
        "might",
        "more",
        "most",
        "must",
        "my",
        "myself",
        "net",
        "no",
        "nor",
        "not",
        "now",
        "of",
        "off",
        "on",
        "once",
        "only",
        "or",
        "org",
        "other",
        "our",
        "ours",
        "ourselves",
        "out",
        "over",
        "own",
        "page",
        "php",
        "same",
        "shall",
        "she",
        "should",
        "so",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "themselves",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "until",
        "up",
        "us",
        "use",
        "very",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "would",
        "www",
        "you",
        "your",
        "yours",
        "yourself",
        "yourselves",
    }
)

_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
_SEGMENT_SPLIT_RE = re.compile(r"\s+-\s+|[|:.,;?!]")


def _tokenize(text: str) -> list[str]:
    """Return lowercase alphanumeric tokens of length >= 2."""
    if not text:
        return []
    return [tok for tok in _TOKEN_RE.findall(text.lower()) if len(tok) >= 2]


def _split_segments(text: str) -> list[str]:
    """Split text on sentence and title delimiters so n-grams never cross boundaries."""
    if not text:
        return []
    return [seg.strip() for seg in _SEGMENT_SPLIT_RE.split(text) if seg.strip()]


def _extract_ngrams(tokens: list[str], n: int) -> list[str]:
    """Extract clean n-grams whose boundary tokens are non-stopwords and not pure digits."""
    if len(tokens) < n:
        return []
    results: list[str] = []
    for i in range(len(tokens) - n + 1):
        window = tokens[i : i + n]
        if window[0] in _STOPWORDS or window[-1] in _STOPWORDS:
            continue
        non_stop = [w for w in window if w not in _STOPWORDS]
        if not non_stop:
            continue
        if all(w.isdigit() for w in window):
            continue
        results.append(" ".join(window))
    return results


_URL_ROUTE_SEGMENTS = frozenset(
    {
        "article",
        "articles",
        "blog",
        "categories",
        "category",
        "docs",
        "en",
        "news",
        "page",
        "pages",
        "post",
        "posts",
        "tag",
        "tags",
        "topic",
        "topics",
    }
)


def _slug_token_segments(url: str) -> list[list[str]]:
    """Extract readable token lists per URL path segment (never joining across '/')."""
    try:
        path = urlparse(url).path
    except ValueError:
        return []
    segments = [seg for seg in path.split("/") if seg]
    groups: list[list[str]] = []
    for seg in segments:
        seg = re.sub(r"\.(html?|php|aspx?|jsp)$", "", seg, flags=re.IGNORECASE)
        toks = _tokenize(seg.replace("-", " ").replace("_", " "))
        if not toks:
            continue
        if len(toks) == 1 and toks[0] in _URL_ROUTE_SEGMENTS:
            continue
        groups.append(toks)
    return groups


def _slug_tokens(url: str) -> list[str]:
    """Extract readable tokens from URL path segments."""
    return [tok for group in _slug_token_segments(url) for tok in group]


def _is_question_text(text: str) -> bool:
    cleaned = " ".join((text or "").strip().lower().split())
    if not cleaned:
        return False
    if cleaned.endswith("?"):
        return True
    if any(cleaned.startswith(prefix) for prefix in _QUESTION_STARTERS):
        return True
    return False


def _extract_onsite_keywords(
    pages: list[dict[str, Any]],
    *,
    max_keywords: int = 50,
    max_questions: int = 20,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract offline keywords, inferred questions, and cannibalization candidates."""
    # Filter out non-2xx pages and deduplicate by final_url.
    valid_pages: list[dict[str, Any]] = []
    seen_final_urls: set[str] = set()
    for page in pages:
        if not isinstance(page, dict):
            continue
        status = page.get("status")
        if status is not None:
            if isinstance(status, bool) or not isinstance(status, int) or not (200 <= status < 300):
                continue
        raw_url = str(page.get("url") or "").strip()
        final_url = str(page.get("final_url") or raw_url).strip()
        if not final_url:
            continue
        try:
            parsed = urlparse(final_url)
            dedup_key = parsed._replace(scheme=parsed.scheme.lower(), netloc=parsed.netloc.lower()).geturl()
        except ValueError:
            dedup_key = final_url
        if dedup_key in seen_final_urls:
            continue
        seen_final_urls.add(dedup_key)
        valid_pages.append(page)

    # Detect repeated site-wide brand suffixes appearing in >50% of titles when >=4 titled pages exist.
    titled_count = 0
    suffix_counts: Counter[str] = Counter()
    for page in valid_pages:
        t = str(page.get("title") or "").strip()
        if not t:
            continue
        titled_count += 1
        parts = _split_segments(t)
        if len(parts) >= 2:
            last_norm = " ".join(_tokenize(parts[-1]))
            if last_norm:
                suffix_counts[last_norm] += 1

    brand_suffixes: set[str] = set()
    if titled_count >= 4:
        for suffix, count in suffix_counts.items():
            if count > titled_count / 2:
                brand_suffixes.add(suffix)

    phrase_score: Counter[str] = Counter()
    phrase_tf: Counter[str] = Counter()
    phrase_pages: dict[str, set[str]] = defaultdict(set)
    token_df: Counter[str] = Counter()

    # Track title/H1 normalized phrases per page for cannibalization detection.
    primary_phrase_pages: dict[str, set[str]] = defaultdict(set)
    primary_phrase_fields: dict[str, set[str]] = defaultdict(set)

    # Collect existing question-shaped headings/titles too (case-insensitive dedup).
    question_candidates: dict[str, set[str]] = defaultdict(set)
    question_display: dict[str, str] = {}

    def _add_question(q_text: str, urls: set[str]) -> None:
        cleaned = " ".join(q_text.split())
        if not cleaned:
            return
        q_key = cleaned.lower()
        question_display.setdefault(q_key, cleaned)
        question_candidates[q_key].update(urls)

    field_weights = (
        ("title", 3.0),
        ("h1", 2.5),
        ("slug", 2.0),
        ("meta_description", 1.5),
    )

    for page in valid_pages:
        raw_url = str(page.get("url") or "").strip()
        url = str(page.get("final_url") or raw_url).strip()

        title_text = str(page.get("title") or "").strip()
        desc_text = str(page.get("meta_description") or "").strip()
        h1_raw = page.get("h1")
        if isinstance(h1_raw, list):
            h1_items = [str(item).strip() for item in h1_raw if str(item).strip()]
        elif isinstance(h1_raw, str) and h1_raw.strip():
            h1_items = [h1_raw.strip()]
        else:
            h1_items = []

        for candidate_heading in [title_text, *h1_items]:
            if _is_question_text(candidate_heading):
                q_text = " ".join(candidate_heading.split())
                if not q_text.endswith("?"):
                    q_text = f"{q_text}?"
                _add_question(q_text, {url})

        title_segments = _split_segments(title_text)
        if brand_suffixes:
            title_segments = [
                seg for seg in title_segments if " ".join(_tokenize(seg)) not in brand_suffixes
            ]
        h1_segments: list[str] = []
        for h1_item in h1_items:
            h1_segments.extend(_split_segments(h1_item))
        desc_segments = _split_segments(desc_text)

        field_token_groups: dict[str, list[list[str]]] = {
            "title": [_tokenize(seg) for seg in title_segments],
            "h1": [_tokenize(seg) for seg in h1_segments],
            "slug": _slug_token_segments(url),
            "meta_description": [_tokenize(seg) for seg in desc_segments],
        }

        seen_tokens_on_page: set[str] = set()
        for field_name, weight in field_weights:
            field_primary_ngrams: set[str] = set()
            for tokens in field_token_groups[field_name]:
                seen_tokens_on_page.update(
                    t for t in tokens if t not in _STOPWORDS and not t.isdigit()
                )
                for n in (2, 3):
                    ngrams = _extract_ngrams(tokens, n)
                    for gram in ngrams:
                        phrase_tf[gram] += 1
                        phrase_score[gram] += weight * (1.15 if n == 3 else 1.0)
                        phrase_pages[gram].add(url)
                    if field_name in ("title", "h1"):
                        field_primary_ngrams.update(ngrams)

            if field_name in ("title", "h1"):
                for gram in field_primary_ngrams:
                    primary_phrase_pages[gram].add(url)
                    primary_phrase_fields[gram].add(field_name)

        for tok in seen_tokens_on_page:
            token_df[tok] += 1

    # Build ranked keyword rows with honest unmeasured stamps.
    ranked_phrases = sorted(
        phrase_score.keys(),
        key=lambda p: (
            -(phrase_score[p] * (1.0 + 0.25 * len(phrase_pages[p]))),
            -len(phrase_pages[p]),
            -phrase_tf[p],
            p,
        ),
    )

    keywords: list[dict[str, Any]] = []
    for phrase in ranked_phrases[:max_keywords]:
        words = [w for w in phrase.split() if w not in _STOPWORDS]
        cluster = max(words, key=lambda w: (token_df[w], w)) if words else phrase.split()[0]
        df = len(phrase_pages[phrase])
        relevance = round(phrase_score[phrase] * (1.0 + 0.25 * df), 2)
        keywords.append(
            {
                "keyword": phrase,
                "data_source": "unmeasured_discovery",
                "source_type": "onsite_ngram",
                "search_volume": None,
                "difficulty_score": None,
                "current_position": None,
                "frequency": phrase_tf[phrase],
                "doc_frequency": df,
                "relevance_score": relevance,
                "cluster": cluster,
                "urls": sorted(phrase_pages[phrase]),
            }
        )

    # Cannibalization candidates: 2+ pages sharing the same title/H1 phrase.
    cannibalization: list[dict[str, Any]] = []
    for phrase, urls in primary_phrase_pages.items():
        if len(urls) >= 2:
            cannibalization.append(
                {
                    "phrase": phrase,
                    "page_count": len(urls),
                    "urls": sorted(urls),
                    "matched_in": sorted(primary_phrase_fields[phrase]),
                }
            )
    cannibalization.sort(key=lambda item: (-item["page_count"], item["phrase"]))

    # Synthesize site-grounded inferred questions from top discovered phrases.
    for kw in keywords[:8]:
        phrase = kw["keyword"]
        urls = set(kw["urls"])
        for template in (f"What is {phrase}?", f"How does {phrase} work?"):
            if len(question_candidates) >= max_questions and template.lower() not in question_candidates:
                break
            _add_question(template, urls)

    questions = [
        {
            "question": question_display[q_key],
            "data_source": "unmeasured_discovery",
            "source_type": "inferred_question",
            "related_urls": sorted(urls),
        }
        for q_key, urls in sorted(
            question_candidates.items(),
            key=lambda kv: (-len(kv[1]), question_display[kv[0]].lower(), question_display[kv[0]]),
        )[:max_questions]
    ]

    return keywords, questions, cannibalization


def _assert_allowed_autocomplete_url(url: str) -> None:
    from url_safety import URLSafetyError

    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError as exc:
        raise URLSafetyError(f"Malformed autocomplete URL: {exc}") from exc
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme.lower() != "https" or host not in AUTOCOMPLETE_ALLOWED_HOSTS:
        raise URLSafetyError(f"Autocomplete host not in static allowlist: {host!r}")
    if port not in (None, 443):
        raise URLSafetyError(f"Autocomplete port not allowed: {port!r}")
    if parsed.username or parsed.password:
        raise URLSafetyError("Autocomplete URL must not contain userinfo credentials")


def _live_autocomplete_fetch(url: str, timeout: int) -> dict[str, Any]:
    """Fetch an allowlisted autocomplete endpoint through url_safety."""
    from url_safety import decode_body, read_bounded_until, safe_requests_get

    _assert_allowed_autocomplete_url(url)
    deadline = time.monotonic() + max(float(timeout), 1.0)
    resp = safe_requests_get(
        url,
        timeout=timeout,
        allow_redirects=False,
        stream=True,
    )
    try:
        raw, _too_large, timed_out = read_bounded_until(resp, MAX_AUTOCOMPLETE_BYTES, deadline)
        body_text = decode_body(raw, resp.headers.get("Content-Type", ""))
        headers = {k: v for k, v in resp.headers.items()}
        return {
            "status": resp.status_code,
            "headers": headers,
            "body": body_text,
            "error": "timeout" if timed_out else None,
        }
    finally:
        resp.close()


def _parse_autocomplete_payload(provider: str, body: str) -> tuple[Optional[list[str]], Optional[str]]:
    """Parse Google or DuckDuckGo autocomplete JSON; detect CAPTCHA/block HTML only on non-JSON."""
    raw = body or ""
    try:
        payload = json.loads(raw)
    except (ValueError, TypeError, RecursionError):
        lower = raw.lower()
        if any(marker in lower for marker in _CAPTCHA_MARKERS):
            return None, "rate_limited"
        return None, "unavailable"

    suggestions: list[str] = []
    if provider == "google":
        if isinstance(payload, list) and len(payload) >= 2 and isinstance(payload[1], list):
            for entry in payload[1]:
                if isinstance(entry, str) and entry.strip():
                    suggestions.append(" ".join(entry.strip().lower().split()))
            return suggestions, None
        return None, "unavailable"

    if provider == "duckduckgo":
        if isinstance(payload, list):
            for entry in payload:
                if isinstance(entry, dict) and isinstance(entry.get("phrase"), str):
                    phrase = " ".join(entry["phrase"].strip().lower().split())
                    if phrase:
                        suggestions.append(phrase)
            return suggestions, None
        return None, "unavailable"

    return None, "unavailable"


def _build_autocomplete_queries(
    seeds: list[str],
    onsite_keywords: list[dict[str, Any]],
    max_queries: int,
) -> list[str]:
    """Build deterministic bounded query list from seeds + top on-site phrases."""
    cap = max(0, min(int(max_queries), MAX_AUTOCOMPLETE_QUERIES))
    if cap == 0:
        return []

    base_seeds: list[str] = []
    seen_bases: set[str] = set()
    for raw in seeds:
        cleaned = " ".join(raw.strip().lower().split())[:MAX_AUTOCOMPLETE_QUERY_CHARS].strip()
        if cleaned and cleaned not in seen_bases:
            seen_bases.add(cleaned)
            base_seeds.append(cleaned)

    for row in onsite_keywords[:5]:
        phrase = row["keyword"][:MAX_AUTOCOMPLETE_QUERY_CHARS].strip()
        if phrase and phrase not in seen_bases and len(base_seeds) < 5:
            seen_bases.add(phrase)
            base_seeds.append(phrase)

    queries: list[str] = []
    seen_q: set[str] = set()

    def _add(q: str) -> None:
        bounded = " ".join(q.split())[:MAX_AUTOCOMPLETE_QUERY_CHARS].strip()
        if bounded and bounded not in seen_q and len(queries) < cap:
            seen_q.add(bounded)
            queries.append(bounded)

    for seed in base_seeds:
        _add(seed)
    for seed in base_seeds:
        for prefix in QUESTION_PREFIXES:
            _add(f"{prefix}{seed}")
            if len(queries) >= cap:
                return queries
    return queries


def _run_autocomplete(
    queries: list[str],
    *,
    delay: float,
    timeout: int,
    fetcher: Optional[Callable[[str, int], dict[str, Any]]],
) -> tuple[str, list[str]]:
    """Query Google and DuckDuckGo autocomplete endpoints with zero retry loops.

    Each provider is tracked independently so a rate-limit or error from one
    provider disables only that provider and lets the remaining provider finish
    without retrying the failed provider.
    """
    if not queries:
        return "ok", []

    collected: list[str] = []
    seen: set[str] = set()
    disabled_providers: set[str] = set()
    provider_errors: dict[str, str] = {}
    succeeded_any = False
    requests_made = 0

    for idx, query in enumerate(queries):
        preferred = "google" if idx % 2 == 0 else "duckduckgo"
        other = "duckduckgo" if preferred == "google" else "google"
        if preferred not in disabled_providers:
            provider = preferred
        elif other not in disabled_providers:
            provider = other
        else:
            break

        bounded_query = " ".join(str(query).split())[:MAX_AUTOCOMPLETE_QUERY_CHARS].strip()
        if not bounded_query:
            continue

        if requests_made > 0 and delay > 0:
            time.sleep(delay)
        requests_made += 1

        encoded = quote_plus(bounded_query)
        if provider == "google":
            endpoint = f"https://suggestqueries.google.com/complete/search?client=firefox&q={encoded}"
        else:
            endpoint = f"https://ac.duckduckgo.com/ac/?q={encoded}"

        def _disable(reason: str) -> None:
            disabled_providers.add(provider)
            provider_errors[provider] = reason

        try:
            _assert_allowed_autocomplete_url(endpoint)
            if fetcher is None:
                res = _live_autocomplete_fetch(endpoint, timeout)
            else:
                res = fetcher(endpoint, timeout)
        except Exception:
            _disable("unavailable")
            continue

        if not isinstance(res, dict):
            _disable("unavailable")
            continue

        http_status = res.get("status")
        if http_status in (429, 403):
            _disable("rate_limited")
            continue
        if http_status in (301, 302, 303, 307, 308):
            headers = res.get("headers") if isinstance(res.get("headers"), dict) else {}
            location = ""
            for k, v in headers.items():
                if str(k).lower() == "location":
                    location = str(v or "")
                    break
            body_text = str(res.get("body") or "")
            if "sorry" in location.lower() or "sorry" in body_text.lower():
                _disable("rate_limited")
            else:
                _disable("unavailable")
            continue
        if res.get("error") or http_status != 200:
            _disable("unavailable")
            continue

        suggestions, parse_err = _parse_autocomplete_payload(provider, str(res.get("body") or ""))
        if parse_err is not None:
            _disable(parse_err)
            continue
        succeeded_any = True
        for suggestion in suggestions or []:
            if suggestion not in seen:
                seen.add(suggestion)
                collected.append(suggestion)

    if succeeded_any or not disabled_providers:
        return "ok", collected
    if "rate_limited" in provider_errors.values():
        return "rate_limited", collected
    return "unavailable", collected


def discover_keywords(
    crawl_data: Optional[dict[str, Any]] = None,
    *,
    seeds: Optional[list[str]] = None,
    autocomplete: bool = False,
    max_queries: int = MAX_AUTOCOMPLETE_QUERIES,
    delay: float = DEFAULT_AUTOCOMPLETE_DELAY,
    timeout: int = DEFAULT_AUTOCOMPLETE_TIMEOUT,
    fetcher: Optional[Callable[[str, int], dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Discover candidate keywords, questions, and cannibalization pairs.

    Always runs Mode 1 offline on-site extraction. Optionally runs Mode 2
    allowlisted autocomplete discovery when autocomplete=True, degrading
    cleanly on rate limits or network failures while preserving all Mode 1 data.
    """
    pages = []
    if isinstance(crawl_data, dict) and isinstance(crawl_data.get("pages"), list):
        pages = crawl_data["pages"]

    keywords, questions, cannibalization = _extract_onsite_keywords(pages)
    seen_keywords = {row["keyword"] for row in keywords}
    seen_questions = {row["question"].lower() for row in questions}

    autocomplete_status = "disabled"
    if autocomplete:
        query_list = _build_autocomplete_queries(seeds or [], keywords, max_queries)
        autocomplete_status, suggestions = _run_autocomplete(
            query_list,
            delay=delay,
            timeout=timeout,
            fetcher=fetcher,
        )
        for suggestion in sorted(suggestions):
            if suggestion not in seen_keywords:
                seen_keywords.add(suggestion)
                keywords.append(
                    {
                        "keyword": suggestion,
                        "data_source": "unmeasured_discovery",
                        "source_type": "autocomplete_suggestion",
                        "search_volume": None,
                        "difficulty_score": None,
                        "current_position": None,
                    }
                )
            if _is_question_text(suggestion) or " vs " in suggestion:
                q_display = suggestion if suggestion.endswith("?") else f"{suggestion}?"
                if q_display.lower() not in seen_questions:
                    seen_questions.add(q_display.lower())
                    questions.append(
                        {
                            "question": q_display,
                            "data_source": "unmeasured_discovery",
                            "source_type": "autocomplete_or_forum",
                            "related_urls": [],
                        }
                    )

    return {
        "data_source": "unmeasured_discovery",
        "note": DISCOVERY_NOTE,
        "autocomplete_status": autocomplete_status,
        "keywords": keywords,
        "questions": questions,
        "cannibalization_candidates": cannibalization,
    }


def _load_crawl(path: str) -> dict[str, Any]:
    """Read crawl_site.py JSON, or the pages.jsonl of a signed Shopify crawl (one page per line)."""
    with open(os.path.realpath(path), "r", encoding="utf-8-sig") as fh:
        if path.lower().endswith(".jsonl"):
            pages = [json.loads(line) for line in fh if line.strip()]
            for page in pages:
                if isinstance(page, dict) and page.get("h1_first"):
                    page.setdefault("h1", page["h1_first"])
            data: Any = {"pages": pages}
        else:
            data = json.load(fh)
    if not isinstance(data, dict) or not isinstance(data.get("pages"), list):
        raise ValueError("it has no page list. Pass crawl-summary.json from crawl_site.py, "
                         "or pages.jsonl from shopify_crawl.py")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Zero-paid-tool deterministic keyword and question discovery"
    )
    parser.add_argument(
        "--crawl",
        help="crawl-summary.json from crawl_site.py, or pages.jsonl from shopify_crawl.py",
    )
    parser.add_argument(
        "--seeds",
        default="",
        help="Comma-separated seed keywords (optional)",
    )
    parser.add_argument(
        "--autocomplete",
        action="store_true",
        help="Enable opt-in allowlisted autocomplete queries (Google + DuckDuckGo)",
    )
    parser.add_argument(
        "--max-queries",
        type=int,
        default=MAX_AUTOCOMPLETE_QUERIES,
        help=f"Max autocomplete queries (default and hard cap: {MAX_AUTOCOMPLETE_QUERIES})",
    )
    parser.add_argument(
        "--output",
        "-o",
        help="Write discovery output JSON to this .json file in the working or temporary folder",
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
    if not args.crawl and not args.seeds.strip():
        parser.error("Provide --crawl <crawl-summary.json> and/or --seeds")

    crawl_data: dict[str, Any] = {"pages": []}
    if args.crawl:
        try:
            crawl_data = _load_crawl(args.crawl)
        except (OSError, ValueError, RecursionError) as exc:
            print(f"Error loading crawl file: {exc}", file=sys.stderr)
            return 1

    seed_list = [s.strip() for s in args.seeds.split(",") if s.strip()]
    result = discover_keywords(
        crawl_data,
        seeds=seed_list,
        autocomplete=args.autocomplete,
        max_queries=args.max_queries,
    )

    if output:
        output_file.write_text(output, json.dumps(result, indent=2), args.overwrite)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Keyword discovery ({result['data_source']}, autocomplete: {result['autocomplete_status']})")
        print(f"  Keywords found:            {len(result['keywords'])}")
        print(f"  Questions found:           {len(result['questions'])}")
        print(f"  Cannibalization pairs:     {len(result['cannibalization_candidates'])}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
