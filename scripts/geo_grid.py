#!/usr/bin/env python3
"""Geo-grid arithmetic for the seo-maps skill. Standard library only, no network.

``plan`` turns a centre, a size and a spacing into the search points and the map
zoom. ``summary`` reads a saved grid and returns the numbers for the report.

Usage:
    python geo_grid.py plan --lat 30.2672 --lng -97.7431 --size 7 --radius-km 5 --json
    python geo_grid.py plan --lat 30.2672 --lng -97.7431 --size 7 --spacing-km 1.5 --json
    python geo_grid.py summary geo-grid-dentist-2026-12-22.json --json

Points are row by row from north-west to south-east. A results file is a JSON
object with ``ranks`` in that same order:

    {"ranks": [[1, 2, null], [1, 1, 3], [4, 2, null]], "depth": 20,
     "unchecked": [[0, 2]]}

A cell is the rank (1 or higher), or null when the business was not in the
results. ``depth`` is the number of results requested (default 20).
``unchecked`` lists the [row, column] of points whose search failed.

How misses count:
    not found   Counts as depth + 1 in average_rank and stays in the Top 3 share total.
    unchecked   Left out of every number and reported as points_unchecked, with
                status "partial". A failed search is not a missing rank.
"""

from __future__ import annotations

import argparse
import json
import math
import sys

KM_PER_DEGREE = 111.32
DEFAULT_DEPTH = 20
MAX_SIZE = 21  # 441 searches per keyword
MIN_ZOOM, MAX_ZOOM = 4, 18


def plan_grid(lat: float, lng: float, size: int, spacing_km: float) -> dict:
    """Return the grid points (row 0 is north, column 0 is west) and the zoom."""
    if not (math.isfinite(lat) and -85 <= lat <= 85):
        raise ValueError("lat must be between -85 and 85")
    if not (math.isfinite(lng) and -180 <= lng <= 180):
        raise ValueError("lng must be between -180 and 180")
    if size < 3 or size > MAX_SIZE or size % 2 == 0:
        raise ValueError(f"size must be an odd number from 3 to {MAX_SIZE}, so one point is the centre")
    if not math.isfinite(spacing_km) or spacing_km <= 0:
        raise ValueError("spacing must be greater than 0 km")
    middle = size // 2
    radius_km = middle * spacing_km
    if radius_km > 100:
        raise ValueError("the grid may reach at most 100 km from its centre")

    cosine = math.cos(math.radians(lat))
    # The business sits in the centre, so the view of an edge point has to
    # reach back to it. Formula and margin: maps-geo-grid.md.
    zoom = math.floor(math.log2(24045 * cosine / radius_km))
    zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))

    points = []
    for row in range(size):
        for col in range(size):
            point_lat = round(lat + (middle - row) * spacing_km / KM_PER_DEGREE, 7)
            point_lng = lng + (col - middle) * spacing_km / (KM_PER_DEGREE * cosine)
            point_lng = round((point_lng + 180) % 360 - 180, 7)
            points.append({
                "row": row, "col": col, "lat": point_lat, "lng": point_lng,
                "location_coordinate": f"{point_lat:.7f},{point_lng:.7f},{zoom}z",
            })
    return {
        "size": size, "spacing_km": round(spacing_km, 4), "radius_km": round(radius_km, 4),
        "zoom": zoom, "searches_per_keyword": len(points), "points": points,
    }


def _check_grid(data) -> tuple[list, int, set]:
    if not isinstance(data, dict) or not isinstance(data.get("ranks"), list):
        raise ValueError("the results file needs a JSON object with a 'ranks' list of rows")
    ranks, depth = data["ranks"], data.get("depth", DEFAULT_DEPTH)
    size = len(ranks)
    if not size or any(not isinstance(row, list) or len(row) != size for row in ranks):
        raise ValueError("'ranks' must be square: as many columns in every row as there are rows")
    if type(depth) is not int or depth < 1:
        raise ValueError("'depth' must be a whole number of 1 or more")
    listed = data.get("unchecked") or []
    if not isinstance(listed, list) or any(
        not isinstance(cell, list) or len(cell) != 2
        or any(type(n) is not int or not 0 <= n < size for n in cell) for cell in listed
    ):
        raise ValueError("'unchecked' must list [row, column] pairs inside the grid")
    unchecked = {tuple(cell) for cell in listed}
    for r, row in enumerate(ranks):
        for c, rank in enumerate(row):
            if rank is None:
                continue
            if type(rank) is not int or not 1 <= rank <= depth:
                raise ValueError(f"rank at row {r}, column {c} must be null or a whole number from 1 to {depth}")
            if (r, c) in unchecked:
                raise ValueError(f"row {r}, column {c} has a rank but is listed as unchecked")
    return ranks, depth, unchecked


def _mean(values: list):
    return round(sum(values) / len(values), 2) if values else None


