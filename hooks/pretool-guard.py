#!/usr/bin/env python3
"""PreToolUse security and cost-control hook for Claude Code.

Enforces three deterministic security gates before protected tool calls run:

1. PostHog Read-Only Gate (mcp__PostHog__exec / mcp__posthog__exec, or
   posthog-exec under GitHub Copilot CLI):
   Allows only read-only metadata commands (learn, info, switch-project,
   call switch-project, call project-get, call read-data-schema) and
   read-only HogQL/SQL queries (call execute-sql starting with SELECT or WITH,
   with no stacked statements or mutating keywords).
2. Paid MCP calls. A tool of an MCP server cannot carry an approval ticket, so:
   - DataForSEO (mcp__dataforseo__*, or dataforseo-* under GitHub Copilot CLI):
     scripts/dataforseo_costs.py prices the call. Over the daily limit, or with
     a corrupt ledger or config, it is blocked (exit 2). So is an address on another
     host: the server refuses it (3.1.3, read 2026-12-25). Inside a budget that a
     person approved it passes; without one, or for an endpoint that always
     asks, the answer is "ask".
   - Firecrawl (mcp__firecrawl-mcp__*) and Nano Banana image tools
     (mcp__nanobanana-mcp__*): every call that uses credits asks; status reads
     and local settings pass.
   Where nobody can answer a prompt (bypassPermissions, dontAsk, `claude -p`),
   a call that would ask is blocked, and the message says what a person can do.
3. Credential Store Isolation Gate (Read / Write / Edit / Grep / Glob):
   Hard-blocks (exit 2) direct LLM reads or edits of claude-seo-owned stores
   (~/.config/claude-seo/*, $CLAUDE_SEO_PROFILE_DIR/*, and any .shopify-env
   file anywhere). Emits native PreToolUse permissionDecision "ask" JSON
   (exit 0) on shared Claude Code config files (~/.claude.json and
   ~/.claude/settings.json). A Grep whose search root contains such a store is
   blocked, and one whose root contains such a config file asks.

With --fail-closed (used for gates 1 and 2 in hooks.json) an empty event blocks.
An error inside this script blocks the call (exit 2) with or without that flag.

Exit codes:
  0 - Allowed, non-matching tool, or native PreToolUse "ask" JSON on stdout
  2 - Hard-blocked (reason printed to stderr for Claude Code feedback)
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import shlex
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

MAX_STDIN_BYTES = 16 * 1024 * 1024

POSTHOG_TOOL_LOWER = "mcp__posthog__exec"
DATAFORSEO_PREFIX_LOWER = "mcp__dataforseo__"
# GitHub Copilot CLI names an MCP tool "<server>-<tool>" in hook payloads, not
# "mcp__<server>__<tool>", so the same servers also arrive as these names. Its
# agent profiles spell the same tool "<server>/<tool>", so that form is
# accepted too in case a payload ever carries it.
COPILOT_POSTHOG_TOOLS_LOWER = ("posthog-exec", "posthog/exec")
COPILOT_DATAFORSEO_PREFIXES_LOWER = ("dataforseo-", "dataforseo/")
# Other paid MCP servers, under the names our installers register. Only the
# listed tools are free; a tool that is not listed asks. The matcher in
# hooks.json has the same names.
PAID_MCP_SERVERS = {
    "firecrawl-mcp": {
        "label": "Firecrawl",
        "cost": "It uses paid Firecrawl credits; a crawl or an agent run can use one or more credits per page.",
        "free": frozenset({
            "firecrawl_check_crawl_status", "firecrawl_check_batch_status", "firecrawl_agent_status",
            "firecrawl_browser_list", "firecrawl_credit_usage",
            "firecrawl_monitor_list", "firecrawl_monitor_get", "firecrawl_monitor_check", "firecrawl_monitor_checks",
        }),
    },
    "nanobanana-mcp": {
        "label": "Nano Banana",
        "cost": "It is a paid Google Gemini API call; the price depends on the model and size that are set.",
        "free": frozenset({"set_aspect_ratio", "set_model", "get_image_history", "clear_conversation"}),
    },
}
# Firecrawl's own setup guide registers the server as `firecrawl`. This name comes
# last, because Copilot's `firecrawl-` is also the start of `firecrawl-mcp-`.
PAID_MCP_SERVERS["firecrawl"] = PAID_MCP_SERVERS["firecrawl-mcp"]
# Tools of dataforseo-mcp-server 3.x that only read the public documentation.
DATAFORSEO_FREE_TOOLS = frozenset({"docs_index", "docs_list_sections", "docs_search"})
# Request fields that raise the price and are not in the cost table. The 2.8.10
# tools hide most of them; `api_request` passes any field through.
DATAFORSEO_EXTRA_COST_FIELDS = frozenset({
    "calculate_rectangles", "enable_browser_rendering", "enable_javascript", "expand_ai_overview",
    "get_shops_on_google", "include_clickstream_data", "load_async_ai_overview", "load_resources",
    "people_also_ask_click_depth",
})
# "if the keyword contains a search operator", a Google task costs five times as much.
# https://docs.dataforseo.com/v3/serp/google/organic/live/advanced/ (checked 2026-12-22)
DATAFORSEO_SEARCH_OPERATOR = re.compile(
    r"(?<![a-z0-9])(?:allinanchor|allintext|allintitle|allinurl|cache|define|definition|filetype|id|inanchor"
    r"|info|intext|intitle|inurl|link|related|site):",
    re.IGNORECASE,
)
# The same rule as scripts/approval_gate.py: here nobody can answer a prompt.
NO_PROMPT_MODES = ("bypassPermissions", "dontAsk")
FILE_TOOLS = frozenset({"Read", "Write", "Edit", "MultiEdit", "NotebookEdit", "Grep", "Glob"})
SEARCH_TOOLS = frozenset({"Grep", "Glob"})


def _is_posthog_tool(tool_name: str) -> bool:
    """True for the PostHog exec tool under Claude Code or Copilot CLI naming."""
    return tool_name.lower() in (POSTHOG_TOOL_LOWER, *COPILOT_POSTHOG_TOOLS_LOWER)


def _dataforseo_endpoint(tool_name: str) -> str | None:
    """Endpoint of a DataForSEO MCP tool name, or None for any other tool.

    Accepts mcp__dataforseo__<endpoint> (Claude Code) and dataforseo-<endpoint>
    or dataforseo/<endpoint> (GitHub Copilot CLI), in any case. An empty
    endpoint is returned as "".
    """
    lower = tool_name.lower()
    for prefix in (DATAFORSEO_PREFIX_LOWER, *COPILOT_DATAFORSEO_PREFIXES_LOWER):
        if lower.startswith(prefix):
            return lower[len(prefix):].strip()
    return None


def _paid_mcp_tool(tool_name: str) -> tuple[str, str] | None:
    """(server, tool) for a tool of PAID_MCP_SERVERS, or None for any other tool."""
    lower = tool_name.lower()
    for server in PAID_MCP_SERVERS:
        for prefix in (f"mcp__{server}__", f"{server}-", f"{server}/"):
            if lower.startswith(prefix):
                return server, lower[len(prefix):].strip()
    return None


def _nobody_can_answer(event: dict[str, Any]) -> bool:
    return (
        event.get("permission_mode") in NO_PROMPT_MODES
        or os.environ.get("CLAUDE_CODE_SESSION_ATTENDED") == "0"
    )


_MUTATING_KEYWORDS = (
    r"(?:INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|ATTACH|DETACH"
    r"|GRANT|REVOKE|SYSTEM|KILL|OPTIMIZE|RENAME|REPLACE|EXCHANGE|BACKUP"
    r"|RESTORE|MOVE|SET|SETTINGS)"
)
# The "readonly" group consumes the two read-only spellings of a keyword so the
# scan steps over them: the replace() function call, and an explicit alias
# ("expr AS update") that is directly followed by , ) ; FROM or the end.
# A keyword glued to "." or "$" is a property name (person.properties.$set),
# unless the dot ends a number ("1.SETTINGS" lexes as a number and a keyword).
MUTATING_SQL_RE = re.compile(
    r"(?P<readonly>\bREPLACE\s*\("
    r"|\bAS\s+" + _MUTATING_KEYWORDS + r"\b(?=\s*(?:[,);]|FROM\b|$)))"
    r"|(?:(?<![.$])|(?<=\d\.))\b" + _MUTATING_KEYWORDS + r"\b"
    r"|\bINTO\s+OUTFILE\b"
    r"|\b(?:url|s3|s3Cluster|gcs|hdfs|hdfsCluster|azureBlobStorage"
    r"|azureBlobStorageCluster|file|fileCluster|remote|remoteSecure"
    r"|cluster|clusterAllReplicas|mysql|postgresql|jdbc|odbc|mongo|mongodb"
    r"|redis|sqlite|iceberg|deltaLake|hudi|executable|input)\s*\(",
    re.IGNORECASE,
)
READ_START_SQL_RE = re.compile(r"^(?:SELECT|WITH)\b", re.IGNORECASE)
STACKED_SQL_RE = re.compile(r";\s*\S")

SHELL_META_RE = re.compile(r"[;&|`$<>()\n\r\\]")
SAFE_PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
SWITCH_PROJECT_FLAGS = frozenset({"--projectId", "--project-id", "--project_id", "--id"})
SEARCH_PROTECTED_RE = re.compile(
    r"(shopify-env[*?. ]*(?:$|[\\/,}:])|\.config[\\/]+claude-seo)",
    re.IGNORECASE,
)
GLOB_SEGMENT_SPLIT_RE = re.compile(r"[\\/]+")
GLOB_WILDCARD_RE = re.compile(r"[*?\[\]{}]")
DOLLAR_TAG_RE = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$")


def _configure_utf8() -> None:
    """Keep hook stdin/diagnostics UTF-8 safe on legacy Windows console encodings."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", errors="replace")


