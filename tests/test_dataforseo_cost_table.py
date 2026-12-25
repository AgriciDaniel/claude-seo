"""The DataForSEO cost table is keyed on v3 paths, priced from the pricing page.

COST_TABLE keys are the endpoint paths DataForSEO bills (and that
dataforseo-mcp-server 3.x takes as `path`). V2_ALIASES keeps the 2.8.10 tool
names working, so skills that still pass them hit the same budget gate.
Prices: https://dataforseo.com/pricing, read 2026-11-15, re-checked 2026-12-12.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from gate_helpers import approve_budget

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "dataforseo_costs.py"
_spec = importlib.util.spec_from_file_location("dataforseo_costs", _SCRIPT)
costs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(costs)


def _run(config_dir: Path, *argv: str) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("DATAFORSEO_")}
    env["CLAUDE_SEO_CONFIG_DIR"] = str(config_dir)
    proc = subprocess.run([sys.executable, str(_SCRIPT), *argv],
                          capture_output=True, text=True, env=env)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


# --- table shape ------------------------------------------------------------


def test_every_key_is_a_v3_path_with_a_valid_price_shape() -> None:
    for path, price in costs.COST_TABLE.items():
        assert path.startswith("/v3/") and not path.endswith("/"), path
        assert ("block" in price) != ("item" in price), path
        assert price["task"] >= 0 and price.get("item", 0) >= 0, path
        if "block" in price:
            assert isinstance(price["block"], int) and price["block"] > 0, path
            assert price["task"] > 0, path
        # Only lookup endpoints (locations, filters, models, categories) are free.
        if price["task"] == 0 and price.get("item", 0) == 0:
            assert "/live" not in path, path


def test_every_pinned_2_8_10_tool_has_an_alias() -> None:
    fixture = _SCRIPT.parents[1] / "tests" / "fixtures" / "dataforseo_mcp_2_8_10_tools.txt"
    tools = set(fixture.read_text(encoding="utf-8").split())
    assert tools <= set(costs.V2_ALIASES)


def test_every_v2_alias_points_at_a_priced_path() -> None:
    missing = {k: v for k, v in costs.V2_ALIASES.items() if v not in costs.COST_TABLE}
    assert not missing


def test_warn_endpoints_are_priced_paths() -> None:
    assert costs.WARN_ENDPOINTS <= set(costs.COST_TABLE)


def test_images_regular_has_no_v3_endpoint_and_is_not_priced() -> None:
    assert "serp_google_images_live_regular" not in costs.V2_ALIASES
    assert costs.canonical_endpoint("serp_google_images_live_regular") not in costs.COST_TABLE


# --- name resolution --------------------------------------------------------


@pytest.mark.parametrize("spelling", [
    "serp_organic_live_advanced",
    "/v3/serp/google/organic/live/advanced",
    "v3/serp/google/organic/live/advanced",
    "/v3/serp/google/organic/live/advanced/",
    "/v3/serp/google/organic/live/advanced.ai",
    "serp/google/organic/live/advanced",
    "  /v3/serp/google/organic/live/advanced  ",
])
def test_spellings_resolve_to_the_same_key(spelling: str) -> None:
    assert costs.canonical_endpoint(spelling) == "/v3/serp/google/organic/live/advanced"


ORGANIC = "/v3/serp/google/organic/live/advanced"


@pytest.mark.parametrize("address", [
    f"https://api.dataforseo.com{ORGANIC}", f"HTTPS://API.DataForSEO.com{ORGANIC}", f"https://api.dataforseo.com:443{ORGANIC}",
    f"https://api.dataforseo.com.{ORGANIC}", f"https://user:pw@api.dataforseo.com{ORGANIC}",
    f"https://api.dataforseo.com{ORGANIC}.ai/", f"https://api.dataforseo.com{ORGANIC}#part", f"{ORGANIC}#part",
])
def test_every_address_of_the_api_host_resolves_to_the_same_key(address: str) -> None:
    assert costs.canonical_endpoint(address) == ORGANIC
    assert costs.api_request_endpoint(url=address) == ORGANIC


@pytest.mark.parametrize("address", [
    f"https://evil.example{ORGANIC}", f"//evil.example{ORGANIC}", f"https://api.dataforseo.com.evil.example{ORGANIC}",
    f"https://api.dataforseo.com@evil.example{ORGANIC}", f"https://evil.example\\@api.dataforseo.com{ORGANIC}",
    f"https://evil.example/@api.dataforseo.com{ORGANIC}", f"https://evil.example#@api.dataforseo.com{ORGANIC}",
    f"https://evil.example?@api.dataforseo.com{ORGANIC}", f"https://xapi.dataforseo.com{ORGANIC}",
    f"https://sandbox.dataforseo.com{ORGANIC}", f"https://api.dataforseo.com..{ORGANIC}",
    f"https://api.dataforseo.com:8443{ORGANIC}", f"https://api.dataforseo.com:x{ORGANIC}", f"https://[{ORGANIC}",
    f"http://api.dataforseo.com{ORGANIC}", f"https://api.dataforseo.com{ORGANIC}?x=1", "https://api.dataforseo.com",
])
def test_another_host_port_scheme_or_a_query_has_no_price(address: str) -> None:
    assert costs.canonical_endpoint(address) not in costs.COST_TABLE
    assert costs.api_request_endpoint(url=address) not in costs.COST_TABLE


@pytest.mark.parametrize("folder", ["skills", "extensions/dataforseo/skills"])
def test_the_price_guide_lists_every_endpoint_that_always_asks(folder: str) -> None:
    text = (_SCRIPT.parents[1] / folder / "seo-dataforseo/references/cost-tiers.md").read_text(encoding="utf-8")
    section = text.split("## Warn Endpoints")[1]
    for endpoint in costs.WARN_ENDPOINTS:
        path = re.sub(r"/(chat_gpt|claude|gemini|perplexity)/llm_responses/", "/{llm}/llm_responses/", endpoint)
        assert f"`{path}`" in section or f"`{'/'.join(path.split('/')[-2:])}`" in section, endpoint


def test_unknown_names_are_returned_unchanged() -> None:
    assert costs.canonical_endpoint("not_an_endpoint") == "not_an_endpoint"
    assert costs.canonical_endpoint("/v3/serp/google/news/live/advanced") == \
        "/v3/serp/google/news/live/advanced"


# --- prices (figures from the pricing pages) --------------------------------


@pytest.mark.parametrize("endpoint, items, expected", [
    # SERP: $0.002 per SERP of 10 results, depth rounded up to the next ten
    ("/v3/serp/google/organic/live/advanced", None, 0.002),
    ("/v3/serp/google/organic/live/advanced", 15, 0.004),
    ("/v3/serp/google/organic/live/advanced", 100, 0.02),
    # Images: $0.002 per SERP of 100 results
    ("/v3/serp/google/images/live/advanced", 100, 0.002),
    # Labs: $0.012 per task + $0.00012 per item
    ("/v3/dataforseo_labs/google/keyword_suggestions/live", 100, 0.024),
    ("/v3/dataforseo_labs/google/keyword_suggestions/live", 0, 0.012),
    # Google Ads: $0.09 per task, billed for setting the task only
    ("/v3/keywords_data/google_ads/search_volume/live", 1000, 0.09),
    # LLM Mentions: $0.1 per task + $0.001 per row
    ("/v3/ai_optimization/llm_mentions/search/live", 100, 0.2),
    # Backlinks: $0.024 per task + $0.000036 per row
    ("/v3/backlinks/backlinks/live", 1000, 0.06),
    # On-Page Instant Pages: $0.00015 per task
    ("/v3/on_page/instant_pages", None, 0.00015),
    # Content Analysis: summary is billed per task only; search per task + row
    ("/v3/content_analysis/summary/live", 1000, 0.024),
    ("/v3/content_analysis/summary/live", None, 0.024),
    ("/v3/content_analysis/search/live", 1000, 0.06),
    # DataForSEO Trends: per task only
    ("/v3/keywords_data/dataforseo_trends/explore/live", None, 0.0012),
    ("/v3/keywords_data/dataforseo_trends/demography/live", None, 0.0024),
    # Labs exceptions: historical_rank_overview $0.12 + $0.0012 per month,
    # historical_serps $0.00012 per SERP with no task fee
    ("/v3/dataforseo_labs/google/historical_rank_overview/live", 12, 0.1344),
    ("/v3/dataforseo_labs/google/historical_serps/live", 10, 0.0012),
    # Domain technologies: flat $0.012 per task
    ("/v3/domain_analytics/technologies/domain_technologies/live", None, 0.012),
    # AI keyword search volume: $0.01 + $0.0001 per row
    ("/v3/ai_optimization/ai_keyword_data/keywords_search_volume/live", 1000, 0.11),
    # Merchant Google Shopping, standard queue: $0.001 per SERP of 40 products
    ("/v3/merchant/google/products/task_post", 120, 0.003),
])
def test_call_cost(endpoint: str, items, expected: float) -> None:
    cost, _ = costs.call_cost(endpoint, items, as_of=date(2026, 12, 20))
    assert cost == pytest.approx(expected)


@pytest.mark.parametrize("name, expected", [
    # Wrong on v2.7.0: $0.05, $0.01 and a flat $0.103.
    ("kw_data_google_ads_search_volume", 0.09),
    ("on_page_instant_pages", 0.00015),
    ("ai_opt_llm_ment_search", 0.1 + 0.001 * 100),
    ("content_analysis_summary", 0.024),
])
def test_v2_names_get_the_pricing_page_figure(name: str, expected: float) -> None:
    assert costs.estimate_cost(name)[1] == pytest.approx(expected)


def test_estimate_cost_returns_none_for_unknown_endpoints() -> None:
    assert costs.estimate_cost("unlisted_future_tool") == ("unlisted_future_tool", None)


def test_per_item_endpoints_assume_default_items_when_not_given() -> None:
    cost, items = costs.call_cost("/v3/ai_optimization/llm_mentions/search/live")
    assert items == costs.DEFAULT_ITEMS
    assert cost == pytest.approx(0.1 + 0.001 * costs.DEFAULT_ITEMS)


@pytest.mark.parametrize("tool", ["serp_organic_live_advanced", "serp_organic_live_regular"])
@pytest.mark.parametrize("depth, old, new", [(10, 0.002, 0.004), (15, 0.004, 0.006), (100, 0.02, 0.022)])
def test_google_organic_one_extra_page_per_task(tool, depth, old, new):
    start = date(2026, 12, 21)
    assert costs.estimate_cost(tool, 2, depth, as_of=start)[1] == pytest.approx(2 * new)
    assert costs.estimate_cost(tool, items=depth, as_of=date(2026, 12, 20))[1] == pytest.approx(old)
    for flag in (True, "false", 0, False):
        _, cost = costs.estimate_cost(tool, items=depth, as_of=start, resolve_poisoned_results=flag)
        assert cost == pytest.approx(old if flag is False else new)


@pytest.mark.parametrize("day", [date(2026, 12, 20), date(2026, 12, 21), date(2027, 1, 13)])
def test_youtube_keeps_twenty_result_blocks(day):
    tool = "serp_youtube_organic_live_advanced"
    assert costs.estimate_cost(tool, items=10, as_of=day)[1] == pytest.approx(0.002)
    assert costs.estimate_cost(tool, items=100, as_of=day)[1] == pytest.approx(0.01)


@pytest.mark.parametrize("n", [0, 10, 100])
def test_ai_keyword_task_and_keyword_fees(n):
    tool = "ai_optimization_keyword_data_search_volume"
    before = costs.estimate_cost(tool, items=n, as_of=date(2027, 1, 12))[1]
    after = costs.estimate_cost(tool, items=n, as_of=date(2027, 1, 13))[1]
    assert before == pytest.approx(0.01 + 0.0001 * n)
    assert after == pytest.approx(0.02 + 0.0002 * n)


@pytest.mark.parametrize("local_hours", [-12, 14])
@pytest.mark.parametrize("instant, price", [
    (datetime(2027, 1, 12, 23, 59, 59, tzinfo=timezone.utc), 0.01 + 0.0001 * 100),
    (datetime(2027, 1, 13, 0, 0, 0, tzinfo=timezone.utc), 0.02 + 0.0002 * 100),
])
def test_ai_keyword_price_switches_at_midnight_utc(monkeypatch, local_hours, instant, price):
    """No `as_of`, as in a real call: the clock is read in UTC, not in the user's zone."""
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return instant.astimezone(timezone(timedelta(hours=local_hours))).replace(tzinfo=None)
            return instant.astimezone(tz)

    monkeypatch.setattr(costs, "datetime", Clock)
    cost = costs.estimate_cost("ai_optimization_keyword_data_search_volume", items=100)[1]
    assert cost == pytest.approx(price)


