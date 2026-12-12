#!/usr/bin/env python3
"""Tiered fail-closed Level 1 honesty and schema integrity gate for audit data.

Validates structured audit-data.json payloads before report generation so
arithmetic mismatches, invented precision on unmeasured keywords, fake Google
PAA labels, unmeasured numeric AI platform scores, and unverified placeholders
in ready-to-paste fix kits cannot slip into deliverables.

Health score rule (shared with audit_score.py): a category that was not
measured keeps its row and weight with score null or "N/A". Its weight counts
toward the weight sum but not toward the score, which is the weighted mean
over the measured categories; a numeric health_score with any unmeasured
category must carry summary.health_score_status "partial", "partial" needs at
least one category that was not measured, and summary.health_score_omitted
(printed in the report) must name exactly the categories that were not.

Usage:
    python validate_audit_data.py audit-data.json --json
    python validate_audit_data.py audit-data.json --output-dir ./audit_out --strict --json
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Optional, Union

FIX_KIT_LIST_KEYS = ("files", "fix_blocks", "items", "fixes", "blocks", "rows")
FIX_KIT_PATH_KEYS = ("filename", "path", "file", "file_path")

V2_SECTIONS = (
    "meta",
    "keyword_opportunities",
    "paa_and_questions",
    "limitations",
    "assistant_visibility",
    "fix_kit",
)

_KEYWORD_LIST_KEYS = ("items", "rows", "keywords")
_PAA_LIST_KEYS = ("items", "rows", "questions")
_KEYWORD_NUMERIC_FIELDS = (
    "search_volume",
    "volume",
    "difficulty_score",
    "difficulty",
    "kd",
    "current_position",
    "position",
    "rank",
    "current_ranking",
)

_UNMEASURED_SOURCE_TOKENS = (
    "websearch",
    "web_search",
    "web-search",
    "estimated",
    "estimate",
    "unmeasured",
    "autocomplete",
    "inferred",
    "onsite_ngram",
)

_MEASURED_KEYWORD_TOOLS = (
    "gsc",
    "google search console",
    "search console",
    "dataforseo",
    "ahrefs",
    "semrush",
    "moz",
    "se ranking",
    "seranking",
    "majestic",
    "sistrix",
    "google ads",
    "keyword planner",
    "bing webmaster",
    "ga4",
    "google analytics",
)

_UNMEASURED_DISCLAIMER_TOKENS = (
    "proxy",
    "fallback",
    "unavailable",
    "not connected",
    "not available",
    "none",
    "without",
    "no paid",
    "zero-paid",
    "zero paid",
    "no gsc",
    "no dataforseo",
    "no ahrefs",
    "no semrush",
    "no api",
    "no tool",
    "no tools",
)

_LIVE_VISIBILITY_TOOLS = (
    "dataforseo",
    "se ranking",
    "seranking",
    "profound",
    "ahrefs",
    "semrush",
    "brightedge",
    "peec",
    "otterly",
    "chatgpt scraper",
    "chatgpt_scraper",
    "perplexity api",
    "perplexity_api",
)

_PROXY_VISIBILITY_TOKENS = (
    "websearch",
    "web_search",
    "web-search",
    "proxy",
    "fallback",
    "manual",
    "unmeasured",
    "none",
    "estimated",
    "estimate",
    "inferred",
    "unavailable",
    "not connected",
    "not available",
    "without",
    "no paid",
    "zero-paid",
    "zero paid",
)

_KEYWORD_TOOL_GROUPS: tuple[tuple[str, ...], ...] = (
    ("gsc", "google search console", "search console"),
    ("dataforseo",),
    ("ahrefs",),
    ("semrush",),
    ("moz",),
    ("se ranking", "seranking"),
    ("majestic",),
    ("sistrix",),
    ("google ads", "keyword planner"),
    ("bing webmaster",),
    ("ga4", "google analytics"),
)

_VISIBILITY_TOOL_GROUPS: tuple[tuple[str, ...], ...] = (
    ("dataforseo",),
    ("se ranking", "seranking"),
    ("profound",),
    ("ahrefs",),
    ("semrush",),
    ("brightedge",),
    ("peec",),
    ("otterly",),
    ("chatgpt", "chatgpt scraper", "chatgpt_scraper"),
    ("perplexity", "perplexity api", "perplexity_api"),
)

_PAA_UNAVAILABLE_TOKENS = (
    "serp",
    "paa",
    "people also ask",
    "people_also_ask",
    "live_serp",
    "live_serp_paa",
)

_LIVE_SERP_TOOL_TOKENS = (
    "dataforseo",
    "serpapi",
    "serp api",
    "valueserp",
    "scaleserp",
    "brightdata",
    "bright data",
    "oxylabs",
)

_PLACEHOLDER_PATTERNS = (
    ("TO CONFIRM", re.compile(r"\bTO\s+CONFIRM\b", re.IGNORECASE)),
    ("[INSERT", re.compile(r"\[INSERT\b", re.IGNORECASE)),
    ("REPLACE_", re.compile(r"\bREPLACE_[A-Z0-9_]+\b", re.IGNORECASE)),
    ("[Business Name]", re.compile(r"\[Business\s+Name\]", re.IGNORECASE)),
    ("[Your ", re.compile(r"\[Your\s+", re.IGNORECASE)),
    ("[Phone]", re.compile(r"\[Phone\]", re.IGNORECASE)),
    ("[Address]", re.compile(r"\[Address\]", re.IGNORECASE)),
    ("[URL]", re.compile(r"\[URL\]", re.IGNORECASE)),
    ("[Email]", re.compile(r"\[Email\]", re.IGNORECASE)),
    ("TODO:", re.compile(r"(?:\bTODO:|\[TODO\])", re.IGNORECASE)),
)

_PERCENT_WEIGHT_RE = re.compile(r"^\s*[-+]?(?:\d+(?:\.\d+)?|\.\d+)\s*%\s*$")
_CSV_SIGN_FORMULA_RE = re.compile(
    r"^(?:"
    r"\s*[=@|(\"'`]"
    r"|\s*(?:cmd|powershell|mshta)\b"
    r"|\s*[A-Za-z_][A-Za-z0-9_.]*(?:\(|\|)"
    r"|\s*\$?[A-Za-z]{1,3}\$?\d+\s*[+\-*/^:&=<>]"
    r"|\s*\d+(?:\.\d+)?\s*[+\-*/^]\s*\d+"
    # A number, then an operator and a formula operand (function call, cell or sheet
    # reference, quoted string, parenthesis, number), e.g. -1+HYPERLINK("u","x").
    r"|\s*(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+\-]?\d+)?%?\s*"
    r"(?:"
    r"(?:<>|<=|>=|[+\-*/^&=<>])[\s+\-(]*"
    r"(?:[\"'`$@(]"
    r"|[A-Za-z_][A-Za-z0-9_.]*\s*[(!|:]"
    r"|\$?[A-Za-z]{1,3}\$?\d+(?![A-Za-z0-9_])"
    r"|\.?\d)"
    r"|\s+[A-Za-z_][A-Za-z0-9_.]*\("
    r")"
    r")",
    re.IGNORECASE,
)
_CSV_AT_FORMULA_RE = re.compile(
    r"^(?:"
    r"\s*[=(\"'`]"
    r"|\s*(?:cmd|powershell|mshta)\b"
    r"|\s*[A-Za-z_][A-Za-z0-9_.]*(?:\(|\|)"
    r")",
    re.IGNORECASE,
)
_CSV_DDE_PIPE_BANG_RE = re.compile(r"\|[^\n]*![A-Za-z0-9_'\"]")
_LD_JSON_BLOCK_RE = re.compile(
    r"<script\b[^>]*type\s*=\s*(?:\"application/ld\+json\"|'application/ld\+json'|application/ld\+json)[^>]*>(.*?)</script\b[^>]*>",
    re.DOTALL | re.IGNORECASE,
)
_LD_JSON_SCRIPT_OPEN_RE = re.compile(
    r"<script\b[^>]*type\s*=\s*(?:\"application/ld\+json\"|'application/ld\+json'|application/ld\+json)[^>]*>",
    re.IGNORECASE,
)
_LD_JSON_BREAKOUT_TAIL_RE = re.compile(
    r"(?:<script\b|</script|^\s*(?:>|\"|'|})|^\s*<(?:img|svg|iframe|object|embed|body|link|style|meta)\b)",
    re.IGNORECASE,
)
_QUALIFIED_WEBSEARCH_RANK_RE = re.compile(
    r"^\s*(?:observed\s+#\d+\s*\(\s*websearch\s*\)|#\d+\s*\(\s*websearch\s*\)|not\s+in\s+top\s+\d+\s*\(\s*websearch\s*\))\s*$",
    re.IGNORECASE,
)

_FORMATTED_NUMERIC_RE = re.compile(
    r"^\s*"
    r"(?:[~≈<>]=?\s*|[#+-]\s*)?"
    r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
    r"(?:\s*[kKmMbB])?"
    r"(?:"
    r"\s*(?:-|to)\s*(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s*[kKmMbB])?"
    r"|\s*/\s*(?:100|10|mo|month|yr|year)"
    r"|\s*%"
    r"|\s*\+"
    r")?"
    r"\s*$"
)

_NONFINITE_STRINGS = frozenset(
    {"nan", "+nan", "-nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"}
)

_MAX_FIX_FILE_BYTES = 1024 * 1024

# The only non-numeric health_score values accepted: an explicit "not scored" marker.
_HEALTH_SCORE_PLACEHOLDERS = frozenset({"n/a"})

# A category that was not measured keeps its row and weight with score null or
# "N/A". scripts/audit_score.py uses the same marker and the same rule: the
# health score is the weighted mean over the measured categories only, and
# summary.health_score_status says "partial" when any category is unmeasured.
_UNMEASURED_CATEGORY_SCORES = frozenset({"n/a"})
_HEALTH_SCORE_STATUSES = frozenset({"complete", "partial", "insufficient"})


def _matches_any_token_wb(text: str, tokens: tuple[str, ...]) -> bool:
    """Word-boundary match against alphanumeric boundaries (avoids HIPAA/Serpstat false positives)."""
    lower = text.lower()
    for tok in tokens:
        if re.search(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])", lower):
            return True
    return False


def _is_nonfinite_number(value: Any) -> bool:
    """True for NaN/Infinity floats or string spellings."""
    if isinstance(value, bool):
        return False
    if isinstance(value, float):
        return not math.isfinite(value)
    if isinstance(value, str):
        return value.strip().lower() in _NONFINITE_STRINGS
    return False


def _is_number(value: Any) -> bool:
    """True for finite int/float numbers (excluding bool)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_numeric_value(value: Any) -> bool:
    """True for finite int/float or numeric/formatted-numeric string (excluding None and bool)."""
    if value is None or isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return math.isfinite(value)
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return False
        if stripped.lower() in _NONFINITE_STRINGS:
            return False
        if _FORMATTED_NUMERIC_RE.match(stripped):
            return True
        try:
            parsed = float(stripped)
        except ValueError:
            return False
        return math.isfinite(parsed)
    return False