def _block(reason: str) -> int:
    print(f"Blocked by claude-seo PreToolUse guard: {reason}", file=sys.stderr)
    return 2


def _ask(reason: str) -> int:
    payload = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": reason,
        }
    }
    print(json.dumps(payload))
    return 0


# ---------------------------------------------------------------------------
# Gate 1: PostHog Read-Only Gate (AG3)
# ---------------------------------------------------------------------------


def _mask_sql_for_inspection(sql: str) -> str | None:
    """Strip SQL comments and replace quoted literals/identifiers with spaces.

    Handles -- and # line comments, nested /* */ comments, single-quoted,
    double-quoted, backtick-quoted, and $tag$...$tag$ dollar-quoted tokens.
    Returns None on unclosed delimiters or ambiguous backslash-quote escapes
    so the caller fails closed.
    """
    out: list[str] = []
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        # Fail closed on unquoted '#' to avoid dialect comment vs operator desync.
        if ch == "#":
            return None
        # Single-line comment: -- ... EOL (\n, \r, \u2028, \u2029)
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            i += 2
            while i < n and sql[i] not in ("\n", "\r", "\u2028", "\u2029"):
                i += 1
            out.append(" ")
            if i < n:
                i += 1
            continue
        # Block comment: /* ... */ (fail closed on nested /* to avoid parser differential)
        if ch == "/" and i + 1 < n and sql[i + 1] == "*":
            i += 2
            closed = False
            while i < n:
                if sql[i] == "/" and i + 1 < n and sql[i + 1] == "*":
                    return None
                if sql[i] == "*" and i + 1 < n and sql[i + 1] == "/":
                    i += 2
                    closed = True
                    break
                i += 1
            if not closed:
                return None
            out.append(" ")
            continue
        # Dollar-quoted string: $tag$...$tag$
        if ch == "$":
            m_tag = DOLLAR_TAG_RE.match(sql, i)
            if m_tag:
                tag = m_tag.group(0)
                end = sql.find(tag, m_tag.end())
                if end == -1:
                    return None
                out.append(" '' ")
                i = end + len(tag)
                continue
        # Single-quoted, double-quoted, or backtick-quoted strings/identifiers
        if ch in ("'", '"', "`"):
            quote = ch
            i += 1
            closed = False
            while i < n:
                if sql[i] == "\\":
                    if i + 1 >= n:
                        return None
                    # Reject backslash-escaping the active quote to prevent ANSI vs C-escape desync.
                    if sql[i + 1] == quote:
                        return None
                    i += 2
                    continue
                if sql[i] == quote:
                    if i + 1 < n and sql[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    closed = True
                    break
                i += 1
            if not closed:
                return None
            out.append(" '' " if quote == "'" else ' "" ')
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _json_loads_no_duplicate_keys(text: str) -> Any:
    def _pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError(f"Duplicate JSON key: {k}")
            obj[k] = v
        return obj

    return json.loads(text, object_pairs_hook=_pairs_hook)


def _extract_execute_sql_query(payload_str: str) -> str | None:
    """Extract the SQL string from `call execute-sql <payload>`."""
    text = payload_str.strip()
    if not text:
        return None
    if text.startswith("{"):
        try:
            parsed = _json_loads_no_duplicate_keys(text)
        except (ValueError, RecursionError):
            return None
        if not isinstance(parsed, dict):
            return None
        query = parsed.get("query")
        if isinstance(query, dict):
            query = query.get("query")
        return query if isinstance(query, str) and query.strip() else None

    # Support strictly a single CLI flag: `--query "SELECT ..."` or `--query=SELECT ...`
    try:
        tokens = shlex.split(text)
    except ValueError:
        return None
    if len(tokens) == 1 and tokens[0].startswith("--query="):
        val = tokens[0].split("=", 1)[1]
        return val if val.strip() else None
    if len(tokens) == 2 and tokens[0] == "--query":
        val = tokens[1]
        return val if val.strip() else None
    return None


def _validate_switch_project_args(arg_str: str) -> tuple[str, str]:
    """Validate read-scope switch-project arguments, rejecting shell chaining."""
    text = arg_str.strip()
    if not text:
        return "block", "PostHog 'switch-project' requires a project identifier."

    if SHELL_META_RE.search(text):
        return (
            "block",
            "PostHog 'switch-project' rejects shell metacharacters or chained commands.",
        )

    if text.startswith("{"):
        try:
            parsed = json.loads(text)
        except (ValueError, RecursionError):
            return "block", "PostHog 'switch-project' JSON payload is malformed."
        if not isinstance(parsed, dict) or not parsed:
            return "block", "PostHog 'switch-project' JSON payload must be a non-empty object."
        for key, value in parsed.items():
            if not isinstance(key, str) or not SAFE_PROJECT_ID_RE.fullmatch(key):
                return "block", "PostHog 'switch-project' JSON contains an invalid key."
            if isinstance(value, bool):
                return "block", "PostHog 'switch-project' project identifier must be an integer or string."
            if isinstance(value, int):
                continue
            if isinstance(value, str) and SAFE_PROJECT_ID_RE.fullmatch(value):
                continue
            return "block", "PostHog 'switch-project' project identifier contains invalid characters."
        return "allow", ""

    try:
        tokens = shlex.split(text)
    except ValueError:
        return "block", "PostHog 'switch-project' arguments could not be parsed."

    if len(tokens) == 1:
        tok = tokens[0]
        if SAFE_PROJECT_ID_RE.fullmatch(tok):
            return "allow", ""
        if "=" in tok:
            flag, val = tok.split("=", 1)
            if flag in SWITCH_PROJECT_FLAGS and SAFE_PROJECT_ID_RE.fullmatch(val):
                return "allow", ""
        return "block", "PostHog 'switch-project' requires a single safe project identifier."

    if len(tokens) == 2 and tokens[0] in SWITCH_PROJECT_FLAGS and SAFE_PROJECT_ID_RE.fullmatch(tokens[1]):
        return "allow", ""

    return (
        "block",
        "PostHog 'switch-project' allows only a single project identifier with no chained commands.",
    )


def check_posthog(tool_input: Any) -> tuple[str, str]:
    """Validate that a PostHog exec call is strictly read-only."""
    if not isinstance(tool_input, dict):
        return "block", "PostHog exec payload is malformed (tool_input must be an object)."

    command = tool_input.get("command")
    if not isinstance(command, str) or not command.strip():
        return "block", "PostHog exec requires a non-empty read-only command string."

    cmd = command.strip()
    match = re.match(r"^(\S+)(?:\s+(.*))?$", cmd, re.DOTALL)
    if not match:
        return "block", "PostHog exec command could not be parsed."

    verb = match.group(1)
    rest = (match.group(2) or "").strip()

    if verb in ("learn", "info"):
        if rest and SHELL_META_RE.search(rest):
            return "block", f"PostHog '{verb}' rejects shell metacharacters or chained commands."
        return "allow", ""

    if verb == "switch-project":
        return _validate_switch_project_args(rest)

    if verb != "call":
        return (
            "block",
            f"PostHog exec command '{verb}' is not allowed. Only read-only commands "
            "(learn, info, switch-project, call switch-project, call project-get, "
            "call read-data-schema, call execute-sql SELECT/WITH) are permitted.",
        )

    sub_match = re.match(r"^(\S+)(?:\s+(.*))?$", rest, re.DOTALL)
    if not sub_match:
        return "block", "PostHog 'call' requires a read-only tool name."

    subcmd = sub_match.group(1)
    payload_str = (sub_match.group(2) or "").strip()

    if subcmd in ("project-get", "read-data-schema"):
        if payload_str and SHELL_META_RE.search(payload_str):
            return (
                "block",
                f"PostHog 'call {subcmd}' rejects shell metacharacters or chained commands.",
            )
        if payload_str.startswith("{"):
            try:
                parsed_meta = _json_loads_no_duplicate_keys(payload_str)
            except (ValueError, RecursionError):
                return "block", f"PostHog 'call {subcmd}' JSON payload is malformed."
            if not isinstance(parsed_meta, dict):
                return "block", f"PostHog 'call {subcmd}' JSON payload must be an object."
        return "allow", ""

    if subcmd == "switch-project":
        return _validate_switch_project_args(payload_str)

    if subcmd != "execute-sql":
        return (
            "block",
            f"PostHog 'call {subcmd}' is blocked. Only read-only PostHog calls "
            "(project-get, read-data-schema, switch-project, execute-sql SELECT/WITH) are allowed.",
        )

    sql = _extract_execute_sql_query(payload_str)
    if sql is None:
        return (
            "block",
            "PostHog 'call execute-sql' payload must provide a parseable SQL string in "
            '{"query": "..."} or --query.',
        )

    masked = _mask_sql_for_inspection(sql)
    if masked is None:
        return "block", "PostHog SQL query contains an unclosed string literal or comment."

    stripped = masked.lstrip()
    if not READ_START_SQL_RE.match(stripped):
        return (
            "block",
            "PostHog execute-sql queries must start with SELECT or WITH (read-only).",
        )

    if STACKED_SQL_RE.search(stripped):
        return (
            "block",
            "PostHog execute-sql query contains stacked SQL statements (semicolon followed by another statement).",
        )

    for mut_match in MUTATING_SQL_RE.finditer(stripped):
        if mut_match.group("readonly"):
            continue
        return (
            "block",
            f"PostHog execute-sql query contains forbidden mutating/admin keyword '{mut_match.group(0).upper()}'. "
            "If it is a column or alias name, quote it with backticks.",
        )

    return "allow", ""


# ---------------------------------------------------------------------------
# Gate 2: DataForSEO Cost & Budget Gate (AG2)
# ---------------------------------------------------------------------------


def _load_dataforseo_costs_module() -> Any:
    """Dynamically load scripts/dataforseo_costs.py with current env vars."""
    script_path = Path(__file__).resolve().parents[1] / "scripts" / "dataforseo_costs.py"
    if not script_path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("_claude_seo_dataforseo_costs", script_path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _estimate_call_cost(mod: Any, endpoint: str, count: int, items: int | None) -> float | None:
    """USD estimate for `count` calls, or None when the endpoint is not priced.

    COST_TABLE is keyed on v3 paths with per-task, per-item and per-block
    prices, so the cost module's own estimate_cost() resolves the 2.8.10 tool
    name and does the arithmetic.
    """
    _, cost = mod.estimate_cost(endpoint, count=count, items=items)
    return None if cost is None else float(cost)


def _fallback_check_without_lock(
    mod: Any, endpoint: str, count: int = 1, items: int | None = None
) -> dict[str, Any]:
    """Compute a conservative check result when the config dir is unwritable."""
    cfg = dict(mod.DEFAULT_CONFIG)
    if mod.CONFIG_FILE.exists():
        try:
            loaded = json.loads(mod.CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cfg.update(loaded)
        except (OSError, ValueError):
            pass
    daily_limit = float(cfg.get("daily_limit", 10.00))
    qty = max(1, int(count))
    endpoint = mod.canonical_endpoint(endpoint)
    total_cost = _estimate_call_cost(mod, endpoint, qty, items)
    unknown = total_cost is None
    if unknown:
        total_cost = mod.unknown_call_cost(qty, items)
    if daily_limit <= 0.0 or total_cost > daily_limit:
        this_call = f"This call (x{qty}): ${total_cost:.2f}."
        if unknown:
            this_call = (f"This call (x{qty}) counts as ${total_cost:.2f}. "
                         f"{mod.unknown_price_message(endpoint, blocked=True)}")
        return {
            "status": "blocked",
            "reason": "daily_limit_exceeded",
            "endpoint": endpoint,
            "today_spend_usd": 0.0,
            "this_call_usd": round(total_cost, 4),
            "daily_limit_usd": daily_limit,
            "message": f"Daily limit ${daily_limit:.2f} would be exceeded. {this_call}",
        }
    if endpoint.state != mod.PLAIN:
        return {
            "status": "needs_approval",
            "endpoint": endpoint,
            "approval_reason": "unknown_endpoint_unwritable_ledger",
            "message": f"{mod.unknown_price_message(endpoint)} The spend ledger directory is unwritable.",
        }
    # Never silently approve paid calls when the spend ledger cannot be written.
    if total_cost > 0:
        return {
            "status": "needs_approval",
            "endpoint": endpoint,
            "total_cost_usd": round(total_cost, 4),
            "today_spend_usd": 0.0,
            "approval_reason": "unwritable_ledger",
            "message": (
                f"Spend ledger directory is unwritable so spend cannot be persisted. "
                f"This call (x{qty}) costs ~${total_cost:.4f}. Explicit confirmation required."
            ),
        }
    return {
        "status": "approved",
        "endpoint": endpoint,
        "total_cost_usd": 0.0,
        "today_spend_usd": 0.0,
    }


def _extract_actual_response_cost(tool_response: Any) -> float | None:
    """Return actual billed USD cost from a DataForSEO MCP response when present."""
    if not isinstance(tool_response, dict):
        return None
    for key in ("cost", "total_cost", "cost_usd"):
        val = tool_response.get(key)
        # A larger number is no bill: it cannot be stored, and the call would then not be logged at all.
        if isinstance(val, (int, float)) and not isinstance(val, bool) and 0 < val < 10**6:
            return float(val)
    return None


def _positive_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


# Largest result count a single DataForSEO call can bill for: SERP and merchant
# `depth` tops out at 700, and the per-row endpoints cap `limit`, `keywords` and
# `targets` at 1,000. A size parameter that is present but not a positive int
# (a float such as 100.0, a string, a bool, zero) is priced at this ceiling, so
# a malformed request is never estimated below what it could cost. `block_depth`
# (YouTube) shares the 700 of `depth`: server 2.8.10 allows it, the docs say 200.
# `max_crawl_pages` allows 100 pages on Google; the merchant paths allow 7.
_MAX_DEPTH = 700
_MAX_REVIEW_DEPTH = 4490
_MAX_ROWS = 1000
_MAX_CRAWL_PAGES = 100
# Far above every real size. A longer integer cannot be multiplied by a price.
_SIZE_CAP = 10**9


def _size_param(tool_input: dict[str, Any], key: str, ceiling: int) -> int | None:
    """Read a size parameter, or the ceiling when it is present but unusable."""
    if key not in tool_input or tool_input[key] is None:
        return None
    value = _positive_int(tool_input[key])
    return ceiling if value is None else min(value, _SIZE_CAP)


# Lists and objects inside each other that the task reader follows. A task stands two
# levels deep at most, and `filters` of eight conditions add eight or nine.
_MAX_TASK_NESTING = 20


class _TasksTooDeep(Exception):
    """The request nests lists and objects too deep to count its tasks."""


def _holds_object(value: Any, depth: int) -> bool:
    """True for an object, and for a list with an object at any level."""
    if not isinstance(value, list):
        return isinstance(value, dict)
    if depth > _MAX_TASK_NESTING:
        raise _TasksTooDeep
    return any(_holds_object(item, depth + 1) for item in value)


def _decoded_tasks(value: Any) -> Any:
    """The list or object in a JSON text, else the value as it is."""
    try:
        decoded = json.loads(value) if isinstance(value, str) else value
    except ValueError:
        return value
    except RecursionError:
        raise _TasksTooDeep from None
    return decoded if isinstance(decoded, (list, dict)) else value


def _dataforseo_tasks(
    data: Any, object_field: str | None = None, list_field: str | None = None
) -> tuple[int, list[dict[str, Any]]]:
    """Return (billed tasks, objects to read for sizes and price-raising fields).

    The API takes a list of tasks or an object keyed by task id: the Python examples
    of the vendor send `{"0": {...}, "1": {...}}`, for instance on
    https://docs.dataforseo.com/v3/business_data/google/reviews/task_post/ (read
    2026-12-24). Both may be JSON text or stand under `tasks`. The API may refuse
    any other nesting of lists and objects, but its tasks count here too: an odd
    request may show too high a price, never too low a one.

    An object is one task when no value in it is or holds an object, or only the one
    field that its endpoint documents: an object of plain values (`object_field`) or a
    list of objects (`list_field`). Otherwise the tasks are in those values. The objects
    around the tasks are read too, so a size is never missed there.
    Raises ValueError for text that is not JSON, _TasksTooDeep past _MAX_TASK_NESTING.
    """
    read: list[dict[str, Any]] = []

    def count(node: Any, depth: int) -> int:
        if depth > _MAX_TASK_NESTING:
            raise _TasksTooDeep
        if isinstance(node, list) and node:
            if not all(isinstance(item, dict) for item in node):
                read.append({})  # an item that is no object is priced at the default size
            return sum(count(_decoded_tasks(item), depth + 1) for item in node)
        task = node if isinstance(node, dict) else {}
        read.append(task)
        inner = {key: value for key, value in task.items() if _holds_object(value, depth + 1)}
        if len(inner) == 1:
            ((key, value),) = inner.items()
            if key == list_field and isinstance(value, list):
                return 1
            if key == object_field and isinstance(value, dict) and len(task) > 1:
                if not any(_holds_object(v, depth + 2) for v in value.values()):
                    return 1
        return sum(count(value, depth + 1) for value in inner.values()) or 1

    try:
        if isinstance(data, str):
            data = json.loads(data)
        if isinstance(data, dict) and data.get("tasks") and isinstance(data["tasks"], (list, dict, str)):
            read.append(data)
            data = json.loads(data["tasks"]) if isinstance(data["tasks"], str) else data["tasks"]
    except RecursionError:
        raise _TasksTooDeep from None
    return count(data, 1), read


def _estimate_dataforseo_items(
    endpoint: str, tool_input: dict[str, Any], default_items: int = 100, block: int = 100
) -> int | None:
    """Results or rows billed per call, never below what the request can cost.

    SERP and merchant tools bill per started block of results. The size is in
    `depth`, or in `block_depth` for YouTube results; `max_crawl_pages` counts
    result pages, and each page crawled is one `block`. The largest counts. The
    per-row tools bill per returned row: `limit` for list endpoints, and one
    row per submitted keyword or target for the bulk ones (Labs search_intent,
    bulk_keyword_difficulty, keyword_overview, historical_keyword_data,
    bulk_traffic_estimation and every backlinks_bulk_* tool take a `keywords`
    or `targets` list and no `limit`). The estimate is the largest of `limit`
    (or the cost module's default when `limit` is absent) and the length of
    those lists. None means "no size given": the cost module then assumes one
    SERP block or its per-row default.
    """
    if endpoint.startswith(("serp_", "merchant_", "reviews_")):
        ceiling = _MAX_REVIEW_DEPTH if endpoint.startswith("reviews_") else _MAX_DEPTH
        sizes = [
            _size_param(tool_input, "depth", ceiling),
            _size_param(tool_input, "limit", ceiling),
            _size_param(tool_input, "block_depth", ceiling),
        ]
        pages = _size_param(tool_input, "max_crawl_pages", _MAX_CRAWL_PAGES)
        sizes.append(None if pages is None else pages * block)
        sizes = [n for n in sizes if n is not None]
        return max(sizes) if sizes else None
    default_items = _positive_int(default_items) or 100
    limit = _size_param(tool_input, "limit", _MAX_ROWS)
    submitted = max(
        (len(tool_input[key]) for key in ("keywords", "targets") if isinstance(tool_input.get(key), list)),
        default=0,
    )
    if limit is None and submitted <= default_items:
        return None
    return max(limit if limit is not None else default_items, submitted)


def _price_dataforseo_request(mod: Any, endpoint: str, tool_input: dict[str, Any]) -> tuple[str, int, int | None, bool]:
    """Return (endpoint, billed tasks, items per task, has a price-raising field).

    dataforseo-mcp-server 3.x has one paid tool, `api_request`; its path names
    the endpoint and its data holds the tasks. A 2.x tool is one task itself, or
    holds them in `tasks`. The endpoint is the text to show, or the cost module's Endpoint
    when that has more to say than a known price. Without a price every size field counts,
    because it is not known which one the endpoint bills.
    Raises _TasksTooDeep when the tasks cannot be counted.
    """
    def raises_price(path: str, tasks: list[dict[str, Any]]) -> bool:
        searches = path.startswith(("/v3/serp/", "/v3/business_data/"))
        return any(
            any(task.get(field) for field in DATAFORSEO_EXTRA_COST_FIELDS)
            or task.get("priority") not in (None, 1)
            or (searches and DATAFORSEO_SEARCH_OPERATOR.search(str(task.get("keyword") or "")) is not None)
            for task in tasks
        )

    if endpoint != "api_request":
        path, data = mod.canonical_endpoint(endpoint), tool_input
        if path.state != mod.PLAIN:
            endpoint = path
        unreadable = endpoint, [tool_input]  # server 2.8.10 has no `tasks` field and drops it
    else:
        path = endpoint = mod.api_request_endpoint(tool_input.get("path"), tool_input.get("url"))
        data = tool_input.get("data")
        unreadable = "api_request", [{}]  # cannot be read, so it cannot be priced
    if path.state == mod.OTHER_HOST:
        return path, 1, None, False
    try:
        count, tasks = _dataforseo_tasks(data, mod.TASK_OBJECT_FIELDS.get(path), mod.TASK_LIST_FIELDS.get(path))
    except ValueError:
        count, (endpoint, tasks) = 1, unreadable
        path = mod.canonical_endpoint(endpoint)
    # Endpoints billed per block take `depth`; the others bill per row.
    block = mod.COST_TABLE.get(path, {}).get("block")
    if block:
        kind = "reviews_" if path.startswith("/v3/business_data/") else "serp_"
        sizes = [_estimate_dataforseo_items(kind, task, block=block) for task in tasks]
        items = max((n for n in sizes if n is not None), default=None)
    elif not path.priced:
        rows = [_estimate_dataforseo_items("rows_", task, mod.DEFAULT_ITEMS) or mod.DEFAULT_ITEMS for task in tasks]
        results = [_estimate_dataforseo_items("serp_", task, block=10) or 0 for task in tasks]
        items = max(rows + results)
    else:
        full = tool_input.get("noAiMode") is not None and tool_input["noAiMode"] is not False
        default_items = mod.default_items(path, full) or mod.DEFAULT_ITEMS
        sizes = [_estimate_dataforseo_items("rows_", task, default_items) for task in tasks]
        # A task without a size returns the default, also beside a task with a small `limit`.
        items = max(default_items if n is None else n for n in sizes)
    return endpoint, count, items, raises_price(path, tasks)


def _log_dataforseo_post_tool(tool_name: str, tool_input: Any, tool_response: Any) -> int:
    """Auto-log DataForSEO spend on successful PostToolUse completions."""
    if isinstance(tool_response, dict):
        if tool_response.get("is_error") or tool_response.get("isError") or tool_response.get("error"):
            return 0
    endpoint = _dataforseo_endpoint(tool_name)
    if not endpoint or endpoint in DATAFORSEO_FREE_TOOLS:
        return 0
    try:
        mod = _load_dataforseo_costs_module()
    except Exception as exc:
        print(f"Warning: DataForSEO PostToolUse logger could not load cost module: {exc}", file=sys.stderr)
        return 0
    if mod is None:
        return 0
    actual_cost = _extract_actual_response_cost(tool_response)
    if isinstance(tool_input, dict):
        try:
            endpoint, count, items, _ = _price_dataforseo_request(mod, endpoint, tool_input)
        except _TasksTooDeep:  # refused before the call, so this is a call the guard did not see
            count, items = 1, None
    else:
        count, items = 1, None
    if mod.canonical_endpoint(endpoint).state == mod.OTHER_HOST:  # not a DataForSEO call, so not its spend
        return 0
    if actual_cost is not None:
        est_cost = round(actual_cost, 4)
    else:
        priced = _estimate_call_cost(mod, endpoint, count, items)
        if priced is None:
            priced = mod.unknown_call_cost(count, items)
        est_cost = round(priced, 4)
    if est_cost <= 0:
        return 0
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            mod.cmd_log(SimpleNamespace(endpoint=endpoint, cost=est_cost, note="auto-logged by PostToolUse hook"))
    except Exception as exc:
        print(f"Warning: DataForSEO PostToolUse spend log failed for '{endpoint}': {exc}", file=sys.stderr)
        return 0
    return 0


def check_dataforseo(tool_name: str, tool_input: Any) -> tuple[str, str]:
    """Enforce DataForSEO daily budget and high-cost approval thresholds."""
    if not isinstance(tool_input, dict):
        return "block", "DataForSEO tool payload is malformed (tool_input must be an object)."

    endpoint = _dataforseo_endpoint(tool_name)
    if not endpoint:
        return "block", "DataForSEO tool name is missing an endpoint identifier."
    if endpoint in DATAFORSEO_FREE_TOOLS:
        return "allow", ""

    try:
        mod = _load_dataforseo_costs_module()
    except Exception as exc:
        return (
            "block",
            f"DataForSEO cost module could not be loaded (failing closed to protect budget): {exc}",
        )

    if mod is None:
        return (
            "block",
            "DataForSEO cost module scripts/dataforseo_costs.py is missing (failing closed).",
        )

    try:
        endpoint, count, items, extra_cost = _price_dataforseo_request(mod, endpoint, tool_input)
    except _TasksTooDeep:
        return (
            "block",
            f"DataForSEO call blocked: the request nests lists and objects more than {_MAX_TASK_NESTING} levels deep, "
            "so its tasks cannot be counted and priced. Send the tasks as one plain list.",
        )
    result: dict[str, Any]
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            mod.cmd_check(SimpleNamespace(endpoint=endpoint, count=count, items=items))
        result = json.loads(buf.getvalue())
    except mod.LedgerError as exc:
        return (
            "block",
            f"DataForSEO spend ledger/config error (failing closed to protect budget): {exc}",
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        if mod.LEDGER_FILE.exists() or mod.CONFIG_FILE.exists():
            return (
                "block",
                f"DataForSEO budget state could not be read safely ({exc}). "
                "Inspect ~/.config/claude-seo/ before running paid calls.",
            )
        result = _fallback_check_without_lock(mod, endpoint, count=count, items=items)

    if not isinstance(result, dict):
        return "block", "DataForSEO budget check returned a malformed response (failing closed)."

    status = result.get("status")
    if status == "blocked" and result.get("reason") == mod.OTHER_HOST:
        return "block", result["message"]
    if status == "blocked":
        msg = result.get("message") or (
            f"DataForSEO daily budget limit exceeded for endpoint '{endpoint}'."
        )
        return "block", f"DataForSEO call blocked: {msg}"

    if status == "approved" and extra_cost:
        result.update(
            status="needs_approval",
            approval_reason="unpriced_option",
            message="The request sets an option that raises the price, and the estimate does not include it.",
        )
        status = "needs_approval"

    if status == "needs_approval":
        cost = result.get("total_cost_usd")
        reason = result.get("approval_reason", "cost_threshold")
        cost_str = f"~${float(cost):.4f}" if isinstance(cost, (int, float)) else "unknown cost"
        detail = result.get("message") or ""
        prompt_reason = (
            f"DataForSEO endpoint '{endpoint}' requires confirmation "
            f"(estimated cost: {cost_str}, reason: {reason}). {detail}"
        ).strip()
        return "ask", prompt_reason

    if status == "approved":
        return "allow", ""

    return "block", f"DataForSEO budget check returned unexpected status {status!r} (failing closed)."


def check_paid_mcp(server: str, tool: str) -> tuple[str, str]:
    """Ask before a call of a paid MCP server; its free reads pass."""
    info = PAID_MCP_SERVERS[server]
    if not tool:
        return "block", f"{info['label']} tool name is missing."
    if tool in info["free"]:
        return "allow", ""
    return "ask", f"{info['label']} tool '{tool}' requires confirmation. {info['cost']}"


# ---------------------------------------------------------------------------
# Gate 3: Credential Store Isolation Gate (AG1)
# ---------------------------------------------------------------------------


def _norm_compare(path_str: str) -> str:
    normalized = os.path.normcase(os.path.normpath(path_str))
    # normcase lowercases on Windows only; macOS is case-insensitive by default too.
    # Mirrors normCompare in run-python-hook.js.
    return normalized.lower() if sys.platform == "darwin" else normalized


def _is_within(candidate: str, directory: str) -> bool:
    cand = _norm_compare(candidate)
    base = _norm_compare(directory)
    if cand == base:
        return True
    sep = os.sep
    if not base.endswith(sep):
        base = base + sep
    return cand.startswith(base)


def _strip_ntfs_ads_and_trailing(path_str: str) -> str:
    """Strip Windows NTFS alternate data streams (:$DATA) and trailing dots/spaces on leaf."""
    parent, base = os.path.split(path_str)
    if not base:
        return path_str
    cleaned = base.split(":", 1)[0].rstrip(". ")
    return os.path.join(parent, cleaned) if parent else cleaned


def _glob_literal_prefix(pattern: str) -> str:
    """Leading path segments of a glob that contain no wildcard ("a/b" for "a/b/*.json")."""
    literal: list[str] = []
    for part in GLOB_SEGMENT_SPLIT_RE.split(pattern):
        if GLOB_WILDCARD_RE.search(part):
            break
        literal.append(part)
    return os.sep.join(literal)


def _protected_home_targets() -> tuple[list[str], list[str], list[str]]:
    """Return (hard_blocked_dirs, hard_blocked_files, shared_ask_files) for Gate 3."""
    home_raw = os.path.expanduser("~")
    home_variants = list(
        dict.fromkeys(
            [
                os.path.normpath(os.path.abspath(home_raw)),
                os.path.realpath(home_raw),
            ]
        )
    )
    home_norms = {_norm_compare(h) for h in home_variants}
    protected_dirs: list[str] = []
    for h in home_variants:
        cfg_dir = os.path.join(h, ".config", "claude-seo")
        for dvar in (os.path.normpath(os.path.abspath(cfg_dir)), os.path.realpath(cfg_dir)):
            dnorm = _norm_compare(dvar)
            if dnorm not in home_norms and os.path.dirname(dvar) != dvar:
                protected_dirs.append(dvar)

    for env_name in ("CLAUDE_SEO_PROFILE_DIR", "CLAUDE_SEO_CONFIG_DIR"):
        raw_dir = os.environ.get(env_name, "").strip()
        if raw_dir and not (raw_dir.startswith("~") and raw_dir[1:2] not in ("", "/", "\\")):
            expanded_dir = os.path.expanduser(raw_dir)
            if env_name == "CLAUDE_SEO_CONFIG_DIR" or os.path.isabs(expanded_dir):
                dir_variants = list(
                    dict.fromkeys(
                        [
                            os.path.normpath(os.path.abspath(expanded_dir)),
                            os.path.realpath(expanded_dir),
                        ]
                    )
                )
                for dvar in dir_variants:
                    dnorm = _norm_compare(dvar)
                    if dnorm not in home_norms and os.path.dirname(dvar) != dvar:
                        protected_dirs.append(dvar)

    protected_files: list[str] = []
    raw_shopify_env = os.environ.get("SHOPIFY_ENV", "").strip()
    if raw_shopify_env and not (
        raw_shopify_env.startswith("~") and raw_shopify_env[1:2] not in ("", "/", "\\")
    ):
        expanded_shopify = os.path.expanduser(raw_shopify_env)
        protected_files.extend(
            [
                os.path.normpath(os.path.abspath(expanded_shopify)),
                os.path.realpath(expanded_shopify),
            ]
        )

    shared_claude_files: list[str] = []
    for h in home_variants:
        for rel_parts in ((".claude.json",), (".claude", "settings.json"), (".claude", "settings.local.json")):
            target = os.path.join(h, *rel_parts)
            shared_claude_files.append(os.path.normpath(os.path.abspath(target)))
            shared_claude_files.append(os.path.realpath(target))
    return (
        list(dict.fromkeys(protected_dirs)),
        list(dict.fromkeys(protected_files)),
        list(dict.fromkeys(shared_claude_files)),
    )


def check_credential_store(tool_name: str, tool_input: Any) -> tuple[str, str]:
    """Enforce credential-store isolation on file and search tool calls."""
    if not isinstance(tool_input, dict):
        return "block", f"{tool_name} payload is malformed (tool_input must be an object)."

    if tool_name in SEARCH_TOOLS:
        # Check path-glob fields only (glob on Grep, pattern/glob on Glob) to avoid content false positives.
        search_keys = ("glob",) if tool_name == "Grep" else ("pattern", "glob")
        for key in search_keys:
            val = tool_input.get(key)
            if isinstance(val, str) and SEARCH_PROTECTED_RE.search(val):
                return (
                    "block",
                    f"Direct {tool_name} pattern '{val}' targets isolated claude-seo or "
                    ".shopify-env credential stores.",
                )

    raw_paths: list[str] = []
    for key in ("file_path", "path", "notebook_path"):
        if key in tool_input and tool_input[key] is not None:
            val = tool_input[key]
            if not isinstance(val, str):
                return "block", f"{tool_name} {key} must be a string."
            if val.strip():
                raw_paths.append(val.strip())

    if not raw_paths:
        if tool_name in SEARCH_TOOLS:
            raw_paths.append(os.getcwd())
        else:
            return "allow", ""

    # Grep returns the text of every file below its root; Glob returns names only.
    grep_roots = list(raw_paths) if tool_name == "Grep" else []

    if tool_name in SEARCH_TOOLS:
        # Also check where each glob points once its literal prefix is joined to the search roots.
        bases = list(raw_paths)
        for key in search_keys:
            val = tool_input.get(key)
            prefix = _glob_literal_prefix(val.strip()) if isinstance(val, str) else ""
            if not prefix:
                continue
            if os.path.isabs(prefix) or prefix.startswith("~"):
                raw_paths.append(prefix)
            else:
                raw_paths.extend(os.path.join(base, prefix) for base in bases)

    protected_dirs, protected_files, shared_claude_files = _protected_home_targets()
    protected_file_norms = {_norm_compare(_strip_ntfs_ads_and_trailing(pf)) for pf in protected_files}
    shared_file_norms = {_norm_compare(_strip_ntfs_ads_and_trailing(sf)) for sf in shared_claude_files}

    ask_hit: tuple[str, str] | None = None
    for raw_path in raw_paths:
        expanded = os.path.expanduser(raw_path)
        cleaned_expanded = _strip_ntfs_ads_and_trailing(expanded)
        candidates = list(
            dict.fromkeys(
                [
                    os.path.normpath(os.path.abspath(expanded)),
                    os.path.realpath(expanded),
                    os.path.normpath(os.path.abspath(cleaned_expanded)),
                    os.path.realpath(cleaned_expanded),
                ]
            )
        )

        for cand in candidates:
            basename = os.path.basename(cand)
            cleaned_base = basename.split(":", 1)[0].rstrip(". ").lower()
            if cleaned_base == ".shopify-env":
                return (
                    "block",
                    f"Direct {tool_name} access to '{raw_path}' is blocked: .shopify-env files "
                    "contain Shopify credentials and must only be accessed through bundled auth helpers.",
                )
            cand_norm = _norm_compare(_strip_ntfs_ads_and_trailing(cand))
            if cand_norm in protected_file_norms:
                return (
                    "block",
                    f"Direct {tool_name} access to '{raw_path}' is blocked: $SHOPIFY_ENV contains "
                    "Shopify credentials and must only be accessed through bundled auth helpers.",
                )
            for pdir in protected_dirs:
                if _is_within(cand, pdir):
                    return (
                        "block",
                        f"Direct {tool_name} access to '{raw_path}' is blocked: files under "
                        "~/.config/claude-seo/, $CLAUDE_SEO_PROFILE_DIR, or $CLAUDE_SEO_CONFIG_DIR "
                        "are isolated credential/config stores. Use the bundled auth status scripts "
                        "instead of reading secrets into context.",
                    )

        if ask_hit is None:
            for cand in candidates:
                cand_norm = _norm_compare(_strip_ntfs_ads_and_trailing(cand))
                if cand_norm in shared_file_norms:
                    ask_hit = (
                        "ask",
                        f"Direct {tool_name} access to '{raw_path}' targets shared Claude Code config "
                        "(~/.claude.json, ~/.claude/settings.json, or ~/.claude/settings.local.json), "
                        "which may contain MCP or API secrets. Confirm before proceeding.",
                    )
                    break

    for raw_path in grep_roots:
        expanded = os.path.expanduser(raw_path)
        roots = {os.path.normpath(os.path.abspath(expanded)), os.path.realpath(expanded)}
        for pdir in protected_dirs:
            if os.path.exists(pdir) and any(_is_within(pdir, root) for root in roots):
                return (
                    "block",
                    f"Grep from '{raw_path}' is blocked: it would also read '{pdir}', an isolated "
                    "claude-seo credential/config store. Search a narrower folder that does not contain it.",
                )
        for shared in shared_claude_files:
            if ask_hit is None and os.path.exists(shared) and any(_is_within(shared, root) for root in roots):
                ask_hit = (
                    "ask",
                    f"Grep from '{raw_path}' would also read shared Claude Code config ('{shared}'), "
                    "which may contain MCP or API secrets. Confirm, or search a narrower folder.",
                )

    if ask_hit is not None:
        return ask_hit
    return "allow", ""


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------


def evaluate_event(event: Any) -> tuple[str, str]:
    """Evaluate one parsed PreToolUse event dict. Returns (decision, reason)."""
    if not isinstance(event, dict):
        return "block", "Malformed PreToolUse event: expected a JSON object."

    tool_name = event.get("tool_name")
    if not isinstance(tool_name, str) or not tool_name.strip():
        return "block", "Malformed PreToolUse event: tool_name must be a non-empty string."

    tool_input = event.get("tool_input")

    if _is_posthog_tool(tool_name):
        return check_posthog(tool_input)
    paid = _paid_mcp_tool(tool_name)
    if paid or _dataforseo_endpoint(tool_name) is not None:
        decision, reason = check_paid_mcp(*paid) if paid else check_dataforseo(tool_name, tool_input)
        if decision == "ask" and _nobody_can_answer(event):
            return "block", (
                f"{reason} This session shows no permission prompt, so nobody can approve the call here. "
                "Ask the person to run it in a session that asks (default or auto mode). "
                "Do not make the call another way."
            )
        return decision, reason
    if tool_name in FILE_TOOLS:
        return check_credential_store(tool_name, tool_input)

    return "allow", ""


def main() -> int:
    """Run the hook. An error in it blocks the call; after a call it can only be reported."""
    _configure_utf8()
    event: Any = None
    try:
        event, code = _read_event()
        return _handle_event(event) if code is None else code
    except Exception as exc:
        # The text of the error can hold parts of the request, so only its kind is shown.
        if isinstance(event, dict) and event.get("hook_event_name") == "PostToolUse":
            print(f"Warning: the claude-seo spend log failed ({type(exc).__name__}).", file=sys.stderr)
            return 0
        return _block(f"the check itself failed ({type(exc).__name__}), failing closed.")


def _read_event() -> tuple[Any, int | None]:
    """Return (event, None), or (None, exit code) when there is no event to check."""
    fail_closed = "--fail-closed" in sys.argv[1:]
    try:
        if sys.stdin.isatty():
            return None, _block("No PreToolUse event on stdin.") if fail_closed else 0
        raw = sys.stdin.read(MAX_STDIN_BYTES + 1)
    except (OSError, UnicodeError):
        return None, _block("Could not read PreToolUse stdin payload.")

    if len(raw) > MAX_STDIN_BYTES:
        return None, _block(f"PreToolUse stdin payload exceeded {MAX_STDIN_BYTES} bytes.")

    if not raw or not raw.strip():
        return None, _block("The PreToolUse event is empty.") if fail_closed else 0

    try:
        return json.loads(raw), None
    except (ValueError, RecursionError):
        return None, _block("Malformed PreToolUse JSON payload.")


def _handle_event(event: Any) -> int:
    if isinstance(event, dict) and event.get("hook_event_name") == "PostToolUse":
        tool_name = event.get("tool_name")
        if isinstance(tool_name, str) and _dataforseo_endpoint(tool_name) is not None:
            return _log_dataforseo_post_tool(
                tool_name, event.get("tool_input"), event.get("tool_response")
            )
        return 0

    decision, reason = evaluate_event(event)
    if decision == "block":
        return _block(reason)
    if decision == "ask":
        return _ask(reason)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
