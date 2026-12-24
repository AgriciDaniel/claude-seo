#!/usr/bin/env python3
"""
Google Cloud Natural Language API - Entity, sentiment, and content analysis.

Adds NLP entity coverage, sentiment analysis, and content classification
as internal content-analysis enrichment only. It is unrelated to Google
Search ranking or official E-E-A-T scoring.

Every run can cost money, also when Google's free units are used up. So the
script makes a plan with the highest possible price and stops (exit 3). It sends
the text only after a person approved that plan (scripts/approval_gate.py).
The API key must come from GOOGLE_API_KEY or the saved config: a key on the
command line would be stored in the plan, so it is refused.

Usage:
    python nlp_analyze.py --text "Your content here" --json
    python nlp_analyze.py --text-file page.txt --json
    python nlp_analyze.py --url https://example.com --json
    python nlp_analyze.py --text "Your content" --features entities,sentiment,classify
    python nlp_analyze.py --url https://example.com.br --language pt-BR --json
"""

import argparse
import json
import os
import re
import sys
from decimal import ROUND_UP, Decimal
from typing import Optional

try:
    import requests
except ImportError:
    print("Error: requests library required. Install with: pip install requests", file=sys.stderr)
    sys.exit(1)

try:
    from google_auth import (
        get_api_key,
        google_api_key_headers,
        redact_google_api_key,
        validate_url,
    )
    from url_safety import URLSafetyError, decode_response_text, safe_requests_get
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from google_auth import (
        get_api_key,
        google_api_key_headers,
        redact_google_api_key,
        validate_url,
    )
    from url_safety import URLSafetyError, decode_response_text, safe_requests_get
import approval_gate

NLP_ENDPOINT = "https://language.googleapis.com/v2/documents:annotateText"
NLP_V1_ENTITIES_ENDPOINT = "https://language.googleapis.com/v1/documents:analyzeEntities"

# The script's own cap per request, to limit the cost. The API takes 1,000,000 bytes
# (https://docs.cloud.google.com/natural-language/quotas, checked 2026-12-22).
MAX_CHARS = 100_000

# Highest price per billed unit in USD, and the characters in one unit. Each feature
# is billed on its own and each request is rounded up to a full unit. The page heads
# $1.00, $1.00, $2.00 and $5.00 with "Price per 1,000-character unit" (moderation: 100).
# Read as per 1,000 units: under the same heading the copy of 2026-04-11 has $0.0010.
# https://cloud.google.com/products/natural-language/pricing (checked 2026-12-23)
# https://web.archive.org/web/20260411060652/https://cloud.google.com/natural-language/pricing
PRICES = {
    "extractEntities": (Decimal("0.001"), 1000),
    "extractDocumentSentiment": (Decimal("0.001"), 1000),
    "classifyText": (Decimal("0.002"), 1000),
    "moderateText": (Decimal("0.005"), 100),
}
PRICE_DOUBT = (
    "price not certain: Google's page can also be read as 1,000 times as much; "
    "we take its prices as per 1,000 units, as in its older table"
)
FEATURES = {
    "entities": "extractEntities",
    "sentiment": "extractDocumentSentiment",
    "classify": "classifyText",
    "categories": "classifyText",
    "moderate": "moderateText",
}

# Loose BCP-47 shape (en, pt-BR, zh-Hant); the API decides what it supports.
LANGUAGE_CODE = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*")


def language_code(value: str) -> str:
    """argparse type for --language: reject anything that is not a language tag."""
    code = value.strip()
    if not LANGUAGE_CODE.fullmatch(code):
        raise argparse.ArgumentTypeError(
            f"{value!r} is not a language code; use a BCP-47 tag such as en or pt-BR"
        )
    return code