def _is_unmeasured_source(source: Any, *, allow_measured_override: bool = True) -> bool:
    if not isinstance(source, str):
        return False
    lower = source.strip().lower()
    if not lower:
        return False
    # Separate primary clause outside parentheticals so truthful hybrid labels like
    # "GSC (DataForSEO unavailable)" remain measured while "WebSearch fallback (GSC unavailable)"
    # stays unmeasured.
    primary = re.sub(r"\([^)]*\)", " ", lower).strip()
    if (
        allow_measured_override
        and primary
        and _matches_any_token_wb(primary, _MEASURED_KEYWORD_TOOLS)
        and not _matches_any_token_wb(primary, _UNMEASURED_DISCLAIMER_TOKENS)
        and not any(token in primary for token in _UNMEASURED_SOURCE_TOKENS)
    ):
        return False
    if _matches_any_token_wb(lower, _UNMEASURED_DISCLAIMER_TOKENS):
        return True
    if allow_measured_override and _matches_any_token_wb(lower, _MEASURED_KEYWORD_TOOLS):
        return False
    return any(token in lower for token in _UNMEASURED_SOURCE_TOKENS)

def _is_measured_source(source: Any) -> bool:
    """True only when the label names an allowlisted measured keyword tool (fail closed)."""
    if not isinstance(source, str) or not source.strip():
        return False
    if _is_unmeasured_source(source):
        return False
    return _matches_any_token_wb(source, _MEASURED_KEYWORD_TOOLS)


def _get_source_label(node: dict[str, Any]) -> Optional[str]:
    """Read data_source with fallback to source."""
    for key in ("data_source", "source"):
        raw = node.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    return None


def _parse_weight_value(value: Any) -> tuple[Optional[float], bool]:
    """Parse finite numeric weight or percentage string like '22%'. Returns (float_or_None, has_pct)."""
    if _is_number(value):
        return float(value), False
    if isinstance(value, str) and _PERCENT_WEIGHT_RE.match(value):
        try:
            parsed = float(value.strip().rstrip("%").strip())
        except ValueError:
            return None, False
        if math.isfinite(parsed):
            return parsed, True
    return None, False


def _is_unmeasured_category_score(value: Any) -> bool:
    """True for a category score that marks the category as not measured."""
    if value is None:
        return True
    return isinstance(value, str) and value.strip().lower() in _UNMEASURED_CATEGORY_SCORES


def _canonical_category_reader() -> tuple[Any, tuple] | None:
    """(audit_score.canonical_category, audit_score.WEIGHTS), or None if unavailable."""
    try:
        import audit_score  # noqa: PLC0415
    except ImportError:
        scripts_dir = os.path.dirname(os.path.abspath(__file__))
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        try:
            import audit_score  # noqa: PLC0415
        except ImportError:
            return None
    canonical = getattr(audit_score, "canonical_category", None)
    if canonical is None:
        return None
    return canonical, getattr(audit_score, "WEIGHTS", ())


