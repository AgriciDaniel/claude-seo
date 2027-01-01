"""Layer-1 CI tests for Phase 3 compaction hardening of oversized skills."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

COMPACTION_CUTLINE_BYTES = 19_000
CRITICAL_RULE_WINDOW_CHARS = 15_000
REF_PATTERN = re.compile(r"(?:\$\{CLAUDE_PLUGIN_ROOT\}/skills/[^/]+/)?references/[\w.-]+\.md")


@pytest.mark.parametrize(
    ("rel", "max_bytes"),
    [
        ("skills/seo-publish/SKILL.md", COMPACTION_CUTLINE_BYTES),
        ("skills/seo-local/SKILL.md", 18_500),
        ("skills/seo-google/SKILL.md", 18_500),
        ("skills/seo-hreflang/SKILL.md", 14_500),
    ],
)
def test_hardened_skills_stay_below_compaction_byte_budget(rel: str, max_bytes: int) -> None:
    path = ROOT / rel
    size = len(path.read_text(encoding="utf-8").encode("utf-8"))  # a Windows checkout adds a byte per line
    assert size < max_bytes, f"{rel} is {size} bytes (limit < {max_bytes})"


def test_seo_publish_critical_bans_appear_upfront() -> None:
    text = (ROOT / "skills/seo-publish/SKILL.md").read_text(encoding="utf-8")
    first_60 = " ".join("\n".join(text.splitlines()[:60]).split())
    head_4k = " ".join(text[:4_000].split())

    for window_name, flat in (("first 60 lines", first_60), ("first 4,000 chars", head_4k)):
        assert (
            "never run the `approve` command yourself, and never use `git push` or `gh pr create`; "
            "push and PR go only through `publish_pr.py` with an approved plan."
        ) in flat, window_name
        assert "A yes in the chat is not an approval." in flat, window_name
        assert (
            "CMS drafts only: never publish, schedule, set live, or edit live posts in a CMS"
        ) in flat, window_name
        assert (
            "Never read, ask for, log or commit secrets, tokens, CMS passwords or `.env` values."
        ) in flat, window_name


def test_seo_local_cost_and_location_hard_stops_appear_within_window() -> None:
    text = (ROOT / "skills/seo-local/SKILL.md").read_text(encoding="utf-8")
    head_12k = " ".join(text[:12_000].split())

    for needle in (
        'Before any DataForSEO MCP call, run `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run dataforseo_costs.py check',
        '"Cost Guardrails" in `${CLAUDE_PLUGIN_ROOT}/skills/seo-dataforseo/SKILL.md`',
        "a yes in the chat is not an approval",
        "WARNING at 30+ location pages**: enforce 60%+ unique, non-swappable content per page.",
        "HARD STOP at 50+ location pages**: require explicit user justification before continuing.",
    ):
        assert needle in head_12k, f"missing from first 12,000 chars: {needle}"


def test_seo_google_critical_notes_and_reports_appear_within_window() -> None:
    text = (ROOT / "skills/seo-google/SKILL.md").read_text(encoding="utf-8")
    head_4k = " ".join(text[:4_000].split())
    head_15k = " ".join(text[:CRITICAL_RULE_WINDOW_CHARS].split())

    assert (
        "Never read `~/.config/claude-seo/google-api.json` directly or put an API key in a URL query string"
    ) in head_4k

    for needle in (
        "INP replaced FID on March 12, 2024. Never reference FID.",
        "CrUX 404 = insufficient traffic, not an auth error.",
        "CrUX data unavailable (404)",
        "Suggest PSI lab data as fallback.",
        "`--type cwv-audit --data data.json` for `pagespeed_check.py`, `--type gsc-performance` for `gsc_query.py`, or `--type indexation` for `gsc_inspect.py`",
        "--output-dir {domain}-audit/",
        "Every single or batch call writes a plan; nothing is sent before user approval.",
        "every run writes a plan for user approval first.",
        "--text-file <file>",
    ):
        assert needle in head_15k, f"missing from first 15,000 chars: {needle}"


@pytest.mark.parametrize(
    ("skill_rel", "ref_rel"),
    [
        ("skills/seo-publish/SKILL.md", "references/framework-layouts.md"),
        ("skills/seo-local/SKILL.md", "references/local-verticals.md"),
        ("skills/seo-hreflang/SKILL.md", "references/xml-sitemap-example.md"),
    ],
)
def test_new_reference_files_exist_and_are_linked_from_parent_skill(
    skill_rel: str, ref_rel: str
) -> None:
    skill_path = ROOT / skill_rel
    ref_path = skill_path.parent / ref_rel
    assert ref_path.is_file(), f"missing reference file: {ref_path}"
    assert ref_rel in skill_path.read_text(encoding="utf-8"), (
        f"{skill_rel} must link directly to {ref_rel}"
    )


@pytest.mark.parametrize(
    "skill_rel",
    [
        "skills/seo-publish/SKILL.md",
        "skills/seo-local/SKILL.md",
        "skills/seo-google/SKILL.md",
        "skills/seo-hreflang/SKILL.md",
    ],
)
def test_every_reference_mention_in_hardened_skills_resolves(skill_rel: str) -> None:
    skill_path = ROOT / skill_rel
    text = skill_path.read_text(encoding="utf-8")
    mentions = REF_PATTERN.findall(text)
    assert mentions, f"expected reference links in {skill_rel}"
    missing = []
    for raw_ref in mentions:
        if raw_ref.startswith("${CLAUDE_PLUGIN_ROOT}/"):
            target = ROOT / raw_ref.split("${CLAUDE_PLUGIN_ROOT}/", 1)[1]
        else:
            target = skill_path.parent / raw_ref
        if not target.is_file():
            missing.append((raw_ref, str(target)))
    assert not missing, f"dead reference links in {skill_rel}: {missing}"


def test_seo_google_links_every_local_reference_file() -> None:
    skill_path = ROOT / "skills/seo-google/SKILL.md"
    text = skill_path.read_text(encoding="utf-8")
    expected = {f"references/{p.name}" for p in (skill_path.parent / "references").glob("*.md")}
    assert len(expected) == 12
    linked_local = {
        m for m in REF_PATTERN.findall(text) if not m.startswith("${CLAUDE_PLUGIN_ROOT}/")
    }
    assert linked_local == expected


def test_hreflang_xml_sitemap_example_is_reciprocal() -> None:
    doc = (ROOT / "skills/seo-hreflang/references/xml-sitemap-example.md").read_text(
        encoding="utf-8"
    )
    xml_blocks = re.findall(r"```xml\n(.*?)```", doc, flags=re.DOTALL)
    assert xml_blocks, "expected at least one XML block"
    locs: set[str] = set()
    hrefs: set[str] = set()
    per_url_hrefs: list[set[str]] = []
    for block in xml_blocks:
        root = ET.fromstring(block)
        for url_el in root.findall(".//{*}url"):
            loc = url_el.findtext("{*}loc")
            assert loc, "every <url> entry must have a <loc>"
            locs.add(loc)
            entry_hrefs = {
                link.attrib["href"] for link in url_el.findall("{*}link") if "href" in link.attrib
            }
            assert loc in entry_hrefs, f"missing self-referencing hreflang for {loc}"
            hrefs.update(entry_hrefs)
            per_url_hrefs.append(entry_hrefs)
    assert locs == hrefs, f"non-reciprocal sitemap alternates: missing loc {sorted(hrefs - locs)}"
    assert all(entry == hrefs for entry in per_url_hrefs)
