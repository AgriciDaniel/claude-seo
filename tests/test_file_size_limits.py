"""Development rules from .claude/CLAUDE.md: SKILL.md files stay under 500 lines and
reference files stay under 200 lines, so on-demand loading stays cheap.

Six references had grown past 200 lines by v2.4.0; they were split in v2.4.1.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_LIMIT = 500
REFERENCE_LIMIT = 200


def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def _references() -> list[Path]:
    return [*ROOT.glob("skills/*/references/**/*.md"),
            *ROOT.glob("extensions/*/skills/*/references/**/*.md"),
            *ROOT.glob("extensions/*/references/**/*.md")]


def _headings(text: str) -> list[str]:
    """Second-level headings outside code blocks; third-level ones where there are fewer than three."""
    found: dict[str, list[str]] = {"##": [], "###": []}
    fence = ""
    for line in text.splitlines():
        mark = re.match(r"\s*(```+|~~~+)", line)
        if mark and (not fence or line.strip() == mark.group(1) and mark.group(1).startswith(fence)):
            fence = "" if fence else mark.group(1)
        elif not fence and (head := re.match(r"(###?) (.+)", line)):
            found[head.group(1)].append(head.group(2).strip())
    return found["##"] if len(found["##"]) >= 3 else found["###"]


def test_long_reference_files_start_with_their_contents() -> None:
    """Claude may read only the start of a long file, so the start names every section.
    Anthropic asks for it above 100 lines (platform.claude.com, skill authoring best practices)."""
    wrong = {}
    for path in _references():
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        if len(lines) <= 100:
            continue
        if "## Table of Contents" in lines[:10]:
            linked = re.findall(r"^(?:-|\d+\.) \[([^\]]+)\]\(#", text, re.MULTILINE)
            if linked != [head for head in _headings(text) if head != "Table of Contents"]:
                wrong[path.relative_to(ROOT).as_posix()] = "the table of contents names other sections"
            continue
        title = next(i for i, x in enumerate(lines) if x.startswith("# "))
        line = lines[title + 2]
        if line != "**Contents:** " + "; ".join(_headings(text)):
            wrong[path.relative_to(ROOT).as_posix()] = line[:80] or "no contents line"
    assert not wrong, wrong


def test_skill_files_under_limit() -> None:
    files = [*ROOT.glob("skills/*/SKILL.md"), *ROOT.glob("extensions/*/skills/*/SKILL.md")]
    assert files
    over = {str(p.relative_to(ROOT)): n for p in files if (n := _line_count(p)) > SKILL_LIMIT}
    assert not over, f"SKILL.md over {SKILL_LIMIT} lines: {over}"


def test_reference_files_under_limit() -> None:
    files = _references()
    assert files
    over = {str(p.relative_to(ROOT)): n for p in files if (n := _line_count(p)) > REFERENCE_LIMIT}
    assert not over, f"reference files over {REFERENCE_LIMIT} lines: {over}"
