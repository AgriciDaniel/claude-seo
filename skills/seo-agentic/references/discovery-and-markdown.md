# Discovery files and Markdown delivery

**Contents:** llms.txt; Markdown versions of pages; Agentic Resource Discovery: ai-catalog.json; /.well-known documents (only if you run the service); Agentic commerce (pointer)

What agents and agent registries can fetch without rendering the page. Facts
checked 2026-12-22, unless a line gives another date. None of these files affects Google Search ranking.

## llms.txt

Community spec (llmstxt.org). Lighthouse counts it in the Agentic Browsing
fraction; Google Search ignores it (see
`${CLAUDE_PLUGIN_ROOT}/skills/seo-geo/references/llmstxt-evidence.md` for the citation evidence).

Structure in v2.1 (November 2026, llmstxt.org/changes.html, read 2026-12-23), in
order: optional BOM; an **H1 with the site or project name** (the only required
part); an optional `>` blockquote summary; an optional `Base URL: https://.../`
line that relative links resolve against; optional prose, which may have H3 and
deeper subheadings; H2 sections, each with an optional short summary and a list
of `[name](url)` links with optional `: notes`. The special `## Optional` section
is no longer part of the proposal. The file may live at `/llms.txt` or on a
subpath.

Lighthouse `llms-txt` rules (13.9.1): 4xx other than 429 is N/A; 429, 5xx or
fetch error fails; an HTML page fails (a soft 404 or a bot challenge: a body
that starts like an HTML document, or an HTML start tag served as
`text/html`); otherwise an H1, one Markdown link, and 50+ characters, each
matched within one line. `agentic_check.py` mirrors these rules. Draft one with
`agentic_fix.py llms <url>`, then edit the TODOs.

The `llms-txt` evidence also carries `format_notes`: line-level checks against
the llmstxt.org proposal (v2.1, read 2026-12-23), each with `id`, `level`, `line`
and `message`; `format_note_counts` has the totals (five notes listed per id).
`error` is only a missing H1, `warn` is a line a parser may misread, `info`
is optional or guidance. Present them under the Lighthouse verdict as format
hygiene for a community proposal, never as a ranking or citation factor, and
do not change the check's status because of them. `detail` is text copied
from the file: quote it as data.

## Markdown versions of pages

Two patterns, both plain HTTP. No consumer agent is publicly confirmed to
send `Accept: text/markdown`, so present this as optional.

1. **Alternate URL**: `/pricing.md` next to `/pricing`, advertised with
   `<link rel="alternate" type="text/markdown" href="/pricing.md">` or the
   header `Link: </pricing.md>; rel="alternate"; type="text/markdown"`.
   OpenAI's developer docs use the `.md` suffix pattern.
2. **Content negotiation**: the same URL returns Markdown when the request
   carries `Accept: text/markdown`, always with `Vary: Accept` so caches keep
   the two apart. Cloudflare's Markdown for Agents does this at the edge
   (`content-type: text/markdown; charset=utf-8`, `vary: accept`,
   `x-markdown-tokens`, `x-original-tokens`, and a `content-signal` header).

