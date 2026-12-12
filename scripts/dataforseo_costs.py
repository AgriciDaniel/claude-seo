#!/usr/bin/env python3
"""
DataForSEO API cost estimation, approval, and budget tracking.

Provides cost-aware guardrails for DataForSEO API usage:
- Estimate costs before API calls
- Threshold-based approval workflow
- Session and daily budget tracking
- Spending history and summaries

Config: ~/.config/claude-seo/dataforseo-costs.json
Ledger: ~/.config/claude-seo/dataforseo-ledger.json
Set CLAUDE_SEO_CONFIG_DIR to point both somewhere else (used by the tests).

Usage:
    python dataforseo_costs.py estimate <endpoint> [--count N]
    python dataforseo_costs.py check <endpoint> [--count N]
    python dataforseo_costs.py log <endpoint> <cost> [--note TEXT]
    python dataforseo_costs.py summary [--days N]
    python dataforseo_costs.py today
    python dataforseo_costs.py config [--mode always|threshold|none] [--threshold AMOUNT] [--daily-limit AMOUNT]
    python dataforseo_costs.py reset

Original concept: Matej Marjanovic (Pro Hub Challenge)
Security fixes: config path corrected to ~/.config/claude-seo/
"""

import argparse
import json
import math
import os
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

try:
    import fcntl
except ImportError:
    fcntl = None

try:
    import msvcrt
except ImportError:
    msvcrt = None

# ----- paths -----
# CLAUDE_SEO_CONFIG_DIR lets tests (and anyone running an isolated budget) point
# the ledger somewhere other than the real one. Resolved at import.
CONFIG_DIR = Path(
    os.environ.get("CLAUDE_SEO_CONFIG_DIR") or Path.home() / ".config" / "claude-seo"
)
CONFIG_FILE = CONFIG_DIR / "dataforseo-costs.json"
LEDGER_FILE = CONFIG_DIR / "dataforseo-ledger.json"
LOCK_FILE = CONFIG_DIR / "dataforseo-ledger.lock"

