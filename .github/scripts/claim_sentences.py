#!/usr/bin/env python3
"""Compare the sentences that quote Google or speak of rankings with data/claims.json.

Usage: python3 -I .github/scripts/claim_sentences.py [--count] [--online]

Exit 0: every such sentence in skills/, agents/ and extensions/ stands in the list
word for word, and every quote of Google stands in data/facts.json under "quotes"
with its page and the day it was read. Exit 1: something differs. Open the source
before you change a list: this script never writes one.

Without --online it cannot know whether the page really says it: whoever changes the
text, data/claims.json and data/facts.json together passes. --online opens each page
and looks for the words. It only reads public pages and sends nothing. Exit 1: words
are not on their page. Exit 2: a page did not open, so its quotes were not checked.
"""

from __future__ import annotations

import argparse
import html
import json
import pathlib
import re
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parents[2]
FOLDERS = ("skills", "agents", "extensions")

RANKING = re.compile(r"\b(?:out)?rank(?:s|ed|ing|ings)?\b", re.IGNORECASE)
GOOGLE = re.compile(r"google|mueller|illyes|\braters?\b|\bQRG\b|guidelines", re.IGNORECASE)
# "Google says" and the like, right before a quotation mark.
SAYS = re.compile(r"(?:google|mueller|illyes|\braters?|guidelines)\b[^\"\u201c]*\b(?:says|said|states|stated|calls|called|asks|asked"
                  r"|confirms|confirmed|writes|wrote|recommends|recommended|announced)(?:\s+that)?\W*[\"\u201c]", re.IGNORECASE)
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


def quotations(sentence: str) -> list[str]:
    """What stands between quotation marks, two words or more, also when a mark is in the next sentence."""
    masked = CODE.sub(lambda m: "`" * len(m.group(0)), sentence)
    marks = [m.start() for m in re.finditer(r'["\u201c\u201d]', masked)]
    if len(marks) % 2:
        first = marks[0]
        closes = masked[first] == "\u201d" or (masked[first] == '"' and first and not re.match(r"[\s(*_\[]", masked[first - 1]))
        marks = [-1, *marks] if closes else [*marks, len(sentence)]
    found = [sentence[a + 1:b].strip() for a, b in zip(marks[::2], marks[1::2])]
    return [words for words in found if len(words.split()) > 1]


def plain(words: str) -> str:
    """Words to compare: no bold or code marks, no [added letters], one kind of quotation mark."""
    words = re.sub(r"\[[^\]]*\]|[*`]", "", words)
    words = re.sub("[\u2018\u2019]", "'", re.sub("[\u201c\u201d]", '"', words))
    return " ".join(words.split()).lower().strip(" .,")


def unsourced(listed: dict[str, list[dict]], facts: list[dict]) -> list[str]:
    """One line per quotation that has no page and no day, or that nobody is named for."""
    rows = {row["id"]: row for row in facts}
    problems = []
    for rel, claims_of_file in listed.items():
        for claim in claims_of_file:
            quotes = [plain(words) for words in quotations(claim["text"])]
            whose = claim.get("words", "")
            if claim["kind"] != "google":
                if quotes and (not whose.strip() or GOOGLE.search(whose) or SAYS.search(claim["text"])):
                    problems.append(f"{rel}: say in \"words\" whose words these are; Google's need kind google: {claim['text']}")
                continue
            row = rows.get(claim.get("fact"))
            if not row or rel not in row["files"] or not row.get("checked"):
                problems.append(f"{rel}: no row in data/facts.json with this file, a page and a day: {claim['text']}")
                continue
            known = {plain(words) for url, said in row.get("quotes", {}).items() if url in row["sources"] for words in said}
            known |= {plain(words) for words in claim.get("ours", [])}
            problems += [f"{rel}: not under \"quotes\" of {row['id']} in data/facts.json: {words}"
                         for words in quotes if words not in known]
            if not quotes or not row.get("quotes"):
                problems.append(f"{rel}: kind google needs a quotation from its page: {claim['text']}")
    return problems


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)", "Accept-Language": "en"})
    with urllib.request.urlopen(request, timeout=60) as answer:
        return answer.read(60_000_000)


def _page_text(data: bytes) -> str:
    if data.startswith(b"%PDF"):
        data = subprocess.run(["pdftotext", "-enc", "UTF-8", "-", "-"], input=data, capture_output=True,
                              timeout=120, check=True).stdout
        # The rater guidelines have zero-width spaces where a line ends.
        return plain(data.decode("utf-8", "replace").replace("\u200b", " "))
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", data.decode("utf-8", "replace"))
    return plain(html.unescape(re.sub(r"<[^>]+>", "", text)))


def online(facts: list[dict], fetch=_fetch) -> int:
    """Open every page that a quote names and look for the words."""
    wanted: dict[str, list[tuple[str, str]]] = {}
    for row in facts:
        for url, quotes in row.get("quotes", {}).items():
            wanted.setdefault(url, []).extend((row["id"], words) for words in quotes)

    def look(url: str) -> str | Exception:
        try:
            return _page_text(fetch(url))
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            return exc

    with ThreadPoolExecutor(4) as pool:
        pages = dict(zip(wanted, pool.map(look, wanted)))
    missing = closed = 0
    for url, quotes in wanted.items():
        page = pages[url]
        if isinstance(page, Exception):
            closed += len(quotes)
            print(f"NOT OPENED, {len(quotes)} quotes not checked: {url} ({', '.join(sorted({i for i, _ in quotes}))}): {page}")
            continue
        for name, words in quotes:
            if plain(words) not in page:
                missing += 1
                print(f"NOT ON THE PAGE: {name}: {words}\n    {url}")
    total = sum(map(len, wanted.values()))
    print(f"{total - missing - closed} of {total} quotes found on {len(wanted)} pages, "
          f"{missing} not on their page, {closed} not checked")
    return 1 if missing else 2 if closed else 0


def main(argv: list[str] | None = None, root: pathlib.Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description="Compare quotes and ranking sentences with data/claims.json.")
    parser.add_argument("--count", action="store_true", help="also print how many sentences are in the list per file")
    parser.add_argument("--online", action="store_true", help="open the pages and look for every quote of Google")
    args = parser.parse_args(argv)
    texts = files(root)
    listed = json.loads((root / "data" / "claims.json").read_text(encoding="utf-8"))["files"]
    facts = json.loads((root / "data" / "facts.json").read_text(encoding="utf-8"))["facts"]
    if args.count:
        for rel, rows in listed.items():
            print(f"{len(rows):4} {rel}")
        print(f"{sum(map(len, listed.values()))} of {sum(len(sentences(t)) for t in texts.values())} "
              f"sentences are in the list, in {len(listed)} of {len(texts)} files")
    problems = compare(texts, listed) + unsourced(listed, facts)
    print("\n".join(problems) or "every sentence matches")
    if args.online:
        found = online(facts)
        return 1 if problems else found
    if not problems:
        print("The pages were not opened. --online looks for each quote on its page.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
