<!-- Updated: 2026-12-22 -->
# Geo-Grid Rank Tracking Algorithm

**Contents:** Concept; Grid Points and Zoom; DataForSEO Integration; Summary Numbers; Multi-Keyword Grid; Cost Warning Template

## Concept

Geo-grid rank tracking simulates Google Maps searches from multiple GPS
coordinates around a business to show how rankings vary across a geographic
area. The output is a heatmap revealing where the business ranks well (green)
and where competitors dominate (red).

The script does all the arithmetic. Do not compute points, zoom, averages or
the Top 3 share yourself.

---

## Grid Points and Zoom

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run geo_grid.py plan --lat <lat> --lng <lng> --size 7 --radius-km 5 --json
```

Use `--spacing-km` instead of `--radius-km` to set the distance between points.
The size must be odd (3 to 21), so the middle point is the business itself. The
output holds `zoom`, `searches_per_keyword` and one `location_coordinate` per
point, row by row from north-west to south-east.

| Grid | Points | Typical Radius | Best For |
|------|--------|---------------|----------|
| 3x3 | 9 | 2 km | Quick snapshot, low budget |
| 5x5 | 25 | 3 km | Standard urban audit |
| **7x7** | **49** | **5 km** | **Default. Best balance of coverage and cost** |
| 9x9 | 81 | 8 km | Suburban/wide service area |
| 13x13 | 169 | 15 km | Rural or large metro |

**Radius guidelines:** Urban dense = 2-5 km, suburban = 5-10 km, rural = 10-25 km.

### How the zoom is chosen

One zoom for the whole grid, wide enough that the view of an edge point still
reaches the business in the centre:

```
zoom = floor(log2(24045 * cos(center_lat) / radius_km)), clamped to 4..18
```

A map tile is `40075 * cos(lat) / 2^zoom` km wide and a portrait mobile view is
about 1.5 tiles wide, so half a view covers the radius with 25% to spare. Example:
5 km around Austin (latitude 30.27) gives zoom 12.

- **Why not a closer zoom:** Maps results cover the visible map area
  (`search_this_area` is on by default). If the business lies outside the view of
  an edge point, it reads as "not ranked" there although it was never in view.
- **Why not leave it out:** without a zoom DataForSEO uses 17z
  ([docs](https://docs.dataforseo.com/v3/serp/google/maps/live/advanced/),
  checked 2026-12-22), far too close for a grid.
- **Repeat scans:** compare only scans with the same zoom, size and radius.
  Scans made before claude-seo 3.1 used the point spacing instead of the radius
  and are usually one or more steps closer. Do not chart them together.

**Credit:** formula from OpenSEO (MIT),
[`src/shared/local-seo.ts`](https://github.com/every-app/open-seo/blob/main/src/shared/local-seo.ts).

---

## DataForSEO Integration

Send one Google Maps SERP request per point:

```json
{
  "keyword": "dentist",
  "location_coordinate": "30.3121156,-97.7951046,12z",
  "language_code": "en",
  "device": "mobile",
  "depth": 20
}
```

**One task per request:** this is a Live endpoint, and Live endpoints accept
exactly one task per POST. A 7x7 grid is 49 separate requests. They may run in
parallel, within the general limit of 10,000 API calls per minute and any endpoint limits.

### Reading the result at each point

- **Match the business by `cid` or `place_id`**, not by name alone. Names
  collide, for example two "Smith Plumbing" listings. Use the name only when no
  ID is known.
- **A missing rank needs the result count beside it.** With all 20 results back
  (the `depth`) and the business not among them, it was outranked. With fewer,
  the area has few listings for that search. Report the two separately.
- **A failed request is not a missing rank.** List that point under `unchecked`.

---

## Summary Numbers

Save one file per keyword, then let the script read it:

```json
{"business": "Smith Dental", "keyword": "dentist", "location": "Austin, TX",
 "date": "2026-12-22", "size": 7, "radius_km": 5, "zoom": 12, "depth": 20,
 "top3_share": null, "ranks": [[1, 1, 2, 3, 5, 8, null], "..."], "unchecked": []}
```

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run geo_grid.py summary <results>.json
```

Add `--json` for the raw numbers and copy its `top3_share` into the saved file.

| Number | Meaning |
|--------|---------|
| `top3_share` | Top 3 share in percent: checked points with rank 1 to 3, divided by all checked points. `solv` is the older name of the same number |
| `average_rank` | Mean over all checked points. A not-found point counts as `depth + 1` (21 at `depth: 20`), because an average over found points only makes a weak grid look strong |
| `average_rank_found_only` | Mean over found points. Show it only beside `average_rank` |
| `weakest_quadrants` | Quadrant with the highest average rank. The centre row and column belong to no quadrant |
| `status` | `complete`, `partial` (some points unchecked, say how many) or `not_checked` (no numbers) |

### Top 3 Share Interpretation

| Top 3 share | Interpretation |
|------|---------------|
| 80-100% | Dominant. Business owns the local area. |
| 60-79% | Strong. Visible in most of the service area. |
| 40-59% | Moderate. Significant gaps in coverage. |
| 20-39% | Weak. Competitors dominate most areas. |
| 0-19% | Critical. Nearly invisible in maps results. |

### Example Output

```
  N    1    1    2    3    5    8    -
  |    1    1    1    2    3    6    9
  |    2    1    1    1    2    4    7
  |    3    2    1  [1]    1    3    5
  |    5    3    2    1    2    4    8
  |    8    5    3    2    3    6    -
  S    -    8    5    4    5    9    -
Top 3 share: 55.1% (27/49 checked points in top 3)
Average rank: 4.98 (a miss counts as 21; 4 not found) | found points only: 3.56
Weakest quadrant: SE {'NW': 1.22, 'NE': 7.22, 'SW': 6.67, 'SE': 8.78}
```

`[n]` is the centre, `-` means not found, `?` means the point was not checked.

---

## Multi-Keyword Grid

For comprehensive analysis, scan 2-3 keywords on the same grid:

1. Primary service keyword (e.g., "dentist")
2. Brand + location (e.g., "Smith Dental Austin")
3. Long-tail intent (e.g., "emergency dentist near me")

---

## Cost Warning Template

Number of calls = `searches_per_keyword` x keywords. Take the price per call from
`${CLAUDE_PLUGIN_ROOT}/skills/seo-dataforseo/references/cost-tiers.md`. Before
running a scan, display:

```
Geo-Grid Scan Estimate:
  Grid: 7x7 (49 points)
  Keywords: 3
  API calls: 147
  Estimated cost: $<calls x price per live call>, paid from your DataForSEO credits
```

This shows the price. The approval follows the cost rules at the top of `seo-maps`.
