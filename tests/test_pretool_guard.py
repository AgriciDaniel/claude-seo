"""Unit and integration tests for hooks/pretool-guard.py (AG1, AG2, AG3)."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from gate_helpers import approve_budget

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "hooks" / "pretool-guard.py"
RUNNER = ROOT / "hooks" / "run-python-hook.js"
HOOKS_JSON = ROOT / "hooks" / "hooks.json"


def _run_guard(
    payload: dict | str | None,
    *,
    env_overrides: dict[str, str | None] | None = None,
) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.pop("CLAUDE_SEO_DATAFORSEO_APPROVED", None)
    env.pop("CLAUDE_SEO_PROFILE_DIR", None)
    if env_overrides:
        for key, value in env_overrides.items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = value
    stdin_text = "" if payload is None else (
        payload if isinstance(payload, str) else json.dumps(payload)
    )
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=stdin_text,
        env=env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )


def _run_via_node_runner(
    payload: dict | str | None,
    *,
    env_overrides: dict[str, str | None] | None = None,
) -> subprocess.CompletedProcess:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    env = os.environ.copy()
    env["CLAUDE_SEO_PYTHON"] = os.environ["CLAUDE_SEO_TEST_HOOK_PYTHON"]
    env.pop("CLAUDE_SEO_DATAFORSEO_APPROVED", None)
    env.pop("CLAUDE_SEO_PROFILE_DIR", None)
    if env_overrides:
        for key, value in env_overrides.items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = value
    stdin_text = "" if payload is None else (
        payload if isinstance(payload, str) else json.dumps(payload)
    )
    return subprocess.run(
        [node, str(RUNNER), str(HOOK)],
        input=stdin_text,
        env=env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )


def _parse_ask_decision(proc: subprocess.CompletedProcess) -> dict:
    assert proc.returncode == 0, f"Expected exit 0 for ask decision, got {proc.returncode}: {proc.stderr}"
    assert proc.stderr == "", f"Unexpected stderr on ask decision: {proc.stderr}"
    data = json.loads(proc.stdout)
    out = data["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse"
    assert out["permissionDecision"] == "ask"
    assert out["permissionDecisionReason"].strip()
    return out


# ---------------------------------------------------------------------------
# hooks.json PreToolUse wiring
# ---------------------------------------------------------------------------


def test_hooks_json_registers_pretool_guard_for_all_three_gates() -> None:
    config = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    pre = config["hooks"]["PreToolUse"]
    matchers = {entry["matcher"]: entry["hooks"][0] for entry in pre}
    expected_matchers = (
        "mcp__[Pp][Oo][Ss][Tt][Hh][Oo][Gg]__exec|[Pp][Oo][Ss][Tt][Hh][Oo][Gg][-/]exec",
        "mcp__[Dd][Aa][Tt][Aa][Ff][Oo][Rr][Ss][Ee][Oo]__.*|[Dd][Aa][Tt][Aa][Ff][Oo][Rr][Ss][Ee][Oo][-/].*",
        "Read|Write|Edit|MultiEdit|NotebookEdit|Grep|Glob",
    )
    for matcher in expected_matchers:
        assert matcher in matchers, f"Missing PreToolUse matcher {matcher}"
        handler = matchers[matcher]
        assert handler["type"] == "command"
        assert handler["command"] == "node"
        # The gates for MCP tools also block an empty event; the file gate does not.
        flag = ["--fail-closed"] if "mcp__" in matcher else []
        assert handler["args"] == [
            "${CLAUDE_PLUGIN_ROOT}/hooks/run-python-hook.js",
            "${CLAUDE_PLUGIN_ROOT}/hooks/pretool-guard.py",
            *flag,
        ]
        # GitHub Copilot CLI ignores `args` beside `command` (#564) and runs
        # these shell variants instead; they start the same guard script.
        end = "".join(f" {word}" for word in flag)
        assert handler["bash"].endswith('"$r/hooks/pretool-guard.py"' + end)
        assert f'"$r/hooks/pretool-guard.py"{end} }}' in handler["powershell"]
        assert handler["timeout"] == 15

    post = config["hooks"]["PostToolUse"]
    post_matchers = {entry["matcher"]: entry["hooks"][0] for entry in post}
    assert "mcp__[Dd][Aa][Tt][Aa][Ff][Oo][Rr][Ss][Ee][Oo]__.*|[Dd][Aa][Tt][Aa][Ff][Oo][Rr][Ss][Ee][Oo][-/].*" in post_matchers


def test_run_python_hook_js_forwards_stdin_and_exit_code_for_pretool_guard(tmp_path: Path) -> None:
    proc = _run_via_node_runner(
        {
            "tool_name": "mcp__posthog__exec",
            "tool_input": {"command": "call feature-flag-create {}"},
        }
    )
    assert proc.returncode == 2
    assert "feature-flag-create" in proc.stderr


def test_run_python_hook_js_forwards_dataforseo_ask_and_block(tmp_path: Path) -> None:
    ask_proc = _run_via_node_runner(
        {
            "tool_name": "mcp__dataforseo__backlinks_backlinks",
            "tool_input": {"target": "example.com"},
        },
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(tmp_path)},
    )
    out = _parse_ask_decision(ask_proc)
    assert "backlinks_backlinks" in out["permissionDecisionReason"]


# ---------------------------------------------------------------------------
# Gate 1: PostHog Read-Only Gate (AG3)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("tool_name", ["mcp__PostHog__exec", "mcp__posthog__exec"])
@pytest.mark.parametrize(
    "command",
    [
        "learn",
        "learn posthog:querying-posthog-data",
        "info",
        "info execute-sql",
        "switch-project 123",
        "switch-project prod_main-1",
        "switch-project --projectId 123",
        "switch-project --project-id=123",
        "call switch-project 123",
        'call switch-project {"projectId": 123}',
        'call switch-project {"project_id": "456"}',
        "call switch-project --projectId 789",
        "call project-get",
        "call project-get {}",
        'call read-data-schema {"query": {"kind": "events"}}',
        'call execute-sql {"query": "SELECT count() FROM events WHERE event = \'$pageview\'"}',
        'call execute-sql {"query": "  -- leading comment\\n/* block */ WITH base AS (SELECT 1) SELECT * FROM base"}',
        'call execute-sql {"query": {"kind": "HogQLQuery", "query": "SELECT properties.$pathname FROM events WHERE properties.$pathname = \'/delete-account\'"}}',
        'call execute-sql --query "SELECT 1;"',
    ],
)
def test_posthog_read_only_commands_are_allowed(tool_name: str, command: str) -> None:
    res = _run_guard({"tool_name": tool_name, "tool_input": {"command": command}})
    assert res.returncode == 0, res.stderr
    assert res.stderr == ""


@pytest.mark.parametrize("tool_name", ["mcp__PostHog__exec", "mcp__posthog__exec"])
@pytest.mark.parametrize(
    "command",
    [
        "",
        "   ",
        "switch-project",
        "switch-project 123; call feature-flag-create {}",
        "switch-project 123 && call dashboard-delete {}",
        "switch-project 123 | cat",
        "switch-project $(whoami)",
        "switch-project `id`",
        "switch-project 123\ncall dashboard-delete {}",
        "switch-project 123 call dashboard-delete",
        "call switch-project",
        'call switch-project {"projectId": "123; drop"}',
        "call switch-project 123 && call feature-flag-create {}",
        'call feature-flag-create {"key": "x"}',
        'call dashboard-create {"name": "x"}',
        'call dashboard-delete {"id": 1}',
        'call cohort-delete {"id": 1}',
        'call experiment-update {"id": 1}',
        "call action-create {}",
        "call project-update {}",
        "call execute-sql {}",
        'call execute-sql {"query": ""}',
        'call execute-sql {"query": "DELETE FROM events"}',
        'call execute-sql {"query": "INSERT INTO events VALUES (1)"}',
        'call execute-sql {"query": "UPDATE events SET x = 1"}',
        'call execute-sql {"query": "DROP TABLE events"}',
        'call execute-sql {"query": "ALTER TABLE events ADD COLUMN x String"}',
        'call execute-sql {"query": "CREATE TABLE evil (id Int64)"}',
        'call execute-sql {"query": "TRUNCATE TABLE events"}',
        'call execute-sql {"query": "ATTACH TABLE x"}',
        'call execute-sql {"query": "DETACH TABLE x"}',
        'call execute-sql {"query": "GRANT ALL ON *.* TO user"}',
        'call execute-sql {"query": "REVOKE ALL ON *.* FROM user"}',
        'call execute-sql {"query": "SYSTEM FLUSH LOGS"}',
        'call execute-sql {"query": "KILL QUERY WHERE query_id = \'1\'"}',
        'call execute-sql {"query": "OPTIMIZE TABLE events FINAL"}',
        'call execute-sql {"query": "SELECT 1; SELECT 2"}',
        'call execute-sql {"query": "SELECT 1; DROP TABLE events"}',
        'call execute-sql {"query": "WITH a AS (SELECT 1) DELETE FROM events"}',
        'call execute-sql {"query": "/* unclosed comment SELECT 1"}',
        'call execute-sql {"query": "SELECT \'unclosed"}',
        "call execute-sql not-json-or-flag",
    ],
)
def test_posthog_mutations_and_injection_are_blocked(tool_name: str, command: str) -> None:
    res = _run_guard({"tool_name": tool_name, "tool_input": {"command": command}})
    assert res.returncode == 2, f"Expected exit 2 for {command!r}, got {res.returncode}"
    assert res.stderr.strip()


def test_posthog_missing_or_malformed_payload_fails_closed() -> None:
    for payload in (
        {"tool_name": "mcp__posthog__exec", "tool_input": {}},
        {"tool_name": "mcp__PostHog__exec", "tool_input": None},
        {"tool_name": "mcp__posthog__exec", "tool_input": {"command": 123}},
    ):
        res = _run_guard(payload)
        assert res.returncode == 2
        assert res.stderr.strip()


# ---------------------------------------------------------------------------
# Gate 2: DataForSEO Cost & Budget Gate (AG2)
# ---------------------------------------------------------------------------


def test_dataforseo_low_cost_and_free_endpoints_under_budget_are_allowed(tmp_path: Path) -> None:
    approve_budget(tmp_path)
    for endpoint in (
        "serp_organic_live_advanced",
        "serp_locations",
        "ai_optimization_llm_models",
        "backlinks_available_filters",
    ):
        res = _run_guard(
            {
                "tool_name": f"mcp__dataforseo__{endpoint}",
                "tool_input": {},
            },
            env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(tmp_path)},
        )
        assert res.returncode == 0, res.stderr
        assert res.stdout == ""
        assert res.stderr == ""


def test_dataforseo_warn_endpoint_asks_every_time_and_no_variable_approves_it(tmp_path: Path) -> None:
    payload = {
        "tool_name": "mcp__dataforseo__backlinks_backlinks",
        "tool_input": {"target": "example.com"},
    }
    res_ask = _run_guard(
        payload,
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(tmp_path)},
    )
    out = _parse_ask_decision(res_ask)
    assert "confirmation" in out["permissionDecisionReason"].lower()
    assert "0.02" in out["permissionDecisionReason"]
    assert "backlinks_backlinks" in out["permissionDecisionReason"]

    # Up to v3.0.0 this variable let the call through without a person.
    with_variable = _run_guard(
        payload,
        env_overrides={
            "CLAUDE_SEO_CONFIG_DIR": str(tmp_path),
            "CLAUDE_SEO_DATAFORSEO_APPROVED": "1",
        },
    )
    assert _parse_ask_decision(with_variable) == out
    # An approved budget does not cover the endpoints that ask every time.
    approve_budget(tmp_path)
    _parse_ask_decision(_run_guard(payload, env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(tmp_path)}))


def test_dataforseo_unknown_endpoint_emits_ask_under_budget_and_blocks_over_budget(
    tmp_path: Path,
) -> None:
    (tmp_path / "dataforseo-costs.json").write_text(
        json.dumps({"mode": "threshold", "threshold": 0.50, "daily_limit": 1.00}),
        encoding="utf-8",
    )
    payload = {
        "tool_name": "mcp__dataforseo__unlisted_future_endpoint",
        "tool_input": {"target": "example.com"},
    }

    res_ask = _run_guard(
        payload,
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(tmp_path)},
    )
    out = _parse_ask_decision(res_ask)
    assert "unknown_endpoint" in out["permissionDecisionReason"]

    # Spend $1.00: unknown endpoint must HARD-BLOCK even if CLAUDE_SEO_DATAFORSEO_APPROVED=1.
    (tmp_path / "dataforseo-ledger.json").write_text(
        json.dumps(
            {
                "entries": [
                    {
                        "timestamp": datetime.now().isoformat(),
                        "endpoint": "serp_organic_live_advanced",
                        "cost": 1.00,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    res_blocked = _run_guard(
        payload,
        env_overrides={
            "CLAUDE_SEO_CONFIG_DIR": str(tmp_path),
            "CLAUDE_SEO_DATAFORSEO_APPROVED": "1",
        },
    )
    assert res_blocked.returncode == 2
    assert "daily limit" in res_blocked.stderr.lower()


def test_dataforseo_daily_budget_exceeded_blocks_even_with_approval_env(tmp_path: Path) -> None:
    (tmp_path / "dataforseo-costs.json").write_text(
        json.dumps({"mode": "threshold", "threshold": 0.50, "daily_limit": 1.00}),
        encoding="utf-8",
    )
    (tmp_path / "dataforseo-ledger.json").write_text(
        json.dumps(
            {
                "entries": [
                    {
                        "timestamp": datetime.now().isoformat(),
                        "endpoint": "serp_organic_live_advanced",
                        "cost": 1.00,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    res = _run_guard(
        {
            "tool_name": "mcp__dataforseo__serp_organic_live_advanced",
            "tool_input": {"keyword": "seo"},
        },
        env_overrides={
            "CLAUDE_SEO_CONFIG_DIR": str(tmp_path),
            "CLAUDE_SEO_DATAFORSEO_APPROVED": "1",
        },
    )
    assert res.returncode == 2
    assert "daily limit" in res.stderr.lower()


def test_dataforseo_corrupt_ledger_fails_closed_without_traceback(tmp_path: Path) -> None:
    (tmp_path / "dataforseo-ledger.json").write_text("{not valid json", encoding="utf-8")
    res = _run_guard(
        {
            "tool_name": "mcp__dataforseo__serp_organic_live_advanced",
            "tool_input": {"keyword": "seo"},
        },
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(tmp_path)},
    )
    assert res.returncode == 2
    assert "Traceback" not in res.stderr
    assert "ledger" in res.stderr.lower()


# ---------------------------------------------------------------------------
# Gate 3: Credential Store Isolation Gate (AG1)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("tool_name", ["Read", "Write", "Edit"])
@pytest.mark.parametrize("path_key", ["file_path", "path"])
def test_claude_seo_owned_credential_stores_are_hard_blocked(
    tmp_path: Path, tool_name: str, path_key: str
) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    profile_dir = tmp_path / "custom-profile"
    profile_dir.mkdir()
    blocked_targets = [
        "~/.config/claude-seo/google.json",
        str(fake_home / ".config" / "claude-seo" / "matomo.json"),
        str(fake_home / ".config" / "claude-seo" / "nested" / "token.json"),
        str(profile_dir / "google-api.json"),
        str(profile_dir / "nested" / "profound.json"),
        str(tmp_path / "project" / ".shopify-env"),
        str(fake_home / ".shopify-env"),
        str(fake_home / "project" / ".." / ".config" / "claude-seo" / "oauth-token.json"),
    ]
    env = {
        "HOME": str(fake_home),
        "USERPROFILE": str(fake_home),
        "CLAUDE_SEO_PROFILE_DIR": str(profile_dir),
    }
    for target in blocked_targets:
        res = _run_guard(
            {"tool_name": tool_name, "tool_input": {path_key: target}},
            env_overrides=env,
        )
        assert res.returncode == 2, f"{tool_name} on {target!r} should block"
        assert res.stderr.strip()


@pytest.mark.parametrize("tool_name", ["Read", "Write", "Edit"])
@pytest.mark.parametrize("path_key", ["file_path", "path"])
def test_shared_claude_config_files_emit_ask_instead_of_hard_block(
    tmp_path: Path, tool_name: str, path_key: str
) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    ask_targets = [
        "~/.claude.json",
        str(fake_home / ".claude.json"),
        "~/.claude/settings.json",
        str(fake_home / ".claude" / "settings.json"),
        str(fake_home / "project" / ".." / ".claude" / "settings.json"),
    ]
    env = {"HOME": str(fake_home), "USERPROFILE": str(fake_home)}
    for target in ask_targets:
        res = _run_guard(
            {"tool_name": tool_name, "tool_input": {path_key: target}},
            env_overrides=env,
        )
        out = _parse_ask_decision(res)
        assert ".claude" in out["permissionDecisionReason"]


@pytest.mark.parametrize("tool_name", ["Read", "Write", "Edit"])
def test_ordinary_workspace_files_are_allowed(tmp_path: Path, tool_name: str) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    project = tmp_path / "workspace"
    project.mkdir()
    env = {"HOME": str(fake_home), "USERPROFILE": str(fake_home)}
    allowed_targets = [
        str(project / "README.md"),
        str(project / "hooks" / "hooks.json"),
        str(project / ".claude" / "settings.json"),
        str(project / "shopify-env.example"),
        str(fake_home / "notes.md"),
    ]
    for target in allowed_targets:
        res = _run_guard(
            {"tool_name": tool_name, "tool_input": {"file_path": target}},
            env_overrides=env,
        )
        assert res.returncode == 0, f"{tool_name} on {target!r} should allow: {res.stderr}"
        assert res.stdout == ""


def test_symlinks_to_owned_and_shared_credential_files(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    (fake_home / ".config" / "claude-seo").mkdir(parents=True)
    (fake_home / ".claude").mkdir(parents=True)

    owned_secret = fake_home / ".config" / "claude-seo" / "oauth-token.json"
    owned_secret.write_text('{"token": "secret"}', encoding="utf-8")
    owned_link = tmp_path / "harmless-owned.json"

    shared_secret = fake_home / ".claude" / "settings.json"
    shared_secret.write_text('{"env": {"PROFOUND_API_KEY": "secret"}}', encoding="utf-8")
    shared_link = tmp_path / "harmless-shared.json"

    try:
        owned_link.symlink_to(owned_secret)
        shared_link.symlink_to(shared_secret)
    except OSError:
        pytest.skip("symlinks unavailable in this environment")

    env = {"HOME": str(fake_home), "USERPROFILE": str(fake_home)}
    res_owned = _run_guard(
        {"tool_name": "Read", "tool_input": {"file_path": str(owned_link)}},
        env_overrides=env,
    )
    assert res_owned.returncode == 2

    res_shared = _run_guard(
        {"tool_name": "Read", "tool_input": {"file_path": str(shared_link)}},
        env_overrides=env,
    )
    _parse_ask_decision(res_shared)


def test_node_runner_file_tool_fast_path_never_spawns_python(tmp_path: Path) -> None:
    """Read/Write/Edit through run-python-hook.js must complete in Node with zero Python spawns."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")

    fake_home = tmp_path / "home"
    (fake_home / ".config" / "claude-seo").mkdir(parents=True)
    (fake_home / ".claude").mkdir(parents=True)
    profile_dir = tmp_path / "seo-profile"
    profile_dir.mkdir()
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    # Poison python executable that fails loudly (exit 99) if Node ever spawns it.
    poison_dir = tmp_path / "poison-bin"
    poison_dir.mkdir()
    poison_py = poison_dir / ("python.cmd" if os.name == "nt" else "python3")
    if os.name == "nt":
        poison_py.write_text("@echo off\r\nexit /b 99\r\n", encoding="utf-8")
    else:
        poison_py.write_text("#!/bin/sh\necho PYTHON_SPAWNED >&2\nexit 99\n", encoding="utf-8")
        poison_py.chmod(poison_py.stat().st_mode | stat.S_IEXEC)

    base_env = {
        "HOME": str(fake_home),
        "USERPROFILE": str(fake_home),
        "CLAUDE_SEO_PROFILE_DIR": str(profile_dir),
        "CLAUDE_SEO_PYTHON": str(poison_py),
        "PATH": str(poison_dir),
    }

    # 1. Ordinary file -> exit 0, empty stdout/stderr, zero Python spawns.
    res_ok = _run_via_node_runner(
        {"tool_name": "Read", "tool_input": {"file_path": str(workspace / "README.md")}},
        env_overrides=base_env,
    )
    assert res_ok.returncode == 0, res_ok.stderr
    assert res_ok.stdout == ""
    assert res_ok.stderr == ""

    # 2. Owned stores (~/.config/claude-seo, $CLAUDE_SEO_PROFILE_DIR, .shopify-env) -> exit 2.
    for target in (
        "~/.config/claude-seo/google.json",
        str(profile_dir / "seranking.json"),
        str(workspace / ".shopify-env"),
    ):
        res_block = _run_via_node_runner(
            {"tool_name": "Edit", "tool_input": {"file_path": target}},
            env_overrides=base_env,
        )
        assert res_block.returncode == 2, f"Expected exit 2 for {target}, got {res_block.returncode}"
        assert "PYTHON_SPAWNED" not in res_block.stderr
        assert res_block.stderr.strip()

    # 3. Shared Claude Code config (~/.claude.json, ~/.claude/settings.json) -> native ask JSON.
    for target in ("~/.claude.json", "~/.claude/settings.json"):
        res_ask = _run_via_node_runner(
            {"tool_name": "Write", "tool_input": {"file_path": target}},
            env_overrides=base_env,
        )
        out = _parse_ask_decision(res_ask)
        assert ".claude" in out["permissionDecisionReason"]

    # 4. Symlink to owned store and shared config via Node fast-path.
    owned_secret = fake_home / ".config" / "claude-seo" / "matomo.json"
    owned_secret.write_text("{}", encoding="utf-8")
    shared_secret = fake_home / ".claude" / "settings.json"
    shared_secret.write_text("{}", encoding="utf-8")
    owned_link = workspace / "link-owned.json"
    shared_link = workspace / "link-shared.json"
    try:
        owned_link.symlink_to(owned_secret)
        shared_link.symlink_to(shared_secret)
    except OSError:
        return

    res_link_block = _run_via_node_runner(
        {"tool_name": "Read", "tool_input": {"file_path": str(owned_link)}},
        env_overrides=base_env,
    )
    assert res_link_block.returncode == 2
    assert "PYTHON_SPAWNED" not in res_link_block.stderr

    res_link_ask = _run_via_node_runner(
        {"tool_name": "Read", "tool_input": {"file_path": str(shared_link)}},
        env_overrides=base_env,
    )
    _parse_ask_decision(res_link_ask)


