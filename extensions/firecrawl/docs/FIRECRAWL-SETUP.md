# Firecrawl Setup Guide

## 1. Get Your API Key

1. Go to [firecrawl.dev/app/sign-up](https://www.firecrawl.dev/signup)
2. Create a free account (1,000 credits per month included)
3. Navigate to **API Keys** in the dashboard
4. Copy your API key (starts with `fc-`)

## 2. Run the Installer

The installer handles everything automatically:

```bash
./extensions/firecrawl/install.sh
```

It will prompt for your API key and configure the MCP server.

## 3. Manual MCP Configuration

If the installer fails, add this to `~/.claude.json` manually (keep the exact version pin matching `extensions/firecrawl/install.sh`):

```json
{
  "mcpServers": {
    "firecrawl-mcp": {
      "command": "npx",
      "args": ["-y", "firecrawl-mcp@3.11.0"],
      "env": {
        "FIRECRAWL_API_KEY": "fc-your-api-key-here"
      }
    }
  }
}
```

## 4. Verify Installation

Start Claude Code and try:

```
/seo firecrawl map https://example.com
```

You should see a list of discovered URLs. If you get a "tool not available" error, restart Claude Code to reload MCP servers.

## 5. Understanding Credits

Credits per operation: [the skill's Credits table](../skills/seo-firecrawl/SKILL.md#credits), from the [Firecrawl billing docs](https://docs.firecrawl.dev/billing).

**Tip**: Use `map` first (1 credit) to see how many pages a site has, then decide how many to `crawl` (more expensive).
