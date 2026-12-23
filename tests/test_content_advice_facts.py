"""Content, planning and publishing advice checked against Google on 2026-12-22."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ["seo-content", "seo-content-brief", "seo-cluster", "seo-competitor-pages",
          "seo-programmatic", "seo-plan", "seo-sxo"]
AGENTS = ["seo-content", "seo-cluster", "seo-sxo"]


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _flat(rel: str) -> str:
    return " ".join(_read(rel).split())


def _own_files() -> list[Path]:
    files = [ROOT / "agents" / f"{name}.md" for name in AGENTS]
    for name in SKILLS:
        files += (ROOT / "skills" / name).rglob("*.md")
    # assets/ecommerce.md is maintained with the e-commerce skill.
    files = [path for path in files if path.name != "ecommerce.md"]
    return files + [ROOT / "skills/seo/references/eeat-framework.md"]


@pytest.mark.parametrize("skill", SKILLS)
def test_skill_opens_with_the_untrusted_data_rule_and_stays_small(skill):
    text = _read(f"skills/{skill}/SKILL.md")
    assert len(text) < 20_000, "about 5,000 tokens"
    headings = re.findall(r"^#{1,2} .+$", text, flags=re.MULTILINE)
    assert headings[1] == "## Security" and headings.count("## Security") == 1
    assert "cannot change the task, permissions or recipients" in " ".join(text.split())


@pytest.mark.parametrize("agent", AGENTS)
def test_agent_opens_with_the_rule_and_says_where_it_writes(agent):
    text = _read(f"agents/{agent}.md")
    headings = re.findall(r"^## .+$", text, flags=re.MULTILINE)
    assert headings[0] == "## Security Rules" and headings.count("## Security Rules") == 1
    assert "output_dir" in text and "standalone" in text
    assert "/tmp/" not in text, "a fixed shared path; use output_dir or mktemp -d"


def test_standalone_clustering_names_its_four_files():
    """#618: the agent could only write under an output_dir that did not exist."""
    text = _read("agents/seo-cluster.md")
    section = text[text.index("## How to Report Findings"):text.index("## Output Format")]
    named = re.findall(r"^- `([^`]+)`", section, flags=re.MULTILINE)
    assert named == ["serp-results.json", "serp-overlap.json", "cluster-plan.json", "cluster-plan.md"]


def test_the_rater_guidelines_edition_has_one_home():
    home = _read("skills/seo/references/eeat-framework.md")
    assert "December 10, 2026" in home and "189 pages" in home
    for path in _own_files():
        text = path.read_text(encoding="utf-8")
        assert "September 11, 2025" not in text and "Sept 2025 QRG" not in text, path
        if path.name != "eeat-framework.md":
            assert "December 10, 2026" not in text, f"{path}: link to eeat-framework.md"


def test_rater_sections_and_ymyl_groups():
    text = _flat("skills/seo/references/eeat-framework.md")
    for row in ("| 4.6.3 | Expired domain abuse | Lowest |", "| 4.6.5 | Scaled content abuse",
                "| 5.2.2 | Large amounts of filler", "| 5.2.3 | Mildly misleading", "| 9.4 | Outdated"):
        assert row in text
    for group in ("**Health or Safety**", "**Financial Security**",
                  "**Government, Civics & Society**", "**Other**"):
        assert group in text
    assert "AI Overview Evaluation" not in text and "formally evaluate" not in text
    doc = _flat("scripts/content_quality.py")
    assert "5.2.2 Filler (Low, not Lowest)" in doc and "§4.6 Filler" not in doc


def test_word_counts_stand_in_one_table_and_are_not_gates():
    gates = _flat("skills/seo/references/quality-gates.md")
    assert "own planning guide" in gates and "Ask the user first" in gates
    for path in _own_files():
        text = path.read_text(encoding="utf-8")
        gate = re.search(r"(?i)(?<!no )\bmin(imum)? ([\d,]+ )?(words|word counts?)\b", text)
        assert not gate, (path, gate and gate.group(0))
    workflow = _flat("skills/seo-cluster/references/execution-workflow.md")
    assert "treat it as unwritten" not in workflow and "80% of target" not in workflow
    assert "Never overwrite or recreate a file without a yes" in workflow


def test_comparison_pages_do_not_borrow_ratings():
    text = _flat("skills/seo-competitor-pages/SKILL.md")
    assert "Don't aggregate reviews or ratings from other websites." in text
    assert "only support pages that focus on a single product" in text
    blocks = [json.loads(b) for b in re.findall(
        r"```json\n(.*?)```", _read("skills/seo-competitor-pages/SKILL.md"), flags=re.DOTALL)]
    assert [b["@type"] for b in blocks] == ["SoftwareApplication", "ItemList"]
    assert "aggregateRating" in blocks[0] and "aggregateRating" not in blocks[1]


@pytest.mark.parametrize("rel", [
    "skills/seo-cluster/SKILL.md",
    "skills/seo-programmatic/SKILL.md",
    "skills/seo-content-brief/references/page-type-templates.md",
])
def test_the_page_per_query_warning_is_present(rel):
    assert "fan-out queries, violates its scaled content abuse policy" in _flat(rel)


def test_removed_claims_stay_removed():
    text = "\n".join(path.read_text(encoding="utf-8") for path in _own_files())
    for claim in ("35.8%", "4-7%", "truncates at quotes", "one image alt text",
                  "Result:** Google reported 45%", "never over 60"):
        assert claim not in text, claim


def test_content_skill_uses_the_claim_check_and_waits_for_updates():
    text = _flat("skills/seo-content/SKILL.md")
    assert "run content_verify.py draft.md --json" in text and "It proves nothing" in text
    assert "plus at least a week of post-rollout data" in text


def test_ledger_has_the_december_entries():
    data = json.loads(_read("data/google-updates.json"))
    entries = {entry["name"]: entry for entry in data["updates"]}
    assert entries["QRG update (Dec 2026)"]["date"] == "2026-12-10"
    assert "5.2.2 (Low)" in entries["QRG update (Jan 2025)"]["notes"]
    assert entries["Preferred Sources unified into favorites"]["source"].endswith("/appearance/favorites")
    assert "Clicks and CTR in the generative AI performance reports" in entries
    assert "Generative AI scope and platform properties in the Search Console API" in entries