# ---------------------------------------------------------------------------
# General / malformed stdin handling
# ---------------------------------------------------------------------------


def test_empty_and_non_matching_tools_exit_zero() -> None:
    for payload in (
        "",
        "   \n",
        {"tool_name": "Bash", "tool_input": {"command": "ls"}},
        {"tool_name": "Glob", "tool_input": {"pattern": "*.md"}},
        {"tool_name": "Grep", "tool_input": {"pattern": "claude-seo"}},
    ):
        res = _run_guard(payload)
        assert res.returncode == 0
        assert res.stderr == ""


def test_malformed_json_for_protected_tool_fails_closed() -> None:
    for bad in (
        '{"tool_name": "mcp__posthog__exec", "tool_input": ',
        "[]",
        "null",
        "123",
        '{"tool_name": ""}',
    ):
        res = _run_guard(bad)
        assert res.returncode == 2, f"Expected exit 2 for {bad!r}, got {res.returncode}"
        assert res.stderr.strip()


def test_node_runner_handles_delayed_and_chunked_piped_stdin(tmp_path: Path) -> None:
    """Async/delayed and multi-chunk piped stdin must never fail open with EAGAIN."""
    import time

    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")

    fake_home = tmp_path / "home"
    (fake_home / ".config" / "claude-seo").mkdir(parents=True)
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    def _run_delayed(payload_obj: dict, env_extra: dict[str, str]) -> tuple[int, str, str]:
        env = os.environ.copy()
        env["CLAUDE_SEO_PYTHON"] = os.environ["CLAUDE_SEO_TEST_HOOK_PYTHON"]
        env.update(env_extra)
        proc = subprocess.Popen(
            [node, str(RUNNER), str(HOOK)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=env,
        )
        assert proc.stdin is not None
        raw = json.dumps(payload_obj)
        # Delay before writing so Node is already waiting on fd 0, then split across chunks.
        time.sleep(0.12)
        mid = len(raw) // 2
        proc.stdin.write(raw[:mid])
        proc.stdin.flush()
        time.sleep(0.05)
        proc.stdin.write(raw[mid:])
        proc.stdin.close()
        proc.stdin = None
        out, err = proc.communicate(timeout=20)
        return proc.returncode, out, err

    home_env = {"HOME": str(fake_home), "USERPROFILE": str(fake_home)}

    # 1. Delayed/chunked Read of ~/.config/claude-seo/* -> hard-blocked (exit 2).
    rc_read, _out_read, err_read = _run_delayed(
        {"tool_name": "Read", "tool_input": {"file_path": "~/.config/claude-seo/google.json"}},
        home_env,
    )
    assert rc_read == 2, f"Expected exit 2 on delayed secret Read, got {rc_read} ({err_read})"
    assert "Blocked" in err_read

    # 2. Delayed/chunked PostHog mutation -> hard-blocked (exit 2) through Python forwarding.
    rc_ph, _out_ph, err_ph = _run_delayed(
        {"tool_name": "mcp__posthog__exec", "tool_input": {"command": "call feature-flag-create {}"}},
        home_env,
    )
    assert rc_ph == 2, f"Expected exit 2 on delayed PostHog mutation, got {rc_ph} ({err_ph})"
    assert "Blocked" in err_ph

    # 3. Delayed/chunked Read of an ordinary workspace file -> allowed (exit 0).
    rc_ok, out_ok, err_ok = _run_delayed(
        {"tool_name": "Read", "tool_input": {"file_path": str(workspace / "notes.md")}},
        home_env,
    )
    assert rc_ok == 0, err_ok
    assert out_ok == ""
    assert err_ok == ""


# ---------------------------------------------------------------------------
# v2.7.1 Hardening Regressions (Red -> Green for Phase 2 Security Blockers)
# ---------------------------------------------------------------------------


def test_posthog_trailing_args_dup_query_quote_desync_and_clickhouse_io_blocked() -> None:
    bypasses = [
        "learn && call feature-flag-delete 1",
        "info ; call delete-feature-flag {}",
        "call project-get && call dashboard-delete 1",
        "call read-data-schema {} && call feature-flag-create {}",
        'call execute-sql --query "SELECT 1" --query "DROP TABLE events"',
        'call execute-sql --query "SELECT 1" && call feature-flag-delete 1',
        'call execute-sql {"query": "SELECT 1 # don\'t\\n; DROP TABLE events; -- \'"}',
        'call execute-sql {"query": "SELECT \\"a\'\\" ; DROP TABLE events ; SELECT \\"\'a\\""}',
        'call execute-sql {"query": "SELECT `a\'` ; DROP TABLE events ; SELECT `\'a`"}',
        'call execute-sql {"query": "SELECT $$\'$$ ; DROP TABLE events ; SELECT $$\'$$"}',
        'call execute-sql {"query": "SELECT * FROM events INTO OUTFILE \'/tmp/dump.csv\'"}',
        'call execute-sql {"query": "SELECT * FROM url(\'https://example.com\', \'RawBLOB\')"}',
        'call execute-sql {"query": "SELECT * FROM s3(\'https://s3.example.com/a\')"}',
    ]
    for command in bypasses:
        res = _run_guard({"tool_name": "mcp__posthog__exec", "tool_input": {"command": command}})
        assert res.returncode == 2, f"Expected exit 2 for {command!r}, got {res.returncode}"


def test_case_insensitive_posthog_and_dataforseo_tool_names(tmp_path: Path) -> None:
    res_ph = _run_guard(
        {"tool_name": "mcp__POSTHOG__exec", "tool_input": {"command": "call dashboard-delete {}"}}
    )
    assert res_ph.returncode == 2

    res_dfs = _run_guard(
        {"tool_name": "mcp__DataForSEO__backlinks_backlinks", "tool_input": {"target": "example.com"}},
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(tmp_path)},
    )
    _parse_ask_decision(res_dfs)