# --- CLI ----------------------------------------------------------------------


def test_check_with_v2_name_and_path_agree(tmp_path) -> None:
    by_name = _run(tmp_path, "check", "dataforseo_labs_google_ranked_keywords", "--items", "500")
    by_path = _run(tmp_path, "check", "/v3/dataforseo_labs/google/ranked_keywords/live",
                   "--items", "500")
    assert by_name["endpoint"] == by_path["endpoint"]
    assert by_name["total_cost_usd"] == by_path["total_cost_usd"] == pytest.approx(0.072)


def test_check_multiplies_by_count(tmp_path) -> None:
    approve_budget(tmp_path)
    out = _run(tmp_path, "check", "serp_youtube_organic_live_advanced", "--count", "50")
    assert out["status"] == "approved"
    assert out["total_cost_usd"] == pytest.approx(0.1)


def test_warn_endpoint_reached_by_v2_name(tmp_path) -> None:
    out = _run(tmp_path, "check", "ai_opt_llm_ment_search")
    assert out["status"] == "needs_approval"
    assert out["approval_reason"] == "warn_endpoint"


def test_saved_config_with_v2_warn_names_still_warns(tmp_path) -> None:
    (tmp_path / "dataforseo-costs.json").write_text(json.dumps({
        "mode": "none", "threshold": 0.5, "daily_limit": 10.0,
        "warn_endpoints": ["backlinks_backlinks"],
    }))
    out = _run(tmp_path, "check", "/v3/backlinks/backlinks/live", "--items", "10")
    assert out["approval_reason"] == "warn_endpoint"


