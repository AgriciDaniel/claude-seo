"""Local SEO numbers and rules as their sources gave them on 2026-12-23."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "skills/seo/references"


def _rows(path: Path, start: str) -> dict[str, str]:
    section = path.read_text(encoding="utf-8").split(start, 1)[1].split("\n## ")[0].split("\n### ")[0]
    return {line.split("|")[1].strip(): line for line in section.splitlines() if line.startswith("| ")}


def test_the_factor_groups_are_those_of_the_2026_chart() -> None:
    """https://static.whitespark.ca/lsrf-2026/ranking-factor-groups.png: eight groups, together 100%."""
    rows = _rows(REF / "local-seo-signals.md", "### Local Pack/Maps Factor Groups")
    rows.pop("Factor Group")
    shares = {name: int(line.split("|")[2].strip(" *%")) for name, line in rows.items()}
    assert shares == {"GBP signals": 32, "Review signals": 20, "On-page signals": 15, "Behavioural signals": 9,
                      "Link signals": 8, "Citation signals": 6, "Personalization": 6, "Social signals": 4}
    assert sum(shares.values()) == 100


def test_own_ratings_are_not_a_recommended_property() -> None:
    """Google: "only recommended for sites that capture reviews about other local businesses"."""
    rows = _rows(REF / "local-schema-types.md", "### Recommended")
    for name in ("`aggregateRating`", "`review`"):
        assert "sites that capture reviews about other local businesses" in rows[name]


def test_doctor_pages_use_the_type_that_has_the_properties() -> None:
    text = (REF / "local-schema-types.md").read_text(encoding="utf-8")
    assert "Physician + medicalSpecialty + hospitalAffiliation" in text


def test_numbers_without_a_link_are_marked_for_the_reader() -> None:
    for name in ("local-seo-signals.md", "local-search-behavior.md", "local-schema-types.md"):
        text = " ".join((REF / name).read_text(encoding="utf-8").split())
        assert "without a link" in text and "do not quote it to a client" in text, name
