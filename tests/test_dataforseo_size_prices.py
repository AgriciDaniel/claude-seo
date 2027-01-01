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
from gate_helpers import approve_budget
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
def answer(tmp_path, monkeypatch):
    """The guard's decision and the price in its question (or in its refusal, above the daily limit)."""
    monkeypatch.setenv("CLAUDE_SEO_CONFIG_DIR", str(tmp_path))

    def ask(tool: str, tool_input: dict) -> tuple[str, float]:
        decision, reason = guard.check_dataforseo(tool, tool_input)
        assert decision in ("ask", "block"), reason
        return decision, price_in(reason)

    return ask


@pytest.fixture
def shown(answer):
    return lambda form, path, *tasks, **options: answer(*request(form, path, *tasks, **options))[1]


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
def test_an_absurd_size_is_refused_and_not_an_error(answer, form, path, field):
    decision, price = answer(*request(form, path, {"keyword": "x", field: 10**400}))
    assert decision == "block" and price > 10


# ---------------------------------------------------------------- several tasks, in every way to write them

WAYS = ["2.x list", "2.x object", "2.x text", "2.x object text", "3.x list", "3.x object", "3.x text",
        "3.x object text", "3.x tasks"]


def several(way: str, path: str, *tasks: dict) -> tuple[str, dict]:
    """One call with these tasks: a list, or an object keyed by task id as in the vendor's Python examples."""
    form, _, shape = way.partition(" ")
    data = {str(i): task for i, task in enumerate(tasks)} if "object" in shape else list(tasks)
    data = json.dumps(data) if "text" in shape else {"tasks": data} if shape == "tasks" else data
    if form == "2.x":
        return "mcp__dataforseo__" + TOOL[path], {"tasks": data}
    return "mcp__dataforseo__api_request", {"method": "POST", "path": path, "data": data}


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("path,tasks,expected", [
    (YOUTUBE, [{"keyword": "x", "block_depth": 200}] * 2, 0.04),
    (YOUTUBE, [{"keyword": "x"}, {"keyword": "y", "block_depth": 200}], 0.04),  # each at the largest size
    (YOUTUBE, [{"keyword": "x", "block_depth": 200}], 0.02),
    (YOUTUBE, [{"keyword": "x"}] * 3, 0.006),
    (GOOGLE, [{"keyword": "x", "max_crawl_pages": 7}], 0.016),
    (GOOGLE, [{"keyword": "x", "depth": 100}] * 2, 0.044),
    (IDEAS, [{"keywords": ["a"], "limit": 1000}] * 2, 0.264),
    (IDEAS, [{"keywords": ["a"]}] * 2, 0.048),
])
def test_every_task_counts_with_its_size(answer, way, path, tasks, expected):
    decision, price = answer(*several(way, path, *tasks))
    assert decision == "ask" and price == pytest.approx(expected)


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("extra", [
    {"priority": 2}, {"keyword": "site:example.com x"}, {"people_also_ask_click_depth": 2}, {"expand_ai_overview": True},
], ids=repr)
def test_a_field_that_raises_the_price_asks_in_every_task(tmp_path, answer, way, extra):
    approve_budget(tmp_path)
    plain = {"keyword": "x"}
    assert guard.check_dataforseo(*several(way, GOOGLE, plain, plain)) == ("allow", "")
    decision, reason = guard.check_dataforseo(*several(way, GOOGLE, plain, {**plain, **extra}))
    assert decision == "ask" and "unpriced_option" in reason


def test_an_object_is_never_priced_below_the_same_tasks_as_a_list(answer):
    task = {"keyword": "x", "block_depth": 200}
    for data, expected in [
        ({"a": task, "b": task}, 0.04), ({"0": task, "1": task, "tag": "x"}, 0.04), ({"0": task, "tag": "x"}, 0.02),
        ({"targets": task, "pages": task, "tag": "x"}, 0.04), ([{"0": task, "1": task}], 0.04), ([task, {"0": task}], 0.04),
    ]:
        call = {"method": "POST", "path": YOUTUBE, "data": data}
        assert answer("mcp__dataforseo__api_request", call)[1] == pytest.approx(expected), data
    # The size may stand beside the tasks as well.
    call = {"tasks": [{"keyword": "x"}] * 2, "block_depth": 200}
    assert answer("mcp__dataforseo__" + TOOL[YOUTUBE], call)[1] == pytest.approx(0.04)


