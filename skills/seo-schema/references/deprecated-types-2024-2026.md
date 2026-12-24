# Deprecated Schema.org rich result types (2024-2026)

Authoritative reference for every rich result Google retired during the
2024-2025 cleanup. Whenever a user asks for one of these, the
`seo-schema` skill must explain that the type is deprecated and either
redirect to an active alternative or note that no replacement exists.

## Retired June 12, 2025

Announced at
[Simplifying our Search rich results](https://developers.google.com/search/blog/2025/06/simplifying-search-results)
(developers.google.com/search/blog).

These are names of Google features. Look for the markup in brackets, taken from Google's own
guides ([archived June 2025](https://web.archive.org/web/20250620/https://developers.google.com/search/docs/appearance/structured-data/vehicle-listing),
read 2026-12-23). `VehicleListing`, `EstimatedSalary`, `LearningVideo` and `CourseInfo` are not
schema.org types: a page that has one of them has made-up markup. `Car`, `Offer`, `Occupation`
and `VideoObject` are still valid, so report them only as Info: no rich result from this feature.

| Feature (markup) | Retired | Notes |
|---|---|---|
| **Vehicle Listing** (`Car` with `Offer`) | June 2025 | No replacement. Google no longer renders dealer inventory rich cards. Use regular `Product` schema if the listing is sold online. `Vehicle` and `Car` are still valid types, for example in `isAccessoryOrSparePartFor`. |
| **Claim Review** (`@type: ClaimReview`) | June 2025 | No Search replacement. The fact-check rich result is gone, so the markup has no SERP effect, but Google's Fact Check Explorer still uses it; fact-checking publishers may keep it. |
| **Estimated Salary** (`Occupation`, or `OccupationAggregationByEmployer`, which is not in schema.org) | June 2025 | No replacement. `JobPosting` remains live for individual jobs. |
| **Learning Video** (`VideoObject` or `Clip` together with `LearningResource`) | June 2025 | No replacement. The generic `VideoObject` rich result still renders. |
| **Course Info** (detailed single-course rich result, `Course` with `CourseInstance`) | June 2025 | Retired; docs removed 2025-09-09. The separate **Course list** rich result (Course + ItemList carousel) is still supported. When asked for "Course Info", redirect to Course list markup. |

## Retired July 31, 2025

| Type | Retired | Notes |
|---|---|---|
| **Special Announcement** (`@type: SpecialAnnouncement`) | July 2025 | The COVID-era emergency-info card was deprecated. No replacement. |

## Earlier (pre-v2 baseline) retirements

These are listed for completeness so the LLM doesn't suggest them.

| Type | Retired | Notes |
|---|---|---|
| **HowTo** (`@type: HowTo`) | September 2023 | Rich result removed from desktop and mobile. The vocabulary remains but produces no Google rich-result effect. Do not recommend HowTo for SERP benefit; any AI citation rationale is unconfirmed. |
| **FAQ** (`@type: FAQPage`) | Aug 2023 (restricted); **May 7, 2026 (fully retired)** | Rich results fully retired for **all** sites on May 7, 2026, superseding the 2023 gov/health restriction. FAQ docs were removed 2026-06-15; Search Console API timing needs recheck. Flag existing FAQPage as Info (not Critical); any AI/LLM citation benefit is unconfirmed. Do **not** recommend removal or new FAQPage for SERP benefit. For genuine single-question pages, use `QAPage`. |

## Tooling-removal timeline (don't send users to dead validators)

For **Course Info, Estimated Salary, Learning Video, Special Announcement and Vehicle Listing**:
documentation was removed in **2025** (the docs went away **2025-09-09**) and these
features no longer produce rich results. Search Console reporting and the Rich Results
Test dropped them on 2025-09-09 (Search Console API through December 2025), so don't
validate them there. **Practice
Problem** is the type Google explicitly ties to the January-2026 sunset: it got a
deprecation notice **2025-11-05**, with Rich Results Test, Search Console rich-result
reporting, and appearance-filter support removed starting **January 2026**.

**Dataset** is a separate case: **not discontinued**; Dataset markup is consumed only
by **Dataset Search** (still live), not by Google Search rich results (clarified
2025-11-05). Don't advise removal as if it were killed.

## Replacement decision table

When generating schema, prefer these alternatives:

| Asked for | Replacement |
|---|---|
| `ClaimReview` | None for Search. A fact-checking publisher may keep it for Fact Check Explorer. |
| Estimated Salary | `JobPosting` with `baseSalary` for specific roles. |
| Learning Video | `VideoObject` (still live). |
| Course Info | Course list (Course + ItemList carousel), still live |
| `SpecialAnnouncement` | `Event` if time-bounded; otherwise `Article` or `WebPage`. |
| Vehicle Listing | None in Search. `Car` with `Offer` stays valid markup for other readers. |
| `HowTo` (for SERP) | None: explain the rich result is dead. Suggest article structure with clear `<h2>` step headings if the goal is comprehension; ranking benefit is no longer schema-driven. |
| `FAQPage` (for SERP) | None, rich results retired May 2026. Keep only if accurate for non-SERP consumers; use `QAPage` for genuine user-submitted Q&A pages. |

## Primary sources

- Google retirement announcement (June 2025): https://developers.google.com/search/blog/2025/06/simplifying-search-results
- Special Announcement deprecation (July 2025): https://developers.google.com/search/blog/2025/06/simplifying-search-results
- HowTo retirement (September 2023): https://developers.google.com/search/blog/2023/08/howto-faq-changes
- FAQ restriction (August 2023): https://developers.google.com/search/blog/2023/08/howto-faq-changes
- FAQ rich result retirement (May 7, 2026): https://developers.google.com/search/updates#removing-faq-rich-result

- ClaimReview in Fact Check Explorer: https://developers.google.com/search/docs/appearance/structured-data/factcheck

Checked 2026-12-22: the search gallery and the fact check page. Other dates were last checked 2026-09-23.
