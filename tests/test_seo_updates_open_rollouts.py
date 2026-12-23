"""An announced or running Google update must never look settled.

The ledger said "not yet rolling out" about the December 2026 core update until
three weeks after its release, and seo_updates.py called itself fresh.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import seo_updates  # noqa: E402


def _entry(day, name, kind="core", **extra):
    return {"date": day, "name": name, "kind": kind, "source": "https://status.search.google.com/x",
            "notes": "n", **extra}


def _ledger(*updates):
    return {"source_of_truth": "https://status.search.google.com/", "last_verified": "2026-12-22",
            "updates": list(updates)}


def _run(monkeypatch, capsys, ledger, *argv):
    monkeypatch.setattr(seo_updates, "_load", lambda: ledger)
    monkeypatch.setattr(sys, "argv", ["seo_updates.py", *argv])
    assert seo_updates.main() == 0
    return capsys.readouterr()


def test_open_update_warns_on_the_day_of_the_check():
    ledger = _ledger(_entry("2026-12-16", "January update"), _entry("2026-11-10", "Done", completed="2026-11-24"))
    state = seo_updates.ledger_state(ledger, today=date(2026, 12, 22))
    assert state["age_days"] == 0 and state["stale"] is True
    assert state["open_updates"] == ["January update"]
    assert "January update" in state["warning"] and "Check https://status.search.google.com/ for the current state" in state["warning"]


def test_a_settled_new_ledger_is_not_stale():
    ledger = _ledger(_entry("2026-11-10", "Done", completed="2026-11-24"), _entry("2026-12-16", "Doc", "documentation"),
                     _entry("2025-03-13", "Old entry without a completion date"))
    state = seo_updates.ledger_state(ledger, today=date(2026, 12, 23))
    assert state == {"age_days": 1, "stale": False, "warning": None, "open_updates": []}


def test_age_limit_is_two_weeks():
    assert seo_updates.freshness("2026-12-01", today=date(2026, 12, 15))["stale"] is False
    assert seo_updates.freshness("2026-12-01", today=date(2026, 12, 16))["stale"] is True


@pytest.mark.parametrize("args", [[], ["--unverified"], ["--kind", "schema"]])
def test_the_warning_reaches_json_and_text(monkeypatch, capsys, args):
    ledger = _ledger(_entry("2026-12-16", "January update"))
    out = _run(monkeypatch, capsys, ledger, *args, "--json").out
    assert json.loads(out)["freshness"]["open_updates"] == ["January update"]
    assert "January update" in _run(monkeypatch, capsys, ledger, *args).err


def test_since_keeps_an_update_that_was_still_running(monkeypatch, capsys):
    """Announced in November, rolled out in December: a December window must show it."""
    ledger = _ledger(_entry("2026-11-10", "Over", completed="2026-11-24"),
                     _entry("2026-11-24", "Running", completed="2026-12-18"), _entry("2026-12-16", "Open"))
    names = lambda *a: [u["name"] for u in json.loads(_run(monkeypatch, capsys, ledger, *a, "--json").out)["updates"]]  # noqa: E731
    assert names("--since", "2026-12") == ["Open", "Running"]
    assert names("--since", "2027-01") == ["Open"]


def test_real_ledger_records_when_each_rollout_ended():
    updates = {u["name"]: u for u in seo_updates._load()["updates"]}
    december = updates["December 2026 core update"]
    assert december["completed"] == "2026-12-18" and "released 2026-12-02" in december["notes"]
    assert updates["December 2026 spam update"]["completed"] == "2026-12-09"
    for name, update in updates.items():
        if "completed" in update:
            assert update["kind"] in seo_updates.ROLLOUT_KINDS and update["completed"] >= update["date"], name
        elif re.search(r"(?i)pre-?announced", name):
            assert seo_updates._is_open(update), name


def test_local_reference_points_to_the_ledger_and_keeps_no_copy():
    text = (ROOT / "skills/seo/references/local-seo-signals.md").read_text(encoding="utf-8")
    section = text.split("## Algorithm Updates Affecting Local")[1].split("\n## ")[0]
    assert "run seo_updates.py" in section and "--limit 0" in section
    assert "| Update |" not in section


def test_since_finds_an_old_update_that_ended_inside_the_window(monkeypatch, capsys):
    """The August 2025 spam update ran until 22 September, so a September window has it."""
    out = _run(monkeypatch, capsys, seo_updates._load(), "--since", "2025-09", "--kind", "spam", "--limit", "0", "--json")
    found = {u["name"]: u for u in json.loads(out.out)["updates"]}
    assert found["August 2025 Spam Update"]["completed"] == "2025-09-22"
    # Ended on 2024-12-26, as its own note says.
    assert "December 2024 Spam Update" not in found


def test_since_keeps_an_old_update_without_an_end_date_and_says_so(monkeypatch, capsys):
    ledger = _ledger(_entry("2025-06-30", "No end date"), _entry("2025-08-26", "Ended", completed="2025-09-22"),
                     _entry("2025-06-30", "Doc", "documentation"))
    found = json.loads(_run(monkeypatch, capsys, ledger, "--since", "2025-09", "--json").out)["updates"]
    assert [(u["name"], u.get("end_date_unknown")) for u in found] == [("Ended", None), ("No end date", True)]
    assert "end date unknown" in _run(monkeypatch, capsys, ledger, "--since", "2025-09").out
    # Every rollout from before this day was over by then, so newer windows stay free of it.
    found = json.loads(_run(monkeypatch, capsys, ledger, "--since", "2025-12", "--json").out)["updates"]
    assert found == []


def test_an_open_update_is_not_called_unknown(monkeypatch, capsys):
    ledger = _ledger(_entry("2026-12-16", "January update"))
    found = json.loads(_run(monkeypatch, capsys, ledger, "--since", "2025-09", "--json").out)["updates"]
    assert len(found) == 1 and "end_date_unknown" not in found[0]


def test_every_end_date_named_in_a_note_is_recorded():
    for update in seo_updates._load()["updates"]:
        if update["kind"] in seo_updates.ROLLOUT_KINDS and re.search(r"completed \w+ \d+, \d{4}", update["notes"]):
            assert update.get("completed"), update["name"]
