# Commands Reference

## Overview

All Claude SEO commands start with `/seo` followed by a subcommand.

## Page-fetching script

Use `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run fetch_page.py https://example.com --json` for structured
retrieval. Both the raw path (default, `--render never`) and the rendered path
(`--render auto` or `--render always`) emit JSON through the same
`render_page._json_summary` contract and share these keys: `url`,
`status_code`, `content`, `raw_content`, `is_spa`, `extracted_text`,
`publication_date`, `accessibility_tree`, `accessibility_error`,
`accessibility_partial`, `headers`, `redirect_chain`, `console_errors`,
`render_diagnostics`, `render_engine`, `render_ms`, `mode_used`, `error`,
`structured_data`, `truncation`, `too_large`, `ttfb_ms`, `response_time_ms`,
`fetch_duration_ms`, `content_bytes`, and `output_written`. The rendered path adds
`js_gap` and `sandbox`. The raw path fills renderer-only fields
(`is_spa`, `extracted_text`, `render_engine`, ...) with `None`/empty defaults.
Fetch errors still emit JSON and exit 1; successful fetches exit 0. HTTP status
codes are reported without changing this behavior.

Pass `--max-text N` to cap the `content`, `raw_content`, and `extracted_text`
fields at N characters each; `truncation.fields` reports the original and
returned character counts per field. `--max-text 0` (default) keeps full text.

Pass `--header 'Name: Value'` (`-H`, repeatable) to fetch a staging or beta site
behind an access header. The headers go only to the URL's origin (scheme, host
and port) and are dropped on any redirect hop to another origin; they stay
dropped if the chain later returns. They are sent on the raw HTTP path only:
with `--render auto` or `--render always` (and in `render_page.py` with any
mode but `--mode never`) the fetch is refused before any request, with the
reason in `error`, because the headless browser could send them only by
fetching outside its egress guard. `Host`, `Content-Length`,
`Transfer-Encoding`, the connection headers and `Proxy-Authorization` are
refused, as are names that are not HTTP tokens and values with CR, LF or other
control characters; a malformed `--header` exits 2. Error messages never echo
a header's value. An internationalised host matches its punycode (`xn--`)
form, so the headers reach the first request to `https://bücher.example/`.
Precedence: a `--header 'User-Agent: ...'` wins over `--user-agent` and
`--googlebot` on the URL's origin; like every custom header it is dropped on a
hop to another origin, which then gets the default User-Agent. Prefer an
access header to `Cookie`: the HTTP library drops a `Cookie` header on every
redirect hop, the same origin included, so a site that redirects `/` to `/en/`
would show its gate.

Combine `--json --output page.html` to save successful HTML while keeping JSON
on stdout. `output_written` indicates whether HTML was saved. On fetch errors,
the output file is left untouched. Without `--json`, existing text output is
unchanged.

`--output` of `fetch_page.py`, `render_page.py` (also `--json-ld-output`), `crawl_site.py`,
`keyword_discover.py`, `drift_report.py`, `product_matrix.py`, `content_humanize.py` and `agentic_fix.py` writes only a
data file, such as `.html` or `.json`, in the current folder or the temporary folder. Links, hidden
folders and names that other tools run or follow (`requirements.txt`, `package.json`, `CLAUDE.md`)
are refused. Folders that tools load from, such as `.claude`, `.git` and `.github`, are refused even when
you work inside them or when `TMPDIR` names them; a project copy below `.claude/worktrees` is fine. An existing file stays as it is unless you add `--overwrite`; an existing `index.html` is never replaced. The output
folder of `google_report.py`, `shopify_crawl.py` and `unlighthouse_run.py` follows the same places, and
`capture_screenshot.py` takes the current folder or a folder in your home directory, not the temporary folder. New files in such a folder replace files of an
earlier run that have the same name. To save somewhere else,
change to that folder first.

## Command List

### `/seo setup`

Explicitly create or refresh the isolated Python runtime and Playwright Chromium.
This is required once after a marketplace plugin install. Manual installers run
the same setup automatically. It never installs packages globally.

### `/seo doctor`

Check runtime, dependency, and Chromium readiness without changing the system.
Diagnostic output omits absolute paths and environment values.

### `/seo audit <url>`

Full website SEO audit with parallel analysis.

**Example:**
```
/seo audit https://example.com
```