@pytest.mark.parametrize("path,field", [(p, f) for p, f in getattr(costs, "TASK_OBJECT_FIELDS", {"missing": ""}).items()])
def test_one_task_with_an_object_as_a_field_stays_one_task(answer, path, field):
    price = costs.COST_TABLE[path]
    task = {field: {"1": "example.com", "2": "example.org"}}
    rows = price["task"] + price.get("item", 0) * 10
    for data in ({**task, "limit": 10}, [{**task, "limit": 10}]):
        assert answer("mcp__dataforseo__api_request", {"path": path, "data": data})[1] == pytest.approx(rows, abs=0.00006)
    rows = price["task"] + price.get("item", 0) * 100
    assert answer("mcp__dataforseo__api_request", {"path": path, "data": task})[1] == pytest.approx(rows, abs=0.00006)


T = {"keyword": "x", "block_depth": 200}


def nested(way: str, path: str, data) -> tuple[str, dict]:
    """The same body in both call forms, as an object, as JSON text or under `tasks`."""
    form, _, shape = way.partition(" ")
    data = json.dumps(data) if shape == "text" else {"tasks": data} if shape == "tasks" else data
    if form == "2.x":
        return "mcp__dataforseo__" + TOOL[path], {"tasks": data}
    return "mcp__dataforseo__api_request", {"method": "POST", "path": path, "data": data}


NESTED_WAYS = ["2.x", "2.x text", "3.x", "3.x text", "3.x tasks"]


@pytest.mark.parametrize("way", NESTED_WAYS)
@pytest.mark.parametrize("data,tasks", [
    ({"0": [T, T], "1": [T]}, 3),
    ({"0": [T], "tag": "x"}, 1),
    ([[T, T], [T]], 3),
    ([[[T, T], [T]], [[T]]], 4),
    ({"a": {"b": {"c": T, "d": T}}, "e": {"f": [T]}}, 3),
    ({"a": [{"b": [T, T]}]}, 2),
    ([T, [T, T], {"0": T, "1": [T, T]}], 6),
    ({"0": T, "1": [T, T], "tag": "x"}, 3),
    ([[T, None], T], 3),
    ([[], T], 2),
    ([json.dumps([T, T]), T], 3),
    ([{"keyword": "x"}, [{"keyword": "x"}, [T]]], 3),  # each at the largest size
], ids=repr)
def test_tasks_inside_lists_and_objects_all_count(answer, way, data, tasks):
    assert answer(*nested(way, YOUTUBE, data))[1] == pytest.approx(0.02 * tasks)


@pytest.mark.parametrize("way", NESTED_WAYS)
@pytest.mark.parametrize("extra", [{"priority": 2}, {"keyword": "site:example.com x"}], ids=repr)
def test_a_field_that_raises_the_price_is_found_in_a_nested_task(tmp_path, answer, way, extra):
    approve_budget(tmp_path)
    plain = {"keyword": "x"}
    assert guard.check_dataforseo(*nested(way, GOOGLE, {"0": [plain, plain]})) == ("allow", "")
    decision, reason = guard.check_dataforseo(*nested(way, GOOGLE, {"0": [plain, {**plain, **extra}]}))
    assert decision == "ask" and "unpriced_option" in reason


def _wrapped(kind: str, levels: int):
    data = [T, T]
    for level in range(levels):
        data = [data] if kind == "lists" or (kind == "mixed" and level % 2) else {"0": data}
    return data


@pytest.mark.parametrize("way", NESTED_WAYS)
@pytest.mark.parametrize("kind", ["lists", "objects", "mixed"])
def test_a_body_nested_too_deep_is_refused(answer, tmp_path, way, kind):
    # The list of tasks and the tasks themselves are two levels.
    most = guard._MAX_TASK_NESTING - 2
    assert answer(*nested(way, YOUTUBE, _wrapped(kind, most)))[1] == pytest.approx(0.04)
    approve_budget(tmp_path)
    for levels in (most + 1, 200, *([50_000] if "text" in way and kind == "lists" else [])):
        tool, tool_input = nested(way, YOUTUBE, _wrapped(kind, levels) if levels < 1000 else [])
        if levels >= 1000:
            tool_input["tasks" if way.startswith("2.x") else "data"] = "[" * levels + "]" * levels
        decision, reason = guard.check_dataforseo(tool, tool_input)
        assert decision == "block" and "levels" in reason, levels


def test_a_body_that_holds_itself_is_refused(answer):
    keyed: dict = {"keyword": "x"}
    keyed["0"] = keyed["1"] = keyed
    listed: list = [T]
    listed += [listed, listed]
    for data in (keyed, listed, {"filters": listed}):
        for call in (("mcp__dataforseo__api_request", {"path": YOUTUBE, "data": data}),
                     ("mcp__dataforseo__" + TOOL[YOUTUBE], {"tasks": data})):
            decision, reason = guard.check_dataforseo(*call)
            assert decision == "block" and "levels" in reason


