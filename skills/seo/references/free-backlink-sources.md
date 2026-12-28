# Free Backlink Data Sources

**Contents:** Source Comparison; Confidence Weighting; Source Details; When to Recommend DataForSEO Upgrade; Data Quality Reality Check; Five Systematic Biases in Free Data

Reference for the seo-backlinks skill. Loaded on demand when analyzing backlinks
with free sources.

## Source Comparison

| Source | Auth | Any Domain? | What it gives | Rate Limit |
|--------|------|-------------|---------------|------------|
| **Bing Webmaster** | API key (free) | Verified sites only | Sample of inbound links with anchor text | Generous |
| **Common Crawl** | None (public) | Yes | Domain rank and presence only | N/A |
| **Verification Crawler** | None | Yes | Whether known links still exist | 1 req/s per domain |
| **DataForSEO** (paid) | API key | Yes | Links, anchors, referring domains, spam score, history | Per plan |

How much of the web each source covers is not published in a comparable way. Do
not state a coverage percentage; say which source was used and what it cannot show.

## Confidence Weighting

When merging data from multiple sources, apply confidence weights to each metric:

| Source | Weight | Rationale |
|--------|--------|-----------|
| DataForSEO | 1.00 | Commercial-grade, real-time, comprehensive |
| Verification Crawler | 0.95 | Direct observation (binary: link exists or not) |
| Bing Webmaster | 0.70 | Own index, authoritative for Bing-indexed pages |
| Common Crawl | 0.50 | Domain-level only, each release covers three crawl months, no anchor text |

**Composite formula:**
```
weighted_score = Σ(source_score × confidence × factor_weight) / Σ(confidence × factor_weight)
```

**When only Common Crawl is available, do not produce a health score at all.**
Not a capped one, not an "approximate" one. Common Crawl supplies domain-level
rank and presence signals only -- it carries none of the referring-domain quality,
anchor, or toxicity data a health score claims to summarise, so any number derived
from it reads as "this profile is weak" when the truth is "we have no data."

Report `Not Assessed` in place of the score, surface the rank/presence data that
Common Crawl *does* support as low-confidence findings, and note "limited to
domain-level metrics" in the report. The same applies to any finding that rests on
Common Crawl alone or is written with `source: not-assessed`.

This is enforced, not advisory: `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run validate_backlink_report.py` fails
a report (`status: FAIL`) that carries a score in any of these cases. See the
`seo-backlinks` skill's "MUST NOT: score what you did not measure" section.

## Source Details

### Bing Webmaster Tools (Tier 1)
- **Endpoint:** `https://ssl.bing.com/webmaster/api.svc/json/`
- **Free tier:** Unlimited for verified sites
- **Signup:** https://www.bing.com/webmasters (Microsoft account)
- **Comparison:** Backlink-domain gaps between two registered properties that
  are accessible to the same API account
- **Data:** Inbound-link source URL, target URL, anchor text, sampled link
  counts, and referring-domain comparison totals
- **Command:** `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run bing_webmaster.py`
- **Commands:** `links`, `counts`, `compare` (comparison requires both
  properties to be registered to the same API account)
- **Blind spots:** Only Bing-indexed pages, verified sites only,
  no follow/nofollow flag, no country, no authority metrics, no spam scoring

### Common Crawl Web Graph (Always Available)
- **Data source:** `s3://commoncrawl/projects/hyperlinkgraph/`
- **Releases:** Each id names the three crawl months it covers (e.g., cc-main-2026-jul-aug-sep). The script reads Common Crawl's `graphinfo.json` and uses the newest release listed, falling back to a built-in list if that cannot be read
- **No auth needed:** Public data, free to download
- **Data:** PageRank, harmonic centrality, both rank positions and host count. Not referring domains
- **Command:** `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run commoncrawl_graph.py`
- **Input:** a registrable domain or a URL on it; international names are converted. A subdomain is an error that names the domain to enter, because the graph holds registrable domains only. When it names a shared platform (myshopify.com, vercel.app, wixsite.com, github.io), do not run it again; report `Not Assessed`
- **Download limit:** the rank file is about 2.4 GB (HEAD request 2026-12-22) and lists the highest harmonic centrality first. The script stops after 500 MiB, which reached about the first 22 million of 126 million domains. A domain below that gets `status: "below_scanned_range"` and `domains_scanned`: report "not among the first N domains read", never "not in Common Crawl" and never zero
- **Full download:** `--full-download` reads the whole file and prints the size first. Each new domain costs the download again. Ask the user before you use it, and run it in the background
- **Cache:** `~/.cache/claude-seo/commoncrawl/` (90-day TTL)
- **Blind spots:** No anchor text, no page-level data, freshness limited to the release's crawl months,
  domain-level only (e.g., "nytimes.com links to example.com" but not which page)

### Verification Crawler (Always Available)
- **No auth needed:** Uses existing fetch_page.py + parse_html.py
- **Data:** Binary verification (link exists/lost/moved), anchor text, rel attributes
- **Command:** `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run verify_backlinks.py`
- **Input:** JSON file with `[{"source_url": "..."}]` entries
- **Polite crawling:** 1 second before the next request to the same domain. A redirect is followed at once
- **Best for:** Checking if known backlinks still exist, monitoring link health

## When to Recommend DataForSEO Upgrade

Suggest the paid DataForSEO extension when:
- User needs **toxic link detection** with spam scoring (free sources have none)
- User needs **competitor gap analysis** at scale or against an unregistered
  domain (Bing comparison is limited to properties accessible to the account)
- User needs **link velocity trends** (new/lost links over time)
- User needs **real-time data** (free sources update monthly at best)
- User manages **multiple client sites** (free tier limits are per-account)
- User needs a **full link list for a disavow review** (see the two-part test in `backlink-quality.md`)

## Data Quality Reality Check

- Free sources show only part of a profile. How large that part is for a given site is unknown
- Missing data is not a finding: report it as "Not assessed"
- **Referring domain count matters more than raw backlink count** for SEO

## Five Systematic Biases in Free Data

1. **Popularity bias:** Free tools crawl popular sites more, underrepresenting niche sites
2. **Truncation bias:** All free tools cap at 100-1,000 links, hiding the long tail
3. **Own-site restriction:** GSC and Bing Webmaster Tools only work for verified properties
4. **Missing quality metrics:** Raw CC data lacks authority/toxicity scores
5. **Freshness lag:** Free sources update monthly at best vs. minutes for commercial
