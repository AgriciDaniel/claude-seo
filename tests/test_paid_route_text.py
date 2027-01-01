"""The skills describe no paid DataForSEO call that code does not stop.

A direct HTTP call passes no hook and no approval gate, and a yes in the chat is
not an approval. Paid data comes over MCP, where hooks/pretool-guard.py checks it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_paid_call_guard import guard

ROOT = Path(__file__).resolve().parents[1]
TEXTS = sorted(p for folder in ("skills", "agents", "extensions") for p in (ROOT / folder).rglob("*.md"))
ENDPOINTS = ROOT / "skills" / "seo" / "references" / "maps-api-endpoints.md"


def _text(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def test_no_text_offers_a_direct_call_to_the_paid_api() -> None:
    assert len(TEXTS) > 80
    bad = re.compile(r"https://api\.dataforseo\.com|(?:need|only in|or through) a direct API call|Basic Auth \(login", re.I)
    assert [(str(p.relative_to(ROOT)), m.group(0)) for p in TEXTS for m in bad.finditer(_text(p))] == []


def test_no_text_takes_a_chat_answer_as_approval_for_a_paid_call() -> None:
    bad = re.compile(r"Proceed\?|cost estimate and (?:ask|confirm with) (?:the )?user|ask for confirmation before proceeding", re.I)
    assert [(str(p.relative_to(ROOT)), m.group(0)) for p in TEXTS for m in bad.finditer(_text(p))] == []


@pytest.mark.parametrize("skill", [
    "seo-maps",
    "seo-cluster",
    "seo-sxo",
    "seo-backlinks",
    "seo-content-brief",
    "seo-plan",
    "seo-page",
    "seo-content",
    "seo-technical",
    "seo-images",
    "seo-geo",
    "seo-local",
])
def test_the_skills_point_to_the_cost_rules(skill: str) -> None:
    text = _text(ROOT / "skills" / skill / "SKILL.md")
    assert '"Cost Guardrails" in `${CLAUDE_PLUGIN_ROOT}/skills/seo-dataforseo/SKILL.md`' in text
    assert "a yes in the chat is not an approval" in text


def test_seo_maps_offers_live_maps_data_only_through_the_guarded_tool() -> None:
    text = _text(ROOT / "skills" / "seo-maps" / "SKILL.md")
    assert "Never reach DataForSEO with curl, raw HTTP, or another client" in text
    assert "`api_request`" in text and "not available on the installed server" in text


def test_every_maps_endpoint_is_checked_by_the_guard(tmp_path: Path) -> None:
    paths = set(re.findall(r"/v3/[a-z_]+/[a-z0-9_/]+[a-z]", ENDPOINTS.read_text(encoding="utf-8")))
    assert len(paths) >= 8
    for path in sorted(paths):
        call = {"method": "POST", "path": path, "data": [{"keyword": "x"}]}
        assert guard("mcp__dataforseo__api_request", call, tmp_path)[0] == "ask", path
