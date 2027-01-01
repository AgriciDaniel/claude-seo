# Lighthouse Agentic Browsing category (source-verified, Lighthouse 13.9.1)

**Contents:** Where it runs; Category definition; How the fraction is computed; Reading results responsibly; Recheck triggers

Verified 2026-12-22 against the Lighthouse 13.9.1 source tag. Since 13.8.0 only
the ARD rules changed the result; the seven audits and weights are the same
(`core/config/default-config.js`, `core/audits/agentic/*`,
`core/audits/webmcp-*`, `core/gather/gatherers/agentic/*`,
`report/renderer/report-utils.js`). The category is
labelled "still under development and subject to change", so re-read the
source when the Lighthouse version moves.

## Where it runs

| Path | Notes |
|---|---|
| PSI API v5 | `category=AGENTIC_BROWSING` (enum in the v5 discovery doc; `agentic-browsing` also works). PSI can serve an older version than npm (`vendor-matrix.md`); before 13.9.0 a manifest found only at an `ai-catalog` name scored 0.9. Read `lighthouseVersion` in the result. |
| Lighthouse CLI | `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run lighthouse_agentic.py <url> --local` (pins `lighthouse@13.9.1` and routes Chromium through `url_safety.py` and `browser_proxy.py`; Node 22.19+). |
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
| `ard-schema` | agent-discoverability | Validates the ARD manifest. Advertised locations first, then both well-known paths (order below). Errors: 0; warnings, failed advertised locations or different manifests at the two well-known paths: 0.9 (still passes). A 4xx with no signal is N/A; a 5xx or failed fetch is 0. |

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
advertised location that returns 200 with content. If none does, it reads both
well-known paths. At most seven fetches.

1. robots.txt `Agentmap: <url>` (case-insensitive)
2. HTTP `Link: <...>; rel="ai-catalog"` on the main document
3. HTTP `Link: <...>; rel="ard"`
4. `<link rel="ai-catalog" href="...">` in the DOM
5. `<link rel="ard" href="...">`
6. `/.well-known/ai-catalog.json` and `/.well-known/ard.json`, both

At step 6 a body that parses as JSON wins over one that does not, so a catch-all
HTML page at one path does not hide a manifest at the other. If both are JSON and
differ, that is a low-severity item (0.9). `ai-catalog` is the name for new
publishers; `ard` is equally valid. Advertised locations that fail are listed as
low-severity items.

Lighthouse 13.9.1 pins ARD 0.91 (upstream ed38eb8). Its semantic checks are
ported in `agentic_check.py` (`validate_ai_catalog`):

| Result | Rule |
|---|---|
| Error | no `entries` array; no `identifier` or `type`; both or neither of `url` and `data`; `specVersion` or `version` that is not a string; `representativeQueries` that is not an array of strings |
| Error | `trustManifests` that is not an array of objects with a `contributor`, or a `signature.signer` that differs from it |
| Error | one identifier listed more than once without a unique `version` on each entry |
| Warning | no `specVersion`; an identifier outside `urn:air:<publisher>:<name>[:<kind>]`; no `displayName` on a type whose file carries no name; fewer than 2 or more than 5 `representativeQueries`, or none |
| Warning | the singular `trustManifest`; versions a registry cannot order; the old `application/mcp-server+json` type; an unknown media type; a top-level `collections` |

Not reproduced: the JSON Schema pass Lighthouse also runs, and notes it does not
show.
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
| + valid ARD manifest | **6** |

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
- WebMCP leaving origin trial (milestones: `vendor-matrix.md`).
- Changes to the ARD schema pin (`third-party/ard/README.md` in Lighthouse).
