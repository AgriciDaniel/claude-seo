"""
Tests for scripts/dataforseo_costs.py: spend-ledger integrity.

Regression cover for the lost-update race: the ledger used to take its file
lock twice, once to read and once to write, and drop it in between, so two
concurrent `log` calls both read the same ledger and the second overwrote the
first. A budget ledger that quietly under-reports spend is the one thing it
must not do.

Every test runs against an isolated CLAUDE_SEO_CONFIG_DIR, never the real
~/.config/claude-seo/ ledger.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from gate_helpers import plan_of, ticket

_REPO = Path(__file__).resolve().parents[1]
_SCRIPT = _REPO / "scripts" / "dataforseo_costs.py"


def _run(config_dir: Path, *argv: str) -> subprocess.CompletedProcess:
    """Invoke the CLI in a subprocess with an isolated ledger."""
    env = dict(os.environ)
    env["CLAUDE_SEO_CONFIG_DIR"] = str(config_dir)
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *argv],
        capture_output=True,
        text=True,
        env=env,
    )


def _run_approved(config_dir: Path, *argv: str) -> subprocess.CompletedProcess:
    """Make a plan, approve it as the prompt would, and run it once."""
    first = _run(config_dir, *argv)
    if first.returncode != 3:
        return first
    plan_id = plan_of(first.stdout)["plan_id"]
    env = {**os.environ, "CLAUDE_SEO_CONFIG_DIR": str(config_dir), "APPROVAL_TICKET": ticket(plan_id)}
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *argv, "--plan", plan_id], capture_output=True, text=True, env=env
    )


def _entries(config_dir: Path) -> list[dict]:
    return json.loads((config_dir / "dataforseo-ledger.json").read_text())["entries"]


# ---------------------------------------------------------------------------
# concurrency: the reported bug
# ---------------------------------------------------------------------------


def test_concurrent_logs_do_not_lose_entries(tmp_path) -> None:
    """20 concurrent `log` calls must produce exactly 20 entries.

    Fails on the pre-fix code, which loses entries whenever two processes
    interleave their read-modify-write.
    """
    calls = 20
    unit_cost = 0.01

    with ThreadPoolExecutor(max_workers=calls) as pool:
        results = list(
            pool.map(
                lambda i: _run(
                    tmp_path, "log", "serp_organic_live_advanced", str(unit_cost),
                    "--note", f"call-{i}",
                ),
                range(calls),
            )
        )

    failed = [r for r in results if r.returncode != 0]
    assert not failed, f"{len(failed)} log calls failed: {failed[0].stderr}"

    entries = _entries(tmp_path)
    assert len(entries) == calls, (
        f"lost {calls - len(entries)} of {calls} concurrent writes"
    )

    notes = sorted(e["note"] for e in entries)
    assert notes == sorted(f"call-{i}" for i in range(calls)), "entries were clobbered"

    total = sum(e["cost"] for e in entries)
    assert total == pytest.approx(calls * unit_cost), "recorded spend under-reports"


def test_concurrent_log_and_reset_keep_the_ledger_parseable(tmp_path) -> None:
    """Interleaved writers must never leave a torn/unparseable ledger."""
    _run(tmp_path, "log", "serp_organic_live_advanced", "0.01")

    def job(i: int) -> subprocess.CompletedProcess:
        if i % 5 == 4:
            return _run_approved(tmp_path, "reset")
        return _run(tmp_path, "log", "serp_organic_live_advanced", "0.01")

    with ThreadPoolExecutor(max_workers=10) as pool:
        list(pool.map(job, range(10)))

    # The ledger must still be valid JSON with an entries list. Which entries
    # survive depends on reset ordering; that the file parses is the invariant.
    entries = _entries(tmp_path)
    assert isinstance(entries, list)

    result = json.loads(_run(tmp_path, "today").stdout)
    assert result["status"] == "today"


# ---------------------------------------------------------------------------
# durability
# ---------------------------------------------------------------------------


def test_corrupt_ledger_is_not_silently_zeroed(tmp_path) -> None:
    """A truncated ledger must fail closed, not restart the budget at zero.

    The old code caught JSONDecodeError and returned {"entries": []}, so the
    next write persisted an empty ledger and the entire spend history vanished.
    """
    tmp_path.mkdir(parents=True, exist_ok=True)
    ledger = tmp_path / "dataforseo-ledger.json"
    ledger.write_text('{"entries": [{"timestamp": "2026-01-01T00:00:00", "cos')

    result = _run(tmp_path, "log", "serp_organic_live_advanced", "0.01")
    assert result.returncode != 0, "corrupt ledger must not be silently accepted"
    payload = json.loads(result.stdout)
    assert payload["status"] == "error"
    assert "not valid JSON" in payload["message"]

    # The damaged file is left in place for inspection, not overwritten.
    assert ledger.read_text().endswith('"cos')


def test_today_totals_survive_a_write(tmp_path) -> None:
    """Basic round trip: logged spend is reflected in `today`."""
    _run(tmp_path, "log", "on_page_lighthouse", "0.02")
    _run(tmp_path, "log", "on_page_lighthouse", "0.03")

    payload = json.loads(_run(tmp_path, "today").stdout)
    assert payload["total_usd"] == pytest.approx(0.05)
    assert payload["calls"] == 2


def test_ledger_write_is_atomic_no_temp_files_left(tmp_path) -> None:
    """The tempfile used for the atomic replace must not accumulate."""
    for _ in range(5):
        _run(tmp_path, "log", "on_page_lighthouse", "0.02")

    leftovers = list(tmp_path.glob(".dataforseo-ledger.*.tmp"))
    assert leftovers == [], f"temp files left behind: {leftovers}"


# ---------------------------------------------------------------------------
# portability guard
# ---------------------------------------------------------------------------


def test_locking_is_never_disabled_unconditionally() -> None:
    """Guard against the `fcntl = None` regression.

    The module previously ran with no locking at all on Windows. It must now
    fall back to msvcrt and, failing that, refuse to touch the ledger.
    """
    source = _SCRIPT.read_text()
    assert "import msvcrt" in source, "no Windows locking fallback"
    assert "Refusing to touch the spend ledger unlocked" in source, (
        "module must fail closed when no locking primitive is available"
    )


def test_isolated_config_dir_is_honoured(tmp_path) -> None:
    """Tests must never write to the operator's real ledger."""
    _run(tmp_path, "log", "on_page_lighthouse", "0.02")
    assert (tmp_path / "dataforseo-ledger.json").exists()


