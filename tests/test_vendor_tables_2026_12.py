"""PHP advisories, Matomo tokens and one law, compared with their sources on 2026-12-23."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CVE = ROOT / "skills/seo-technical/references/stack-cve-exposure.md"
MATOMO = ROOT / "extensions/matomo/docs/MATOMO-SETUP.md"

# Every advisory of October to December 2026 that github.com/php/php-src/security/advisories
# rates critical, and the first fixed release of the oldest affected branch.
CRITICAL = {
    "CVE-2026-151113": "17 Dec", "CVE-2026-150630": "17 Dec", "CVE-2026-151070": "17 Dec",
    "CVE-2026-128988": "17 Dec", "CVE-2026-150691": "17 Dec",
    "CVE-2026-129496": "8.2.36", "CVE-2026-126714": "same", "CVE-2026-115560": "same",
    "CVE-2026-129289": "same", "CVE-2026-129481": "8.3.37", "CVE-2026-129474": "8.5.13",
    "CVE-2026-129182": "8.5.13", "CVE-2026-109618": "8.2.35", "CVE-2026-109619": "8.2.35",
}


def _flat(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def test_every_critical_php_advisory_has_a_row_with_its_fix() -> None:
    rows = [line for line in CVE.read_text(encoding="utf-8").splitlines() if line.startswith("| CVE-")]
    for cve, fixed in CRITICAL.items():
        (row,) = [line for line in rows if cve in line.split("|")[1]]
        assert fixed in row.split("|")[3], row


def test_the_one_higher_score_is_named() -> None:
    (row,) = [line for line in CVE.read_text(encoding="utf-8").splitlines() if "CVE-2026-151070" in line]
    assert "9.3" in row


def test_the_end_of_php_8_2_is_named() -> None:
    assert "8.2 gets no security fixes after 2026-12-31" in _flat(CVE)


def test_the_matomo_token_steps_do_not_give_admin_rights() -> None:
    text = _flat(MATOMO)
    assert "Log in to your Matomo instance as a Super User or Admin" not in text
    assert "user that has only `view` access" in text and "inherit" in text


def test_matomo_cloud_has_no_monthly_unique_visitors() -> None:
    assert "Matomo Cloud: days and weeks only" in _flat(MATOMO)


def test_the_spanish_law_in_force_is_named() -> None:
    assert "LOPDGDD" in _flat(ROOT / "skills/seo-hreflang/references/cultural-profiles.md")
