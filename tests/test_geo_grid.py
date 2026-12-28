"""Geo-grid points, zoom and summary numbers (scripts/geo_grid.py, #321)."""

from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import geo_grid  # noqa: E402
import runtime  # noqa: E402

REFERENCE = ROOT / "skills" / "seo" / "references" / "maps-geo-grid.md"


def test_points_run_from_north_west_to_south_east_around_the_centre():
    plan = geo_grid.plan_grid(30.2672, -97.7431, 7, 10 / 6)
    points = plan["points"]
    assert len(points) == plan["searches_per_keyword"] == 49
    assert (points[24]["lat"], points[24]["lng"]) == (30.2672, -97.7431)
    assert points[0]["lat"] > points[48]["lat"] and points[0]["lng"] < points[48]["lng"]
    # The edge is 5 km from the centre, checked with the haversine formula.
    lat1, lat2 = math.radians(points[3]["lat"]), math.radians(30.2672)
    assert 6371 * abs(lat1 - lat2) == pytest.approx(5, rel=0.01)
    lng1, lng2 = math.radians(points[21]["lng"]), math.radians(-97.7431)
    a = math.cos(lat2) ** 2 * math.sin((lng1 - lng2) / 2) ** 2
    assert 2 * 6371 * math.asin(math.sqrt(a)) == pytest.approx(5, rel=0.01)


@pytest.mark.parametrize("lat", [0, 30.2672, 52.5, -33.9, 64.1])
@pytest.mark.parametrize("size,radius", [(3, 2), (5, 3), (7, 5), (9, 8), (13, 15)])
def test_zoom_keeps_the_centre_inside_the_view_of_the_edge_points(lat, size, radius):
    plan = geo_grid.plan_grid(lat, 10, size, 2 * radius / (size - 1))
    half_view_km = 0.75 * 40075 * math.cos(math.radians(lat)) / 2 ** plan["zoom"]
    assert radius <= half_view_km
    assert half_view_km / 2 < 1.25 * radius, "one step closer would also have fitted"


def test_longitude_wraps_at_the_date_line():
    plan = geo_grid.plan_grid(-17.8, 179.99, 3, 5)
    assert all(-180 <= p["lng"] <= 180 for p in plan["points"])
    assert plan["points"][2]["lng"] < 0


@pytest.mark.parametrize("lat,lng,size,spacing", [
    (float("nan"), 0, 7, 1), (91, 0, 7, 1), (0, 181, 7, 1), (0, 0, 4, 1), (0, 0, 1, 1),
    (0, 0, 23, 1), (0, 0, 7, 0), (0, 0, 7, float("inf")), (0, 0, 7, 50),
])
def test_bad_plan_input_is_refused(lat, lng, size, spacing):
    with pytest.raises(ValueError):
        geo_grid.plan_grid(lat, lng, size, spacing)


def test_a_miss_counts_as_depth_plus_one():
    result = geo_grid.summarize({"ranks": [[1, 2, None], [3, 1, 4], [5, 5, 5]], "depth": 10})
    assert result["points_not_found"] == 1
    assert result["average_rank"] == round((1 + 2 + 11 + 3 + 1 + 4 + 15) / 9, 2)
    assert result["average_rank_found_only"] == round(26 / 8, 2)
    assert result["top3_share"] == round(400 / 9, 1)
    assert result["status"] == "complete"


def test_an_unchecked_point_is_not_a_miss():
    grid = {"ranks": [[1, 1, 1], [1, 1, 1], [1, 1, None]], "unchecked": [[2, 2]]}
    result = geo_grid.summarize(grid)
    assert (result["status"], result["points_checked"], result["points_unchecked"]) == ("partial", 8, 1)
    assert (result["average_rank"], result["top3_share"], result["points_not_found"]) == (1.0, 100.0, 0)
    assert result["quadrant_average_rank"]["SE"] is None
    assert "?" in geo_grid.heatmap(grid)


