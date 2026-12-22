<!-- Updated: 2026-12-22 -->
# Local SEO Ranking Signals & Benchmarks

## Source Key

- **Confirmed**: Google official documentation or employee statements
- **Study**: Data-driven industry research from recognized firms
- **Consensus**: Practitioner agreement without controlled testing
- **Caution**: Single-source or unverified claims

---

## Whitespark 2026 Local Search Ranking Factors

Published November 6, 2025, checked 2026-12-22: https://whitespark.ca/local-search-ranking-factors/. 47 experts surveyed across 187 factors. (Study: expert opinion, not measured by Google)

### Local Pack/Maps Factor Groups

| Factor Group | Weight | Trend |
|---|---|---|
| GBP Signals | **32%** | Stable (top group) |
| Review Signals | **~20%** | Up from ~16% in 2023 |
| On-Page Signals | ~15-19% | Slight decline |
| Link Signals | Declining | Continued multi-year drop |
| Behavioral/Engagement | Rising | Clicks, calls, direction requests |
| Citation Signals | Lower for Pack | But 3 of top 5 AI visibility factors are citation-related |
| Social Signals | New entry | First time measured |
| AI Search Signals | New category | Added for the first time |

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

XGBoost regression model, explains 92-93% of variance. (Study)

| Factor | Variance Explained |
|--------|-------------------|
| Proximity | **55.2%** |
| Review Count | **19.2%** |
| Domain Power | 5.9% |
| Semantic Relevance in Reviews | 5.3% |
| All others | <5% each |

---

## Review Benchmarks

### Sterling Sky Findings (2025, Study)

- **Magic 10 threshold**: Significant ranking boost at 10 reviews. 9-to-10 = noticeable increase. 10-to-11 = no similar bump.
- **18-Day Rule**: Rankings "fall off a cliff" if no new reviews for 3 weeks. Velocity > volume.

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
- Review deletion rates up **600%+** Jan-Jul 2025; 38% of deleted were 5-star (Study, GMBapi.com)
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
| Bing Places | Overhauled Oct 2025. Powers ChatGPT, Copilot, Alexa. 900M queries/day |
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
- **Photos**: "Likely a ranking benefit adding some vs none, but not continued benefit adding more" (WebFX). Geotagging has NO impact. 45% more direction requests with photos. (Study/Confirmed mix)
- **Attributes**: Identity attributes have minor, targeted impact for attribute-specific searches only (WebFX/Sterling Sky). General attributes are filter/informational, NOT direct ranking factors. (Study)

---

## Algorithm Updates Affecting Local (2025-2026)

| Update | Date | Impact | Source |
|--------|------|--------|--------|
| March 2025 Core | Mar 13-27 | Third-party reports: E-E-A-T emphasis, thin/AI content losses | Dates confirmed |
| June 2025 Core | Jun 30-Jul 17 | General quality focus (third-party reading) | Dates confirmed |
| August 2025 Spam | Aug 26-Sep 22 | Google named no target; third-party reports cite keyword stuffing, fake reviews, PBNs, with the Local Pack often stable | Dates confirmed |
| December 2025 Core | Dec 11-29 | Broad core update (rollout confirmed; "impact" is third-party interpretation; Google gave only generic guidance) | Dates confirmed |
| February 2026 Discover Update | Feb 5-27 | Discover-only; favored original/in-depth/local content, reduced clickbait | Dates confirmed |
| March 2026 Spam | Mar 24 (~19.5h) | Fast spam refresh; no local-specific guidance | Dates confirmed |
| March 2026 Core | Mar 27-Apr 8 | First core update of 2026 | Dates confirmed |
| May 2026 Core | May 21-Jun 2 | Second core update of 2026 | Dates confirmed |
| June 2026 Spam | Jun 24-26 | Normal spam update, all languages | Dates confirmed |
| August 2026 Spam | Aug 18-21 | Normal spam update | Dates confirmed |
| September 2026 Spam | Sep 24-Oct 8 (13 d 16 h) | Normal spam update; Google named no target | Dates confirmed |
| "Diversity Update" | 2025 | Harder to rank in both map pack AND organic simultaneously | Study (Sterling Sky) |

> **Note:** core-update *rollout dates* are Google-confirmed (Search Status Dashboard); the **"Impact" descriptions are third-party interpretation**; Google's only on-record statement for broad core updates is generic ("better surface relevant, satisfying content from all types of sites"). Do not present impact framing as Google fact.

---

Voice search, AI search impact on local, Local Pack structure and proximity: `local-search-behavior.md`.
