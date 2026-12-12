# Lighthouse Agentic Browsing category (source-verified, Lighthouse 13.8.0)

Verified 2026-12-12 against the Lighthouse 13.8.0 npm package (13.7.0 and
13.8.0 changed `llms-txt`, the ARD gatherer and the ARD semantic checks)
(`core/config/default-config.js`, `core/audits/agentic/*`,
`core/audits/webmcp-*`, `core/gather/gatherers/agentic/*`,
`report/renderer/report-utils.js`). The category is
labelled "still under development and subject to change", so re-read the
source when the Lighthouse version moves.

## Where it runs

| Path | Notes |
|---|---|
| PSI API v5 | `category=AGENTIC_BROWSING` (enum in the v5 discovery doc; `agentic-browsing` also works). PSI reported Lighthouse 13.6.0 on HeadlessChrome 157 on 2026-11-22 and 2026-11-28 (issue #550); which version PSI serves after 13.7.0 and 13.8.0 is not verified (keyless request hit the quota on 2026-12-12). Read `lighthouseVersion` in the result. |
| Lighthouse CLI | `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run lighthouse_agentic.py <url> --local` (pins `lighthouse@13.8.0` and routes Chromium through `url_safety.py` and `browser_proxy.py`; Node 22.19+). |
| DevTools | Lighthouse panel, Chrome 150+. WebMCP audits need a browser with WebMCP enabled (origin trial or flag). |

CrUX never provides these audits: they are lab-only.

## Category definition

Category id `agentic-browsing`, `categoryScoreDisplayMode: "fraction"`,
supported modes navigation and snapshot. Seven audit refs, all weight 1:

| Audit id | Group | Scoring |
|---|---|---|
| `agent-accessibility-tree` | agent-accessibility | Binary. Passes only if none of 33 axe rules fail (below). |
| `webmcp-form-coverage` | webmcp | Informative while any form lacks both `toolname` and `tooldescription`; **binary pass** once every form has one; N/A with no forms or no WebMCP support. Never fails. |
| `webmcp-registered-tools` | webmcp | Always informative; N/A without WebMCP support. Lists imperative and declarative tools. |
| `webmcp-schema-validity` | webmcp | 0 on errors, 0.5 on warnings (both count as failures), 1 when clean; N/A without WebMCP or when there are no tools and no issues. |
| `cumulative-layout-shift` | (none, CLS) | Numeric lab CLS; passes at score 0.9 or higher. |
| `llms-txt` | agent-discoverability | Fetches `/llms.txt`. 4xx other than 429: N/A. 429, 5xx, body-less response or fetch error: 0. An HTML page (body starts with `<!doctype html` or `<html`, or an HTML start tag served as `text/html`): 0, since that is a soft 404 or a bot challenge. Otherwise needs an H1 on one line (`^[^\S\r\n]*#[^\S\r\n]+.+`, `m` flag), one Markdown link on one line (`[^[\]\r\n]+` in brackets, `[^)\r\n]+` in parentheses) and 50+ UTF-16 code units. |
| `ard-schema` | agent-discoverability | Validates the ARD manifest. Explicit signals first (robots.txt `Agentmap:`, `<link rel="ard">`, HTTP `Link`), then `/.well-known/ard.json`; the legacy `ai-catalog` names are read last and only score 0.9. Errors: 0; warnings, failed advertised locations or a legacy location only: 0.9 (still passes). A 4xx with no signal is N/A; a 5xx or failed fetch is 0. |

`webmcp-schema-validity` errors: missing tool name, missing tool
description, a required parameter without a name. Warnings: a parameter with
no title or description, an optional parameter without a name. They surface
as Chrome DevTools issues (`FormModelContext*`).

### The 33 axe rules behind `agent-accessibility-tree`

`button-name`, `input-button-name`, `input-image-alt`, `label`, `link-name`,
`select-name`, `document-title`, `aria-allowed-attr`, `aria-allowed-role`,
`aria-command-name`, `aria-conditional-attr`, `aria-dialog-name`,
`aria-hidden-body`, `aria-hidden-focus`, `aria-input-field-name`,
`aria-prohibited-attr`, `aria-required-attr`, `aria-required-children`,
`aria-required-parent`, `aria-roles`, `aria-text`, `aria-toggle-field-name`,
`aria-tooltip-name`, `aria-treeitem-name`, `aria-valid-attr`,
`aria-valid-attr-value`, `duplicate-id-aria`, `definition-list`,
`table-duplicate-name`, `tabindex`, `autocomplete-valid`,
`presentation-role-conflict`, `svg-img-alt`.

Colour contrast, heading order and landmarks are **not** in the set, so a page
can fail the Accessibility category and still pass this audit.

### ARD catalog discovery order (gatherer `agentic/ard.js`)

The gatherer takes **one URL per source** (the first `Agentmap:` line, the
first link of each relation), skips a URL it already tried, and uses the first
that returns 200 with content, so a page that advertises many locations still
costs at most seven fetches. Explicit ARD signals come first, then the path
consumers must fetch; the predecessor `ai-catalog` names are the legacy
fallback. Since 13.7.0 the HTTP `Link` header is read from the main document
response.

1. robots.txt `Agentmap: <url>` (first match, case-insensitive)
2. `<link rel="ard" href="...">` in the DOM (first)
3. HTTP `Link: <...>; rel="ard"` on the main document (first)
4. `/.well-known/ard.json`
5. `<link rel="ai-catalog">` (legacy, first)
6. `Link: rel="ai-catalog"` (legacy, first)
7. `/.well-known/ai-catalog.json` (legacy)

With no winner it reports the first advertised attempt, else
`/.well-known/ard.json`.

A manifest found only through a legacy location scores 0.9, with a table item
that names `/.well-known/ard.json` and `rel="ard"`. Advertised locations that
fail are listed as low-severity items.

Lighthouse 13.8.0 pins ARD 0.91. Its semantic checks are ported in
`agentic_check.py` (`validate_ai_catalog`): `entries` array (no root
`specVersion` needed since 13.6.0), identifiers of the form
`urn:air:<publisher>:<name>[:<kind>]`, `displayName`, a media type classified
as standard, deprecated (`application/mcp-server+json`: warning), an
`application/*` extension (info) or unknown (warning), exactly one of
`url`/`data`, 2 to 5 `representativeQueries`, `trustManifest.identity`, and a
top-level `collections` as a warning. The JSON Schema pass Lighthouse also
runs is not reproduced.
Spec: agenticresourcediscovery.org/spec; upstream repo ards-project/ard-spec.

## How the fraction is computed

From `ReportUtils.calculateCategoryFraction`:

- Skip audits in the `hidden` group and audits whose mode is `manual` or
  `notApplicable`.
- Informative audits are never counted in N (they only raise a separate
  informative count).
- Every other audit adds 1 to N and passes when `score >= 0.9`. An `error`
  audit counts in N and fails.

The JSON field `categories["agentic-browsing"].score` is a weighted mean, not
the fraction. Report "X/N", never a percentage.

### Maximum N and what moves it

`webmcp-registered-tools` never counts, so N is at most 6. Typical values:

| Site state | Counted audits |
|---|---|
| No WebMCP, no llms.txt, no catalog | tree + CLS = **2** |
| + valid llms.txt | **3** |
| + imperative WebMCP tools | + schema validity = **4** |
| + every form annotated (`toolname`/`tooldescription`) | + form coverage = **5** (see note) |
| + valid ARD manifest (`/.well-known/ard.json`) | **6** |

Note: annotated forms register declarative tools. On a page with no
imperative tools, that also turns `webmcp-schema-validity` from N/A into a
counted audit, which scores 0.5 (a failure) if any parameter lacks a
description. Annotate fully or not at all.

Worked example, claude-seo.md on 2026-09-23 (PSI, mobile and desktop): 4
imperative tools registered, one form without annotations, no catalog. Result
**4/4** with 2 informative audits. When a run shows 5/5, form coverage was
counted, meaning every form on that page carried an annotation (or the
annotated form was the only one). Read `lighthouse_agentic.py` output rather
than guessing: it lists each audit's status and the "paths" that add a
counted audit.

## Reading results responsibly

- A higher N is not a better site. Adding a catalog or annotating forms only
  adds audits; do it when the resource or form is real and safe for agents.
- WebMCP audits depend on the testing browser. PSI supports WebMCP today; a
  local Chrome without the origin trial or flag marks them N/A.
- Imperative tool registration timing can vary between runs. Run twice
  before reporting a WebMCP regression.
- `llms-txt` passing says nothing about Google Search: Google ignores
  llms.txt (see `seo-geo`).

## Recheck triggers

- A new Lighthouse minor version (compare the category `auditRefs`).
- WebMCP leaving origin trial (the trial runs M149 to M156; no ship
  milestone is announced).
- Changes to the ARD schema pin (`third-party/ard/README.md` in Lighthouse).
