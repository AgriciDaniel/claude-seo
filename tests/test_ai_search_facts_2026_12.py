"""AI search and agent facts, compared with the vendors' pages on 2026-12-23."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import agentic_check as ac  # noqa: E402
import agentic_fix as af  # noqa: E402
import indexnow_submit  # noqa: E402

GEO = ROOT / "skills/seo-geo/references"
AGENTIC = ROOT / "skills/seo-agentic/references"


def _flat(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def _row(path: Path, start: str) -> str:
    (row,) = [line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith(start)]
    return row


# --- llms.txt v2.1, https://llmstxt.org/changes.html

V21 = """# Title

> Optional description goes here

Base URL: https://example.com/docs{slash}

Optional details go here

### Optional subheading

More guidance goes here

## Section name

Optional short summary of what this section covers.

- [Link title](page.md): Optional link details
{extra}
## External resources

- [External title](https://other.example/guide.md): details
"""


@pytest.mark.parametrize("slash", ["", "/"])
def test_the_example_of_version_2_1_gets_no_note(slash: str) -> None:
    text = V21.format(slash=slash, extra="")
    assert ac.llms_format_notes(text, base_url="https://example.com/llms.txt")["format_notes"] == []


def test_duplicates_are_found_through_the_base_url() -> None:
    text = V21.format(slash="", extra="- [Same](https://example.com/docs/page.md): same page\n")
    found = ac.llms_format_notes(text, base_url="https://example.com/llms.txt")["format_notes"]
    assert [note["id"] for note in found] == ["duplicate-link"]


@pytest.mark.parametrize("line", ["Base URL: /docs/", "Base URL: ftp://example.com/", "Base URL: http://[bad/"])
def test_a_base_url_that_is_no_web_address_is_reported_and_not_used(line: str) -> None:
    text = f"# T\n\n> S\n\n{line}\n\n## Docs\n- [A](a.md): a\n"
    found = ac.llms_format_notes(text, base_url="https://example.com/llms.txt")["format_notes"]
    assert [(note["id"], note["line"]) for note in found] == [("invalid-url", 5), ("relative-url", 8)]


def test_a_base_url_counts_only_in_the_top_section() -> None:
    text = "# T\n\n> S\n\n## Docs\nBase URL: https://example.com/docs/\n- [A](a.md): a\n"
    assert [n["id"] for n in ac.llms_format_notes(text)["format_notes"]] == ["relative-url"]


# --- robots.txt: the bots that decide the most important rows


def _robots(text: str) -> tuple[dict, dict]:
    record = {"url": "u", "status": 200, "headers": {}, "text": text, "error": None,
              "final_url": "https://e.test/robots.txt"}
    with patch.object(ac, "fetch", return_value=record):
        checks, data = ac.audit_robots("https://e.test")
    return {c["id"]: c for c in checks}, {a["token"]: a for a in data["agents"]}


def test_a_blocked_googlebot_is_reported() -> None:
    checks, agents = _robots("User-agent: Googlebot\nDisallow: /\n\nUser-agent: *\nAllow: /\n")
    assert agents["Googlebot"]["root_allowed"] is False and agents["Bingbot"]["root_allowed"] is True
    assert "Googlebot" in checks["robots-ai-groups"]["evidence"]["search_crawlers_blocked_at_root"]
    assert checks["robots-ai-groups"]["status"] == "warn"


def test_applebot_follows_googlebot_when_it_has_no_group() -> None:
    """https://support.apple.com/en-us/119829"""
    blocked = "User-agent: Googlebot\nDisallow: /\n\nUser-agent: *\nAllow: /\n"
    assert _robots(blocked)[1]["Applebot"]["root_allowed"] is False
    assert _robots(blocked + "\nUser-agent: Applebot\nAllow: /\n")[1]["Applebot"]["root_allowed"] is True


@pytest.mark.parametrize("bot", ["Bingbot", "Applebot", "DuckAssistBot", "OAI-SearchBot"])
def test_every_blocked_search_bot_is_reported(bot: str) -> None:
    checks, _ = _robots(f"User-agent: {bot}\nDisallow: /\n\nUser-agent: *\nAllow: /\n")
    assert checks["robots-ai-groups"]["evidence"]["search_crawlers_blocked_at_root"] == [bot]
    assert checks["robots-ai-groups"]["status"] == "warn"


def test_applebot_shows_the_star_group_when_googlebot_has_none() -> None:
    assert _robots("User-agent: *\nAllow: /\n")[1]["Applebot"]["group"] == "star"


@pytest.mark.parametrize("bot", ["Googlebot", "Bingbot", "Applebot"])
def test_a_plain_search_crawler_group_is_no_ai_policy(bot: str) -> None:
    checks, _ = _robots(f"User-agent: {bot}\nDisallow: /cart\n\nUser-agent: *\nAllow: /\n")
    assert checks["robots-ai-groups"]["status"] == "info"
    assert checks["robots-ai-groups"]["evidence"]["named_groups"] == []


def test_the_script_and_the_table_name_the_same_bots() -> None:
    table = (GEO / "ai-crawlers.md").read_text(encoding="utf-8")
    rows = set(re.findall(r"^\| ([A-Za-z-]+) \| (?!Vendor)[A-Z]", table, re.M))
    assert rows <= {token for token, *_ in ac.AI_AGENTS}


def test_a_robots_file_over_googles_limit_is_reported() -> None:
    """"Content which is after the maximum file size is ignored" (500 KiB)."""
    rule = "User-agent: *\nDisallow: /a\n"
    full = rule + "#" * (500 * 1024 - len(rule))
    assert "robots-size" not in _robots(full)[0], "exactly 512,000 bytes is still read"
    check = _robots(full + "#")[0]["robots-size"]
    assert check["status"] == "warn" and "500 KiB" in check["fix"]


# --- robots.txt drafts and Microsoft's old tags


@pytest.mark.parametrize("preference", ["allow", "disallow"])
def test_a_drafted_training_preference_names_microsofts_side_effect(tmp_path, capsys, monkeypatch, preference) -> None:
    source = tmp_path / "robots.txt"
    source.write_text("User-agent: *\nAllow: /\n", encoding="utf-8")
    base = ["agentic_fix.py", "robots", "--file", str(source), "--json"]
    monkeypatch.setattr(sys, "argv", [*base, "--training-preference", preference])
    af.main()
    result = json.loads(capsys.readouterr().out)
    assert "noarchive" in result["warning"] and "2027-02-01" in result["warning"]
    monkeypatch.setattr(sys, "argv", base)
    af.main()
    assert "warning" not in json.loads(capsys.readouterr().out)


def test_a_drafted_llms_txt_has_no_optional_section() -> None:
    """v2.1: "The Optional section convention has been dropped"."""
    draft = af.draft_llms_txt("https://example.com/", "<title>Shop</title><nav><a href='/a'>A</a></nav>")
    assert "## Optional" not in draft and draft.count("\n## ") == 2


# --- IndexNow keys


@pytest.mark.parametrize("key", ["abc_12345", "abcd 1234", "schlüssel1", "a" * 7, "a" * 129, "abcd1234\n"])
def test_a_key_outside_the_specification_is_refused_before_any_plan(key: str) -> None:
    result = indexnow_submit.submit(
        host="example.com", key=key, key_location="https://example.com/k.txt", urls=["https://example.com/a"])
    assert result["ok"] is False and "key must be" in result["error"]


def test_the_key_rule_is_the_same_everywhere() -> None:
    paths = [ROOT / "skills/seo-bing/SKILL.md", ROOT / "scripts/indexnow_submit.py",
             *(ROOT / "extensions/bing-webmaster").rglob("*.*")]
    for path in paths:
        text = path.read_text(encoding="utf-8")
        assert "32+ char" not in text and "Any random string" not in text, path


# --- facts in the references


def test_study_rows_say_what_the_studies_say() -> None:
    text = _flat(GEO / "ai-search-studies.md")
    assert "3 times more often" not in text and "216,524 pages" in text
    assert "0.266" in text and "0.285" in text and "0.326" in text
    assert "no Google page found" not in text
    row = _row(GEO / "llmstxt-evidence.md", "| **SE Ranking**")
    assert "10.13%" in row and "only one" not in row


def test_the_favorites_button_is_an_attribute() -> None:
    text = _flat(GEO / "google-and-bing-controls.md")
    assert "button class" not in text and "<div google-favorites-btn>" in text


def test_crawler_rows() -> None:
    table = GEO / "ai-crawlers.md"
    assert "no IP list" in _row(table, "| MistralAI-Training |")
    assert "foundation models" in _row(table, "| Google-Extended |")
    assert "not used for training" in _row(table, "| DuckAssistBot |")
    assert "`meta-externalads` (Meta) check ad landing pages" not in _flat(table)


def test_agent_standards() -> None:
    assert "v1.0" in _row(AGENTIC / "vendor-matrix.md", "| ARD |")
    assert "2026-12-22" in _row(AGENTIC / "webmcp.md", "| Spec |")
    text = _flat(AGENTIC / "discovery-and-markdown.md")
    assert "Base URL:" in text and "v2.1" in text