def _expected_omitted(
    categories: list[Any], unmeasured: list[str]
) -> tuple[set[str] | None, bool]:
    """The categories audit_score.py would list as omitted, and whether every one was found.

    Returns (expected, all_known). ``expected`` is None when the category
    names cannot be read the way audit_score.py reads them (an unknown name,
    or the script is missing); the caller then checks raw names only.
    """
    reader = _canonical_category_reader()
    if reader is None:
        return None, False
    canonical, weights = reader
    present: set[str] = set()
    for item in categories:
        if not isinstance(item, dict):
            return None, False
        name = canonical(item.get("name"))
        if name is None:
            return None, False
        present.add(name)
    missing = {name for name, _weight in weights if name not in present}
    expected = {canonical(name) for name in unmeasured} | missing
    return {name for name in expected if name}, True


def _check_health_score_omitted(
    summary: dict[str, Any],
    categories: list[Any],
    unmeasured: list[str],
    measured_names: list[str],
    errors: list[str],
) -> None:
    """summary.health_score_omitted is printed in the report, so it must name the right categories."""
    if "health_score_omitted" not in summary or summary.get("health_score_omitted") is None:
        return
    omitted = summary.get("health_score_omitted")
    if not isinstance(omitted, list) or not all(
        isinstance(name, str) and name.strip() for name in omitted
    ):
        errors.append(
            f"summary.health_score_omitted={omitted!r} must be a list of category names."
        )
        return
    expected, all_known = _expected_omitted(categories, unmeasured)
    reader = _canonical_category_reader()
    if all_known and expected is not None and reader is not None:
        canonical = reader[0]
        listed = {canonical(name) or name.strip() for name in omitted}
        if listed != expected:
            want = ", ".join(sorted(expected)) or "none"
            errors.append(
                f"summary.health_score_omitted={omitted!r} does not match the categories that "
                f"were not measured ({want}). Run audit_score.py --write."
            )
        return
    listed_raw = {name.strip().lower() for name in omitted}
    wrong = [name for name in measured_names if name.strip().lower() in listed_raw]
    absent = [name for name in unmeasured if name.strip().lower() not in listed_raw]
    if wrong or absent:
        errors.append(
            f"summary.health_score_omitted={omitted!r} does not match the categories that "
            f"were not measured ({', '.join(unmeasured) or 'none'})."
        )


def _check_health_score_status(
    summary: Any,
    unmeasured: list[str],
    measured_count: int,
    errors: list[str],
    *,
    categories: list[Any] | None = None,
    measured_names: list[str] | None = None,
    has_any_weight: bool = False,
) -> None:
    """Keep summary.health_score_status consistent with unmeasured categories."""
    if not isinstance(summary, dict):
        return
    if categories is not None:
        _check_health_score_omitted(
            summary, categories, unmeasured, measured_names or [], errors
        )
    hs = summary.get("health_score")
    status = summary.get("health_score_status")
    if "health_score_status" in summary and status is not None:
        if not isinstance(status, str) or status not in _HEALTH_SCORE_STATUSES:
            errors.append(
                f"summary.health_score_status={status!r} must be 'complete', 'partial' "
                "or 'insufficient'."
            )
            return
    numeric = _is_number(hs)
    if status == "insufficient" and numeric:
        errors.append(
            f"summary.health_score_status is 'insufficient' but summary.health_score={hs!r}; "
            "an insufficient score must be null or 'N/A'."
        )
    if not unmeasured:
        if status == "partial" and measured_count and categories is not None:
            expected, all_known = _expected_omitted(categories, unmeasured)
            if (all_known and not expected) or (not all_known and has_any_weight):
                errors.append(
                    "summary.health_score_status is 'partial' but every category was "
                    "measured; set it to 'complete' (audit_score.py --write does this)."
                )
        return
    names = ", ".join(repr(name) for name in unmeasured)
    if measured_count == 0 and numeric:
        errors.append(
            f"No category was measured ({names} have score null), so summary.health_score "
            f"must be null or 'N/A', not {hs!r}. Run audit_score.py --write."
        )
        return
    if status == "complete" or (numeric and status != "partial"):
        errors.append(
            f"Category {names} was not measured (score null), so the health score covers "
            "only the measured weight: set summary.health_score_status to 'partial' "
            "(audit_score.py --write does this)."
        )


def _check_weighted_scores(data: dict[str, Any], errors: list[str]) -> bool:
    """Verify category weight sum, bounds, finite numbers, and weighted score arithmetic.

    A category scored null or "N/A" was not measured. Its weight still counts
    toward the weight sum, but the expected health score is the weighted mean
    over the measured categories only (the same rule as audit_score.py).
    """
    summary = data.get("summary")
    if isinstance(summary, dict) and "health_score" in summary:
        hs = summary.get("health_score")
        if _is_nonfinite_number(hs):
            errors.append(f"summary.health_score={hs!r} must be a finite number.")
        elif hs is not None and not _is_number(hs) and not (
            isinstance(hs, str) and hs.strip().lower() in _HEALTH_SCORE_PLACEHOLDERS
        ):
            errors.append(
                f"summary.health_score={hs!r} must be a number between 0 and 100 "
                f"(or null or 'N/A' when not scored), not {type(hs).__name__}."
            )
        elif _is_number(hs) and not (0.0 <= float(hs) <= 100.0):
            errors.append(f"summary.health_score={hs!r} is outside valid [0, 100] range.")

    categories = data.get("categories")
    if "categories" in data and categories is not None and not isinstance(categories, list):
        errors.append("categories must be a list of category objects.")
        return False
    if not isinstance(categories, list) or not categories:
        return False

    has_any_weight = any(
        isinstance(item, dict) and "weight" in item and item.get("weight") is not None
        for item in categories
    )
    has_any_scoring = has_any_weight or any(
        isinstance(item, dict) and "score" in item for item in categories
    )
    if not has_any_scoring:
        return False

    malformed = False
    parsed_weights: list[float] = []
    weight_measured: list[bool] = []
    unmeasured: list[str] = []
    measured_names: list[str] = []
    measured_count = 0
    any_pct_weight = False
    for idx, item in enumerate(categories):
        if not isinstance(item, dict):
            errors.append(
                f"categories[{idx}] must be an object with numeric weight and score."
            )
            malformed = True
            continue
        cat_label = item.get("name") or f"index {idx}"
        w = item.get("weight")
        s = item.get("score")

        if has_any_weight or "weight" in item:
            w_num, w_is_pct = _parse_weight_value(w)
            if _is_nonfinite_number(w):
                errors.append(f"Category '{cat_label}' weight={w!r} must be a finite number.")
                malformed = True
            elif w_num is None:
                errors.append(
                    f"Category '{cat_label}' has missing or non-numeric weight={w!r}."
                )
                malformed = True
            elif w_num < 0.0:
                errors.append(
                    f"Category '{cat_label}' weight={w!r} must not be negative."
                )
                malformed = True
            else:
                parsed_weights.append(w_num)
                weight_measured.append(not _is_unmeasured_category_score(s))
                if w_is_pct:
                    any_pct_weight = True

        if _is_unmeasured_category_score(s):
            if "score" in item or has_any_weight:
                unmeasured.append(str(cat_label))
            continue
        if has_any_weight or "score" in item:
            if _is_nonfinite_number(s):
                errors.append(f"Category '{cat_label}' score={s!r} must be a finite number.")
                malformed = True
            elif not _is_number(s):
                errors.append(
                    f"Category '{cat_label}' has missing or non-numeric score={s!r}."
                )
                malformed = True
            elif not (0.0 <= float(s) <= 100.0):
                errors.append(
                    f"Category '{cat_label}' score={s!r} is outside valid [0, 100] range."
                )
                malformed = True
            else:
                measured_count += 1
                measured_names.append(str(cat_label))

    if malformed:
        return True
    _check_health_score_status(
        summary,
        unmeasured,
        measured_count,
        errors,
        categories=categories,
        measured_names=measured_names,
        has_any_weight=has_any_weight,
    )
    if not has_any_weight:
        return True

    raw_weight_sum = sum(parsed_weights)
    is_percentage = any_pct_weight or raw_weight_sum > 2.0
    divisor = 100.0 if is_percentage else 1.0
    norm_weight_sum = raw_weight_sum / divisor

    if abs(norm_weight_sum - 1.0) > 0.02:
        expected_label = "100" if is_percentage else "1.0"
        errors.append(
            f"Category weights sum to {raw_weight_sum:.4g} (normalized {norm_weight_sum:.4f}), "
            f"expected {expected_label} within +/-0.02 tolerance."
        )

    measured_weight = sum(
        w_num / divisor
        for w_num, is_measured in zip(parsed_weights, weight_measured)
        if is_measured
    )
    measured_points = sum(
        (w_num / divisor) * float(item["score"])
        for w_num, is_measured, item in zip(parsed_weights, weight_measured, categories)
        if is_measured
    )
    if isinstance(summary, dict) and _is_number(summary.get("health_score")):
        reported = float(summary["health_score"])
        if measured_weight <= 0.0:
            if measured_count:
                errors.append(
                    "The measured categories carry no weight, so summary.health_score="
                    f"{reported:g} cannot be checked; it must be null or 'N/A'."
                )
            return True
        weighted_sum = measured_points / measured_weight
        expected = round(weighted_sum)
        if abs(expected - reported) > 2:
            over = (
                f" over the measured {measured_weight * 100:.4g}% of the weight"
                if unmeasured
                else ""
            )
            errors.append(
                f"Weighted health score mismatch: categories compute to {expected} "
                f"(exact {weighted_sum:.2f}){over}, but summary.health_score reports {reported:g}."
            )
    coverage = summary.get("health_score_coverage") if isinstance(summary, dict) else None
    if _is_number(coverage) and norm_weight_sum > 0:
        actual = measured_weight / norm_weight_sum * 100.0
        if abs(float(coverage) - actual) > 1.0:
            errors.append(
                f"summary.health_score_coverage={coverage!r} does not match the measured "
                f"share of the category weight ({actual:.4g}%)."
            )
    return True


