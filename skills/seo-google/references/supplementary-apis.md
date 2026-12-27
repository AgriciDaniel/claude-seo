# Supplementary Google APIs for SEO

> **Reference-only (no bundled CLI script yet).** Do not read `~/.config/claude-seo/google-api.json` directly from an agent turn. When calling these endpoints outside Claude SEO, pass the API key via the `X-Goog-Api-Key` HTTP header rather than in a `?key=` URL query string.

## Knowledge Graph Search API

Verify brand/entity presence in Google's Knowledge Graph.

> Google is moving this API to **Cloud Enterprise Knowledge Graph** and tells new users to start there. No end date is given (https://developers.google.com/knowledge-graph, checked 2026-12-22).

**Endpoint:** `GET https://kgsearch.googleapis.com/v1/entities:search`

| Param | Description |
|-------|-------------|
| `query` | Search query |
| `ids` | Specific entity IDs (e.g., `/m/0d6lp`) |
| `languages` | Language codes (e.g., `en`) |
| `types` | Schema.org types to filter (e.g., `Organization`, `Person`) |
| `limit` | Max results (1-500) |
| Header `X-Goog-Api-Key` | API key (required; prefer header over query param `key`) |

**Response:**
```json
{
  "itemListElement": [{
    "result": {
      "@id": "kg:/m/0d6lp",
      "name": "Google",
      "@type": ["Organization", "Corporation"],
      "description": "Technology company",
      "detailedDescription": {
        "articleBody": "Google LLC is an American...",
        "url": "https://en.wikipedia.org/wiki/Google"
      },
      "image": { "url": "..." },
      "url": "https://www.google.com"
    },
    "resultScore": 4892.5
  }]
}
```

**Use for SEO:** Verify if a brand has a Knowledge Panel, check entity disambiguation, find related entities.

**Quota:** 100,000 reads/day (not confirmed in current docs; see the Quotas page of your project). Free. API key only.

---

## Custom Search JSON API

Ends on 2027-01-01 and is closed to new customers, so no script uses it (https://developers.google.com/custom-search/v1/overview, checked 2026-12-22). For SERP data use DataForSEO (`/seo dataforseo serp`).

---

## Web Risk API

Check if URLs are flagged as unsafe by Google Safe Browsing.

**Endpoint:** `GET https://webrisk.googleapis.com/v1/uris:search`

| Param | Description |
|-------|-------------|
| `threatTypes` | `MALWARE`, `SOCIAL_ENGINEERING`, `UNWANTED_SOFTWARE`, `SOCIAL_ENGINEERING_EXTENDED_COVERAGE` |
| `uri` | URL to check |
| Header `X-Goog-Api-Key` | API key (required; prefer header over query param `key`) |

**Response (clean URL):** Empty threat object.

**Response (flagged URL):**
```json
{
  "threat": {
    "threatTypes": ["MALWARE"],
    "expireTime": "2026-04-01T00:00:00Z"
  }
}
```

**Use for SEO:** Check if pages are flagged (could explain deindexing), verify competitor safety, audit outbound links.

**Quota:** 6,000 QPM. 100,000/month free tier. Requires billing enabled on GCP project.
