"""Paid MCP calls: the approved DataForSEO budget, api_request, Firecrawl, Nano Banana.

An MCP tool cannot carry an approval ticket. So a person approves a budget for
DataForSEO, and every other paid call asks, or is blocked where nobody answers.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest
from gate_helpers import approve_budget, costs_module, plan_of, ticket

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "hooks" / "pretool-guard.py"
RUNNER = ROOT / "hooks" / "run-python-hook.js"
COSTS = ROOT / "scripts" / "dataforseo_costs.py"
CHEAP = "mcp__dataforseo__serp_organic_live_advanced"


def guard(tool: str, tool_input: dict, config: Path, *, node: bool = False, env: dict | None = None, **event):
    command = [sys.executable, str(GUARD)]
    full = {**os.environ, "CLAUDE_SEO_CONFIG_DIR": str(config),
            "CLAUDE_SEO_PYTHON": os.environ["CLAUDE_SEO_TEST_HOOK_PYTHON"], **(env or {})}
    if node:
        if not shutil.which("node"):
            pytest.skip("node not installed")
        command = [shutil.which("node"), str(RUNNER), str(GUARD)]
    body = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input, **event}
    proc = subprocess.run(
        [*command, "--fail-closed"], input=json.dumps(body), env=full, capture_output=True, text=True, timeout=30
    )
    if proc.returncode == 2:
        return "block", proc.stderr
    assert proc.returncode == 0, proc.stderr
    if not proc.stdout:
        return "allow", ""
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    return out["permissionDecision"], out["permissionDecisionReason"]


def costs(config: Path, *argv: str, approval: str | None = None):
    env = {**os.environ, "CLAUDE_SEO_CONFIG_DIR": str(config)}
    if approval:
        env["APPROVAL_TICKET"] = approval
    return subprocess.run([sys.executable, str(COSTS), *argv], env=env, capture_output=True, text=True, timeout=30)


def saved(config: Path) -> dict:
    return json.loads((config / "dataforseo-costs.json").read_text("utf-8"))


# ---------------------------------------------------------------- the budget


def test_without_an_approved_budget_every_paid_call_asks_and_says_how_to_approve(tmp_path):
    decision, reason = guard(CHEAP, {"keyword": "x"}, tmp_path)
    assert decision == "ask"
    assert "budget_not_approved" in reason
    assert "their own terminal window" in reason and f"{shlex.quote(str(COSTS))} config --mode threshold" in reason
    # Free lookups never ask.
    assert guard("mcp__dataforseo__serp_locations", {}, tmp_path)[0] == "allow"


def test_a_config_from_an_older_version_still_limits_but_does_not_approve(tmp_path):
    (tmp_path / "dataforseo-costs.json").write_text(json.dumps({"mode": "none", "threshold": 5, "daily_limit": 0.01}))
    assert guard(CHEAP, {}, tmp_path)[0] == "ask"
    assert guard(CHEAP, {"depth": 100}, tmp_path)[0] == "block"


def test_an_approved_budget_keeps_the_old_rules(tmp_path):
    approve_budget(tmp_path, threshold=0.05, daily_limit=0.5)
    assert guard(CHEAP, {}, tmp_path)[0] == "allow"
    decision, reason = guard("mcp__dataforseo__kw_data_google_ads_search_volume", {"keywords": ["a"]}, tmp_path)
    assert decision == "ask" and "above_threshold" in reason
    (tmp_path / "dataforseo-ledger.json").write_text(json.dumps(
        {"entries": [{"timestamp": datetime.now().isoformat(), "endpoint": "x", "cost": 0.499}]}))
    assert guard(CHEAP, {}, tmp_path)[0] == "block"


@pytest.mark.parametrize("change", [
    {"daily_limit": 500.0}, {"threshold": 50.0}, {"mode": "none"}, {"warn_endpoints": []},
    {"approval": {"day": "2026-12-22", "seal": "0" * 64}}, {"approval": True}, {"approval": {"day": "2026-12-22"}},
])
def test_editing_the_saved_budget_voids_the_approval(tmp_path, change):
    approve_budget(tmp_path)
    assert guard(CHEAP, {}, tmp_path)[0] == "allow"
    (tmp_path / "dataforseo-costs.json").write_text(json.dumps({**saved(tmp_path), **change}))
    assert guard(CHEAP, {}, tmp_path)[0] == "ask"


def test_an_approval_does_not_move_to_another_config_folder(tmp_path):
    approve_budget(tmp_path / "a")
    (tmp_path / "b").mkdir()
    shutil.copy(tmp_path / "a" / "dataforseo-costs.json", tmp_path / "b")
    assert guard(CHEAP, {}, tmp_path / "b")[0] == "ask"


@pytest.mark.parametrize("node", [False, True])
@pytest.mark.parametrize("quiet", [
    {"permission_mode": "bypassPermissions"}, {"permission_mode": "dontAsk"}, {"env": {"CLAUDE_CODE_SESSION_ATTENDED": "0"}},
])
@pytest.mark.parametrize("tool,data", [
    (CHEAP, {}), ("mcp__dataforseo__backlinks_backlinks", {"target": "a.example"}),
    ("mcp__firecrawl-mcp__firecrawl_scrape", {"url": "https://a.example"}),
    ("mcp__nanobanana-mcp__gemini_generate_image", {"prompt": "x"}),
])
def test_a_call_that_would_ask_is_blocked_where_nobody_answers(tmp_path, node, quiet, tool, data):
    decision, reason = guard(tool, data, tmp_path, node=node, **quiet)
    assert decision == "block"
    assert "nobody can approve" in reason
    if tool == CHEAP:
        assert "their own terminal window" in reason and "config --mode" in reason


@pytest.mark.parametrize("quiet", ["bypassPermissions", "dontAsk"])
def test_an_approved_budget_works_without_prompts(tmp_path, quiet):
    approve_budget(tmp_path)
    assert guard(CHEAP, {}, tmp_path, permission_mode=quiet)[0] == "allow"


# ---------------------------------------------------------------- config command


def test_config_makes_a_plan_and_saves_nothing_until_approved(tmp_path):
    args = ("config", "--mode", "threshold", "--threshold", "0.50", "--daily-limit", "25")
    first = costs(tmp_path, *args)
    assert first.returncode == 3
    plan = plan_of(first.stdout)
    assert plan["plan"]["max_cost_usd"] == "25.00"
    text = " ".join(plan["plan"]["details"])
    assert "per day" in text and "threshold $0.50" in text
    assert not (tmp_path / "dataforseo-costs.json").exists()

    # No approval, a forged one, and approval of another request are all refused.
    assert costs(tmp_path, *args, "--plan", plan["plan_id"]).returncode == 3
    assert costs(tmp_path, *args, "--plan", plan["plan_id"], approval="1999999999.aa." + "0" * 64).returncode == 3
    more = costs(tmp_path, *args[:-1], "250", "--plan", plan["plan_id"], approval=ticket(plan["plan_id"]))
    assert more.returncode == 4 and "differs" in more.stdout
    assert not (tmp_path / "dataforseo-costs.json").exists()

    done = costs(tmp_path, *args, "--plan", plan["plan_id"], approval=ticket(plan["plan_id"]))
    assert done.returncode == 0, done.stdout
    assert json.loads(done.stdout)["config"]["budget_approved"] is True
    assert "seal" not in done.stdout
    assert saved(tmp_path)["daily_limit"] == 25.0
    assert guard(CHEAP, {}, tmp_path)[0] == "allow"
    again = costs(tmp_path, *args, "--plan", plan["plan_id"], approval=ticket(plan["plan_id"]))
    assert again.returncode == 4


@pytest.mark.parametrize("looser", [("--mode", "none"), ("--threshold", "0.51"), ("--daily-limit", "10.01"),
                                    ("--daily-limit", "5", "--threshold", "9")])
def test_a_looser_budget_needs_a_new_approval(tmp_path, looser):
    approve_budget(tmp_path)
    before = saved(tmp_path)
    assert costs(tmp_path, "config", *looser).returncode == 3
    assert saved(tmp_path) == before


def test_a_stricter_budget_is_saved_at_once_and_stays_approved(tmp_path):
    approve_budget(tmp_path)
    out = costs(tmp_path, "config", "--mode", "always", "--daily-limit", "2")
    assert out.returncode == 0, out.stdout
    assert json.loads(out.stdout)["config"]["budget_approved"] is True
    assert (saved(tmp_path)["mode"], saved(tmp_path)["daily_limit"]) == ("always", 2.0)
    assert guard(CHEAP, {}, tmp_path)[0] == "ask"  # mode always


def test_a_stricter_budget_that_nobody_approved_limits_but_does_not_approve(tmp_path):
    out = costs(tmp_path, "config", "--daily-limit", "2")
    assert out.returncode == 0
    body = json.loads(out.stdout)
    assert body["config"]["budget_approved"] is False and "Run the same command again" in body["message"]
    assert guard(CHEAP, {}, tmp_path)[0] == "ask"
    # The same command again asks for approval of that value.
    assert plan_of(costs(tmp_path, "config", "--daily-limit", "2").stdout)["plan"]["max_cost_usd"] == "2.00"


def test_reset_needs_approval_for_exactly_the_records_it_deletes(tmp_path):
    costs(tmp_path, "log", "serp_organic_live_advanced", "0.25")
    ledger = tmp_path / "dataforseo-ledger.json"
    before = ledger.read_text()
    first = costs(tmp_path, "reset")
    assert first.returncode == 3 and ledger.read_text() == before
    plan_id = plan_of(first.stdout)["plan_id"]
    assert costs(tmp_path, "reset", "--confirm").returncode == 2  # the old flag is gone
    assert ledger.read_text() == before

    costs(tmp_path, "log", "serp_organic_live_advanced", "0.10")
    assert costs(tmp_path, "reset", "--plan", plan_id, approval=ticket(plan_id)).returncode == 4
    assert len(json.loads(ledger.read_text())["entries"]) == 2

    plan_id = plan_of(costs(tmp_path, "reset").stdout)["plan_id"]
    done = costs(tmp_path, "reset", "--plan", plan_id, approval=ticket(plan_id))
    assert done.returncode == 0 and json.loads(done.stdout)["entries_removed"] == 2


# ---------------------------------------------------------------- api_request (#319)

LABS = "/v3/dataforseo_labs/google/ranked_keywords/live"


@pytest.mark.parametrize("where", [
    {"path": LABS}, {"path": LABS + "/"}, {"path": LABS + ".ai"}, {"path": LABS.lstrip("/")},
    {"url": "https://api.dataforseo.com" + LABS}, {"url": "https://api.dataforseo.com" + LABS, "path": LABS + ".ai"},
])
@pytest.mark.parametrize("tool", ["mcp__dataforseo__api_request", "dataforseo-api_request"])
def test_api_request_is_priced_by_its_path(tmp_path, tool, where):
    approve_budget(tmp_path, threshold=0.1)
    data = [{"target": "a.example", "limit": 1000}]  # 0.012 + 1000 * 0.00012 = 0.132
    decision, reason = guard(tool, {"method": "POST", **where, "data": data}, tmp_path)
    assert decision == "ask" and LABS in reason and "$0.1320" in reason and "above_threshold" in reason
    small = [{"target": "a.example", "limit": 10}]
    assert guard(tool, {"method": "POST", **where, "data": small}, tmp_path)[0] == "allow"
    assert guard(tool, {"method": "POST", **where, "data": json.dumps(small)}, tmp_path)[0] == "allow"


@pytest.mark.parametrize("where", [
    {}, {"path": None}, {"path": 5}, {"path": ""}, {"path": "serp_locations"}, {"path": "/v3/new/api/live"},
    {"path": "/v3/serp/google/locations?x=1"}, {"path": "/v3/serp/google/locations/../organic/live/advanced"},
    {"url": "https://api.dataforseo.com" + LABS, "path": "/v3/x"},
])
def test_api_request_with_an_unknown_path_asks_even_inside_the_budget(tmp_path, where):
    approve_budget(tmp_path, mode="none")
    decision, reason = guard("mcp__dataforseo__api_request", {"method": "POST", **where, "data": []}, tmp_path)
    assert decision == "ask" and "unknown_endpoint" in reason
    # No price is known, so none is shown: up to 3.0.1 the prompt said "~$0.0500".
    assert "unknown cost" in reason and "price is not known" in reason and "$" not in reason


@pytest.mark.parametrize("where", [
    {"url": "https://api.dataforseo.com.evil.example" + LABS}, {"url": "https://evil.example" + LABS, "path": LABS},
])
def test_api_request_to_another_host_is_blocked_inside_the_budget(tmp_path, where):
    """Up to the second repair these two asked, as DataForSEO calls without a price."""
    approve_budget(tmp_path, mode="none")
    decision, reason = guard("mcp__dataforseo__api_request", {"method": "POST", **where, "data": []}, tmp_path)
    assert decision == "block" and "not a call to DataForSEO" in reason and "evil.example" in reason


SEARCH_MENTIONS = "/v3/ai_optimization/llm_mentions/search_mentions/live"
API = "api.dataforseo.com"


@pytest.mark.parametrize("url", [
    f"https://{API.upper()}", f"HTTPS://{API}", f"https://{API}:443", f"https://{API}.", f"https://user:pw@{API}",
    f"HTTPS://user:pw@{API.upper()}.:443",
])
def test_every_spelling_of_the_api_host_is_blocked_over_the_limit_and_logged_at_its_price(tmp_path, url):
    approve_budget(tmp_path, mode="none", daily_limit=1.0)
    call = {"method": "POST", "url": url + SEARCH_MENTIONS, "data": [{"target": [{"keyword": "a"}], "limit": 1000}]}
    decision, reason = guard("mcp__dataforseo__api_request", call, tmp_path)
    assert decision == "block" and "$1.10" in reason and "pw" not in reason
    body = {"hook_event_name": "PostToolUse", "tool_name": "mcp__dataforseo__api_request", "tool_input": call,
            "tool_response": {"content": [{"type": "text", "text": "ok"}]}}
    done = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(body), capture_output=True, text=True, timeout=30,
                          env={**os.environ, "CLAUDE_SEO_CONFIG_DIR": str(tmp_path)})
    assert done.returncode == 0, done.stderr
    entry = json.loads((tmp_path / "dataforseo-ledger.json").read_text("utf-8"))["entries"][-1]
    assert (entry["endpoint"], entry["cost"]) == (SEARCH_MENTIONS, pytest.approx(1.10))


@pytest.mark.parametrize("saved_list", [[], ["backlinks_backlinks", LABS]])
@pytest.mark.parametrize("mode", ["always", "threshold", "none"])
def test_a_saved_ask_list_adds_to_the_built_in_one_and_never_removes_from_it(tmp_path, mode, saved_list):
    """A configuration saved by an older version lacks the entries that came later."""
    approve_budget(tmp_path, mode=mode, threshold=50.0, warn_endpoints=saved_list)
    module = costs_module(tmp_path)
    assert len(module.WARN_ENDPOINTS) >= 12
    for endpoint in sorted(module.WARN_ENDPOINTS):
        out = module.check_call(endpoint)
        assert out["status"] == "needs_approval", endpoint
        assert out["approval_reason"] in ("warn_endpoint", "unverified_price"), endpoint
        assert out["budget_approved"], "the approval of the older version stays valid"
    assert module.check_call(LABS)["status"] == ("needs_approval" if LABS in saved_list or mode == "always" else "approved")
    shown = json.loads(costs(tmp_path, "config").stdout)["config"]["warn_endpoints"]
    assert set(shown) == module.WARN_ENDPOINTS | {module.canonical_endpoint(e) for e in saved_list}


@pytest.mark.parametrize("endpoint", [
    SEARCH_MENTIONS, "/v3/ai_optimization/llm_mentions/timeseries_delta/live",
    "/v3/ai_optimization/llm_mentions/timeseries_new_lost/live",
])
def test_the_guard_asks_for_the_new_entries_with_an_older_saved_list(tmp_path, endpoint):
    approve_budget(tmp_path, mode="none", warn_endpoints=["backlinks_backlinks"])
    call = {"method": "POST", "path": endpoint, "data": [{"target": [{"keyword": "a"}]}]}
    assert guard("mcp__dataforseo__api_request", call, tmp_path)[0] == "ask"


def test_a_blocked_call_without_a_known_price_says_why_and_not_to_ask(tmp_path):
    approve_budget(tmp_path, daily_limit=0.01)
    call = {"method": "POST", "path": "/v3/new/api/live", "data": []}
    decision, reason = guard("mcp__dataforseo__api_request", call, tmp_path)
    assert decision == "block" and "price is not known" in reason
    assert reason.strip().endswith("It is blocked because it would go over the daily limit.")
    assert "Ask the user" not in reason


def test_api_request_counts_tasks_and_asks_for_options_that_cost_more(tmp_path):
    approve_budget(tmp_path, mode="none")
    call = {"method": "POST", "path": "/v3/merchant/google/products/task_post"}
    assert guard("mcp__dataforseo__api_request", {**call, "data": [{"keyword": "a"}]}, tmp_path)[0] == "allow"
    decision, reason = guard("mcp__dataforseo__api_request", {**call, "data": [{"keyword": "a", "priority": 2}]}, tmp_path)
    assert decision == "ask" and "unpriced_option" in reason
    many = {**call, "data": [{"keyword": str(i)} for i in range(100)]}
    approve_budget(tmp_path, threshold=0.1)
    decision, reason = guard("mcp__dataforseo__api_request", many, tmp_path)
    assert decision == "ask" and "$0.1000" in reason


BUSINESS_PATHS = [
    "/v3/serp/google/maps/live/advanced", "/v3/business_data/google/my_business_info/live",
    "/v3/business_data/google/my_business_updates/task_post", "/v3/business_data/google/reviews/task_post",
    "/v3/business_data/google/extended_reviews/task_post", "/v3/business_data/google/questions_and_answers/live",
    "/v3/business_data/tripadvisor/reviews/task_post", "/v3/business_data/trustpilot/reviews/task_post",
]


@pytest.mark.parametrize("path", BUSINESS_PATHS)
def test_maps_and_business_data_run_in_the_budget_but_priority_and_operators_ask(tmp_path, path):
    approve_budget(tmp_path, mode="none")

    def ask(**task):
        return guard("mcp__dataforseo__api_request", {"method": "POST", "path": path, "data": [task]}, tmp_path)

    assert ask(keyword="Cafe: Paris")[0] == "allow"
    for task in ({"keyword": "cafe", "priority": 2}, {"keyword": "cafe", "priority": "2"},
                 {"keyword": "cafe site:a.example"}, {"keyword": "SITE:a.example"}, {"keyword": "x intitle:cafe"}):
        decision, reason = ask(**task)
        assert decision == "ask" and "unpriced_option" in reason, task


def test_a_large_review_job_is_priced_by_its_depth(tmp_path):
    approve_budget(tmp_path, threshold=0.30)
    path = "/v3/business_data/google/reviews/task_post"
    for depth, decision in ((10, "allow"), (4490, "ask"), ("all", "ask")):
        call = {"method": "POST", "path": path, "data": [{"keyword": "cafe", "depth": depth}]}
        found, reason = guard("mcp__dataforseo__api_request", call, tmp_path)
        assert found == decision, depth
        assert decision == "allow" or "$0.3367" in reason or "$0.3368" in reason


@pytest.mark.parametrize("keyword,decision", [("best shoes", "allow"), ("site:a.example shoes", "ask"), ("grid: css", "allow")])
def test_a_search_operator_asks_for_the_tools_of_server_2_too(tmp_path, keyword, decision):
    approve_budget(tmp_path, mode="none")
    assert guard(CHEAP, {"keyword": keyword}, tmp_path)[0] == decision


def test_api_request_documentation_tools_are_free_and_unreadable_data_asks(tmp_path):
    for tool in ("docs_index", "docs_list_sections", "docs_search"):
        assert guard(f"mcp__dataforseo__{tool}", {}, tmp_path)[0] == "allow"
    approve_budget(tmp_path, mode="none")
    bad = {"method": "POST", "path": "/v3/serp/google/organic/live/advanced", "data": "{not json"}
    assert guard("mcp__dataforseo__api_request", bad, tmp_path)[0] == "ask"


def test_api_request_spend_is_logged_under_its_endpoint(tmp_path):
    body = {
        "hook_event_name": "PostToolUse", "tool_name": "mcp__dataforseo__api_request",
        "tool_input": {"method": "POST", "path": LABS + ".ai", "data": [{"limit": 1000}]}, "tool_response": {},
    }
    env = {**os.environ, "CLAUDE_SEO_CONFIG_DIR": str(tmp_path)}
    subprocess.run([sys.executable, str(GUARD)], input=json.dumps(body), env=env, check=True, text=True, timeout=30)
    (entry,) = json.loads((tmp_path / "dataforseo-ledger.json").read_text())["entries"]
    assert (entry["endpoint"], entry["cost"]) == (LABS, 0.132)


# ---------------------------------------------------------------- Firecrawl and Nano Banana

FIRECRAWL_3_11_0 = {  # tool names in firecrawl-mcp@3.11.0, the version our installer pins
    "firecrawl_scrape": "ask", "firecrawl_map": "ask", "firecrawl_search": "ask", "firecrawl_crawl": "ask",
    "firecrawl_extract": "ask", "firecrawl_agent": "ask", "firecrawl_browser_create": "ask",
    "firecrawl_browser_execute": "ask", "firecrawl_browser_delete": "ask",
    "firecrawl_check_crawl_status": "allow", "firecrawl_agent_status": "allow", "firecrawl_browser_list": "allow",
    "firecrawl_a_tool_of_a_later_version": "ask",
}


@pytest.mark.parametrize("tool,expected", FIRECRAWL_3_11_0.items())
def test_firecrawl_calls_that_use_credits_ask(tmp_path, tool, expected):
    decision, reason = guard(f"mcp__firecrawl-mcp__{tool}", {"url": "https://a.example"}, tmp_path)
    assert decision == expected
    if expected == "ask":
        assert tool in reason and "paid Firecrawl credits" in reason
    assert guard(f"firecrawl-mcp-{tool}", {}, tmp_path)[0] == expected
    # Firecrawl's own setup guide registers the server as `firecrawl`.
    matcher = next(
        entry["matcher"]
        for entry in json.loads((ROOT / "hooks" / "hooks.json").read_text("utf-8"))["hooks"]["PreToolUse"]
        if "nanobanana" in entry["matcher"]
    )
    for name in (f"mcp__firecrawl__{tool}", f"firecrawl-{tool}", f"mcp__firecrawl-mcp__{tool}", f"firecrawl-mcp-{tool}"):
        assert re.fullmatch(matcher, name), name
        assert guard(name, {}, tmp_path)[0] == expected, name


def test_other_server_names_are_not_matched(tmp_path):
    for tool in ("mcp__claude_ai_Firecrawl__scrape", "mcp__other__firecrawl_scrape"):
        assert guard(tool, {}, tmp_path)[0] == "allow"
    assert guard("mcp__firecrawl-mcp__", {}, tmp_path)[0] == "block"


@pytest.mark.parametrize("tool,expected", [
    ("gemini_generate_image", "ask"), ("gemini_edit_image", "ask"), ("gemini_chat", "ask"), ("new_tool", "ask"),
    ("set_aspect_ratio", "allow"), ("set_model", "allow"), ("get_image_history", "allow"), ("clear_conversation", "allow"),
])
def test_nano_banana_generation_asks(tmp_path, tool, expected):
    assert guard(f"mcp__nanobanana-mcp__{tool}", {}, tmp_path)[0] == expected


def test_a_missing_gate_module_means_no_budget(tmp_path):
    """The cost module cannot load without the gate, and the guard then blocks."""
    copy = tmp_path / "plugin"
    shutil.copytree(ROOT / "hooks", copy / "hooks")
    (copy / "scripts").mkdir()
    shutil.copy(COSTS, copy / "scripts")
    proc = subprocess.run(
        [sys.executable, str(copy / "hooks" / "pretool-guard.py")], text=True, capture_output=True, timeout=30,
        input=json.dumps({"tool_name": CHEAP, "tool_input": {}}),
        env={**os.environ, "CLAUDE_SEO_CONFIG_DIR": str(tmp_path / "cfg")},
    )
    assert proc.returncode == 2 and "failing closed" in proc.stderr


def test_budget_help_prints_a_command_that_works(tmp_path):
    module = costs_module(tmp_path)
    text = module.budget_help({**module.DEFAULT_CONFIG, "daily_limit": 7.5, "threshold": 0.125})
    assert "--threshold 0.125 --daily-limit 7.50" in text
