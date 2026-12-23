"""UCP 2026-08-25: "a profile for ucp.version = D advertises version D for those entries".

https://ucp.dev/2026-08-25/specification/overview/, read 2026-12-23. The sentence is not in
the 2026-04-08 and 2026-01-23 releases, and it covers only names under ``dev.ucp.``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ucp_check  # noqa: E402


def _parse(root: str, entry: str, name: str = "dev.ucp.shopping") -> dict:
    return ucp_check.parse_profile(json.dumps({"ucp": {
        "version": root, "payment_handlers": {},
        "services": {name: [{"version": entry, "transport": "rest", "endpoint": "https://e.test/api"}]},
        "capabilities": {f"{name}.checkout": [
            {"version": entry, "spec": "https://ucp.dev/s", "schema": "https://ucp.dev/c.json"}]},
    }}))


def _issues(report: dict) -> list:
    return [report["services"][0]["issues"], report["capabilities"][0]["issues"]]


def test_an_older_entry_in_a_current_profile_is_reported() -> None:
    assert _issues(_parse("2026-08-25", "2026-04-08")) == [["version-differs-from-profile"]] * 2


@pytest.mark.parametrize(("root", "entry", "name"), [
    ("2026-08-25", "2026-08-25", "dev.ucp.shopping"),
    ("2026-08-25", "2026-06-15", "com.acme.shopping"),  # an author's own version
    ("2026-04-08", "2026-01-23", "dev.ucp.shopping"),  # a release without the sentence
])
def test_other_entries_are_left_alone(root: str, entry: str, name: str) -> None:
    assert _issues(_parse(root, entry, name)) == [[], []]


def test_one_problem_gives_one_issue() -> None:
    assert _issues(_parse("2026-08-25", "draft")) == [["version-not-a-date"]] * 2
    assert _issues(_parse("not a date", "2026-04-08")) == [[], []]


def test_the_reference_names_the_rule() -> None:
    text = (ROOT / "skills/seo-ecommerce/references/ucp-universal-commerce-protocol.md").read_text(encoding="utf-8")
    assert "version-differs-from-profile" in text


def test_the_features_in_googles_gallery_are_in_the_lists() -> None:
    """https://developers.google.com/search/docs/appearance/structured-data/search-gallery"""
    table = (ROOT / "skills/seo/references/schema-types.md").read_text(encoding="utf-8")
    active = table.split("## Active: Recommend freely")[1].split("\n## ")[0]
    skill = (ROOT / "skills/seo-schema/SKILL.md").read_text(encoding="utf-8")
    skill = skill.split("## Schema Type Status")[1].split("### VIDEO")[0]
    for name in ("Recipe", "Movie", "VacationRental", "EmployerAggregateRating", "MathSolver", "isAccessibleForFree"):
        assert name in active and name in skill, name
    (row,) = [line for line in active.splitlines() if "VacationRental" in line]
    assert "Hotel Center" in row
