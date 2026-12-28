# Content Quality Gates

**Contents:** Planning Word Counts by Page Type; Location Page Thresholds; Safe vs. Risky Programmatic Pages; Title Tag Requirements; Meta Description Requirements; Image Alt Text Requirements; Internal Linking Guidelines; Content Freshness Signals

## Planning Word Counts by Page Type

This is the one table of word counts in the plugin. The numbers are **this
plugin's own planning guide**, not a rule from Google, which says "there's no
magical word count target, minimum or maximum"
([SEO starter guide](https://developers.google.com/search/docs/fundamentals/seo-starter-guide),
page dated 2026-12-01, checked 2026-12-22) and lists writing to a word count as
a warning sign.

| Page Type | Usual words | Unique Content % | Notes |
|-----------|-------------|-----------------|-------|
| Homepage | 500 | 100% | Must clearly communicate value proposition |
| Service / Feature / Industry Page | 800 | 100% | Detailed explanation of offering |
| Location (Primary) | 600 | 60%+ | City headquarters or main service area |
| Location (Secondary) | 500 | 40%+ | Satellite locations |
| Blog Post | 1,500 | 100% | Depends on the question; a direct answer can be short |
| Pillar Page (cluster hub) | 2,500-4,000 | 100% | Overview of every subtopic in the cluster |
| Cluster Post (spoke) | 1,200-1,800 | 100% | One subtopic in depth |
| Comparison Page | 1,500 | 100% | The verified comparison data matters, not the length |
| Case Study | 1,000 | 100% | Problem, approach, measured result |
| Product Page | 300-400 | 80%+ | Unique descriptions, specs; more for complex products |
| Category Page | 400 | 100% | Unique intro, not just product listings |
| About Page | 400 | 100% | Company story, team, values |
| Landing Page | 600 | 100% | Focused conversion content |
| FAQ Page | 800 | 100% | Real questions with full answers |

How to use it:

- A page below the number is a reason to look, not a finding. Name the question
  or subtopic that is missing. If nothing is missing, the length is fine.
- Never advise adding text to reach a number, and never fail, replace or rewrite
  a finished page because it is short. Ask the user first.
- Padding is a fault of its own: a large amount of filler fits a Low rating in
  Google's rater guidelines (section 5.2.2).

## Location Page Thresholds

### Warning Level (30+ pages)
- ⚠️ **WARNING** at 30+ location pages
- Enforce 60%+ unique content per page
- Content must include:
  - Unique local information (landmarks, neighborhoods)
  - Location-specific services or offerings
  - Local team or staff information
  - Genuine customer testimonials from that area

### Hard Stop (50+ pages)
- 🛑 **HARD STOP** at 50+ location pages
- Require explicit user justification
- Must demonstrate:
  - Legitimate business presence in each location
  - Unique content strategy for each page
  - Local signals (Google Business Profile, local reviews)

### Why This Matters
Google's spam policy on [doorway abuse](https://developers.google.com/search/docs/essentials/spam-policies) covers "substantially similar pages" and pages for regions or cities "that funnel users to one page" (read 2026-12-23). Signs of doorway pages:
- Only city/state name changed between pages
- No unique local information
- No local business signals
- Keyword-stuffed URLs

## Safe vs. Risky Programmatic Pages

### Safe at Scale ✅
| Page Type | Why It's Safe |
|-----------|---------------|
| Integration pages | Real setup documentation, unique technical content |
| Template/tool pages | Downloadable assets, unique functionality |
| Glossary pages | Own examples, data or a tool beside each definition; length does not make them safe |
| Product pages | Unique specs, images, reviews |
| User profile pages | User-generated unique content |

### Penalty Risk ❌
| Page Type | Why It's Risky |
|-----------|----------------|
| Location pages with only city swapped | Duplicate content, doorway pages |
| "Best [tool] for [industry]" | Often thin, no industry-specific value |
| "[Competitor] alternative" | Requires genuine comparison data |
| AI-generated mass content | No unique value, E-E-A-T failure |

## Title Tag Requirements

This file is the one home for title and description lengths. The numbers are
display heuristics, not limits: Google says there is "no limit on how long a
`<title>` element can be" and no limit for a meta description, and cuts both to
fit the device width
([title links](https://developers.google.com/search/docs/appearance/title-link),
[snippets](https://developers.google.com/search/docs/appearance/snippet), checked 2026-12-22).
Say "may be truncated in results", never "too long for Google".

| Aspect | Guideline |
|--------|-------------|
| Usual minimum length | 30 characters |
| Usual maximum length | 60 characters |
| Primary keyword | Near the beginning |
| Brand name | At end (if included) |
| Uniqueness | Each page must have unique title |

### Good Examples
- "Emergency Plumbing Services in Austin | ABC Plumbing"
- "How to Fix a Leaky Faucet: Step-by-Step Guide"
- "Enterprise SEO Software | Comprehensive Platform"

### Bad Examples
- "Home" (too short, not descriptive)
- "Best Plumbing Services for All Your Plumbing Needs in Austin Texas and Surrounding Areas" (too long)
- "ABC Plumbing - Plumbing - Plumber - Plumbing Services" (keyword stuffing)

## Meta Description Requirements

| Aspect | Guideline |
|--------|-------------|
| Usual minimum length | 120 characters |
| Usual maximum length | 160 characters (Google often writes its own snippet) |
| Call-to-action | Include compelling CTA, written for this page |
| Primary keyword | Include naturally |
| Uniqueness | Each page must have unique description |
| Not a title restatement | Must not open by repeating the title tag verbatim |

> **Templated metadata gate.** "Unique per page" is necessary but not
> sufficient: many descriptions can each be unique strings while all sharing
> one generated shape. Opening with the page title and closing on a stock CTA
> ("Try it free now.", "Start free!") is that shape, and duplicated or
> templated metadata site-wide is a documented content-quality problem even
> when the body copy is entirely original; this heuristic check does not
> claim any specific Google ranking or spam update targeted this pattern.
> Check with
> `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run metadata_template.py --pairs-file <file> --json`.
> The CTA requirement above means a CTA written for this page, not one
> appended to every page by a template.

## Image Alt Text Requirements

| Aspect | Requirement |
|--------|-------------|
| Required on | All non-decorative images |
| Length | 10-125 characters |
| Content | Describe the image content, not "image" or filename |
| Keywords | Include naturally where relevant |
| Decorative images | Use `alt=""` or `role="presentation"` |

### Good Examples
- "Professional plumber repairing kitchen sink faucet"
- "Red 2024 Toyota Camry sedan front view"
- "Team meeting in modern office conference room"

### Bad Examples
- "image.jpg" (filename, not description)
- "plumber plumbing plumber services" (keyword stuffing)
- "Click here" (not descriptive)

## Internal Linking Guidelines

The numbers are this plugin's own check to look at, not a target. Google names no
ideal number of links for a page ([link best practices](https://developers.google.com/search/docs/crawling-indexing/links-crawlable),
page dated 2025-12-10, checked 2026-12-25).

| Page Type | Usual internal links |
|-----------|----------------------|
| Blog post (1,500+ words) | 5-10 internal links |
| Service page | 3-5 internal links |
| Category page | Links to all child pages |
| Product page | 2-4 internal links |

### Anchor Text Rules
- Use descriptive anchor text (not "click here")
- Vary anchor text (don't always use exact match keywords)
- Link to relevant, related content
- Ensure no orphan pages (every page linked from at least one other page)

## Content Freshness Signals

There is no fixed clock. Google's rater guidelines (section 9.4, see `eeat-framework.md`):
"Updating a page often does not make a page High Quality." A review may find nothing to change.

| Content Type | Update when |
|--------------|------------------|
| News/current events | the story develops |
| Blog posts (evergreen) | a fact, source or screenshot is out of date, or searchers now want something else |
| Product pages | specs, price or stock change |
| Service pages | the offer, price or area changes |
| Company info | it changes |

### Required Elements
- Publication date visible (for articles/blogs)
- Last updated date (only when the content really changed; a new date on old
  content is a fake date, see `eeat-framework.md`)
- An old page that is clearly dated and not meant to be updated (news archive,
  event report) needs no refresh
- Changelog for major updates (optional but good)
