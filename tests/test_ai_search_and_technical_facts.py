"""Layout and dated facts of seo-agentic, seo-geo, seo-technical and seo-bing (2026-12-22)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

pytest.importorskip("requests")
pytest.importorskip("bs4")
import lighthouse_agentic as la  # noqa: E402
import preload_check as pc  # noqa: E402

SKILLS = ["seo-agentic", "seo-geo", "seo-technical", "seo-bing"]
AGENTS = ["seo-agentic", "seo-geo", "seo-technical"]


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


@pytest.mark.parametrize("skill", SKILLS)
def test_skill_opens_with_the_untrusted_data_rule_and_stays_small(skill):
    text = _read(f"skills/{skill}/SKILL.md")
    assert len(text) < 20_000, "about 5,000 tokens"
    headings = re.findall(r"^#{1,2} .+$", text, flags=re.MULTILINE)
    assert headings[1] == "## Security" and headings.count("## Security") == 1


@pytest.mark.parametrize("agent", AGENTS)
def test_agent_opens_with_the_untrusted_data_rule(agent):
    text = _read(f"agents/{agent}.md")
    headings = re.findall(r"^## .+$", text, flags=re.MULTILINE)
    assert headings[0] == "## Security Rules" and headings.count("## Security Rules") == 1
    assert "Write files only under `output_dir`" in text and "standalone run" in text


def test_the_lighthouse_version_in_the_matrix_is_the_pinned_one():
    matrix = _read("skills/seo-agentic/references/vendor-matrix.md")
    assert f"| Current release | **{la.VERIFIED_LIGHTHOUSE}**" in matrix
    assert la.LOCAL_LIGHTHOUSE_PIN == la.VERIFIED_LIGHTHOUSE
    for path in (ROOT / "skills").glob("*/SKILL.md"):
        assert "lighthouse@13" not in path.read_text(encoding="utf-8"), path


def test_php_reference_names_the_december_releases_and_php_net_first():
    text = _read("skills/seo-technical/references/stack-cve-exposure.md")
    for version in ("8.6.1", "8.5.14", "8.4.29", "8.3.38", "8.2.37"):
        assert f"| {version} |" in text
    assert text.index("First read the current releases") < text.index("| 8.6.1 |")
    assert "likely exposed, confirm with the host" in " ".join(text.split())
    # One home: the skill links to the table and repeats no fixed version.
    assert not re.search(r"\b8\.[2-6]\.\d+", _read("skills/seo-technical/SKILL.md"))


def test_preload_advice_matches_the_browser_documentation():
    html = ('<link rel="prerender" href="/next">'
            '<script>addEventListener("unload", () => {})</script>')
    result = pc.analyse(html, {"Cache-Control": "no-store"})
    advice = " ".join(result["recommendations"])
    assert "Chrome allows it with limits" in advice  # no-store no longer rules bfcache out
    assert "Chrome no longer fires unload" in advice
    assert "sunset" not in advice and "disqualifies" not in advice


def test_preload_check_is_used_by_the_technical_audit():
    assert "run preload_check.py" in _read("skills/seo-technical/SKILL.md")
    assert "run preload_check.py" in _read("agents/seo-technical.md")
