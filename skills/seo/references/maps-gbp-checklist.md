<!-- Updated: 2026-12-22 -->
# GBP Profile Completeness Checklist (Via API)

**Contents:** Sources; Scoring System; Critical Fields (Direct Ranking Impact); Important Fields (Significant Influence); Supplementary Fields (Supporting Signals); Industry-Specific Weight Adjustments; Score Interpretation; Data Mapping (DataForSEO → Checklist); Business Profile API Changes

This checklist scores a Google Business Profile using data retrieved from
the DataForSEO My Business Info API. It measures profile completeness on
the maps PLATFORM, not on-page signals (seo-local handles on-page).

## Sources

- Google official: https://support.google.com/business/answer/7091
- Whitespark 2026 Local Search Ranking Factors (Study)
- BrightLocal LCRS 2026 (Study)

---

## Scoring System

Each field: **Present + Optimized = 2pts**, **Present = 1pt**, **Missing = 0pts**

Normalize to a 0-100 scale: `(score / applicable points) * 100`. With all 25 rows
that is `(score / 50) * 100`. A row marked N/A or Unknown leaves both sides, so it
neither costs nor earns points. Say how many of the 25 rows were scored.

---

## Critical Fields (Direct Ranking Impact)

| # | Field | Points | Optimized Criteria |
|---|-------|--------|-------------------|
| 1 | **Primary category** | 2 | Most specific subtype for industry (e.g., "Cosmetic Dentist" not "Dentist") |
| 2 | **Additional categories** | 2 | 3-5 relevant categories (optimal: 4 additional per BrightLocal) |
| 3 | **Business name** | 2 | Matches real-world name exactly (no keyword stuffing) |
| 4 | **Physical address** | 2 | Complete, matches website NAP |
| 5 | **Phone number** | 2 | Local number (not toll-free), matches website |
| 6 | **Website URL** | 2 | Points to correct page (not strongest page -- Diversity Update risk) |
| 7 | **Business hours** | 2 | Complete with special/holiday hours. Open-at-search-time = factor #5 |
| 8 | **Verified status** | 2 | Listing claimed and verified by its owner (`is_claimed`) |

**Subtotal: 16 points (8 fields)**

---

## Important Fields (Significant Influence)

| # | Field | Points | Optimized Criteria |
|---|-------|--------|-------------------|
| 9 | **Business description** | 2 | 250-750 chars, includes primary service + location keywords naturally |
| 10 | **Services list** | 2 | All core services listed with descriptions |
| 11 | **Products** | 2 | Key products/services with prices (if applicable) |
| 12 | **Photos** | 2 | 10+ photos across types: logo, cover, interior, exterior, team, products |
| 13 | **Photo recency** | 2 | Photos uploaded within last 30 days |
| 14 | **Attributes** | 2 | Relevant attributes set (accessibility, payments, amenities, identity) |
| 15 | **Service areas** | 2 | Defined for SABs, up to 20 areas (cities or zip codes) |
| 16 | **Menu/services link** | 2 | Menu URL (restaurants) or services URL (others) |

**Subtotal: 16 points (8 fields)**

---

## Supplementary Fields (Supporting Signals)

