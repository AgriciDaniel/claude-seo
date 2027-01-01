<!-- Updated: 2026-12-22 -->
# Local SEO Ranking Signals & Benchmarks

**Contents:** Source Key; Whitespark 2026 Local Search Ranking Factors; Search Atlas ML Study (August 2025); Review Benchmarks; Citation Source Tiers; GBP Feature Status (checked 2026-12-22); Algorithm Updates Affecting Local

## Source Key

- **Confirmed**: Google official documentation or employee statements
- **Study**: Data-driven industry research from recognized firms
- **Consensus**: Practitioner agreement without controlled testing
- **Caution**: Single-source or unverified claims

A number without a link was not found at a primary source or not looked up in the check of 2026-12-23: use it as background and do not quote it to a client.

---

## Whitespark 2026 Local Search Ranking Factors

Published November 6, 2025, checked 2026-12-22: https://whitespark.ca/local-search-ranking-factors/. 47 experts surveyed across 187 factors. (Study: expert opinion, not measured by Google)

### Local Pack/Maps Factor Groups

Shares and trend from the survey's charts
([2026](https://static.whitespark.ca/lsrf-2026/ranking-factor-groups.png),
[over time](https://static.whitespark.ca/lsrf-2026/change-over-time.png), read 2026-12-23):

| Factor Group | Local pack | 2023 | Local organic | AI search |
|---|---|---|---|---|
| GBP signals | **32%** | 31% | 7% | 12% |
| Review signals | **20%** | 17% | 6% | 16% |
| On-page signals | 15% | 18% | 33% | 24% |
| Behavioural signals | 9% | 9% | 10% | 4% |
| Link signals | 8% | 11% | 24% | 13% |
| Citation signals | 6% | 7% | 7% | 13% |
| Personalization | 6% | 7% | 8% | 9% |
| Social signals | 4% | not asked | 5% | 9% |

Social signals were left out of earlier surveys and came back in 2026. AI search visibility is a
scoring column of its own, and 3 of its top 5 single factors are about citations.

### Top 15 Individual Local Pack Factors

1. Primary GBP category (score: 227)
2. Proximity of address to the point of search (score: 225)
3. Keywords in GBP business title (score: 223)
4. Physical address in the city of search (score: 213)
5. Business open at time of search (score: 189)
6. High numerical Google ratings (4-5) (score: 181)
7. Address showing on GBP (not SAB) (score: 176)
8. Additional GBP categories (score: 173)
9. Quantity of native Google reviews with text (score: 170)
10. Proper placement of the map pin (score: 165)
11. Recency of reviews
12. Proximity of address to centroid
13. Click-through rate from local pack/Maps results
14. Sustained influx of reviews over time
15. HTML NAP matching GBP NAP

Further down: dedicated page per service is number 24, verified GBP number 29. Keywords in the title help only when they are part of the real business name; adding them breaks Google's name rules.

### Top Negative Factors

1. Business marked as permanently closed (score: 217)
2. Incorrect primary category (score: 214)
3. Other profiles in the same category at the same address (score: 188)
4. Low Google review ratings, 1-2 (score: 168)
5. Business marked as temporarily closed (score: 166)

---

## Search Atlas ML Study (August 2025)

XGBoost regression model ([Study](https://searchatlas.com/blog/gbp-ranking-factors-for-local-seo-proximity-reviews-relevance/), read 2026-12-24).

The whole model explains 92-93% of variance; the table shows each factor's weight in it. For positions 1 to 10 proximity weighs 36.2%.

| Factor | Weight, positions 1 to 21 |
|--------|-------------------|
| Proximity | **55.2%** |
| Review Count | **19.2%** |
| Domain Power | 5.9% |
| Semantic Relevance in Reviews | 5.3% |
| All others | <5% each |

---

## Review Benchmarks

### Sterling Sky Case Examples (Caution: single clients, not rules)

- **Ten reviews**: in a small test reported on 2022-11-07, one listing gained rankings when it passed 10 reviews ([SER](https://www.seroundtable.com/google-local-reviews-number-34367.html), second hand, read 2026-12-23).
- **Review pause**: one dental client with 60+ reviews a month stopped for 18 days and its rankings "fell off a cliff" ([Sterling Sky, 2025](https://www.sterlingsky.ca/what-gets-you-ranking-for-near-me-2025/), read 2026-12-23).

### BrightLocal LCRS 2026 (February 2026, Study)

| Metric | Value |
|--------|-------|
| Only care about reviews in last 3 months | 74% |
| "Always" read reviews | 41% (up from 29% in 2025) |
| Only use 4.5+ stars | 31% (up from 17% in 2025) |
| Only use 4+ stars | 68% (up from 55% in 2025) |
| Consumers use average review sites | 6 platforms |

### Review Platform Usage (BrightLocal 2026)

| Platform | Usage | Trend |
|----------|-------|-------|
| Google | 71% | Down from 83% in 2025 |
| Instagram | 37% | Rising |
| TikTok | 29% | Rising |
| Apple Maps | 27% | Up from 14% in 2025 |

### Enforcement

- Google blocked or removed **over 292 million policy-violating reviews** in 2025 (Confirmed, [Google, 2026-04-16](https://blog.google/products-and-platforms/products/maps/new-ways-were-protecting-businesses-on-maps/))
- FTC Consumer Review Rule effective Oct 21, 2024: penalties up to **$53,088/violation** (Confirmed, US law; unchanged for 2026 because the 2026 inflation adjustment was cancelled, Federal Register 2026-09-15)
- **Review gating prohibited** by both Google (fake engagement policy) and FTC (Confirmed)

### Asking for Reviews: Google's Limits

Put these next to every review strategy recommendation (Confirmed,
[policy](https://support.google.com/contributionpolicy/answer/7400114), checked 2026-12-22). A business may ask for honest reviews. It must not:

- offer payment, discounts or free goods for a review, or for changing or removing one
- ask only happy customers, or discourage negative reviews
- require or pressure people to review while they are on the premises
- ask for specific content, including the name of a staff member
- have staff collect a set number of reviews

---

## Citation Source Tiers

### Tier 1 (Universal, All Industries)

| Source | Why It Matters |
|--------|---------------|
| Google Business Profile | Primary local signal source |
| Apple Business | Free, in 200+ countries and regions since 2026-04-14. Replaces Business Connect, Business Manager and Business Essentials; claimed locations move over. Ads on Apple Maps: U.S. and Canada only (Confirmed, [Apple, 2026-03-24](https://www.apple.com/newsroom/2026/03/introducing-apple-business-a-new-all-in-one-platform-for-businesses-of-all-sizes/)). 27% use Apple Maps for reviews (BrightLocal 2026) |
| Bing Places | Relaunched October 2025; Microsoft names Bing Maps and Copilot as its users ([Bing](https://blogs.bing.com/search/October-2025/Introducing-the-New-Bing-Places-for-Business-Built-for-Business-Owners,-Powered-by-Research), read 2026-12-23) |
| Facebook | Social + citation signal |
| Yelp | Still ranks on page 1 for many local queries |

### Tier 2 (Broad Directories)

BBB, YellowPages, Manta, Superpages, Foursquare, Nextdoor

### Tier 3 (Data Aggregators)

| Aggregator | Partnerships |
|-----------|-------------|
| Data Axle (formerly Infogroup) | Google, Bing, Apple |
| Foursquare | Merged with Factual. Powers Uber, Nextdoor, Yahoo, ChatGPT. 500M+ devices |
| Neustar/TransUnion Digital | 80+ platform partnerships including Bing, Apple |

### Industry-specific directories: see `local-schema-types.md`

---

## GBP Feature Status (checked 2026-12-22)

### Deprecated/Removed

| Feature | Date | Replacement |
|---------|------|------------|
| GBP Messaging/Chat | Jul 31, 2024 | WhatsApp, text message or Facebook Messenger as a chat option, for verified profiles in select regions ([Google](https://support.google.com/business/answer/15013580)) |
| Call History/Tracking | Jul 31, 2024 | None |
| GBP-hosted websites (`business.site`, `negocio.site`) | Mar 5, 2024; redirects ended Jun 10, 2024 ([Google, archived](https://web.archive.org/web/20240620152702/https://support.google.com/business/answer/14368911)) | An own website. Links to these domains are dead |
| School reviews/ratings | Apr 30, 2025 | None |
| Q&A (API; public Q&A being phased out) | API discontinued Nov 3, 2025 | Put FAQs on the website; answer questions in reviews and the description |

### Active Features

Posts (with scheduling), Services menu, Attributes (including identity: Women-led, Eco-friendly), Photos/Video, Local Lists (Local Gems, Trending, Top List), AI-generated "Suggest Description", chat options (see above)

The **Google Verified badge** is not a profile feature. It belongs to Local Services Ads and needs that program's screening ([Google](https://support.google.com/localservices/answer/16498018)). A claimed and verified profile does not have it by default.

### Key GBP Insights

- **Posts**: No direct ranking impact (WebFX empirical testing). Can trigger Post Justifications. (Study)
- **Photos**: "Likely a ranking benefit adding some vs none, but not continued benefit adding more" (WebFX). Geotagging has NO impact. (Study)
- **Attributes**: Identity attributes have minor, targeted impact for attribute-specific searches only (WebFX/Sterling Sky). General attributes are filter/informational, NOT direct ranking factors. (Study)

---

## Algorithm Updates Affecting Local

Names, dates and state of Google's core, spam and Discover updates have one home, `${CLAUDE_PLUGIN_ROOT}/data/google-updates.json`. Read it with:

`"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run seo_updates.py --since 2025 --kind core --kind spam --kind discover --limit 0 --json`

If `freshness.stale` is true, check https://status.search.google.com/ before you link a ranking change to an update. An entry with `end_date_unknown` may have ended before the asked date.

Third-party readings, not Google statements: reports on the August 2025 spam update named keyword stuffing, fake reviews and PBNs, with the Local Pack often stable. Sterling Sky's 2025 study of a "Diversity Update" found it harder to rank in the map pack and in organic results at the same time.

> **Note:** rollout dates are confirmed by Google (Search Status Dashboard). For broad core updates Google gives only a general statement ("designed to better surface relevant, satisfying content for searchers from all types of sites"). Never present a third-party reading as a Google fact.

---

Voice search, AI search impact on local, Local Pack structure and proximity: `local-search-behavior.md`.
