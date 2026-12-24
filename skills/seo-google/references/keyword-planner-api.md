# Google Ads API - Keyword Planner Reference

Gold-standard source for keyword search volume. DataForSEO gets its volume data from Google Ads -- this cuts out the middleman.

## Prerequisites (More Complex Than Other Google APIs)

Google ended developer tokens on 2026-09-09. Access now belongs to the Google Cloud project that owns your OAuth client (checked 2026-12-22: https://developers.google.com/google-ads/api/docs/api-policy/developer-token).

1. **Google Ads account**: note its customer ID. A manager account is not needed.
2. **Enable the Google Ads API** in the Cloud project. This gives Test access, which works on test accounts only.
3. **Get Basic access** on the [Google Ads API Overview page](https://console.cloud.google.com/google/ads-apis/overview): apply for Explorer, complete brand verification, then apply for Basic. Explorer is not enough: it blocks `KeywordPlanIdeaService` (https://developers.google.com/google-ads/api/docs/api-policy/access-levels).
4. **Sign in with the Google Ads scope**, using an OAuth client of the same project:
   ```bash
   "${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run google_auth.py --auth --ads --creds /path/to/client_secret.json
   ```
   Google has no read-only version of this scope. The script only reads keyword data. A service account or gcloud sign-in is not used here.
5. **Exact volumes**: accounts without spend may get ranges ("1K-10K"). Google names no amount that changes this, so never advise ads only to get numbers; use Search Console impressions or DataForSEO instead.

## Key Methods

### GenerateKeywordIdeas
Generate keyword suggestions from seed terms.

**Returns per keyword:**
- `text`: Keyword string
- `avg_monthly_searches`: Average monthly volume (exact if spending, bucketed if not). The script gives `null` when Google sent no metrics: write "no data", never 0
- `competition`: LOW / MEDIUM / HIGH (for ads, not organic)
- `competition_index`: 0-100 competition score
- `low_top_of_page_bid_micros`: ~20th percentile CPC in micros
- `high_top_of_page_bid_micros`: ~80th percentile CPC in micros
- `monthly_search_volumes[]`: Per-month volume for last 12 months. The script writes it as `monthly_volumes` with `month` 1 to 12

### GenerateKeywordHistoricalMetrics
Get volume data for specific keywords.

Same return fields as above but for exact keyword list instead of suggestions.

### GenerateKeywordForecastMetrics
Predict clicks, impressions, and cost for keywords.

## Configuration

Add to `google-api.json` in the config directory (default `~/.config/claude-seo/`, or `CLAUDE_SEO_PROFILE_DIR` when the project sets it):

```json
{
  "ads_customer_id": "123-456-7890",
  "ads_login_customer_id": "123-456-7890"
}
```

`ads_login_customer_id` is needed only when you reach the account through a manager account. An old `ads_developer_token` can stay; Google ignores it.

## Rate Limits

- 1 request per second per customer ID for keyword ideas, historical metrics and forecasts, counted as 60 per 60 seconds (https://developers.google.com/google-ads/api/docs/best-practices/quotas, checked 2026-12-22)
- Google recommends caching results

## Python Library

The plugin's setup installs it. Uses the `google-ads` library (separate from `google-api-python-client`).

## Important Notes

- **Volume accuracy**: Without active ad spend, Google returns bucketed ranges ("1K-10K", "10K-100K") instead of exact numbers like "14,800"
- **Competition score**: Measures advertiser competition for ads, NOT organic ranking difficulty
- **CPC bids**: Reflect what advertisers pay, useful for estimating keyword commercial value
- **Location targeting**: Use location IDs (2840 = United States, 2826 = United Kingdom)
- **Language targeting**: Use language IDs (1000 = English, 1003 = Spanish)