def test_the_spend_log_takes_a_body_nested_too_deep(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_SEO_CONFIG_DIR", str(tmp_path))
    call = nested("3.x", YOUTUBE, _wrapped("lists", 200))
    assert guard._log_dataforseo_post_tool(*call, {"content": []}) == 0


# What a normal single task holds in the vendor's docs, read 2026-12-24 at https://docs.dataforseo.com/v3 + path.
MENTIONS = "/v3/ai_optimization/llm_mentions/"
ENTITIES = [{"domain": "example.com", "search_scope": ["sources"]}, {"keyword": "x"}]
CHAIN = {"user_prompt": "x", "message_chain": [{"role": "user", "message": "x"}, {"role": "ai", "message": "y"}]}
FILTERS = {"filters": [[["a", ">", 1], "and", ["b", "<", 2]], "or", ["c", "=", 3]], "order_by": ["a,desc"]}
ONE_TASK = [
    *((MENTIONS + name + "/live", {"target": ENTITIES}) for name in
      ("search", "top_domains", "top_pages", "aggregated_metrics", "search_mentions", "target_metrics",
       "target_metrics_lite", "top_mentioned_domains", "top_mentioned_domains_lite", "top_mentioned_pages",
       "top_mentioned_pages_lite", "top_mentioned_brands", "top_mentioned_brands_lite",
       "top_mentioned_brand_categories", "top_mentioned_brand_categories_lite", "historical",
       "timeseries_delta", "timeseries_new_lost")),
    (MENTIONS + "multi_target_metrics/live",
     {"targets": [{"key": "a", "target": ENTITIES}, {"key": "b", "target": ENTITIES}]}),
    (MENTIONS + "cross_aggregated_metrics/live",
     {"targets": [{"aggregation_key": "a", "target": ENTITIES}, {"aggregation_key": "b", "target": ENTITIES}]}),
    *((f"/v3/ai_optimization/{model}/llm_responses/live", CHAIN) for model in
      ("chat_gpt", "claude", "gemini", "perplexity")),
    (IDEAS, FILTERS),
    ("/v3/backlinks/backlinks/live", {"custom_mode": {"field": "domain_from", "value": 100}, **FILTERS}),
]


@pytest.mark.parametrize("path,task", ONE_TASK, ids=[path for path, _ in ONE_TASK])
def test_one_normal_task_with_lists_in_it_stays_one_task(answer, path, task):
    price = costs.COST_TABLE[path]
    one = price["task"] + price.get("item", 0) * 100
    for data, tasks in ((task, 1), ([task], 1), ([task, task], 2), ({"0": [task], "1": task}, 2)):
        shown = answer("mcp__dataforseo__api_request", {"path": path, "data": data})[1]
        assert shown == pytest.approx(one * tasks, abs=0.0001), data
    assert answer("mcp__dataforseo__" + path, task)[1] == pytest.approx(one, abs=0.0001)


def _tasks_before(data, object_field=None, _list_field=None):
    """The task reader of fe15af5, which did not look into lists inside an object or a list."""
    around = []
    if isinstance(data, str):
        data = json.loads(data)
    if isinstance(data, dict) and data.get("tasks") and isinstance(data["tasks"], (list, dict, str)):
        around, data = [data], data["tasks"]
        if isinstance(data, str):
            data = json.loads(data)
    count, read = 0, []
    for task in data if isinstance(data, list) else [data]:
        task = task if isinstance(task, dict) else {}
        inner = {key: value for key, value in task.items() if isinstance(value, dict)}
        read.append(task)
        if not inner or (set(inner) == {object_field} and len(task) > 1):
            count += 1
        else:
            count += len(inner)
            read += inner.values()
    return max(1, count), around + (read or [{}])


def test_no_answer_is_lower_than_before(monkeypatch):
    new_reader = guard._dataforseo_tasks

    def priced(reader, path, data):
        monkeypatch.setattr(guard, "_dataforseo_tasks", reader)
        endpoint, count, items, raises = guard._price_dataforseo_request(costs, "api_request", {"path": path, "data": data})
        return costs.estimate_cost(endpoint, count=count, items=items)[1] or 0, raises

    for path in costs.COST_TABLE:
        field = costs.TASK_OBJECT_FIELDS.get(path, "targets")
        for size in ({}, {"depth": 100}, {"limit": 10}, {"limit": 1000}, {"priority": 2}):
            t = {"keyword": "x", **size}
            f = {**t, field: {"1": "a.com", "2": "b.com"}}
            same = [t, f, [t], [f], [t, t], [t, None], {"0": t}, {"0": t, "1": f}, {"tasks": [t, t]}, [{"0": t}, t],
                    {field: t}, {field: t, "0": t}, [], None, {**t, **FILTERS}]
            for data in (*same, *(json.dumps(d) for d in same if d is not None)):
                assert priced(new_reader, path, data) == priced(_tasks_before, path, data), (path, data)
            for data in ({"0": [t, t], "1": [f]}, [[t, f], [t]], [t, [t, {"0": t}]], {field: [t, t], **size},
                         {field: {"0": t, "1": t}, **size}, {**t, "target": ENTITIES}, {"0": {"a": t, "b": t}}):
                new, old = priced(new_reader, path, data), priced(_tasks_before, path, data)
                assert new[0] >= old[0] and new[1] >= old[1], (path, data)


def test_unreadable_task_text_does_not_stop_the_guard(answer):
    assert answer("mcp__dataforseo__" + TOOL[YOUTUBE], {"tasks": "[", "block_depth": 200})[1] == pytest.approx(0.02)
    decision, reason = guard.check_dataforseo("mcp__dataforseo__api_request", {"path": YOUTUBE, "data": "["})
    assert decision == "ask" and "unknown_endpoint" in reason


# ---------------------------------------------------------------- no size given: the vendor's default

# The default `depth` (`block_depth` on YouTube organic) of every path billed per block, read
# 2026-12-24 at https://docs.dataforseo.com/v3 + path.
DEFAULT_DEPTH = {
    "/v3/serp/google/organic/live/advanced": 10, "/v3/serp/google/organic/live/regular": 10,
    "/v3/serp/google/images/live/advanced": 100, "/v3/serp/google/maps/live/advanced": 100,
    "/v3/serp/youtube/organic/live/advanced": 20, "/v3/serp/youtube/video_comments/live/advanced": 20,
    "/v3/business_data/google/my_business_updates/task_post": 10, "/v3/business_data/google/reviews/task_post": 10,
    "/v3/business_data/google/extended_reviews/task_post": 20, "/v3/business_data/google/questions_and_answers/live": 20,
    "/v3/business_data/tripadvisor/reviews/task_post": 10, "/v3/business_data/trustpilot/reviews/task_post": 20,
    "/v3/merchant/google/products/task_post": 40, "/v3/merchant/google/sellers/task_post": 10,
    "/v3/merchant/amazon/products/task_post": 100,
}


def test_a_request_without_a_size_is_priced_at_the_documented_default(answer):
    assert set(DEFAULT_DEPTH) == set(BLOCK_PATHS), "read the default depth of the new path"
    for path, depth in DEFAULT_DEPTH.items():
        bare, stated = (answer("mcp__dataforseo__api_request", {"path": path, "data": [{"keyword": "x", **size}]})[1]
                        for size in ({}, {"depth": depth}))
        assert bare == stated >= costs.COST_TABLE[path]["task"] * depth / costs.COST_TABLE[path]["block"] - 0.00005, path


# ---------------------------------------------------------------- the command for people without the hook


@pytest.mark.parametrize("command", ["check", "estimate"])
@pytest.mark.parametrize("path", [*ROW_PATHS, YOUTUBE, GOOGLE])
def test_the_command_shows_the_price_of_the_guard(answer, tmp_path, capsys, monkeypatch, command, path):
    for flags, options in (([], {}), (["--no-ai-mode"], {"noAiMode": True}),
                           (["--no-ai-mode", "--items", "10"], {"noAiMode": True, "data": [{"limit": 10}]})):
        monkeypatch.setattr("sys.argv", ["dataforseo_costs.py", command, path, *flags])
        module = _load("dataforseo_costs_command", ROOT / "scripts" / "dataforseo_costs.py")
        module.main()
        found = json.loads(capsys.readouterr().out)["total_cost_usd"]
        guarded = answer("mcp__dataforseo__api_request", {"path": path, "data": [{}], **options})[1]
        assert found == pytest.approx(guarded), flags


def test_the_command_help_names_every_size_field(capsys, monkeypatch):
    for command in ("check", "estimate"):
        monkeypatch.setattr("sys.argv", ["dataforseo_costs.py", command, "--help"])
        with pytest.raises(SystemExit):
            costs.main()
        text = capsys.readouterr().out
        for word in ("limit", " depth", "block_depth", "max_crawl_pages", "keywords", "noAiMode"):
            assert word in text, (command, word)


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


def test_without_a_spend_log_an_unknown_path_shows_no_price(tmp_path, monkeypatch):
    monkeypatch.setattr(costs, "CONFIG_FILE", tmp_path / "none.json")
    out = guard._fallback_check_without_lock(costs, "/v3/new/api/live")
    assert out["status"] == "needs_approval" and "price is not known" in out["message"]
    assert not [key for key in out if "cost" in key]
    monkeypatch.setitem(costs.DEFAULT_CONFIG, "daily_limit", 0.01)
    out = guard._fallback_check_without_lock(costs, "/v3/new/api/live")
    assert out["status"] == "blocked" and "price is not known" in out["message"]
