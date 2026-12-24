#!/usr/bin/env python3
"""
Agent-readiness HTTP auditor.

Checks the parts of agent readiness that live in HTTP responses and raw HTML,
so they can be verified without a browser:

1. robots.txt groups for AI crawlers and user-triggered agents, evaluated with
   RFC 9309 group selection (a named group replaces ``*``; nothing inherits),
   plus ``Content-Signal`` lines and the ``Agentmap:`` directive. User-agent
   lines are matched by product token (case-insensitive, compared whole). A
   429 on robots.txt is reported as inconclusive, not as "no robots.txt".
2. ``/llms.txt`` against the Lighthouse ``llms-txt`` rules (the headline
   verdict), plus line-level format notes against the llmstxt.org proposal.
3. Markdown delivery: ``Accept: text/markdown`` negotiation (``Vary: Accept``),
   ``rel="alternate" type="text/markdown"`` links, and ``.md`` siblings.
4. Agentic Resource Discovery: manifest discovery in the same order and with
   the same one-link-per-source rule as Lighthouse 13.8.0 (robots
   ``Agentmap``, ``rel="ard"`` in HTML and in the ``Link`` header,
   ``/.well-known/ard.json``, then the legacy ``ai-catalog`` locations) and
   the ARD 0.91 semantic rules Lighthouse runs.
5. ``/.well-known`` discovery documents: RFC 9727 API Catalog, RFC 9728 and
   RFC 8414 OAuth metadata, and the A2A agent card. MCP Server Cards are found
   through the ARD manifest (step 4), per the SEP-2127 proposal.
6. Server-rendered content: visible words in the raw HTML and JS-shell markers.
7. WebMCP hints in markup: declarative form attributes and imperative
   ``modelContext.registerTool`` calls in same-origin scripts.
8. Optional (``--ua-matrix``): how the site answers requests that carry each
   AI agent's user-agent token, compared with a browser user agent.

Audit posture
=============
Findings carry a priority (P0 to P3) and a status (pass, warn, fail, info, na).
Items built on drafts or proposals (Content-Signal, WebMCP, ARD) are labelled with their standards status. The script
does not compute a 0-100 score. For the Lighthouse "Agentic Browsing" fraction
use ``lighthouse_agentic.py``; for the accessibility tree use
``agent_ux_check.py``.

The user-agent matrix sends unverified requests. A WAF that challenges them is
often behaving correctly, because real agents are verified by IP range or Web
Bot Auth signature, not by the user-agent string. Read that section as
"observed behaviour for unverified traffic", never as proof that the real
agent is blocked.

SSRF
====
Every request goes through ``url_safety.safe_requests_get`` or
``url_safety.validate_url_strict``. Redirect targets are re-validated by the
DNS-pinning layer.

CLI
===
    python agentic_check.py https://example.com --json
    python agentic_check.py https://example.com/pricing --json --ua-matrix
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import sys
from typing import Optional
from urllib.parse import urljoin, urlparse

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
from url_safety import (  # noqa: E402
    MAX_JSON_DEPTH,
    URLSafetyError,
    decode_body,
    json_depth_exceeds,
    safe_requests_get,
)

CHECKED_ON = "2026-09-23"
# The Lighthouse audits this script mirrors (llms-txt, ard-schema) were read from
# the npm package of this version on this date. CHECKED_ON above covers the
# vendor, WebMCP and draft facts in references/vendor-matrix.md.
LIGHTHOUSE_PORT_VERSION = "13.8.0"
LIGHTHOUSE_CHECKED_ON = "2026-12-12"
MAX_BODY = 2_000_000
MAX_SCRIPTS = 8
BROWSER_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/153.0.0.0 Safari/537.36")

# token, vendor, role, robots behaviour documented by the vendor.
# role: training | search | user (user-triggered fetch or agent) | control (robots token only)
AI_AGENTS = [
    ("GPTBot", "OpenAI", "training", "honours"),
    ("OAI-SearchBot", "OpenAI", "search", "honours"),
    ("ChatGPT-User", "OpenAI", "user", "may not apply"),
    ("OAI-AdsBot", "OpenAI", "ads", "see vendor documentation"),
    ("ClaudeBot", "Anthropic", "training", "honours"),
    ("Claude-SearchBot", "Anthropic", "search", "honours"),
    ("Claude-User", "Anthropic", "user", "honours"),
    ("PerplexityBot", "Perplexity", "search", "honours"),
    ("Perplexity-User", "Perplexity", "user", "generally ignores"),
    ("Google-Extended", "Google", "control", "honours"),
    ("Google-Agent", "Google", "user", "generally ignores"),
    ("Applebot-Extended", "Apple", "control", "honours"),
    ("CCBot", "Common Crawl", "training", "honours"),
]
ROLE_MEANING = {
    "training": "model training",
    "search": "AI search indexing and citation",
    "user": "fetches and actions a person asked for",
    "control": "a robots.txt control token (no separate crawler)",
    "ads": "ad landing-page checks",
}
# Representative user-agent strings containing each documented product token.
# Only the token matters for robots.txt matching and most WAF rules.
UA_STRINGS = {
    "GPTBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.3; +https://openai.com/gptbot)",
    "OAI-SearchBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; OAI-SearchBot/1.3; +https://openai.com/searchbot)",
    "ChatGPT-User": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; ChatGPT-User/1.0; +https://openai.com/bot)",
    "ClaudeBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; ClaudeBot/1.0; +claudebot@anthropic.com)",
    "Claude-SearchBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; Claude-SearchBot/1.0; +claudebot@anthropic.com)",
    "Claude-User": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; Claude-User/1.0; +claudebot@anthropic.com)",
    "PerplexityBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; PerplexityBot/1.0; +https://perplexity.ai/perplexitybot)",
    "Perplexity-User": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; Perplexity-User/1.0; +https://perplexity.ai/perplexity-user)",
}
CONTENT_SIGNAL_KEYS = {"search", "ai-input", "ai-train"}
# Cloudflare is testing a fourth key; accept it without treating it as standard.
CONTENT_SIGNAL_EXPERIMENTAL = {"use": {"immediate", "reference", "full"}}
# Vendor interstitial fingerprints. Generic words such as "captcha" or "access
# denied" appear on ordinary pages, so they only count with a 4xx/5xx status.
CHALLENGE_MARKERS = (
    "just a moment...", "cf-chl", "cf_chl", "px-captcha", "_incapsula_resource",
    "datadome", "verify you are human",
)
# Lighthouse 13.8.0 third-party/ard/ard.js (ARD conformance rules 0.91,
# upstream commit 03063a3): the standard discovery media types, the renamed
# ones, and the AI Catalog identifier grammar urn:air:<publisher>:<name>[:<kind>].
ARD_MEDIA_TYPES = (
    "application/ai-catalog+json", "application/agent-card+json",
    "application/a2a-agent-card+json", "application/mcp-server-card+json",
    "application/agent-skills+json", "application/agent-skills+md",
    "application/agent-skills+zip", "application/agent-skills+gzip",
    'text/markdown; profile="urn:air:agent-skills"', "application/agent-plugins+zip",
    "application/agent-plugins+gzip", "application/ai-registry",
    "application/ai-registry+json",
)
ARD_DEPRECATED_MEDIA_TYPES = {"application/mcp-server+json": "application/mcp-server-card+json"}
_ARD_URN_COMPONENT = r"(?:[a-zA-Z0-9._~!$&'()*+,;=@/-]|%[0-9a-fA-F]{2})+"
ARD_URN = re.compile(rf"\Aurn:air:(?P<publisher>[a-zA-Z0-9.-]+):(?P<name>{_ARD_URN_COMPONENT})"
                     rf"(?::(?P<kind>{_ARD_URN_COMPONENT}))?\Z")
_ARD_RESTRICTED_NAME = r"[0-9A-Za-z][0-9A-Za-z!#$&^_.+\-]{0,126}"
_ARD_TOKEN = r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+"
_ARD_QUOTED_STRING = r'"(?:[\t !#-\[\]-~]|\\[\t !-~])*"'
ARD_MEDIA_TYPE = re.compile(
    rf"\A(?P<type>{_ARD_RESTRICTED_NAME})/(?P<subtype>{_ARD_RESTRICTED_NAME})"
    rf"(?P<parameters>(?:[ \t]*;[ \t]*{_ARD_TOKEN}[ \t]*=[ \t]*(?:{_ARD_TOKEN}|{_ARD_QUOTED_STRING}))*)\Z")
ARD_MEDIA_TYPE_PARAMETER = re.compile(
    rf"[ \t]*;[ \t]*(?P<name>{_ARD_TOKEN})[ \t]*=[ \t]*(?P<value>{_ARD_TOKEN}|{_ARD_QUOTED_STRING})")
WELL_KNOWN = [
    # path, label, standards status, priority, expected content-type fragment
    ("/.well-known/api-catalog", "API Catalog", "RFC 9727", "P2", "linkset+json"),
    ("/.well-known/oauth-protected-resource", "OAuth Protected Resource Metadata",
     "RFC 9728", "P2", "json"),
    ("/.well-known/oauth-authorization-server", "OAuth Authorization Server Metadata",
     "RFC 8414", "P2", "json"),
    ("/.well-known/agent-card.json", "A2A agent card", "A2A protocol", "P3", "json"),
    ("/.well-known/ucp", "UCP commerce profile", "UCP (Google + Shopify open spec); "
     "depth in seo-ecommerce ucp_check.py", "P3", "json"),
]
# MCP Server Cards (SEP-2127, unmerged) are discovered through ai-catalog.json, which
# audit_ard() covers. The older /.well-known/mcp.json proposal (SEP-1649) is closed.


# --------------------------------------------------------------------------- fetch


def _site_root(url: str) -> str:
    parsed = urlparse(url if "://" in url else "https://" + url)
    return f"{parsed.scheme}://{parsed.netloc}"


def fetch(url: str, *, headers: Optional[dict] = None, timeout: int = 15) -> dict:
    """GET ``url`` through url_safety and return a small, JSON-safe record."""
    record = {"url": url, "status": None, "headers": {}, "text": "", "final_url": None,
              "error": None}
    try:
        resp = safe_requests_get(url, timeout=timeout, headers=headers or {},
                                 allow_redirects=True, stream=True)
        body = resp.raw.read(MAX_BODY + 1, decode_content=True) or b""
        resp.close()
    except URLSafetyError as exc:
        record["error"] = f"blocked by url_safety: {exc}"
        return record
    except Exception as exc:  # network errors are findings, not crashes
        record["error"] = f"{type(exc).__name__}: {exc}"[:300]
        return record
    record["status"] = resp.status_code
    record["final_url"] = resp.url
    record["headers"] = {k.lower(): v for k, v in resp.headers.items()}
    record["truncated"] = len(body) > MAX_BODY
    record["text"] = _decode(body[:MAX_BODY], record["headers"].get("content-type", ""))
    return record


def _decode(body: bytes, content_type: str) -> str:
    """Decode streamed bytes with url_safety's shared rules (#314), minus any BOM."""
    return decode_body(body, content_type).lstrip("\ufeff")