def test_check_reports_whether_credentials_are_in_env(tmp_path, monkeypatch):
    script = Path(__file__).resolve().parents[1] / "scripts" / "dataforseo_costs.py"
    env = {k: v for k, v in os.environ.items() if not k.startswith("DATAFORSEO_")}
    env["CLAUDE_SEO_CONFIG_DIR"] = str(tmp_path)

    def run(e):
        return json.loads(subprocess.run(
            [sys.executable, str(script), "check", "serp_organic_live_advanced"],
            capture_output=True, text=True, env=e, check=True).stdout)
    assert run(env)["credentials_in_env"] is False
    assert run({**env, "DATAFORSEO_USERNAME": "u", "DATAFORSEO_PASSWORD": "p"})["credentials_in_env"] is True


# ---------------------------------------------------------------------------
# cost table coverage & daily budget enforcement
# ---------------------------------------------------------------------------


def test_every_pinned_mcp_tool_is_present_in_cost_table() -> None:
    """Every tool in the pinned dataforseo-mcp-server@2.8.10 fixture must be priced."""
    import importlib.util

    fixture = _REPO / "tests" / "fixtures" / "dataforseo_mcp_2_8_10_tools.txt"
    tools = set(fixture.read_text(encoding="utf-8").split())
    assert len(tools) == 80

    spec = importlib.util.spec_from_file_location("_dataforseo_costs_test", _SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    # COST_TABLE is keyed on v3 paths; the 2.8.10 names resolve through V2_ALIASES.
    missing = sorted(t for t in tools if mod.canonical_endpoint(t) not in mod.COST_TABLE)
    assert not missing, f"Pinned DataForSEO MCP tools missing from COST_TABLE: {missing}"

    # Free metadata/lookup/filter/model endpoints must be priced at $0.00.
    free_expected = {
        "serp_locations",
        "serp_youtube_locations",
        "kw_data_google_ads_locations",
        "kw_data_google_trends_categories",
        "dataforseo_labs_available_filters",
        "backlinks_available_filters",
        "domain_analytics_technologies_available_filters",
        "domain_analytics_whois_available_filters",
        "business_data_business_listings_filters",
        "ai_optimization_chat_gpt_scraper_locations",
        "ai_optimization_llm_mentions_filters",
        "ai_optimization_llm_models",
        "ai_opt_kw_data_loc_and_lang",
        "ai_opt_llm_ment_loc_and_lang",
    }
    for tool in free_expected:
        assert mod.estimate_cost(tool)[1] == 0.0, f"{tool} should be priced at 0.0"

    for tool in tools - free_expected:
        assert mod.estimate_cost(tool)[1] > 0.0, f"Paid tool {tool} should have positive unit cost"


def test_free_lookup_endpoints_are_approved_at_zero_cost(tmp_path) -> None:
    res = _run(tmp_path, "check", "serp_locations")
    assert res.returncode == 0
    payload = json.loads(res.stdout)
    assert payload["status"] == "approved"
    assert payload["unit_cost_usd"] == 0.0
    assert payload["total_cost_usd"] == 0.0


def test_unknown_endpoint_cannot_bypass_daily_budget_limit(tmp_path) -> None:
    """Unknown endpoints must be blocked once daily spend meets or exceeds daily_limit."""
    (tmp_path / "dataforseo-costs.json").write_text(
        json.dumps({"mode": "threshold", "threshold": 0.50, "daily_limit": 1.00}),
        encoding="utf-8",
    )

    # Under budget: unknown endpoint asks for approval.
    under = json.loads(_run(tmp_path, "check", "unlisted_future_tool").stdout)
    assert under["status"] == "needs_approval"
    assert under["approval_reason"] == "unknown_endpoint"

    # Spend $0.98: the $0.24 it counts as pushes the total ($1.22) past $1.00 limit -> blocked.
    _run(tmp_path, "log", "serp_organic_live_advanced", "0.98")
    over_est = json.loads(_run(tmp_path, "check", "unlisted_future_tool").stdout)
    assert over_est["status"] == "blocked"
    assert over_est["reason"] == "daily_limit_exceeded"

    # Spend reaches $1.00 exactly: blocked even before adding estimate.
    _run(tmp_path, "log", "serp_organic_live_advanced", "0.02")
    at_limit = json.loads(_run(tmp_path, "check", "unlisted_future_tool").stdout)
    assert at_limit["status"] == "blocked"
    assert at_limit["reason"] == "daily_limit_exceeded"


def test_negative_nan_and_invalid_count_are_rejected(tmp_path) -> None:
    for bad_cost in ("-100.0", "nan", "inf", "-inf"):
        res = _run(tmp_path, "log", "serp_organic_live_advanced", bad_cost)
        assert res.returncode != 0, f"log should reject cost={bad_cost}"

    for bad_flag in (["--daily-limit", "-1"], ["--daily-limit", "nan"], ["--threshold", "nan"]):
        res = _run(tmp_path, "config", *bad_flag)
        assert res.returncode != 0, f"config should reject {bad_flag}"

    for bad_count in ("0", "-10"):
        res = _run(tmp_path, "check", "serp_organic_live_advanced", "--count", bad_count)
        assert res.returncode != 0, f"check should reject --count {bad_count}"
