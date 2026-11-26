"""Regression guards for crawler-gated structured data guidance (issue #518).

Some platforms serve Product/Offer structured data only to verified
search-engine crawlers (checked by IP / reverse DNS), so browser fetches,
third-party validators, and spoofed Googlebot/YandexBot User-Agent headers see
navigation markup only.

The seo-schema skill and agent, seo-audit's Schema & Structured Data section,
and seo-ecommerce's schema-completeness scoring must limit the "unverified"
result to cases with evidence of crawler gating (a vendor statement or blocked
or stripped responses, not a normal 200 page without schema), invoke
gsc_inspect.py via the portable claude-seo launcher as the automated check when
Search Console is configured and the Rich Results Test as the manual check,
preserve normal missing-schema handling on hosted stores without gating
evidence, and note that user-agent spoofing is not a substitute.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

SEO_SCHEMA_SKILL = REPO_ROOT / "skills" / "seo-schema" / "SKILL.md"
SEO_SCHEMA_AGENT = REPO_ROOT / "agents" / "seo-schema.md"
SEO_AUDIT_SKILL = REPO_ROOT / "skills" / "seo-audit" / "SKILL.md"
SEO_ECOMMERCE_SKILL = REPO_ROOT / "skills" / "seo-ecommerce" / "SKILL.md"
SEO_ECOMMERCE_AGENT = REPO_ROOT / "agents" / "seo-ecommerce.md"

UNVERIFIED_STATUS = "not visible to non-crawler fetches; unverified for crawlers"
GSC_INSPECT_CMD = (
    '"${claude_plugin_root}/scripts/claude-seo" run gsc_inspect.py '
    "<url> --domain <audited-domain> --json"
)

_POSITIVE_GATING_TRIGGER_RE = re.compile(
    r"(?<!not )(?<!without )(?<!regardless of )"
    r"\bonly when there is evidence of crawler gating\b"
)
_NEGATED_GATING_TRIGGER_RE = re.compile(
    r"\b(?:even without|without|regardless of|whether or not there is)\s+"
    r"(?:any\s+)?evidence of crawler gating\b"
)
_INVERTED_UNVERIFIED_RE = re.compile(
    r"\b(?:even\s+)?without\s+(?:crawler\s+)?"
    r"(?:gating\s+evidence|evidence\s+of\s+(?:crawler\s+)?gating)"
    r"[^.;|]*\bunverified\b"
)
_EVIDENCE_EXAMPLES_RE = re.compile(
    r"evidence of crawler gating[^.;|]*vendor statement[^.;|]*"
    r"blocked or stripped responses[^.;|]*normal 200 page"
)
_AUTOMATED_GSC_CHECK_RE = re.compile(
    r"`?"
    + re.escape(GSC_INSPECT_CMD)
    + r"`?\s+as the automated check\s+"
    r"\(?when search console is configured for the site\)?"
)
_MANUAL_RRT_CHECK_RE = re.compile(
    r"\brich results test\s+as the manual check\b"
)
_SWAPPED_ROLES_RE = re.compile(
    r"gsc_inspect\.py(?:(?!rich results test)[^.;|])*?\bas the manual check\b"
    r"|\brich results test\s+as the automated check\b"
)
_SPOOFING_NOT_SUBSTITUTE_RE = re.compile(
    r"\buser-agent spoofing is not a substitute\b"
)
_SPOOFING_POSITIVE_RE = re.compile(
    r"\buser-agent spoofing (?:is a|can be a|serves as a) substitute\b"
)
_WITHOUT_EVIDENCE_HOSTED_FALLBACK_RE = re.compile(
    r"\bwithout gating evidence,\s*(?:"
    r"(?:report|score) missing (?:product )?markup normally even on hosted stores"
    r"|including on hosted stores,\s*(?:report that no json-ld|analyze page content)"
    r")\b"
)
_HOSTED_TARGET_NOUN = (
    r"(?:a\s+|an\s+|any\s+|all\s+|every\s+)?hosted\s+"
    r"(?:e-?commerce\s+)?(?:platforms?|stores?|storefronts?|sites?|shops?)"
)
_BLANKET_HOSTED_EXEMPTION_RE = re.compile(
    rf"\b(?:on|for|across)\s+{_HOSTED_TARGET_NOUN}\b"
    r"(?!\s+without gating evidence)"
    r"[^.;|]*?(?:\bunverified\b|\bdo not report\b|\bbefore reporting\b"
    r"|\bbefore scoring\b|\bverify\b)"
    rf"|\bbefore (?:reporting|scoring)\b[^.;|]*?"
    rf"\b(?:on|for|across)\s+{_HOSTED_TARGET_NOUN}\b"
)

CANONICAL_SAMPLE = (
    "Only when there is evidence of crawler gating (a vendor statement that "
    "markup is bot-only, or blocked or stripped responses such as HTTP "
    "403/429 challenges or bot-filtered shells, not a normal 200 page that "
    "renders content without schema), report "
    '"not visible to non-crawler fetches; unverified for crawlers" until '
    'verified with `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run '
    "gsc_inspect.py <url> --domain <audited-domain> --json` as the automated "
    "check (when Search Console is configured for the site) or the Rich "
    "Results Test as the manual check (or another search engine's equivalent). "
    "Without gating evidence, report missing markup normally even on hosted "
    "stores. User-agent spoofing is not a substitute."
)


def _norm(text: str) -> str:
    """Collapse whitespace runs so prose rewraps do not break assertions."""
    return re.sub(r"\s+", " ", text).lower()


def _section(text: str, heading: str, next_heading: str) -> str:
    start = text.index(heading)
    end = text.index(next_heading, start + len(heading))
    return _norm(text[start:end])


def _assert_crawler_gating_guidance(block: str) -> None:
    assert _POSITIVE_GATING_TRIGGER_RE.search(block), (
        "missing narrowed 'only when there is evidence of crawler gating' trigger"
    )
    assert not _NEGATED_GATING_TRIGGER_RE.search(block), (
        "gating trigger must not be negated"
    )
    assert not _INVERTED_UNVERIFIED_RE.search(block), (
        "missing-evidence branch must not report unverified"
    )
    assert _EVIDENCE_EXAMPLES_RE.search(block), (
        "missing gating evidence examples or normal-200 exclusion"
    )
    assert _AUTOMATED_GSC_CHECK_RE.search(block), (
        "gsc_inspect.py launcher command must be paired with 'as the automated "
        "check' and the Search Console configuration precondition"
    )
    assert _MANUAL_RRT_CHECK_RE.search(block), (
        "Rich Results Test must be paired with 'as the manual check'"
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
        "missing explicit normal reporting/scoring rule for hosted stores "
        "without gating evidence"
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
    raw = SEO_AUDIT_SKILL.read_text(encoding="utf-8")
    schema_section = _section(raw, "### Schema & Structured Data", "### Performance")
    _assert_crawler_gating_guidance(schema_section)


def test_seo_ecommerce_schema_scoring_mirrors_crawler_gated_caveat() -> None:
    raw = SEO_ECOMMERCE_SKILL.read_text(encoding="utf-8")
    scoring_table = _section(raw, "### Scoring", "## 2. Google Shopping Intelligence")
    assert "unverified only when evidence of crawler gating exists" in scoring_table
    assert (
        "renormalize overall score across verified categories" in scoring_table
    )

    scoring = _section(raw, "### Schema Scoring", "## Cross-Skill Integration")
    _assert_crawler_gating_guidance(scoring)
    assert "mark schema completeness as unverified rather than 0" in scoring
    assert (
        "renormalize overall score across the verified categories" in scoring
    )

    error_handling = _section(raw, "## Error Handling", "## Output Template")
    _assert_crawler_gating_guidance(error_handling)


def test_seo_ecommerce_agent_mirrors_crawler_gated_caveat() -> None:
    raw = SEO_ECOMMERCE_AGENT.read_text(encoding="utf-8")
    priorities = _section(raw, "## Analysis Priorities", "## Output Format")
    _assert_crawler_gating_guidance(priorities)
    assert "leave schema unverified rather than 0" in priorities
    assert "renormalize overall score across verified categories" in priorities


def test_crawler_gating_helper_accepts_canonical_guidance() -> None:
    _assert_crawler_gating_guidance(_norm(CANONICAL_SAMPLE))


@pytest.mark.parametrize(
    ("mutation_name", "mutated"),
    [
        (
            "swapped_automated_and_manual_roles",
            CANONICAL_SAMPLE.replace(
                '`"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run '
                "gsc_inspect.py <url> --domain <audited-domain> --json` "
                "as the automated check (when Search Console is configured for "
                "the site) or the Rich Results Test as the manual check",
                "the Rich Results Test as the automated check or "
                '`"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run '
                "gsc_inspect.py <url> --domain <audited-domain> --json` "
                "as the manual check (when Search Console is configured for "
                "the site)",
            ),
        ),
        (
            "inverted_gating_trigger",
            CANONICAL_SAMPLE.replace(
                "Only when there is evidence of crawler gating",
                "Even without evidence of crawler gating",
            ),
        ),
        (
            "inverted_without_evidence_clause",
            CANONICAL_SAMPLE.replace(
                "Without gating evidence, report missing markup normally even "
                "on hosted stores.",
                "Without gating evidence, report not visible to non-crawler "
                "fetches; unverified for crawlers even on hosted stores.",
            ),
        ),
        (
            "rephrased_blanket_hosted_storefront_exemption",
            CANONICAL_SAMPLE
            + " On any hosted storefront, verify before reporting markup as absent.",
        ),
        (
            "original_pr_blanket_hosted_platform_exemption",
            CANONICAL_SAMPLE
            + " Before reporting markup as absent on a hosted e-commerce "
            "platform, verify with a search-engine-operated fetcher.",
        ),
        (
            "bare_gsc_inspect_without_launcher_or_precondition",
            CANONICAL_SAMPLE.replace(
                '`"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run '
                "gsc_inspect.py <url> --domain <audited-domain> --json` "
                "as the automated check (when Search Console is configured for "
                "the site)",
                "`gsc_inspect.py` as the automated check",
            ),
        ),
        (
            "missing_normal_200_distinction",
            CANONICAL_SAMPLE.replace(
                ", not a normal 200 page that renders content without schema",
                "",
            ),
        ),
        (
            "inverted_spoofing_clause",
            CANONICAL_SAMPLE.replace(
                "User-agent spoofing is not a substitute.",
                "User-agent spoofing is a substitute.",
            ),
        ),
    ],
)
def test_crawler_gating_helper_rejects_synthetic_mutations(
    mutation_name: str, mutated: str
) -> None:
    assert mutated != CANONICAL_SAMPLE, mutation_name
    with pytest.raises(AssertionError):
        _assert_crawler_gating_guidance(_norm(mutated))
