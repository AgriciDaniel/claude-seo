# Google API Rate Limits & Quotas

## Consolidated Quota Table

| API | Per-Minute | Per-Day | Cost | Auth Type | Scope |
|-----|-----------|---------|------|-----------|-------|
| GSC Search Analytics | 1,200 QPM/user, 1,200 QPM/site | 30M QPD/project | Free | OAuth / Service Account / gcloud | Per user + per site |
| GSC URL Inspection | 600 QPM/site | 2,000 QPD/site | Free | OAuth / Service Account / gcloud | Per site |
| GSC Sitemaps | Standard | Standard | Free | OAuth / Service Account / gcloud | Per site |
| PageSpeed Insights v5 | 240 QPM | 25,000 QPD | Free | API Key | Per project |
| CrUX API | 150 QPM (shared) | Unlimited | Free | API Key | Per project |
| CrUX History API | 150 QPM (shared with CrUX) | Unlimited | Free | API Key | Per project |
| Indexing API | 380 RPM total, 180 read/min | 200 publish/day | Free | OAuth (`--indexing`) / Service Account | Per project |
| GA4 Data API | 10 concurrent | 200,000 tokens per property (see `ga4-data-api.md`) | Free | OAuth / Service Account | Per property |
| Cloud Natural Language | 600 RPM | Per-feature monthly free tier (5K entities/sentiment, 30K classify, 50K moderation; see `nlp-api.md`) | Paid above free tier (billing required) | API Key | Per project |
| Knowledge Graph | -- | 100,000 QPD (unverified) | Free | API Key | Per project |
| YouTube Data API | -- | 100 searches, plus 10,000 units for other calls | Free | API Key | Per project |
| Google Ads Keyword Planner | 60 (1 per second) | 15,000 operations (Basic access) | Free | OAuth (`--ads`) | Per customer ID / per project |
| Web Risk | 6,000 QPM | 100K/month | Free tier (billing required) | API Key | Per project |

**Key distinction:** "Per site" quotas are scoped to a specific GSC property. "Per project" quotas are shared across all properties in a GCP project. "Per user" quotas are per authenticated user (service account).

## Exponential Backoff Strategy

When receiving 429 or 5xx errors:

```
Attempt 1: wait 1 second
Attempt 2: wait 2 seconds
Attempt 3: wait 4 seconds
Attempt 4: wait 8 seconds
Attempt 5: wait 16 seconds
Max: give up after 5 retries
```

Add random jitter (0-500ms) to each wait to avoid thundering herd.

## Common Error Codes

| Code | Meaning | Applies To | Action |
|------|---------|------------|--------|
| 400 | Bad request | All | Check URL format, request body |
| 401 | Unauthorized | Service Account APIs | Refresh credentials |
| 403 | Forbidden | GSC, GA4, Indexing | Check permissions (service account access) |
| 404 | Not found | CrUX, GSC | Insufficient traffic (CrUX) or invalid property (GSC) |
| 429 | Rate limited | All but YouTube | Backoff and retry. Check Retry-After header. YouTube answers 403 `quotaExceeded` when the daily quota is spent: do not retry before midnight Pacific Time |
| 500 | Server error | All | Retry with backoff |
| 503 | Service unavailable | All | Retry with backoff |

## Retry-After Header

Some Google APIs return a `Retry-After` header with 429 responses. When present, use this value (in seconds) instead of exponential backoff.

## GA4 Token Budgeting

GA4 uses a token system rather than simple request counts:
- Most requests cost 10 tokens or fewer
- Set `returnPropertyQuota: true` to monitor consumption
- Limits: `ga4-data-api.md`

## CrUX Shared Quota

The CrUX API and CrUX History API share the same 150 QPM quota per project. Plan accordingly if querying both APIs in the same workflow.

## Cost Summary

**The APIs used by seo-google are free** at normal usage levels. No billing is required for:
- PSI (API key, 25,000 QPD free) and CrUX / CrUX History (API key, 150 QPM shared)
- GSC (OAuth, Service Account, or gcloud; 30M QPD)
- Indexing API (OAuth `--indexing` or Service Account; 200 publish/day)
- GA4 Data API (OAuth or Service Account)
- Knowledge Graph (API key)
- YouTube Data API (API key)

Cloud Natural Language and Web Risk need billing enabled and charge above their free tier.