def test_a_grid_without_any_checked_point_has_no_numbers():
    grid = {"ranks": [[None] * 3] * 3, "unchecked": [[r, c] for r in range(3) for c in range(3)]}
    result = geo_grid.summarize(grid)
    assert result["status"] == "not_checked"
    assert result["average_rank"] is None and result["top3_share"] is None


@pytest.mark.parametrize("data", [
    [], {}, {"ranks": []}, {"ranks": [[1, 2], [1]]}, {"ranks": [[0]]}, {"ranks": [[21]]}, {"ranks": [["3"]]},
    {"ranks": [[True]]}, {"ranks": [[1]], "unchecked": [[0, 0]]}, {"ranks": [[None]], "unchecked": [[1, 0]]},
    {"ranks": [[1]], "depth": 0},
])
def test_bad_results_are_refused(data):
    with pytest.raises(ValueError):
        geo_grid.summarize(data)


def test_reference_example_matches_the_script():
    """The sample heatmap once claimed 28/49, average 3.4 and the wrong quadrant (E19)."""
    text = REFERENCE.read_text(encoding="utf-8")
    block = next(b for b in re.findall(r"^```\w*\n(.*?)^```", text, flags=re.DOTALL | re.MULTILINE) if "Top 3 share:" in b)
    rows = [line.split()[1:] for line in block.splitlines() if re.match(r"\s+[NS|]\s+[\d\[-]", line)]
    grid = {"ranks": [[None if c == "-" else int(c.strip("[]")) for c in row] for row in rows]}
    result = geo_grid.summarize(grid)
    assert len(rows) == 7
    assert geo_grid.heatmap(grid) in block
    assert f"Top 3 share: {result['top3_share']}% ({result['points_top3']}/49" in block
    assert f"Average rank: {result['average_rank']} " in block
    assert f"Weakest quadrant: {result['weakest_quadrants'][0]} " in block


def test_script_is_allowed_and_runs_from_the_command_line(tmp_path):
    assert "geo_grid.py" in runtime.ALLOWED_CORE_SCRIPTS
    path = tmp_path / "grid.json"
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps({"ranks": [[1, 2, 3]] * 3}).encode())
    script = str(ROOT / "scripts" / "geo_grid.py")
    good = subprocess.run([sys.executable, script, "summary", str(path), "--json"],
                          capture_output=True, text=True, timeout=60)
    assert good.returncode == 0 and json.loads(good.stdout)["average_rank"] == 2.0
    path.write_text("not json")
    bad = subprocess.run([sys.executable, script, "summary", str(path)],
                         capture_output=True, text=True, timeout=60)
    assert bad.returncode == 1 and bad.stderr.startswith("Error:")


@pytest.mark.parametrize("depth", [1, 2, 3, 20])
def test_checked_misses_never_count_as_top_three(depth):
    result = geo_grid.summarize({"depth": depth, "ranks": [[None] * 3 for _ in range(3)]})
    assert result["points_checked"] == result["points_not_found"] == 9
    assert result["points_found"] == result["points_top3"] == 0
    assert result["top3_share"] == 0.0
    assert result["average_rank"] == depth + 1


@pytest.mark.parametrize("depth, top3, share", [(1, 2, 66.7), (2, 2, 66.7), (3, 2, 66.7), (20, 1, 33.3)])
def test_only_checked_cells_affect_share_and_average(depth, top3, share):
    result = geo_grid.summarize({
        "depth": depth, "ranks": [[1, depth], [None, None]], "unchecked": [[1, 1]],
    })
    assert result["points_checked"] == 3
    assert result["points_found"] == 2
    assert result["points_top3"] == top3
    assert result["top3_share"] == share
    assert result["solv"] == share  # The older name still works.
    assert result["average_rank"] == round((1 + depth + depth + 1) / 3, 2)


def test_last_rank_at_search_depth_is_found():
    assert geo_grid.summarize({"depth": 20, "ranks": [[20]]})["points_found"] == 1