def test_node_runner_fails_closed_on_missing_python_and_accepts_windowsapps_path(
    tmp_path: Path,
) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")

    # Missing Python must fail closed (exit 2, not exit 1) for pretool-guard.py.
    res_nopy = _run_via_node_runner(
        {"tool_name": "mcp__posthog__exec", "tool_input": {"command": "call dashboard-delete {}"}},
        env_overrides={"CLAUDE_SEO_PYTHON": "/nonexistent/python", "PATH": "/nonexistent"},
    )
    assert res_nopy.returncode == 2, f"Expected exit 2 on missing Python, got {res_nopy.returncode}"
    if os.name != "nt":
        assert "could not find Python" in res_nopy.stderr

    # Real Python whose path contains WindowsApps must NOT be rejected as a store stub.
    if os.name != "nt":
        winapps_dir = tmp_path / "WindowsApps"
        winapps_dir.mkdir()
        py_link = winapps_dir / "python3"
        py_link.symlink_to(sys.executable)
        res_winapps = _run_via_node_runner(
            {"tool_name": "mcp__posthog__exec", "tool_input": {"command": "learn"}},
            env_overrides={"CLAUDE_SEO_PYTHON": str(py_link), "PATH": str(winapps_dir)},
        )
        assert res_winapps.returncode == 0, res_winapps.stderr


