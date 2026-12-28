"""Issue 629: images classed as decorative, and links with a malformed address."""

import sys
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from agentic_check import _link_signals  # noqa: E402
from image_duplicates import collect_candidates  # noqa: E402
from parse_html import parse_html  # noqa: E402

BASE = "https://example.com/"


def test_a_decorative_image_with_alt_text_is_not_a_candidate() -> None:
    html = (
        '<img src="/icon.png" width="16" height="16" alt="Phone">'
        '<img src="/watch/pixel.png" alt="stats">'
        '<img src="/team.jpg" width="800" height="600" alt="The team">'
    )
    images = parse_html(html, base_url=BASE)["images"]
    assert [c["url"] for c in collect_candidates(images, 10)[0]] == [BASE + "team.jpg"]


def test_a_malformed_link_is_skipped_and_the_others_are_read() -> None:
    bad, good = "https://[broken/a.json", "/a.json"
    html = "".join(
        f'<link rel="ard" href="{u}"><link rel="ai-catalog" href="{u}">'
        f'<link rel="alternate" type="text/markdown" href="{u}">' for u in (bad, good)
    )
    header = ", ".join(
        f'<{u}>; rel="ard", <{u}>; rel="ai-catalog", <{u}>; rel="alternate"; type="text/markdown"'
        for u in (bad, good)
    )
    links = _link_signals(BeautifulSoup(html, "html.parser"), header, BASE)
    url = BASE + "a.json"
    assert links == {
        "markdown_alternates": [url], "ard_links": [url], "ard_header_links": [url],
        "ai_catalog_html": [url], "ai_catalog_header_links": [url], "ai_catalog_links": [url, url],
    }