**What it does:**
1. Runs Stage 0 fetch-once corpus sharing (`crawl_site.py` default 100 pages, ceiling 500; `keyword_discover.py`)
2. Detects business type
3. Delegates to up to 18 specialist subagents, at most 10 at the same time (11 always-on, including `seo-cluster`, `seo-agentic`, `seo-sxo`, and `seo-backlinks` + 7 conditional: `seo-google`, `seo-posthog`, `seo-dataforseo`, `seo-local`, `seo-maps`, `seo-ecommerce`, `seo-drift`). The Matomo extension adds a 19th, `seo-matomo`, when it is installed and configured
4. Generates SEO Health Score (0-100) and validates `audit-data.json`
5. Creates prioritized action plan, Ready-to-Paste Fix Kit, and optional PDF/Interactive HTML Workbench

**Output:**
- `FULL-AUDIT-REPORT.md`
- `ACTION-PLAN.md`
- `audit-data.json`
- `findings/` (per-specialist `.md` and `.json` findings)
- `fixes/` (Ready-to-Paste Fix Kit)
- `screenshots/` (if Playwright available)
- Interactive HTML Workbench / A4 PDF / XLSX (via `google_report.py`)

---

### `/seo page <url>`

Deep single-page analysis.

**Example:**
```
/seo page https://example.com/about
```

**What it analyzes:**
- On-page SEO (title, meta, headings, URLs)
- Content quality (word count, readability, E-E-A-T)
- Technical elements (canonical, robots, Open Graph)
- Schema markup
- Images (alt text, sizes, formats)
- Core Web Vitals potential issues

---

### `/seo technical <url>`

Technical SEO audit across 9 categories.

**Example:**
```
/seo technical https://example.com
```

**Categories:**
1. Crawlability
2. Indexability
3. Security
4. URL Structure
5. Mobile Optimization
6. Core Web Vitals (LCP, INP, CLS)
7. Structured Data
8. JavaScript Rendering
9. IndexNow Protocol

---

### `/seo content <url>`

E-E-A-T and content quality analysis.

**Example:**
```
/seo content https://example.com/blog/post
```

**What it evaluates:**
- Experience signals (first-hand knowledge)
- Expertise (author credentials)
- Authoritativeness (external recognition)
- Trustworthiness (transparency, security)
- AI citation readiness
- Content freshness

---

### `/seo content-brief <topic or url>`

Generate a detailed SEO content brief: target keywords, search intent, heading outline, internal link targets, and competitor angle.

**Example:**
```
/seo content-brief "best running shoes for flat feet"
```

**What it produces:**
- Primary and secondary target keywords
- Search intent and audience
- Section-by-section heading outline
- Internal link recommendations
- Competitor content angles to beat

---

### `/seo publish <article-file> [site-repo-dir]`

The last step for an article that already exists as a Markdown or MDX file. It runs the pre-publish SEO and MDX checks this plugin owns, places the file in your Git-backed site (Next.js, Astro, Hugo, Jekyll, Docusaurus) using your repo's own frontmatter fields, and commits it on a new `seo/<slug>` branch cut from the default branch. It does not write or rewrite articles: use [Claude Blog](https://github.com/AgriciDaniel/claude-blog) (`/blog write`, `/blog rewrite`) for that, or write the file yourself.

**Example:**
```
/seo publish drafts/flat-feet-running-shoes.md ~/sites/my-blog
/seo publish C:/Users/me/drafts/flat-feet-running-shoes.md C:/Users/me/sites/my-blog
```

**Paths:** the skill expands a leading `~` to your home directory and turns every path into an absolute one before it checks it, because the shell does not expand `~` inside quotes. Paths may contain letters, digits, spaces, `.`, `_`, `-` and `/` (ASCII only, so a folder such as `C:/Users/José` must be renamed); rename a file that uses other characters. On Windows, run Claude Code with Git Bash and write paths with forward slashes (`C:/Users/me/...`, not `C:\Users\me\...`).

