# DataForSEO API Cost Reference

**Contents:** Pricing (USD, live mode unless noted); Budget Presets; Cost Reduction Tips; Approval Flow; Warn Endpoints

## Pricing (USD, live mode unless noted)

Source: the per-API pages under https://dataforseo.com/pricing, read 2026-11-15 and re-checked 2026-12-12.
The Google Organic, Maps and Business Data reviews, profile, updates and Q&A rows: checked 2026-12-22.
The cost script `dataforseo_costs.py` holds the same figures, keyed on the v3 path. The
2.8.10 tool names in the third column are accepted as aliases. Lookup endpoints
(`*_locations`, `*_available_filters`, LLM models, Google Trends categories) are priced at $0:
the pricing pages do not list them, so that figure is not verified.
Rows marked "(no tool on 2.8.10)" need the 3.x server's `api_request`. For a
path the cost script does not know, `check` asks for approval.

| Category | v3 path | 2.8.10 tool name | Price | Notes |
|----------|---------|------------------|-------|-------|
| **SERP** | `/v3/serp/google/organic/live/advanced`, `.../regular` | `serp_organic_live_*` | $0.002 per started page of 10 results, plus one page per task | Depth 10 costs $0.004, depth 100 $0.022 (surcharge since 2026-12-21, see below) |
| **SERP Images** | `/v3/serp/google/images/live/advanced` | (no tool on 2.8.10) | $0.002 per 100 results | No `live/regular` endpoint in v3 |
| **YouTube** | `/v3/serp/youtube/organic/live/advanced`, `.../video_comments/...` | `serp_youtube_*` | $0.002 per started 20 results | `block_depth` (organic) or `depth` (comments): 200 costs $0.02. `video_info`, `video_subtitles`: $0.006 per task |
| **Keywords** | `/v3/keywords_data/google_ads/search_volume/live` | `kw_data_google_ads_search_volume` | $0.09 per task | Up to 1,000 keywords per task |
| **Keywords** | `/v3/keywords_data/google_trends/explore/live` | `kw_data_google_trends_explore` | $0.011 per task | Up to 5 keywords |
| **Keywords** | `/v3/keywords_data/dataforseo_trends/*/live` | `kw_data_dfs_trends_*` | $0.0012 per task (explore), $0.0024 (subregion_interests, demography) | Up to 5 keywords |
| **Labs** | `/v3/dataforseo_labs/google/*/live` | `dataforseo_labs_*` | $0.012 + $0.00012 per item | Grows with `limit`, or with the keywords or targets submitted on bulk tools: 1,000 items = $0.132 |
| **Labs** | `/v3/dataforseo_labs/google/historical_rank_overview/live` | `dataforseo_labs_google_historical_rank_overview` | $0.12 + $0.0012 per item | One item per month |
| **Labs** | `/v3/dataforseo_labs/google/historical_serps/live` | `dataforseo_labs_google_historical_serp` | $0.00012 per SERP | No task fee |
| **On-Page** | `/v3/on_page/instant_pages`, `/v3/on_page/content_parsing/live` | `on_page_instant_pages`, `on_page_content_parsing` | $0.00015 per page | JavaScript/browser rendering cost extra |
| **On-Page** | `/v3/on_page/lighthouse/live/json` | `on_page_lighthouse` | $0.005 per task | |
| **Backlinks** | `/v3/backlinks/*/live` | `backlinks_*` | $0.024 + $0.000036 per row | `backlinks_bulk_*`: one row per target submitted, up to 1,000 |
| **Content** | `/v3/content_analysis/search/live`, `.../phrase_trends/live` | `content_analysis_search`, `content_analysis_phrase_trends` | $0.024 + $0.000036 per row | Up to 1,000 rows |
| **Content** | `/v3/content_analysis/summary/live` | `content_analysis_summary` | $0.024 per task | No per-row fee |
| **Business** | `/v3/business_data/business_listings/search/live` | `business_data_business_listings_search` | $0.012 + $0.00036 per item | |
| **Maps SERP** | `/v3/serp/google/maps/live/advanced` | (no tool on 2.8.10) | $0.002 per 100 results | Standard $0.0006, Priority $0.0012. Search operators cost 5x |
| **Business** | `/v3/business_data/google/my_business_info/live` | (no tool on 2.8.10) | $0.0054 per profile | Standard $0.0015, Priority $0.003 |
| **Business** | `/v3/business_data/google/my_business_updates/task_post` | (no tool on 2.8.10) | $0.0015 per task + $0.00075 per 10 updates | Standard queue; Priority $0.003 + $0.0015; no live mode |
| **Business** | `/v3/business_data/google/reviews/task_post` | (no tool on 2.8.10) | $0.00075 per 10 reviews | Standard queue; Priority $0.0015; no live mode. Search operators cost 5x |
| **Business** | `/v3/business_data/google/extended_reviews/task_post` | (no tool on 2.8.10) | $0.00075 per 20 reviews + $0.0015 (keyword) or $0.00075 (place_id, cid) per task | Standard queue; Priority doubles both. 40 reviews by keyword: $0.003. Search operators cost 5x |
| **Business** | `/v3/business_data/google/questions_and_answers/live` | (no tool on 2.8.10) | $0.0054 per 20 questions | Standard $0.00075, Priority $0.0015 |
| **Business** | `/v3/business_data/tripadvisor/reviews/task_post` | (no tool on 2.8.10) | $0.00075 per 10 reviews | Standard queue; Priority $0.0015; a language adds one block price |
| **Business** | `/v3/business_data/trustpilot/reviews/task_post` | (no tool on 2.8.10) | $0.00075 per 20 reviews | Standard queue; Priority $0.0015 |
| **AI/GEO** | `/v3/ai_optimization/llm_mentions/*/live` | `ai_opt_llm_ment_*` | $0.1 + $0.001 per row | 100 rows = $0.20 |
| **AI/GEO** | `/v3/ai_optimization/chat_gpt/llm_scraper/live/advanced` | `ai_optimization_chat_gpt_scraper` | $0.004 per result page | |
| **AI/GEO** | `/v3/ai_optimization/ai_keyword_data/keywords_search_volume/live` | `ai_optimization_keyword_data_search_volume` | $0.01 per task + $0.0001 per keyword | $0.02 per task + $0.0002 per keyword from 2027-01-13 UTC |
| **AI/GEO** | `/v3/ai_optimization/{llm}/llm_responses/live` | `ai_optimization_llm_response` | $0.0006 + the LLM's own charge | The LLM's charge is not published; the script's $0.05 per task is an unverified estimate, so these calls always need approval |
| **Merchant** | `/v3/merchant/google/products/task_post` | (no tool on 2.8.10; cost key `merchant_google_products_search`, used by `dataforseo_merchant.py`) | $0.001 per 40 products | Standard queue |
| **Merchant** | `/v3/merchant/google/sellers/task_post` | (no tool on 2.8.10; cost key `merchant_google_sellers_search`, used by `dataforseo_merchant.py`) | $0.001 per 10 sellers | Standard queue |
| **Merchant** | `/v3/merchant/amazon/products/task_post` | (no tool on 2.8.10; cost key `merchant_amazon_products_search`, used by `dataforseo_merchant.py`) | $0.0015 per 100 results | Standard queue |
| **Domain** | `/v3/domain_analytics/whois/overview/live` | `domain_analytics_whois_overview` | $0.12 + $0.0012 per item | |
| **Domain** | `/v3/domain_analytics/technologies/domain_technologies/live` | `domain_analytics_technologies_domain_technologies` | $0.012 per task | |

