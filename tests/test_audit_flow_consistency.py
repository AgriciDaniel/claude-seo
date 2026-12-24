"""The full audit's steps, brief, agents and scripts must agree with each other."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import keyword_discover  # noqa: E402
import shopify_crawl  # noqa: E402

AUDIT = (ROOT / "skills/seo-audit/SKILL.md").read_text(encoding="utf-8")
SHOPIFY = [ROOT / "skills/seo-shopify/SKILL.md", ROOT / "extensions/shopify/skills/seo-shopify/SKILL.md"]


def _between(text: str, start: str, end: str) -> str:
    return " ".join(text[text.index(start):text.index(end)].split())


BRIEF = _between(AUDIT, "Goal: <", "`<name>` is the agent name")
STAGE_0 = _between(AUDIT, "1. **Stage 0", "2. **Detect the business type**")


def _agent(name: str) -> str:
    return (ROOT / "agents" / f"seo-{name}.md").read_text(encoding="utf-8")


def test_the_brief_allows_every_file_the_agents_must_write() -> None:
    """seo-schema, seo-content and seo-visual also write into fixes/ and screenshots/."""
    extra = [name for name in ("schema", "content", "visual")
             if re.search(r"^- `output_dir/(?:fixes|screenshots)/", _agent(name), re.M)]
    assert extra == ["schema", "content", "visual"]
    assert "two files" not in BRIEF
    assert "write only the files your agent definition names, all under output_dir" in BRIEF


def test_the_brief_gives_the_finding_shape_and_the_stop_rule() -> None:
    for field in ("title", "severity", "description", "recommendation"):
        assert field in BRIEF
    assert "skills/seo-audit/references/audit-deliverables.md" in BRIEF
    assert "one request at a time" in BRIEF
    assert "403, 429 or 503" in BRIEF


def test_the_brief_forbids_paid_calls_that_nobody_agreed_to() -> None:
    assert "no paid call except those listed here;" in BRIEF
    assert "what the user agreed to" in BRIEF


@pytest.mark.parametrize("path", SHOPIFY, ids=["skill", "extension"])
def test_the_shopify_skill_names_the_part_of_the_audit_it_replaces(path: Path) -> None:
    """It used step numbers of seo-audit. Those pointed past the specialist checks."""
    text = " ".join(path.read_text(encoding="utf-8").split())
    assert "step 3 only" not in text
    assert "from its step 4" not in text
    assert "only the crawl of Stage 0" in text
    assert "Detect the business type" in AUDIT and "Run the specialist checks" in AUDIT
    assert '"Run the specialist checks"' in text


def test_the_signed_crawl_has_one_place_in_the_audit_folder() -> None:
    assert "--out {domain}-audit/raw/shopify" in STAGE_0
    assert "--crawl {domain}-audit/raw/shopify/pages.jsonl" in STAGE_0
    assert "raw/shopify/summary.json" in BRIEF
    for path in SHOPIFY:
        assert "{domain}-audit/raw/shopify" in path.read_text(encoding="utf-8")


def test_pages_named_as_reusable_are_saved_in_stage_0() -> None:
    assert "{domain}-audit/raw/page-<n>.html" in STAGE_0
    for name in ("schema", "content"):
        assert "sampled HTML" not in _agent(name)
        assert "page-<n>.html" in _agent(name)


def test_the_google_agent_makes_no_report_inside_an_audit() -> None:
    """audit-data.json is written by the parent after all agents have finished."""
    text = _agent("google")
    persistence = text[text.index("## Audit Persistence"):text.index("## Error Handling")]
    assert "google_report.py" not in persistence
    assert "audit-data.json\"" not in persistence
    assert "MANDATORY" not in text
    assert "In an audit (`output_dir` given) make no report" in " ".join(text.split())


def test_agents_name_skill_files_with_a_path_they_can_open() -> None:
    """These agents have no Skill tool, so "the X skill" alone cannot be opened."""
    agentic = _agent("agentic")
    assert "Structured Audit Data Envelope" not in agentic
    assert "${CLAUDE_PLUGIN_ROOT}/skills/seo-agentic/SKILL.md" in agentic
    assert "${CLAUDE_PLUGIN_ROOT}/skills/seo-image-gen/references/gemini-models.md" in _agent("image-gen")
    assert "output_dir/findings/ecommerce.json" in _agent("ecommerce")


def test_the_hub_adds_no_crawl_step_that_the_audit_skill_does_not_have() -> None:
    """seo-audit is the one home of Stage 0 and never uses Firecrawl, which costs credits."""
    hub = (ROOT / "skills/seo/SKILL.md").read_text(encoding="utf-8")
    assert "use `firecrawl_map`" not in hub


def test_keyword_discovery_reads_the_signed_shopify_crawl(tmp_path, capsys, monkeypatch) -> None:
    html = ("<html><head><title>Linen summer dresses</title>"
            "<meta name=\"description\" content=\"Light linen dresses\"></head>"
            "<body><h1>What is linen fabric?</h1></body></html>")
    record = {"url": "https://shop.example/products/linen", "status": 200, "html": True,
              **shopify_crawl.analyze_html(html)}
    crawl = tmp_path / "pages.jsonl"
    crawl.write_text(json.dumps(record) + "\n\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["keyword_discover.py", "--crawl", str(crawl), "--json"])

    assert keyword_discover.main() == 0

    found = json.loads(capsys.readouterr().out)
    assert any("linen" in row["keyword"] for row in found["keywords"])
    assert "What is linen fabric?" in [row["question"] for row in found["questions"]]


@pytest.mark.parametrize("content", ['{"pages_crawled": 12, "by_template": {}}', "[]", '{"pages": null}'])
def test_a_crawl_file_without_pages_is_an_error_not_zero_keywords(tmp_path, capsys, monkeypatch, content) -> None:
    """The Shopify summary.json has counts only. It gave 0 keywords and exit 0."""
    crawl = tmp_path / "summary.json"
    crawl.write_text(content, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["keyword_discover.py", "--crawl", str(crawl), "--json"])

    assert keyword_discover.main() == 1

    output = capsys.readouterr()
    assert output.out == ""
    assert "no page list" in output.err
