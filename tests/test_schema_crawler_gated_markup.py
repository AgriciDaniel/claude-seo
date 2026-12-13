"""Regression guards for crawler-gated structured data guidance (issue #518).

Some platforms serve Product/Offer structured data only to verified
search-engine crawlers (checked by IP / reverse DNS), so browser fetches,
third-party validators, and spoofed Googlebot/YandexBot User-Agent headers see
navigation markup only.

The seo-schema skill and agent, seo-audit's Schema & Structured Data findings,
and seo-ecommerce's schema-completeness scoring must limit the "unverified"
result to cases with evidence of crawler gating (a vendor statement or blocked
or stripped responses, not a normal 200 page without schema), invoke
gsc_inspect.py via the portable claude-seo launcher as the automated check when
Search Console is configured and the Rich Results Test as the manual check,
preserve normal missing-schema handling on hosted stores without gating
evidence, clarify how the score treats unverified schema (seo-ecommerce
renormalizes its Overall Score; a full audit keeps the Schema row with a
null score for audit_score.py), and note that user-agent spoofing is not a substitute.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

SEO_SCHEMA_SKILL = REPO_ROOT / "skills" / "seo-schema" / "SKILL.md"
SEO_SCHEMA_AGENT = REPO_ROOT / "agents" / "seo-schema.md"
SEO_AUDIT_DELIVERABLES = (
    REPO_ROOT / "skills" / "seo-audit" / "references" / "audit-deliverables.md"
)
SEO_ECOMMERCE_SKILL = REPO_ROOT / "skills" / "seo-ecommerce" / "SKILL.md"
SEO_ECOMMERCE_AGENT = REPO_ROOT / "agents" / "seo-ecommerce.md"

UNVERIFIED_STATUS = "not visible to non-crawler fetches; unverified for crawlers"
GSC_INSPECT_CMD = (
    '"${claude_plugin_root}/scripts/claude-seo" run gsc_inspect.py '
    "<url> --domain <audited-domain> --json"
)

_POSITIVE_GATING_TRIGGER_RE = re.compile(
    r"(?<!not )(?<!without )(?<!regardless of )"
    r"\bonly (?:when|if|where)\b[^.;|\n]{0,60}\bevidence of (?:crawler[- ]?)?gating\b"
)
_NEGATED_GATING_TRIGGER_RE = re.compile(
    r"\b(?:even without|regardless of|whether or not there is)\s+"
    r"(?:any\s+)?(?:(?:crawler[- ]?)?gating evidence|evidence of (?:crawler[- ]?)?gating)\b"
)
_INVERTED_UNVERIFIED_RE = re.compile(
    r"\bwithout\s+(?:any\s+)?(?:(?:crawler[- ]?)?gating evidence"
    r"|evidence of (?:crawler[- ]?)?gating)"
    r"[^.;|\n]*\b(?:unverified|do not (?:report|score)"
    r"|not visible to non-crawler fetches)\b"
)
_VENDOR_EVIDENCE_RE = re.compile(
    r"\bvendor (?:statement|documentation|docs|notice)\b|\bstated bot-only\b"
)
_BLOCKED_RESPONSE_EVIDENCE_RE = re.compile(
    r"\bblocked or stripped responses?\b"
)
_NORMAL_200_EXCLUSION_RE = re.compile(
    r"\bnormal (?:http )?200 (?:page|response)s?\b"
)
_AUTOMATED_GSC_PAIRING_RE = re.compile(
    r"gsc_inspect\.py(?:(?!\bor\b|rich results test|manual check)[^.;|\n]){0,160}"
    r"\bautomated (?:live )?check\b"
    r"|\bautomated (?:live )?check\b"
    r"(?:(?!\bor\b|rich results test|manual check)[^.;|\n]){0,100}gsc_inspect\.py"
)
_GSC_CONFIG_PRECONDITION_RE = re.compile(
    r"\b(?:when|if) (?:google )?search console is configured\b"
)
_MANUAL_RRT_PAIRING_RE = re.compile(
    r"\brich results test\b"
    r"(?:(?!\bor\b|gsc_inspect\.py|automated check)[^.;|\n]){0,60}"
    r"\bmanual (?:live )?check\b"
    r"|\bmanual (?:live )?check\b"
    r"(?:(?!\bor\b|gsc_inspect\.py|automated check)[^.;|\n]){0,60}"
    r"\brich results test\b"
)
_SWAPPED_ROLES_RE = re.compile(
    r"gsc_inspect\.py(?:(?!\bor\b|rich results test|automated (?:live )?check)[^.;|\n]){0,160}"
    r"\bmanual (?:live )?check\b"
    r"|\bmanual (?:live )?check\b"
    r"(?:(?!\bor\b|rich results test|automated (?:live )?check)[^.;|\n]){0,100}gsc_inspect\.py"
    r"|\brich results test\b"
    r"(?:(?!\bor\b|gsc_inspect\.py|manual (?:live )?check)[^.;|\n]){0,60}"
    r"\bautomated (?:live )?check\b"
    r"|\bautomated (?:live )?check\b"
    r"(?:(?!\bor\b|gsc_inspect\.py|manual (?:live )?check)[^.;|\n]){0,60}"
    r"\brich results test\b"
)
_SPOOFING_NOT_SUBSTITUTE_RE = re.compile(
    r"\buser-agent spoofing is not a substitute\b"
)
_SPOOFING_POSITIVE_RE = re.compile(
    r"\buser-agent spoofing (?:is a|can be a|serves as a) substitute\b"
)
_WITHOUT_EVIDENCE_HOSTED_FALLBACK_RE = re.compile(
    r"\bwithout (?:(?:crawler[- ]?)?gating evidence|evidence of (?:crawler[- ]?)?gating)\b"
    r"[^.;|\n]*\bhosted stores?\b[^.;|\n]*"
    r"\b(?:report(?:ed)?|score(?:d)?|analyze page content)\b"
    r"|\bwithout (?:(?:crawler[- ]?)?gating evidence|evidence of (?:crawler[- ]?)?gating)\b"
    r"[^.;|\n]*\b(?:report(?:ed)?|score(?:d)?|analyze page content)\b"
    r"[^.;|\n]*\bhosted stores?\b"
    r"|\bnormal (?:http )?200 (?:page|response)s?\b[^.;|\n]*"
    r"\b(?:missing|absent)\b[^.;|\n]*\bhosted stores?\b"
    r"|\bnormal (?:http )?200 (?:page|response)s?\b[^.;|\n]*"
    r"\bhosted stores?\b[^.;|\n]*\b(?:missing|absent)\b"
)
_HOSTED_TARGET_NOUN = (
    r"(?:(?:a|an|any|all|every|most)\s+)?hosted\s+"
    r"(?:e-?commerce\s+)?(?:platforms?|stores?|storefronts?|sites?|shops?)"
)
_CLAUSE_NO_GATING = (
    r"(?:(?!without (?:crawler[- ]?)?gating evidence"
    r"|evidence of (?:crawler[- ]?)?gating)[^.;|()\n])"
)
_BLANKET_HOSTED_EXEMPTION_RE = re.compile(
    rf"\b{_HOSTED_TARGET_NOUN}\b"
    rf"{_CLAUSE_NO_GATING}{{0,160}}?"
    r"\b(?:(?<!not )(?<!never )unverified|downgrad\w+|do not (?:report|score)"
    r"|before (?:reporting|scoring)|verify)\b"
    rf"|\b(?:(?<!not )(?<!never )unverified|before (?:reporting|scoring)"
    r"|do not (?:report|score)|downgrad\w+)\b"
    rf"{_CLAUSE_NO_GATING}{{0,160}}?"
    rf"\b{_HOSTED_TARGET_NOUN}\b"
)
_RENORMALIZE_SCORE_RE = re.compile(
    r"\brenormaliz\w+ (?:its \d+% weight|overall score) across (?:the )?verified categories\b"
)
_UNMEASURED_SCHEMA_RE = re.compile(
    r"\bunverified, it is an unmeasured category: keep its row in `categories` "
    r"with weight 10 and `score: null` \(never `0`\)"
)
_HEADING_OR_TABLE_RE = re.compile(r"^#{1,6}\s|^\|")
_BLOCK_START_RE = re.compile(r"^#{1,6}\s|^(?:[-*+>]|\d+\.)\s|^\|")

CANONICAL_SAMPLE = (
    "Only when there is evidence of crawler gating (a vendor statement that "
    "markup is bot-only, or blocked or stripped responses such as HTTP "
    "403/429 challenges or bot-filtered shells, not a normal 200 page without "
    "schema), report "
    '"not visible to non-crawler fetches; unverified for crawlers" until '
    'verified with `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run '
    "gsc_inspect.py <url> --domain <audited-domain> --json` as the automated "
    "check (when Search Console is configured) or the Rich Results Test as "
    "the manual check. Without gating evidence, report missing markup "
    "normally even on hosted stores. User-agent spoofing is not a substitute."
)


def _norm(text: str) -> str:
    """Fold soft line wraps within blocks while preserving heading, list, and paragraph breaks."""
    text = text.lower().replace("\r\n", "\n")
    out_lines: list[str] = []
    for line in text.split("\n"):
        stripped = re.sub(r"[ \t]+", " ", line).strip()
        if not stripped:
            if out_lines and out_lines[-1] != "":
                out_lines.append("")
            continue
        is_new_block = bool(_BLOCK_START_RE.match(stripped))
        prev_is_single_line = bool(
            out_lines and out_lines[-1] and _HEADING_OR_TABLE_RE.match(out_lines[-1])
        )
        if not out_lines or out_lines[-1] == "" or is_new_block or prev_is_single_line:
            out_lines.append(stripped)
        else:
            out_lines[-1] = f"{out_lines[-1]} {stripped}"
    return "\n".join(line for line in out_lines if line != "")


def _section(text: str, heading: str, next_heading: str) -> str:
    start = text.index(heading)
    end = text.index(next_heading, start + len(heading))
    return _norm(text[start:end])


def _assert_crawler_gating_guidance(block: str) -> None:
    assert _POSITIVE_GATING_TRIGGER_RE.search(block), (
        "missing narrowed 'only when ... evidence of crawler gating' trigger"
    )
    assert not _NEGATED_GATING_TRIGGER_RE.search(block), (
        "gating trigger must not be negated"
    )
    assert not _INVERTED_UNVERIFIED_RE.search(block), (
        "missing-evidence branch must not report unverified"
    )
    assert _VENDOR_EVIDENCE_RE.search(block), (
        "missing vendor-statement gating evidence example"
    )
    assert _BLOCKED_RESPONSE_EVIDENCE_RE.search(block), (
        "missing blocked-or-stripped-response gating evidence example"
    )
    assert _NORMAL_200_EXCLUSION_RE.search(block), (
        "missing normal-200-page exclusion"
    )
    assert GSC_INSPECT_CMD in block, (
        "missing portable claude-seo gsc_inspect.py launcher command"
    )
    assert _AUTOMATED_GSC_PAIRING_RE.search(block), (
        "gsc_inspect.py must be paired with 'automated check'"
    )
    assert _GSC_CONFIG_PRECONDITION_RE.search(block), (
        "missing Search Console configuration precondition"
    )
    assert _MANUAL_RRT_PAIRING_RE.search(block), (
        "Rich Results Test must be paired with 'manual check'"
    )
    assert not _SWAPPED_ROLES_RE.search(block), (
        "automated and manual verification roles must not be swapped"
    )
    assert UNVERIFIED_STATUS in block, "missing canonical unverified status phrase"
    assert _SPOOFING_NOT_SUBSTITUTE_RE.search(block), (
        "missing 'user-agent spoofing is not a substitute' warning"
    )
    assert not _SPOOFING_POSITIVE_RE.search(block), (
        "user-agent spoofing must not be accepted as a substitute"
    )
    assert _WITHOUT_EVIDENCE_HOSTED_FALLBACK_RE.search(block), (
        "missing normal reporting/scoring rule for hosted stores without gating evidence"
    )
    assert not _BLANKET_HOSTED_EXEMPTION_RE.search(block), (
        "blanket hosted-store exemption must not remain in guidance"
    )


def test_seo_schema_detection_guards_against_crawler_gated_false_positives() -> None:
    raw = SEO_SCHEMA_SKILL.read_text(encoding="utf-8")
    detection = _section(raw, "## Detection", "## Validation")
    _assert_crawler_gating_guidance(detection)


def test_seo_schema_error_handling_mirrors_crawler_gated_caveat() -> None:
    raw = SEO_SCHEMA_SKILL.read_text(encoding="utf-8")
    error_handling = _section(raw, "## Error Handling", "## Security")
    _assert_crawler_gating_guidance(error_handling)


def test_seo_schema_agent_mirrors_crawler_gated_caveat() -> None:
    raw = SEO_SCHEMA_AGENT.read_text(encoding="utf-8")
    section = _section(raw, "### Crawler-Gated Markup:", "## Validation Checklist")
    _assert_crawler_gating_guidance(section)


def test_seo_audit_schema_category_mirrors_crawler_gated_caveat() -> None:
    raw = SEO_AUDIT_DELIVERABLES.read_text(encoding="utf-8")
    schema_section = _section(
        raw, "#### Schema & Structured Data findings", "### `ACTION-PLAN.md`"
    )
    _assert_crawler_gating_guidance(schema_section)
    assert "score visible non-gated schema normally" in schema_section
    # In a full audit an unverified Schema category is an unmeasured category:
    # its row stays with score null and audit_score.py rescales over the rest.
    assert _UNMEASURED_SCHEMA_RE.search(schema_section)


def test_seo_ecommerce_schema_scoring_mirrors_crawler_gated_caveat() -> None:
    raw = SEO_ECOMMERCE_SKILL.read_text(encoding="utf-8")
    scoring_table = _section(raw, "### Scoring", "## 2. Google Shopping Intelligence")
    assert "unverified only when evidence of crawler gating exists" in scoring_table
    assert _RENORMALIZE_SCORE_RE.search(scoring_table)

    scoring = _section(raw, "### Schema Scoring", "## Cross-Skill Integration")
    _assert_crawler_gating_guidance(scoring)
    assert "mark schema completeness as unverified rather than 0" in scoring
    assert _RENORMALIZE_SCORE_RE.search(scoring)

    error_handling = _section(raw, "## Error Handling", "## Output Template")
    _assert_crawler_gating_guidance(error_handling)


def test_seo_ecommerce_agent_mirrors_crawler_gated_caveat() -> None:
    raw = SEO_ECOMMERCE_AGENT.read_text(encoding="utf-8")
    priorities = _section(raw, "## Analysis Priorities", "## Output Format")
    _assert_crawler_gating_guidance(priorities)
    assert "leave schema unverified rather than 0" in priorities
    assert _RENORMALIZE_SCORE_RE.search(priorities)


def test_norm_preserves_heading_list_and_table_boundaries() -> None:
    raw = (
        "### Crawler-Gated Markup\n"
        "First wrapped\n"
        "paragraph line.\n"
        "## Next Heading\n"
        "- Bullet one\n"
        "  continued\n"
        "- Bullet two\n"
        "| Col A | Col B |\n"
        "Trailing paragraph."
    )
    assert _norm(raw) == (
        "### crawler-gated markup\n"
        "first wrapped paragraph line.\n"
        "## next heading\n"
        "- bullet one continued\n"
        "- bullet two\n"
        "| col a | col b |\n"
        "trailing paragraph."
    )


@pytest.mark.parametrize(
    "valid_sample",
    [
        CANONICAL_SAMPLE,
        # Multi-sentence split with normal HTTP 200 sentence and reversed evidence order
        (
            "Apply this only if there is evidence of gating (blocked or stripped "
            "responses, or a vendor documentation notice). A normal HTTP 200 page "
            "without schema on a hosted store is still reported as missing. When "
            "Google Search Console is configured for the site, run "
            '`"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run gsc_inspect.py '
            "<url> --domain <audited-domain> --json` as the automated check, or "
            "use the Rich Results Test as the manual live check; until then "
            'report "not visible to non-crawler fetches; unverified for crawlers". '
            "User-agent spoofing is not a substitute."
        ),
        # Concise without-evidence phrasing without 'even' and using 'schema'
        (
            "Only when evidence of crawler gating is present (vendor statement or "
            "blocked or stripped responses, not a normal 200 response), verify via "
            '`"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run gsc_inspect.py '
            "<url> --domain <audited-domain> --json` (automated check if Search "
            "Console is configured) or Rich Results Test (manual check), and "
            'report "not visible to non-crawler fetches; unverified for crawlers". '
            "Without evidence of crawler gating, report missing schema normally on "
            "hosted stores. User-agent spoofing is not a substitute."
        ),
        # Unrelated subsequent list item and ### heading without blank line must not bleed
        (
            "1. Schema completeness (score missing markup normally on hosted stores "
            "unless there is evidence of crawler gating)\n"
            "2. Image optimization -- verify alt text and WebP compression\n"
            "### Crawler-Gated Markup\n"
            + CANONICAL_SAMPLE
        ),
        # Semicolon-separated contrast sentence keeps missing-evidence and gated clauses distinct
        (
            "Without gating evidence, report missing schema normally on hosted stores; "
            "only when there is evidence of crawler gating (vendor statement or "
            "blocked or stripped responses, not a normal 200 page without schema), "
            'verify via `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run '
            "gsc_inspect.py <url> --domain <audited-domain> --json` as the automated "
            "check (when Search Console is configured) or the Rich Results Test as "
            'the manual check, and report "not visible to non-crawler fetches; '
            'unverified for crawlers". User-agent spoofing is not a substitute.'
        ),
    ],
)
def test_crawler_gating_helper_accepts_valid_paraphrases(valid_sample: str) -> None:
    _assert_crawler_gating_guidance(_norm(valid_sample))


@pytest.mark.parametrize(
    ("mutation_name", "mutated", "expected_match"),
    [
        # Additive negative-guard controls (all positive clauses remain intact;
        # each proves its dedicated negative regex fires with its own message).
        (
            "additive_swapped_automated_and_manual_roles",
            CANONICAL_SAMPLE
            + " Alternatively, run the Rich Results Test as the automated check "
            "or gsc_inspect.py as the manual check.",
            "automated and manual verification roles must not be swapped",
        ),
        (
            "additive_parenthetical_and_reversed_swapped_roles",
            CANONICAL_SAMPLE
            + " Alternatively, use Rich Results Test (automated check) "
            "or manual check: gsc_inspect.py.",
            "automated and manual verification roles must not be swapped",
        ),
        (
            "additive_negated_gating_trigger",
            CANONICAL_SAMPLE
            + " Even without evidence of crawler gating, treat missing Product "
            "schema cautiously.",
            "gating trigger must not be negated",
        ),
        (
            "additive_inverted_without_evidence_unverified",
            CANONICAL_SAMPLE
            + ' Without gating evidence, report "not visible to non-crawler '
            'fetches; unverified for crawlers".',
            "missing-evidence branch must not report unverified",
        ),
        (
            "additive_inverted_without_evidence_plain_unverified",
            CANONICAL_SAMPLE
            + " Without evidence of crawler gating, mark missing schema as unverified.",
            "missing-evidence branch must not report unverified",
        ),
        (
            "additive_positive_spoofing_clause",
            CANONICAL_SAMPLE
            + " User-agent spoofing can be a substitute in quick checks.",
            "user-agent spoofing must not be accepted as a substitute",
        ),
        (
            "subject_position_every_hosted_store_downgraded",
            CANONICAL_SAMPLE
            + " Every hosted store without Product markup is downgraded to unverified.",
            "blanket hosted-store exemption must not remain in guidance",
        ),
        (
            "subject_position_hosted_stores_marked_unverified",
            CANONICAL_SAMPLE
            + " Hosted stores without Product schema should be marked unverified.",
            "blanket hosted-store exemption must not remain in guidance",
        ),
        (
            "action_first_mark_unverified_on_hosted_stores",
            CANONICAL_SAMPLE
            + " Mark missing Product schema as unverified on hosted stores.",
            "blanket hosted-store exemption must not remain in guidance",
        ),
        (
            "action_first_do_not_score_on_hosted_stores",
            CANONICAL_SAMPLE
            + " Do not score missing Product schema as 0 on hosted stores.",
            "blanket hosted-store exemption must not remain in guidance",
        ),
        (
            "prepositional_rephrased_hosted_storefront_exemption",
            CANONICAL_SAMPLE
            + " On any hosted storefront, verify before reporting markup as absent.",
            "blanket hosted-store exemption must not remain in guidance",
        ),
        (
            "original_pr_blanket_hosted_platform_exemption",
            CANONICAL_SAMPLE
            + " Before reporting markup as absent on a hosted e-commerce "
            "platform, verify with a search-engine-operated fetcher.",
            "blanket hosted-store exemption must not remain in guidance",
        ),
        # Replacement controls (verify each positive semantic guard fires with
        # its exact message when a required invariant is removed or replaced).
        (
            "replacement_swapped_roles_drops_automated_pairing",
            CANONICAL_SAMPLE.replace(
                '`"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run '
                "gsc_inspect.py <url> --domain <audited-domain> --json` "
                "as the automated check (when Search Console is configured) "
                "or the Rich Results Test as the manual check",
                "the Rich Results Test as the automated check or "
                '`"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run '
                "gsc_inspect.py <url> --domain <audited-domain> --json` "
                "as the manual check (when Search Console is configured)",
            ),
            "gsc_inspect.py must be paired with 'automated check'",
        ),
        (
            "replacement_bare_gsc_inspect_without_launcher",
            CANONICAL_SAMPLE.replace(
                '`"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run '
                "gsc_inspect.py <url> --domain <audited-domain> --json`",
                "`gsc_inspect.py`",
            ),
            "missing portable claude-seo gsc_inspect.py launcher command",
        ),
        (
            "replacement_missing_gsc_precondition",
            CANONICAL_SAMPLE.replace(
                " (when Search Console is configured)",
                "",
            ),
            "missing Search Console configuration precondition",
        ),
        (
            "replacement_missing_normal_200_distinction",
            CANONICAL_SAMPLE.replace(
                ", not a normal 200 page without schema",
                "",
            ),
            "missing normal-200-page exclusion",
        ),
    ],
)
def test_crawler_gating_helper_rejects_synthetic_mutations(
    mutation_name: str, mutated: str, expected_match: str
) -> None:
    assert mutated != CANONICAL_SAMPLE, mutation_name
    with pytest.raises(AssertionError, match=re.escape(expected_match)):
        _assert_crawler_gating_guidance(_norm(mutated))