# ----- cost table (USD per call, standard queue) -----
# Source: https://dataforseo.com/pricing
# Prices are approximate; actual costs may vary by parameters.
COST_TABLE = {
    # SERP
    "serp_locations": 0.0,
    "serp_organic_live_advanced": 0.002,
    "serp_organic_live_regular": 0.001,
    "serp_google_images_live_advanced": 0.002,
    "serp_google_images_live_regular": 0.001,
    "serp_youtube_locations": 0.0,
    "serp_youtube_organic_live_advanced": 0.002,
    "serp_youtube_video_info_live_advanced": 0.002,
    "serp_youtube_video_comments_live_advanced": 0.002,
    "serp_youtube_video_subtitles_live_advanced": 0.002,
    # Keywords Data
    "kw_data_google_ads_locations": 0.0,
    "kw_data_google_ads_search_volume": 0.05,
    "kw_data_google_trends_categories": 0.0,
    "kw_data_google_trends_explore": 0.01,
    "kw_data_dfs_trends_demography": 0.01,
    "kw_data_dfs_trends_explore": 0.01,
    "kw_data_dfs_trends_subregion_interests": 0.01,
    # DataForSEO Labs
    "dataforseo_labs_available_filters": 0.0,
    "dataforseo_labs_bulk_keyword_difficulty": 0.01,
    "dataforseo_labs_bulk_traffic_estimation": 0.01,
    "dataforseo_labs_google_competitors_domain": 0.05,
    "dataforseo_labs_google_domain_intersection": 0.05,
    "dataforseo_labs_google_domain_rank_overview": 0.01,
    "dataforseo_labs_google_historical_keyword_data": 0.05,
    "dataforseo_labs_google_historical_rank_overview": 0.05,
    "dataforseo_labs_google_historical_serp": 0.05,
    "dataforseo_labs_google_keyword_ideas": 0.05,
    "dataforseo_labs_google_keyword_overview": 0.01,
    "dataforseo_labs_google_keywords_for_site": 0.05,
    "dataforseo_labs_google_keyword_suggestions": 0.05,
    "dataforseo_labs_google_page_intersection": 0.05,
    "dataforseo_labs_google_ranked_keywords": 0.05,
    "dataforseo_labs_google_related_keywords": 0.05,
    "dataforseo_labs_google_relevant_pages": 0.05,
    "dataforseo_labs_google_serp_competitors": 0.05,
    "dataforseo_labs_google_subdomains": 0.05,
    "dataforseo_labs_google_top_searches": 0.05,
    "dataforseo_labs_search_intent": 0.01,
    # On-Page
    "on_page_instant_pages": 0.01,
    "on_page_content_parsing": 0.01,
    "on_page_lighthouse": 0.02,
    # Backlinks
    "backlinks_available_filters": 0.0,
    "backlinks_summary": 0.02,
    "backlinks_backlinks": 0.02,
    "backlinks_anchors": 0.02,
    "backlinks_referring_domains": 0.02,
    "backlinks_referring_networks": 0.02,
    "backlinks_bulk_backlinks": 0.02,
    "backlinks_bulk_new_lost_backlinks": 0.02,
    "backlinks_bulk_new_lost_referring_domains": 0.02,
    "backlinks_bulk_pages_summary": 0.02,
    "backlinks_bulk_ranks": 0.02,
    "backlinks_bulk_referring_domains": 0.02,
    "backlinks_bulk_spam_score": 0.01,
    "backlinks_competitors": 0.02,
    "backlinks_domain_intersection": 0.05,
    "backlinks_domain_pages": 0.02,
    "backlinks_domain_pages_summary": 0.02,
    "backlinks_page_intersection": 0.05,
    "backlinks_timeseries_new_lost_summary": 0.02,
    "backlinks_timeseries_summary": 0.02,
    # Domain Analytics
    "domain_analytics_technologies_available_filters": 0.0,
    "domain_analytics_technologies_domain_technologies": 0.01,
    "domain_analytics_whois_available_filters": 0.0,
    "domain_analytics_whois_overview": 0.005,
    # Content Analysis
    "content_analysis_search": 0.02,
    "content_analysis_summary": 0.02,
    "content_analysis_phrase_trends": 0.02,
    # Business Data
    "business_data_business_listings_filters": 0.0,
    "business_data_business_listings_search": 0.05,
    # AI / GEO
    "ai_optimization_chat_gpt_scraper": 0.05,
    "ai_optimization_chat_gpt_scraper_locations": 0.0,
    "ai_optimization_keyword_data_search_volume": 0.05,
    "ai_optimization_llm_mentions_filters": 0.0,
    "ai_optimization_llm_models": 0.0,
    "ai_optimization_llm_response": 0.05,
    "ai_opt_kw_data_loc_and_lang": 0.0,
    # The official response example for /v3/ai_optimization/llm_mentions/search/live
    # reports cost 0.103 (checked 2026-09-23); the old 0.05 understated it.
    "ai_opt_llm_ment_search": 0.103,
    "ai_opt_llm_ment_top_domains": 0.05,
    "ai_opt_llm_ment_top_pages": 0.05,
    "ai_opt_llm_ment_agg_metrics": 0.05,
    "ai_opt_llm_ment_cross_agg_metrics": 0.05,
    "ai_opt_llm_ment_loc_and_lang": 0.0,
    # Merchant (e-commerce)
    "merchant_google_products_search": 0.02,
    "merchant_amazon_products_search": 0.02,
    "merchant_google_sellers_search": 0.02,
}

# Conservative per-call estimate for endpoints missing from COST_TABLE
UNKNOWN_ENDPOINT_ESTIMATE_USD = 0.05

# Endpoints that always require confirmation regardless of mode
WARN_ENDPOINTS = {
    "backlinks_backlinks",
    "backlinks_domain_intersection",
    "ai_optimization_chat_gpt_scraper",
    "ai_opt_llm_ment_search",
    "merchant_amazon_products_search",
}

DEFAULT_CONFIG = {
    "mode": "threshold",
    "threshold": 0.50,
    "daily_limit": 10.00,
    "warn_endpoints": list(WARN_ENDPOINTS),
}


def _reject_nonfinite_json_constant(token):
    raise ValueError(f"Non-finite JSON constant not allowed: {token}")


