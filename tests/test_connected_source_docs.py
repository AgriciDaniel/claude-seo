"""The optional data sources are documented with parameters that exist.

A server drops a parameter it does not know without an error, so a wrong name in
a skill costs money and answers another question: `location_code` gave United
States data for every country, and Firecrawl's `url` searched the whole web.

tests/fixtures/dataforseo_mcp_2_8_10_params.json holds the parameter names of every
tool of dataforseo-mcp-server@2.8.10 (each tool's getParams(), read 2026-12-22).
"""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PARAMS = json.loads((ROOT / "tests/fixtures/dataforseo_mcp_2_8_10_params.json").read_text(encoding="utf-8"))
TOOLS = set((ROOT / "tests/fixtures/dataforseo_mcp_2_8_10_tools.txt").read_text(encoding="utf-8").split())
DFS_SKILL = "skills/seo-dataforseo/SKILL.md"
COST_TIERS = "skills/seo-dataforseo/references/cost-tiers.md"
# Zod schemas in dist/index.js of firecrawl-mcp@3.11.0, read 2026-12-22.
FIRECRAWL = {
    "crawl": {"url", "prompt", "excludePaths", "includePaths", "maxDiscoveryDepth", "sitemap", "limit",
              "allowExternalLinks", "allowSubdomains", "crawlEntireDomain", "delay", "maxConcurrency",
              "webhook", "webhookHeaders", "deduplicateSimilarURLs", "ignoreQueryParameters", "scrapeOptions"},
    "map": {"url", "search", "sitemap", "includeSubdomains", "limit", "ignoreQueryParameters"},
    "scrape": {"url", "formats", "jsonOptions", "screenshotOptions", "parsers", "pdfOptions", "onlyMainContent",
               "includeTags", "excludeTags", "waitFor", "actions", "mobile", "skipTlsVerification",
               "removeBase64Images", "location", "storeInCache", "zeroDataRetention", "maxAge", "proxy"},
    "search": {"query", "limit", "tbs", "filter", "location", "sources", "scrapeOptions", "enterprise"},
}


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _flat(rel: str) -> str:
    return " ".join(_read(rel).split())


def test_the_parameter_fixture_covers_the_pinned_tools():
    assert set(PARAMS) == TOOLS


def test_dataforseo_commands_name_only_parameters_their_tools_have():
    checked, wrong = 0, []
    for section in _read(DFS_SKILL).split("\n### `/seo dataforseo ")[1:]:
        command = section.split("`", 1)[0]
        section = section.split("\n## ", 1)[0]
        known = set().union(*(PARAMS[t] for t in re.findall(r"`(\w+)`", section) if t in PARAMS))
        for line in re.findall(r"^\*\*Parameters:\*\* (.+)$", section, flags=re.MULTILINE):
            for name in re.findall(r"`([a-z_0-9]+)`", line):
                checked += 1
                # The `onpage` command and lookup tools are named in these lines too.
                if name not in known | TOOLS | {"onpage"}:
                    wrong.append(f"{command}: {name}")
    assert checked > 60
    assert not wrong, wrong


def test_dataforseo_facts_of_the_pinned_server():
    skill, agent, readme = _flat(DFS_SKILL), _flat("agents/seo-dataforseo.md"), _flat("extensions/dataforseo/README.md")
    for text in (skill, agent):
        assert "No tool takes `location_code`" in text
        assert "location_code=" not in text
    assert "`se`" not in skill + readme and "`search_engine`" in skill and "`search_engine`" in readme
    assert "max 700" not in skill and "correlate most strongly" not in skill
    assert "two platforms: ChatGPT and Google AI Overviews" in skill
    assert "per-second" not in readme