def max_cost(characters: int, api_features: set[str]) -> Decimal:
    """Highest price of one analysis, without counting free units."""
    total = Decimal(0)
    for feature in api_features:
        price, unit = PRICES[feature]
        total += price * -(-characters // unit)
    return total


def build_requests(text: str, features: list, language: Optional[str] = None) -> list[tuple[str, bytes]]:
    """The exact requests, as (endpoint, body bytes).

    Entities still use v1 because it returns Knowledge Graph metadata and
    salience consistently. Other features stay on v2 annotateText. Without a
    language field the API detects the language. v1 names the field "language"
    and rejects "languageCode" with HTTP 400.
    """
    document = {"type": "PLAIN_TEXT", "content": text}
    wanted = {FEATURES[f] for f in features}
    requests_to_send = []
    if "extractEntities" in wanted:
        v1_document = {**document, "language": language} if language else document
        requests_to_send.append((NLP_V1_ENTITIES_ENDPOINT, {"document": v1_document, "encodingType": "UTF8"}))
    others = sorted(wanted - {"extractEntities"})
    if others:
        v2_document = {**document, "languageCode": language} if language else document
        requests_to_send.append((NLP_ENDPOINT, {
            "document": v2_document, "features": dict.fromkeys(others, True), "encodingType": "UTF8",
        }))
    return [(url, json.dumps(body, ensure_ascii=False).encode("utf-8")) for url, body in requests_to_send]


def analyze_text(
    text: str,
    features: Optional[list] = None,
    api_key: Optional[str] = None,
    language: Optional[str] = None,
    plan_id: Optional[str] = None,
    source: str = "text given by the user",
) -> dict:
    """
    Analyze text using Google Cloud Natural Language API.

    Args:
        text: Text content to analyze. Only the first MAX_CHARS characters are
            sent; `truncated` says when that happened.
        features: List of features: entities, sentiment, classify, moderate.
        api_key: Google API key.
        language: BCP-47 language code. Omitted by default so the API
            detects the language; the result then reports the detected code.
        plan_id: An approved plan. Without it the function only makes a plan,
            prints it and exits with code 3.
        source: Where the text is from, for the plan.

    Returns:
        Dictionary with entities, sentiment, categories, and moderation results.
    """
    result = {
        "text_length": len(text),
        "analyzed_length": min(len(text), MAX_CHARS),
        "truncated": len(text) > MAX_CHARS,
        "language": language,
        "entities": [],
        "sentiment": None,
        "categories": [],
        "moderation": [],
        "error": None,
    }

    key = api_key or get_api_key()
    if not key:
        result["error"] = "No API key. Set GOOGLE_API_KEY or add 'api_key' to config."
        return result

    if features is None:
        features = ["entities", "sentiment", "classify"]
    unknown = [f for f in features if f not in FEATURES]
    if unknown or not features:
        result["error"] = f"Unknown features: {', '.join(unknown) or 'none given'}. Use: {', '.join(FEATURES)}."
        return result
    if not text.strip():
        result["error"] = "There is no text to analyze."
        return result

    text = text[:MAX_CHARS]
    to_send = build_requests(text, features, language)
    wanted = {FEATURES[f] for f in features}
    cost = max_cost(len(text), wanted)
    size = f"{len(text):,} characters"
    if result["truncated"]:
        size = f"the first {len(text):,} of {result['text_length']:,} characters"
    approval_gate.gate_or_exit(
        plan_id,
        app="claude-seo",
        action="analyze text with the Google Cloud Natural Language API",
        target="language.googleapis.com",
        items=1,
        # Rounded up to a full cent: a limit that is easy to read and to type.
        max_cost_usd=str(cost.quantize(Decimal("0.01"), rounding=ROUND_UP)),
        details=[
            f"features: {', '.join(sorted(wanted))}",
            f"sends {size} to Google, from: {source}",
            f"list price ${cost}, less if your project still has free units this month (not checked)",
            PRICE_DOUBT,
        ],
        params={"features": sorted(wanted), "language": language, "source": source},
        inputs={url: body for url, body in to_send},
    )
    headers = {**google_api_key_headers(key), "Content-Type": "application/json; charset=utf-8"}
    bodies = dict(to_send)

    if NLP_V1_ENTITIES_ENDPOINT in bodies:
        try:
            resp = requests.post(
                NLP_V1_ENTITIES_ENDPOINT,
                headers=headers,
                data=bodies[NLP_V1_ENTITIES_ENDPOINT],
                timeout=30,
            )

            if resp.status_code == 403:
                result["error"] = (
                    "Cloud Natural Language API access denied. Enable it in "
                    "GCP Console: APIs & Services > Library > Cloud Natural Language API. "
                    "Billing must be enabled on the project."
                )
                return result

            if resp.status_code == 429:
                result["error"] = "NLP API quota exceeded. Check the quota page of your Google Cloud project."
                return result

            resp.raise_for_status()
            entity_data = resp.json()
        except requests.exceptions.RequestException as e:
            result["error"] = f"NLP API request failed: {redact_google_api_key(e)}"
            return result

        for entity in entity_data.get("entities", []):
            mentions = entity.get("mentions", [])
            result["entities"].append({
                "name": entity.get("name", ""),
                "type": entity.get("type", "UNKNOWN"),
                "salience": round(entity.get("salience", 0), 4),
                "sentiment_score": entity.get("sentiment", {}).get("score"),
                "sentiment_magnitude": entity.get("sentiment", {}).get("magnitude"),
                "mention_count": len(mentions),
                "metadata": entity.get("metadata", {}),
            })

        result["entities"].sort(key=lambda e: e["salience"], reverse=True)
        result["language"] = result["language"] or entity_data.get("language")

    if NLP_ENDPOINT not in bodies:
        return result

    try:
        resp = requests.post(
            NLP_ENDPOINT,
            headers=headers,
            data=bodies[NLP_ENDPOINT],
            timeout=30,
        )

        if resp.status_code == 403:
            result["error"] = (
                "Cloud Natural Language API access denied. Enable it in "
                "GCP Console: APIs & Services > Library > Cloud Natural Language API. "
                "Billing must be enabled on the project."
            )
            return result

        if resp.status_code == 429:
            result["error"] = "NLP API quota exceeded. Check the quota page of your Google Cloud project."
            return result

        resp.raise_for_status()
        data = resp.json()
    except requests.exceptions.RequestException as e:
        result["error"] = f"NLP API request failed: {redact_google_api_key(e)}"
        return result

    result["language"] = result["language"] or data.get("languageCode")

    # Document sentiment
    doc_sentiment = data.get("documentSentiment", {})
    if doc_sentiment:
        score = doc_sentiment.get("score", 0)
        magnitude = doc_sentiment.get("magnitude", 0)
        if score > 0.25:
            tone = "positive"
        elif score < -0.25:
            tone = "negative"
        else:
            tone = "neutral"

        result["sentiment"] = {
            "score": round(score, 3),
            "magnitude": round(magnitude, 3),
            "tone": tone,
            "interpretation": (
                f"{'Positive' if score > 0 else 'Negative' if score < 0 else 'Neutral'} "
                f"(score: {score:.2f}) with "
                f"{'high' if magnitude > 2 else 'moderate' if magnitude > 0.5 else 'low'} "
                f"emotional content (magnitude: {magnitude:.2f})"
            ),
        }

        # Sentence-level sentiment
        sentences = data.get("sentences", [])
        if sentences:
            result["sentiment"]["sentence_count"] = len(sentences)
            sent_scores = [s.get("sentiment", {}).get("score", 0) for s in sentences]
            result["sentiment"]["most_positive"] = max(sent_scores) if sent_scores else 0
            result["sentiment"]["most_negative"] = min(sent_scores) if sent_scores else 0

    # Categories (content classification)
    for cat in data.get("categories", []):
        result["categories"].append({
            "name": cat.get("name", ""),
            "confidence": round(cat.get("confidence", 0), 4),
        })

    # Moderation categories
    for mod in data.get("moderationCategories", []):
        if mod.get("confidence", 0) > 0.5:
            result["moderation"].append({
                "name": mod.get("name", ""),
                "confidence": round(mod.get("confidence", 0), 4),
            })

    return result


def analyze_url(
    url: str,
    features: Optional[list] = None,
    api_key: Optional[str] = None,
    language: Optional[str] = None,
    plan_id: Optional[str] = None,
) -> dict:
    """
    Fetch a URL's text content and analyze it.

    Args:
        url: URL to fetch and analyze.
        features: NLP features to extract.
        api_key: API key override.
        language: BCP-47 language code (default: auto-detect).
        plan_id: An approved plan, see analyze_text.

    Returns:
        Dictionary with NLP analysis results.
    """
    if not validate_url(url):
        return {"error": "Invalid URL. Only http/https URLs to public hosts are accepted."}

    # Fetch the page text
    try:
        resp = safe_requests_get(
            url,
            timeout=30,
            headers={"User-Agent": "Mozilla/5.0 (compatible; ClaudeSEO/1.7 NLP Analyzer)"},
        )
        resp.raise_for_status()
        html = decode_response_text(resp)
    except URLSafetyError as e:
        return {"error": f"URL blocked by SSRF protection: {e}"}
    except requests.exceptions.RequestException as e:
        return {"error": f"Could not fetch URL: {redact_google_api_key(e)}"}

    # Extract text from HTML (simple approach)
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        # Remove script and style
        for tag in soup(["script", "style", "nav", "footer", "header"]):
            tag.decompose()
        text = soup.get_text(separator=" ", strip=True)
    except ImportError:
        # Fallback: regex-based text extraction
        text = re.sub(r"<script[^>]*>.*?</script[^>]*>", "", html, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r"<style[^>]*>.*?</style[^>]*>", "", text, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text).strip()

    if not text or len(text) < 50:
        return {"error": "Extracted text too short for meaningful NLP analysis."}

    if not plan_id:
        print(
            "Note: the page is read again after approval. If its text changed, the approval is refused; "
            "then save the text to a file and use --text-file.",
            file=sys.stderr,
        )
    result = analyze_text(
        text, features=features, api_key=api_key, language=language, plan_id=plan_id, source=url
    )
    result["source_url"] = url
    result["extracted_text_length"] = len(text)
    return result


def main():
    for stream in (sys.stdout, sys.stderr):
        # A paid answer must not be lost because the console cannot show a character.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(
        description="Google Cloud Natural Language API - Entity/sentiment/classification for SEO"
    )
    parser.add_argument("--text", "-t", help="Text to analyze")
    parser.add_argument("--text-file", help="UTF-8 file with the text to analyze")
    parser.add_argument("--url", "-u", help="URL to fetch and analyze")
    parser.add_argument(
        "--features", "-f",
        default="entities,sentiment,classify",
        help="Comma-separated features: entities, sentiment, classify, moderate (default: entities,sentiment,classify)",
    )
    parser.add_argument(
        "--language", "-l",
        type=language_code,
        help="Content language as a BCP-47 code, e.g. en or pt-BR (default: auto-detect)",
    )
    parser.add_argument("--api-key", help="Deprecated and refused: use GOOGLE_API_KEY or the saved config")
    parser.add_argument("--api-key-stdin", action="store_true", help="Refused: use GOOGLE_API_KEY or the saved config")
    parser.add_argument("--json", "-j", action="store_true", help="Output as JSON")
    approval_gate.add_plan_argument(parser)

    args = parser.parse_args()

    if args.api_key or args.api_key_stdin:
        print(
            "Error: this paid call starts again after approval, so a key from the command line or from stdin "
            "cannot be used: the first would be stored in the plan, the second would be lost. "
            "Set GOOGLE_API_KEY, or save the key with google_auth.py. Nothing was sent.",
            file=sys.stderr,
        )
        sys.exit(2)
    if sum(1 for given in (args.text, args.text_file, args.url) if given) != 1:
        print("Error: Provide exactly one of --text, --text-file or --url to analyze.", file=sys.stderr)
        sys.exit(1)
    if args.text_file:
        try:
            with open(args.text_file, encoding="utf-8-sig") as f:
                args.text = f.read()
        except (OSError, UnicodeDecodeError) as exc:
            print(f"Error: cannot read {args.text_file} as UTF-8 text: {exc}", file=sys.stderr)
            sys.exit(1)

    features = [f.strip() for f in args.features.split(",") if f.strip()]

    if args.url:
        result = analyze_url(
            args.url, features=features, language=args.language, plan_id=args.plan
        )
    else:
        result = analyze_text(
            args.text, features=features, language=args.language, plan_id=args.plan,
            source=args.text_file or "the command line",
        )

    if result.get("truncated"):
        print(
            f"Note: only the first {result['analyzed_length']:,} of {result['text_length']:,} characters were analyzed "
            "(this script's own cost cap).",
            file=sys.stderr,
        )
    if result.get("error"):
        print(f"Error: {result['error']}", file=sys.stderr)
        if not args.json:
            sys.exit(1)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result.get("source_url"):
            print(f"=== NLP Analysis: {result['source_url']} ===")
            print(f"Text extracted: {result.get('extracted_text_length', 0):,} chars")
        else:
            print(f"=== NLP Analysis ({result.get('text_length', 0):,} chars) ===")

        sent = result.get("sentiment")
        if sent:
            print(f"\nSentiment: {sent['tone'].upper()} (score: {sent['score']}, magnitude: {sent['magnitude']})")
            print(f"  {sent['interpretation']}")

        entities = result.get("entities", [])
        if entities:
            print(f"\nTop Entities ({len(entities)} total):")
            for e in entities[:15]:
                print(f"  [{e['type']:12s}] {e['name']} (salience: {e['salience']:.3f})")

        categories = result.get("categories", [])
        if categories:
            print("\nContent Categories:")
            for c in categories:
                print(f"  {c['name']} ({c['confidence']:.1%})")

        moderation = result.get("moderation", [])
        if moderation:
            print("\nModeration Flags:")
            for m in moderation:
                print(f"  {m['name']} ({m['confidence']:.1%})")


if __name__ == "__main__":
    main()