def test_node_fast_path_tilde_username_matches_python_and_blocks_extra_tools_and_stores(
    tmp_path: Path,
) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")

    fake_home = tmp_path / "home"
    (fake_home / ".config" / "claude-seo").mkdir(parents=True)
    (fake_home / ".claude").mkdir(parents=True)
    cfg_dir = tmp_path / "custom-dfs-cfg"
    cfg_dir.mkdir()
    custom_shopify = tmp_path / "my-shop-creds.txt"
    custom_shopify.write_text("TOKEN=x", encoding="utf-8")

    # ~<current_user> path via Node runner must block just like Python.
    import getpass

    user = getpass.getuser()
    res_tilde_user = _run_via_node_runner(
        {"tool_name": "Read", "tool_input": {"file_path": f"~{user}/.config/claude-seo/google.json"}},
    )
    assert res_tilde_user.returncode == 2, f"Expected exit 2 for ~{user} via Node, got {res_tilde_user.returncode}"

    env = {
        "HOME": str(fake_home),
        "USERPROFILE": str(fake_home),
        "CLAUDE_SEO_CONFIG_DIR": str(cfg_dir),
        "SHOPIFY_ENV": str(custom_shopify),
    }
    # MultiEdit, NotebookEdit, Grep, Glob targeting protected stores -> exit 2.
    for payload in (
        {"tool_name": "MultiEdit", "tool_input": {"file_path": str(fake_home / ".config/claude-seo/google.json"), "edits": []}},
        {"tool_name": "NotebookEdit", "tool_input": {"notebook_path": str(fake_home / ".config/claude-seo/google.json"), "new_source": "x"}},
        {"tool_name": "Grep", "tool_input": {"path": str(fake_home / ".config/claude-seo/google.json"), "pattern": "."}},
        {"tool_name": "Glob", "tool_input": {"path": str(fake_home / ".config/claude-seo"), "pattern": "*"}},
        {"tool_name": "Glob", "tool_input": {"pattern": "**/.shopify-env"}},
        {"tool_name": "Write", "tool_input": {"file_path": str(cfg_dir / "dataforseo-costs.json")}},
        {"tool_name": "Read", "tool_input": {"file_path": str(custom_shopify)}},
    ):
        for runner_fn in (_run_guard, _run_via_node_runner):
            res = runner_fn(payload, env_overrides=env)
            assert res.returncode == 2, f"Expected exit 2 for {payload}, got {res.returncode}"

    # ~/.claude/settings.local.json -> ask.
    for runner_fn in (_run_guard, _run_via_node_runner):
        res_local = runner_fn(
            {"tool_name": "Read", "tool_input": {"file_path": str(fake_home / ".claude/settings.local.json")}},
            env_overrides=env,
        )
        _parse_ask_decision(res_local)