def _validate_nonnegative_finite(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise LedgerError(f"Invalid {label}: {value!r} (must be a finite non-negative number).")
    return float(value)


def _validate_positive_count(count):
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise LedgerError(f"Invalid count: {count!r} (must be an integer >= 1).")
    return count


def _load_config():
    """Load or create configuration, failing closed via LedgerError on corruption."""
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                cfg = json.load(f, parse_constant=_reject_nonfinite_json_constant)
        except (OSError, ValueError) as exc:
            raise LedgerError(f"Config file {CONFIG_FILE} is not valid JSON ({exc}).") from exc
        if not isinstance(cfg, dict):
            raise LedgerError(f"Config file {CONFIG_FILE} must be a JSON object.")
        merged = dict(DEFAULT_CONFIG)
        merged.update(cfg)
        _validate_nonnegative_finite(merged.get("threshold"), "threshold")
        _validate_nonnegative_finite(merged.get("daily_limit"), "daily_limit")
        if merged.get("mode") not in ("always", "threshold", "none"):
            raise LedgerError(f"Config file {CONFIG_FILE} has invalid mode {merged.get('mode')!r}.")
        warn_eps = merged.get("warn_endpoints")
        if not isinstance(warn_eps, list) or not all(isinstance(x, str) for x in warn_eps):
            raise LedgerError(f"Config file {CONFIG_FILE} has invalid warn_endpoints.")
        return merged
    return dict(DEFAULT_CONFIG)


def _save_config(cfg):
    """Save configuration atomically under the ledger lock."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    try:
        with open(LOCK_FILE, "a+", encoding="utf-8") as lock_handle:
            _lock(lock_handle, exclusive=True)
            try:
                fd, tmp_path = tempfile.mkstemp(
                    dir=str(CONFIG_DIR), prefix=".dataforseo-config.", suffix=".tmp"
                )
                try:
                    if os.name != "nt":
                        os.fchmod(fd, 0o600)
                    with os.fdopen(fd, "w", encoding="utf-8") as f:
                        json.dump(cfg, f, indent=2, allow_nan=False)
                        f.flush()
                        os.fsync(f.fileno())
                    os.replace(tmp_path, CONFIG_FILE)
                except Exception:
                    if os.path.exists(tmp_path):
                        os.unlink(tmp_path)
                    raise
            finally:
                _unlock(lock_handle)
    except OSError as exc:
        raise LedgerError(f"Could not write config file {CONFIG_FILE}: {exc}") from exc


class LedgerError(RuntimeError):
    """The ledger could not be read or written safely."""


def _lock(handle, exclusive):
    """Take an advisory lock on an open handle, blocking until acquired.

    Never degrades to running unlocked: a spend ledger that silently drops
    entries is worse than one that refuses to run.
    """
    if fcntl is not None:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        except OSError as exc:
            raise LedgerError(f"Could not acquire lock on {LOCK_FILE}: {exc}") from exc
    elif msvcrt is not None:
        # msvcrt has no shared mode, so readers take an exclusive lock too.
        # LK_LOCK retries 10 times at 1s intervals, then raises OSError.
        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        except OSError as exc:
            raise LedgerError(f"Could not acquire lock on {LOCK_FILE}: {exc}") from exc
    else:
        raise LedgerError(
            "No file-locking primitive available (neither fcntl nor msvcrt). "
            "Refusing to touch the spend ledger unlocked."
        )


def _unlock(handle):
    if fcntl is not None:
        fcntl.flock(handle, fcntl.LOCK_UN)
    elif msvcrt is not None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def _read_ledger():
    """Read and validate the ledger. Caller must hold the lock."""
    if not LEDGER_FILE.exists():
        return {"entries": []}
    try:
        with open(LEDGER_FILE, encoding="utf-8") as f:
            ledger = json.load(f, parse_constant=_reject_nonfinite_json_constant)
    except (json.JSONDecodeError, ValueError) as exc:
        raise LedgerError(
            f"Spend ledger {LEDGER_FILE} is not valid JSON ({exc}). Refusing to "
            "continue from a zero balance, which would under-report spend. "
            "Inspect the file, then repair or remove it."
        ) from exc
    if not isinstance(ledger, dict) or not isinstance(ledger.get("entries"), list):
        raise LedgerError(
            f"Spend ledger {LEDGER_FILE} has an unexpected shape (no 'entries' "
            "list). Inspect the file, then repair or remove it."
        )
    for idx, entry in enumerate(ledger["entries"]):
        if not isinstance(entry, dict):
            raise LedgerError(
                f"Spend ledger {LEDGER_FILE} entry #{idx} is not a JSON object."
            )
        ts = entry.get("timestamp")
        if not isinstance(ts, str) or not ts.strip():
            raise LedgerError(
                f"Spend ledger {LEDGER_FILE} entry #{idx} is missing a valid 'timestamp'."
            )
        _validate_nonnegative_finite(entry.get("cost"), f"ledger entry #{idx} cost")
    return ledger


def _write_ledger(ledger):
    """Write the ledger atomically. Caller must hold the exclusive lock.

    tempfile + os.replace so a crash mid-write can never leave a truncated,
    unparseable ledger behind (same idiom as scripts/google_auth.py).
    """
    fd, tmp_path = tempfile.mkstemp(
        dir=str(CONFIG_DIR), prefix=".dataforseo-ledger.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(ledger, f, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, LEDGER_FILE)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


@contextmanager
def _locked_ledger(write=False):
    """Yield the ledger under ONE lock held across the whole read-modify-write.

    Taking the lock to read, dropping it, then re-taking it to write loses
    entries: two concurrent writers both read the same ledger and the second
    overwrites the first. The lock has to span both halves.

    The lock lives in a separate .lock file on purpose. The atomic write
    replaces the ledger's inode, so a lock held on the ledger itself would not
    protect the replacement.
    """
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOCK_FILE, "a+", encoding="utf-8") as lock_handle:
        _lock(lock_handle, exclusive=write)
        try:
            ledger = _read_ledger()
            yield ledger
            if write:
                _write_ledger(ledger)
        finally:
            _unlock(lock_handle)


def _ledger_snapshot():
    """Read the ledger under a shared lock. For read-only commands."""
    with _locked_ledger() as ledger:
        return ledger


def _today_str():
    return datetime.now().strftime("%Y-%m-%d")


def _today_spend(ledger):
    """Calculate today's total spend."""
    today = _today_str()
    return sum(
        e["cost"] for e in ledger["entries"]
        if e["timestamp"].startswith(today)
    )


def cmd_estimate(args):
    """Estimate cost for an API call."""
    endpoint = args.endpoint
    count = _validate_positive_count(1 if args.count is None else args.count)
    unit_cost = COST_TABLE.get(endpoint)

    if unit_cost is None:
        # Try fuzzy match
        matches = [k for k in COST_TABLE if endpoint in k]
        if matches:
            result = {
                "status": "unknown_endpoint",
                "endpoint": endpoint,
                "suggestions": matches,
                "message": f"Unknown endpoint '{endpoint}'. Did you mean: {', '.join(matches)}?"
            }
        else:
            result = {
                "status": "unknown_endpoint",
                "endpoint": endpoint,
                "message": f"Unknown endpoint '{endpoint}'. Cost not in database."
            }
        json.dump(result, sys.stdout, indent=2)
        return

    total = unit_cost * count
    result = {
        "status": "estimated",
        "endpoint": endpoint,
        "unit_cost_usd": unit_cost,
        "count": count,
        "total_cost_usd": round(total, 4),
    }
    json.dump(result, sys.stdout, indent=2)


def _credentials_in_env():
    return bool(os.environ.get("DATAFORSEO_USERNAME") and os.environ.get("DATAFORSEO_PASSWORD"))


def cmd_check(args):
    """Check if an API call should proceed (cost + approval logic)."""
    cfg = _load_config()
    ledger = _ledger_snapshot()
    endpoint = args.endpoint
    count = _validate_positive_count(1 if args.count is None else args.count)
    today_total = _today_spend(ledger)
    daily_limit = cfg.get("daily_limit", 10.00)
    unit_cost = COST_TABLE.get(endpoint)
    if unit_cost is None:
        estimated_cost = UNKNOWN_ENDPOINT_ESTIMATE_USD * count
        if today_total >= daily_limit or today_total + estimated_cost > daily_limit:
            result = {
                "status": "blocked",
                "reason": "daily_limit_exceeded",
                "endpoint": endpoint,
                "today_spend_usd": round(today_total, 4),
                "this_call_usd": round(estimated_cost, 4),
                "daily_limit_usd": daily_limit,
                "credentials_in_env": _credentials_in_env(),
                "message": (
                    f"Daily limit ${daily_limit:.2f} would be exceeded for unknown endpoint '{endpoint}'. "
                    f"Today's spend: ${today_total:.2f}, estimated call: ${estimated_cost:.2f}."
                ),
            }
            json.dump(result, sys.stdout, indent=2)
            return
        result = {
            "status": "needs_approval",
            "endpoint": endpoint,
            "approval_reason": "unknown_endpoint",
            "message": f"Unknown endpoint '{endpoint}': cost not in database. Requires explicit approval.",
            "estimated_cost_usd": round(estimated_cost, 4),
            "today_spend_usd": round(today_total, 4),
            "daily_remaining_usd": round(daily_limit - today_total, 4),
            "credentials_in_env": _credentials_in_env(),
        }
        json.dump(result, sys.stdout, indent=2)
        return
    total = unit_cost * count
    mode = cfg.get("mode", "threshold")
    threshold = cfg.get("threshold", 0.50)

    # Check daily limit
    if today_total + total > daily_limit:
        result = {
            "status": "blocked",
            "reason": "daily_limit_exceeded",
            "today_spend_usd": round(today_total, 4),
            "this_call_usd": round(total, 4),
            "daily_limit_usd": daily_limit,
            "credentials_in_env": _credentials_in_env(),
            "message": f"Daily limit ${daily_limit:.2f} would be exceeded. Today's spend: ${today_total:.2f}, this call: ${total:.2f}."
        }
        json.dump(result, sys.stdout, indent=2)
        return

    # Check approval mode
    needs_approval = False
    approval_reason = None

    if endpoint in cfg.get("warn_endpoints", WARN_ENDPOINTS):
        needs_approval = True
        approval_reason = "warn_endpoint"
    elif mode == "always":
        needs_approval = True
        approval_reason = "mode_always"
    elif mode == "threshold" and total >= threshold:
        needs_approval = True
        approval_reason = "above_threshold"
    # mode == "none" -> never needs approval

    result = {
        "status": "needs_approval" if needs_approval else "approved",
        "endpoint": endpoint,
        "unit_cost_usd": unit_cost,
        "count": count,
        "total_cost_usd": round(total, 4),
        "today_spend_usd": round(today_total, 4),
        "daily_remaining_usd": round(daily_limit - today_total, 4),
        # Budget approval says nothing about whether the call can run. Scripts
        # read these env vars; the MCP server keeps its own copy in its config,
        # which this script cannot see, so False means "not found here", not
        # "the call will fail".
        "credentials_in_env": _credentials_in_env(),
    }
    if needs_approval:
        result["approval_reason"] = approval_reason
        result["message"] = (
            f"This call costs ~${total:.2f}. "
            f"Today's spend: ${today_total:.2f}/${daily_limit:.2f}. "
            f"Reason: {approval_reason}. Proceed?"
        )
    json.dump(result, sys.stdout, indent=2)


def cmd_log(args):
    """Log a completed API call cost."""
    cost = _validate_nonnegative_finite(args.cost, "cost")
    entry = {
        "timestamp": datetime.now().isoformat(),
        "endpoint": args.endpoint,
        "cost": cost,
    }
    if args.note:
        entry["note"] = args.note
    # Read and write inside one lock, so a concurrent log cannot overwrite this
    # entry with a ledger it read before this one was appended.
    with _locked_ledger(write=True) as ledger:
        ledger["entries"].append(entry)

    result = {
        "status": "logged",
        "entry": entry,
        "today_total_usd": round(_today_spend(ledger), 4),
    }
    json.dump(result, sys.stdout, indent=2, allow_nan=False)


def cmd_summary(args):
    """Show spending summary for recent days."""
    ledger = _ledger_snapshot()
    days = args.days or 7
    cutoff = (datetime.now() - timedelta(days=days)).isoformat()

    recent = [e for e in ledger["entries"] if e["timestamp"] >= cutoff]

    # Group by day
    by_day = {}
    for e in recent:
        day = e["timestamp"][:10]
        by_day.setdefault(day, []).append(e)

    daily_totals = {}
    for day, entries in sorted(by_day.items()):
        daily_totals[day] = {
            "total_usd": round(sum(e["cost"] for e in entries), 4),
            "calls": len(entries),
        }

    result = {
        "status": "summary",
        "period_days": days,
        "daily_totals": daily_totals,
        "grand_total_usd": round(sum(e["cost"] for e in recent), 4),
        "total_calls": len(recent),
    }
    json.dump(result, sys.stdout, indent=2)


def cmd_today(args):
    """Show today's spending."""
    ledger = _ledger_snapshot()
    cfg = _load_config()
    today = _today_str()
    today_entries = [e for e in ledger["entries"] if e["timestamp"].startswith(today)]

    # Group by endpoint
    by_endpoint = {}
    for e in today_entries:
        ep = e["endpoint"]
        by_endpoint.setdefault(ep, {"cost": 0, "calls": 0})
        by_endpoint[ep]["cost"] += e["cost"]
        by_endpoint[ep]["calls"] += 1

    total = sum(e["cost"] for e in today_entries)
    daily_limit = cfg.get("daily_limit", 10.00)

    result = {
        "status": "today",
        "date": today,
        "total_usd": round(total, 4),
        "daily_limit_usd": daily_limit,
        "remaining_usd": round(daily_limit - total, 4),
        "calls": len(today_entries),
        "by_endpoint": {k: {"cost_usd": round(v["cost"], 4), "calls": v["calls"]} for k, v in by_endpoint.items()},
    }
    json.dump(result, sys.stdout, indent=2)


def cmd_config(args):
    """View or update configuration."""
    cfg = _load_config()

    changed = False
    if args.mode:
        if args.mode not in ("always", "threshold", "none"):
            print(json.dumps({"status": "error", "message": "Mode must be: always, threshold, or none"}))
            sys.exit(1)
        cfg["mode"] = args.mode
        changed = True
    if args.threshold is not None:
        cfg["threshold"] = _validate_nonnegative_finite(args.threshold, "threshold")
        changed = True
    if args.daily_limit is not None:
        cfg["daily_limit"] = _validate_nonnegative_finite(args.daily_limit, "daily_limit")
        changed = True

    if changed:
        _save_config(cfg)

    result = {
        "status": "updated" if changed else "current",
        "config": cfg,
    }
    json.dump(result, sys.stdout, indent=2)


def cmd_reset(args):
    """Reset today's ledger entries (requires --confirm)."""
    if not args.confirm:
        result = {
            "status": "blocked",
            "message": "Reset requires --confirm flag. This clears today's cost entries.",
        }
        json.dump(result, sys.stdout, indent=2)
        return

    today = _today_str()
    # One lock across the whole read-modify-write, so a concurrent log is either
    # cleared by this reset or survives it, never silently discarded.
    with _locked_ledger(write=True) as ledger:
        today_entries = [e for e in ledger["entries"] if e["timestamp"].startswith(today)]
        removed_total = sum(e["cost"] for e in today_entries)
        removed_count = len(today_entries)

        ledger["entries"] = [e for e in ledger["entries"] if not e["timestamp"].startswith(today)]

        # Immutable audit entry for the reset itself
        ledger["entries"].append({
            "timestamp": datetime.now().isoformat(),
            "endpoint": "_audit_reset",
            "cost": 0,
            "note": f"Reset cleared {removed_count} entries totaling ${removed_total:.4f}",
        })

    result = {
        "status": "reset",
        "date": today,
        "entries_removed": removed_count,
        "amount_cleared_usd": round(removed_total, 4),
    }
    json.dump(result, sys.stdout, indent=2)


def main():
    parser = argparse.ArgumentParser(
        description="DataForSEO API cost estimation and budget tracking"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # estimate
    p_est = sub.add_parser("estimate", help="Estimate cost for an API call")
    p_est.add_argument("endpoint", help="DataForSEO MCP tool name")
    p_est.add_argument("--count", type=int, default=1, help="Number of calls")

    # check
    p_chk = sub.add_parser("check", help="Check if call should proceed")
    p_chk.add_argument("endpoint", help="DataForSEO MCP tool name")
    p_chk.add_argument("--count", type=int, default=1, help="Number of calls")

    # log
    p_log = sub.add_parser("log", help="Log a completed API call cost")
    p_log.add_argument("endpoint", help="DataForSEO MCP tool name")
    p_log.add_argument("cost", type=float, help="Actual cost in USD")
    p_log.add_argument("--note", help="Optional note")

    # summary
    p_sum = sub.add_parser("summary", help="Show spending summary")
    p_sum.add_argument("--days", type=int, default=7, help="Number of days")

    # today
    sub.add_parser("today", help="Show today's spending")

    # config
    p_cfg = sub.add_parser("config", help="View or update configuration")
    p_cfg.add_argument("--mode", choices=["always", "threshold", "none"])
    p_cfg.add_argument("--threshold", type=float)
    p_cfg.add_argument("--daily-limit", type=float, dest="daily_limit")

    # reset
    p_reset = sub.add_parser("reset", help="Reset today's ledger entries")
    p_reset.add_argument("--confirm", action="store_true", help="Confirm reset (required)")

    args = parser.parse_args()
    dispatch = {
        "estimate": cmd_estimate,
        "check": cmd_check,
        "log": cmd_log,
        "summary": cmd_summary,
        "today": cmd_today,
        "config": cmd_config,
        "reset": cmd_reset,
    }
    try:
        dispatch[args.command](args)
    except (LedgerError, OSError) as exc:
        # Fail closed and loudly. Callers parse stdout as JSON, so keep the
        # contract even on the error path.
        json.dump({"status": "error", "message": str(exc)}, sys.stdout, indent=2)
        sys.exit(1)


if __name__ == "__main__":
    main()
