# Audit Deliverables: Envelope, Fix Kit, and Reports

**Contents:** 1. Expanded `audit-data.json` Envelope; 2. Ready-to-Paste Fix Kit (`{domain}-audit/fixes/`); 3. Upgraded Markdown Report Structures

Single source of truth for full-audit artifacts written under `{domain}-audit/`. All keys beyond the minimal envelope are optional:
include every key you have evidence for, and omit it or set `null` where data was not collected. Never invent numbers.

## 1. Expanded `audit-data.json` Envelope

```json
{
  "meta": {
    "domain": "example.com",
    "url": "https://example.com/",
    "audit_date": "2026-05-01",
    "pages_crawled": 18,
    "html_pages": 16,
    "sitemap_urls": 20,
    "data_sources": ["render_page", "transport_check", "page_checks", "WebSearch"],
    "unavailable": ["GSC", "GA4", "CrUX", "DataForSEO"]
  },
  "summary": {
    "health_score": null, "score_status": "complete|partial|not_scored", "score_coverage_pct": null,
    "score_label": "", "unmeasured_categories": [], "business_type": "detected type",
    "top_findings": [], "quick_wins": []
  },
  "categories": [
    {
      "name": "Technical SEO", "score": null, "weight": 22,
      "what_works": ["HTTPS enforced on single hop"],
      "findings": [
        {
          "title": "Finding title", "severity": "Critical|High|Medium|Low|Info",
          "description": "Evidence-backed detail with URLs/counts",
          "recommendation": "Specific fix",
          "effort": "Low|Medium|High",
          "surface": "Codebase/CMS|Off-Site Accounts|Hosting/DNS",
          "verify_check": "How to verify success or falsify the hypothesis"
        }
      ]
    }
  ],
  "keyword_opportunities": {
    "data_source": "WebSearch (zero-paid-tool fallback) | DataForSEO | GSC",
    "note": "Monthly search volume is unmeasured without a paid keyword tool or GSC.",
    "items": [
      {
        "keyword": "primary target phrase",
        "cluster": "Core Topic",
        "intent": "Informational|Commercial|Transactional|Navigational",
        "est_difficulty": "Low|Medium|High (SERP-inferred)",
        "opportunity": "High|Medium|Low",
        "search_volume": null, "difficulty_score": null, "current_position": null,
        "current_ranking": null,
        "serp_features": null,
        "recommended_action": "Create dedicated page | Optimize existing URL",
        "target_url": "https://example.com/target"
      }
    ]
  },
  "paa_and_questions": {
    "data_source": "SERP PAA | Question-mining fallback (live Google PAA box hidden in WebSearch)",
    "items": [
      {
        "question": "How does X work?",
        "source_type": "live_serp_paa|autocomplete_or_forum|inferred_question",
        "intent": "Informational|Commercial", "funnel_stage": "TOFU|MOFU|BOFU",
        "answered_on_site": false, "target_url": "https://example.com/guide",
        "serp_format": "Direct answer block|Comparison table|How-to steps"
      }
    ]
  },
  "competitor_comparison": {
    "selection_method": "Top organic SERP overlap on 3 core category queries",
    "competitors": ["comp1.com", "comp2.com", "comp3.com"],
    "dimensions": [
      {"dimension": "Commercial landing pages", "your_site": "1 generic page", "competitors": "3-6 dedicated use-case pages", "winner": "Competitors"}
    ]
  },
  "content_gaps": [
    {
      "topic": "Topic missing on site",
      "gap_type": "Missing page|Thin coverage|Missing comparison|Missing proof",
      "funnel_stage": "TOFU|MOFU|BOFU",
      "why_it_matters": "Captured by 3/3 SERP competitors for commercial intent",
      "recommended_format": "Comparison page|Guide|Tool|Case study",
      "priority": "Critical|High|Medium|Low",
      "effort": "Low|Medium|High"
    }
  ],
  "ai_readiness": {"summary": "", "score": null, "citability_score": null, "agentic_fraction": "", "llms_txt": "Present|Missing", "crawlers": {}},
  "assistant_visibility": {
    "tested_date": "2026-05-01",
    "recheck_date": "2026-05-31",
    "method": "Search & Entity Grounding Check (WebSearch Proxy) | Live Assistant Visibility Snapshot",
    "disclaimer": "Point-in-time directional snapshot; LLM answers vary by model, session, and location.",
    "queries": [
      {
        "query": "exact query tested",
        "query_type": "Brand|Category|Use-Case",
        "appeared": true,
        "domain_cited": false,
        "sources_cited": ["github.com/org", "linkedin.com/in/founder"],
        "factual_errors": "None | Exact discrepancy observed"
      }
    ]
  },
  "offsite_entity": {
    "canonical_name": "Canonical Brand or Person Name",
    "alternate_names": ["Observed variant"],
    "profiles": [
      {
        "platform": "GitHub|LinkedIn|YouTube|X|GBP|Directory|Wikidata",
        "url": "https://...",
        "links_to_site": true,
        "name_match": "Exact|Split|Mismatch",
        "facts_status": "Aligned|Stale|Contradicts site",
        "notes": "Specific gap or required edit"
      }
    ],
    "fact_contradictions": ["Homepage says 12 tools; GitHub README says 8 tools"]
  },
  "fix_kit": {
    "fixes_dir": "fixes/",
    "unconfirmed_facts": ["TO CONFIRM: Exact pricing tier and founding year"],
    "files": [
      {
        "filename": "01-person-schema.jsonld",
        "type": "jsonld|txt|csv|md",
        "title": "Person / Organization JSON-LD",
        "target": "Homepage <head>",
        "impact": "High",
        "effort": "Low",
        "ready_to_paste": true
      }
    ]
  },
  "supplementary": {"backlinks": {}, "sxo": {}, "visual_mobile": {}},
  "limitations": ["No GSC/GA4 credentials configured; traffic and click data unavailable."],
  "recheck": {
    "target_date": "2026-05-31",
    "checks": ["Re-run 5-6 assistant visibility queries", "Validate JSON-LD in Rich Results Test"]
  },
  "action_plan": {"phases": [
      {"name": "Phase 1: Critical Fixes", "timeframe": "Week 1", "items": []},
      {"name": "Phase 2: High-Impact Improvements", "timeframe": "Weeks 2-3", "items": []},
      {"name": "Phase 3: Content & Authority", "timeframe": "Month 2", "items": []},
      {"name": "Phase 4: Monitoring & Iteration", "timeframe": "Ongoing", "items": []}
  ]},
  "artifacts": {"findings_dir": "findings/", "screenshots_dir": "screenshots/", "fixes_dir": "fixes/"},
  "psi": {}, "crux": {}, "crux_history": {}, "gsc": {}, "inspection": {}
}
```

