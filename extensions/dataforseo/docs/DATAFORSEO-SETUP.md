# DataForSEO Account Setup

Step-by-step guide to getting DataForSEO API credentials for the Claude SEO extension.

> **Server version compatibility (2.8.10 vs 3.x):** The installer pins `dataforseo-mcp-server@2.8.10`, which supports 80 tools across 9 API modules (SERP, Keywords Data, OnPage, DataForSEO Labs, Backlinks, Domain Analytics, Business Data listings, Content Analysis, and AI Optimization). It does **not** support `/seo maps` live features (`grid`, live `gbp`, `reviews`, `posts`, `Q&A`), which require DataForSEO MCP server `3.x` (`api_request`).

## 1. Create Account

1. Go to [app.dataforseo.com/register](https://app.dataforseo.com/register)
2. Sign up with your email address
3. Verify your email

New accounts include a free trial balance for testing.

## 2. Find API Credentials

1. Log in to [app.dataforseo.com](https://app.dataforseo.com)
2. Go to **API Access** in the left sidebar
3. Your credentials are:
   - **Username**: Your registered email address
   - **Password**: Your API password, shown on the [API Access page](https://app.dataforseo.com/api-access). DataForSEO creates it for you; it is not your account password, and the account password gives a 401 error ([DataForSEO docs](https://docs.dataforseo.com/v3/auth/), checked 2026-12-22)

These are the values you'll enter when running the extension installer.

## 3. Understanding Credits

DataForSEO uses a credit-based system:

- Each API call costs a small number of credits
- Different endpoints have different costs
- Credits are purchased in advance
- Monitor usage at [app.dataforseo.com/dashboard](https://app.dataforseo.com/dashboard)

Prices per endpoint and budget presets: [cost-tiers.md](../skills/seo-dataforseo/references/cost-tiers.md).

## 4. Manual MCP Configuration

If the installer's auto-configuration fails, add this to `~/.claude.json`:

```json
{
  "mcpServers": {
    "dataforseo": {
      "command": "npx",
      "args": ["-y", "dataforseo-mcp-server@2.8.10"],
      "env": {
        "DATAFORSEO_USERNAME": "<account-username>",
        "DATAFORSEO_PASSWORD": "your-api-password",
        "ENABLED_MODULES": "SERP,KEYWORDS_DATA,ONPAGE,DATAFORSEO_LABS,BACKLINKS,DOMAIN_ANALYTICS,BUSINESS_DATA,CONTENT_ANALYSIS,AI_OPTIMIZATION"
      }
    }
  }
}
```

Replace the username and password with your actual values.

## 5. Verify Installation

After installing, start Claude Code and run:

```
/seo dataforseo serp test query
```

If you see search results, the extension is working correctly.
