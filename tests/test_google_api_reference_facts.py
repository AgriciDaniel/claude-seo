"""Google API facts and output labels, compared with Google's pages on 2026-12-23."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import gsc_query  # noqa: E402
import pagespeed_check  # noqa: E402

GOOGLE = ROOT / "skills/seo-google"


def _flat(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def _metric(label: str, p75, good=None, rating="unknown") -> dict:
    return {"label": label, "p75": p75, "unit": "", "rating": rating, "good_threshold": good}


def test_only_the_three_core_web_vitals_stand_under_that_heading(capsys):
    """Ad, connection and LCP subpart metrics are "not part of Core Web Vitals"

    (https://developer.chrome.com/blog/crux-ad-metrics). They were printed as such.
    """
    pagespeed_check._print_crux_summary({"target": "https://example.com", "metrics": {
        "experimental_ad_count": _metric("experimental_ad_count", 4),
        "round_trip_time": _metric("round_trip_time", 90),
        "largest_contentful_paint": _metric("LCP", 2000, 2500, "good"),
        "first_contentful_paint": _metric("FCP", 1500, 1800, "good"),
        "interaction_to_next_paint": _metric("INP", 150, 200, "good"),
        "cumulative_layout_shift": _metric("CLS", 0.05, 0.1, "good"),
    }})
    out = capsys.readouterr().out
    vitals, other = out.split("Core Web Vitals (p75):")[1].split("Other field metrics (p75), not Core Web Vitals:")
    assert re.findall(r"^  (\w+):", vitals, re.M) == ["LCP", "INP", "CLS"]
    assert re.findall(r"^  (\w+):", other, re.M) == ["experimental_ad_count", "round_trip_time", "FCP"]


def test_a_result_without_core_web_vitals_prints_no_empty_heading(capsys):
    pagespeed_check._print_crux_summary({"metrics": {"round_trip_time": _metric("round_trip_time", 90)}})
    out = capsys.readouterr().out
    assert "\nCore Web Vitals" not in out and "Other field metrics" in out


def test_device_with_the_discover_ai_scope_gets_a_warning():
    """The Discover report has Pages, Countries and Dates: support.google.com/webmasters/answer/16983858"""
    dates = ("2026-12-01", "2026-12-20")
    found = gsc_query._period_warnings("discover", "generativeAi", "final", *dates, dimensions=["device"])
    assert any("no device dimension" in text for text in found)
    for search_type, dimensions in (("web", ["device"]), ("discover", ["page"])):
        found = gsc_query._period_warnings(search_type, "generativeAi", "final", *dates, dimensions=dimensions)
        assert not any("no device dimension" in text for text in found)


def test_the_docs_limit_device_to_the_search_types():
    for name in ("references/search-console-api.md", "SKILL.md"):
        text = _flat(GOOGLE / name)
        assert "no device for `discover`" in text, name


def test_the_crux_table_has_the_ad_metrics_and_says_what_they_are_not():
    text = _flat(GOOGLE / "references/pagespeed-crux-api.md")
    for name in ("count", "density", "cpu", "kilobytes"):
        assert f"`experimental_ad_{name}`" in text
    assert "AGENTIC_BROWSING" in text


def test_the_raw_pagespeed_call_names_a_strategy():
    text = (ROOT / "skills/seo/references/cwv-thresholds.md").read_text(encoding="utf-8")
    (call,) = re.findall(r"runPagespeed\?url=URL[^\"]*", text)
    assert "strategy=mobile" in call


def test_entity_sentiment_is_not_promised_by_the_entity_call():
    text = _flat(GOOGLE / "references/nlp-api.md")
    assert "`sentiment`: only from `analyzeEntitySentiment`" in text


def test_a_spent_youtube_quota_is_not_read_as_a_permission_problem():
    text = _flat(GOOGLE / "references/rate-limits-quotas.md")
    assert "YouTube answers 403 `quotaExceeded`" in text


def test_new_views_rules_and_the_ga4_ai_report_are_named():
    assert "2026-08-27" in _flat(GOOGLE / "references/youtube-api.md")
    assert "2026-11-16" in _flat(GOOGLE / "references/youtube-api.md")
    assert "Generative AI pages" in _flat(GOOGLE / "SKILL.md")
