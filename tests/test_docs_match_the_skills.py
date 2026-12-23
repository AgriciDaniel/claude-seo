"""Statements in the docs and agents that did not match the skills or scripts (audit of 2026-12-23)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def _text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _command(name: str) -> str:
    return _text("docs/COMMANDS.md").split(f"### `/seo {name}")[1].split("\n### `")[0]


def test_command_docs_promise_only_what_the_skills_do() -> None:
    assert "+ AggregateRating schema" not in _command("competitor-pages")  # the skill forbids it
    assert "30-50" in _command("cluster")
    assert "Yelp" not in _command("maps") and "Facebook" not in _command("maps")
    assert "Tripadvisor" in _command("maps")


def test_the_drift_docs_name_no_check_without_a_rule() -> None:
    tracked = _command("drift").split("**What it tracks:**")[1].split("\n")[0]
    for absent in ("hreflang", "internal links", "sitemap", "redirect"):
        assert absent not in tracked
    import drift_compare
    assert len([name for name in dir(drift_compare) if name.startswith("rule_")]) == 17


def test_reference_counts_are_right() -> None:
    text = _text(".claude/CLAUDE.md")
    for skill, label in (("seo-google", "API reference files"), ("seo-image-gen", "Image gen reference files")):
        count = len(list((ROOT / f"skills/{skill}/references").glob("*.md")))
        assert f"{label} ({count} files)" in text, (skill, count)


def test_a_stopped_audit_agent_is_resumed_once() -> None:
    (row,) = [line for line in _text("skills/seo-audit/SKILL.md").splitlines() if "`maxTurns`" in line]
    assert "once" in row and "SendMessage" in row and "partial" in row


def test_legal_is_no_ymyl_group_of_its_own() -> None:
    text = _text("skills/seo-content-brief/SKILL.md")
    assert "(health, finance, legal, safety)" not in text


def test_no_faq_section_is_sold_as_geo() -> None:
    assert "FAQ (for GEO)" not in _text("skills/seo-content-brief/references/page-type-templates.md")


def test_agent_sentences() -> None:
    assert not re.search(r"because Google does\n", _text("agents/seo-schema.md"))
    assert "Subagents have no MCP tools" not in _text("agents/seo-backlinks.md")
    assert "ones in the workflow above" not in _text("agents/seo-posthog.md")


def test_troubleshooting_covers_the_plugin_install() -> None:
    text = _text("docs/INSTALLATION.md").split("## Troubleshooting")[1].split("\n## ")[0]
    for command in ("/seo doctor", "/seo setup", "/plugin"):
        assert command in text


def test_requirements_stand_beside_the_install_commands() -> None:
    install = _text("README.md").split("## Install\n")[1].split("```")[0]
    assert "Python 3.11 to 3.14" in install and "Node.js" in install
