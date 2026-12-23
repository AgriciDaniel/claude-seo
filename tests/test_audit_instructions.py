"""Static instruction guards for full audit persistence and SPA wiring."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_seo_audit_starts_with_render_page_auto() -> None:
    text = (REPO_ROOT / "skills" / "seo-audit" / "SKILL.md").read_text(encoding="utf-8")
    process = text[text.index("## Process"):text.index("## Crawl Configuration")]
    assert '"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run render_page.py' in process
    assert "python3 scripts/render_page.py" not in process
    assert "--mode auto" in process
    assert "scripts/fetch_page.py` to retrieve HTML" not in process


def test_seo_audit_requires_persistent_artifacts() -> None:
    text = (REPO_ROOT / "skills" / "seo-audit" / "SKILL.md").read_text(encoding="utf-8")
    for artifact in (
        "FULL-AUDIT-REPORT.md",
        "ACTION-PLAN.md",
        "audit-data.json",
        "findings/",
        "screenshots/",
    ):
        assert artifact in text
    assert "{domain}-audit" in text


def test_audit_agents_use_renderer_or_capture_script() -> None:
    expectations = {
        "seo-performance.md": "render_page.py",
        "seo-visual.md": "capture_screenshot.py",
        "seo-technical.md": "render_page.py",
        "seo-content.md": "render_page.py",
        "seo-schema.md": "render_page.py",
    }
    for filename, marker in expectations.items():
        text = (REPO_ROOT / "agents" / filename).read_text(encoding="utf-8")
        assert marker in text, f"{filename} must mention {marker}"


def test_audit_agents_document_output_dir_findings_contract() -> None:
    for filename in (
        "seo-performance.md",
        "seo-visual.md",
        "seo-technical.md",
        "seo-content.md",
        "seo-schema.md",
        "seo-sitemap.md",
        "seo-geo.md",
        "seo-local.md",
        "seo-maps.md",
        "seo-google.md",
        "seo-backlinks.md",
        "seo-cluster.md",
        "seo-sxo.md",
        "seo-drift.md",
        "seo-ecommerce.md",
        "seo-agentic.md",
    ):
        text = (REPO_ROOT / "agents" / filename).read_text(encoding="utf-8")
        assert "output_dir" in text
        assert "findings/" in text


def test_seo_audit_report_command_keeps_outputs_in_audit_dir() -> None:
    text = (REPO_ROOT / "skills" / "seo-audit" / "SKILL.md").read_text(encoding="utf-8")
    assert "--output-dir {domain}-audit/" in text


def test_hub_invocation_keeps_the_command_word() -> None:
    """Claude Code indexes skill arguments from 0. $1 is the second word (#342).

    https://code.claude.com/docs/en/skills
    $ARGUMENTS is the full input. $0 is the first argument, $1 the second.
    An index with no argument stays literal, and ARGUMENTS is appended only
    when no placeholder received a value. `/seo $1 $2` therefore drops `audit`
    from `/seo audit https://example.com`.
    """
    text = (REPO_ROOT / "skills" / "seo" / "SKILL.md").read_text(encoding="utf-8")
    invocation = next(line for line in text.splitlines() if line.startswith("**Invocation:**"))
    assert "$1" not in invocation
    assert "$2" not in invocation
    assert invocation.startswith("**Invocation:** `/seo $ARGUMENTS`")


def _section(text: str, heading: str, next_heading: str | None = None) -> str:
    start = text.index(heading)
    if next_heading is None:
        return text[start:]
    return text[start:text.index(next_heading, start)]


def _normalized_section(text: str, heading: str, next_heading: str | None = None) -> str:
    return " ".join(_section(text, heading, next_heading).lower().split())


def _assert_block_handling_rules(block: str) -> None:
    assert "403/503" in block
    assert "challenge" in block
    assert "stop all parallel requests to the host" in block
    assert "one slow re-request" in block
    assert "a few minutes" in block
    assert "never try to bypass a block" in block
    assert "user-agent changes" in block
    assert "proxies" in block
    assert "cookie replay" in block
    assert "site protection" in block
    assert "results partial" in block
    assert "non-200" in block
    assert "discard" in block
    assert "same ip" not in block
    assert "fresh session" not in block


def test_seo_audit_crawl_config_throttles_on_anti_bot_markers() -> None:
    text = (REPO_ROOT / "skills" / "seo-audit" / "SKILL.md").read_text(encoding="utf-8")
    crawl_cfg = _normalized_section(text, "## Crawl Configuration", "## Output Files")
    assert "anti-bot" in crawl_cfg
    assert "stop all parallel requests to the host" in crawl_cfg
    assert "1 concurrent request" in crawl_cfg
    assert "5+" in crawl_cfg
    assert "never try to bypass a block" in crawl_cfg
    assert "user-agent changes" in crawl_cfg
    assert "proxies" in crawl_cfg
    assert "cookie replay" in crawl_cfg
    assert "same ip" not in text.lower()
    assert "fresh session" not in text.lower()


def test_seo_audit_error_handling_guards_against_self_triggered_403() -> None:
    text = (REPO_ROOT / "skills" / "seo-audit" / "SKILL.md").read_text(encoding="utf-8")
    errors = _normalized_section(text, "## Error Handling")
    _assert_block_handling_rules(errors)


def test_seo_technical_guards_against_self_triggered_403() -> None:
    skill = (REPO_ROOT / "skills" / "seo-technical" / "SKILL.md").read_text(encoding="utf-8")
    crawlability = _normalized_section(skill, "### 1. Crawlability", "#### AI Crawler Management")
    errors = _normalized_section(skill, "## Error Handling")  # the last section
    agent_text = (REPO_ROOT / "agents" / "seo-technical.md").read_text(encoding="utf-8")
    fetching = _normalized_section(agent_text, "## Fetching pages", "## Persistence Contract")

    for block in (crawlability, errors, fetching):
        _assert_block_handling_rules(block)

    for full_text in (skill.lower(), agent_text.lower()):
        assert "same ip" not in full_text
        assert "fresh session" not in full_text


def test_seo_audit_delegation_brief_and_limits() -> None:
    """Standard F4 to F6 and issue #617: brief, fan-out limit, recheck, budget check."""
    text = (REPO_ROOT / "skills" / "seo-audit" / "SKILL.md").read_text(encoding="utf-8")
    delegation = _section(text, "## Delegation", "## Output Files")
    for field in ("Goal:", "Inputs:", "Limits:", "Done:", "Return:"):
        assert f"\n{field}" in delegation
    assert "findings/<name>.json" in delegation
    assert "at most 10 subagents at the same time" in delegation
    assert "10 or fewer HTML pages" in delegation
    security = _normalized_section(text, "## Security", "## Process")
    assert "recheck it yourself against `{domain}-audit/raw/`" in security
    budget = _normalized_section(text, "### DataForSEO budget", "## Output Files")
    order = [budget.index(w) for w in ("dataforseo_costs.py check", "a yes in the chat is not an approval", "dataforseo_costs.py log")]
    assert order == sorted(order)
    assert "before you delegate" in budget


def test_seo_audit_user_agent_rule_and_crawl_warnings() -> None:
    text = (REPO_ROOT / "skills" / "seo-audit" / "SKILL.md").read_text(encoding="utf-8")
    crawl = _normalized_section(text, "## Crawl Configuration", "## Delegation")
    assert "only for a site the user is authorised to audit" in crawl
    assert "no user-agent changes" in crawl
    assert "googlebot" not in crawl
    for field in ("queue_capped", "outlinks_capped", "empty_shell_warning", "crawl_blocked_reason"):
        assert field in crawl


def test_owned_skills_keep_security_first_and_stay_small() -> None:
    """The rule must sit where it survives a compaction: directly under the title."""
    for name in ("seo", "seo-audit", "seo-page"):
        text = (REPO_ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
        first = next(line for line in text.splitlines() if line.startswith("## "))
        assert first == "## Security", name
        assert text.count("## Security\n") == 1, name
        assert len(text) / 4 < 5000, name
        assert len(text.splitlines()) < 500, name
