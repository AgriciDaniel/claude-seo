# DataForSEO Extension for Claude SEO

Live SEO data via the [DataForSEO MCP server](https://github.com/dataforseo/mcp-server-typescript). Adds 23 data commands across 9 API modules: SERP analysis, keyword research, backlinks, on-page analysis, competitor analysis, content analysis, business listings, AI visibility checking, and LLM mention tracking.

## Prerequisites

- [Claude SEO](https://github.com/AgriciDaniel/claude-seo) installed
- Node.js 22+
- [DataForSEO account](https://l.dataforseo.com/4wk8EMo) with API credentials (paid partnership)

## Installation

### Unix/macOS/Linux

```bash
git clone https://github.com/AgriciDaniel/claude-seo.git
cd claude-seo
./extensions/dataforseo/install.sh
```

### Windows

```powershell
git clone https://github.com/AgriciDaniel/claude-seo.git
cd claude-seo
.\extensions\dataforseo\install.ps1
```

The installer will:
1. Prompt for your DataForSEO username and [API password](docs/DATAFORSEO-SETUP.md#2-find-api-credentials) (not your account password)
2. Install the skill and agent files on a script install. The plugin brings its own, so on a plugin install the copies that older releases made are moved to `~/.claude/claude-seo-backup-<date>-<time>/`
3. Configure the MCP server in `~/.claude.json`
4. Pre-download the `dataforseo-mcp-server` npm package

## Commands

### SERP Analysis

| Command | Description |
|---------|-------------|
| `/seo dataforseo serp <keyword>` | Google organic SERP results (also Bing and Yahoo, with the `search_engine` parameter) |
| `/seo dataforseo serp-images <keyword>` | Image elements from the organic SERP (the pinned MCP server has no Google Images tool) |
| `/seo dataforseo serp-youtube <keyword>` | YouTube search results |
| `/seo dataforseo youtube <video_id>` | YouTube video deep analysis (info, comments, subtitles) |

### Keyword Research

| Command | Description |
|---------|-------------|
| `/seo dataforseo keywords <seed>` | Keyword ideas, suggestions, and related terms |
| `/seo dataforseo volume <keywords>` | Search volume for keyword list |
| `/seo dataforseo difficulty <keywords>` | Keyword difficulty scores |
| `/seo dataforseo intent <keywords>` | Search intent classification |
| `/seo dataforseo trends <keyword>` | Google Trends data over time |

### Domain & Competitor Analysis

| Command | Description |
|---------|-------------|
| `/seo dataforseo backlinks <domain>` | Full backlink profile with spam scores |
| `/seo dataforseo competitors <domain>` | Competing domains and traffic estimates |
| `/seo dataforseo ranked <domain>` | Keywords a domain ranks for |
| `/seo dataforseo intersection <domains>` | Keyword and backlink overlap (keywords: two domains per call) |
| `/seo dataforseo traffic <domains>` | Bulk traffic estimation |
| `/seo dataforseo subdomains <domain>` | Subdomains with ranking data |
| `/seo dataforseo top-searches <domain>` | Popular queries that contain the brand name |

### Technical / On-Page

| Command | Description |
|---------|-------------|
| `/seo dataforseo onpage <url>` | On-page analysis (Lighthouse + content parsing) |
| `/seo dataforseo tech <domain>` | Technology stack detection |
| `/seo dataforseo whois <domain>` | WHOIS registration data |

### Content & Business Data

| Command | Description |
|---------|-------------|
| `/seo dataforseo content <keyword>` | Content analysis, search, and phrase trends |
| `/seo dataforseo listings <keyword>` | Business listings search |

### AI Visibility / GEO

| Command | Description |
|---------|-------------|
| `/seo dataforseo ai-scrape <query>` | ChatGPT web scraper for GEO visibility |
| `/seo dataforseo ai-mentions <keyword>` | Mentions in ChatGPT and Google AI Overviews |

## API Modules

All 9 DataForSEO modules are enabled:

| Module | Purpose | Example Commands |
|--------|---------|-----------------|
| SERP | Search engine results | serp, serp-youtube, youtube |
| KEYWORDS_DATA | Search volume, trends | volume, trends |
| DATAFORSEO_LABS | Keyword research, competitors | keywords, difficulty, intent, competitors, ranked, subdomains, top-searches |
| BACKLINKS | Link profiles | backlinks, intersection |
| ONPAGE | Page analysis (Lighthouse) | onpage |
| DOMAIN_ANALYTICS | Tech detection, WHOIS | tech, whois |
| BUSINESS_DATA | Business listings | listings |
| CONTENT_ANALYSIS | Content quality, trends | content |
| AI_OPTIMIZATION | ChatGPT scraper, LLM mentions | ai-scrape, ai-mentions |

## API Credits

DataForSEO charges per API call. Prices and budget presets are in one place: [cost-tiers.md](skills/seo-dataforseo/references/cost-tiers.md).

New accounts include a free trial balance. See [DataForSEO pricing](https://dataforseo.com/pricing) for current rates.

## Integration with Claude SEO

When installed, other Claude SEO skills automatically detect DataForSEO availability and use live data:

- **`/seo audit`**: Uses real SERP, backlink, and on-page data
- **`/seo technical`**: Uses on-page analysis for real technical data
- **`/seo content`**: Uses keyword volume, difficulty, and intent data
- **`/seo geo`**: Uses ChatGPT scraper and LLM mentions for GEO signals
- **`/seo plan`**: Uses competitor and keyword data for strategy

## Troubleshooting

### MCP server not connecting

1. Check credentials: `cat ~/.claude.json | grep DATAFORSEO`
2. Test manually: `npx -y dataforseo-mcp-server@2.8.10` (the version the skills are written for). Run it in an empty folder, not inside a project you do not trust
3. Re-run installer: `./extensions/dataforseo/install.sh`

The skills are written for server 2.8.10, which the installer sets up; only the live features of `/seo maps` need 3.x. DataForSEO marks its 2.x servers as deprecated and offers [server 3.x](https://github.com/dataforseo/mcp-server-typescript) (3.1.6 when read on 2026-12-24) with four general tools, where every paid call goes through one tool named `api_request`. In a plugin install under Claude Code, the budget guard prices calls to both servers and asks when it knows no price; moving the skills to 3.x is planned after release 3.1.0, without a date.

### API errors

- **401 Unauthorized**: Check the username and the API password (not your account password) in ~/.claude.json
- **402 Payment Required**: Add credits at [app.dataforseo.com](https://app.dataforseo.com)
- **429 Rate Limited**: Wait and retry. The default limit is [10,000 requests per minute](https://dataforseo.com/update/api-rate-limit-10000-requests-per-minute) (checked 2026-12-22)

### Module not available

If a specific command fails, check that the module is in `ENABLED_MODULES` in your ~/.claude.json. All 9 modules should be listed.

## Uninstall

### Unix/macOS/Linux

```bash
./extensions/dataforseo/uninstall.sh
```

### Windows

```powershell
.\extensions\dataforseo\uninstall.ps1
```

This removes the skill, the agent, a field config left by an older version, and the MCP server entry in ~/.claude.json.

## Links

- [DataForSEO API Docs](https://docs.dataforseo.com/)
- [DataForSEO MCP Server](https://github.com/dataforseo/mcp-server-typescript)
- [Claude SEO](https://github.com/AgriciDaniel/claude-seo)