| # | Field | Points | Optimized Criteria |
|---|-------|--------|-------------------|
| 17 | **Google Posts** | 2 | Active posting (1+/week). Types: update, offer, event ([Google](https://support.google.com/business/answer/7342169), read 2026-12-23). Products have their own field |
| 18 | **Post recency** | 2 | Post within last 7 days |
| 19 | **Booking link** | 2 | Appointment/reservation URL configured |
| 20 | **Social profiles** | 2 | Linked via `sameAs` or GBP social links |
| 21 | **Logo** | 2 | High-quality square logo uploaded |
| 22 | **Cover photo** | 2 | On-brand, high-resolution cover image |
| 23 | **Videos** | 2 | At least 1 video uploaded |
| 24 | **Owner responses** | 2 | Responding to reviews (target: 80%+ response rate) |
| 25 | **Q&A engagement** | 2 | Score only when public Q&A still shows for the listing; otherwise mark N/A and check website FAQ coverage instead. Google's Q&A API was discontinued 2025-11-03 |

**Chat option (check, no points):** verified profiles in select regions can add WhatsApp, text message or Facebook Messenger. If it is missing, suggest it. Details: `local-seo-signals.md`, GBP Feature Status.

**Subtotal: 18 points (9 fields)**

---

## Industry-Specific Weight Adjustments

When scoring, apply multipliers to fields that matter more for specific industries:

### Restaurant
- Menu/services link: **x2** (critical for food-related searches)
- Photos: **x1.5** (food photos drive engagement)
- Booking link: **x1.5** (reservation systems expected)
- Attributes: **x1.5** (dietary, dine-in/takeout/delivery critical)

### Healthcare
- Business hours: **x1.5** (patients need accurate hours)
- Attributes: **x1.5** (insurance, accessibility, telehealth)
- Services list: **x2** (insurance and procedure matching)

### Legal
- Business description: **x1.5** (practice area clarity)
- Services list: **x2** (practice area matching drives visibility)
- Photos: **x0.5** (less impactful for legal)

### Home Services
- Service areas: **x2** (SAB model depends on this)
- Business hours: **x1.5** (emergency availability)
- Photos: **x1.5** (before/after project photos)

### Real Estate
- Photos: **x2** (property photos critical)
- Social profiles: **x1.5** (agent branding)
- Posts: **x1.5** (listing updates)

### Automotive
- Products: **x2** (vehicle inventory)
- Photos: **x2** (vehicle photos)
- Services list: **x1.5** (sales + service departments)

### Re-normalization After Multipliers

After applying industry multipliers, re-normalize so the total remains 0-100:
```
final_score = (weighted_raw_score / max_possible_weighted_score) * 100
```
Leave N/A and Unknown rows out of both sums.
This ensures consistent scoring regardless of which industry multipliers are active.

---

## Score Interpretation

| Score | Rating | Action |
|-------|--------|--------|
| 90-100 | Excellent | Maintain posting cadence and photo freshness |
| 75-89 | Good | Fill remaining gaps in supplementary fields |
| 50-74 | Needs Work | Missing important fields, address Critical + Important gaps |
| 25-49 | Poor | Major profile gaps hurting visibility. Prioritize Critical fields |
| 0-24 | Critical | Profile barely exists or unclaimed. Start with verification + Critical fields |

---

## Data Mapping (DataForSEO → Checklist)

| Checklist Field | DataForSEO My Business Info Field |
|----------------|----------------------------------|
| Primary category | `category` |
| Additional categories | `additional_categories` |
| Business name | `title` |
| Address | `address`, `address_info` |
| Phone | `phone` |
| Website | `url`, `domain` |
| Hours | `work_time.work_hours` |
| Description | `description` |
| Services | `services` |
| Photos | `total_photos`, `main_image` |
| Logo | `logo` |
| Booking link | `book_online_url`, `local_business_links` |
| Attributes | `attributes.available_attributes` |
| Popular times | `popular_times` |
| Posts | My Business Updates API |
| Verified status | `is_claimed` |

`is_claimed` is the boolean on DataForSEO
`business_data/google/my_business_info/live` (and on maps search directory
items). It shows whether the owner verified the listing on Google Maps:
https://docs.dataforseo.com/v3/business_data/google/my_business_info/live/

Score the Verified status row from that value. `true` means the owner claimed
and verified the listing (2 points). `false` means the listing is unclaimed (0
points). If `is_claimed` is absent, record Unknown (manual check required). Do
not infer verification from profile completeness or from the listing appearing
in Maps.

This is not the Google Verified badge. That badge belongs to Local Services Ads
and needs its own screening
([Google](https://support.google.com/localservices/answer/16498018), checked
2026-12-22). Mention it only for businesses that run those ads.

A field the response does not contain is Unknown, not 0. Score 0 only when the
field is there and empty, or a manual check found nothing.

---

## Business Profile API Changes

For clients whose own tools use the API. This plugin does not call it. Source and full list: https://developers.google.com/my-business/content/latest-updates (page dated 2026-12-15).

- **Deadline 2027-01-31:** Google stops sending notifications to Pub/Sub topics that are not verified as belonging to the caller's Google Cloud project. Fix: save the notification setting again (`accounts.updateNotificationSetting`) with credentials from the project that owns the topic. Earlier notices said 2026-12-15
- 2026-12-08: Reviews API in alpha (list, search, summary, reply)
- 2026-12-01: offline video verification
- 2026-11-02: edit status per field, with the reason when an edit was rejected (alpha)
- 2026-10-09: gluten-free and dairy-free labels for menu items
- 2026-07-01: policy violation status of review replies