**What it does:**
- Refuses to run on a working tree with uncommitted changes
- Checks the slug, YAML quoting, duplicate H1, MDX escaping, title and meta description length, links, `TODO` markers and missing images
- Reads the default branch from `origin`, checks its name, and checks for an existing post with the same slug there
- Writes the post and copies only image files that sit inside the article's folder or the site repo (no `..`, no symlinks out), each with its own name, stages exactly those files, and commits with a message file
- Never writes outside the site repo or over an existing file, ignored files included: target folders that are symlinks and targets that already exist are refused before anything is written
- Needs a remote named `origin`. Makes a plan with the remote, the commit and every file; pushes the branch and opens the Pull Request only after you approve that plan; never pushes to the default branch
- Leaves your repository on the new `seo/<slug>` branch and tells you how to switch back
- Creates a draft in a CMS only when you ask and have a CMS tool connected (off by default). It never sets a post live; you publish it in the CMS

---

### `/seo schema <url>`

Schema markup detection, validation, and generation.

**Example:**
```
/seo schema https://example.com
```

**What it does:**
- Detects existing schema (JSON-LD, Microdata, RDFa)
- Validates against Google's requirements
- Identifies missing opportunities
- Generates ready-to-use JSON-LD

---

### `/seo geo <url>`

AI Overviews / Generative Engine Optimization.

**Example:**
```
/seo geo https://example.com/blog/guide
```

**What it analyzes:**
- Citability score (quotable facts, statistics)
- Structural readability (headings, lists, tables)
- Entity clarity (definitions, context)
- Authority signals (credentials, sources)
- Structured data support

---

### `/seo agentic [audit|fix|lighthouse|refresh] <url>`

Agent readiness: how well AI agents that browse and act for people can read and use the site.

**Examples:**
```
/seo agentic https://example.com
/seo agentic lighthouse https://example.com
/seo agentic fix https://example.com
```

**What it analyzes:**
- Lighthouse Agentic Browsing result as Lighthouse computes it (X of N, N/A and informative audits excluded)
- Accessibility tree for agents (the 33 axe rules Lighthouse uses, plus the local Agent-UX heuristic)
- robots.txt groups per AI purpose (training, search, user-triggered) and Content-Signal
- llms.txt, Markdown delivery (`Accept: text/markdown`, `.md` alternates), ai-catalog.json, `/.well-known` files
- WebMCP tools and form annotations, labelled as a W3C Community Group draft

`fix` drafts robots.txt Content-Signal lines, llms.txt, ai-catalog.json and WebMCP scaffolds for review; nothing is deployed.

---

### `/seo images <url>`

Image optimization analysis. Subcommands: `serp <keyword>` (image SERP / visual-search analysis), `optimize <path>` (local file optimization + IPTC AI labeling).

**Examples:**
```
/seo images https://example.com
/seo images serp "running shoes"
/seo images optimize ./hero.webp
```

**What it checks:**
- Alt text presence and quality
- File sizes (flag >200KB)
- Formats (WebP/AVIF recommendations)
- Responsive images (srcset, sizes)
- Lazy loading
- CLS prevention (dimensions)

---

### `/seo sitemap <url>`

Analyze existing XML sitemap.

**Example:**
```
/seo sitemap https://example.com/sitemap.xml
```

**What it validates:**
- XML format
- URL count (<50k per file)
- URL status codes
- lastmod accuracy
- Deprecated tags (priority, changefreq)
- Coverage vs crawled pages

---

### `/seo sitemap generate`

Generate new sitemap with industry templates.

**Example:**
```
/seo sitemap generate
```

**Process:**
1. Select or auto-detect business type
2. Interactive structure planning
3. Apply quality gates (30/50 location page limits)
4. Generate valid XML
5. Create documentation

---

### `/seo plan <type>`

Strategic SEO planning.

**Types:** `saas`, `local`, `ecommerce`, `publisher`, `agency`

**Example:**
```
/seo plan saas
```

**What it creates:**
- Complete SEO strategy
- Competitive analysis
- Content calendar
- Implementation roadmap (4 phases)
- Site architecture design

---

### `/seo competitor-pages [url|generate]`

Competitor comparison page generation.

**Examples:**
```
/seo competitor-pages https://example.com/vs/competitor
/seo competitor-pages generate
```

**Capabilities:**
- Generate "X vs Y" comparison page layouts
- Create "Alternatives to X" page structures
- Build feature comparison matrices with scoring
- Recommend markup that Google allows for the page type (no Product or rating markup on pages that compare several products)
- Apply conversion-optimized CTA placement
- Enforce fairness guidelines (accurate data, source citations)

---

### `/seo hreflang [url]`

