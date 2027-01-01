#!/usr/bin/env python3
"""
Agent-readiness fix drafter.

Produces reviewable drafts for the fixes ``agentic_check.py`` reports. It never
writes to the site or overwrites a file: every draft goes to stdout (or the
``--output`` path the user names), and each one says what a person must decide
before shipping it.

Subcommands
===========
robots      Add a ``Content-Signal`` line to every user-agent group of an
            existing robots.txt that lacks one. Allow/Disallow rules are never
            changed: access policy is the site owner's decision. A new file
            is started only when the site answers 404 or 410; after any other
            failure pass the current file with ``--file``.
            ``--training-preference disallow|allow`` also adds the shared
            ``__usage_ai-training`` group. It is never added on its own: ask
            the site owner first. Vendor groups stay as they are.
llms        Draft an ``/llms.txt`` from a page's title, meta description and
            same-site navigation links (llmstxt.org structure; passes the
            Lighthouse ``llms-txt`` rules when the page has links).
ai-catalog  Draft an Agentic Resource Discovery manifest (ARD 0.91, the rules
            Lighthouse 13.9.1 checks) from ``--entry`` values and validate it
            with the same rules as ``agentic_check.py``. ``--publisher`` is the
            site's host name. Serve it at ``/.well-known/ai-catalog.json``, the
            name for new publishers; ``/.well-known/ard.json`` is read too, and
            both must serve the same content when both exist.
webmcp      Draft WebMCP scaffolds for each ``<form>`` on a page: declarative
            attributes and an imperative ``registerTool`` block that submits
            through the form itself, so the tool runs the same handler as the
            UI. The block uses ``window.toolManager`` when it exists and the
            older ``document.modelContext`` otherwise.

CLI
===
    python agentic_fix.py robots https://example.com --signal "search=yes, ai-input=yes, ai-train=no"
    python agentic_fix.py robots --file robots.txt --signal "search=yes, ai-train=no"
    python agentic_fix.py robots https://example.com --training-preference disallow
    python agentic_fix.py llms https://example.com
    python agentic_fix.py ai-catalog --publisher example.com \\
        --entry "Docs MCP|application/mcp-server-card+json|https://example.com/mcp/server-card"
    python agentic_fix.py webmcp https://example.com/contact --json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from urllib.parse import urljoin, urlparse

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
import output_file  # noqa: E402
from agentic_check import (  # noqa: E402
    TRAINING_PREFERENCE_TOKEN,
    fetch,
    parse_content_signal,
    parse_robots,
    product_token,
    robots_lines,
    training_preference,
    validate_ai_catalog,
)
from parse_html import (  # noqa: E402
    scan_text_for_ai_directives,
    strip_unsafe_text_chars,
)

DEFAULT_SIGNAL = "search=yes, ai-input=yes, ai-train=no"
SLUG = re.compile(r"[^a-z0-9]+")
_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
HOST_NAME = re.compile(rf"\A(?:{_HOST_LABEL}\.)+{_HOST_LABEL}\Z")
_FLAGGED_PLACEHOLDER = "TODO: review flagged remote text (AI-directive pattern removed)"
_ROBOTS_UNSAFE_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f"
    r"\u00ad\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff"
    r"\U000e0000-\U000e007f]"
)


def _clean_remote_text(value: str) -> tuple[str, bool]:
    """Strip unsafe/invisible chars, collapse newlines/whitespace, and flag AI directives.

    Returns ``(cleaned_text, was_flagged)``. When an AI-directive pattern is
    detected, ``cleaned_text`` is replaced with a safe placeholder so hostile
    remote strings are never copied verbatim into generated drafts.
    """
    if not value:
        return "", False
    cleaned = " ".join(strip_unsafe_text_chars(str(value)).split())
    if not cleaned:
        return "", False
    if scan_text_for_ai_directives(cleaned) is not None:
        return _FLAGGED_PLACEHOLDER, True
    return cleaned, False


# --------------------------------------------------------------------------- robots


def add_content_signal(robots_text: str, signal: str) -> dict:
    """Insert ``Content-Signal: <signal>`` into each user-agent group that has none.

    Groups follow RFC 9309 as ``agentic_check.parse_robots`` reads them: a group
    is a run of ``user-agent`` lines (blank lines and comments between them do
    not end it) followed by rule lines, until the next ``user-agent`` line after
    a rule. The signal goes directly after the group's last ``user-agent`` line,
    so no group is split and every Allow/Disallow outcome stays identical. A
    group that names only the shared ``__usage_ai-training`` token is left
    alone, because no crawler reads it.
    """
    if any(ch in signal for ch in ("\r", "\n")) or strip_unsafe_text_chars(signal) != signal:
        raise ValueError("invalid signal: control or invisible characters are not allowed")
    parsed = parse_content_signal(signal)
    if parsed["issues"]:
        raise ValueError("invalid signal: " + "; ".join(parsed["issues"]))
    # Preserve \u2028/\u2029 inside comments (RFC 9309 treats only CR/LF as line
    # breaks) while stripping bidi overrides, zero-width chars, and Tag chars.
    robots_text = _ROBOTS_UNSAFE_RE.sub("", robots_text.lstrip("\ufeff"))
    newline = "\r\n" if "\r\n" in robots_text else "\n"
    lines = robots_lines(robots_text)

    # Pass 1: find groups as (index of last user-agent line, agents, has_signal).
    groups, current, in_ua_block = [], None, False
    for idx, line in enumerate(lines):
        field = _field(line)
        if not field:
            continue  # blank line or comment: neither starts nor ends a block
        if field == "user-agent":
            if current is None or not in_ua_block:
                current = {"last_ua": idx, "agents": [], "has_signal": False}
                groups.append(current)
            current["agents"].append(line.split(":", 1)[1].split("#", 1)[0].strip())
            current["last_ua"] = idx
            in_ua_block = True
            continue
        if field in ("allow", "disallow"):
            in_ua_block = False
        if current is not None and field == "content-signal":
            current["has_signal"] = True

    groups = [g for g in groups
              if any(product_token(a) != TRAINING_PREFERENCE_TOKEN for a in g["agents"])]

    # Pass 2: insert after the last user-agent line of each group lacking a signal.
    insert_after = {g["last_ua"] for g in groups if not g["has_signal"]}
    changed = [g["agents"] for g in groups if not g["has_signal"]]
    out = []
    for idx, line in enumerate(lines):
        out.append(line)
        if idx in insert_after:
            out.append(f"Content-Signal: {signal}")

    if not groups:
        # Append (never prepend): rules outside any group stay inert instead of
        # joining the new group, and no Allow/Disallow line is invented.
        tail = ["User-agent: *", f"Content-Signal: {signal}"]
        out = (out + [""] + tail) if any(ln.strip() for ln in out) else tail
        changed.append(["*"])
    text = newline.join(out)
    if robots_text.endswith(("\n", "\r")) or not robots_text:
        text += newline
    return {"robots_txt": text, "groups_changed": changed}


# Bing post of 2026-10-30, https://blogs.bing.com/search/ (skills/seo-geo/references/google-and-bing-controls.md)
MICROSOFT_PREFERENCE_WARNING = (
    "From 2027-02-01 Microsoft disregards noarchive and nocache on a site that states a new AI "
    "preference. If the site uses these tags to keep pages out of Copilot answers, publish "
    "ai-grounding:disallow on those pages together with this group.")


def add_training_preference(robots_text: str, preference: str) -> dict:
    """Add a ``__usage_ai-training`` group stating ``disallow`` or ``allow`` for the site.

    A file that already names the token is returned unchanged, whatever it says.
    The group goes at the end. When the file ends in user-agent lines without a
    rule, an appended group would join them and its rule would apply to those
    crawlers, so the new group goes before the first group instead.
    """
    if preference not in ("disallow", "allow"):
        raise ValueError("training preference must be 'disallow' or 'allow'")
    if training_preference(parse_robots(robots_text))["stated"]:
        return {"robots_txt": robots_text, "added": False}
    newline = "\r\n" if "\r\n" in robots_text else "\n"
    group = [f"User-agent: {TRAINING_PREFERENCE_TOKEN}", f"{preference.capitalize()}: /"]
    lines = robots_lines(robots_text)
    fields = [_field(line) for line in lines]
    last_agent = max((i for i, f in enumerate(fields) if f == "user-agent"), default=-1)
    open_group = last_agent >= 0 and not any(
        f in ("allow", "disallow") for f in fields[last_agent + 1:])
    if open_group:
        first = fields.index("user-agent")
        lines[first:first] = group + [""]
    else:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ([""] if lines else []) + group
    return {"robots_txt": newline.join(lines) + newline, "added": True}


def _field(line: str) -> str:
    """Lower-cased field name; "" for blank or comment lines.

    A line with a colon but no name (': junk') is an unknown record, as in
    agentic_check.parse_robots; it does not end a user-agent block.
    """
    body = line.lstrip("\ufeff").split("#", 1)[0]
    if ":" not in body:
        return ""
    return body.split(":", 1)[0].strip().lower() or "(unnamed)"


# --------------------------------------------------------------------------- llms.txt


def draft_llms_txt(url: str, html: str, max_links: int = 30) -> str:
    """Build an llms.txt draft; ``url`` should be the final URL after redirects."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    raw_title = (soup.title.get_text(" ", strip=True) if soup.title else "") or urlparse(url).netloc
    title, title_flagged = _clean_remote_text(raw_title)
    if not title or title_flagged:
        title = urlparse(url).netloc or "Site"
    desc_tag = soup.find("meta", attrs={"name": "description"})
    raw_summary = (desc_tag.get("content") or "").strip() if desc_tag else ""
    summary, _summary_flagged = _clean_remote_text(raw_summary)
    host = urlparse(url).netloc
    seen, links = set(), []
    containers = soup.find_all(["nav", "header", "footer"]) or [soup]
    for container in containers:
        for a in container.find_all("a", href=True):
            href = urljoin(url, strip_unsafe_text_chars(str(a["href"])).strip()).split("#", 1)[0]
            if any(ch in href for ch in ("\r", "\n", " ", ")", "(")):
                continue
            text, text_flagged = _clean_remote_text(a.get_text(" ", strip=True))
            if urlparse(href).netloc != host or not text or href in seen:
                continue
            if text_flagged:
                text = "[FLAGGED: review link text]"
            else:
                text = text.replace("[", "\\[").replace("]", "\\]")
            seen.add(href)
            links.append((text, href))
            if len(links) >= max_links:
                break
        if len(links) >= max_links:
            break
    lines = [f"# {title}", ""]
    lines += [f"> {summary}", ""] if summary else ["> TODO: one or two sentences on what this site offers.", ""]
    lines += ["## Pages", ""]
    lines += [f"- [{text}]({href})" for text, href in links] or ["- [Home](" + url + ")"]
    lines += ["", "## More pages", "", "- TODO: secondary links", ""]
    return "\n".join(lines)


