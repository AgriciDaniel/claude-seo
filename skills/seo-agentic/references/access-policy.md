# Agent access policy: robots.txt, Content-Signal, WAF, Web Bot Auth

**Contents:** User-agent tokens; RFC 9309 group selection (the most common mistake); Content-Signal; Shared training preference; Illustrative robots.txt (welcomes agents and search, not training); WAF and bot management; Web Bot Auth; Reporting rules

Facts checked 2026-12-22 against vendor documentation unless marked
secondary. robots.txt is a **preference signal, not access control**: several
user-triggered agents do not treat it as binding, and TollBit's State of the
Bots reports (secondary) found a meaningful share of AI fetchers reaching
disallowed URLs. Protect private paths with authentication.

## User-agent tokens

Tokens, purpose, robots.txt behaviour and how to verify each bot are in one table:
`${CLAUDE_PLUGIN_ROOT}/skills/seo-geo/references/ai-crawlers.md`. Check the bot that
governs the claim you are making.

Do not IP-block Anthropic's crawlers: a blocked crawler cannot read robots.txt.
Anthropic's hosted browsers use `Claude-Agent`. Its article tells sites to match
that token and gives IP ranges at `claude.com/.well-known/sail`; it does not say
how the agent treats robots.txt.

## RFC 9309 group selection (the most common mistake)

A crawler obeys **only** the most specific group that names its token. If
any group names it, the `*` group is ignored entirely for that crawler. So a
line placed in `User-agent: *` does not reach `GPTBot` when a
`User-agent: GPTBot` group exists.

This matters for `Content-Signal`. Cloudflare's managed content puts it in
the `*` group, and no normative text says it escapes group selection. When a
site has named groups, repeat the line inside each one.
`agentic_fix.py robots` does exactly that, and never touches Allow/Disallow.

Tokens match case-insensitively and are compared whole (RFC 9309 section
2.2.1): `GPTBot` does not select a `GPTBot-Image` group. `GPTBot/1.1` or
`ClaudeBot*` is outside the RFC's token grammar (letters, `_`, `-`). Google
documents that it ignores the extra text, and `agentic_check.py` does the
same and lists such lines as `nonstandard_user_agent_lines`. Recommend the
bare token, because other crawlers may be stricter (read 2026-11-10).

A 5xx on robots.txt tells compliant crawlers to treat the site as fully
disallowed. A 4xx means "no restrictions", except 429: RFC 9309 does not
single it out, but Google treats it as a server error, not as a missing file.
`agentic_check.py` then reports `robots-reachable` as inconclusive.

## Content-Signal

Syntax: `Content-Signal: search=yes, ai-input=yes, ai-train=no`.

| Key | Meaning |
|---|---|
| `search` | Building a search index and showing links/snippets (excludes AI summaries) |
| `ai-input` | Using content as input to an AI answer (RAG, grounding) |
| `ai-train` | Training or fine-tuning models |
| `use` | Experimental Cloudflare field (`immediate`, `reference`, `full`); Cloudflare's managed default includes `use=reference` (docs give no date) |

Status: Cloudflare's CC0 Content Signals Policy (launched 2025-09-24). The
IETF individual draft `draft-romm-aipref-contentsignals` expired 2026-04-04;
the IETF AIPREF working group vocabulary (`draft-ietf-aipref-vocab`) has not
reached consensus (draft -09, 2026-12-14). Google's robots.txt spec lists the
fields it supports and says others are not; this is not one of them. Present it
as a stated preference with no confirmed effect.

## Shared training preference

`User-agent: __usage_ai-training` is a separate signal with named vendor support.
Rules, vendors and dates are in `ai-crawlers.md`. Three points for a draft:

- A `*` group does not state it, and it does not stop crawling.
- A rule that names a bot wins, so keep the vendor tokens beside it.
- Ask the site owner first, then use
  `agentic_fix.py robots <url> --training-preference disallow` (or `allow`).

