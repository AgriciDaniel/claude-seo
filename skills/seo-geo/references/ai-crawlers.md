# AI crawlers and tokens (the one table)

**Contents:** Training and training controls; Search and citation; User-triggered fetches and agents; Shared training preference: `__usage_ai-training`; Cloudflare settings that also stop search; Sources

This is the only full list of AI user-agent tokens in the plugin. Other skills
link here. Every row was reopened at its source on **2026-12-22** unless the
row says otherwise. `AI_AGENTS` in `agentic_check.py` tests the same
tokens; change both together.

"robots.txt" says what the vendor documents. It is a statement, not a
measurement. A user agent string can be faked, so confirm a bot by its
published IP list or its Web Bot Auth signature before you call it real.

Google reads only the first 500 KiB of a robots.txt file and ignores the rest
([Google](https://developers.google.com/crawling/docs/robots-txt/robots-txt-spec),
read 2026-12-23).

## Training and training controls

| Token | Vendor | Purpose | robots.txt | Verify by |
|---|---|---|---|---|
| GPTBot | OpenAI | model training | honoured | openai.com/gptbot.json |
| ClaudeBot | Anthropic | model training | honoured (incl. Crawl-delay) | claude.com/crawling/bots.json |
| Google-Extended | Google | control token: training of the foundation models behind Google's generative AI products, and grounding in those products outside Search ([Google](https://developers.google.com/crawling/docs/google-extended), read 2026-12-23); no crawler of its own | honoured | n/a |
| Applebot-Extended | Apple | control token: Apple foundation model training; no crawler of its own | honoured | n/a |
| meta-externalagent | Meta | training and indexing for Meta AI | honoured | Meta's crawler page |
| Amazonbot | Amazon | improves Amazon products, may train models; page-level `noarchive` opts out of training | honoured (no Crawl-delay) | Amazon's IP list |
| MistralAI-Training | Mistral | model training | honoured | no IP list published (docs.mistral.ai/robots, read 2026-12-23) |
| CCBot | Common Crawl | open web corpus that many model builders use | honoured | index.commoncrawl.org/ccbot.json |
| Bytespider | ByteDance | reported as model training | **unverified**: the vendor page did not open on 2026-12-22 | none found |

Cohere states that it runs no web crawler. Its page names `Coherebot` only as
an example token, so do not report `cohere-ai` as a live crawler.

## Search and citation

| Token | Vendor | Purpose | robots.txt | Verify by |
|---|---|---|---|---|
| OAI-SearchBot | OpenAI | ChatGPT Search citability | honoured | openai.com/searchbot.json |
| Claude-SearchBot | Anthropic | Claude search-result citability | honoured | claude.com/crawling/bots.json |
| PerplexityBot | Perplexity | search index and links; not used for training | honoured | perplexity.ai/perplexitybot.json |
| Googlebot | Google | Search, including AI Overviews and AI Mode | honoured | Google's crawler IP list |
| Bingbot | Microsoft | Bing search and Copilot answers | honoured | Bing's IP list |
| Applebot | Apple | Siri, Spotlight and Safari suggestions; without its own group it follows Googlebot's; `nosnippet` also opts a page out of broad world knowledge answers | honoured | Apple's IP list |
| meta-webindexer | Meta | citations in Meta AI search | honoured | Meta's crawler page |
| Amzn-SearchBot | Amazon | search in Alexa and similar products; without its own group it follows the rules given to other search bots | honoured | Amazon's IP list |
| MistralAI-Index | Mistral | search index | honoured | Mistral's IP lists |
| DuckAssistBot | DuckDuckGo | sources for AI-assisted answers; not used for training, no effect on organic results | honoured, a change takes effect after 72 hours ([DuckDuckGo](https://duckduckgo.com/duckduckgo-help-pages/results/duckassistbot), read 2026-12-23) | duckduckgo.com/duckassistbot.json |

## User-triggered fetches and agents

| Token | Vendor | Purpose | robots.txt | Verify by |
|---|---|---|---|---|
| ChatGPT-User | OpenAI | user-initiated fetches and actions | "may not apply" | openai.com/chatgpt-user.json; Web Bot Auth for the cloud browser |
| Claude-User | Anthropic | user-initiated fetches | honoured | claude.com/crawling/bots.json |
| Claude-Agent | Anthropic | hosted browsers that act for a user | not documented | claude.com/.well-known/sail |
| Perplexity-User | Perplexity | user-initiated fetches | generally ignored | perplexity.ai/perplexity-user.json |
| Google-Agent | Google | user-triggered agent fetches | generally ignored | user-triggered-agents.json; experimental Web Bot Auth |
| Google-GeminiNotebook | Google | sources a user adds to a notebook (formerly Google-NotebookLM) | generally ignored | Google's user-triggered fetcher list |
| meta-externalfetcher | Meta | user-initiated fetches | may bypass | Meta's crawler page |
| Amzn-User | Amazon | user-initiated fetches | may not follow every directive | Amazon's IP list |
| MistralAI-User | Mistral | user-initiated fetches | honoured | Mistral's IP lists |

`OAI-AdsBot` (OpenAI) checks ad landing pages. `meta-externalads` (Meta) reads web
content to improve advertising and other business products (Meta's crawler page,
read in Russian on 2026-12-23).
`GoogleOther` and `Google-CloudVertexBot` are ordinary Google crawlers outside
Search: `GoogleOther` has no specific product, and `Google-CloudVertexBot`
crawls for site owners who build Vertex AI agents.

## Shared training preference: `__usage_ai-training`

A robots.txt group that states one training preference for all vendors:

```
User-agent: __usage_ai-training
Disallow: /
```

- It is a preference, not a crawl rule. Crawlers may still fetch the page for
  search. `Disallow` means "do not train", `Allow` means "you may train".
- A `User-agent: *` group must **not** be read as this preference. Without a
  group that names the token, the site has expressed no preference.
- A rule that names a vendor's bot wins over the shared signal for that bot, so
  keep the vendor tokens beside it.
- Who acts on it: Anthropic since 2026-10-30; Microsoft from 2027-02-01; Google
  intends early 2027; OpenAI "in the coming months" (announced 2026-10-30).
- Source status: individual draft, not a standard; it expires 2027-05-20.
- Never add it without asking the site owner which preference they want.
  `agentic_check.py` reports it as `ai-training-preference`, and
  `agentic_fix.py robots <url> --training-preference disallow|allow` drafts it.

## Cloudflare settings that also stop search

Checked 2026-12-22. For **Training**, "Block" and "Block on pages with ads" now
also stop Applebot, Bingbot and Googlebot, search included, because those bots
serve both uses. "Disallow AI Training" keeps search. It writes robots.txt rules
only when Bot Preference Sync is on too
([Cloudflare](https://developers.cloudflare.com/bots/additional-configurations/managed-robots-txt/),
read 2026-12-23). Ask which settings are on before you blame robots.txt for a
lost index.

## Sources

- OpenAI: https://platform.openai.com/docs/bots (now at
  developers.openai.com/api/docs/bots)
- Anthropic: https://support.anthropic.com/en/articles/8896518 (now on
  support.claude.com); Claude-Agent: support.claude.com/en/articles/18234133
- Google: https://developers.google.com/search/docs/crawling-indexing/overview-google-crawlers
  and the user-triggered fetchers page it links
- Apple: https://support.apple.com/en-us/119829
- Perplexity: https://docs.perplexity.ai/docs/resources/perplexity-crawlers
- Meta: https://developers.facebook.com/documentation/sharing/webmasters/web-crawlers
- Amazon: https://developer.amazon.com/docs/amazonbot/amazonbot
- Mistral: https://docs.mistral.ai/robots
- Cohere: https://docs.cohere.com/docs/cohere-web-crawlers
- Common Crawl: https://commoncrawl.org/ccbot
- Shared signal: https://datatracker.ietf.org/doc/draft-kelley-aipref-training-preference-signal/
- Microsoft: https://blogs.bing.com/search/ (post of 2026-10-30, "Your content,
  your choice"); page-level tags are in `google-and-bing-controls.md`
- Cloudflare: https://developers.cloudflare.com/bots/additional-configurations/managed-robots-txt/
