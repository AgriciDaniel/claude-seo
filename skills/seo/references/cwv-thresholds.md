<!-- Updated: 2026-12-22 -->
# Core Web Vitals Thresholds (December 2026)

**Contents:** Current Metrics; Key Facts; LCP Subparts (January 2025 CrUX release, published February 11, 2025); Soft Navigations API & CrUX Experimental Metrics (Chrome 151+, Oct-Nov 2026); Measurement Sources; Common Bottlenecks; Optimization Priority; Tools; Performance Tooling Updates (2025-2026)

## Current Metrics

| Metric | Good | Needs Improvement | Poor |
|--------|------|-------------------|------|
| LCP (Largest Contentful Paint) | ≤2.5s | 2.5s-4.0s | >4.0s |
| INP (Interaction to Next Paint) | ≤200ms | 200ms-500ms | >500ms |
| CLS (Cumulative Layout Shift) | ≤0.1 | 0.1-0.25 | >0.25 |

## Key Facts
- INP replaced FID (First Input Delay) on **March 12, 2024**. FID was removed from Chrome's field-data tools (CrUX API, PageSpeed Insights) on **September 9, 2024** (Lighthouse is a lab tool that never reported FID). INP is the sole interactivity metric.
- Evaluation uses the **75th percentile** of real user data (field data from CrUX).
- Google assesses at the **page level** and the **origin level**.
- Core Web Vitals are a **tiebreaker** ranking signal: they matter most when content quality is similar between competitors.
- **Thresholds unchanged since original definitions**: ignore claims of "tightened thresholds" from SEO blogs.
- **Anti-hallucination guard**: There is **no "Visual Stability Index" (VSI)**, **no "Core Web Vitals 2.0"**, no "Engagement Reliability" metric, and no LCP-lowered-to-2.0s change. These appear only in third-party SEO blogs and are directly contradicted by web.dev/articles/vitals and the CrUX release notes. The three stable metrics (LCP, INP, CLS) are the entire CWV set as of 2026. Do **not** ingest VSI/CWV-2.0 as real.
- As of the **November 2026 CrUX dataset** (17,965,345 origins, published 2026-12-08): **57.5%** of origins pass all three CWV (70.1% LCP, 82.0% CLS, 85.2% INP; 61.8% when experimental soft navigations are included). This number is perishable; re-read https://developer.chrome.com/docs/crux/release-notes before quoting it.

## LCP Subparts (January 2025 CrUX release, published February 11, 2025)

LCP can be broken into diagnostic subparts (CrUX reports them for pages whose LCP element is an image):

| Subpart | What It Measures | Target |
|---------|------------------|--------|
| **TTFB** | Time to First Byte (server response) | <800ms |
| **Resource Load Delay** | Time from TTFB to resource request start | Minimize |
| **Resource Load Duration** | Time to download the LCP resource | Depends on size |
| **Element Render Delay** | Time from resource loaded to rendered | Minimize |

**Total LCP = TTFB + Resource Load Delay + Resource Load Duration + Element Render Delay**

Use this breakdown to identify which phase is causing LCP issues.

## Soft Navigations API & CrUX Experimental Metrics (Chrome 151+, Oct-Nov 2026)

