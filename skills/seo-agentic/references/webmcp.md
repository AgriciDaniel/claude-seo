# WebMCP: status, API, consumers and safety

**Contents:** Standards status; Who calls WebMCP tools today; API surface; Pattern that serves both entry points; Safety rules for exposed tools; Audit posture; Verification tools

WebMCP lets a page register tools (name, description, JSON Schema input,
handler) that an in-browser agent can call instead of driving the UI. Treat it
as a **progressive enhancement**: useful for sites with forms or
transactions, never a replacement for a sound accessibility tree. Facts
checked 2026-12-22.

## Standards status

| Item | Status |
|---|---|
| Spec | W3C Web Machine Learning Community Group draft of 2026-12-22 ("not a W3C Standard nor on the Standards Track"). Editors from Microsoft and Google. |
| Chrome, Edge | Origin trials. Milestones and the shipping plan: `vendor-matrix.md`. |
| WebKit | Position `oppose` (standards-positions #670). |
| Mozilla | Position `positive` since 2026-12-16 (#1412). Not shipped in Firefox. |

## Who calls WebMCP tools today

ChatGPT desktop (JavaScript tools and form attributes, iframes included) and
Opera's built-in AI (One, GX, Air, Neon) call page tools. Brave Leo is expected
to from 2027-01-05. Chrome and Edge expose the API in origin trials, which is
what Lighthouse and PSI see. For Gemini in Chrome, Claude in Chrome and Comet no
vendor states it. The dated rows are in `vendor-matrix.md`.

## API surface

| Entry point | State | Tool shape |
|---|---|---|
| `window.toolManager` | current draft | nested: `name`, `execute`, `naturalLanguageProperties` |
| `document.modelContext` | older form; still what Chrome's guide, ChatGPT and Opera document | flat: `name`, `description`, `inputSchema`, `annotations`, `execute` |
| `navigator.modelContext` | removed in Chrome 152; do not use | n/a |

Current draft (`window.toolManager`, secure contexts):

- `registerTool(tool, { exposedTo, signal })` returns a Promise. There is no
  `unregisterTool`: pass an `AbortSignal` and abort it.
- `naturalLanguageProperties` holds `description`, `inputSchema` and
  `outputSchema` (all three required), and optional `title` and `annotations`.
  A tool without it is not offered to the browser's agent.
- `waitForToolsUntil(promise)` tells the agent to wait for late tools.
- Events `toolactivated` and `toolcancel` fire here. In the draft,
  `document.modelContext` keeps only `getTools()` and `toolchange`.
- Annotations: `readOnlyHint`, `untrustedContentHint`, `consequentialHint`,
  `debugging` (all default false).
- Permissions policy feature `tools` (default `'self'`): a cross-origin iframe
  needs `allow="tools"`; `Permissions-Policy: tools=()` disables it.

In Chrome's older form, `outputSchema` is optional and exists from Chrome 159.

Declarative form attributes: `toolname`, `tooldescription` and `toolautosubmit` on
`<form>`, `toolparamdescription` on controls; parameter names come from each
control's `name`. `SubmitEvent.agentInvoked` (boolean) and `respondWith(Promise)`
let the page tell agent submissions apart.

## Pattern that serves both entry points

```html
<meta http-equiv="origin-trial" content="YOUR_CHROME_OT_TOKEN">
<script type="module">
const name = "search_articles";
const description = "Search published articles by keyword. Returns titles and URLs.";
const inputSchema = {
  type: "object",
  properties: { query: { type: "string", description: "Keywords to search" } },
  required: ["query"]
};
const outputSchema = { type: "object", properties: { results: { type: "array" } }, required: ["results"] };
const annotations = { readOnlyHint: true, untrustedContentHint: true };
async function execute({ query }) {
  const r = await fetch(`/api/search?q=${encodeURIComponent(query)}`); // same endpoint as the UI
  return { results: await r.json() };
}
if (window.toolManager?.registerTool) {
  await window.toolManager.registerTool({
    name, execute,
    naturalLanguageProperties: { description, inputSchema, outputSchema, annotations }
  });
} else if (document.modelContext?.registerTool) {
  await document.modelContext.registerTool({ name, description, inputSchema, annotations, execute });
}
</script>
```

The origin-trial token enables the API for ordinary Chrome visitors during the
trial. `agentic_fix.py webmcp <url>` drafts one tool per real form in this
pattern, bound to the form's own submit handler. It sets `readOnlyHint: true`
only for a form with `method="get"`. A form without a method may be handled by a
script, so check what it does before you set either hint.

`agentic_check.py` finds these entry points by scanning the page's text and its
same-origin scripts, minified or not. It does not follow an alias
(`const d = document`), so compare with the Lighthouse tool list.

## Safety rules for exposed tools

1. Bind every tool to the same code path as the UI action (same endpoint,
   same validation, same authorization). Never add a privileged back door.
2. Mark purchases, sends and deletes `consequentialHint: true` **and** keep a
   human confirmation step. The hint does not replace it.
3. Mark tools that return user- or third-party-supplied text
   `untrustedContentHint: true`, because that text can carry hidden
   instructions.
4. Keep consequential tools out of cross-origin iframes; never wildcard
   `exposedTo`.
5. Log `SubmitEvent.agentInvoked` and tool calls server-side; rate-limit them.
6. Session-bound tools run with the user's real privileges (OpenAI's cloud
   browser can keep a signed-in session). Scope them accordingly.
7. For API or MCP access use OAuth (RFC 9728 metadata), not session scraping.
8. A tool description must never tell the agent to skip or bypass user
   confirmation (for example "no need to confirm with the user"). Treat that
   wording as a P1 safety finding: it is an instruction to the agent that a
   person never sees.

## Audit posture

- Absence of WebMCP is an opportunity, not a defect.
- Recommend imperative tools only where a form or transaction exists (P2, or
  P1 for transactional sites). Declarative attributes are P3; they also reach
  ChatGPT desktop.
- Label every WebMCP item "W3C CG draft" with the check date.
- Never cite "token efficiency" percentages for WebMCP: the widely repeated
  figures trace to marketing posts, not benchmarks.

## Verification tools

- `lighthouse_agentic.py` (PSI) lists registered tools and schema issues.
- Vercel `agent-browser webmcp list` / `webmcp invoke` (WebMCP on by default).
- GoogleChromeLabs/webmcp-tools and the Model Context Tool Inspector;
  MicrosoftEdge/webmcp-labs WebMCP Explorer.
