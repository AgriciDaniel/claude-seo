#!/usr/bin/env python3
"""
DataForSEO API cost estimation, approval, and budget tracking.

Provides cost-aware guardrails for DataForSEO API usage:
- Estimate costs before API calls
- Threshold-based approval workflow
- Session and daily budget tracking
- Spending history and summaries

Config: ~/.config/claude-seo/dataforseo-costs.json
Ledger: ~/.config/claude-seo/dataforseo-ledger.json
Set CLAUDE_SEO_CONFIG_DIR to point both somewhere else (used by the tests).

Usage:
    python dataforseo_costs.py estimate <endpoint> [--count N] [--items N] [--no-ai-mode]
    python dataforseo_costs.py check <endpoint> [--count N] [--items N] [--no-ai-mode]
    python dataforseo_costs.py log <endpoint> <cost> [--note TEXT]
    python dataforseo_costs.py summary [--days N]
    python dataforseo_costs.py today
    python dataforseo_costs.py config [--mode always|threshold|none] [--threshold AMOUNT] [--daily-limit AMOUNT]
    python dataforseo_costs.py reset

A person approves the daily budget once: `config` with a looser mode, a higher
threshold or a higher daily limit makes a plan for scripts/approval_gate.py and
changes nothing until it is approved. Stricter values are saved at once. Without
an approved budget every paid call needs its own approval. `reset` deletes spend
records, so it makes a plan too.

<endpoint> is a v3 path such as /v3/serp/google/organic/live/advanced or a
dataforseo-mcp-server 2.8.10 tool name such as serp_organic_live_advanced.

Original concept: Matej Marjanovic (Pro Hub Challenge)
Security fixes: config path corrected to ~/.config/claude-seo/
"""

import argparse
import hmac
import json
import math
import os
import re
import shlex
import sys
import tempfile
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import approval_gate  # noqa: E402

try:
    import fcntl
except ImportError:
    fcntl = None

try:
    import msvcrt
except ImportError:
    msvcrt = None

# ----- paths -----
# CLAUDE_SEO_CONFIG_DIR lets tests (and anyone running an isolated budget) point
# the ledger somewhere other than the real one. Resolved at import.
CONFIG_DIR = Path(
    os.environ.get("CLAUDE_SEO_CONFIG_DIR") or Path.home() / ".config" / "claude-seo"
)
CONFIG_FILE = CONFIG_DIR / "dataforseo-costs.json"
LEDGER_FILE = CONFIG_DIR / "dataforseo-ledger.json"
LOCK_FILE = CONFIG_DIR / "dataforseo-ledger.lock"

