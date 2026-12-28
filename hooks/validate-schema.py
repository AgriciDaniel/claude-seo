#!/usr/bin/env python3
"""Post-edit schema validation hook for Claude Code.

Validates JSON-LD schema after file edits. The file is already written when
a PostToolUse hook runs, so nothing here can undo the edit; the hook makes
sure Claude reads what is wrong:

- critical errors (placeholders, deprecated or retired types, invalid JSON,
  or unsafe HTML script-tag breakout sequences): exit 2, with the errors on
  stderr, which Claude Code feeds back to Claude;
- warnings only: exit 0, with the warnings as hookSpecificOutput
  additionalContext JSON on stdout, which Claude reads without an error
  notice (exit 1 would show them to the user only).

Hook configuration (the Claude Code part of this handler in hooks/hooks.json):
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Edit|Write",
        "hooks": [
          {
            "type": "command",
            "command": "node",
            "args": [
              "${CLAUDE_PLUGIN_ROOT}/hooks/run-python-hook.js",
              "${CLAUDE_PLUGIN_ROOT}/hooks/validate-schema.py",
              "${tool_input.file_path}"
            ]
          }
        ]
      }
    ]
  }
}

Claude Code runs this exec form (no shell). Its hooks reference lists no
"${tool_input.file_path}" placeholder for args; when the argument arrives
unsubstituted, the launcher and this script read the edited path from the
stdin event. GitHub Copilot CLI ignores args and runs the handler's "bash"
(macOS, Linux) or "powershell" (Windows) field instead, which starts the same
two files with the plugin root read from the environment and passes no file
argument.

Note: matcher filters by tool name only (Edit, Write). run-python-hook.js
exits before starting Python when it is given a file path whose extension is
not in valid_extensions below, and the script itself checks if the file
contains schema markup before validating.
"""

import json
import os
import re
import sys
from typing import Any, List

BRACKET_PLACEHOLDERS = (
    "[Business Name]",
    "[City]",
    "[State]",
    "[Phone]",
    "[Address]",
    "[Your",
    "[INSERT",
    "[URL]",
    "[Email]",
)
BARE_PLACEHOLDER_RE = re.compile(r"\b(?:REPLACE(?:_[A-Z0-9]+)*|TO\s+CONFIRM)\b")

# Match every <script ...>...</script> pair, then filter on the type attribute.
# The previous pattern required ``type`` to be the first and only attribute, so
# blocks carrying a CSP ``nonce``, an ``id`` or ``data-*`` attributes, or an
# unquoted type value were skipped without validation.
#
# The attribute group is a small tokenizer, not a plain ``[^>]*``: it consumes a
# double-quoted value, a single-quoted value, or a run of characters that is
# neither a quote nor ``>``. A ``[^>]*`` scan ends the tag at the first ``>`` it
# sees, quoted or not, so an attribute value containing ``>`` (``data-cond="a>b"``,
# a templated nonce) truncated the tag early and fed the remainder of the
# attributes plus the real body to the JSON parser as garbage. Treating a quoted
# span as atomic keeps an embedded ``>`` from ending the tag prematurely.
# The fallback class excludes both quote characters: if it matched an
# apostrophe, the alternation would be ambiguous and a tag with many
# apostrophes and no closing tag would backtrack exponentially, hanging the
# blocking hook.
_ATTRS_RE = r'(?:"[^"]*"|\'[^\']*\'|[^"\'>])*'
# Consume comments alongside whole scripts. Removing comments globally would
# also erase unsafe comment markers inside active JSON-LD strings.
# "<!--" is plain text in a textarea, title or style, so those are consumed
# whole too. Such an element must reach its own end tag before another one of
# its name opens: a self-closing <textarea /> in JSX hides nothing, and each
# tag is scanned only once.
SCRIPT_TAG_RE = re.compile(
    r"<!--.*?(?:-->|\Z)|<script\b(" + _ATTRS_RE + r")>(.*?)</script(?:[\s/][^>]*)?>"
    r"|<(textarea|title|style)(?=[\s>])[^<>]*(?:<(?!/?\3\b)[^<>]*)*>"
    r"[^<]*(?:<(?!/?\3\b)[^<]*)*</\3\b",
    re.DOTALL | re.IGNORECASE,
)
UNSAFE_CLOSE_SCRIPT_RE = re.compile(r"</script", re.IGNORECASE)
SCRIPT_TYPE_RE = re.compile(
    r"""(?:^|\s)type\s*=\s*("[^"]*"|'[^']*'|[^\s"']+)|"[^"]*"|'[^']*'""",
    re.IGNORECASE,
)

