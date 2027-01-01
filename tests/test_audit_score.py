"""The SEO Health Score over measured weights (issue #589).

A category that was not measured is null. It never counts as 0, the score says
how much of the weight was measured, and a complete audit keeps its old total.
"""

from __future__ import annotations

import copy
import json
import random
import re
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import audit_score  # noqa: E402
import google_report  # noqa: E402
import validate_audit_data as vad  # noqa: E402

NAMES = list(audit_score.DOCUMENTED_WEIGHTS)
PERFORMANCE = "Performance (CWV)"


def _audit(scores, health=None, **extra) -> dict:
    return {
        "meta": {"domain": "shop.example", "unavailable": []},
        "summary": {"health_score": health},
        "categories": [
            {"name": n, "weight": w, "score": s, "what_works": [], "findings": []}
            for (n, w), s in zip(audit_score.DOCUMENTED_WEIGHTS.items(), scores)
        ],
        **extra,
    }


def _errors(data) -> list[str]:
    return vad.validate_audit_data(data)["errors"]


PARTIAL = [80, 70, 75, 40, None, 60, 90]  # 63.2 points over 90% of the weight


def test_documented_weights_match_every_other_copy() -> None:
    for rel in ("skills/seo-audit/SKILL.md",):
        text = (ROOT / rel).read_text(encoding="utf-8")
        table = text[text.index("## Scoring Weights"):].split("\n## ")[0]
        rows = {m[1]: float(m[2]) for m in re.finditer(r"^\| ([^|]+?) \| (\d+)% \|$", table, re.M)}
        assert rows == audit_score.DOCUMENTED_WEIGHTS
    for name, weight in audit_score.DOCUMENTED_WEIGHTS.items():
        assert google_report._DEFAULT_CATEGORY_WEIGHTS[name.lower()] == weight
    assert sum(audit_score.DOCUMENTED_WEIGHTS.values()) == 100


def test_complete_audits_keep_the_total_the_old_formula_gave() -> None:
    rng = random.Random(589)
    for _ in range(300):
        scores = [rng.randint(0, 100) for _ in NAMES]
        data = _audit(scores)
        result = audit_score.compute_score(data["categories"])
        old = round(sum(w / 100.0 * s for w, s in zip(audit_score.DOCUMENTED_WEIGHTS.values(), scores)))
        assert result["health_score"] == old
        assert (result["score_status"], result["score_coverage_pct"]) == ("complete", 100.0)
        assert result["unmeasured_categories"] == []


def test_a_null_category_is_left_out_of_the_score() -> None:
    result = audit_score.compute_score(_audit(PARTIAL)["categories"])
    assert result["exact_score"] == 70.22 and result["health_score"] == 70
    assert result["score_label"] == "partial, 90% of the weight measured"
    assert result["unmeasured_categories"] == [PERFORMANCE]


def test_there_is_no_minimum_coverage() -> None:
    result = audit_score.compute_score(_audit([None] * 6 + [40])["categories"])
    assert result["health_score"] == 40
    assert result["score_label"] == "partial, 5% of the weight measured"


def test_nothing_measured_gives_no_score() -> None:
    data = _audit([None] * 7)
    result = audit_score.compute_score(data["categories"])
    assert result["health_score"] is None and result["score_status"] == "not_scored"
    assert _errors(data) == []
    data["summary"]["health_score"] = 0
    assert any("no category was measured" in e for e in _errors(data))


def test_the_validator_accepts_an_honest_partial_audit_and_asks_for_the_label() -> None:
    data = _audit(PARTIAL, health=70)
    result = vad.validate_audit_data(data)
    assert result["errors"] == []
    assert any("audit_score.py --write" in w for w in result["warnings"])
    audit_score.apply_score(data)
    assert not any("score_status" in w for w in vad.validate_audit_data(data)["warnings"])


def test_the_validator_rejects_a_total_that_reads_null_as_zero() -> None:
    assert any("over the measured 90% of the weight" in e for e in _errors(_audit(PARTIAL, health=63)))


@pytest.mark.parametrize(
    "summary",
    [{"score_status": "complete"}, {"score_coverage_pct": 100}, {"unmeasured_categories": []}],
)
def test_the_validator_rejects_a_label_that_hides_the_gap(summary: dict) -> None:
    data = _audit(PARTIAL, health=70)
    data["summary"].update(summary)
    assert any(next(iter(summary)) in e for e in _errors(data))