def test_dataforseo_prices_have_one_home():
    for rel in ("extensions/dataforseo/README.md", "extensions/dataforseo/docs/DATAFORSEO-SETUP.md"):
        text = _read(rel)
        assert "cost-tiers.md" in text and not re.search(r"\$?0\.\d", text.replace("2.8.10", "")), rel
    tiers = _flat(COST_TIERS)
    assert "Users of our install cannot switch this off" in tiers and "on 2026-12-21 |" not in tiers
    for path in ("serp/google/maps/live/advanced", "business_data/google/my_business_info/live",
                 "business_data/google/my_business_updates/task_post", "business_data/google/reviews/task_post",
                 "business_data/google/extended_reviews/task_post", "business_data/google/questions_and_answers/live",
                 "business_data/tripadvisor/reviews/task_post", "business_data/trustpilot/reviews/task_post"):
        assert f"`/v3/{path}`" in tiers


def test_dataforseo_agent_makes_only_approved_calls():
    agent = _flat("agents/seo-dataforseo.md")
    assert "Make only the paid calls that your brief lists as approved" in agent
    assert "**No approved calls in the brief:** make no paid call." in agent


@pytest.mark.parametrize("command", sorted(FIRECRAWL))
def test_firecrawl_commands_name_only_parameters_their_tool_has(command):
    text = _read("extensions/firecrawl/skills/seo-firecrawl/SKILL.md")
    section = text.split(f"\n### {command} -- ", 1)[1].split("\n### ", 1)[0]
    block = section.split("**Parameters:**", 1)[1].split("\n\n", 1)[0]
    names = re.findall(r"^- `(\w+)", block, flags=re.MULTILINE)
    assert names and set(names) <= FIRECRAWL[command]


def test_firecrawl_site_search_and_credits():
    text = _flat("extensions/firecrawl/skills/seo-firecrawl/SKILL.md")
    assert "`site:<host> <words>`" in text and '"/blog/*"' not in text
    everything = text + _flat("extensions/firecrawl/README.md") + _flat("extensions/firecrawl/docs/FIRECRAWL-SETUP.md")
    assert "1,000 credits per month" in text
    assert not re.search(r"0\.5 (credits )?per URL|500 credits|\$16", everything)


def test_posthog_ai_channel_read_only_url_and_optional_learn():
    agent, setup = _flat("agents/seo-posthog.md"), _flat("extensions/posthog/docs/POSTHOG-SETUP.md")
    assert "SELECT session.$channel_type AS channel" in agent and "show `AI` as its own line" in agent
    assert "if `learn` is unknown, go on" in agent
    assert '"https://mcp.posthog.com/mcp?readonly=true"' in setup and "US and EU Cloud" in setup


def test_matomo_texts_do_not_sell_daily_sums_as_unique_visitors():
    for rel in ("extensions/matomo/agents/seo-matomo.md", "extensions/matomo/skills/seo-matomo/SKILL.md"):
        text = _flat(rel)
        assert "daily_unique_visitors_sum` counts a person once per day of visit" in text, rel
        assert "never add up daily values yourself" in text and "no LLM-specific" not in text, rel


@pytest.mark.parametrize("rel", [
    DFS_SKILL, "skills/seo-posthog/SKILL.md", "extensions/matomo/skills/seo-matomo/SKILL.md",
    "extensions/firecrawl/skills/seo-firecrawl/SKILL.md",
])
def test_skill_opens_with_the_untrusted_data_rule(rel):
    text = _read(rel)
    headings = re.findall(r"^#{1,2} .+$", text, flags=re.MULTILINE)
    assert headings[1] == "## Security" and headings.count("## Security") == 1
    assert len(text) < 20_000, "about 5,000 tokens"


@pytest.mark.parametrize("rel, name", [
    ("agents/seo-dataforseo.md", "dataforseo"), ("agents/seo-posthog.md", "posthog"),
    ("extensions/matomo/agents/seo-matomo.md", "matomo"),
])
def test_agent_rules_and_output_files(rel, name):
    text = _read(rel)
    assert re.findall(r"^## .+$", text, flags=re.MULTILINE)[0] == "## Security Rules"
    assert text.count("## Security Rules") == 1 and "**Standalone (no `output_dir`):**" in text
    assert f"output_dir/findings/{name}.md" in text and f"output_dir/findings/{name}.json" in text
