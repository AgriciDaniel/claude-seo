"""The price shown before the yes covers every request field that makes a call bigger.

Three fields were not read, so the price was too low: `block_depth` (YouTube results),
`max_crawl_pages` (result pages) and `noAiMode` without `limit` (full default row count).
Defaults, maximums and billing units: the vendor's docs pages, read 2026-12-24, one per path
under https://docs.dataforseo.com/v3/ (URLs in data/facts.json). No paid call was made.
"""

from __future__ import annotations

import importlib.util
import json
import math
import re
from pathlib import Path

import pytest
from test_paid_call_guard import guard as run_guard

ROOT = Path(__file__).resolve().parents[1]
YOUTUBE = "/v3/serp/youtube/organic/live/advanced"
GOOGLE = "/v3/serp/google/organic/live/advanced"
IDEAS = "/v3/dataforseo_labs/google/keyword_ideas/live"
TOP = "/v3/dataforseo_labs/google/top_searches/live"
TOOL = {
    YOUTUBE: "serp_youtube_organic_live_advanced", GOOGLE: "serp_organic_live_advanced",
    IDEAS: "dataforseo_labs_google_keyword_ideas", TOP: "dataforseo_labs_google_top_searches",
}
FORMS = ["2.x", "3.x", "3.x text"]
# Present but not a usable size. None of them may lower the price or stop the guard with an error.
ODD = ["200", "many", -1, 0, True, False, 20.5, [200], {"n": 200}, float("inf")]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guard = _load("pretool_guard_sizes", ROOT / "hooks" / "pretool-guard.py")
costs = _load("dataforseo_costs_sizes", ROOT / "scripts" / "dataforseo_costs.py")
BLOCK_PATHS = [path for path, price in costs.COST_TABLE.items() if "block" in price]
ROW_PATHS = [path for path, price in costs.COST_TABLE.items() if price.get("item")]


def request(form: str, path: str, *tasks: dict, **options) -> tuple[str, dict]:
    if form == "2.x":
        (task,) = tasks
        return "mcp__dataforseo__" + TOOL[path], {**task, **options}
    data = json.dumps(tasks) if form == "3.x text" else list(tasks)
    return "mcp__dataforseo__api_request", {"method": "POST", "path": path, "data": data, **options}


def price_in(reason: str) -> float:
    return float(re.search(r"(?:estimated cost: ~|this call: )\$(\d+\.\d+)", reason)[1])


@pytest.fixture
def shown(tmp_path, monkeypatch):
    """The price in the guard's question (or in its refusal, above the daily limit)."""
    monkeypatch.setenv("CLAUDE_SEO_CONFIG_DIR", str(tmp_path))

    def price(form: str, path: str, *tasks: dict, **options) -> float:
        decision, reason = guard.check_dataforseo(*request(form, path, *tasks, **options))
        assert decision in ("ask", "block"), reason
        return price_in(reason)

    return price


# ---------------------------------------------------------------- block_depth


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("size,expected", [
    (None, 0.002), (1, 0.002), (20, 0.002), (21, 0.004), (200, 0.02), (201, 0.022), (700, 0.07), (701, 0.072),
])
def test_block_depth_is_priced_per_started_20(shown, form, size, expected):
    assert shown(form, YOUTUBE, {"keyword": "x", "block_depth": size}) == pytest.approx(expected)


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("odd", ODD, ids=repr)
def test_an_odd_block_depth_is_priced_at_the_maximum(shown, form, odd):
    assert shown(form, YOUTUBE, {"keyword": "x", "block_depth": odd}) == pytest.approx(0.07)


@pytest.mark.parametrize("form", FORMS)
def test_the_larger_of_depth_and_block_depth_counts(shown, form):
    assert shown(form, YOUTUBE, {"depth": 20, "block_depth": 200}) == pytest.approx(0.02)
    assert shown(form, YOUTUBE, {"depth": 200, "block_depth": 20}) == pytest.approx(0.02)


# ---------------------------------------------------------------- max_crawl_pages


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("pages,expected", [
    # One page more than crawled: the check for poisoned results.
    (None, 0.004), (1, 0.004), (2, 0.006), (7, 0.016), (8, 0.018), (100, 0.202), (101, 0.204),
])
def test_each_crawled_google_page_is_priced(shown, form, pages, expected):
    assert shown(form, GOOGLE, {"keyword": "x", "max_crawl_pages": pages}) == pytest.approx(expected)
    assert shown(form, GOOGLE, {"keyword": "x", "depth": 10, "max_crawl_pages": pages}) == pytest.approx(expected)


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("odd", ODD, ids=repr)
def test_an_odd_max_crawl_pages_is_priced_at_the_maximum(shown, form, odd):
    assert shown(form, GOOGLE, {"keyword": "x", "max_crawl_pages": odd}) == pytest.approx(0.202)


@pytest.mark.parametrize("form", FORMS)
def test_a_page_limit_never_lowers_the_price_of_depth(shown, form):
    assert shown(form, GOOGLE, {"keyword": "x", "depth": 100, "max_crawl_pages": 1}) == pytest.approx(0.022)
    assert shown(form, GOOGLE, {"keyword": "x", "depth": 100, "max_crawl_pages": 7}) == pytest.approx(0.022)