def test_unknown_endpoint_fails_closed(tmp_path) -> None:
    out = _run(tmp_path, "check", "serp_google_images_live_regular")
    assert out["status"] == "needs_approval"
    assert out["approval_reason"] == "unknown_endpoint"


def test_estimate_suggests_matches_for_a_partial_name(tmp_path) -> None:
    out = _run(tmp_path, "estimate", "llm_mentions")
    assert out["status"] == "unknown_endpoint"
    assert "/v3/ai_optimization/llm_mentions/search/live" in out["suggestions"]


def test_log_stores_the_v3_path_for_a_v2_name(tmp_path) -> None:
    _run(tmp_path, "log", "on_page_lighthouse", "0.005")
    entries = json.loads((tmp_path / "dataforseo-ledger.json").read_text())["entries"]
    assert entries[-1]["endpoint"] == "/v3/on_page/lighthouse/live/json"


def test_check_works_without_an_items_attribute(tmp_path, monkeypatch, capsys) -> None:
    """hooks/pretool-guard.py used to call cmd_check with endpoint and count only."""
    from types import SimpleNamespace

    monkeypatch.setattr(costs, "CONFIG_FILE", tmp_path / "dataforseo-costs.json")
    monkeypatch.setattr(costs, "LEDGER_FILE", tmp_path / "dataforseo-ledger.json")
    monkeypatch.setattr(costs, "LOCK_FILE", tmp_path / "dataforseo-ledger.lock")
    monkeypatch.setattr(costs, "CONFIG_DIR", tmp_path)
    approve_budget(tmp_path)
    costs.cmd_check(SimpleNamespace(endpoint="serp_organic_live_advanced", count=1))
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "approved"
    assert out["total_cost_usd"] == costs.estimate_cost("serp_organic_live_advanced")[1]