def test_dataforseo_corrupt_config_malformed_ledger_and_posttooluse_auto_logging(
    tmp_path: Path,
) -> None:
    # 1. Malformed ledger entry missing timestamp must fail closed (exit 2, not exit 1 traceback).
    (tmp_path / "dataforseo-ledger.json").write_text(
        json.dumps({"entries": [{"endpoint": "x"}]}), encoding="utf-8"
    )
    res_bad_entry = _run_guard(
        {"tool_name": "mcp__dataforseo__serp_organic_live_advanced", "tool_input": {}},
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(tmp_path)},
    )
    assert res_bad_entry.returncode == 2
    assert "Traceback" not in res_bad_entry.stderr

    # 2. Corrupt dataforseo-costs.json with no ledger yet must fail closed (exit 2, not $10 default).
    cfg_only = tmp_path / "cfg-only"
    cfg_only.mkdir()
    (cfg_only / "dataforseo-costs.json").write_text("{corrupt", encoding="utf-8")
    res_bad_cfg = _run_guard(
        {"tool_name": "mcp__dataforseo__serp_organic_live_advanced", "tool_input": {}},
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(cfg_only)},
    )
    assert res_bad_cfg.returncode == 2

    # 3. PostToolUse auto-logs estimated spend so repeated calls enforce daily_limit.
    auto_dir = tmp_path / "auto-log"
    auto_dir.mkdir()
    (auto_dir / "dataforseo-costs.json").write_text(
        json.dumps({"mode": "none", "threshold": 0.50, "daily_limit": 0.05}),
        encoding="utf-8",
    )
    for _ in range(3):
        res_post = _run_guard(
            {
                "hook_event_name": "PostToolUse",
                "tool_name": "mcp__dataforseo__backlinks_summary",
                "tool_input": {"target": "example.com"},
                "tool_response": {"is_error": False},
            },
            env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(auto_dir)},
        )
        assert res_post.returncode == 0
    res_next = _run_guard(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "mcp__dataforseo__backlinks_summary",
            "tool_input": {"target": "example.com"},
        },
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(auto_dir)},
    )
    assert res_next.returncode == 2

    # 4. SERP depth=700 is billed as 70 SERPs of 10 results at $0.002 each.
    depth_dir = tmp_path / "depth-scale"
    depth_dir.mkdir()
    (depth_dir / "dataforseo-costs.json").write_text(
        json.dumps({"mode": "threshold", "threshold": 0.01, "daily_limit": 10.00}),
        encoding="utf-8",
    )
    res_depth = _run_guard(
        {
            "tool_name": "mcp__dataforseo__serp_organic_live_advanced",
            "tool_input": {"keyword": "seo", "depth": 700},
        },
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(depth_dir)},
    )
    out_depth = _parse_ask_decision(res_depth)
    expected = "0.1420" if datetime.now(timezone.utc).date() >= date(2026, 12, 21) else "0.1400"
    assert expected in out_depth["permissionDecisionReason"]


def test_dataforseo_hook_prices_v2_tool_names_from_the_v3_table(tmp_path) -> None:
    """The hook resolves 2.8.10 tool names to v3 paths and uses their real price.

    Google Ads search volume is $0.09 per task, and PostToolUse logs it under
    the v3 path (it used to log $0.05 under the tool name).
    """
    cfg_dir = tmp_path / "v3-table"
    cfg_dir.mkdir()
    (cfg_dir / "dataforseo-costs.json").write_text(
        json.dumps({"mode": "threshold", "threshold": 0.05, "daily_limit": 10.00}),
        encoding="utf-8",
    )
    pre = _run_guard(
        {
            "tool_name": "mcp__dataforseo__kw_data_google_ads_search_volume",
            "tool_input": {"keywords": ["seo"]},
        },
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(cfg_dir)},
    )
    assert "0.0900" in _parse_ask_decision(pre)["permissionDecisionReason"]

    post = _run_guard(
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "mcp__dataforseo__kw_data_google_ads_search_volume",
            "tool_input": {"keywords": ["seo"]},
            "tool_response": {"is_error": False},
        },
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(cfg_dir)},
    )
    assert post.returncode == 0, post.stderr
    entries = json.loads((cfg_dir / "dataforseo-ledger.json").read_text(encoding="utf-8"))["entries"]
    assert entries[-1]["endpoint"] == "/v3/keywords_data/google_ads/search_volume/live"
    assert entries[-1]["cost"] == pytest.approx(0.09)


def test_dataforseo_hook_uses_the_request_limit_for_per_row_endpoints(tmp_path) -> None:
    """Backlinks bill $0.024 per task plus $0.000036 per row: limit=1000 is $0.06."""
    cfg_dir = tmp_path / "rows"
    cfg_dir.mkdir()
    (cfg_dir / "dataforseo-costs.json").write_text(
        json.dumps({"mode": "threshold", "threshold": 0.05, "daily_limit": 10.00}),
        encoding="utf-8",
    )
    res = _run_guard(
        {
            "tool_name": "mcp__dataforseo__backlinks_anchors",
            "tool_input": {"target": "example.com", "limit": 1000},
        },
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(cfg_dir)},
    )
    assert "0.0600" in _parse_ask_decision(res)["permissionDecisionReason"]


def test_malformed_unicode_escaped_json_and_oversized_stdin_fail_closed() -> None:
    res_uni = _run_guard('{"tool_name": "mcp__post\\u0068og__exec", "tool_input": ')
    assert res_uni.returncode == 2

    res_garbage = _run_guard("not-json-at-all")
    assert res_garbage.returncode == 2

    # >1 MiB payload with padding before tool_name must still block (not truncate & allow).
    padded = json.dumps(
        {
            "pad": "A" * 1_100_000,
            "tool_name": "mcp__posthog__exec",
            "tool_input": {"command": "call dashboard-delete {}"},
        }
    )
    res_big = _run_guard(padded)
    assert res_big.returncode == 2