Hreflang and international SEO audit and generation. Subcommand: `audit <directory-or-url>` (audit hreflang across a local build directory or a live URL set).

**Examples:**
```
/seo hreflang https://example.com
/seo hreflang audit ./dist
```

**Capabilities:**
- Validate self-referencing hreflang tags
- Check return tag reciprocity (A→B requires B→A)
- Verify x-default tag presence
- Validate ISO 639-1 language and ISO 3166-1 region codes
- Check canonical URL alignment with hreflang
- Detect protocol mismatches (HTTP vs HTTPS)
- Generate correct hreflang link tags and sitemap XML

---

### `/seo programmatic [url|plan]`

Programmatic SEO analysis and planning for pages generated at scale.

**Examples:**
```
/seo programmatic https://example.com/tools/
/seo programmatic plan
```

**Capabilities:**
- Assess data source quality (CSV, JSON, API, database)
- Plan template engines with unique content per page
- Design URL pattern strategies (`/tools/[tool-name]`, `/[city]/[service]`)
- Automate internal linking (hub/spoke, related items, breadcrumbs)
- Enforce thin content safeguards (quality gates, word count thresholds)
- Prevent index bloat (noindex low-value, pagination, faceted nav)

---

### `/seo local <url>`

Local SEO analysis covering Google Business Profile, citations, reviews, and the map pack.

**Example:**
```
/seo local https://example.com
```

**What it analyzes:**
- Google Business Profile signals (categories, hours, photos, posts)
- NAP (Name, Address, Phone) consistency across the page and external citations
- Review velocity, response rate, and sentiment
- Local schema markup (LocalBusiness, Restaurant, Service-specific types)
- Industry-specific local factors (brick-and-mortar, SAB, hybrid)
- Map pack visibility signals

---

### `/seo maps [command] [args]`

Maps intelligence: geo-grid rank tracking, GBP profile audits, review intelligence, cross-platform NAP verification, competitor radius mapping. The geo-grid, live profile and reviews need DataForSEO server 3.x, which you install yourself; the extension here installs 2.8.10, which has only business listings.

**Examples:**
```
/seo maps "Joe's Coffee" "austin tx"
/seo maps grid "coffee shop" "austin tx"
/seo maps gbp "Joe's Coffee" "austin tx"
/seo maps reviews "Joe's Coffee" "austin tx"
/seo maps competitors "auto repair" "denver"
/seo maps nap "Joe's Coffee" "austin tx"
/seo maps schema "Joe's Coffee" "austin tx"
```

**Capabilities:**
- Rank tracking on a geographic grid (typically 49 points)
- GBP profile audit with completeness scoring
- Review analysis for Google, Tripadvisor and Trustpilot (needs DataForSEO, or reviews that you supply)
- Competitor discovery within a configurable radius

---

### `/seo backlinks <url>`

Backlink profile analysis with a 3-tier data cascade: free (Common Crawl + verification), free with signup (Bing Webmaster Tools), paid (DataForSEO).

**Examples:**
```
/seo backlinks https://example.com
/seo backlinks gap https://example.com https://competitor.com
/seo backlinks toxic https://example.com
/seo backlinks new https://example.com
/seo backlinks verify https://example.com --links known-links.txt
/seo backlinks setup
```

**What it analyzes:**
- Domain rank and authority distribution (DataForSEO)
- Referring domain count and growth
- Anchor text distribution (branded, exact, partial, naked URL)
- Toxic / spammy backlink detection
- Lost backlinks
- Competitor link gap

---

### `/seo cluster [command] <seed-keyword>`

SERP-based semantic topic clustering for content architecture planning. Built on the Pro Hub Challenge Semantic Cluster Engine. Subcommands: `plan <seed>` (full planning workflow; also `plan --from strategy` to import a `/seo plan` output), `execute` (create content via claude-blog or output briefs), `map` (regenerate the interactive visualization). Bare `/seo cluster <seed>` is shorthand for `plan`.

**Examples:**
```
/seo cluster plan "claude code skills"
/seo cluster plan --from strategy
/seo cluster execute
/seo cluster map
```

**What it produces:**
- Keyword expansion from the seed (30-50 variants)
- Pairwise SERP overlap comparison to detect semantic clusters
- Intent classification per cluster (informational, commercial, transactional, navigational)
- Hub-and-spoke content architecture proposal
- Internal link matrix between cluster pages
- Interactive `cluster-map.html` visualization

