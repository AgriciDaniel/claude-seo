# SERP Overlap Methodology

**Contents:** Core Principle; Scoring Algorithm; Optimization Strategy; Scoring Matrix Format; Anti-Patterns; Data Source Priority; Caching

## Core Principle

Two keywords that return the same Google results should be targeted by the same page.
Two keywords that return completely different results need separate pages. This is the
foundation of SERP-based clustering -- using Google's own ranking decisions to determine
content architecture rather than relying on keyword text similarity or stemming.

## Scoring Algorithm

### Step 1: Collect SERP Data

For each keyword in the candidate set, retrieve the top 10 organic results:
- Use DataForSEO `serp_organic_live_advanced`, or WebSearch as a proxy. WebSearch results are not
  Google rankings: use one source for all keywords and name it in the plan
- Extract only organic result URLs (ignore ads, featured snippets, PAA, knowledge panels)
- Keep URLs in organic ranking order and save them once per keyword.
- Page one often shows fewer than 10 organic results because SERP features take
  slots. Save the organic URLs that are there; do not pad to 10.
- Do not guess URLs, fill missing results, or include ads/PAA as organic results.

Save `serp-results.json` with a `serps` list. Each entry has a `keyword`, ranked
`urls`, and an optional `error` string when collection failed. This intentionally
incomplete example demonstrates missing-data reporting:

```json
{
  "serps": [
    {"keyword": "CRM software", "urls": ["https://example.com/crm"]},
    {"keyword": "best CRM", "urls": [], "error": "Search provider unavailable"}
  ]
}
```

The script accepts up to 200 keywords and 4 MiB of UTF-8 JSON. It considers only
the first 10 supplied organic positions, never a later result to fill a gap.

URL comparison normalizes scheme/host case, IDNA host names, default ports,
unreserved percent escapes, fragments, and known attribution parameters
(`utm_*`, `gclid`, `dclid`, `fbclid`, `msclkid`, `mc_cid`, `mc_eid`, `_ga`). It
preserves the scheme, path case, trailing slash, and all other query parameters.
Do not merge those page identities without redirect or canonical evidence.

### Step 2: Pairwise Comparison

Run the saved results through the bundled script:

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run serp_overlap.py serp-results.json > serp-overlap.json
```

The script normalizes and deduplicates each result set once, computes every
pairwise intersection, and reports the shared URLs. Copy its JSON output field `serp_matrix` into
`cluster-plan.json`; retain `pairs` and `coverage` as evidence.

Overlap is computed on the organic URLs actually present. A SERP is usable with
at least 5 unique valid URLs among its first 10 and no fetch error (`usable` in
`coverage`; `complete` still means all 10). A pair is compared at depth
`max(A, B)`, the size of the longer SERP, and scored on the 10-result scale:
`score = 10 x shared / depth` (`observed_shared_count`, `compared_depth`,
`depths`, `scaled` in `pairs`). When either SERP has all 10 the score is the
shared count; two SERPs with the same 9 URLs score 10. When both SERPs are short
the share is scaled, and `needs_review` is set if that moves the pair into a
different band than its raw shared count gives. If either side is not usable, its pair score is
`null` and the relationship is `inconclusive`: collect the missing results or
leave the relationship unresolved.

### Step 3: Apply Thresholds

Bands are shares of the compared depth (70%, 40%, 20%). At depth 10 they are the
shared counts below; at depth 9, 7 shared (7.8) is same post and 6 (6.7) is same
cluster. A fractional score goes by the band it falls in: below 7 is not same post.

| Overlap Score | Relationship | Action |
|--------------|-------------|--------|
| 7-10 | **Same post** | Merge keywords into one target page. Use higher-volume keyword as primary. |
| 4-6 | **Same cluster** | Place in same spoke cluster. May be separate posts or same post depending on volume difference. |
| 2-3 | **Interlink** | Place in adjacent clusters. Create cross-cluster internal links. |
| 0-1 | **Separate** | Different clusters entirely or exclude from current pillar topic. |

### Step 4: Handle Ambiguous Scores (3-4 Range)

Scores from 3 up to 5 are flagged `needs_review`. So is a pair compared below
7 URLs, where one URL moves the score by 1.5 points or more, and a pair of
unequal depths whose band would differ at the shorter SERP's depth (a 5-URL
SERP wholly inside a 10-URL one scores 5, same cluster, but would be same post
at depth 5). These require tiebreaking:
1. Check domain overlap (same domains but different pages = closer relationship)
2. Check intent alignment (same intent category = lean toward same cluster)
3. Check volume ratio (if one keyword has 10x+ more volume, it likely deserves its own post)
4. When in doubt, keep in same cluster with separate posts (err toward cohesion)

## Optimization Strategy

N keywords need N collected SERPs and N*(N-1)/2 local comparisons. For 40
keywords, collect 40 result sets and let the script compute all 780 comparisons.

### Pre-Grouping

1. Classify all keywords by intent (Informational, Commercial, Transactional)
2. Group keywords that share the same head term (e.g., "CRM software" variants)
3. Use the full computed matrix to check both within-group and boundary pairs
4. Revisit the intent grouping when the observed SERPs disagree with it

### Evidence Rules

- Intent or word similarity cannot substitute for a measured overlap score.
- A-B and B-C sharing 7 results does not prove that A-C shares 7 results. Check
  every pair before merging several keywords into one post.
- Missing, invalid, or duplicate results remain coverage gaps; do not assign a
  guessed score to make the matrix look complete.

## Scoring Matrix Format

Store the overlap data as a symmetric matrix in `cluster-plan.json`:

```json
{
  "serp_matrix": {
    "keywords": ["keyword-a", "keyword-b", "keyword-c"],
    "scores": [
      [10, 5, 1],
      [5, 10, 3],
      [1, 3, 10]
    ]
  }
}
```

The diagonal is 10 for a usable SERP and `null` for one that is not. Every pair
involving an unusable SERP is also `null`, with details in `coverage`. A pair
compared below depth 10 can carry one decimal (6.7).

## Anti-Patterns

1. **Never cluster by text similarity alone.** "Dog training tips" and "dog training
   classes" may have completely different SERPs despite similar text.
2. **Never use stemming-only grouping.** "Run" and "running" may target different
   intents entirely.
3. **Never assume related searches belong in the same cluster.** Verify with SERP data.
4. **Never ignore SERP feature differences.** If keyword A triggers a local pack and
   keyword B triggers a featured snippet, they likely need different content types
   even with moderate URL overlap.
5. **Never treat all domains equally.** Wikipedia and Reddit appear in many SERPs.
   Consider filtering out ubiquitous domains (top 5 most common) before scoring, or
   weighting domain-specific results higher.

## Data Source Priority

1. **DataForSEO** (if available): Most reliable, consistent SERP data. Use
   `serp_organic_live_advanced` with `location_name: "United States"` and `language_code: "en"`.
2. **WebSearch** (fallback): Adequate for clustering but results may vary by session.
   Run multiple searches for the same keyword and use the most common result set.

## Caching

Keep `serp-results.json` for the session and reuse it for every comparison.
Re-fetch only to fill coverage gaps or deliberately refresh a keyword. Collect
all results for the same location, language, device, and time window; the script
compares supplied URLs and cannot establish those collection conditions itself.
