"""House-style gate: no em dash (U+2014) in the shipped instruction/code surface.

The 2026-09-28 house-style pass removed every em dash from skills/, agents/,
scripts/, schema/, data/, extensions/, docs/, README.md, CLAUDE.md and
AGENTS.md, rewriting each into plain punctuation (comma, period, colon,
parentheses or conjunction) so the codebase reads consistently. This test is
the regression gate: it fails if a future edit reintroduces one. tests/ joined
the gate on 2026-11-10, after two new test files shipped em dashes unseen.

Two kinds of exception exist:

1. A small allowlist of occurrences that are functional, not stylistic: a
   character class in a regex that detects or strips em dashes.
2. Test files that predate the tests/ gate (LEGACY_TEST_LINE_COUNTS). Each may
   keep the em dash lines it had, never more, and is delisted at zero.

En dashes (U+2013) are not gated yet.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# U+2014 EM DASH and U+2013 EN DASH, built from code points so this file
# carries neither the characters nor their escapes and is scanned like any
# other test file.
EM_DASH = chr(0x2014)
EN_DASH = chr(0x2013)
# Escaped forms that still render an em dash in generated HTML, PDF or text.
# Each is split in two so the line that defines them does not match itself.
ESCAPED_FORMS = ("&" + "mdash;", "&#" + "8212;", "\\u" + "2014")

TARGET_PREFIXES = (
    "skills/",
    "agents/",
    "scripts/",
    "schema/",
    "data/",
    "extensions/",
    "docs/",
    "tests/",
)
TARGET_FILES = {"README.md", ".claude/CLAUDE.md", "AGENTS.md"}

# (relative path, exact line content) pairs that are allowed to keep an em
# dash because it is functional, not prose.
ALLOWLIST = {
    (
        "scripts/metadata_template.py",
        '_BRAND_SEPARATOR_RE = re.compile(r"\\s[|' + EN_DASH + EM_DASH + '-]\\s")',
    ),
    (
        "scripts/metadata_template.py",
        '    return description[len(core):].strip(" -' + EN_DASH + EM_DASH + ':|.")',
    ),
}

# Test files that already carried em dashes when tests/ joined the gate, with
# the number of offending lines in each. The numbers may only fall: lower one
# when a file is cleaned up and delete the entry when it reaches zero.
LEGACY_TEST_LINE_COUNTS = {
    "tests/test_gbp_lint_and_polish.py": 2,
    "tests/test_manifest_consistency.py": 3,
    "tests/test_metadata_template.py": 4,
    "tests/test_phase_j_executable.py": 5,
    "tests/test_portability.py": 2,
    "tests/test_render_page.py": 8,
    "tests/test_technical_depth.py": 7,
    "tests/test_url_safety.py": 2,
}


def _tracked_target_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()

    files = []
    for rel in out:
        if rel in TARGET_FILES:
            files.append(rel)
            continue
        if not rel.startswith(TARGET_PREFIXES):
            continue
        files.append(rel)
    return files


def _em_dash_hits(rel: str) -> list[str]:
    try:
        text = (ROOT / rel).read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if EM_DASH not in line and not any(form in line for form in ESCAPED_FORMS):
            continue
        if (rel, line) in ALLOWLIST:
            continue
        hits.append(f"{rel}:{lineno}: {line.strip()}")
    return hits


def test_no_em_dash_in_tracked_target_files() -> None:
    hits = []
    for rel in _tracked_target_files():
        file_hits = _em_dash_hits(rel)
        if len(file_hits) > LEGACY_TEST_LINE_COUNTS.get(rel, 0):
            hits.extend(file_hits)

    assert not hits, "em dash (U+2014, or an escape that renders one) found outside the allowlist:\n" + "\n".join(hits)


def test_allowlist_entries_still_present() -> None:
    """Guard against the allowlist going stale (entries that no longer exist)."""
    missing = []
    for rel, line in ALLOWLIST:
        path = ROOT / rel
        text = path.read_text(encoding="utf-8")
        if line not in text.splitlines():
            missing.append(f"{rel}: {line!r}")
    assert not missing, "allowlisted line(s) no longer found, update ALLOWLIST:\n" + "\n".join(missing)


def test_legacy_test_baseline_is_not_stale() -> None:
    """A cleaned-up test file must leave the baseline so it is fully gated again."""
    clean = [rel for rel in LEGACY_TEST_LINE_COUNTS if not _em_dash_hits(rel)]
    assert not clean, "no em dash left, remove from LEGACY_TEST_LINE_COUNTS:\n" + "\n".join(clean)