## Illustrative robots.txt (welcomes agents and search, not training)

```
User-agent: *
Content-Signal: search=yes, ai-input=yes, ai-train=no
Allow: /

User-agent: OAI-SearchBot
User-agent: ChatGPT-User
User-agent: Claude-SearchBot
User-agent: Claude-User
User-agent: PerplexityBot
User-agent: Perplexity-User
Content-Signal: search=yes, ai-input=yes, ai-train=no
Allow: /

User-agent: GPTBot
User-agent: ClaudeBot
User-agent: Google-Extended
Content-Signal: search=yes, ai-input=yes, ai-train=no
Disallow: /

# Only after the owner chose this preference:
User-agent: __usage_ai-training
Disallow: /

Sitemap: https://example.com/sitemap.xml
```

Blocking a training crawler is a business decision. Never recommend it by
default, and never present it as affecting Google Search. Google-Agent needs no
line because it generally ignores robots.txt; put `/checkout/` and
`/account/` behind authentication.

## WAF and bot management

- Allowlist **verified** bots and signed agents, not user-agent strings.
  Cloudflare, AWS WAF, Akamai, HUMAN and Vercel verify Web Bot Auth or
  published IP ranges; Perplexity documents WAF recipes.
- Keep CAPTCHAs and challenge pages off content and informational pages.
- **Cloudflare "Training" setting** (since 2026-09-15): "Block" and "Block on
  pages with ads" also stop Applebot, Bingbot and Googlebot, search included.
  Treat either as a search visibility risk and ask the owner to check it.
  "Disallow AI Training" keeps search. The old managed robots.txt is being
  replaced by Bot Preference Sync: Cloudflare writes its rules into robots.txt
  only when Bot Preference Sync is on too.
- A WAF that challenges an unverified request carrying `GPTBot` is behaving
  correctly. `agentic_check.py --ua-matrix` shows how unverified traffic is
  treated; confirm real-agent behaviour in WAF logs.

### Google shopping agents (UCP)

Stores that run UCP need these requests to pass (Google, read 2026-12-22):
`Google-Shopping-Merchant-Integration`, `Google/UCP*` and `Google-UCP-Prober`, plus
`Google-AccountLinking-Fetcher` and `OpenAuth` for account linking.

- Do not trust the user agent alone. Verify with mTLS, HTTP Message Signatures
  (RFC 9421) or credentials. Google's crawler IP lists do not cover this traffic.
- No geo-block, no per-IP rate limit and no JavaScript challenge on these paths.
- Google does not retry a 403 or 429 on checkout or account linking calls.
- Source: https://developers.google.com/merchant/ucp/guides/overview/network-and-waf

## Web Bot Auth

How agents prove identity: HTTP Message Signatures (RFC 9421), Ed25519 keys,
a key directory at `/.well-known/http-message-signatures-directory`
(`application/http-message-signatures-directory+json`), and `tag="web-bot-auth"`.

- Current draft: `draft-ietf-webbotauth-httpsig-protocol-01` (2026-10-29).
- `Signature-Agent` has two forms in use, and a verifier should accept both. The
  draft uses a **dictionary keyed by signature label**; Google sends
  `Signature-Agent: g="https://agent.bot.goog"`. The older bare string is still
  what OpenAI documents for its cloud browser: exactly `"https://chatgpt.com"`,
  quotation marks included (developers.openai.com/commerce/agent-access).
- OpenAI says Akamai, Cloudflare, HUMAN and Vercel verify its browser already.
  Google signs only some requests, so an unsigned one is not proof of a fake.
- Perplexity signing is claimed only by secondary sources.

Site owners do not publish a key directory unless they operate an agent. They
verify signatures at the edge.

## Reporting rules

- Report training, search and user-fetch access on separate lines.
- Label Content-Signal, `__usage_ai-training` and Web Bot Auth as draft or policy, with the check
  date.
- Never promise ranking, citation or traffic effects from any robots change.