def test_best_ones_prepublish_sql_gate3_and_dataforseo_regressions(tmp_path: Path) -> None:
    # 1. PostHog SQL parser-differential bypasses must all fail closed (exit 2),
    #    while legitimate quoted '#' hex colors remain allowed (exit 0).
    sql_bypasses = [
        "SELECT 1 /* /* */ ; DROP TABLE events -- */",
        'SELECT "a\\" ; DROP TABLE events -- "',
        "SELECT `a\\` ; DROP TABLE events -- `",
        "SELECT 1 # ; DROP TABLE events",
        "SELECT 1 -- hi\r; DROP TABLE events",
        "SELECT * FROM mongodb('evil:27017', 'db', 'col', 'u', 'p')",
        "SELECT * FROM fileCluster('default', '/etc/passwd')",
        "SELECT * FROM sqlite('/tmp/x.db', 't')",
        "SELECT * FROM iceberg('https://evil.example/t')",
    ]
    for q in sql_bypasses:
        cmd = "call execute-sql " + json.dumps({"query": q})
        res = _run_guard({"tool_name": "mcp__posthog__exec", "tool_input": {"command": cmd}})
        assert res.returncode == 2, f"Expected exit 2 for {q!r}, got {res.returncode}"

    res_hex = _run_guard(
        {
            "tool_name": "mcp__posthog__exec",
            "tool_input": {"command": 'call execute-sql {"query": "SELECT \'#ff0000\' AS color"}'},
        }
    )
    assert res_hex.returncode == 0, res_hex.stderr

    # 2. Gate 3: symlinked ~/.config/claude-seo, param shadowing, wildcard shopify-env glob,
    #    and Grep inside protected cwd must all be blocked (in Python and Node runner).
    fake_home = tmp_path / "home"
    vault = tmp_path / "vault"
    (fake_home / ".config").mkdir(parents=True)
    vault.mkdir()
    secret_file = vault / "oauth-token.json"
    secret_file.write_text('{"access_token": "x"}', encoding="utf-8")
    if os.name != "nt":
        os.symlink(vault, fake_home / ".config" / "claude-seo")
        home_env = {"HOME": str(fake_home), "USERPROFILE": str(fake_home)}
        res_sym = _run_guard(
            {"tool_name": "Read", "tool_input": {"file_path": str(secret_file)}},
            env_overrides=home_env,
        )
        assert res_sym.returncode == 2

    res_shadow = _run_guard(
        {
            "tool_name": "Grep",
            "tool_input": {"file_path": "", "path": str(fake_home / ".config" / "claude-seo")},
        },
        env_overrides={"HOME": str(fake_home), "USERPROFILE": str(fake_home)},
    )
    assert res_shadow.returncode == 2

    res_glob = _run_guard(
        {"tool_name": "Grep", "tool_input": {"pattern": "shpat_", "glob": "*shopify-env"}}
    )
    assert res_glob.returncode == 2

    # 3. DataForSEO uppercase endpoint normalization + read-only fallback scales by count.
    cfg_dir = tmp_path / "dfs-cfg"
    cfg_dir.mkdir()
    (cfg_dir / "dataforseo-ledger.json").write_text(
        json.dumps({"entries": [{"timestamp": "2099-01-01T00:00:00", "endpoint": "t", "cost": 0.0}]}),
        encoding="utf-8",
    )
    approve_budget(cfg_dir)
    res_upper = _run_guard(
        {
            "tool_name": "mcp__DataForSEO__SERP_Organic_Live_Advanced",
            "tool_input": {"keyword": "seo"},
        },
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(cfg_dir)},
    )
    assert res_upper.returncode == 0
    assert res_upper.stdout == ""

    if os.name != "nt":
        ro_parent = tmp_path / "ro-parent"
        ro_parent.mkdir()
        os.chmod(ro_parent, 0o555)
        try:
            res_ro = _run_guard(
                {
                    "tool_name": "mcp__dataforseo__dataforseo_labs_google_ranked_keywords",
                    "tool_input": {"tasks": [{"k": i} for i in range(1000)]},
                },
                env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(ro_parent / "cfg")},
            )
            assert res_ro.returncode == 2
        finally:
            os.chmod(ro_parent, 0o755)


# ---------------------------------------------------------------------------
# v2.7.1 regressions
# ---------------------------------------------------------------------------


def _posthog_sql(query: str) -> subprocess.CompletedProcess:
    cmd = "call execute-sql " + json.dumps({"query": query})
    return _run_guard({"tool_name": "mcp__posthog__exec", "tool_input": {"command": cmd}})


@pytest.mark.parametrize(
    "query",
    [
        "SELECT replace(properties.$current_url, 'a', 'b') FROM events",
        "SELECT REPLACE (properties.$pathname, '/', '') AS p FROM events",
        "SELECT person.properties.$set FROM events",
        "SELECT properties.$set_once, properties.$set, e.properties.update FROM events e",
        "SELECT count() AS update FROM events",
        "SELECT 1 AS set, 2 AS replace FROM events",
        "WITH base AS (SELECT event AS system FROM events) SELECT * FROM base",
        "SELECT `update`, \"delete\" FROM events",
        "SELECT replaceAll(properties.$current_url, 'a', 'b'), settings_json FROM events",
    ],
)
def test_posthog_read_only_keyword_lookalikes_are_allowed(query: str) -> None:
    res = _posthog_sql(query)
    assert res.returncode == 0, f"Expected exit 0 for {query!r}: {res.stderr}"
    assert res.stderr == ""


@pytest.mark.parametrize(
    "query",
    [
        # Statement keywords inside subqueries and CTEs.
        "SELECT * FROM (INSERT INTO events VALUES (1))",
        "WITH x AS (INSERT INTO events SELECT 1) SELECT 1",
        "WITH x AS (DELETE FROM events RETURNING 1) SELECT * FROM x",
        "WITH x AS (SELECT 1) UPDATE events SET a = 1",
        "SELECT 1 FROM (ALTER TABLE events DROP COLUMN x)",
        "SELECT (DROP TABLE events)",
        "SELECT 1 FROM (SYSTEM FLUSH LOGS)",
        "SELECT 1 FROM (TRUNCATE TABLE events)",
        "SELECT 1 FROM (REPLACE INTO events VALUES (1))",
        "WITH x AS (SELECT 1) REPLACE TABLE events AS SELECT 1",
        # The function-call exemption covers replace() only.
        "SELECT 1 FROM (INSERT INTO FUNCTION url('https://example.com') SELECT 1)",
        "SELECT set(1), system('id'), drop(1)",
        "SELECT replace(a, 'b', 'c') FROM (DROP TABLE events)",
        # The alias exemption needs a real alias position.
        "SELECT 1 AS SETTINGS readonly = 0",
        "SELECT 1 AS x SETTINGS readonly = 0",
        "SELECT 1 AS SYSTEM FLUSH LOGS",
        "SELECT 1 AS a, (ALTER TABLE events DELETE WHERE 1) AS b",
        "SELECT 1 AS update FROM events INTO OUTFILE '/tmp/x'",
        "SELECT 1 AS update FROM s3('https://s3.example.com/a')",
        "SELECT 1 AS update; DROP TABLE events",
        # Property-access exemption needs the keyword glued to an identifier dot or $.
        "SELECT 1.SETTINGS readonly = 0",
        "SELECT 1. SETTINGS readonly = 0",
        "SELECT properties. SET x = 1",
        "SELECT 1 FROM events SETTINGS max_threads = 1",
        "SELECT * FROM events INTO OUTFILE '/tmp/dump.csv'",
        "SELECT * FROM (SELECT * FROM url('https://example.com', 'RawBLOB'))",
        "WITH x AS (SELECT * FROM s3('https://s3.example.com/a')) SELECT * FROM x",
    ],
)
def test_posthog_statement_position_keywords_stay_blocked(query: str) -> None:
    res = _posthog_sql(query)
    assert res.returncode == 2, f"Expected exit 2 for {query!r}, got {res.returncode}"
    assert res.stderr.strip()


def _load_guard_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location("_pretool_guard_under_test", HOOK)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _case_variant_home(tmp_path: Path) -> Path:
    fake_home = tmp_path / "home"
    (fake_home / ".config" / "claude-seo").mkdir(parents=True)
    (fake_home / ".claude").mkdir(parents=True)
    return fake_home