---

### `/seo sxo <url>`

Search Experience Optimization: SERP backwards analysis, page-type mismatch detection, persona scoring. Subcommands: `<url> <keyword>` (analyze for a specific keyword), `wireframe <url>` (IST/SOLL wireframe), `personas <url>` (persona-only scoring, skips SERP).

**Examples:**
```
/seo sxo https://example.com/blog/how-to-x
/seo sxo https://example.com/page "target keyword"
/seo sxo wireframe https://example.com/page
/seo sxo personas https://example.com/page
```

**What it produces:**
- Page-type taxonomy classification (article, landing, product, tool, listing)
- SERP intent vs page-type alignment check
- User stories derived from SERP signals
- Multi-persona scoring (researcher, buyer, expert, casual visitor)
- Wireframe-level recommendations for fixing mismatches

---

### `/seo drift baseline|compare|history <url>`

SEO drift monitoring. Captures baselines of SEO-critical page elements and compares against stored snapshots to detect regressions.

**Examples:**
```
/seo drift baseline https://example.com
/seo drift compare https://example.com
/seo drift history https://example.com
```

**What it tracks:** title, meta description, canonical, meta robots (noindex), H1 and H2, Open Graph, schema, response status, Core Web Vitals and performance score, and a hash of the content.

**17 comparison rules** classify changes by severity (CRITICAL, WARNING, INFO). SQLite-backed baselines.

---

### `/seo ecommerce <url>`

E-commerce SEO covering product schema, marketplace intelligence, and pricing gap analysis. Subcommands: `products <keyword>` (Google Shopping competitive analysis), `gaps <domain>` (organic-vs-Shopping visibility gap), `schema <url>` (product schema validation + enhancement), `matrix <files>` (product comparison table and optional ItemList JSON-LD for GEO, built only from a CSV/JSON spec list and page JSON-LD you supply; unknown values stay "Unknown").

**Examples:**
```
/seo ecommerce https://shop.example.com/product/x
/seo ecommerce products "running shoes"
/seo ecommerce gaps shop.example.com
/seo ecommerce schema https://shop.example.com/product/x
/seo ecommerce matrix specs.csv page-a.json
```

**What it analyzes:**
- Product schema (Product, Offer, AggregateRating, Review)
- Google Shopping visibility
- Amazon marketplace presence
- Pricing gap vs competitors
- Out-of-stock and availability signals
- Faceted navigation crawl traps

---

### `/seo flow [stage] [url|topic]`

FLOW framework integration: evidence-led prompts for the Find, Leverage, Optimize, Win, and Local stages of a content campaign.

**Examples:**
```
/seo flow find "topic"
/seo flow leverage https://example.com
/seo flow optimize https://example.com/page
/seo flow win https://example.com/page
/seo flow local https://example.com
/seo flow prompts
```

The prompts come from FLOW (CC BY 4.0): one stage prompt with a topic field, and three for the Win stage.

---

### `/seo google [command] [url]`

Google SEO APIs. Tiered credential system covering PageSpeed Insights, CrUX, CrUX History, Search Console, URL Inspection, Indexing API, GA4, and Keyword Planner.

**Setup & reporting:**
```
/seo google setup                      # Configure/check credentials
/seo google quotas                     # Show per-API quota usage
/seo google report full                # Generate full PDF/HTML report
/seo google report cwv-audit           # CWV-focused report
/seo google report gsc-performance     # Search performance report
/seo google report indexation          # Indexation status report
```

**PageSpeed / CrUX (Tier 0):**
```
/seo google pagespeed <url>            # PageSpeed Insights (lab) + CWV
/seo google crux <url>                 # CrUX field data
/seo google crux-history <url>         # Weekly CrUX history (25 weeks, up to 40 with --weeks)
```

**Search Console / Indexing (Tier 1):**
```
/seo google gsc <property>             # Search Analytics (clicks/impressions/CTR/position)
/seo google inspect <url>              # URL Inspection (indexation status)
/seo google inspect-batch <file>       # Batch URL inspection
/seo google sitemaps <property>        # List submitted sitemaps + status
/seo google index <url>                # Indexing API notify
/seo google index-batch <file>         # Batch indexing notify
```
Use Indexing API commands only for pages with JobPosting or BroadcastEvent embedded in VideoObject. Route ordinary URLs to URL Inspection or sitemaps; `URL_UPDATED` does not guarantee indexing.