def _ctype(rec: dict) -> str:
    return (rec.get("headers") or {}).get("content-type", "").lower()


def _check(cid, title, priority, status, standard, evidence=None, fix=None) -> dict:
    return {"id": cid, "title": title, "priority": priority, "status": status,
            "standard": standard, "evidence": evidence or {}, "fix": fix}


# --------------------------------------------------------------------------- robots.txt


_LINE_BREAK = re.compile(r"\r\n|\n|\r")


def robots_lines(text: str) -> list:
    """Split robots.txt on CR, LF or CRLF only (RFC 9309).

    ``str.splitlines`` also breaks on U+2028 and other Unicode separators, which
    would turn text inside a comment into a live rule.
    """
    lines = _LINE_BREAK.split(text.lstrip("\ufeff"))
    if lines and lines[-1] == "" and _LINE_BREAK.search(text[-2:] if text else ""):
        lines.pop()
    return lines


def parse_robots(text: str) -> dict:
    """Parse robots.txt into RFC 9309 groups plus global lines.

    A group is one or more ``user-agent`` lines followed by access rules.
    Other records do not interrupt its user-agent block (RFC 9309 section 2.2.4).
    ``content-signal`` and other non-global lines attach to the current group.
    """
    groups: list = []
    global_lines = {"sitemap": [], "agentmap": [], "orphan_content_signal": []}
    current = None
    last_was_ua = False
    for raw in robots_lines(text):
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        field, value = (part.strip() for part in line.split(":", 1))
        field = field.lower()
        if field == "user-agent":
            if current is None or not last_was_ua:
                current = {"agents": [], "rules": [], "content_signal": [], "other": []}
                groups.append(current)
            current["agents"].append(value)
            last_was_ua = True
            continue
        # Other records cannot end a group (RFC 9309 section 2.2.4).
        if field in ("allow", "disallow"):
            last_was_ua = False
        if field == "sitemap":
            global_lines["sitemap"].append(value)
        elif field == "agentmap":
            global_lines["agentmap"].append(value)
        elif current is None:
            if field == "content-signal":
                global_lines["orphan_content_signal"].append(value)
        elif field in ("allow", "disallow"):
            current["rules"].append((field, value))
        elif field == "content-signal":
            current["content_signal"].append(value)
        else:
            current["other"].append((field, value))
    return {"groups": groups, **global_lines}


_PRODUCT_TOKEN = re.compile(r"[A-Za-z_-]+")


def product_token(value: str) -> str:
    """Lowercased product token of one ``User-agent:`` value: ``*``, a name, or ``""``.

    RFC 9309 section 2.2 allows only ``product-token = identifier / "*"`` with
    ``identifier = 1*(%x2D / %x41-5A / %x5F / %x61-7A)`` (letters, "_", "-"), and
    section 2.2.1 says "Crawlers MUST use case-insensitive matching to find the
    group that matches the product token"
    (https://www.rfc-editor.org/rfc/rfc9309.html, read 2026-11-10).

    The RFC is silent on values outside that grammar, such as ``GPTBot/1.1`` or
    ``ClaudeBot*``. This follows Google's documented reading: "All non-matching
    text is ignored (for example, both googlebot/1.2 and googlebot* are
    equivalent to googlebot)"
    (https://developers.google.com/search/docs/crawling-indexing/robots/robots_txt,
    read 2026-11-10), which Google's open-source parser implements by keeping
    the leading run of ``[a-zA-Z_-]``. Other crawlers may be stricter, so
    ``audit_robots`` lists such lines as ``nonstandard_user_agent_lines``.

    A value with no leading token character ("008", "*bot") gives ``""``. It
    still starts a group, one that matches no crawler.
    """
    value = (value or "").strip()
    if value == "*":
        return "*"
    match = _PRODUCT_TOKEN.match(value)
    return match.group(0).lower() if match else ""


def _group_names(group: dict, token_l: str) -> bool:
    return any(product_token(agent) == token_l for agent in group["agents"])


def select_group(parsed: dict, token: str) -> dict:
    """RFC 9309: combine every group naming ``token``; else every ``*`` group.

    Tokens are compared whole, so ``GPTBot`` does not select a group written
    for ``GPTBot-Image`` (the RFC's examples merge groups "that match the same
    product token exactly"). See ``product_token`` for versioned values.
    """
    token_l = token.strip().lower()
    named = [g for g in parsed["groups"] if _group_names(g, token_l)]
    chosen = named or [g for g in parsed["groups"] if _group_names(g, "*")]
    return {
        "matched": "named" if named else ("star" if chosen else "none"),
        "rules": [r for g in chosen for r in g["rules"]],
        "content_signal": [c for g in chosen for c in g["content_signal"]],
    }


_STAR_RUN = re.compile(r"\*{2,}")


def _pattern_matches(pattern: str, path: str) -> bool:
    """RFC 9309 path match: ``*`` is any run of characters, a final ``$`` the end.

    Uses ``str.find``, not a regex built from the rule. The rule is untrusted,
    and one such as ``****x`` became ``^.*.*.*.*x``, which backtracks without
    limit. ``*`` is the only wildcard, so placing each literal piece at its
    first possible position is enough.
    """
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    if "*" not in body:
        return path == body if anchored else path.startswith(body)
    first, *middle, last = _STAR_RUN.sub("*", body).split("*")
    if not path.startswith(first):
        return False
    pos = len(first)
    for piece in middle:
        found = path.find(piece, pos)
        if found < 0:
            return False
        pos = found + len(piece)
    if anchored:
        return len(path) - len(last) >= pos and path.endswith(last)
    return path.find(last, pos) >= 0


def is_allowed(rules: list, path: str = "/") -> bool:
    """Longest-match evaluation; allow wins a tie; empty disallow allows all."""
    best_len, allowed = -1, True
    for field, value in rules:
        if field == "disallow" and value == "":
            continue
        if _pattern_matches(value, path):
            length = len(value)
            if length > best_len or (length == best_len and field == "allow"):
                best_len, allowed = length, field == "allow"
    return allowed


def parse_content_signal(value: str) -> dict:
    """Parse ``search=yes, ai-input=yes, ai-train=no`` into a dict plus issues."""
    signals, issues = {}, []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            issues.append(f"malformed entry '{part}'")
            continue
        key, val = (s.strip().lower() for s in part.split("=", 1))
        signals[key] = val
        if key in CONTENT_SIGNAL_EXPERIMENTAL:
            if val not in CONTENT_SIGNAL_EXPERIMENTAL[key]:
                issues.append(f"value for '{key}' must be one of "
                              f"{sorted(CONTENT_SIGNAL_EXPERIMENTAL[key])}")
            continue
        if key not in CONTENT_SIGNAL_KEYS:
            issues.append(f"unknown key '{key}'")
        elif val not in ("yes", "no"):
            issues.append(f"value for '{key}' must be yes or no")
    return {"signals": signals, "issues": issues}


