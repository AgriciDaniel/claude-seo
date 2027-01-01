#!/usr/bin/env python3
"""
Agent-friendly page auditor.

Scores a page against the checklist in
``skills/seo-agentic/references/agent-friendly-pages.md``, the
web.dev-sourced criteria Google's AI optimization guide references for
agent UX. Findings cover the three channels agents use:

1. Accessibility-tree quality (the cleanest signal)
2. Raw HTML semantics (real ``<button>`` / ``<a>`` vs ``<div onclick>``)
3. Layout / interactive-element sizing

Audit posture
=============
Findings are surfaced as **opportunities**, not failures. The scoring
exists to give the audit a quantitative axis without making it a hard
SEO gate.

NOTE: this score is a local 0-100 heuristic and is **distinct** from
Google's Lighthouse "Agentic Browsing" category, which reports a
**fractional pass-ratio (X of N), not a 0-100 score** (Chrome 150+).
Do not present this heuristic as the official Lighthouse agentic score.
Use ``lighthouse_agentic.py`` for the real fraction; see
``skills/seo-agentic/references/lighthouse-agentic-category.md``.

Implementation
==============
Calls ``render_page.render_page`` with ``extract_accessibility=True``
to get both the rendered HTML and the Playwright accessibility-tree
snapshot. Then walks both for the checklist items.

CLI
===
    python agent_ux_check.py https://example.com
    python agent_ux_check.py https://example.com --json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Optional

from bs4 import BeautifulSoup

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
from render_page import render_page  # noqa: E402

_LANDMARKS = ("nav", "main", "article", "section", "aside", "header", "footer")
_MEANINGFUL_EMPTY_TEXT_TAGS = {
    "a",
    "audio",
    "button",
    "canvas",
    "iframe",
    "img",
    "input",
    "select",
    "svg",
    "textarea",
    "video",
}


def _walk_tree(node: Optional[dict]):
    """Yield every node in a Playwright accessibility snapshot."""
    if not node:
        return
    yield node
    for child in node.get("children") or []:
        yield from _walk_tree(child)


def _works_like_a_control(node) -> bool:
    """True for a clickable div with a role, a place in the tab order and a key handler."""
    return (
        (node.get("role") or "").strip().lower() in ("button", "link")
        and (node.get("tabindex") or "").strip().isdigit()
        and any((node.get(name) or "").strip() for name in ("onkeydown", "onkeyup", "onkeypress"))
    )


def analyze_html(html: str) -> dict:
    """Walk raw rendered HTML for the agent-UX checklist."""
    soup = BeautifulSoup(html, "html.parser")
    for template in soup.find_all("template"):
        template.decompose()
    findings: dict = {
        "real_buttons": len(soup.find_all("button")),
        "real_anchors": len(soup.find_all("a", href=True)),
        "div_onclick_widgets": sum(
            1 for node in soup.find_all(("div", "span"), onclick=True) if node["onclick"].strip() and not _works_like_a_control(node)
        ),
        "semantic_landmarks": len(soup.find_all(_LANDMARKS)),
        "inputs_without_aria": 0,
        "inputs_without_label": 0,
    }

    # Inspect actual controls, including those without an id. HTML labels,
    # ARIA names, and button values can all provide an accessible name.
    by_id = {node["id"]: node for node in soup.find_all(id=True)}
    label_targets = {
        label["for"] for label in soup.find_all("label", attrs={"for": True})
        if label.get_text(" ", strip=True)
    }
    for control in soup.find_all("input"):
        kind = str(control.get("type", "text")).lower()
        if kind == "hidden":
            continue
        aria_name = str(control.get("aria-label", "")).strip() or any(
            by_id[target].get_text(" ", strip=True)
            for target in str(control.get("aria-labelledby", "")).split()
            if target in by_id
        )
        if not aria_name:
            findings["inputs_without_aria"] += 1
        parent_label = control.find_parent("label")
        implicit_label = (
            parent_label is not None
            and not parent_label.has_attr("for")
            and parent_label.get_text(" ", strip=True)
        )
        named = (
            aria_name or control.get("id") in label_targets or implicit_label
            or str(control.get("title", "")).strip()
            or (kind in {"button", "submit", "reset"} and str(control.get("value", "")).strip())
            or kind in {"submit", "reset"}  # browser-provided default label
            or (kind == "image" and str(control.get("alt", "")).strip())
        )
        if not named:
            findings["inputs_without_label"] += 1

    return findings


def _has_meaningful_body(html: str) -> bool:
    """Reject empty documents and unhydrated shell containers."""
    if not html.strip():
        return False
    soup = BeautifulSoup(html, "html.parser")
    body = soup.body
    if body is None:
        return False
    for node in body.find_all(("script", "style", "template", "noscript")):
        node.decompose()
    if body.get_text(" ", strip=True):
        return True
    return body.find(list(_MEANINGFUL_EMPTY_TEXT_TAGS)) is not None


def analyze_accessibility_tree(tree: Optional[dict]) -> dict:
    """Walk a Playwright accessibility snapshot for the checklist items."""
    findings: dict = {
        "tree_present": tree is not None,
        "total_nodes": 0,
        "interactive_nodes": 0,
        "role_button": 0,
        "role_link": 0,
        "role_generic": 0,
        "unnamed_interactive": 0,
    }
    if tree is None:
        return findings
    interactive_roles = {"button", "link", "textbox", "checkbox", "radio",
                          "combobox", "menuitem", "tab"}
    for node in _walk_tree(tree):
        findings["total_nodes"] += 1
        role = (node.get("role") or "").lower()
        name = (node.get("name") or "").strip()
        if role == "button":
            findings["role_button"] += 1
        elif role == "link":
            findings["role_link"] += 1
        elif role == "generic":
            findings["role_generic"] += 1
        if role in interactive_roles:
            findings["interactive_nodes"] += 1
            if not name:
                findings["unnamed_interactive"] += 1
    return findings


def score(html_findings: dict, a11y_findings: dict) -> dict:
    """Combine HTML + a11y-tree findings into a 0-100 agent-UX score."""
    score = 100
    issues: list[str] = []

    if html_findings["div_onclick_widgets"] > 0:
        deduction = min(20, html_findings["div_onclick_widgets"] * 5)
        score -= deduction
        issues.append(
            f"{html_findings['div_onclick_widgets']} div onclick or span onclick widget(s) "
            f"(-{deduction})"
        )
    if html_findings["semantic_landmarks"] == 0:
        score -= 10
        issues.append("no semantic landmarks (nav/main/article/...) (-10)")
    if html_findings["inputs_without_label"] > 0:
        deduction = min(20, html_findings["inputs_without_label"] * 4)
        score -= deduction
        issues.append(
            f"{html_findings['inputs_without_label']} input(s) without an accessible label "
            f"(-{deduction})"
        )

    if a11y_findings["tree_present"]:
        if a11y_findings["unnamed_interactive"] > 0:
            deduction = min(20, a11y_findings["unnamed_interactive"] * 3)
            score -= deduction
            issues.append(
                f"{a11y_findings['unnamed_interactive']} interactive node(s) "
                f"without accessible name (-{deduction})"
            )
        # A high role=generic ratio suggests broken semantics (lots of divs).
        total = a11y_findings["total_nodes"] or 1
        generic_ratio = a11y_findings["role_generic"] / total
        if generic_ratio > 0.5:
            score -= 10
            issues.append(
                f"role=generic dominates the a11y tree "
                f"({generic_ratio:.0%}) (-10)"
            )

    return {"score": max(0, score), "issues": issues}


def audit(url: str, *, timeout_ms: int = 15000) -> dict:
    """Audit a URL for agent-friendliness. Forces rendered mode."""
    page = render_page(
        url,
        mode="always",
        timeout_ms=timeout_ms,
        extract_content=False,
        extract_accessibility=True,  # type: ignore[call-arg]
    )
    report: dict = {
        "url": page.get("url"),
        "status_code": page.get("status_code"),
        "render_error": page.get("error"),
        "html_findings": {},
        "a11y_findings": {},
        "score": None,
        "score_status": "unavailable",
        "partial": False,
        "partial_reasons": [],
        "issues": [],
    }
    if page.get("error"):
        # Without a renderer (for example no Chromium) the score stays
        # unavailable, but the HTML semantics checks still run on raw HTML.
        raw = render_page(url, mode="never", timeout_ms=timeout_ms, extract_content=False)
        if not raw.get("error") and _has_meaningful_body(raw.get("content") or ""):
            report["html_findings"] = analyze_html(raw.get("content") or "")
            report["html_only_fallback"] = True
        return report
    html = page.get("content") or ""
    if not _has_meaningful_body(html):
        report["render_error"] = (
            "rendered document contains no meaningful body content"
        )
        return report
    a11y = page.get("accessibility_tree")

    if page.get("accessibility_partial") or a11y is None:
        report["partial"] = True
        report["partial_reasons"].append(
            page.get("accessibility_error")
            or "accessibility tree was not available"
        )

    report["html_findings"] = analyze_html(html)
    report["a11y_findings"] = analyze_accessibility_tree(a11y)
    scored = score(report["html_findings"], report["a11y_findings"])
    report["score"] = scored["score"]
    report["score_status"] = "partial" if report["partial"] else "complete"
    report["issues"] = scored["issues"]
    return report


def _cli() -> None:
    parser = argparse.ArgumentParser(
        description="Agent-friendly page auditor (semantic HTML + a11y tree)"
    )
    parser.add_argument("url")
    parser.add_argument("--timeout-ms", type=int, default=15000)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    report = audit(args.url, timeout_ms=args.timeout_ms)
    if args.json:
        print(json.dumps(report, indent=2))
        if report["score"] is None:
            print(f"Agent-UX score unavailable: {report.get('render_error') or 'no renderer'}",
                  file=sys.stderr)
        sys.exit(0 if report["score"] is not None else 1)

    if report["render_error"]:
        print(f"Render error: {report['render_error']}", file=sys.stderr)
        sys.exit(1)

    print(f"URL: {report['url']}")
    print(f"Status: {report['status_code']}")
    score_suffix = " (partial)" if report["partial"] else ""
    print(f"Agent-UX score: {report['score']}/100{score_suffix}")
    for reason in report["partial_reasons"]:
        print(f"Partial result: {reason}")
    if report["issues"]:
        print("Issues:")
        for issue in report["issues"]:
            print(f"  - {issue}")
    print("\nHTML findings:")
    for k, v in report["html_findings"].items():
        print(f"  {k}: {v}")
    print("\nA11y tree findings:")
    for k, v in report["a11y_findings"].items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    _cli()