def test_negative_items_are_rejected(tmp_path) -> None:
    env = dict(os.environ, CLAUDE_SEO_CONFIG_DIR=str(tmp_path))
    proc = subprocess.run([sys.executable, str(_SCRIPT), "estimate",
                           "backlinks_summary", "--items", "-1"],
                          capture_output=True, text=True, env=env)
    assert proc.returncode != 0
    assert "must be 0 or greater" in proc.stderr


@pytest.mark.parametrize("llm", ["chat_gpt", "claude", "gemini", "perplexity"])
def test_llm_responses_always_need_approval(tmp_path, llm) -> None:
    """The LLM's own charge is unpublished, so the $0.05 guess never auto-approves.

    A saved config in mode none whose warn_endpoints list predates these paths
    must still ask.
    """
    (tmp_path / "dataforseo-costs.json").write_text(json.dumps({
        "mode": "none", "threshold": 0.5, "daily_limit": 10.0,
        "warn_endpoints": ["backlinks_backlinks"],
    }))
    out = _run(tmp_path, "check", f"/v3/ai_optimization/{llm}/llm_responses/live")
    assert out["status"] == "needs_approval"
    assert out["approval_reason"] == "unverified_price"
    assert f"/v3/ai_optimization/{llm}/llm_responses/live" in costs.WARN_ENDPOINTS


