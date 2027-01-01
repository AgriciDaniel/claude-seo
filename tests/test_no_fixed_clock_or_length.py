"""No page has to be refreshed by the calendar, and no page type is safe because of its length.

skills/seo-geo/SKILL.md says "not on a fixed clock", and the plugin says elsewhere that
length is never a finding. Six other files said the opposite (audit of 2026-12-23).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FILES = [*ROOT.glob("skills/**/*.md"), *ROOT.glob("agents/*.md"), *ROOT.glob("extensions/*/skills/**/*.md")]


@pytest.mark.parametrize("pattern", [
    r"(?i)\b(review|refresh)\b[^|.\n]{0,20}\b(quarterly|annually|monthly|every \d+ months)\b",
    r"(?i)same cadence as[^\n]*quarterly", r"(?i)maintain freshness with regular updates",
    r"(?i)glossary[^\n]*\d+\+[- ]word",
])
def test_no_fixed_clock_and_no_word_count(pattern: str) -> None:
    hits = [f"{path.relative_to(ROOT)}:{n}" for path in FILES
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if re.search(pattern, line)]
    assert not hits, hits


def test_the_freshness_table_gives_reasons() -> None:
    text = (ROOT / "skills/seo/references/quality-gates.md").read_text(encoding="utf-8")
    section = text.split("## Content Freshness Signals")[1].split("### Required Elements")[0]
    assert "Update when" in section and "does not make" in section