def _is_qualified_websearch_ranking(value: Any) -> bool:
    """True for explicit WebSearch SERP observation strings like 'Observed #4 (WebSearch)'."""
    return isinstance(value, str) and bool(_QUALIFIED_WEBSEARCH_RANK_RE.match(value))


def _find_unavailable_tool_contradictions(
    claimed_text: Optional[str],
    meta: Any,
    tool_groups: tuple[tuple[str, ...], ...],
) -> list[str]:
    """Return canonical tool names claimed in claimed_text while listed in meta.unavailable."""
    if not claimed_text or not isinstance(claimed_text, str):
        return []
    unavail_text = _meta_unavailable_text(meta)
    if not unavail_text:
        return []
    # Ignore parenthetical disclaimer notes like "(DataForSEO unavailable)" when checking claims.
    cleaned_claim = re.sub(
        r"\(([^)]*)\)",
        lambda m: " " if _matches_any_token_wb(m.group(1), _UNMEASURED_DISCLAIMER_TOKENS) else m.group(0),
        claimed_text,
    )
    contradictions: list[str] = []
    for group in tool_groups:
        if _matches_any_token_wb(cleaned_claim, group) and _matches_any_token_wb(unavail_text, group):
            contradictions.append(group[0])
    return contradictions


def _check_keyword_precision(
    data: dict[str, Any],
    errors: list[str],
    warnings: list[str],
) -> None:
    """Reject numeric volume/difficulty/position on unmeasured keyword rows and source contradictions."""
    kw_block = data.get("keyword_opportunities")
    if kw_block is None:
        return

    parent_source: Optional[str] = None
    items: list[Any] = []
    if isinstance(kw_block, dict):
        parent_source = _get_source_label(kw_block)
        for list_key in _KEYWORD_LIST_KEYS:
            raw_items = kw_block.get(list_key)
            if isinstance(raw_items, list):
                items.extend(raw_items)
    elif isinstance(kw_block, list):
        items = kw_block
    else:
        return

    meta = data.get("meta")
    if parent_source and not _is_unmeasured_source(parent_source):
        for tool in _find_unavailable_tool_contradictions(parent_source, meta, _KEYWORD_TOOL_GROUPS):
            errors.append(
                f"keyword_opportunities claims data_source={parent_source!r} ({tool}) "
                "even though meta.unavailable lists that source as unavailable."
            )

    if not parent_source and items:
        all_have_item_source = all(
            isinstance(it, dict) and _get_source_label(it) is not None
            for it in items
        )
        if not all_have_item_source:
            warnings.append("keyword_opportunities is missing a data_source label.")
    elif isinstance(kw_block, dict) and kw_block and not parent_source and not items:
        warnings.append("keyword_opportunities is missing a data_source label.")

    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        item_src = _get_source_label(item)
        effective_src = item_src if item_src is not None else parent_source
        source_type = item.get("source_type")
        kw_label = item.get("keyword") or f"index {idx}"

        if item_src and not _is_unmeasured_source(item_src):
            for tool in _find_unavailable_tool_contradictions(item_src, meta, _KEYWORD_TOOL_GROUPS):
                errors.append(
                    f"Keyword '{kw_label}' claims source={item_src!r} ({tool}) "
                    "even though meta.unavailable lists that source as unavailable."
                )

        for field in _KEYWORD_NUMERIC_FIELDS:
            val = item.get(field)
            if _is_nonfinite_number(val):
                errors.append(
                    f"Keyword '{kw_label}' has non-finite {field}={val!r}; must be finite or null."
                )

        if (
            effective_src is None
            or _is_unmeasured_source(effective_src)
            or _is_unmeasured_source(source_type, allow_measured_override=False)
        ):
            for field in _KEYWORD_NUMERIC_FIELDS:
                val = item.get(field)
                if field == "current_ranking" and _is_qualified_websearch_ranking(val):
                    continue
                if _is_numeric_value(val):
                    src_desc = effective_src or source_type or "missing data_source"
                    if field == "current_ranking":
                        errors.append(
                            f"Unmeasured keyword '{kw_label}' (source: {src_desc}) "
                            f"must not carry bare numeric {field}={val!r}; use null or a qualified "
                            "observation like 'Observed #4 (WebSearch)' or 'Not in top 10 (WebSearch)'."
                        )
                    else:
                        errors.append(
                            f"Unmeasured keyword '{kw_label}' (source: {src_desc}) "
                            f"must not carry numeric {field}={val!r}; set to null."
                        )
        elif not _is_measured_source(effective_src):
            for field in _KEYWORD_NUMERIC_FIELDS:
                val = item.get(field)
                if field == "current_ranking" and _is_qualified_websearch_ranking(val):
                    continue
                if _is_numeric_value(val):
                    errors.append(
                        f"Keyword '{kw_label}' (source: {effective_src}) carries numeric "
                        f"{field}={val!r}, but that source is not a recognized measured keyword "
                        f"tool. Allowed sources: {', '.join(_MEASURED_KEYWORD_TOOLS)}. "
                        "Name the tool that measured the value or set it to null."
                    )


