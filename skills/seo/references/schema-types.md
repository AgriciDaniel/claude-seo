<!-- Updated: 2026-12-22 -->
# Schema.org Types: Status & Recommendations (December 2026)

**Contents:** Format Preference; Active: Recommend freely; No Google rich results: FAQPage; Supported outside Google Search rich results; Deprecated: Never recommend; Recent Additions (2024-2026); E-commerce Requirements; Validation Checklist; Testing Tools

**Schema.org Version:** 30.1 (2026-09-16)

## Format Preference
Always use **JSON-LD** (`<script type="application/ld+json">`).
Google's documentation explicitly recommends JSON-LD over Microdata and RDFa.

**AI Search Note:** Do not claim a confirmed schema uplift for AI-generated answers without a cited primary source.

---

## Active: Recommend freely

| Type | Use Case | Key Properties |
|------|----------|----------------|
| Organization | Company info | name, url, logo, contactPoint, sameAs |
| LocalBusiness | Physical businesses | name, address, telephone, openingHoursSpecification, geo, priceRange |
| SoftwareApplication | Desktop/mobile apps | name, operatingSystem, applicationCategory, offers, aggregateRating |
| WebApplication | Browser-based SaaS | name, applicationCategory, offers, browserRequirements, featureList |
| Product | Physical/digital products | name, image, description, sku, brand, offers, review |
| Offer | Pricing | price, priceCurrency, availability, url, validFrom |
| Service | Service businesses | name, provider, areaServed, description, offers |
| Article | Blog posts, news | headline, author, datePublished, dateModified, image, publisher |
| BlogPosting | Blog content | Same as Article + blog-specific context |
| NewsArticle | News content | Same as Article + news-specific context |
| Review | Individual reviews | reviewRating, author, itemReviewed, reviewBody |
| AggregateRating | Rating summaries | ratingValue, reviewCount, bestRating, worstRating |
| BreadcrumbList | Navigation | itemListElement with position, name, item; breadcrumb rich results show on desktop only, not mobile (since 2025-01-22) |
| WebSite | Site-level | name, url, potentialAction (SearchAction is machine-readable only; no Google sitelinks search box benefit) |
| WebPage | Page-level | name, description, datePublished, dateModified |
| Person | Author/team | name, jobTitle, url, sameAs, image, worksFor |
| ContactPage | Contact pages | name, url |
| VideoObject | Video content | name, description, thumbnailUrl, uploadDate, duration, contentUrl; creator (Person or Organization with name or alternateName) recommended since 2026-09-24; interactionStatistic (recommended since 2019) supports WatchAction, LikeAction, CommentAction, ShareAction (clarified 2026-09-24; real counts only) |
| ImageObject | Image content | contentUrl, caption, creator, copyrightHolder |
| Event | Events | name, startDate, endDate, location, organizer, offers; eligible only for events bookable by the general public and held at a physical location (since 2025-06-05) |
| JobPosting | Job listings | title, description, datePosted, hiringOrganization, jobLocation |
| Course | Educational content (course list, inside an ItemList) | name, description, provider, url |
| DiscussionForumPosting | Forum threads | author, datePublished and one of text, image or video are required; headline, url, author.url |
| ProductGroup | Variant products | name, productGroupID, variesBy, hasVariant |
| ProfilePage | Author/creator profiles | mainEntity (Person), name, url, description, sameAs |
| QAPage | Genuine user Q&A pages (one question, community answers) | mainEntity (Question), acceptedAnswer, suggestedAnswer: **fully supported** (not deprecated); expanded comment-thread properties added 2026-03-24 |
| Recipe | Food recipes | name and image are required; recipeIngredient, recipeInstructions, totalTime, author |
| Movie | Lists of movies on one site, shown as a carousel on mobile only | name and image are required, inside an ItemList |
| VacationRental | Holiday homes. Only for sites with Hotel Center access and a Google account manager | name, image, identifier, latitude, longitude, containsPlace.occupancy |
| EmployerAggregateRating | Ratings of employers, compiled from many users | itemReviewed (Organization), ratingValue, ratingCount or reviewCount |
| MathSolver | Tools that solve math problems (type `MathSolver` with `LearningResource`) | url, usageInfo, potentialAction (SolveMathAction), learningResourceType |
| Paywalled content | A property, not a type: tells a paywall from cloaking | isAccessibleForFree on the page's type, hasPart with cssSelector |
| Education Q&A (Quiz) | Educational quiz / flashcard rich result | Quiz with Question, `eduQuestionType=Flashcard`; carousel expanded to Spanish and Vietnamese on 2025-03-17 and to Portuguese on 2025-04-01 |

