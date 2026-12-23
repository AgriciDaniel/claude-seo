#!/usr/bin/env python3
"""Compare the sentences that quote Google or speak of rankings with data/claims.json.

Usage: python3 -I .github/scripts/claim_sentences.py [--count]

Exit 0: every such sentence in skills/, agents/ and extensions/ stands in the list
word for word. Exit 1: some do not, or the list has words that no file says any
more. Open the source before you change the list: this script never writes it.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
FOLDERS = ("skills", "agents", "extensions")

RANKING = re.compile(r"\b(?:out)?rank(?:s|ed|ing|ings)?\b", re.IGNORECASE)
GOOGLE = re.compile(r"google|mueller|illyes|\braters?\b|\bQRG\b|guidelines", re.IGNORECASE)
# Two words or more between quotation marks.
QUOTE = re.compile(r'"[^"\s]+\s[^"]*"|\u201c[^\u201d\s]+\s[^\u201d]*\u201d')
CODE = re.compile(r"`[^`]*`")
END = re.compile(r"[.!?][\"\u201d)*_\]]*\s+(?=[A-Z\"\u201c*`\[(])")
ABBREVIATION = re.compile(r"(?:\be\.g|\bi\.e|\bvs|\betc|\bNo)\.\s+$")


def _blocks(text: str) -> list[str]:
    """Paragraphs and list items on one line each; table rows, headings and code lines as they are."""
    head = re.match(r"---\n.*?\n---\n", text, re.DOTALL)
    lines = text.split("\n")
    skip = head.group(0).count("\n") if head else 0
    blocks = [line.strip() for line in lines[:skip]]
    open_block: list[str] = []
    fenced = False
    for raw in [*lines[skip:], ""]:
        line = re.sub(r"^(?:>\s*)+", "", raw.strip())
        fence = line.startswith(("```", "~~~"))
        alone = fenced or fence or line.startswith(("|", "#"))
        if alone or not line or re.match(r"(?:[-*+]|\d+[.)])\s", line):
            blocks.append(" ".join(open_block))
            open_block = []
        fenced ^= fence
        if alone:
            blocks.append(line)
        elif line:
            open_block.append(line)
    blocks.append(" ".join(open_block))
    return [" ".join(block.split()) for block in blocks if block.strip()]


def _sentences(block: str) -> list[tuple[int, str]]:
    """(start, sentence) pairs. A table row is one sentence."""
    if block.startswith("|"):
        return [(0, block)]
    cuts = [0, *(m.end() for m in END.finditer(block) if not ABBREVIATION.search(block[:m.end()])), len(block)]
    return [(a, block[a:b].strip()) for a, b in zip(cuts, cuts[1:]) if block[a:b].strip()]


def sentences(text: str) -> list[str]:
    return [sentence for block in _blocks(text) for _, sentence in _sentences(block)]


def claims(text: str) -> list[str]:
    """Sentences with a ranking word, or with a quotation that may be Google's.

    That is any quotation of two words or more in a paragraph that names Google, and any of
    five words or more in a section that does.
    """
    found = []
    blocks = [(block, CODE.sub(lambda m: "`" * len(m.group(0)), block)) for block in _blocks(text)]
    section = -1
    named: dict[int, bool] = {}
    numbers = []
    for block, plain in blocks:
        section += block.startswith(("# ", "## "))
        numbers.append(section)
        named[section] = named.get(section, False) or bool(GOOGLE.search(plain))
    for (block, plain), number in zip(blocks, numbers):
        least = 2 if GOOGLE.search(plain) else 5 if named[number] else 10**6
        quotes = [m.span() for m in QUOTE.finditer(plain) if len(m.group(0).split()) >= least]
        for start, sentence in _sentences(block):
            end = start + len(sentence)
            if RANKING.search(plain[start:end]) or any(a < end and b > start for a, b in quotes):
                found.append(sentence)
    return found


def files(root: pathlib.Path = ROOT) -> dict[str, str]:
    """Path and text of every Markdown file; an exact copy of an earlier one is left out."""
    texts: dict[str, str] = {}
    for folder in FOLDERS:
        for path in sorted((root / folder).rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            if text not in texts.values():
                texts[path.relative_to(root).as_posix()] = text
    return texts


def compare(texts: dict[str, str], listed: dict[str, list[dict]]) -> list[str]:
    """One line per sentence that stands on one side only."""
    problems = []
    for rel in sorted({*texts, *listed}):
        now = set(claims(texts.get(rel, "")))
        said = {row["text"] for row in listed.get(rel, [])}
        problems += [f"{rel} says, not in data/claims.json: {text}" for text in sorted(now - said)]
        problems += [f"{rel} no longer says: {text}" for text in sorted(said - now)]
    return problems


def main(argv: list[str] | None = None, root: pathlib.Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description="Compare quotes and ranking sentences with data/claims.json.")
    parser.add_argument("--count", action="store_true", help="also print how many sentences are in the list per file")
    args = parser.parse_args(argv)
    texts = files(root)
    listed = json.loads((root / "data" / "claims.json").read_text(encoding="utf-8"))["files"]
    if args.count:
        for rel, rows in listed.items():
            print(f"{len(rows):4} {rel}")
        print(f"{sum(map(len, listed.values()))} of {sum(len(sentences(t)) for t in texts.values())} "
              f"sentences are in the list, in {len(listed)} of {len(texts)} files")
    problems = compare(texts, listed)
    print("\n".join(problems) or "every sentence matches")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