def _meta_unavailable_text(meta: Any) -> str:
    if not isinstance(meta, dict):
        return ""
    unavailable = meta.get("unavailable")
    if unavailable is None:
        return ""
    tokens: list[str] = []
    if isinstance(unavailable, str):
        tokens.append(unavailable.lower())
    elif isinstance(unavailable, list):
        for entry in unavailable:
            if isinstance(entry, str):
                tokens.append(entry.lower())
            elif isinstance(entry, dict):
                tokens.extend(str(v).lower() for v in entry.values())
    elif isinstance(unavailable, dict):
        for k, v in unavailable.items():
            if v:
                tokens.append(str(k).lower())
                if isinstance(v, str):
                    tokens.append(v.lower())
    return " ".join(tokens)


def _meta_marks_paa_unavailable(meta: Any) -> bool:
    joined = _meta_unavailable_text(meta)
    if not joined:
        return False
    return _matches_any_token_wb(joined, _PAA_UNAVAILABLE_TOKENS)


def _meta_unavailable_serp_tools(meta: Any) -> set[str]:
    joined = _meta_unavailable_text(meta)
    if not joined:
        return set()
    return {tok for tok in _LIVE_SERP_TOOL_TOKENS if _matches_any_token_wb(joined, (tok,))}


def _check_paa_labels(data: dict[str, Any], errors: list[str]) -> None:
    """Reject live_serp_paa labels when live SERP/PAA is unavailable or unmeasured."""
    paa = data.get("paa_and_questions")
    if paa is None:
        return

    parent_source = ""
    items: list[Any] = []
    if isinstance(paa, dict):
        parent_source = (_get_source_label(paa) or "").lower()
        for list_key in _PAA_LIST_KEYS:
            raw_items = paa.get(list_key)
            if isinstance(raw_items, list):
                items.extend(raw_items)
    elif isinstance(paa, list):
        items = paa
    else:
        return

    meta_unavailable = _meta_marks_paa_unavailable(data.get("meta"))
    unavailable_serp_tools = _meta_unavailable_serp_tools(data.get("meta"))
    available_serp_tools = tuple(
        tok for tok in _LIVE_SERP_TOOL_TOKENS if tok not in unavailable_serp_tools
    )

    def _source_is_unmeasured_for_paa(src: str) -> bool:
        if not src:
            return False
        if "unavailable" in src or "fallback" in src or src in ("none", "inferred"):
            return True
        return _is_unmeasured_source(src, allow_measured_override=False)

    parent_unmeasured = _source_is_unmeasured_for_paa(parent_source)

    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        source_type = str(item.get("source_type") or "").strip().lower()
        if source_type != "live_serp_paa":
            continue
        item_source = (_get_source_label(item) or "").lower()
        effective_source = item_source or parent_source
        item_unmeasured = _source_is_unmeasured_for_paa(item_source)

        serp_tool_blocked = False
        if unavailable_serp_tools:
            has_other_live_serp_tool = bool(
                effective_source and _matches_any_token_wb(effective_source, available_serp_tools)
            )
            if not has_other_live_serp_tool:
                serp_tool_blocked = True

        if meta_unavailable or parent_unmeasured or item_unmeasured or serp_tool_blocked:
            q_label = item.get("question") or f"index {idx}"
            errors.append(
                f"Question '{q_label}' is labeled source_type='live_serp_paa' "
                "even though live SERP/PAA data is unavailable or unmeasured."
            )


def is_live_assistant_visibility_source(source_text: Any, method_text: Any = "") -> bool:
    """Return True when source/method names an allowlisted live tool and no proxy tokens."""
    parts: list[str] = []
    for raw in (source_text, method_text):
        if isinstance(raw, str) and raw.strip():
            parts.append(raw.strip().lower())
    if not parts:
        return False
    combined = " ".join(parts)
    if _matches_any_token_wb(combined, _PROXY_VISIBILITY_TOKENS):
        return False
    return _matches_any_token_wb(combined, _LIVE_VISIBILITY_TOOLS)


def _has_live_visibility_tool(av: dict[str, Any]) -> bool:
    """Require an allowlisted live scraper in measurement_tool/source/method and reject proxies."""
    source_parts = [
        str(av.get(k)).strip()
        for k in ("measurement_tool", "data_source", "source")
        if isinstance(av.get(k), str) and str(av.get(k)).strip()
    ]
    source_text = " ".join(source_parts)
    method_text = av.get("method") or ""
    return is_live_assistant_visibility_source(source_text, method_text)


