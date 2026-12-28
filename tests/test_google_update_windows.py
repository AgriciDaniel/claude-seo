"""When a Google update really ran, which updates share its weeks, and how to judge one."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import seo_updates  # noqa: E402

GUIDE = "skills/seo/references/google-update-analysis.md"


def _entry(day, name, kind="core", **extra):
    return {"date": day, "name": name, "kind": kind, "source": "https://status.search.google.com/x",
            "notes": "n", **extra}


def _run(monkeypatch, capsys, updates, *argv):
    ledger = {"source_of_truth": "https://status.search.google.com/", "last_verified": "2026-12-23", "updates": updates}
    monkeypatch.setattr(seo_updates, "_load", lambda: ledger)
    monkeypatch.setattr(sys, "argv", ["seo_updates.py", "--limit", "0", *argv])
    assert seo_updates.main() == 0
    return capsys.readouterr().out


def _by_name(monkeypatch, capsys, updates, *argv):
    return {u["name"]: u for u in json.loads(_run(monkeypatch, capsys, updates, *argv, "--json"))["updates"]}


def _flat(path):
    return " ".join((ROOT / path).read_text(encoding="utf-8").split())


def test_the_ledger_has_the_real_start_and_the_hashtag_of_the_december_update():
    """Dashboard, read 2026-12-23: "Released the December 2026 core update on December 2, 2026."

    Its hashtag is in the completion post: https://status.search.google.com/incidents/AXrqxXXdtSjj3672ux7X
    """
    december = {u["name"]: u for u in seo_updates._load()["updates"]}["December 2026 core update"]
    assert december["date"] == "2026-11-24"
    assert december["released"] == "2026-12-02"
    assert december["hashtag"] == "#December2026CoreUpdate"


def test_an_update_inside_another_one_is_named_on_both(monkeypatch, capsys):
    found = _by_name(monkeypatch, capsys, [
        _entry("2026-11-24", "Core", released="2026-12-02", completed="2026-12-18"),
        _entry("2026-12-08", "Spam", "spam", completed="2026-12-09")])
    assert found["Core"]["shares_weeks_with"] == ["Spam"]
    assert found["Spam"]["shares_weeks_with"] == ["Core"]


def test_the_week_before_and_the_week_after_count_too(monkeypatch, capsys):
    """Google compares the week after the end with the week before the start."""
    found = _by_name(monkeypatch, capsys, [
        _entry("2026-03-01", "First", completed="2026-03-10"),
        _entry("2026-03-17", "Seven days after the end", completed="2026-03-20"),
        _entry("2026-05-01", "Alone", completed="2026-05-10"),
        _entry("2026-05-18", "Eight days after the end", completed="2026-05-20")])
    assert found["First"]["shares_weeks_with"] == ["Seven days after the end"]
    assert found["Seven days after the end"]["shares_weeks_with"] == ["First"]
    assert "shares_weeks_with" not in found["Alone"]
    assert "shares_weeks_with" not in found["Eight days after the end"]


def test_the_notice_is_not_the_start(monkeypatch, capsys):
    """The December update was announced on the day the November one ended, but began 8 days later."""
    found = _by_name(monkeypatch, capsys, [
        _entry("2026-11-10", "November", completed="2026-11-24"),
        _entry("2026-11-24", "December", released="2026-12-02", completed="2026-12-18"),
        _entry("2026-12-16", "January", released=None)])
    assert "shares_weeks_with" not in found["November"]
    assert "shares_weeks_with" not in found["December"]
    assert "shares_weeks_with" not in found["January"]


def test_an_old_update_without_a_recorded_end_touches_no_other_weeks(monkeypatch, capsys):
    """Before December 2025 the ledger did not record ends. Such an update is over, not still running."""
    found = _by_name(monkeypatch, capsys, [
        _entry("2024-03-05", "Old, end unknown"), _entry("2025-08-26", "Old spam, end unknown", "spam"),
        _entry("2026-12-02", "December", completed="2026-12-18")])
    assert "shares_weeks_with" not in found["December"]
    assert "shares_weeks_with" not in found["Old, end unknown"]


def test_the_real_ledger_names_only_the_neighbours_of_the_december_update():
    ledger = json.loads((ROOT / "data/google-updates.json").read_text(encoding="utf-8"))["updates"]
    december = next(u for u in ledger if u["name"] == "December 2026 core update")
    assert seo_updates.with_weeks(december, ledger)["shares_weeks_with"] == ["December 2026 spam update"]


def test_a_running_update_shares_the_weeks_until_it_ends(monkeypatch, capsys):
    found = _by_name(monkeypatch, capsys, [
        _entry("2026-12-02", "Done", completed="2026-12-18"), _entry("2026-12-22", "Running", "spam")])
    assert found["Done"]["shares_weeks_with"] == ["Running"]
    assert found["Running"]["shares_weeks_with"] == ["Done"]


def test_the_overlap_is_shown_even_when_the_filter_hides_the_other_update(monkeypatch, capsys):
    updates = [_entry("2026-11-24", "Core", released="2026-12-02", completed="2026-12-18"),
               _entry("2026-12-08", "Spam", "spam", completed="2026-12-09")]
    assert _by_name(monkeypatch, capsys, updates, "--kind", "core")["Core"]["shares_weeks_with"] == ["Spam"]
    text = _run(monkeypatch, capsys, updates, "--kind", "core")
    assert "released: 2026-12-02" in text and "shares weeks with: Spam" in text


def test_the_first_full_week_after_the_end_is_given(monkeypatch, capsys):
    found = _by_name(monkeypatch, capsys, [
        _entry("2026-12-02", "Done", completed="2026-12-18"), _entry("2026-12-16", "Open")])
    assert found["Done"]["first_full_week_ends"] == "2026-12-25"
    assert "first_full_week_ends" not in found["Open"]


@pytest.mark.parametrize("path", ["skills/seo-audit/SKILL.md", "skills/seo-geo/SKILL.md", "skills/seo-content/SKILL.md"])
def test_every_update_section_points_to_the_one_procedure(path):
    text = _flat(path)
    section = text[text.index("## Google Update Correlation"):][:1900]
    assert "google-update-analysis.md" in section
    assert "a full week" in section


def test_the_procedure_has_googles_rules():
    """https://developers.google.com/search/docs/ranking/core-updates, page dated 2026-12-01."""
    text = _flat(GUIDE)
    for rule in ("at least a full week", "the week before the update started", "each search type on its own",
                 "quick fix", "Deleting content is a last resort", "no need to take drastic action"):
        assert rule in text, rule
    assert "SEOs report" in text and "page 3" in text
    assert "https://developers.google.com/search/docs/ranking/core-updates" in text
    assert "appearance/core-updates" not in text, "the page moved"