**GA4 (Tier 2):**
```
/seo google ga4 [property-id]          # Organic traffic report
/seo google ga4-pages [property-id]    # Top organic landing pages
```

**NLP / Keywords / YouTube:**
```
/seo google nlp <url-or-text>          # NLP content analysis
/seo google entities <url-or-text>     # Entity extraction
/seo google entity <query>             # Entity lookup (reference only, no script)
/seo google keywords <seed>            # Keyword Planner ideas
/seo google volume <keywords>          # Keyword search volume
/seo google youtube <query>            # YouTube search
/seo google youtube-video <video_id>   # YouTube video analysis
/seo google safety <url>               # Web Risk URL check (reference only, no script)
```

**Tiers:**
- Tier 0 (API key only): PSI, CrUX, CrUX History, YouTube, NLP, entities, entity, safety (NLP, entities and safety also need billing enabled)
- Tier 1 (+ OAuth or Service Account): GSC, URL Inspection, Indexing API. A gcloud sign-in covers Search Console only
  (an OAuth sign-in is read-only by default; add `--indexing` to `google_auth.py --auth` for the Indexing API)
- Tier 2 (+ GA4 property config): GA4 organic traffic
- Keyword Planner, separate from the tiers: `ads_customer_id`, `google_auth.py --auth --ads --creds <client file>`, and Basic access to the Google Ads API for your Cloud project

PDF and HTML reports generated via WeasyPrint and matplotlib.

---

### `/seo image-gen [use-case] <description>`

AI image generation for SEO assets (extension). The bundled scripts call the Google Gemini API.

**Prerequisites:** a Google AI API key with billing enabled (`./extensions/banana/install.sh` stores it). There is no free tier for image models.

**Use Cases:**
```
/seo image-gen og <description>          # OG/social preview image (16:9, 1K)
/seo image-gen hero <description>        # Blog hero image (16:9, 2K)
/seo image-gen product <description>     # Product photography (4:3, 2K)
/seo image-gen infographic <description> # Infographic visual (2:3, 4K)
/seo image-gen custom <description>      # Custom with full Creative Director pipeline
/seo image-gen batch <description> [N]   # Generate N variations (default: 3)
```

**What it does:**
1. Maps SEO use case to optimized domain mode, aspect ratio, and resolution
2. Constructs 6-component Reasoning Brief (Creative Director pipeline)
3. Shows a plan with the usual price and the highest cost, and waits for your approval
4. Generates the image via the Gemini API
5. Provides SEO checklist (alt text, file naming, WebP, AI label, schema markup)

---

### `/seo firecrawl [command] <url>`

Full-site crawling and URL discovery via Firecrawl MCP (extension).

**Prerequisites:** Firecrawl extension installed (`./extensions/firecrawl/install.sh`)

**Examples:**
```
/seo firecrawl crawl https://example.com
/seo firecrawl map https://example.com
/seo firecrawl scrape https://example.com/page
/seo firecrawl search "query" https://example.com
```

**What it does:**
- `crawl` walks the site discovering URLs and capturing content
- `map` returns the full URL inventory for a domain
- `scrape` extracts a single page in a model-friendly format
- `search` searches the web for a query, limited to one site

---

### `/seo dataforseo [command]`

Live SEO data via DataForSEO MCP server (extension). 23 data commands across 9 API modules, plus cost-tracking commands.

**Prerequisites:** DataForSEO extension installed (`./extensions/dataforseo/install.sh`)

**SERP Analysis:**
```
/seo dataforseo serp <keyword>              # Google organic results (also Bing/Yahoo)
/seo dataforseo serp-images <keyword>       # Image elements in the organic SERP (no Images tool on the pinned server)
/seo dataforseo serp-youtube <keyword>      # YouTube search results
/seo dataforseo youtube <video_id>          # YouTube video deep analysis
```

**Keyword Research:**
```
/seo dataforseo keywords <seed>             # Keyword ideas and suggestions
/seo dataforseo volume <keywords>           # Search volume metrics
/seo dataforseo difficulty <keywords>       # Keyword difficulty scores
/seo dataforseo intent <keywords>           # Search intent classification
/seo dataforseo trends <keyword>            # Google Trends data
```