def _check_assistant_visibility(data: dict[str, Any], errors: list[str]) -> None:
    """Reject numeric AI visibility or platform scores without an allowlisted live tool."""
    av = data.get("assistant_visibility")
    if not isinstance(av, dict):
        return

    meta = data.get("meta")
    is_live = _has_live_visibility_tool(av)
    if is_live:
        mt_raw = av.get("measurement_tool")
        reported_tools: set[str] = set()
        if isinstance(mt_raw, str) and mt_raw.strip():
            for tool in _find_unavailable_tool_contradictions(mt_raw, meta, _VISIBILITY_TOOL_GROUPS):
                reported_tools.add(tool)
                errors.append(
                    f"assistant_visibility claims measurement_tool={mt_raw!r} ({tool}) "
                    "even though meta.unavailable lists that source as unavailable."
                )
        claimed = " ".join(
            str(av.get(k)).strip()
            for k in ("data_source", "source", "method")
            if isinstance(av.get(k), str) and av.get(k).strip()
        )
        for tool in _find_unavailable_tool_contradictions(claimed, meta, _VISIBILITY_TOOL_GROUPS):
            if tool not in reported_tools:
                errors.append(
                    f"assistant_visibility claims live source {claimed!r} ({tool}) "
                    "even though meta.unavailable lists that source as unavailable."
                )

    vis_score = av.get("visibility_score")
    if _is_nonfinite_number(vis_score):
        errors.append(
            f"assistant_visibility.visibility_score={vis_score!r} must be finite or null."
        )

    score_keys = ("score", "visibility_score", "visibility", "percent", "percentage")
    platform_scores = av.get("platform_scores")
    if isinstance(platform_scores, dict):
        for platform, val in sorted(platform_scores.items()):
            if _is_nonfinite_number(val):
                errors.append(
                    f"assistant_visibility.platform_scores.{platform}={val!r} must be finite or null."
                )
            elif isinstance(val, dict):
                for sk in score_keys:
                    if _is_nonfinite_number(val.get(sk)):
                        errors.append(
                            f"assistant_visibility.platform_scores.{platform}.{sk}={val[sk]!r} "
                            "must be finite or null."
                        )
    elif isinstance(platform_scores, list):
        for idx, entry in enumerate(platform_scores):
            if _is_nonfinite_number(entry):
                errors.append(
                    f"assistant_visibility.platform_scores[{idx}]={entry!r} must be finite or null."
                )
            elif isinstance(entry, dict):
                plat_name = entry.get("platform") or entry.get("name") or f"[{idx}]"
                for sk in score_keys:
                    if _is_nonfinite_number(entry.get(sk)):
                        errors.append(
                            f"assistant_visibility.platform_scores.{plat_name}.{sk}={entry[sk]!r} "
                            "must be finite or null."
                        )

    if is_live:
        return

    method_claim = " ".join(
        str(av.get(k)).strip()
        for k in ("method", "data_source", "source")
        if isinstance(av.get(k), str) and str(av.get(k)).strip()
    ).lower()
    if "live assistant visibility" in method_claim or "live snapshot" in method_claim:
        errors.append(
            "assistant_visibility claims 'Live Assistant Visibility Snapshot' without an "
            "allowlisted live assistant scraper (DataForSEO, Profound, SE Ranking); "
            "label WebSearch-only checks as 'Search & Entity Grounding Check (WebSearch Proxy)'."
        )

    if _is_numeric_value(vis_score):
        errors.append(
            f"assistant_visibility.visibility_score={vis_score!r} is numeric "
            "without a declared live/paid measurement_tool or method."
        )

    if isinstance(platform_scores, dict):
        for platform, val in sorted(platform_scores.items()):
            if _is_numeric_value(val):
                errors.append(
                    f"assistant_visibility.platform_scores.{platform}={val!r} is numeric "
                    "without a declared live/paid measurement_tool or method."
                )
            elif isinstance(val, dict):
                for sk in score_keys:
                    if _is_numeric_value(val.get(sk)):
                        errors.append(
                            f"assistant_visibility.platform_scores.{platform}.{sk}={val[sk]!r} "
                            "is numeric without a declared live/paid measurement_tool or method."
                        )
    elif isinstance(platform_scores, list):
        for idx, entry in enumerate(platform_scores):
            if _is_numeric_value(entry):
                errors.append(
                    f"assistant_visibility.platform_scores[{idx}]={entry!r} is numeric "
                    "without a declared live/paid measurement_tool or method."
                )
            elif isinstance(entry, dict):
                plat_name = entry.get("platform") or entry.get("name") or f"[{idx}]"
                for sk in score_keys:
                    if _is_numeric_value(entry.get(sk)):
                        errors.append(
                            f"assistant_visibility.platform_scores.{plat_name}.{sk}={entry[sk]!r} "
                            "is numeric without a declared live/paid measurement_tool or method."
                        )


def _find_placeholder_markers(text: str) -> list[str]:
    """Return list of placeholder markers found in fix-kit content."""
    if not text:
        return []
    found: list[str] = []
    for label, pattern in _PLACEHOLDER_PATTERNS:
        if pattern.search(text):
            found.append(label)
    for line in text.splitlines():
        if "00:00" in line and "placeholder" in line.lower():
            found.append("00:00 placeholder timestamp")
            break
    return found


def _validate_fix_filename(filename: str) -> Optional[str]:
    """Return an error string if filename contains NUL bytes, traversal, or absolute path."""
    if "\x00" in filename:
        return "Fix-kit filename contains a NUL byte and is rejected."
    norm = filename.replace("\\", "/")
    if os.path.isabs(filename) or norm.startswith("/") or re.match(r"^[A-Za-z]:", filename):
        return f"Fix-kit filename {filename!r} must be a relative path inside fixes/."
    segments = [seg for seg in norm.split("/") if seg]
    if ".." in segments:
        return f"Fix-kit filename {filename!r} contains path traversal ('..') and is rejected."
    return None


def _safe_read_fix_file(
    output_dir: Union[str, Path], filename: str
) -> tuple[Optional[str], Optional[str]]:
    """Read a fix file strictly inside output_dir/fixes/, returning (content, error)."""
    if not filename or not isinstance(filename, str):
        return None, None
    path_err = _validate_fix_filename(filename)
    if path_err is not None:
        return None, path_err

    try:
        fixes_root = os.path.realpath(os.path.join(str(output_dir), "fixes"))
        normalized_rel = filename.replace("\\", "/")
        while normalized_rel.startswith("./"):
            normalized_rel = normalized_rel[2:]
        if normalized_rel.startswith("fixes/"):
            rel_sub = normalized_rel[len("fixes/") :]
        else:
            rel_sub = normalized_rel
        raw_candidate = os.path.join(fixes_root, rel_sub)
        resolved = os.path.realpath(raw_candidate)
        common = os.path.commonpath([fixes_root, resolved])
    except (OSError, ValueError) as exc:
        return None, f"Invalid fix-kit path {filename!r}: {exc}"

    if common != fixes_root or resolved == fixes_root:
        return None, f"Fix-kit filename {filename!r} escapes fixes/ directory and is rejected."

    if os.path.isfile(resolved):
        try:
            with open(resolved, "rb") as fh:
                raw = fh.read(_MAX_FIX_FILE_BYTES)
            return raw.decode("utf-8", errors="replace"), None
        except (OSError, ValueError) as exc:
            return None, f"Failed to read fix-kit file {filename!r}: {exc}"
    return None, None


def _extract_fix_path(item: dict[str, Any]) -> Optional[str]:
    for key in FIX_KIT_PATH_KEYS:
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def _has_schema_org_context(text: str) -> bool:
    """Return True when JSON-LD text declares a schema.org @context host."""
    if '"@context"' not in text:
        return False
    try:
        parsed = json.loads(text)
    except (ValueError, TypeError):
        return '"@type"' in text
    objs = parsed if isinstance(parsed, list) else [parsed]
    for obj in objs:
        if not isinstance(obj, dict):
            continue
        ctx = obj.get("@context")
        ctx_values = ctx if isinstance(ctx, list) else [ctx]
        for val in ctx_values:
            if isinstance(val, str):
                host = (urllib.parse.urlparse(val.strip()).hostname or "").lower()
                if host in {"schema.org", "www.schema.org"}:
                    return True
    return False


def _is_jsonld_fix_item(item: dict[str, Any], filename: Optional[str], text: str) -> bool:
    """True when a fix-kit item represents JSON-LD (file extension, type/format, or snippet)."""
    if filename and filename.lower().endswith(".jsonld"):
        return True
    for k in ("type", "format", "language"):
        v = str(item.get(k) or "").strip().lower()
        if "jsonld" in v or "json-ld" in v:
            return True
    if _LD_JSON_SCRIPT_OPEN_RE.search(text):
        return True
    if _has_schema_org_context(text):
        return True
    return False


