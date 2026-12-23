"""Every place that states how many checks page_checks.py runs must match CHECKS.

The image classifier (#521) took page_checks.py from 47 to 49 checks, and one
agent file kept the old number. This test reads the count from the script and
compares it with each sentence in the repo that names it.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import page_checks  # noqa: E402

# Phrases that state the page_checks.py check count.
_COUNT_PATTERNS = (
    re.compile(r"\b(\d+) deterministic on-page checks\b"),
    re.compile(r"page_checks\.py\s+#[^\n]*\((\d+) checks\b"),
    re.compile(r"\bRuns (\d+) mechanical checks\b"),
    re.compile(r"#\s*(\d+) baseline SEO checks in CHECKS\b"),
)


def _candidate_files() -> list[Path]:
    files = [
        ROOT / ".claude" / "CLAUDE.md",
        ROOT / "AGENTS.md",
        ROOT / "README.md",
        ROOT / "scripts" / "page_checks.py",
        *ROOT.glob("agents/*.md"),
        *ROOT.glob("skills/**/*.md"),
        *ROOT.glob("docs/**/*.md"),
        *ROOT.glob("extensions/**/*.md"),
    ]
    return [p for p in files if p.is_file()]


def test_stated_check_counts_match_the_catalogue() -> None:
    expected = len(page_checks.CHECKS)
    found: list[tuple[str, int]] = []
    stale: list[str] = []
    for path in _candidate_files():
        text = path.read_text(encoding="utf-8")
        for pattern in _COUNT_PATTERNS:
            for match in pattern.finditer(text):
                count = int(match.group(1))
                rel = str(path.relative_to(ROOT))
                found.append((rel, count))
                if count != expected:
                    stale.append(f"{rel}: says {count}, CHECKS has {expected}")
    assert found, "no check-count statements found; the patterns need updating"
    assert not stale, stale


def test_docstring_example_checks_run_fits_the_catalogue() -> None:
    doc = page_checks.__doc__ or ""
    match = re.search(r'"checks_run": (\d+)', doc)
    assert match
    # The example shows one check in not_checked (noindex-header).
    assert int(match.group(1)) == len(page_checks.CHECKS) - 1
