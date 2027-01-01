---
name: seo-queryscope
description: Pull archived Google Search Console and Bing data, check URL settling locks before editing pages, log SEO changes for recrawl-gated causal DiD verdicts, and inspect indexation via the QueryScope remote MCP server.
---

# QueryScope Extension Skill (`seo-queryscope`)

Use the `queryscope` MCP server (`https://mcp.queryscope.dev/mcp`) whenever a Claude SEO workflow needs ground-truth Google Search Console or Bing history, URL settling lock checks before editing, or causal change verdicts.

## Hard Rules

1. **Page-level for volume, query-level for alignment:** GSC omits rare queries for privacy. Never sum `queries` rows into page or site totals; always read `overview` or `pages` for volume and deltas.
2. **Check locks before editing:** Before editing any page's title, H1, canonical, or body copy for SEO, call `sites(action="locks", site_id=..., page_url=...)`. If the URL is locked, stop or pick another unlocked URL so active experiments are not contaminated.
3. **Log every shipped SEO change:** After shipping a change, call `changes(action="create", ...)` with the exact URL, change type, summary, and ex-ante prediction.
4. **Respect honest measurement bounds:** Low-traffic URLs (<100 impressions/window) can close `unreadable`. Never fabricate lift or claim SEO changes caused downstream revenue.

## 6 MCP Tools

1. `sites`: `list`, `status`, `locks`, `update`
2. `search_data`: `brief`, `page_dossier`, `overview`, `pages`, `queries`, `pages_queries`, `anomalies`, `ai_performance`, `brand_split`, `search_types`, `bing`
3. `indexing`: stored inspection states, sitemaps, live URL inspection (1-10 URLs), IndexNow pings (1-100 URLs)
4. `changes`: log changes, inspect causal DiD verdicts and Brier scores, record `outside_edit`, read weekly placebo FPR
5. `external_search`: optional BYOK DataForSEO SERP/AIO snapshots and BYOK LLM citation probes
6. `webhooks`: manage Standard Webhooks or poll `GET /v2/events`

## Standard Workflow

1. Call `sites(action="list")` to get `site_id`.
2. Call `search_data(site_id=..., view="brief", exclude_locked=true)` to inspect anomalies, open changes, and active locks.
3. Call `search_data(site_id=..., view="page_dossier", url=...)` before editing a target URL.
4. After editing, call `changes(action="create", site_id=..., page_url=..., change_type=..., summary=...)`.