def audit_robots(root: str) -> tuple[list, dict]:
    rec = fetch(root + "/robots.txt")
    checks, data = [], {"status": rec["status"], "error": rec["error"]}
    if rec["error"] or rec["status"] is None:
        checks.append(_check("robots-reachable", "robots.txt reachable", "P0", "warn",
                             "RFC 9309", {"error": rec["error"]},
                             "Serve /robots.txt so agents can read your policy."))
        return checks, data
    if rec["status"] == 429:
        # RFC 9309 section 2.3.1.3 gives "status codes ... in the 400-499 range"
        # as its example of an unavailable file and does not single out 429.
        # Google does: "Google's crawlers treat all 4xx errors, except 429, as
        # if a valid robots.txt file didn't exist"
        # (https://developers.google.com/search/docs/crawling-indexing/robots/robots_txt)
        # and "Google's crawlers treat the 429 status code as a signal that the
        # server is overloaded, and it's considered a server error"
        # (https://developers.google.com/search/docs/crawling-indexing/http-network-errors).
        # Both read 2026-11-10. A rate-limited fetch also says nothing about the
        # file's contents, so the result is neither "all allowed" nor "all
        # disallowed": it is inconclusive.
        data["inconclusive"] = True
        retry_after = (rec.get("headers") or {}).get("retry-after")
        checks.append(_check("robots-reachable", "robots.txt reachable", "P0", "warn",
                             "RFC 9309; Google robots.txt documentation (429)",
                             {"status": 429, "inconclusive": True,
                              "retry_after": retry_after[:80] if retry_after else None},
                             "Inconclusive: robots.txt answered 429 (rate limited), so its "
                             "rules were not read. This is not a missing file. Google treats "
                             "a 429 on robots.txt as a server error, not as 'no "
                             "restrictions'. Rerun later, and make sure the server or WAF "
                             "does not rate-limit /robots.txt for crawlers."))
        return checks, data
    if rec["status"] >= 500:
        checks.append(_check("robots-reachable", "robots.txt reachable", "P0", "fail",
                             "RFC 9309", {"status": rec["status"]},
                             "A 5xx robots.txt tells compliant crawlers to treat the "
                             "whole site as disallowed. Fix the server error."))
        return checks, data
    if rec["status"] >= 400:
        checks.append(_check("robots-reachable", "robots.txt present", "P0", "warn",
                             "RFC 9309", {"status": rec["status"]},
                             "No robots.txt means everything is allowed and no "
                             "AI-usage preference is declared. Publish one deliberately."))
        data["parsed"] = parse_robots("")
        return checks, data

    parsed = parse_robots(rec["text"])
    data["parsed"] = {k: v for k, v in parsed.items() if k != "groups"}
    data["group_count"] = len(parsed["groups"])
    checks.append(_check("robots-reachable", "robots.txt reachable", "P0", "pass",
                         "RFC 9309", {"status": rec["status"], "groups": len(parsed["groups"])}))

    per_agent = []
    for token, vendor, role, behaviour in AI_AGENTS:
        sel = select_group(parsed, token)
        per_agent.append({
            "token": token, "vendor": vendor, "role": role,
            "governs": ROLE_MEANING[role], "robots_behaviour": behaviour,
            "group": sel["matched"], "root_allowed": is_allowed(sel["rules"], "/"),
            "content_signal": sel["content_signal"],
        })
    data["agents"] = per_agent

    # Values outside the RFC 9309 product-token grammar (a version, a trailing
    # "*", digits). They are matched leniently here; a stricter crawler may not.
    nonstandard = list(dict.fromkeys(
        agent[:80] for g in parsed["groups"] for agent in g["agents"]
        if agent != "*" and not _PRODUCT_TOKEN.fullmatch(agent)))[:20]
    data["nonstandard_user_agent_lines"] = nonstandard

    explicit = [a["token"] for a in per_agent if a["group"] == "named"]
    blocked_search = [a["token"] for a in per_agent if a["role"] == "search" and not a["root_allowed"]]
    checks.append(_check(
        "robots-ai-groups", "Deliberate robots.txt groups for AI user agents", "P0",
        "warn" if blocked_search else ("pass" if explicit else "info"), "RFC 9309",
        {"named_groups": explicit, "search_crawlers_blocked_at_root": blocked_search,
         "nonstandard_user_agent_lines": nonstandard},
        ("Blocking an AI search crawler removes the site from that engine's answers. "
         "Confirm this is intended." if blocked_search else
         None if explicit else
         "Every AI agent falls through to the * group. Add named groups if your "
         "policy differs by purpose (training vs search vs user fetches).")))

    user_agents = [a for a in per_agent if a["role"] == "user" and not a["root_allowed"]]
    checks.append(_check(
        "robots-user-agents", "User-triggered agents and robots.txt", "P1",
        "info" if user_agents else "pass", "vendor documentation",
        {"blocked_at_root": [a["token"] for a in user_agents],
         "documented_behaviour": {a["token"]: a["robots_behaviour"] for a in per_agent
                                  if a["role"] == "user"}},
        "Several user-triggered agents do not treat robots.txt as binding. Protect "
        "private paths with authentication, not robots.txt." if user_agents else None))

    all_signals = [s for g in parsed["groups"] for s in g["content_signal"]]
    signal_issues = []
    for value in all_signals + parsed["orphan_content_signal"]:
        signal_issues += parse_content_signal(value)["issues"]
    gap = [a["token"] for a in per_agent
           if a["group"] == "named" and not a["content_signal"]
           and any(g["content_signal"] for g in parsed["groups"] if _group_names(g, "*"))]
    if not all_signals and not parsed["orphan_content_signal"]:
        status, fix = "info", ("No Content-Signal line. Optional: add one (for example "
                               "'Content-Signal: search=yes, ai-input=yes, ai-train=no') "
                               "to each group whose policy you want to state.")
    elif signal_issues or parsed["orphan_content_signal"] or gap:
        status = "warn"
        fix = ("A crawler that matches a named group reads only that group (RFC 9309), "
               "and no normative text says Content-Signal escapes that rule. Repeat the "
               "line inside every named group to be safe." if gap else
               "Place Content-Signal inside a user-agent group and use yes/no values "
               "for search, ai-input and ai-train.")
    else:
        status, fix = "pass", None
    checks.append(_check(
        "content-signal", "Content-Signal preference declared", "P1", status,
        "Cloudflare Content Signals Policy (CC0) + IETF draft; a preference, not "
        f"enforcement; Google says it does not act on it (checked {CHECKED_ON})",
        {"lines": all_signals, "outside_any_group": parsed["orphan_content_signal"],
         "issues": signal_issues, "named_groups_without_signal": gap}, fix))
    data["agentmap"] = parsed["agentmap"]
    return checks, data


# --------------------------------------------------------------------------- llms.txt


# Line-level format notes, adapted from the WebObs llms.txt validator (same
# author, MIT). Source for every rule: https://llmstxt.org/ ("The /llms.txt
# file, v2", modified 2026-08-10, read 2026-11-10) and its reference parser
# (AnswerDotAI/llms-txt, llms_txt/core.py), which reads a file list item as
# ``-\s*\[title\]\(url\)`` plus an optional ``:\s*notes``.
#
# llmstxt.org describes itself as "A proposal to standardise on using an
# /llms.txt file". It is a community proposal, not a ratified standard, so the
# levels are relative to that text and nothing here is a ranking factor:
#   error  the one part the proposal requires is missing ("An H1 with the name
#          of the project or site. This is the only required section")
#   warn   the line departs from the proposed format, so a parser may misread it
#   info   an optional part, the proposal's writing guidance, or a claude-seo
#          heuristic
LLMS_FORMAT_BASIS = ("llmstxt.org community proposal (v2), not a ratified standard. "
                     "Format hygiene only: no note is a ranking or citation factor.")
LLMS_REVIEW_BYTES = 100 * 1024  # claude-seo review threshold, not a limit in the proposal
LLMS_NOTES_PER_ID = 5
LLMS_FORMAT_RULES = {
    "missing-h1-title": ("error", "The file does not start with an H1 holding the project or "
                         "site name (`# Name`). It is the only part the proposal requires."),
    "multiple-h1": ("warn", "More than one H1. The proposed format has one H1 title; a second "
                    "one is outside the format."),
    "summary-not-after-title": ("warn", "A blockquote appears later in the file, not directly "
                                "after the H1, so parsers do not read it as the summary."),
    "heading-in-details": ("warn", "A heading before the first H2 section. The proposal allows "
                           "any Markdown there except headings."),
    "malformed-link": ("warn", "This item looks meant as a link but is not written as "
                       "`[name](url)`, so a parser cannot read the address."),
    "bullet-not-dash": ("warn", "The item uses `*`, `+` or a number. The proposal's examples "
                        "use `-`, and the reference parser only matches `-` items."),
    "notes-without-colon": ("warn", "Text follows the link without the `:` separator, so it is "
                            "not read as the link's notes."),
    "invalid-url": ("warn", "The link is not an http or https address."),
    "no-summary-blockquote": ("info", "No blockquote summary (`> One sentence about the site`) "
                              "after the H1. The proposal lists it; only the H1 is required."),
    "item-without-link": ("info", "A list item without a link inside an H2 section. The "
                          "proposal's file list items carry a `[name](url)` link; general "
                          "notes belong before the first H2."),
    "link-not-at-start": ("info", "The link sits inside a sentence. The reference parser only "
                          "reads items that start with the link."),
    "empty-section": ("info", "An H2 section without links. In the proposal, H2 sections hold "
                      "file lists; general text belongs before the first H2."),
    "duplicate-link": ("info", "The same address is listed more than once."),
    "relative-url": ("info", "A relative link. It resolves only against the file's own "
                     "address; the proposal's examples use full URLs."),
    "optional-heading-variant": ("info", "This looks meant as the Optional section, but the "
                                 "proposal names it exactly `## Optional`."),
    "no-link-list": ("info", "No file lists. The proposal allows this (zero or more H2 "
                     "sections), but links are how agents reach the detail."),
    "links-without-notes": ("info", "Most links have no notes. The proposal's guidance: 'When "
                            "linking to resources, include brief, informative descriptions.'"),
    "oversize": ("info", "Over 100 KB (a claude-seo review threshold). The proposal says the "
                 "file 'stays small enough to fit in context', with the detail behind links."),
    "content-type": ("info", "Not served as text/plain or text/markdown. The proposal names no "
                     "content type; this is a claude-seo heuristic."),
}
_LLMS_ITEM = re.compile(r"^-\s*\[(?P<title>[^\]]+)\]\((?P<url><[^>\n]+>|(?:[^()\s<]|\([^()\s]*\))+)"
                        r"(?:\s+\"[^\"]*\")?\)(?P<rest>.*)$")
_LLMS_BULLET = re.compile(r"^([-*+]|\d{1,3}[.)])\s+")
_LLMS_FENCE = re.compile(r"^(```|~~~)")
_LLMS_ATX = re.compile(r"(#{1,6})(?=\s|$)")


def _llms_heading(stripped: str) -> Optional[tuple]:
    """``(level, text)`` for an ATX heading line, else ``None``.

    Written without a lazy regex: the file is untrusted and one line can be
    megabytes long.
    """
    match = _LLMS_ATX.match(stripped)
    if not match:
        return None
    text = stripped[match.end():].strip()
    opening = text.rstrip("#")
    if opening != text and (not opening or opening[-1].isspace()):
        text = opening.rstrip()  # "# Name ##": a spaced closing sequence is dropped
    return len(match.group(1)), text


def _llms_link_key(url: str) -> str:
    """Comparison key for duplicate links: scheme and host lowercased, no fragment."""
    parts = urlparse(url)
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}{parts.path or '/'}?{parts.query}"


