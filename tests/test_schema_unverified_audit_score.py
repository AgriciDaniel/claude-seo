"""The crawler-gated schema scoring rule must produce an envelope the audit validator accepts.

`skills/seo-audit/references/audit-deliverables.md` tells the auditor what to do
when crawler gating leaves the whole `Schema / Structured Data` category
unverified. Since v4 the category keeps its weight and gets the score `null`;
`scripts/audit_score.py` scores the measured weight only. Audits written under
the older rule dropped the category and re-spread its weight, and stay valid.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
_SCRIPTS = str(REPO_ROOT / "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import validate_audit_data as vad  # noqa: E402

AUDIT_DELIVERABLES = REPO_ROOT / "skills" / "seo-audit" / "references" / "audit-deliverables.md"
AUDIT_SKILL = REPO_ROOT / "skills" / "seo-audit" / "SKILL.md"
SCHEMA_CATEGORY = "Schema / Structured Data"


def _schema_findings_section() -> str:
    raw = AUDIT_DELIVERABLES.read_text(encoding="utf-8")
    start = raw.index("#### Schema & Structured Data findings")
    end = raw.index("### `ACTION-PLAN.md`", start)
    return raw[start:end]


def _default_weights() -> dict[str, float]:
    raw = AUDIT_SKILL.read_text(encoding="utf-8")
    table = raw[raw.index("## Scoring Weights"):]
    table = table[: table.index("\n## ", 3)]
    return {
        m.group(1).strip(): float(m.group(2))
        for m in re.finditer(r"^\|\s*([^|]+?)\s*\|\s*(\d+)%\s*\|", table, re.MULTILINE)
    }


def _respread_weights() -> dict[str, float]:
    kept = {n: w for n, w in _default_weights().items() if n != SCHEMA_CATEGORY}
    return {n: round(w * 100.0 / sum(kept.values()), 1) for n, w in kept.items()}


def test_rule_asks_for_a_null_score_and_never_a_zero_or_a_text() -> None:
    section = _schema_findings_section()
    assert not re.search(r'score as `"?unverified"?`', section, re.IGNORECASE)
    assert "set its score to `null` (never score it `0`)" in section
    assert "`audit_score.py` then renormalizes its 10% weight" in section


def test_envelope_following_the_older_respread_rule_still_passes() -> None:
    respread = _respread_weights()
    scores = dict(zip(respread, (80, 70, 60, 50, 40, 90)))
    health = round(sum(respread[n] * scores[n] for n in respread) / 100.0)
    data = {
        "meta": {"url": "https://example.com/"},
        "summary": {"health_score": health},
        "categories": [
            {"name": n, "weight": respread[n], "score": scores[n]} for n in respread
        ],
        "limitations": [
            "Schema / Structured Data: not visible to non-crawler fetches; "
            "unverified for crawlers (weight re-spread)."
        ],
    }
    result = vad.validate_audit_data(data)
    assert result["errors"] == [], result


def _envelope(schema_score, health) -> dict:
    return {
        "summary": {"health_score": health},
        "categories": [
            {"name": n, "weight": w, "score": schema_score if n == SCHEMA_CATEGORY else 70}
            for n, w in _default_weights().items()
        ],
        "limitations": [
            "Schema / Structured Data: not visible to non-crawler fetches; unverified for crawlers."
        ],
    }


def test_envelope_following_the_rule_passes_the_validator() -> None:
    assert vad.validate_audit_data(_envelope(None, 70))["errors"] == []


def test_a_text_or_zero_schema_score_is_rejected_by_the_validator() -> None:
    for placeholder, health in (("Unverified", 70), (0, 63)):
        result = vad.validate_audit_data(_envelope(placeholder, health))
        assert result["status"] == "FAIL"
        assert any(SCHEMA_CATEGORY in e and "Use null" in e for e in result["errors"]), result


def test_weighted_breakdown_template_shows_an_unscored_category() -> None:
    raw = AUDIT_DELIVERABLES.read_text(encoding="utf-8")
    line = next(ln for ln in raw.splitlines() if "**Weighted Score Breakdown:**" in ln)
    assert "every category" in line
    assert 'a row reading "Not measured"' in line
