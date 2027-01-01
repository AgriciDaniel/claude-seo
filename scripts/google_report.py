#!/usr/bin/env python3
"""
Google SEO Report Generator - Professional PDF/HTML reports from API data.

Consumes JSON output from seo-google scripts and generates formatted reports
with charts, analytics, and actionable recommendations.

Usage:
    python google_report.py --type cwv-audit --data cwv-data.json --domain example.com
    python google_report.py --type gsc-performance --data gsc-data.json --domain example.com
    python google_report.py --type indexation --data inspect-data.json --domain example.com
    python google_report.py --type full --data full-data.json --domain example.com
    cat data.json | python google_report.py --type cwv-audit --domain example.com
"""

import argparse
import base64
import contextlib
import hashlib
import json
import math
import os
import re
import sys
import warnings
from datetime import datetime
from functools import lru_cache
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit
from urllib.request import url2pathname

_DEFAULT_FIX_KIT_LIST_KEYS = ("files", "fix_blocks", "items", "fixes", "blocks", "rows")
_DEFAULT_FIX_KIT_PATH_KEYS = ("filename", "path", "file", "file_path")

try:
    import validate_audit_data as _validate_audit_mod
except ImportError:
    try:
        from scripts import validate_audit_data as _validate_audit_mod
    except ImportError:
        _scripts_dir = os.path.dirname(os.path.abspath(__file__))
        if _scripts_dir not in sys.path:
            sys.path.insert(0, _scripts_dir)
        try:
            import validate_audit_data as _validate_audit_mod
        except ImportError:
            _validate_audit_mod = None

if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import output_file  # noqa: E402

validate_audit_data = getattr(_validate_audit_mod, "validate_audit_data", None)
_audit_score = getattr(_validate_audit_mod, "audit_score", None)
_is_live_assistant_visibility_source = getattr(
    _validate_audit_mod, "is_live_assistant_visibility_source", None
)
_measured_ranking = getattr(_validate_audit_mod, "measured_ranking", None)
FIX_KIT_LIST_KEYS = tuple(
    getattr(_validate_audit_mod, "FIX_KIT_LIST_KEYS", _DEFAULT_FIX_KIT_LIST_KEYS)
)
FIX_KIT_PATH_KEYS = tuple(
    getattr(_validate_audit_mod, "FIX_KIT_PATH_KEYS", _DEFAULT_FIX_KIT_PATH_KEYS)
)


@lru_cache(maxsize=1)
def _chart_dependencies():
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.patches as mpatches
        import matplotlib.pyplot as plt
        import numpy as np
        _setup_matplotlib(plt)
        error = None
    except (ImportError, OSError, RuntimeError) as exc:
        matplotlib = plt = mpatches = np = None
        error = exc
    return {"matplotlib": matplotlib, "plt": plt, "mpatches": mpatches,
            "np": np, "_CHART_IMPORT_ERROR": error}


@lru_cache(maxsize=1)
def _pdf_dependencies():
    # WeasyPrint may print a native-library diagnostic before raising.
    # Keep CLI JSON clean, including on releases without the fetcher classes.
    URLFetcher = URLFetcherResponse = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from weasyprint import HTML
            try:
                from weasyprint.urls import URLFetcher, URLFetcherResponse
            except (ImportError, OSError):
                URLFetcher = URLFetcherResponse = None
        error = None
    except (ImportError, OSError) as exc:
        HTML = None
        error = exc
    return {"HTML": HTML, "URLFetcher": URLFetcher, "URLFetcherResponse": URLFetcherResponse,
            "_PDF_IMPORT_ERROR": error}


_groups = {
    **dict.fromkeys(("matplotlib", "plt", "mpatches", "np", "_CHART_IMPORT_ERROR"), _chart_dependencies),
    **dict.fromkeys(("HTML", "URLFetcher", "URLFetcherResponse", "_PDF_IMPORT_ERROR"), _pdf_dependencies),
}


def __getattr__(name):
    if name not in _groups:
        raise AttributeError(name)
    return _groups[name]()[name]


def _dep(name):
    """Internal lookups must respect explicit overrides, including None."""
    if name in globals():
        return globals()[name]
    return __getattr__(name)


# ─── Brand Colors ────────────────────────────────────────────────────────────

BRAND = {
    "primary": "#1e3a5f",     # Navy (headers, borders)
    "secondary": "#4a5568",    # Warm gray
    "accent": "#b8860b",       # Dark gold
    "success": "#2d6a4f",      # Forest green (pass/good)
    "warning": "#d4740e",      # Warm amber (warnings)
    "danger": "#c53030",       # Deep red (fail/critical)
    "dark": "#1a1a2e",         # Dark navy
    "light_bg": "#faf9f7",     # Warm cream
    "grid": "#d6d3cc",         # Warm border
    "muted": "#6b7280",        # Muted text
}

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _sanitize_hex_color(value, default: str = "#1e3a5f") -> str:
    """Return a validated #RRGGBB hex color string, or default if invalid."""
    if value is None:
        return default
    cleaned = str(value).strip()
    if _HEX_COLOR_RE.match(cleaned):
        return cleaned
    return default


def _contrast_text_color(hex_color: str) -> str:
    """Return '#ffffff' or '#111827' based on WCAG relative luminance contrast."""
    clean = _sanitize_hex_color(hex_color, default=BRAND["primary"])
    r = int(clean[1:3], 16) / 255.0
    g = int(clean[3:5], 16) / 255.0
    b = int(clean[5:7], 16) / 255.0

    def _linear(ch: float) -> float:
        return ch / 12.92 if ch <= 0.03928 else ((ch + 0.055) / 1.055) ** 2.4

    lum = 0.2126 * _linear(r) + 0.7152 * _linear(g) + 0.0722 * _linear(b)
    white_contrast = 1.05 / (lum + 0.05)
    dark_contrast = (lum + 0.05) / 0.058
    return "#ffffff" if white_contrast >= dark_contrast else "#111827"


def _truncate_text(text: str, limit: int) -> str:
    """Clamp text cleanly to at most limit characters on a word boundary."""
    cleaned = " ".join(str(text or "").split()).strip()
    if len(cleaned) <= limit:
        return cleaned
    if limit <= 3:
        return cleaned[:limit]
    cut = cleaned[: limit - 3]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-") + "..."


def _truncate_sentence(text: str, limit: int = 260) -> str:
    """Clamp prose cleanly at the last complete sentence or clause boundary within limit."""
    cleaned = " ".join(str(text or "").split()).strip()
    if len(cleaned) <= limit:
        return cleaned
    window = cleaned[:limit]
    min_sentence = int(limit * 0.45)
    best_sent = -1
    for match in re.finditer(r"[.!?](?:\s|$)", window):
        end_idx = match.start() + 1
        if end_idx >= min_sentence:
            best_sent = end_idx
    if best_sent != -1:
        return window[:best_sent].strip()
    clause_window = cleaned[: max(0, limit - 3)]
    min_clause = int(limit * 0.55)
    best_clause = -1
    for match in re.finditer(r"[;,](?:\s|$)", clause_window):
        if match.start() >= min_clause:
            best_clause = match.start()
    if best_clause != -1:
        return clause_window[:best_clause].rstrip(" ,;:-") + "..."
    return _truncate_text(cleaned, limit)


def _format_audit_date_label(raw_date) -> str:
    """Format an ISO audit date string as 'Month DD, YYYY', or return stripped text."""
    if not raw_date:
        return ""
    text = str(raw_date).strip()
    if not text:
        return ""
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text[:19], fmt).strftime("%B %d, %Y")
        except ValueError:
            continue
    return text


def _as_dict(val) -> dict:
    """Return val if it is a dict, otherwise an empty dict."""
    return val if isinstance(val, dict) else {}


def _as_list(val) -> list:
    """Return val if it is a list, otherwise an empty list."""
    return val if isinstance(val, list) else []


def _to_number(val, default=None):
    """Coerce a numeric value or numeric string to a finite float, or default."""
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, (int, float)):
        try:
            num = float(val)
        except (OverflowError, ValueError):
            return default
        if num != num or abs(num) == float("inf"):
            return default
        return num
    if isinstance(val, str):
        cleaned = val.strip().rstrip("%").replace(",", "")
        if not cleaned:
            return default
        try:
            num = float(cleaned)
        except ValueError:
            return default
        if num != num or abs(num) == float("inf"):
            return default
        return num
    return default


def _gsc_row_query(row, key_index: int = 0) -> str:
    """The query of a GSC row dict, or its key at ``key_index`` (the page of a page row)."""
    row = _as_dict(row)
    q = row.get("query")
    if q is not None and str(q) != "":
        return str(q)
    keys = _as_list(row.get("keys"))
    if key_index < len(keys) and keys[key_index] is not None and str(keys[key_index]) != "":
        return str(keys[key_index])
    for name, value in row.items():
        if name in _GSC_ROW_NOUNS and value is not None and str(value):
            return str(value)
    return "?"


def _gsc_clicks(totals):
    clicks = _to_number(totals.get("clicks"))
    return f"{round(clicks):,}" if clicks is not None else "N/A"


def _gsc_ctr(gsc, row):
    """Raw API CTR is a fraction. Script exports use percentage points."""
    ctr = row.get("ctr")
    if not isinstance(ctr, (int, float)) or isinstance(ctr, bool) or not _xlsx_number_ok(ctr):
        return str(ctr) if ctr is not None else ""
    normalized = "row_count" in gsc or any(name in row for name in _GSC_ROW_NOUNS)
    return f"{ctr:.2f}%" if normalized else f"{ctr:.2%}"


# Search Console dimension -> (one, many) as a reader would name the rows.
_GSC_ROW_NOUNS = {
    "query": ("query", "queries"),
    "page": ("page", "pages"),
    "country": ("country", "countries"),
    "device": ("device", "devices"),
    "date": ("date", "dates"),
    "hour": ("hour", "hours"),
    "searchAppearance": ("search appearance", "search appearances"),
}


def _gsc_dimensions(gsc: dict) -> list[str]:
    """The dimensions of the exported rows, in order, read from the row keys."""
    for row in _as_list(_as_dict(gsc).get("rows")):
        if isinstance(row, dict):
            return [name for name in row if name in _GSC_ROW_NOUNS]
    return []


def _gsc_row_nouns(gsc: dict) -> tuple[str, str, str]:
    """(one, many, counted) for the rows of a Search Console export.

    ``one`` and ``many`` name what the first column shows. ``counted`` is what
    ``row_count`` counts: with two dimensions a row is a combination, so it is
    "rows" and not "queries". Exports that do not name their dimensions held
    queries, except where Google returns none.
    """
    gsc = _as_dict(gsc)
    dims = _gsc_dimensions(gsc)
    if dims:
        one, many = _GSC_ROW_NOUNS["query" if "query" in dims else dims[0]]
    elif gsc.get("scope") == "generativeAi" or gsc.get("search_type") in ("discover", "googleNews"):
        one, many = "row", "rows"
    else:
        one, many = _GSC_ROW_NOUNS["query"]
    return one, many, "rows" if len(dims) > 1 else many


def _gsc_ai_suffix(gsc: dict) -> str:
    """Marks a total that counts generative AI features only."""
    return " (Generative AI)" if _as_dict(gsc).get("scope") == "generativeAi" else ""


def _mobile_pagespeed(data):
    """Accept a strategy result, native PSI output, or a combined-report input."""
    for _ in range(2):
        if not isinstance(data, dict):
            return {}
        if "psi" not in data:
            break
        data = data["psi"]
    if not isinstance(data, dict):
        return {}
    mobile = data.get("mobile", data)
    return mobile if isinstance(mobile, dict) else {}


def _lighthouse_scores(mobile):
    """Convert unmarked legacy fractions to points without changing native scores."""
    scores = _as_dict(mobile.get("lighthouse_scores"))
    native_scores = mobile.get("strategy") in ("mobile", "desktop")
    if native_scores:
        return scores
    result = {}
    for name, value in scores.items():
        number = _to_number(value)
        result[name] = round(number * 100) if number is not None and 0 <= number <= 1 else value
    return result


def _crux_values(metric):
    return (metric.get("p75", metric.get("percentile_p75")),
            metric.get("rating", metric.get("category")))


def _score_color(score):
    """Return brand color based on Lighthouse-style score thresholds."""
    num = _to_number(score)
    if num is None:
        return BRAND["muted"]
    if num >= 90:
        return BRAND["success"]
    elif num >= 50:
        return BRAND["warning"]
    return BRAND["danger"]


def _audit_score_color(score):
    """Return brand color for 0-100 audit category scores (80+/50+/<50)."""
    num = _to_number(score)
    if num is None:
        return BRAND["muted"]
    if num >= 80:
        return BRAND["success"]
    elif num >= 50:
        return BRAND["warning"]
    return BRAND["danger"]


def _rating_color(rating):
    """Return brand color based on CrUX rating strings."""
    r = str(rating).lower().replace("-", "_").replace(" ", "_")
    if r in ("good", "pass", "fast"):
        return BRAND["success"]
    elif r in ("needs_improvement", "needs-improvement", "average", "warn"):
        return BRAND["warning"]
    return BRAND["danger"]


def _score_class(score):
    """Return CSS class for TOC score badges."""
    num = _to_number(score)
    if num is None:
        return "score-warn"
    if num >= 80:
        return "score-good"
    elif num >= 50:
        return "score-warn"
    return "score-bad"


def _rating_css_class(rating):
    """Return CSS status class from a rating string."""
    r = str(rating).lower()
    if "good" in r or "pass" in r:
        return "status-pass"
    elif "poor" in r or "fail" in r:
        return "status-fail"
    return "status-warn"


def _severity_box_class(severity) -> str:
    """Map a finding severity string to an .action-item box class."""
    s = str(severity or "").strip().lower()
    if s in ("critical", "blocker", "p0"):
        return "critical"
    if s in ("high", "p1"):
        return "high"
    if s in ("medium", "moderate", "warn", "warning", "p2"):
        return "medium"
    return "low"


def _severity_badge_class(severity) -> str:
    """Map a finding severity string to a status badge CSS class."""
    s = str(severity or "").strip().lower()
    if s in ("critical", "high", "blocker", "fail", "p0", "p1"):
        return "status-fail"
    if s in ("medium", "moderate", "warn", "warning", "p2"):
        return "status-warn"
    if s in ("low", "pass", "good", "p3"):
        return "status-pass"
    return "status-partial"


def _collect_psi_errors(psi_data) -> list:
    """Extract (source_label, error_message) pairs from PSI payloads."""
    errors = []
    seen = set()

    def _add(label, msg):
        if not msg:
            return
        key = (label, str(msg))
        if key not in seen:
            seen.add(key)
            errors.append(key)

    psi = _as_dict(psi_data)
    if psi.get("error"):
        _add("PageSpeed Insights", psi["error"])
    inner = _as_dict(psi.get("psi"))
    if inner:
        if inner.get("error"):
            _add("PageSpeed Insights", inner["error"])
        psi = inner
    mob = _as_dict(psi.get("mobile"))
    if mob.get("error"):
        _add("PageSpeed Insights (Mobile)", mob["error"])
    desk = _as_dict(psi.get("desktop"))
    if desk.get("error"):
        _add("PageSpeed Insights (Desktop)", desk["error"])
    return errors


def _collect_upstream_errors(data, report_type: str = "full") -> list:
    """Collect all upstream API/collection errors across the report payload."""
    data = _as_dict(data)
    errors = []
    seen = set()

    def _add(label, msg):
        if not msg:
            return
        key = (label, str(msg))
        if key not in seen:
            seen.add(key)
            errors.append(key)

    if data.get("error"):
        top_label = {
            "cwv-audit": "PageSpeed Insights",
            "gsc-performance": "Google Search Console",
            "indexation": "URL Inspection API",
        }.get(report_type, "Data Collection")
        _add(top_label, data["error"])

    for label, msg in _collect_psi_errors(data.get("psi") if "psi" in data else data):
        _add(label, msg)

    crux = _as_dict(data.get("crux"))
    if crux.get("error"):
        _add("CrUX Field Data", crux["error"])

    history = _as_dict(data.get("crux_history"))
    if history.get("error"):
        _add("CrUX History", history["error"])

    gsc = _as_dict(data.get("gsc"))
    if gsc.get("error"):
        _add("Google Search Console", gsc["error"])

    inspection = _as_dict(data.get("inspection"))
    if inspection.get("error"):
        _add("URL Inspection API", inspection["error"])

    return errors


def _has_report_metrics(data) -> bool:
    """Return True when the payload contains at least one concrete metric or audit finding."""
    data = _as_dict(data)
    mobile = _mobile_pagespeed(data)
    scores = _lighthouse_scores(mobile)
    if any(_to_number(v) is not None for v in scores.values()):
        return True
    if any(mobile.get(k) for k in ("lab_metrics", "failed_audits", "seo_audits",
                                   "accessibility_audits", "opportunities")):
        return True
    crux = _as_dict(data.get("crux"))
    if _as_dict(crux.get("metrics")):
        return True
    gsc = _as_dict(data.get("gsc")) or data
    if _as_dict(gsc.get("totals")) or _as_list(gsc.get("rows")) or _as_list(gsc.get("quick_wins")):
        return True
    inspect = _as_dict(data.get("inspection")) or data
    if _as_dict(inspect.get("summary")) or _as_list(inspect.get("results")):
        return True
    if _as_dict(data.get("summary")) or _as_list(data.get("categories")):
        return True
    return False


GSC_ANOMALY_START = "2025-05-13"
GSC_ANOMALY_END = "2026-04-27"
GSC_ANOMALY_WARNING = (
    "GSC impressions logging error affected impressions, CTR, and average "
    "position from 2025-05-13 through 2026-04-27; clicks were not affected."
)


def _date_range_overlaps(start_date: str, end_date: str, overlap_start: str, overlap_end: str) -> bool:
    try:
        start = datetime.strptime(start_date, "%Y-%m-%d").date()
        end = datetime.strptime(end_date, "%Y-%m-%d").date()
        window_start = datetime.strptime(overlap_start, "%Y-%m-%d").date()
        window_end = datetime.strptime(overlap_end, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return False
    return start <= window_end and end >= window_start


def _gsc_anomaly_warning(gsc_data: dict) -> str:
    """The data errors and unfinished days gsc_query.py found for this report, joined.

    Older exports have no ``warnings``; for them the one error known then is
    checked against the dates.
    """
    warnings = [w for w in _as_list(_as_dict(gsc_data).get("warnings"))
                if isinstance(w, str) and ("logging error" in w or "still being collected" in w)]
    if warnings:
        return " ".join(warnings)
    dr = _as_dict(_as_dict(gsc_data).get("date_range"))
    if _date_range_overlaps(
        dr.get("start"), dr.get("end"), GSC_ANOMALY_START, GSC_ANOMALY_END
    ):
        return GSC_ANOMALY_WARNING
    return ""


def _gsc_totals_incomplete(gsc_data: dict) -> bool:
    """Respect explicit completeness metadata while supporting older exports."""
    gsc = _as_dict(gsc_data)
    return (gsc.get("totals_complete") is False
            or gsc.get("totals_source") == "partial_row_sum")


# ─── Chart Setup ─────────────────────────────────────────────────────────────

def _setup_matplotlib(plt):
    """Configure matplotlib for professional chart output."""
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": ["DejaVu Serif", "Times New Roman", "Georgia"],
        "font.size": 11,
        "axes.titlesize": 14,
        "axes.titleweight": "bold",
        "axes.labelsize": 11,
        "axes.facecolor": "white",
        "figure.facecolor": "white",
        "axes.grid": False,
        "axes.spines.top": False,
        "axes.spines.right": False,
    })


def _require_chart_dependencies():
    """Raise a runtime error only when a requested report needs charts."""
    plt, np = _dep("plt"), _dep("np")
    if plt is None or np is None:
        raise RuntimeError(
            "matplotlib and numpy are required for chart generation. "
            "Install the report dependencies from requirements.txt."
        ) from _dep("_CHART_IMPORT_ERROR")
    return plt, np


# ─── Chart Functions ─────────────────────────────────────────────────────────

# Characters a chart cannot draw: control characters, lone surrogates and the
# two non-characters. A lone surrogate makes matplotlib raise at draw time.
_CHART_UNDRAWABLE = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff\ufffe\uffff]")


def _chart_text(value, limit=60):
    """Make a data-derived string safe to draw on a chart.

    matplotlib reads text between two dollar signs as math and raises on
    anything it cannot parse, so a search query such as "ca$$h app" would stop
    the report. Every dollar sign is escaped, which matplotlib prints as a
    plain "$". Whitespace runs become one space, undrawable characters are
    dropped, and the text is cut to ``limit`` characters (a very long label
    costs gigabytes of memory to lay out).
    """
    text = _CHART_UNDRAWABLE.sub("", " ".join(str(value).split()))
    if len(text) > limit:
        text = text[:limit - 3] + "..."
    return text.replace("$", "\\$")


def _safe_tight_layout(fig, **kwargs):
    """Apply tight_layout without emitting UserWarning on long labels."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", UserWarning)
        fig.tight_layout(**kwargs)
    if any("Tight layout not applied" in str(w.message) for w in caught):
        fig.subplots_adjust(left=0.35, right=0.95, top=0.92, bottom=0.14)


def _draw_chart(chart_func, data, output_dir, skipped=None):
    """Run one chart function; a chart that fails is left out of the report.

    Missing chart libraries still raise, so the caller can report them. Any
    other failure is specific to this chart's data: it is named on stderr,
    recorded in ``skipped`` if provided, and the report is built without it.
    """
    try:
        return chart_func(data, output_dir)
    except Exception as exc:
        plt, np = _dep("plt"), _dep("np")
        if plt is None or np is None:
            raise
        plt.close("all")
        detail = f"{type(exc).__name__}: {str(exc)[:200]!r}"
        print(
            f"Warning: chart {chart_func.__name__} skipped: {detail}",
            file=sys.stderr,
        )
        if isinstance(skipped, list):
            skipped.append({"chart": chart_func.__name__, "reason": detail})
        return ""


def chart_lighthouse_gauges(data: dict, output_dir: Path) -> str:
    """Generate 2x2 Lighthouse score semi-circle gauges."""
    scores = _lighthouse_scores(_as_dict(data))
    if not scores:
        return ""
    categories = [
        ("performance", "Performance"),
        ("accessibility", "Accessibility"),
        ("best-practices", "Best Practices"),
        ("seo", "SEO"),
    ]
    parsed = [(key, label, _to_number(scores.get(key))) for key, label in categories]
    if not any(val is not None for _, _, val in parsed):
        return ""
    plt, np = _require_chart_dependencies()

    fig, axes = plt.subplots(2, 2, figsize=(8, 4.2), subplot_kw={"projection": "polar"})

    for ax, (key, label, num_score) in zip(axes.flat, parsed):
        score = max(0.0, min(100.0, num_score)) if num_score is not None else 0.0
        display_score = f"{score:g}" if num_score is not None else "N/A"
        theta_bg = np.linspace(np.pi, 0, 100)
        theta_fill = np.linspace(np.pi, np.pi - (score / 100.0) * np.pi, 100)

        ax.plot(theta_bg, [1] * 100, linewidth=14, color="#e2e8f0", solid_capstyle="round")
        if num_score is not None:
            ax.plot(theta_fill, [1] * 100, linewidth=14, color=_score_color(score), solid_capstyle="round")

        ax.text(np.pi / 2, 0.45, _chart_text(display_score, 12), ha="center", va="center",
                fontsize=22, fontweight="bold", color=BRAND["dark"])
        ax.text(np.pi / 2, 0.08, label, ha="center", va="center",
                fontsize=10, color=BRAND["muted"])

        ax.set_thetamin(0)
        ax.set_thetamax(180)
        ax.set_ylim(0, 1.25)
        ax.set_rticks([])
        ax.set_thetagrids([])
        ax.spines["polar"].set_visible(False)

    _safe_tight_layout(fig, pad=1.5)
    path = output_dir / "lighthouse_gauges.png"
    plt.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(path)


def chart_cwv_distributions(data: dict, output_dir: Path) -> str:
    """Generate stacked horizontal bars for CWV metric distributions."""
    crux = _as_dict(_as_dict(data).get("crux"))
    metrics = _as_dict(crux.get("metrics"))
    if not metrics:
        return ""

    cwv_order = [
        "largest_contentful_paint", "interaction_to_next_paint",
        "cumulative_layout_shift", "first_contentful_paint",
        "experimental_time_to_first_byte",
    ]

    labels, goods, nis, poors = [], [], [], []
    for name in cwv_order:
        m = _as_dict(metrics.get(name))
        if not m or "distribution" not in m:
            continue
        d = _as_dict(m.get("distribution"))
        labels.append(_chart_text(m.get("label", name)))
        goods.append(_to_number(d.get("good"), 0.0))
        nis.append(_to_number(d.get("needs_improvement"), 0.0))
        poors.append(_to_number(d.get("poor"), 0.0))

    if not labels:
        return ""
    plt, _ = _require_chart_dependencies()

    fig, ax = plt.subplots(figsize=(8, max(2.5, len(labels) * 0.7)))
    y = range(len(labels))

    ax.barh(y, goods, color=BRAND["success"], label="Good", height=0.5)
    ax.barh(y, nis, left=goods, color=BRAND["warning"], label="Needs Improvement", height=0.5)
    left2 = [g + n for g, n in zip(goods, nis)]
    ax.barh(y, poors, left=left2, color=BRAND["danger"], label="Poor", height=0.5)

    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.set_xlim(0, 100)
    ax.set_xlabel("% of page loads")
    ax.legend(loc="lower right", fontsize=9)
    ax.invert_yaxis()

    for i, (g, n, p) in enumerate(zip(goods, nis, poors)):
        if g > 10:
            ax.text(g / 2, i, f"{g:.0f}%", ha="center", va="center",
                    fontsize=8, color="white", fontweight="bold")
        if n > 10:
            ax.text(g + n / 2, i, f"{n:.0f}%", ha="center", va="center",
                    fontsize=8, color="white", fontweight="bold")
        if p > 10:
            ax.text(g + n + p / 2, i, f"{p:.0f}%", ha="center", va="center",
                    fontsize=8, color="white", fontweight="bold")

    _safe_tight_layout(fig)
    path = output_dir / "cwv_distributions.png"
    plt.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(path)


def chart_cwv_timeline(data: dict, output_dir: Path) -> str:
    """Generate CWV timeline chart from CrUX History data."""
    data = _as_dict(data)
    metrics = _as_dict(data.get("metrics"))
    periods = _as_list(data.get("collection_periods"))
    if not metrics or not periods:
        return ""

    cwv_metrics = [
        "largest_contentful_paint",
        "interaction_to_next_paint",
        "cumulative_layout_shift",
    ]
    available = [m for m in cwv_metrics if isinstance(metrics.get(m), dict)]
    if not available:
        return ""
    plt, _ = _require_chart_dependencies()

    fig, axes = plt.subplots(len(available), 1, figsize=(10, 3 * len(available)), sharex=True)
    if len(available) == 1:
        axes = [axes]

    x_labels = [_chart_text(str(_as_dict(p).get("last", ""))[-5:]) for p in periods]
    for ax, metric_name in zip(axes, available):
        m = _as_dict(metrics[metric_name])
        p75s = _as_list(m.get("p75_values"))
        label = _chart_text(m.get("label", metric_name))
        good_t = _to_number(m.get("good_threshold"), 0.0)
        poor_t = _to_number(m.get("poor_threshold"), 0.0)

        valid_pairs = [(i, _to_number(v)) for i, v in enumerate(p75s)]
        valid_pairs = [(i, v) for i, v in valid_pairs if v is not None]
        if not valid_pairs:
            continue
        valid_x = [i for i, _ in valid_pairs]
        valid_y = [v for _, v in valid_pairs]

        if good_t and poor_t:
            ax.axhspan(0, good_t, alpha=0.1, color=BRAND["success"])
            ax.axhspan(good_t, poor_t, alpha=0.1, color=BRAND["warning"])
            ax.axhline(y=good_t, color=BRAND["success"], linestyle="--", alpha=0.5, linewidth=1)
            ax.axhline(y=poor_t, color=BRAND["danger"], linestyle="--", alpha=0.5, linewidth=1)

        ax.plot(valid_x, valid_y, color=BRAND["primary"], linewidth=2, marker="o", markersize=3)
        ax.fill_between(valid_x, valid_y, alpha=0.1, color=BRAND["primary"])

        unit = _chart_text(m.get("unit", ""), 12)
        ax.set_ylabel(f"{label} (p75{unit})")
        ax.set_title(label, fontsize=12, fontweight="bold")

    if x_labels:
        step = max(1, len(x_labels) // 8)
        axes[-1].set_xticks(range(0, len(x_labels), step))
        axes[-1].set_xticklabels(
            [x_labels[i] for i in range(0, len(x_labels), step)],
            rotation=45, fontsize=8,
        )

    _safe_tight_layout(fig)
    path = output_dir / "cwv_timeline.png"
    plt.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(path)


def chart_top_queries(data: dict, output_dir: Path) -> str:
    """Generate horizontal bar chart of top queries by impressions."""
    rows = [r for r in _as_list(_as_dict(data).get("rows")) if isinstance(r, dict)]
    if not rows:
        return ""

    top = sorted(rows, key=lambda r: _to_number(r.get("impressions"), 0.0), reverse=True)[:12]
    top = [r for r in top if _to_number(r.get("impressions"), 0.0) > 0]
    if not top:
        return ""

    labels = [_chart_text(_gsc_row_query(r)[:35]) for r in top]
    impressions = [_to_number(r.get("impressions"), 0.0) for r in top]
    clicks = [_to_number(r.get("clicks"), 0.0) for r in top]

    max_imp = max(impressions) if impressions else 0.0
    if max_imp < 3:
        return ""
    plt, _ = _require_chart_dependencies()

    fig, ax = plt.subplots(figsize=(7.5, max(2.2, len(labels) * 0.34)))
    y = range(len(labels))
    bars = ax.barh(y, impressions, color=BRAND["primary"], height=0.55, label="Impressions")
    if any(c > 0 for c in clicks):
        ax.barh(y, clicks, color=BRAND["success"], height=0.55, label="Clicks")
        ax.legend(fontsize=8, loc="lower right")
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=8)
    ax.set_xlabel("Count")
    ax.set_xlim(0, max_imp * 1.28)
    ax.invert_yaxis()

    for bar, imp, clk in zip(bars, impressions, clicks):
        imp_i = int(round(imp))
        clk_i = int(round(clk))
        lbl = f"{imp_i:,} ({clk_i:,} clicks)" if clk_i > 0 else f"{imp_i:,}"
        ax.text(
            bar.get_width() + max_imp * 0.015,
            bar.get_y() + bar.get_height() / 2,
            _chart_text(lbl, 36),
            va="center",
            fontsize=8,
            color=BRAND["dark"],
        )

    _safe_tight_layout(fig)
    path = output_dir / "top_queries.png"
    plt.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(path)


def chart_index_status(data: dict, output_dir: Path) -> str:
    """Generate donut chart for URL inspection results."""
    summary = _as_dict(_as_dict(data).get("summary"))
    if not summary:
        return ""

    labels, sizes, colors = [], [], []
    for key, label, color in [
        ("pass", "Indexed", BRAND["success"]),
        ("fail", "Not Indexed", BRAND["danger"]),
        ("neutral", "Neutral", BRAND["grid"]),
        ("error", "Error", BRAND["muted"]),
    ]:
        val = _to_number(summary.get(key), 0.0)
        if val > 0:
            val_disp = int(val) if val == int(val) else val
            labels.append(_chart_text(f"{label} ({val_disp})"))
            sizes.append(val)
            colors.append(color)

    if not sizes:
        return ""
    plt, _ = _require_chart_dependencies()

    fig, ax = plt.subplots(figsize=(4.5, 3.5))
    ax.pie(
        sizes, labels=labels, colors=colors, autopct="%1.0f%%",
        startangle=90, pctdistance=0.75, textprops={"fontsize": 9},
    )
    centre = plt.Circle((0, 0), 0.50, fc="white")
    ax.add_artist(centre)
    total = sum(sizes)
    total_disp = int(total) if total == int(total) else total
    ax.text(0, 0, f"{_chart_text(total_disp, 24)}\nURLs", ha="center", va="center",
            fontsize=16, fontweight="bold", color=BRAND["dark"])

    _safe_tight_layout(fig)
    path = output_dir / "index_status.png"
    plt.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(path)


# --- CSS Template ---

def _build_css(
    domain: str,
    report_label: str = "Google SEO Report",
    accent_color: str = "#1e3a5f",
) -> str:
    """
    Professional A4 print CSS + responsive 960px screen workbench CSS.

    Uses Times New Roman / DejaVu Serif for editorial clarity, splits
    @media print (WeasyPrint A4) from @media screen (interactive HTML ledger
    with light/dark tokens), and avoids box page-break locks that create
    large white gaps in WeasyPrint.
    """
    accent = _sanitize_hex_color(accent_color, default=BRAND["primary"])
    accent_fg = _contrast_text_color(accent)
    return f"""\
  :root {{
    --bg-canvas: #f4f2ec;
    --bg-surface: #ffffff;
    --bg-subtle: #faf9f7;
    --bg-header-row: #f7f6f3;
    --bg-stripe: #fdfcfa;
    --text-main: #1e293b;
    --text-strong: #0f172a;
    --text-body: #334155;
    --text-muted: #6b7280;
    --border-warm: #d6d3cc;
    --border-light: #e5e7eb;
    --brand-navy: {accent};
    --brand-gold: #b8860b;
    --brand-green: #2d6a4f;
    --brand-amber: #d4740e;
    --brand-red: #c53030;
    --bg-highlight: #fef3c7;
    --bg-critical: #fef2f2;
    --bg-success: #f0fdf4;
    --bg-high: #fdf8ef;
    --bg-medium: #f0f4f8;
    --code-bg: #1e293b;
    --code-fg: #e2e8f0;
  }}

  @page {{
    size: A4;
    margin: 22mm 18mm 25mm 18mm;
    @bottom-center {{
      content: "Page " counter(page) " of " counter(pages);
      font-size: 9pt;
      color: #6b7280;
      font-family: 'DejaVu Serif', 'Times New Roman', Georgia, serif;
    }}
    @bottom-left {{
      content: "Confidential";
      font-size: 7.5pt;
      color: #6b7280;
      font-family: 'DejaVu Serif', 'Times New Roman', Georgia, serif;
    }}
    @bottom-right {{
      content: "{_css_string(domain)} {_css_string(report_label)}";
      font-size: 8pt;
      color: #6b7280;
      font-family: 'DejaVu Serif', 'Times New Roman', Georgia, serif;
    }}
  }}

  @page cover {{
    margin: 0;
    @bottom-left {{ content: none; }}
    @bottom-center {{ content: none; }}
    @bottom-right {{ content: none; }}
  }}

  @page :first {{
    margin: 0;
    @bottom-left {{ content: none; }}
    @bottom-center {{ content: none; }}
    @bottom-right {{ content: none; }}
  }}

  @page toc {{
    @bottom-center {{
      content: counter(page);
      font-size: 9pt;
      color: #6b7280;
    }}
  }}

  * {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
  }}

  body {{
    font-family: 'Times New Roman', 'DejaVu Serif', Georgia, serif;
    font-size: 10pt;
    line-height: 1.55;
    color: var(--text-main);
    background: var(--bg-surface);
  }}

  /* --- Title Page (Clean Editorial Executive Cover) --- */
  .title-page {{
    background: #ffffff;
    color: #1a1a2e;
    text-align: left;
    position: relative;
    padding: 0;
    border-top: 5mm solid {accent};
  }}

  .cover-gold-rule {{
    height: 1.2mm;
    background: #b8860b;
    width: 100%;
  }}

  .cover-inner {{
    padding: 13mm 18mm 10mm 18mm;
  }}

  .cover-meta-row {{
    display: table;
    width: 100%;
    table-layout: fixed;
    margin-bottom: 5mm;
  }}

  .cover-meta-left {{
    display: table-cell;
    vertical-align: middle;
    text-align: left;
  }}

  .cover-meta-right {{
    display: table-cell;
    vertical-align: middle;
    text-align: right;
    font-size: 8.5pt;
    color: #6b7280;
  }}

  .title-page .badge {{
    display: inline-block;
    background: #faf9f7;
    border: 1px solid #d6d3cc;
    border-radius: 14px;
    padding: 3px 12px;
    font-size: 8pt;
    font-weight: bold;
    letter-spacing: 1.4px;
    text-transform: uppercase;
    color: {accent};
  }}

  .title-page h1 {{
    font-size: 26pt;
    font-weight: bold;
    margin-bottom: 2.5mm;
    letter-spacing: -0.4px;
    line-height: 1.15;
    color: #1a1a2e;
    overflow-wrap: anywhere;
  }}

  .title-page .subtitle {{
    font-size: 12pt;
    color: #4a5568;
    margin-bottom: 3mm;
    font-weight: 400;
  }}

  .title-page .prepared-by {{
    font-size: 9.5pt;
    color: #4a5568;
    margin-bottom: 3.5mm;
  }}

  .cover-url-row {{
    margin-bottom: 4mm;
  }}

  .title-page .url {{
    display: inline-block;
    font-size: 9.5pt;
    color: {accent};
    padding: 1.5mm 4mm;
    border: 1px solid #d6d3cc;
    border-radius: 5px;
    background: #faf9f7;
    overflow-wrap: anywhere;
    margin-right: 2.5mm;
    vertical-align: middle;
  }}

  .cover-type-tag {{
    display: inline-block;
    font-size: 8pt;
    font-weight: bold;
    color: #4a5568;
    background: #f1f5f9;
    border: 1px solid #cbd5e1;
    border-radius: 4px;
    padding: 1.2mm 3mm;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    vertical-align: middle;
  }}

  .cover-hero {{
    display: table;
    width: 100%;
    table-layout: fixed;
    margin: 4mm 0;
    padding: 4mm 0;
    border-top: 1px solid #e5e7eb;
    border-bottom: 1px solid #e5e7eb;
  }}

  .cover-hero-left {{
    display: table-cell;
    width: 38%;
    vertical-align: middle;
    text-align: center;
    padding-right: 3mm;
  }}

  .cover-hero-right {{
    display: table-cell;
    width: 62%;
    vertical-align: middle;
    padding-left: 3mm;
  }}

  .cover-ring-label {{
    font-size: 8.5pt;
    color: #4a5568;
    margin-top: 1.5mm;
    font-weight: bold;
  }}

  .cover-status-pill {{
    display: inline-block;
    margin-top: 1.5mm;
    padding: 1mm 3.5mm;
    border-radius: 12px;
    font-size: 8pt;
    font-weight: bold;
    letter-spacing: 0.3px;
  }}

  .cover-fallback-panel {{
    background: #faf9f7;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    padding: 3.5mm 4.5mm;
    text-align: left;
  }}

  .cover-fallback-title {{
    font-size: 8pt;
    font-weight: bold;
    text-transform: uppercase;
    letter-spacing: 0.8px;
    color: {accent};
    margin-bottom: 2.5mm;
  }}

  .cover-mini-row {{
    margin-bottom: 2mm;
    font-size: 8.5pt;
    color: #334155;
  }}

  .cover-mini-track {{
    background: #e2e8f0;
    border-radius: 3px;
    height: 6px;
    width: 100%;
    margin-top: 1mm;
    overflow: hidden;
  }}

  .cover-mini-fill {{
    height: 6px;
    border-radius: 3px;
  }}

  .cover-kpi-strip {{
    display: table;
    width: 100%;
    table-layout: fixed;
    margin: 4mm 0;
  }}

  .cover-kpi-cell {{
    display: table-cell;
    vertical-align: top;
    padding: 0 1.5mm;
  }}

  .cover-kpi-cell:first-child {{
    padding-left: 0;
  }}

  .cover-kpi-cell:last-child {{
    padding-right: 0;
  }}

  .cover-kpi-card {{
    background: #faf9f7;
    border: 1px solid #e2e8f0;
    border-top: 2.5px solid {accent};
    border-radius: 5px;
    padding: 2.5mm 2mm;
    text-align: center;
  }}

  .cover-kpi-val {{
    font-family: 'DejaVu Sans Mono', ui-monospace, monospace;
    font-variant-numeric: tabular-nums;
    font-size: 13pt;
    font-weight: bold;
    color: #1a1a2e;
    line-height: 1.2;
  }}

  .cover-kpi-lbl {{
    font-size: 7pt;
    color: #6b7280;
    text-transform: uppercase;
    letter-spacing: 0.6px;
    margin-top: 1mm;
  }}

  .cover-takeaway {{
    background: #faf9f7;
    border: 1px solid #e2e8f0;
    border-left: 3.5px solid {accent};
    border-radius: 4px;
    padding: 3.5mm 5mm;
    margin-top: 4mm;
    text-align: left;
  }}

  .cover-takeaway-title {{
    font-size: 8pt;
    font-weight: bold;
    text-transform: uppercase;
    letter-spacing: 1px;
    color: {accent};
    margin-bottom: 1.5mm;
  }}

  .cover-verdict {{
    font-size: 9pt;
    line-height: 1.42;
    color: #334155;
    margin-bottom: 2mm;
  }}

  .cover-priority-list {{
    list-style: none;
    margin: 0;
    padding: 0;
  }}

  .cover-priority-list li {{
    font-size: 8.5pt;
    line-height: 1.38;
    color: #1e293b;
    margin-bottom: 1.2mm;
  }}

  .cover-priority-dot {{
    display: inline-block;
    width: 7px;
    height: 7px;
    border-radius: 999px;
    margin-right: 5px;
    vertical-align: middle;
  }}

  .cover-priority-sev {{
    display: inline-block;
    font-size: 7pt;
    font-weight: bold;
    text-transform: uppercase;
    padding: 0.5px 5px;
    border-radius: 3px;
    color: #ffffff;
    margin-right: 5px;
    vertical-align: middle;
  }}

  .cover-footer {{
    display: table;
    width: 100%;
    margin-top: 5mm;
    padding-top: 3mm;
    border-top: 1px solid #d6d3cc;
    font-size: 8pt;
    color: #6b7280;
  }}

  .cover-footer-left {{
    display: table-cell;
    vertical-align: middle;
    text-align: left;
  }}

  .cover-footer-right {{
    display: table-cell;
    vertical-align: middle;
    text-align: right;
  }}

  /* --- Table of Contents --- */
  .toc-page {{
    page: toc;
    page-break-before: always;
  }}

  .toc-page h2 {{
    font-size: 18pt;
    color: var(--brand-navy);
    margin-bottom: 8mm;
    padding-bottom: 3mm;
    border-bottom: 2px solid var(--brand-navy);
    page-break-after: avoid;
  }}

  .toc-list {{
    list-style: none;
    padding: 0;
  }}

  .toc-list li {{
    padding: 1.3mm 0;
    border-bottom: 1px solid var(--border-light);
    overflow: hidden;
  }}

  .toc-list li.toc-section {{
    font-weight: bold;
    font-size: 10.5pt;
    padding-top: 2.8mm;
    color: var(--text-strong);
  }}

  .toc-list li.toc-sub {{
    padding-left: 8mm;
    font-size: 9.5pt;
    color: var(--text-body);
  }}

  .toc-list a.toc-link {{
    color: inherit;
    text-decoration: none;
  }}

  .toc-list a.toc-link:hover {{
    text-decoration: underline;
  }}

  .toc-score {{
    display: inline-block;
    float: right;
    padding: 1px 8px;
    border-radius: 10px;
    font-size: 9pt;
    font-weight: bold;
    color: white;
    margin-left: 3mm;
  }}

  .score-good {{ background: #2d6a4f; }}
  .score-warn {{ background: #d4740e; }}
  .score-bad {{ background: #c53030; }}

  /* --- Section Styles --- */
  div.section {{
    page-break-before: always;
  }}

  div.section.section-trailing {{
    page-break-before: auto;
  }}

  .section-header {{
    background: var(--bg-subtle);
    border-left: 4px solid var(--brand-navy);
    padding: 4mm 5.5mm;
    margin-bottom: 4.5mm;
    page-break-after: avoid;
  }}

  .section-header-row {{
    display: table;
    width: 100%;
    table-layout: fixed;
  }}

  .section-header-title {{
    display: table-cell;
    vertical-align: middle;
  }}

  .section-header h2 {{
    font-size: 16pt;
    color: var(--text-strong);
    margin-bottom: 0;
  }}

  .section-header .section-score {{
    display: table-cell;
    vertical-align: middle;
    text-align: right;
    width: 30mm;
    font-size: 12pt;
    font-weight: bold;
    white-space: nowrap;
  }}

  h3 {{
    font-size: 12pt;
    color: var(--brand-navy);
    margin-top: 6mm;
    margin-bottom: 3mm;
    padding-bottom: 1.5mm;
    border-bottom: 1px solid var(--border-warm);
    page-break-after: avoid;
  }}

  h4 {{
    font-size: 10.5pt;
    color: var(--text-body);
    margin-top: 4mm;
    margin-bottom: 2mm;
    page-break-after: avoid;
  }}

  p {{
    margin-bottom: 3mm;
    color: var(--text-body);
    orphans: 2;
    widows: 2;
  }}

  .highlight {{
    background: var(--bg-highlight);
    border-left: 3px solid var(--brand-amber);
    padding: 2.5mm 4mm;
    margin: 3mm 0;
    font-size: 9.5pt;
    color: var(--text-main);
  }}

  .critical-box {{
    background: var(--bg-critical);
    border-left: 3px solid var(--brand-red);
    padding: 2.5mm 4mm;
    margin: 3mm 0;
    font-size: 9.5pt;
    color: var(--text-main);
  }}

  .success-box {{
    background: var(--bg-success);
    border-left: 3px solid var(--brand-green);
    padding: 2.5mm 4mm;
    margin: 3mm 0;
    font-size: 9.5pt;
    color: var(--text-main);
  }}

  .highlight ul,
  .highlight ol,
  .critical-box ul,
  .critical-box ol,
  .success-box ul,
  .success-box ol {{
    margin-bottom: 0;
  }}

  .highlight li:last-child,
  .critical-box li:last-child,
  .success-box li:last-child {{
    margin-bottom: 0;
  }}

  /* --- Tables --- */
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 4mm 0 6mm 0;
    font-size: 9pt;
  }}

  thead {{
    display: table-header-group;
  }}

  td,
  th {{
    orphans: 3;
    widows: 3;
  }}

  thead th {{
    background: var(--bg-header-row);
    color: var(--text-strong);
    font-weight: bold;
    padding: 3mm 3.5mm;
    text-align: left;
    border-bottom: 2px solid var(--border-warm);
    font-size: 8.5pt;
    overflow-wrap: normal;
    word-break: normal;
  }}

  tbody td {{
    padding: 2.5mm 3mm;
    border-bottom: 1px solid var(--border-light);
    vertical-align: top;
    overflow-wrap: break-word;
  }}

  tbody tr:nth-child(even) {{
    background: var(--bg-stripe);
  }}

  table.compact-table {{
    margin: 2.5mm 0 4mm 0;
    font-size: 8.75pt;
  }}

  table.compact-table thead th {{
    padding: 2.2mm 3mm;
  }}

  table.compact-table tbody td {{
    padding: 1.8mm 3mm;
  }}

  #sec-1 h3 {{
    margin-top: 4mm;
    margin-bottom: 2.2mm;
  }}

  #sec-1 .svg-chart-wrap {{
    padding: 2mm 3mm;
    margin: 2mm 0;
  }}

  .wb-validation-banner {{
    max-width: 960px;
    margin: 12px auto 0 auto;
    padding: 10px 16px;
    border-radius: 6px;
    background: var(--bg-highlight);
    border: 1px solid var(--brand-amber);
    border-left: 4px solid var(--brand-amber);
    color: var(--text-main);
    font-size: 13px;
  }}

  .num {{
    font-family: 'DejaVu Sans Mono', ui-monospace, monospace;
    font-variant-numeric: tabular-nums;
    text-align: right;
    white-space: nowrap;
  }}

  .status-pass {{
    color: var(--brand-green);
    font-weight: bold;
  }}

  .status-fail {{
    color: var(--brand-red);
    font-weight: bold;
  }}

  .status-warn {{
    color: var(--brand-amber);
    font-weight: bold;
  }}

  .status-partial {{
    color: #4a5568;
    font-weight: bold;
  }}

  /* --- Charts --- */
  .chart-container {{
    text-align: center;
    margin: 4mm 0;
  }}

  .chart-container img,
  .chart-container svg {{
    max-width: 100%;
    max-height: 120mm;
    height: auto;
  }}

  .svg-chart-wrap {{
    background: #ffffff;
    color: #1e293b;
    border: 1px solid var(--border-warm);
    border-radius: 6px;
    padding: 2.5mm 3.5mm;
    margin: 3mm 0;
  }}

  .svg-chart-wrap .quadrant-legend {{
    color: #334155;
  }}

  .svg-chart-wrap .chart-caption {{
    color: #4b5563;
  }}

  .svg-chart-wrap .quadrant-tag {{
    background: #f8fafc;
    border-color: #cbd5e1;
    color: #475569;
  }}

  .chart-caption {{
    font-size: 8.5pt;
    color: var(--text-muted);
    font-style: italic;
    margin-top: 2mm;
    text-align: center;
  }}

  .chart-half {{
    display: inline-block;
    width: 48%;
    vertical-align: top;
    text-align: center;
    margin: 2mm 0;
  }}

  .chart-half img {{
    max-width: 100%;
    height: auto;
  }}

  /* --- Multi-column layouts --- */
  .two-col {{
    display: table;
    width: 100%;
    table-layout: fixed;
    margin: 3mm 0;
  }}

  .two-col .col {{
    display: table-cell;
    vertical-align: top;
    padding: 0 2mm;
  }}

  .four-col {{
    display: table;
    width: 100%;
    table-layout: fixed;
    margin: 3mm 0;
  }}

  .four-col .col {{
    display: table-cell;
    vertical-align: top;
    padding: 0 1.5mm;
  }}

  /* --- Metric Cards --- */
  .metric-card {{
    background: var(--bg-subtle);
    border: 1px solid var(--border-warm);
    border-radius: 6px;
    padding: 2.5mm 3mm;
    text-align: center;
    margin: 2mm 0;
  }}

  .metric-card .value {{
    font-size: 14pt;
    font-weight: bold;
    line-height: 1.2;
  }}

  .metric-card .label {{
    font-size: 7.5pt;
    color: var(--text-muted);
    text-transform: uppercase;
    letter-spacing: 0.5px;
    margin-top: 1mm;
  }}

  /* --- Action Plan & Findings --- */
  .action-item {{
    background: var(--bg-subtle);
    border-radius: 4px;
    padding: 3mm 4mm;
    margin: 3mm 0;
    border-left: 3px solid #cbd5e1;
  }}

  .action-item.critical {{
    border-left-color: #c53030;
    background: var(--bg-critical);
  }}

  .action-item.high {{
    border-left-color: #d4740e;
    background: var(--bg-high);
  }}

  .action-item.medium {{
    border-left-color: var(--brand-navy);
    background: var(--bg-medium);
  }}

  .action-item.low {{
    border-left-color: #2d6a4f;
    background: var(--bg-subtle);
  }}

  .action-item h4 {{
    margin-top: 0;
    margin-bottom: 1.5mm;
    border-bottom: none;
    padding-bottom: 0;
  }}

  .action-item .effort,
  .roadmap-phase .effort {{
    font-size: 8.5pt;
    color: var(--text-muted);
    float: right;
  }}

  .priority-tag {{
    display: inline-block;
    padding: 0.5mm 3mm;
    border-radius: 3px;
    font-size: 8pt;
    font-weight: bold;
    color: white;
    margin-right: 2mm;
    vertical-align: middle;
  }}

  .priority-critical {{ background: #c53030; }}
  .priority-high {{ background: #d4740e; }}
  .priority-medium {{ background: var(--brand-navy); color: {accent_fg}; }}
  .priority-low {{ background: #2d6a4f; }}

  /* --- Fix Kit & Code Blocks --- */
  .fix-card {{
    border: 1px solid var(--border-warm);
    border-radius: 6px;
    background: var(--bg-subtle);
    padding: 3mm 4mm;
    margin: 4mm 0;
  }}

  .fix-card-header {{
    display: table;
    width: 100%;
    margin-bottom: 2mm;
  }}

  .fix-card-title {{
    display: table-cell;
    vertical-align: middle;
    font-weight: bold;
    color: var(--text-strong);
  }}

  .fix-card-actions {{
    display: table-cell;
    vertical-align: middle;
    text-align: right;
    white-space: nowrap;
  }}

  .fix-meta {{
    font-size: 8.5pt;
    color: var(--text-muted);
    margin-bottom: 2mm;
  }}

  .code-block {{
    background: var(--code-bg);
    color: var(--code-fg);
    padding: 3mm 4mm;
    border-radius: 4px;
    font-family: 'DejaVu Sans Mono', ui-monospace, monospace;
    font-size: 8pt;
    line-height: 1.6;
    margin: 3mm 0;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    word-break: normal;
  }}

  /* --- Divider --- */
  .divider {{
    border: none;
    border-top: 1px solid var(--border-warm);
    margin: 5mm 0;
  }}

  /* --- Roadmap --- */
  .roadmap-phase {{
    background: var(--bg-subtle);
    border-radius: 6px;
    padding: 4mm 5mm;
    margin: 4mm 0;
    border: 1px solid var(--border-warm);
  }}

  .roadmap-phase h4 {{
    margin-top: 0;
    border-bottom: none;
    color: var(--brand-navy);
  }}

  .roadmap-phase ul {{
    margin: 2mm 0 0 5mm;
    padding: 0;
  }}

  .roadmap-phase li {{
    margin-bottom: 1.5mm;
    font-size: 9.5pt;
    color: var(--text-body);
  }}

  /* --- Lists --- */
  ul {{
    margin-left: 5mm;
    margin-bottom: 3mm;
    orphans: 2;
    widows: 2;
  }}

  ol {{
    margin-left: 6mm;
    margin-bottom: 3mm;
    orphans: 2;
    widows: 2;
  }}

  li {{
    margin-bottom: 1.5mm;
  }}

  /* --- Quadrant Legend & Visual Proof Gallery --- */
  .quadrant-legend {{
    list-style: none;
    margin: 3mm 0 1mm 0;
    padding: 0;
    font-size: 8.5pt;
    color: var(--text-body);
  }}

  .quadrant-legend li {{
    margin-bottom: 1.2mm;
    line-height: 1.4;
  }}

  .quadrant-num {{
    display: inline-block;
    min-width: 16px;
    padding: 0 4px;
    border-radius: 999px;
    background: var(--brand-navy);
    color: {accent_fg};
    font-size: 7.5pt;
    font-weight: bold;
    text-align: center;
    margin-right: 4px;
  }}

  .quadrant-tag {{
    display: inline-block;
    padding: 0.5px 5px;
    border-radius: 3px;
    font-size: 7.5pt;
    font-weight: bold;
    background: var(--bg-subtle);
    border: 1px solid var(--border-warm);
    color: var(--text-muted);
    margin-left: 4px;
  }}

  .screenshot-row {{
    display: table;
    width: 100%;
    table-layout: fixed;
    margin: 3mm 0;
  }}

  .screenshot-cell {{
    display: table-cell;
    width: 50%;
    vertical-align: top;
    padding: 0 2mm;
  }}

  .screenshot-card {{
    border: 1px solid var(--border-warm);
    border-radius: 6px;
    background: var(--bg-subtle);
    padding: 3mm;
  }}

  .screenshot-card-head {{
    margin-bottom: 2mm;
    font-size: 8.5pt;
    color: var(--text-strong);
    font-weight: bold;
  }}

  .viewport-badge {{
    display: inline-block;
    padding: 0.5mm 2.5mm;
    border-radius: 3px;
    font-size: 7.5pt;
    font-weight: bold;
    color: #ffffff;
    margin-right: 2mm;
    text-transform: uppercase;
  }}

  .viewport-desktop {{ background: var(--brand-navy); color: {accent_fg}; }}
  .viewport-mobile {{ background: #2d6a4f; }}
  .viewport-tablet {{ background: #b8860b; }}

  .screenshot-img,
  .screenshot-card img {{
    display: block;
    width: auto;
    max-width: 100%;
    max-height: 76mm;
    height: auto;
    margin: 0 auto;
    object-fit: contain;
    border: 1px solid var(--border-light);
    border-radius: 4px;
    background: #ffffff;
  }}

  .screenshot-caption {{
    font-size: 8.5pt;
    color: var(--text-muted);
    margin-top: 2mm;
    font-style: italic;
  }}

  /* --- Data freshness --- */
  .data-freshness {{
    font-size: 8pt;
    color: var(--text-muted);
    font-style: italic;
    margin-top: 4mm;
    padding-top: 2mm;
    border-top: 1px solid var(--border-warm);
  }}

  /* --- Print Layout (WeasyPrint A4) --- */
  @media print {{
    :root,
    :root[data-theme="dark"],
    [data-theme="dark"] {{
      --bg-canvas: #ffffff;
      --bg-surface: #ffffff;
      --bg-subtle: #faf9f7;
      --bg-header-row: #f7f6f3;
      --bg-stripe: #fdfcfa;
      --text-main: #1e293b;
      --text-strong: #0f172a;
      --text-body: #334155;
      --text-muted: #6b7280;
      --border-warm: #d6d3cc;
      --border-light: #e5e7eb;
      --brand-navy: {accent};
      --brand-gold: #b8860b;
      --brand-green: #2d6a4f;
      --brand-amber: #d4740e;
      --brand-red: #c53030;
      --bg-highlight: #fef3c7;
      --bg-critical: #fef2f2;
      --bg-success: #f0fdf4;
      --bg-high: #fdf8ef;
      --bg-medium: #f0f4f8;
      --code-bg: #1e293b;
      --code-fg: #e2e8f0;
    }}

    .no-print,
    .workbench-toolbar,
    .wb-toolbar,
    .remediation-check,
    .copy-code-btn {{
      display: none !important;
    }}

    .action-item.wb-hidden,
    .finding-item.wb-hidden,
    .category-block.wb-hidden,
    .wb-hidden {{
      display: block !important;
    }}

    .wb-empty-state,
    .wb-empty-state.wb-hidden {{
      display: none !important;
    }}

    .finding-item.is-resolved,
    .action-check-item.is-resolved {{
      opacity: 1 !important;
    }}

    body {{
      background: #ffffff;
      color: #1e293b;
    }}

    .report-shell {{
      max-width: none;
      margin: 0;
      padding: 0;
    }}

    .title-page {{
      page: cover;
      width: 210mm;
      min-height: 0;
      height: auto;
      padding: 0;
    }}

    .toc-list a.toc-link::after {{
      content: "  " target-counter(attr(href), page);
      float: right;
      color: #6b7280;
      font-weight: normal;
      font-size: 9pt;
      margin-left: 3mm;
    }}
  }}

  /* --- Interactive Screen Workbench --- */
  @media screen {{
    @media (prefers-color-scheme: dark) {{
      :root:not([data-theme="light"]) {{
        --bg-canvas: #0f172a;
        --bg-surface: #1e293b;
        --bg-subtle: #162032;
        --bg-header-row: #243247;
        --bg-stripe: #1a2638;
        --text-main: #e2e8f0;
        --text-strong: #f8fafc;
        --text-body: #cbd5e1;
        --text-muted: #94a3b8;
        --border-warm: #334155;
        --border-light: #2d3b50;
        --brand-navy: #60a5fa;
        --brand-gold: #eab308;
        --brand-green: #4ade80;
        --brand-amber: #fbbf24;
        --brand-red: #f87171;
        --bg-highlight: #3a2d13;
        --bg-critical: #3b1a1f;
        --bg-success: #143225;
        --bg-high: #382817;
        --bg-medium: #1a2c44;
        --code-bg: #0b1120;
        --code-fg: #e2e8f0;
      }}
    }}

    :root[data-theme="dark"] {{
      --bg-canvas: #0f172a;
      --bg-surface: #1e293b;
      --bg-subtle: #162032;
      --bg-header-row: #243247;
      --bg-stripe: #1a2638;
      --text-main: #e2e8f0;
      --text-strong: #f8fafc;
      --text-body: #cbd5e1;
      --text-muted: #94a3b8;
      --border-warm: #334155;
      --border-light: #2d3b50;
      --brand-navy: #60a5fa;
      --brand-gold: #eab308;
      --brand-green: #4ade80;
      --brand-amber: #fbbf24;
      --brand-red: #f87171;
      --bg-highlight: #3a2d13;
      --bg-critical: #3b1a1f;
      --bg-success: #143225;
      --bg-high: #382817;
      --bg-medium: #1a2c44;
      --code-bg: #0b1120;
      --code-fg: #e2e8f0;
    }}

    body {{
      background: var(--bg-canvas);
      color: var(--text-main);
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Georgia, serif;
      font-size: 15px;
      line-height: 1.6;
    }}

    a {{
      color: var(--brand-navy);
    }}

    .wb-empty-state {{
      padding: 12px 16px;
      border: 1px dashed var(--border-warm);
      border-radius: 6px;
      color: var(--text-muted);
      background: var(--bg-subtle);
      text-align: center;
      margin: 12px 0;
    }}

    .report-shell {{
      max-width: 960px;
      margin: 0 auto 48px auto;
      padding: 0 20px;
    }}

    .title-page,
    .toc-page,
    div.section {{
      background: var(--bg-surface);
      border: 1px solid var(--border-warm);
      border-radius: 10px;
      padding: 28px 32px;
      margin: 20px 0;
      box-shadow: 0 2px 8px rgba(15, 23, 42, 0.06);
    }}

    .title-page {{
      background: #ffffff;
      color: #1a1a2e;
      padding: 0;
      border-top: 6px solid {accent};
      overflow: hidden;
    }}

    .cover-inner {{
      padding: 28px 32px 24px 32px;
    }}

    .workbench-toolbar {{
      position: sticky;
      top: 0;
      z-index: 30;
      background: var(--bg-surface);
      border-bottom: 1px solid var(--border-warm);
      padding: 10px 16px;
      box-shadow: 0 2px 6px rgba(15, 23, 42, 0.08);
    }}

    .workbench-inner {{
      max-width: 960px;
      margin: 0 auto;
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
      justify-content: space-between;
    }}

    .wb-group {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
    }}

    .wb-pill,
    .wb-btn,
    .copy-code-btn {{
      font-family: inherit;
      font-size: 12px;
      font-weight: 600;
      padding: 5px 10px;
      border-radius: 6px;
      border: 1px solid var(--border-warm);
      background: var(--bg-subtle);
      color: var(--text-main);
      cursor: pointer;
    }}

    .wb-pill.active {{
      background: {accent};
      color: {accent_fg};
      border-color: {accent};
    }}

    .wb-btn:hover,
    .wb-pill:hover,
    .copy-code-btn:hover {{
      border-color: var(--brand-navy);
    }}

    .wb-select,
    .wb-search {{
      font-family: inherit;
      font-size: 13px;
      padding: 5px 10px;
      border-radius: 6px;
      border: 1px solid var(--border-warm);
      background: var(--bg-surface);
      color: var(--text-main);
    }}

    .wb-progress {{
      font-size: 12px;
      font-weight: 600;
      color: var(--brand-navy);
      padding: 3px 8px;
      border-radius: 999px;
      background: var(--bg-subtle);
      border: 1px solid var(--border-warm);
    }}

    .wb-status {{
      font-size: 12px;
      color: var(--brand-green);
      min-height: 16px;
    }}

    .remediation-check {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 12px;
      color: var(--text-muted);
      margin-top: 6px;
      cursor: pointer;
      user-select: none;
    }}

    .finding-item.is-resolved,
    .action-check-item.is-resolved {{
      opacity: 0.62;
    }}

    .finding-item.is-resolved h4,
    .action-check-item.is-resolved .action-text {{
      text-decoration: line-through;
    }}

    .wb-hidden {{
      display: none !important;
    }}

    .screenshot-row {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 16px;
      margin: 14px 0;
    }}

    .screenshot-cell {{
      display: block;
      width: auto;
      padding: 0;
    }}

    .screenshot-cell-empty {{
      display: none;
    }}

    @media (max-width: 680px) {{
      .screenshot-row {{
        grid-template-columns: 1fr;
      }}
    }}
  }}
"""


def _slugify(text: str) -> str:
    """Create a safe ASCII slug for data-* attributes and checkbox IDs."""
    slug = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    return slug[:64] or "item"


def _build_workbench_toolbar(domain: str, categories: list, storage_key: str = "") -> str:
    """Build the interactive screen-only workbench toolbar (hidden in print)."""
    cat_options = ['<option value="all">All Categories</option>']
    seen = set()
    for cat in _as_list(categories):
        if isinstance(cat, dict) and cat.get("name"):
            name = str(cat["name"])
            slug = _slugify(name)
            if slug not in seen:
                seen.add(slug)
                cat_options.append(f'<option value="{escape(slug)}">{escape(name)}</option>')
    options_html = "".join(cat_options)
    resolved_key = storage_key or f"claude-seo:{_slugify(domain)}:default:00000000"
    return (
        f'<header class="workbench-toolbar no-print" role="region" '
        f'aria-label="Report Workbench Controls" data-domain="{escape(_slugify(domain))}" '
        f'data-storage-key="{escape(resolved_key)}">\n'
        f'  <div class="workbench-inner">\n'
        f'    <div class="wb-group" role="group" aria-label="Filter findings by severity" data-wb-findings-only>\n'
        f'      <button type="button" class="wb-pill active" data-filter-severity="all">All <span class="pill-count" data-count-for="all">0</span></button>\n'
        f'      <button type="button" class="wb-pill" data-filter-severity="critical">Critical <span class="pill-count" data-count-for="critical">0</span></button>\n'
        f'      <button type="button" class="wb-pill" data-filter-severity="high">High <span class="pill-count" data-count-for="high">0</span></button>\n'
        f'      <button type="button" class="wb-pill" data-filter-severity="medium">Medium <span class="pill-count" data-count-for="medium">0</span></button>\n'
        f'      <button type="button" class="wb-pill" data-filter-severity="low">Low <span class="pill-count" data-count-for="low">0</span></button>\n'
        f'    </div>\n'
        f'    <div class="wb-group" data-wb-findings-only>\n'
        f'      <select class="wb-select" data-filter-category aria-label="Filter by category">{options_html}</select>\n'
        f'      <input type="search" class="wb-search" data-filter-search placeholder="Search findings..." aria-label="Search findings">\n'
        f'    </div>\n'
        f'    <div class="wb-group">\n'
        f'      <span class="wb-progress" data-wb-progress data-wb-checks-only aria-live="polite">0 of 0 fixes checked</span>\n'
        f'      <button type="button" class="wb-btn" data-action="copy-remaining" data-wb-checks-only>Copy Remaining as Markdown</button>\n'
        f'      <button type="button" class="wb-btn" data-action="toggle-theme">Dark / Light</button>\n'
        f'      <button type="button" class="wb-btn" data-action="print-pdf">Print / Save PDF</button>\n'
        f'      <span class="wb-status" data-wb-status role="status" aria-live="polite"></span>\n'
        f'    </div>\n'
        f'  </div>\n'
        f'</header>\n'
    )


def _build_workbench_script() -> str:
    """Return offline vanilla JS for the interactive HTML workbench (zero innerHTML/eval)."""
    return """<script>
(function() {
  "use strict";
  var toolbar = document.querySelector(".workbench-toolbar");
  if (!toolbar) return;

  var domainKey = toolbar.getAttribute("data-storage-key") || ("claude-seo:" + (toolbar.getAttribute("data-domain") || "report") + ":default:00000000");
  var themeKey = domainKey + ":theme";
  var state = { severity: "all", category: "all", query: "", checked: {} };

  function loadChecked() {
    try {
      var raw = window.localStorage.getItem(domainKey);
      if (raw) {
        var parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
          var clean = {};
          Object.keys(parsed).forEach(function(k) {
            if (Object.prototype.hasOwnProperty.call(parsed, k)) {
              clean[k] = Boolean(parsed[k]);
            }
          });
          state.checked = clean;
        }
      }
    } catch (e) {}
  }

  function saveChecked() {
    try {
      window.localStorage.setItem(domainKey, JSON.stringify(state.checked));
    } catch (e) {}
  }

  function isChecked(id) {
    return Boolean(id) && Object.prototype.hasOwnProperty.call(state.checked, id) && Boolean(state.checked[id]);
  }

  function sanitizeMarkdownText(text) {
    return String(text || "").replace(/```/g, "\\\\`\\\\`\\\\`").replace(/[\\r\\n\\u2028\\u2029]+/g, " ").trim();
  }

  function announce(msg) {
    var el = toolbar.querySelector("[data-wb-status]");
    if (el) el.textContent = msg;
  }

  function copyText(text, sourceEl, okMessage, onCopied) {
    function done() {
      announce(okMessage || "Copied to clipboard.");
      if (typeof onCopied === "function") onCopied();
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function() {
        fallbackCopy(text, sourceEl, done);
      });
    } else {
      fallbackCopy(text, sourceEl, done);
    }
  }

  function fallbackCopy(text, sourceEl, onSuccess) {
    try {
      var sel = window.getSelection();
      if (sourceEl && sel) {
        var range = document.createRange();
        range.selectNodeContents(sourceEl);
        sel.removeAllRanges();
        sel.addRange(range);
        if (document.execCommand && document.execCommand("copy")) {
          sel.removeAllRanges();
          onSuccess();
          return;
        }
        sel.removeAllRanges();
      }
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      var copied = Boolean(document.execCommand && document.execCommand("copy"));
      document.body.removeChild(ta);
      if (copied) {
        onSuccess();
      } else {
        announce("Copy unavailable in this browser.");
      }
    } catch (e) {
      announce("Copy unavailable in this browser.");
    }
  }

  var findings = Array.prototype.slice.call(document.querySelectorAll(".finding-item"));
  var checkboxes = Array.prototype.slice.call(document.querySelectorAll(".fix-checkbox"));
  var categoryBlocks = Array.prototype.slice.call(document.querySelectorAll(".category-block"));

  if (findings.length === 0) {
    Array.prototype.slice.call(toolbar.querySelectorAll("[data-wb-findings-only]")).forEach(function(el) {
      el.classList.add("wb-hidden");
    });
  }
  if (checkboxes.length === 0) {
    Array.prototype.slice.call(toolbar.querySelectorAll("[data-wb-checks-only]")).forEach(function(el) {
      el.classList.add("wb-hidden");
    });
  }

  function updateCounts() {
    var counts = { all: findings.length, critical: 0, high: 0, medium: 0, low: 0 };
    findings.forEach(function(item) {
      var sev = (item.getAttribute("data-severity") || "").toLowerCase();
      if (Object.prototype.hasOwnProperty.call(counts, sev)) counts[sev] += 1;
    });
    Object.keys(counts).forEach(function(key) {
      var badge = toolbar.querySelector('[data-count-for="' + key + '"]');
      if (badge) badge.textContent = String(counts[key]);
    });
  }

  function updateProgress() {
    var doneCount = 0;
    checkboxes.forEach(function(cb) {
      var id = cb.getAttribute("data-check-id") || "";
      var isDone = isChecked(id);
      cb.checked = isDone;
      if (isDone) doneCount += 1;
      var host = cb.closest(".finding-item, .action-check-item");
      if (host) host.classList.toggle("is-resolved", isDone);
    });
    var progress = toolbar.querySelector("[data-wb-progress]");
    if (progress) {
      progress.textContent = String(doneCount) + " of " + String(checkboxes.length) + " fixes checked";
    }
  }

  function applyFilters() {
    var q = state.query.trim().toLowerCase();
    var visibleCount = 0;
    findings.forEach(function(item) {
      var sev = (item.getAttribute("data-severity") || "").toLowerCase();
      var cat = (item.getAttribute("data-category") || "").toLowerCase();
      var text = (item.textContent || "").toLowerCase();
      var okSev = state.severity === "all" || sev === state.severity;
      var okCat = state.category === "all" || cat === state.category;
      var okQuery = !q || text.indexOf(q) !== -1;
      var matched = okSev && okCat && okQuery;
      item.classList.toggle("wb-hidden", !matched);
      if (matched) visibleCount += 1;
    });

    var isFiltering = state.severity !== "all" || state.category !== "all" || q.length > 0;
    categoryBlocks.forEach(function(block) {
      if (!isFiltering) {
        block.classList.remove("wb-hidden");
        return;
      }
      var catSlug = (block.getAttribute("data-category") || "").toLowerCase();
      var blockItems = Array.prototype.slice.call(block.querySelectorAll(".finding-item"));
      var hasVisible = blockItems.some(function(el) {
        return !el.classList.contains("wb-hidden");
      });
      var matchesCatOnly = state.category !== "all" && catSlug === state.category && blockItems.length === 0 && state.severity === "all" && !q;
      block.classList.toggle("wb-hidden", !(hasVisible || matchesCatOnly));
    });

    var emptyEl = document.querySelector("[data-wb-empty]");
    if (emptyEl) {
      emptyEl.classList.toggle("wb-hidden", !(isFiltering && findings.length > 0 && visibleCount === 0));
    }
  }

  document.addEventListener("click", function(event) {
    var target = event.target;
    if (!target || !target.closest) return;

    var pill = target.closest("[data-filter-severity]");
    if (pill) {
      state.severity = pill.getAttribute("data-filter-severity") || "all";
      toolbar.querySelectorAll("[data-filter-severity]").forEach(function(btn) {
        btn.classList.toggle("active", btn === pill);
      });
      applyFilters();
      return;
    }

    var actionBtn = target.closest("[data-action]");
    if (!actionBtn) return;
    var action = actionBtn.getAttribute("data-action");

    if (action === "copy-code") {
      var card = actionBtn.closest(".fix-card");
      var codeEl = card ? card.querySelector("pre.code-block code, pre.code-block") : null;
      if (codeEl) {
        var defaultLabel = actionBtn.getAttribute("data-default-label") || "Copy Snippet";
        copyText(codeEl.textContent || "", codeEl, "Code snippet copied.", function() {
          if (actionBtn._copyTimer) {
            window.clearTimeout(actionBtn._copyTimer);
          }
          actionBtn.textContent = "Copied";
          actionBtn._copyTimer = window.setTimeout(function() {
            actionBtn.textContent = defaultLabel;
            actionBtn._copyTimer = null;
          }, 1600);
        });
      }
      return;
    }

    if (action === "copy-remaining") {
      var lines = ["# Remaining SEO Fixes", ""];
      checkboxes.forEach(function(cb) {
        var id = cb.getAttribute("data-check-id") || "";
        if (isChecked(id)) return;
        var title = sanitizeMarkdownText(cb.getAttribute("data-title") || "Action item");
        var sev = sanitizeMarkdownText(cb.getAttribute("data-severity") || "");
        var cat = sanitizeMarkdownText(cb.getAttribute("data-category-label") || "");
        var prefix = sev ? "[" + sev.toUpperCase() + "] " : "";
        var suffix = cat ? " (" + cat + ")" : "";
        lines.push("- [ ] " + prefix + title + suffix);
      });
      if (lines.length === 2) lines.push("All tracked items are checked off.");
      copyText(lines.join("\\n"), null, "Remaining items copied as Markdown.");
      return;
    }

    if (action === "toggle-theme") {
      var root = document.documentElement;
      var current = root.getAttribute("data-theme");
      var isDark = current === "dark" || (!current && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
      var next = isDark ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { window.localStorage.setItem(themeKey, next); } catch (e) {}
      announce("Switched to " + next + " theme.");
      return;
    }

    if (action === "print-pdf") {
      window.print();
    }
  });

  document.addEventListener("change", function(event) {
    var target = event.target;
    if (!target) return;
    if (target.matches && target.matches("[data-filter-category]")) {
      state.category = target.value || "all";
      applyFilters();
      return;
    }
    if (target.classList && target.classList.contains("fix-checkbox")) {
      var id = target.getAttribute("data-check-id") || "";
      if (id) {
        state.checked[id] = Boolean(target.checked);
        saveChecked();
        updateProgress();
      }
    }
  });

  document.addEventListener("input", function(event) {
    var target = event.target;
    if (target && target.matches && target.matches("[data-filter-search]")) {
      state.query = target.value || "";
      applyFilters();
    }
  });

  try {
    var savedTheme = window.localStorage.getItem(themeKey);
    if (savedTheme === "dark" || savedTheme === "light") {
      document.documentElement.setAttribute("data-theme", savedTheme);
    }
  } catch (e) {}

  loadChecked();
  updateCounts();
  updateProgress();
  applyFilters();
})();
</script>
"""


# ─── HTML Helpers ────────────────────────────────────────────────────────────

def _css_string(value) -> str:
    """Escape a value for a double-quoted CSS string inside a <style> block.

    HTML escaping does not apply inside <style>, so every character outside a
    small safe set becomes a six-digit CSS hex escape. That keeps quotes,
    backslashes, newlines and "</style>" from ending the string or the block.
    """
    return "".join(
        ch if ch.isalnum() or ch in " .-_:/" else f"\\{ord(ch):06x}"
        for ch in str(value)
    )


def _safe_href(url) -> str:
    """Return url only if it uses an explicit http or https scheme, else empty string."""
    if url is None:
        return ""
    raw = str(url).strip()
    if not raw or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        return ""
    try:
        parts = urlsplit(raw)
    except ValueError:
        return ""
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return ""
    return raw


def _render_safe_link(url, label=None, fallback="-") -> str:
    """Render an external link when _safe_href accepts url; otherwise escaped plain text."""
    raw = "" if url is None else str(url).strip()
    if not raw:
        return escape(str(fallback))
    safe = _safe_href(raw)
    text = str(label) if label is not None else raw
    if safe:
        return (
            f'<a href="{escape(safe, quote=True)}" target="_blank" '
            f'rel="noopener noreferrer">{escape(text)}</a>'
        )
    return escape(text)


def _file_uri(path) -> str:
    """Return an attribute-safe file:// URI for a local report asset."""
    return escape(Path(os.path.abspath(str(path))).as_uri())


def _img_tag(path, alt="Chart"):
    """Convert file path to file:// URI img tag for WeasyPrint."""
    if not path:
        return ""
    return f'<img src="{_file_uri(path)}" style="max-width: 100%;" alt="{escape(str(alt))}">'


def _chart_html(path, caption, fig_num, alt="Chart"):
    """Build a complete chart container with figure caption."""
    if not path:
        return ""
    asset_name = escape(os.path.basename(str(path)), quote=True)
    return (
        f'    <div class="chart-container">\n'
        f'      <img src="{_file_uri(path)}" data-asset="{asset_name}" style="width: 85%;" alt="{escape(str(alt))}">\n'
        f'      <div class="chart-caption">Figure {escape(str(fig_num))}: {escape(str(caption))}</div>\n'
        f'    </div>\n'
    )


def _metric_card(value, label, color=None):
    """Build a metric card HTML block."""
    style = f' style="color: {escape(str(color))};"' if color else ""
    return (
        f'      <div class="metric-card">\n'
        f'        <div class="value"{style}>{escape(str(value))}</div>\n'
        f'        <div class="label">{escape(str(label))}</div>\n'
        f'      </div>\n'
    )


# ─── Section Builders ────────────────────────────────────────────────────────

_RADAR_SHORT_LABELS = {
    "technical seo": "Technical",
    "content quality": "Content",
    "on-page seo": "On-Page",
    "schema / structured data": "Schema",
    "schema & structured data": "Schema",
    "schema": "Schema",
    "performance (cwv)": "CWV",
    "performance": "Performance",
    "ai search readiness": "AI Search",
    "images": "Images",
}


def _build_cover_score_ring_svg(
    score,
    score_label=None,
    score_suffix="/100",
    accent_color="#1e3a5f",
    partial=None,
) -> str:
    """Build an inline SVG radial score donut ring for the executive cover."""
    accent = _sanitize_hex_color(accent_color, default=BRAND["primary"])
    num = _to_number(score)
    is_numeric = num is not None
    is_hundred = is_numeric and str(score_suffix or "") == "/100"

    r = 72.0
    circ = 2.0 * math.pi * r
    if is_hundred:
        clamped = max(0.0, min(100.0, num))
        pct = clamped / 100.0
        ring_color = _audit_score_color(clamped)
        dash_offset = circ * (1.0 - pct)
        center_text = f"{clamped:g}"
        if clamped >= 80:
            status_text, pill_bg, pill_fg = "Strong Foundation", "#f0fdf4", "#2d6a4f"
        elif clamped >= 50:
            status_text, pill_bg, pill_fg = "Needs Optimization", "#fdf8ef", "#d4740e"
        else:
            status_text, pill_bg, pill_fg = "Critical Issues", "#fef2f2", "#c53030"
    elif is_numeric:
        ring_color = accent
        dash_offset = circ * 0.22
        center_text = str(score)
        status_text = str(score_label or "Summary Metric")
        pill_bg, pill_fg = "#f0f4f8", accent
    else:
        ring_color = "#cbd5e1"
        dash_offset = circ
        center_text = str(score)
        status_text = str(score_label or "Score")
        pill_bg, pill_fg = "#f1f5f9", "#4a5568"

    partial_html = ""
    if partial:
        status_text, pill_bg, pill_fg = partial["label"].capitalize(), "#fdf8ef", "#9a5209"
        partial_html = (
            f'  <div style="font-size: 7.5pt; color: #4a5568; margin-top: 1.5mm;">Not measured: '
            f'{escape(", ".join(partial["unmeasured"]))}</div>\n'
        )

    font_sz = 36 if len(center_text) <= 4 else (28 if len(center_text) <= 6 else 22)
    text_y = 95 if is_hundred else 100
    arc_svg = ""
    if dash_offset < circ:
        arc_svg = (
            f'    <circle cx="90" cy="90" r="{r:.0f}" fill="none" stroke="{ring_color}" '
            f'stroke-width="14" stroke-linecap="round" '
            f'stroke-dasharray="{circ:.2f}" stroke-dashoffset="{dash_offset:.2f}" '
            f'transform="rotate(-90 90 90)" />\n'
        )
    sub_unit_svg = (
        '    <text x="90" y="117" font-size="13" text-anchor="middle" fill="#6b7280">/100</text>\n'
        if is_hundred
        else ""
    )

    if is_hundred:
        label_html = (
            f'  <div class="cover-ring-label">{escape(str(score_label or "SEO Health Score"))}</div>\n'
        )
        badge_html = (
            f'  <div class="cover-status-pill" style="background: {pill_bg}; color: {pill_fg}; '
            f'border: 1px solid {pill_fg};">{escape(status_text)}</div>\n'
        )
    else:
        label_html = (
            f'  <div class="cover-ring-label">{escape(str(score_label or "Summary Metric"))}: '
            f'{escape(center_text)}</div>\n'
        )
        badge_html = ""

    aria = escape(
        f"{score_label or 'Score'}: {center_text}{'/100' if is_hundred else ''}"
        + (f" ({partial['label']})" if partial else "")
    )
    return (
        f'  <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 180 180" '
        f'style="width: 42mm; height: 42mm; display: block; margin: 0 auto;" '
        f'role="img" aria-label="{aria}">\n'
        f'    <circle cx="90" cy="90" r="{r:.0f}" fill="none" stroke="#e2e8f0" stroke-width="14" />\n'
        f'{arc_svg}'
        f'    <text x="90" y="{text_y}" font-size="{font_sz}" font-weight="bold" '
        f'text-anchor="middle" fill="#1a1a2e">{escape(center_text)}</text>\n'
        f'{sub_unit_svg}'
        f'  </svg>\n'
        f'{label_html}'
        f'{badge_html}'
        f'{partial_html}'
    )


def _build_cover_radar_svg(categories, accent_color="#1e3a5f") -> str:
    """Build an inline SVG category radar/spider chart when >= 3 categories are scored."""
    accent = _sanitize_hex_color(accent_color, default=BRAND["primary"])
    scored = []
    for idx, cat in enumerate(_as_list(categories), 1):
        if not isinstance(cat, dict):
            continue
        num = _to_number(cat.get("score"))
        if num is None:
            continue
        raw_name = str(cat.get("name", f"Category {idx}")).strip()
        short = _RADAR_SHORT_LABELS.get(raw_name.lower())
        if not short:
            short = raw_name if len(raw_name) <= 13 else raw_name[:11].rstrip() + ".."
        scored.append((short, max(0.0, min(100.0, num))))
    if len(scored) < 3:
        return ""
    scored = scored[:8]
    n = len(scored)

    cx, cy = 210.0, 112.0
    radius = 64.0
    label_r = radius + 16.0
    angles = [-math.pi / 2.0 + (2.0 * math.pi * i / n) for i in range(n)]
    ring_label_angle = -math.pi / 2.0 + (math.pi / n)

    parts = [
        '  <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 225" '
        'style="width: 100%; max-width: 112mm; max-height: 58mm; height: auto; display: block; margin: 0 auto;" '
        'role="img" aria-label="Category Score Radar Chart">',
    ]

    for ring_pct in (25, 50, 75, 100):
        rr = radius * (ring_pct / 100.0)
        pts = " ".join(
            f"{cx + rr * math.cos(a):.1f},{cy + rr * math.sin(a):.1f}" for a in angles
        )
        stroke_c = "#cbd5e1" if ring_pct == 100 else "#e2e8f0"
        parts.append(f'    <polygon points="{pts}" fill="none" stroke="{stroke_c}" stroke-width="1" />')
        rx = cx + rr * math.cos(ring_label_angle)
        ry = cy + rr * math.sin(ring_label_angle)
        parts.append(
            f'    <text x="{rx:.1f}" y="{ry + 2.5:.1f}" font-size="7" '
            f'text-anchor="middle" fill="#94a3b8">{ring_pct}</text>'
        )

    for a in angles:
        ox = cx + radius * math.cos(a)
        oy = cy + radius * math.sin(a)
        parts.append(
            f'    <line x1="{cx:.1f}" y1="{cy:.1f}" x2="{ox:.1f}" y2="{oy:.1f}" '
            f'stroke="#e2e8f0" stroke-width="1" />'
        )

    data_pts = []
    vertex_coords = []
    for (_, sc), a in zip(scored, angles):
        vr = radius * (sc / 100.0)
        vx = cx + vr * math.cos(a)
        vy = cy + vr * math.sin(a)
        data_pts.append(f"{vx:.1f},{vy:.1f}")
        vertex_coords.append((vx, vy, sc))

    parts.append(
        f'    <polygon points="{" ".join(data_pts)}" fill="{accent}" '
        f'fill-opacity="0.18" stroke="{accent}" stroke-width="2.2" />'
    )

    for vx, vy, sc in vertex_coords:
        dot_clr = _audit_score_color(sc)
        parts.append(
            f'    <circle cx="{vx:.1f}" cy="{vy:.1f}" r="4" fill="{dot_clr}" '
            f'stroke="#ffffff" stroke-width="1.5" />'
        )

    for (short_lbl, sc), a in zip(scored, angles):
        cos_a = math.cos(a)
        sin_a = math.sin(a)
        lx = cx + label_r * cos_a
        ly = cy + label_r * sin_a
        if abs(cos_a) < 0.22:
            anchor = "middle"
            ly = ly - 4.0 if sin_a < 0 else ly + 9.0
        elif cos_a > 0:
            anchor = "start"
            lx += 2.0
            ly += 3.0
        else:
            anchor = "end"
            lx -= 2.0
            ly += 3.0
        sc_clr = _audit_score_color(sc)
        parts.append(
            f'    <text x="{lx:.1f}" y="{ly:.1f}" font-size="9.5" text-anchor="{anchor}" '
            f'fill="#1e293b">{escape(short_lbl)} '
            f'<tspan font-weight="bold" fill="{sc_clr}">({sc:g})</tspan></text>'
        )

    parts.append("  </svg>")
    return "\n".join(parts)


def _build_cover_fallback_panel(data, categories, meta_items, accent_color="#1e3a5f") -> str:
    """Build a clean right-hand cover summary panel when fewer than 3 scored categories exist."""
    accent = _sanitize_hex_color(accent_color, default=BRAND["primary"])
    data = _as_dict(data)
    bars = []
    for idx, cat in enumerate(_as_list(categories), 1):
        if isinstance(cat, dict):
            num = _to_number(cat.get("score"))
            if num is not None:
                bars.append((str(cat.get("name", f"Category {idx}")), max(0.0, min(100.0, num))))

    if not bars:
        mobile = _mobile_pagespeed(data)
        lh = _lighthouse_scores(mobile)
        for key, lbl in (
            ("performance", "Performance"),
            ("accessibility", "Accessibility"),
            ("best-practices", "Best Practices"),
            ("seo", "SEO"),
        ):
            num = _to_number(lh.get(key))
            if num is not None:
                bars.append((lbl, max(0.0, min(100.0, num))))

    lines = ['  <div class="cover-fallback-panel">']
    if bars:
        lines.append('    <div class="cover-fallback-title">Score Snapshot</div>')
        for lbl, val in bars[:4]:
            clr = _audit_score_color(val)
            lines.append(
                f'    <div class="cover-mini-row">'
                f'<strong>{escape(lbl)}</strong> '
                f'<span style="float: right; font-weight: bold; color: {clr};">{val:g}/100</span>'
                f'<div class="cover-mini-track"><div class="cover-mini-fill" '
                f'style="width: {val:.1f}%; background: {clr};"></div></div></div>'
            )
    else:
        lines.append('    <div class="cover-fallback-title">Report Scope</div>')
        facts = []
        gsc = _as_dict(data.get("gsc")) or (data if "totals" in data else {})
        gsc_totals = _as_dict(gsc.get("totals"))
        if gsc_totals:
            impr = int(round(_to_number(gsc_totals.get("impressions"), 0.0)))
            facts.append(("Impressions", f"{impr:,}"))
            if gsc_totals.get("ctr") is not None:
                facts.append(("CTR", f"{gsc_totals.get('ctr')}%"))
            if gsc.get("row_count") is not None:
                facts.append((f"{_gsc_row_nouns(gsc)[2].title()} Analyzed", str(gsc.get("row_count"))))
        insp = _as_dict(data.get("inspection")) or (data if "summary" in data and "pass" in _as_dict(data.get("summary")) else {})
        insp_sum = _as_dict(insp.get("summary"))
        if insp_sum and ("pass" in insp_sum or "fail" in insp_sum):
            facts.append(("Indexed (PASS)", f"{_to_number(insp_sum.get('pass'), 0.0):g}"))
            facts.append(("Not Indexed (FAIL)", f"{_to_number(insp_sum.get('fail'), 0.0):g}"))
        if not facts and meta_items:
            for idx_m, item in enumerate(meta_items[:3], 1):
                facts.append((f"Detail {idx_m}", str(item)))
        if not facts:
            facts.append(("Format", "Executive SEO Report"))
        for k, v in facts[:4]:
            lines.append(
                f'    <div class="cover-mini-row" style="border-bottom: 1px solid #e5e7eb; padding-bottom: 1.5mm;">'
                f'<span>{escape(str(k))}</span>'
                f'<strong style="float: right; color: {accent};">{escape(str(v))}</strong></div>'
            )
    lines.append("  </div>")
    return "\n".join(lines)


def _count_findings_by_severity(data) -> dict:
    """Count explicit finding severities across all audit categories."""
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0, "total_findings": 0}
    for cat in _as_list(_as_dict(data).get("categories")):
        if not isinstance(cat, dict):
            continue
        for f in _coerce_items(cat.get("findings")):
            counts["total_findings"] += 1
            if not isinstance(f, dict) or not f.get("severity"):
                continue
            s = str(f.get("severity") or "").strip().lower()
            if s in ("critical", "blocker", "p0"):
                counts["critical"] += 1
            elif s in ("high", "p1"):
                counts["high"] += 1
            elif s in ("medium", "moderate", "warn", "warning", "p2"):
                counts["medium"] += 1
            elif s in ("low", "p3"):
                counts["low"] += 1
            elif s in ("info", "informational", "note"):
                counts["info"] += 1
    return counts


def _build_cover_kpi_strip(data, accent_color="#1e3a5f") -> str:
    """Build the 4-tile executive proof strip when audit stats exist."""
    data = _as_dict(data)
    meta = _as_dict(data.get("meta"))
    categories = [c for c in _as_list(data.get("categories")) if isinstance(c, dict)]
    _, kw_items = _extract_section_items(data.get("keyword_opportunities"))
    kw_count = len([x for x in kw_items if isinstance(x, dict)])
    _, paa_items = _extract_section_items(data.get("paa_and_questions"))
    paa_count = len([x for x in paa_items if isinstance(x, dict)])
    fix_count = len(_collect_fix_kit_entries(data))

    action_items_count = 0
    action_plan = data.get("action_plan")
    phases = []
    if isinstance(action_plan, dict):
        phases = _coerce_items(action_plan.get("phases") or action_plan.get("roadmap"))
    elif isinstance(action_plan, list):
        phases = action_plan
    for ph in phases:
        if isinstance(ph, dict):
            action_items_count += len(_coerce_items(ph.get("items") or ph.get("actions")))
        else:
            action_items_count += 1

    pages_crawled = meta.get("pages_crawled")
    has_proof_data = bool(
        pages_crawled is not None or categories or kw_count or paa_count or fix_count or action_items_count
    )
    if not has_proof_data:
        return ""

    accent = _sanitize_hex_color(accent_color, default=BRAND["primary"])
    sev = _count_findings_by_severity(data)

    if pages_crawled is not None:
        pc_num = _to_number(pages_crawled)
        t1_val = f"{int(round(pc_num)):,}" if pc_num is not None else str(pages_crawled)
        t1_lbl = "Pages Crawled"
    else:
        t1_val = str(sum(1 for c in categories if _to_number(c.get("score")) is not None))
        t1_lbl = "Categories Scored"

    if sev["critical"] or sev["high"]:
        t2_val = f'{sev["critical"]}C / {sev["high"]}H'
        t2_lbl = "High / Critical"
        t2_color = BRAND["danger"] if sev["critical"] else BRAND["warning"]
    elif sev["total_findings"] > 0:
        t2_val = str(sev["total_findings"])
        t2_lbl = "Total Findings"
        t2_color = accent
    else:
        t2_val = "0"
        t2_lbl = "High / Critical"
        t2_color = BRAND["success"]

    if kw_count > 0:
        t3_val, t3_lbl = str(kw_count), "Keyword Targets"
    elif paa_count > 0:
        t3_val, t3_lbl = str(paa_count), "Question Targets"
    else:
        t3_val, t3_lbl = "0", "Keyword Targets"

    if fix_count > 0:
        t4_val, t4_lbl = str(fix_count), "Fix Kit Files"
    elif action_items_count > 0:
        t4_val, t4_lbl = str(action_items_count), "Action Plan Items"
    else:
        t4_val, t4_lbl = "0", "Fix Kit Files"

    tiles = [
        (t1_val, t1_lbl, accent),
        (t2_val, t2_lbl, t2_color),
        (t3_val, t3_lbl, accent),
        (t4_val, t4_lbl, BRAND["success"] if fix_count > 0 else accent),
    ]
    lines = ['  <div class="cover-kpi-strip">']
    for val, lbl, val_clr in tiles:
        lines.append(
            f'    <div class="cover-kpi-cell"><div class="cover-kpi-card">'
            f'<div class="cover-kpi-val" style="color: {val_clr};">{escape(val)}</div>'
            f'<div class="cover-kpi-lbl">{escape(lbl)}</div>'
            f'</div></div>'
        )
    lines.append("  </div>")
    return "\n".join(lines)


def _build_cover_takeaway_box(data, accent_color="#1e3a5f") -> str:
    """Build the bottom Executive Takeaway box with clamped verdict and top 3 priorities."""
    summary = _as_dict(_as_dict(data).get("summary"))
    verdict_raw = summary.get("verdict")
    top_findings = _coerce_items(summary.get("top_findings"))
    if not verdict_raw and not top_findings:
        return ""

    accent = _sanitize_hex_color(accent_color, default=BRAND["primary"])
    lines = [
        '  <div class="cover-takeaway">',
        '    <div class="cover-takeaway-title">Executive Takeaway</div>',
    ]
    if verdict_raw:
        verdict = _truncate_sentence(str(verdict_raw), 260)
        lines.append(f'    <p class="cover-verdict">{escape(verdict)}</p>')

    if top_findings:
        lines.append('    <ul class="cover-priority-list">')
        for item in top_findings[:3]:
            raw_title = _truncate_text(str(_finding_title(item)), 90)
            sev_raw = item.get("severity") if isinstance(item, dict) else None
            if sev_raw:
                s = str(sev_raw).strip().lower()
                if s in ("critical", "blocker", "p0"):
                    clr = BRAND["danger"]
                elif s in ("high", "p1"):
                    clr = BRAND["warning"]
                elif s in ("low", "p3"):
                    clr = BRAND["success"]
                else:
                    clr = accent
                sev_fg = _contrast_text_color(clr)
                sev_html = (
                    f'<span class="cover-priority-sev" style="background: {clr}; color: {sev_fg};">'
                    f'{escape(str(sev_raw))}</span>'
                )
            else:
                sev_html = f'<span class="cover-priority-dot" style="background: {accent};"></span>'
            lines.append(f'      <li>{sev_html}{escape(raw_title)}</li>')
        lines.append("    </ul>")

    lines.append("  </div>")
    return "\n".join(lines)


def _build_title_page(
    domain,
    report_title,
    subtitle,
    score=None,
    score_label=None,
    meta_items=None,
    score_suffix="/100",
    audited_url=None,
    show_google_logo=True,
    data=None,
    prepared_by=None,
    client_name=None,
    accent_color="#1e3a5f",
    recheck_date=None,
):
    """Build the clean editorial single-page A4 executive cover."""
    accent = _sanitize_hex_color(accent_color, default=BRAND["primary"])
    author = str(prepared_by).strip() if prepared_by and str(prepared_by).strip() else "Claude SEO"
    client = str(client_name).strip() if client_name and str(client_name).strip() else ""
    data_dict = _as_dict(data)
    summary = _as_dict(data_dict.get("summary"))
    categories = _as_list(data_dict.get("categories"))

    meta_list = [str(m) for m in (meta_items or []) if str(m).strip()]
    date_label = meta_list[0] if meta_list else ""
    right_meta_parts = []
    if date_label:
        right_meta_parts.append(f"Audited {escape(date_label)}")
    if recheck_date:
        recheck_label = _format_audit_date_label(recheck_date)
        if recheck_label:
            right_meta_parts.append(f"Recheck: {escape(recheck_label)}")
    right_meta_html = " | ".join(right_meta_parts)

    subtitle_html = f'    <div class="subtitle">{escape(str(subtitle))}</div>\n' if subtitle else ""

    if client:
        prepared_html = (
            f'    <div class="prepared-by">Prepared for <strong>{escape(client)}</strong> '
            f'| Prepared by <strong>{escape(author)}</strong></div>\n'
        )
    else:
        prepared_html = f'    <div class="prepared-by">Prepared by {escape(author)}</div>\n'

    business_type = summary.get("business_type")
    url_row_parts = []
    if audited_url:
        url_row_parts.append(f'<div class="url">{escape(str(audited_url))}</div>')
    if business_type:
        url_row_parts.append(f'<span class="cover-type-tag">{escape(str(business_type))}</span>')
    url_row_html = (
        f'    <div class="cover-url-row">{" ".join(url_row_parts)}</div>\n'
        if url_row_parts
        else ""
    )

    radar_svg = _build_cover_radar_svg(categories, accent_color=accent)
    right_visual = radar_svg or _build_cover_fallback_panel(
        data_dict, categories, meta_list, accent_color=accent
    )

    if score is not None:
        left_visual = _build_cover_score_ring_svg(
            score,
            score_label=score_label or "Lighthouse Performance Score",
            score_suffix=score_suffix,
            accent_color=accent,
            partial=_partial_score(data_dict) if summary.get("health_score") is not None else None,
        )
        hero_html = (
            '    <div class="cover-hero">\n'
            '      <div class="cover-hero-left">\n'
            f'{left_visual}'
            '      </div>\n'
            '      <div class="cover-hero-right">\n'
            f'{right_visual}\n'
            '      </div>\n'
            '    </div>\n'
        )
    elif radar_svg:
        hero_html = (
            '    <div class="cover-hero">\n'
            '      <div class="cover-hero-right" style="width: 100%; padding-left: 0;">\n'
            f'{radar_svg}\n'
            '      </div>\n'
            '    </div>\n'
        )
    else:
        hero_html = ""

    kpi_html = _build_cover_kpi_strip(data_dict, accent_color=accent)
    takeaway_html = _build_cover_takeaway_box(data_dict, accent_color=accent)

    footer_left_parts = [f"Prepared by {escape(author)}", escape(str(domain))]
    for item in meta_list:
        footer_left_parts.append(escape(item))
    footer_left_html = " | ".join(footer_left_parts)

    google_logo_path = GOOGLE_LOGO_PATH
    footer_right_html = ""
    if show_google_logo and google_logo_path.exists():
        footer_right_html = (
            f'<img src="{_file_uri(google_logo_path)}" data-asset="google_logo.png" '
            f'style="height: 16px; opacity: 0.75; vertical-align: middle;" alt="Google">'
            f'<span style="font-size: 7pt; color: #6b7280; margin-left: 4px; '
            f'vertical-align: middle;">Powered by Google APIs</span>'
        )

    return (
        f'\n<!-- {"=" * 55} TITLE PAGE {"=" * 3} -->\n'
        f'<div class="title-page">\n'
        f'  <div class="cover-gold-rule"></div>\n'
        f'  <div class="cover-inner">\n'
        f'    <div class="cover-meta-row">\n'
        f'      <div class="cover-meta-left"><span class="badge">{escape(str(report_title))}</span></div>\n'
        f'      <div class="cover-meta-right">{right_meta_html}</div>\n'
        f'    </div>\n'
        f'    <h1>{escape(str(domain))}</h1>\n'
        f'{subtitle_html}'
        f'{prepared_html}'
        f'{url_row_html}'
        f'{hero_html}'
        f'{kpi_html}\n'
        f'{takeaway_html}\n'
        f'    <div class="cover-footer">\n'
        f'      <div class="cover-footer-left">{footer_left_html}</div>\n'
        f'      <div class="cover-footer-right">{footer_right_html}</div>\n'
        f'    </div>\n'
        f'  </div>\n'
        f'</div>\n'
    )


def _build_toc(sections_info):
    """
    Build a Table of Contents page with section links and print page counters.

    sections_info: list of dicts with unescaped keys 'num', 'title',
                   'score' (optional), and 'subs' (list of subtitle strings).
    """
    items = []
    for sec in _as_list(sections_info):
        sec = _as_dict(sec)
        num_str = escape(str(sec.get("num", "")))
        title_str = escape(str(sec.get("title", "")))
        score_html = ""
        if sec.get("score") is not None:
            cls = _score_class(sec["score"])
            score_html = f' <span class="toc-score {cls}">{escape(str(sec["score"]))}</span>'
        items.append(
            f'    <li class="toc-section">'
            f'<a class="toc-link" href="#sec-{num_str}">{num_str}. {title_str}</a>{score_html}'
            f'</li>'
        )
        for sub in _as_list(sec.get("subs")):
            items.append(f'    <li class="toc-sub"><span>{escape(str(sub))}</span></li>')

    items_html = "\n".join(items)
    return (
        f'\n<!-- {"=" * 55} TABLE OF CONTENTS {"=" * 3} -->\n'
        f'<div class="toc-page">\n'
        f'  <h2>Table of Contents</h2>\n'
        f'  <ul class="toc-list">\n'
        f'{items_html}\n'
        f'  </ul>\n'
        f'</div>\n'
    )


def _coerce_items(value):
    """Return a list for scalar-or-list audit fields."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _finding_title(item):
    if isinstance(item, dict):
        return item.get("title") or item.get("issue") or item.get("name") or "Finding"
    return str(item)


def _finding_severity(item):
    if isinstance(item, dict):
        return str(item.get("severity", "Info"))
    return "Info"


def _finding_description(item):
    if isinstance(item, dict):
        return item.get("description") or item.get("details") or item.get("evidence") or ""
    return ""


_DEFAULT_CATEGORY_WEIGHTS = {
    "technical seo": 22.0,
    "content quality": 23.0,
    "on-page seo": 20.0,
    "schema / structured data": 10.0,
    "schema & structured data": 10.0,
    "schema": 10.0,
    "performance (cwv)": 10.0,
    "performance": 10.0,
    "ai search readiness": 10.0,
    "images": 5.0,
}


def _categories_use_fraction_weights(categories) -> bool:
    """Return True when a category list uses fractional weights (sum <= 2.0 and no '%' suffix)."""
    raw_weights = []
    for cat in _as_list(categories):
        if not isinstance(cat, dict):
            continue
        raw = cat.get("weight")
        if raw is None:
            continue
        if "%" in str(raw):
            return False
        num = _to_number(raw)
        if num is not None:
            raw_weights.append(num)
    if not raw_weights:
        return False
    return sum(raw_weights) <= 2.0


def _category_weight_pct(category: dict, is_fraction_scale: Optional[bool] = None) -> Optional[float]:
    """Normalize a category weight (0.22, 22, or '22%') to percentage points."""
    raw = category.get("weight")
    if raw is not None:
        num = _to_number(raw)
        if num is not None:
            if "%" in str(raw):
                return num
            if is_fraction_scale is not None:
                return num * 100.0 if is_fraction_scale else num
            return num * 100.0 if 0 < num <= 1.0 else num
    name_key = str(category.get("name", "")).strip().lower()
    return _DEFAULT_CATEGORY_WEIGHTS.get(name_key)


def _partial_score(data) -> Optional[dict]:
    """Coverage of the SEO Health Score when a category was not measured, else None.

    Returns ``label`` ("partial, 90% of the weight measured") and ``unmeasured``
    (category names). The categories decide, not a label stored in the data.
    """
    cats = [c for c in _as_list(_as_dict(data).get("categories")) if isinstance(c, dict)]
    if not cats:
        return None
    use_fraction = _categories_use_fraction_weights(cats)
    names = [str(c.get("name") or f"Category {i}") for i, c in enumerate(cats, 1)]
    scores = [_to_number(c.get("score")) for c in cats]
    if _audit_score is not None:
        weighted = [
            {"name": n, "score": sc, "weight": _category_weight_pct(c, is_fraction_scale=use_fraction)}
            for n, sc, c in zip(names, scores, cats)
        ]
        try:
            result = _audit_score.compute_score(weighted)
        except _audit_score.ScoreError:
            pass
        else:
            if not result["unmeasured_categories"]:
                return None
            return {"label": result["score_label"], "unmeasured": result["unmeasured_categories"]}
    unmeasured = [n for n, sc in zip(names, scores) if sc is None]
    if not unmeasured:
        return None
    return {"label": "partial, share of the weight measured is unknown", "unmeasured": unmeasured}


def _build_category_score_svg(categories, accent_color="#1e3a5f") -> str:
    """Build an infinite-DPI inline SVG horizontal bar chart for audit category scores."""
    accent = _sanitize_hex_color(accent_color, default=BRAND["primary"])
    cat_list = [c for c in _as_list(categories) if isinstance(c, dict)]
    use_fraction = _categories_use_fraction_weights(cat_list)
    scored = []
    for idx, cat in enumerate(cat_list, 1):
        num = _to_number(cat.get("score"))
        if num is None:
            continue
        score = max(0.0, min(100.0, num))
        name = str(cat.get("name", f"Category {idx}"))
        weight = _category_weight_pct(cat, is_fraction_scale=use_fraction)
        scored.append((name, score, weight))
    if not scored:
        return ""

    row_h = 26
    top_pad = 18
    bottom_pad = 18
    width = 680
    label_x = 12
    bar_x = 220
    bar_w = 370
    score_x = 602
    height = top_pad + len(scored) * row_h + bottom_pad

    svg_parts = [
        '<div class="svg-chart-wrap">',
        f'  <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" role="img" aria-label="Category Score Breakdown">',
        f'    <text x="{label_x}" y="13" font-size="11" font-weight="bold" fill="{accent}">Category</text>',
        f'    <text x="{bar_x}" y="13" font-size="11" font-weight="bold" fill="{accent}">Score (0-100)</text>',
        f'    <text x="{score_x}" y="13" font-size="11" font-weight="bold" fill="{accent}">Result</text>',
    ]
    # 80-point target guide line
    guide_x = bar_x + bar_w * 0.80
    svg_parts.append(
        f'    <line x1="{guide_x:.1f}" y1="{top_pad}" x2="{guide_x:.1f}" '
        f'y2="{top_pad + len(scored) * row_h}" stroke="#94a3b8" stroke-width="1" stroke-dasharray="3,3" />'
    )
    svg_parts.append(
        f'    <text x="{guide_x:.1f}" y="{height - 4}" font-size="9" text-anchor="middle" fill="#6b7280">Target (80)</text>'
    )

    for i, (name, score, weight) in enumerate(scored):
        y = top_pad + i * row_h
        cy = y + 14
        short_name = name if len(name) <= 26 else name[:23] + "..."
        label_txt = f"{short_name} ({weight:g}%)" if weight is not None else short_name
        fill_w = max(2.0, (score / 100.0) * bar_w)
        bar_color = _audit_score_color(score)
        svg_parts.append(
            f'    <text x="{label_x}" y="{cy}" font-size="10.5" fill="#1e293b">{escape(label_txt)}</text>'
        )
        svg_parts.append(
            f'    <rect x="{bar_x}" y="{y + 4}" width="{bar_w}" height="13" rx="3.5" fill="#e2e8f0" />'
        )
        svg_parts.append(
            f'    <rect x="{bar_x}" y="{y + 4}" width="{fill_w:.1f}" height="13" rx="3.5" fill="{bar_color}" />'
        )
        svg_parts.append(
            f'    <text x="{score_x}" y="{cy}" font-size="10.5" font-weight="bold" fill="{bar_color}">{score:g}/100</text>'
        )

    svg_parts.append('  </svg>')
    svg_parts.append('  <div class="chart-caption">Category Score Breakdown (inline vector chart; dashed line marks the 80/100 target).</div>')
    svg_parts.append('</div>')
    return "\n".join(svg_parts)


def _quadrant_impact_score(item: dict, severity: str, phase_idx: Optional[int]) -> float:
    """Map finding/action impact or severity to a 0-100 vertical score."""
    raw = item.get("impact")
    if raw is not None:
        num = _to_number(raw)
        if num is not None:
            if 0 < num <= 5:
                return max(12.0, min(92.0, 12.0 + (num - 1.0) * 20.0))
            return max(10.0, min(95.0, num))
        txt = str(raw).strip().lower()
        if any(k in txt for k in ("critical", "very high", "blocker")):
            return 90.0
        if "high" in txt:
            return 76.0
        if any(k in txt for k in ("medium", "moderate")):
            return 44.0
        if "low" in txt:
            return 24.0

    sev = str(severity or "").strip().lower()
    if sev in ("critical", "blocker", "p0"):
        return 88.0
    if sev in ("high", "p1"):
        return 74.0
    if sev in ("medium", "moderate", "warn", "warning", "p2"):
        return 42.0
    if sev in ("low", "p3"):
        return 22.0

    if phase_idx == 1:
        return 82.0
    if phase_idx == 2:
        return 68.0
    if phase_idx == 3:
        return 40.0
    if phase_idx is not None and phase_idx >= 4:
        return 24.0
    return 64.0


_NON_ISSUE_RE = re.compile(r"(?i)^(?:no\s+critical|none\s+found|0\s+critical)\b")
_EFFORT_LOW_RE = re.compile(r"\b(?:mins?|minutes?|trivial|quick|xs|low|small|1\s*hrs?|1\s*hour)\b")
_EFFORT_HIGH_RE = re.compile(r"\b(?:weeks?|months?|sprints?|major|xl|high|large)\b")
_EFFORT_MED_RE = re.compile(r"\b(?:half[\s-]day|days?|moderate|medium)\b")
_EFFORT_HOURS_COUNT_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(?:-\s*(\d+(?:\.\d+)?)\s*)?(?:hours?|hrs?)\b"
)
_EFFORT_HOUR_WORD_RE = re.compile(r"\b(?:hours?|hrs?)\b")
_LOW_EFFORT_TITLE_RE = re.compile(
    r"(?<![a-z0-9])(?:canonical|meta|title|robots|alt|redirect|llms\.txt|"
    r"schema|json-ld|sitemap|tag|compress|faq|header)(?![a-z0-9])"
)


def _quadrant_effort_score(item: dict, title: str, severity: str, phase_idx: Optional[int]) -> float:
    """Map finding/action effort or phase hints to a 0-100 horizontal score (lower = easier)."""
    raw = item.get("effort")
    if raw is not None:
        num = _to_number(raw)
        if num is not None:
            if 0 < num <= 5:
                return max(12.0, min(92.0, 12.0 + (num - 1.0) * 20.0))
            return max(10.0, min(95.0, num))
        txt = str(raw).strip().lower()
        hrs_match = _EFFORT_HOURS_COUNT_RE.search(txt)
        if hrs_match:
            hrs = float(hrs_match.group(2) or hrs_match.group(1))
            if hrs <= 2.0:
                return 24.0
            if hrs <= 6.0:
                return 42.0
            if hrs < 16.0:
                return 62.0
            return 78.0
        if _EFFORT_LOW_RE.search(txt):
            return 24.0
        if _EFFORT_HIGH_RE.search(txt):
            return 78.0
        if _EFFORT_MED_RE.search(txt):
            return 62.0
        if _EFFORT_HOUR_WORD_RE.search(txt):
            return 42.0

    if phase_idx == 1:
        return 26.0
    if phase_idx == 2:
        return 64.0
    if phase_idx == 3:
        return 72.0
    if phase_idx is not None and phase_idx >= 4:
        return 82.0

    title_l = str(title or "").lower()
    if _LOW_EFFORT_TITLE_RE.search(title_l):
        return 28.0

    sev = str(severity or "").strip().lower()
    if sev in ("critical", "blocker", "p0"):
        return 34.0
    if sev in ("high", "p1"):
        return 68.0
    if sev in ("medium", "moderate", "warn", "warning", "p2"):
        return 38.0
    return 70.0


def _quadrant_label(impact: float, effort: float) -> str:
    """Return the 2x2 quadrant name for an (impact, effort) pair."""
    if impact >= 50.0 and effort < 50.0:
        return "Quick Wins"
    if impact >= 50.0 and effort >= 50.0:
        return "Strategic Bets"
    if impact < 50.0 and effort < 50.0:
        return "Fill-Ins"
    return "Low Priority"


def _collect_quadrant_items(data: dict, max_items: int = 10) -> list:
    """Collect deduplicated findings and action-plan items for the 2x2 prioritization matrix."""
    data = _as_dict(data)
    collected = []
    seen_titles = set()

    def _add(title_raw, severity="", item_dict=None, phase_idx=None):
        title = " ".join(str(title_raw or "").split()).strip()
        if not title or _NON_ISSUE_RE.search(title):
            return
        norm = title.lower()
        if norm in seen_titles:
            return
        seen_titles.add(norm)
        meta_d = item_dict if isinstance(item_dict, dict) else {}
        has_structured = bool(
            (meta_d.get("severity") or meta_d.get("priority"))
            and (meta_d.get("effort") or phase_idx is not None)
        )
        impact = _quadrant_impact_score(meta_d, severity, phase_idx)
        effort = _quadrant_effort_score(meta_d, title, severity, phase_idx)
        collected.append({
            "title": title,
            "severity": str(severity or ""),
            "impact": impact,
            "effort": effort,
            "quadrant": _quadrant_label(impact, effort),
            "_structured": 1 if has_structured else 0,
        })

    for cat in _as_list(data.get("categories")):
        if not isinstance(cat, dict):
            continue
        for f in _coerce_items(cat.get("findings")):
            if isinstance(f, dict):
                _add(_finding_title(f), f.get("severity") or "", f, None)
            else:
                _add(str(f), "", {}, None)

    action_plan = data.get("action_plan")
    phases = []
    if isinstance(action_plan, dict):
        phases = _coerce_items(action_plan.get("phases") or action_plan.get("roadmap"))
    elif isinstance(action_plan, list):
        phases = action_plan
    for p_idx, phase in enumerate(phases, 1):
        if isinstance(phase, dict):
            p_items = _coerce_items(phase.get("items") or phase.get("actions"))
        else:
            p_items = [phase]
        for item in p_items:
            if isinstance(item, dict):
                title = item.get("title") or item.get("action") or item.get("item") or ""
                sev = item.get("priority") or item.get("severity") or ""
                _add(title, sev, item, p_idx)
            else:
                _add(str(item), "", {}, p_idx)

    summary = _as_dict(data.get("summary"))
    for item in _coerce_items(summary.get("top_findings")):
        if isinstance(item, dict):
            _add(_finding_title(item), item.get("severity") or "", item, None)
        else:
            _add(str(item), "", {}, None)

    # Prefer structured findings and balance selection across populated quadrants.
    quadrant_order = ("Quick Wins", "Strategic Bets", "Fill-Ins", "Low Priority")
    buckets = {q: [] for q in quadrant_order}
    for entry in collected:
        buckets[entry["quadrant"]].append(entry)
    for q in quadrant_order:
        buckets[q].sort(key=lambda x: (-x["_structured"], -x["impact"], x["effort"], x["title"].lower()))

    selected = []
    while len(selected) < max_items:
        picked_in_round = False
        for q in quadrant_order:
            if buckets[q] and len(selected) < max_items:
                selected.append(buckets[q].pop(0))
                picked_in_round = True
        if not picked_in_round:
            break

    selected.sort(key=lambda x: (-x["impact"], x["effort"], x["title"].lower()))
    for entry in selected:
        entry.pop("_structured", None)
    return selected


def _build_effort_impact_quadrant_svg(data: dict, accent_color="#1e3a5f") -> str:
    """Build an infinite-DPI inline SVG 2x2 Effort vs. Impact Prioritization Quadrant."""
    accent = _sanitize_hex_color(accent_color, default=BRAND["primary"])
    items = _collect_quadrant_items(data, max_items=10)
    if not items:
        return ""

    width = 680
    height = 336
    x0, y0 = 66.0, 26.0
    plot_w, plot_h = 588.0, 260.0
    mid_x = x0 + plot_w / 2.0
    mid_y = y0 + plot_h / 2.0
    half_w = plot_w / 2.0
    half_h = plot_h / 2.0

    # Place dots inside their quadrant bounds with deterministic collision avoidance + grid fallback.
    placed = []
    offsets = [
        (0, 0), (24, 0), (-24, 0), (0, 24), (0, -24),
        (24, 24), (-24, 24), (24, -24), (-24, -24), (44, 0), (-44, 0),
    ]
    min_dist_sq = 24.0 ** 2
    for idx, item in enumerate(items, 1):
        imp = max(8.0, min(92.0, item["impact"]))
        eff = max(8.0, min(92.0, item["effort"]))
        raw_cx = x0 + (eff / 100.0) * plot_w
        raw_cy = y0 + ((100.0 - imp) / 100.0) * plot_h

        # Keep each dot strictly within its quadrant padding (avoiding corner labels).
        q_min_x = (x0 + 18.0) if eff < 50.0 else (mid_x + 18.0)
        q_max_x = (mid_x - 18.0) if eff < 50.0 else (x0 + plot_w - 18.0)
        q_min_y = (y0 + 44.0) if imp >= 50.0 else (mid_y + 44.0)
        q_max_y = (mid_y - 16.0) if imp >= 50.0 else (y0 + plot_h - 16.0)

        best_cx = max(q_min_x, min(q_max_x, raw_cx))
        best_cy = max(q_min_y, min(q_max_y, raw_cy))
        found_slot = False
        for dx, dy in offsets:
            cand_x = max(q_min_x, min(q_max_x, raw_cx + dx))
            cand_y = max(q_min_y, min(q_max_y, raw_cy + dy))
            if all(((cand_x - px) ** 2 + (cand_y - py) ** 2) >= min_dist_sq for px, py in placed):
                best_cx, best_cy = cand_x, cand_y
                found_slot = True
                break
        if not found_slot:
            # Deterministic grid sweep inside quadrant bounds so 4+ items never stack on dot #1.
            grid_candidates = []
            gy = q_min_y
            while gy <= q_max_y + 0.1:
                gx = q_min_x
                while gx <= q_max_x + 0.1:
                    dist_target = (gx - raw_cx) ** 2 + (gy - raw_cy) ** 2
                    min_sep = min(((gx - px) ** 2 + (gy - py) ** 2) for px, py in placed) if placed else float("inf")
                    grid_candidates.append((gx, gy, dist_target, min_sep))
                    gx += 24.0
                gy += 24.0
            valid_grid = [c for c in grid_candidates if c[3] >= min_dist_sq]
            if valid_grid:
                valid_grid.sort(key=lambda c: (c[2], c[1], c[0]))
                best_cx, best_cy = valid_grid[0][0], valid_grid[0][1]
            elif grid_candidates:
                grid_candidates.sort(key=lambda c: (-c[3], c[2], c[1], c[0]))
                best_cx, best_cy = grid_candidates[0][0], grid_candidates[0][1]
        placed.append((best_cx, best_cy))
        item["cx"] = best_cx
        item["cy"] = best_cy
        item["num"] = idx

    def _dot_color(item_d: dict) -> str:
        sev = str(item_d.get("severity") or "").strip().lower()
        if sev in ("critical", "blocker", "p0"):
            return BRAND["danger"]
        if sev in ("high", "p1"):
            return BRAND["warning"]
        if sev in ("low", "p3"):
            return BRAND["success"]
        return accent

    svg_parts = [
        '<div class="svg-chart-wrap">',
        f'  <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" role="img" aria-label="Effort vs. Impact Prioritization Quadrant">',
        f'    <rect x="{x0:.1f}" y="{y0:.1f}" width="{half_w:.1f}" height="{half_h:.1f}" fill="#f0fdf4" />',
        f'    <rect x="{mid_x:.1f}" y="{y0:.1f}" width="{half_w:.1f}" height="{half_h:.1f}" fill="#fdf8ef" />',
        f'    <rect x="{x0:.1f}" y="{mid_y:.1f}" width="{half_w:.1f}" height="{half_h:.1f}" fill="#f0f4f8" />',
        f'    <rect x="{mid_x:.1f}" y="{mid_y:.1f}" width="{half_w:.1f}" height="{half_h:.1f}" fill="#f8fafc" />',
        f'    <rect x="{x0:.1f}" y="{y0:.1f}" width="{plot_w:.1f}" height="{plot_h:.1f}" fill="none" stroke="#cbd5e1" stroke-width="1.2" />',
        f'    <line x1="{mid_x:.1f}" y1="{y0:.1f}" x2="{mid_x:.1f}" y2="{y0 + plot_h:.1f}" stroke="#94a3b8" stroke-width="1.2" stroke-dasharray="4,3" />',
        f'    <line x1="{x0:.1f}" y1="{mid_y:.1f}" x2="{x0 + plot_w:.1f}" y2="{mid_y:.1f}" stroke="#94a3b8" stroke-width="1.2" stroke-dasharray="4,3" />',
        f'    <text x="{x0 + 10:.1f}" y="{y0 + 16:.1f}" font-size="11" font-weight="bold" fill="#2d6a4f">Quick Wins</text>',
        f'    <text x="{x0 + 10:.1f}" y="{y0 + 28:.1f}" font-size="8.5" fill="#4a5568">High Impact / Low Effort</text>',
        f'    <text x="{mid_x + 10:.1f}" y="{y0 + 16:.1f}" font-size="11" font-weight="bold" fill="#b8860b">Strategic Bets</text>',
        f'    <text x="{mid_x + 10:.1f}" y="{y0 + 28:.1f}" font-size="8.5" fill="#4a5568">High Impact / High Effort</text>',
        f'    <text x="{x0 + 10:.1f}" y="{mid_y + 16:.1f}" font-size="11" font-weight="bold" fill="{accent}">Fill-Ins</text>',
        f'    <text x="{x0 + 10:.1f}" y="{mid_y + 28:.1f}" font-size="8.5" fill="#4a5568">Low Impact / Low Effort</text>',
        f'    <text x="{mid_x + 10:.1f}" y="{mid_y + 16:.1f}" font-size="11" font-weight="bold" fill="#6b7280">Low Priority</text>',
        f'    <text x="{mid_x + 10:.1f}" y="{mid_y + 28:.1f}" font-size="8.5" fill="#6b7280">Low Impact / High Effort</text>',
        f'    <text x="{x0:.1f}" y="{y0 + plot_h + 18:.1f}" font-size="9.5" fill="#4a5568">Low Effort</text>',
        f'    <text x="{mid_x:.1f}" y="{y0 + plot_h + 34:.1f}" font-size="11" font-weight="bold" text-anchor="middle" fill="{accent}">Implementation Effort</text>',
        f'    <text x="{x0 + plot_w:.1f}" y="{y0 + plot_h + 18:.1f}" font-size="9.5" text-anchor="end" fill="#4a5568">High Effort</text>',
        f'    <text x="18" y="{mid_y:.1f}" font-size="11" font-weight="bold" text-anchor="middle" fill="{accent}" transform="rotate(-90 18 {mid_y:.1f})">Expected Impact</text>',
        f'    <text x="{x0 - 8:.1f}" y="{y0 + 12:.1f}" font-size="9" text-anchor="end" fill="#4a5568">High</text>',
        f'    <text x="{x0 - 8:.1f}" y="{y0 + plot_h - 4:.1f}" font-size="9" text-anchor="end" fill="#4a5568">Low</text>',
    ]

    for item in items:
        clr = _dot_color(item)
        dot_fg = _contrast_text_color(clr)
        cx, cy = item["cx"], item["cy"]
        svg_parts.append(
            f'    <circle cx="{cx:.1f}" cy="{cy:.1f}" r="11" fill="{clr}" stroke="#ffffff" stroke-width="1.5" />'
        )
        svg_parts.append(
            f'    <text x="{cx:.1f}" y="{cy + 4:.1f}" font-size="10" font-weight="bold" '
            f'text-anchor="middle" fill="{dot_fg}">{item["num"]}</text>'
        )

    svg_parts.append('  </svg>')
    svg_parts.append('  <ol class="quadrant-legend">')
    for item in items:
        clr = _dot_color(item)
        dot_fg = _contrast_text_color(clr)
        short_title = item["title"] if len(item["title"]) <= 90 else item["title"][:87] + "..."
        sev_bit = f' ({escape(item["severity"])})' if item["severity"] else ""
        svg_parts.append(
            f'    <li><span class="quadrant-num" style="background: {clr}; color: {dot_fg};">{item["num"]}</span>'
            f'{escape(short_title)}{sev_bit}'
            f'<span class="quadrant-tag">{escape(item["quadrant"])}</span></li>'
        )
    svg_parts.append('  </ol>')
    svg_parts.append('  <div class="chart-caption">Effort vs. Impact Prioritization Quadrant (numbered markers correspond to the legend above).</div>')
    svg_parts.append('</div>')
    return "\n".join(svg_parts)


def _build_weighted_score_table(categories, summary=None) -> str:
    """Build a weighted score breakdown table; unmeasured categories are listed without points."""
    all_cats = [c for c in _as_list(categories) if isinstance(c, dict)]
    cats = [c for c in all_cats if _to_number(c.get("score")) is not None]
    if not cats:
        return ""
    use_fraction = _categories_use_fraction_weights(all_cats)
    partial = _partial_score({"categories": all_cats})
    lines = [
        '  <table class="compact-table">',
        '    <thead>',
        '      <tr><th>Category</th><th class="num">Score</th><th class="num">Weight</th>'
        '<th class="num">Weighted Pts</th><th>Status</th><th class="num">Findings</th></tr>',
        '    </thead>',
        '    <tbody>',
    ]
    total_weight = 0.0
    total_weighted = 0.0
    total_findings = 0
    any_weight = False
    for idx, cat in enumerate(cats, 1):
        name = str(cat.get("name", f"Category {idx}"))
        score = _to_number(cat.get("score"), 0.0)
        weight = _category_weight_pct(cat, is_fraction_scale=use_fraction)
        if weight is not None:
            any_weight = True
            total_weight += weight
            weighted_pts = (score * weight) / 100.0
            total_weighted += weighted_pts
            weight_str = f"{weight:g}%"
            weighted_str = f"{weighted_pts:.1f}"
        else:
            weight_str = "n/a"
            weighted_str = "n/a"
        cls = "status-pass" if score >= 80 else ("status-warn" if score >= 50 else "status-fail")
        status_label = "Good" if score >= 80 else ("Needs Work" if score >= 50 else "Poor")
        finding_count = len(_coerce_items(cat.get("findings")))
        total_findings += finding_count
        lines.append(
            f'      <tr><td>{escape(name)}</td><td class="num {cls}">{score:g}/100</td>'
            f'<td class="num">{weight_str}</td><td class="num">{weighted_str}</td>'
            f'<td class="{cls}">{status_label}</td><td class="num">{finding_count}</td></tr>'
        )
    unscored = {
        str(c.get("name") or f"Category {i}"): c
        for i, c in enumerate(all_cats, 1)
        if _to_number(c.get("score")) is None
    }
    for name in partial["unmeasured"] if partial else ():
        cat = unscored.get(name)
        weight = _category_weight_pct(cat, is_fraction_scale=use_fraction) if cat else None
        weight_str = f"{weight:g}%" if weight is not None else "n/a"
        finding_count = len(_coerce_items(cat.get("findings"))) if cat else 0
        total_findings += finding_count
        lines.append(
            f'      <tr><td>{escape(name)}</td><td class="num">Not measured</td>'
            f'<td class="num">{weight_str}</td><td class="num">n/a</td>'
            f'<td>Left out of the score</td><td class="num">{finding_count}</td></tr>'
        )
    overall_label = f"Weighted Overall ({partial['label']})" if partial else "Weighted Overall"
    if any_weight and total_weight > 0:
        overall = _to_number(_as_dict(summary).get("health_score"))
        if overall is None:
            overall = round((total_weighted / total_weight) * 100.0, 1)
        overall_cls = "status-pass" if overall >= 80 else ("status-warn" if overall >= 50 else "status-fail")
        lines.append(
            f'      <tr><td><strong>{escape(overall_label)}</strong></td>'
            f'<td class="num {overall_cls}"><strong>{overall:g}/100</strong></td>'
            f'<td class="num"><strong>{total_weight:g}%</strong></td>'
            f'<td class="num"><strong>{total_weighted:.1f}</strong></td>'
            f'<td class="{overall_cls}"><strong>Summary</strong></td>'
            f'<td class="num"><strong>{total_findings}</strong></td></tr>'
        )
    lines.append('    </tbody>')
    lines.append('  </table>')
    return "\n".join(lines)


def _build_severity_distribution_svg(data, accent_color="#1e3a5f") -> str:
    """Build an inline SVG stacked horizontal severity distribution bar across all audit categories."""
    accent = _sanitize_hex_color(accent_color, default=BRAND["primary"])
    counts = _count_findings_by_severity(data)
    buckets = [
        ("Critical", counts["critical"], "#c53030"),
        ("High", counts["high"], "#d4740e"),
        ("Medium", counts["medium"], accent),
        ("Low", counts["low"], "#2d6a4f"),
    ]
    if counts["info"] > 0:
        buckets.append(("Info", counts["info"], "#94a3b8"))
    assigned = counts["critical"] + counts["high"] + counts["medium"] + counts["low"] + counts["info"]
    unassigned = max(0, counts["total_findings"] - assigned)
    if unassigned > 0:
        buckets.append(("Unassigned", unassigned, "#64748b"))

    total = sum(cnt for _, cnt, _ in buckets)
    if total <= 0:
        return ""

    width, height = 680, 88
    bar_x, bar_y, bar_w, bar_h = 12.0, 26.0, 656.0, 24.0
    parts = [
        '<div class="svg-chart-wrap">',
        f'  <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" role="img" aria-label="Findings Severity Distribution">',
        f'    <text x="12" y="16" font-size="11" font-weight="bold" fill="{accent}">Findings Severity Distribution</text>',
        f'    <text x="668" y="16" font-size="10" font-weight="bold" text-anchor="end" fill="#4a5568">Total: {total}</text>',
        f'    <rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="5" fill="#e2e8f0" />',
    ]

    cur_x = bar_x
    non_zero = [(lbl, cnt, clr) for lbl, cnt, clr in buckets if cnt > 0]
    for idx, (_, cnt, clr) in enumerate(non_zero):
        seg_w = (cnt / total) * bar_w
        if idx == len(non_zero) - 1:
            seg_w = max(0.0, (bar_x + bar_w) - cur_x)
        rx = "5" if len(non_zero) == 1 else "2"
        parts.append(
            f'    <rect x="{cur_x:.1f}" y="{bar_y:.1f}" width="{seg_w:.1f}" height="{bar_h:.1f}" rx="{rx}" fill="{clr}" />'
        )
        if seg_w >= 34.0:
            seg_fg = _contrast_text_color(clr)
            parts.append(
                f'    <text x="{cur_x + seg_w / 2.0:.1f}" y="{bar_y + 15.5:.1f}" '
                f'font-size="10" font-weight="bold" text-anchor="middle" fill="{seg_fg}">{cnt}</text>'
            )
        cur_x += seg_w

    legend_items = [(lbl, cnt, clr) for lbl, cnt, clr in buckets] + [("Total", total, "#1a1a2e")]
    step = bar_w / max(1, len(legend_items))
    for idx, (lbl, cnt, clr) in enumerate(legend_items):
        lx = bar_x + idx * step
        parts.append(f'    <rect x="{lx:.1f}" y="64" width="9" height="9" rx="2" fill="{clr}" />')
        parts.append(
            f'    <text x="{lx + 13:.1f}" y="72" font-size="9.5" fill="#334155">'
            f'{escape(lbl)}: <tspan font-weight="bold" fill="#0f172a">{cnt}</tspan></text>'
        )

    parts.append("  </svg>")
    parts.append('  <div class="chart-caption">Findings Severity Distribution across all audited categories.</div>')
    parts.append("</div>")
    return "\n".join(parts)


def _build_full_audit_categories(data, section_num=2, accent_color="#1e3a5f"):
    """Build category sections for audit-data.json style reports."""
    categories = _coerce_items(_as_dict(data).get("categories"))
    if not categories:
        return ""

    lines = []
    lines.append(f'\n<!-- {"=" * 55} {section_num}. AUDIT CATEGORIES {"=" * 3} -->')
    lines.append(f'<div class="section" id="sec-{section_num}">')
    lines.append('  <div class="section-header">')
    lines.append('    <div class="section-header-row">')
    lines.append(f'      <div class="section-header-title"><h2>{section_num}. Audit Categories</h2></div>')
    lines.append('    </div>')
    lines.append('  </div>')
    lines.append('')

    sev_svg = _build_severity_distribution_svg(data, accent_color=accent_color)
    if sev_svg:
        lines.append(sev_svg)
        lines.append('')

    for idx, category in enumerate(categories, 1):
        if not isinstance(category, dict):
            continue
        raw_name = str(category.get("name", f"Category {idx}"))
        name = escape(raw_name)
        cat_slug = _slugify(raw_name)
        score = category.get("score")
        lines.append(f'  <div class="category-block" data-category="{escape(cat_slug)}">')
        lines.append(f'  <h3>{section_num}.{idx} {name}</h3>')
        if score is not None:
            score_val = _to_number(score)
            if score_val is not None:
                cls = "status-pass" if score_val >= 80 else ("status-warn" if score_val >= 50 else "status-fail")
                lines.append(f'  <p><strong>Score:</strong> <span class="{cls}">{score_val:g}/100</span></p>')
            else:
                lines.append(f'  <p><strong>Score:</strong> {escape(str(score))}</p>')
        elif "score" in category:
            lines.append('  <p><strong>Score:</strong> Not measured (left out of the SEO Health Score)</p>')

        what_works = _coerce_items(category.get("what_works"))
        if what_works:
            lines.append('  <h4>What Works</h4>')
            lines.append('  <ul>')
            for item in what_works:
                lines.append(f'    <li>{escape(str(item))}</li>')
            lines.append('  </ul>')

        findings = _coerce_items(category.get("findings"))
        if findings:
            lines.append('  <h4>Findings</h4>')
            for f_idx, finding in enumerate(findings, 1):
                raw_title = str(_finding_title(finding))
                title = escape(raw_title)
                desc = escape(str(_finding_description(finding)))
                recommendation = ""
                if isinstance(finding, dict) and finding.get("recommendation"):
                    recommendation = escape(str(finding["recommendation"]))
                effort_html = ""
                if isinstance(finding, dict) and finding.get("effort"):
                    effort_html = f' <span class="effort">Effort: {escape(str(finding["effort"]))}</span>'
                has_sev = isinstance(finding, dict) and bool(finding.get("severity"))
                is_informational = bool(_NON_ISSUE_RE.search(raw_title.strip()))
                if has_sev:
                    raw_sev = str(finding["severity"])
                    box_cls = _severity_box_class(raw_sev)
                    badge_cls = _severity_badge_class(raw_sev)
                    data_sev = escape(box_cls)
                    lines.append(
                        f'  <div class="action-item {box_cls} finding-item" '
                        f'data-severity="{data_sev}" data-category="{escape(cat_slug)}">'
                    )
                    lines.append(f'    <h4>{title} <span class="{badge_cls}">{escape(raw_sev)}</span>{effort_html}</h4>')
                else:
                    box_cls = "medium"
                    data_sev = "unassigned"
                    lines.append(
                        f'  <div class="action-item medium finding-item" '
                        f'data-severity="unassigned" data-category="{escape(cat_slug)}">'
                    )
                    lines.append(f'    <h4>{title}{effort_html}</h4>')
                if desc:
                    lines.append(f'    <p>{desc}</p>')
                if recommendation:
                    lines.append(f'    <p><strong>Recommendation:</strong> {recommendation}</p>')
                if isinstance(finding, dict) and finding.get("affected_urls"):
                    urls = _coerce_items(finding.get("affected_urls"))[:5]
                    if urls:
                        url_list = ", ".join(_render_safe_link(u) for u in urls)
                        lines.append(f'    <p><strong>Affected URLs:</strong> {url_list}</p>')
                if not is_informational:
                    check_id = escape(f"finding-{cat_slug}-{f_idx}-{_slugify(raw_title)[:24]}")
                    sev_attr = escape(str(finding["severity"])) if has_sev else ""
                    lines.append(
                        f'    <label class="remediation-check no-print">'
                        f'<input type="checkbox" class="fix-checkbox" data-check-id="{check_id}" '
                        f'data-title="{title}" data-severity="{sev_attr}" '
                        f'data-category-label="{name}"> '
                        f'<span>Mark resolved</span></label>'
                    )
                lines.append('  </div>')
        lines.append('  <hr class="divider">')
        lines.append('  </div>')

    lines.append('  <p class="wb-empty-state wb-hidden no-print" data-wb-empty role="status">No matching findings for the active filter.</p>')
    lines.append('</div>')
    return "\n".join(lines)


def _build_audit_action_plan(data, section_num=5):
    """Build a four-phase or custom action-plan section."""
    action_plan = _as_dict(data).get("action_plan")
    phases = []
    if isinstance(action_plan, dict):
        phases = _coerce_items(action_plan.get("phases") or action_plan.get("roadmap"))
    elif isinstance(action_plan, list):
        phases = action_plan
    if not phases:
        return ""

    lines = []
    lines.append(f'\n<!-- {"=" * 55} {section_num}. ACTION PLAN {"=" * 3} -->')
    lines.append(f'<div class="section" id="sec-{section_num}">')
    lines.append('  <div class="section-header">')
    lines.append('    <div class="section-header-row">')
    lines.append(f'      <div class="section-header-title"><h2>{section_num}. Action Plan</h2></div>')
    lines.append('    </div>')
    lines.append('  </div>')
    lines.append('')

    for idx, phase in enumerate(phases, 1):
        if isinstance(phase, dict):
            name = phase.get("name") or phase.get("phase") or f"Phase {idx}"
            timeframe = phase.get("timeframe") or phase.get("timeline") or ""
            items = _coerce_items(phase.get("items") or phase.get("actions"))
        else:
            name = f"Phase {idx}"
            timeframe = ""
            items = [phase]
        lines.append('  <div class="roadmap-phase">')
        heading = escape(str(name))
        if timeframe:
            heading = f'{heading} <span class="effort">{escape(str(timeframe))}</span>'
        lines.append(f'    <h4>{heading}</h4>')
        lines.append('    <ul>')
        for item_idx, item in enumerate(items, 1):
            if isinstance(item, dict):
                item_text = str(item.get("title") or item.get("action") or item.get("item") or item)
                priority = str(item.get("priority") or item.get("severity") or "")
            else:
                item_text = str(item)
                priority = ""
            esc_item = escape(item_text)
            if _NON_ISSUE_RE.search(item_text.strip()):
                lines.append(f'      <li><span class="action-text">{esc_item}</span></li>')
            else:
                check_id = escape(f"plan-{idx}-{item_idx}-{_slugify(item_text)[:24]}")
                lines.append(
                    f'      <li class="action-check-item">'
                    f'<label class="remediation-check no-print">'
                    f'<input type="checkbox" class="fix-checkbox" data-check-id="{check_id}" '
                    f'data-title="{esc_item}" data-severity="{escape(priority)}" '
                    f'data-category-label="{escape(str(name))}"> </label>'
                    f'<span class="action-text">{esc_item}</span></li>'
                )
        lines.append('    </ul>')
        lines.append('  </div>')

    lines.append('</div>')
    return "\n".join(lines)


def _build_executive_summary(
    domain, timestamp, data, report_type, accent_color="#1e3a5f", skip_validation: bool = False
):
    """Build the Executive Summary section with metric cards, SVG chart, issues, and wins."""
    data = _as_dict(data)
    lines = []
    lines.append(f'\n<!-- {"=" * 55} 1. EXECUTIVE SUMMARY {"=" * 3} -->')
    lines.append('<div class="section" id="sec-1">')
    lines.append('  <div class="section-header">')
    lines.append('    <div class="section-header-row">')
    lines.append('      <div class="section-header-title"><h2>1. Executive Summary</h2></div>')
    lines.append('    </div>')
    lines.append('  </div>')
    lines.append('')

    if skip_validation:
        lines.append(
            '  <div class="highlight" role="alert" data-validation-skipped="true">'
            '<strong>Validation Skipped:</strong> Metrics and fix-kit files were not verified '
            'by validate_audit_data.py (--skip-validation).</div>'
        )
        lines.append('')

    summary = _as_dict(data.get("summary"))
    categories = _as_list(data.get("categories"))

    if summary:
        business_type = summary.get("business_type")
        type_text = f' for a <strong>{escape(str(business_type))}</strong> site' if business_type else ""
        lines.append(f'  <p>This report presents a comprehensive SEO audit of '
                     f'<strong>{escape(str(domain))}</strong>{type_text}, generated on {escape(str(timestamp))}. '
                     f'Findings combine technical, content, schema, performance, visual, '
                     f'and search-readiness evidence as available.</p>')
    else:
        lines.append(f'  <p>This report presents a comprehensive Google SEO analysis of '
                     f'<strong>{escape(str(domain))}</strong>, generated on {escape(str(timestamp))}. '
                     f'Data was collected from Google PageSpeed Insights, Chrome User Experience '
                     f'Report (CrUX), Google Search Console, and the URL Inspection API as available.</p>')
    lines.append('')

    # Upstream collection error warning banner
    upstream_errors = _collect_upstream_errors(data, report_type)
    if upstream_errors:
        lines.append('  <div class="highlight">')
        lines.append('    <strong>Data Collection Warnings:</strong>')
        lines.append('    <ul>')
        for src_label, err_msg in upstream_errors:
            lines.append(f'      <li><strong>{escape(src_label)}:</strong> {escape(err_msg)}</li>')
        lines.append('    </ul>')
        lines.append('  </div>')
        lines.append('')

    partial = _partial_score(data)
    if partial:
        lines.append(
            f'  <div class="highlight" data-partial-score="true"><strong>SEO Health Score: '
            f'{escape(partial["label"])}.</strong> Not measured: {escape(", ".join(partial["unmeasured"]))}. '
            f'A category that was not measured is left out of the score. It is not a zero and not a pass.</div>'
        )
        lines.append('')

    # Metric cards row
    cards = []

    health_score = summary.get("health_score")
    if health_score is not None:
        health_num = _to_number(health_score)
        health_disp = f"{health_num:g}/100" if health_num is not None else str(health_score)
        health_label = f"SEO Health Score ({partial['label']})" if partial else "SEO Health Score"
        cards.append(("health", health_disp, health_label, _audit_score_color(health_num)))

    mobile = _mobile_pagespeed(data)
    mobile_scores = _lighthouse_scores(mobile)
    perf_score = mobile_scores.get("performance")
    if perf_score is not None:
        perf_num = _to_number(perf_score)
        perf_disp = f"{perf_num:g}/100" if perf_num is not None else str(perf_score)
        cards.append(("perf", perf_disp, "Lighthouse Performance", _score_color(perf_num)))

    seo_score = mobile_scores.get("seo")
    if seo_score is not None:
        seo_num = _to_number(seo_score)
        seo_disp = f"{seo_num:g}/100" if seo_num is not None else str(seo_score)
        cards.append(("seo", seo_disp, "Lighthouse SEO", _score_color(seo_num)))

    gsc = _as_dict(data.get("gsc"))
    gsc_totals = _as_dict(gsc.get("totals"))
    if gsc_totals:
        accent = _sanitize_hex_color(accent_color, default=BRAND["primary"])
        partial_totals = _gsc_totals_incomplete(gsc)
        clicks = _gsc_clicks(gsc_totals)
        clicks_label = "Clicks in Returned Rows" if partial_totals else "Total Clicks"
        ai_suffix = _gsc_ai_suffix(gsc)
        cards.append(("clicks", clicks, clicks_label + ai_suffix, accent))
        impr = int(round(_to_number(gsc_totals.get("impressions"), 0.0)))
        impr_label = "Impressions in Returned Rows" if partial_totals else "Impressions"
        cards.append(("impr", f"{impr:,}", impr_label + ai_suffix, BRAND["secondary"]))

    inspection = _as_dict(data.get("inspection"))
    insp_summary = _as_dict(inspection.get("summary"))
    if insp_summary:
        indexed = _to_number(insp_summary.get("pass"), 0.0)
        total_raw = inspection.get("total")
        total_num = _to_number(total_raw)
        indexed_disp = f"{indexed:g}"
        total_disp = f"{total_num:g}" if total_num is not None else ("N/A" if total_raw is None else str(total_raw))
        cards.append(("idx", f"{indexed_disp}/{total_disp}", "Indexed URLs", BRAND["success"]))

    if cards:
        col_class = "four-col" if len(cards) >= 4 else "two-col"
        display_cards = cards[:5]
        lines.append(f'  <div class="{col_class}">')
        for _, val, lbl, clr in display_cards:
            lines.append('    <div class="col">')
            lines.append(_metric_card(val, lbl, clr))
            lines.append('    </div>')
        lines.append('  </div>')
        lines.append('')

    # Inline SVG Category Score Breakdown + Weighted Score Table
    sub_idx = 1
    svg_chart = _build_category_score_svg(categories, accent_color=accent_color)
    if svg_chart:
        lines.append(f'  <h3>1.{sub_idx} Category Score Breakdown</h3>')
        sub_idx += 1
        lines.append(svg_chart)
        weighted_table = _build_weighted_score_table(categories, summary=summary)
        if weighted_table:
            lines.append(weighted_table)
        lines.append('')

    # Inline SVG 2x2 Effort vs. Impact Prioritization Quadrant for full audits
    if report_type == "full" and _has_audit_schema(data):
        quadrant_svg = _build_effort_impact_quadrant_svg(data, accent_color=accent_color)
        if quadrant_svg:
            lines.append(f'  <h3>1.{sub_idx} Effort vs. Impact Prioritization Quadrant</h3>')
            sub_idx += 1
            lines.append(quadrant_svg)
            lines.append('')

    # Priority / critical issues box
    issues = []
    has_critical = False
    for item in _coerce_items(summary.get("top_findings")):
        title = str(_finding_title(item))
        if isinstance(item, dict) and item.get("severity"):
            sev = str(item["severity"])
            if sev.strip().lower() == "critical":
                has_critical = True
            issues.append(f'<strong>{escape(sev)}:</strong> {escape(title)}')
        else:
            issues.append(escape(title))

    failed_audits = [a for a in _as_list(mobile.get("failed_audits")) if isinstance(a, dict)]
    if failed_audits:
        top_fail = sorted(
            failed_audits,
            key=lambda a: 1.0 if _to_number(a.get("score")) is None else _to_number(a.get("score"), 1.0),
        )[:3]
        for a in top_fail:
            sc = _to_number(a.get("score"), 0.0)
            if sc < 0.5:
                has_critical = True
            issues.append(f'<strong>{escape(str(a.get("title", "Unknown")))}</strong> '
                          f'(score: {sc:.0%})')

    seo_audits = [a for a in _as_list(mobile.get("seo_audits")) if isinstance(a, dict)]
    seo_failed = [a for a in seo_audits if not a.get("pass")]
    for a in seo_failed[:2]:
        issues.append(f'<strong>SEO:</strong> {escape(str(a.get("title", "Unknown")))}')

    inspect_fails = _to_number(insp_summary.get("fail"), 0.0)
    if inspect_fails:
        has_critical = True
        fails_disp = int(inspect_fails) if inspect_fails == int(inspect_fails) else inspect_fails
        issues.append(f'<strong>{escape(str(fails_disp))} URL(s)</strong> not indexed')

    if issues:
        issue_items = "\n".join(f"      <li>{i}</li>" for i in issues[:5])
        box_cls = "critical-box" if has_critical else "highlight"
        box_heading = "Critical Issues Found:" if has_critical else "Key Findings &amp; Priority Issues:"
        lines.append(f'  <div class="{box_cls}">')
        lines.append(f'    <strong>{box_heading}</strong>')
        lines.append('    <ol>')
        lines.append(issue_items)
        lines.append('    </ol>')
        lines.append('  </div>')
        lines.append('')

    # Quick wins box
    wins = []
    for item in _coerce_items(summary.get("quick_wins")):
        wins.append(escape(str(item)))

    qw = _as_list(gsc.get("quick_wins"))
    if qw:
        wins.append(f'{len(qw)} search queries at positions 4-10 with high impressions '
                    f'(small ranking bump = significant traffic)')

    opps = [o for o in _as_list(mobile.get("opportunities")) if isinstance(o, dict)]
    for o in opps[:3]:
        savings = _to_number(o.get("savings_ms"), 0.0)
        if savings:
            sav_disp = int(savings) if savings == int(savings) else savings
            wins.append(f'{escape(str(o.get("title", "Optimization")))}: '
                        f'save ~{escape(str(sav_disp))}ms')

    if wins:
        win_items = "\n".join(f"      <li>{w}</li>" for w in wins[:5])
        lines.append('  <div class="success-box">')
        lines.append('    <strong>Quick Wins:</strong>')
        lines.append('    <ol>')
        lines.append(win_items)
        lines.append('    </ol>')
        lines.append('  </div>')
        lines.append('')

    lines.append('</div>')
    return "\n".join(lines)


def _build_cwv_section(psi_data, crux_data, chart_paths, history_data=None, section_num=2):
    """Build the Core Web Vitals audit section."""
    fig_counter = [1]

    def next_fig():
        n = fig_counter[0]
        fig_counter[0] += 1
        return n

    chart_paths = _as_dict(chart_paths)
    lines = []
    lines.append(f'\n<!-- {"=" * 55} {section_num}. CORE WEB VITALS {"=" * 3} -->')
    lines.append(f'<div class="section" id="sec-{section_num}">')
    lines.append('  <div class="section-header">')
    lines.append('    <div class="section-header-row">')
    lines.append(f'      <div class="section-header-title"><h2>{section_num}. Core Web Vitals &amp; Performance</h2></div>')

    mobile = _mobile_pagespeed(psi_data)
    scores = _lighthouse_scores(mobile)
    perf = scores.get("performance")
    if perf is not None:
        perf_num = _to_number(perf)
        color = _score_color(perf_num)
        perf_disp = f"{perf_num:g}/100" if perf_num is not None else str(perf)
        lines.append(f'      <div class="section-score" style="color: {color};">{escape(perf_disp)}</div>')

    lines.append('    </div>')
    lines.append('  </div>')
    lines.append('')

    # Explicit PSI / Mobile / Desktop error callouts
    for src_label, err_msg in _collect_psi_errors(psi_data):
        lines.append(
            f'  <div class="highlight"><strong>{escape(src_label)} Error:</strong> '
            f'{escape(err_msg)}</div>'
        )

    # 2.1 Lighthouse Scores gauges
    if scores:
        lines.append(f'  <h3>{section_num}.1 Lighthouse Scores</h3>')
        lines.append('')
        gauges_path = chart_paths.get("gauges_path", "")
        lines.append(_chart_html(
            gauges_path,
            "Lighthouse audit scores across Performance, Accessibility, Best Practices, and SEO.",
            next_fig(),
            "Lighthouse gauge scores",
        ))

        lines.append('  <table>')
        lines.append('    <thead>')
        lines.append('      <tr><th>Category</th><th class="num">Score</th><th>Rating</th></tr>')
        lines.append('    </thead>')
        lines.append('    <tbody>')
        for key, label in [("performance", "Performance"), ("accessibility", "Accessibility"),
                           ("best-practices", "Best Practices"), ("seo", "SEO")]:
            s = scores.get(key)
            if s is not None:
                s_num = _to_number(s)
                if s_num is not None:
                    cls = "status-pass" if s_num >= 90 else ("status-warn" if s_num >= 50 else "status-fail")
                    rating = "Good" if s_num >= 90 else ("Needs Work" if s_num >= 50 else "Poor")
                    val_disp = f"{s_num:g}"
                else:
                    cls = "status-partial"
                    rating = "N/A"
                    val_disp = str(s)
                lines.append(f'      <tr><td>{label}</td><td class="num {cls}">{escape(val_disp)}</td>'
                             f'<td>{rating}</td></tr>')
        lines.append('    </tbody>')
        lines.append('  </table>')
        lines.append('')

    lines.append('  <hr class="divider">')

    # 2.2 Lab Metrics
    lab = _as_dict(mobile.get("lab_metrics"))
    if lab:
        lines.append(f'  <h3>{section_num}.2 Lab Metrics (Simulated)</h3>')
        lines.append('  <table>')
        lines.append('    <thead>')
        lines.append('      <tr><th>Metric</th><th>Value</th><th class="num">Score</th><th>Threshold</th></tr>')
        lines.append('    </thead>')
        lines.append('    <tbody>')
        metric_labels = {
            "first-contentful-paint": "First Contentful Paint (FCP)",
            "largest-contentful-paint": "Largest Contentful Paint (LCP)",
            "total-blocking-time": "Total Blocking Time (TBT)",
            "cumulative-layout-shift": "Cumulative Layout Shift (CLS)",
            "speed-index": "Speed Index",
            "interactive": "Time to Interactive (TTI)",
        }
        thresholds = {
            "first-contentful-paint": "<= 1.8s",
            "largest-contentful-paint": "<= 2.5s",
            "total-blocking-time": "<= 200ms",
            "cumulative-layout-shift": "<= 0.1",
            "speed-index": "<= 3.4s",
            "interactive": "<= 3.8s",
        }
        for k, v in lab.items():
            v = _as_dict(v)
            score_val = _to_number(v.get("score"))
            score_pct = f"{score_val:.0%}" if score_val is not None else "N/A"
            cls = ("status-pass" if score_val is not None and score_val >= 0.9
                   else ("status-warn" if score_val is not None and score_val >= 0.5 else "status-fail"))
            label = escape(metric_labels.get(k, str(k).replace("-", " ").title()))
            threshold = escape(thresholds.get(k, "n/a"))
            lines.append(f'      <tr><td>{label}</td><td>{escape(str(v.get("display", "")))}</td>'
                         f'<td class="num {cls}">{score_pct}</td><td>{threshold}</td></tr>')
        lines.append('    </tbody>')
        lines.append('  </table>')
        lines.append('')

    # 2.3 CrUX Field Data
    crux = _as_dict(crux_data)
    crux_metrics = _as_dict(crux.get("metrics"))
    if crux_metrics:
        lines.append(f'  <h3>{section_num}.3 CrUX Field Data (28-day Rolling Average)</h3>')
        lines.append('')

        dist_path = chart_paths.get("distributions_path", "")
        lines.append(_chart_html(
            dist_path,
            "Core Web Vitals field data distribution across Good, Needs Improvement, and Poor buckets.",
            next_fig(),
            "CWV distribution chart",
        ))

        lines.append('  <table>')
        lines.append('    <thead>')
        lines.append('      <tr><th>Metric</th><th class="num">p75</th><th>Rating</th>'
                     '<th class="num">Good %</th><th class="num">NI %</th><th class="num">Poor %</th></tr>')
        lines.append('    </thead>')
        lines.append('    <tbody>')
        for name, m in crux_metrics.items():
            m = _as_dict(m)
            p75_raw, rating = _crux_values(m)
            rating = rating or "?"
            dist = _as_dict(m.get("distribution"))
            unit = m.get("unit", "")
            p75_num = _to_number(p75_raw)
            if p75_raw is None:
                display_val = "N/A"
            elif name == "cumulative_layout_shift" and p75_num is not None:
                display_val = f"{p75_num:.3f}"
            else:
                display_val = f"{p75_raw}{unit}"
            cls = _rating_css_class(rating)
            lines.append(f'      <tr><td>{escape(str(m.get("label", name)))}</td>'
                         f'<td class="num">{escape(display_val)}</td>')
            lines.append(f'      <td class="{cls}">{escape(str(rating).upper())}</td>')
            lines.append(f'      <td class="num">{escape(str(dist.get("good", "N/A")))}%</td>'
                         f'<td class="num">{escape(str(dist.get("needs_improvement", "N/A")))}%</td>'
                         f'<td class="num">{escape(str(dist.get("poor", "N/A")))}%</td></tr>')
        lines.append('    </tbody>')
        lines.append('  </table>')

        cp = _as_dict(crux.get("collection_period"))
        if cp:
            lines.append(f'  <p class="data-freshness">Collection period: '
                         f'{escape(str(cp.get("first", "?")))} '
                         f'to {escape(str(cp.get("last", "?")))}. CrUX data is a 28-day rolling average '
                         f'updated daily ~04:00 UTC.</p>')
        lines.append('')
    elif crux.get("error"):
        lines.append(f'  <h3>{section_num}.3 CrUX Field Data</h3>')
        lines.append(f'  <div class="highlight"><strong>CrUX Field Data:</strong> '
                     f'{escape(str(crux["error"]))}</div>')
        lines.append('')

    # CrUX History timeline
    history = _as_dict(history_data)
    if history and not history.get("error"):
        weeks = len(_as_list(history.get("collection_periods")))
        lines.append(f'  <h3>{section_num}.4 Core Web Vitals Trends{f" ({weeks} weeks)" if weeks else ""}</h3>')
        timeline_path = chart_paths.get("timeline_path", "")
        lines.append(_chart_html(
            timeline_path,
            "Weekly CrUX p75 values with Good/Poor threshold bands.",
            next_fig(),
            "CWV timeline trends",
        ))

        trends = _as_dict(history.get("trends"))
        if trends:
            lines.append('  <table>')
            lines.append('    <thead>')
            lines.append('      <tr><th>Metric</th><th>Direction</th><th>Change</th>'
                         '<th>Earliest Avg</th><th>Latest Avg</th></tr>')
            lines.append('    </thead>')
            lines.append('    <tbody>')
            for name, t in trends.items():
                t = _as_dict(t)
                direction = t.get("direction", "?")
                cls = ("status-pass" if direction == "improving"
                       else ("status-fail" if direction == "degrading" else ""))
                lines.append(f'      <tr><td>{escape(str(t.get("label", name)))}</td>'
                             f'<td class="{cls}">{escape(str(direction).upper())}</td>')
                # crux_history returns None for an increase from a zero baseline.
                change = _to_number(t.get("change_pct"))
                change_text = f"{change:+.1f}%" if change is not None else "n/a"
                lines.append(f'      <td>{change_text}</td>'
                             f'<td>{escape(str(t.get("earliest_avg", "?")))}</td>'
                             f'<td>{escape(str(t.get("latest_avg", "?")))}</td></tr>')
            lines.append('    </tbody>')
            lines.append('  </table>')
        lines.append('')
    elif history.get("error"):
        lines.append(f'  <div class="highlight"><strong>CrUX History Error:</strong> '
                     f'{escape(str(history["error"]))}</div>')
        lines.append('')

    # Failed audits
    failed = [a for a in _as_list(mobile.get("failed_audits")) if isinstance(a, dict)]
    if failed:
        sub = f"{section_num}.5" if history and not history.get("error") else f"{section_num}.4"
        lines.append(f'  <h3>{sub} Failed / Warning Audits ({len(failed)})</h3>')
        lines.append('  <table>')
        lines.append('    <thead>')
        lines.append('      <tr><th>Audit</th><th class="num">Score</th><th>Details</th></tr>')
        lines.append('    </thead>')
        lines.append('    <tbody>')
        for a in failed[:20]:
            s_num = _to_number(a.get("score"))
            score_pct = f"{s_num:.0%}" if s_num is not None else "?"
            lines.append(f'      <tr><td>{escape(str(a.get("title", "")))}</td>'
                         f'<td class="num status-fail">{score_pct}</td>'
                         f'<td>{escape(str(a.get("display", "")))}</td></tr>')
        lines.append('    </tbody>')
        lines.append('  </table>')
        lines.append('')

    # SEO audit checks
    seo_audits = [a for a in _as_list(mobile.get("seo_audits")) if isinstance(a, dict)]
    if seo_audits:
        seo_failed = [a for a in seo_audits if not a.get("pass")]
        if seo_failed:
            lines.append(f'  <h3>SEO Audit Issues ({len(seo_failed)})</h3>')
            for a in seo_failed:
                lines.append('  <div class="action-item critical">')
                lines.append(f'    <h4>{escape(str(a.get("title", "")))}</h4>')
                lines.append('  </div>')
        else:
            lines.append(f'  <div class="success-box"><strong>SEO:</strong> '
                         f'All {len(seo_audits)} Lighthouse SEO checks passed.</div>')
        lines.append('')

    # Accessibility issues
    a11y = [a for a in _as_list(mobile.get("accessibility_audits")) if isinstance(a, dict)]
    if a11y:
        lines.append(f'  <h3>Accessibility Issues ({len(a11y)})</h3>')
        lines.append('  <table>')
        lines.append('    <thead>')
        lines.append('      <tr><th>Issue</th><th class="num">Score</th></tr>')
        lines.append('    </thead>')
        lines.append('    <tbody>')
        for a in a11y:
            s_num = _to_number(a.get("score"), 0.0)
            lines.append(f'      <tr><td>{escape(str(a.get("title", "")))}</td>'
                         f'<td class="num status-fail">{s_num:.0%}</td></tr>')
        lines.append('    </tbody>')
        lines.append('  </table>')
        lines.append('')

    # Opportunities
    opps = [o for o in _as_list(mobile.get("opportunities")) if isinstance(o, dict)]
    if opps:
        lines.append(f'  <h3>Optimization Opportunities ({len(opps)})</h3>')
        lines.append('  <table>')
        lines.append('    <thead>')
        lines.append('      <tr><th>Opportunity</th><th class="num">Estimated Savings</th></tr>')
        lines.append('    </thead>')
        lines.append('    <tbody>')
        for o in opps:
            lines.append(f'      <tr><td>{escape(str(o.get("title", "")))}</td>'
                         f'<td class="num">{escape(str(o.get("savings_ms", 0)))}ms</td></tr>')
        lines.append('    </tbody>')
        lines.append('  </table>')
        lines.append('')

    lines.append('</div>')
    return "\n".join(lines), fig_counter[0]


def _build_gsc_section(gsc_data, chart_paths, section_num=3, fig_start=1):
    """Build the GSC Search Performance section."""
    gsc_data = _as_dict(gsc_data)
    chart_paths = _as_dict(chart_paths)
    fig_counter = [fig_start]
    gsc_warning = _gsc_anomaly_warning(gsc_data)

    def next_fig():
        n = fig_counter[0]
        fig_counter[0] += 1
        return n

    lines = []
    lines.append(f'\n<!-- {"=" * 55} {section_num}. SEARCH PERFORMANCE {"=" * 3} -->')
    lines.append(f'<div class="section" id="sec-{section_num}">')
    lines.append('  <div class="section-header">')
    lines.append('    <div class="section-header-row">')
    lines.append(f'      <div class="section-header-title"><h2>{section_num}. Search Console Performance</h2></div>')
    lines.append('    </div>')
    lines.append('  </div>')
    lines.append('')

    if gsc_data.get("error"):
        lines.append(f'  <div class="highlight"><strong>Google Search Console Error:</strong> '
                     f'{escape(str(gsc_data["error"]))}</div>')
        lines.append('')

    totals = _as_dict(gsc_data.get("totals"))
    dr = _as_dict(gsc_data.get("date_range"))
    partial_totals = _gsc_totals_incomplete(gsc_data)
    one, many, counted = _gsc_row_nouns(gsc_data)
    dims = _gsc_dimensions(gsc_data)
    # A quick win has only ``keys``. The rows show which of them is the query.
    query_index = next((_as_list(row.get("keys")).index(row["query"])
                        for row in _as_list(gsc_data.get("rows")) if isinstance(row, dict)
                        and row.get("query") in _as_list(row.get("keys"))), 0)
    ai_suffix = _gsc_ai_suffix(gsc_data)

    if totals:
        domain = escape(str(gsc_data.get("property", "?")))
        # Older exports do not say which scope and search type they hold.
        basis = ""
        if gsc_data.get("scope"):
            scope = {"generativeAi": "generative AI features only",
                     "overall": "all results"}.get(str(gsc_data["scope"]), str(gsc_data["scope"]))
            basis += f'| Scope: {escape(scope)} '
        if gsc_data.get("search_type"):
            basis += f'| Search type: {escape(str(gsc_data["search_type"]))} '
        lines.append(f'  <p>Period: {escape(str(dr.get("start", "?")))} '
                     f'to {escape(str(dr.get("end", "?")))} '
                     f'{basis}| Property: {domain}</p>')
        if gsc_warning:
            lines.append(f'  <div class="highlight"><strong>GSC data warning:</strong> '
                         f'{escape(gsc_warning)}</div>')
        queries_count = escape(str(gsc_data.get("row_count", 0)))
        impr_total = int(round(_to_number(totals.get("impressions"), 0.0)))
        if partial_totals:
            lines.append('  <div class="highlight"><strong>Site-wide totals are unavailable.</strong> '
                         'Clicks, impressions, and CTR below describe only the returned rows '
                         'and must not be treated as site-wide totals.</div>')
            lines.append(f'  <p>The <strong>{queries_count}</strong> returned rows contain '
                         f'<strong>{impr_total:,}</strong> impressions during this period.</p>')
        elif counted != "queries":
            combined = " and ".join(_GSC_ROW_NOUNS[d][0] for d in dims)
            detail = f" ({combined} combinations)" if len(dims) > 1 else ""
            lines.append(f'  <p>Search Console returned <strong>{queries_count}</strong> {counted}{detail} '
                         f'for <strong>{domain}</strong>, with <strong>{impr_total:,}</strong> total '
                         f'impressions during this period.</p>')
        else:
            lines.append(f'  <p><strong>{domain}</strong> appeared in <strong>{queries_count}</strong> unique search queries '
                         f'with <strong>{impr_total:,}</strong> total impressions during this period.</p>')
        lines.append('')

        clicks_val = _gsc_clicks(totals)
        impr_val = f'{impr_total:,}'
        ctr_val = f'{totals.get("ctr", 0)}%'
        rows_val = str(gsc_data.get("row_count", 0))
        clicks_label = "Clicks in Returned Rows" if partial_totals else "Total Clicks"
        impr_label = "Impressions in Returned Rows" if partial_totals else "Total Impressions"
        ctr_label = "CTR in Returned Rows" if partial_totals else "Average CTR"

        lines.append(f'  <h3>{section_num}.1 Key Metrics</h3>')
        lines.append('  <div class="four-col">')
        lines.append(f'    <div class="col">{_metric_card(clicks_val, clicks_label + ai_suffix, BRAND["primary"])}</div>')
        lines.append(f'    <div class="col">{_metric_card(impr_val, impr_label + ai_suffix, BRAND["secondary"])}</div>')
        lines.append(f'    <div class="col">{_metric_card(ctr_val, ctr_label, BRAND["accent"])}</div>')
        lines.append(f'    <div class="col">{_metric_card(rows_val, f"{counted.title()} Found", BRAND["dark"])}</div>')
        lines.append('  </div>')
        lines.append('  <hr class="divider">')
        lines.append('')

    queries_path = chart_paths.get("top_queries_path", "")
    if queries_path:
        lines.append(f'  <h3>{section_num}.2 Top {many.title()} by Impressions</h3>')
        lines.append(_chart_html(
            queries_path,
            f"Top {'search queries' if many == 'queries' else many} ranked by impression volume "
            "from Google Search Console.",
            next_fig(),
            f"Top {many} bar chart",
        ))

    rows = [r for r in _as_list(gsc_data.get("rows")) if isinstance(r, dict)]
    if rows:
        lines.append(f'  <h3>{section_num}.3 {one.title()} Detail Table</h3>')
        lines.append('  <table>')
        lines.append('    <thead>')
        lines.append(f'      <tr><th class="num">#</th><th>{one.title()}</th><th class="num">Clicks</th>'
                     '<th class="num">Impressions</th><th class="num">CTR</th><th class="num">Position</th></tr>')
        lines.append('    </thead>')
        lines.append('    <tbody>')
        sorted_rows = sorted(rows, key=lambda r: _to_number(r.get("impressions"), 0.0), reverse=True)
        for i, r in enumerate(sorted_rows[:15], 1):
            query = _gsc_row_query(r)
            pos_num = _to_number(r.get("position"))
            if pos_num is not None:
                pos_cls = ("status-pass" if pos_num <= 3
                           else ("status-warn" if pos_num <= 10 else "status-fail"))
                pos_disp = f"{pos_num:.1f}"
            else:
                pos_cls = "status-partial"
                pos_disp = "N/A"
            imp_num = _to_number(r.get("impressions"))
            imp_disp = f"{int(round(imp_num)):,}" if imp_num is not None else "N/A"
            clk_raw = r.get("clicks")
            clk_disp = "0" if clk_raw is None else str(clk_raw)
            ctr_disp = _gsc_ctr(gsc_data, r) or "N/A"
            lines.append(f'      <tr><td class="num">{i}</td><td>{escape(query)}</td>'
                         f'<td class="num">{escape(clk_disp)}</td>'
                         f'<td class="num">{imp_disp}</td>')
            lines.append(f'      <td class="num">{escape(ctr_disp)}</td>'
                         f'<td class="num {pos_cls}">{pos_disp}</td></tr>')
        lines.append('    </tbody>')
        lines.append('  </table>')
        lines.append('')

    # Discover, News and generative AI exports have no position; 0 would read as a rank.
    if any(_to_number(r.get("position")) is not None for r in rows):
        positions = [_to_number(r.get("position")) for r in rows]
        valid_pos = [p for p in positions if p is not None]
        top3 = len([p for p in valid_pos if p <= 3])
        top10 = len([p for p in valid_pos if p <= 10])
        beyond = len([p for p in valid_pos if p > 10])
        lines.append(f'  <h3>{section_num}.4 {one.title()} Position Analysis</h3>')
        lines.append('  <div class="two-col">')
        lines.append('    <div class="col">')
        lines.append(_metric_card(str(top3), f"{counted.title()} in Top 3", BRAND["success"]))
        lines.append('    </div>')
        lines.append('    <div class="col">')
        lines.append(_metric_card(str(top10), f"{counted.title()} in Top 10", BRAND["warning"]))
        lines.append('    </div>')
        lines.append('  </div>')
        if beyond:
            lines.append(f'  <p>{beyond} {counted} rank beyond position 10 '
                         f'and may benefit from content optimization.</p>')
        lines.append('')

    qw = [w for w in _as_list(gsc_data.get("quick_wins")) if isinstance(w, dict)]
    if qw:
        lines.append(f'  <h3>{section_num}.5 Quick Wins ({len(qw)} opportunities)</h3>')
        lines.append('  <div class="highlight">These queries rank at position 4-10 with '
                     'high impressions. A small ranking improvement could yield significant '
                     'traffic gains.</div>')
        lines.append('  <table>')
        lines.append('    <thead>')
        lines.append('      <tr><th>Query</th><th class="num">Position</th>'
                     '<th class="num">Impressions</th><th class="num">Clicks</th></tr>')
        lines.append('    </thead>')
        lines.append('    <tbody>')
        for w in qw:
            query = _gsc_row_query(w, query_index)
            pos_num = _to_number(w.get("position"), 0.0)
            imp_num = int(round(_to_number(w.get("impressions"), 0.0)))
            clk_raw = w.get("clicks")
            clk_disp = "0" if clk_raw is None else str(clk_raw)
            lines.append(f'      <tr><td>{escape(query)}</td>'
                         f'<td class="num">{pos_num:.1f}</td>'
                         f'<td class="num">{imp_num:,}</td>'
                         f'<td class="num">{escape(clk_disp)}</td></tr>')
        lines.append('    </tbody>')
        lines.append('  </table>')
        lines.append('')

    lines.append('  <p class="data-freshness">Search Analytics data has a 2-3 day lag. '
                 'Data available for ~16 months.</p>')
    lines.append('</div>')
    return "\n".join(lines), fig_counter[0]


def _inspection_row(item):
    """Read one normalized inspection or a raw URL Inspection response."""
    result = _as_dict(item.get("inspectionResult")) or item
    idx = _as_dict(item.get("index_status")) or _as_dict(result.get("indexStatusResult"))
    return (
        item.get("url", result.get("inspectedUrl", "")),
        item.get("verdict") or idx.get("verdict") or ("ERROR" if item.get("error") else ""),
        idx.get("coverage_state", idx.get("coverageState", item.get("error", ""))),
        idx.get("indexing_state", idx.get("indexingState", "")),
        idx.get("crawled_as", idx.get("crawledAs", "")),
        idx.get("last_crawl_time", idx.get("lastCrawlTime", "")),
    )


def _build_indexation_section(inspect_data, chart_paths, section_num=4, fig_start=1):
    """Build the Indexation Status section."""
    inspect_data = _as_dict(inspect_data)
    chart_paths = _as_dict(chart_paths)
    fig_counter = [fig_start]

    def next_fig():
        n = fig_counter[0]
        fig_counter[0] += 1
        return n

    lines = []
    lines.append(f'\n<!-- {"=" * 55} {section_num}. INDEXATION STATUS {"=" * 3} -->')
    lines.append(f'<div class="section" id="sec-{section_num}">')
    lines.append('  <div class="section-header">')
    lines.append('    <div class="section-header-row">')
    lines.append(f'      <div class="section-header-title"><h2>{section_num}. Indexation Status</h2></div>')
    lines.append('    </div>')
    lines.append('  </div>')
    lines.append('')

    if inspect_data.get("error"):
        lines.append(f'  <div class="highlight"><strong>URL Inspection API Error:</strong> '
                     f'{escape(str(inspect_data["error"]))}</div>')
        lines.append('')

    summary = _as_dict(inspect_data.get("summary"))
    results = [r for r in _as_list(inspect_data.get("results")) if isinstance(r, dict)]
    total_raw = inspect_data.get("total")
    total_num = _to_number(total_raw)
    if total_num is None and results:
        total_num = float(len(results))
    total_disp = f"{total_num:g}" if total_num is not None else "N/A"

    if summary:
        idx_path = chart_paths.get("index_status_path", "")
        if idx_path:
            fig_n = next_fig()
            idx_asset = escape(os.path.basename(str(idx_path)), quote=True)
            lines.append(f'  <h3>{section_num}.1 Index Coverage Overview</h3>')
            lines.append('    <div class="chart-container">')
            lines.append(f'      <img src="{_file_uri(idx_path)}" data-asset="{idx_asset}" style="width: 70%;" alt="Index status donut chart">')
            lines.append(f'      <div class="chart-caption">Figure {fig_n}: URL indexation status distribution from Google URL Inspection API.</div>')
            lines.append('    </div>')

        indexed_num = _to_number(summary.get("pass"), 0.0)
        failed_num = _to_number(summary.get("fail"), 0.0)
        lines.append(f'  <p>Total URLs inspected: <strong>{escape(total_disp)}</strong></p>')
        lines.append('  <div class="two-col">')
        lines.append('    <div class="col">')
        lines.append(_metric_card(f"{indexed_num:g}", "Indexed", BRAND["success"]))
        lines.append('    </div>')
        lines.append('    <div class="col">')
        lines.append(_metric_card(f"{failed_num:g}", "Not Indexed", BRAND["danger"]))
        lines.append('    </div>')
        lines.append('  </div>')
        lines.append('')

        if total_num and total_num > 0:
            rate = round((indexed_num / total_num) * 100.0, 1)
            lines.append(f'  <p><strong>Index Rate:</strong> {rate}% of inspected URLs are indexed by Google.</p>')
        if total_num and total_num > 0 and indexed_num > 0:
            pct = (indexed_num / total_num) * 100.0
            cls = "success-box" if pct >= 90 else ("highlight" if pct >= 70 else "critical-box")
            lines.append(f'  <div class="{cls}"><strong>Index Rate:</strong> '
                         f'{pct:.0f}% of inspected URLs are indexed.</div>')
            lines.append('')

    if results:
        lines.append(f'  <h3>{section_num}.2 Per-URL Results</h3>')
        lines.append('  <table>')
        lines.append('    <thead>')
        lines.append('      <tr><th>URL</th><th>Verdict</th>'
                     '<th>Coverage State</th><th>Last Crawl</th></tr>')
        lines.append('    </thead>')
        lines.append('    <tbody>')
        for r in results:
            url_display, verdict, cov, _, _, crawl = _inspection_row(r)
            url_display = url_display or "?"
            verdict = verdict or "?"
            cov = cov or "N/A"
            cls = ("status-pass" if verdict == "PASS"
                   else ("status-fail" if verdict == "FAIL" else ""))
            crawl = str(crawl)[:10] if crawl else "N/A"
            lines.append(f'      <tr><td style="font-size:8pt;">'
                         f'{escape(str(url_display))}</td>')
            lines.append(f'      <td class="{cls}">{escape(str(verdict))}</td>'
                         f'<td>{escape(str(cov))}</td><td>{escape(str(crawl))}</td></tr>')
        lines.append('    </tbody>')
        lines.append('  </table>')
        lines.append('')

    rich = [rr for rr in _as_list(inspect_data.get("rich_results")) if isinstance(rr, dict)]
    if rich:
        lines.append(f'  <h3>{section_num}.3 Rich Results Detected</h3>')
        lines.append('  <table>')
        lines.append('    <thead>')
        lines.append('      <tr><th>URL</th><th>Rich Result Type</th></tr>')
        lines.append('    </thead>')
        lines.append('    <tbody>')
        for rr in rich:
            lines.append(f'      <tr><td style="font-size:8pt;">'
                         f'{escape(str(rr.get("url", "?")))}</td>'
                         f'<td>{escape(str(rr.get("type", "?")))}</td></tr>')
        lines.append('    </tbody>')
        lines.append('  </table>')
        lines.append('')

    lines.append('  <p class="data-freshness">URL Inspection API: '
                 '2,000 inspections/day per property.</p>')
    lines.append('</div>')
    return "\n".join(lines), fig_counter[0]


def _build_recommendations(data, section_num=5, report_type="full"):
    """Build prioritized recommendations section based on discovered issues."""
    data = _as_dict(data)
    lines = []
    lines.append(f'\n<!-- {"=" * 55} {section_num}. RECOMMENDATIONS {"=" * 3} -->')
    lines.append(f'<div class="section" id="sec-{section_num}">')
    lines.append('  <div class="section-header">')
    lines.append('    <div class="section-header-row">')
    lines.append(f'      <div class="section-header-title"><h2>{section_num}. Recommendations</h2></div>')
    lines.append('    </div>')
    lines.append('  </div>')
    lines.append('')
    lines.append('  <p>Prioritized action items based on the data collected. '
                 'Items are ranked by expected impact on search visibility and user experience.</p>')
    lines.append('')

    item_num = 0
    critical_items = []
    mobile = _mobile_pagespeed(data)
    mobile_scores = _lighthouse_scores(mobile)

    perf_num = _to_number(mobile_scores.get("performance"))
    if perf_num is not None and perf_num < 50:
        critical_items.append(
            ("Improve Lighthouse Performance Score", "Medium (2-4 hrs)",
             f"Current score is {perf_num:g}/100. Focus on reducing Largest Contentful Paint "
             f"and Total Blocking Time. Defer non-critical JavaScript and optimize images.")
        )

    seo_audits = [a for a in _as_list(mobile.get("seo_audits")) if isinstance(a, dict)]
    seo_failed = [a for a in seo_audits if not a.get("pass")]
    for a in seo_failed[:2]:
        critical_items.append(
            (f"Fix SEO Issue: {a.get('title', 'Unknown')}", "Low (30 min)",
             "This Lighthouse SEO check is failing. Address it to ensure proper crawling "
             "and indexing by search engines.")
        )

    inspect = _as_dict(data.get("inspection"))
    not_indexed = _to_number(_as_dict(inspect.get("summary")).get("fail"), 0.0)
    if not_indexed:
        ni_disp = int(not_indexed) if not_indexed == int(not_indexed) else not_indexed
        critical_items.append(
            (f"Resolve {ni_disp} Non-Indexed URL(s)", "Medium (2-4 hrs)",
             "These pages are not appearing in Google's index. Review coverage state, "
             "fix crawl errors, and request re-indexing via Search Console.")
        )

    if critical_items:
        lines.append('  <h3><span class="priority-tag priority-critical">CRITICAL</span> '
                     'Fix Immediately</h3>')
        for title, effort, desc in critical_items:
            item_num += 1
            lines.append('  <div class="action-item critical">')
            lines.append(f'    <h4>{item_num}. {escape(str(title))} '
                         f'<span class="effort">Effort: {escape(str(effort))}</span></h4>')
            lines.append(f'    <p>{escape(str(desc))}</p>')
            lines.append('  </div>')
        lines.append('')

    high_items = []
    failed_audits = [a for a in _as_list(mobile.get("failed_audits")) if isinstance(a, dict)]
    top_fails = sorted(
        failed_audits,
        key=lambda a: 1.0 if _to_number(a.get("score")) is None else _to_number(a.get("score"), 1.0),
    )[:5]
    for a in top_fails:
        sc = _to_number(a.get("score"))
        if sc is not None and sc < 0.5:
            high_items.append(
                (f"Address: {a.get('title', 'Unknown')}", "Medium (1-2 hrs)",
                 f"Score: {sc:.0%}. {a.get('display', 'Review and optimize this audit.')}")
            )

    opps = [o for o in _as_list(mobile.get("opportunities")) if isinstance(o, dict)]
    for o in opps[:3]:
        savings = _to_number(o.get("savings_ms"), 0.0)
        if savings:
            sav_disp = int(savings) if savings == int(savings) else savings
            high_items.append(
                (f"{o.get('title', 'Optimization')}", "Medium (2-4 hrs)",
                 f"Potential savings of ~{sav_disp}ms. Implement this to improve page load speed.")
            )

    gsc = _as_dict(data.get("gsc"))
    qw = _as_list(gsc.get("quick_wins"))
    if qw:
        high_items.append(
            (f"Optimize {len(qw)} Quick-Win Queries", "Medium (2-4 hrs)",
             "These queries rank at positions 4-10 with high impressions. "
             "Improve on-page SEO and content depth to push them into top 3.")
        )

    if high_items:
        lines.append('  <h3><span class="priority-tag priority-high">HIGH</span> '
                     'Fix Within 1 Week</h3>')
        for title, effort, desc in high_items:
            item_num += 1
            lines.append('  <div class="action-item high">')
            lines.append(f'    <h4>{item_num}. {escape(str(title))} '
                         f'<span class="effort">Effort: {escape(str(effort))}</span></h4>')
            lines.append(f'    <p>{escape(str(desc))}</p>')
            lines.append('  </div>')
        lines.append('')

    medium_items = []
    a11y = [a for a in _as_list(mobile.get("accessibility_audits")) if isinstance(a, dict)]
    if a11y:
        medium_items.append(
            (f"Fix {len(a11y)} Accessibility Issue(s)", "Low (30 min)",
             "Accessibility improvements benefit SEO (Lighthouse score) and user experience. "
             "Address failing accessibility audits.")
        )

    acc_score = _to_number(mobile_scores.get("accessibility"))
    if acc_score is not None and acc_score < 90 and not a11y:
        medium_items.append(
            ("Improve Accessibility Score", "Medium (2-4 hrs)",
             f"Current score: {acc_score:g}/100. Run a detailed accessibility audit "
             f"and address any violations.")
        )

    bp_score = _to_number(mobile_scores.get("best-practices"))
    if bp_score is not None and bp_score < 90:
        medium_items.append(
            ("Address Best Practices Issues", "Low (30 min)",
             f"Current score: {bp_score:g}/100. Review browser console for errors, "
             f"update deprecated APIs, and ensure HTTPS for all resources.")
        )

    if medium_items:
        lines.append('  <h3><span class="priority-tag priority-medium">MEDIUM</span> '
                     'Fix Within 1 Month</h3>')
        for title, effort, desc in medium_items:
            item_num += 1
            lines.append('  <div class="action-item medium">')
            lines.append(f'    <h4>{item_num}. {escape(str(title))} '
                         f'<span class="effort">Effort: {escape(str(effort))}</span></h4>')
            lines.append(f'    <p>{escape(str(desc))}</p>')
            lines.append('  </div>')
        lines.append('')

    upstream_errors = _collect_upstream_errors(data, report_type)
    has_metrics = _has_report_metrics(data)

    if item_num == 0:
        if upstream_errors:
            err_summary = "; ".join(f"{src}: {msg}" for src, msg in upstream_errors)
            lines.append(
                f'  <div class="highlight"><strong>Data unavailable:</strong> '
                f'Upstream data sources returned errors ({escape(err_summary)}). '
                f'Resolve these collection failures and re-run the report before treating '
                f'the site as issue-free.</div>'
            )
        elif not has_metrics:
            lines.append(
                '  <div class="highlight"><strong>Data unavailable:</strong> '
                'No measurable SEO metrics were present in the input payload, so automated '
                'recommendations could not be evaluated.</div>'
            )
        else:
            lines.append('  <div class="success-box"><strong>No critical issues detected.</strong> '
                         'Continue monitoring Core Web Vitals and search performance regularly.</div>')
        lines.append('')

    # Implementation Roadmap
    lines.append('  <hr class="divider">')
    lines.append('  <h3>Implementation Roadmap</h3>')
    lines.append('  <div class="roadmap-phase">')
    lines.append('    <h4>Week 1: Quick Wins</h4>')
    lines.append('    <ul>')
    if seo_failed:
        lines.append('      <li>Fix failing Lighthouse SEO checks</li>')
    if a11y:
        lines.append(f'      <li>Address {len(a11y)} accessibility issue(s)</li>')
    if bp_score is not None and bp_score < 90:
        lines.append('      <li>Review and fix Best Practices issues</li>')
    if not seo_failed and not a11y and (bp_score is None or bp_score >= 90):
        lines.append('      <li>Verify all monitoring dashboards are active</li>')
    lines.append('    </ul>')
    lines.append('  </div>')
    lines.append('  <div class="roadmap-phase">')
    lines.append('    <h4>Weeks 2 to 3: Performance &amp; Indexation</h4>')
    lines.append('    <ul>')
    if perf_num is not None and perf_num < 50:
        lines.append('      <li>Optimize Largest Contentful Paint and Total Blocking Time</li>')
    if not_indexed:
        ni_disp = int(not_indexed) if not_indexed == int(not_indexed) else not_indexed
        lines.append(f'      <li>Resolve {escape(str(ni_disp))} non-indexed URL(s)</li>')
    if opps:
        lines.append(f'      <li>Implement {len(opps)} performance optimization(s)</li>')
    if (perf_num is None or perf_num >= 50) and not not_indexed and not opps:
        lines.append('      <li>Maintain current performance levels and monitor trends</li>')
    lines.append('    </ul>')
    lines.append('  </div>')
    lines.append('  <div class="roadmap-phase">')
    lines.append('    <h4>Week 4: Content &amp; Search Optimization</h4>')
    lines.append('    <ul>')
    if qw:
        lines.append(f'      <li>Optimize {len(qw)} quick-win queries for top-3 rankings</li>')
    lines.append('      <li>Review and improve content depth for underperforming pages</li>')
    lines.append('      <li>Set up ongoing monitoring and reporting cadence</li>')
    lines.append('    </ul>')
    lines.append('  </div>')
    lines.append('')

    lines.append('</div>')
    return "\n".join(lines)


# --- Extended Full-Audit Section Builders ---

def _extract_section_items(raw, list_keys=("items", "rows", "keywords", "questions", "gaps", "competitors", "fixes", "blocks")):
    """Normalize a list-or-dict section into (meta_dict, list_of_items)."""
    if isinstance(raw, list):
        return {}, raw
    if isinstance(raw, dict):
        for key in list_keys:
            if isinstance(raw.get(key), list):
                return raw, raw[key]
        return raw, []
    return {}, []


def _build_keyword_mix_svg(items, accent_color="#1e3a5f") -> str:
    """Build an inline SVG stacked-bar chart of Keyword Opportunity Priority and Search Intent Mix."""
    accent = _sanitize_hex_color(accent_color, default=BRAND["primary"])
    items = [it for it in _as_list(items) if isinstance(it, dict)]
    if len(items) < 2:
        return ""

    opp_counts = {"High": 0, "Medium": 0, "Low": 0}
    intent_counts = {
        "Informational": 0,
        "Commercial": 0,
        "Transactional": 0,
        "Navigational": 0,
        "Other": 0,
    }
    raw_opp_vals = [
        (
            it.get("opportunity")
            if it.get("opportunity") is not None
            else (
                it.get("priority")
                if it.get("priority") is not None
                else it.get("opportunity_score")
            )
        )
        for it in items
    ]
    numeric_opps = [_to_number(v) for v in raw_opp_vals]
    finite_nums = [n for n in numeric_opps if n is not None]
    use_five_scale = bool(finite_nums) and 0.0 < max(finite_nums) <= 5.0

    for it, raw_opp_val, opp_num in zip(items, raw_opp_vals, numeric_opps):
        if opp_num is not None:
            if use_five_scale:
                if opp_num >= 4.0:
                    opp_counts["High"] += 1
                elif opp_num >= 2.5:
                    opp_counts["Medium"] += 1
                else:
                    opp_counts["Low"] += 1
            else:
                if opp_num >= 70.0:
                    opp_counts["High"] += 1
                elif opp_num >= 40.0:
                    opp_counts["Medium"] += 1
                else:
                    opp_counts["Low"] += 1
        else:
            raw_opp = str(raw_opp_val or "").strip().lower()
            if any(k in raw_opp for k in ("high", "critical", "p0", "p1")):
                opp_counts["High"] += 1
            elif any(k in raw_opp for k in ("med", "mod", "p2")):
                opp_counts["Medium"] += 1
            else:
                opp_counts["Low"] += 1

        raw_intent = str(it.get("intent") or it.get("search_intent") or "").strip().lower()
        if "info" in raw_intent:
            intent_counts["Informational"] += 1
        elif "comm" in raw_intent:
            intent_counts["Commercial"] += 1
        elif "trans" in raw_intent:
            intent_counts["Transactional"] += 1
        elif "nav" in raw_intent:
            intent_counts["Navigational"] += 1
        else:
            intent_counts["Other"] += 1

    total = len(items)
    width, height = 680, 118
    bar_x, bar_w, bar_h = 12.0, 656.0, 18.0
    opp_buckets = [
        ("High", opp_counts["High"], "#2d6a4f"),
        ("Medium", opp_counts["Medium"], "#d4740e"),
        ("Low", opp_counts["Low"], "#94a3b8"),
    ]
    intent_all = [
        ("Informational", intent_counts["Informational"], accent),
        ("Commercial", intent_counts["Commercial"], "#b8860b"),
        ("Transactional", intent_counts["Transactional"], "#2d6a4f"),
        ("Navigational", intent_counts["Navigational"], "#64748b"),
        ("Other", intent_counts["Other"], "#94a3b8"),
    ]
    intent_buckets = [b for b in intent_all if b[1] > 0]

    def _draw_stacked_row(row_title: str, y_title: float, y_bar: float, y_leg: float, buckets: list) -> list:
        out = [
            f'    <text x="12" y="{y_title:.1f}" font-size="10.5" font-weight="bold" fill="{accent}">{escape(row_title)}</text>',
            f'    <rect x="{bar_x:.1f}" y="{y_bar:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="4" fill="#e2e8f0" />',
        ]
        cur_x = bar_x
        nz = [b for b in buckets if b[1] > 0]
        for idx, (_, cnt, clr) in enumerate(nz):
            seg_w = (cnt / total) * bar_w
            if idx == len(nz) - 1:
                seg_w = max(0.0, (bar_x + bar_w) - cur_x)
            rx = "4" if len(nz) == 1 else "2"
            out.append(
                f'    <rect x="{cur_x:.1f}" y="{y_bar:.1f}" width="{seg_w:.1f}" height="{bar_h:.1f}" rx="{rx}" fill="{clr}" />'
            )
            if seg_w >= 32.0:
                seg_fg = _contrast_text_color(clr)
                out.append(
                    f'    <text x="{cur_x + seg_w / 2.0:.1f}" y="{y_bar + 12.5:.1f}" '
                    f'font-size="9" font-weight="bold" text-anchor="middle" fill="{seg_fg}">{cnt}</text>'
                )
            cur_x += seg_w
        step = min(145.0, bar_w / max(1, len(buckets)))
        for idx, (lbl, cnt, clr) in enumerate(buckets):
            lx = bar_x + idx * step
            out.append(f'    <rect x="{lx:.1f}" y="{y_leg - 7:.1f}" width="8" height="8" rx="2" fill="{clr}" />')
            out.append(
                f'    <text x="{lx + 11:.1f}" y="{y_leg:.1f}" font-size="9" fill="#334155">'
                f'{escape(lbl)}: <tspan font-weight="bold" fill="#0f172a">{cnt}</tspan></text>'
            )
        return out

    parts = [
        '<div class="svg-chart-wrap">',
        f'  <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" role="img" aria-label="Keyword Opportunity &amp; Intent Mix">',
        f'    <text x="668" y="14" font-size="9.5" text-anchor="end" fill="#6b7280">{total} Target Keywords</text>',
    ]
    parts.extend(_draw_stacked_row("Opportunity Priority", 14.0, 20.0, 52.0, opp_buckets))
    parts.extend(_draw_stacked_row("Search Intent Mix", 70.0, 76.0, 108.0, intent_buckets))
    parts.append("  </svg>")
    parts.append(
        f'  <div class="chart-caption">Keyword Opportunity &amp; Intent Mix across {total} target keywords.</div>'
    )
    parts.append("</div>")
    return "\n".join(parts)


def _build_paa_coverage_svg(items, accent_color="#1e3a5f") -> str:
    """Build an inline SVG stacked bar showing On-Site Question Coverage for PAA queries."""
    accent = _sanitize_hex_color(accent_color, default=BRAND["primary"])
    items = [it for it in _as_list(items) if isinstance(it, dict)]
    if len(items) < 2:
        return ""

    answered = 0
    partial = 0
    unanswered = 0
    for it in items:
        ans_raw = it.get("answered_on_site")
        if ans_raw is None:
            ans_raw = it.get("answered")
        if isinstance(ans_raw, bool):
            if ans_raw:
                answered += 1
            else:
                unanswered += 1
        else:
            al = str(ans_raw if ans_raw is not None else "No").strip().lower()
            if al in ("yes", "true", "answered", "covered"):
                answered += 1
            elif al in ("partial", "partially", "weak"):
                partial += 1
            else:
                unanswered += 1

    total = len(items)
    cov_pct = int(round((answered / total) * 100.0))
    width, height = 680, 82
    bar_x, bar_y, bar_w, bar_h = 12.0, 24.0, 656.0, 22.0
    buckets = [
        ("Answered (Yes)", answered, "#2d6a4f"),
        ("Partial", partial, "#d4740e"),
        ("Unanswered Gap (No)", unanswered, "#c53030"),
    ]

    parts = [
        '<div class="svg-chart-wrap">',
        f'  <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" role="img" aria-label="On-Site Question Coverage">',
        f'    <text x="12" y="15" font-size="11" font-weight="bold" fill="{accent}">On-Site Question Coverage</text>',
        f'    <text x="668" y="15" font-size="10" font-weight="bold" text-anchor="end" fill="#4a5568">'
        f'{cov_pct}% Fully Answered ({answered}/{total})</text>',
        f'    <rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="5" fill="#e2e8f0" />',
    ]

    cur_x = bar_x
    nz = [b for b in buckets if b[1] > 0]
    for idx, (_, cnt, clr) in enumerate(nz):
        seg_w = (cnt / total) * bar_w
        if idx == len(nz) - 1:
            seg_w = max(0.0, (bar_x + bar_w) - cur_x)
        rx = "5" if len(nz) == 1 else "2"
        parts.append(
            f'    <rect x="{cur_x:.1f}" y="{bar_y:.1f}" width="{seg_w:.1f}" height="{bar_h:.1f}" rx="{rx}" fill="{clr}" />'
        )
        if seg_w >= 34.0:
            parts.append(
                f'    <text x="{cur_x + seg_w / 2.0:.1f}" y="{bar_y + 14.5:.1f}" '
                f'font-size="9.5" font-weight="bold" text-anchor="middle" fill="#ffffff">{cnt}</text>'
            )
        cur_x += seg_w

    step = bar_w / 3.0
    for idx, (lbl, cnt, clr) in enumerate(buckets):
        lx = bar_x + idx * step
        parts.append(f'    <rect x="{lx:.1f}" y="60" width="9" height="9" rx="2" fill="{clr}" />')
        parts.append(
            f'    <text x="{lx + 13:.1f}" y="68" font-size="9.5" fill="#334155">'
            f'{escape(lbl)}: <tspan font-weight="bold" fill="#0f172a">{cnt}</tspan></text>'
        )

    parts.append("  </svg>")
    parts.append(
        f'  <div class="chart-caption">On-Site Question Coverage across {total} People Also Ask &amp; buyer questions.</div>'
    )
    parts.append("</div>")
    return "\n".join(parts)


def _ranking_text(item, section):
    """Measured Google ranking of a keyword row. Any other value comes with its source or the reason it is left out.

    Must work without validate_audit_data.py, because --skip-validation does.
    """
    section_source = section.get("data_source") or section.get("source")
    rank = _measured_ranking(item, section_source) if callable(_measured_ranking) else None
    if rank is not None:
        return rank
    value = next((item[f] for f in ("current_ranking", "current_position", "position", "rank")
                  if str(item.get(f, "")).strip().lower() not in ("", "none", "not measured")), None)
    if value is None:
        return "Not measured"
    source = str(item.get("data_source") or item.get("source") or section_source or "none named").strip()
    if re.search(r"(?i)web[\s_-]*search", f"{value} {source} {item.get('source_type')}"):
        return "Not measured (value left out: a WebSearch position is not a Google ranking)"
    for label in (source, str(item.get("source_type") or "")):
        if re.search(r"(?i)estimat|unmeasured|autocomplete|inferred|onsite_ngram", label):
            return f"Not measured (value left out: {label} does not measure rankings)"
    return f"{value} (source not verified: {source})"


def _build_keyword_opportunities_section(data, section_num, accent_color="#1e3a5f"):
    """Build Keyword Opportunities section with data-source banner and table."""
    raw = _as_dict(data).get("keyword_opportunities")
    meta, items = _extract_section_items(raw)
    items = [it for it in items if isinstance(it, dict)]
    if not items and not meta.get("note") and not meta.get("disclaimer"):
        return ""

    lines = [
        f'\n<!-- {"=" * 55} {section_num}. KEYWORD OPPORTUNITIES {"=" * 3} -->',
        f'<div class="section" id="sec-{section_num}">',
        '  <div class="section-header">',
        '    <div class="section-header-row">',
        f'      <div class="section-header-title"><h2>{section_num}. Keyword Opportunities</h2></div>',
        '    </div>',
        '  </div>',
    ]
    source = meta.get("data_source") or meta.get("source") or "Audit crawl & available search data"
    note = meta.get("note") or meta.get("disclaimer") or ""
    banner = f'<strong>Data Source:</strong> {escape(str(source))}'
    if note:
        banner += f' - {escape(str(note))}'
    lines.append(f'  <div class="highlight">{banner}</div>')

    kw_svg = _build_keyword_mix_svg(items, accent_color=accent_color)
    if kw_svg:
        lines.append(kw_svg)

    if items:
        lines.append('  <table>')
        lines.append('    <thead>')
        lines.append('      <tr><th>Keyword</th><th>Cluster</th><th>Intent</th>'
                     '<th>Difficulty</th><th>Opportunity</th><th>Current Ranking</th>'
                     '<th>Recommended Action</th></tr>')
        lines.append('    </thead>')
        lines.append('    <tbody>')
        for it in items:
            kw = it.get("keyword") or it.get("query") or it.get("term") or "?"
            cluster = it.get("cluster") or it.get("topic") or it.get("group") or "-"
            intent = it.get("intent") or it.get("search_intent") or "-"
            diff = next(
                (
                    it.get(k)
                    for k in ("difficulty", "est_difficulty", "difficulty_band", "kd")
                    if it.get(k) is not None and str(it.get(k)).strip() != ""
                ),
                "-",
            )
            opp = (it.get("opportunity") if it.get("opportunity") is not None
                   else it.get("priority") or it.get("opportunity_score") or it.get("volume") or "-")
            rank = _ranking_text(it, meta)
            action = it.get("recommended_action") or it.get("action") or it.get("recommendation") or "-"
            target_url = it.get("target_url") or it.get("url") or ""
            action_html = escape(str(action))
            if target_url:
                action_html += f' ({_render_safe_link(target_url)})'
            lines.append(
                f'      <tr><td><strong>{escape(str(kw))}</strong></td>'
                f'<td>{escape(str(cluster))}</td><td>{escape(str(intent))}</td>'
                f'<td>{escape(str(diff))}</td><td>{escape(str(opp))}</td>'
                f'<td>{escape(str(rank))}</td><td>{action_html}</td></tr>'
            )
        lines.append('    </tbody>')
        lines.append('  </table>')
    lines.append('</div>')
    return "\n".join(lines)


def _build_paa_questions_section(data, section_num, accent_color="#1e3a5f"):
    """Build People Also Ask & Question Queries section."""
    raw = _as_dict(data).get("paa_and_questions")
    meta, items = _extract_section_items(raw)
    items = [it for it in items if isinstance(it, dict)]
    if not items:
        return ""

    lines = [
        f'\n<!-- {"=" * 55} {section_num}. PEOPLE ALSO ASK & QUESTIONS {"=" * 3} -->',
        f'<div class="section" id="sec-{section_num}">',
        '  <div class="section-header">',
        '    <div class="section-header-row">',
        f'      <div class="section-header-title"><h2>{section_num}. People Also Ask &amp; Question Queries</h2></div>',
        '    </div>',
        '  </div>',
    ]
    if meta.get("data_source") or meta.get("source"):
        lines.append(f'  <p class="data-freshness">Source: {escape(str(meta.get("data_source") or meta.get("source")))}</p>')

    paa_svg = _build_paa_coverage_svg(items, accent_color=accent_color)
    if paa_svg:
        lines.append(paa_svg)

    has_source_type = any(it.get("source_type") for it in items)
    lines.append('  <table>')
    lines.append('    <thead>')
    if has_source_type:
        lines.append('      <tr><th>Question</th><th>Intent</th><th>Funnel Stage</th>'
                     '<th>Answered on Site</th><th>Target URL / Format</th><th>Source Type</th></tr>')
    else:
        lines.append('      <tr><th>Question</th><th>Intent</th><th>Funnel Stage</th>'
                     '<th>Answered on Site</th><th>Target URL / Format</th></tr>')
    lines.append('    </thead>')
    lines.append('    <tbody>')
    for it in items:
        q = it.get("question") or it.get("query") or it.get("title") or "?"
        intent = it.get("intent") or "-"
        stage = it.get("funnel_stage") or it.get("stage") or it.get("funnel") or "-"
        ans_raw = it.get("answered_on_site")
        if ans_raw is None:
            ans_raw = it.get("answered")
        if isinstance(ans_raw, bool):
            ans_label = "Yes" if ans_raw else "No"
            ans_cls = "status-pass" if ans_raw else "status-fail"
        else:
            ans_label = str(ans_raw if ans_raw is not None else "No")
            al = ans_label.strip().lower()
            ans_cls = ("status-pass" if al in ("yes", "true", "answered", "covered")
                       else ("status-warn" if al in ("partial", "partially", "weak") else "status-fail"))
        target = it.get("target_url") or it.get("target") or it.get("url") or ""
        fmt = it.get("format") or it.get("recommended_format") or it.get("serp_format") or ""
        target_parts = []
        if target:
            target_parts.append(_render_safe_link(target))
        if fmt:
            target_parts.append(escape(str(fmt)))
        target_fmt_html = " | ".join(target_parts) or "-"
        src_col = f'<td>{escape(str(it.get("source_type") or "-"))}</td>' if has_source_type else ""
        lines.append(
            f'      <tr><td>{escape(str(q))}</td><td>{escape(str(intent))}</td>'
            f'<td>{escape(str(stage))}</td><td class="{ans_cls}">{escape(ans_label)}</td>'
            f'<td>{target_fmt_html}</td>{src_col}</tr>'
        )
    lines.append('    </tbody>')
    lines.append('  </table>')
    lines.append('</div>')
    return "\n".join(lines)


def _extract_competitor_dimensions(comp_raw) -> tuple:
    """Return (comp_meta, dimensions_list, competitor_names, flat_rows)."""
    comp_meta = _as_dict(comp_raw)
    dimensions = [d for d in _as_list(comp_meta.get("dimensions")) if isinstance(d, dict)]
    if dimensions:
        comp_names = []
        seen = set()

        def _add_name(raw_name):
            name = str(raw_name or "").strip()
            if name and name not in seen:
                seen.add(name)
                comp_names.append(name)

        for entry in _as_list(comp_meta.get("competitors")):
            if isinstance(entry, dict):
                _add_name(entry.get("domain") or entry.get("name") or entry.get("competitor"))
            else:
                _add_name(entry)
        for dim in dimensions:
            dim_comps = _as_dict(dim.get("competitors"))
            for cname in dim_comps.keys():
                _add_name(cname)
        return comp_meta, dimensions, comp_names, []

    comp_meta, comp_items = _extract_section_items(comp_raw)
    comp_items = [it for it in comp_items if isinstance(it, dict)]
    return comp_meta, [], [], comp_items


def _build_competitor_dimensions_table_model(
    comp_dimensions: list,
    comp_names: list,
    *,
    empty_val: str = "-",
) -> tuple:
    """Build (headers, rows) for competitor dimensions supporting dict, summary-string, and mixed rows."""
    has_winner = any(d.get("winner") for d in comp_dimensions)
    has_dict_comps = any(
        isinstance(d.get("competitors"), dict) and bool(d.get("competitors"))
        for d in comp_dimensions
    )
    has_summary_comps = any(
        d.get("competitors") is not None
        and not isinstance(d.get("competitors"), dict)
        and str(d.get("competitors")).strip() != ""
        for d in comp_dimensions
    )

    if has_dict_comps and not has_summary_comps:
        mode = "dict"
        headers = ["Dimension", "Your Site"] + list(comp_names)
    elif not has_dict_comps:
        mode = "summary"
        headers = ["Dimension", "Your Site", "Competitors"]
    else:
        mode = "mixed"
        headers = ["Dimension", "Your Site"] + list(comp_names) + ["Competitors"]
    if has_winner:
        headers.append("Winner")

    rows = []
    for dim in comp_dimensions:
        dim_label = dim.get("dimension") or dim.get("name") or dim.get("metric") or empty_val
        your_val = dim.get("your_site")
        if your_val is None:
            your_val = dim.get("site", empty_val)
        if isinstance(your_val, list):
            your_val = ", ".join(str(x) for x in your_val)

        raw_comps = dim.get("competitors")
        row = [str(dim_label), str(your_val)]
        if mode == "dict":
            dim_comps = _as_dict(raw_comps)
            for cname in comp_names:
                cval = dim_comps.get(cname, empty_val)
                if isinstance(cval, list):
                    cval = ", ".join(str(x) for x in cval)
                row.append(str(cval))
        elif mode == "summary":
            if isinstance(raw_comps, list):
                summary_val = ", ".join(str(x) for x in raw_comps) or empty_val
            elif raw_comps is not None and str(raw_comps).strip() != "":
                summary_val = str(raw_comps)
            else:
                summary_val = empty_val
            row.append(summary_val)
        else:
            if isinstance(raw_comps, dict):
                for cname in comp_names:
                    cval = raw_comps.get(cname, empty_val)
                    if isinstance(cval, list):
                        cval = ", ".join(str(x) for x in cval)
                    row.append(str(cval))
                row.append(empty_val)
            else:
                for _ in comp_names:
                    row.append(empty_val)
                if isinstance(raw_comps, list):
                    summary_val = ", ".join(str(x) for x in raw_comps) or empty_val
                elif raw_comps is not None and str(raw_comps).strip() != "":
                    summary_val = str(raw_comps)
                else:
                    summary_val = empty_val
                row.append(summary_val)

        if has_winner:
            row.append(str(dim.get("winner") or empty_val))
        rows.append(row)

    return headers, rows


def _build_competitive_and_gaps_section(data, section_num):
    """Build Competitor Comparison Snapshot and Content Gap Matrix section."""
    data = _as_dict(data)
    comp_meta, comp_dimensions, comp_names, comp_items = _extract_competitor_dimensions(
        data.get("competitor_comparison")
    )
    gap_meta, gap_items = _extract_section_items(data.get("content_gaps"))
    gap_items = [it for it in gap_items if isinstance(it, dict)]
    if (
        not comp_dimensions
        and not comp_items
        and not comp_meta.get("summary")
        and not gap_items
        and not gap_meta.get("summary")
    ):
        return "", []

    subs = []
    lines = [
        f'\n<!-- {"=" * 55} {section_num}. COMPETITIVE & CONTENT GAPS {"=" * 3} -->',
        f'<div class="section" id="sec-{section_num}">',
        '  <div class="section-header">',
        '    <div class="section-header-row">',
        f'      <div class="section-header-title"><h2>{section_num}. Competitive Snapshot &amp; Content Gaps</h2></div>',
        '    </div>',
        '  </div>',
    ]
    sub_idx = 1

    if comp_dimensions or comp_items or comp_meta.get("summary"):
        subs.append("Competitor Comparison Snapshot")
        lines.append(f'  <h3>{section_num}.{sub_idx} Competitor Comparison Snapshot</h3>')
        sub_idx += 1
        if comp_meta.get("summary"):
            lines.append(f'  <p>{escape(str(comp_meta["summary"]))}</p>')
        if comp_dimensions:
            lead_bits = []
            if comp_meta.get("selection_method"):
                lead_bits.append(f'<strong>Selection Method:</strong> {escape(str(comp_meta["selection_method"]))}')
            if comp_names:
                lead_bits.append(f'<strong>Competitors Compared:</strong> {", ".join(escape(c) for c in comp_names)}')
            if lead_bits:
                lines.append(f'  <p>{" | ".join(lead_bits)}</p>')
            headers, dim_rows = _build_competitor_dimensions_table_model(
                comp_dimensions, comp_names, empty_val="-"
            )
            lines.append('  <table>')
            lines.append(
                '    <thead><tr>'
                + ''.join(f'<th>{escape(h)}</th>' for h in headers)
                + '</tr></thead>'
            )
            lines.append('    <tbody>')
            for row in dim_rows:
                row_cells = [f'<td><strong>{escape(row[0])}</strong></td>']
                row_cells.extend(f'<td>{escape(cell)}</td>' for cell in row[1:])
                lines.append('      <tr>' + ''.join(row_cells) + '</tr>')
            lines.append('    </tbody></table>')
        elif comp_items:
            columns = _as_list(comp_meta.get("columns"))
            if columns:
                lines.append('  <table>')
                lines.append('    <thead><tr>' + ''.join(f'<th>{escape(str(c))}</th>' for c in columns) + '</tr></thead>')
                lines.append('    <tbody>')
                for row in comp_items:
                    cells = ''.join(f'<td>{escape(str(row.get(c, "-")))}</td>' for c in columns)
                    lines.append(f'      <tr>{cells}</tr>')
                lines.append('    </tbody></table>')
            else:
                # Build clean columns from union of keys preserving order
                preferred = ["domain", "competitor", "name", "authority", "organic_keywords",
                             "content_depth", "schema", "strengths", "gaps", "notes"]
                seen_keys = []
                for k in preferred:
                    if any(k in row for row in comp_items):
                        seen_keys.append(k)
                for row in comp_items:
                    for k in row.keys():
                        if k not in seen_keys:
                            seen_keys.append(k)
                seen_keys = seen_keys[:8]
                lines.append('  <table>')
                lines.append(
                    '    <thead><tr>'
                    + ''.join(f'<th>{escape(str(k).replace("_", " ").title())}</th>' for k in seen_keys)
                    + '</tr></thead>'
                )
                lines.append('    <tbody>')
                for row in comp_items:
                    cells = []
                    for k in seen_keys:
                        val = row.get(k, "-")
                        if isinstance(val, list):
                            val = ", ".join(str(x) for x in val)
                        cells.append(f'<td>{escape(str(val))}</td>')
                    lines.append('      <tr>' + ''.join(cells) + '</tr>')
                lines.append('    </tbody></table>')

    if gap_items or gap_meta.get("summary"):
        subs.append("Content Gap Matrix")
        lines.append(f'  <h3>{section_num}.{sub_idx} Content Gap Matrix</h3>')
        if gap_meta.get("summary"):
            lines.append(f'  <p>{escape(str(gap_meta["summary"]))}</p>')
        if gap_items:
            has_why = any(g.get("why_it_matters") for g in gap_items)
            has_effort = any(g.get("effort") for g in gap_items)
            lines.append('  <table>')
            lines.append('    <thead>')
            extra_heads = ""
            if has_why:
                extra_heads += '<th>Why It Matters</th>'
            if has_effort:
                extra_heads += '<th>Effort</th>'
            lines.append(
                '      <tr><th>Topic / Gap</th><th>Intent / Stage</th><th>Competitor Coverage</th>'
                '<th>Site Status / Gap Type</th><th>Priority</th><th>Recommended Content</th>'
                + extra_heads
                + '</tr>'
            )
            lines.append('    </thead>')
            lines.append('    <tbody>')
            for g in gap_items:
                topic = g.get("topic") or g.get("gap") or g.get("title") or "?"
                intent_raw = str(g.get("intent") or "").strip()
                stage_raw = str(g.get("funnel_stage") or g.get("stage") or "").strip()
                if intent_raw and stage_raw and intent_raw.lower() != stage_raw.lower():
                    intent_disp = f"{intent_raw} ({stage_raw})"
                else:
                    intent_disp = intent_raw or stage_raw or "-"
                comp_cov = g.get("competitor_coverage") or g.get("competitors") or "-"
                if isinstance(comp_cov, list):
                    comp_cov = ", ".join(str(x) for x in comp_cov)
                site_status = g.get("site_status") or g.get("status")
                gap_type = g.get("gap_type")
                if site_status and gap_type and str(site_status).strip().lower() != str(gap_type).strip().lower():
                    status = f"{site_status} ({gap_type})"
                else:
                    status = site_status or gap_type or "Missing"
                prio = g.get("priority") or g.get("severity") or "Medium"
                prio_cls = _severity_badge_class(prio)
                rec = (
                    g.get("recommended_content")
                    or g.get("recommended_format")
                    or g.get("recommendation")
                    or g.get("format")
                    or "-"
                )
                extra_cells = ""
                if has_why:
                    extra_cells += f'<td>{escape(str(g.get("why_it_matters") or "-"))}</td>'
                if has_effort:
                    extra_cells += f'<td>{escape(str(g.get("effort") or "-"))}</td>'
                lines.append(
                    f'      <tr><td><strong>{escape(str(topic))}</strong></td>'
                    f'<td>{escape(str(intent_disp))}</td><td>{escape(str(comp_cov))}</td>'
                    f'<td>{escape(str(status))}</td><td class="{prio_cls}">{escape(str(prio))}</td>'
                    f'<td>{escape(str(rec))}</td>{extra_cells}</tr>'
                )
            lines.append('    </tbody>')
            lines.append('  </table>')

    lines.append('</div>')
    return "\n".join(lines), subs


_FALLBACK_LIVE_ASSISTANT_SCRAPERS = (
    "dataforseo",
    "chatgpt scraper",
    "chatgpt_scraper",
    "perplexity api",
    "perplexity_api",
)

_FALLBACK_PROXY_VISIBILITY_TOKENS = (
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


def _assistant_visibility_title(vis) -> str:
    """Return an honest section title distinguishing live assistant scrapers from WebSearch proxies."""
    if isinstance(vis, str):
        source_text, method_text = "", vis.strip()
    else:
        vis_d = _as_dict(vis)
        source_text = str(
            vis_d.get("measurement_tool") or vis_d.get("data_source") or vis_d.get("source") or ""
        ).strip()
        method_text = str(vis_d.get("method") or "").strip()
    if source_text or method_text:
        if callable(_is_live_assistant_visibility_source):
            if _is_live_assistant_visibility_source(source_text, method_text):
                return "Live Assistant Visibility Snapshot"
            return "Search & Entity Grounding Check (WebSearch Proxy)"
        combined = f"{source_text} {method_text}".strip().lower()
        if any(
            re.search(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])", combined)
            for tok in _FALLBACK_PROXY_VISIBILITY_TOKENS
        ):
            return "Search & Entity Grounding Check (WebSearch Proxy)"
        if any(
            re.search(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])", combined)
            for tok in _FALLBACK_LIVE_ASSISTANT_SCRAPERS
        ):
            return "Live Assistant Visibility Snapshot"
        return "Search & Entity Grounding Check (WebSearch Proxy)"
    return "Search & Entity Grounding Check (WebSearch Proxy)"


def _normalize_domain_host(domain: str) -> str:
    """Extract a normalized bare hostname (without www.) from a domain or URL."""
    raw = str(domain or "").strip().lower()
    if not raw:
        return ""
    candidate = raw if "://" in raw else f"https://{raw}"
    try:
        host = (urlsplit(candidate).hostname or "").strip(".").lower()
    except ValueError:
        return ""
    return host.removeprefix("www.")


def _source_matches_domain(src, norm_domain: str) -> bool:
    """Return True when src URL or hostname equals norm_domain or is a subdomain of it."""
    target = _normalize_domain_host(norm_domain)
    if not target:
        return False
    host = _normalize_domain_host(str(src or ""))
    if not host:
        return False
    return host == target or host.endswith("." + target)


def _build_ai_citation_gap_svg(vis: dict, domain: str = "", accent_color: str = "#1e3a5f") -> str:
    """Build an inline SVG comparing brand/topic visibility against direct own-domain citations."""
    accent = _sanitize_hex_color(accent_color, default=BRAND["primary"])
    vis = _as_dict(vis)
    queries = [
        q for q in _as_list(vis.get("queries") or vis.get("items") or vis.get("rows"))
        if isinstance(q, dict)
    ]
    if not queries:
        return ""

    total = len(queries)
    appeared_cnt = 0
    cited_cnt = 0
    norm_domain = _normalize_domain_host(domain)
    has_explicit_domain_cited = any(q.get("domain_cited") is not None for q in queries)
    can_measure_domain_cited = bool(norm_domain or has_explicit_domain_cited)

    for q in queries:
        app_raw = q.get("appeared")
        if isinstance(app_raw, bool):
            if app_raw:
                appeared_cnt += 1
        elif str(app_raw or "").strip().lower() in ("yes", "true", "cited", "mentioned"):
            appeared_cnt += 1

        dc_raw = q.get("domain_cited")
        if dc_raw is not None:
            if isinstance(dc_raw, bool):
                if dc_raw:
                    cited_cnt += 1
            elif str(dc_raw).strip().lower() in ("yes", "true"):
                cited_cnt += 1
        elif norm_domain:
            cited = q.get("cited_sources") or q.get("sources_cited") or q.get("sources") or []
            cited_list = cited if isinstance(cited, list) else [cited]
            if any(_source_matches_domain(src, norm_domain) for src in cited_list):
                cited_cnt += 1

    app_pct = int(round((appeared_cnt / total) * 100.0))
    cited_pct = int(round((cited_cnt / total) * 100.0))
    cited_color = (
        "#c53030" if cited_pct == 0 else ("#d4740e" if cited_pct < 50 else "#2d6a4f")
    )

    width, height = 680, 104
    bar_x, bar_w, bar_h = 232.0, 326.0, 18.0
    app_w = (appeared_cnt / total) * bar_w
    cited_w = (cited_cnt / total) * bar_w

    parts = [
        '<div class="svg-chart-wrap">',
        f'  <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" role="img" aria-label="Visibility vs. Domain Citation Gap">',
        f'    <text x="12" y="16" font-size="11" font-weight="bold" fill="{accent}">Visibility vs. Domain Citation Gap</text>',
        f'    <text x="668" y="16" font-size="9.5" text-anchor="end" fill="#6b7280">{total} Tested Queries</text>',
        '    <text x="12" y="47" font-size="10.5" fill="#1e293b">Brand / Topic Appeared in Results</text>',
        f'    <rect x="{bar_x:.1f}" y="34" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="4" fill="#e2e8f0" />',
    ]
    if app_w > 0:
        parts.append(
            f'    <rect x="{bar_x:.1f}" y="34" width="{max(4.0, app_w):.1f}" height="{bar_h:.1f}" rx="4" fill="{accent}" />'
        )
    parts.append(
        f'    <text x="568" y="47" font-size="10.5" font-weight="bold" fill="{accent}">'
        f'{appeared_cnt} / {total} ({app_pct}%)</text>'
    )
    parts.append('    <text x="12" y="79" font-size="10.5" fill="#1e293b">Own Domain Directly Cited</text>')
    parts.append(
        f'    <rect x="{bar_x:.1f}" y="66" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="4" fill="#e2e8f0" />'
    )
    if can_measure_domain_cited:
        if cited_w > 0:
            parts.append(
                f'    <rect x="{bar_x:.1f}" y="66" width="{max(4.0, cited_w):.1f}" height="{bar_h:.1f}" rx="4" fill="{cited_color}" />'
            )
        parts.append(
            f'    <text x="568" y="79" font-size="10.5" font-weight="bold" fill="{cited_color}">'
            f'{cited_cnt} / {total} ({cited_pct}%)</text>'
        )
    else:
        parts.append(
            '    <text x="395" y="79" font-size="9.5" font-style="italic" text-anchor="middle" fill="#6b7280">'
            'Not measured (domain omitted)</text>'
        )
        parts.append(
            '    <text x="568" y="79" font-size="9.5" fill="#6b7280">Not measured</text>'
        )
    parts.append("  </svg>")
    parts.append(
        '  <div class="chart-caption">Visibility vs. Domain Citation Gap '
        '(comparing overall brand/topic presence against direct own-domain citations).</div>'
    )
    parts.append("</div>")
    return "\n".join(parts)


def _build_assistant_visibility_section(
    vis: dict, section_num: int, sub_idx: int, domain: str = "", accent_color: str = "#1e3a5f"
) -> tuple:
    """Build the assistant visibility or WebSearch grounding subsection and return (html, title)."""
    vis = _as_dict(vis)
    title = _assistant_visibility_title(vis)
    lines = [f'  <h3>{section_num}.{sub_idx} {escape(title)}</h3>']

    disclaimer = vis.get("disclaimer") or (
        "Point-in-time qualitative snapshot only. Live AI assistant answers are non-deterministic "
        "and vary by model version, prompt wording, region, and date. Do not interpret this table as a fixed score."
    )
    captured = vis.get("captured_at") or vis.get("tested_date") or vis.get("date") or ""
    method_raw = vis.get("method") or ""
    meta_notes = []
    if captured:
        meta_notes.append(f'Captured: {escape(str(captured))}')
    if method_raw:
        meta_notes.append(f'Method: {escape(str(method_raw))}')
    cap_note = f' ({", ".join(meta_notes)})' if meta_notes else ""
    lines.append(
        f'  <div class="highlight"><strong>Point-in-Time Snapshot Disclaimer{cap_note}:</strong> '
        f'{escape(str(disclaimer))}</div>'
    )

    gap_svg = _build_ai_citation_gap_svg(vis, domain=domain, accent_color=accent_color)
    if gap_svg:
        lines.append(gap_svg)

    queries = [q for q in _as_list(vis.get("queries") or vis.get("items") or vis.get("rows")) if isinstance(q, dict)]
    if queries:
        has_surface = any(q.get("assistant") or q.get("surface") or q.get("engine") for q in queries)
        has_domain_cited = any("domain_cited" in q and q.get("domain_cited") is not None for q in queries)
        lines.append('  <table>')
        head_cols = ['<th>Query</th>']
        if has_surface:
            head_cols.append('<th>Assistant</th>')
        head_cols.append('<th>Appeared</th>')
        if has_domain_cited:
            head_cols.append('<th>Domain Cited</th>')
        head_cols.extend(['<th>Cited Sources</th>', '<th>Factual Errors</th>'])
        lines.append('    <thead><tr>' + ''.join(head_cols) + '</tr></thead>')
        lines.append('    <tbody>')
        for q in queries:
            q_text = q.get("query") or q.get("prompt") or "?"
            surface = q.get("assistant") or q.get("surface") or q.get("engine") or "-"
            app_raw = q.get("appeared")
            if isinstance(app_raw, bool):
                app_disp = "Yes" if app_raw else "No"
                app_cls = "status-pass" if app_raw else "status-fail"
            else:
                app_disp = str(app_raw if app_raw is not None else "No")
                al = app_disp.strip().lower()
                app_cls = ("status-pass" if al in ("yes", "true", "cited", "mentioned")
                           else ("status-warn" if al in ("partial", "partly") else "status-fail"))
            cited = q.get("cited_sources") or q.get("sources_cited") or q.get("sources") or []
            if isinstance(cited, list):
                cited_disp = ", ".join(str(c) for c in cited) if cited else "None"
            else:
                cited_disp = str(cited)
            errors = q.get("factual_errors") or q.get("errors") or ""
            if isinstance(errors, list):
                err_disp = "; ".join(str(e) for e in errors) if errors else "None"
            else:
                err_disp = str(errors) if errors else "None"
            err_cls = "status-fail" if err_disp.lower() not in ("none", "no", "-", "") else "status-pass"

            row_cols = [f'<td>{escape(str(q_text))}</td>']
            if has_surface:
                row_cols.append(f'<td>{escape(str(surface))}</td>')
            row_cols.append(f'<td class="{app_cls}">{escape(app_disp)}</td>')
            if has_domain_cited:
                dc_raw = q.get("domain_cited")
                if isinstance(dc_raw, bool):
                    dc_disp = "Yes" if dc_raw else "No"
                    dc_cls = "status-pass" if dc_raw else "status-fail"
                elif dc_raw is None:
                    dc_disp = "-"
                    dc_cls = ""
                else:
                    dc_disp = str(dc_raw)
                    dc_cls = "status-pass" if dc_disp.strip().lower() in ("yes", "true") else "status-fail"
                cls_attr = f' class="{dc_cls}"' if dc_cls else ""
                row_cols.append(f'<td{cls_attr}>{escape(dc_disp)}</td>')
            row_cols.append(f'<td>{escape(cited_disp)}</td>')
            row_cols.append(f'<td class="{err_cls}">{escape(err_disp)}</td>')
            lines.append('      <tr>' + ''.join(row_cols) + '</tr>')
        lines.append('    </tbody>')
        lines.append('  </table>')

    recheck_date = vis.get("recheck_date") or vis.get("next_check") or vis.get("recheck_after")
    if recheck_date:
        lines.append(f'  <p class="data-freshness"><strong>30-Day Recheck Target:</strong> {escape(str(recheck_date))}</p>')

    return "\n".join(lines), title


def _build_ai_and_entity_section(data, section_num, domain="", accent_color="#1e3a5f"):
    """Build AI Search & Agentic Readiness, Live Assistant Visibility Snapshot, and Off-Site Entity sections."""
    data = _as_dict(data)
    ai = _as_dict(data.get("ai_readiness"))
    vis = _as_dict(data.get("assistant_visibility"))
    entity = _as_dict(data.get("offsite_entity"))
    if not ai and not vis and not entity:
        return "", []

    subs = []
    lines = [
        f'\n<!-- {"=" * 55} {section_num}. AI SEARCH & ENTITY READINESS {"=" * 3} -->',
        f'<div class="section" id="sec-{section_num}">',
        '  <div class="section-header">',
        '    <div class="section-header-row">',
        f'      <div class="section-header-title"><h2>{section_num}. AI Search, Visibility &amp; Entity Integrity</h2></div>',
        '    </div>',
        '  </div>',
    ]
    sub_idx = 1

    if ai:
        subs.append("AI Search & Agentic Readiness")
        lines.append(f'  <h3>{section_num}.{sub_idx} AI Search &amp; Agentic Readiness</h3>')
        sub_idx += 1
        if ai.get("summary"):
            lines.append(f'  <p>{escape(str(ai["summary"]))}</p>')
        cards = []
        if ai.get("score") is not None:
            sc_num = _to_number(ai["score"])
            sc_disp = f"{sc_num:g}/100" if sc_num is not None else str(ai["score"])
            cards.append((sc_disp, "AI Readiness Score", _audit_score_color(sc_num)))
        if ai.get("citability_score") is not None:
            cs_num = _to_number(ai["citability_score"])
            cs_disp = f"{cs_num:g}/100" if cs_num is not None else str(ai["citability_score"])
            cards.append((cs_disp, "Citability Score", _audit_score_color(cs_num)))
        if ai.get("agentic_fraction"):
            accent = _sanitize_hex_color(accent_color, default=BRAND["primary"])
            cards.append((str(ai["agentic_fraction"]), "Agentic Browsing", accent))
        if ai.get("llms_txt") is not None:
            llms = ai["llms_txt"]
            llms_disp = llms.get("status", "Present") if isinstance(llms, dict) else ("Present" if llms is True else ("Missing" if llms is False else str(llms)))
            cards.append((llms_disp, "llms.txt", BRAND["secondary"]))
        if cards:
            col_cls = "four-col" if len(cards) >= 3 else "two-col"
            lines.append(f'  <div class="{col_cls}">')
            for val, lbl, clr in cards[:4]:
                lines.append(f'    <div class="col">{_metric_card(val, lbl, clr)}</div>')
            lines.append('  </div>')

        crawlers = ai.get("crawlers") or ai.get("ai_crawlers")
        if isinstance(crawlers, dict) and crawlers:
            lines.append('  <table>')
            lines.append('    <thead><tr><th>AI Crawler / Policy</th><th>Status</th></tr></thead>')
            lines.append('    <tbody>')
            for bot, status in crawlers.items():
                st_str = str(status)
                st_cls = "status-pass" if "allow" in st_str.lower() else ("status-fail" if "block" in st_str.lower() or "disallow" in st_str.lower() else "status-warn")
                lines.append(f'      <tr><td>{escape(str(bot))}</td><td class="{st_cls}">{escape(st_str)}</td></tr>')
            lines.append('    </tbody></table>')
        elif isinstance(crawlers, list) and crawlers:
            lines.append('  <table>')
            lines.append('    <thead><tr><th>AI Crawler</th><th>Status</th><th>Notes</th></tr></thead>')
            lines.append('    <tbody>')
            for item in crawlers:
                item = _as_dict(item)
                st_str = str(item.get("status", "-"))
                st_cls = "status-pass" if "allow" in st_str.lower() else ("status-fail" if "block" in st_str.lower() or "disallow" in st_str.lower() else "status-warn")
                lines.append(
                    f'      <tr><td>{escape(str(item.get("crawler") or item.get("name") or "?"))}</td>'
                    f'<td class="{st_cls}">{escape(st_str)}</td>'
                    f'<td>{escape(str(item.get("notes") or "-"))}</td></tr>'
                )
            lines.append('    </tbody></table>')

        ai_checks = _as_list(ai.get("checks") or ai.get("signals"))
        if ai_checks:
            lines.append('  <ul>')
            for chk in ai_checks:
                if isinstance(chk, dict):
                    lines.append(f'    <li><strong>{escape(str(chk.get("name", "Check")))}:</strong> '
                                 f'{escape(str(chk.get("status") or chk.get("detail") or ""))}</li>')
                else:
                    lines.append(f'    <li>{escape(str(chk))}</li>')
            lines.append('  </ul>')

    if vis:
        vis_html, vis_title = _build_assistant_visibility_section(
            vis, section_num, sub_idx, domain=domain, accent_color=accent_color
        )
        subs.append(vis_title)
        lines.append(vis_html)
        sub_idx += 1

    if entity:
        subs.append("Off-Site Entity & Fact Consistency")
        lines.append(f'  <h3>{section_num}.{sub_idx} Off-Site Entity &amp; Fact Consistency</h3>')
        entity_meta = []
        if entity.get("canonical_name"):
            entity_meta.append(f'<strong>Canonical Name:</strong> {escape(str(entity["canonical_name"]))}')
        alt_names = _coerce_items(entity.get("alternate_names"))
        if alt_names:
            alt_txt = ", ".join(escape(str(a)) for a in alt_names)
            entity_meta.append(f'<strong>Alternate Names:</strong> {alt_txt}')
        if entity_meta:
            lines.append(f'  <p>{" | ".join(entity_meta)}</p>')
        profiles = [p for p in _as_list(entity.get("profiles")) if isinstance(p, dict)]
        if profiles:
            lines.append('  <h4>Verified Profiles &amp; Directories</h4>')
            lines.append('  <table>')
            lines.append('    <thead><tr><th>Platform</th><th>URL / Handle</th><th>Status</th><th>Notes</th></tr></thead>')
            lines.append('    <tbody>')
            for p in profiles:
                st_raw = p.get("status")
                if not st_raw:
                    parts = []
                    if p.get("facts_status"):
                        parts.append(str(p["facts_status"]))
                    if p.get("name_match") and str(p["name_match"]).lower() not in ("match", "exact"):
                        parts.append(f"Name {p['name_match']}")
                    elif not parts and p.get("name_match"):
                        parts.append(str(p["name_match"]))
                    if p.get("links_to_site") is False:
                        parts.append("No site link")
                    st = "; ".join(parts) if parts else "-"
                else:
                    st = str(st_raw)
                st_low = st.lower()
                st_cls = (
                    "status-pass"
                    if any(
                        k in st_low
                        for k in ("verified", "consistent", "match", "active", "present", "exact", "aligned")
                    )
                    and not any(
                        k in st_low
                        for k in ("mismatch", "conflict", "no site link", "stale", "missing", "unclaimed")
                    )
                    else (
                        "status-fail"
                        if any(k in st_low for k in ("missing", "mismatch", "conflict", "unclaimed", "no site link"))
                        else "status-warn"
                    )
                )
                profile_ref = p.get("url") or p.get("handle") or "-"
                lines.append(
                    f'      <tr><td>{escape(str(p.get("platform") or p.get("name") or "?"))}</td>'
                    f'<td>{_render_safe_link(profile_ref)}</td>'
                    f'<td class="{st_cls}">{escape(st)}</td>'
                    f'<td>{escape(str(p.get("notes") or p.get("details") or "-"))}</td></tr>'
                )
            lines.append('    </tbody></table>')

        contradictions = _as_list(entity.get("fact_contradictions") or entity.get("contradictions"))
        if contradictions:
            lines.append('  <h4>Cross-Page &amp; Off-Site Fact Contradictions</h4>')
            lines.append('  <table>')
            lines.append('    <thead><tr><th>Fact / Attribute</th><th>On-Site Claim</th>'
                         '<th>Conflicting Claim</th><th>Source / Action</th><th>Severity</th></tr></thead>')
            lines.append('    <tbody>')
            for c in contradictions:
                if isinstance(c, dict):
                    sev = str(c.get("severity") or "High")
                    onsite_val = c.get("onsite") or c.get("on_site") or c.get("site_value")
                    offsite_val = c.get("offsite") or c.get("other") or c.get("conflict")
                    src_list = [s for s in _as_list(c.get("sources")) if isinstance(s, dict)]
                    if not onsite_val and len(src_list) >= 1:
                        onsite_val = f'{src_list[0].get("location", "")}: {src_list[0].get("value", "")}'.strip(": ")
                    if not offsite_val and len(src_list) >= 2:
                        offsite_val = "; ".join(
                            f'{s.get("location", "")}: {s.get("value", "")}'.strip(": ")
                            for s in src_list[1:]
                        )
                    source_ref = c.get("source") or c.get("url") or c.get("action") or "-"
                    lines.append(
                        f'      <tr><td><strong>{escape(str(c.get("fact") or c.get("attribute") or "?"))}</strong></td>'
                        f'<td>{escape(str(onsite_val or "-"))}</td>'
                        f'<td>{escape(str(offsite_val or "-"))}</td>'
                        f'<td>{_render_safe_link(source_ref)}</td>'
                        f'<td class="{_severity_badge_class(sev)}">{escape(sev)}</td></tr>'
                    )
                else:
                    lines.append(f'      <tr><td colspan="5">{escape(str(c))}</td></tr>')
            lines.append('    </tbody></table>')

    lines.append('</div>')
    return "\n".join(lines), subs


def _build_supplementary_section(data, section_num):
    """Build Supplementary Findings section (Backlinks/Authority, SXO, Visual/Mobile, etc.)."""
    supp = _as_dict(data).get("supplementary")
    if not supp:
        return "", []

    items = []
    if isinstance(supp, dict):
        label_map = {
            "backlinks": "Backlinks & Authority",
            "authority": "Authority Signals",
            "sxo": "Search Experience Optimization (SXO)",
            "visual": "Visual & Mobile Rendering",
            "mobile": "Mobile Usability",
            "local": "Local SEO Signals",
            "ecommerce": "E-Commerce SEO",
        }
        for key, val in supp.items():
            if not val:
                continue
            title = label_map.get(str(key).lower(), str(key).replace("_", " ").title())
            items.append((title, val))
    elif isinstance(supp, list):
        for idx, entry in enumerate(supp, 1):
            if isinstance(entry, dict):
                items.append((str(entry.get("title") or entry.get("name") or f"Area {idx}"), entry))
            else:
                items.append((f"Note {idx}", {"summary": str(entry)}))

    if not items:
        return "", []

    subs = [title for title, _ in items]
    lines = [
        f'\n<!-- {"=" * 55} {section_num}. SUPPLEMENTARY FINDINGS {"=" * 3} -->',
        f'<div class="section" id="sec-{section_num}">',
        '  <div class="section-header">',
        '    <div class="section-header-row">',
        f'      <div class="section-header-title"><h2>{section_num}. Supplementary Findings</h2></div>',
        '    </div>',
        '  </div>',
    ]

    for idx, (title, val) in enumerate(items, 1):
        lines.append(f'  <h3>{section_num}.{idx} {escape(title)}</h3>')
        if isinstance(val, dict):
            rendered_body = False
            summary_txt = val.get("summary")
            verdict_txt = val.get("verdict")
            desc_txt = val.get("description")
            if summary_txt:
                lines.append(f'  <p>{escape(str(summary_txt))}</p>')
                rendered_body = True
                if verdict_txt and str(verdict_txt) != str(summary_txt):
                    lines.append(f'  <p><strong>Verdict:</strong> {escape(str(verdict_txt))}</p>')
                if desc_txt and str(desc_txt) != str(summary_txt):
                    lines.append(f'  <p>{escape(str(desc_txt))}</p>')
            elif verdict_txt and desc_txt and str(verdict_txt) != str(desc_txt):
                lines.append(f'  <p><strong>Verdict:</strong> {escape(str(verdict_txt))}</p>')
                lines.append(f'  <p>{escape(str(desc_txt))}</p>')
                rendered_body = True
            elif verdict_txt or desc_txt:
                lines.append(f'  <p>{escape(str(verdict_txt or desc_txt))}</p>')
                rendered_body = True
            metrics = _as_dict(val.get("metrics"))
            if metrics:
                lines.append('  <table><thead><tr><th>Metric</th><th>Value</th></tr></thead><tbody>')
                for mk, mv in metrics.items():
                    lines.append(f'    <tr><td>{escape(str(mk).replace("_", " ").title())}</td><td>{escape(str(mv))}</td></tr>')
                lines.append('  </tbody></table>')
                rendered_body = True
            findings = _coerce_items(val.get("findings") or val.get("issues") or val.get("items"))
            if findings:
                lines.append('  <ul>')
                for f in findings:
                    if isinstance(f, dict):
                        ft = escape(str(_finding_title(f)))
                        fd = escape(str(_finding_description(f)))
                        lines.append(f'    <li><strong>{ft}</strong>{": " + fd if fd else ""}</li>')
                    else:
                        lines.append(f'    <li>{escape(str(f))}</li>')
                lines.append('  </ul>')
                rendered_body = True
            if val.get("recommendation"):
                lines.append(f'  <p><strong>Recommendation:</strong> {escape(str(val["recommendation"]))}</p>')
                rendered_body = True
            if not rendered_body:
                extras = [
                    (k, v)
                    for k, v in val.items()
                    if v is not None and str(v).strip() != "" and k not in ("title", "name")
                ]
                if extras:
                    lines.append('  <ul>')
                    for ek, ev in extras:
                        lines.append(
                            f'    <li><strong>{escape(str(ek).replace("_", " ").title())}:</strong> '
                            f'{escape(str(ev))}</li>'
                        )
                    lines.append('  </ul>')
                else:
                    lines.append('  <p>No additional details recorded.</p>')
        elif isinstance(val, list):
            lines.append('  <ul>')
            for entry in val:
                lines.append(f'    <li>{escape(str(entry))}</li>')
            lines.append('  </ul>')
        else:
            lines.append(f'  <p>{escape(str(val))}</p>')

    lines.append('</div>')
    return "\n".join(lines), subs


def _read_confined_fix_file(raw_path: str, output_dir: Optional[Path]) -> tuple:
    """Safely read a fix snippet only if it resolves strictly inside output_dir/fixes/.

    Returns (content_or_None, error_message_or_None).
    """
    if not raw_path or output_dir is None:
        return None, "No fixes directory available to load external snippet."
    if "\x00" in str(raw_path):
        return None, "Fix file path rejected: invalid path."
    if _is_unc_or_device_path(str(raw_path)):
        return None, "Fix file path rejected: UNC or device paths are not permitted."
    try:
        fixes_dir = Path(output_dir) / "fixes"
        fixes_root = os.path.realpath(str(fixes_dir))
        p = Path(str(raw_path))
        candidates = []
        if p.is_absolute():
            candidates.append(str(p))
        else:
            candidates.append(os.path.join(str(output_dir), str(p)))
            if (not p.parts or p.parts[0] != "fixes") and ".." not in p.parts:
                candidates.append(os.path.join(fixes_root, str(p)))

        resolved = None
        for cand in candidates:
            real_cand = os.path.realpath(cand)
            try:
                common = os.path.commonpath([fixes_root, real_cand])
            except ValueError:
                continue
            if common == fixes_root and real_cand != fixes_root:
                resolved = real_cand
                break

        if resolved is None:
            return None, "Fix file path rejected: must reside inside output_dir/fixes/."
        if not os.path.isfile(resolved):
            return None, f"Fix file not found inside fixes/: {p.name}"
        max_bytes = 200_000
        with open(resolved, "rb") as fh:
            raw = fh.read(max_bytes + 1)
        truncated = len(raw) > max_bytes
        text = raw[:max_bytes].decode("utf-8", errors="replace")
        if truncated:
            text += "\n\n[Truncated at 200 KB for report display; open full file in fixes/]"
        return text, None
    except (OSError, ValueError):
        return None, "Fix file path rejected: unable to resolve safely inside fixes/."


def _collect_fix_kit_entries(data) -> list:
    """Gather all fix blocks from fix_kit, fix_blocks, and finding.code_fix."""
    data = _as_dict(data)
    entries = []
    for key in ("fix_kit", "fix_blocks"):
        raw_block = data.get(key)
        if isinstance(raw_block, dict):
            matched_keys = [lk for lk in FIX_KIT_LIST_KEYS if isinstance(raw_block.get(lk), list)]
            if matched_keys:
                for lk in matched_keys:
                    for it in raw_block[lk]:
                        if isinstance(it, dict):
                            entries.append(it)
                        elif isinstance(it, str) and it.strip():
                            entries.append({"title": "Code Fix", "content": it})
                continue
        _, items = _extract_section_items(raw_block, list_keys=FIX_KIT_LIST_KEYS)
        for it in items:
            if isinstance(it, dict):
                entries.append(it)
            elif isinstance(it, str) and it.strip():
                entries.append({"title": "Code Fix", "content": it})

    for cat in _as_list(data.get("categories")):
        if not isinstance(cat, dict):
            continue
        cat_name = str(cat.get("name", ""))
        for finding in _coerce_items(cat.get("findings")):
            if not isinstance(finding, dict):
                continue
            cf = finding.get("code_fix")
            if not cf:
                continue
            default_title = f"{_finding_title(finding)} ({cat_name})" if cat_name else _finding_title(finding)
            if isinstance(cf, dict):
                merged = dict(cf)
                merged.setdefault("title", default_title)
                entries.append(merged)
            elif isinstance(cf, str) and cf.strip():
                entries.append({
                    "title": default_title,
                    "content": cf,
                })
            elif isinstance(cf, list):
                for cf_idx, sub in enumerate(cf, 1):
                    if isinstance(sub, dict):
                        merged = dict(sub)
                        merged.setdefault("title", f"{default_title} #{cf_idx}")
                        entries.append(merged)
                    elif isinstance(sub, str) and sub.strip():
                        entries.append({
                            "title": f"{default_title} #{cf_idx}",
                            "content": sub,
                        })
    return entries


def _build_fix_kit_section(data, output_dir, section_num):
    """Build the Ready-to-Paste Fix Kit section with safe file confinement and copy buttons."""
    entries = _collect_fix_kit_entries(data)
    raw_fk = _as_dict(_as_dict(data).get("fix_kit"))
    top_unconfirmed = _coerce_items(raw_fk.get("unconfirmed_facts"))
    if not entries and not top_unconfirmed:
        return ""

    lines = [
        f'\n<!-- {"=" * 55} {section_num}. READY-TO-PASTE FIX KIT {"=" * 3} -->',
        f'<div class="section" id="sec-{section_num}">',
        '  <div class="section-header">',
        '    <div class="section-header-row">',
        f'      <div class="section-header-title"><h2>{section_num}. Ready-to-Paste Fix Kit</h2></div>',
        '    </div>',
        '  </div>',
        '  <p>Implementation-ready snippets for engineers and CMS editors. Review all placeholders and verify against production configuration before deploying.</p>',
    ]

    if top_unconfirmed:
        lines.append('  <div class="highlight">')
        lines.append('    <span class="status-warn">Review Required:</span> Unconfirmed facts to verify before deploying fix-kit files:')
        lines.append('    <ul>')
        for fact in top_unconfirmed:
            lines.append(f'      <li>{escape(str(fact))}</li>')
        lines.append('    </ul>')
        lines.append('  </div>')

    for idx, entry in enumerate(entries, 1):
        title = str(
            entry.get("title")
            or entry.get("name")
            or entry.get("filename")
            or entry.get("path")
            or f"Fix {idx}"
        )
        target = entry.get("target") or next((entry.get(k) for k in FIX_KIT_PATH_KEYS if entry.get(k)), "")
        fix_type = entry.get("type") or ""
        lang = entry.get("language") or entry.get("format") or ""
        impact = entry.get("impact") or ""
        effort = entry.get("effort") or ""
        notes = entry.get("notes") or entry.get("description") or ""
        has_placeholders = bool(entry.get("has_placeholders"))
        unconfirmed = _coerce_items(entry.get("unconfirmed_facts"))

        content = None
        for ckey in ("content", "code", "snippet", "code_fix", "text"):
            cval = entry.get(ckey)
            if isinstance(cval, str) and cval.strip():
                content = cval
                break

        file_err = None
        raw_path = next((entry.get(k) for k in FIX_KIT_PATH_KEYS if entry.get(k)), None)
        if content is None and raw_path:
            content, file_err = _read_confined_fix_file(str(raw_path), output_dir)

        lines.append('  <div class="fix-card">')
        lines.append('    <div class="fix-card-header">')
        lines.append(f'      <div class="fix-card-title">{idx}. {escape(title)}</div>')
        if content is not None:
            lines.append(
                '      <div class="fix-card-actions"><button type="button" '
                'class="copy-code-btn no-print" data-action="copy-code" '
                'data-default-label="Copy Snippet">Copy Snippet</button></div>'
            )
        lines.append('    </div>')

        meta_bits = []
        if target:
            meta_bits.append(f'Target: {escape(str(target))}')
        if fix_type:
            meta_bits.append(f'Type: {escape(str(fix_type))}')
        if lang and str(lang).lower() != str(fix_type).lower():
            meta_bits.append(f'Format: {escape(str(lang))}')
        if impact:
            meta_bits.append(f'Impact: {escape(str(impact))}')
        if effort:
            meta_bits.append(f'Effort: {escape(str(effort))}')
        if meta_bits:
            lines.append(f'    <div class="fix-meta">{" | ".join(meta_bits)}</div>')

        if has_placeholders or unconfirmed:
            warn_parts = []
            if has_placeholders:
                warn_parts.append("Contains placeholder values that must be replaced before deployment.")
            if unconfirmed:
                facts_txt = "; ".join(escape(str(u)) for u in unconfirmed)
                warn_parts.append(f"Unconfirmed facts to verify: {facts_txt}")
            lines.append(
                f'    <div class="highlight"><span class="status-warn">Review Required:</span> '
                f'{" ".join(warn_parts)}</div>'
            )

        if notes:
            lines.append(f'    <p>{escape(str(notes))}</p>')

        if file_err:
            lines.append(f'    <div class="highlight"><strong>Snippet Unavailable:</strong> {escape(file_err)}</div>')
        elif content is not None:
            lines.append(f'    <pre class="code-block"><code>{escape(str(content))}</code></pre>')
        lines.append('  </div>')

    lines.append('</div>')
    return "\n".join(lines)


def _build_recheck_schedule_section(data, section_num):
    """Build the 30-Day Recheck Schedule section."""
    raw = _as_dict(data).get("recheck")
    if not raw:
        return ""
    meta, items = _extract_section_items(raw, list_keys=("items", "checks", "milestones", "tasks", "rows"))
    queries_to_rerun = _coerce_items(meta.get("queries"))
    recheck_date = meta.get("recheck_date") or meta.get("target_date") or meta.get("date") or ""
    cadence = meta.get("cadence") or meta.get("window") or ""
    summary = meta.get("summary") or meta.get("notes") or ""
    if not items and not queries_to_rerun and not recheck_date and not summary:
        return ""

    lines = [
        f'\n<!-- {"=" * 55} {section_num}. 30-DAY RECHECK SCHEDULE {"=" * 3} -->',
        f'<div class="section" id="sec-{section_num}">',
        '  <div class="section-header">',
        '    <div class="section-header-row">',
        f'      <div class="section-header-title"><h2>{section_num}. 30-Day Recheck Schedule</h2></div>',
        '    </div>',
        '  </div>',
    ]
    if recheck_date or cadence:
        bits = []
        if recheck_date:
            bits.append(f'<strong>Target Recheck Date:</strong> {escape(str(recheck_date))}')
        if cadence:
            bits.append(f'<strong>Cadence:</strong> {escape(str(cadence))}')
        lines.append(f'  <div class="highlight">{" | ".join(bits)}</div>')
    if summary:
        lines.append(f'  <p>{escape(str(summary))}</p>')

    if items:
        lines.append('  <table>')
        lines.append('    <thead><tr><th>Check / Metric</th><th>Baseline</th><th>Target</th>'
                     '<th>Verification Method</th><th>Due</th></tr></thead>')
        lines.append('    <tbody>')
        for it in items:
            if isinstance(it, dict):
                chk = it.get("check") or it.get("metric") or it.get("title") or "?"
                base = it.get("baseline") or it.get("current") or "-"
                tgt = it.get("target") or it.get("goal") or "-"
                method = it.get("method") or it.get("tool") or it.get("owner") or "-"
                due = it.get("due_date") or it.get("timeframe") or recheck_date or "Day 30"
                lines.append(
                    f'      <tr><td><strong>{escape(str(chk))}</strong></td>'
                    f'<td>{escape(str(base))}</td><td>{escape(str(tgt))}</td>'
                    f'<td>{escape(str(method))}</td><td>{escape(str(due))}</td></tr>'
                )
            else:
                lines.append(f'      <tr><td colspan="5">{escape(str(it))}</td></tr>')
        lines.append('    </tbody></table>')

    if queries_to_rerun:
        lines.append('  <h4>Queries to Re-Run</h4>')
        lines.append('  <ul>')
        for q in queries_to_rerun:
            if isinstance(q, dict):
                q_txt = q.get("query") or q.get("prompt") or q.get("title") or str(q)
                q_surface = q.get("assistant") or q.get("surface") or q.get("engine") or ""
                suffix = f" ({escape(str(q_surface))})" if q_surface else ""
                lines.append(f'    <li>{escape(str(q_txt))}{suffix}</li>')
            else:
                lines.append(f'    <li>{escape(str(q))}</li>')
        lines.append('  </ul>')

    lines.append('</div>')
    return "\n".join(lines)


def _build_audit_methodology_section(
    domain, timestamp, data, section_num, gsc_warning="", prepared_by="Claude SEO"
):
    """Build Scope, Sources & Data Limitations section for full audits."""
    data = _as_dict(data)
    meta = _as_dict(data.get("meta"))
    sources = _coerce_items(meta.get("data_sources"))
    unavailable = _coerce_items(meta.get("unavailable"))
    limitations = _coerce_items(data.get("limitations")) + _coerce_items(meta.get("limitations"))

    lines = [
        f'\n<!-- {"=" * 55} {section_num}. SCOPE, SOURCES & LIMITATIONS {"=" * 3} -->',
        f'<div class="section section-trailing" id="sec-{section_num}">',
        '  <hr class="divider">',
        f'  <h3>{section_num}. Scope, Sources &amp; Data Limitations</h3>',
    ]

    scope_bits = []
    if meta.get("canonical_url") or meta.get("url"):
        scope_bits.append(f'Audited URL: <strong>{escape(str(meta.get("canonical_url") or meta.get("url")))}</strong>')
    if meta.get("pages_crawled") is not None:
        scope_bits.append(f'Pages Crawled: <strong>{escape(str(meta["pages_crawled"]))}</strong>')
    if meta.get("html_pages") is not None:
        scope_bits.append(f'HTML Pages: <strong>{escape(str(meta["html_pages"]))}</strong>')
    if meta.get("sitemap_urls") is not None:
        scope_bits.append(f'Sitemap URLs: <strong>{escape(str(meta["sitemap_urls"]))}</strong>')
    if meta.get("crawl_scope"):
        scope_bits.append(f'Scope: <strong>{escape(str(meta["crawl_scope"]))}</strong>')
    if scope_bits:
        lines.append(f'  <p>{" | ".join(scope_bits)}</p>')

    if sources:
        lines.append('  <table>')
        lines.append('    <thead><tr><th>Data Source</th><th>Status / Coverage</th><th>Notes</th></tr></thead>')
        lines.append('    <tbody>')
        for src in sources:
            if isinstance(src, dict):
                sname = src.get("name") or src.get("source") or "?"
                sstat = src.get("status") or src.get("coverage") or "Used"
                sdesc = src.get("description") or src.get("notes") or src.get("details") or "-"
                lines.append(f'      <tr><td>{escape(str(sname))}</td><td>{escape(str(sstat))}</td><td>{escape(str(sdesc))}</td></tr>')
            else:
                lines.append(f'      <tr><td>{escape(str(src))}</td><td>Used</td><td>-</td></tr>')
        lines.append('    </tbody>')
        lines.append('  </table>')
    else:
        lines.append('  <table>')
        lines.append('    <thead><tr><th>Audit Source</th><th>Description</th></tr></thead>')
        lines.append('    <tbody>')
        lines.append('      <tr><td>Site Crawl &amp; HTML Analysis</td><td>On-page metadata, headings, links, schema, and technical checks collected during the audit.</td></tr>')
        if _as_dict(data.get("psi")) or _as_dict(data.get("crux")):
            lines.append('      <tr><td>PageSpeed Insights / CrUX</td><td>Lighthouse lab diagnostics and 28-day field Core Web Vitals where available.</td></tr>')
        if _as_dict(data.get("gsc")):
            lines.append('      <tr><td>Google Search Console</td><td>Search Analytics performance data (2-3 day reporting lag).</td></tr>')
        if _as_dict(data.get("inspection")):
            lines.append('      <tr><td>URL Inspection API</td><td>Per-URL Google index coverage and crawl state.</td></tr>')
        lines.append('    </tbody>')
        lines.append('  </table>')

    if unavailable:
        lines.append('  <div class="highlight">')
        lines.append('    <strong>Unavailable Data Sources:</strong>')
        lines.append('    <ul>')
        for u in unavailable:
            if isinstance(u, dict):
                uname = u.get("source") or u.get("name") or "Source"
                ureason = u.get("reason") or u.get("detail") or "Unavailable"
                lines.append(f'      <li><strong>{escape(str(uname))}:</strong> {escape(str(ureason))}</li>')
            else:
                lines.append(f'      <li>{escape(str(u))}</li>')
        lines.append('    </ul>')
        lines.append('  </div>')

    if limitations:
        lines.append('  <h4>Data Limitations &amp; Caveats</h4>')
        lines.append('  <ul>')
        for lim in limitations:
            if isinstance(lim, dict):
                area = lim.get("area") or lim.get("title") or "Limitation"
                detail = lim.get("detail") or lim.get("reason") or lim.get("description") or ""
                lines.append(f'    <li><strong>{escape(str(area))}:</strong> {escape(str(detail))}</li>')
            else:
                lines.append(f'    <li>{escape(str(lim))}</li>')
        lines.append('  </ul>')

    if gsc_warning:
        lines.append(f'  <p class="data-freshness"><strong>GSC data warning:</strong> {escape(gsc_warning)}</p>')

    author = str(prepared_by).strip() if prepared_by and str(prepared_by).strip() else "Claude SEO"
    lines.append(
        f'  <p style="color: #6b7280; font-size: 9pt; margin-top: 5mm;">'
        f'Report generated by {escape(author)} for {escape(str(domain))}, {escape(str(timestamp))}.</p>'
    )
    lines.append('</div>')
    return "\n".join(lines)


def _build_methodology_footer(
    domain, timestamp, gsc_warning="", section_num=None, prepared_by="Claude SEO"
):
    """Build the Data Sources & Methodology footer section."""
    author = str(prepared_by).strip() if prepared_by and str(prepared_by).strip() else "Claude SEO"
    warning_html = ""
    if gsc_warning:
        warning_html = (
            f'  <p class="data-freshness"><strong>GSC data warning:</strong> '
            f'{escape(gsc_warning)}</p>\n'
        )
    sec_id = f' id="sec-{section_num}"' if section_num is not None else ""
    heading_prefix = f'{section_num}. ' if section_num is not None else ""
    return (
        f'\n<!-- {"=" * 55} DATA SOURCES & METHODOLOGY {"=" * 3} -->\n'
        f'<div class="section section-trailing"{sec_id} style="padding-top: 8mm;">\n'
        f'  <hr class="divider">\n'
        f'  <h3 style="text-align: left;">{heading_prefix}Data Sources &amp; Methodology</h3>\n'
        f'  <table>\n'
        f'    <thead>\n'
        f'      <tr><th>Source</th><th>Description</th><th>Update Frequency</th></tr>\n'
        f'    </thead>\n'
        f'    <tbody>\n'
        f'      <tr><td>PageSpeed Insights API</td>\n'
        f'          <td>Lighthouse lab audit (mobile emulation, Moto G Power, slow 4G)</td>\n'
        f'          <td>Real-time</td></tr>\n'
        f'      <tr><td>Chrome UX Report (CrUX)</td>\n'
        f'          <td>28-day rolling field data from real Chrome users</td>\n'
        f'          <td>Daily ~04:00 UTC</td></tr>\n'
        f'      <tr><td>CrUX History API</td>\n'
        f'          <td>Weekly p75 trend data per metric</td>\n'
        f'          <td>Weekly</td></tr>\n'
        f'      <tr><td>Google Search Console</td>\n'
        f'          <td>Search Analytics (clicks, impressions, CTR, position)</td>\n'
        f'          <td>2-3 day lag</td></tr>\n'
        f'      <tr><td>URL Inspection API</td>\n'
        f'          <td>Per-URL index status, coverage state, crawl info</td>\n'
        f'          <td>Real-time (2,000/day)</td></tr>\n'
        f'    </tbody>\n'
        f'  </table>\n'
        f'{warning_html}'
        f'  <p style="color: #6b7280; font-size: 9pt; margin-top: 5mm; text-align: center;">\n'
        f'    Report generated by {escape(author)} (Google SEO Intelligence Skill), '
        f'{escape(str(timestamp))}<br>\n'
        f'    Methodology based on Google Web Vitals thresholds, Search Console documentation, '
        f'and Lighthouse scoring algorithms.\n'
        f'  </p>\n'
        f'</div>\n'
    )


# ─── PDF Resource Fetching ───────────────────────────────────────────────────

# Bundled logo shown on the title page when the file ships with the install.
GOOGLE_LOGO_PATH = Path(__file__).parent.parent / "charts" / "google_logo.png"

# The report only embeds PNG files it wrote itself (charts), ships (logo),
# or verified local PNG screenshots strictly confined to output_dir/screenshots/.
_REPORT_RESOURCE_TYPES = {".png": "image/png"}
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_MAX_SCREENSHOT_BYTES = 5 * 1024 * 1024
_MAX_SCREENSHOTS = 8
_AUTO_DISCOVER_SCREENSHOTS_LIMIT = 4


def _is_valid_png_file(real_path: str, max_bytes: int = _MAX_SCREENSHOT_BYTES) -> bool:
    """Verify real_path is a regular file with valid PNG magic bytes and bounded size."""
    try:
        if not os.path.isfile(real_path):
            return False
        size = os.path.getsize(real_path)
        if size < len(_PNG_MAGIC) or size > max_bytes:
            return False
        with open(real_path, "rb") as fh:
            header = fh.read(len(_PNG_MAGIC))
        return header == _PNG_MAGIC
    except OSError:
        return False


def _verify_screenshot_path(raw_ref: str, output_dir: Optional[Path]) -> Optional[str]:
    """Return realpath of a verified PNG strictly inside output_dir/screenshots/, else None."""
    if not raw_ref or output_dir is None or "\x00" in str(raw_ref):
        return None
    if _is_unc_or_device_path(str(raw_ref)):
        return None
    try:
        screenshots_dir = Path(output_dir) / "screenshots"
        if not screenshots_dir.is_dir():
            return None
        real_root = os.path.realpath(str(screenshots_dir))
        p = Path(str(raw_ref))
        if p.is_absolute():
            candidate = p
        elif p.parts and p.parts[0] == "screenshots":
            candidate = Path(output_dir) / p
        else:
            candidate = screenshots_dir / p
        real_path = os.path.realpath(str(candidate))
        if Path(real_path).suffix.lower() != ".png":
            return None
        if os.path.commonpath([real_path, real_root]) != real_root or real_path == real_root:
            return None
        if not _is_valid_png_file(real_path, _MAX_SCREENSHOT_BYTES):
            return None
        return real_path
    except (OSError, ValueError):
        return None


def _infer_viewport_label(name: str, explicit=None) -> str:
    """Return a normalized viewport badge label ('Desktop', 'Mobile', or 'Tablet')."""
    if explicit:
        v = str(explicit).strip().lower()
        if "mob" in v or "phone" in v or "390" in v or "375" in v:
            return "Mobile"
        if "tab" in v or "ipad" in v or "768" in v:
            return "Tablet"
        if "desk" in v or "1440" in v or "1280" in v:
            return "Desktop"
        return str(explicit).strip()[:24]
    low = str(name or "").lower()
    if any(tok in low for tok in ("mobile", "phone", "390", "375")):
        return "Mobile"
    if any(tok in low for tok in ("tablet", "ipad", "768")):
        return "Tablet"
    return "Desktop"


def _default_screenshot_caption(filename: str, viewport: str) -> str:
    """Create a human-readable caption from a screenshot filename."""
    stem = Path(filename).stem.replace("_", " ").replace("-", " ").strip()
    if not stem:
        return f"{viewport} above-the-fold capture"
    titled = stem.title()
    return re.sub(r"\bAtf\b", "(Above the Fold)", titled)


def _discover_visual_screenshots(data: dict, output_dir: Optional[Path]) -> list:
    """Discover and verify local PNG screenshots strictly inside output_dir/screenshots/.

    Checks explicit data['screenshots'] entries first (capped at 8). When none are
    provided and data['artifacts']['screenshots_dir'] is set or 'screenshots' key is
    present, auto-discovers up to 4 desktop/mobile ATF PNGs in output_dir/screenshots/.
    """
    if output_dir is None:
        return []
    data = _as_dict(data)
    screenshots_dir = Path(output_dir) / "screenshots"
    if not screenshots_dir.is_dir():
        return []

    verified = []
    seen_real = set()

    raw_shots = data.get("screenshots")
    explicit_items = []
    if isinstance(raw_shots, list):
        explicit_items = raw_shots
    elif isinstance(raw_shots, dict):
        explicit_items = _coerce_items(raw_shots.get("items") or raw_shots.get("files"))

    for entry in explicit_items:
        if len(verified) >= _MAX_SCREENSHOTS:
            break
        if isinstance(entry, dict):
            raw_ref = entry.get("filename") or entry.get("path") or entry.get("file") or ""
            viewport_raw = entry.get("viewport") or entry.get("device")
            caption_raw = entry.get("caption") or entry.get("title") or entry.get("label") or ""
        else:
            raw_ref = str(entry)
            viewport_raw = None
            caption_raw = ""
        real_path = _verify_screenshot_path(str(raw_ref), output_dir)
        if not real_path or real_path in seen_real:
            continue
        seen_real.add(real_path)
        fname = os.path.basename(real_path)
        viewport = _infer_viewport_label(fname, viewport_raw)
        caption = str(caption_raw).strip() or _default_screenshot_caption(fname, viewport)
        verified.append({
            "path": real_path,
            "filename": fname,
            "viewport": viewport,
            "caption": caption,
        })

    if verified:
        return verified

    artifacts = _as_dict(data.get("artifacts"))
    should_autodiscover = bool(artifacts.get("screenshots_dir")) or ("screenshots" in data and data.get("screenshots") is not False)
    if not should_autodiscover:
        return []

    try:
        all_pngs = [p for p in screenshots_dir.iterdir() if p.suffix.lower() == ".png"]
        atf_pngs = [p for p in all_pngs if "atf" in p.name.lower() or "above" in p.name.lower()]
        pool = atf_pngs if atf_pngs else [p for p in all_pngs if "full" not in p.name.lower()] or all_pngs
        candidates = sorted(
            pool,
            key=lambda p: (
                0 if "home" in p.name.lower() else 1,
                0 if "desktop" in p.name.lower() else (1 if "mobile" in p.name.lower() else 2),
                p.name.lower(),
            ),
        )
    except OSError:
        return []

    for p in candidates:
        if len(verified) >= _AUTO_DISCOVER_SCREENSHOTS_LIMIT:
            break
        real_path = _verify_screenshot_path(p.name, output_dir)
        if not real_path or real_path in seen_real:
            continue
        seen_real.add(real_path)
        fname = os.path.basename(real_path)
        viewport = _infer_viewport_label(fname)
        verified.append({
            "path": real_path,
            "filename": fname,
            "viewport": viewport,
            "caption": _default_screenshot_caption(fname, viewport),
        })

    return verified


def _build_visual_screenshots_section(
    data: dict,
    output_dir: Optional[Path],
    *,
    inline_base64: bool = False,
    section_num: int = 2,
    verified_screenshots: Optional[list] = None,
) -> str:
    """Build a 2-column visual gallery of verified desktop/mobile ATF PNG screenshots."""
    shots = (
        verified_screenshots
        if verified_screenshots is not None
        else _discover_visual_screenshots(data, output_dir)
    )
    if not shots:
        return ""

    lines = [
        f'\n<!-- {"=" * 55} {section_num}. VISUAL PROOF SCREENSHOTS {"=" * 3} -->',
        f'<div class="section" id="sec-{section_num}">',
        '  <div class="section-header">',
        '    <div class="section-header-row">',
        f'      <div class="section-header-title"><h2>{section_num}. Visual Proof &amp; Above-the-Fold Captures</h2></div>',
        '    </div>',
        '  </div>',
        '  <p>Verified above-the-fold page captures rendered during the audit for desktop and mobile visual inspection.</p>',
    ]

    for idx in range(0, len(shots), 2):
        pair = shots[idx:idx + 2]
        lines.append('  <div class="screenshot-row">')
        for shot in pair:
            vp = shot["viewport"]
            vp_low = vp.lower()
            vp_cls = "viewport-mobile" if "mob" in vp_low else ("viewport-tablet" if "tab" in vp_low else "viewport-desktop")
            if inline_base64:
                try:
                    with open(shot["path"], "rb") as fh:
                        raw_bytes = fh.read(_MAX_SCREENSHOT_BYTES + 1)
                    if len(raw_bytes) > _MAX_SCREENSHOT_BYTES:
                        continue
                except OSError:
                    continue
                img_src = "data:image/png;base64," + base64.b64encode(raw_bytes).decode("ascii")
            else:
                img_src = _file_uri(shot["path"])
            lines.append('    <div class="screenshot-cell">')
            lines.append('      <div class="screenshot-card">')
            lines.append(
                f'        <div class="screenshot-card-head">'
                f'<span class="viewport-badge {vp_cls}">{escape(vp)}</span>'
                f'{escape(shot["filename"])}</div>'
            )
            lines.append(
                f'        <img src="{img_src}" alt="{escape(shot["caption"])}" class="screenshot-img">'
            )
            lines.append(f'        <div class="screenshot-caption">{escape(shot["caption"])}</div>')
            lines.append('      </div>')
            lines.append('    </div>')
        if len(pair) == 1:
            lines.append('    <div class="screenshot-cell screenshot-cell-empty"></div>')
        lines.append('  </div>')

    lines.append('</div>')
    return "\n".join(lines)


# Characters no file name may hold on Windows, plus lone surrogates, which
# cannot be encoded for any file system.
_UNSAFE_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\ud800-\udfff]')
# Windows device names, reserved with or without an extension.
_WINDOWS_DEVICE_NAME = re.compile(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\..*)?\Z")
_MAX_FILENAME_PART = 100


def _safe_filename_part(value) -> str:
    """Make a domain safe to use inside an output file name on every platform."""
    name = _UNSAFE_FILENAME_CHARS.sub("_", str(value))
    name = name[:_MAX_FILENAME_PART].rstrip(". ")
    if not name or _WINDOWS_DEVICE_NAME.match(name):
        name = "_" + name
    return name


def _is_unc_or_device_path(path, pathmod=os.path) -> bool:
    """True for a Windows UNC or device path, judged from the string alone.

    Covers ``\\\\host\\share``, ``//host/share``, ``\\\\?\\`` and ``\\\\.\\``. Opening or
    resolving such a path can connect to a host named in the path. POSIX has
    no such paths, so the answer there is always False.
    """
    if pathmod.sep != "\\":
        return False
    for text in (path, pathmod.splitdrive(path)[0]):
        if len(text) >= 2 and text[0] in "\\/" and text[1] in "\\/":
            return True
    return False


def _report_resource_candidate(url, allowed_files, pathmod=os.path, to_path=url2pathname):
    """Return the local path a URL names if it may be a report asset, else None.

    This step only inspects strings. It never resolves, stats or opens
    anything, so a refused URL cannot reach the file system or the network.
    The URL must use the ``file:`` scheme with no remote host, must not be a
    UNC or device path, must end in an allowed suffix, and its normalised
    absolute path must equal that of a file in ``allowed_files``.
    ``pathmod`` and ``to_path`` exist so the Windows rules can be tested on
    any platform.
    """
    from urllib.parse import unquote

    parts = urlsplit(str(url))
    if parts.scheme.lower() != "file" or parts.netloc not in ("", "localhost"):
        return None
    seps = "\\/" if pathmod.sep == "\\" else "/"
    decoded = unquote(parts.path)
    if len(decoded) >= 2 and decoded[0] in seps and decoded[1] in seps:
        return None
    # A trailing separator names a directory. Refuse it here, because path
    # conversion drops it on some Python versions and keeps it on others.
    if decoded and decoded[-1] in seps:
        return None
    requested = to_path(parts.path)
    if not requested or "\x00" in requested:
        return None
    if pathmod.splitext(requested)[1].lower() not in _REPORT_RESOURCE_TYPES:
        return None
    if _is_unc_or_device_path(requested, pathmod):
        return None
    wanted = pathmod.normcase(pathmod.abspath(requested))
    if _is_unc_or_device_path(wanted, pathmod):
        return None
    for allowed_file, _allowed_dir in allowed_files:
        if wanted == pathmod.normcase(pathmod.abspath(str(allowed_file))):
            return requested
    return None


def _resolve_report_resource(url, allowed_files):
    """Return the real path for a URL the report may embed, else None.

    ``allowed_files`` is a list of ``(file, directory)`` pairs: the chart
    images this run generated plus the bundled logo. A URL is accepted only
    when it is a local ``file:`` URL whose fully resolved path equals the
    resolved path of one of those files AND that resolved path still lies
    inside the resolved directory it belongs to. Everything else is refused:
    http(s), data and other schemes, remote file hosts, other local paths,
    ``..`` traversal, and symlinks that point out of the allowed directory.
    Windows UNC and device paths are refused too, so charts are left out of
    the PDF when the output directory is given as a UNC share.
    """
    try:
        # String checks first: nothing below runs for a URL that could never
        # be allowed, so a hostile URL never reaches the file system.
        requested = _report_resource_candidate(url, allowed_files)
        if requested is None:
            return None
        real = os.path.realpath(requested)
        if Path(real).suffix.lower() not in _REPORT_RESOURCE_TYPES:
            return None
        for allowed_file, allowed_dir in allowed_files:
            root = os.path.realpath(str(allowed_dir))
            if real != os.path.realpath(str(allowed_file)):
                continue
            if os.path.commonpath([real, root]) != root or real == root:
                continue
            if _is_valid_png_file(real, _MAX_SCREENSHOT_BYTES):
                return real
    except (OSError, ValueError):
        return None
    return None


def _make_report_url_fetcher(allowed_files):
    """Build the WeasyPrint URL fetcher used for PDF rendering.

    The default fetcher reads any local file and calls the network for any
    URL found in the markup. This one serves only the files listed in
    ``allowed_files`` (see ``_resolve_report_resource``) and raises for every
    other URL. WeasyPrint catches the error, logs a warning and leaves that
    resource out, so a refused fetch never stops the report.
    """
    allowed_files = [(str(f), str(d)) for f, d in allowed_files]

    def _read(url):
        real = _resolve_report_resource(url, allowed_files)
        if real is None:
            raise ValueError(f"Blocked resource outside the report assets: {str(url)[:200]}")
        with open(real, "rb") as fh:
            return fh.read(), _REPORT_RESOURCE_TYPES[Path(real).suffix.lower()]

    URLFetcher = _dep("URLFetcher")
    URLFetcherResponse = _dep("URLFetcherResponse")
    if URLFetcher is None or URLFetcherResponse is None:
        # Older WeasyPrint releases take a plain function that returns a dict.
        def _legacy_fetcher(url, *args, **kwargs):
            body, mime_type = _read(url)
            return {"string": body, "mime_type": mime_type}

        return _legacy_fetcher

    class _ReportURLFetcher(URLFetcher):
        """Serve the report's own images and refuse every other URL."""

        def fetch(self, url, headers=None):
            body, mime_type = _read(url)
            return URLFetcherResponse(url, body, {"Content-Type": mime_type})

    return _ReportURLFetcher(allowed_protocols=("file",), allow_redirects=False)


# ─── Report Assemblers ───────────────────────────────────────────────────────

def _has_audit_schema(data) -> bool:
    """True when data follows the seo-audit envelope (summary/categories/action_plan/extended audit keys)."""
    if not isinstance(data, dict):
        return False
    summary = _as_dict(data.get("summary"))
    audit_keys = (
        "categories", "action_plan", "keyword_opportunities", "paa_and_questions",
        "competitor_comparison", "content_gaps", "ai_readiness", "assistant_visibility",
        "offsite_entity", "supplementary", "fix_kit", "fix_blocks", "recheck",
    )
    return bool(summary or any(data.get(k) for k in audit_keys))


def generate_report(
    report_type,
    data,
    domain,
    output_dir,
    output_format="pdf",
    generated_at: Optional[datetime] = None,
    skip_validation: bool = False,
    strict_validation: bool = False,
    prepared_by: Optional[str] = None,
    client_name: Optional[str] = None,
    accent_color: Optional[str] = None,
):
    """
    Generate a complete professional PDF, HTML, or XLSX report.

    Args:
        report_type: 'cwv-audit', 'gsc-performance', 'indexation', or 'full'.
        data: Dictionary with all input data.
        domain: Domain name for the report header.
        output_dir: Directory for output files.
        output_format: 'pdf', 'html', 'xlsx', 'both', or 'all'.
        generated_at: Optional fixed datetime for deterministic timestamps.
        skip_validation: Bypass validate_audit_data gate when True.
        strict_validation: Treat validation warnings as failures when True.
        prepared_by: Optional agency/author branding (default: 'Claude SEO').
        client_name: Optional client name displayed on the executive cover.
        accent_color: Optional #RRGGBB hex accent color (default: '#1e3a5f').

    Returns:
        Dictionary with output paths.
    """
    data = _as_dict(data)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    meta_top = _as_dict(data.get("meta"))
    raw_prepared_by = (
        prepared_by
        if (prepared_by is not None and str(prepared_by).strip())
        else meta_top.get("prepared_by")
    )
    resolved_prepared_by = (
        str(raw_prepared_by).strip()
        if raw_prepared_by and str(raw_prepared_by).strip()
        else "Claude SEO"
    )
    raw_client_name = (
        client_name
        if (client_name is not None and str(client_name).strip())
        else meta_top.get("client_name")
    )
    resolved_client_name = (
        str(raw_client_name).strip()
        if raw_client_name and str(raw_client_name).strip()
        else None
    )
    raw_accent = (
        accent_color
        if (accent_color is not None and str(accent_color).strip())
        else meta_top.get("accent_color")
    )
    resolved_accent = _sanitize_hex_color(raw_accent, default=BRAND["primary"])
    if raw_accent is not None and str(raw_accent).strip() and resolved_accent != str(raw_accent).strip():
        print(
            f"Warning: invalid accent_color {raw_accent!r}; expected #RRGGBB hex, "
            f"falling back to {BRAND['primary']}.",
            file=sys.stderr,
        )

    now = generated_at or datetime.now()
    timestamp = now.strftime("%B %d, %Y")
    explicit_audit_date = (
        meta_top.get("audit_date")
        or meta_top.get("date")
        or data.get("audit_date")
        or data.get("date")
    )
    cover_date = _format_audit_date_label(explicit_audit_date) or timestamp
    result = {"report_type": report_type, "domain": domain, "files": [], "error": None}

    if not skip_validation and _has_audit_schema(data):
        if not callable(validate_audit_data):
            result["error"] = (
                "Audit data validation gate (scripts/validate_audit_data.py) is unavailable; "
                "pass --skip-validation to bypass explicitly."
            )
            return result
        validation = validate_audit_data(
            data, strict=strict_validation, output_dir=output_dir,
        )
        result["validation"] = validation
        if _as_dict(validation).get("status") == "FAIL":
            val_errors = _as_list(_as_dict(validation).get("errors"))
            err_msg = "; ".join(str(e) for e in val_errors) if val_errors else "unknown validation error"
            result["error"] = f"Audit data validation failed: {err_msg}"
            return result

    def _call_xlsx():
        xlsx_prepared_by = (
            str(raw_prepared_by).strip()
            if raw_prepared_by and str(raw_prepared_by).strip()
            else None
        )
        return generate_xlsx(
            data,
            domain,
            report_type,
            output_dir,
            now if generated_at is not None else None,
            xlsx_prepared_by,
            resolved_client_name,
            resolved_accent,
        )

    # A workbook contains data tables, not the rendered HTML charts.
    if output_format == "xlsx":
        try:
            xlsx_path = _call_xlsx()
        except Exception as e:
            result["error"] = f"XLSX generation failed: {e}"
            return result
        if xlsx_path:
            result["files"].append(xlsx_path)
        else:
            result["error"] = "openpyxl is required for XLSX generation. Install: pip install openpyxl"
        return result

    charts_dir = output_dir / "charts"
    charts_dir.mkdir(parents=True, exist_ok=True)

    # --- Generate Charts ---

    chart_paths = {}
    skipped_charts = []

    try:
        if report_type in ("cwv-audit", "full"):
            mobile = _mobile_pagespeed(data)
            path = _draw_chart(chart_lighthouse_gauges, mobile, charts_dir, skipped=skipped_charts)
            if path:
                chart_paths["gauges_path"] = path

            crux = _as_dict(data.get("crux"))
            path = _draw_chart(
                chart_cwv_distributions,
                {"crux": crux} if crux else data,
                charts_dir,
                skipped=skipped_charts,
            )
            if path:
                chart_paths["distributions_path"] = path

            history = _as_dict(data.get("crux_history"))
            if history and not history.get("error"):
                path = _draw_chart(chart_cwv_timeline, history, charts_dir, skipped=skipped_charts)
                if path:
                    chart_paths["timeline_path"] = path

        if report_type == "gsc-performance":
            gsc_for_chart = _as_dict(data.get("gsc")) or data
            path = _draw_chart(chart_top_queries, gsc_for_chart, charts_dir, skipped=skipped_charts)
            if path:
                chart_paths["top_queries_path"] = path
        elif report_type == "full":
            gsc_for_chart = _as_dict(data.get("gsc"))
            if gsc_for_chart:
                path = _draw_chart(chart_top_queries, gsc_for_chart, charts_dir, skipped=skipped_charts)
                if path:
                    chart_paths["top_queries_path"] = path

        if report_type == "indexation":
            inspect_for_chart = _as_dict(data.get("inspection")) or data
            path = _draw_chart(chart_index_status, inspect_for_chart, charts_dir, skipped=skipped_charts)
            if path:
                chart_paths["index_status_path"] = path
        elif report_type == "full":
            inspect_for_chart = _as_dict(data.get("inspection"))
            if inspect_for_chart:
                path = _draw_chart(chart_index_status, inspect_for_chart, charts_dir, skipped=skipped_charts)
                if path:
                    chart_paths["index_status_path"] = path
    except RuntimeError as exc:
        result["error"] = str(exc)
        return result

    if skipped_charts:
        result["skipped_charts"] = skipped_charts

    # --- Build HTML Sections ---

    sections = []
    standalone_sections = None
    verified_screenshots = _discover_visual_screenshots(data, output_dir)
    fig_num = 1
    meta = _as_dict(data.get("meta"))
    audited_url = meta.get("canonical_url") or meta.get("url") or data.get("url")
    recheck_dict = _as_dict(data.get("recheck"))
    vis_meta = _as_dict(data.get("assistant_visibility"))
    recheck_date = (
        recheck_dict.get("recheck_date")
        or recheck_dict.get("target_date")
        or recheck_dict.get("date")
        or vis_meta.get("recheck_date")
    )

    # --- CWV-AUDIT report ---
    if report_type == "cwv-audit":
        mobile = _mobile_pagespeed(data)
        perf_score = _lighthouse_scores(mobile).get("performance")

        sections.append(_build_title_page(
            domain, "Core Web Vitals Audit",
            "Performance & User Experience Analysis",
            score=perf_score,
            score_label="Lighthouse Performance Score",
            meta_items=[cover_date, "PageSpeed Insights + CrUX"],
            score_suffix="/100",
            audited_url=audited_url,
            show_google_logo=True,
            data=data,
            prepared_by=resolved_prepared_by,
            client_name=resolved_client_name,
            accent_color=resolved_accent,
            recheck_date=recheck_date,
        ))

        toc_sections = [
            {"num": 1, "title": "Executive Summary", "subs": [
                "Key Metrics & Critical Issues",
            ]},
            {"num": 2, "title": "Core Web Vitals & Performance", "score": perf_score, "subs": [
                "Lighthouse Scores",
                "Lab Metrics",
                "CrUX Field Data",
                "Failed Audits & SEO Checks",
            ]},
            {"num": 3, "title": "Recommendations", "subs": [
                "Prioritized Action Items",
            ]},
            {"num": 4, "title": "Data Sources & Methodology", "subs": []},
        ]
        sections.append(_build_toc(toc_sections))
        sections.append(_build_executive_summary(
            domain, timestamp, data, report_type,
            accent_color=resolved_accent, skip_validation=skip_validation,
        ))

        cwv_html, fig_num = _build_cwv_section(
            data, _as_dict(data.get("crux")), chart_paths,
            _as_dict(data.get("crux_history")) or None, section_num=2,
        )
        sections.append(cwv_html)
        sections.append(_build_recommendations(data, section_num=3, report_type=report_type))
        sections.append(_build_methodology_footer(
            domain, timestamp, section_num=4, prepared_by=resolved_prepared_by
        ))

    # --- GSC-PERFORMANCE report ---
    elif report_type == "gsc-performance":
        gsc = _as_dict(data.get("gsc")) or data
        gsc_one, gsc_many, _ = _gsc_row_nouns(gsc)

        sections.append(_build_title_page(
            domain, "Search Console Performance",
            "Google Search Analytics Report",
            score=_gsc_clicks(_as_dict(gsc.get("totals"))),
            score_label=("Clicks in Returned Rows" if _gsc_totals_incomplete(gsc)
                         else "Total Clicks") + _gsc_ai_suffix(gsc),
            meta_items=[cover_date, "Google Search Console API"],
            score_suffix="",
            audited_url=audited_url,
            show_google_logo=True,
            data=data,
            prepared_by=resolved_prepared_by,
            client_name=resolved_client_name,
            accent_color=resolved_accent,
            recheck_date=recheck_date,
        ))

        toc_sections = [
            {"num": 1, "title": "Executive Summary", "subs": [
                "Key Metrics & Quick Wins",
            ]},
            {"num": 2, "title": "Search Console Performance", "subs": [
                "Key Metrics",
                f"Top {gsc_many.title()} by Impressions",
                f"{gsc_one.title()} Detail Table",
                "Position Analysis & Quick Wins",
            ]},
            {"num": 3, "title": "Recommendations", "subs": [
                "Prioritized Action Items",
            ]},
            {"num": 4, "title": "Data Sources & Methodology", "subs": []},
        ]
        sections.append(_build_toc(toc_sections))
        sections.append(_build_executive_summary(
            domain, timestamp, data, report_type,
            accent_color=resolved_accent, skip_validation=skip_validation,
        ))

        gsc_html, fig_num = _build_gsc_section(gsc, chart_paths, section_num=2)
        sections.append(gsc_html)
        sections.append(_build_recommendations(data, section_num=3, report_type=report_type))
        sections.append(_build_methodology_footer(
            domain, timestamp, _gsc_anomaly_warning(gsc), section_num=4, prepared_by=resolved_prepared_by
        ))

    # --- INDEXATION report ---
    elif report_type == "indexation":
        inspect = _as_dict(data.get("inspection"))
        # A full audit keeps its own summary. In raw gsc_inspect.py output
        # "summary" counts verdicts, so that output is wrapped instead.
        is_audit = (bool(inspect) or bool(data.get("categories"))
                    or "health_score" in _as_dict(data.get("summary")))
        if not is_audit:
            inspect = data
        inspection_data = data if is_audit else {"inspection": data}
        total_raw = inspect.get("total")
        total_num = _to_number(total_raw)
        total_disp = f"{total_num:g}" if total_num is not None else ("N/A" if total_raw is None else str(total_raw))

        sections.append(_build_title_page(
            domain, "Indexation Status Report",
            "URL Index Coverage Analysis",
            score=total_disp,
            score_label="URLs Inspected",
            meta_items=[cover_date, "URL Inspection API"],
            score_suffix="",
            audited_url=audited_url,
            show_google_logo=True,
            data=data,
            prepared_by=resolved_prepared_by,
            client_name=resolved_client_name,
            accent_color=resolved_accent,
            recheck_date=recheck_date,
        ))

        toc_sections = [
            {"num": 1, "title": "Executive Summary", "subs": [
                "Index Coverage Overview",
            ]},
            {"num": 2, "title": "Indexation Status", "subs": [
                "Index Coverage Overview",
                "Per-URL Results",
            ]},
            {"num": 3, "title": "Recommendations", "subs": [
                "Prioritized Action Items",
            ]},
            {"num": 4, "title": "Data Sources & Methodology", "subs": []},
        ]
        sections.append(_build_toc(toc_sections))
        sections.append(_build_executive_summary(
            domain, timestamp, inspection_data, report_type,
            accent_color=resolved_accent, skip_validation=skip_validation,
        ))

        idx_html, fig_num = _build_indexation_section(inspect, chart_paths, section_num=2)
        sections.append(idx_html)
        sections.append(_build_recommendations(inspection_data, section_num=3, report_type=report_type))
        sections.append(_build_methodology_footer(
            domain, timestamp, section_num=4, prepared_by=resolved_prepared_by
        ))

    # --- FULL report ---
    elif report_type == "full":
        mobile = _mobile_pagespeed(data)
        perf_score = _lighthouse_scores(mobile).get("performance")
        summary = _as_dict(data.get("summary"))
        health_score = summary.get("health_score")
        display_score = health_score if health_score is not None else perf_score
        has_audit_schema = _has_audit_schema(data)
        psi_dict = _as_dict(data.get("psi"))
        crux_dict = _as_dict(data.get("crux"))
        gsc_dict = _as_dict(data.get("gsc"))
        inspect_dict = _as_dict(data.get("inspection"))
        has_google_data = bool(psi_dict or crux_dict or gsc_dict or inspect_dict)

        title_html = _build_title_page(
            domain,
            "Full SEO & AI Search Audit" if has_audit_schema else "Google SEO Intelligence Report",
            "Comprehensive SEO Audit & Remediation Plan" if has_audit_schema else "Comprehensive Google SEO Analysis",
            score=display_score,
            score_label=(
                "SEO Health Score" if health_score is not None
                else ("Lighthouse Performance Score" if perf_score is not None else None)
            ),
            meta_items=[cover_date, "Full Audit"],
            score_suffix="/100",
            audited_url=audited_url,
            show_google_logo=(has_google_data or not has_audit_schema),
            data=data,
            prepared_by=resolved_prepared_by,
            client_name=resolved_client_name,
            accent_color=resolved_accent,
            recheck_date=recheck_date,
        )

        # Build body sections and TOC in lockstep so TOC always matches body 1:1
        toc_sections = [
            {"num": 1, "title": "Executive Summary", "subs": [
                "Key Metrics, Critical Issues & Quick Wins",
            ]},
        ]
        body_sections = [_build_executive_summary(
            domain, timestamp, data, report_type,
            accent_color=resolved_accent, skip_validation=skip_validation,
        )]
        body_sections_standalone = list(body_sections)
        current_sec = 2

        cat_html = _build_full_audit_categories(
            data, section_num=current_sec, accent_color=resolved_accent
        )
        if cat_html:
            toc_sections.append({
                "num": current_sec,
                "title": "Audit Categories",
                "subs": ["What Works", "Findings by Severity"],
            })
            body_sections.append(cat_html)
            body_sections_standalone.append(cat_html)
            current_sec += 1

        if verified_screenshots:
            shots_pdf_html = _build_visual_screenshots_section(
                data,
                output_dir,
                inline_base64=False,
                section_num=current_sec,
                verified_screenshots=verified_screenshots,
            )
            shots_standalone_html = (
                _build_visual_screenshots_section(
                    data,
                    output_dir,
                    inline_base64=True,
                    section_num=current_sec,
                    verified_screenshots=verified_screenshots,
                )
                if output_format in ("html", "both", "all")
                else shots_pdf_html
            )
            if shots_pdf_html:
                toc_sections.append({
                    "num": current_sec,
                    "title": "Visual Proof & Above-the-Fold Captures",
                    "subs": ["Desktop & Mobile Visual Gallery"],
                })
                body_sections.append(shots_pdf_html)
                body_sections_standalone.append(shots_standalone_html)
                current_sec += 1

        if psi_dict or crux_dict:
            cwv_html, fig_num = _build_cwv_section(
                psi_dict, crux_dict, chart_paths,
                _as_dict(data.get("crux_history")) or None, section_num=current_sec,
            )
            toc_sections.append({
                "num": current_sec,
                "title": "Core Web Vitals & Performance",
                "score": perf_score,
                "subs": [
                    "Lighthouse Scores & Lab Metrics",
                    "CrUX Field Data & Trends",
                    "Failed Audits & Opportunities",
                ],
            })
            body_sections.append(cwv_html)
            body_sections_standalone.append(cwv_html)
            current_sec += 1

        if gsc_dict:
            gsc_html, fig_num = _build_gsc_section(
                gsc_dict, chart_paths,
                section_num=current_sec, fig_start=fig_num,
            )
            toc_sections.append({
                "num": current_sec,
                "title": "Search Console Performance",
                "subs": [f"Key Metrics & Top {_gsc_row_nouns(gsc_dict)[1].title()}", "Position Analysis & Quick Wins"],
            })
            body_sections.append(gsc_html)
            body_sections_standalone.append(gsc_html)
            current_sec += 1

        if inspect_dict:
            idx_html, fig_num = _build_indexation_section(
                inspect_dict, chart_paths,
                section_num=current_sec, fig_start=fig_num,
            )
            toc_sections.append({
                "num": current_sec,
                "title": "Indexation Status",
                "subs": ["Index Coverage & Per-URL Results"],
            })
            body_sections.append(idx_html)
            body_sections_standalone.append(idx_html)
            current_sec += 1

        kw_html = _build_keyword_opportunities_section(
            data, section_num=current_sec, accent_color=resolved_accent
        )
        if kw_html:
            toc_sections.append({
                "num": current_sec,
                "title": "Keyword Opportunities",
                "subs": ["Clustered Keyword Priorities"],
            })
            body_sections.append(kw_html)
            body_sections_standalone.append(kw_html)
            current_sec += 1

        paa_html = _build_paa_questions_section(
            data, section_num=current_sec, accent_color=resolved_accent
        )
        if paa_html:
            toc_sections.append({
                "num": current_sec,
                "title": "People Also Ask & Question Queries",
                "subs": ["Question Coverage Matrix"],
            })
            body_sections.append(paa_html)
            body_sections_standalone.append(paa_html)
            current_sec += 1

        comp_html, comp_subs = _build_competitive_and_gaps_section(data, section_num=current_sec)
        if comp_html:
            toc_sections.append({
                "num": current_sec,
                "title": "Competitive Snapshot & Content Gaps",
                "subs": comp_subs,
            })
            body_sections.append(comp_html)
            body_sections_standalone.append(comp_html)
            current_sec += 1

        ai_html, ai_subs = _build_ai_and_entity_section(
            data, section_num=current_sec, domain=domain, accent_color=resolved_accent
        )
        if ai_html:
            toc_sections.append({
                "num": current_sec,
                "title": "AI Search, Visibility & Entity Integrity",
                "subs": ai_subs,
            })
            body_sections.append(ai_html)
            body_sections_standalone.append(ai_html)
            current_sec += 1

        supp_html, supp_subs = _build_supplementary_section(data, section_num=current_sec)
        if supp_html:
            toc_sections.append({
                "num": current_sec,
                "title": "Supplementary Findings",
                "subs": supp_subs,
            })
            body_sections.append(supp_html)
            body_sections_standalone.append(supp_html)
            current_sec += 1

        fix_html = _build_fix_kit_section(data, output_dir, section_num=current_sec)
        if fix_html:
            toc_sections.append({
                "num": current_sec,
                "title": "Ready-to-Paste Fix Kit",
                "subs": ["Implementation Snippets"],
            })
            body_sections.append(fix_html)
            body_sections_standalone.append(fix_html)
            current_sec += 1

        action_html = _build_audit_action_plan(data, section_num=current_sec)
        if action_html:
            toc_sections.append({
                "num": current_sec,
                "title": "Action Plan",
                "subs": ["Phased Roadmap"],
            })
            body_sections.append(action_html)
            body_sections_standalone.append(action_html)
        else:
            toc_sections.append({
                "num": current_sec,
                "title": "Recommendations",
                "subs": ["Prioritized Action Items"],
            })
            rec_html = _build_recommendations(data, section_num=current_sec, report_type=report_type)
            body_sections.append(rec_html)
            body_sections_standalone.append(rec_html)
        current_sec += 1

        recheck_html = _build_recheck_schedule_section(data, section_num=current_sec)
        if recheck_html:
            toc_sections.append({
                "num": current_sec,
                "title": "30-Day Recheck Schedule",
                "subs": ["Verification Milestones"],
            })
            body_sections.append(recheck_html)
            body_sections_standalone.append(recheck_html)
            current_sec += 1

        if has_audit_schema:
            toc_sections.append({
                "num": current_sec,
                "title": "Scope, Sources & Data Limitations",
                "subs": [],
            })
            meth_html = _build_audit_methodology_section(
                domain, timestamp, data, current_sec, _gsc_anomaly_warning(gsc_dict),
                prepared_by=resolved_prepared_by,
            )
            body_sections.append(meth_html)
            body_sections_standalone.append(meth_html)
        else:
            toc_sections.append({
                "num": current_sec,
                "title": "Data Sources & Methodology",
                "subs": [],
            })
            meth_html = _build_methodology_footer(
                domain, timestamp, _gsc_anomaly_warning(gsc_dict), section_num=current_sec,
                prepared_by=resolved_prepared_by,
            )
            body_sections.append(meth_html)
            body_sections_standalone.append(meth_html)

        toc_html = _build_toc(toc_sections)
        sections = [title_html, toc_html] + body_sections
        standalone_sections = [title_html, toc_html] + body_sections_standalone

    # --- Assemble Final HTML ---

    is_audit = report_type == "full" and _has_audit_schema(data)
    report_label = "SEO Audit Report" if is_audit else "Google SEO Report"
    css = _build_css(domain, report_label, accent_color=resolved_accent)
    audit_date = str(meta.get("audit_date") or meta.get("date") or now.strftime("%Y-%m-%d"))
    content_hash = hashlib.sha256(
        json.dumps(data, sort_keys=True, default=str).encode("utf-8", "replace")
    ).hexdigest()[:10]
    storage_key = f"claude-seo:{_slugify(domain)}:{_slugify(audit_date)}:{content_hash}"
    toolbar_html = _build_workbench_toolbar(domain, _as_list(data.get("categories")), storage_key=storage_key)
    script_html = _build_workbench_script()

    allowed_files = [(p, charts_dir) for p in chart_paths.values()]
    allowed_files.append((GOOGLE_LOGO_PATH, GOOGLE_LOGO_PATH.parent))
    screenshots_dir = output_dir / "screenshots"
    for shot in verified_screenshots[:_MAX_SCREENSHOTS]:
        allowed_files.append((shot["path"], screenshots_dir))

    def _inline_verified_png_assets(doc_html: str) -> str:
        """Replace verified local file:// PNG image src attributes with base64 data URIs."""
        out_html = doc_html
        inline_candidates = [(p, charts_dir) for p in chart_paths.values()]
        if GOOGLE_LOGO_PATH.exists():
            inline_candidates.append((GOOGLE_LOGO_PATH, GOOGLE_LOGO_PATH.parent))
        for asset_path, asset_dir in inline_candidates:
            raw_uri = Path(os.path.abspath(str(asset_path))).as_uri()
            attr_uri = _file_uri(asset_path)
            if f'src="{attr_uri}"' not in out_html:
                continue
            resolved = _resolve_report_resource(raw_uri, [(asset_path, asset_dir)])
            if resolved is None:
                continue
            try:
                with open(resolved, "rb") as fh:
                    raw_bytes = fh.read(_MAX_SCREENSHOT_BYTES + 1)
                if len(raw_bytes) > _MAX_SCREENSHOT_BYTES:
                    continue
            except OSError:
                continue
            data_uri = "data:image/png;base64," + base64.b64encode(raw_bytes).decode("ascii")
            out_html = out_html.replace(f'src="{attr_uri}"', f'src="{data_uri}"')
        return out_html

    skip_banner_html = ""
    if skip_validation:
        skip_banner_html = (
            '<div class="wb-validation-banner no-print" role="alert" data-validation-skipped="true">'
            '<strong>Warning:</strong> Validation skipped (--skip-validation); '
            'metrics and fix-kit files were not verified by validate_audit_data.py.'
            '</div>\n'
        )

    def _assemble_document(body_parts, csp_line="") -> str:
        body = "\n".join(body_parts)
        doc = (
            f'<!DOCTYPE html>\n'
            f'<html lang="en">\n'
            f'<head>\n'
            f'<meta charset="UTF-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'{csp_line}'
            f'<title>{escape(str(domain))} - {escape(report_label)}</title>\n'
            f'<style>\n'
            f'{css}\n'
            f'</style>\n'
            f'</head>\n'
            f'<body>\n'
            f'{toolbar_html}'
            f'{skip_banner_html}'
            f'<main class="report-shell">\n'
            f'{body}\n'
            f'</main>\n'
            f'{script_html}'
            f'</body>\n'
            f'</html>\n'
        )
        # A lone surrogate from the input JSON cannot be written as UTF-8.
        return doc.encode("utf-8", "replace").decode("utf-8")

    # --- Write Output Files ---

    safe_domain = _safe_filename_part(domain)
    prefix = "SEO-Audit-Report" if is_audit else "Google-SEO-Report"
    base_name = f"{prefix}-{safe_domain}-{report_type}"

    html_review = None
    if output_format in ("html", "both", "all"):
        _start_tag = "<script>"
        _end_tag = "</script>"
        _i0 = script_html.find(_start_tag)
        _i1 = script_html.find(_end_tag, _i0 + len(_start_tag)) if _i0 != -1 else -1
        if _i0 != -1 and _i1 != -1:
            script_body = script_html[_i0 + len(_start_tag) : _i1]
        else:
            script_body = ""
        script_sha256 = base64.b64encode(
            hashlib.sha256(script_body.encode("utf-8")).digest()
        ).decode("ascii")

        csp_meta = (
            '<meta http-equiv="Content-Security-Policy" '
            f'content="default-src \'none\'; style-src \'unsafe-inline\'; '
            f'script-src \'sha256-{script_sha256}\'; img-src data:;">\n'
        )

        html_standalone_content = _inline_verified_png_assets(
            _assemble_document(
                standalone_sections if standalone_sections is not None else sections,
                csp_line=csp_meta,
            )
        )

        html_path = output_dir / f"{base_name}.html"
        try:
            with open(html_path, "w", encoding="utf-8") as f:
                f.write(html_standalone_content)
            result["files"].append(str(html_path))
            html_review = _review_html(html_standalone_content, skipped_charts=skipped_charts)
            if output_format == "html":
                result["review"] = html_review
        except (OSError, ValueError) as e:
            result["error"] = f"HTML report could not be written: {e}"

    if output_format in ("pdf", "both", "all"):
        HTML = _dep("HTML")
        if HTML is None:
            pdf_error = _pdf_dependency_error()
            result["error"] = f'{result["error"]}; {pdf_error}' if result["error"] else pdf_error
        else:
            pdf_path = output_dir / f"{base_name}.pdf"
            try:
                html_pdf_content = _assemble_document(sections)
                HTML(
                    string=html_pdf_content,
                    url_fetcher=_make_report_url_fetcher(allowed_files),
                ).write_pdf(str(pdf_path))
                result["files"].append(str(pdf_path))
                review = _review_pdf(str(pdf_path), html_pdf_content, skipped_charts=skipped_charts)
                if html_review:
                    for issue in html_review.get("issues", []):
                        if issue not in review["issues"]:
                            review["issues"].append(issue)
                    review["status"] = (
                        "PASS" if not review["issues"] else f"WARN ({len(review['issues'])} issues)"
                    )
                if review:
                    result["review"] = review
            except Exception as e:
                pdf_error = f"PDF generation failed: {e}"
                result["error"] = f'{result["error"]}; {pdf_error}' if result["error"] else pdf_error
        if "review" not in result and html_review:
            result["review"] = html_review

    if output_format == "all":
        try:
            xlsx_path = _call_xlsx()
            if xlsx_path:
                result["files"].append(xlsx_path)
            else:
                xlsx_error = "openpyxl is required for XLSX generation. Install: pip install openpyxl"
                result["error"] = f'{result["error"]}; {xlsx_error}' if result["error"] else xlsx_error
        except Exception as e:
            xlsx_error = f"XLSX generation failed: {e}"
            result["error"] = f'{result["error"]}; {xlsx_error}' if result["error"] else xlsx_error

    return result


def _pdf_dependency_error() -> str:
    """Explain why WeasyPrint is unavailable and how to fix it on this OS.

    WeasyPrint can be pip-installed yet still fail to import because the
    Pango/GObject system libraries are missing (an OSError), so the message
    names the cause instead of only pointing at requirements.txt.
    """
    message = "weasyprint is required for PDF generation."
    error = _dep("_PDF_IMPORT_ERROR")
    if isinstance(error, OSError):
        if sys.platform == "darwin":
            hint = "Install them with `brew install pango`."
        elif sys.platform == "win32":
            hint = "Install GTK/Pango with MSYS2: `pacman -S mingw-w64-ucrt-x86_64-pango`."
        else:
            hint = "Install them with `sudo apt install libpango-1.0-0 libpangoft2-1.0-0` (or your distro's pango package)."
        message += (
            " WeasyPrint is installed but could not load its system libraries "
            f"(Pango, GObject). {hint} Details: {error}"
        )
    else:
        message += " Install the report dependencies from requirements.txt."
    return message


class _StripStyleAndScriptParser(HTMLParser):
    """Strip <style> and <script> blocks cleanly via stdlib HTMLParser."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._skip_tag: Optional[str] = None
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        low = tag.lower()
        if self._skip_tag is None and low in ("style", "script"):
            self._skip_tag = low
            return
        if self._skip_tag is None:
            raw = self.get_starttag_text()
            if raw:
                self.parts.append(raw)

    def handle_startendtag(self, tag: str, attrs) -> None:
        if self._skip_tag is None:
            raw = self.get_starttag_text()
            if raw:
                self.parts.append(raw)

    def handle_endtag(self, tag: str) -> None:
        low = tag.lower()
        if self._skip_tag is not None:
            if low == self._skip_tag:
                self._skip_tag = None
            return
        self.parts.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if self._skip_tag is None:
            self.parts.append(data)

    def handle_entityref(self, name: str) -> None:
        if self._skip_tag is None:
            self.parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self._skip_tag is None:
            self.parts.append(f"&#{name};")


def _strip_style_and_script(html_content: str) -> str:
    parser = _StripStyleAndScriptParser()
    parser.feed(html_content)
    parser.close()
    return "".join(parser.parts)


def _review_html(html_content: str, skipped_charts=None) -> dict:
    """Inspect generated HTML for empty images, CSP violations, thin sections, empty headings, and duplicate tables."""
    review = {"issues": [], "notes": []}
    if skipped_charts:
        review["skipped_charts"] = list(skipped_charts)
        names = ", ".join(str(item.get("chart", item)) if isinstance(item, dict) else str(item) for item in skipped_charts)
        review["notes"].append(f"Skipped chart(s): {names}")

    cleaned = _strip_style_and_script(html_content)

    empty_imgs = re.findall(r'<img[^>]*src=""[^>]*>', cleaned)
    if empty_imgs:
        review["issues"].append(f"{len(empty_imgs)} empty image tag(s) found")

    has_data_only_img_csp = bool(
        re.search(
            r'<meta[^>]+http-equiv="Content-Security-Policy"[^>]+img-src\s+data:',
            html_content,
            flags=re.IGNORECASE,
        )
    )
    if has_data_only_img_csp:
        file_imgs = re.findall(r'<img[^>]*\ssrc=["\']file:', cleaned, flags=re.IGNORECASE)
        if file_imgs:
            review["issues"].append(
                f"{len(file_imgs)} file:// image(s) found while CSP restricts img-src to data:"
            )

    empty_h3 = re.findall(
        r"<h3[^>]*>(.*?)</h3>\s*(?=<h3\b|</div>|<hr\b|$)",
        cleaned,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if empty_h3:
        review["issues"].append(f"{len(empty_h3)} empty subsection heading(s) detected")

    section_parts = re.split(r'<div\s+class="section(?:\s+[^"]*)?"[^>]*>', cleaned)
    for i, sec in enumerate(section_parts[1:], 1):
        text_only = re.sub(r"<[^>]+>", " ", sec)
        text_only = re.sub(r"\s+", " ", text_only).strip()
        if len(text_only) < 50:
            review["issues"].append(f"Section {i} has very little text content ({len(text_only)} chars)")

    tables = re.findall(r"<table[^>]*>.*?</table>", cleaned, re.DOTALL)
    if len(tables) != len(set(tables)):
        review["issues"].append("Duplicate tables detected")

    review["status"] = "PASS" if not review["issues"] else f"WARN ({len(review['issues'])} issues)"
    return review


def _review_pdf(pdf_path: str, html_content: str, skipped_charts=None) -> dict:
    """
    RULE: Always review the PDF before presenting to the user.
    Check for common rendering issues, sparse/blank pages, and corrupt PDFs.
    """
    html_review = _review_html(html_content, skipped_charts=skipped_charts)
    review = {
        "issues": list(html_review["issues"]),
        "notes": list(html_review["notes"]),
        "page_count": None,
        "file_size_kb": None,
    }
    if "skipped_charts" in html_review:
        review["skipped_charts"] = html_review["skipped_charts"]

    try:
        size = os.path.getsize(pdf_path)
        review["file_size_kb"] = round(size / 1024, 1)
    except OSError:
        pass

    try:
        from pypdf import PdfReader
    except ImportError:
        review["notes"].append("pypdf not installed, page-count check skipped")
    else:
        try:
            reader = PdfReader(pdf_path)
            review["page_count"] = len(reader.pages)
            sparse_pages = []
            for idx, page in enumerate(reader.pages, 1):
                page_text = page.extract_text() or ""
                # Strip @page running footer fragments so blank pages are not masked by footers.
                page_body = re.sub(r"\bPage\s+\d+\s+of\s+\d+\b", "", page_text, flags=re.IGNORECASE)
                page_body = re.sub(r"\bConfidential\b", "", page_body, flags=re.IGNORECASE)
                page_body = re.sub(
                    r"\S+\s+(?:SEO Audit Report|Google SEO Report)\b",
                    "",
                    page_body,
                    flags=re.IGNORECASE,
                )
                non_ws = len(re.sub(r"\s+", "", page_body))
                try:
                    page_images = len(getattr(page, "images", []) or [])
                except Exception:
                    page_images = 0
                if non_ws < 40 and page_images == 0:
                    sparse_pages.append(idx)
            if sparse_pages:
                pages_list = ", ".join(str(p) for p in sparse_pages)
                review["issues"].append(f"Blank or sparse PDF page(s) detected: {pages_list}")
        except Exception as exc:
            review["issues"].append(f"PDF unreadable by pypdf: {type(exc).__name__}: {exc}")

    if not review["issues"]:
        review["status"] = "PASS"
    else:
        review["status"] = f"WARN ({len(review['issues'])} issues)"

    return review


# --- XLSX Export ---

# Leading characters that make a spreadsheet treat a cell as a formula or a
# DDE call (OWASP CSV injection guidance).
_XLSX_FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")
# Characters that openpyxl refuses to write or that break the saved file:
# control characters, lone surrogates and the two non-characters.
_XLSX_ILLEGAL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
# Longest text a spreadsheet cell can hold.
_XLSX_MAX_CELL_CHARS = 32767


def _xlsx_number_ok(value):
    """Whether a number fits a numeric cell: finite and within float range."""
    try:
        return value == value and abs(float(value)) != float("inf")
    except OverflowError:
        return False


def _xlsx_append_row(ws, values):
    """Append a row so that strings can never become live formulas.

    Numbers, booleans and None are written unchanged. Every string is stored
    as a text cell: openpyxl would turn a value starting with "=" into a
    formula, so the cell type is forced back to string before the append. A
    string that starts with a formula trigger also gets the quote-prefix
    style flag, which is what a spreadsheet sets for text typed with a
    leading apostrophe, so the text stays inert when the cell is edited and
    the visible value is unchanged. Other value types are stringified first.
    A number a numeric cell cannot hold (NaN, infinity, an integer beyond
    float range) is written as text.
    """
    from openpyxl.cell import Cell

    # Worksheet.append assigns the actual row to each supplied Cell, even
    # after blank rows. Track it directly instead of scanning the worksheet.
    cells = []
    for value in values:
        if value is not None and not isinstance(value, (str, int, float)):
            value = str(value)
        if isinstance(value, (int, float)) and not _xlsx_number_ok(value):
            value = str(value)
        if isinstance(value, str):
            value = _XLSX_ILLEGAL_CHARS.sub("", value)[:_XLSX_MAX_CELL_CHARS]
        cell = Cell(ws, value=value)
        if isinstance(value, str):
            cell.data_type = "s"
            if value.startswith(_XLSX_FORMULA_TRIGGERS) or value.lstrip().startswith(("=", "+", "-", "@")):
                cell.quotePrefix = True
        cells.append(cell)
    ws.append(cells)
    return cells[0].row if cells else None


def generate_xlsx(
    data,
    domain,
    report_type,
    output_dir,
    generated_at: Optional[datetime] = None,
    prepared_by: Optional[str] = None,
    client_name: Optional[str] = None,
    accent_color: Optional[str] = None,
):
    """Generate Excel workbook from audit or Google SEO data.

    Returns path to generated .xlsx file, or None if openpyxl unavailable.
    """
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        print("Warning: openpyxl not installed. Skipping xlsx. Install: pip install openpyxl", file=sys.stderr)
        return None

    data = _as_dict(data)
    meta_top = _as_dict(data.get("meta"))
    now = generated_at or datetime.now()
    is_audit = (report_type == "full" and _has_audit_schema(data))

    raw_prepared_by = (
        prepared_by
        if (prepared_by is not None and str(prepared_by).strip())
        else meta_top.get("prepared_by")
    )
    resolved_prepared_by = (
        str(raw_prepared_by).strip()
        if raw_prepared_by and str(raw_prepared_by).strip()
        else None
    )
    raw_client_name = (
        client_name
        if (client_name is not None and str(client_name).strip())
        else meta_top.get("client_name")
    )
    resolved_client_name = (
        str(raw_client_name).strip()
        if raw_client_name and str(raw_client_name).strip()
        else None
    )
    raw_accent = (
        accent_color
        if (accent_color is not None and str(accent_color).strip())
        else meta_top.get("accent_color")
    )
    resolved_accent = _sanitize_hex_color(raw_accent, default=BRAND["primary"])
    accent_hex = resolved_accent.lstrip("#").upper()
    header_fg_hex = _contrast_text_color(resolved_accent).lstrip("#").upper()

    wb = Workbook()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    navy_fill = PatternFill(start_color=accent_hex, end_color=accent_hex, fill_type="solid")
    cream_fill = PatternFill(start_color="FAF9F7", end_color="FAF9F7", fill_type="solid")
    green_fill = PatternFill(start_color="D4EDDA", end_color="D4EDDA", fill_type="solid")
    amber_fill = PatternFill(start_color="FFF3CD", end_color="FFF3CD", fill_type="solid")
    red_fill = PatternFill(start_color="F8D7DA", end_color="F8D7DA", fill_type="solid")
    header_font = Font(name="Calibri", bold=True, color=header_fg_hex, size=11)
    thin_border = Border(
        left=Side(style="thin", color="D6D3CC"),
        right=Side(style="thin", color="D6D3CC"),
        top=Side(style="thin", color="D6D3CC"),
        bottom=Side(style="thin", color="D6D3CC"),
    )

    def _style_header(ws, row=1):
        """Apply branded header styling to the header row."""
        for cell in ws[row]:
            cell.font = header_font
            cell.fill = navy_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = thin_border

    def _auto_width(ws):
        """Auto-fit column widths based on content."""
        for col_cells in ws.columns:
            max_len = 0
            col_letter = get_column_letter(col_cells[0].column)
            for cell in col_cells:
                if cell.value is not None:
                    max_len = max(max_len, len(str(cell.value)))
            ws.column_dimensions[col_letter].width = min(max_len + 4, 60)

    def _severity_fill(severity):
        """Return fill color based on severity string."""
        s = str(severity).lower()
        if s in ("critical", "fail", "high"):
            return red_fill
        if s in ("warning", "warn", "medium"):
            return amber_fill
        if s in ("pass", "good", "low"):
            return green_fill
        return cream_fill

    # --- Summary Sheet ---
    ws = wb.active
    ws.title = "Summary"
    _xlsx_append_row(ws, ["SEO Audit Report" if is_audit else "Google SEO Report", "", ""])
    _xlsx_append_row(ws, ["Domain", domain])
    _xlsx_append_row(ws, ["Report Type", report_type])
    _xlsx_append_row(ws, ["Generated", now.strftime("%Y-%m-%d %H:%M")])
    if resolved_prepared_by:
        _xlsx_append_row(ws, ["Prepared By", resolved_prepared_by])
    if resolved_client_name:
        _xlsx_append_row(ws, ["Client", resolved_client_name])
    summary = _as_dict(data.get("summary"))
    if is_audit and summary:
        if summary.get("health_score") is not None:
            _xlsx_append_row(ws, ["SEO Health Score", summary.get("health_score")])
        partial = _partial_score(data)
        if partial:
            _xlsx_append_row(ws, ["Score Coverage", partial["label"]])
            _xlsx_append_row(ws, ["Not Measured", ", ".join(partial["unmeasured"])])
        if summary.get("business_type"):
            _xlsx_append_row(ws, ["Business Type", summary.get("business_type")])
    ws.append([])

    # Add Lighthouse scores if available
    if report_type in ("cwv-audit", "full"):
        mobile = _mobile_pagespeed(data)
        scores = _lighthouse_scores(mobile)
        if scores:
            ws.append(["Lighthouse Scores", ""])
            ws.append(["Category", "Score"])
            _style_header(ws, ws.max_row)
            for cat in ["performance", "accessibility", "best-practices", "seo"]:
                val = scores.get(cat, scores.get(cat.replace("-", "_")))
                if val is not None:
                    val_num = _to_number(val)
                    if val_num is not None:
                        if isinstance(val, (int, float)):
                            score = val
                        else:
                            score = int(val_num) if val_num == int(val_num) else val_num
                        fill = _severity_fill(
                            "pass" if score >= 90
                            else "warning" if score >= 50
                            else "fail"
                        )
                    else:
                        score = str(val)
                        fill = cream_fill
                    row_num = _xlsx_append_row(ws, [cat.replace("-", " ").title(), score])
                    ws.cell(row=row_num, column=2).fill = fill
            ws.append([])

    # CWV metrics
    if report_type in ("cwv-audit", "full"):
        crux = _as_dict(data.get("crux"))
        metrics = _as_dict(crux.get("metrics"))
        if metrics:
            ws.append(["Core Web Vitals (Field Data)", ""])
            ws.append(["Metric", "Value", "Rating"])
            _style_header(ws, ws.max_row)
            for metric_name, metric_data in metrics.items():
                if isinstance(metric_data, dict):
                    p75, rating = _crux_values(metric_data)
                    _xlsx_append_row(ws, [metric_name, p75, rating])
            ws.append([])

    # --- Full-Audit Workbook Sheets (only when audit data is present) ---
    categories = [c for c in _as_list(data.get("categories")) if isinstance(c, dict)]
    if categories:
        use_fraction = _categories_use_fraction_weights(categories)
        ws_scores = wb.create_sheet("Score Breakdown")
        _xlsx_append_row(ws_scores, ["Category", "Score", "Weight (%)", "Weighted Pts", "Findings Count", "What Works Count"])
        _style_header(ws_scores)
        for idx, cat in enumerate(categories, 1):
            name = str(cat.get("name", f"Category {idx}"))
            sc_num = _to_number(cat.get("score"))
            weight = _category_weight_pct(cat, is_fraction_scale=use_fraction)
            w_pts = round((sc_num * weight) / 100.0, 2) if (sc_num is not None and weight is not None) else ""
            row_num = _xlsx_append_row(ws_scores, [
                name,
                sc_num if sc_num is not None
                else ("Not measured" if cat.get("score") is None else cat.get("score")),
                weight if weight is not None else "",
                w_pts,
                len(_coerce_items(cat.get("findings"))),
                len(_coerce_items(cat.get("what_works"))),
            ])
            if sc_num is not None:
                ws_scores.cell(row=row_num, column=2).fill = _severity_fill(
                    "pass" if sc_num >= 80 else ("warning" if sc_num >= 50 else "fail")
                )
        listed = {str(cat.get("name", f"Category {i}")) for i, cat in enumerate(categories, 1)}
        for name in (_partial_score(data) or {}).get("unmeasured", ()):
            if name not in listed:
                _xlsx_append_row(ws_scores, [name, "Not measured", "", "", 0, 0])
        ws_scores.auto_filter.ref = f"A1:F{ws_scores.max_row}"
        ws_scores.freeze_panes = "A2"
        _auto_width(ws_scores)

        flat_findings = []
        for idx, cat in enumerate(categories, 1):
            cat_name = str(cat.get("name", f"Category {idx}"))
            for f in _coerce_items(cat.get("findings")):
                if isinstance(f, dict):
                    urls = _coerce_items(f.get("affected_urls"))
                    flat_findings.append([
                        cat_name,
                        str(f.get("severity") or ""),
                        str(_finding_title(f)),
                        str(_finding_description(f)),
                        str(f.get("recommendation") or ""),
                        ", ".join(str(u) for u in urls),
                        str(f.get("effort") or ""),
                    ])
                else:
                    flat_findings.append([cat_name, "", str(f), "", "", "", ""])
        if flat_findings:
            ws_find = wb.create_sheet("Findings")
            _xlsx_append_row(
                ws_find,
                ["Category", "Severity", "Title", "Description", "Recommendation", "Affected URLs", "Effort"],
            )
            _style_header(ws_find)
            for row_vals in flat_findings:
                row_num = _xlsx_append_row(ws_find, row_vals)
                if row_vals[1]:
                    ws_find.cell(row=row_num, column=2).fill = _severity_fill(row_vals[1])
            ws_find.auto_filter.ref = f"A1:G{ws_find.max_row}"
            ws_find.freeze_panes = "A2"
            _auto_width(ws_find)

    kw_section, kw_items = _extract_section_items(data.get("keyword_opportunities"))
    kw_items = [it for it in kw_items if isinstance(it, dict)]
    if kw_items:
        ws_kw = wb.create_sheet("Keyword Opportunities")
        _xlsx_append_row(
            ws_kw,
            ["Keyword", "Cluster", "Intent", "Difficulty", "Opportunity", "Current Ranking", "Recommended Action", "Target URL"],
        )
        _style_header(ws_kw)
        for it in kw_items:
            kw_diff = next(
                (
                    it.get(k)
                    for k in ("difficulty", "est_difficulty", "difficulty_band", "kd")
                    if it.get(k) is not None and str(it.get(k)).strip() != ""
                ),
                "",
            )
            _xlsx_append_row(ws_kw, [
                it.get("keyword") or it.get("query") or it.get("term") or "",
                it.get("cluster") or it.get("topic") or it.get("group") or "",
                it.get("intent") or it.get("search_intent") or "",
                kw_diff,
                it.get("opportunity") if it.get("opportunity") is not None else (it.get("priority") or it.get("opportunity_score") or it.get("volume") or ""),
                _ranking_text(it, kw_section),
                it.get("recommended_action") or it.get("action") or it.get("recommendation") or "",
                it.get("target_url") or it.get("url") or "",
            ])
        ws_kw.auto_filter.ref = f"A1:H{ws_kw.max_row}"
        ws_kw.freeze_panes = "A2"
        _auto_width(ws_kw)

    _, paa_items = _extract_section_items(data.get("paa_and_questions"))
    paa_items = [it for it in paa_items if isinstance(it, dict)]
    if paa_items:
        ws_paa = wb.create_sheet("PAA & Questions")
        _xlsx_append_row(
            ws_paa,
            ["Question", "Intent", "Funnel Stage", "Answered on Site", "Target URL", "Format", "Source Type"],
        )
        _style_header(ws_paa)
        for it in paa_items:
            ans = it.get("answered_on_site")
            if ans is None:
                ans = it.get("answered", "")
            if isinstance(ans, bool):
                ans = "Yes" if ans else "No"
            _xlsx_append_row(ws_paa, [
                it.get("question") or it.get("query") or it.get("title") or "",
                it.get("intent") or "",
                it.get("funnel_stage") or it.get("stage") or it.get("funnel") or "",
                ans,
                it.get("target_url") or it.get("target") or it.get("url") or "",
                it.get("format") or it.get("recommended_format") or it.get("serp_format") or "",
                it.get("source_type") or "",
            ])
        ws_paa.auto_filter.ref = f"A1:G{ws_paa.max_row}"
        ws_paa.freeze_panes = "A2"
        _auto_width(ws_paa)

    comp_meta, comp_dimensions, comp_names, comp_items = _extract_competitor_dimensions(
        data.get("competitor_comparison")
    )
    if comp_dimensions or comp_items:
        ws_comp = wb.create_sheet("Competitors")
        if comp_dimensions:
            comp_headers, comp_rows = _build_competitor_dimensions_table_model(
                comp_dimensions, comp_names, empty_val=""
            )
            _xlsx_append_row(ws_comp, comp_headers)
            _style_header(ws_comp)
            for row_vals in comp_rows:
                _xlsx_append_row(ws_comp, row_vals)
            last_col = get_column_letter(len(comp_headers))
            ws_comp.auto_filter.ref = f"A1:{last_col}{ws_comp.max_row}"
        else:
            columns = _as_list(comp_meta.get("columns"))
            if not columns:
                preferred = [
                    "domain", "competitor", "name", "authority", "organic_keywords",
                    "content_depth", "schema", "strengths", "gaps", "notes",
                ]
                columns = [k for k in preferred if any(k in row for row in comp_items)]
                for row in comp_items:
                    for k in row.keys():
                        if k not in columns:
                            columns.append(k)
            _xlsx_append_row(ws_comp, [str(c).replace("_", " ").title() for c in columns])
            _style_header(ws_comp)
            for row in comp_items:
                row_vals = []
                for c in columns:
                    val = row.get(c, "")
                    if isinstance(val, list):
                        val = ", ".join(str(x) for x in val)
                    row_vals.append(val)
                _xlsx_append_row(ws_comp, row_vals)
            last_col = get_column_letter(max(1, len(columns)))
            ws_comp.auto_filter.ref = f"A1:{last_col}{ws_comp.max_row}"
        ws_comp.freeze_panes = "A2"
        _auto_width(ws_comp)

    _, gap_items = _extract_section_items(data.get("content_gaps"))
    gap_items = [it for it in gap_items if isinstance(it, dict)]
    if gap_items:
        ws_gap = wb.create_sheet("Content Gaps")
        _xlsx_append_row(
            ws_gap,
            [
                "Topic / Gap",
                "Intent",
                "Funnel Stage",
                "Competitor Coverage",
                "Site Status / Gap Type",
                "Priority",
                "Recommended Content",
                "Why It Matters",
                "Effort",
            ],
        )
        _style_header(ws_gap)
        for g in gap_items:
            comp_cov = g.get("competitor_coverage") or g.get("competitors") or ""
            if isinstance(comp_cov, list):
                comp_cov = ", ".join(str(x) for x in comp_cov)
            site_status = g.get("site_status") or g.get("status")
            gap_type = g.get("gap_type")
            if site_status and gap_type and str(site_status).strip().lower() != str(gap_type).strip().lower():
                status_val = f"{site_status} ({gap_type})"
            else:
                status_val = site_status or gap_type or ""
            prio = str(g.get("priority") or g.get("severity") or "")
            row_num = _xlsx_append_row(ws_gap, [
                g.get("topic") or g.get("gap") or g.get("title") or "",
                g.get("intent") or "",
                g.get("funnel_stage") or g.get("stage") or "",
                comp_cov,
                status_val,
                prio,
                g.get("recommended_content") or g.get("recommended_format") or g.get("recommendation") or g.get("format") or "",
                g.get("why_it_matters") or "",
                g.get("effort") or "",
            ])
            if prio:
                ws_gap.cell(row=row_num, column=6).fill = _severity_fill(prio)
        ws_gap.auto_filter.ref = f"A1:I{ws_gap.max_row}"
        ws_gap.freeze_panes = "A2"
        _auto_width(ws_gap)

    ai_dict = _as_dict(data.get("ai_readiness"))
    vis_dict = _as_dict(data.get("assistant_visibility"))
    entity_dict = _as_dict(data.get("offsite_entity"))
    if ai_dict or vis_dict or entity_dict:
        ai_rows = []
        if ai_dict:
            if ai_dict.get("score") is not None:
                ai_rows.append(["AI Readiness", "AI Readiness Score", str(ai_dict["score"]), "", "", ai_dict.get("summary") or ""])
            if ai_dict.get("citability_score") is not None:
                ai_rows.append(["AI Readiness", "Citability Score", str(ai_dict["citability_score"]), "", "", ""])
            if ai_dict.get("agentic_fraction"):
                ai_rows.append(["AI Readiness", "Agentic Browsing", str(ai_dict["agentic_fraction"]), "", "", ""])
            if ai_dict.get("llms_txt") is not None:
                llms = ai_dict["llms_txt"]
                llms_disp = (
                    llms.get("status", "Present")
                    if isinstance(llms, dict)
                    else ("Present" if llms is True else ("Missing" if llms is False else str(llms)))
                )
                ai_rows.append(["AI Readiness", "llms.txt", llms_disp, "", "", ""])
            for chk in _as_list(ai_dict.get("checks") or ai_dict.get("signals")):
                if isinstance(chk, dict):
                    ai_rows.append([
                        "AI Check",
                        str(chk.get("name") or "Check"),
                        str(chk.get("status") or ""),
                        "",
                        "",
                        str(chk.get("detail") or ""),
                    ])
                elif str(chk).strip():
                    ai_rows.append(["AI Check", str(chk).strip(), "", "", "", ""])
            crawlers = ai_dict.get("crawlers") or ai_dict.get("ai_crawlers")
            if isinstance(crawlers, dict):
                for bot, status in crawlers.items():
                    ai_rows.append(["AI Crawler", str(bot), str(status), "", "", ""])
            elif isinstance(crawlers, list):
                for item in crawlers:
                    item = _as_dict(item)
                    ai_rows.append([
                        "AI Crawler",
                        str(item.get("crawler") or item.get("name") or ""),
                        str(item.get("status") or ""),
                        "",
                        "",
                        str(item.get("notes") or ""),
                    ])
        if vis_dict:
            vis_date = vis_dict.get("captured_at") or vis_dict.get("tested_date") or vis_dict.get("date") or ""
            for q in [x for x in _as_list(vis_dict.get("queries") or vis_dict.get("items") or vis_dict.get("rows")) if isinstance(x, dict)]:
                app_raw = q.get("appeared")
                app_val = ("Yes" if app_raw else "No") if isinstance(app_raw, bool) else str(app_raw if app_raw is not None else "")
                dc_raw = q.get("domain_cited")
                dc_val = ("Yes" if dc_raw else "No") if isinstance(dc_raw, bool) else ("" if dc_raw is None else str(dc_raw))
                cited = q.get("cited_sources") or q.get("sources_cited") or q.get("sources") or []
                cited_str = ", ".join(str(c) for c in cited) if isinstance(cited, list) else str(cited)
                errs = q.get("factual_errors") or q.get("errors") or ""
                errs_str = "; ".join(str(e) for e in errs) if isinstance(errs, list) else str(errs)
                surface = q.get("assistant") or q.get("surface") or q.get("engine") or vis_dict.get("method") or ""
                ai_rows.append([
                    "Assistant Visibility",
                    str(q.get("query") or q.get("prompt") or ""),
                    app_val,
                    dc_val,
                    cited_str,
                    " | ".join(p for p in (str(surface), str(vis_date), errs_str) if p),
                ])
        if entity_dict:
            if entity_dict.get("canonical_name"):
                alt_str = ", ".join(str(a) for a in _coerce_items(entity_dict.get("alternate_names")))
                ai_rows.append(["Entity", "Canonical Name", str(entity_dict["canonical_name"]), "", alt_str, ""])
            for p in [x for x in _as_list(entity_dict.get("profiles")) if isinstance(x, dict)]:
                st = p.get("status") or p.get("facts_status") or p.get("name_match") or ""
                ai_rows.append([
                    "Entity Profile",
                    str(p.get("platform") or p.get("name") or ""),
                    str(st),
                    "",
                    str(p.get("url") or p.get("handle") or ""),
                    str(p.get("notes") or p.get("details") or ""),
                ])
            for c in _as_list(entity_dict.get("fact_contradictions") or entity_dict.get("contradictions")):
                if isinstance(c, dict):
                    ai_rows.append([
                        "Fact Contradiction",
                        str(c.get("fact") or c.get("attribute") or ""),
                        str(c.get("severity") or "High"),
                        "",
                        f"On-site: {c.get('onsite') or c.get('on_site') or ''} | Off-site: {c.get('offsite') or c.get('conflict') or ''}",
                        str(c.get("source") or c.get("url") or ""),
                    ])
                elif str(c).strip():
                    ai_rows.append([
                        "Fact Contradiction",
                        str(c).strip(),
                        "High",
                        "",
                        "",
                        "",
                    ])
        if ai_rows:
            ws_ai = wb.create_sheet("AI Visibility & Entity")
            _xlsx_append_row(
                ws_ai,
                ["Category", "Item / Query / Platform", "Status / Appeared", "Domain Cited", "URL / Cited Sources", "Notes / Errors"],
            )
            _style_header(ws_ai)
            for r in ai_rows:
                _xlsx_append_row(ws_ai, r)
            ws_ai.auto_filter.ref = f"A1:F{ws_ai.max_row}"
            ws_ai.freeze_panes = "A2"
            _auto_width(ws_ai)

    fix_entries = _collect_fix_kit_entries(data)
    raw_fk_xlsx = _as_dict(data.get("fix_kit"))
    top_fk_unconfirmed = _coerce_items(raw_fk_xlsx.get("unconfirmed_facts"))
    if fix_entries or top_fk_unconfirmed:
        ws_fix = wb.create_sheet("Fix Kit")
        _xlsx_append_row(
            ws_fix,
            ["Title", "Target / File", "Type / Format", "Impact", "Effort", "Has Placeholders", "Unconfirmed Facts", "Notes"],
        )
        _style_header(ws_fix)
        for fact in top_fk_unconfirmed:
            _xlsx_append_row(ws_fix, ["Top-Level Review Required", "", "", "", "", "Review", str(fact), ""])
        for idx, entry in enumerate(fix_entries, 1):
            target = entry.get("target") or next((entry.get(k) for k in FIX_KIT_PATH_KEYS if entry.get(k)), "")
            ftype = entry.get("type") or entry.get("language") or entry.get("format") or ""
            unconf = "; ".join(str(u) for u in _coerce_items(entry.get("unconfirmed_facts")))
            _xlsx_append_row(ws_fix, [
                entry.get("title") or entry.get("name") or entry.get("filename") or f"Fix {idx}",
                target,
                ftype,
                entry.get("impact") or "",
                entry.get("effort") or "",
                "Yes" if entry.get("has_placeholders") else "No",
                unconf,
                entry.get("notes") or entry.get("description") or "",
            ])
        ws_fix.auto_filter.ref = f"A1:H{ws_fix.max_row}"
        ws_fix.freeze_panes = "A2"
        _auto_width(ws_fix)

    action_plan = data.get("action_plan")
    phases = []
    if isinstance(action_plan, dict):
        phases = _coerce_items(action_plan.get("phases") or action_plan.get("roadmap"))
    elif isinstance(action_plan, list):
        phases = action_plan
    if phases:
        ws_plan = wb.create_sheet("Action Plan")
        _xlsx_append_row(ws_plan, ["Phase", "Timeframe", "Action Item", "Priority", "Owner / Effort"])
        _style_header(ws_plan)
        for idx, phase in enumerate(phases, 1):
            if isinstance(phase, dict):
                pname = str(phase.get("name") or phase.get("phase") or f"Phase {idx}")
                timeframe = str(phase.get("timeframe") or phase.get("timeline") or "")
                items = _coerce_items(phase.get("items") or phase.get("actions"))
            else:
                pname = f"Phase {idx}"
                timeframe = ""
                items = [phase]
            for it in items:
                if isinstance(it, dict):
                    _xlsx_append_row(ws_plan, [
                        pname,
                        timeframe,
                        str(it.get("title") or it.get("action") or it.get("item") or it),
                        str(it.get("priority") or it.get("severity") or ""),
                        str(it.get("owner") or it.get("effort") or ""),
                    ])
                else:
                    _xlsx_append_row(ws_plan, [pname, timeframe, str(it), "", ""])
        ws_plan.auto_filter.ref = f"A1:E{ws_plan.max_row}"
        ws_plan.freeze_panes = "A2"
        _auto_width(ws_plan)

    recheck_raw = data.get("recheck")
    if recheck_raw:
        rc_meta, rc_items = _extract_section_items(
            recheck_raw, list_keys=("items", "checks", "milestones", "tasks", "rows")
        )
        rc_queries = _coerce_items(rc_meta.get("queries"))
        rc_date = rc_meta.get("recheck_date") or rc_meta.get("target_date") or rc_meta.get("date") or ""
        rc_cadence = rc_meta.get("cadence") or rc_meta.get("window") or ""
        rc_summary = rc_meta.get("summary") or rc_meta.get("notes") or ""
        rc_rows = []
        for it in rc_items:
            if isinstance(it, dict):
                rc_rows.append([
                    "Check",
                    str(it.get("check") or it.get("metric") or it.get("title") or ""),
                    str(it.get("baseline") or it.get("current") or ""),
                    str(it.get("target") or it.get("goal") or ""),
                    str(it.get("method") or it.get("tool") or it.get("owner") or ""),
                    str(it.get("due_date") or it.get("timeframe") or rc_date or ""),
                ])
            elif str(it).strip():
                rc_rows.append(["Check", str(it).strip(), "", "", "", str(rc_date)])
        for q in rc_queries:
            if isinstance(q, dict):
                rc_rows.append([
                    "Query Re-Run",
                    str(q.get("query") or q.get("prompt") or q.get("title") or ""),
                    "",
                    "",
                    str(q.get("assistant") or q.get("surface") or q.get("engine") or ""),
                    str(rc_date),
                ])
            elif str(q).strip():
                rc_rows.append(["Query Re-Run", str(q).strip(), "", "", "", str(rc_date)])
        if not rc_rows and (rc_date or rc_cadence or rc_summary):
            rc_rows.append(["Schedule", str(rc_summary or rc_cadence or "Recheck"), "", "", str(rc_cadence), str(rc_date)])
        if rc_rows:
            ws_rc = wb.create_sheet("Recheck")
            _xlsx_append_row(
                ws_rc,
                ["Type", "Check / Query", "Baseline", "Target", "Method / Assistant", "Due"],
            )
            _style_header(ws_rc)
            for r in rc_rows:
                _xlsx_append_row(ws_rc, r)
            ws_rc.auto_filter.ref = f"A1:F{ws_rc.max_row}"
            ws_rc.freeze_panes = "A2"
            _auto_width(ws_rc)

    meta = _as_dict(data.get("meta"))
    lim_rows = []
    for src in _coerce_items(meta.get("data_sources")):
        if isinstance(src, dict):
            lim_rows.append(["Data Source", str(src.get("name") or src.get("source") or ""), str(src.get("status") or src.get("description") or "")])
        else:
            lim_rows.append(["Data Source", str(src), "Used"])
    for u in _coerce_items(meta.get("unavailable")):
        if isinstance(u, dict):
            lim_rows.append(["Unavailable", str(u.get("source") or u.get("name") or ""), str(u.get("reason") or u.get("detail") or "")])
        else:
            lim_rows.append(["Unavailable", str(u), "Unavailable"])
    for lim in _coerce_items(data.get("limitations")) + _coerce_items(meta.get("limitations")):
        if isinstance(lim, dict):
            lim_rows.append(["Limitation", str(lim.get("area") or lim.get("title") or ""), str(lim.get("detail") or lim.get("reason") or "")])
        else:
            lim_rows.append(["Limitation", "", str(lim)])
    if lim_rows:
        ws_lim = wb.create_sheet("Limitations")
        _xlsx_append_row(ws_lim, ["Type", "Source / Area", "Status / Detail"])
        _style_header(ws_lim)
        for row_vals in lim_rows:
            _xlsx_append_row(ws_lim, row_vals)
        ws_lim.auto_filter.ref = f"A1:C{ws_lim.max_row}"
        ws_lim.freeze_panes = "A2"
        _auto_width(ws_lim)

    def _export_rows(rows, sheet):
        if len(rows) > 500:
            _xlsx_append_row(ws, [
                f"{sheet.title} truncated", f"First 500 of {len(rows):,} returned rows"
            ])
        return rows[:500]

    # --- GSC Queries Sheet ---
    gsc = _as_dict(data.get("gsc")) if report_type != "gsc-performance" else (_as_dict(data.get("gsc")) or data)

    queries = gsc.get("queries", gsc.get("rows", []))
    if queries and isinstance(queries, list):
        one, many = ("query", "queries") if gsc.get("queries") else _gsc_row_nouns(gsc)[:2]
        ws2 = wb.create_sheet(many.capitalize())
        ws2.append([one.capitalize(), "Clicks", "Impressions", "CTR", "Position"])
        _style_header(ws2)
        for row_data in _export_rows(queries, ws2):
            if isinstance(row_data, dict):
                query = _gsc_row_query(row_data)
                pos = row_data.get("position", "")
                pos_out = round(pos, 1) if isinstance(pos, (int, float)) and not isinstance(pos, bool) and _xlsx_number_ok(pos) else ("" if pos is None else pos)
                _xlsx_append_row(ws2, [
                    query,
                    row_data.get("clicks", 0),
                    row_data.get("impressions", 0),
                    _gsc_ctr(gsc, row_data),
                    pos_out,
                ])
        ws2.auto_filter.ref = f"A1:E{ws2.max_row}"
        ws2.freeze_panes = "A2"
        _auto_width(ws2)

    # --- GSC Pages Sheet ---
    pages = gsc.get("pages", [])
    if pages and isinstance(pages, list):
        ws3 = wb.create_sheet("Pages")
        ws3.append(["Page", "Clicks", "Impressions", "CTR", "Position"])
        _style_header(ws3)
        for row_data in _export_rows(pages, ws3):
            if isinstance(row_data, dict):
                page = row_data.get("page") or _gsc_row_query(row_data)
                pos = row_data.get("position", "")
                pos_out = round(pos, 1) if isinstance(pos, (int, float)) and not isinstance(pos, bool) and _xlsx_number_ok(pos) else ("" if pos is None else pos)
                _xlsx_append_row(ws3, [
                    page,
                    row_data.get("clicks", 0),
                    row_data.get("impressions", 0),
                    _gsc_ctr(gsc, row_data),
                    pos_out,
                ])
        ws3.auto_filter.ref = f"A1:E{ws3.max_row}"
        ws3.freeze_panes = "A2"
        _auto_width(ws3)

    # --- Indexation Sheet ---
    inspection = _as_dict(data.get("inspection")) if report_type != "indexation" else (_as_dict(data.get("inspection")) or data)
    results = inspection.get("results", [])
    if results and isinstance(results, list):
        ws4 = wb.create_sheet("Indexation")
        ws4.append(["URL", "Verdict", "Coverage State", "Indexing State", "Crawled As", "Last Crawl"])
        _style_header(ws4)
        for item in _export_rows(results, ws4):
            if isinstance(item, dict):
                _xlsx_append_row(ws4, _inspection_row(item))
        ws4.auto_filter.ref = f"A1:F{ws4.max_row}"
        ws4.freeze_panes = "A2"
        _auto_width(ws4)

    _auto_width(ws)

    # --- Save ---
    ts_str = now.strftime("%Y%m%d-%H%M")
    prefix = "SEO-Audit-Report" if is_audit else "Google-SEO-Report"
    kind = "" if is_audit else f"-{_safe_filename_part(report_type)}"
    stem = f"{prefix}-{_safe_filename_part(domain)}{kind}-{ts_str}"
    filepath = output_dir / f"{stem}.xlsx"
    counter = 1
    while True:
        try:
            stream = filepath.open("xb")
        except FileExistsError:
            counter += 1
            filepath = output_dir / f"{stem}-{counter}.xlsx"
            continue
        with stream:
            wb.save(stream)
        return str(filepath)


# --- CLI ---

def main():
    parser = argparse.ArgumentParser(
        description="Google SEO Report Generator - Professional PDF/HTML reports"
    )
    parser.add_argument(
        "--type", "-t",
        choices=["cwv-audit", "gsc-performance", "indexation", "full"],
        required=True,
        help="Report type",
    )
    parser.add_argument("--data", "-d", help="Path to JSON data file (or pipe via stdin)")
    parser.add_argument("--domain", required=True, help="Domain name for the report header")
    parser.add_argument("--output-dir", "-o", default=".", help="Output directory in the working or temporary folder (default: current)")
    parser.add_argument(
        "--format", "-f",
        choices=["pdf", "html", "xlsx", "both", "all"],
        default="pdf",
        help="Output format: pdf, html, xlsx, both (pdf+html), all (pdf+html+xlsx)",
    )
    parser.add_argument("--json", "-j", action="store_true", help="Output metadata as JSON")
    parser.add_argument(
        "--skip-validation",
        action="store_true",
        help="Skip audit data validation before generating reports",
    )
    parser.add_argument(
        "--strict-validation",
        action="store_true",
        help="Fail report generation if validation emits warnings",
    )
    parser.add_argument(
        "--prepared-by",
        default=None,
        help="Agency or author name displayed on the cover and footer (default: Claude SEO)",
    )
    parser.add_argument(
        "--client-name",
        default=None,
        help="Optional client name displayed on the executive cover",
    )
    parser.add_argument(
        "--accent-color",
        default=None,
        help="Optional #RRGGBB hex brand accent color (default: #1e3a5f)",
    )

    args = parser.parse_args()
    args.output_dir = output_file.folder_or_error(
        parser, args.output_dir, "SEO-Audit-Report-*", "Google-SEO-Report-*", "charts", "charts/*")

    # Load data
    if args.data:
        try:
            with open(args.data, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
        except (json.JSONDecodeError, UnicodeDecodeError, RecursionError, OSError) as e:
            print(f"Error reading data file: {e}", file=sys.stderr)
            sys.exit(1)
    elif not sys.stdin.isatty():
        try:
            data = json.load(sys.stdin)
        except (json.JSONDecodeError, UnicodeDecodeError, RecursionError, OSError) as e:
            print(f"Error parsing stdin JSON: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        print("Error: Provide --data file or pipe JSON via stdin.", file=sys.stderr)
        sys.exit(1)

    if not isinstance(data, dict):
        print("Error: Input JSON must be a top-level object (dict).", file=sys.stderr)
        sys.exit(1)

    result = generate_report(
        report_type=args.type,
        data=data,
        domain=args.domain,
        output_dir=args.output_dir,
        output_format=args.format,
        skip_validation=args.skip_validation,
        strict_validation=args.strict_validation,
        prepared_by=args.prepared_by,
        client_name=args.client_name,
        accent_color=args.accent_color,
    )

    if result.get("error"):
        print(f"Error: {result['error']}", file=sys.stderr)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        for f in result.get("files", []):
            print(f"Generated: {f}")

    if result.get("error") and not result.get("files"):
        sys.exit(1)


# runpy.run_path returns a plain namespace with no module attribute hook.
if __spec__ is None and __name__ != "__main__":
    for _key in _groups:
        globals()[_key] = __getattr__(_key)


if __name__ == "__main__":
    main()