def _zero_performance(**extra) -> dict:
    data = _audit([80, 80, 80, 80, 0, 80, 80], health=72)
    data["categories"][4].update(extra.pop("category", {}))
    data["meta"]["unavailable"] = extra.pop("unavailable", [])
    data.update(extra)
    return data


@pytest.mark.parametrize(
    "data",
    [
        _zero_performance(unavailable=["PageSpeed Insights"]),
        _zero_performance(unavailable=[{"source": "CrUX", "reason": "no data"}]),
        _zero_performance(unavailable=[PERFORMANCE]),
        _zero_performance(category={"measured": False}),
        _zero_performance(category={"status": "not_measured"}),
        _zero_performance(category={"note": "Not measured. The API answered 429."}),
        _zero_performance(limitations=["Performance: not measured in this run."]),
        _zero_performance(psi={"error": "429"}),
        _zero_performance(psi={"mobile": {"error": "429"}, "desktop": {"error": "429"}}),
    ],
)
def test_a_zero_for_an_unmeasured_category_is_rejected(data: dict) -> None:
    assert any(PERFORMANCE in e and "Use null" in e for e in _errors(data)), data
    with pytest.raises(audit_score.ScoreError):
        audit_score.apply_score(copy.deepcopy(data))


@pytest.mark.parametrize(
    "data",
    [
        _zero_performance(),
        _zero_performance(unavailable=["CrUX"], category={"findings": [{"title": "LCP is 14 s in the lab"}]}),
        _zero_performance(unavailable=["CrUX"], psi={"lighthouse_scores": {"performance": 0}}),
        _zero_performance(unavailable=["GSC", "GA4"]),
        _zero_performance(psi={"error": "429"}, category={"findings": [{"title": "LCP is 14 s in the field"}]}),
        _zero_performance(psi={"error": "429"}, crux={"metrics": {"largest_contentful_paint": {"p75": 14000}}}),
        _zero_performance(psi={"mobile": {"lighthouse_scores": {"performance": 0}}, "desktop": {"error": "429"}}),
        _zero_performance(limitations=["Images: 12 files were not checked."]),
    ],
)
def test_a_measured_zero_is_accepted(data: dict) -> None:
    assert _errors(data) == []


def test_a_missing_score_key_is_still_an_error() -> None:
    data = _audit(PARTIAL, health=70)
    del data["categories"][4]["score"]
    assert any("Use null" in e for e in _errors(data))


def test_an_older_audit_with_respread_weights_stays_valid_and_is_shown_as_partial() -> None:
    kept = {n: w for n, w in audit_score.DOCUMENTED_WEIGHTS.items() if n != "Schema / Structured Data"}
    data = {
        "summary": {"health_score": 70},
        "categories": [{"name": n, "weight": round(w * 100 / 90, 1), "score": 70} for n, w in kept.items()],
    }
    assert _errors(data) == []
    result = audit_score.compute_score(data["categories"])
    assert result["score_label"] == "partial, 90% of the weight measured"
    assert result["unmeasured_categories"] == ["Schema / Structured Data"]


@pytest.mark.parametrize("left_out", [n for n in audit_score.DOCUMENTED_WEIGHTS])
def test_an_older_audit_with_whole_number_weights_is_shown_as_partial_too(left_out) -> None:
    """3.0.0 audits often rounded the re-spread weights: 24, 26, 22 instead of 24.4, 25.6, 22.2."""
    kept = {n: w for n, w in audit_score.DOCUMENTED_WEIGHTS.items() if n != left_out}
    total = sum(kept.values())
    result = audit_score.compute_score(
        [{"name": n, "weight": round(w * 100 / total), "score": 60} for n, w in kept.items()])
    assert result["score_label"] == f"partial, {total:g}% of the weight measured"
    assert result["unmeasured_categories"] == [left_out]


def test_own_weights_that_are_not_a_respread_stay_complete() -> None:
    names = [n for n in NAMES if n != "Images"]
    weights = (20, 25, 20, 15, 10, 10)
    result = audit_score.compute_score(
        [{"name": n, "weight": w, "score": 60} for n, w in zip(names, weights)])
    assert result["score_label"] == "complete"