# ----- cost table (USD) -----
# Keyed on the DataForSEO v3 endpoint path, which is what DataForSEO bills and
# what dataforseo-mcp-server 3.x takes as `path` in `api_request`.
#
# Source: the per-API pages under https://dataforseo.com/pricing, read
# 2026-11-15 and re-checked 2026-12-12. Live mode unless noted; merchant
# entries use the standard queue, because scripts/dataforseo_merchant.py posts
# tasks there. The free lookup endpoints (locations, available_filters, LLM
# models, Google Trends categories) are not on the pricing pages; they stay at
# 0, as in v2.7.0.
#
# Each entry has one of two shapes:
#   {"task": T, "item": I}    T per task plus I per returned item/row
#   {"task": T, "block": N}   T per started block of N results (SERP-style;
#                             depth is rounded up to the next block)
# A price that is per task only is {"task": T, "item": 0}.
# Without a size, a "block" call is priced as one block: on each of these paths the
# documented default `depth` (`block_depth` on YouTube organic) is exactly one
# block. Read 2026-12-24 at https://docs.dataforseo.com/v3 + path.
#
# Paid parameters are not modelled: search operators (x5), pixel rankings or
# AI Overview (+1 base) and people_also_ask_click_depth (extra per click) on
# SERP, include_clickstream_data (x2) on Labs,
# enable_javascript / enable_browser_rendering and similar on On-Page. The
# billed amount is the `cost` field of the real response; with
# dataforseo-mcp-server 3.x it is returned only when `noAiMode` is true.
COST_TABLE = {
    # SERP API (live). Organic and regular cost the same per SERP of 10 results;
    # images per SERP of 100; YouTube organic and comments per 20.
    "/v3/serp/google/locations": {"task": 0.0, "item": 0},
    "/v3/serp/google/organic/live/advanced": {"task": 0.002, "block": 10},
    "/v3/serp/google/organic/live/regular": {"task": 0.002, "block": 10},
    "/v3/serp/google/images/live/advanced": {"task": 0.002, "block": 100},
    "/v3/serp/youtube/locations": {"task": 0.0, "item": 0},
    "/v3/serp/youtube/organic/live/advanced": {"task": 0.002, "block": 20},
    "/v3/serp/youtube/video_info/live/advanced": {"task": 0.006, "item": 0},
    "/v3/serp/youtube/video_comments/live/advanced": {"task": 0.002, "block": 20},
    "/v3/serp/youtube/video_subtitles/live/advanced": {"task": 0.006, "item": 0},
    # Keywords Data API (billed for setting the task; Google Ads search_volume
    # takes up to 1,000 keywords, the Trends endpoints up to 5)
    "/v3/keywords_data/google_ads/locations": {"task": 0.0, "item": 0},
    "/v3/keywords_data/google_ads/search_volume/live": {"task": 0.09, "item": 0},
    "/v3/keywords_data/google_trends/categories": {"task": 0.0, "item": 0},
    "/v3/keywords_data/google_trends/explore/live": {"task": 0.011, "item": 0},
    "/v3/keywords_data/dataforseo_trends/demography/live": {"task": 0.0024, "item": 0},
    "/v3/keywords_data/dataforseo_trends/explore/live": {"task": 0.0012, "item": 0},
    "/v3/keywords_data/dataforseo_trends/subregion_interests/live": {"task": 0.0024, "item": 0},
    # DataForSEO Labs API (Google): the default rate is $0.012 per task plus
    # $0.00012 per item; historical_rank_overview and historical_serps are the
    # pricing page's exceptions (search_intent bills per keyword at the default).
    "/v3/dataforseo_labs/available_filters": {"task": 0.0, "item": 0},
    "/v3/dataforseo_labs/google/bulk_keyword_difficulty/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/bulk_traffic_estimation/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/competitors_domain/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/domain_intersection/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/domain_rank_overview/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/historical_keyword_data/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/historical_rank_overview/live": {"task": 0.12, "item": 0.0012},
    "/v3/dataforseo_labs/google/historical_serps/live": {"task": 0.0, "item": 0.00012},
    "/v3/dataforseo_labs/google/keyword_ideas/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/keyword_overview/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/keywords_for_site/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/keyword_suggestions/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/page_intersection/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/ranked_keywords/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/related_keywords/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/relevant_pages/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/search_intent/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/serp_competitors/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/subdomains/live": {"task": 0.012, "item": 0.00012},
    "/v3/dataforseo_labs/google/top_searches/live": {"task": 0.012, "item": 0.00012},
    # On-Page API
    "/v3/on_page/instant_pages": {"task": 0.00015, "item": 0},
    "/v3/on_page/content_parsing/live": {"task": 0.00015, "item": 0},
    "/v3/on_page/lighthouse/live/json": {"task": 0.005, "item": 0},
    # Backlinks API: one rate for every /backlinks/* endpoint, $0.024 per task
    # plus $0.000036 per row (summary returns one row per target; the bulk
    # endpoints one row per target, up to 1,000 targets)
    "/v3/backlinks/available_filters": {"task": 0.0, "item": 0},
    "/v3/backlinks/summary/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/backlinks/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/anchors/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/referring_domains/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/referring_networks/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/bulk_backlinks/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/bulk_new_lost_backlinks/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/bulk_new_lost_referring_domains/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/bulk_pages_summary/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/bulk_ranks/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/bulk_referring_domains/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/bulk_spam_score/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/competitors/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/domain_intersection/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/domain_pages/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/domain_pages_summary/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/page_intersection/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/timeseries_new_lost_summary/live": {"task": 0.024, "item": 0.000036},
    "/v3/backlinks/timeseries_summary/live": {"task": 0.024, "item": 0.000036},
    # Domain Analytics API (domain_technologies is a flat $0.012 per task)
    "/v3/domain_analytics/technologies/available_filters": {"task": 0.0, "item": 0},
    "/v3/domain_analytics/technologies/domain_technologies/live": {"task": 0.012, "item": 0},
    "/v3/domain_analytics/whois/available_filters": {"task": 0.0, "item": 0},
    "/v3/domain_analytics/whois/overview/live": {"task": 0.12, "item": 0.0012},
    # Content Analysis API: search and phrase_trends are $0.024 per task plus
    # $0.000036 per row; summary is billed for setting the task only
    "/v3/content_analysis/search/live": {"task": 0.024, "item": 0.000036},
    "/v3/content_analysis/summary/live": {"task": 0.024, "item": 0},
    "/v3/content_analysis/phrase_trends/live": {"task": 0.024, "item": 0.000036},
    # Business Data API
    "/v3/business_data/business_listings/available_filters": {"task": 0.0, "item": 0},
    "/v3/business_data/business_listings/search/live": {"task": 0.012, "item": 0.00036},
    # Not tools of server 2.8.10; reached by direct calls or `api_request`. Standard
    # queue where a path ends in task_post (Priority costs double). `extra_blocks`
    # holds task fees and surcharges at their highest: extended_reviews with a
    # keyword as the identifier, tripadvisor with a language. Checked 2026-12-22 on
    # https://dataforseo.com/pricing (google-maps-serp-api, business-data-api,
    # google-reviews-api, google-questions-and-answers-api-pricing, and the
    # tripadvisor and trustpilot reviews pages).
    "/v3/serp/google/maps/live/advanced": {"task": 0.002, "block": 100},
    "/v3/business_data/google/my_business_info/live": {"task": 0.0054, "item": 0},
    "/v3/business_data/google/my_business_updates/task_post": {"task": 0.00075, "block": 10, "extra_blocks": 2},
    "/v3/business_data/google/reviews/task_post": {"task": 0.00075, "block": 10},
    "/v3/business_data/google/extended_reviews/task_post": {"task": 0.00075, "block": 20, "extra_blocks": 2},
    "/v3/business_data/google/questions_and_answers/live": {"task": 0.0054, "block": 20},
    "/v3/business_data/tripadvisor/reviews/task_post": {"task": 0.00075, "block": 10, "extra_blocks": 1},
    "/v3/business_data/trustpilot/reviews/task_post": {"task": 0.00075, "block": 20},
    # AI Optimization API. LLM Mentions: $0.1 per task plus $0.001 per row for
    # every /llm_mentions/* endpoint. LLM Responses: $0.0006 plus the LLM
    # provider's own charge, which the pricing page does not list, so 0.05 is an
    # unverified estimate and these calls always need approval
    # (UNVERIFIED_PRICE_ENDPOINTS). AI Keyword Search Volume: $0.01 + $0.0001 per keyword
    # (the pricing page announces $0.02 + $0.0002 from 2027-01-13).
    "/v3/ai_optimization/chat_gpt/llm_scraper/locations": {"task": 0.0, "item": 0},
    "/v3/ai_optimization/chat_gpt/llm_scraper/live/advanced": {"task": 0.004, "item": 0},
    "/v3/ai_optimization/ai_keyword_data/locations_and_languages": {"task": 0.0, "item": 0},
    "/v3/ai_optimization/ai_keyword_data/keywords_search_volume/live": {"task": 0.01, "item": 0.0001},
    "/v3/ai_optimization/llm_mentions/available_filters": {"task": 0.0, "item": 0},
    "/v3/ai_optimization/llm_mentions/locations_and_languages": {"task": 0.0, "item": 0},
    "/v3/ai_optimization/llm_mentions/search/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/top_domains/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/top_pages/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/aggregated_metrics/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/cross_aggregated_metrics/live": {"task": 0.1, "item": 0.001},
    # The paths above are those of server 2.8.10. The docs list these instead; "Lite" costs
    # the same. Read 2026-12-25 at https://dataforseo.com/pricing/ai-optimization/llm-mentions
    # and https://docs.dataforseo.com/v3 + path.
    "/v3/ai_optimization/llm_mentions/search_mentions/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/target_metrics/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/target_metrics_lite/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/multi_target_metrics/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/top_mentioned_domains/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/top_mentioned_domains_lite/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/top_mentioned_pages/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/top_mentioned_pages_lite/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/top_mentioned_brands/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/top_mentioned_brands_lite/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/top_mentioned_brand_categories/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/top_mentioned_brand_categories_lite/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/historical/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/timeseries_delta/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/llm_mentions/timeseries_new_lost/live": {"task": 0.1, "item": 0.001},
    "/v3/ai_optimization/chat_gpt/llm_responses/models": {"task": 0.0, "item": 0},
    "/v3/ai_optimization/chat_gpt/llm_responses/live": {"task": 0.05, "item": 0},
    "/v3/ai_optimization/claude/llm_responses/models": {"task": 0.0, "item": 0},
    "/v3/ai_optimization/claude/llm_responses/live": {"task": 0.05, "item": 0},
    "/v3/ai_optimization/gemini/llm_responses/models": {"task": 0.0, "item": 0},
    "/v3/ai_optimization/gemini/llm_responses/live": {"task": 0.05, "item": 0},
    "/v3/ai_optimization/perplexity/llm_responses/models": {"task": 0.0, "item": 0},
    "/v3/ai_optimization/perplexity/llm_responses/live": {"task": 0.05, "item": 0},
    # Merchant API (standard queue)
    "/v3/merchant/google/products/task_post": {"task": 0.001, "block": 40},
    "/v3/merchant/google/sellers/task_post": {"task": 0.001, "block": 10},
    "/v3/merchant/amazon/products/task_post": {"task": 0.0015, "block": 100},
}