def summarize(data) -> dict:
    """Return average rank, Top 3 share and quadrant averages for a results object."""
    ranks, depth, unchecked = _check_grid(data)
    size, middle = len(ranks), (len(ranks) - 1) / 2
    scored = {
        (r, c): depth + 1 if ranks[r][c] is None else ranks[r][c]
        for r in range(size) for c in range(size) if (r, c) not in unchecked
    }
    found = [rank for rank in scored.values() if rank <= depth]
    top3 = sum(1 for rank in found if rank <= 3)
    # The centre row and column belong to no quadrant.
    quadrants = {
        name: _mean([
            rank for (r, c), rank in scored.items()
            if (r - middle) * south > 0 and (c - middle) * east > 0
        ])
        for name, south, east in (("NW", -1, -1), ("NE", -1, 1), ("SW", 1, -1), ("SE", 1, 1))
    }
    top3_share = round(100 * top3 / len(scored), 1) if scored else None
    known = {name: value for name, value in quadrants.items() if value is not None}
    worst = max(known.values(), default=None)
    return {
        "status": "not_checked" if not scored else "partial" if unchecked else "complete",
        "size": size,
        "depth": depth,
        "points_total": size * size,
        "points_checked": len(scored),
        "points_unchecked": len(unchecked),
        "points_found": len(found),
        "points_not_found": len(scored) - len(found),
        "points_top3": top3,
        "top3_share": top3_share,
        "solv": top3_share,  # The name before 3.1.0, kept for saved files and scripts.
        "average_rank": _mean(list(scored.values())),
        "average_rank_found_only": _mean(found),
        "quadrant_average_rank": quadrants,
        "weakest_quadrants": [name for name, value in known.items() if value == worst],
    }


def heatmap(data) -> str:
    """Draw the grid as text: [n] centre, - not found, ? unchecked."""
    ranks, _, unchecked = _check_grid(data)
    size = len(ranks)
    lines = []
    for r, row in enumerate(ranks):
        cells = []
        for c, rank in enumerate(row):
            text = "?" if (r, c) in unchecked else "-" if rank is None else str(rank)
            cells.append(f"[{text}]" if size % 2 and r == c == size // 2 else text)
        side = "N" if r == 0 else "S" if r == size - 1 else "|"
        lines.append(f"  {side} " + " ".join(f"{cell:>4}" for cell in cells))
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Geo-grid points, zoom and summary numbers")
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="Compute the grid points and the map zoom")
    plan.add_argument("--lat", type=float, required=True, help="Latitude of the business")
    plan.add_argument("--lng", type=float, required=True, help="Longitude of the business")
    plan.add_argument("--size", type=int, default=7, help="Points per side, odd (default: 7)")
    distance = plan.add_mutually_exclusive_group()
    distance.add_argument("--spacing-km", type=float, help="Distance between neighbouring points")
    distance.add_argument("--radius-km", type=float, help="Distance from centre to edge (default: 5)")
    summary = commands.add_parser("summary", help="Compute the numbers for a saved grid")
    summary.add_argument("results", help="JSON results file, or '-' for stdin")
    for command in (plan, summary):
        command.add_argument("--json", action="store_true", help="Output as JSON")
    args = parser.parse_args()

    try:
        if args.command == "plan":
            spacing = args.spacing_km
            if spacing is None:
                radius = 5.0 if args.radius_km is None else args.radius_km
                spacing = 2 * radius / max(args.size - 1, 1)
            result = plan_grid(args.lat, args.lng, args.size, spacing)
        else:
            if args.results == "-":
                raw = sys.stdin.buffer.read()
            else:
                with open(args.results, "rb") as handle:
                    raw = handle.read()
            data = json.loads(raw.decode("utf-8-sig"))
            result = summarize(data)
    except (ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, indent=2))
    elif args.command == "plan":
        print(f"{result['size']}x{result['size']} grid, {result['spacing_km']} km apart, zoom {result['zoom']}, "
              f"{result['searches_per_keyword']} searches per keyword")
        for point in result["points"]:
            print(f"  row {point['row']} col {point['col']}: {point['location_coordinate']}")
    else:
        print(heatmap(data))
        if result["status"] == "not_checked":
            print("No point was checked, so there are no numbers.")
            return 0
        print(f"Top 3 share: {result['top3_share']}% ({result['points_top3']}/{result['points_checked']} checked points in top 3)")
        print(f"Average rank: {result['average_rank']} (a miss counts as {result['depth'] + 1}; "
              f"{result['points_not_found']} not found) | found points only: {result['average_rank_found_only']}")
        print(f"Weakest quadrant: {', '.join(result['weakest_quadrants']) or 'none'} "
              f"{result['quadrant_average_rank']}")
        if result["points_unchecked"]:
            print(f"Partial: {result['points_unchecked']} of {result['points_total']} points were not checked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