# --------------------------------------------------------------------------- ai-catalog


def publisher_domain(value: str) -> str:
    """The publisher as an ASCII host name: ARD needs the site's full domain here."""
    host = value.strip().rstrip(".").lower()
    if not host.isascii():
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            host = ""
    if len(host) > 253 or not HOST_NAME.match(host):
        raise ValueError(f"--publisher must be a host name such as example.com: {value[:80]!r}")
    return host


def draft_ai_catalog(publisher: str, entries: list) -> dict:
    """Draft and validate the manifest; every entry gets its own identifier.

    ``identifier_notes`` names each identifier that is not simply the display
    name in lower case, so a person can choose a better one before publishing.
    """
    items, notes, used = [], [], set()
    pub = publisher_domain(publisher)
    for number, raw in enumerate(entries, 1):
        parts = [p.strip() for p in raw.split("|")]
        if len(parts) != 3:
            raise ValueError(f"--entry must be 'Display name|media type|url': {raw!r}")
        name, media, url = parts
        slug = SLUG.sub("-", name.lower()).strip("-")
        base = slug or f"entry-{number}"
        ident, count = base, 1
        while ident in used:
            count += 1
            ident = f"{base}-{count}"
        used.add(ident)
        if ident != slug:
            reason = "is already used by another entry" if slug else "has no Latin letters or digits"
            notes.append(f"The name {name!r} {reason}, so its identifier ends in '{ident}'. "
                         "Choose a lasting one before you publish.")
        items.append({
            "identifier": f"urn:air:{pub}:{ident}",
            "displayName": name,
            "type": media,
            "url": url,
            "representativeQueries": [f"TODO: a question {name} answers",
                                      f"TODO: a second question {name} answers"],
        })
    catalog = {"specVersion": "1.0", "entries": items}
    return {"catalog": catalog, "validation": validate_ai_catalog(json.dumps(catalog)),
            "identifier_notes": notes}