# Server- or client-side template expressions that render JSON-LD at runtime.
# The hook runs on .jsx/.tsx/.vue/.svelte/.php/.ejs sources, where the script
# body is frequently an expression rather than literal JSON. Those blocks cannot
# be validated statically and must not be reported as invalid JSON.
SERVER_TEMPLATE_RE = re.compile(
    r"""^(?:
        <\?(?:php\b|=)            # <?php ... ?> / <?= ... ?>
      | <%                        # EJS / ERB
    )""",
    re.VERBOSE,
)
COMPONENT_EXPRESSION_RE = re.compile(
    r"""^(?:
        \{\{                      # Vue / Handlebars / Twig
      | \{@html\b                 # Svelte
      | \$\{                      # JS template literal
      | \{\s*[A-Za-z_$][\w$.]*    # JSX expression: {schema} / {JSON.stringify(...)}
    )""",
    re.VERBOSE,
)
COMPONENT_EXTENSIONS = (".jsx", ".tsx", ".vue", ".svelte")

SCHEMA_ORG_CONTEXTS = frozenset(
    {"https://schema.org", "http://schema.org", "https://schema.org/", "http://schema.org/"}
)


def _configure_utf8() -> None:
    """Keep hook stdin/diagnostics UTF-8 safe on legacy Windows console encodings."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", errors="replace")


def _extract_ld_json_blocks(content: str) -> List[str]:
    """Return the bodies of every ``<script type="application/ld+json">`` block.

    Attribute order, extra attributes (``nonce``, ``id``, ``data-*``), tag case
    and unquoted type values are all accepted; only the type value is decisive.
    """
    if "</script" not in content.lower():
        return []
    blocks = []
    for match in SCRIPT_TAG_RE.finditer(content):
        attributes, body = match.group(1, 2)
        if attributes is None:
            continue
        for attr in SCRIPT_TYPE_RE.finditer(attributes):
            if attr[1] is None:
                continue  # Quoted value of a different attribute.
            mime = attr[1].strip("\"'").partition(";")[0].strip().casefold()
            if mime == "application/ld+json":
                blocks.append(body)
            break
    return blocks


def _reject_json_constant(token: str) -> Any:
    """Reject non-standard JSON constants (NaN, Infinity, -Infinity)."""
    raise ValueError(f"Invalid JSON constant: {token}")


def _scan_placeholders(text: str, prefix: str) -> List[str]:
    """Return placeholder diagnostics for serialized JSON or raw block text."""
    found: List[str] = []
    lowered = text.lower()
    for p in BRACKET_PLACEHOLDERS:
        if p.lower() in lowered:
            found.append(f"{prefix}: Contains placeholder text: {p}")
    for placeholder in dict.fromkeys(BARE_PLACEHOLDER_RE.findall(text)):
        found.append(f"{prefix}: Contains placeholder text: {placeholder}")
    return found


def _is_template_expression(block: str, filepath: str = "") -> bool:
    """True when the script body is rendered at runtime rather than literal JSON.

    Server-side markers (PHP, EJS) are never valid JSON and are skipped for
    every file type. Component expressions (JSX, Vue, Svelte, template
    literals) are only skipped in component sources, so a malformed object
    literal in a plain ``.html`` file is still reported.
    """
    if SERVER_TEMPLATE_RE.match(block):
        return True
    if filepath.lower().endswith(COMPONENT_EXTENSIONS):
        return bool(COMPONENT_EXPRESSION_RE.match(block))
    return False


def _is_schema_org_context(value: Any, *, _depth: int = 0, max_depth: int = 64) -> bool:
    """Accept the schema.org context in its string, list and object forms."""
    if _depth > max_depth:
        return False
    if isinstance(value, str):
        return value in SCHEMA_ORG_CONTEXTS
    if isinstance(value, list):
        return any(
            _is_schema_org_context(item, _depth=_depth + 1, max_depth=max_depth)
            for item in value
        )
    if isinstance(value, dict):
        return _is_schema_org_context(
            value.get("@vocab"), _depth=_depth + 1, max_depth=max_depth
        )
    return False


def validate_jsonld(content: str, filepath: str = "") -> List[str]:
    """Validate JSON-LD blocks in HTML content or standalone .jsonld files."""
    errors = []
    is_jsonld_file = filepath.lower().endswith(".jsonld")
    if is_jsonld_file:
        stripped = content.lstrip("\ufeff").strip()
        if not stripped:
            return ["Block 1: Empty .jsonld file"]
        blocks = [stripped]
    else:
        blocks = _extract_ld_json_blocks(content)

    if not blocks:
        return []  # No schema found; not an error

    for i, block in enumerate(blocks, 1):
        block = block.lstrip("\ufeff").strip()
        if _is_template_expression(block, filepath):
            continue  # Rendered at runtime; nothing to validate statically
        if UNSAFE_CLOSE_SCRIPT_RE.search(block):
            errors.append(
                f"Block {i}: Unsafe HTML sequence '</script' in JSON-LD (script-tag breakout risk; escape as '<\\/script' or '\\u003c/script')"
            )
        if "<!--" in block:
            errors.append(
                f"Block {i}: Unsafe HTML sequence '<!--' in JSON-LD (script-tag breakout risk; escape as '\\u003c!--')"
            )
        try:
            data = json.loads(block, parse_constant=_reject_json_constant)
        except (json.JSONDecodeError, ValueError, RecursionError) as e:
            errors.append(f"Block {i}: Invalid JSON; {e}")
            errors.extend(_scan_placeholders(block, f"Block {i}"))
            continue

        if isinstance(data, list):
            if not data:
                errors.append(f"Block {i}: Empty JSON-LD array")
            for item in data:
                if isinstance(item, dict):
                    errors.extend(_validate_schema_object(item, i))
                else:
                    errors.append(f"Block {i}: JSON-LD list members must be objects")
        elif isinstance(data, dict):
            errors.extend(_validate_schema_object(data, i))
        else:
            errors.append(f"Block {i}: JSON-LD root must be an object or list")

    return errors


def _validate_schema_object(
    obj: dict[str, Any],
    block_num: int,
    *,
    inherited_context: bool = False,
    _depth: int = 0,
    max_depth: int = 64,
) -> List[str]:
    """Validate one schema node, including members of a top-level ``@graph``.

    ``obj`` is the JSON-LD node and ``block_num`` is the script block number
    used in diagnostics. ``inherited_context`` is set for a node that takes its
    context from an enclosing graph. Returns the errors and warnings for the
    node and its graph members.
    """
    errors = []
    prefix = f"Block {block_num}"
    if _depth > max_depth:
        return [f"{prefix}: @graph nesting exceeds max depth ({max_depth})"]

    # Check @context
    if "@context" not in obj and not inherited_context:
        errors.append(f"{prefix}: Missing @context")
    elif "@context" in obj and not _is_schema_org_context(obj["@context"]):
        errors.append(f"{prefix}: @context should be 'https://schema.org'")

    graph = obj.get("@graph")
    has_graph = isinstance(graph, (dict, list))

    # A graph container does not need its own @type. Its object members do.
    if "@type" not in obj and not has_graph:
        errors.append(f"{prefix}: Missing @type")

    # Check for placeholder text
    placeholder_scope = {key: value for key, value in obj.items() if key != "@graph"}
    text = json.dumps(placeholder_scope, ensure_ascii=False)
    errors.extend(_scan_placeholders(text, prefix))

    # Schema.org permits multiple string values, but malformed values must not
    # disappear silently before type-specific checks run.
    raw_schema_type = obj.get("@type")
    schema_types = raw_schema_type if isinstance(raw_schema_type, list) else [raw_schema_type]
    if "@type" in obj and (
        not schema_types
        or any(not isinstance(schema_type, str) or not schema_type.strip() for schema_type in schema_types)
    ):
        errors.append(
            f"{prefix}: @type must be a non-empty string or a non-empty list of non-empty strings"
        )
    # dict.fromkeys drops repeats and keeps order, so ["HowTo", "HowTo"] is
    # reported once.
    schema_types = list(
        dict.fromkeys(
            schema_type
            for schema_type in schema_types
            if isinstance(schema_type, str) and schema_type.strip()
        )
    )
    deprecated = {
        "HowTo": "deprecated September 2023",
        "SpecialAnnouncement": "deprecated July 31, 2025",
        # The next four are names of Google features, not types. Pages used other markup.
        "CourseInfo": "not a schema.org type; Google's Course Info result was retired June 2025",
        "EstimatedSalary": "not a schema.org type; Google's Estimated Salary result was retired June 2025",
        "LearningVideo": "not a schema.org type; Google's Learning Video result was retired June 2025",
        "VehicleListing": "not a schema.org type; Google's Vehicle Listing result was retired June 2025",
        "OccupationAggregationByEmployer": "the markup of Google's Estimated Salary result, retired June 2025",
    }
    for schema_type in schema_types:
        if schema_type in deprecated:
            errors.append(f"{prefix}: @type '{schema_type}' is {deprecated[schema_type]}")
        elif schema_type == "ClaimReview":
            # A warning, not an error: Google is "phasing out support for ClaimReview markup in
            # Google Search", but it "remains supported by the Factcheck Explorer Tool" (checked
            # 2026-12-22, developers.google.com/search/docs/appearance/structured-data/factcheck).
            errors.append(
                f"{prefix}: @type 'ClaimReview' is being phased out in Google Search; "
                "keep it only for Google's Fact Check Explorer"
            )

    # Check for restricted types used incorrectly.
    # FAQPage is intentionally NOT flagged: Google retired FAQ rich results for
    # all sites (May 7, 2026), but FAQPage remains a valid Schema.org type.
    # This project makes no claim of a confirmed AI or ranking benefit.
    restricted: dict = {}
    for schema_type in schema_types:
        if schema_type in restricted:
            errors.append(
                f"{prefix}: @type '{schema_type}' is {restricted[schema_type]}; verify site qualifies"
            )

    if "@graph" in obj:
        if not has_graph:
            errors.append(f"{prefix}: @graph must be an object or list")
        else:
            context_is_inherited = inherited_context or "@context" in obj
            members = [graph] if isinstance(graph, dict) else graph
            if isinstance(graph, list) and not members:
                errors.append(f"{prefix}: @graph is empty")
            for index, item in enumerate(members, 1):
                if not isinstance(item, dict):
                    errors.append(
                        f"{prefix}: @graph member {index} must be an object"
                    )
                    continue
                errors.extend(
                    _validate_schema_object(
                        item,
                        block_num,
                        inherited_context=context_is_inherited,
                        _depth=_depth + 1,
                        max_depth=max_depth,
                    )
                )

    return errors


def _resolve_filepath():
    """File path from argv (exec-form template) or the stdin hook-event JSON.

    Claude Code's documented hook contract delivers the event as JSON on stdin;
    the argv template is kept for harnesses that substitute it. Whichever yields
    an existing file wins.
    """
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        return sys.argv[1]
    try:
        if not sys.stdin.isatty():
            raw = sys.stdin.read(1_048_576)
            if raw.strip():
                event = json.loads(raw)
                if not isinstance(event, dict):
                    return None
                tool_input = event.get("tool_input")
                if not isinstance(tool_input, dict):
                    return None
                fp = tool_input.get("file_path")
                if isinstance(fp, str) and fp and os.path.isfile(fp):
                    return fp
    except (OSError, ValueError, RecursionError):
        pass
    return None


def main():
    _configure_utf8()
    filepath = _resolve_filepath()
    if not filepath:
        sys.exit(0)

    # Only validate HTML-like and standalone JSON-LD files
    valid_extensions = (".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte", ".php", ".ejs", ".jsonld")
    if not filepath.lower().endswith(valid_extensions):
        sys.exit(0)

    # File-size guard: skip files >10MB to bound memory + hook latency.
    # Real source files almost never exceed this; bigger inputs are typically
    # generated, minified bundles or accidental binary writes.
    MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MiB
    try:
        if os.path.getsize(filepath) > MAX_FILE_BYTES:
            sys.exit(0)
    except OSError:
        sys.exit(0)

    try:
        with open(filepath, "r", encoding="utf-8-sig", errors="replace") as f:
            content = f.read()
    except (OSError, IOError):
        sys.exit(0)

    errors = validate_jsonld(content, filepath)

    if not errors:
        sys.exit(0)

    # Categorize errors
    critical_keywords = [
        "placeholder",
        "deprecated",
        "retired",
        "invalid json",
        "script-tag breakout",
        "unsafe html sequence",
    ]
    critical = [e for e in errors if any(kw in e.lower() for kw in critical_keywords)]
    warnings = [e for e in errors if e not in critical]

    if critical:
        # Exit 2: Claude Code feeds stderr back to Claude (stdout is ignored).
        print("🛑 Schema validation ERRORS (flagged for Claude, fix before shipping):", file=sys.stderr)
        for e in critical:
            print(f"  - {e}", file=sys.stderr)
        if warnings:
            print("⚠️  Also warnings:", file=sys.stderr)
            for w in warnings:
                print(f"  - {w}", file=sys.stderr)
        sys.exit(2)

    # Warnings only: exit 0 with JSON, so Claude reads them as context.
    context = "Schema validation warnings for " + filepath + ":\n" + "\n".join(f"- {w}" for w in warnings)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": context}}))
    sys.exit(0)


if __name__ == "__main__":
    main()
