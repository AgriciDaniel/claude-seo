# QueryScope Extension for Claude SEO

Archived Google Search Console and Bing Webmaster Tools data, URL settling locks, recrawl-gated causal Difference-in-Differences (DiD) verdicts, and Standard Webhooks via the [QueryScope remote MCP server](https://queryscope.dev).

Unlike stateless GSC wrappers, QueryScope stores search history past Google's 16-month and Bing's 6-month retention cliffs, enforces lease-based URL settling locks (`409 url_locked`) so edits do not contaminate active experiments, and measures change lift from Google's recrawl date against a rest-of-site control calibrated by weekly placebo runs.

## Prerequisites

- [Claude SEO](https://github.com/AgriciDaniel/claude-seo) installed
- Claude Code CLI (`claude` in PATH)
- A [QueryScope](https://queryscope.dev) workspace with a connected Google Search Console property (OAuth 2.1 interactive login or `qs_live_` Bearer key; 7-day free trial)

## Installation

### Unix/macOS/Linux

```bash
./extensions/queryscope/install.sh
```

### Windows

```powershell
.\extensions\queryscope\install.ps1
```

Or connect manually in one command:

```bash
claude mcp add --transport http queryscope https://mcp.queryscope.dev/mcp
```

## Commands

| Command | Description |
|---|---|
| `/seo queryscope brief <domain>` | Pull the 1-call daily brief: clicks, impressions, anomalies, active URL locks, open changes, and Google update calendar |
| `/seo queryscope dossier <url>` | Deep-dive a single URL: daily clicks/impressions, top queries, cannibalization, URL inspection, and lock status |
| `/seo queryscope locks <domain>` | Check active URL settling locks before editing any page |
| `/seo queryscope log <url>` | Log an SEO change to start the recrawl-gated clock and acquire a settling lock |
| `/seo queryscope verdicts <domain>` | Read settled causal DiD verdicts and compare against the site's weekly placebo false-positive rate |
| `/seo queryscope inspect <url>` | Run live Google URL Inspection or send an IndexNow ping |

## Integration with Claude SEO

When installed, Claude SEO workflows can pull ground-truth GSC and Bing telemetry before editing pages:

- **`/seo audit`**: Pulls archived page-level volume and query alignment without summing anonymized query rows
- **`/seo technical`**: Checks stored URL inspection states, canonical mismatches, and deindex events
- **`/seo content`**: Verifies a target URL is not locked (`409 url_locked`) before rewriting titles or copy, then logs the change for causal measurement

## Uninstall

### Unix/macOS/Linux

```bash
./extensions/queryscope/uninstall.sh
```

### Windows

```powershell
.\extensions\queryscope\uninstall.ps1
```

## Links

- [QueryScope Docs & MCP Reference](https://queryscope.dev/docs/mcp)
- [OpenAPI 3.1 Spec](https://queryscope.dev/openapi.json)
- [QueryScope Open-Source Workflows](https://github.com/queryscope/workflows)