**Domain & Competitors:**
```
/seo dataforseo backlinks <domain>          # Full backlink profile
/seo dataforseo competitors <domain>        # Competitor analysis
/seo dataforseo ranked <domain>             # Ranked keywords
/seo dataforseo intersection <domains>      # Keyword/backlink overlap
/seo dataforseo traffic <domains>           # Traffic estimation
/seo dataforseo subdomains <domain>         # Subdomains with ranking data
/seo dataforseo top-searches <domain>       # Popular queries that contain the brand name
```

**Technical / On-Page:**
```
/seo dataforseo onpage <url>                # On-page analysis (Lighthouse)
/seo dataforseo tech <domain>               # Technology detection
/seo dataforseo whois <domain>              # WHOIS data
```

**Content & Business Data:**
```
/seo dataforseo content <keyword>           # Content analysis and trends
/seo dataforseo listings <keyword>          # Business listings search
```

**AI Visibility / GEO:**
```
/seo dataforseo ai-scrape <query>           # ChatGPT web scraper for GEO
/seo dataforseo ai-mentions <keyword>       # LLM mention tracking
```

**Cost Tracking:**
```
/seo dataforseo costs today                            # Today's DataForSEO spend
/seo dataforseo costs summary                          # Spend summary across periods
/seo dataforseo costs config --mode threshold --threshold 0.50   # Set cost-control mode/threshold
```

---

### `/seo bing [command]`

Bing Webmaster Tools + IndexNow (extension). The `seo-bing` skill ships with the plugin. **Prerequisites:** keys stored once with `./extensions/bing-webmaster/install.sh` (or `install.ps1`).
```
/seo bing links <url>                 # Inbound links from Bing Webmaster
/seo bing compare <urlA> <urlB>       # Compare two URLs' Bing link profiles
/seo bing submit <url> --host <host>                # IndexNow single-URL submit (requires key)
/seo bing submit-batch <file> --host <host>         # IndexNow batch submit (requires key)
/seo bing verify-indexnow --host <host>             # Verify the IndexNow key is published
```

---

### `/seo matomo [command] [site-id]`

Matomo Reporting API (extension). **Prerequisites:** a script install of Claude SEO (not the plugin) with the Matomo extension installed (`./extensions/matomo/install.sh`), which writes the instance URL, API token, and optional default site ID to `~/.config/claude-seo/matomo.json` (0600), or to `matomo.json` in `CLAUDE_SEO_PROFILE_DIR` when it is set. `MATOMO_URL`, `MATOMO_API_TOKEN`, and `MATOMO_SITE_ID` in the environment override the file. Works against self-hosted Matomo or Matomo Cloud; an instance on a private address must be named in `CLAUDE_SEO_LOCAL_TARGETS`.

Use as a GA4 alternative or supplement when you want full data ownership, no Google dependency, or privacy-first analytics.
```
/seo matomo check                  # Probe credentials and confirm Matomo version
/seo matomo organic [site-id]      # Organic traffic trend (28d) + top landing pages
/seo matomo top-pages              # Top organic landing pages only
/seo matomo device                 # Visits by device type
/seo matomo country                # Visits by country
/seo matomo referrers              # Channel + search-engine breakdown
/seo matomo keywords               # Organic search keywords (often "(not provided)")
```

All commands accept `--days` (default 28), `--limit` (default 50),
`--site-id`, and `--json`. The audit orchestrator spawns the
`seo-matomo` agent automatically when credentials are present.

---

### `/seo posthog [command]`

PostHog analytics via the PostHog MCP server (extension). The `seo-posthog` skill and agent ship with the plugin. **Prerequisites:** the PostHog MCP server registered (`./extensions/posthog/install.sh` or `install.ps1` offers to do it), connected and authenticated (`/mcp`). No credentials are stored by claude-seo. Queries run as HogQL through the MCP `exec` tool (`call execute-sql`).

Use as a GA4 alternative or supplement when the site already sends `$pageview` events to PostHog. PostHog has no keyword data; use `/seo google` for Search Console.
```
/seo posthog check                 # Confirm the MCP is connected and $pageview events exist
/seo posthog organic               # Organic search visits per day (28d)
/seo posthog top-pages             # Top organic landing pages
/seo posthog device                # Organic traffic by device type
/seo posthog country               # Organic traffic by country
/seo posthog referrers             # Referrer / channel breakdown
```