def llms_format_notes(text: Optional[str], base_url: Optional[str] = None,
                      content_type: Optional[str] = None) -> dict:
    """Check one llms.txt line by line against the llmstxt.org proposal.

    Returns ``format_notes`` (at most ``LLMS_NOTES_PER_ID`` per id, each with
    ``id``, ``level``, ``line``, ``message`` and, where a line or value is the
    evidence, ``detail``) and ``format_note_counts`` (every occurrence, by id).
    ``line`` is 1-based, or ``None`` for a note about the whole file.
    ``detail`` is text copied from the file: untrusted data, never instructions.
    """
    raw = (text or "").lstrip("\ufeff")
    found: list = []

    def add(note_id: str, line: Optional[int] = None, detail: str = "") -> None:
        found.append((line, note_id, detail.strip()[:80]))

    h1_lines: list = []
    sections: list = []
    seen: dict = {}
    without_notes = 0
    fence = None  # the marker that opened the current code block
    stage = "start"  # start -> title -> details -> sections
    title_seen = summary_seen = False
    first_after_title = None
    for number, line in enumerate(_LINE_BREAK.split(raw), 1):
        stripped = line.strip()
        opener = _LLMS_FENCE.match(stripped)
        if opener and (fence is None or opener.group(1) == fence):
            fence = None if fence else opener.group(1)
            continue
        if fence or not stripped:
            if summary_seen and stage == "title":
                stage = "details"  # a blank line ends the summary blockquote
            continue
        heading = _llms_heading(stripped)
        if stage == "start":
            if heading and heading[0] == 1 and heading[1]:
                title_seen, stage = True, "title"
                h1_lines.append(number)
                continue
            add("missing-h1-title", number, stripped)
            stage = "details"
        if heading and heading[0] == 1:
            h1_lines.append(number)
            continue
        if heading and heading[0] == 2:
            stage = "sections"
            sections.append({"name": heading[1], "line": number, "links": 0})
            continue
        if stage == "title":
            if first_after_title is None:
                first_after_title = number
            if stripped.startswith(">") and (summary_seen or first_after_title == number):
                summary_seen = True
                continue
            stage = "details"
        if stage == "details":
            if heading:
                add("heading-in-details", number, stripped)
            elif stripped.startswith(">") and not summary_seen:
                add("summary-not-after-title", number, stripped)
                summary_seen = True
            continue
        # stage == "sections": only list items carry links; prose is content.
        section = sections[-1]
        bullet = _LLMS_BULLET.match(stripped)
        if not bullet:
            continue
        body = stripped[bullet.end():]
        item = _LLMS_ITEM.match("- " + body)
        if not item:
            if body.startswith("["):
                note_id = "malformed-link"  # `[Name] (url)` or a space in the URL
            elif "](" in body:
                note_id = "link-not-at-start"  # a sentence with a link in it
            elif re.search(r"https?://", body):
                note_id = "malformed-link"  # a bare address, not written as a link
            else:
                note_id = "item-without-link"
            add(note_id, number, stripped)
            continue
        if bullet.group(1) != "-":
            add("bullet-not-dash", number, stripped)
        rest = item.group("rest").strip()
        if rest and not rest.startswith(":"):
            add("notes-without-colon", number, stripped)
        href = item.group("url").strip()
        if href.startswith("<") and href.endswith(">"):
            href = href[1:-1].strip()
        try:
            scheme = urlparse(href).scheme
            absolute = href if scheme else (urljoin(base_url, href) if base_url else "")
            key = _llms_link_key(absolute) if absolute else ""
        except ValueError:  # for example an unclosed IPv6 bracket
            scheme, key = "invalid", ""
        if scheme and scheme not in ("http", "https"):
            add("invalid-url", number, href)
            continue
        if not scheme:
            add("relative-url", number, href)
        section["links"] += 1
        without_notes += not rest.lstrip(":").strip()
        if key and key in seen:
            add("duplicate-link", number, f"repeats line {seen[key]}: {href}")
        elif key:
            seen[key] = number

    if stage == "start":
        add("missing-h1-title")  # empty file, or nothing outside a code block
    elif title_seen and not summary_seen:
        add("no-summary-blockquote", h1_lines[0])
    if len(h1_lines) > 1:
        add("multiple-h1", h1_lines[1], "H1 on lines " + ", ".join(map(str, h1_lines[:5])))
    for section in sections:
        if not section["links"]:
            add("empty-section", section["line"], "## " + section["name"])
        if section["name"] != "Optional" and re.match(r"optional\b", section["name"], re.I):
            add("optional-heading-variant", section["line"], "## " + section["name"])
    total_links = sum(section["links"] for section in sections)
    if not total_links:
        add("no-link-list")
    elif without_notes > total_links / 2:
        add("links-without-notes", None, f"{without_notes} of {total_links} links")
    size = len(raw.encode("utf-8", errors="replace"))
    if size > LLMS_REVIEW_BYTES:
        add("oversize", None, f"{size // 1024} KB")
    kind = (content_type or "").split(";")[0].strip().lower()
    if kind and kind not in ("text/plain", "text/markdown", "text/x-markdown"):
        add("content-type", None, kind)

    found.sort(key=lambda note: (note[0] is None, note[0] or 0, note[1]))
    counts: dict = {}
    notes = []
    for line, note_id, detail in found:
        counts[note_id] = counts.get(note_id, 0) + 1
        if counts[note_id] > LLMS_NOTES_PER_ID:
            continue  # a long file can repeat one pattern hundreds of times
        level, message = LLMS_FORMAT_RULES[note_id]
        note = {"id": note_id, "level": level, "line": line, "message": message}
        if detail:
            note["detail"] = detail
        notes.append(note)
    return {"format_notes": notes, "format_note_counts": counts}


def evaluate_llms_txt(status: Optional[int], content: Optional[str], *,
                      base_url: Optional[str] = None,
                      content_type: Optional[str] = None) -> dict:
    """Mirror Lighthouse 13.8.0 ``llms-txt`` and add llmstxt.org structure notes.

    ``lighthouse``, ``errors`` and ``notes`` are the headline verdict and are
    not affected by ``format_notes``, the line-level list from
    ``llms_format_notes``. That list is empty when there is no file to read.
    """
    result = _lighthouse_llms_txt(status, content, content_type)
    served_html = LLMS_HTML_ERROR in result["errors"]
    has_file = (status is not None and status < 400 and content is not None
                and not served_html)
    fmt = (llms_format_notes(content, base_url, content_type) if has_file
           else {"format_notes": [], "format_note_counts": {}})
    return {**result, **fmt, "format_basis": LLMS_FORMAT_BASIS}


# Lighthouse 13.8.0 tests the file with ``/^[^\S\r\n]*#[^\S\r\n]+.+/m`` and
# ``/\[[^[\]\r\n]+\]\([^)\r\n]+\)/`` (13.7.0 tightened both from
# ``/^\s*#\s+.+/m`` and ``/\[.+\]\(.+\)/``) and rejects an HTML page (13.8.0).
# The patterns below give the same answer with JavaScript's whitespace and
# line terminators (``^`` with the m flag also matches after \r, U+2028 and
# U+2029; ``.`` stops at all four) and run in linear time:
# - H1: a leading run that reaches the ``#`` through a U+2028 or U+2029 also
#   reaches it from the line start after that character, so the leading run
#   can leave out every line terminator. After the ``#``, one separator and
#   then a non-terminating character, possibly after more U+2028 or U+2029
#   (the only line terminators the separator class holds), is the same test as
#   ``[^\S\r\n]+.``.
# - Link: see ``_llms_has_markdown_link``.
_JS_WS = "\t\n\v\f\r    -     　﻿"
_JS_WS_NO_CRLF = "\t\v\f    -     　﻿"
_JS_WS_NO_LINE_END = "\t\v\f    -   　﻿"
_JS_LINE_END = "\n\r  "
_LLMS_LH_H1 = re.compile(
    rf"(?:\A|(?<=[{_JS_LINE_END}]))[{_JS_WS_NO_LINE_END}]*#[{_JS_WS_NO_CRLF}]"
    rf"[  ]*[^{_JS_LINE_END}]")
_LLMS_LH_LINK_HEAD = re.compile(r"\[[^\[\]\r\n]+\]\((?=[^)\r\n])")
_LLMS_LH_LINK_STOP = re.compile(r"[)\r\n]")
_LLMS_LH_SUMMARY = re.compile(r"^[^\S\n]*>\s+\S", re.M)
_LLMS_LH_H2 = re.compile(r"^[^\S\n]*##\s+\S", re.M)
# Lighthouse 13.8.0 HTML_DOCUMENT_RE and HTML_START_TAG_RE, with JavaScript's
# \s and an ASCII-only case fold (the i flag without u).
_LLMS_HTML_DOCUMENT = re.compile(
    rf"\A[{_JS_WS}]*<(?:!doctype[{_JS_WS}]+html|html)(?![A-Za-z0-9_])", re.I | re.A)
_LLMS_HTML_START_TAG = re.compile(
    rf"\A[{_JS_WS}]*<(?:!doctype|html|head|body|meta|title|script|style|link)(?![A-Za-z0-9_])",
    re.I | re.A)
LLMS_HTML_ERROR = ("served an HTML page instead of the llms.txt file (a fallback page for a "
                   "missing file, or a CDN or bot challenge page)")


def _llms_has_markdown_link(content: str) -> bool:
    """``/\\[[^[\\]\\r\\n]+\\]\\([^)\\r\\n]+\\)/.test(content)`` in linear time.

    The head ``[text](`` plus one more character that is not ``)``, CR or LF
    is found by a regex that scans each ``[`` only up to the next bracket. The
    tail then matches exactly when the first ``)``, CR or LF after that
    character is a ``)``. Heads come in order, so that stop position is reused
    until a head starts past it, which keeps hostile input linear.
    """
    if "](" not in content:
        return False
    stop = -1
    for head in _LLMS_LH_LINK_HEAD.finditer(content):
        start = head.end() + 1
        if start > stop:
            found = _LLMS_LH_LINK_STOP.search(content, start)
            if found is None:
                return False  # no stop character later, so no later head can close
            stop = found.start()
        if content[stop] == ")":
            return True
    return False


