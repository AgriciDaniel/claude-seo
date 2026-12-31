"""Budget instructions for DataForSEO calls delegated without hooks (#617)."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SKILLS = (
    ROOT / "skills/seo-dataforseo/SKILL.md",
    ROOT / "extensions/dataforseo/skills/seo-dataforseo/SKILL.md",
)
AGENTS = (
    ROOT / "agents/seo-dataforseo.md",
    ROOT / "extensions/dataforseo/agents/seo-dataforseo.md",
)


@pytest.mark.parametrize("path", SKILLS, ids=lambda p: str(p.relative_to(ROOT)))
def test_delegation_instructions_cover_the_budget_and_ledger(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    section = text.split("### Delegated calls without hooks", 1)[1].split(
        "**User commands for cost management:**", 1
    )[0]
    for requirement in (
        "no Bash access",
        "--count",
        "--items",
        "keyword/target count",
        "larger applicable value",
        "Do not delegate a blocked call",
        "Stop if a check fails",
        "total_cost_usd",
        "estimated_cost_usd",
        "daily_remaining_usd",
        "user approval",
        "needs_approval",
        "only approved IDs, tool names, exact arguments",
        "requests for additional calls",
        "actual cost",
        "checked estimate",
        "--note",
        "Do not log calls that were never attempted",
        "Checks do not reserve spend",
        "reconcile the attempt and ledger",
    ):
        assert requirement in section, requirement
    assert "do NOT log manually or spend will be double-counted" in text
    assert len(text.splitlines()) < 500


@pytest.mark.parametrize("path", AGENTS, ids=lambda p: str(p.relative_to(ROOT)))
def test_delegated_agent_requires_approved_calls_and_reports_attempts(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    tools = next(line for line in text.splitlines() if line.startswith("tools:"))
    assert "Bash" not in tools
    section = text.split("## Cost Guardrails", 1)[1].split("## Security Rules", 1)[0]
    for requirement in (
        "coverage is\n  unknown",
        "only calls explicitly approved",
        "ID, tool name, exact arguments and repetition count",
        "without making that call",
        "every attempted call, including errors",
        "actual cost if returned",
    ):
        assert requirement in section, requirement
    assert "dataforseo-calls.json" in text
    assert "each ID as attempted before calling" in text


def test_audit_routes_manual_and_maps_delegation_to_the_guardrails() -> None:
    text = (ROOT / "skills/seo-audit/SKILL.md").read_text(encoding="utf-8")
    section = text.split("## DataForSEO Integration (Optional)", 1)[1].split(
        "## Google API Integration", 1
    )[0]
    assert "Delegated calls without hooks" in section
    assert "${CLAUDE_PLUGIN_ROOT}/skills/seo-dataforseo/SKILL.md" in section
    assert "check and approve the" in section
    assert "log attempted costs afterward" in section
    assert "paid maps data" in section
    assert len(text.splitlines()) < 500


def _costs(config_dir: Path, *args: str) -> dict:
    env = {key: value for key, value in os.environ.items() if not key.startswith("DATAFORSEO_")}
    env["CLAUDE_SEO_CONFIG_DIR"] = str(config_dir)
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/dataforseo_costs.py"), *args],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def test_batch_budget_and_retry_use_the_recorded_spend(tmp_path: Path) -> None:
    """Two individually affordable calls can exceed the budget together."""
    _costs(tmp_path, "config", "--mode", "none", "--daily-limit", "0.03")
    endpoint = "dataforseo_labs_google_keyword_suggestions"
    first = _costs(tmp_path, "check", endpoint, "--count", "1", "--items", "100")
    second = _costs(tmp_path, "check", endpoint, "--count", "1", "--items", "100")
    assert first["status"] == second["status"] == "approved"
    assert first["total_cost_usd"] + second["total_cost_usd"] > first["daily_remaining_usd"]
    assert _costs(tmp_path, "check", endpoint, "--count", "2", "--items", "100")["status"] == "blocked"

    # Record one attempted call once; a retry of the original request now blocks.
    logged = _costs(tmp_path, "log", endpoint, str(first["total_cost_usd"]), "--note", "call-1")
    assert logged["entry"]["note"] == "call-1"
    assert _costs(tmp_path, "check", endpoint, "--items", "100")["status"] == "blocked"
    assert _costs(tmp_path, "today")["calls"] == 1

    # A smaller separate request still fits, while an unknown endpoint asks first.
    assert _costs(tmp_path, "check", "on_page_lighthouse")["status"] == "approved"
    unknown = _costs(tmp_path, "check", "unlisted_future_tool")
    assert unknown["status"] == "blocked"  # conservative unknown estimate exceeds the remainder


def test_unknown_endpoint_requires_approval_when_its_estimate_fits(tmp_path: Path) -> None:
    result = _costs(tmp_path, "check", "unlisted_future_tool", "--count", "2")
    assert result["status"] == "needs_approval"
    assert result["approval_reason"] == "unknown_endpoint"
    assert result["estimated_cost_usd"] <= result["daily_remaining_usd"]