# --------------------------------------------------------------------------- WebMCP


def _tool_name(form, index: int) -> str:
    base = form.get("id") or form.get("name") or urlparse(form.get("action") or "").path
    base = SLUG.sub("_", (base or f"form_{index}").lower()).strip("_") or f"form_{index}"
    return base[:48]


def _form_fields(
    form, flagged: list[str] | None = None, notes: list[str] | None = None
) -> list:
    fields = []
    elements = form.find_all(["input", "select", "textarea"])
    # Checkbox groups (several checkboxes sharing one name) take an array of
    # their values. Values come from the page, so they pass through the same
    # cleaning as labels and options: a flagged value is dropped from the
    # enum, never copied into the draft.
    checkbox_values: dict[str, list[str]] = {}
    # Fields with a choice whose cleaned value no longer equals the DOM value
    # (the generated handler compares raw DOM values, so it cannot select
    # it), and checkbox groups with a flagged value left out of the enum.
    unmatched: set[str] = set()
    dropped_boxes: set[str] = set()
    for el in elements:
        if el.name != "input" or (el.get("type") or "").lower() != "checkbox":
            continue
        raw_name = el.get("name")
        name = " ".join(strip_unsafe_text_chars(str(raw_name)).split()) if raw_name else ""
        if name:
            checkbox_values.setdefault(name, []).append(el.get("value", "on"))
    for el in elements:
        raw_name = el.get("name")
        name = " ".join(strip_unsafe_text_chars(str(raw_name)).split()) if raw_name else ""
        kind = (el.get("type") or el.name).lower()
        if not name or kind in ("hidden", "submit", "button", "reset", "image", "file", "password"):
            continue
        raw_label = ""
        if el.get("id"):
            tag = form.find("label", attrs={"for": el["id"]})
            raw_label = tag.get_text(" ", strip=True) if tag else ""
        raw_label = raw_label or el.get("aria-label") or el.get("placeholder") or name
        label, label_flagged = _clean_remote_text(raw_label)
        if not label:
            label = name
        if label_flagged and flagged is not None:
            flagged.append(f"field '{name}' label/placeholder")
        schema = {"type": "number" if kind in ("number", "range") else
                  "boolean" if kind == "checkbox" else "string",
                  "description": label}
        if el.name == "select":
            clean_options = []
            for opt in el.find_all("option"):
                raw_opt = opt.get("value", opt.get_text(" ", strip=True))
                clean_opt, opt_flagged = _clean_remote_text(raw_opt)
                if opt_flagged:
                    if flagged is not None:
                        flagged.append(f"field '{name}' option value")
                    continue
                # Without a value attribute the DOM value is the collapsed
                # text, which is what cleaning gives; with one it is verbatim.
                if opt.has_attr("value") and clean_opt != raw_opt:
                    unmatched.add(name)
                clean_options.append(clean_opt)
            if el.has_attr("multiple"):
                # An empty value is a real choice in a multi-value control.
                schema.update(type="array", uniqueItems=True,
                              items={"type": "string", "enum": list(dict.fromkeys(clean_options))})
            else:
                schema["enum"] = [o for o in clean_options if o]
        if kind == "checkbox" and len(checkbox_values.get(name, [])) > 1 and not any(
            f["name"] == name for f in fields
        ):
            clean_values = []
            for raw_value in checkbox_values[name]:
                clean_value, value_flagged = _clean_remote_text(raw_value)
                if value_flagged:
                    if flagged is not None:
                        flagged.append(f"field '{name}' checkbox value")
                    dropped_boxes.add(name)
                    continue
                if clean_value != raw_value:
                    unmatched.add(name)
                clean_values.append(clean_value)
            schema = {"type": "array", "description": name, "uniqueItems": True,
                      "items": {"type": "string", "enum": list(dict.fromkeys(clean_values))}}
        if kind == "email":
            schema["format"] = "email"
        if kind == "radio":
            schema = {"type": "string", "description": name, "enum": []}
        existing = next((f for f in fields if f["name"] == name), None)
        if existing:  # radio and checkbox groups share one name
            if kind == "radio" and el.get("value"):
                val, val_flagged = _clean_remote_text(el["value"])
                if val_flagged:
                    if flagged is not None:
                        flagged.append(f"field '{name}' radio value")
                elif val:
                    existing["schema"].setdefault("enum", []).append(val)
            existing["required"] = existing["required"] or el.has_attr("required")
            continue
        if kind == "radio" and el.get("value"):
            val, val_flagged = _clean_remote_text(el["value"])
            if val_flagged:
                if flagged is not None:
                    flagged.append(f"field '{name}' radio value")
            elif val:
                schema["enum"].append(val)
        fields.append({"name": name, "schema": schema, "required": el.has_attr("required")})
    if notes is not None:
        for name in sorted(unmatched):
            notes.append(
                f"Field '{name}' has a choice whose value changed when invisible or "
                "repeated whitespace characters were removed; the tool cannot select "
                "it until the page's value attribute matches the enum."
            )
        for name in sorted(dropped_boxes):
            notes.append(
                f"Field '{name}' had a flagged checkbox value left out of the enum; "
                "setting the field through the tool unchecks that box, even when the "
                "page checks it by default."
            )
    return fields