def test_cli_fills_weights_and_missing_categories_and_writes_the_summary(tmp_path, capsys) -> None:
    path = tmp_path / "audit-data.json"
    source = {
        "summary": {"business_type": "Café"},
        "categories": [{"name": n, "score": s} for n, s in zip(NAMES, PARTIAL) if s is not None],
    }
    path.write_text(json.dumps(source), encoding="utf-8")
    before = path.read_bytes()
    assert audit_score.main([str(path), "--json"]) == 0
    assert path.read_bytes() == before
    assert json.loads(capsys.readouterr().out)["health_score"] == 70
    assert audit_score.main([str(path), "--write"]) == 0
    assert "partial, 90% of the weight measured" in capsys.readouterr().out
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["summary"]["business_type"] == "Café"
    assert data["summary"]["health_score"] == 70 and data["summary"]["score_status"] == "partial"
    assert {c["name"]: c["score"] for c in data["categories"]}[PERFORMANCE] is None
    assert _errors(data) == []
    assert [p.name for p in tmp_path.iterdir()] == ["audit-data.json"]


@pytest.mark.parametrize(
    "payload",
    ["[]", "{}", "not json", '{"categories": [{"name": "Custom", "score": 5}]}',
     '{"categories": [{"name": "Images", "score": "good"}]}', '{"categories": [{"name": "Images", "score": 120}]}'],
)
def test_cli_refuses_unusable_input(tmp_path, capsys, payload: str) -> None:
    path = tmp_path / "in.json"
    path.write_text(payload, encoding="utf-8")
    assert audit_score.main([str(path), "--write", "--json"]) == 1
    assert "error" in json.loads(capsys.readouterr().out)
    assert path.read_text(encoding="utf-8") == payload


def _render(tmp_path, data, fmt: str) -> Path:
    result = google_report.generate_report(
        "full", data, "shop.example", tmp_path, output_format=fmt, generated_at=datetime(2026, 12, 22)
    )
    assert result["error"] is None, result
    return Path(result["files"][0])


def test_html_report_labels_the_partial_score_and_names_the_gap(tmp_path) -> None:
    text = _render(tmp_path, _audit(PARTIAL, health=70), "html").read_text(encoding="utf-8")
    cover = text[text.index('class="title-page"'):text.index("EXECUTIVE SUMMARY")]
    assert "Partial, 90% of the weight measured" in cover and "Not measured: Performance (CWV)" in cover
    assert "Needs Optimization" not in cover
    body = text[text.index("EXECUTIVE SUMMARY"):]
    assert 'data-partial-score="true"' in body
    assert "SEO Health Score (partial, 90% of the weight measured)" in body
    assert "Weighted Overall (partial, 90% of the weight measured)" in body
    assert "Not measured (left out of the SEO Health Score)" in body


def test_html_report_of_a_complete_audit_has_no_partial_label(tmp_path) -> None:
    text = _render(tmp_path, _audit([80] * 7, health=80), "html").read_text(encoding="utf-8")
    assert "of the weight measured" not in text and "Not measured" not in text
    assert "Strong Foundation" in text


def test_xlsx_report_labels_the_partial_score_and_names_the_gap(tmp_path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.load_workbook(_render(tmp_path, _audit(PARTIAL, health=70), "xlsx"))
    summary = {row[0]: row[1] for row in book["Summary"].iter_rows(values_only=True) if row[0]}
    assert summary["Score Coverage"] == "partial, 90% of the weight measured"
    assert summary["Not Measured"] == PERFORMANCE
    scores = {row[0]: row[1] for row in book["Score Breakdown"].iter_rows(values_only=True)}
    assert scores[PERFORMANCE] == "Not measured"


def test_the_runtime_launcher_may_run_the_script() -> None:
    import runtime

    assert "audit_score.py" in runtime.ALLOWED_CORE_SCRIPTS


@pytest.mark.parametrize("weights", [(30, 30, 30), (35, 35, 35)])
def test_custom_weights_outside_rounding_tolerance_are_rejected(weights):
    categories = [{"name": n, "weight": w, "score": 100} for n, w in zip("ABC", weights)]
    with pytest.raises(audit_score.ScoreError, match="weights sum"):
        audit_score.compute_score(categories)


def test_rounded_custom_weights_are_normalized_for_complete_scores():
    categories = [{"name": n, "weight": w, "score": 100} for n, w in zip("ABC", (34, 34, 33))]
    result = audit_score.compute_score(categories)
    assert result["health_score"] == result["exact_score"] == 100
    assert result["score_status"] == "complete"