def test_the_procedure_covers_googles_whole_advice_after_a_drop():
    """The core updates page (2026-12-01) and the feedback page (2026-12-03), read 2026-12-29."""
    text = _flat(GUIDE)
    google = text[:text.index("## 4.")]
    for rule in ("top pages and queries", "already performing well", "were most impacted", "unaffiliated with the site",
                 "waiting until the next core update", "smaller core updates", "no guarantee",
                 "entire section"):
        assert rule in google, rule
    for detail in ("performance report", "country and language", "competing", "when and how", "why the results fail searchers",
                   "UK market", "no manual change"):
        assert detail in google, detail


def test_what_seos_saw_is_kept_apart_from_googles_rules():
    text = _flat(GUIDE)
    seos = text[text.index("## 4."):]
    assert "not Google" in seos and "never as a Google rule" in seos
    assert "**Google:**" not in seos
    for point in ("months of data", "new domain", "competitor's logo", "FAQ", "same weeks of the year before",
                  "not indexed"):
        assert point in seos, point
    assert seos.count("read 2026-12-29") == 3
    for name, point in (("November 2026 core update, Glenn Gabe", "months of data"),
                        ("November 2026 core update, Marie Haynes", "competitor's logo"),
                        ("Falling out of the index, Glenn Gabe", "Page indexing report")):
        part = seos[seos.index(f"**{name}**"):]
        assert point in part[:part.find(" **", 5) if part.find(" **", 5) > 0 else None], name


def test_the_content_check_asks_whether_a_competitor_could_publish_the_page():
    for path in ("skills/seo-content/SKILL.md", "agents/seo-content.md"):
        text = _flat(path)
        after = text[text.index("competitor's logo"):][:420]
        assert "not from Google" in after or "not a Google rule" in after, path


def test_the_uk_ai_parameter_is_explained_where_ai_traffic_is_measured():
    for path in ("skills/seo-geo/SKILL.md", "skills/seo-google/references/ga4-data-api.md"):
        assert "googsrc=ai-uk" in _flat(path), path


def test_outdated_facts_on_ymyl_pages_are_a_content_check():
    text = _flat("skills/seo-content/SKILL.md")
    section = text[text.index("## Content Freshness"):text.index("## Google Update Correlation")]
    assert "YMYL" in section and "rates, prices, limits, laws and medical advice" in section