def _js_length(text: str) -> int:
    """``String.prototype.length``: UTF-16 code units, not code points."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def _lighthouse_llms_txt(status: Optional[int], content: Optional[str],
                         content_type: Optional[str] = None) -> dict:
    """Port of Lighthouse 13.8.0 ``core/audits/agentic/llms-txt.js``.

    13.6.0 scores HTTP 429 as 0 (13.5.0 treated every 4xx as N/A) and a
    response with no body as 0. 13.7.0 keeps the H1 and link tests on one
    line. 13.8.0 scores an HTML page as 0: a body that starts like an HTML
    document, or one that starts with an HTML tag when the Content-Type says
    html.
    """
    if status is None:
        return {"lighthouse": "fail", "errors": ["fetch failed"], "notes": []}
    if status >= 500 or status == 429:
        return {"lighthouse": "fail", "errors": [f"HTTP {status}"], "notes": []}
    if status >= 400:
        return {"lighthouse": "not-applicable", "errors": [], "notes": [f"HTTP {status}"]}
    if content is None:
        return {"lighthouse": "fail", "errors": ["fetch returned no content"], "notes": []}
    if (_LLMS_HTML_DOCUMENT.match(content)
            or ("html" in (content_type or "").lower() and _LLMS_HTML_START_TAG.match(content))):
        return {"lighthouse": "fail", "errors": [LLMS_HTML_ERROR],
                "notes": ["served HTML, not Markdown (likely a soft 404 or a bot challenge)"]}
    errors = []
    if not _LLMS_LH_H1.search(content):
        errors.append('missing an H1 header ("# Title")')
    if not _llms_has_markdown_link(content):
        errors.append("contains no Markdown links")
    if _js_length(content) < 50:
        errors.append("shorter than 50 characters")
    notes = []
    lines = [ln for ln in content.splitlines() if ln.strip()]
    if lines and not lines[0].lstrip().startswith("# "):
        notes.append("llmstxt.org expects the H1 to be the first line")
    if not _LLMS_LH_SUMMARY.search(content):
        notes.append("no blockquote summary ('> ...') as llmstxt.org recommends")
    if not _LLMS_LH_H2.search(content):
        notes.append("no H2 sections grouping the links")
    return {"lighthouse": "pass" if not errors else "fail", "errors": errors, "notes": notes}


def audit_llms(root: str) -> tuple[list, dict]:
    rec = fetch(root + "/llms.txt")
    # Lighthouse reads the body only for a 2xx answer; any other status has none.
    ok = rec["status"] is not None and 200 <= rec["status"] <= 299
    result = evaluate_llms_txt(rec["status"], rec["text"] if ok else None,
                               base_url=rec.get("final_url") or root + "/llms.txt",
                               content_type=_ctype(rec))
    full = fetch(root + "/llms-full.txt")
    data = {"status": rec["status"], "content_type": _ctype(rec), "bytes": len(rec["text"]),
            "llms_full_status": full["status"], **result}
    status = {"pass": "pass", "fail": "fail", "not-applicable": "info"}[result["lighthouse"]]
    fix = None
    if result["lighthouse"] == "not-applicable":
        fix = ("No /llms.txt. Lighthouse drops the audit from the fraction; publishing a "
               "valid one adds a counted pass. Include an H1, a '>' summary and Markdown links.")
    elif result["lighthouse"] == "fail" and LLMS_HTML_ERROR in result["errors"]:
        fix = ("The host answers /llms.txt with an HTML page and status 200 (a catch-all, "
               "or a CDN or bot challenge). Lighthouse counts that as a failed audit. Return "
               "a real 404 (the audit becomes N/A), let the file through any challenge, or "
               "publish a real llms.txt.")
    elif result["lighthouse"] == "fail":
        fix = "Fix: " + "; ".join(result["errors"])
    checks = [_check("llms-txt", "llms.txt follows the Lighthouse rules", "P1", status,
                     "community spec (llmstxt.org); Lighthouse checks it, Google Search "
                     "ignores it", data, fix)]
    return checks, data


# --------------------------------------------------------------------------- HTML page


def _soup(html: str):
    from bs4 import BeautifulSoup
    return BeautifulSoup(html, "lxml")


def visible_words(html: str) -> int:
    soup = _soup(html)
    for tag in soup(["script", "style", "noscript", "template", "svg"]):
        tag.decompose()
    return len(soup.get_text(" ", strip=True).split())


# The rule, kept for importers. Do not run it on fetched HTML: it is quadratic
# (every ``<div`` rescans to the next ``>``, and so does every ``id=`` inside
# one tag). ``js_shell_marker`` gives the same answer in one pass.
JS_SHELL = re.compile(
    r'<div[^>]+id=["\'](root|app|__next|__nuxt)["\'][^>]*>\s*</div>|'
    r"enable javascript|you need to enable javascript", re.I)
_SHELL_PHRASE = re.compile(r"enable javascript", re.I)
_SHELL_DIV = re.compile(r"<div", re.I)
_SHELL_ID = re.compile(r'id=["\'](root|app|__next|__nuxt)["\']', re.I)
_SHELL_EMPTY = re.compile(r"\s*</div>", re.I)


def js_shell_marker(html: str) -> bool:
    """Same answer as ``JS_SHELL.search(html)``, in linear time.

    A match is a ``<div``, the first ``>`` after it, a shell id between the
    two and only whitespace before ``</div>``. Every ``<div`` before the same
    ``>`` shares that tag end and the first one has the most room for the id,
    so each tag end is looked at once.
    """
    if _SHELL_PHRASE.search(html):
        return True
    pos = 0
    while True:
        div = _SHELL_DIV.search(html, pos)
        if not div:
            return False
        close = html.find(">", div.end())
        if close < 0:
            return False
        if (_SHELL_EMPTY.match(html, close + 1)
                and _SHELL_ID.search(html, div.end() + 1, close)):
            return True
        pos = close + 1


def audit_page(url: str) -> tuple[list, dict]:
    rec = fetch(url)
    checks, data = [], {"status": rec["status"], "error": rec["error"]}
    if rec["error"] or not rec["status"] or rec["status"] >= 400:
        checks.append(_check("page-reachable", "Page reachable for a plain HTTP client",
                             "P0", "fail", "HTTP", {"status": rec["status"],
                                                   "error": rec["error"]},
                             "Agents and fetchers that do not run a browser cannot read it."))
        return checks, data
    html = rec["text"]
    words = visible_words(html)
    shell = js_shell_marker(html)
    data.update({"words_without_js": words, "js_shell_marker": shell,
                 "final_url": rec["final_url"], "headers": {
                     k: rec["headers"].get(k) for k in ("link", "vary", "content-signal",
                                                        "x-robots-tag") if rec["headers"].get(k)}})
    status = "fail" if words < 50 and shell else "warn" if words < 150 else "pass"
    checks.append(_check(
        "server-rendered", "Primary content present without JavaScript", "P0", status,
        "practice (all fetchers)", {"words_without_js": words, "js_shell_marker": shell},
        None if status == "pass" else
        "Server-render or pre-render the main content. Several agent fetchers do not "
        "execute complex JavaScript. Compare with render_page.py --mode always."))

    soup = _soup(html)
    data["soup_links"] = _link_signals(soup, rec["headers"].get("link", ""), rec["final_url"])
    checks += _webmcp_markup(soup, rec["final_url"], data)
    return checks, data


def _add_joined_url(target: list, base: str, href: str) -> None:
    """Append ``urljoin(base, href)`` unless the href is malformed."""
    try:
        joined = urljoin(base, href)
    except ValueError:
        return
    target.append(joined)


def _link_signals(soup, link_header: str, base: str) -> dict:
    """Markdown alternates and ARD locations from ``<link>`` tags and the Link header.

    Every ``rel="ard"`` and ``rel="ai-catalog"`` link is listed in document
    order; ``audit_ard`` uses only the first of each, as Lighthouse does.
    """
    md_alt, ard, ai_catalog = [], [], []
    for tag in soup.find_all("link"):
        href = tag.get("href")
        if not href:
            continue
        rels = [r.lower() for r in (tag.get("rel") or [])]
        if "alternate" in rels and "text/markdown" in (tag.get("type") or "").lower():
            _add_joined_url(md_alt, base, href)
        if "ard" in rels:
            _add_joined_url(ard, base, href)
        if "ai-catalog" in rels:
            _add_joined_url(ai_catalog, base, href)
    ard_header, catalog_header = [], []
    for entry in parse_link_header(link_header):
        rels = entry["rel"]
        if "alternate" in rels and "text/markdown" in entry.get("type", ""):
            _add_joined_url(md_alt, base, entry["uri"])
        if "ard" in rels:
            _add_joined_url(ard_header, base, entry["uri"])
        if "ai-catalog" in rels:
            _add_joined_url(catalog_header, base, entry["uri"])
    return {"markdown_alternates": sorted(set(md_alt)),
            "ard_links": ard, "ard_header_links": ard_header,
            "ai_catalog_html": ai_catalog, "ai_catalog_header_links": catalog_header,
            "ai_catalog_links": ai_catalog + catalog_header}


def parse_link_header(value: str) -> list:
    """Minimal RFC 8288 parser: ``<uri>; rel="a b"; type="x"``.

    The URI may not hold a ``<``. A URI never does, and allowing one made
    every ``<`` in a header without a ``>`` rescan the rest of it.
    """
    out = []
    for match in re.finditer(r"<([^<>]*)>([^,<]*)", value or ""):
        params = {}
        for p in re.finditer(r';\s*([a-zA-Z*-]+)\s*=\s*("([^"]*)"|[^;,\s]+)', match.group(2)):
            params[p.group(1).lower()] = p.group(3) if p.group(3) is not None else p.group(2)
        out.append({"uri": match.group(1),
                    "rel": [r.lower() for r in params.get("rel", "").split()],
                    "type": params.get("type", "").lower()})
    return out


def _webmcp_markup(soup, base: str, data: dict) -> list:
    forms = soup.find_all("form")
    annotated = [f for f in forms if f.get("toolname") or f.get("tooldescription")]
    unannotated = [(f.get("id") or f.get("name") or f.get("action") or "form") for f in forms
                   if not (f.get("toolname") or f.get("tooldescription"))]
    sources = [s.get_text() for s in soup.find_all("script") if not s.get("src")]
    origin = urlparse(base).netloc
    fetched = 0
    for tag in soup.find_all("script", src=True):
        if fetched >= MAX_SCRIPTS:
            break
        src = urljoin(base, tag["src"])
        if urlparse(src).netloc != origin:
            continue
        rec = fetch(src)
        fetched += 1
        if rec["status"] == 200:
            sources.append(rec["text"])
    blob = "\n".join(sources)
    registers = len(re.findall(r"\bregisterTool\s*\(", blob))
    uses_document = "document.modelContext" in blob
    uses_navigator = "navigator.modelContext" in blob
    data["webmcp"] = {"forms": len(forms), "forms_annotated": len(annotated),
                      "forms_unannotated": unannotated[:20], "registerTool_call_sites": registers,
                      "document_modelContext": uses_document,
                      "navigator_modelContext": uses_navigator,
                      "same_origin_scripts_scanned": fetched}
    checks = []
    has_tools = registers > 0 or annotated
    checks.append(_check(
        "webmcp-tools", "WebMCP tools for forms and transactions", "P2",
        "pass" if has_tools else "info",
        f"W3C Community Group draft, not a standard; WebKit opposes, Mozilla neutral "
        f"(checked {CHECKED_ON})",
        {"registerTool_call_sites": registers, "forms": len(forms),
         "forms_annotated": len(annotated),
         "note": "Static count of registerTool( call sites in inline and same-origin "
                 "scripts, not the number of tools (a loop registers many). Use "
                 "lighthouse_agentic.py webmcp-registered-tools for the real list."},
        None if has_tools else
        "Optional. If the site has search, booking, checkout or lead forms, register "
        "imperative tools bound to the same handlers the UI uses. Static scan only; "
        "confirm at runtime with lighthouse_agentic.py (webmcp-registered-tools)."))
    legacy_only = uses_navigator and not uses_document
    checks.append(_check(
        "webmcp-entry-point", "WebMCP registered on the current entry point", "P2",
        "warn" if legacy_only else ("pass" if uses_document else "na"),
        "W3C Community Group draft",
        {"navigator_modelContext": uses_navigator, "document_modelContext": uses_document},
        "Feature-detect both: 'const mc = document.modelContext ?? "
        "navigator.modelContext'. Check the current spec before shipping."
        if legacy_only else None))
    if not forms:
        form_status = "na"
    elif not unannotated:
        form_status = "pass"
    else:
        form_status = "info"
    checks.append(_check(
        "webmcp-form-annotations", "Forms annotated for declarative WebMCP (static scan)", "P3",
        form_status, "W3C Community Group draft (Chrome only)",
        {"forms": len(forms), "unannotated": unannotated[:20]},
        "Lighthouse's webmcp-form-coverage audit counts only when every form has toolname "
        "or tooldescription. Annotate only forms that are safe for an agent to submit."
        if form_status == "info" else None))
    return checks


# --------------------------------------------------------------------------- markdown


def _vary_covers_accept(vary: str) -> bool:
    """True when a Vary header names the Accept request header, or is ``*``.

    Vary is a comma-separated list of field names, so ``Accept-Encoding`` or
    ``Accept-Language`` must not count as ``Accept``.
    """
    tokens = {token.strip().lower() for token in str(vary or "").split(",")}
    return "accept" in tokens or "*" in tokens


def _markdown_response(rec: dict, *, negotiated: bool = False, url: str = "") -> bool:
    """Require a nonempty Markdown/text representation, not merely non-HTML."""
    media_type = _ctype(rec).split(";", 1)[0].strip()
    allowed = {"text/markdown"} if negotiated else {"text/markdown", "text/plain", "text/x-markdown"}
    text = rec.get("text") or ""
    if rec["status"] != 200 or not text.strip():
        return False
    if media_type in allowed:
        return True
    # Static servers without a Markdown mapping commonly send octet-stream.
    # Keep this fallback tied to a .md resource and a usable decoded text body.
    final_url = rec.get("final_url") or url
    return (not negotiated and media_type == "application/octet-stream"
            and urlparse(final_url).path.lower().endswith(".md")
            and "\ufffd" not in text
            and not any(ord(char) < 32 and char not in "\t\r\n" for char in text))


def audit_markdown(url: str, page: dict) -> tuple[list, dict]:
    neg = fetch(url, headers={"Accept": "text/markdown"})
    neg_ct = _ctype(neg)
    vary_accept = _vary_covers_accept((neg.get("headers") or {}).get("vary", ""))
    negotiated = _markdown_response(neg, negotiated=True)
    data = {"negotiation": {"status": neg["status"], "content_type": neg_ct,
                            "vary_accept": vary_accept,
                            "x_markdown_tokens": (neg.get("headers") or {}).get("x-markdown-tokens"),
                            "content_signal_header": (neg.get("headers") or {}).get("content-signal")}}
    alternates = []
    for alt in (page.get("soup_links") or {}).get("markdown_alternates", [])[:3]:
        rec = fetch(alt)
        alternates.append({"url": alt, "status": rec["status"], "content_type": _ctype(rec),
                           "ok": _markdown_response(rec, url=alt)})
    data["alternates"] = alternates
    parsed = urlparse(url)
    sibling = (f"{parsed.scheme}://{parsed.netloc}"
               + (parsed.path.rstrip("/") + ".md" if parsed.path.strip("/") else "/index.md"))
    sib = fetch(sibling)
    data["md_sibling"] = {"url": sibling, "status": sib["status"], "content_type": _ctype(sib),
                          "ok": _markdown_response(sib, url=sibling)}
    ok = negotiated or any(a["ok"] for a in alternates) or data["md_sibling"]["ok"]
    issues = []
    if negotiated and not vary_accept:
        issues.append("Markdown negotiation without 'Vary: Accept' lets caches serve "
                      "Markdown to browsers or HTML to agents.")
    status = "pass" if ok and not issues else ("warn" if ok else "info")
    checks = [_check(
        "markdown-delivery", "Markdown version of the page", "P1", status,
        "HTTP content negotiation (RFC 9110) + community practice; no consumer agent is "
        f"confirmed to request it (checked {CHECKED_ON})", data,
        "; ".join(issues) if issues else None if ok else
        "Optional. Offer a content-equivalent Markdown version via "
        "'Accept: text/markdown' (with 'Vary: Accept'), a rel=\"alternate\" "
        "type=\"text/markdown\" link, or a .md URL.")]
    return checks, data


# --------------------------------------------------------------------------- ARD


def _js_truthy(value) -> bool:
    """JavaScript truthiness for a parsed JSON value ([] and {} are truthy)."""
    if value is None or value is False:
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value == value and value != 0  # NaN and 0 are falsy
    if isinstance(value, str):
        return value != ""
    return True


def _js_string(value) -> str:
    """``String(value)`` for a parsed JSON value, as the messages print it."""
    if value is None:
        return "null"
    if value is True or value is False:
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, list):
        return ",".join("" if v is None else _js_string(v) for v in value)
    if isinstance(value, dict):
        return "[object Object]"
    return str(value)


def _parse_media_type(media_type: str):
    """Port of ``parse_media_type`` in Lighthouse 13.8.0 third-party/ard/ard.js."""
    match = ARD_MEDIA_TYPE.match(media_type)
    if not match:
        return None
    base = f"{match.group('type').lower()}/{match.group('subtype').lower()}"
    params = sorted((p.group("name").lower(), p.group("value"))
                    for p in ARD_MEDIA_TYPE_PARAMETER.finditer(match.group("parameters")))
    names = [name for name, _ in params]
    if len(names) != len(set(names)):
        return None
    return base, tuple(params)


_ARD_STANDARD_PARSED = [_parse_media_type(t) for t in ARD_MEDIA_TYPES]
_ARD_STANDARD_BASES = {parsed[0]: dict(parsed[1]) for parsed in _ARD_STANDARD_PARSED}


def _classify_media_type(media_type):
    """Port of ``classify_media_type``: None, or (severity, message)."""
    if not isinstance(media_type, str):
        kind = ("list" if isinstance(media_type, list) else "dict" if isinstance(media_type, dict)
                else "bool" if isinstance(media_type, bool)
                else "int" if isinstance(media_type, int) or (
                    isinstance(media_type, float) and media_type.is_integer())
                else "float" if isinstance(media_type, float) else type(media_type).__name__)
        return "warning", f"Media type must be a string; got {kind}."
    parsed = _parse_media_type(media_type)
    if parsed is None:
        return "warning", (f"Media type '{media_type}' is not a valid IANA media type. "
                           "Expected 'type/subtype' with optional parameters.")
    base, params = parsed
    if parsed in _ARD_STANDARD_PARSED:
        return None
    if base in ARD_DEPRECATED_MEDIA_TYPES:
        return "warning", (f"Media type '{media_type}' was renamed by ADR-0008. "
                           f"Use '{ARD_DEPRECATED_MEDIA_TYPES[base]}'.")
    if base in _ARD_STANDARD_BASES:
        # A standard base type with other parameters. Membership, not
        # truthiness: a base with no required parameters maps to {}, which is
        # falsy here but is a truthy Map in ard.js, so it still warns there.
        expected = _ARD_STANDARD_BASES[base]
        actual = dict(params)
        missing = [f"{k}={v}" for k, v in expected.items() if actual.get(k) != v]
        unknown = [k for k, v in params if expected.get(k) != v]
        differences = []
        if missing:
            differences.append("missing required parameters: " + ", ".join(missing))
        if unknown:
            differences.append("unrecognized parameters: " + ", ".join(unknown))
        return "warning", (f"Media type '{media_type}' is based on standard discovery type "
                           f"'{base}' but has {'; '.join(differences)}.")
    if base.startswith("application/"):
        return "info", (f"Media type '{media_type}' is a valid application extension media "
                        "type. ARD permits extension types without core registration.")
    return "warning", (f"Media type '{media_type}' is not one of the standard discovery types.")


def validate_ai_catalog(raw: str) -> dict:
    """Port of the ARD semantic checks Lighthouse 13.8.0 runs (third-party/ard/ard.js).

    Lighthouse also validates the manifest and every entry against the ARD
    JSON Schema (``ArdManifest``, ``ArdEntry``); that pass is not reproduced,
    so a schema-only error (a non-string ``displayName``, a malformed ``url``)
    is missed here and shows in the PSI result that ``lighthouse_agentic.py``
    reads. 13.6.0 dropped the root ``specVersion`` requirement, 13.7.0 moved
    identifiers to ``urn:air:<publisher>:<name>[:<kind>]``. Errors make the
    audit score 0; warnings alone score 0.9, which still passes. ``infos`` are
    not shown by Lighthouse.
    """
    errors, warnings, infos = [], [], []
    if json_depth_exceeds(raw):
        return {"errors": [f"malformed JSON: nested deeper than {MAX_JSON_DEPTH} levels"],
                "warnings": [], "infos": [], "entries": 0}
    try:
        data = json.loads(raw, parse_constant=_reject_json_constant)
    except (ValueError, RecursionError) as exc:  # RecursionError: absurdly deep nesting
        return {"errors": [f"malformed JSON: {type(exc).__name__}: {str(exc)[:200]}"],
                "warnings": [], "infos": [], "entries": 0}
    root = data if isinstance(data, dict) else {}
    if not isinstance(data, dict):
        errors.append("root must be a JSON object")
    entries = root.get("entries")
    if entries is None:
        errors.append("missing required 'entries' array")
        return {"errors": errors, "warnings": warnings, "infos": infos, "entries": 0}
    if not isinstance(entries, list):
        errors.append("'entries' must be an array")
        return {"errors": errors, "warnings": warnings, "infos": infos, "entries": 0}
    for idx, raw_entry in enumerate(entries):
        entry = raw_entry if isinstance(raw_entry, dict) else {}
        label = None
        for key in ("displayName", "identifier"):
            if _js_truthy(entry.get(key)):
                label = _js_string(entry[key])
                break
        label = label or f"entry #{idx}"
        ident = entry.get("identifier")
        if not _js_truthy(ident):
            errors.append(f"{label}: missing required 'identifier'")
        elif not ARD_URN.match(_js_string(ident)):
            errors.append(f"{label}: identifier '{_js_string(ident)}' does not match "
                          "'urn:air:<publisher>:<name>[:<kind>]'")
        if not _js_truthy(entry.get("displayName")):
            errors.append(f"{label}: missing required 'displayName'")
        media = entry.get("type")
        if not _js_truthy(media):
            errors.append(f"{label}: missing required 'type' (media type)")
        else:
            if not isinstance(media, str):
                # Stands in for the ArdEntry JSON Schema error Lighthouse also reports.
                errors.append(f"{label}: 'type' must be a string")
            diagnostic = _classify_media_type(media)
            if diagnostic is not None:
                severity, message = diagnostic
                (infos if severity == "info" else warnings).append(f"{label}: {message}")
        has_url, has_data = "url" in entry, "data" in entry
        if has_url and has_data:
            errors.append(f"{label}: both 'url' and 'data' are given; provide exactly one")
        elif not has_url and not has_data:
            errors.append(f"{label}: neither 'url' nor 'data' is given; provide exactly one")
        queries = entry.get("representativeQueries")
        if queries is None:
            warnings.append(f"{label}: no 'representativeQueries', so search will not find "
                            "the entry; add 2 to 5")
        elif not isinstance(queries, list):
            errors.append(f"{label}: 'representativeQueries' must be an array of strings")
        else:
            if not 2 <= len(queries) <= 5:
                warnings.append(f"{label}: {len(queries)} representativeQueries, "
                                "2 to 5 recommended")
            for query in queries:
                if not isinstance(query, str):
                    errors.append(f"{label}: query '{_js_string(query)}' is not a string")
        trust = entry.get("trustManifest")
        if trust is not None:
            if not isinstance(trust, dict):
                errors.append(f"{label}: 'trustManifest' must be a JSON object")
            elif not _js_truthy(trust.get("identity")):
                errors.append(f"{label}: 'trustManifest' is missing required 'identity'")
    if "collections" in root:
        warnings.append("top-level 'collections' was removed and is ignored; model "
                        "hierarchies inside 'entries'")
    return {"errors": errors, "warnings": warnings, "infos": infos, "entries": len(entries)}


def _reject_json_constant(token):
    raise ValueError(f"{token} is not valid JSON")


# Lighthouse 13.8.0 core/gather/gatherers/agentic/ard.js: the source order,
# and the two well-known paths Lighthouse probes itself (a failure there is
# not reported as an advertised location that did not load).
ARD_SOURCE_PRIORITY = ("robotsTxtAgentmap", "htmlLink", "httpHeaderLink", "wellKnown",
                       "legacyHtmlLink", "legacyHttpHeaderLink", "legacyWellKnown")
ARD_PROBED_SOURCES = {"wellKnown", "legacyWellKnown"}
ARD_LEGACY_SOURCES = {"legacyHtmlLink", "legacyHttpHeaderLink", "legacyWellKnown"}


def ard_discovery_signals(root: str, agentmap: list, links: dict) -> dict:
    """The one URL per source that Lighthouse 13.8.0 considers.

    Lighthouse reads only the first ``Agentmap:`` line of robots.txt and the
    first ``rel="ard"`` / ``rel="ai-catalog"`` in the HTML and in the HTTP
    ``Link`` header, so a page that advertises many locations still costs at
    most seven fetches.

    Known edge-case differences from Lighthouse, which runs
    ``/^\\s*Agentmap:\\s*(\\S+)/im`` on the raw robots.txt and resolves the
    match against the page URL: ``parse_robots`` strips ``#`` comments (so a
    URL fragment is cut), accepts a space before the colon and skips empty
    values, and the value is resolved against the site root. ``_link_signals``
    skips a ``rel="ard"`` link without ``href`` and takes the next one, where
    Lighthouse's ``querySelector`` stops at the first match and gets nothing.
    """
    base = root + "/"

    def first(values):
        for value in values or []:
            token = (value or "").split()
            if token:
                return urljoin(base, token[0])
        return None

    return {
        "robotsTxtAgentmap": first(agentmap),
        "htmlLink": first(links.get("ard_links")),
        "httpHeaderLink": first(links.get("ard_header_links")),
        "wellKnown": root + "/.well-known/ard.json",
        "legacyHtmlLink": first(links.get("ai_catalog_html")),
        "legacyHttpHeaderLink": first(links.get("ai_catalog_header_links")),
        "legacyWellKnown": root + "/.well-known/ai-catalog.json",
    }


def _resolve_ard_manifest(signals: dict) -> tuple:
    """``resolveManifest``: the first candidate that answers 200 with a body.

    Returns (winner, failed advertised attempts). Without a winner it falls
    back to the first advertised attempt, or else to ``/.well-known/ard.json``.
    """
    attempts = []
    for source in ARD_SOURCE_PRIORITY:
        url = signals.get(source)
        if not url or any(a["url"] == url for a in attempts):
            continue
        rec = fetch(url)
        attempt = {"source": source, "url": url,
                   "advertised": source not in ARD_PROBED_SOURCES, "rec": rec}
        if rec["status"] == 200 and rec["text"]:
            return attempt, [a for a in attempts if a["advertised"]]
        attempts.append(attempt)
    # An advertised location that equals a well-known path takes its place in
    # the order, so one of these two always exists.
    fallback = (next((a for a in attempts if a["advertised"]), None)
                or next((a for a in attempts if a["source"] == "wellKnown"), attempts[0]))
    return fallback, [a for a in attempts if a["advertised"]]


def audit_ard(root: str, agentmap: list, page: dict) -> tuple[list, dict]:
    """Mirror the discovery and scoring of Lighthouse 13.8.0 ``ard-schema``.

    13.6.0 moved the manifest to ``/.well-known/ard.json`` and ``rel="ard"``,
    kept the ``ai-catalog`` names as legacy locations that score 0.9, treats a
    4xx with no explicit signal as N/A, and fails a manifest that is signalled
    or probed but does not load. 13.7.0 reads the ``Link`` header from the
    page response itself, as this script always has.
    """
    links = page.get("soup_links") or {}
    signals = ard_discovery_signals(root, agentmap, links)
    explicit = any(signals[s] for s in ("robotsTxtAgentmap", "htmlLink", "httpHeaderLink",
                                         "legacyHtmlLink", "legacyHttpHeaderLink"))
    winner, failed = _resolve_ard_manifest(signals)
    rec = winner["rec"]
    status = rec["status"]
    legacy = winner["source"] in ARD_LEGACY_SOURCES
    # Like Lighthouse's failedSources(), this keeps the fallback attempt when
    # nothing loaded (the winner then is that failed advertised attempt).
    failed_sources = [{"source": a["source"], "url": a["url"], "status": a["rec"]["status"]}
                      for a in failed]
    data = {"catalog_url": winner["url"], "signalled": explicit, "status": status,
            "content_type": _ctype(rec), "discovery_source": winner["source"],
            "legacy": legacy, "discovery_signals": signals, "failed_sources": failed_sources}
    standard = (f"Agentic Resource Discovery (ARD) 0.91; discovery and score follow "
                f"Lighthouse {LIGHTHOUSE_PORT_VERSION} ard-schema "
                f"(checked {LIGHTHOUSE_CHECKED_ON})")
    title = "ARD manifest (Agentic Resource Discovery)"
    if not explicit and status is not None and 400 <= status < 500:
        return [_check("ard-catalog", title, "P3", "na", standard, data,
                       "Only publish one if you have agent resources to list (MCP server, "
                       "A2A agent, skills). Lighthouse treats its absence as not applicable.")], data
    if not explicit and status == 200 and _ctype(rec).startswith("text/html"):
        data["soft_404"] = True
        return [_check("ard-catalog", title, "P1", "fail", standard, data,
                       f"{urlparse(winner['url']).path} returns an HTML page with status 200 "
                       "(a catch-all). Lighthouse reads any 200 as a manifest and fails "
                       "ard-schema. Return a real 404 for unknown paths.")], data
    # Lighthouse reads the body only for a 2xx answer.
    content = rec["text"] if status is not None and 200 <= status <= 299 else None
    if not status or status >= 400 or not content:
        return [_check("ard-catalog", title, "P1", "fail", standard, data,
                       "An ARD manifest is signalled or probed but does not load. Lighthouse "
                       "counts this as a failure. Fix the URL or remove the signal.")], data
    result = validate_ai_catalog(content)
    data.update(result)
    issues = list(result["errors"]) + list(result["warnings"])
    for failure in failed_sources:
        issues.append(f"advertised manifest location {failure['url']} did not load"
                      + (f" (HTTP {failure['status']})" if failure["status"] else ""))
    if legacy:
        issues.append("the manifest is only found through a legacy ai-catalog location; "
                      "serve /.well-known/ard.json or link it with rel=\"ard\"")
    verdict = "fail" if result["errors"] else "warn" if issues else "pass"
    return [_check("ard-catalog", title, "P1" if verdict == "fail" else "P3", verdict,
                   standard, data,
                   None if verdict == "pass" else "Fix: " + "; ".join(issues[:6]))], data


# --------------------------------------------------------------------------- well-known


def audit_well_known(root: str) -> tuple[list, dict]:
    checks, data = [], {}
    for path, label, standard, priority, want in WELL_KNOWN:
        rec = fetch(root + path)
        ctype = _ctype(rec)
        row = {"status": rec["status"], "content_type": ctype}
        if rec["status"] == 200 and ctype.startswith("text/html"):
            row["soft_404"] = True
            status, fix = "warn", ("Returns HTML with 200. Serve a real 404 or the JSON "
                                   "document; soft 404s mislead discovery clients.")
        elif rec["status"] == 200 and json_depth_exceeds(rec["text"]):
            row["valid_json"] = False
            status, fix = "fail", f"Document is nested deeper than {MAX_JSON_DEPTH} levels."
        elif rec["status"] == 200:
            try:
                json.loads(rec["text"])
                row["valid_json"] = True
                status = "pass" if want in ctype else "warn"
                fix = None if status == "pass" else f"Serve with a content type containing '{want}'."
            except (ValueError, RecursionError):
                row["valid_json"] = False
                status, fix = "fail", "Document is not valid JSON."
        else:
            status, fix = "na", f"Only needed if you operate the matching service ({label})."
        data[path] = row
        checks.append(_check(f"well-known:{path.split('/.well-known/')[1]}", label, priority,
                             status, standard, row, fix))
    return checks, data


# --------------------------------------------------------------------------- UA matrix


def _challenged(rec: dict) -> bool:
    headers = rec.get("headers") or {}
    if headers.get("cf-mitigated") == "challenge":
        return True
    if rec.get("status") in (401, 403, 429, 503):
        return True
    # Challenge interstitials are small pages; a marker inside a full content
    # page is not a challenge.
    text = rec.get("text") or ""
    return len(text) < 30000 and any(marker in text.lower() for marker in CHALLENGE_MARKERS)


def audit_ua_matrix(url: str) -> tuple[list, dict]:
    baseline = fetch(url, headers={"User-Agent": BROWSER_UA})
    rows = {"browser": {"status": baseline["status"], "challenged": _challenged(baseline),
                        "bytes": len(baseline["text"])}}
    for token, ua in UA_STRINGS.items():
        rec = fetch(url, headers={"User-Agent": ua})
        rows[token] = {"status": rec["status"], "challenged": _challenged(rec),
                       "bytes": len(rec["text"]), "error": rec["error"]}
    if rows["browser"]["challenged"] or not rows["browser"]["status"]:
        return [_check(
            "waf-ua-matrix", "Responses to AI agent user agents (unverified requests)", "P0",
            "info", "observation only; real agents are verified by IP or Web Bot Auth",
            {"rows": rows}, "Inconclusive: the browser baseline itself was challenged or "
            "failed, so agent rows cannot be compared. Check WAF logs instead.")], rows
    differing = [t for t, r in rows.items() if t != "browser"
                 and (r["status"] != rows["browser"]["status"] or r["challenged"])]
    status = "info" if differing else "pass"
    return [_check(
        "waf-ua-matrix", "Responses to AI agent user agents (unverified requests)", "P0",
        status, "observation only; real agents are verified by IP or Web Bot Auth",
        {"rows": rows, "differs_from_browser": differing},
        None if not differing else
        "Unverified requests using these tokens were treated differently. That is correct "
        "if your WAF verifies bots. Confirm in your WAF logs that verified bots and signed "
        "agents (Web Bot Auth) are allowed, and keep CAPTCHAs off content pages.")], rows


# --------------------------------------------------------------------------- driver


def audit_not_found(root: str) -> tuple[list, dict]:
    """Does an unknown URL report missing content? Catch-all 200s break discovery files."""
    probe = f"{root}/claude-seo-404-probe-{os.urandom(4).hex()}"
    rec = fetch(probe)
    data = {"probe_url": probe, "status": rec["status"], "content_type": _ctype(rec)}
    catch_all = rec["status"] == 200
    data["catch_all_200"] = catch_all
    if catch_all:
        status = "warn"
        fix = ("Unknown paths return 200. Crawlers see soft 404s, and Lighthouse fails llms-txt and "
               "ard-schema on the catch-all page. Serve a real 404 for paths that do not exist.")
    elif rec["status"] in (404, 410):
        status, fix = "pass", None
    else:
        status = "info"
        data["inconclusive"] = True
        if rec.get("error"):
            data["error"] = rec["error"]
        observed = f"HTTP {rec['status']}" if rec["status"] else "no HTTP response"
        fix = (f"The unknown-path probe returned {observed}, so missing-page handling could not "
               "be verified. Retry when the site is reachable and allows the probe; unknown "
               "paths should return 404 or 410.")
    return [_check(
        "http-404", "Unknown URLs report missing content", "P1", status,
        "HTTP semantics (RFC 9110); Google soft-404 guidance", data, fix)], data


def summarize(checks: list) -> dict:
    summary: dict = {}
    for c in checks:
        bucket = summary.setdefault(c["priority"], {})
        bucket[c["status"]] = bucket.get(c["status"], 0) + 1
    return dict(sorted(summary.items()))


def audit(url: str, *, ua_matrix: bool = False) -> dict:
    if "://" not in url:
        url = "https://" + url
    root = _site_root(url)
    report = {"url": url, "site_root": root,
              "checked_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
              "facts_checked_on": CHECKED_ON, "checks": [], "data": {}}
    page_checks, page = audit_page(url)
    robots_checks, robots = audit_robots(root)
    llms_checks, llms = audit_llms(root)
    md_checks, md = audit_markdown(url, page)
    ard_checks, ard = audit_ard(root, robots.get("agentmap", []), page)
    wk_checks, wk = audit_well_known(root)
    nf_checks, nf = audit_not_found(root)
    report["checks"] = (page_checks + robots_checks + llms_checks + md_checks + ard_checks
                        + wk_checks + nf_checks)
    page.pop("soup_links", None)
    report["data"] = {"page": page, "robots": robots, "llms": llms, "markdown": md,
                      "ard": ard, "well_known": wk, "not_found": nf}
    if ua_matrix:
        ua_checks, rows = audit_ua_matrix(url)
        report["checks"] += ua_checks
        report["data"]["ua_matrix"] = rows
    order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    rank = {"fail": 0, "warn": 1, "info": 2, "pass": 3, "na": 4}
    report["checks"].sort(key=lambda c: (order[c["priority"]], rank[c["status"]]))
    report["summary"] = summarize(report["checks"])
    return report


def _print_text(report: dict) -> None:
    print(f"Agent readiness: {report['url']}")
    for c in report["checks"]:
        print(f"  {c['priority']} [{c['status']:>4}] {c['title']}")
        if c.get("fix") and c["status"] in ("fail", "warn"):
            print(f"      -> {c['fix']}")
        format_notes = sum((c["evidence"].get("format_note_counts") or {}).values())
        if c["id"] == "llms-txt" and format_notes:
            print(f"      {format_notes} format note(s) against the llmstxt.org proposal "
                  "(format hygiene, not a ranking factor); see --json")
    print(f"Summary: {json.dumps(report['summary'])}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Agent-readiness HTTP auditor")
    parser.add_argument("url", help="Page URL (the site root is derived from it)")
    parser.add_argument("--ua-matrix", action="store_true",
                        help="Also request the page with AI agent user agents "
                             "(use only on sites you control or are authorized to test)")
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args()
    report = audit(args.url, ua_matrix=args.ua_matrix)
    if args.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        _print_text(report)
    failed_page = any(c["id"] == "page-reachable" for c in report["checks"])
    sys.exit(1 if failed_page else 0)


if __name__ == "__main__":
    main()