# Names used with dataforseo-mcp-server 2.8.10 (the version the installers pin)
# and in skill texts, so callers that pass them keep hitting the budget gate.
# The paths come from the 2.8.10 package source. Tools that take a parameter in
# the path map to one representative: serp_locations to google, and the
# llm_responses tools to chat_gpt (every LLM is priced the same here).
# serp_google_images_live_regular has no v3 endpoint (images is advanced or
# html only) and is no longer priced.
V2_ALIASES = {
    "serp_locations": "/v3/serp/google/locations",
    "serp_organic_live_advanced": "/v3/serp/google/organic/live/advanced",
    "serp_organic_live_regular": "/v3/serp/google/organic/live/regular",
    "serp_google_images_live_advanced": "/v3/serp/google/images/live/advanced",
    "serp_youtube_locations": "/v3/serp/youtube/locations",
    "serp_youtube_organic_live_advanced": "/v3/serp/youtube/organic/live/advanced",
    "serp_youtube_video_info_live_advanced": "/v3/serp/youtube/video_info/live/advanced",
    "serp_youtube_video_comments_live_advanced": "/v3/serp/youtube/video_comments/live/advanced",
    "serp_youtube_video_subtitles_live_advanced": "/v3/serp/youtube/video_subtitles/live/advanced",
    "kw_data_google_ads_locations": "/v3/keywords_data/google_ads/locations",
    "kw_data_google_ads_search_volume": "/v3/keywords_data/google_ads/search_volume/live",
    "kw_data_google_trends_categories": "/v3/keywords_data/google_trends/categories",
    "kw_data_google_trends_explore": "/v3/keywords_data/google_trends/explore/live",
    "kw_data_dfs_trends_demography": "/v3/keywords_data/dataforseo_trends/demography/live",
    "kw_data_dfs_trends_explore": "/v3/keywords_data/dataforseo_trends/explore/live",
    "kw_data_dfs_trends_subregion_interests": "/v3/keywords_data/dataforseo_trends/subregion_interests/live",
    "dataforseo_labs_available_filters": "/v3/dataforseo_labs/available_filters",
    "dataforseo_labs_bulk_keyword_difficulty": "/v3/dataforseo_labs/google/bulk_keyword_difficulty/live",
    "dataforseo_labs_bulk_traffic_estimation": "/v3/dataforseo_labs/google/bulk_traffic_estimation/live",
    "dataforseo_labs_google_competitors_domain": "/v3/dataforseo_labs/google/competitors_domain/live",
    "dataforseo_labs_google_domain_intersection": "/v3/dataforseo_labs/google/domain_intersection/live",
    "dataforseo_labs_google_domain_rank_overview": "/v3/dataforseo_labs/google/domain_rank_overview/live",
    "dataforseo_labs_google_historical_keyword_data": "/v3/dataforseo_labs/google/historical_keyword_data/live",
    "dataforseo_labs_google_historical_rank_overview": "/v3/dataforseo_labs/google/historical_rank_overview/live",
    "dataforseo_labs_google_historical_serp": "/v3/dataforseo_labs/google/historical_serps/live",
    "dataforseo_labs_google_keyword_ideas": "/v3/dataforseo_labs/google/keyword_ideas/live",
    "dataforseo_labs_google_keyword_overview": "/v3/dataforseo_labs/google/keyword_overview/live",
    "dataforseo_labs_google_keywords_for_site": "/v3/dataforseo_labs/google/keywords_for_site/live",
    "dataforseo_labs_google_keyword_suggestions": "/v3/dataforseo_labs/google/keyword_suggestions/live",
    "dataforseo_labs_google_page_intersection": "/v3/dataforseo_labs/google/page_intersection/live",
    "dataforseo_labs_google_ranked_keywords": "/v3/dataforseo_labs/google/ranked_keywords/live",
    "dataforseo_labs_google_related_keywords": "/v3/dataforseo_labs/google/related_keywords/live",
    "dataforseo_labs_google_relevant_pages": "/v3/dataforseo_labs/google/relevant_pages/live",
    "dataforseo_labs_google_serp_competitors": "/v3/dataforseo_labs/google/serp_competitors/live",
    "dataforseo_labs_google_subdomains": "/v3/dataforseo_labs/google/subdomains/live",
    "dataforseo_labs_google_top_searches": "/v3/dataforseo_labs/google/top_searches/live",
    "dataforseo_labs_search_intent": "/v3/dataforseo_labs/google/search_intent/live",
    "on_page_instant_pages": "/v3/on_page/instant_pages",
    "on_page_content_parsing": "/v3/on_page/content_parsing/live",
    "on_page_lighthouse": "/v3/on_page/lighthouse/live/json",
    "backlinks_available_filters": "/v3/backlinks/available_filters",
    "backlinks_summary": "/v3/backlinks/summary/live",
    "backlinks_backlinks": "/v3/backlinks/backlinks/live",
    "backlinks_anchors": "/v3/backlinks/anchors/live",
    "backlinks_referring_domains": "/v3/backlinks/referring_domains/live",
    "backlinks_referring_networks": "/v3/backlinks/referring_networks/live",
    "backlinks_bulk_backlinks": "/v3/backlinks/bulk_backlinks/live",
    "backlinks_bulk_new_lost_backlinks": "/v3/backlinks/bulk_new_lost_backlinks/live",
    "backlinks_bulk_new_lost_referring_domains": "/v3/backlinks/bulk_new_lost_referring_domains/live",
    "backlinks_bulk_pages_summary": "/v3/backlinks/bulk_pages_summary/live",
    "backlinks_bulk_ranks": "/v3/backlinks/bulk_ranks/live",
    "backlinks_bulk_referring_domains": "/v3/backlinks/bulk_referring_domains/live",
    "backlinks_bulk_spam_score": "/v3/backlinks/bulk_spam_score/live",
    "backlinks_competitors": "/v3/backlinks/competitors/live",
    "backlinks_domain_intersection": "/v3/backlinks/domain_intersection/live",
    "backlinks_domain_pages": "/v3/backlinks/domain_pages/live",
    "backlinks_domain_pages_summary": "/v3/backlinks/domain_pages_summary/live",
    "backlinks_page_intersection": "/v3/backlinks/page_intersection/live",
    "backlinks_timeseries_new_lost_summary": "/v3/backlinks/timeseries_new_lost_summary/live",
    "backlinks_timeseries_summary": "/v3/backlinks/timeseries_summary/live",
    "domain_analytics_technologies_available_filters": "/v3/domain_analytics/technologies/available_filters",
    "domain_analytics_technologies_domain_technologies": "/v3/domain_analytics/technologies/domain_technologies/live",
    "domain_analytics_whois_available_filters": "/v3/domain_analytics/whois/available_filters",
    "domain_analytics_whois_overview": "/v3/domain_analytics/whois/overview/live",
    "content_analysis_search": "/v3/content_analysis/search/live",
    "content_analysis_summary": "/v3/content_analysis/summary/live",
    "content_analysis_phrase_trends": "/v3/content_analysis/phrase_trends/live",
    "business_data_business_listings_filters": "/v3/business_data/business_listings/available_filters",
    "business_data_business_listings_search": "/v3/business_data/business_listings/search/live",
    "ai_optimization_chat_gpt_scraper": "/v3/ai_optimization/chat_gpt/llm_scraper/live/advanced",
    "ai_optimization_chat_gpt_scraper_locations": "/v3/ai_optimization/chat_gpt/llm_scraper/locations",
    "ai_optimization_keyword_data_search_volume": "/v3/ai_optimization/ai_keyword_data/keywords_search_volume/live",
    "ai_opt_kw_data_loc_and_lang": "/v3/ai_optimization/ai_keyword_data/locations_and_languages",
    "ai_optimization_llm_mentions_filters": "/v3/ai_optimization/llm_mentions/available_filters",
    "ai_opt_llm_ment_loc_and_lang": "/v3/ai_optimization/llm_mentions/locations_and_languages",
    "ai_opt_llm_ment_search": "/v3/ai_optimization/llm_mentions/search/live",
    "ai_opt_llm_ment_top_domains": "/v3/ai_optimization/llm_mentions/top_domains/live",
    "ai_opt_llm_ment_top_pages": "/v3/ai_optimization/llm_mentions/top_pages/live",
    "ai_opt_llm_ment_agg_metrics": "/v3/ai_optimization/llm_mentions/aggregated_metrics/live",
    "ai_opt_llm_ment_cross_agg_metrics": "/v3/ai_optimization/llm_mentions/cross_aggregated_metrics/live",
    "ai_optimization_llm_models": "/v3/ai_optimization/chat_gpt/llm_responses/models",
    "ai_optimization_llm_response": "/v3/ai_optimization/chat_gpt/llm_responses/live",
    "merchant_google_products_search": "/v3/merchant/google/products/task_post",
    "merchant_google_sellers_search": "/v3/merchant/google/sellers/task_post",
    "merchant_amazon_products_search": "/v3/merchant/amazon/products/task_post",
}

# Items assumed per call for per-item endpoints when the caller does not pass
# --items. 100 is the default `limit` of most Labs, Backlinks and Content
# Analysis endpoints; pass the real limit for larger requests, or on bulk
# endpoints the number of keywords or targets submitted (one row each).
DEFAULT_ITEMS = 100

# Endpoints whose documented default `limit` is higher. It applies to the full
# answer (`noAiMode` on server 3.x); the short `.ai` answer defaults to 10 rows.
# Every row-billed path in COST_TABLE was read on 2026-12-24 at
# https://docs.dataforseo.com/v3 + path; the others say 100 or name no default.
FULL_RESPONSE_DEFAULT_ITEMS = {
    "/v3/dataforseo_labs/google/keyword_ideas/live": 700,
    "/v3/dataforseo_labs/google/top_searches/live": 1000,
}

# The one field of a task that is an object itself, on the endpoints that have one. Its values are plain.
# hooks/pretool-guard.py takes any other object inside a task object for a task.
# Read 2026-12-24 for every path in COST_TABLE, at https://docs.dataforseo.com/v3 + path.
TASK_OBJECT_FIELDS = {
    "/v3/dataforseo_labs/google/page_intersection/live": "pages",
    "/v3/backlinks/backlinks/live": "custom_mode",
    "/v3/backlinks/domain_intersection/live": "targets",
    "/v3/backlinks/page_intersection/live": "targets",
    "/v3/content_analysis/search/live": "keyword_fields",
    "/v3/content_analysis/summary/live": "keyword_fields",
    "/v3/content_analysis/phrase_trends/live": "keyword_fields",
    "/v3/merchant/google/sellers/task_post": "additional_specifications",
}

