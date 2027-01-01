#!/usr/bin/env python3
"""
AI-pattern remover. Rewrites filler / AI-typical phrasings into
direct prose, and strips invisible Unicode artifacts ("text
watermarks") that AI tools and copy-paste pipelines leave behind:
zero-width characters, directional marks, exotic spaces, and Unicode
tag characters. Conservative by design: only changes phrases listed in
the tables below, only where the sentence stays correct, never inside
code, links or HTML tags, and keeps zero-width joiners / variation
selectors that are part of real emoji sequences. Unknown idiom?
Leave it alone.

Statistical watermarks (e.g. SynthID-style token-probability
watermarks) live in word choice, not codepoints; nothing here, or
anywhere, reliably detects or strips those, so this tool does not
claim to.

Use case: a content editor running last-mile cleanup on a draft. This
is NOT a paraphraser or a translation tool; it does not introduce new
content. Every change is a fixed swap or a removed opener, and is logged.
Quotations are changed like any other prose, so check them afterwards.

Attribution
===========
Replacement table aligns with the Wikipedia "AI Cleanup" catalogue
(CC BY-SA 4.0) and ivankuznetsov/claude-seo's 24-pattern list (MIT).
We diverge from those upstreams only on a handful of phrases where
their preferred replacement reads less naturally for SEO contexts
(e.g. "leverage" -> "use", not "employ"). Diff is documented inline.

CLI::

    python scripts/content_humanize.py draft.md -o cleaned.md
    cat draft.md | python scripts/content_humanize.py --json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from bisect import bisect_left
from pathlib import Path

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
import output_file  # noqa: E402

# A replacement must leave a correct sentence wherever its pattern matches.
# A phrase that needs a rewrite (another verb form, article or word order) is
# not in this table; content_quality.py still lists it for a human to fix.
#
# In a pattern, a space matches spaces or one line wrap, never a blank line.
# Each entry is (pattern, replacement, label); replacements may use groups.
_NEXT_NOUN = (  # an adjective is swapped only when the word it describes follows
    r"(?= (?!(?:of|in|on|at|for|and|or|but|with|by|to|as|is|are|was|were|that|which|where|when)\b)"
    r"[^\W\d_])"
)
_REPLACEMENTS: tuple[tuple[str, str, str], ...] = (
    (r"delve deeper into", "explore", "delve-deeper-into"),
    (r"delve into", "explore", "delve-into"),
    (r"in the ever-evolving landscape of", "in", "ever-evolving-landscape"),
    (r"in the ever-evolving world of", "in", "ever-evolving-world"),
    (r"an ever-(?:evolving|changing)", "a changing", "ever-evolving"),
    (r"ever-evolving", "changing", "ever-evolving"),
    (r"ever-changing", "changing", "ever-changing"),
    (r"navigating the complexities of", "handling", "navigating-complexities"),
    (r"a rich tapestry of", "a mix of", "rich-tapestry"),
    (r"a testament to", "evidence of", "testament-to"),
    (r"by leveraging", "by using", "by-leveraging"),
    (r"leverage the power of", "use", "leverage-power"),
    (r"leveraging the power of", "using", "leveraging-power"),
    (r"harness the power of", "use", "harness-power"),
    (r"unlock the potential of", "make better use of", "unlock-potential"),
    (r"unlock the full potential of", "make full use of", "unlock-potential"),
    (r"a world of possibilities", "a range of options", "world-possibilities"),
    (r"revolutionize the way(?= (?:we|you|they|people|businesses|companies|teams|your|our|their|the)\b)",
     "change how", "revolutionize-the-way"),
    (r"a game-?changer(?=[.,;:!?]| (?:for|in|because|when)\b|\s*$)", "a big step forward", "game-changer"),
    (r"cutting-?edge" + _NEXT_NOUN, "modern", "cutting-edge"),
    (r"state-of-the-art" + _NEXT_NOUN, "modern", "state-of-the-art"),
    (r"in today['\u2019]?s (?:fast-paced|digital|competitive) (?:world|age|landscape)(?=[.,;:!?]|\s*$)",
     "today", "today-cliche"),
    (r"(let['\u2019]?s) dive into", r"\1 look at", "let-us-dive"),
    (r"(let['\u2019]?s) take a (?:closer|deeper) look at", r"\1 look at", "let-us-take-look"),
)

# "When it comes to a stop" is about something that moves, not an introduction.
# A bare "life" or "light" is a topic only before a word known to follow it, as in
# "life insurance"; "comes to light that ..." stays as it is.
_TOPIC_AFTER = (
    r"(?:users?|customers?|products?|results?|insurance|sciences?|expectancy|coaching|cycles?|bulbs?"
    r"|fixtures?|sources?|pollution|therapy|switch(?:es)?|days?|areas?|APIs?|rates?)"
)
_NOT_AN_ARRIVAL = (
    r"(?! (?:(?:an?|the) (?:[^\W\d_]+ ){0,2}(?:stop|standstill|end|close|conclusion|rest|boil|simmer)\b"
    r"|(?:end|rest|life|light|pass|fruition)\b(?! " + _TOPIC_AFTER + r"\b)))"
)

# Changed only at the start of a sentence, where the phrase is an introduction.
# "This is first and foremost a test" must stay as it is.
_OPENER_REPLACEMENTS: tuple[tuple[str, str, str], ...] = (
    (r"When it comes to" + _NOT_AN_ARRIVAL, "For", "when-it-comes-to"),
    (r"First and foremost,", "First,", "first-and-foremost"),
    (r"Last but not least,", "Finally,", "last-but-not-least"),
)

# Removed at the start of a sentence; the next word then gets the capital.
_OPENER_DELETIONS: tuple[tuple[str, str], ...] = (
    (r"In essence,", "in-essence"),
    (r"In conclusion,", "in-conclusion"),
    (r"In summary,", "in-summary"),
    (r"To summarize,", "to-summarize"),
    (r"To put it simply,", "to-put-simply"),
    (r"In a nutshell,", "in-nutshell"),
    (r"Needless to say,", "needless-to-say"),
    (r"Ultimately,", "ultimately-comma"),
    (r"Moreover,", "moreover-comma"),
    (r"Furthermore,", "furthermore-comma"),
    (r"It['\u2019]?s worth noting that", "worth-noting"),
    (r"It['\u2019]?s important to note that", "important-note"),
)

# Removed after an introduction: "However, it's worth noting that prices vary".
_CLAUSE_DELETIONS = [
    (re.compile(r"(?<=, )it['\u2019]?s worth noting that[^\S\n]+(?=\w)"), "worth-noting"),
    (re.compile(r"(?<=, )it['\u2019]?s important to note that[^\S\n]+(?=\w)"), "important-note"),
]

_GAP = r"(?:[^\S\n]+|[^\S\n]*\n[^\S\n]*)"


def _compile(pattern: str, *, ignore_case: bool = True) -> re.Pattern:
    """Compile a table pattern; it never matches inside a slug or a longer word."""
    body = pattern.replace(" ", _GAP)
    end = r"(?![\w/-])" if body[-1].isalpha() else ""
    return re.compile(rf"(?<![\w/.@#-]){body}{end}", re.IGNORECASE if ignore_case else 0)


_PATTERNS = [(_compile(p), repl, label) for p, repl, label in _REPLACEMENTS]
_OPENERS = [(_compile(p, ignore_case=False), repl, label)
            for p, repl, label in _OPENER_REPLACEMENTS]
# After a removed opener: spaces on the same line, opening markup or quotes,
# then the word that needs the capital. "<" is excluded: an HTML tag there
# hides the word.
_DELETIONS = [
    (re.compile(_compile(p, ignore_case=False).pattern
                + r"[^\S\n]+(?=[^\s<])(?P<open>[*_\"'\u201c\u2018(\[]*)(?P<word>\w*)"), label)
    for p, label in _OPENER_DELETIONS
]

# Text that is not prose: a swap here would break a link or code.
_PROTECTED = re.compile(
    r"^[ ]{0,3}(?P<fence>`{3,}|~{3,}).*?(?:^[ ]{0,3}(?P=fence)|\Z)"  # fenced code
    r"|(?P<tick>`+)(?!`)[^\n]+?(?<!`)(?P=tick)(?!`)"                 # inline code
    r"|\]\([^)\n]*\)"                                              # link target
    r"|(?:https?://|www\.)[^\s<>]+"                                 # bare address
    r"|<(?P<tag>pre|code|script|style)\b[^>]*>.*?</(?P=tag)>"        # HTML code
    r"|<[^<>\n]+>",                                                 # HTML tag
    re.MULTILINE | re.DOTALL | re.IGNORECASE,
)

_DOUBLE_SPACE = re.compile(r"(?<=\S)  +(?=\S)")
_SPACE_BEFORE_STOP = re.compile(r"(?<=\w) (?=[,.](?:\s|$))", re.MULTILINE)

# What may stand between the start of a line, or the end of a sentence, and
# the first word: list, heading and quote markers, table bars, emphasis.
_LINE_START = re.compile(
    r"^\s*(?:(?:[>*+|-]|#{1,6}|\d+[.)]|\[[ xX]\])[^\S\n]+|[*_\"'\u201c\u2018(\[])*$"
)
_SENTENCE_END = re.compile(r"[.!?:\u2026][\"'\u201d\u2019)\]*_]*\s+[*_\"'\u201c\u2018(\[]*$")


# Invisible / format characters deleted outright. They render as
# nothing, break regex word boundaries, inflate diffs, and are the
# codepoints used to fingerprint or smuggle hidden text in AI output.
_INVISIBLE_DELETE = {
    "\u00ad": "soft-hyphen",
    "\u180e": "mongolian-vowel-separator",
    "\u200b": "zero-width-space",
    "\u200e": "left-to-right-mark",
    "\u200f": "right-to-left-mark",
    "\u202a": "lre-embedding",
    "\u202b": "rle-embedding",
    "\u202c": "pop-directional",
    "\u202d": "lro-override",
    "\u202e": "rlo-override",
    "\u2060": "word-joiner",
    "\u2061": "function-application",
    "\u2062": "invisible-times",
    "\u2063": "invisible-separator",
    "\u2064": "invisible-plus",
    "\u2066": "lri-isolate",
    "\u2067": "rli-isolate",
    "\u2068": "fsi-isolate",
    "\u2069": "pop-isolate",
    "\u3164": "hangul-filler",
    "\ufeff": "zero-width-no-break-space",
    "\uffa0": "halfwidth-hangul-filler",
}

# Exotic whitespace normalised to a plain equivalent instead of deleted.
_INVISIBLE_SPACE = {
    "\u00a0": ("space", " "),   # no-break space
    "\u2000": ("space", " "),   # en quad
    "\u2001": ("space", " "),   # em quad
    "\u2002": ("space", " "),   # en space
    "\u2003": ("space", " "),   # em space
    "\u2004": ("space", " "),   # three-per-em space
    "\u2005": ("space", " "),   # four-per-em space
    "\u2006": ("space", " "),   # six-per-em space
    "\u2007": ("space", " "),   # figure space
    "\u2008": ("space", " "),   # punctuation space
    "\u2009": ("space", " "),   # thin space
    "\u200a": ("space", " "),   # hair space
    "\u202f": ("space", " "),   # narrow no-break space
    "\u205f": ("space", " "),   # medium mathematical space
    "\u2028": ("newline", "\n"),    # line separator
    "\u2029": ("newline", "\n\n"),  # paragraph separator
}

# Legitimate inside emoji sequences (family/warning/keycap emoji);
# stripped only when nothing emoji-like sits next to them.
_EMOJI_GLUE = {
    "\u200c": "zero-width-non-joiner",
    "\u200d": "zero-width-joiner",
    "\ufe0e": "variation-selector-15",
    "\ufe0f": "variation-selector-16",
}


def _is_emoji_like(ch: str) -> bool:
    """True when ``ch`` is itself an emoji-ish symbol, not just a high codepoint.

    Uses the Unicode general category (``So``, "symbol, other") plus the two
    ranges that hold the bulk of pictographic and emoji-adjacent symbol
    characters, instead of a blanket ``codepoint >= U+2100`` test, which also
    matches CJK ideographs, Hangul, and letters in many other scripts.
    """
    if not ch:
        return False
    if unicodedata.category(ch) == "So":
        return True
    cp = ord(ch)
    return (0x1F000 <= cp <= 0x1FAFF) or (0x2600 <= cp <= 0x27BF)


def _is_letter(ch: str) -> bool:
    """True when ``ch`` is a Unicode letter (any script)."""
    return bool(ch) and unicodedata.category(ch).startswith("L")


def _emoji_adjacent(prev: str, nxt: str) -> bool:
    """True when either neighbour is plausibly part of an emoji sequence."""
    for ch in (prev, nxt):
        if ch and (_is_emoji_like(ch) or ch == "\u20e3"):
            return True
    return False


def strip_invisible(text: str) -> tuple[str, dict]:
    """Remove invisible watermark characters; return (cleaned, counts)."""
    removed: dict[str, int] = {}
    out: list[str] = []
    for i, ch in enumerate(text):
        if ch in _INVISIBLE_DELETE:
            label = _INVISIBLE_DELETE[ch]
        elif ch in _INVISIBLE_SPACE:
            label, replacement = _INVISIBLE_SPACE[ch]
            out.append(replacement)
        elif ch in _EMOJI_GLUE:
            prev = text[i - 1] if i else ""
            nxt = text[i + 1] if i + 1 < len(text) else ""
            # ZWNJ/ZWJ are orthographic in Arabic, Persian, Urdu, Devanagari,
            # Bengali, Tamil, and other scripts that use joining or conjunct
            # forms: never delete them next to a letter in any script.
            if ch in ("\u200c", "\u200d") and (_is_letter(prev) or _is_letter(nxt)):
                out.append(ch)
                continue
            if _emoji_adjacent(prev, nxt):
                out.append(ch)
                continue
            label = _EMOJI_GLUE[ch]
        elif 0xE0000 <= ord(ch) <= 0xE007F:
            label = "unicode-tag-character"
        else:
            out.append(ch)
            continue
        removed[label] = removed.get(label, 0) + 1
    return "".join(out), removed


def _preserve_case(match_text: str, replacement: str) -> str:
    """If the original starts uppercase, capitalise the replacement."""
    if not replacement:
        return ""
    if match_text and match_text[0].isupper() and not replacement[0].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement


def _at_sentence_start(text: str, position: int) -> bool:
    """True when a capitalised phrase at ``position`` opens a sentence."""
    # 200 characters hold any marker, and keep one huge line from being rescanned.
    before = text[max(0, position - 200):position]
    line = before.rsplit("\n", 1)[-1]
    whole_line = "\n" in before or position <= 200
    return bool((whole_line and _LINE_START.match(line)) or _SENTENCE_END.search(line))


def _in_plain_line(text: str, position: int) -> bool:
    """False inside an indented line (code) or a table row."""
    start = text.rfind("\n", 0, position) + 1
    return not re.match(r" {4}|\t|\s*\|", text[start:start + 200])


def _capitalise_next(match: re.Match) -> str:
    """Return the opening markup and first word left after a removed opener."""
    word = match["word"]
    following = match.string[match.end():match.end() + 3]
    # iPhone, snake_case, example.com and https:// keep their spelling.
    is_name = (
        any(ch.isupper() for ch in word)
        or "_" in word
        or bool(re.match(r"\.\w|://", following))
    )
    if word and not is_name:
        word = word[0].upper() + word[1:]
    return match["open"] + word


_HTML_PAGE = re.compile(r"<(?:!doctype|html|head|body)\b", re.IGNORECASE)
# Front matter, and HTML whose content is not prose.
_NOT_MARKUP = re.compile(
    r"\A---[ \t]*\n.*?^---[ \t]*$|<!--.*?(?:-->|\Z)|<(?P<tag>pre|code|script|style)\b[^>]*>.*?</(?P=tag)>",
    re.MULTILINE | re.DOTALL | re.IGNORECASE,
)
# A block that opens with text instead of a tag, or a heading, list, quote or fence.
_MARKDOWN_BLOCK = re.compile(
    r"(?:\A|\n[ \t]*\n|^ {0,3}<(\w+)\b[^\n]*</\1>[ \t]*\n) {0,3}[^\s<]"
    # Closed element, blank line, indented text: Markdown reads that as code.
    r"|^ {0,3}<(\w+)\b[^\n]*</\2>[ \t]*\n(?:[ \t]*\n)+(?: {4}| {0,3}\t)[ \t]*[^\s<]"
    r"|^ {0,3}(?:#{1,6} |[-+*] |[0-9]{1,9}[.)] |>|`{3}|~{3})",
    re.MULTILINE,
)


def _is_html(text):
    """True for an HTML draft, where indentation is layout and never code."""
    text = re.sub(r"\A(?:[ \t]*\n)+", "", _NOT_MARKUP.sub("", text.replace("\r\n", "\n")))
    if _HTML_PAGE.match(text.lstrip()):
        return True
    # A tag, not an address such as <https://example.com>, and not an indented example.
    return re.match(r" {0,3}<[!/]?[A-Za-z][\w-]*[\s/>]", text) is not None and not _MARKDOWN_BLOCK.search(text)


def _indented_code(text):
    """Find code at block boundaries, allowing list markers and continuations."""
    offset = 0
    can_start = True
    list_indents = [0]
    for line in text.splitlines(keepends=True):
        start = offset
        offset += len(line)
        if not line.strip():
            can_start = True
            continue
        expanded = line.expandtabs(4)
        indent = len(expanded) - len(expanded.lstrip(" "))
        while indent < list_indents[-1]:
            list_indents.pop()
        # Indentation is relative to the current list's content column.
        # A marker inside an existing code block is literal code too.
        if can_start and indent >= list_indents[-1] + 4:
            yield start, offset
            continue
        marker = re.match(r" *(?:[-+*]|[0-9]{1,9}[.)]) +", expanded)
        if marker:
            list_indents.append(marker.end())
        # Indented code cannot interrupt a paragraph. Headings and closing
        # fences can be followed by code without a blank line.
        can_start = bool(re.match(r" *(?:#{1,6}(?: |$)|(?:~{3,}|`{3,}) *$)", expanded.rstrip("\r\n")))


def _swap(text: str, pattern: re.Pattern, build, accept=None) -> str:
    """Apply one pattern to the prose in ``text``, skipping code and links."""
    if not pattern.search(text):
        return text
    protected = [m.span() for m in _PROTECTED.finditer(text)]
    if re.search(r"^ *(?:\t| {4})", text, re.MULTILINE) and not _is_html(text):
        protected.extend(_indented_code(text))
        protected.sort()
        # Inline markup can sit inside a code line. Keep its whole extent.
        end = 0
        for i, (low, high) in enumerate(protected):
            end = max(end, high)
            protected[i] = (low, end)
    starts = [low for low, _high in protected]

    def _replace(match):
        start, end = match.span()
        # The last span starting before this match ends has the furthest end.
        i = bisect_left(starts, end) - 1
        if i >= 0 and protected[i][1] > start:
            return match.group(0)
        if accept is not None and not accept(text, start):
            return match.group(0)
        return build(match)

    return pattern.sub(_replace, text)


def _tidy_spacing(text: str) -> str:
    """Collapse double spaces and drop a space before a comma or full stop.

    Only runs between two non-space characters are touched, so Markdown
    indentation and trailing hard line breaks survive. Other punctuation is
    left alone: French puts a space before ``: ; ! ?``. A comma or full stop
    must be followed by a space, so ``.NET`` keeps its space. Indented lines (code) and
    table rows are skipped.
    """
    text = _swap(text, _DOUBLE_SPACE, lambda _m: " ", _in_plain_line)
    return _swap(text, _SPACE_BEFORE_STOP, lambda _m: "", _in_plain_line)


def humanize(text: str) -> dict:
    """Apply every replacement; return the cleaned text plus a change log."""
    changes: list[dict] = []
    # Strip invisible characters first: zero-width codepoints inside
    # words would otherwise defeat the word boundaries below.
    cleaned, invisible_removed = strip_invisible(text)

    def _log(label: str, original: str, new: str) -> None:
        changes.append({"label": label, "from": original, "to": new})

    swaps = [(*row, None) for row in _PATTERNS] + [(*row, _at_sentence_start) for row in _OPENERS]
    for pattern, replacement, label, accept in swaps:
        def _build(match, replacement=replacement, label=label):
            new = _preserve_case(match.group(0), match.expand(replacement))
            _log(label, match.group(0), new)
            return new
        cleaned = _swap(cleaned, pattern, _build, accept)

    for pattern, label in _CLAUSE_DELETIONS:
        def _drop(match, label=label):
            _log(label, match.group(0), "")
            return ""
        cleaned = _swap(cleaned, pattern, _drop)

    for pattern, label in _DELETIONS:
        def _drop_opener(match, label=label):
            _log(label, match.group(0)[:match.start("open") - match.start()], "")
            return _capitalise_next(match)
        cleaned = _swap(cleaned, pattern, _drop_opener, _at_sentence_start)

    return {
        "cleaned": _tidy_spacing(cleaned),
        "changes": changes,
        "change_count": len(changes),
        "invisible_removed": invisible_removed,
        "invisible_count": sum(invisible_removed.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="AI-pattern remover for drafts.")
    parser.add_argument(
        "source",
        nargs="?",
        help="Path to a text/markdown file, or '-' for stdin (default '-').",
        default="-",
    )
    parser.add_argument("--output", "-o",
                        help="Write cleaned text to this .md, .txt or .html file in the working or temporary folder.")
    output_file.add_overwrite_argument(parser)
    parser.add_argument("--json", action="store_true",
                        help="Emit JSON with cleaned text + change log.")
    args = parser.parse_args()
    output = output_file.target_or_error(parser, args.output, output_file.TEXT, args.overwrite)

    if args.source == "-":
        text = sys.stdin.read()
    else:
        text = Path(args.source).read_text(encoding="utf-8", errors="replace")

    result = humanize(text)

    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0

    if output:
        output_file.write_text(output, result["cleaned"], args.overwrite)
        print(
            f"Wrote {args.output} ({result['change_count']} replacements)",
            file=sys.stderr,
        )
    else:
        sys.stdout.write(result["cleaned"])

    if result["invisible_count"]:
        print(
            f"\n--- {result['invisible_count']} invisible characters removed ---",
            file=sys.stderr,
        )
        for label, count in sorted(result["invisible_removed"].items()):
            print(f"  {label}: {count}", file=sys.stderr)

    if result["change_count"]:
        print(f"\n--- {result['change_count']} replacements ---", file=sys.stderr)
        seen: set[str] = set()
        for change in result["changes"]:
            key = change["label"]
            if key in seen:
                continue
            seen.add(key)
            print(f"  {change['from']!r} -> {change['to']!r}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
