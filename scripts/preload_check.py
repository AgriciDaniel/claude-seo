#!/usr/bin/env python3
"""
Speculation Rules / bfcache / prerender / preload detector.

Two browser features make the next page appear almost at once without a
content change: the back/forward cache (bfcache) and Speculation Rules.
This script reads a page's HTML and response headers for the signals that
turn them on or off, plus the hints that help the LCP image. Browser facts
checked 2026-12-22 (developer.chrome.com, MDN browser-compat-data):

  - ``<script type="speculationrules">`` blocks: Chrome 109+, Safari 27.3+
    for prefetch only (Safari does not prerender)
  - ``Speculation-Rules`` HTTP response header: Chrome 121+, Safari 27.3+
  - ``<link rel="preload" as="...">``: still useful for the LCP image
  - ``<link rel="prerender" href="...">``: does not prerender. Chrome keeps it
    for NoState Prefetch and plans to retire it.
  - bfcache: ``Cache-Control: no-store`` blocks it in some browsers and limits
    it in Chrome; an ``unload`` listener blocks it in desktop Firefox, and
    Chrome no longer runs that listener by default.

The script does NOT measure bfcache eligibility from JS; that requires
a headless browser run with the ``NotRestoredReasons`` API. Instead,
it surfaces the easy static signals so an audit can quickly identify
high-value fixes.

Result JSON::

    {
      "url":                   "<final URL>",
      "speculation_rules": {
        "inline_blocks":       <int>,
        "header_present":      <bool>,
        "actions":             ["prefetch", "prerender", …]
      },
      "preload_hints":         <int>,
      "prerender_links":       <int>,  # deprecated rel=prerender count
      "bfcache_signals": {
        "cache_control_no_store":  <bool>,
        "unload_listener":         <bool>,
        "beforeunload_listener":   <bool>
      },
      "lcp_resource_hints": {
        "preload_lcp_candidate":   <bool>,
        "fetchpriority_high":      <int>
      },
      "score": 0..100,
      "recommendations": ["…"]
    }

Exit status::

    0  analysis completed (a low score is a finding, not a failed run)
    1  fetch failed, or score below ``--fail-under N`` (opt-in gate)
    2  URL refused by url_safety
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Optional

from bs4 import BeautifulSoup
from requests import RequestException

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
from url_safety import URLSafetyError, decode_response_text, safe_requests_get  # noqa: E402

_UNLOAD_LISTENER_RE = re.compile(
    r'\b(?:addEventListener|on)\s*\(\s*(["\'`])unload\1\s*,',
)
_BEFOREUNLOAD_LISTENER_RE = re.compile(
    r'\b(?:addEventListener|on)\s*\(\s*(["\'`])beforeunload\1\s*,',
)


def _handler_assignment_re(prop: str) -> re.Pattern[str]:
    """Match ``x.onunload =``, ``x["onunload"] =`` or a statement-start ``onunload =``.

    Comparisons (``==``, ``===``), arrow parameters and longer names such as
    ``onunloadCount`` or ``x.onunloaded`` do not match.
    """
    return re.compile(
        r'(?:\.\s*' + prop + r'|\[\s*(["\'`])' + prop + r'\1\s*\]'
        r'|(?:^|(?<=[;{}\n]))[ \t]*' + prop + r')'
        r'(?![\w$])\s*(?:\|\||&&|\?\?)?=(?![=>])'
    )


_UNLOAD_ASSIGNMENT_RE = _handler_assignment_re("onunload")
_BEFOREUNLOAD_ASSIGNMENT_RE = _handler_assignment_re("onbeforeunload")
# ``a.onunload = b.onbeforeunload = null`` clears both handlers: skip chained
# assignment targets before deciding whether the assigned value clears one.
# A bracket holds no ``[`` so a scan from one ``[`` stops at the next one; with
# the skip in ``_assigns_handler`` this keeps the walk linear on hostile input.
_CHAINED_TARGETS_RE = re.compile(
    r'(?:\s*[\w$]+(?:\s*(?:\.\s*[\w$]+|\[[^\]\[\n]*\]))*\s*(?:\|\||&&|\?\?)?=(?![=>]))*\s*'
)
_CLEARING_VALUE_RE = re.compile(r'(?:null|undefined|void\s*\(?\s*0)(?![\w$])')
_HANDLER_PROPS = {"onunload", "onbeforeunload"}
_JS_LITERAL_START_RE = re.compile(r'["\'`/]')
_JS_STRING_RES = {
    '"': re.compile(r'"(?:[^"\\\n]|\\[\s\S])*"?'),
    "'": re.compile(r"'(?:[^'\\\n]|\\[\s\S])*'?"),
    "`": re.compile(r"`(?:[^`\\]|\\[\s\S])*`?"),
}
_JS_COMMENT_RE = re.compile(r'//[^\n]*|/\*[\s\S]*?(?:\*/|\Z)')
# Scans a regex literal body to its closing ``/`` (group 1) or, when there is
# none, to the end of the line. The pattern always matches and never backtracks.
_JS_REGEX_SCAN_RE = re.compile(r'/(?:[^/\\\[\n]|\\.?|\[(?:[^\]\\\n]|\\.?)*\]?)*(/)?')
_REGEX_AFTER_CHARS = set("(,=:[!&|?{};+-*%<>~^}")
_REGEX_AFTER_WORDS = {
    "return", "typeof", "case", "do", "else", "in", "of", "void", "yield",
    "await", "delete", "instanceof", "new", "throw",
}
_JAVASCRIPT_TYPES = {
    "application/ecmascript", "application/javascript",
    "application/x-ecmascript", "application/x-javascript",
    "text/ecmascript", "text/javascript", "text/javascript1.0",
    "text/javascript1.1", "text/javascript1.2", "text/javascript1.3",
    "text/javascript1.4", "text/javascript1.5", "text/jscript",
    "text/livescript", "text/x-ecmascript", "text/x-javascript",
}


def _regex_literal_allowed(source: str, index: int) -> bool:
    """Guess whether a ``/`` at ``index`` starts a regex literal, not a division."""
    j = index - 1
    while j >= 0 and source[j].isspace():
        j -= 1
    if j < 0:
        return True
    if source[j] in "+-" and j > 0 and source[j - 1] == source[j]:
        return False  # postfix ``i++ / 2`` is a division
    if source[j] in _REGEX_AFTER_CHARS:
        return True
    end = j + 1
    while j >= 0 and (source[j].isalnum() or source[j] in "_$"):
        j -= 1
    return source[j + 1:end] in _REGEX_AFTER_WORDS


def _mask_js_literals(source: str) -> str:
    """Blank out JavaScript comments, strings and regex literals.

    Strings become empty quotes, except a literal that is exactly a handler
    property name, so ``window["onunload"] = f`` keeps its target.

    One left-to-right pass, linear in the input length: every literal is
    consumed once, and a regex literal with no closing ``/`` on its line is
    read as division and bars further regex attempts on the text it scanned.

    This is a lexical approximation. A ``/`` is read as a regex after an
    operator, an opening bracket, ``;``, ``}`` or a keyword such as
    ``return``, and as division after an identifier, a number, ``)``, ``]``
    or a postfix ``++``/``--``. So a regex literal after ``)`` (as in
    ``if (x) /re/.test(y)``) is read as division and left unmasked, and a
    division right after an object literal's ``}`` (``{a: 1} / 2``) is read
    as a regex that masks the text up to the next ``/`` on that line.
    """
    out: list[str] = []
    pos = 0
    regex_from = 0  # no regex literal starts before this index
    while (start := _JS_LITERAL_START_RE.search(source, pos)) is not None:
        i = start.start()
        char = source[i]
        if char == "/":
            literal = _JS_COMMENT_RE.match(source, i)
            if literal is None and i >= regex_from and _regex_literal_allowed(source, i):
                literal = _JS_REGEX_SCAN_RE.match(source, i)
                if literal.group(1) is None:
                    # Unterminated: read the slash as division, and do not try
                    # another regex literal on the text this scan covered.
                    regex_from = literal.end()
                    literal = None
            if literal is None:
                out.append(source[pos:i + 1])
                pos = i + 1
                continue
            replacement = " "
        else:
            literal = _JS_STRING_RES[char].match(source, i)
            text = literal.group()
            inner = text[1:-1] if len(text) > 1 and text[-1] == char else text[1:]
            replacement = text if inner in _HANDLER_PROPS else char * 2
        out.append(source[pos:i])
        out.append(replacement)
        pos = literal.end()
    out.append(source[pos:])
    return "".join(out)


def _assigns_handler(code: str, pattern: re.Pattern[str]) -> bool:
    """True when ``code`` assigns a handler property a value other than null.

    A match inside a chain already judged (``a.onunload = b.onunload = null``)
    is skipped, so each chain is walked once and the scan stays linear.
    """
    judged_to = -1
    for match in pattern.finditer(code):
        if match.start() < judged_to:
            continue
        value_at = _CHAINED_TARGETS_RE.match(code, match.end()).end()
        if not _CLEARING_VALUE_RE.match(code, value_at):
            return True
        judged_to = value_at
    return False


def _javascript_signals(code: str) -> tuple[bool, bool]:
    """Listener registrations and handler assignments in one piece of JavaScript."""
    masked = _mask_js_literals(code)
    return (
        bool(_UNLOAD_LISTENER_RE.search(code)) or _assigns_handler(masked, _UNLOAD_ASSIGNMENT_RE),
        bool(_BEFOREUNLOAD_LISTENER_RE.search(code))
        or _assigns_handler(masked, _BEFOREUNLOAD_ASSIGNMENT_RE),
    )


def _unload_signals(soup: BeautifulSoup) -> tuple[bool, bool]:
    """Inspect inline scripts and Window event attributes for static signals.

    Signals are ``addEventListener``/``on`` registrations with an exact quoted
    event name, and assignments such as ``window.onunload = fn`` (any receiver,
    a bracketed name, or a bare global at the start of a statement). Assigning
    ``null`` or ``undefined`` clears a handler and is not a signal. Any receiver
    counts, and the bare form also matches a class field, a destructuring
    default or a local variable named ``onunload``; those are rare false
    positives. The bare form after ``if (x)``, ``else``, ``case 1:`` or
    ``return``, and ``var onunload = f``, are not recognized.

    This is not JavaScript execution or a syntax-tree analysis: external scripts,
    indirect registrations (aliases, ``Object.defineProperty``, computed names),
    and registration calls inside JavaScript strings or comments still need
    browser verification. Page prose and non-executable data are not scripts.
    """
    has_unload = False
    has_beforeunload = False
    for element in soup.find_all(True):
        if element.find_parent(["template", "noscript", "textarea", "title"]) is not None:
            continue
        for name, value in element.attrs.items():
            if name.startswith("on") and isinstance(value, str):
                unload, beforeunload = _javascript_signals(value)
                has_unload |= unload
                has_beforeunload |= beforeunload
        if element.name != "script":
            if element.name in {"body", "frameset"}:
                has_unload |= element.has_attr("onunload")
                has_beforeunload |= element.has_attr("onbeforeunload")
            continue
        if element.has_attr("src"):
            continue
        script_type = (element.get("type") or "").strip().lower()
        if not element.has_attr("type") and element.get("language"):
            script_type = "text/" + element["language"].strip().lower()
        if script_type not in {"", "module"} and script_type not in _JAVASCRIPT_TYPES:
            continue
        unload, beforeunload = _javascript_signals(element.string or "")
        has_unload |= unload
        has_beforeunload |= beforeunload
    return has_unload, has_beforeunload


def _extract_speculation_actions(body: str) -> list[str]:
    """Pull the unique 'action' field values out of a speculationrules JSON."""
    actions: set[str] = set()
    try:
        payload = json.loads(body.strip())
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, dict):
        # A speculationrules body must be a JSON object; a bare array,
        # string, or null is valid JSON but carries no action fields.
        return []
    for action_kind in ("prefetch", "prerender"):
        rules = payload.get(action_kind)
        if isinstance(rules, list) and any(isinstance(rule, dict) for rule in rules):
            actions.add(action_kind)
    return sorted(actions)


def analyse(html: str, headers: Optional[dict] = None) -> dict:
    headers = headers or {}
    soup = BeautifulSoup(html, "html.parser")
    for template in soup.find_all("template"):
        template.decompose()
    speculation_blocks = [
        script for script in soup.find_all("script")
        if (script.get("type") or "").lower() == "speculationrules"
    ]
    actions: set[str] = set()
    for block in speculation_blocks:
        for a in _extract_speculation_actions(block.string or ""):
            actions.add(a)
    speculation_header = "speculation-rules" in {k.lower() for k in headers}

    link_rels = [{rel.lower() for rel in link.get("rel", [])}
                 for link in soup.find_all("link")]
    preload_count = sum("preload" in rels for rels in link_rels)
    prerender_count = sum("prerender" in rels for rels in link_rels)
    high_priority = [
        element for element in soup.find_all(["img", "link", "script"], attrs={"fetchpriority": True})
        if element["fetchpriority"].lower() == "high"
    ]
    fetchpriority_count = len(high_priority)
    lcp_img_hint = any(
        element.name == "img" or (
            element.name == "link"
            and "preload" in {rel.lower() for rel in element.get("rel", [])}
            and (element.get("as") or "").lower() == "image"
            and any((element.get(attr) or "").strip() for attr in ("href", "imagesrcset"))
        )
        for element in high_priority
    )

    cc_value = ""
    for key, value in headers.items():
        if key.lower() == "cache-control":
            cc_value = value or ""
            break
    cache_control_no_store = "no-store" in cc_value.lower()

    has_unload, has_beforeunload = _unload_signals(soup)

    # Score: 25 pts each for speculation rules, preload-with-LCP hint,
    # absence of bfcache blockers, and the absence of deprecated prerender.
    score = 0
    recs: list[str] = []
    if actions or speculation_header:
        score += 25
    else:
        recs.append(
            "Add <script type=\"speculationrules\"> for the links visitors follow "
            "most. Prefetch works in Chrome 110+ and Safari 27.3+; prerender works "
            "in Chromium browsers only. Leave out URLs that change state, such as "
            "logout or add to cart."
        )

    if lcp_img_hint:
        score += 25
    else:
        recs.append(
            "Prioritize the LCP image with fetchpriority=\"high\" on its "
            "<img> or <link rel=\"preload\" as=\"image\"> element."
        )

    if not cache_control_no_store and not has_unload:
        score += 25
    else:
        if cache_control_no_store:
            recs.append(
                "Cache-Control: no-store can keep the page out of bfcache. Chrome "
                "allows it with limits (evicted when cookies change, a shorter "
                "timeout, no WebSocket or WebRTC); other browsers may still block "
                "it. Keep no-store for pages with private data only."
            )
        if has_unload:
            recs.append(
                "The page has an unload listener. Chrome no longer fires unload by "
                "default (complete in Chrome 155), so this code may never run, and "
                "the listener still keeps the page out of bfcache in desktop "
                "Firefox. Switch to pagehide or visibilitychange."
            )

    if prerender_count == 0:
        score += 25
    else:
        recs.append(
            f"Found {prerender_count} <link rel=\"prerender\"> (deprecated). "
            "It does not prerender: Chrome only prefetches its resources and plans "
            "to retire it. Use speculation rules instead."
        )

    return {
        "speculation_rules": {
            "inline_blocks": len(speculation_blocks),
            "header_present": speculation_header,
            "actions": sorted(actions),
        },
        "preload_hints": preload_count,
        "prerender_links": prerender_count,
        "bfcache_signals": {
            "cache_control_no_store": cache_control_no_store,
            "unload_listener": has_unload,
            "beforeunload_listener": has_beforeunload,
        },
        "lcp_resource_hints": {
            "preload_lcp_candidate": lcp_img_hint,
            "fetchpriority_high": fetchpriority_count,
        },
        "score": score,
        "recommendations": recs,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit Speculation Rules, bfcache, prerender, and LCP "
                    "preload signals on a single URL."
    )
    parser.add_argument("url")
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--fail-under",
        type=int,
        default=None,
        metavar="N",
        help="Exit 1 if the score is below N. Off by default: a successful "
             "run exits 0 whatever the score.",
    )
    args = parser.parse_args()

    try:
        resp = safe_requests_get(args.url, timeout=20, allow_redirects=True)
        resp.raise_for_status()
    except (URLSafetyError, RequestException) as exc:
        refused = isinstance(exc, URLSafetyError)
        error = f"url_safety: {exc}" if refused else f"Fetch failed: {exc}"
        if args.json:
            print(json.dumps({"url": args.url, "error": error}, indent=2))
        else:
            print(f"Error: {error}", file=sys.stderr)
        return 2 if refused else 1

    result = {"url": resp.url, **analyse(decode_response_text(resp), dict(resp.headers))}

    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        print(f"URL: {result['url']}")
        print(f"Score: {result['score']}/100")
        sr = result["speculation_rules"]
        print(f"  Speculation Rules:    blocks={sr['inline_blocks']} "
              f"header={sr['header_present']} actions={sr['actions']}")
        print(f"  Preload hints:        {result['preload_hints']}")
        print(f"  Deprecated prerender: {result['prerender_links']}")
        bf = result["bfcache_signals"]
        print(f"  bfcache signals:      no-store={bf['cache_control_no_store']} "
              f"unload={bf['unload_listener']} "
              f"beforeunload={bf['beforeunload_listener']}")
        lr = result["lcp_resource_hints"]
        print(f"  LCP preload:          marked={lr['preload_lcp_candidate']} "
              f"fetchpriority=high count={lr['fetchpriority_high']}")
        if result["recommendations"]:
            print("Recommendations:")
            for r in result["recommendations"]:
                print(f"  - {r}")

    if args.fail_under is not None and result["score"] < args.fail_under:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