def draft_webmcp(url: str, html: str) -> list:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    drafts = []
    for index, form in enumerate(soup.find_all("form")):
        flagged: list[str] = []
        field_notes: list[str] = []
        fields = _form_fields(form, flagged=flagged, notes=field_notes)
        if not fields:
            continue
        name = _tool_name(form, index)
        method = (form.get("method") or "get").lower()
        consequential = method == "post"
        properties = {f["name"]: f["schema"] for f in fields}
        required = [f["name"] for f in fields if f["required"]]
        form_id = " ".join(strip_unsafe_text_chars(str(form["id"])).split()) if form.get("id") else ""
        # document.forms follows document order; CSS :nth-of-type counts siblings only.
        locator = (f"document.getElementById({json.dumps(form_id)})" if form_id
                   else f"document.forms[{index}]")
        selector = f"form#{form_id}" if form_id else f"document.forms[{index}]"
        schema = {"type": "object", "properties": properties}
        if required:
            schema["required"] = required
        # A form without a method is often one that a script handles, such as a
        # signup form, so only an explicit GET counts as read-only.
        annotations = {"readOnlyHint": method == "get" and bool(form.get("method"))}
        if consequential:
            annotations["consequentialHint"] = True
        imperative = IMPERATIVE_TEMPLATE.format(
            name=name, locator=_js_safe(locator),
            schema=_js_safe(json.dumps(schema, indent=2)),
            annotations=json.dumps(annotations))
        review_notes = [
            "Replace every TODO description with plain language an agent can act on.",
            "Keep the tool bound to the form submit so it runs the UI's own handler.",
            "Consequential tools (purchases, sends, deletes) must keep a human "
            "confirmation step; consequentialHint does not replace it.",
            "Log SubmitEvent.agentInvoked server-side and rate-limit agent submissions.",
        ]
        review_notes[1:1] = field_notes
        if not form.get("method"):
            review_notes.insert(1, (
                "The form has no method attribute, so a script may handle it. readOnlyHint "
                "is false; set it to true only when submitting changes nothing (a search). "
                "When it sends, buys or deletes something, add consequentialHint: true."))
        if flagged:
            review_notes.insert(
                0,
                "Flagged potential AI-directive text removed from: " + ", ".join(flagged) + ".",
            )
        draft = {
            "form": selector,
            "action": form.get("action"),
            "method": method,
            "tool_name": name,
            "consequential": consequential,
            "declarative_attributes": {
                "form": {"toolname": name, "tooldescription": "TODO: what submitting does"},
                "fields": {f["name"]: {"toolparamdescription": f["schema"]["description"]}
                           for f in fields},
            },
            "imperative_js": imperative,
            "review": review_notes,
        }
        if flagged:
            draft["flagged_ai_directives"] = flagged
        drafts.append(draft)
    return drafts


