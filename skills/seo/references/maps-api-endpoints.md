<!-- Updated: 2026-12-22 -->
# DataForSEO Maps & Business Data API Endpoints

**Contents:** Source Key; Access and Limits; Google Maps SERP API (Geo-Grid Backbone); Google My Business Info API (Single Business Deep-Dive); Google Reviews API (Sentiment & Velocity); Google Q&A API; Business Listings Search (Pre-Indexed Database); Cross-Platform Review APIs; Call Counts for an Estimate

## Source Key

- **Docs**: docs.dataforseo.com (official API documentation)
- **Pricing**: `${CLAUDE_PLUGIN_ROOT}/skills/seo-dataforseo/references/cost-tiers.md` is the only place for prices. If an endpoint has no row there, say that its price is not listed and link https://dataforseo.com/pricing; never estimate one
- Parameters and fields below were read on the docs pages on 2026-12-22

---

## Access and Limits

- Call these paths only with the `api_request` tool of DataForSEO server 3.x, where the plugin checks price and budget. Server 2.8.10 has a tool only for the business listings search. Never call the API directly
- Rate limit: **10,000 API calls/minute** overall. Endpoint limits also apply.
- Live endpoints (every `/live/` path in this file, including the Maps SERP geo-grid endpoint) take **one task per request**; send parallel requests within the rate limit instead of batching
- Standard endpoints (`/task_post`) accept up to **100 tasks** in a single POST
- Minimum deposit: $50. $1 free trial credit. Credits never expire.

---

## Google Maps SERP API (Geo-Grid Backbone)

**Path for `api_request`:** `POST /v3/serp/google/maps/live/advanced`
**Docs:** https://docs.dataforseo.com/v3/serp/google/maps/live/advanced/

### Request Parameters

| Parameter | Required | Description |
|-----------|----------|-------------|
| `keyword` | Yes | Search query (e.g., "dentist") |
| `location_name` | No | Named location (e.g., "Austin,Texas,United States") |
| `location_code` | No | DataForSEO location code (e.g., 1026339 for Austin) |
| `location_coordinate` | No | `"latitude,longitude,zoom"` (max 7 decimals, zoom 3z-21z, 17z when no zoom is given) |
| `language_code` | Yes, or `language_name` | No default. Example: "en" |
| `device` | No | "desktop" or "mobile" |
| `depth` | No | Number of results to return. Default 100, billed per 100 |
| `search_this_area` | No | Default `true`: only results inside the visible map. `false` can return listings beyond it |

**Critical for geo-grid:** Use `location_coordinate` to simulate searches from specific GPS points. Format: `"40.7128,-74.0060,15z"`. For a geo-grid, take the points and the zoom from `geo_grid.py plan` (see `maps-geo-grid.md`).

### Response Fields (per business item)

`rank_group`, `rank_absolute`, `cid`, `place_id`, `feature_id`, `title`, `domain`, `url`, `contact_url`, `book_online_url`, `category`, `additional_categories`, `category_ids`, `address`, `address_info`, `phone`, `rating` (`value`, `votes_count`), `rating_distribution`, `price_level`, `hotel_rating`, `main_image`, `total_photos`, `work_hours` (`timetable`, `current_status`), `is_claimed`, `latitude`, `longitude`, `snippet`, `local_justifications`

Not on this endpoint: attributes, popular times and business links. They come from My Business Info. Items of type `maps_paid_item` are ads; leave them out of the rank.

---

## Google My Business Info API (Single Business Deep-Dive)

**Path for `api_request`:** `POST /v3/business_data/google/my_business_info/live`
**Docs:** https://docs.dataforseo.com/v3/business_data/google/my_business_info/live/

### Input Options

- `keyword`: Business name + location (e.g., "Starbucks Austin TX")
- `"cid:XXXX"`: Direct CID lookup
- `"place_id:XXXX"`: Direct Place ID lookup

### Response Fields

