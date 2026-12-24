"""Retired Google features are named by the markup that real pages use.

Google's own guides, archived June 2025 and read 2026-12-23 at
https://web.archive.org/web/20250620/https://developers.google.com/search/docs/appearance/structured-data/<page>
  vehicle-listing    "@type": "Car" with Offer
  estimated-salary   "@type": "Occupation" and "OccupationAggregationByEmployer"
  learning-video     "@type": ["VideoObject", "LearningResource"]
VehicleListing, EstimatedSalary, LearningVideo and CourseInfo are not in the schema.org type list
(https://schema.org/version/latest/schemaorg-current-https-types.csv).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import schema_ecommerce_validate as validator  # noqa: E402

NOT_TYPES = ("VehicleListing", "EstimatedSalary", "LearningVideo")
RETIRED = "skills/seo-schema/references/deprecated-types-2024-2026.md"


def _findings(*nodes: dict) -> list[dict]:
    result = validator.validate({"@context": "https://schema.org", "@graph": list(nodes)})
    return [f for f in result["findings"] if f["rule"] == "deprecated-type"]


def _hook(tmp_path: Path, kind) -> subprocess.CompletedProcess:
    page = tmp_path / "page.html"
    block = json.dumps({"@context": "https://schema.org", "@type": kind, "name": "Old markup"})
    page.write_text(f'<script type="application/ld+json">{block}</script>', encoding="utf-8")
    return subprocess.run([sys.executable, str(ROOT / "hooks/validate-schema.py"), str(page)],
                          capture_output=True, encoding="utf-8")


@pytest.mark.parametrize("kind", NOT_TYPES)
def test_the_validator_says_that_the_name_is_no_type(kind):
    (finding,) = _findings({"@type": kind})
    assert finding["severity"] == "Critical"
    assert "not a schema.org type" in finding["message"]


@pytest.mark.parametrize("kind", [*NOT_TYPES, "CourseInfo"])
def test_the_hook_says_that_the_name_is_no_type(tmp_path, kind):
    result = _hook(tmp_path, kind)
    assert result.returncode == 2
    assert "not a schema.org type" in result.stderr


def test_the_real_salary_markup_is_found(tmp_path):
    (finding,) = _findings({"@type": "OccupationAggregationByEmployer", "name": "Developer"})
    assert finding["severity"] == "Critical" and "Estimated Salary" in finding["message"]
    result = _hook(tmp_path, "OccupationAggregationByEmployer")
    assert result.returncode == 2 and "retired June 2025" in result.stderr


@pytest.mark.parametrize("kind", ["Car", "Occupation", ["VideoObject", "LearningResource"]])
def test_types_that_are_still_valid_are_not_called_retired(kind):
    assert _findings({"@type": kind, "name": "Fine"}) == []


def test_the_reference_names_the_markup_of_each_retired_feature():
    text = (ROOT / RETIRED).read_text(encoding="utf-8")
    for wrong in ("`@type: VehicleListing`", "`@type: EstimatedSalary`", "OccupationalAggregateRating"):
        assert wrong not in text
    for real in ("`Car` with `Offer`", "`OccupationAggregationByEmployer`", "`LearningResource`"):
        assert real in text


@pytest.mark.parametrize("path", [
    "skills/seo-local/SKILL.md", "skills/seo/references/local-schema-types.md",
    "skills/seo/references/local-schema-multilocation.md"])
def test_local_files_do_not_send_dealers_after_a_type_that_never_existed(path):
    assert "VehicleListing" not in (ROOT / path).read_text(encoding="utf-8")


def test_dates_in_the_type_list_match_googles_changelog():
    """https://developers.google.com/search/updates and https://schema.org/docs/releases.html, read 2026-12-23."""
    rows = {line.split("|")[1].strip(): line
            for line in (ROOT / "skills/seo/references/schema-types.md").read_text(encoding="utf-8").splitlines()
            if line.startswith("|") and line.count("|") > 3}
    assert "2024-10-03" in rows["Product Certification markup"]
    assert "2025-12-08" in rows["PerformingArtsEvent"]
    quiz = [line for name, line in rows.items() if name.startswith("Education Q&A")]
    assert len(quiz) == 2
    for line in quiz:
        assert "2025-03-17" in line and "2025-04-01" in line and "in 2026" not in line and "| 2026 |" not in line
