"""One place maps a call to its price: every spelling of an address, unknown paths, other hosts, odd input.

The spellings are those of the second reader (2026-12-25) and more of our own. No paid call is made.
"""

from __future__ import annotations

import importlib.util
import json
import os
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from gate_helpers import approve_budget, costs_module

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "hooks" / "pretool-guard.py"
TOOL = "mcp__dataforseo__api_request"
API = "https://api.dataforseo.com"
MENTIONS = "/v3/ai_optimization/llm_mentions/search_mentions/live"
FREE = "/v3/keywords_data/google_trends/categories"
DATA = [{"target": [{"keyword": "a"}], "limit": 1000}]  # $0.10 + 1000 * $0.001 = $1.10
DEAREST = 0.12 + 1000 * 0.0012  # Labs historical_rank_overview and Whois overview with 1,000 rows

_spec = importlib.util.spec_from_file_location("pretool_guard_addresses", GUARD)
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)


@pytest.fixture
def budget(tmp_path, monkeypatch):
    """Returns ask(call, limit) -> (decision, reason, last entry of the spend log or None)."""
    monkeypatch.setenv("CLAUDE_SEO_CONFIG_DIR", str(tmp_path))

    def ask(call, daily_limit=1.0):
        approve_budget(tmp_path, mode="none", daily_limit=daily_limit)
        ledger = tmp_path / "dataforseo-ledger.json"
        ledger.unlink(missing_ok=True)
        decision, reason = guard.check_dataforseo(TOOL, call)
        assert guard._log_dataforseo_post_tool(TOOL, call, {"content": []}) == 0
        entry = json.loads(ledger.read_text("utf-8"))["entries"][-1] if ledger.exists() else None
        return decision, reason, entry

    return ask


# ---------------------------------------------------------------- (a) one canonical form

M = MENTIONS.removeprefix("/v3/")
SAME_ENDPOINT = {
    # The reader's spellings.
    "dot segment, url": {"url": f"{API}/v3/x/../{M}"},
    "dot segment, path": {"path": f"/v3/x/../{M}"},
    "single dot": {"url": f"{API}/v3/./{M}"},
    "trailing dot segment": {"url": f"{API}{MENTIONS}/."},
    "double slash, url": {"url": f"{API}/v3//{M}"},
    "double slash, path": {"path": f"/v3//{M}"},
    "encoded letter, url": {"url": API + MENTIONS.replace("search", "%73earch")},
    "encoded letter, path": {"path": MENTIONS.replace("search", "%73earch")},
    "encoded letter in the host": {"url": f"https://api.datafor%73eo.com{MENTIONS}"},
    "empty url": {"url": "", "path": MENTIONS},
    "blank url": {"url": "   ", "path": MENTIONS},
    "url false": {"url": False, "path": MENTIONS},
    "url 0": {"url": 0, "path": MENTIONS},
    # Our own.
    "encoded dot segment": {"path": f"/v3/x/%2e%2E/{M}"},
    "encoded underscore": {"path": MENTIONS.replace("llm_mentions", "llm%5fmentions")},
    "encoded digit in the version": {"path": MENTIONS.replace("v3", "v%33")},
    "dot segments above the root": {"path": f"/../..{MENTIONS}"},
    "many slashes at the start": {"path": f"//{MENTIONS}"},
    "dot segment without a leading slash": {"path": f"v3/./{M}"},
    "everything at once": {"url": f"HTTPS://u:pw@API.DataForSEO.com.:0443//v3/x/../{M.replace('live', '%6Cive')}.ai/#top"},
    "url a list": {"url": [MENTIONS], "path": MENTIONS},
    "url a mapping": {"url": {"a": 1}, "path": MENTIONS},
    "path not text": {"url": API + MENTIONS, "path": 7},
    "tab as url": {"url": "\t", "path": MENTIONS},
    "both, spelled in two ways": {"url": API + MENTIONS, "path": f"v3/{M}.ai"},
    "port left empty": {"url": f"{API}:{MENTIONS}"},
}
NO_PRICE = {
    # The reader's spellings that a server may refuse: a control character, an encoded slash.
    "encoded slash": {"url": f"{API}/v3/ai_optimization%2Fllm_mentions/search_mentions/live"},
    "tab": {"path": MENTIONS.replace("/llm", "/\tllm")},
    "newline": {"path": MENTIONS.replace("/llm", "/\nllm")},
    "query": {"path": MENTIONS + "?x=1"},
    "capital path": {"path": MENTIONS.replace("v3", "V3")},
    "capital .AI": {"path": MENTIONS + ".AI"},
    "http": {"url": f"http://api.dataforseo.com{MENTIONS}"},
    # Our own.
    "newline at the end": {"path": MENTIONS + "\n"},
    "null byte": {"path": MENTIONS + "\0"},
    "encoded twice": {"path": MENTIONS.replace("search", "%2573earch")},
    "backslash": {"path": MENTIONS.replace("/", "\\")},
    "one slash after the scheme": {"url": f"https:/api.dataforseo.com{MENTIONS}"},
    "other port": {"url": f"{API}:8443{MENTIONS}"},
    "other host of the vendor": {"url": f"https://sandbox.dataforseo.com{MENTIONS}"},
    "slashes and dots that servers read differently": {"path": f"/v3/x//../{M}"},
    "url and path disagree": {"url": API + MENTIONS, "path": FREE},
    "path and url disagree": {"url": API + FREE, "path": MENTIONS},
    "url is a tool name": {"url": "serp_locations", "path": MENTIONS},
    "a path that is not in the table": {"path": "/v3/new/api/live"},
    "nothing": {},
}


