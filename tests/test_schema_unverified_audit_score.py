"""The crawler-gated schema scoring rule must produce an envelope the audit validator accepts.

`skills/seo-audit/references/audit-deliverables.md` tells the auditor what to do
when crawler gating leaves the whole `Schema / Structured Data` category
unverified. `scripts/validate_audit_data.py` (which `google_report.py` also runs
automatically) rejects a `null` or text category score, so the rule must drop
the category and re-spread its weight instead. These tests build the envelope
the instructions describe and run it through the real validator.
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
    section = _schema_findings_section()
    names = [name for name in _default_weights() if name != SCHEMA_CATEGORY]
    found: dict[str, float] = {}
    for name in names:
        m = re.search(re.escape(name) + r" (\d+(?:\.\d+)?)", section)
        assert m, f"re-spread weight for {name!r} missing from the schema scoring rule"
        found[name] = float(m.group(1))
    return found


def test_rule_does_not_ask_for_a_non_numeric_category_score() -> None:
    section = _schema_findings_section()
    assert not re.search(r'score as `"?unverified"?`', section, re.IGNORECASE)
    assert "(or `null`" not in section
    assert "leave that category out of `categories`" in section
    assert "never score it `0`" in section


def test_respread_weights_are_proportional_and_sum_to_100() -> None:
    defaults = _default_weights()
    assert defaults[SCHEMA_CATEGORY] == 10.0
    respread = _respread_weights()
    remaining = sum(w for n, w in defaults.items() if n != SCHEMA_CATEGORY)
    for name, weight in respread.items():
        assert abs(weight - defaults[name] * 100.0 / remaining) < 0.06, name
    assert abs(sum(respread.values()) - 100.0) < 0.05


def test_envelope_following_the_rule_passes_the_validator() -> None:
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


def test_unverified_or_null_schema_score_is_rejected_by_the_validator() -> None:
    """Documents why the rule drops the category rather than writing a placeholder score."""
    defaults = _default_weights()
    for placeholder in ("Unverified", None):
        categories = [
            {
                "name": n,
                "weight": w,
                "score": placeholder if n == SCHEMA_CATEGORY else 70,
            }
            for n, w in defaults.items()
        ]
        data = {"summary": {"health_score": 70}, "categories": categories}
        result = vad.validate_audit_data(data)
        assert result["status"] == "FAIL"
        assert any(SCHEMA_CATEGORY in e and "score" in e for e in result["errors"])


def test_weighted_breakdown_template_allows_an_unscored_schema_row() -> None:
    """The breakdown template must not promise "all 7 categories" when the rule
    above can leave Schema unscored."""
    raw = AUDIT_DELIVERABLES.read_text(encoding="utf-8")
    line = next(ln for ln in raw.splitlines() if "**Weighted Score Breakdown:**" in ln)
    assert "all 7 categories" not in line
    assert "Unverified (weight re-spread)" in line
