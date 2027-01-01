"""Commands in our instructions must also work the second time, and the update commands in the right order."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAVING_SCRIPTS = ("fetch_page.py", "render_page.py", "crawl_site.py", "keyword_discover.py", "drift_report.py",
                  "product_matrix.py", "content_humanize.py")
OUTPUT = re.compile(r"(?:--output|--json-ld-output|-o)[ =]([^\s`]+)")

# A fixed name on purpose without --overwrite: the file is the user's own result, so the script asks for a new name.
KEEPS_THE_OLD_FILE = {
    ("skills/seo-content/SKILL.md", "cleaned.md"): "a cleaned draft that the user may have edited",
    ("skills/seo-ecommerce/SKILL.md", "matrix.jsonld"): "markup that the user may have edited",
}


def _saved_names(text: str) -> list[tuple[str, bool]]:
    """(file name, has --overwrite) for each fixed output name in a command or code span about our scripts."""
    found = []
    for line in re.sub(r"\\\n\s*", " ", text).splitlines():
        if not any(script in line for script in SAVING_SCRIPTS):
            continue
        for span in re.findall(r"`([^`]+)`", line) or [line]:
            for name in OUTPUT.findall(span):
                if "<" not in name.rsplit("/", 1)[-1]:  # <file.html> tells the model to choose a name
                    found.append((name, "--overwrite" in span))
    return found


def test_the_finder_sees_fixed_names_only():
    text = ("run fetch_page.py u --output a.html\n`render_page.py u -o <file.html>` or `render_page.py u --output d/b.html --overwrite`\n"
            "run crawl_site.py u \\\n  --output c.json\nother.py --output d.html\n")
    assert _saved_names(text) == [("a.html", False), ("d/b.html", True), ("c.json", False)]


def test_a_fixed_output_name_has_overwrite_or_a_reason():
    files = [p for folder in ("skills", "agents", "extensions") for p in sorted((ROOT / folder).rglob("*.md"))]
    names = [(p.relative_to(ROOT).as_posix(), name, over) for p in files for name, over in _saved_names(p.read_text("utf-8"))]
    assert len(names) >= 10
    without = {(path, name) for path, name, over in names if not over}
    assert without == set(KEEPS_THE_OLD_FILE)


def test_update_instructions_refresh_the_marketplace_first():
    """The refresh stands first. Current Claude Code also finds a new version with `claude plugin update` alone."""
    update = "claude plugin update claude-seo@agricidaniel-claude-seo"
    for name in ("README.md", "docs/INSTALLATION.md"):
        lines = (ROOT / name).read_text("utf-8").splitlines()
        places = [i for i, line in enumerate(lines) if line.strip() == update]
        assert places, name
        assert [lines[i - 1].strip() for i in places] == ["claude plugin marketplace update agricidaniel-claude-seo"] * len(places), name


def test_a_saved_page_is_always_checked_with_its_address():
    """`page_checks.py --file` stops without --base-url, and refuses --url beside --file."""
    files = [p for folder in ("skills", "agents", "extensions") for p in sorted((ROOT / folder).rglob("*.md"))]
    spans = [(p.relative_to(ROOT).as_posix(), span) for p in files for span in re.findall(r"`([^`\n]+)`", p.read_text("utf-8"))
             if "page_checks.py --file" in span]
    assert len(spans) >= 5
    assert [found for found in spans if "--base-url" not in found[1]] == []


def test_uninstall_instructions_name_what_a_plugin_uninstall_leaves():
    """`/plugin uninstall` keeps the marketplace entry and the runtime folder that setup made."""
    for name in ("README.md", "docs/INSTALLATION.md"):
        text = (ROOT / name).read_text("utf-8")
        part = text.split("**Uninstall.**" if name == "README.md" else "## Uninstallation")[1].split("</details>")[0].split("\n## ")[0]
        for left in ("/plugin marketplace remove agricidaniel-claude-seo", "~/.local/share/claude-seo/", "~/.config/claude-seo/",
                     "CLAUDE_PLUGIN_DATA", "~/.claude/plugins/data/claude-seo-agricidaniel-claude-seo/"):
            assert left in part, (name, left)