def test_llm_responses_alias_needs_approval_by_default(tmp_path) -> None:
    out = _run(tmp_path, "check", "ai_optimization_llm_response")
    assert out["status"] == "needs_approval"


def test_ecommerce_merchant_checks_pass_the_default_depth() -> None:
    """dataforseo_merchant.py defaults to depth 100: 3 Google Shopping blocks of 40."""
    skill = (_SCRIPT.parents[1] / "skills" / "seo-ecommerce" / "SKILL.md").read_text(encoding="utf-8")
    for name in ("merchant_google_products_search", "merchant_amazon_products_search"):
        assert f"dataforseo_costs.py check {name} --items 100" in skill
    unit, items = costs.call_cost(costs.canonical_endpoint("merchant_google_products_search"), 100)
    assert items == 100 and unit == pytest.approx(0.003)


# --- Maps and Business Data (server 3.x `api_request`, direct calls) -----------
# https://dataforseo.com/pricing, checked 2026-12-22. One default task, and one
# task at the largest depth the docs give for the endpoint.
@pytest.mark.parametrize(("path", "one_task", "depth", "large_task"), [
    ("/v3/serp/google/maps/live/advanced", 0.002, 700, 0.014),
    ("/v3/business_data/google/my_business_info/live", 0.0054, None, 0.0054),
    ("/v3/business_data/google/my_business_updates/task_post", 0.0015 + 0.00075, 4490, 0.0015 + 449 * 0.00075),
    ("/v3/business_data/google/reviews/task_post", 0.00075, 4490, 449 * 0.00075),
    # The page's own total for a keyword and depth 40 is $0.003; for depth 20 $0.00225.
    ("/v3/business_data/google/extended_reviews/task_post", 0.00225, 1000, 0.0015 + 50 * 0.00075),
    ("/v3/business_data/google/questions_and_answers/live", 0.0054, 100, 5 * 0.0054),
    # With the language surcharge; the page's example, depth 20 with a language, is $0.00225.
    ("/v3/business_data/tripadvisor/reviews/task_post", 0.0015, 4490, 450 * 0.00075),
    ("/v3/business_data/trustpilot/reviews/task_post", 0.00075, 200, 10 * 0.00075),
])
def test_maps_and_business_data_prices(path, one_task, depth, large_task, tmp_path) -> None:
    assert costs.estimate_cost(path) == (path, pytest.approx(one_task))
    assert costs.estimate_cost(path, items=depth) == (path, pytest.approx(large_task))
    # 100 tasks of the largest size: what `check` answers without and with room in the budget.
    approve_budget(tmp_path, threshold=1000.0, daily_limit=1000.0)
    argv = ["check", path, "--count", "100", *(["--items", str(depth)] if depth else [])]
    out = _run(tmp_path, *argv)
    assert out["status"] == "approved" and out["total_cost_usd"] == pytest.approx(100 * large_task, abs=1e-4)


