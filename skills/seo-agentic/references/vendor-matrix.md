# Agent vendor matrix (dated, source-graded)

Fast-moving facts live here and nowhere else in this skill. Crawler tokens and
robots.txt behaviour have their own home:
`${CLAUDE_PLUGIN_ROOT}/skills/seo-geo/references/ai-crawlers.md`. Grades: **P** =
primary (vendor docs, spec, source code), **S** = secondary only. Last full
check: **2026-12-22**. A row whose source was not opened that day says so and
keeps its older date. Refresh before quoting any row older than 60 days (see
"Refresh procedure").

## Lighthouse version (the one home for this fact)

| Item | Value | Grade |
|---|---|---|
| Current release | **13.9.1** (npm, 2026-12-19); needs Node 22.19 or newer | P |
| Pinned by `lighthouse_agentic.py --local` and mirrored by `agentic_check.py` | 13.9.1, source read 2026-12-22 | P |
| Version PageSpeed Insights serves | not checked on 2026-12-22 (13.6.0 was reported in November 2026, issue #550). Read `lighthouse_version` in the result | S |

## What each agent reads and whether it calls WebMCP

| Vendor / product | Reads | WebMCP | Identity | Grade |
|---|---|---|---|---|
| OpenAI: ChatGPT desktop built-in browser ("site tools") | ARIA / accessibility tree (publisher FAQ) | **Yes**: JavaScript tools and form attributes, in the top page and in iframes; workspace browser policy applies | ChatGPT-User | P |
| OpenAI: cloud browser | as above | not documented | Web Bot Auth, `Signature-Agent: "https://chatgpt.com"` | P |
| Opera: One, GX, Air, Neon (built-in AI) | not documented | **Yes** since 2026-12-10 | not documented | P |
| Brave: Leo | not documented | **Announced**: Brave 1.102, expected 2027-01-05. Not in the release channel before that | not documented | P |
| Google: Gemini in Chrome | content of the current tab | no public statement that it calls page tools; Google co-edits the spec | Google-Agent; some requests signed as `https://agent.bot.goog` | P |
| Microsoft: Edge, Copilot Mode | not documented | Edge has an origin trial (token expires 2027-05-25); no statement that Copilot calls tools | not researched | P (Edge) |
| Anthropic: Claude in Chrome | page text, DOM state, console, network, screenshots | not documented | user's own browser; hosted browsers use Claude-Agent | P |
| Perplexity: Comet | accessibility tree and screenshots | no public signal | see `ai-crawlers.md` | S, **not reopened** (help page refused access); last checked 2026-09-23 |
| Meta: Ray-Ban Display | not documented | listed as "coming soon" by the WebMCP group | not documented | P |
| Dia, Sigma, Fellou | not documented | no public signal | not verified | S, **not reopened**; last checked 2026-09-23 |
| Apple: Safari / WebKit | n/a | position **oppose** (standards-positions #670) | n/a | P |
| Mozilla: Firefox | n/a | position **positive** since 2026-12-16 (standards-positions #1412); not shipped | n/a | P |

Two gaps to state plainly in reports: no primary source shows any consumer
agent sending `Accept: text/markdown`, and robots.txt behaviour for Dia,
Opera and Comet agent actions is unverified.

## Product status notes

| Item | Status | Grade |
|---|---|---|
| ChatGPT Atlas browser | retired (OpenAI help page "ChatGPT Atlas retirement") | P |
| Paying in ChatGPT | ChatGPT Wallet pays on the merchant's existing checkout page; no integration needed. ACP is an optional beta, latest version 2026-04-17 | P |
| Project Mariner | its page now redirects to the Google DeepMind home page; end date from press only | S |
| Chrome WebMCP origin trial | M149 to M162; an extension to M166 was requested 2026-12-11 (approval not checked). Chrome plans to ship the new API before 166 | P |
| `navigator.modelContext` | removed in Chrome 152. `document.modelContext` works and is planned for removal after 161 | P (Lighthouse 13.9.1 source) |
| Web Bot Auth | `draft-ietf-webbotauth-httpsig-protocol-01` (2026-10-29) | P |
| Shared training preference `__usage_ai-training` | individual draft, expires 2027-05-20; details in `ai-crawlers.md` | P |
| Content-Signal | Cloudflare policy; the IETF individual draft expired 2026-04-04. Not among the fields Google's robots.txt spec supports | P |
| MCP Server Card | SEP-2127 is **Final** (2026-10-06, Extensions Track), though client adoption remains unproven (`ext-server-card` notes prototyping and feedback) and `agentic_check.py` validates the ARD catalog entry rather than fetching live `<mcp-endpoint>/server-card` payloads or path-scoped RFC 9728 endpoints | P |
| ARD | spec v1.0 of 2026-12-17 ([spec](https://agenticresourcediscovery.org/spec/), read 2026-12-23); Lighthouse 13.9.1 still checks 0.91; new publishers should use the `ai-catalog` names | P |

## Evidence of impact (flag vendor numbers)

- Cloudflare's token-reduction figures for Markdown are vendor-sourced.
- "Token efficiency" percentages for WebMCP come from marketing posts with no
  traceable benchmark. Do not cite them.
- Agent benchmarks such as WebArena measure models, not site quality.
- No controlled public study links accessibility-tree quality or WebMCP to
  agent task success. Treat such claims as hypotheses.

## Contested or unverified (do not quote without rechecking)

- Quotes from the WebKit position beyond its label.
- Perplexity Web Bot Auth signing (secondary only).
- Whether Content-Signal is scoped per robots.txt group (no normative text).
- Whether the Chrome trial extension to M166 was approved.
- Bytespider: no ByteDance page could be opened.

## Refresh procedure

1. PSI: run `lighthouse_agentic.py https://claude-seo.md/ --json`. If
   `lighthouse_version` changed, diff the category `auditRefs` against
   `references/lighthouse-agentic-category.md`.
2. Lighthouse source: `npm view lighthouse version`, then read
   `core/config/default-config.js` and `core/audits/agentic/` for the new tag.
3. WebMCP: the spec's last commit (webmachinelearning/webmcp), chromestatus
   feature 5117755740913664, learn.chatgpt.com/docs/webmcp, the group's
   implementation-status.md, Brave's release schedule (Leo, 2027-01-05),
   standards-positions of Mozilla (#1412) and WebKit (#670).
4. Bots: the source list in `${CLAUDE_PLUGIN_ROOT}/skills/seo-geo/references/ai-crawlers.md`, together with
   `AI_AGENTS` in `agentic_check.py`.
5. Drafts: datatracker.ietf.org for webbotauth and aipref.
6. Update the dates here and the `CHECKED_ON` constant in
   `agentic_check.py` in the same change. A row whose source did not open keeps
   its old date and says so.