def _is_csv_fix_item(item: dict[str, Any], filename: Optional[str]) -> bool:
    """True when a fix-kit item represents a CSV file."""
    if filename and filename.lower().endswith(".csv"):
        return True
    for k in ("type", "format", "language"):
        if str(item.get(k) or "").strip().lower() == "csv":
            return True
    return False


def _check_jsonld_security(item_name: str, text: str, filename: Optional[str], errors: list[str]) -> None:
    """Reject literal </script or <!-- breakout sequences in JSON-LD fix-kit content."""
    if not text:
        return
    is_dot_jsonld = bool(filename and filename.lower().endswith(".jsonld"))
    has_script_wrapper = bool(_LD_JSON_SCRIPT_OPEN_RE.search(text))

    if is_dot_jsonld or not has_script_wrapper:
        if re.search(r"</script", text, re.IGNORECASE):
            errors.append(
                f"Fix-kit JSON-LD '{item_name}' contains unsafe literal '</script' breakout sequence."
            )
        if "<!--" in text:
            errors.append(
                f"Fix-kit JSON-LD '{item_name}' contains unsafe literal '<!--' HTML comment sequence."
            )
        return

    found_script_breakout = False
    found_html_comment = False
    blocks = list(_LD_JSON_BLOCK_RE.finditer(text))
    if not blocks:
        open_match = _LD_JSON_SCRIPT_OPEN_RE.search(text)
        tail = text[open_match.end() :] if open_match else text
        if re.search(r"</script", tail, re.IGNORECASE):
            found_script_breakout = True
        if "<!--" in tail:
            found_html_comment = True
    else:
        for idx, match in enumerate(blocks):
            body = match.group(1)
            if re.search(r"</script", body, re.IGNORECASE):
                found_script_breakout = True
            if "<!--" in body:
                found_html_comment = True
            try:
                json.loads(body)
            except ValueError:
                next_start = blocks[idx + 1].start() if idx + 1 < len(blocks) else len(text)
                between = text[match.end() : next_start]
                if _LD_JSON_BREAKOUT_TAIL_RE.search(between):
                    found_script_breakout = True
                else:
                    errors.append(
                        f"Fix-kit JSON-LD '{item_name}' contains invalid JSON inside "
                        "<script type=\"application/ld+json\"> (possible '</script' breakout)."
                    )

    if found_script_breakout:
        errors.append(
            f"Fix-kit JSON-LD '{item_name}' contains unsafe literal '</script' breakout sequence."
        )
    if found_html_comment:
        errors.append(
            f"Fix-kit JSON-LD '{item_name}' contains unsafe literal '<!--' HTML comment sequence."
        )


def _is_unsafe_csv_formula_cell(cell: str) -> bool:
    """Return True when a CSV cell carries an Excel/Calc formula or DDE trigger."""
    if not cell:
        return False
    candidate = cell.lstrip(" \t\r\n")
    if not candidate:
        return False
    lead = candidate[0]
    if lead == "=":
        return True
    rest = candidate[1:]
    if lead in ("+", "-"):
        return bool(_CSV_SIGN_FORMULA_RE.match(rest) or _CSV_DDE_PIPE_BANG_RE.search(rest))
    if lead == "@":
        return bool(_CSV_AT_FORMULA_RE.match(rest) or _CSV_DDE_PIPE_BANG_RE.search(rest))
    return False


def _check_csv_formula_security(item_name: str, text: str, errors: list[str]) -> None:
    """Reject unescaped spreadsheet formula or DDE triggers inside CSV fix-kit files."""
    if not text:
        return
    if "\x00" in text:
        errors.append(
            f"Fix-kit CSV '{item_name}' contains a NUL byte and failed formula-safety verification."
        )
        return
    try:
        rows = list(csv.reader(io.StringIO(text, newline="")))
    except csv.Error as exc:
        errors.append(
            f"Fix-kit CSV '{item_name}' could not be parsed cleanly ({exc}) and failed formula-safety verification."
        )
        return
    for r_idx, row in enumerate(rows, 1):
        for c_idx, cell in enumerate(row, 1):
            if _is_unsafe_csv_formula_cell(cell):
                lead = cell.lstrip(" \t\r\n")[:1] or cell[:1]
                errors.append(
                    f"Fix-kit CSV '{item_name}' row {r_idx} col {c_idx} starts with unsafe "
                    f"spreadsheet formula prefix {lead!r}."
                )
                return


def _collect_fix_entries_from_container(
    container: Any,
    prefix: str,
    items: list[tuple[str, dict[str, Any]]],
) -> None:
    """Collect dict and bare-string fix entries from list or dict containers."""
    if isinstance(container, list):
        for idx, entry in enumerate(container):
            if isinstance(entry, dict):
                items.append((f"{prefix}[{idx}]", entry))
            elif isinstance(entry, str) and entry.strip():
                items.append((f"{prefix}[{idx}]", {"title": f"{prefix}[{idx}]", "content": entry}))
    elif isinstance(container, dict):
        for list_key in FIX_KIT_LIST_KEYS:
            raw_list = container.get(list_key)
            if isinstance(raw_list, list):
                for idx, entry in enumerate(raw_list):
                    if isinstance(entry, dict):
                        items.append((f"{prefix}.{list_key}[{idx}]", entry))
                    elif isinstance(entry, str) and entry.strip():
                        items.append(
                            (
                                f"{prefix}.{list_key}[{idx}]",
                                {"title": f"{prefix}.{list_key}[{idx}]", "content": entry},
                            )
                        )