Full profile: `title`, `description`, `category`, `additional_categories`, `category_ids`, `attributes` (`available_attributes`, `unavailable_attributes`), `phone`, `domain`, `url`, `contact_url`, `book_online_url`, `address`, `address_info`, `latitude`, `longitude`, `cid`, `place_id`, `logo`, `main_image`, `total_photos`, `is_claimed`, `rating`, `rating_distribution`, `place_topics`, `people_also_search`, `work_time` (`work_hours` with `timetable` and `current_status`), `popular_times`, `local_business_links` (reservation, order and menu links), `services`, `price_level`

There is no `contact_info` or `photos_count` field here. Reading them makes phone and photos look missing. `contact_info` belongs to Business Listings Search.

**Use case:** Deep-dive on the TARGET business. Maps SERP for competitor discovery.

---

## Google Reviews API (Sentiment & Velocity)

**Path for `api_request`:** `POST /v3/business_data/google/reviews/task_post`
**Docs:** https://docs.dataforseo.com/v3/business_data/google/reviews/task_post/

### Parameters

| Parameter | Description |
|-----------|-------------|
| `keyword` | Business name + location (or CID/place_id) |
| `depth` | Number of reviews to retrieve, billed per 10. Default 10 |
| `sort_by` | `"relevant"` (default), `"newest"`, `"highest_rating"`, `"lowest_rating"` |

### Response Fields (per review)

`review_text`, `original_review_text`, `time_ago`, `timestamp`, `rating.value`, `review_id`, `profile_name`, `profile_url`, `profile_image_url`, `owner_answer`, `owner_timestamp`, `images`

---

## Google Q&A API

**Path for `api_request`:** `POST /v3/business_data/google/questions_and_answers/live`

Returns questions, answers, upvotes, dates, answer sources. Live and standard methods available.

**Use case:** Identify unanswered questions, FAQ gap analysis.

**Note:** Google discontinued its own My Business Q&A API on 2025-11-03 (https://developers.google.com/my-business/content/sunset-dates); public Q&A is reportedly being replaced by an AI "Ask" experience (secondary reports only). This endpoint reads whatever public Q&A remains, so empty results are expected; report them as "no Q&A data", not as a profile gap.

---

## Business Listings Search (Pre-Indexed Database)

**Path for `api_request`:** `POST /v3/business_data/business_listings/search/live`

Queries DataForSEO's pre-indexed database (not live Google). Faster for bulk category-based queries. A query returns 100 results by default and at most 1,000 (`limit`; [DataForSEO](https://docs.dataforseo.com/v3/business_data/business_listings/search/live/), read 2026-12-23).

**Categories Aggregation:** `/v3/business_data/business_listings/categories_aggregation/live` provides category taxonomy.

**MCP tool name:** `business_data_business_listings_search`

---

## Cross-Platform Review APIs

### Tripadvisor

- Search: `/v3/business_data/tripadvisor/search/task_post`
- Reviews: `/v3/business_data/tripadvisor/reviews/task_post`
- Reviews are billed per 10. Setting a language adds a surcharge. No live method.

### Trustpilot

- Search: `/v3/business_data/trustpilot/search/task_post`
- Reviews: `/v3/business_data/trustpilot/reviews/task_post`
- Reviews are billed per 20. No live method.

---

## Call Counts for an Estimate

Multiply by the price in `cost-tiers.md`. Live, Standard and Priority have different prices, so name the method in the estimate.

| Operation | API calls | Billed by |
|-----------|-----------|-----------|
| Geo-grid | size x size x keywords (7x7 = 49) | Maps SERP, per call at depth 20 |
| Target business profile | 1 | Per profile |
| Reviews of the target | 1 | Per 10 reviews (100 reviews = 10 units) |
| Competitor profiles | 1 per competitor | Per profile |
| GBP posts (My Business Updates) | 1 | Per task plus per 10 updates, queue only |
| Q&A retrieval | 1 | Per 20 questions |