**Enabled by default from Chrome 151** (no flag or origin trial needed): exposes
soft-navigation entries so RUM tools can measure LCP, INP and CLS per SPA route
change. CrUX added **experimental Soft Navigations metrics** (LCP, INP, CLS) in the
September 2026 dataset (published 2026-10-13) across the CrUX API, BigQuery, and
CrUX Vis, and expanded them with experimental FCP and Navigation Types in the
October 2026 dataset (published 2026-11-11)
(https://developer.chrome.com/docs/crux/release-notes, checked 2026-12-22).

- Addresses the long-standing SPA measurement blind spot
- **No ranking impact yet**: core CWV ranking evaluation still uses hard navigations while soft-navigation CrUX fields remain experimental
- **Planned change: May 2027.** Chrome plans to make these metrics the Core Web Vitals then, "subject to feedback", and Search Console will switch to the new data (https://web.dev/blog/crux-experimental-soft-navs, checked 2026-12-22). A jump in a single-page app's numbers at that time can come from the new method and not from the site
- Detects "soft navigations" (URL changes without full page load)

**In an audit:** for an SPA (React, Vue, Angular, Svelte with client-side routing), compare the stable value with its `experimental_*_with_softnavs` value. `pagespeed_check.py` and `crux_history.py` return both; label the second one experimental.

## Measurement Sources

### Field Data (Real Users)
- Chrome User Experience Report (CrUX)
- PageSpeed Insights (uses CrUX data)
- Search Console Core Web Vitals report

### Lab Data (Simulated)
- Lighthouse
- WebPageTest
- Chrome DevTools

> Field data is what Google uses for ranking. Lab data is useful for debugging.

## Common Bottlenecks

### LCP (Largest Contentful Paint)
- Unoptimized hero images (compress, use WebP/AVIF, add preload)
- Render-blocking CSS/JS (defer, async, critical CSS inlining)
- Slow server response (TTFB above 0.8s is not "good" per web.dev; lower is better for LCP: use edge CDN, caching)
- Third-party script blocking (defer analytics, chat widgets)
- Web font loading delay (use font-display: swap + preload)

### INP (Interaction to Next Paint)
- Long JavaScript tasks on main thread (break into smaller tasks <50ms)
- Heavy event handlers (debounce, use requestAnimationFrame)
- Large DOM: Lighthouse fails `dom-size-insight` only when one large layout or style recalculation takes more than 40ms. It sets no limit on the number of elements (https://developer.chrome.com/docs/performance/insights/dom-size, checked 2026-12-22)
- Third-party scripts hijacking main thread
- Synchronous XHR or localStorage operations
- Layout thrashing (multiple forced reflows)

### CLS (Cumulative Layout Shift)
- Images/iframes without width/height dimensions
- Dynamically injected content above existing content
- Web fonts causing layout shift (use font-display: swap + preload)
- Ads/embeds without reserved space
- Late-loading content pushing down the page

## Optimization Priority

1. **LCP**: Most impactful for perceived performance
2. **CLS**: Most common issue affecting user experience
3. **INP**: Matters most for interactive applications

## Tools

```bash
# PageSpeed Insights API + CrUX (bundled script, reads the configured Google API key)
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run pagespeed_check.py URL --json

# Raw PageSpeed Insights API call (replace YOUR_API_KEY with your key)
curl -H "X-Goog-Api-Key: YOUR_API_KEY" \
  "https://www.googleapis.com/pagespeedonline/v5/runPagespeed?url=URL&strategy=mobile"

# Local Lighthouse (guarded bundled wrapper: runs a pinned Lighthouse and routes Chromium through url_safety.py + browser_proxy.py)
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run lighthouse_agentic.py URL --local --categories performance,seo,accessibility,best-practices
```

## Performance Tooling Updates (2025-2026)

- **Lighthouse 13** (October 2025) moved the performance audits to **insight audits** and removed the old ids (`dom-size`, `render-blocking-resources`, `uses-long-cache-ttl` and others; mapping: https://developer.chrome.com/blog/moving-lighthouse-to-insights). The performance *score* remains metric-based and was **not** re-weighted. Current versions (npm, local pin, PSI): `${CLAUDE_PLUGIN_ROOT}/skills/seo-agentic/references/vendor-matrix.md`. Agentic Browsing category: `${CLAUDE_PLUGIN_ROOT}/skills/seo-agentic/references/lighthouse-agentic-category.md`. The CLI needs Node.js 22.19 or newer. Lighthouse is a lab tool: always cross-reference with CrUX field data.
- **PSI / PSI API v5**: Lighthouse 13 since 2025-10-20. The **PWA category was removed in Lighthouse 12**; do not parse a `pwa` category. Mobile lab **CPU throttling was increased on 2024-12-05** (higher mobile lab TBT since then; field/desktop unaffected; do not compare mobile lab TBT across that boundary).
- **CrUX Vis** replaced the CrUX Dashboard (Looker Studio), which was **shut down at end of November 2025** (October 2025 was its final dataset; the CrUX Connector is no longer updated). Use [CrUX Vis](https://cruxvis.withgoogle.com) or the CrUX API directly.
- **LCP image subparts** added to the CrUX API in the January 2025 release (published February 11, 2025): time to first byte, resource load delay, resource load duration, and element render delay, reported for pages whose LCP element is an image. LCP resource type (text or image) was added in the same release.
- **Google Search Console (2025-2026)**: hourly data in the Search Analytics API (HOUR dimension / HOURLY_ALL) shipped **April 2025**; the **branded vs. non-branded** query filter launched **Nov 2025** (expanded to all eligible sites ~Mar 2026, AI-classified: no manual regex); the AI-powered natural-language configuration tool was announced Dec 2025 and rolled out globally **Feb 2026**. The standalone **Page Experience report was removed** from Search Console; monitor via the Core Web Vitals report and the HTTPS report only.

> **Mobile-first indexing** is the default for the indexed web and Googlebot Smartphone is the primary crawler (rollout completed 2024). A mobile version is **not strictly required** (Google says it is "very strongly recommended"); sites that don't work well on mobile can still be indexed, but the real risk is content/parity loss. Ensure the mobile version contains equivalent primary content, structured data, and meta tags.
