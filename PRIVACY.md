# Privacy

## Data Handling

Claude SEO is a Claude Code skill that runs on your local machine. It has no telemetry and does not collect, store, or transmit any personal data to a vendor. Without any API key or extension, a full audit still makes network requests: it fetches the target URLs you point it at, sends the URL of the audited page to Google's PageSpeed Insights, downloads Common Crawl's public web-graph files for backlink metrics, and runs search checks through Claude Code's own WebSearch and WebFetch tools. Everything else listed below is contacted only when you configure it or ask for it.

## What Stays Local

- All SEO analysis runs in your Claude Code session
- HTML parsing, content analysis, and report generation happen locally
- Generated reports (PDF, HTML, Excel) are saved to your local filesystem
- No telemetry, analytics, or usage tracking

## Core requests without keys or extensions

| Script or tool | Service | Data Sent | When |
|----------------|---------|-----------|------|
| `pagespeed_check.py`, `lighthouse_agentic.py` | Google PageSpeed Insights (`www.googleapis.com`) | The URL of the page to test. Google then loads that page itself. Without your own API key the request carries no account | Full audits (`seo-performance`, `seo-agentic`), drift baselines, speed and agent-readiness checks. Not with `lighthouse_agentic.py --local` |
| `commoncrawl_graph.py` | Common Crawl (`index.commoncrawl.org`, `data.commoncrawl.org`) | Nothing about your site: the public web-graph files are downloaded and filtered on your machine | Every full audit (the `seo-backlinks` agent always runs) and `/seo backlinks` |
| WebSearch and WebFetch (Claude Code tools) | The search and fetch backend of your Claude Code session | Search queries built from the audited site's brand, topics and keywords, and the URLs fetched | Full audits (`seo-geo`, `seo-cluster`, `seo-sxo`) and commands that research the SERP |
| `seo-maps` agent | OpenStreetMap services: `nominatim.openstreetmap.org` and `overpass-api.de` | The business address or area, and the kind of business to look for | Maps analysis without a paid data source |
| `keyword_discover.py --autocomplete` | `suggestqueries.google.com` and `ac.duckduckgo.com` | Up to 15 queries: seed keywords taken from the crawled site (or passed with `--seeds`) and question variants of them | Opt-in only. The flag is off by default, and the skills pass it only after you agree in the conversation |

## Extension APIs

Optional extensions make API calls to third-party services when you invoke their commands:

| Extension | Service | Data Sent | Privacy Policy |
|-----------|---------|-----------|---------------|
| **DataForSEO** | api.dataforseo.com (through the MCP server, and directly from `dataforseo_merchant.py`) | URLs, domains and product queries you analyze | [DataForSEO Privacy](https://dataforseo.com/privacy-policy) |
| **Firecrawl** | api.firecrawl.dev | URLs you crawl or scrape | [Firecrawl Privacy](https://www.firecrawl.dev/privacy-policy) |
| **Banana (Gemini)** | generativelanguage.googleapis.com | Image prompts, and the image you edit | [Google AI Privacy](https://ai.google.dev/terms) |
| **Bing Webmaster / IndexNow** | Bing Webmaster Tools API and IndexNow endpoints | Domains, submitted URLs, and key-verification URL data | [Microsoft Privacy](https://privacy.microsoft.com/) |
| **Matomo** | Your own Matomo instance (self-hosted or Matomo Cloud); no claude-seo vendor is contacted | `idSite`, the report parameters (method, period, date range, segment, row limit), and `token_auth` in the POST body | [Matomo Privacy](https://matomo.org/privacy-policy/) (Cloud); self-hosted = your own policy |
| **PostHog** | Your PostHog project, through the PostHog MCP server (`mcp.posthog.com`, or your self-hosted instance); claude-seo itself contacts no PostHog endpoint and stores no credential | Read-only HogQL queries (time window, row limit, organic-search filter) sent by the MCP server; results are read back from your own PostHog project | [PostHog Privacy](https://posthog.com/privacy) (Cloud); self-hosted = your own policy |
| **Unlighthouse** | Runs locally | Lighthouse runs on your machine and crawls the target site. Unlighthouse also asks GitHub for its newest version. Your URLs and results go to no vendor. | N/A (runs locally) |
| **Shopify Crawler Access** | Your store only, no third-party vendor | Crawls the target Shopify storefront directly. The merchant's Crawler Access signature from `.shopify-env` is sent only to the https storefront origin it was issued for, never over plain http, and is never written to the crawl artifacts or printed. Nothing is sent to a third-party vendor. | N/A (runs locally) |

## Backlink APIs

These scripts transmit data to third-party services. The Bing and IndexNow scripts run only when configured with credentials; `commoncrawl_graph.py` and `verify_backlinks.py` need none:

| Script | Service | Data Sent | Privacy Policy |
|--------|---------|-----------|---------------|
| `bing_webmaster.py` | Bing Webmaster Tools API (`ssl.bing.com`) | Domains you analyze | [Microsoft Privacy](https://privacy.microsoft.com/) |
| `indexnow_submit.py` | `api.indexnow.org`, which passes the URLs to the engines that take part (Amazon / Bing / Internet Archive / Naver / Seznam / Yandex / Yep) | URLs submitted and key-verification URL data | Endpoint provider policies |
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

When configured with Google API credentials, these scripts transmit data to Google. `pagespeed_check.py` and `lighthouse_agentic.py` also run without a key (see "Core requests without keys or extensions"):

| Script | Google API | Data Sent |
|--------|-----------|-----------|
| `pagespeed_check.py`, `lighthouse_agentic.py` | PageSpeed Insights | URL to analyze |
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

Hosts: `www.googleapis.com` and the API's own `*.googleapis.com` host, such as
`language.googleapis.com`, `chromeuxreport.googleapis.com` and
`generativelanguage.googleapis.com`. Sign-in uses `accounts.google.com` and
`oauth2.googleapis.com`.

Google API usage is governed by [Google's Privacy Policy](https://policies.google.com/privacy) and the [Google API Terms of Service](https://developers.google.com/terms).

## Software downloads

Setup and the installers download software and send nothing about your sites:
Python packages from PyPI (`pypi.org`, `files.pythonhosted.org`), Chromium from
Playwright's download servers (`cdn.playwright.dev`), npm
packages (Lighthouse, Unlighthouse and MCP servers, only for the features that
use them) from the npm registry (`registry.npmjs.org`), and this repository from `github.com`.

## Approval records

Before an action that costs money, publishes or deletes, the approval gate
(`scripts/approval_gate.py`) writes a plan to `~/.local/state/skill-approvals`:
the action, the target, the number of items, the highest cost, the settings,
hashes of the content and of the script, and the command that made the plan. A prompt, text or
keyword that was part of that command is therefore stored too; the content of
files is not. Plans are plain text, contain no keys, and stay for up to two days;
older ones are removed the next time the gate runs. The folder also holds a
random secret that signs approvals, and it is shared with our other plugins that
use the same gate. Nothing in it leaves your machine.

Publishing an article sends the branch and the Pull Request text to the Git host
of your own site repository, after you approve.

## DataForSEO spend records

`scripts/dataforseo_costs.py` and the plugin's hook keep two files in
`~/.config/claude-seo/` (or the directory set in `CLAUDE_SEO_CONFIG_DIR`):

- `dataforseo-costs.json`: your budget settings (approval mode, approval threshold, daily limit, and the endpoints that always ask first), plus the date and the seal of your approval of that budget.
- `dataforseo-ledger.json`: one entry per logged DataForSEO call with a timestamp, the endpoint name, the cost in USD and an optional note. It does not record the keywords, domains or URLs you queried.

Both files stay on your machine. They are read and written by local scripts
only and are never sent to DataForSEO or anyone else.

## Credentials

- API keys and OAuth tokens are stored locally in `~/.config/claude-seo/`, in the `CLAUDE_SEO_PROFILE_DIR` directory, or in environment variables
- Credentials are never committed to the repository (blocked by `.gitignore`)
- OAuth tokens use refresh tokens and never store client secrets in token files