def test_the_pages_worked_examples() -> None:
    for path, depth, total in (
        ("/v3/business_data/google/extended_reviews/task_post", 40, 0.003),
        ("/v3/business_data/tripadvisor/reviews/task_post", 20, 0.00225),
        ("/v3/business_data/trustpilot/reviews/task_post", 21, 0.0015),
        ("/v3/serp/google/maps/live/advanced", 150, 0.004),
    ):
        assert costs.estimate_cost(path, items=depth)[1] == pytest.approx(total), path


# --- LLM Mentions paths of 2026 and paths without a price ----------------------
# https://dataforseo.com/pricing/ai-optimization/llm-mentions prices
# /ai_optimization/llm_mentions/* and says that Lite costs the same. Paths from the
# LLM Mentions pages under https://docs.dataforseo.com/v3. Both read 2026-12-25.
MENTIONS_2026 = [
    "search_mentions", "target_metrics", "target_metrics_lite", "multi_target_metrics",
    "top_mentioned_domains", "top_mentioned_domains_lite", "top_mentioned_pages", "top_mentioned_pages_lite",
    "top_mentioned_brands", "top_mentioned_brands_lite",
    "top_mentioned_brand_categories", "top_mentioned_brand_categories_lite",
    "historical", "timeseries_delta", "timeseries_new_lost",
]


@pytest.mark.parametrize("name", MENTIONS_2026)
def test_new_llm_mentions_paths_are_priced(name) -> None:
    path = f"/v3/ai_optimization/llm_mentions/{name}/live"
    assert costs.estimate_cost(path, items=1000) == (path, pytest.approx(1.10))  # the page's own example
    assert costs.estimate_cost(path + ".ai", items=1) == (path, pytest.approx(0.101))
    assert costs.TASK_LIST_FIELDS[path] == ("targets" if name == "multi_target_metrics" else "target")


def test_search_mentions_always_asks_like_the_path_it_replaces(tmp_path) -> None:
    approve_budget(tmp_path, mode="none")
    out = _run(tmp_path, "check", "/v3/ai_optimization/llm_mentions/search_mentions/live", "--items", "1")
    assert (out["status"], out.get("approval_reason")) == ("needs_approval", "warn_endpoint")


def test_google_trends_categories_has_the_documented_path() -> None:
    """https://docs.dataforseo.com/v3/keywords_data/google_trends/categories/, read 2026-12-25."""
    path = "/v3/keywords_data/google_trends/categories"
    assert costs.estimate_cost(path) == (path, 0.0)
    assert costs.estimate_cost("kw_data_google_trends_categories") == (path, 0.0)
    assert costs.estimate_cost(path + "/live")[1] is None


def test_a_path_without_a_price_stops_and_names_no_price(tmp_path) -> None:
    approve_budget(tmp_path, mode="none")
    out = _run(tmp_path, "check", "/v3/new/api/live")
    assert out["status"] == "needs_approval" and out["approval_reason"] == "unknown_endpoint"
    assert "price is not known" in out["message"] and "Ask the user" in out["message"]
    assert "$" not in out["message"] and not [key for key in out if "cost" in key]


def test_the_blocked_answer_does_not_call_the_placeholder_a_price(tmp_path) -> None:
    (tmp_path / "dataforseo-costs.json").write_text(json.dumps({"daily_limit": 0.01}))
    out = _run(tmp_path, "check", "/v3/new/api/live")
    assert out["status"] == "blocked" and "price is not known" in out["message"]
    assert "this call: $" not in out["message"]