Since 2026-12-21, Google Organic checks every task for poisoned results by default
(`resolve_poisoned_results`). This costs one extra page of 10 results per task, also when
the results are clean. At depth 10, the Standard queue costs $0.0012 and Priority $0.0024.

Users of our install cannot switch this off: server 2.8.10 has no such parameter and
drops it without a message. `"resolve_poisoned_results": false` works only
through the 3.x server's `api_request`. Leave it on for rank tracking,
because poisoned results show unrelated sites.
Source: https://dataforseo.com/pricing/google-serp/google-organic-serp-api (checked 2026-12-22).

The CLI assumes the default charge even if you opt out.

Three request fields make a call bigger, and the hook's price includes them (vendor pages read 2026-12-24):

- `block_depth` on YouTube organic: billed per started 20 results, default 20
  ([docs](https://docs.dataforseo.com/v3/serp/youtube/organic/live/advanced/)).
- `max_crawl_pages`: Google Organic charges each page crawled, at most 100
  ([docs](https://docs.dataforseo.com/v3/serp/google/organic/live/advanced/)). The price counts the
  larger of `depth` and these pages: 7 pages cost $0.016 with the extra page.
- `noAiMode: true` on 3.x without `limit`: `keyword_ideas` then returns up to 700 rows ($0.096) and
  `top_searches` up to 1,000 ($0.132), not 10. Always write `limit`
  ([keyword_ideas](https://docs.dataforseo.com/v3/dataforseo_labs/google/keyword_ideas/live/),
  [top_searches](https://docs.dataforseo.com/v3/dataforseo_labs/google/top_searches/live/)).

A size the hook cannot read, such as text or 0, is priced at the highest value. Every task of a request
counts, each at the largest size among them. Without a size, the price of an endpoint billed per page or block
counts one block, which is the vendor's default `depth` on all of them (read 2026-12-24).

With `DATAFORSEO_FULL_RESPONSE=true` in the environment of server 2.8.10, which the hook cannot see, the price
shown for `keyword_ideas` and `top_searches` without `limit` can be too low.

Not modelled by the cost script, so the hook always asks for them: search operators (5x), pixel rankings or AI
Overview (+1 base) and `people_also_ask_click_depth` (extra per click) on SERP,
`include_clickstream_data` (2x) on Labs. The billed
amount is the `cost` field of the real response; the `.ai` response format that
dataforseo-mcp-server 2.8.10 and 3.x use by default omits it, so the ledger then holds the
estimate. On 3.x `noAiMode: true` returns the field.

## Budget Presets

| Preset | Daily Limit | Threshold | Mode | Best For |
|--------|------------|-----------|------|----------|
| **Conservative** | $2.00 | $0.10 | threshold | Learning, testing |
| **Standard** | $10.00 | $0.50 | threshold | Regular audits |
| **Aggressive** | $50.00 | $2.00 | threshold | Agency bulk work |
| **Unlimited** | $999.00 | -- | none | Trusted pipelines |

Configure with: `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run dataforseo_costs.py config --mode threshold --threshold 0.50 --daily-limit 10.00`

## Cost Reduction Tips

- Set `depth` on SERP calls to what you need: each further 10 results costs another base price, and so does each page of `max_crawl_pages`
- Set `limit` on Labs, Backlinks and LLM Mentions calls: these bill per returned item or row
- Batch keywords into single `search_volume` calls (up to 1,000 per task) instead of individual SERP lookups
- Use the standard task queue instead of live for non-urgent analysis
- Avoid search operators such as `site:` and `filetype:` in SERP queries (5x cost multiplier)
- Cache session results: don't re-fetch the same keyword/domain within a session

## Approval Flow

Before any DataForSEO MCP call:
1. Run `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run dataforseo_costs.py check <endpoint> [--count N] [--items N] [--no-ai-mode]`
   (`<endpoint>` is the v3 path or the 2.8.10 tool name; `--items` is the request's `limit`, `depth` or `block_depth`,
   on Google Organic also 10 times `max_crawl_pages`, or on bulk tools the number of keywords or targets submitted, whichever is larger;
   add `--no-ai-mode` when a 3.x request sets `noAiMode`)
2. If `status: "approved"` → proceed
3. If `status: "needs_approval"`: show the cost; for `unknown_endpoint` say that the price is not known. The user approves it in Claude Code's own prompt, or approves a daily budget first (`message` has the command). A yes in the chat is not an approval. Without the plugin's hooks, make no paid call before a budget is approved
4. If `status: "blocked"`: tell the user what `message` says: the daily limit would be exceeded, or the address is not DataForSEO's. A call without a known price counts as the most expensive one of its size
5. After the call completes: on Claude Code plugin installs the `PostToolUse` hook (`hooks/pretool-guard.py`) logs the estimated spend automatically, so do NOT log it again or spend is double-counted. Only on manual installs or harnesses without `hooks/hooks.json`, log it yourself: `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run dataforseo_costs.py log <endpoint> <cost>`

## Warn Endpoints

These endpoints always require user confirmation regardless of approval mode:
- `/v3/backlinks/backlinks/live` (`backlinks_backlinks`; can generate large result sets)
- `/v3/backlinks/domain_intersection/live` (`backlinks_domain_intersection`; multi-domain comparison)
- `/v3/ai_optimization/chat_gpt/llm_scraper/live/advanced` (`ai_optimization_chat_gpt_scraper`; ChatGPT web scraping)
- `/v3/ai_optimization/llm_mentions/search/live` (`ai_opt_llm_ment_search`; LLM mention tracking) and its newer path `search_mentions/live`
- `/v3/merchant/amazon/products/task_post` (`merchant_amazon_products_search`; Amazon product data)
- `/v3/ai_optimization/{llm}/llm_responses/live` for chat_gpt, claude, gemini and perplexity (`ai_optimization_llm_response`; the LLM's charge is not published)
- `/v3/ai_optimization/llm_mentions/timeseries_delta/live` and `/v3/ai_optimization/llm_mentions/timeseries_new_lost/live` (no tool on 2.8.10; it is not published whether each period is billed as a row)