Options: days (default 28) and limit (default 50). The audit orchestrator
spawns the `seo-posthog` agent automatically when the MCP is connected.

---

### `/seo unlighthouse <url>`

Multi-page Lighthouse audit via Unlighthouse (extension, MIT, no API quota). **Prerequisites:** a script install of Claude SEO (not the plugin), Node.js 22+ and the unlighthouse npm package (`./extensions/unlighthouse/install.sh`).
```
/seo unlighthouse https://example.com
/seo unlighthouse https://example.com --device desktop
/seo unlighthouse https://example.com --max-routes 50 --output-dir ./reports
```

---

### `/seo shopify [crawl|check] <url>`

Uncapped, sitemap-complete crawl of a Shopify store you administer, signed with the store's Crawler Access signature from a project-local `.shopify-env`, then the `seo-audit` pipeline on the crawl artifacts (extension, no API keys). The `seo-shopify` skill ships with the plugin. Without a valid signature for the host, `seo-audit` runs unchanged. **Prerequisites:** a signature from the Shopify admin (Online Store > Preferences > Crawler access) in `.shopify-env` (`./extensions/shopify/install.sh` or `install.ps1` can create the file from the template; see `extensions/shopify/docs/SHOPIFY-SETUP.md`).
```
/seo shopify https://shop.example              # precheck, signed crawl, full audit
/seo shopify crawl https://shop.example        # crawl only, artifacts in ./crawl
/seo shopify check https://shop.example        # is there a valid signature for this host?
```

---

## Quick Reference

| Command | Use Case |
|---------|----------|
| `/seo setup` | Prepare the Python runtime and the browser, once after the install |
| `/seo doctor` | Check the runtime, the browser and the tools |
| `/seo audit <url>` | Full website audit with parallel subagents |
| `/seo shopify <url>` | Uncapped signed crawl of a Shopify store you administer, then the audit (extension) |
| `/seo page <url>` | Single page analysis |
| `/seo technical <url>` | Technical SEO across 9 categories |
| `/seo content <url>` | E-E-A-T and content quality |
| `/seo content-brief <topic>` | Detailed content brief: keywords, outline, internal links |
| `/seo publish <file> [repo]` | Pre-publish checks on an existing article, then a Git branch and PR (after you approve the plan) |
| `/seo schema <url>` | Schema markup detection, validation, generation |
| `/seo sitemap <url>` | Sitemap validation |
| `/seo sitemap generate` | Create new sitemap with industry templates |
| `/seo images <url>` | Image optimization |
| `/seo geo <url>` | AI search optimization (GEO) |
| `/seo agentic <url>` | Agent readiness (Lighthouse Agentic Browsing, AI agent access, WebMCP) |
| `/seo local <url>` | Local SEO (GBP, citations, reviews) |
| `/seo maps [command]` | Maps intelligence (geo-grid, GBP audit, competitors) |
| `/seo backlinks <url>` | Backlink profile analysis |
| `/seo cluster <seed>` | SERP-based semantic clustering |
| `/seo sxo <url>` | Search Experience Optimization |
| `/seo drift baseline\|compare\|history <url>` | SEO drift monitoring |
| `/seo ecommerce <url>` | E-commerce SEO |
| `/seo hreflang [url]` | Hreflang and international SEO |
| `/seo plan <type>` | Strategic planning by industry |
| `/seo programmatic [url\|plan]` | Programmatic SEO analysis |
| `/seo competitor-pages [url\|generate]` | Competitor comparison pages |
| `/seo flow [stage] [url\|topic]` | FLOW framework prompts |
| `/seo google [command] [url]` | Google SEO APIs (GSC, PSI, CrUX, GA4) |
| `/seo dataforseo [command]` | Live SEO data (extension) |
| `/seo image-gen [use-case] <desc>` | AI image generation (extension) |
| `/seo firecrawl [command] <url>` | Full-site crawling (extension) |
| `/seo bing [command] <url>` | Bing Webmaster Tools + IndexNow URL submission (extension) |
| `/seo matomo [command] [args]` | Matomo Reporting API: GA4 alternative or complement (extension) |
| `/seo posthog [command]` | PostHog via MCP: GA4 alternative or complement (extension) |
| `/seo unlighthouse <url>` | Multi-page Lighthouse runner, runs locally (extension) |