# The one field of a task that is a list of objects, on the endpoints that have one (read as above).
TASK_LIST_FIELDS = {
    "/v3/ai_optimization/llm_mentions/search/live": "target",
    "/v3/ai_optimization/llm_mentions/top_domains/live": "target",
    "/v3/ai_optimization/llm_mentions/top_pages/live": "target",
    "/v3/ai_optimization/llm_mentions/aggregated_metrics/live": "target",
    "/v3/ai_optimization/llm_mentions/cross_aggregated_metrics/live": "targets",
    "/v3/ai_optimization/llm_mentions/search_mentions/live": "target",
    "/v3/ai_optimization/llm_mentions/target_metrics/live": "target",
    "/v3/ai_optimization/llm_mentions/target_metrics_lite/live": "target",
    "/v3/ai_optimization/llm_mentions/multi_target_metrics/live": "targets",
    "/v3/ai_optimization/llm_mentions/top_mentioned_domains/live": "target",
    "/v3/ai_optimization/llm_mentions/top_mentioned_domains_lite/live": "target",
    "/v3/ai_optimization/llm_mentions/top_mentioned_pages/live": "target",
    "/v3/ai_optimization/llm_mentions/top_mentioned_pages_lite/live": "target",
    "/v3/ai_optimization/llm_mentions/top_mentioned_brands/live": "target",
    "/v3/ai_optimization/llm_mentions/top_mentioned_brands_lite/live": "target",
    "/v3/ai_optimization/llm_mentions/top_mentioned_brand_categories/live": "target",
    "/v3/ai_optimization/llm_mentions/top_mentioned_brand_categories_lite/live": "target",
    "/v3/ai_optimization/llm_mentions/historical/live": "target",
    "/v3/ai_optimization/llm_mentions/timeseries_delta/live": "target",
    "/v3/ai_optimization/llm_mentions/timeseries_new_lost/live": "target",
    "/v3/ai_optimization/chat_gpt/llm_responses/live": "message_chain",
    "/v3/ai_optimization/claude/llm_responses/live": "message_chain",
    "/v3/ai_optimization/gemini/llm_responses/live": "message_chain",
    "/v3/ai_optimization/perplexity/llm_responses/live": "message_chain",
}


def unknown_price_message(endpoint, blocked=False):
    """What a person sees about a call whose price is not known."""
    endpoint = canonical_endpoint(endpoint)
    why = endpoint.why or f"'{endpoint}' is not in the price table"
    if blocked:
        return (f"The price is not known: {why}, so this call counts as the most expensive one of its size and could "
                "pass the daily limit. It is blocked because it would go over the daily limit.")
    return f"The price is not known: {why}, so this call can cost more than expected. Ask the user before making it."


def other_host_message(endpoint):
    """What a person sees about an address that is not DataForSEO's."""
    return (f"This is not a call to DataForSEO: the address goes to {endpoint}. This tool is only for "
            f"{API_HOST}, so the call is blocked. Give the path of a DataForSEO endpoint instead.")


# Endpoints whose COST_TABLE price is a guess, not a published figure: LLM
# Responses bills the LLM provider's own charge on top of DataForSEO's fee, and
# that charge is not on the pricing page. They always need confirmation, in
# every mode and even when a saved config's warn_endpoints list predates them.
UNVERIFIED_PRICE_ENDPOINTS = frozenset({
    "/v3/ai_optimization/chat_gpt/llm_responses/live",
    "/v3/ai_optimization/claude/llm_responses/live",
    "/v3/ai_optimization/gemini/llm_responses/live",
    "/v3/ai_optimization/perplexity/llm_responses/live",
    # The price per row is published, but not whether every period of the
    # answer is a row. Until a bill shows it, these two always ask.
    "/v3/ai_optimization/llm_mentions/timeseries_delta/live",
    "/v3/ai_optimization/llm_mentions/timeseries_new_lost/live",
})

# Endpoints that always require confirmation, in every mode. A saved config's
# warn_endpoints can add to these, never remove one: see _always_ask().
WARN_ENDPOINTS = {
    "/v3/backlinks/backlinks/live",
    "/v3/backlinks/domain_intersection/live",
    "/v3/ai_optimization/chat_gpt/llm_scraper/live/advanced",
    "/v3/ai_optimization/llm_mentions/search/live",
    "/v3/ai_optimization/llm_mentions/search_mentions/live",
    "/v3/merchant/amazon/products/task_post",
    *UNVERIFIED_PRICE_ENDPOINTS,
}


API_HOST = "api.dataforseo.com"
API_REQUEST_TOOL = "api_request"

# What is known about the address of a call. PLAIN: a path in COST_TABLE. UNCLEAR: the same
# after rewriting that a server could do in another way, so it counts at that price and asks.
# UNKNOWN: DataForSEO, but without a price. OTHER_HOST: not a DataForSEO address.
PLAIN, UNCLEAR, UNKNOWN, OTHER_HOST = "plain", "unclear", "unknown", "other_host"


class Endpoint(str):
    """A COST_TABLE key, or else a text that is safe to show: no user info, no query, not long."""

    state = UNKNOWN
    why = ""

    @property
    def priced(self):
        return self.state in (PLAIN, UNCLEAR)


def _endpoint(text, state, why=""):
    endpoint = Endpoint(text)
    endpoint.state, endpoint.why = state, why
    return endpoint


_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_SCHEME = re.compile(r"([a-z][a-z0-9+-]*):([/\\]*)", re.IGNORECASE)
_UNRESERVED = re.compile(r"%(2[de]|3[0-9]|[46][1-9a-f]|[57][0-9a]|5f|7e)", re.IGNORECASE)
_SHOWN_CHARS = 200


def _decode_unreserved(text):
    """Decode %41 and the like once. Encoded slashes and other reserved characters stay (RFC 3986, 2.3)."""
    return _UNRESERVED.sub(lambda match: chr(int(match[1], 16)), text)


def _safe_text(address):
    """An address without user info, query, fragment and control characters, cut to a length to read."""
    text = address.partition("#")[0]
    head, query, _ = text.partition("?")
    parts = re.split("@|%40", head, flags=re.IGNORECASE)
    if len(parts) > 1:
        head = "...@" + parts[-1]
    elif "@" in address or "%40" in address:
        head = "an address with user info"  # a password with ? or # in it: no part is safe to show
    head = _CONTROL.sub("?", head)
    return (head[:_SHOWN_CHARS] + "..." if len(head) > _SHOWN_CHARS else head) + ("?..." if query else "")


def _split_host(address):
    """(scheme, slashes, host, port, rest) of an address that names a host, else None.

    A client drops tabs and line ends and can read a backslash as a slash; so does this.
    """
    text = _CONTROL.sub("", address).strip()
    match = _SCHEME.match(text)
    if match:
        scheme, slashes, rest = match[1].lower(), match[2], text[match.end():]
    else:
        # "//host/path" names a host too; "//v3/serp" is a path with a slash too many.
        rest = text.lstrip("/\\")
        first = re.split(r"[/\\?#]", rest, maxsplit=1)[0]
        if len(text) - len(rest) < 2 or first in (".", "..") or not re.search(r"[.:@\[]", first):
            return None
        scheme, slashes = "https", "//"
    authority = re.match(r"[^/\\?#]*", rest)[0]
    rest = rest[len(authority):]
    found = re.fullmatch(r"(\[[^\]]*\]|[^:]*)(?::(.*))?", authority.rpartition("@")[2])
    host = _decode_unreserved(found[1]).lower() if found else ""
    port = (found[2] or "").lstrip("0") if found else ""
    return scheme, slashes, host[:-1] if host.endswith(".") else host, port, rest


def _other_host(host, rest):
    """The Endpoint of a foreign address. Only a plain host name is shown, and none that can be user info."""
    readable = re.fullmatch(r"[a-z0-9._-]{1,253}|\[[0-9a-f:.]{2,45}\]", host) and not re.search("@|%40", rest)
    return _endpoint(f"another host ({host})" if readable else "a host that cannot be read", OTHER_HOST)