@pytest.mark.parametrize("where", SAME_ENDPOINT.values(), ids=SAME_ENDPOINT)
def test_every_spelling_counts_at_the_price_of_its_endpoint(budget, where):
    call = {"method": "POST", **where, "data": DATA}
    decision, reason, entry = budget(call)
    assert decision == "block" and "$1.10" in reason and "daily limit" in reason.lower()
    assert (entry["endpoint"], entry["cost"]) == (MENTIONS, pytest.approx(1.10))
    assert budget(call, daily_limit=10.0)[0] == "ask"


@pytest.mark.parametrize("where", NO_PRICE.values(), ids=NO_PRICE)
def test_an_address_without_a_price_counts_as_the_dearest_call(budget, where):
    call = {"method": "POST", **where, "data": DATA}
    decision, reason, entry = budget(call)
    assert decision == "block" and "price is not known" in reason and "could pass the daily limit" in reason
    assert "Ask the user" not in reason and entry["cost"] == pytest.approx(DEAREST)
    decision, reason, _ = budget(call, daily_limit=10.0)
    assert decision == "ask" and "price is not known" in reason and "$" not in reason


def test_a_spelling_that_was_rewritten_asks_also_for_a_free_endpoint(budget):
    assert budget({"path": FREE})[0] == "allow"
    for path in (FREE.replace("google", "%67oogle"), FREE.replace("/v3/", "/v3//"), "/v3/x/.." + FREE[3:]):
        decision, reason, entry = budget({"path": path})
        assert decision == "ask" and "not written in its plain form" in reason and FREE in reason
        assert entry is None  # free, so nothing to log


# ---------------------------------------------------------------- (b) unknown price

def dearest(costs, items):
    return max(costs.call_cost(endpoint, items)[0] for endpoint in costs.COST_TABLE)


@pytest.mark.parametrize("data,count,items", [
    ([{}], 1, None), (None, 1, None), ("{not json", 1, None),
    ([{"limit": 10}], 1, 10), ([{"depth": 700}], 1, 700), ([{"limit": 1000}] * 5, 5, 1000),
    ([{"limit": 5}, {}], 2, 100), ([{"targets": ["a"] * 800}], 1, 800), ([{"limit": "many"}], 1, 1000),
    ([{"block_depth": 300}], 1, 300), ([{"max_crawl_pages": 20}], 1, 200),
])
def test_an_unknown_path_counts_by_its_size(budget, tmp_path, data, count, items):
    call = {"method": "POST", "path": "/v3/new/api/live", "data": data}
    expected = count * dearest(costs_module(tmp_path), items)
    assert expected >= count * 0.13
    assert budget(call, daily_limit=expected + 0.01)[0] == "ask"
    decision, reason, entry = budget(call, daily_limit=expected - 0.01)
    assert decision == "block" and f"${expected:.2f}" in reason and "Ask the user" not in reason
    assert entry["cost"] == pytest.approx(expected, abs=1e-4)


