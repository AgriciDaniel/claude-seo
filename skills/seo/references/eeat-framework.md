# E-E-A-T Evaluation Framework

**Contents:** Overview; YMYL (Your Money or Your Life); Experience (claude-seo internal scoring weight: 20%); Expertise (claude-seo internal scoring weight: 25%); Authoritativeness (claude-seo internal scoring weight: 25%); Trustworthiness (claude-seo internal scoring weight: 30%); Main Content Quality

**Current edition of the Search Quality Rater Guidelines: December 10, 2026**
(189 pages, [PDF](https://guidelines.raterhub.com/searchqualityevaluatorguidelines.pdf),
checked 2026-12-22). This file is the one home for the edition and for the
section numbers; other files link here.

## Overview

E-E-A-T = **E**xperience, **E**xpertise, **A**uthoritativeness, **T**rustworthiness

**Trust is the most important member of the family** (Google's own wording);
Experience, Expertise, and Authoritativeness support the assessment of Trust.
E-E-A-T is a **concept in the Quality Rater Guidelines**, not a direct ranking
score; it informs the core ranking and helpful-content systems.

> **No "watershed" framing.** Google never characterized the December 2025 (or
> any 2026) core update as "extending E-E-A-T to ALL competitive queries," and
> never published per-industry traffic-drop percentages. Those figures and the
> "watershed" narrative are third-party SEO-blog interpretation; do not assert
> them as Google fact. Google's announcements describe a broad core update in
> general words only: "a regular update designed to better surface relevant,
> satisfying content for searchers from all types of sites" (quoted by
> [SER](https://www.seroundtable.com/google-november-2026-core-update-42504.html), read 2026-12-23).

> **Continuous core updates.** Google now documents (changelog 2025-12-09) that
> it continually makes **smaller, unannounced core updates** between the major
> ones, so content improvements can lift rankings without waiting for the next
> major update. Treat helpful-content evaluation as always-on.

## YMYL (Your Money or Your Life)

Topics requiring the **highest** E-E-A-T standards (E-E-A-T applies broadly, but YMYL carries the highest bar):
- **Health or Safety**: physical, mental and emotional health, and any form of safety, also online
- **Financial Security**: a person's ability to support themselves and their family
- **Government, Civics & Society**: groups of people, issues of public interest, trust in public institutions, elections and voting
- **Other**: topics that could hurt people or the welfare of society

These are the four groups in section 2.3. News and law are not groups of their
own: ask which of the four a legal or news page touches. YMYL is a spectrum, and
the guidelines say most topics are not YMYL.

## Experience (claude-seo internal scoring weight: 20%)

First-hand knowledge and personal involvement with the topic.

### Signals to Check
- [ ] Author has demonstrable first-hand experience with the topic
- [ ] Content includes original photos, screenshots, or data
- [ ] Case studies or real-world examples with specific details
- [ ] Personal process documentation or methodology descriptions
- [ ] Before/after results or outcome data
- [ ] First-person narrative with details a reader can verify

### Scoring
- **Strong**: Multiple first-hand experience signals, original content
- **Moderate**: Some personal experience evident
- **Weak**: Generic information, no personal touch
- **None**: Copied or generic content with no sign of first-hand knowledge

## Expertise (claude-seo internal scoring weight: 25%)

Formal qualifications, training, and demonstrated knowledge.

### Signals to Check
- [ ] Author credentials relevant to topic (bio, certifications)
- [ ] Technical accuracy and depth appropriate for audience
- [ ] Claims supported by evidence or sources
- [ ] Specialized vocabulary used correctly
- [ ] Up-to-date with current developments in the field
- [ ] Byline with author name and credentials visible

### Scoring
- **Strong**: Verified credentials, deep technical accuracy
- **Moderate**: Demonstrable knowledge, some credentials
- **Weak**: Surface-level information, no credentials
- **None**: Factual errors, misinformation

## Authoritativeness (claude-seo internal scoring weight: 25%)

Recognition by others as a go-to source.

### Signals to Check
- [ ] Site recognized as authority in its niche
- [ ] Author recognized as expert (external citations, speaking, publications)
- [ ] Content cited by other authoritative sources
- [ ] Industry awards, certifications, or accreditations
- [ ] Consistent publication history in the topic area
- [ ] Featured in reputable media outlets
- [ ] Professional affiliations

### Scoring
- **Strong**: Widely recognized authority, cited by others
- **Moderate**: Growing recognition, some external validation
- **Weak**: No external recognition
- **None**: Negative reputation, known for misinformation

## Trustworthiness (claude-seo internal scoring weight: 30%)

The most important factor, overall reliability and transparency.

### Signals to Check
- [ ] Clear contact information (physical address, phone, email)
- [ ] Privacy policy and terms of service
- [ ] HTTPS with valid certificate
- [ ] Transparent about who creates content and why
- [ ] Authors are real. Invented names, AI-generated headshots or false credentials that make content look written by human experts are "a form of deception" ([Google](https://developers.google.com/search/docs/fundamentals/creating-helpful-content), page dated 2026-10-05, checked 2026-12-22). Report what you can see (no trace of the author elsewhere, the same photo under two names) and ask the owner; never state that a person is fake without proof
- [ ] Customer reviews and testimonials
- [ ] Corrections and update history visible
- [ ] No deceptive practices (hidden ads, clickbait)
- [ ] Secure payment processing (for e-commerce)
- [ ] Return/refund policy visible

### Scoring
- **Strong**: Full transparency, verified business, positive reputation
- **Moderate**: Good trust signals, minor gaps
- **Weak**: Missing key trust signals
- **None**: Deceptive practices, scam indicators

## Main Content Quality

Raters judge the main content by four attributes (section 3.2, also on Google's
[helpful content page](https://developers.google.com/search/docs/fundamentals/creating-helpful-content)):

| Attribute | Question |
|---|---|
| Effort | How much human work went into the content, or into the system behind it? |
| Originality | Does it offer something other sites do not have? |
| Talent or skill | Is it made well enough to satisfy the visitor? |
| Accuracy | Is it correct and, on YMYL topics, in line with expert consensus? |

The title is part of the main content. An exaggerated or misleading title is
evidence of Low quality (section 5.2).

### Rater Guidelines Sections to Cite

| Section | Subject | Rating it can lead to |
|---|---|---|
| 4.6.3 | Expired domain abuse | Lowest |
| 4.6.4 | Site reputation abuse | Lowest |
| 4.6.5 | Scaled content abuse, "no matter how they are created" | Lowest |
| 4.6.6 | Main content copied, paraphrased or AI generated **with** little to no effort, originality and added value | Lowest |
| 4.6.7 | How to determine if content is copied | method, not a rating |
| 5.2.2 | Large amounts of filler, or filler that hides the helpful content | Low |
| 5.2.3 | Mildly misleading content, for example clearly exaggerated product claims (new in December 2026) | Low |
| 9.4 | Outdated content (new in December 2026) | depends, see below |
| 12.7.6 | Multi-part queries (new in December 2026) | Needs Met, see `seo-sxo` |

Raters do not set rankings: "No single rating can directly impact how a
particular webpage, website, or result appears in Google Search".

### Outdated Content and Dates (section 9.4)

- A page that must be current (medical guidance, contact data, prices) and is
  old: report it. Old advice presented as today's advice can rate Low or Lowest.
- An old page that is clearly dated and not updated (news archive, past event,
  old paper) can still rate High. Do not ask for a refresh.
- "Pages with fake dates that trick readers into thinking old content is new"
  rate Low or Lowest. Compare the visible date, `dateModified` and the sitemap
  `lastmod` with what really changed.

### AI-Generated Content

Raters judge effort, originality and added value, however a page was made: "the
use of Generative AI tools alone does not determine the level of effort or Page
Quality rating" (section 4.6.6). Do not present an AI-detection guess as a
quality finding. Report these signs, whoever wrote the page:
- Generic phrasing without specificity
- No original insight, data or first-hand experience
- Factual inaccuracies
- The same structure repeated across many pages

Google asks for a manual fact-check of all AI-generated content before
publishing, and it "also applies to metadata like `<title>` elements, meta
description elements, structured data, and alternate texts for images"
([guide](https://developers.google.com/search/docs/fundamentals/using-gen-ai-content),
page dated 2026-12-01, checked 2026-12-22).

### Spam Policies (updated 2026-08-30)
- **Expired domain abuse**: Buying expired domains for their backlinks
- **Site reputation policy** ("parasite SEO"): third-party content published on a host site "mainly because of that host's already-established ranking signals" ([Google](https://developers.google.com/search/docs/essentials/spam-policies), read 2026-12-23). Low quality is not the test, third-party content alone is no violation, and first-party involvement alone does not clear it (2024-11-19). Enforcement differs by searcher region since 2026-08-30 (announced 2026-08-28): outside the EEA the pages may receive a manual action; for users within the EEA they may be categorized as separate from the main domain instead. Treat it as a policy risk everywhere, and do not promise a demotion-free outcome for EEA audiences either.
- **Scaled content abuse**: Mass-producing content without value, Google's policy now **explicitly** names "using generative AI tools or other similar tools to generate many pages without adding value for users" (also covers automated transformations like synonymizing/translating).
- **Back-button hijacking** (NEW, malicious practices): manipulating browser history (`history.pushState`/`replaceState`, including via third-party ad/library scripts) so users can't use the Back button. Announced 2026-04-13; **enforcement live since 2026-06-15** (manual actions + automated demotions).

### RSL 1.0 (Really Simple Licensing)
New machine-readable content licensing standard (December 2025) for AI training:
- Backed by: Reddit, Yahoo, Medium, Quora, Cloudflare, Akamai, Creative Commons
- Allows publishers to specify AI licensing terms
- Augments robots.txt for AI-specific permissions

Overall scoring guide and improvement recommendations by score: `eeat-scoring-guide.md`.
