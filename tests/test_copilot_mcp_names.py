"""GitHub Copilot CLI names MCP tools differently from Claude Code (#565).

Claude Code calls a tool of the "dataforseo" MCP server
``mcp__dataforseo__<tool>``. Copilot CLI reports it to hooks as
``dataforseo-<tool>`` and lets a custom agent grant it as ``dataforseo/<tool>``
or ``dataforseo/*``. The agents must be granted their tools under both names,
and the DataForSEO spend guard and the PostHog write guard must fire under both.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest
from gate_helpers import approve_budget

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "hooks" / "pretool-guard.py"
RUNNER = ROOT / "hooks" / "run-python-hook.js"
HOOKS_JSON = ROOT / "hooks" / "hooks.json"

# The "<server>/<tool>" spelling is Copilot's agent-profile form; the guard
# accepts it too in case a hook payload ever carries it.
POSTHOG_NAMES = (
    "mcp__posthog__exec", "mcp__PostHog__exec", "posthog-exec", "PostHog-exec", "posthog/exec", "PostHog/exec",
)
DATAFORSEO_NAMES = (
    "mcp__dataforseo__serp_organic_live_advanced",
    "mcp__DataForSEO__backlinks_summary",
    "dataforseo-serp_organic_live_advanced",
    "dataforseo-api_request",
    "DataForSEO-backlinks_summary",
    "dataforseo/serp_organic_live_advanced",
    "DataForSEO/backlinks_summary",
)
UNRELATED_NAMES = (
    "Read",
    "Bash",
    "bash",
    "view",
    "github-mcp-server-list_issues",
    "posthog-execute",
    "posthog/execute",
    "posthog_exec",
    "dataforseo_serp",
    "mcp__posthog__exec_query",
    "other-exec",
    "mcp__other__tool",
)


def _guard_entries(event: str) -> list[str]:
    config = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    return [
        entry["matcher"]
        for entry in config["hooks"][event]
        if any(
            "pretool-guard.py" in " ".join([hook.get("command", ""), *hook.get("args", [])])
            for hook in entry["hooks"]
        )
        and "Read" not in entry["matcher"]
    ]


def _copilot_fires(matcher: str, tool_name: str) -> bool:
    # Copilot CLI applies a PascalCase PreToolUse/PostToolUse matcher as a
    # case-sensitive regex anchored as ^(?:PATTERN)$ against the tool name.
    return re.fullmatch(f"(?:{matcher})", tool_name) is not None


def _claude_code_fires(matcher: str, tool_name: str) -> bool:
    return re.search(matcher, tool_name) is not None


@pytest.mark.parametrize("fires", [_copilot_fires, _claude_code_fires], ids=["copilot", "claude-code"])
@pytest.mark.parametrize("tool_name", POSTHOG_NAMES + DATAFORSEO_NAMES)
def test_pretool_guard_matchers_fire_for_both_name_forms(fires, tool_name: str) -> None:
    assert any(fires(m, tool_name) for m in _guard_entries("PreToolUse")), tool_name


@pytest.mark.parametrize("fires", [_copilot_fires, _claude_code_fires], ids=["copilot", "claude-code"])
@pytest.mark.parametrize("tool_name", DATAFORSEO_NAMES)
def test_posttool_spend_logger_fires_for_both_name_forms(fires, tool_name: str) -> None:
    assert any(fires(m, tool_name) for m in _guard_entries("PostToolUse")), tool_name


@pytest.mark.parametrize("tool_name", UNRELATED_NAMES)
def test_mcp_matchers_do_not_take_other_tools_under_copilot(tool_name: str) -> None:
    assert not any(_copilot_fires(m, tool_name) for m in _guard_entries("PreToolUse"))


def _run_guard(payload: dict, config_dir: Path | None = None, *, via_node: bool = False):
    env = os.environ.copy()
    env.pop("CLAUDE_SEO_DATAFORSEO_APPROVED", None)
    env.pop("CLAUDE_SEO_PROFILE_DIR", None)
    if config_dir is not None:
        env["CLAUDE_SEO_CONFIG_DIR"] = str(config_dir)
    if via_node:
        node = shutil.which("node")
        if not node:
            pytest.skip("node not installed")
        env["CLAUDE_SEO_PYTHON"] = os.environ["CLAUDE_SEO_TEST_HOOK_PYTHON"]
        cmd = [node, str(RUNNER), str(HOOK)]
    else:
        cmd = [sys.executable, str(HOOK)]
    return subprocess.run(
        cmd, input=json.dumps(payload), env=env, capture_output=True,
        encoding="utf-8", errors="replace", timeout=30,
    )


def _ask(proc: subprocess.CompletedProcess) -> dict:
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "ask"
    return out


@pytest.mark.parametrize("via_node", [False, True], ids=["python", "node-runner"])
@pytest.mark.parametrize("tool_name", ["posthog-exec", "PostHog-exec", "posthog/exec"])
def test_posthog_write_guard_blocks_copilot_name(tool_name: str, via_node: bool) -> None:
    blocked = _run_guard(
        {"tool_name": tool_name, "tool_input": {"command": "call dashboard-delete {}"}}, via_node=via_node
    )
    assert blocked.returncode == 2
    allowed = _run_guard(
        {"tool_name": tool_name, "tool_input": {"command": 'call execute-sql {"query": "SELECT 1"}'}},
        via_node=via_node,
    )
    assert allowed.returncode == 0, allowed.stderr


def test_posthog_copilot_name_with_malformed_payload_fails_closed() -> None:
    assert _run_guard({"tool_name": "posthog-exec", "tool_input": {}}).returncode == 2


@pytest.mark.parametrize("via_node", [False, True], ids=["python", "node-runner"])
def test_dataforseo_copilot_name_gets_the_same_cost_decision(tmp_path: Path, via_node: bool) -> None:
    approve_budget(tmp_path)
    payload = {"tool_name": "dataforseo-backlinks_backlinks", "tool_input": {"target": "example.com"}}
    out = _ask(_run_guard(payload, tmp_path, via_node=via_node))
    assert "backlinks_backlinks" in out["permissionDecisionReason"]
    cheap = _run_guard(
        {"tool_name": "dataforseo-serp_organic_live_advanced", "tool_input": {}}, tmp_path, via_node=via_node
    )
    assert cheap.returncode == 0 and cheap.stdout == "", cheap.stderr


def test_dataforseo_copilot_generic_tool_needs_approval(tmp_path: Path) -> None:
    # Newer dataforseo-mcp-server releases expose one generic api_request tool,
    # which the cost table does not price: it must ask, never pass silently.
    out = _ask(_run_guard({"tool_name": "dataforseo-api_request", "tool_input": {}}, tmp_path))
    assert "unknown_endpoint" in out["permissionDecisionReason"]


@pytest.mark.parametrize("tool_name", ["dataforseo-", "dataforseo/"])
def test_dataforseo_copilot_name_without_endpoint_is_blocked(tmp_path: Path, tool_name: str) -> None:
    assert _run_guard({"tool_name": tool_name, "tool_input": {}}, tmp_path).returncode == 2


def test_dataforseo_slash_name_gets_the_same_cost_decision(tmp_path: Path) -> None:
    payload = {"tool_name": "dataforseo/backlinks_backlinks", "tool_input": {"target": "example.com"}}
    out = _ask(_run_guard(payload, tmp_path))
    assert "backlinks_backlinks" in out["permissionDecisionReason"]


def test_dataforseo_copilot_name_is_blocked_over_the_daily_limit(tmp_path: Path) -> None:
    (tmp_path / "dataforseo-costs.json").write_text(
        json.dumps({"mode": "none", "threshold": 0.50, "daily_limit": 1.00}), encoding="utf-8"
    )
    (tmp_path / "dataforseo-ledger.json").write_text(
        json.dumps({"entries": [{"timestamp": datetime.now().isoformat(),
                                 "endpoint": "serp_organic_live_advanced", "cost": 1.00}]}),
        encoding="utf-8",
    )
    res = _run_guard({"tool_name": "dataforseo-serp_organic_live_advanced", "tool_input": {}}, tmp_path)
    assert res.returncode == 2
    assert "daily limit" in res.stderr.lower()


def test_dataforseo_copilot_name_spend_is_logged_after_the_call(tmp_path: Path) -> None:
    (tmp_path / "dataforseo-costs.json").write_text(
        json.dumps({"mode": "none", "threshold": 0.50, "daily_limit": 0.05}), encoding="utf-8"
    )
    for _ in range(3):
        post = _run_guard(
            {"hook_event_name": "PostToolUse", "tool_name": "dataforseo-backlinks_summary",
             "tool_input": {"target": "example.com"}, "tool_response": {"is_error": False}},
            tmp_path,
        )
        assert post.returncode == 0, post.stderr
    ledger = json.loads((tmp_path / "dataforseo-ledger.json").read_text(encoding="utf-8"))
    # The ledger records the resolved v3 path (#585), as it does for the Claude Code name.
    assert [e["endpoint"] for e in ledger["entries"]] == ["/v3/backlinks/summary/live"] * 3
    nxt = _run_guard(
        {"hook_event_name": "PreToolUse", "tool_name": "dataforseo-backlinks_summary",
         "tool_input": {"target": "example.com"}},
        tmp_path,
    )
    assert nxt.returncode == 2


def _tools(rel: str) -> list[str]:
    frontmatter = (ROOT / rel).read_text(encoding="utf-8").split("---", 2)[1]
    line = next(line for line in frontmatter.splitlines() if line.startswith("tools:"))
    return [t.strip() for t in line.split(":", 1)[1].split(",")]


@pytest.mark.parametrize(
    "rel", ["agents/seo-dataforseo.md", "extensions/dataforseo/agents/seo-dataforseo.md"]
)
def test_dataforseo_agent_is_granted_its_tools_under_both_names(rel: str) -> None:
    tools = _tools(rel)
    assert "mcp__dataforseo__*" in tools  # Claude Code
    assert "dataforseo/*" in tools  # Copilot CLI: server/tool namespacing
    assert "Bash" not in tools


@pytest.mark.parametrize("rel", ["agents/seo-posthog.md", "extensions/posthog/agents/seo-posthog.md"])
def test_posthog_agent_is_granted_exec_under_both_names(rel: str) -> None:
    tools = _tools(rel)
    for name in ("mcp__posthog__exec", "mcp__PostHog__exec", "posthog/exec", "PostHog/exec"):
        assert name in tools
    # Only exec: never every tool of the server.
    assert not any(t.endswith("/*") or t.endswith("__*") for t in tools)
    assert "Bash" not in tools
