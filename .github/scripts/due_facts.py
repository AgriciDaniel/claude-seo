#!/usr/bin/env python3
"""List the facts in data/facts.json whose re-check date has come.

Usage: python3 -I .github/scripts/due_facts.py [--today YYYY-MM-DD] [--soon DAYS]

Exit 0: nothing is due. Exit 1: at least one fact is due. Exit 2: the file is
missing, empty or broken, so nothing was checked. Uses no network: a person
opens the source, corrects the files, then sets `checked` and `recheck`.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
from datetime import date, timedelta

FACTS = pathlib.Path(__file__).resolve().parents[2] / "data" / "facts.json"


def show(fact: dict) -> None:
    print(f"- {fact['recheck']}  {fact['id']}: {fact['fact']}")
    print(f"    files:   {', '.join(fact['files'])}")
    print(f"    sources: {' '.join(fact['sources'])}")
    if fact.get("note"):
        print(f"    note:    {fact['note']}")


def main(argv: list[str] | None = None, path: pathlib.Path = FACTS) -> int:
    parser = argparse.ArgumentParser(description="List facts that are due for a re-check.")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today())
    parser.add_argument("--soon", type=int, default=14,
                        help="also list facts due within this many days (default 14)")
    args = parser.parse_args(argv)
    try:
        facts = json.loads(path.read_text(encoding="utf-8"))["facts"]
        rows = sorted((date.fromisoformat(fact["recheck"]), fact["id"], fact) for fact in facts)
        if not rows:
            raise ValueError("the list is empty")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"facts file not usable, nothing was checked: {exc}")
        return 2
    due = [fact for day, _, fact in rows if day <= args.today]
    soon = [fact for day, _, fact in rows
            if args.today < day <= args.today + timedelta(days=args.soon)]
    print(f"{len(rows)} facts, {len(due)} due on {args.today}, {len(soon)} due in the next {args.soon} days")
    if due:
        print("\nDue now:")
        for fact in due:
            show(fact)
    if soon:
        print("\nDue soon:")
        for fact in soon:
            show(fact)
    return 1 if due else 0


if __name__ == "__main__":
    sys.exit(main())
