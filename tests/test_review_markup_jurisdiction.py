"""Review-markup jurisdiction guidance (PR #566).

Some healthcare advertising regimes (Singapore's Healthcare Services
(Advertisement) Regulations 2021 is the worked example) restrict a provider
displaying or reproducing reviews or ratings about itself. The guidance lives in
``seo-schema`` "RESTRICTED BY JURISDICTION" and is summarised in ``seo-local``,
``seo-maps`` and ``local-schema-types.md``. These checks keep three things true:

* the audit subagents point at that guidance, so a full audit sees it;
* the ``seo-maps`` generation step no longer adds ``aggregateRating`` without
  conditions while the guard below it says not to;
* every place that cites the Singapore rules says it is not legal advice and
  does not claim the rules ban reviews outright.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SKILL = ROOT / "skills/seo-schema/SKILL.md"
SECTION = "RESTRICTED BY JURISDICTION"

CITING_FILES = [
    "skills/seo-schema/SKILL.md",
    "skills/seo-local/SKILL.md",
    "skills/seo-maps/SKILL.md",
    "skills/seo/references/local-schema-types.md",
]


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_schema_skill_has_the_section() -> None:
    assert f"### {SECTION}" in SCHEMA_SKILL.read_text(encoding="utf-8")


def test_audit_agents_point_at_the_guidance() -> None:
    for agent, target in (
        ("agents/seo-schema.md", "skills/seo-schema/SKILL.md"),
        ("agents/seo-local.md", "skills/seo-schema/SKILL.md"),
        ("agents/seo-maps.md", "skills/seo-maps/SKILL.md"),
    ):
        text = _read(agent)
        assert target in text, f"{agent} does not point at {target}"
        assert (ROOT / target).is_file()
    assert SECTION in _read("agents/seo-schema.md")
    assert SECTION in _read("agents/seo-local.md")


def test_seo_maps_step_five_is_conditional() -> None:
    text = _read("skills/seo-maps/SKILL.md")
    step = re.search(r"^5\. Add `aggregateRating`(.*)$", text, flags=re.MULTILINE)
    assert step, "seo-maps workflow step 5 not found"
    assert "only if" in step.group(1)
    assert "if review data available" not in text


def test_citations_carry_a_not_legal_advice_line() -> None:
    for rel in CITING_FILES:
        text = _read(rel)
        assert "Healthcare Services (Advertisement) Regulations 2021" in text, rel
        assert "not legal advice" in text, f"{rel} cites the rules without a not-legal-advice line"


def test_no_outright_ban_wording() -> None:
    # The rules allow organic patient reviews given directly to the licensee;
    # the restriction is on reproducing or displaying them outside that.
    for rel in CITING_FILES:
        flat = " ".join(_read(rel).split())
        assert "about itself at all" not in flat, rel
        assert "prohibit them outright" not in flat, rel


# The rating wording in the reg 2 definition of "review" dates from the
# Regulations as made in 2021. S 404/2023 para 2(b) only replaced the full stop
# at the end of that definition with a semicolon, so crediting the rating
# clause to S 404/2023 is a wrong citation. Citing S 404/2023 for the
# Regulations as a whole (it did amend reg 14) is fine.
_REG2_AMENDED_BY_404 = re.compile(
    r"reg(?:ulation)?\s*2\b[^.;:]{0,20}?as amended by\s*S\s*404/2023", re.IGNORECASE
)


def test_reg2_rating_clause_not_credited_to_s404_2023() -> None:
    for rel in CITING_FILES:
        flat = " ".join(_read(rel).split())
        match = _REG2_AMENDED_BY_404.search(flat)
        assert match is None, f"{rel} credits the reg 2 rating clause to S 404/2023: {match.group(0)!r}"


def test_moh_faq_wording_matches_the_faq() -> None:
    # MOH's FAQ (updated Nov 2024) says unsolicited unpaid third-party reviews
    # are "not an act of advertising"; it does not say all organic reviews are fine.
    schema = " ".join(SCHEMA_SKILL.read_text(encoding="utf-8").split())
    assert "FAQ (updated Nov 2024)" in schema
    assert "FAQ (Oct 2023)" not in schema
    for rel in CITING_FILES:
        flat = " ".join(_read(rel).split())
        assert "remain fine" not in flat, rel
        assert "unmodified" not in flat, f"{rel}: reg 14(5)(b) says not substantively modified"
    assert "not an act of advertising" in " ".join(_read("skills/seo-local/SKILL.md").split())


def test_maps_agent_carries_not_legal_advice_line() -> None:
    assert "not legal advice" in _read("agents/seo-maps.md")


def test_local_service_plan_does_not_recommend_self_serving_rating() -> None:
    text = _read("skills/seo-plan/assets/local-service.md")
    assert "LocalBusiness (with AggregateRating)" not in text
    row = re.search(r"^\| Reviews \|(.*)$", text, flags=re.MULTILINE)
    assert row, "Reviews row missing from the local-service schema table"
    assert "without `aggregateRating`" in row.group(1)
