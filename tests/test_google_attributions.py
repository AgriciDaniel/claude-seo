"""What the skill calls Google's rule must be what Google's page says. Pages read 2026-12-23."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import transport_check  # noqa: E402


def _flat(path: str) -> str:
    return " ".join((ROOT / path).read_text(encoding="utf-8").split())


def test_author_pages_are_our_advice_not_googles_rule() -> None:
    """Google "strongly encourage[s]" bylines "where readers might expect" them. YMYL is not singled out.

    https://developers.google.com/search/docs/fundamentals/creating-helpful-content
    """
    guide = _flat("skills/seo-geo/references/google-ai-optimization-guide.md")
    content = _flat("skills/seo-content/SKILL.md")
    assert "background pages required for YMYL" not in guide
    assert "non-negotiable for YMYL" not in content
    for text in (guide, content):
        assert "our advice, not a Google rule" in text


def test_https_is_not_credited_to_the_page_that_denies_it() -> None:
    """ "Beyond Core Web Vitals, other page experience aspects don't directly help your website rank higher"

    https://developers.google.com/search/docs/appearance/page-experience
    """
    doc = " ".join((transport_check.__doc__ or "").split())
    skill = _flat("skills/seo-technical/SKILL.md")
    assert "signal, per Google's page experience documentation" not in doc
    assert "is a confirmed but lightweight signal" not in skill
    for text in (doc, skill):
        assert "2014" in text and "don't directly help" in text


def test_site_reputation_is_about_borrowed_ranking_signals() -> None:
    """https://developers.google.com/search/docs/essentials/spam-policies#site-reputation"""
    framework = _flat("skills/seo/references/eeat-framework.md")
    publisher = _flat("skills/seo-plan/assets/publisher.md")
    assert "host low-quality content" not in framework
    assert "clear first-party involvement" not in publisher
    for text in (framework, publisher):
        assert "already-established ranking signals" in text


def test_doorway_abuse_is_a_policy_not_an_algorithm() -> None:
    gates = _flat("skills/seo/references/quality-gates.md")
    assert "doorway page algorithm" not in gates
    assert "doorway abuse" in gates
    assert "doorway page algorithm" not in _flat("agents/seo-sitemap.md")


def test_no_plan_advises_llms_txt_for_search() -> None:
    """The plugin's own rule in seo-geo: never recommend it as a ranking or citation lever."""
    for path in sorted((ROOT / "skills/seo-plan/assets").glob("*.md")):
        assert "Consider adding an `llms.txt`" not in path.read_text(encoding="utf-8"), path.name


def test_the_file_name_is_a_light_clue() -> None:
    """ "very light clues": https://developers.google.com/search/docs/appearance/google-images"""
    images = _flat("skills/seo-images/SKILL.md")
    assert "| Filename | **HIGH** (ranking) |" not in images
    assert "very light clues" in images