def test_no_endpoint_costs_more_than_an_unknown_one_of_the_same_size(tmp_path):
    costs = costs_module(tmp_path)
    for items in (None, 1, 10, 100, 700, 1000, 4490):
        for endpoint in costs.COST_TABLE:
            assert costs.unknown_call_cost(3, items) >= 3 * costs.call_cost(endpoint, items)[0], (endpoint, items)


def test_an_unknown_tool_of_server_2_counts_by_its_size_too(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_SEO_CONFIG_DIR", str(tmp_path))
    approve_budget(tmp_path, mode="none", daily_limit=1.0)
    assert guard.check_dataforseo("mcp__dataforseo__new_tool", {"limit": 10})[0] == "ask"
    decision, reason = guard.check_dataforseo("mcp__dataforseo__new_tool", {"limit": 1000})
    assert decision == "block" and "'new_tool' is not in the price table" in reason


def test_without_a_writable_ledger_the_same_rules_hold(tmp_path):
    costs = costs_module(tmp_path)
    check = guard._fallback_check_without_lock
    assert check(costs, "/v3/new/api/live", 1, 1000)["status"] == "needs_approval"
    over = check(costs, "/v3/new/api/live", 10, 1000)
    assert over["status"] == "blocked" and "$13.20" in over["message"] and "price is not known" in over["message"]
    assert check(costs, FREE)["status"] == "approved"
    assert check(costs, FREE.replace("/v3/", "/v3//"))["status"] == "needs_approval"


# ---------------------------------------------------------------- (c) other hosts, and no secret in any text

OTHER_HOSTS = {
    f"https://api.dataforseo.com.evil.example{MENTIONS}": "api.dataforseo.com.evil.example",
    f"https://user:TOPSECRET@evil.example{MENTIONS}": "evil.example",
    f"https://api.dataforseo.com@evil.example{MENTIONS}": "evil.example",
    f"https://[::1]{MENTIONS}": "[::1]",
    f"https://169.254.169.254{MENTIONS}": "169.254.169.254",
    f"https://xdataforseo.com{MENTIONS}": "xdataforseo.com",
    f"//evil.example{MENTIONS}": "evil.example",
    f"https://ev\til.example{MENTIONS}": "evil.example",
    f"https:evil.example{MENTIONS}": "evil.example",
    f"ftp://evil.example:21{MENTIONS}": "evil.example",
    f"https://evil.example\\@api.dataforseo.com{MENTIONS}": "cannot be read",
    f"https://api.dataforseo.com\\@evil.example{MENTIONS}": "cannot be read",
    f"https://sandbox.dataforseo.com\\@evil.example{MENTIONS}": "cannot be read",
    f"https://user:TOP#SECRET@api.dataforseo.com{MENTIONS}": "cannot be read",
    f"https://[{MENTIONS}": "cannot be read",
    "https://": "cannot be read",
}


@pytest.mark.parametrize("address", OTHER_HOSTS)
def test_another_host_is_blocked_and_is_not_called_a_dataforseo_call(budget, address):
    for where in ({"url": address}, {"path": address}, {"url": address, "path": MENTIONS}, {"url": API + FREE, "path": address}):
        decision, reason, entry = budget({**where, "data": DATA}, daily_limit=10.0)
        assert decision == "block" and reason.startswith("This is not a call to DataForSEO"), where
        assert OTHER_HOSTS[address] in reason and "SECRET" not in reason and "user" not in reason
        assert "price" not in reason and "$" not in reason and entry is None


def test_the_command_line_refuses_another_host_too(tmp_path):
    def run(*argv):
        return subprocess.run([sys.executable, str(ROOT / "scripts/dataforseo_costs.py"), *argv], capture_output=True,
                              text=True, timeout=30, env={**os.environ, "CLAUDE_SEO_CONFIG_DIR": str(tmp_path)})

    address = f"https://user:TOPSECRET@evil.example{MENTIONS}"
    for command in (["check", address], ["estimate", address], ["log", address, "1"]):
        done = run(*command)
        assert "evil.example" in done.stdout and "SECRET" not in done.stdout + done.stderr, command
        assert json.loads(done.stdout)["status"] in ("blocked", "error")
    assert not (tmp_path / "dataforseo-ledger.json").exists()


SECRETS = [
    "https://user:TOPSECRET@api.dataforseo.com{path}?x=1", "http://user:TOPSECRET@api.dataforseo.com{path}",
    "https://user:TOPSECRET@api.dataforseo.com:8443{path}", "https://user:TOP/SECRET@api.dataforseo.com{path}",
    "https://user:TOP?SECRET@api.dataforseo.com{path}", "https://user:TOP@SECRET@api.dataforseo.com:1{path}",
    "https://user%3ATOPSECRET%40api.dataforseo.com{path}", "https://user:TOPSECRET@api.dataforseo.com\t{path}",
    "us.er:TOPSECRET@api.dataforseo.com{path}", "/v3/new/live?login=user&password=TOPSECRET",
    "https://api.dataforseo.com/v3/new/live?password=TOPSECRET#SECRET", "//user:TOPSECRET@api.dataforseo.com:1{path}",
]


@pytest.mark.parametrize("address", SECRETS)
@pytest.mark.parametrize("daily_limit", [0.01, 10.0])
def test_no_user_info_reaches_a_message_or_the_spend_log(budget, address, daily_limit):
    decision, reason, entry = budget({"url": address.format(path=MENTIONS), "data": DATA}, daily_limit=daily_limit)
    assert decision in ("ask", "block")
    for text in (reason, json.dumps(entry)):
        assert "SECRET" not in text and "TOP" not in text, text


# ---------------------------------------------------------------- (d) no input stops the guard

ODD = [None, True, 0, 123, -1.5, float("nan"), "", " ", "\ud800", "%", "%zz", "/", "//", "///", ":", "https:", "#", "?", "@", "[",
       "https://[::1", "https://api.dataforseo.com:x/v3", "/" + "../" * 5000, "%2e" * 5000, [], [MENTIONS], {}, {"url": MENTIONS},
       b"/v3/serp", bytearray(b"x"), object(), "x" * 200_000, API + "/v3/" + "a/" * 100_000, "9" * 10_000 + ":" + "9" * 10_000,
       API + ":" + "9" * 10_000 + MENTIONS]


@pytest.mark.parametrize("value", ODD, ids=lambda value: f"{type(value).__name__}-{str(value)[:12]!a}")
def test_no_type_crashes_the_cost_module_or_gets_a_price(tmp_path, value):
    costs = costs_module(tmp_path)
    endpoint = costs.canonical_endpoint(value)
    assert isinstance(endpoint, str) and endpoint not in costs.COST_TABLE and not endpoint.priced and len(endpoint) < 300
    assert costs.estimate_cost(value)[1] is None
    assert costs.default_items(value, True) is None
    assert costs.check_call(value)["status"] in ("needs_approval", "blocked")
    for where in ({"url": value}, {"path": value}, {"url": value, "path": value}):
        assert not costs.api_request_endpoint(**where).priced
    if endpoint.state != costs.OTHER_HOST:
        assert costs.log_spend(value, 0.01)[0]["endpoint"] == endpoint


@pytest.mark.parametrize("value", [None, True, 7, 1.5, "", "x" * 200_000, "\ud800", [], [[1]], {}, {"a": {"b": 1}}],
                         ids=lambda value: f"{type(value).__name__}-{str(value)[:8]!a}")
def test_no_type_in_a_request_field_lets_a_call_through(budget, value):
    for field in ("path", "url", "data", "noAiMode", "method"):
        decision, reason, _ = budget({"path": MENTIONS, "data": DATA, field: value}, daily_limit=10.0)
        assert decision in ("ask", "block") and len(reason) < 1500, field
    for tool_input in (value, {"path": "/v3/new/live", "data": [value]}, {"path": "/v3/new/live", "data": [{"limit": value}]}):
        assert guard.check_dataforseo(TOOL, tool_input)[0] in ("ask", "block")


def test_random_addresses_never_crash_and_a_price_always_means_the_api_host(tmp_path):
    costs, rng = costs_module(tmp_path), random.Random(20261225)
    parts = ["https://", "http:", "//", "/", "\\", "..", ".", "@", ":", "?", "#", "%2e", "%2F", "%40", "\t", " ", "v3", "user:TOPSECRET@",
             "api.dataforseo.com", "evil.example", FREE, MENTIONS, ".ai", "serp_locations", "[", "]", "443"]
    for _ in range(20_000):
        address = "".join(rng.choices(parts, k=rng.randint(1, 7)))
        endpoint = costs.canonical_endpoint(address)
        assert endpoint.priced == (endpoint in costs.COST_TABLE), address
        assert "TOPSECRET" not in endpoint, address
        assert not (endpoint.priced and "evil.example" in address.split("#")[0].replace("evil.example/..", "")), address


def _hook(script: Path, config: Path, event: str = "PreToolUse", *, node: bool = False) -> subprocess.CompletedProcess:
    command = [sys.executable, str(script), "--fail-closed"]
    if node:
        if not shutil.which("node"):
            pytest.skip("node not installed")
        command = [shutil.which("node"), str(ROOT / "hooks/run-python-hook.js"), str(script), "--fail-closed"]
    body = {"hook_event_name": event, "tool_name": TOOL, "tool_input": {"path": MENTIONS, "data": DATA}, "tool_response": {}}
    env = {**os.environ, "CLAUDE_SEO_CONFIG_DIR": str(config), "CLAUDE_SEO_PYTHON": os.environ["CLAUDE_SEO_TEST_HOOK_PYTHON"]}
    return subprocess.run(command, input=json.dumps(body), env=env, capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize("node", [False, True])
def test_a_guard_that_crashes_blocks_the_call(tmp_path, node):
    copy = tmp_path / "plugin"
    shutil.copytree(ROOT / "hooks", copy / "hooks")
    (copy / "scripts").mkdir()
    for name in ("dataforseo_costs.py", "approval_gate.py"):
        shutil.copy(ROOT / "scripts" / name, copy / "scripts")
    script = copy / "scripts/dataforseo_costs.py"
    text = script.read_text("utf-8").replace("def api_request_endpoint(path=None, url=None):\n",
                                             "def api_request_endpoint(path=None, url=None):\n    raise RuntimeError('TOPSECRET')\n")
    script.write_text(text, encoding="utf-8")
    done = _hook(copy / "hooks/pretool-guard.py", tmp_path / "cfg", node=node)
    assert done.returncode == 2 and "failing closed" in done.stderr and "RuntimeError" in done.stderr
    assert "TOPSECRET" not in done.stderr + done.stdout
    # After the call there is nothing left to block; the missing entry is reported.
    after = _hook(copy / "hooks/pretool-guard.py", tmp_path / "cfg", "PostToolUse", node=node)
    assert after.returncode == 0 and "spend log failed" in after.stderr


@pytest.mark.parametrize("cost", [float("inf"), float("nan"), 10**400, -1, True, "1", None])
def test_an_impossible_cost_in_the_answer_is_logged_as_the_estimate(tmp_path, monkeypatch, cost):
    monkeypatch.setenv("CLAUDE_SEO_CONFIG_DIR", str(tmp_path))
    guard._log_dataforseo_post_tool(TOOL, {"path": MENTIONS, "data": DATA}, {"cost": cost})
    (entry,) = json.loads((tmp_path / "dataforseo-ledger.json").read_text("utf-8"))["entries"]
    assert entry["cost"] == pytest.approx(1.10)