# ---------------------------------------------------------------- noAiMode without limit


def labs(rows: int) -> float:
    return round(0.012 + 0.00012 * rows, 4)


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("path,default", [(IDEAS, 700), (TOP, 1000)])
def test_the_full_answer_without_limit_is_priced_at_its_documented_default(shown, form, path, default):
    task = {"keywords": ["a"]}
    assert shown(form, path, task, noAiMode=True) == pytest.approx(labs(default))
    assert shown(form, path, {**task, "limit": None}, noAiMode=True) == pytest.approx(labs(default))
    # A stated limit still counts as before; so does the short answer (default 10, priced as 100).
    for limit in (10, 200, 700, 1000, 1001):
        assert shown(form, path, {**task, "limit": limit}, noAiMode=True) == pytest.approx(labs(limit))
    for limit in ODD:
        assert shown(form, path, {**task, "limit": limit}, noAiMode=True) == pytest.approx(labs(1000))
    for short in ({}, {"noAiMode": False}, {"noAiMode": None}):
        assert shown(form, path, task, **short) == pytest.approx(labs(100))


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("odd", ["true", "false", "", 0, 1, [], {}], ids=repr)
def test_an_odd_no_ai_mode_is_priced_as_the_full_answer(shown, form, odd):
    assert shown(form, IDEAS, {"keywords": ["a"]}, noAiMode=odd) == pytest.approx(labs(700))


def test_one_task_without_limit_is_not_priced_at_the_limit_of_another(shown):
    tasks = ({"keywords": ["a"], "limit": 10}, {"keywords": ["b"]})
    assert shown("3.x", IDEAS, *tasks) == pytest.approx(2 * labs(100))
    assert shown("3.x", IDEAS, *tasks, noAiMode=True) == pytest.approx(2 * labs(700))


@pytest.mark.parametrize("data", [None, [], {}, [None], "[]"], ids=repr)
def test_the_full_answer_without_a_readable_task_keeps_the_default(shown, tmp_path, data):
    call = {"method": "POST", "path": TOP, "data": data, "noAiMode": True}
    _, reason = guard.check_dataforseo("mcp__dataforseo__api_request", call)
    assert price_in(reason) == pytest.approx(labs(1000))


# ---------------------------------------------------------------- every family of the price table


@pytest.mark.parametrize("path", BLOCK_PATHS)
@pytest.mark.parametrize("field", ["depth", "block_depth", "max_crawl_pages"])
def test_the_price_is_never_below_the_blocks_the_request_can_return(shown, path, field):
    price = costs.COST_TABLE[path]
    for size in (1, 7, 20, 100, 200, 700):
        blocks = size if field == "max_crawl_pages" else math.ceil(size / price["block"])
        found = shown("3.x", path, {"keyword": "x", field: size})
        assert found >= price["task"] * blocks - 0.00005, (size, found)  # the price is shown with 4 decimals


@pytest.mark.parametrize("path", ROW_PATHS)
def test_the_price_is_never_below_the_rows_the_request_can_return(shown, path):
    price = costs.COST_TABLE[path]
    default = {IDEAS: 700, TOP: 1000}.get(path, 100)
    for options, rows in (({}, 10), ({"noAiMode": True}, default)):
        assert shown("3.x", path, {}, **options) >= price["task"] + price["item"] * rows - 0.00005
        assert shown("3.x", path, {"limit": 1000}, **options) >= price["task"] + price["item"] * 1000 - 0.00005


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("path,field", [
    (YOUTUBE, "block_depth"), (GOOGLE, "max_crawl_pages"), (GOOGLE, "depth"), (IDEAS, "limit"),
])
def test_an_absurd_size_is_refused_and_not_an_error(shown, form, path, field):
    assert shown(form, path, {"keyword": "x", field: 10**400}) > 10


# ---------------------------------------------------------------- the hook as it runs


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("path,task,options,expected", [
    (YOUTUBE, {"block_depth": 200}, {}, "$0.0200"), (YOUTUBE, {"block_depth": 700}, {}, "$0.0700"),
    (GOOGLE, {"max_crawl_pages": 7}, {}, "$0.0160"), (IDEAS, {}, {"noAiMode": True}, "$0.0960"),
])
def test_the_running_hook_shows_the_price(tmp_path, form, path, task, options, expected):
    decision, reason = run_guard(*request(form, path, task, **options), tmp_path)
    assert decision == "ask" and expected in reason


def test_the_spend_log_books_the_same_price(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_SEO_CONFIG_DIR", str(tmp_path))
    for form in ("2.x", "3.x"):
        guard._log_dataforseo_post_tool(*request(form, YOUTUBE, {"block_depth": 200}), {})
    entries = json.loads((tmp_path / "dataforseo-ledger.json").read_text("utf-8"))["entries"]
    assert [(entry["endpoint"], entry["cost"]) for entry in entries] == [(YOUTUBE, 0.02)] * 2