### Scores and Coverage
- List all seven categories. A category that was not measured keeps its weight and has `"score": null`, never 0, with the reason in `limitations`.
- `audit_score.py --write` fills `health_score`, `score_status`, `score_coverage_pct`, `score_label` and `unmeasured_categories`. Do not compute or edit them by hand.
- `validate_audit_data.py` rejects a 0 for a category that the data calls unmeasured, a total that counts `null` as 0, and a label that does not match the categories.
- Older files that dropped a category and spread its weight over the others stay valid. Reports show them as partial.

### Zero-Paid-Tool Fallbacks & Honest Labels
- **Keyword Opportunities (strict null rule):** When DataForSEO and GSC are unavailable, use `keyword_discover.py` + WebSearch. Set `search_volume`, `difficulty_score`, `current_position`, `current_ranking` and `serp_features` to `null`: a WebSearch position is not a Google ranking, and WebSearch shows no SERP features. The validator rejects such a position in any field, and the reports print "Not measured". Fill these fields only from Search Console or DataForSEO, for example `"current_ranking": 4, "serp_features": ["AI Overview", "Video"]`. Infer qualitative `est_difficulty` and `opportunity` from the pages that WebSearch returned, and never fabricate numeric volumes, difficulty scores, or ranks.
- **Measured keyword sources (allowlist):** `validate_audit_data.py` accepts a numeric keyword metric (`search_volume`, `difficulty_score`, `current_position`, their aliases, or any rank in `current_ranking`) only when the `data_source` (or the item's own `data_source` / `source`) names one of: `gsc`, `google search console`, `search console`, `dataforseo`, `google ads`, `keyword planner`, `bing webmaster`, `ga4`, `google analytics` (case-insensitive, whole words). Any other source, and any label that marks a fallback, proxy or estimate, must leave those numeric fields `null`. `summary.health_score` must be a number from 0 to 100, `null`, or `"N/A"`.
- **PAA & Questions (`source_type` enum):** Tag every item with `source_type` set to `"live_serp_paa"`, `"autocomplete_or_forum"`, or `"inferred_question"`. WebSearch shows no PAA boxes, so without DataForSEO data label `data_source` as `"Question-mining fallback (live Google PAA box hidden in WebSearch)"`.
- **Assistant Visibility Label:** Label WebSearch-only checks **"Search & Entity Grounding Check (WebSearch Proxy)"**; reserve **"Live Assistant Visibility Snapshot"** strictly for real assistant scrapers (DataForSEO AI Optimization).

## 2. Ready-to-Paste Fix Kit (`{domain}-audit/fixes/`)

Ship copy-pasteable files for the highest-impact fixes so the owner can deploy immediately:
- `01-person-schema.jsonld` (or `01-organization-schema.jsonld`): Entity JSON-LD with verified `sameAs` links.
- `02-software-schema.jsonld` (or page-appropriate `Product`, `Article`, `Service`, or `LocalBusiness` JSON-LD).
- `03-robots-or-llms.txt`: Ready-to-paste `robots.txt` directives (preserving site-owner policy) and/or optional `/llms.txt` draft from `agentic_fix.py`.
- `04-titles-and-descriptions.csv`: Columns `url,current_title,proposed_title,current_description,proposed_description,rationale`.
- `05-copy-and-offsite.md`: Rewritten hero/answer-block copy snippets and exact off-site profile bio/link updates.
- `README.md`: Deployment checklist, target locations, verification commands, and every `TO CONFIRM` item (set `"ready_to_paste": false` in `fix_kit.files` whenever `README.md` lists `TO CONFIRM` items).

### Verified-Facts / `TO CONFIRM` Honesty Gate
Never invent unconfirmed prices, credentials, job titles, review ratings, customer counts, awards, or video `Clip` timestamps inside live JSON-LD, CSV metadata, or copy. Omit unverified properties from `.jsonld` files so the snippet remains valid JSON-LD, and list every missing fact under `TO CONFIRM` in `fixes/README.md` and `fix_kit.unconfirmed_facts`.

## 3. Upgraded Markdown Report Structures

### `FULL-AUDIT-REPORT.md`
1. **Executive Verdict (Answer-First):** 3-sentence diagnosis, SEO Health Score with its label (for example "70/100, partial, 90% of the weight measured"), business type, single biggest lever, and top 3 blockers.
2. **Coverage & Data Limitations (Upfront Table):** Pages crawled, HTML pages, sitemap count, live tools used vs unavailable (`GSC`, `GA4`, `CrUX`, `DataForSEO`, `Playwright`).
3. **Weighted Score Breakdown:** Table with every category, its weight, raw score, weighted points and top takeaway. A category without a score is a row reading "Not measured" with the reason, and the total states the share of the weight measured. The HTML, PDF and XLSX files do the same.
4. **Keyword Opportunities & PAA / Questions:** 15-25 row keyword opportunity table + question table with answered-on-site status.
5. **Competitor Snapshot & Content Gap Matrix:** 2-3 SERP competitors compared across dimensions + prioritized gap matrix.
6. **AI/Agentic Readiness, Search & Entity Grounding Check (WebSearch Proxy) / Live Assistant Visibility Snapshot & Off-Site Entity Consistency:** Crawler matrix, agentic findings, verbatim 5-6 query test table, and cross-surface entity consistency matrix.
7. **Top 3-5 Inline Copy-Paste Fixes:** Compact snippets pointing to full files in `{domain}-audit/fixes/`.
8. **Category Findings:** Evidence-backed findings per category (Technical, Content, On-Page, Schema, Performance, Images, AI Search, plus Supplementary Backlinks/SXO/Visual).

#### Schema & Structured Data findings
Report current implementation, validation errors and missing opportunities.

**Crawler-gated markup caveat:** Only when there is evidence of crawler gating (a vendor statement that markup is bot-only, or blocked or stripped responses such as HTTP 403/429 challenges or bot-filtered shells, not a normal 200 page without schema), do not report `Product` / `Offer` (or other) markup as absent from non-crawler fetches alone; verify with `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run gsc_inspect.py <url> --domain <audited-domain> --json` as the automated check (when Search Console is configured) or the Rich Results Test as the manual check (or another search engine's equivalent; user-agent spoofing is not a substitute), and until verified report "not visible to non-crawler fetches; unverified for crawlers" rather than flagging a defect. Score visible non-gated schema normally without penalizing gated markup as missing; if crawler gating leaves the entire `Schema / Structured Data` category unverified, set its score to `null` (never score it `0`); `audit_score.py` then renormalizes its 10% weight across the verified categories. Record the unverified status in `limitations`, and show Schema as "Not measured (unverified)" in the Weighted Score Breakdown. Without gating evidence, report and score missing markup normally even on hosted stores.

### `ACTION-PLAN.md`
- Split into **Quick Wins (Days 1-7)** vs **Strategic Investments (Weeks 2-8)**.
- Group or tag every task with: **Priority**, **Surface** (`Codebase/CMS` vs `Off-Site Accounts` vs `Hosting/DNS`), **Effort** (`Low`/`Medium`/`High`), **Unblocks / Depends On**, **Verify / Falsify Check**, and **Leading Indicator**.
- End with a **30-Day Recheck Protocol**: exact date (+30 days), the 5-6 assistant queries to re-run, Rich Results / Search Console / transport checks, and success thresholds.
