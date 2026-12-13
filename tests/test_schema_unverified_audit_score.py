"""A crawler-gated, unverified Schema category is scored as an unmeasured category.

`skills/seo-audit/references/audit-deliverables.md` tells the auditor what to do
when crawler gating leaves the whole `Schema / Structured Data` category
unverified. There is one rule for every category that was not measured: keep
its row and published weight with `score: null`, never 0, and let
`scripts/audit_score.py` score the measured categories. The result is
`partial`, covers 90% of the weight and names Schema in `omitted`.
`scripts/validate_audit_data.py` (which `google_report.py` also runs) accepts
that envelope. Numerically this is the same as spreading Schema's 10% weight
over the other six by 100/90, the rule #586 first documented.
"""

from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
_SCRIPTS = str(REPO_ROOT / "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import audit_score  # noqa: E402
import validate_audit_data as vad  # noqa: E402

AUDIT_DELIVERABLES = REPO_ROOT / "skills" / "seo-audit" / "references" / "audit-deliverables.md"
AUDIT_SKILL = REPO_ROOT / "skills" / "seo-audit" / "SKILL.md"
SEO_SKILL = REPO_ROOT / "skills" / "seo" / "SKILL.md"
SCHEMA_CATEGORY = "Schema / Structured Data"
UNVERIFIED_LABEL = "Unverified (crawler-gated)"

# Score sets for the six measured categories, in table order without Schema.
SCORE_SETS = (
    (80, 70, 60, 50, 40, 90),
    (100, 100, 100, 100, 100, 100),
    (0, 0, 0, 0, 0, 0),
    (55, 67, 72, 33, 81, 49),
    (91, 12, 88, 64, 27, 73),
    (73.5, 61.25, 84, 99, 18, 50),
)


def _schema_findings_section() -> str:
    raw = AUDIT_DELIVERABLES.read_text(encoding="utf-8")
    start = raw.index("#### Schema & Structured Data findings")
    end = raw.index("### `ACTION-PLAN.md`", start)
    return raw[start:end]


def _default_weights() -> dict[str, int]:
    raw = AUDIT_SKILL.read_text(encoding="utf-8")
    table = raw[raw.index("## Scoring Weights"):]
    table = table[: table.index("\n## ", 3)]
    return {
        m.group(1).strip(): int(m.group(2))
        for m in re.finditer(r"^\|\s*([^|]+?)\s*\|\s*(\d+)%\s*\|", table, re.MULTILINE)
    }


def _gated_envelope(scores: tuple[float, ...]) -> dict:
    """The envelope the rule asks for: all seven rows, Schema null."""
    weights = _default_weights()
    measured = iter(scores)
    categories = [
        {
            "name": name,
            "weight": weight,
            "score": None if name == SCHEMA_CATEGORY else next(measured),
        }
        for name, weight in weights.items()
    ]
    return {
        "meta": {"url": "https://example.com/"},
        "summary": {},
        "categories": categories,
        "limitations": [
            "Schema / Structured Data: not visible to non-crawler fetches; "
            "unverified for crawlers. " + UNVERIFIED_LABEL + ", left out of the score."
        ],
    }


def _respread_exact(scores: tuple[float, ...]) -> Fraction:
    """#586's rule: each remaining weight times 100/90, then the weighted mean."""
    weights = _default_weights()
    remaining = [name for name in weights if name != SCHEMA_CATEGORY]
    total = Fraction(0)
    for name, score in zip(remaining, scores):
        respread = Fraction(weights[name]) * Fraction(100, 100 - weights[SCHEMA_CATEGORY])
        total += respread * Fraction(str(score))
    return total / 100


def _half_up(value: Fraction, places: str) -> Decimal:
    exact = Decimal(value.numerator) / Decimal(value.denominator)
    return exact.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def test_rule_keeps_the_schema_row_with_a_null_score() -> None:
    section = _schema_findings_section()
    assert "keep its row in `categories` with weight 10 and `score: null`" in section
    assert "never `0`" in section
    assert "audit_score.py" in section
    assert "`partial`" in section and "health_score_omitted" in section
    assert UNVERIFIED_LABEL in section
    # The old rule (drop the row, hand-spread weights) must not come back.
    assert "leave that category out of `categories`" not in section
    assert "Technical SEO 24.4" not in section
    assert not re.search(r'score as `"?unverified"?`', section, re.IGNORECASE)


def test_skills_describe_the_same_rule() -> None:
    audit = AUDIT_SKILL.read_text(encoding="utf-8")
    seo = SEO_SKILL.read_text(encoding="utf-8")
    assert "Schema / Structured Data left unverified by crawler gating" in audit
    assert "Schema / Structured Data left unverified by crawler gating" in seo
    for text in (audit, seo):
        assert "re-spread" not in text


@pytest.mark.parametrize("scores", SCORE_SETS)
def test_audit_score_marks_the_gated_audit_partial(scores: tuple[float, ...]) -> None:
    result = audit_score.score_audit(_gated_envelope(scores))
    assert result["status"] == "partial", result
    assert result["coverage_percent"] == 90
    assert result["measured_weight"] == 90
    assert [item["name"] for item in result["omitted"]] == [SCHEMA_CATEGORY]
    schema_row = next(c for c in result["categories"] if c["name"] == SCHEMA_CATEGORY)
    assert schema_row["score"] is None and schema_row["weight"] == 10


@pytest.mark.parametrize("scores", SCORE_SETS)
def test_partial_score_equals_the_100_over_90_respread(scores: tuple[float, ...]) -> None:
    """Rescaling over the measured weight is the 100/90 re-spread, exactly."""
    result = audit_score.score_audit(_gated_envelope(scores))
    expected = _respread_exact(scores)
    assert result["health_score_exact"] == str(_half_up(expected, "0.0001"))
    assert result["health_score"] == int(_half_up(expected, "1"))


def test_worked_example_matches_the_respread_table() -> None:
    """Scores 80, 70, 60, 50, 40, 90 gave 66 under #586's table and still do."""
    scores = SCORE_SETS[0]
    # #586's published re-spread weights, rounded to one decimal.
    table = (24.4, 25.6, 22.2, 11.1, 11.1, 5.6)
    old = round(sum(w * s for w, s in zip(table, scores)) / 100.0)
    result = audit_score.score_audit(_gated_envelope(scores))
    assert result["health_score"] == old == 66


@pytest.mark.parametrize("scores", SCORE_SETS)
def test_scored_gated_envelope_passes_the_validator(scores: tuple[float, ...]) -> None:
    data = _gated_envelope(scores)
    result = audit_score.score_audit(data)
    audit_score.apply_score(data, result)
    assert data["summary"]["health_score_status"] == "partial"
    assert data["summary"]["health_score_omitted"] == [SCHEMA_CATEGORY]
    report = vad.validate_audit_data(data)
    assert report["errors"] == [], report


def test_validator_rejects_a_gated_score_not_marked_partial() -> None:
    data = _gated_envelope(SCORE_SETS[0])
    result = audit_score.score_audit(data)
    data["summary"] = {"health_score": result["health_score"]}
    report = vad.validate_audit_data(data)
    assert report["status"] == "FAIL"


def test_validator_rejects_schema_counted_as_zero() -> None:
    """Counting Schema as 0 gives a lower number; the validator must catch it."""
    data = _gated_envelope(SCORE_SETS[0])
    result = audit_score.score_audit(data)
    audit_score.apply_score(data, result)
    zeroed = copy.deepcopy(data)
    weights = _default_weights()
    measured = dict(zip([n for n in weights if n != SCHEMA_CATEGORY], SCORE_SETS[0]))
    zero_score = round(sum(weights[n] * s for n, s in measured.items()) / 100.0)
    assert zero_score != result["health_score"]
    zeroed["summary"]["health_score"] = zero_score
    report = vad.validate_audit_data(zeroed)
    assert report["status"] == "FAIL"


def test_cli_writes_the_partial_summary(tmp_path: Path) -> None:
    path = tmp_path / "audit-data.json"
    path.write_text(json.dumps(_gated_envelope(SCORE_SETS[0])), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "audit_score.py"),
         "--data", str(path), "--write", "--json"],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["status"] == "partial" and out["health_score"] == 66
    summary = json.loads(path.read_text(encoding="utf-8"))["summary"]
    assert summary["health_score"] == 66
    assert summary["health_score_status"] == "partial"
    assert summary["health_score_coverage"] == 90
    assert summary["health_score_omitted"] == [SCHEMA_CATEGORY]


def test_weighted_breakdown_template_shows_the_unverified_row() -> None:
    raw = AUDIT_DELIVERABLES.read_text(encoding="utf-8")
    line = next(ln for ln in raw.splitlines() if "**Weighted Score Breakdown:**" in ln)
    assert "all 7 categories" in line
    assert UNVERIFIED_LABEL in line
    assert "weight re-spread" not in line


def test_audit_score_rejects_the_old_drop_and_respread_envelope() -> None:
    """Dropping the Schema row and hand-spreading weights is no longer the rule."""
    weights = _default_weights()
    names = [n for n in weights if n != SCHEMA_CATEGORY]
    table = (24.4, 25.6, 22.2, 11.1, 11.1, 5.6)
    data = {
        "summary": {},
        "categories": [
            {"name": n, "weight": w, "score": s}
            for n, w, s in zip(names, table, SCORE_SETS[0])
        ],
    }
    result = audit_score.score_audit(data)
    assert result["status"] == "error"
    codes = {problem["code"] for problem in result["problems"]}
    assert {"weight_mismatch", "missing_category"} <= codes
