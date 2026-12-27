#!/usr/bin/env python3
"""Compute the SEO Health Score from category scores and the documented weights.

A category that was not measured has the score ``null``, never 0. The score is
then computed over the measured weights only and labelled partial, with the
share of the weight that was measured. There is no minimum coverage: a low
coverage is stated, not hidden.

Usage:
    python audit_score.py audit-data.json --json
    python audit_score.py audit-data.json --write --json

The input is ``audit-data.json``, or any JSON object with a ``categories`` list
of ``{"name", "score"}``. For the seven documented categories the weights come
from this file, and a documented category missing from the list counts as not
measured. A list with any other category name must carry its own weights.

``--write`` stores the weights, the missing categories (score ``null``) and
these ``summary`` keys in the file: ``health_score``, ``score_status``
(``complete``, ``partial`` or ``not_scored``), ``score_coverage_pct``,
``score_label`` and ``unmeasured_categories``.

Exit codes: 0 scored (partial and not scored included), 1 the input is unusable.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import tempfile
from typing import Any, Optional

if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import output_file  # noqa: E402

# The table in skills/seo-audit/SKILL.md, "Scoring Weights". Tests keep both equal.
DOCUMENTED_WEIGHTS: dict[str, float] = {
    "Technical SEO": 22.0,
    "Content Quality": 23.0,
    "On-Page SEO": 20.0,
    "Schema / Structured Data": 10.0,
    "Performance (CWV)": 10.0,
    "AI Search Readiness": 10.0,
    "Images": 5.0,
}
_ALIASES = {
    "schema & structured data": "Schema / Structured Data",
    "schema": "Schema / Structured Data",
    "structured data": "Schema / Structured Data",
    "performance": "Performance (CWV)",
    "core web vitals": "Performance (CWV)",
}
_CANONICAL = {name.lower(): name for name in DOCUMENTED_WEIGHTS} | _ALIASES

STATUS_COMPLETE = "complete"
STATUS_PARTIAL = "partial"
STATUS_NOT_SCORED = "not_scored"

_UNMEASURED_STATES = frozenset(
    {"unmeasured", "not measured", "not scored", "not checked", "not assessed", "unverified", "unavailable", "skipped"}
)
_UNMEASURED_TEXT_RE = re.compile(
    r"\b(?:unmeasured|unverified|unavailable|not (?:be )?(?:measured|scored|checked|assessed|verified|available|tested)"
    r"|no data|quota exceeded)\b",
    re.IGNORECASE,
)
_PERFORMANCE_SOURCE_RE = re.compile(r"\b(?:page\s?speed|psi|lighthouse|crux|core web vitals)\b", re.IGNORECASE)
_PERCENT_RE = re.compile(r"^\s*\d+(?:\.\d+)?\s*%\s*$")


class ScoreError(ValueError):
    """The category list cannot be scored."""


def canonical_name(name: Any) -> Optional[str]:
    """The documented category a name stands for, or None."""
    return _CANONICAL.get(" ".join(str(name or "").lower().split()))


def _number(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _weight(value: Any) -> tuple[Optional[float], bool]:
    """(weight, written as a percentage string)."""
    if isinstance(value, str) and _PERCENT_RE.match(value):
        return float(value.strip().rstrip("%")), True
    return _number(value), False


def says_unmeasured(category: dict) -> bool:
    """True when the category itself is marked as not measured, whatever its score says."""
    if category.get("measured") is False:
        return True
    state = category.get("status")
    return isinstance(state, str) and state.strip().lower().replace("_", " ") in _UNMEASURED_STATES


def _respread_from(names: list[str], weights: list[float]) -> list[str]:
    """Documented categories left out of a list whose weights were re-spread to 100.

    Audits written before v4 dropped an unmeasured category and scaled the other
    weights up. The list then looks complete, so the gap is read back from the
    weights. Many of those files hold whole numbers, so half a point of rounding is allowed.
    """
    known = [canonical_name(n) for n in names]
    if None in known or len(set(known)) != len(known):
        return []
    missing = [n for n in DOCUMENTED_WEIGHTS if n not in known]
    if not missing:
        return []
    kept = sum(DOCUMENTED_WEIGHTS[n] for n in known)
    if all(abs(w - DOCUMENTED_WEIGHTS[n] * 100.0 / kept) <= 0.51 for n, w in zip(known, weights)):
        return missing
    return []


def coverage_label(status: str, coverage_pct: float) -> str:
    if status == STATUS_COMPLETE:
        return "complete"
    if status == STATUS_NOT_SCORED:
        return "not scored, no category was measured"
    return f"partial, {coverage_pct:g}% of the weight measured"


def compute_score(categories: Any) -> dict[str, Any]:
    """Score weighted categories. ``None`` scores are left out, never read as 0.

    Raises ScoreError when a weight or score is missing or malformed.
    """
    if not isinstance(categories, list) or not categories:
        raise ScoreError("categories must be a non-empty list")
    names: list[str] = []
    scores: list[Optional[float]] = []
    weights: list[float] = []
    percent = False
    for idx, cat in enumerate(categories):
        if not isinstance(cat, dict):
            raise ScoreError(f"categories[{idx}] must be an object")
        name = str(cat.get("name") or f"index {idx}")
        weight, is_percent = _weight(cat.get("weight"))
        if weight is None or weight < 0:
            raise ScoreError(f"Category '{name}' has no usable weight: {cat.get('weight')!r}")
        raw = cat.get("score")
        score = _number(raw)
        if raw is not None and (score is None or not 0.0 <= score <= 100.0):
            raise ScoreError(f"Category '{name}' score={raw!r} must be a number from 0 to 100, or null when not measured")
        if score is not None and says_unmeasured(cat):
            raise ScoreError(f"Category '{name}' is marked as not measured but has score={raw!r}; set the score to null")
        names.append(name)
        scores.append(score)
        weights.append(weight)
        percent = percent or is_percent

    divisor = 100.0 if percent or sum(weights) > 2.0 else 1.0
    shares = [w / divisor for w in weights]
    total = sum(shares)
    if abs(total - 1.0) > 0.02:
        raise ScoreError(f"Category weights sum to {sum(weights):.4g}, expected {'100' if divisor == 100.0 else '1.0'}")

    unmeasured = [n for n, s in zip(names, scores) if s is None]
    measured = [(w, s) for w, s in zip(shares, scores) if s is not None]
    measured_share = sum(w for w, _ in measured)
    coverage = measured_share / total
    if not unmeasured:
        exact: Optional[float] = sum(w * s for w, s in measured) / total
        unmeasured = _respread_from(names, [w * 100.0 for w in shares])
        if unmeasured:
            coverage = 1.0 - sum(DOCUMENTED_WEIGHTS[n] for n in unmeasured) / 100.0
        status = STATUS_PARTIAL if unmeasured else STATUS_COMPLETE
    elif measured_share > 0:
        exact = sum(w * s for w, s in measured) / measured_share
        status = STATUS_PARTIAL
    else:
        exact, status = None, STATUS_NOT_SCORED
    coverage_pct = 100.0 if status == STATUS_COMPLETE else round(coverage * 100.0, 1)
    return {
        "health_score": None if exact is None else round(exact),
        "exact_score": None if exact is None else round(exact, 2),
        "score_status": status,
        "score_coverage_pct": coverage_pct,
        "score_label": coverage_label(status, coverage_pct),
        "unmeasured_categories": unmeasured,
    }


def _entry_text(entry: Any) -> str:
    if isinstance(entry, dict):
        return " ".join(str(v) for v in entry.values() if isinstance(v, (str, int, float)))
    return str(entry or "")


def _entries(value: Any) -> list[str]:
    items = value if isinstance(value, list) else ([value] if value else [])
    return [_entry_text(item) for item in items]


def _psi_failed(psi: Any) -> bool:
    """True when PageSpeed gave an error instead of data, for every device it was asked for."""
    if not isinstance(psi, dict):
        return False
    devices = [psi[k] for k in ("mobile", "desktop") if isinstance(psi.get(k), dict)]
    return bool(psi.get("error")) or (bool(devices) and all(d.get("error") for d in devices))


def find_unmeasured_numbers(data: dict[str, Any]) -> list[str]:
    """Errors for numbers that stand in for a category the data says was not measured."""
    categories = data.get("categories")
    if not isinstance(categories, list):
        return []
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    unavailable = _entries(meta.get("unavailable"))
    limitations = _entries(data.get("limitations")) + _entries(meta.get("limitations"))
    psi = data.get("psi")
    psi_failed = _psi_failed(psi)
    has_lab_data = isinstance(psi, dict) and bool(psi) and not psi_failed
    crux = data.get("crux")
    has_field_data = isinstance(crux, dict) and bool(crux.get("metrics"))

    errors: list[str] = []
    for cat in categories:
        if not isinstance(cat, dict) or _number(cat.get("score")) is None:
            continue
        name = str(cat.get("name") or "")
        canonical = canonical_name(name)
        reason = None
        if says_unmeasured(cat):
            reason = "the category is marked as not measured"
        elif cat["score"] == 0:
            spellings = {name.lower()} | {alias for alias, target in _CANONICAL.items() if target == canonical}
            spellings.discard("")
            findings = cat.get("findings")
            has_findings = isinstance(findings, list) and bool(findings)
            named = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(spellings))) + r")(?!\w)", re.IGNORECASE) if spellings else None
            if any(" ".join(e.lower().split()) in spellings for e in unavailable):
                reason = "meta.unavailable lists the category"
            elif not has_findings:
                notes = [str(cat.get(k)) for k in ("note", "notes", "reason") if cat.get(k)]
                if any(_UNMEASURED_TEXT_RE.search(n) for n in notes):
                    reason = "its own note says it was not measured"
                elif named and any(named.search(e) and _UNMEASURED_TEXT_RE.search(e) for e in limitations + unavailable):
                    reason = "the limitations say it was not measured"
                elif canonical == "Performance (CWV)" and not has_lab_data and any(
                    _PERFORMANCE_SOURCE_RE.search(e) for e in unavailable
                ):
                    reason = "meta.unavailable lists its data source and it has no finding"
                elif canonical == "Performance (CWV)" and psi_failed and not has_field_data:
                    reason = "psi holds an error instead of data and it has no finding"
        if reason:
            errors.append(
                f"Category '{name}' has score={cat['score']!r}, but {reason}. "
                "Use null for a category that was not measured."
            )
    return errors


def apply_score(data: Any) -> dict[str, Any]:
    """Fill weights and missing documented categories in ``data``, then store the score in ``summary``."""
    if not isinstance(data, dict):
        raise ScoreError("the input must be a JSON object with a categories list")
    categories = data.get("categories")
    if not isinstance(categories, list) or not categories or not all(isinstance(c, dict) for c in categories):
        raise ScoreError("categories must be a non-empty list of objects")
    known = [canonical_name(c.get("name")) for c in categories]
    known_only = [name for name in known if name is not None]
    if len(set(known_only)) != len(known_only):
        raise ScoreError("a documented category appears twice")
    if None not in known:
        for cat, name in zip(categories, known):
            cat["weight"] = DOCUMENTED_WEIGHTS[name]
        for name, weight in DOCUMENTED_WEIGHTS.items():
            if name not in known:
                categories.append({"name": name, "score": None, "weight": weight, "what_works": [], "findings": []})
    for cat in categories:
        cat.setdefault("score", None)
    errors = find_unmeasured_numbers(data)
    if errors:
        raise ScoreError(" ".join(errors))
    result = compute_score(categories)
    summary = data.setdefault("summary", {})
    if not isinstance(summary, dict):
        raise ScoreError("summary must be an object")
    summary.update({k: v for k, v in result.items() if k != "exact_score"})
    return result


def _write_json(path: str, data: Any) -> None:
    """Replace the file in one step, so a failed write never leaves half a file."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".audit-score-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        if os.path.exists(path):
            os.chmod(tmp, os.stat(path).st_mode & 0o777)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Compute the SEO Health Score over the measured categories")
    parser.add_argument("audit_file", help="Path to audit-data.json")
    parser.add_argument("--write", action="store_true", help="Store the score, weights and coverage in the file")
    parser.add_argument("--json", "-j", action="store_true", help="Output the result as JSON")
    args = parser.parse_args(argv)
    if args.write:
        args.audit_file = str(output_file.target_or_error(parser, args.audit_file, output_file.DATA, overwrite=True))
    try:
        with open(args.audit_file, encoding="utf-8-sig") as fh:
            data = json.load(fh)
        result = apply_score(data)
        if args.write:
            _write_json(args.audit_file, data)
    except (OSError, ValueError, RecursionError) as exc:
        if args.json:
            print(json.dumps({"error": str(exc)}, indent=2))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        score = "not scored" if result["health_score"] is None else f"{result['health_score']}/100"
        print(f"SEO Health Score: {score} ({result['score_label']})")
        if result["unmeasured_categories"]:
            print(f"Not measured: {', '.join(result['unmeasured_categories'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
