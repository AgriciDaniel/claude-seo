# Privacy

## Data Handling

Claude SEO is a Claude Code skill that runs on your local machine. It has no telemetry and does not collect, store, or transmit any personal data to a vendor. Without any API key or extension, a full audit still makes network requests: it fetches the target URLs you point it at, downloads Common Crawl's public web-graph files for backlink metrics, and runs search checks through Claude Code's own WebSearch and WebFetch tools. Everything else listed below is contacted only when you configure it or ask for it.

## What Stays Local

- All SEO analysis runs in your Claude Code session
- HTML parsing, content analysis, and report generation happen locally
- Generated reports (PDF, HTML, Excel) are saved to your local filesystem
- No telemetry, analytics, or usage tracking

## Core requests without keys or extensions

| Script or tool | Service | Data Sent | When |
|----------------|---------|-----------|------|
| `commoncrawl_graph.py` | Common Crawl (`index.commoncrawl.org`, `data.commoncrawl.org`) | Nothing about your site: the public web-graph files are downloaded and filtered on your machine | Every full audit (the `seo-backlinks` agent always runs) and `/seo backlinks` |
| WebSearch and WebFetch (Claude Code tools) | The search and fetch backend of your Claude Code session | Search queries built from the audited site's brand, topics and keywords, and the URLs fetched | Full audits (`seo-geo`, `seo-cluster`, `seo-sxo`) and commands that research the SERP |
| `keyword_discover.py --autocomplete` | `suggestqueries.google.com` and `ac.duckduckgo.com` | Up to 15 queries: seed keywords taken from the crawled site (or passed with `--seeds`) and question variants of them | Opt-in only. The flag is off by default, and the skills pass it only after you agree in the conversation |
| `domain_history.py` | WHOIS: the system `whois` binary, or `whois.iana.org` and the registry's WHOIS server on port 43 | The domain name | Only when this script is run; no audit runs it by default |

## Extension APIs

Optional extensions make API calls to third-party services when you invoke their commands:

| Extension | Service | Data Sent | Privacy Policy |
|-----------|---------|-----------|---------------|
| **DataForSEO** | api.dataforseo.com (through the MCP server, and directly from `dataforseo_merchant.py`) | URLs, domains and product queries you analyze | [DataForSEO Privacy](https://dataforseo.com/privacy-policy) |
| **Firecrawl** | api.firecrawl.dev | URLs you crawl or scrape | [Firecrawl Privacy](https://www.firecrawl.dev/privacy) |
| **Banana (Gemini)** | generativelanguage.googleapis.com | Image generation prompts | [Google AI Privacy](https://ai.google.dev/terms) |
| **Ahrefs** | Official `@ahrefs/mcp` server (Ahrefs API) | Domains and URLs you analyze | [Ahrefs Privacy](https://ahrefs.com/privacy) |
| **SE Ranking** | seranking.com/api | Domains and keywords you analyze | [SE Ranking Privacy](https://seranking.com/privacy-policy) |
| **Profound** | Profound API (tryprofound.com) | Brands and domains you track | [Profound Privacy](https://tryprofound.com/privacy) |
| **Bing Webmaster / IndexNow** | Bing Webmaster Tools API and IndexNow endpoints | Domains, submitted URLs, and key-verification URL data | [Microsoft Privacy](https://privacy.microsoft.com/) |
| **Matomo** | Your own Matomo instance (self-hosted or Matomo Cloud); no claude-seo vendor is contacted | `idSite`, the report parameters (method, period, date range, segment, row limit), and `token_auth` in the POST body | [Matomo Privacy](https://matomo.org/privacy-policy/) (Cloud); self-hosted = your own policy |
| **PostHog** | Your PostHog project, through the PostHog MCP server (`mcp.posthog.com`, or your self-hosted instance); claude-seo itself contacts no PostHog endpoint and stores no credential | Read-only HogQL queries (time window, row limit, organic-search filter) sent by the MCP server; results are read back from your own PostHog project | [PostHog Privacy](https://posthog.com/privacy) (Cloud); self-hosted = your own policy |
| **Unlighthouse** | Local only, no third-party vendor | Runs Lighthouse locally against the target URL; only the target site is contacted (to crawl it). Nothing is sent to a third-party vendor. | N/A (runs locally) |
| **Shopify Crawler Access** | Local only, no third-party vendor | Crawls the target Shopify storefront directly. The merchant's Crawler Access signature from `.shopify-env` is sent only to the https storefront origin it was issued for, never over plain http, and is never written to the crawl artifacts or printed. Nothing is sent to a third-party vendor. | N/A (runs locally) |

## Backlink APIs

These scripts transmit data to third-party services. The Moz, Bing, Keywords Everywhere and IndexNow scripts run only when configured with credentials; `commoncrawl_graph.py` and `verify_backlinks.py` need none:

| Script | Service | Data Sent | Privacy Policy |
|--------|---------|-----------|---------------|
| `moz_api.py` | Moz Link Explorer API | Domains you analyze | [Moz Privacy](https://moz.com/privacy-policy) |
| `bing_webmaster.py` | Bing Webmaster Tools API | Domains you analyze | [Microsoft Privacy](https://privacy.microsoft.com/) |
| `keywordseverywhere_api.py` | openpagerank.keywordseverywhere.com | Up to 100 domain names per request, with your API key in the `Authorization: Bearer` header | [Keywords Everywhere Privacy](https://keywordseverywhere.com/privacy-policy.html) |
| `indexnow_submit.py` | IndexNow endpoints (Bing / Yandex / Seznam / Naver) | URLs submitted and key-verification URL data | Endpoint provider policies |
| `commoncrawl_graph.py` | Common Crawl | No credentials needed and no domain sent: the public web-graph files are downloaded and filtered locally | [Common Crawl Terms](https://commoncrawl.org/terms-of-use) |
| `verify_backlinks.py` | Target URLs directly | URLs to verify backlink existence | N/A (direct HTTP requests) |

## Matomo Reporting API

When configured with Matomo credentials, these scripts transmit data to the
configured Matomo instance (self-hosted or Matomo Cloud):

| Script | Endpoint | Data Sent |
|--------|----------|-----------|
| `matomo_auth.py` | The configured `MATOMO_URL` | `API.getMatomoVersion` probe; `token_auth` in the POST body, never in a URL, never logged |
| `matomo_report.py` | The configured `MATOMO_URL` | Reporting API queries for the configured `idSite`: method name, period, date range, segment, and row limit; `token_auth` in the POST body, never in a URL, never logged |

The endpoint is the instance you configured and nothing else. No claude-seo
vendor, telemetry endpoint, or third party sees any of it, and the URLs of the
site you analyze are read back from your own Matomo, not sent to it.

Both scripts reach the instance through `scripts/url_safety.py`, the same
SSRF-guarded, DNS-pinned path claude-seo uses for every user-supplied or
page-derived URL. Calls to fixed vendor API hosts go to those hosts directly.
A self-hosted instance on a private address is reached by naming it in the
`CLAUDE_SEO_LOCAL_TARGETS` allowlist; redirects away from the instance are
refused rather than followed. See SECURITY.md and
`extensions/matomo/docs/MATOMO-SETUP.md`.

## Google SEO APIs

When configured with Google API credentials, these scripts transmit data to Google:

| Script | Google API | Data Sent |
|--------|-----------|-----------|
| `pagespeed_check.py` | PageSpeed Insights | URL to analyze |
| `gsc_query.py` | Search Console | Authenticated query for your verified properties |
| `gsc_inspect.py` | URL Inspection | URLs to inspect |
| `indexing_notify.py` | Indexing API | URLs to submit for indexing |
| `ga4_report.py` | Analytics Data | Authenticated query for your GA4 properties |
| `crux_history.py` | CrUX History | URL or origin to query |
| `lcp_subparts.py` | CrUX | URL or origin to query |
| `lighthouse_agentic.py` | PageSpeed Insights | URL to analyze |
| `nlp_analyze.py` | Cloud Natural Language | Text content for entity / sentiment / category analysis |
| `keyword_planner.py` | Google Ads (Keyword Planner) | Seed keywords for volume, CPC, and competition lookups |
| `youtube_search.py` | YouTube Data API v3 | Search queries for YouTube SEO research |

Google API usage is governed by [Google's Privacy Policy](https://policies.google.com/privacy) and the [Google API Terms of Service](https://developers.google.com/terms).

## Flow references

`sync_flow.py` downloads the public Flow framework references from
`api.github.com` (the `AgriciDaniel/flow` repository) when you run a Flow sync.
It sends no data about your sites; the request carries only a GitHub token if
you have one set for the `gh` CLI.

## DataForSEO spend records

`scripts/dataforseo_costs.py` and the plugin's hook keep two files in
`~/.config/claude-seo/` (or the directory set in `CLAUDE_SEO_CONFIG_DIR`):

- `dataforseo-costs.json`: your budget settings (approval mode, approval threshold, daily limit, and the endpoints that always ask first).
- `dataforseo-ledger.json`: one entry per logged DataForSEO call with a timestamp, the endpoint name, the cost in USD and an optional note. It does not record the keywords, domains or URLs you queried.

Both files stay on your machine. They are read and written by local scripts
only and are never sent to DataForSEO or anyone else.

## Credentials

- API keys and OAuth tokens are stored locally in `~/.config/claude-seo/`, in the `CLAUDE_SEO_PROFILE_DIR` directory, or in environment variables
- Credentials are never committed to the repository (blocked by `.gitignore`)
- OAuth tokens use refresh tokens and never store client secrets in token files