def _js_safe(text: str) -> str:
    """Keep page-derived strings from closing the surrounding <script> element."""
    return (
        text.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


IMPERATIVE_TEMPLATE = """<script type="module">
// Draft generated by claude-seo. WebMCP is a W3C Community Group draft.
const form = {locator};
const name = "{name}";
const description = "TODO: one sentence on what this does and what it returns.";
const inputSchema = {schema};
const outputSchema = {{
  type: "object", properties: {{ status: {{ type: "string" }} }}, required: ["status"]
}};
const annotations = {annotations};
async function execute(input) {{
  for (const [key, value] of Object.entries(input)) {{
    const field = form.elements.namedItem(key);
    if (!field) continue;
    // namedItem returns a RadioNodeList for any repeated name, including
    // checkbox groups. Its value setter only selects radio buttons.
    const controls = field instanceof RadioNodeList ? Array.from(field) : [field];
    const checkboxes = controls.filter(control => control.type === "checkbox");
    if (checkboxes.length) {{
      const selected = Array.isArray(value) ? new Set(value.map(String)) : null;
      for (const checkbox of checkboxes) {{
        checkbox.checked = selected ? selected.has(checkbox.value) : Boolean(value);
      }}
    }} else if (field.type === "select-multiple") {{
      const selected = new Set((Array.isArray(value) ? value : [value]).map(String));
      for (const option of field.options) option.selected = selected.has(option.value);
    }} else if ("value" in field) field.value = String(value);
  }}
  form.requestSubmit(); // same submit handler and validation as the UI
  return {{ status: "Submitted. TODO: describe the visible result." }};
}}
if (form && window.toolManager?.registerTool) {{
  window.toolManager.registerTool({{ // current draft: the description is nested
    name, execute,
    naturalLanguageProperties: {{ description, inputSchema, outputSchema, annotations }}
  }});
}} else if (form && document.modelContext?.registerTool) {{
  document.modelContext.registerTool({{ // older form, still used in the Chrome trial
    name, description, inputSchema, annotations, execute
  }});
}}
</script>"""


# --------------------------------------------------------------------------- CLI


def _with_scheme(url: str) -> str:
    return url if "://" in url else "https://" + url


def _page(url: str) -> tuple[str, str]:
    """Return (final_url, html); the final URL keeps same-site checks right after redirects."""
    rec = fetch(url)
    if rec["error"] or not rec["status"] or rec["status"] >= 400:
        raise SystemExit(f"Could not fetch {url}: {rec['error'] or rec['status']}")
    return rec["final_url"] or url, rec["text"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Agent-readiness fix drafter")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_robots = sub.add_parser("robots", help="Add Content-Signal to each robots.txt group")
    p_robots.add_argument("url", nargs="?", help="Site URL (reads /robots.txt)")
    p_robots.add_argument("--file", help="Local robots.txt instead of a URL")
    p_robots.add_argument("--signal", default=DEFAULT_SIGNAL)
    p_robots.add_argument("--training-preference", choices=["disallow", "allow"],
                          help="Also add a __usage_ai-training group with the preference the "
                               "site owner chose (never added without this option)")
    p_llms = sub.add_parser("llms", help="Draft /llms.txt from a page")
    p_llms.add_argument("url")
    p_cat = sub.add_parser("ai-catalog", help="Draft an ARD manifest for /.well-known/ai-catalog.json")
    p_cat.add_argument("--publisher", required=True, help="Publisher host name, e.g. example.com")
    p_cat.add_argument("--entry", action="append", default=[],
                       help="'Display name|media type|url' (repeatable)")
    p_web = sub.add_parser("webmcp", help="Draft WebMCP scaffolds for a page's forms")
    p_web.add_argument("url")
    for p in (p_robots, p_llms, p_cat, p_web):
        p.add_argument("--json", action="store_true", help="JSON output")
        p.add_argument("--output", help="Write the draft to this .txt, .md or .json file in the working "
                                     "or temporary folder instead of stdout")
        output_file.add_overwrite_argument(p)
    args = parser.parse_args()
    output = output_file.target_or_error(parser, args.output, (".txt", ".md", ".json"), args.overwrite)

    if args.cmd == "robots":
        if args.file:
            with open(args.file, encoding="utf-8") as fh:
                text = fh.read()
        elif args.url:
            root = urlparse(_with_scheme(args.url))
            rec = fetch(f"{root.scheme}://{root.netloc}/robots.txt")
            if rec["status"] == 200:
                text = rec["text"]
            elif rec["status"] in (404, 410):
                text = ""  # there is no robots.txt, so start a new one
            else:
                # Any other answer (a 401 or 403 from a login or firewall, a 429,
                # a 5xx, a network error) is not "no file"; drafting from nothing
                # here would propose replacing the real policy.
                raise SystemExit(f"Could not read robots.txt ({rec['error'] or rec['status']}). "
                                 "It may exist with rules that a new file would remove. "
                                 "Retry, or pass the current file with --file.")
        else:
            parser.error("robots needs a URL or --file")
        try:
            result = add_content_signal(text, args.signal)
        except ValueError as exc:
            parser.error(str(exc))
        result["training_preference_added"] = False
        if args.training_preference:
            added = add_training_preference(result["robots_txt"], args.training_preference)
            result["robots_txt"] = added["robots_txt"]
            result["training_preference_added"] = added["added"]
            if added["added"]:
                result["warning"] = MICROSOFT_PREFERENCE_WARNING
                print(f"Warning: {MICROSOFT_PREFERENCE_WARNING}", file=sys.stderr)
            else:
                print(f"{TRAINING_PREFERENCE_TOKEN} is already in this file; left unchanged.",
                      file=sys.stderr)
        draft = result["robots_txt"]
    elif args.cmd == "llms":
        draft = draft_llms_txt(*_page(_with_scheme(args.url)))
        result = {"llms_txt": draft}
    elif args.cmd == "ai-catalog":
        if not args.entry:
            parser.error("ai-catalog needs at least one --entry")
        try:
            result = draft_ai_catalog(args.publisher, args.entry)
        except ValueError as exc:
            parser.error(str(exc))
        for note in result["identifier_notes"]:
            print(f"Warning: {note}", file=sys.stderr)
        draft = json.dumps(result["catalog"], indent=2) + "\n"
    else:
        final_url, html = _page(_with_scheme(args.url))
        result = {"url": final_url, "tools": draft_webmcp(final_url, html)}
        draft = "\n\n".join(t["imperative_js"] for t in result["tools"]) or "No forms with named fields.\n"

    body = json.dumps(result, indent=2) + "\n" if args.json else draft
    if output:
        output_file.write_text(output, body, args.overwrite)
        print(f"Draft written to {args.output}")
    else:
        sys.stdout.write(body)


if __name__ == "__main__":
    main()
