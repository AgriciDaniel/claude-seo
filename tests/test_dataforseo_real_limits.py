"""What the pinned DataForSEO server 2.8.10 really returns, in words. No request or price changes.

Read 2026-12-23: the npm package dataforseo-mcp-server 2.8.10 (80 tools, no merchant module;
``max_crawl_pages: z.number().min(1).max(7).optional().default(1)``) and
https://dataforseo.com/help-center/what-is-max-crawl-pages-and-how-does-it-work
"""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
COPIES = ["", "extensions/dataforseo/"]


def _text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


@pytest.mark.parametrize("prefix", COPIES)
def test_no_merchant_tool_is_listed_for_the_pinned_server(prefix: str) -> None:
    rows = [line for line in _text(f"{prefix}skills/seo-dataforseo/references/cost-tiers.md").splitlines()
            if line.startswith("| **Merchant**")]
    assert len(rows) == 3
    assert all("(no tool on 2.8.10" in row.split("|")[3] for row in rows)


@pytest.mark.parametrize("rel", [
    "skills/seo-dataforseo/SKILL.md", "extensions/dataforseo/skills/seo-dataforseo/SKILL.md",
    "skills/seo-images/SKILL.md",
])
def test_the_page_limit_is_stated_beside_depth_100(rel: str) -> None:
    text = " ".join(_text(rel).split())
    assert "`max_crawl_pages`" in text and "about 10 results, not 100" in text


@pytest.mark.parametrize("prefix", COPIES)
def test_the_missing_cost_field_is_not_blamed_on_3_x_alone(prefix: str) -> None:
    text = " ".join(_text(f"{prefix}skills/seo-dataforseo/references/cost-tiers.md").split())
    assert "2.8.10 and 3.x" in text


def test_index_size_and_listing_limit() -> None:
    assert "35+ trillion" not in _text("scripts/backlinks_auth.py")
    listings = _text("skills/seo/references/maps-api-endpoints.md")
    assert "700+ results per query" not in listings and "at most 1,000" in listings
