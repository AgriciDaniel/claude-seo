#!/usr/bin/env python3
"""
Primary-source Google updates query tool.

Reads ``data/google-updates.json`` and surfaces filtered views of the
confirmed Google ranking / spam / QRG / product / schema updates
since March 2024. Every entry cites a Google-owned URL.

The companion file lists *unverified* third-party claims separately. Those
entries are explicitly NOT used to drive recommendations until they are
confirmed against ``status.search.google.com``.

Usage::

    python scripts/seo_updates.py                  # latest 10
    python scripts/seo_updates.py --since 2025-06  # ISO yyyy or yyyy-mm filter
    python scripts/seo_updates.py --kind core
    python scripts/seo_updates.py --since 2025 --limit 0   # every match, no cap
    python scripts/seo_updates.py --json
    python scripts/seo_updates.py --unverified     # show 3rd-party claims awaiting check

Only ``--limit`` entries (default 10, newest first) are shown. JSON output
carries ``total_matching`` and ``truncated`` so a caller can tell a short list
from a cut one; text output prints a note when entries were left out. Pass
``--limit 0`` whenever the full list matters, for example when checking a
date window for a core update.

JSON output carries ``freshness``: age in days, ``open_updates`` and ``stale``.
``stale`` is true when the ledger is older than 14 days, or when it holds an
update that is announced or still rolling out, whatever its age: the state of
such an update can change any day. Text output prints the warning to stderr.

``--since`` also returns an update that began earlier but was still open or
rolling out on that date. A core, spam or Discover update from before December
2025 may have no recorded end date. It is then kept too, for a date before
December 2025, and marked ``end_date_unknown``: it may have ended earlier.

``date`` is the day of the announcement. When the rollout began on another day,
``released`` has it. ``shares_weeks_with`` names every other rollout that ran
during an update or in the 7 days before or after it, because those weeks are the
ones Google says to compare. ``first_full_week_ends`` is the first day on which a
full week of data after the end exists.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Iterable

_DATA_FILE = Path(__file__).resolve().parents[1] / "data" / "google-updates.json"


# Every kind the ledger schema accepts. tests/test_content_quality.py asserts the
# ledger only uses these, and the CLI --kind filter accepts exactly the same set.
KNOWN_KINDS = (
    "core", "spam", "core+spam", "policy", "qrg", "product", "schema", "cwv",
    "discover", "documentation",
)


STALE_AFTER_DAYS = 14
# Kinds that roll out over days. From this date on the ledger records when each
# one finished; an entry without ``completed`` is announced or still running.
ROLLOUT_KINDS = {"core", "spam", "core+spam", "discover"}
COMPLETION_RECORDED_SINCE = "2025-12-01"
_STATUS_URL = "https://status.search.google.com/"


def freshness(last_verified: str | None, today: date | None = None,
              max_age: int = STALE_AFTER_DAYS) -> dict:
    """Return the ledger age and whether it is too old to trust for recent updates."""
    today = today or date.today()
    try:
        verified = date.fromisoformat(str(last_verified))
    except ValueError:
        return {"age_days": None, "stale": True,
                "warning": "last_verified is missing or not an ISO date."}
    age = (today - verified).days
    stale = age > max_age
    warning = (f"Ledger last verified {age} days ago. Updates released since "
               f"{verified.isoformat()} are missing; check {_STATUS_URL} before "
               "attributing recent traffic changes.") if stale else None
    return {"age_days": age, "stale": stale, "warning": warning}


def _is_open(update: dict) -> bool:
    """True for an update that is announced or rolling out, as far as the ledger knows."""
    return (update.get("kind") in ROLLOUT_KINDS and not update.get("completed")
            and update["date"] >= COMPLETION_RECORDED_SINCE)


def _end_unknown(update: dict) -> bool:
    """True for a finished rollout whose end date the ledger does not have."""
    return (update.get("kind") in ROLLOUT_KINDS and not update.get("completed")
            and not _is_open(update))


def _window(update: dict) -> tuple[date, date] | None:
    """First and last day of a rollout, or None when either is not known.

    ``released`` null means announced only. A running update has no last day yet.
    """
    if update.get("kind") not in ROLLOUT_KINDS or _end_unknown(update):
        return None
    start = update.get("released", update["date"])
    if start is None:
        return None
    end = update.get("completed")
    return date.fromisoformat(start), date.fromisoformat(end) if end else date.max


def with_weeks(update: dict, ledger: list[dict]) -> dict:
    """Add the rollouts that touch the weeks needed to judge this one, and the first clean date."""
    window = _window(update)
    if window is None:
        return update
    week = timedelta(days=7)
    first = window[0] - week
    last = window[1] if window[1] == date.max else window[1] + week
    shared = [other["name"] for other in ledger
              if other is not update and (span := _window(other)) and span[0] <= last and span[1] >= first]
    extra: dict = {"shares_weeks_with": shared} if shared else {}
    if window[1] != date.max:
        extra["first_full_week_ends"] = last.isoformat()
    return {**update, **extra}


def ledger_state(data: dict, today: date | None = None) -> dict:
    """Return ``freshness`` plus a warning for every open update, whatever the age."""
    state = freshness(data.get("last_verified"), today)
    names = [u["name"] for u in data.get("updates", []) if _is_open(u)]
    state["open_updates"] = names
    if names:
        state["stale"] = True
        note = (f"Not finished when the ledger was last verified ({data.get('last_verified')}): "
                f"{', '.join(names)}. Check {_STATUS_URL} for the current state before "
                "attributing traffic changes.")
        state["warning"] = f"{state['warning']} {note}" if state["warning"] else note
    return state


def _load() -> dict:
    with _DATA_FILE.open(encoding="utf-8") as fh:
        return json.load(fh)


def _parse_since(since: str) -> date:
    """Parse a ``--since`` value into a date.

    Accepts ``yyyy``, ``yyyy-mm`` and ``yyyy-mm-dd``; the month and day may be
    given without a leading zero (``2025-9`` means September 2025). Any other
    shape, or an out-of-range month/day, raises ``ValueError`` with a message
    the CLI turns into a clean error instead of a traceback.
    """
    parts = since.split("-")
    try:
        if len(parts) == 1:
            return date(int(parts[0]), 1, 1)
        if len(parts) == 2:
            return date(int(parts[0]), int(parts[1]), 1)
        if len(parts) == 3:
            return date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        pass
    raise ValueError(
        f"invalid --since value: {since!r} (expected yyyy, yyyy-mm, or yyyy-mm-dd)"
    )


def _filter(
    updates: Iterable[dict],
    *,
    since: str | None = None,
    kinds: set[str] | None = None,
) -> list[dict]:
    out = list(updates)
    if since:
        since_date = _parse_since(since)
        # An update announced in November can roll out in December: keep it when it
        # was still running, or is still open, on the asked date. Without an end date
        # nobody can tell, so keep it; all of those were over when recording began.
        old_window = since_date < date.fromisoformat(COMPLETION_RECORDED_SINCE)
        out = [u for u in out if _is_open(u) or (old_window and _end_unknown(u))
               or date.fromisoformat(u.get("completed") or u["date"]) >= since_date]
    if kinds:
        # A combined "core+spam" rollout is both a core and a spam update, so
        # asking for either one must include it (e.g. March 2024).
        wanted = set(kinds)
        if wanted & {"core", "spam"}:
            wanted.add("core+spam")
        out = [u for u in out if u.get("kind") in wanted]
    out.sort(key=lambda u: u["date"], reverse=True)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Query the primary-source Google updates changelog."
    )
    parser.add_argument(
        "--since",
        help="ISO date (yyyy, yyyy-mm, or yyyy-mm-dd) to filter from. Updates still "
             "rolling out or open on that date are included, and before December 2025 "
             "also those whose end date is unknown.",
    )
    parser.add_argument(
        "--kind",
        action="append",
        choices=KNOWN_KINDS,
        help="Filter to one or more kinds (repeatable).",
    )
    parser.add_argument(
        "--limit", type=int, default=10,
        help="Maximum number of entries to show (default 10); 0 shows every match.",
    )
    parser.add_argument(
        "--unverified",
        action="store_true",
        help="Show only the unverified third-party claims awaiting "
             "confirmation against status.search.google.com.",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.limit < 0:
        parser.error("--limit must be 0 (no limit) or a positive number")

    data = _load()
    fresh = ledger_state(data)
    if fresh["stale"] and not args.json:
        print(f"WARNING: {fresh['warning']}", file=sys.stderr)

    if args.unverified:
        result = {
            "last_verified": data.get("last_verified"),
            "freshness": fresh,
            "source_of_truth": data.get("source_of_truth"),
            "unverified": data.get("unverified", []),
        }
        if args.json:
            json.dump(result, sys.stdout, indent=2)
            sys.stdout.write("\n")
        else:
            print(f"Source of truth: {result['source_of_truth']}")
            print(f"Last verified:   {result['last_verified']}")
            print()
            if not result["unverified"]:
                print("(no unverified third-party claims tracked)")
            for entry in result["unverified"]:
                print(f"  {entry['date']}: {entry['claim']}")
                print(f"    status: {entry['status']}")
                for s in entry.get("third_party_sources", []):
                    print(f"    third-party: {s}")
                print(f"    primary-check: {entry['primary_source_check']}")
                print()
        return 0

    kinds = set(args.kind) if args.kind else None
    try:
        matching = _filter(data["updates"], since=args.since, kinds=kinds)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    # Keep the full match count: a silently cut list reads as "no such update".
    filtered = matching[: args.limit] if args.limit else matching
    truncated = len(filtered) < len(matching)
    filtered = [{**u, "end_date_unknown": True} if _end_unknown(u) else with_weeks(u, data["updates"])
                for u in filtered]

    if args.json:
        json.dump(
            {
                "source_of_truth": data["source_of_truth"],
                "last_verified": data["last_verified"],
                "freshness": fresh,
                "filter": {"since": args.since, "kinds": list(kinds or [])},
                "count": len(filtered),
                "total_matching": len(matching),
                "truncated": truncated,
                "updates": filtered,
            },
            sys.stdout,
            indent=2,
        )
        sys.stdout.write("\n")
        return 0

    print(f"Source of truth: {data['source_of_truth']}")
    print(f"Last verified:   {data['last_verified']}")
    print(f"Showing {len(filtered)} updates"
          f"{' since ' + args.since if args.since else ''}"
          f"{' kind=' + '/'.join(kinds) if kinds else ''}")
    if truncated:
        print(f"Note: {len(matching) - len(filtered)} older matching updates not shown "
              f"({len(filtered)} of {len(matching)}); pass --limit 0 to list them all.")
    print()
    for u in filtered:
        print(f"  {u['date']}  [{u['kind']:<10}]  {u['name']}")
        if u.get("released"):
            print(f"      released: {u['released']}")
        if u.get("completed"):
            print(f"      completed: {u['completed']}")
        elif u.get("end_date_unknown"):
            print("      completed: end date unknown, not recorded in this ledger")
        if u.get("shares_weeks_with"):
            print(f"      shares weeks with: {', '.join(u['shares_weeks_with'])}")
        print(f"      source: {u['source']}")
        print(f"      notes:  {u['notes']}")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