def _without_dot_segments(path):
    kept = []
    for part in path.split("/")[1:]:
        if part == "..":
            del kept[-1:]
        elif part != ".":
            kept.append(part)
    return "/" + "/".join(kept)


def _fold(path):
    return re.sub("/{2,}", "/", path)


def canonical_endpoint(name):
    """The one place that maps a call to its price: any spelling to an Endpoint.

    Accepts a v2 tool name, a v3 path (with or without "/v3", a trailing slash or the ".ai"
    suffix of the 3.x MCP server) and a full URL. An address is read as a server would: scheme
    and host in lower case, without the default port, a trailing dot of the host, user info and
    the fragment, which reach the same endpoint. Encoded unreserved characters are decoded, dot
    segments resolved and repeated slashes folded, and the result is then UNCLEAR, not PLAIN. A
    control character, a backslash, a query, another scheme or another port has no known price.
    An Endpoint is returned as it is. Other unknown names keep their text, see _safe_text.
    """
    if isinstance(name, Endpoint):
        return name
    if not isinstance(name, str):
        return _endpoint("" if name is None else "an address that is not text", UNKNOWN)
    unknown = _endpoint(_safe_text(name.strip(" ")), UNKNOWN)
    sent = path = name.partition("#")[0].strip(" ")
    parts = _split_host(name)
    if parts:
        scheme, slashes, host, port, rest = parts
        # Clients read a backslash in two ways, which can give two hosts; both must be DataForSEO's.
        literal = _split_host(name.replace("\\", "%5C"))
        for found in (host, literal[2] if literal else host):
            if not ("." + found).endswith(".dataforseo.com"):
                return _other_host(found, rest)
        if host != API_HOST or scheme != "https" or slashes != "//" or port not in ("", "443"):
            return unknown
        path = rest.partition("#")[0]
    if _CONTROL.search(sent) or "\\" in sent or "?" in sent or not path:
        return unknown
    if path in V2_ALIASES:
        return _endpoint(V2_ALIASES[path], PLAIN)
    plain = "/" + path.strip("/")
    decoded = _decode_unreserved(path if path.startswith("/") else "/" + path)
    # A client resolves dot segments first, a server can fold slashes first. Both must agree.
    resolved = _fold(_without_dot_segments(decoded))
    if resolved.rstrip("/") != _without_dot_segments(_fold(decoded)).rstrip("/"):
        return unknown
    key = resolved.rstrip("/")
    unclear = key != plain or path.startswith("//")
    if key.endswith(".ai"):
        key = key[:-3]
    if not key.startswith("/v3/"):
        key = "/v3" + key
    if key not in COST_TABLE:
        return unknown
    if unclear:
        return _endpoint(key, UNCLEAR, "the address is not written in its plain form, and a server can read it as a "
                                       f"different endpoint than '{key}'")
    return _endpoint(key, PLAIN)


def _always_ask(cfg):
    """Endpoints that ask in every mode: the built-in ones and those the saved config adds.

    Saved configs may still list v2 names, so canonical forms are compared.
    """
    return WARN_ENDPOINTS | {canonical_endpoint(e) for e in cfg["warn_endpoints"]}


def default_items(name, full_response=False):
    """Rows returned without a `limit` where that is not DEFAULT_ITEMS, else None.

    `full_response` is `noAiMode` of server 3.x. Shared by the commands here and by
    hooks/pretool-guard.py, so both show the same price.
    """
    return FULL_RESPONSE_DEFAULT_ITEMS.get(canonical_endpoint(name)) if full_response else None


def api_request_endpoint(path=None, url=None):
    """The Endpoint of an `api_request` call of dataforseo-mcp-server 3.x.

    `url` counts when it is a text that is not blank, else `path`. When both are given they must
    name the same endpoint: a call that says two things has no known price. A name without a slash
    is no address, so a tool name in `path` gets no price either.
    """
    given = [value for value in (url, path) if isinstance(value, str) and value.strip()]
    found = [canonical_endpoint(value) for value in given]
    for endpoint in found:
        if endpoint.state == OTHER_HOST:
            return endpoint
    found = [endpoint if "/" in value else _endpoint(API_REQUEST_TOOL, UNKNOWN) for value, endpoint in zip(given, found)]
    if not found:
        return _endpoint(API_REQUEST_TOOL, UNKNOWN)
    if any(endpoint != found[0] for endpoint in found):
        return _endpoint(API_REQUEST_TOOL, UNKNOWN, "`url` and `path` name different endpoints")
    return next((endpoint for endpoint in found if endpoint.state != PLAIN), found[0])


def _effective_price(endpoint, as_of=None, resolve_poisoned_results=None):
    """Apply the UTC schedule without changing the base rates between calls."""
    day = as_of or datetime.now(timezone.utc).date()
    price = COST_TABLE[endpoint]
    if endpoint == "/v3/ai_optimization/ai_keyword_data/keywords_search_volume/live":
        if day >= date(2027, 1, 13):
            return {"task": 0.02, "item": 0.0002}
    if (endpoint.startswith("/v3/serp/google/organic/") and day >= date(2026, 12, 21)
            and resolve_poisoned_results is not False):
        return {**price, "extra_blocks": 1}
    return price


def call_cost(endpoint, items=None, *, as_of=None, resolve_poisoned_results=None):
    """Return (cost of one call, items assumed) for a COST_TABLE key."""
    price = _effective_price(endpoint, as_of, resolve_poisoned_results)
    return _cost_for_items(price, items)