The six rows from Recipe to paywalled content come from [Google's gallery](https://developers.google.com/search/docs/appearance/structured-data/search-gallery) and its feature pages, read 2026-12-23.

---

## No Google rich results: FAQPage

| Type | SERP status | Since |
|------|------------|-------|
| FAQPage | Rich results fully retired: no SERP feature for any site | May 7, 2026 |

> Google retired FAQ rich results entirely on **May 7, 2026**. This **supersedes** the
> Aug 2023 gov/health restriction; even authoritative sites no longer get the rich result.
> FAQ docs carried a notice on **2026-05-08** and were removed on **2026-06-15**.
>
> FAQPage AI-citation benefit is unconfirmed in this pack. Do not claim it lifts
> AI-citation probability or is used for claim verification.
> - **Existing FAQPage**: Flag at Info priority, not Critical. Do **not** recommend removal solely because rich results retired.
> - **Adding new FAQPage**: No Google SERP benefit; do not recommend it for Google SERP benefit.
> - **Genuine single-question pages** where users submit answers: use **QAPage** (Google's recommended type), not FAQPage.

---

## Supported outside Google Search rich results

| Type | Used by | Notes |
|------|---------|-------|
| Dataset | Google Dataset Search | **Not discontinued**; no rich result in Google Search (clarified 2025-11-05). Do not advise removal |

---

## Deprecated: Never recommend

| Type | Status | Since | Notes |
|------|--------|-------|-------|
| HowTo | Rich results fully removed | September 2023 | Google stopped showing how-to rich results |
| SpecialAnnouncement | Deprecated | July 31, 2025 | COVID-era schema, no longer processed |
| Course Info (a feature, not a type) | Retired from rich results | June 2025 | Course list, with its own markup, is still live |
| Estimated Salary (`Occupation`, `OccupationAggregationByEmployer`) | Retired from rich results | June 2025 | No longer displayed |
| Learning Video (`VideoObject` with `LearningResource`) | Retired from rich results | June 2025 | The normal video result still reads VideoObject |
| ClaimReview | Retired from rich results | June 2025 | No Search rich result. Google's Fact Check Explorer still reads it, so fact-checking publishers may keep it |
| Vehicle Listing (`Car` with `Offer`) | Retired from rich results | June 2025 | The types stay valid |
| Practice Problem | Retired from rich results | Deprecation notice 2025-11-05 | Tooling support removed starting January 2026; documentation removed 2026-01-06 |

> **Tooling-removal timeline:** for Course Info, ClaimReview, Estimated Salary, Learning Video, SpecialAnnouncement and Vehicle Listing, Search Console rich-result reporting, the Rich Results Test and Search appearance filters dropped them on **2025-09-09**; the Search Console API supported them through **December 2025**. Docs for all but ClaimReview were removed 2025-09-09. Practice Problem followed the January 2026 timeline. Audits should stop telling users to validate these in the Rich Results Test or Search Console. See `${CLAUDE_PLUGIN_ROOT}/skills/seo-schema/references/deprecated-types-2024-2026.md`.

---

## Recent Additions (2024-2026)

| Type/Feature | Added | Notes |
|-------------|-------|-------|
| Product Certification markup | 2024-10-03 | It replaced EnergyConsumptionDetails in Google's docs in April 2025. EU energy labels (EPREL) and vehicle CO2 classes only. The older `hasEnergyConsumptionDetails` still works |
| ProductGroup | February 2024 | E-commerce product variants with variesBy, hasVariant properties |
| ProfilePage | 2023-11-27 | Author/creator profile pages with mainEntity Person for E-E-A-T |
| DiscussionForumPosting | 2023-11-27 | For forum/community content |
| Speakable | Beta (checked 2026-09-28) | For voice search optimization; Google still labels it beta and subject to change |
| MemberProgram with MemberProgramTier | June 2025 | Loyalty programs, under Organization |
| Organization-level shipping policy (`ShippingService` through `hasShippingService`) | 2025-11-12 | Merchant-level shipping policy structured data under Organization; return policies under Organization clarified 2025-07-11. Search Console shipping and returns settings (no Merchant Center needed) predate this |
| ConferenceEvent | 2025-12-08 | Schema.org v29.4 addition (schema.org/docs/releases.html); no Google rich result |
| PerformingArtsEvent | 2025-12-08 | Schema.org v29.4 addition ([releases](https://schema.org/docs/releases.html), read 2026-12-23). Event subtype; no dedicated Google rich result |
| hasAdultConsideration | 2026-05-20 | Required for adult-oriented products |
| Product.category as CategoryCode, Offer sale duration | 2026-07-07 | See the product rules below |
| QAPage / DiscussionForumPosting comment-thread props | 2026-03-24 | New supported properties for comment-thread structure |
| Education Q&A (Quiz / eduQuestionType=Flashcard), more languages | 2025-03-17 and 2025-04-01 | Active rich result ([changelog](https://developers.google.com/search/updates), read 2026-12-23) |
| Review snippet guideline: fake or undisclosed incentivized reviews | 2026-07-24 | New eligibility guideline in the review snippet docs |
| Book actions (ReadAction / BorrowAction on Book) | Still supported | A phase-out banner added 2025-06-12 was removed 2025-11-05 because a Search feature still uses the markup |

## E-commerce Requirements

Product, Offer, price, return policy, shipping, certification and loyalty rules are in
`${CLAUDE_PLUGIN_ROOT}/skills/seo-ecommerce/references/product-rules.md`. A return policy
requires `applicableCountry` and `returnPolicyCategory`; under Organization,
`merchantReturnLink` alone is also enough. `returnPolicyCountry` is only recommended.

> **Note:** Content API for Shopping was sunset on August 18, 2026; since September 1, 2026 its requests progressively fail. Use the Merchant API.

---

## Validation Checklist

For any schema block, verify:

1. ✅ `@context` is `"https://schema.org"` (not http)
2. ✅ `@type` is a valid, non-deprecated type
3. ✅ All required properties are present
4. ✅ Property values match expected data types
5. ✅ No placeholder text (e.g., "[Business Name]")
6. ✅ URLs are absolute, not relative
7. ✅ Dates are in ISO 8601 format
8. ✅ Images have valid URLs

## Testing Tools

- [Google Rich Results Test](https://search.google.com/test/rich-results)
- [Schema.org Validator](https://validator.schema.org/)