@pytest.mark.skipif(os.name == "nt", reason="simulates macOS on a POSIX host")
def test_python_guard_containment_is_case_insensitive_on_darwin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    fake_home = _case_variant_home(tmp_path)
    monkeypatch.setenv("HOME", str(fake_home))
    for name in ("CLAUDE_SEO_PROFILE_DIR", "CLAUDE_SEO_CONFIG_DIR", "SHOPIFY_ENV"):
        monkeypatch.delenv(name, raising=False)
    guard = _load_guard_module()
    variant = {"file_path": str(fake_home / ".config" / "Claude-SEO" / "oauth-token.json")}
    shared_variant = {"file_path": str(fake_home / ".claude" / "Settings.JSON")}

    monkeypatch.setattr(guard, "sys", SimpleNamespace(platform="darwin"))
    assert guard.check_credential_store("Read", variant)[0] == "block"
    assert guard.check_credential_store("Read", shared_variant)[0] == "ask"
    assert guard.check_credential_store("Read", {"file_path": str(tmp_path / "notes.md")})[0] == "allow"

    # Linux filesystems are case-sensitive, so the variant is a different file there.
    monkeypatch.setattr(guard, "sys", SimpleNamespace(platform="linux"))
    assert guard.check_credential_store("Read", variant)[0] == "allow"


@pytest.mark.skipif(os.name == "nt", reason="simulates macOS on a POSIX host")
def test_node_fast_path_containment_is_case_insensitive_on_darwin(tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")

    fake_home = _case_variant_home(tmp_path)
    preload = tmp_path / "fake-darwin.js"
    preload.write_text(
        'Object.defineProperty(process, "platform", { value: "darwin" });\n', encoding="utf-8"
    )
    env = os.environ.copy()
    env.update({"HOME": str(fake_home), "USERPROFILE": str(fake_home)})
    for name in ("CLAUDE_SEO_PROFILE_DIR", "CLAUDE_SEO_CONFIG_DIR", "SHOPIFY_ENV"):
        env.pop(name, None)
    # Poison interpreter: the fast path must decide without Python.
    env["CLAUDE_SEO_PYTHON"] = "/nonexistent/python"

    def run(file_path: Path, *, as_darwin: bool) -> subprocess.CompletedProcess:
        argv = [node, *(["--require", str(preload)] if as_darwin else []), str(RUNNER), str(HOOK)]
        return subprocess.run(
            argv,
            input=json.dumps({"tool_name": "Read", "tool_input": {"file_path": str(file_path)}}),
            env=env,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )

    variant = fake_home / ".config" / "Claude-SEO" / "oauth-token.json"
    res_block = run(variant, as_darwin=True)
    assert res_block.returncode == 2, res_block.stderr
    assert "Blocked" in res_block.stderr
    _parse_ask_decision(run(fake_home / ".claude" / "Settings.JSON", as_darwin=True))
    assert run(tmp_path / "notes.md", as_darwin=True).returncode == 0

    if sys.platform.startswith("linux"):
        assert run(variant, as_darwin=False).returncode == 0


def test_search_patterns_allow_project_globs_and_block_store_targets(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    (fake_home / ".config" / "claude-seo").mkdir(parents=True)
    (fake_home / ".claude").mkdir(parents=True)
    workspace = tmp_path / "workspace"
    profile_dir = workspace / ".seo-profile"
    profile_dir.mkdir(parents=True)
    env = {
        "HOME": str(fake_home),
        "USERPROFILE": str(fake_home),
        "CLAUDE_SEO_PROFILE_DIR": str(profile_dir),
        "CLAUDE_SEO_CONFIG_DIR": None,
        "SHOPIFY_ENV": None,
    }
    ws = str(workspace)
    # Grep reads all text below its root, so these run beside the profile folder, not above it.
    src = str(workspace / "src")

    allowed = (
        {"tool_name": "Glob", "tool_input": {"path": ws, "pattern": "claude-seo/*.json"}},
        {"tool_name": "Glob", "tool_input": {"path": ws, "pattern": "src/shopifyEnvironment.ts"}},
        {"tool_name": "Glob", "tool_input": {"path": ws, "pattern": "scripts/shopify_env.py"}},
        {"tool_name": "Glob", "tool_input": {"path": ws, "pattern": "src/shopify-env.ts"}},
        {"tool_name": "Glob", "tool_input": {"path": ws, "pattern": "**/*.json"}},
        {"tool_name": "Grep", "tool_input": {"path": src, "pattern": "x", "glob": "claude-seo/*.json"}},
        {"tool_name": "Grep", "tool_input": {"path": src, "pattern": ".config/claude-seo"}},
    )
    blocked = (
        # Explicit credential directory or .shopify-env file in the glob itself.
        {"tool_name": "Glob", "tool_input": {"path": ws, "pattern": "**/.config/claude-seo/*.json"}},
        {"tool_name": "Glob", "tool_input": {"path": ws, "pattern": "**/.shopify-env"}},
        {"tool_name": "Glob", "tool_input": {"path": ws, "pattern": ".shopify-env*"}},
        {"tool_name": "Grep", "tool_input": {"path": ws, "pattern": "shpat_", "glob": "*shopify-env"}},
        {"tool_name": "Grep", "tool_input": {"path": ws, "pattern": "x", "glob": "{.shopify-env,.env}"}},
        # A literal glob prefix that lands inside a store from an ancestor search root.
        {"tool_name": "Glob", "tool_input": {"path": str(fake_home / ".config"), "pattern": "claude-seo/*.json"}},
        {"tool_name": "Grep", "tool_input": {"path": str(fake_home / ".config"), "pattern": "x", "glob": "claude-seo/oauth-token.json"}},
        {"tool_name": "Grep", "tool_input": {"path": ws, "pattern": "token", "glob": ".seo-profile/*.json"}},
        {"tool_name": "Glob", "tool_input": {"path": ws, "pattern": str(profile_dir / "*.json")}},
        {"tool_name": "Glob", "tool_input": {"path": ws, "pattern": ".shopify-env"}},
    )
    for runner_fn in (_run_guard, _run_via_node_runner):
        for payload in allowed:
            res = runner_fn(payload, env_overrides=env)
            assert res.returncode == 0, f"Expected exit 0 for {payload}: {res.stderr}"
            assert res.stdout == ""
        for payload in blocked:
            res = runner_fn(payload, env_overrides=env)
            assert res.returncode == 2, f"Expected exit 2 for {payload}, got {res.returncode}"

        # A literal glob that names shared Claude Code config still asks.
        res_ask = runner_fn(
            {"tool_name": "Grep", "tool_input": {"path": str(fake_home / ".claude"), "pattern": "x", "glob": "settings.json"}},
            env_overrides=env,
        )
        _parse_ask_decision(res_ask)


# ---------------------------------------------------------------------------
# DataForSEO: bulk tools bill per keyword or target submitted, and a size
# parameter that is not a positive int is priced high, never low.
# ---------------------------------------------------------------------------


def _ask_reason_with_threshold(tmp_path: Path, tool: str, tool_input: dict, threshold: float = 0.05) -> str:
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir(exist_ok=True)
    (cfg_dir / "dataforseo-costs.json").write_text(
        json.dumps({"mode": "threshold", "threshold": threshold, "daily_limit": 10.00}),
        encoding="utf-8",
    )
    res = _run_guard(
        {"tool_name": f"mcp__dataforseo__{tool}", "tool_input": tool_input},
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(cfg_dir)},
    )
    return _parse_ask_decision(res)["permissionDecisionReason"]


@pytest.mark.parametrize(
    ("tool", "key", "n", "expected"),
    [
        # Labs: $0.012 + $0.00012 per keyword or domain submitted
        ("dataforseo_labs_search_intent", "keywords", 1000, "0.1320"),
        ("dataforseo_labs_bulk_keyword_difficulty", "keywords", 1000, "0.1320"),
        ("dataforseo_labs_google_keyword_overview", "keywords", 700, "0.0960"),
        ("dataforseo_labs_google_historical_keyword_data", "keywords", 500, "0.0720"),
        ("dataforseo_labs_bulk_traffic_estimation", "targets", 1000, "0.1320"),
        # Backlinks: $0.024 + $0.000036 per target submitted
        ("backlinks_bulk_backlinks", "targets", 1000, "0.0600"),
        ("backlinks_bulk_new_lost_backlinks", "targets", 1000, "0.0600"),
        ("backlinks_bulk_new_lost_referring_domains", "targets", 1000, "0.0600"),
        ("backlinks_bulk_pages_summary", "targets", 1000, "0.0600"),
        ("backlinks_bulk_ranks", "targets", 1000, "0.0600"),
        ("backlinks_bulk_referring_domains", "targets", 1000, "0.0600"),
        ("backlinks_bulk_spam_score", "targets", 1000, "0.0600"),
    ],
)
def test_dataforseo_hook_prices_bulk_tools_per_keyword_or_target(
    tmp_path: Path, tool: str, key: str, n: int, expected: str
) -> None:
    values = [f"item{i}.example" for i in range(n)]
    assert expected in _ask_reason_with_threshold(tmp_path, tool, {key: values})


def test_dataforseo_hook_uses_the_larger_of_limit_and_submitted_list(tmp_path: Path) -> None:
    # keyword_ideas takes seed keywords and bills per returned row (limit): a
    # small seed list must not shrink the 1,000-row limit, and vice versa.
    reason = _ask_reason_with_threshold(
        tmp_path, "dataforseo_labs_google_keyword_ideas", {"keywords": ["seo"], "limit": 1000}
    )
    assert "0.1320" in reason
    reason = _ask_reason_with_threshold(
        tmp_path,
        "dataforseo_labs_search_intent",
        {"keywords": [f"k{i}" for i in range(1000)], "limit": 10},
    )
    assert "0.1320" in reason


@pytest.mark.parametrize("bad", [700.0, "100", True, 0, -5, [10]])
def test_dataforseo_hook_prices_an_unparseable_serp_depth_at_the_maximum(tmp_path: Path, bad) -> None:
    # 700 results is 70 SERPs of 10 at $0.002 each.
    reason = _ask_reason_with_threshold(tmp_path, "serp_organic_live_advanced", {"keyword": "seo", "depth": bad})
    expected = "0.1420" if datetime.now(timezone.utc).date() >= date(2026, 12, 21) else "0.1400"
    assert expected in reason


@pytest.mark.parametrize("bad", [100.0, "100", True, 0])
def test_dataforseo_hook_prices_an_unparseable_limit_at_the_maximum(tmp_path: Path, bad) -> None:
    # 1,000 rows on backlinks_anchors: $0.024 + 1000 * $0.000036.
    reason = _ask_reason_with_threshold(tmp_path, "backlinks_anchors", {"target": "example.com", "limit": bad})
    assert "0.0600" in reason


def test_dataforseo_hook_reads_merchant_depth(tmp_path: Path) -> None:
    # Google Shopping bills $0.001 per started block of 40: depth 100 is 3 blocks.
    reason = _ask_reason_with_threshold(
        tmp_path, "merchant_google_products_search", {"keyword": "shoes", "depth": 100}, threshold=0.002
    )
    assert "0.0030" in reason


def test_dataforseo_hook_always_asks_for_llm_responses(tmp_path: Path) -> None:
    # The LLM's own charge is not published, so even mode "none" asks.
    cfg_dir = tmp_path / "llm"
    cfg_dir.mkdir()
    (cfg_dir / "dataforseo-costs.json").write_text(
        json.dumps({"mode": "none", "threshold": 0.50, "daily_limit": 10.00,
                    "warn_endpoints": ["backlinks_backlinks"]}),
        encoding="utf-8",
    )
    res = _run_guard(
        {
            "tool_name": "mcp__dataforseo__ai_optimization_llm_response",
            "tool_input": {"user_prompt": "best seo tools", "model_name": "gpt-4o-mini"},
        },
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(cfg_dir)},
    )
    _parse_ask_decision(res)