def _check_fix_kit_placeholders(
    data: dict[str, Any],
    output_dir: Optional[Union[str, Path]],
    errors: list[str],
) -> None:
    """Fail if any fix item has unsafe paths, JSON-LD/CSV injection, or unflagged placeholders."""
    items: list[tuple[str, dict[str, Any]]] = []

    _collect_fix_entries_from_container(data.get("fix_kit"), "fix_kit", items)
    _collect_fix_entries_from_container(data.get("fix_blocks"), "fix_blocks", items)

    categories = data.get("categories")
    if isinstance(categories, list):
        for c_idx, cat in enumerate(categories):
            if not isinstance(cat, dict):
                continue
            findings = cat.get("findings")
            if not isinstance(findings, list):
                continue
            for f_idx, finding in enumerate(findings):
                if not isinstance(finding, dict):
                    continue
                code_fix = finding.get("code_fix")
                if code_fix is None:
                    continue
                loc = f"categories[{c_idx}].findings[{f_idx}].code_fix"
                if isinstance(code_fix, str) and code_fix.strip():
                    items.append(
                        (
                            loc,
                            {
                                "title": finding.get("title") or loc,
                                "content": code_fix,
                                "ready_to_paste": finding.get("ready_to_paste"),
                                "has_placeholders": finding.get("has_placeholders"),
                            },
                        )
                    )
                elif isinstance(code_fix, dict):
                    merged = dict(code_fix)
                    if "ready_to_paste" not in merged and "ready_to_paste" in finding:
                        merged["ready_to_paste"] = finding.get("ready_to_paste")
                    if "has_placeholders" not in merged and "has_placeholders" in finding:
                        merged["has_placeholders"] = finding.get("has_placeholders")
                    items.append((loc, merged))
                elif isinstance(code_fix, list):
                    for cf_idx, entry in enumerate(code_fix):
                        entry_loc = f"{loc}[{cf_idx}]"
                        if isinstance(entry, str) and entry.strip():
                            items.append(
                                (
                                    entry_loc,
                                    {
                                        "title": finding.get("title") or entry_loc,
                                        "content": entry,
                                        "ready_to_paste": finding.get("ready_to_paste"),
                                        "has_placeholders": finding.get("has_placeholders"),
                                    },
                                )
                            )
                        elif isinstance(entry, dict):
                            merged = dict(entry)
                            if "ready_to_paste" not in merged and "ready_to_paste" in finding:
                                merged["ready_to_paste"] = finding.get("ready_to_paste")
                            if "has_placeholders" not in merged and "has_placeholders" in finding:
                                merged["has_placeholders"] = finding.get("has_placeholders")
                            items.append((entry_loc, merged))

    for label, item in items:
        filename = _extract_fix_path(item)
        file_text: Optional[str] = None
        if filename is not None:
            path_err = _validate_fix_filename(filename)
            if path_err is not None:
                errors.append(f"{label}: {path_err}")
                continue
            if output_dir is not None:
                file_text, read_err = _safe_read_fix_file(output_dir, filename)
                if read_err is not None:
                    errors.append(f"{label}: {read_err}")
                    continue

        texts_to_scan: list[str] = []
        for key in ("content", "code", "snippet", "code_fix", "text"):
            val = item.get(key)
            if isinstance(val, str) and val:
                texts_to_scan.append(val)

        if file_text:
            texts_to_scan.append(file_text)

        combined = "\n".join(texts_to_scan)
        item_name = str(filename or item.get("title") or label)

        # Security gates always run even if ready_to_paste=False or has_placeholders=True.
        if combined:
            if _is_jsonld_fix_item(item, filename, combined):
                _check_jsonld_security(item_name, combined, filename, errors)
            if _is_csv_fix_item(item, filename):
                _check_csv_formula_security(item_name, combined, errors)

        if item.get("ready_to_paste") is False:
            continue
        if item.get("has_placeholders") is True:
            continue

        markers = _find_placeholder_markers(combined)
        if markers:
            errors.append(
                f"Fix-kit item '{item_name}' is publishable without "
                f"has_placeholders=true, but contains placeholder marker(s): {', '.join(markers)}."
            )


def _has_api_error(node: Any) -> bool:
    if not isinstance(node, dict):
        return False
    if node.get("error"):
        return True
    for value in node.values():
        if isinstance(value, dict) and value.get("error"):
            return True
    return False


def _is_full_audit_envelope(data: dict[str, Any]) -> bool:
    """Heuristic distinguishing a full v2 audit envelope from a legacy minimal payload."""
    envelope_markers = {"meta", "categories", "audit_version", "crawl", "pages", "fix_kit"}
    if any(key in data for key in envelope_markers):
        return True
    return len(data) >= 4


def _check_tiered_warnings(
    data: dict[str, Any],
    *,
    strict: bool,
    warnings: list[str],
) -> None:
    """Check v2 completeness and upstream API limitations disclosure."""
    if strict or _is_full_audit_envelope(data):
        missing = [section for section in V2_SECTIONS if section not in data]
        if missing:
            warnings.append(
                f"Missing v2 audit section(s): {', '.join(missing)}."
            )

    api_errors = [
        name for name in ("psi", "gsc", "inspection", "crux", "ga4") if _has_api_error(data.get(name))
    ]
    if api_errors:
        limitations = data.get("limitations")
        has_limitations = bool(limitations) and (
            not isinstance(limitations, (list, dict, str)) or len(limitations) > 0
        )
        if not has_limitations:
            warnings.append(
                f"Upstream API error(s) present in {', '.join(api_errors)} "
                "but 'limitations' section is missing or empty."
            )


def validate_audit_data(
    data: Any,
    *,
    strict: bool = False,
    output_dir: Optional[Union[str, Path]] = None,
) -> dict[str, Any]:
    """Validate audit-data.json and return status, errors, warnings, and checks_run.

    Returns:
        {"status": "PASS"|"WARN"|"FAIL", "errors": [...], "warnings": [...], "checks_run": int}
    """
    errors: list[str] = []
    warnings: list[str] = []
    checks_run = 0

    # Check 1: top-level type
    checks_run += 1
    if not isinstance(data, dict):
        errors.append(
            f"Top-level audit data must be a JSON object (dict), got {type(data).__name__}."
        )
        return {
            "status": "FAIL",
            "errors": errors,
            "warnings": warnings,
            "checks_run": checks_run,
        }

    # Check 2: weighted score arithmetic
    checks_run += 1
    _check_weighted_scores(data, errors)

    # Check 3: no fake precision on unmeasured keywords
    checks_run += 1
    _check_keyword_precision(data, errors, warnings)

    # Check 4: no fake Google PAA labels
    checks_run += 1
    _check_paa_labels(data, errors)

    # Check 5: no unmeasured numeric AI platform scores
    checks_run += 1
    _check_assistant_visibility(data, errors)

    # Check 6: fix-kit placeholder honesty gate
    checks_run += 1
    _check_fix_kit_placeholders(data, output_dir, errors)

    # Check 7: tiered v2 completeness and API limitation warnings
    checks_run += 1
    _check_tiered_warnings(data, strict=strict, warnings=warnings)

    if strict and warnings:
        errors.extend(warnings)
        warnings = []

    status = "FAIL" if errors else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "errors": errors,
        "warnings": warnings,
        "checks_run": checks_run,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Tiered fail-closed Level 1 honesty and integrity validator for audit-data.json"
    )
    parser.add_argument("audit_file", help="Path to audit-data.json (or '-' for stdin)")
    parser.add_argument(
        "--output-dir",
        help="Optional audit output directory containing fixes/ for fix-kit placeholder scanning",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Promote v2 completeness and metadata warnings to hard errors",
    )
    parser.add_argument(
        "--json",
        "-j",
        action="store_true",
        help="Output validation result as JSON",
    )

    args = parser.parse_args()

    try:
        if args.audit_file == "-":
            data = json.load(sys.stdin)
        else:
            with open(os.path.realpath(args.audit_file), "r", encoding="utf-8") as fh:
                data = json.load(fh)
    except (OSError, ValueError, RecursionError) as exc:
        err_result = {
            "status": "FAIL",
            "errors": [f"Failed to load audit JSON: {exc}"],
            "warnings": [],
            "checks_run": 0,
        }
        if args.json:
            print(json.dumps(err_result, indent=2))
        else:
            print(f"Validation: FAIL\n  [ERROR] {err_result['errors'][0]}", file=sys.stderr)
        return 1

    result = validate_audit_data(data, strict=args.strict, output_dir=args.output_dir)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Validation: {result['status']} ({result['checks_run']} checks run)")
        for err in result["errors"]:
            print(f"  [ERROR] {err}")
        for warn in result["warnings"]:
            print(f"  [WARN]  {warn}")

    return 1 if result["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