def _cost_for_items(price, items):
    block = price.get("block")
    if block:
        n = items if items else block
        pages = -(-n // block) + price.get("extra_blocks", 0)
        return price["task"] * pages, n
    if price.get("item"):
        n = DEFAULT_ITEMS if items is None else items
        return price["task"] + price["item"] * n, n
    return price["task"], items


def unknown_call_cost(count=1, items=None, *, as_of=None):
    """What `count` calls without a known price count as: the dearest call in COST_TABLE of that size.

    Only for the daily limit and the spend log. It is not a price and is never shown as one.
    """
    return count * max(call_cost(endpoint, items, as_of=as_of)[0] for endpoint in COST_TABLE)


def estimate_cost(name, count=1, items=None, *, as_of=None, resolve_poisoned_results=None):
    """Return (canonical endpoint, estimated USD for `count` calls).

    The cost is None when the endpoint is not in COST_TABLE. Used by
    hooks/pretool-guard.py, which passes the MCP tool name it saw.
    """
    endpoint = canonical_endpoint(name)
    if not endpoint.priced:
        return endpoint, None
    unit_cost, _ = call_cost(endpoint, items, as_of=as_of,
                             resolve_poisoned_results=resolve_poisoned_results)
    return endpoint, unit_cost * count


DEFAULT_CONFIG = {
    "mode": "threshold",
    "threshold": 0.50,
    "daily_limit": 10.00,
    "warn_endpoints": list(WARN_ENDPOINTS),
}


# ----- approved budget -----
# Tools of the MCP server cannot carry an approval ticket, so a person approves
# the budget instead. The saved approval is sealed with the approval gate's key
# over the values it covers: editing the config file by hand or by script voids
# it, and the limits in the file still apply.
MODE_ORDER = ("always", "threshold", "none")  # strictest first


def _budget_seal(cfg, day):
    values = {
        "file": str(CONFIG_FILE.absolute()),
        "mode": cfg["mode"],
        "threshold": float(cfg["threshold"]),
        "daily_limit": float(cfg["daily_limit"]),
        "warn_endpoints": sorted({canonical_endpoint(e) for e in cfg["warn_endpoints"]}),
        "day": day,
    }
    return approval_gate._mac("claude-seo-dataforseo-budget", json.dumps(values, sort_keys=True))


def budget_approved(cfg):
    """True when a person approved exactly this mode, threshold, limit and ask list."""
    record = cfg.get("approval")
    if not isinstance(record, dict):
        return False
    day, seal = record.get("day"), record.get("seal")
    if not isinstance(day, str) or not isinstance(seal, str):
        return False
    try:
        return hmac.compare_digest(seal, _budget_seal(cfg, day))
    except (approval_gate.GateError, OSError, TypeError, ValueError):
        return False


def _usd(value):
    """A dollar amount as the person will type it: 10.00, or 0.125 when cents are not enough."""
    return f"{value:.2f}" if round(value, 2) == value else format(Decimal(repr(value)), "f")


def budget_help(cfg):
    """How a person approves a budget. Works in every session and install type."""
    return (
        "To approve a daily budget, the person opens their own terminal window (not a `!` command) and runs: "
        f"python3 {shlex.quote(os.path.abspath(__file__))} config --mode {cfg['mode']} "
        f"--threshold {_usd(cfg['threshold'])} --daily-limit {_usd(cfg['daily_limit'])} "
        "and then, in the same window, the approve command and the run command that it prints. "
        "They can change the three values first."
    )


def _reject_nonfinite_json_constant(token):
    raise ValueError(f"Non-finite JSON constant not allowed: {token}")


def _validate_nonnegative_finite(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise LedgerError(f"Invalid {label}: {value!r} (must be a finite non-negative number).")
    return float(value)


def _validate_positive_count(count):
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise LedgerError(f"Invalid count: {count!r} (must be an integer >= 1).")
    return count


def _load_config():
    """Load or create configuration, failing closed via LedgerError on corruption."""
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                cfg = json.load(f, parse_constant=_reject_nonfinite_json_constant)
        except (OSError, ValueError) as exc:
            raise LedgerError(f"Config file {CONFIG_FILE} is not valid JSON ({exc}).") from exc
        if not isinstance(cfg, dict):
            raise LedgerError(f"Config file {CONFIG_FILE} must be a JSON object.")
        merged = dict(DEFAULT_CONFIG)
        merged.update(cfg)
        _validate_nonnegative_finite(merged.get("threshold"), "threshold")
        _validate_nonnegative_finite(merged.get("daily_limit"), "daily_limit")
        if merged.get("mode") not in ("always", "threshold", "none"):
            raise LedgerError(f"Config file {CONFIG_FILE} has invalid mode {merged.get('mode')!r}.")
        warn_eps = merged.get("warn_endpoints")
        if not isinstance(warn_eps, list) or not all(isinstance(x, str) for x in warn_eps):
            raise LedgerError(f"Config file {CONFIG_FILE} has invalid warn_endpoints.")
        return merged
    return dict(DEFAULT_CONFIG)


def _save_config(cfg):
    """Save configuration atomically under the ledger lock."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    try:
        with open(LOCK_FILE, "a+", encoding="utf-8") as lock_handle:
            _lock(lock_handle, exclusive=True)
            try:
                fd, tmp_path = tempfile.mkstemp(
                    dir=str(CONFIG_DIR), prefix=".dataforseo-config.", suffix=".tmp"
                )
                try:
                    if os.name != "nt":
                        os.fchmod(fd, 0o600)
                    with os.fdopen(fd, "w", encoding="utf-8") as f:
                        json.dump(cfg, f, indent=2, allow_nan=False)
                        f.flush()
                        os.fsync(f.fileno())
                    os.replace(tmp_path, CONFIG_FILE)
                except Exception:
                    if os.path.exists(tmp_path):
                        os.unlink(tmp_path)
                    raise
            finally:
                _unlock(lock_handle)
    except OSError as exc:
        raise LedgerError(f"Could not write config file {CONFIG_FILE}: {exc}") from exc


class LedgerError(RuntimeError):
    """The ledger could not be read or written safely."""


def _lock(handle, exclusive):
    """Take an advisory lock on an open handle, blocking until acquired.

    Never degrades to running unlocked: a spend ledger that silently drops
    entries is worse than one that refuses to run.
    """
    if fcntl is not None:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        except OSError as exc:
            raise LedgerError(f"Could not acquire lock on {LOCK_FILE}: {exc}") from exc
    elif msvcrt is not None:
        # msvcrt has no shared mode, so readers take an exclusive lock too.
        # LK_LOCK retries 10 times at 1s intervals, then raises OSError.
        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        except OSError as exc:
            raise LedgerError(f"Could not acquire lock on {LOCK_FILE}: {exc}") from exc
    else:
        raise LedgerError(
            "No file-locking primitive available (neither fcntl nor msvcrt). "
            "Refusing to touch the spend ledger unlocked."
        )


def _unlock(handle):
    if fcntl is not None:
        fcntl.flock(handle, fcntl.LOCK_UN)
    elif msvcrt is not None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def _read_ledger():
    """Read and validate the ledger. Caller must hold the lock."""
    if not LEDGER_FILE.exists():
        return {"entries": []}
    try:
        with open(LEDGER_FILE, encoding="utf-8") as f:
            ledger = json.load(f, parse_constant=_reject_nonfinite_json_constant)
    except (json.JSONDecodeError, ValueError) as exc:
        raise LedgerError(
            f"Spend ledger {LEDGER_FILE} is not valid JSON ({exc}). Refusing to "
            "continue from a zero balance, which would under-report spend. "
            "Inspect the file, then repair or remove it."
        ) from exc
    if not isinstance(ledger, dict) or not isinstance(ledger.get("entries"), list):
        raise LedgerError(
            f"Spend ledger {LEDGER_FILE} has an unexpected shape (no 'entries' "
            "list). Inspect the file, then repair or remove it."
        )
    for idx, entry in enumerate(ledger["entries"]):
        if not isinstance(entry, dict):
            raise LedgerError(
                f"Spend ledger {LEDGER_FILE} entry #{idx} is not a JSON object."
            )
        ts = entry.get("timestamp")
        if not isinstance(ts, str) or not ts.strip():
            raise LedgerError(
                f"Spend ledger {LEDGER_FILE} entry #{idx} is missing a valid 'timestamp'."
            )
        _validate_nonnegative_finite(entry.get("cost"), f"ledger entry #{idx} cost")
    return ledger


def _write_ledger(ledger):
    """Write the ledger atomically. Caller must hold the exclusive lock.

    tempfile + os.replace so a crash mid-write can never leave a truncated,
    unparseable ledger behind (same idiom as scripts/google_auth.py).
    """
    fd, tmp_path = tempfile.mkstemp(
        dir=str(CONFIG_DIR), prefix=".dataforseo-ledger.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(ledger, f, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, LEDGER_FILE)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


@contextmanager
def _locked_ledger(write=False):
    """Yield the ledger under ONE lock held across the whole read-modify-write.

    Taking the lock to read, dropping it, then re-taking it to write loses
    entries: two concurrent writers both read the same ledger and the second
    overwrites the first. The lock has to span both halves.

    The lock lives in a separate .lock file on purpose. The atomic write
    replaces the ledger's inode, so a lock held on the ledger itself would not
    protect the replacement.
    """
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOCK_FILE, "a+", encoding="utf-8") as lock_handle:
        _lock(lock_handle, exclusive=write)
        try:
            ledger = _read_ledger()
            yield ledger
            if write:
                _write_ledger(ledger)
        finally:
            _unlock(lock_handle)


def _ledger_snapshot():
    """Read the ledger under a shared lock. For read-only commands."""
    with _locked_ledger() as ledger:
        return ledger


def _today_str():
    return datetime.now().strftime("%Y-%m-%d")


def _today_spend(ledger):
    """Calculate today's total spend."""
    today = _today_str()
    return sum(
        e["cost"] for e in ledger["entries"]
        if e["timestamp"].startswith(today)
    )


def _items(args):
    """Items per call: what the caller gave, else the endpoint's own default."""
    items = getattr(args, "items", None)
    return default_items(args.endpoint, getattr(args, "no_ai_mode", False)) if items is None else items


def cmd_estimate(args):
    """Estimate cost for an API call."""
    endpoint = canonical_endpoint(args.endpoint)
    count = _validate_positive_count(1 if args.count is None else args.count)

    if endpoint.state == OTHER_HOST:
        json.dump(_not_dataforseo(endpoint), sys.stdout, indent=2)
        return

    if not endpoint.priced:
        # Try fuzzy match over paths and v2 names
        matches = [k for k in [*COST_TABLE, *V2_ALIASES] if endpoint and endpoint in k]
        if matches:
            result = {
                "status": "unknown_endpoint",
                "endpoint": endpoint,
                "suggestions": matches,
                "message": f"Unknown endpoint '{endpoint}'. Did you mean: {', '.join(matches)}?"
            }
        else:
            result = {
                "status": "unknown_endpoint",
                "endpoint": endpoint,
                "message": f"Unknown endpoint '{endpoint}'. Cost not in database."
            }
        json.dump(result, sys.stdout, indent=2)
        return

    price = _effective_price(endpoint)
    unit_cost, items = _cost_for_items(price, _items(args))
    total = unit_cost * count
    result = {
        "status": "estimated",
        "endpoint": endpoint,
        "price": price,
        "items_per_call": items,
        "unit_cost_usd": round(unit_cost, 6),
        "count": count,
        "total_cost_usd": round(total, 4),
    }
    json.dump(result, sys.stdout, indent=2)


def _credentials_in_env():
    return bool(os.environ.get("DATAFORSEO_USERNAME") and os.environ.get("DATAFORSEO_PASSWORD"))


def _not_dataforseo(endpoint):
    return {"status": "blocked", "reason": OTHER_HOST, "endpoint": endpoint, "message": other_host_message(endpoint)}


def _blocked(cfg, today_total, cost, endpoint, unknown=False):
    daily_limit = cfg["daily_limit"]
    this_call = f"this call: ${cost:.2f}."
    if unknown:
        this_call = f"this call counts as ${cost:.2f}. {unknown_price_message(endpoint, blocked=True)}"
    return {
        "status": "blocked",
        "reason": "daily_limit_exceeded",
        "endpoint": endpoint,
        "today_spend_usd": round(today_total, 4),
        "this_call_usd": round(cost, 4),
        "daily_limit_usd": daily_limit,
        "credentials_in_env": _credentials_in_env(),
        "message": (
            f"Daily limit ${daily_limit:.2f} would be exceeded. "
            f"Today's spend: ${today_total:.2f}, {this_call}"
        ),
    }


def check_call(endpoint, count=1, items=None):
    """Decide about one kind of call: approved, needs_approval or blocked."""
    endpoint = canonical_endpoint(endpoint)
    if endpoint.state == OTHER_HOST:
        return _not_dataforseo(endpoint)
    cfg = _load_config()
    ledger = _ledger_snapshot()
    count = _validate_positive_count(1 if count is None else count)
    today_total = _today_spend(ledger)
    daily_limit = cfg["daily_limit"]
    has_budget = budget_approved(cfg)
    if endpoint.priced:
        unit_cost, items = call_cost(endpoint, items)
    else:
        unit_cost = unknown_call_cost(1, items)
    total = unit_cost * count
    if today_total + total > daily_limit or (not endpoint.priced and today_total >= daily_limit):
        return _blocked(cfg, today_total, total, endpoint, unknown=not endpoint.priced)
    if endpoint.state != PLAIN:
        return {
            "status": "needs_approval",
            "endpoint": endpoint,
            "approval_reason": "unknown_endpoint",
            "budget_approved": has_budget,
            "message": unknown_price_message(endpoint),
            "today_spend_usd": round(today_total, 4),
            "daily_remaining_usd": round(daily_limit - today_total, 4),
            "credentials_in_env": _credentials_in_env(),
        }
    mode = cfg["mode"]
    approval_reason = None
    if endpoint in UNVERIFIED_PRICE_ENDPOINTS:
        approval_reason = "unverified_price"
    elif endpoint in _always_ask(cfg):
        approval_reason = "warn_endpoint"
    elif mode == "always":
        approval_reason = "mode_always"
    elif mode == "threshold" and total >= cfg["threshold"]:
        approval_reason = "above_threshold"
    elif total > 0 and not has_budget:
        approval_reason = "budget_not_approved"
    # mode == "none" with an approved budget -> never needs approval

    result = {
        "status": "needs_approval" if approval_reason else "approved",
        "endpoint": endpoint,
        "items_per_call": items,
        "unit_cost_usd": round(unit_cost, 6),
        "count": count,
        "total_cost_usd": round(total, 4),
        "today_spend_usd": round(today_total, 4),
        "daily_remaining_usd": round(daily_limit - today_total, 4),
        "budget_approved": has_budget,
        # Budget approval says nothing about whether the call can run. Scripts
        # read these env vars; the MCP server keeps its own copy in its config,
        # which this script cannot see, so False means "not found here", not
        # "the call will fail".
        "credentials_in_env": _credentials_in_env(),
    }
    if approval_reason:
        result["approval_reason"] = approval_reason
        result["message"] = (
            f"This call costs ~${total:.4f}. "
            f"Today's spend: ${today_total:.2f}/${daily_limit:.2f}. "
            f"Reason: {approval_reason}."
        )
        if approval_reason == "budget_not_approved":
            result["message"] += " No person approved a DataForSEO budget yet. " + budget_help(cfg)
    return result


def cmd_check(args):
    """Check if an API call should proceed (cost + approval logic)."""
    result = check_call(args.endpoint, args.count, _items(args))
    json.dump(result, sys.stdout, indent=2)


def log_spend(endpoint, cost, note=None):
    """Add one completed call to the ledger. Returns (entry, today's total)."""
    cost = _validate_nonnegative_finite(cost, "cost")
    endpoint = canonical_endpoint(endpoint)
    if endpoint.state == OTHER_HOST:
        raise LedgerError(f"Not logged: the address goes to {endpoint}, not to DataForSEO.")
    entry = {
        "timestamp": datetime.now().isoformat(),
        # v2 names and path spellings are stored as the v3 path, so `today`
        # groups the same endpoint under one key.
        "endpoint": endpoint,
        "cost": cost,
    }
    if note:
        entry["note"] = note
    # Read and write inside one lock, so a concurrent log cannot overwrite this
    # entry with a ledger it read before this one was appended.
    with _locked_ledger(write=True) as ledger:
        ledger["entries"].append(entry)
    return entry, _today_spend(ledger)


def cmd_log(args):
    """Log a completed API call cost."""
    entry, today_total = log_spend(args.endpoint, args.cost, args.note)
    result = {
        "status": "logged",
        "entry": entry,
        "today_total_usd": round(today_total, 4),
    }
    json.dump(result, sys.stdout, indent=2, allow_nan=False)


def cmd_summary(args):
    """Show spending summary for recent days."""
    ledger = _ledger_snapshot()
    days = args.days or 7
    cutoff = (datetime.now() - timedelta(days=days)).isoformat()

    recent = [e for e in ledger["entries"] if e["timestamp"] >= cutoff]

    # Group by day
    by_day = {}
    for e in recent:
        day = e["timestamp"][:10]
        by_day.setdefault(day, []).append(e)

    daily_totals = {}
    for day, entries in sorted(by_day.items()):
        daily_totals[day] = {
            "total_usd": round(sum(e["cost"] for e in entries), 4),
            "calls": len(entries),
        }

    result = {
        "status": "summary",
        "period_days": days,
        "daily_totals": daily_totals,
        "grand_total_usd": round(sum(e["cost"] for e in recent), 4),
        "total_calls": len(recent),
    }
    json.dump(result, sys.stdout, indent=2)


def cmd_today(args):
    """Show today's spending."""
    ledger = _ledger_snapshot()
    cfg = _load_config()
    today = _today_str()
    today_entries = [e for e in ledger["entries"] if e["timestamp"].startswith(today)]

    # Group by endpoint
    by_endpoint = {}
    for e in today_entries:
        ep = e["endpoint"]
        by_endpoint.setdefault(ep, {"cost": 0, "calls": 0})
        by_endpoint[ep]["cost"] += e["cost"]
        by_endpoint[ep]["calls"] += 1

    total = sum(e["cost"] for e in today_entries)
    daily_limit = cfg.get("daily_limit", 10.00)

    result = {
        "status": "today",
        "date": today,
        "total_usd": round(total, 4),
        "daily_limit_usd": daily_limit,
        "remaining_usd": round(daily_limit - total, 4),
        "calls": len(today_entries),
        "by_endpoint": {k: {"cost_usd": round(v["cost"], 4), "calls": v["calls"]} for k, v in by_endpoint.items()},
    }
    json.dump(result, sys.stdout, indent=2)


def _public_config(cfg):
    shown = {k: v for k, v in cfg.items() if k != "approval"}
    shown["warn_endpoints"] = sorted(_always_ask(cfg))
    shown["budget_approved"] = budget_approved(cfg)
    if shown["budget_approved"]:
        shown["budget_approved_on"] = cfg["approval"]["day"]
    return shown


def cmd_config(args):
    """View or change the budget. Only a stricter budget is saved without approval."""
    old = _load_config()
    new = {k: v for k, v in old.items() if k != "approval"}
    if args.mode:
        new["mode"] = args.mode
    if args.threshold is not None:
        new["threshold"] = _validate_nonnegative_finite(args.threshold, "threshold")
    if args.daily_limit is not None:
        new["daily_limit"] = _validate_nonnegative_finite(args.daily_limit, "daily_limit")
    given = bool(args.mode) or args.threshold is not None or args.daily_limit is not None
    was_approved = budget_approved(old)

    steps = [
        MODE_ORDER.index(new["mode"]) - MODE_ORDER.index(old["mode"]),
        new["threshold"] - old["threshold"],
        new["daily_limit"] - old["daily_limit"],
    ]
    looser, stricter = any(x > 0 for x in steps), any(x < 0 for x in steps)
    today = _today_str()

    if not given or (was_approved and not looser and not stricter and not args.plan):
        json.dump({"status": "current", "config": _public_config(old)}, sys.stdout, indent=2)
        return

    if stricter and not looser and not args.plan:
        if was_approved:
            new["approval"] = {"day": today, "seal": _budget_seal(new, today)}
        _save_config(new)
        result = {"status": "updated", "config": _public_config(new)}
        if not was_approved:
            result["message"] = (
                "The stricter values are saved and limit spend now. No person approved this budget yet, "
                "so paid calls still ask one by one. Run the same command again to ask for approval."
            )
        json.dump(result, sys.stdout, indent=2)
        return

    limit, threshold = _usd(new["daily_limit"]), _usd(new["threshold"])
    if new["mode"] == "always":
        rule = "every paid call still asks"
    elif new["mode"] == "none":
        rule = "no call asks because of its price"
    else:
        rule = f"a call under ${threshold} runs without asking, a call of ${threshold} or more asks"
    ask_list = sorted(_always_ask(new))
    approval_gate.gate_or_exit(
        args.plan,
        app="claude-seo",
        action=f"set the DataForSEO budget to at most ${limit} per day",
        target="DataForSEO account",
        items=1,
        max_cost_usd=limit,
        details=[
            f"the cost is per day, every day, until someone changes the budget (now ${_usd(old['daily_limit'])}, "
            f"{'approved' if was_approved else 'never approved'})",
            f"mode {new['mode']} (now {old['mode']}), threshold ${threshold} (now ${_usd(old['threshold'])}): {rule}",
            f"{len(ask_list)} endpoints ask every time, for example {ask_list[0]}" if ask_list else "no endpoint asks every time",
            "prices are estimates; set a spending limit in your DataForSEO account as the hard limit",
        ],
        params={
            "file": str(CONFIG_FILE.absolute()), "mode": new["mode"], "threshold": threshold,
            "daily_limit": limit, "warn_endpoints": ask_list,
        },
    )
    new["approval"] = {"day": today, "seal": _budget_seal(new, today)}
    _save_config(new)
    json.dump({"status": "updated", "config": _public_config(new)}, sys.stdout, indent=2)


def cmd_reset(args):
    """Delete today's ledger entries, after approval."""
    today = _today_str()
    cfg = _load_config()
    # One lock across the whole read-modify-write, so a concurrent log is either
    # cleared by this reset or survives it, never silently discarded.
    with _locked_ledger(write=True) as ledger:
        today_entries = [e for e in ledger["entries"] if e["timestamp"].startswith(today)]
        removed_total = sum(e["cost"] for e in today_entries)
        removed_count = len(today_entries)
        if removed_count:
            # Raises SystemExit without approval; the ledger is then not written.
            approval_gate.gate_or_exit(
                args.plan,
                app="claude-seo",
                action=f"delete today's {removed_count} DataForSEO spend records",
                target=str(LEDGER_FILE.absolute()),
                items=removed_count,
                max_cost_usd="0",
                details=[
                    f"date {today}, ${removed_total:.4f} in total",
                    f"today's count starts at $0 again, so up to ${_usd(cfg['daily_limit'])} more can be spent today",
                ],
                params={"date": today},
                inputs={"entries": json.dumps(today_entries, sort_keys=True)},
            )

        ledger["entries"] = [e for e in ledger["entries"] if not e["timestamp"].startswith(today)]

        # Immutable audit entry for the reset itself
        ledger["entries"].append({
            "timestamp": datetime.now().isoformat(),
            "endpoint": "_audit_reset",
            "cost": 0,
            "note": f"Reset cleared {removed_count} entries totaling ${removed_total:.4f}",
        })

    result = {
        "status": "reset",
        "date": today,
        "entries_removed": removed_count,
        "amount_cleared_usd": round(removed_total, 4),
    }
    json.dump(result, sys.stdout, indent=2)


def _non_negative_int(value):
    n = int(value)
    if n < 0:
        raise argparse.ArgumentTypeError("must be 0 or greater")
    return n


def main():
    parser = argparse.ArgumentParser(
        description="DataForSEO API cost estimation and budget tracking"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # estimate
    p_est = sub.add_parser("estimate", help="Estimate cost for an API call")
    endpoint_help = "v3 path (/v3/serp/google/organic/live/advanced) or 2.8.10 tool name"
    items_help = (
        "Items/results per call, the largest of these in the request: limit, depth, block_depth (YouTube), "
        "max_crawl_pages times the results per page (10 on Google Organic), and on bulk endpoints the number "
        "of keywords or targets. "
        f"Default: one block for SERP-style endpoints, {DEFAULT_ITEMS} for per-item endpoints"
    )
    full_help = (
        "The request sets noAiMode (server 3.x). Without --items, "
        + " and ".join(f"{path.split('/')[-2]} then counts {rows} rows" for path, rows in FULL_RESPONSE_DEFAULT_ITEMS.items())
    )
    p_est.add_argument("endpoint", help=endpoint_help)
    p_est.add_argument("--count", type=int, default=1, help="Number of calls")
    p_est.add_argument("--items", type=_non_negative_int, help=items_help)
    p_est.add_argument("--no-ai-mode", action="store_true", help=full_help)

    # check
    p_chk = sub.add_parser("check", help="Check if call should proceed")
    p_chk.add_argument("endpoint", help=endpoint_help)
    p_chk.add_argument("--count", type=int, default=1, help="Number of calls")
    p_chk.add_argument("--items", type=_non_negative_int, help=items_help)
    p_chk.add_argument("--no-ai-mode", action="store_true", help=full_help)

    # log
    p_log = sub.add_parser("log", help="Log a completed API call cost")
    p_log.add_argument("endpoint", help=endpoint_help)
    p_log.add_argument("cost", type=float, help="Actual cost in USD")
    p_log.add_argument("--note", help="Optional note")

    # summary
    p_sum = sub.add_parser("summary", help="Show spending summary")
    p_sum.add_argument("--days", type=int, default=7, help="Number of days")

    # today
    sub.add_parser("today", help="Show today's spending")

    # config
    p_cfg = sub.add_parser("config", help="View or update configuration")
    p_cfg.add_argument("--mode", choices=["always", "threshold", "none"])
    p_cfg.add_argument("--threshold", type=float)
    p_cfg.add_argument("--daily-limit", type=float, dest="daily_limit")
    approval_gate.add_plan_argument(p_cfg)

    # reset
    p_reset = sub.add_parser("reset", help="Delete today's ledger entries, after approval")
    approval_gate.add_plan_argument(p_reset)

    args = parser.parse_args()
    dispatch = {
        "estimate": cmd_estimate,
        "check": cmd_check,
        "log": cmd_log,
        "summary": cmd_summary,
        "today": cmd_today,
        "config": cmd_config,
        "reset": cmd_reset,
    }
    try:
        dispatch[args.command](args)
    except (LedgerError, OSError) as exc:
        # Fail closed and loudly. Callers parse stdout as JSON, so keep the
        # contract even on the error path.
        json.dump({"status": "error", "message": str(exc)}, sys.stdout, indent=2)
        sys.exit(1)


if __name__ == "__main__":
    main()