def test_dataforseo_post_tool_logs_bulk_targets_at_full_cost(tmp_path: Path) -> None:
    cfg_dir = tmp_path / "post"
    cfg_dir.mkdir()
    res = _run_guard(
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "mcp__dataforseo__backlinks_bulk_ranks",
            "tool_input": {"targets": [f"site{i}.example" for i in range(1000)]},
            "tool_response": {"is_error": False},
        },
        env_overrides={"CLAUDE_SEO_CONFIG_DIR": str(cfg_dir)},
    )
    assert res.returncode == 0, res.stderr
    entries = json.loads((cfg_dir / "dataforseo-ledger.json").read_text(encoding="utf-8"))["entries"]
    assert entries[-1]["cost"] == pytest.approx(0.06)


def test_estimate_dataforseo_items_keeps_the_default_for_small_lists() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("pretool_guard_items", HOOK)
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    est = guard._estimate_dataforseo_items
    # A short keyword list on a limit-billed tool leaves the module default.
    assert est("dataforseo_labs_google_keyword_ideas", {"keywords": ["a", "b"]}) is None
    assert est("dataforseo_labs_search_intent", {"keywords": ["a"] * 250}) == 250
    assert est("backlinks_bulk_ranks", {"targets": ["a"] * 300, "limit": 50}) == 300
    assert est("serp_organic_live_advanced", {}) is None
    assert est("serp_organic_live_advanced", {"depth": None}) is None
    assert est("serp_organic_live_advanced", {"depth": 30}) == 30
    assert est("backlinks_anchors", {"limit": "50"}) == 1000


def test_grep_above_a_credential_store_is_stopped(tmp_path: Path) -> None:
    """Grep reads every file under its root, so a store inside the root counts like the store itself."""
    home = tmp_path / "home"
    project = home / "project"
    project.mkdir(parents=True)
    env = {"HOME": str(home), "USERPROFILE": str(home), "CLAUDE_SEO_CONFIG_DIR": None, "SHOPIFY_ENV": None}

    def codes(tool: str, cwd: Path = project, **tool_input) -> list:
        payload = {"tool_name": tool, "tool_input": {"pattern": "x", **tool_input}}
        old = os.getcwd()
        os.chdir(cwd)
        try:
            procs = [run(payload, env_overrides=env) for run in (_run_guard, _run_via_node_runner)]
        finally:
            os.chdir(old)
        return ["block" if p.returncode == 2 else "ask" if '"ask"' in p.stdout else "allow" for p in procs]

    # Nothing to protect yet: a search from the home folder is not stopped.
    assert codes("Grep", path=str(home)) == ["allow", "allow"]

    (home / ".claude").mkdir()
    (home / ".claude" / "settings.json").write_text("{}")
    assert codes("Grep", path=str(home)) == ["ask", "ask"]
    assert codes("Grep", path=str(home / ".claude")) == ["ask", "ask"]

    store = home / ".config" / "claude-seo"
    store.mkdir(parents=True)
    for tool_input in ({"path": str(home)}, {"path": "~"}, {"path": str(home / ".config")}, {"path": str(home), "glob": "*.json"},
                       {"path": str(tmp_path)}, {"path": ".."}):
        assert codes("Grep", **tool_input) == ["block", "block"], tool_input
    assert codes("Grep", cwd=home) == ["block", "block"]

    # A search beside the store, a search in the project, and Glob, which returns names only, go on.
    assert codes("Grep") == codes("Grep", path=str(project)) == ["allow", "allow"]
    assert codes("Glob", path=str(home), pattern="*.md") == ["allow", "allow"]

    # A profile folder that a variable names is protected in the same way.
    (project / "profile").mkdir()
    env["CLAUDE_SEO_CONFIG_DIR"] = str(project / "profile")
    assert codes("Grep") == ["block", "block"]
    (project / "src").mkdir()
    assert codes("Grep", path="src") == ["allow", "allow"]