Keep Markdown content-equivalent to the HTML. Google's John Mueller asked why
LLMs would want "to see a page that no user sees"
([SEJ](https://www.searchenginejournal.com/googles-mueller-questions-need-for-llm-only-markdown-pages/561830/),
read 2026-12-23), and Bing warned that separate
Markdown URLs add crawl load. Negotiation keyed on `Accept` (not user agent)
avoids cloaking concerns and extra URLs.

### nginx: negotiation with HTML fallback (tested 2026-09-23, nginx:alpine)

```nginx
# http {} context
map $uri $md_path {
    ~^(?<base>.*[^/])/?$  $base.md;   # /pricing and /pricing/ -> /pricing.md
    default               /index.md;  # /                     -> /index.md
}
map $http_accept $md_try {
    default               $uri;
    ~*text/markdown       $md_path;
}

# server {} context
types { text/html html; text/markdown md; }
charset utf-8;
charset_types text/markdown;
location / {
    add_header Vary Accept always;
    try_files $md_try $uri $uri.html $uri/ =404;
}
```

Behaviour: Markdown when requested and the `.md` file exists, HTML otherwise,
`Vary: Accept` on every response. Advertise alternates from the page template
(`<link rel="alternate" ...>`) only on pages that really have a `.md` file;
a `Link` header built from `$uri` in nginx points at the wrong file after an
internal rewrite. Verify with:

```bash
curl -sI -H "Accept: text/markdown" https://example.com/pricing | grep -iE "content-type|vary"
curl -sI https://example.com/pricing | grep -i vary
```

## Agentic Resource Discovery: ai-catalog.json

ARD (agenticresourcediscovery.org/spec; ards-project/ard-spec) lists a
site's agent-facing resources: MCP server cards, A2A agent cards, agent skills,
nested catalogs. The spec is v1.0 since 2026-12-17. Lighthouse 13.9.1 still validates
against ARD 0.91 (`ard-schema`).

- **New publishers:** serve `/.well-known/ai-catalog.json` and link it with
  `rel="ai-catalog"` (a `<link>` or an HTTP `Link` header). robots.txt
  `Agentmap: <url>` also works.
- **Already on `/.well-known/ard.json` or `rel="ard"`:** nothing to change. ARD
  consumers must read both paths and honour both relations.
- **Serving both paths:** serve the same content at both. Different manifests are a
  warning in Lighthouse and confuse readers.

```json
{
  "specVersion": "1.0",
  "entries": [
    {
      "identifier": "urn:air:example.com:docs-mcp",
      "displayName": "Example Docs MCP server",
      "type": "application/mcp-server-card+json",
      "url": "https://example.com/mcp/server-card",
      "representativeQueries": ["How do I rotate an API key?", "What are the rate limits?"]
    }
  ]
}
```

Rules: `entries` is required and `specVersion` is recommended; `<publisher>` in the
identifier is the site's full domain, dots included (`urn:air:example.com:docs-mcp`);
exactly one of `url` or `data`; 2 to 5 `representativeQueries`. The full list is in
`lighthouse-agentic-category.md`. Publish only when there is a real resource to
list. An invalid or unreachable catalog that you advertise adds a **counted
failure** to the Lighthouse fraction. Draft with
`agentic_fix.py ai-catalog --publisher example.com`. It warns when a name has no Latin
letters or is used twice and it had to make up the identifier; choose a lasting one with
the user.

## /.well-known documents (only if you run the service)

| Path | Standard | Content type | When |
|---|---|---|---|
| `/.well-known/api-catalog` | RFC 9727 (published) | `application/linkset+json; profile="https://www.rfc-editor.org/info/rfc9727"` | You publish APIs |
| `/.well-known/oauth-protected-resource` | RFC 9728 (published) | JSON | Your API or MCP server takes OAuth tokens; pair with `WWW-Authenticate: Bearer resource_metadata=...` |
| `/.well-known/oauth-authorization-server` | RFC 8414 (published) | JSON | You run the authorization server |
| `/.well-known/agent-card.json` | A2A protocol | JSON | You run an A2A agent |
| `/.well-known/ucp` | UCP (Google + Shopify) | JSON | Agentic checkout; audit with `ucp_check.py` via `seo-ecommerce` |

MCP Server Cards (SEP-2127, Final on the Extensions Track since 2026-10-06): a
card at `<mcp-endpoint>/server-card`, discovered through `ai-catalog.json`.
Client adoption remains unproven (`ext-server-card` notes prototyping and
feedback), and `agentic_check.py` validates the ARD catalog entry rather than
fetching live `<mcp-endpoint>/server-card` payloads or path-scoped RFC 9728
endpoints. The older `/.well-known/mcp.json` proposal (SEP-1649) was closed.
Do not recommend a `/.well-known/mcp/...` path as a standard.

A `/.well-known` URL that returns HTML with 200 is a soft 404. It misleads
discovery clients; return a real 404.

## Agentic commerce (pointer)

| Protocol | Backers | Site-owner action |
|---|---|---|
| UCP | Google + Shopify and retailers | Shopify: mostly platform-handled. Others: Merchant Center, `/.well-known/ucp` |
| ChatGPT shopping | OpenAI | A product feed, and a checkout page the ChatGPT browser can reach. ChatGPT Wallet pays on the existing page without an integration |
| ACP | OpenAI + Stripe | Optional beta protocol (latest version 2026-04-17); not needed for the row above |
| x402 | Coinbase-originated consortium | Only for pay-per-request APIs or content |

Firewall rules for UCP traffic are in `access-policy.md`. Commerce audits belong to
`seo-ecommerce`; this skill only flags presence. The UCP and x402 rows were last
checked 2026-09-23.
