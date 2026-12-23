# YouTube Data API v3 Reference

YouTube mentions may correlate with AI visibility in some GEO research, but this file does not include a Google-owned source or methodology for a numeric benchmark. This API provides authoritative YouTube data directly from Google.

## Endpoints Used

| Method | Quota Cost | Description |
|--------|-----------|-------------|
| `search.list` | 1 of 100 daily search calls | Search for videos matching a query |
| `videos.list` | 1 unit | Get video details, statistics, content |
| `channels.list` | 1 unit | Get channel info, subscriber count |
| `commentThreads.list` | 1 unit | Get top comments on a video |

## Daily Quota

Default per Google Cloud project, free (https://developers.google.com/youtube/data/determine_quota_cost, checked 2026-12-22):

- **100 `search.list` calls per day**, in their own bucket since 2026-06-01. Each extra page of results is one more call.
- **10,000 units per day** for all other methods together, 1 unit per read.

Searches do not use the 10,000 units, and unused units do not buy searches. Quotas reset at midnight Pacific Time. A spent quota comes back as HTTP 403 with the reason `quotaExceeded`, not as 429.

## Data Available

Public view counts changed twice: since 2026-08-27 a view counts when the video begins to play, and since 2026-11-16 people who watch together on a TV count too ([revision history](https://developers.google.com/youtube/v3/revision_history), read 2026-12-23). Do not compare views from before and after these days as growth.

### Video Search
- Title, channel, channel ID, published date
- Description (first 300 chars), thumbnail URL
- Views, likes, comments count, duration

### Video Details
- Full description, tags, category ID
- Duration, definition (HD/SD), has captions
- Topic categories (Wikipedia URLs)
- Views, likes, comments, favorites
- Top 10 relevant comments with likes

A count that YouTube does not send, such as a hidden subscriber number, is `null` and printed as "not given". Never report it as 0.

### Channel Info
- Title, description, custom URL
- Subscriber count, video count, total views
- Country, published date, thumbnail

## Authentication

**API key only** (read-only public data). No OAuth needed.

## Enable the API

1. Go to [console.cloud.google.com/apis/library](https://console.cloud.google.com/apis/library)
2. Search for "YouTube Data API v3"
3. Click Enable

No billing required. The API key you use for PSI/CrUX works if its API restrictions include YouTube Data API v3.
