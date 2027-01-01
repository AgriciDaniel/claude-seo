# Machine-translation QA flag

Google's **enforceable** rule is the
[spam policy](https://developers.google.com/search/docs/essentials/spam-policies)
(page dated 2026-11-23). It names scaled content abuse, with this example:
"automated transformations like synonymizing, translating, or other obfuscation
techniques", where little value is provided to users. The method alone is not the
problem; many pages without added value are.

The Quality Rater Guidelines (**December 10, 2026 edition**, which replaced the
September 11, 2025 one) say the same to human raters. Section 4.6.5, updated in
January 2025, rates scaled content abuse Lowest, for example:

> "Using automated tools (generative AI or otherwise) as a low-effort way to
> produce many pages that add little-to-no value for website visitors as compared
> to other pages on the web on the same topic."

Raters do not set rankings. Quote the spam policy for risk and the guidelines for
quality.

In practice, machine translation that a human speaker reviewed and corrected is
low risk. Bulk output without review (invented terms, wrong gender or number
agreement, untranslated names) is the pattern to flag.

## Signals the seo-hreflang audit should surface

| Signal | Severity | Notes |
|---|---|---|
| Multiple `hreflang` alternates point to URLs whose content is identical except for header chrome | Critical | Indicates the body wasn't translated; just template wrapped. |
| `lang="xx"` attribute on `<html>` doesn't match the body language | High | Translation pipeline output without a final QA step. |
| Auto-translated `<meta name="description">` exceeding display heuristics (~160 Latin chars, ~70-80 CJK chars) | Medium | Likely truncated in results (display heuristic, not a hard limit); no human reviewer trimmed the translated snippet. |
| `lang` attribute is `auto` or missing entirely | Medium | Pages that don't declare their language confuse hreflang + AI crawlers. |
| Untranslated proper nouns or product names sprinkled in body | Low (heuristic) | Common MT failure mode; hard to detect automatically. |
| Schema.org `inLanguage` field absent or wrong | Medium | Multi-language audits should cross-check `inLanguage` vs. body. |

## What the audit should NOT flag

- Sites that have a few MT pages clearly labelled as MT (a
  human-translation-fallback pattern). That is not "many pages".
  Google has no written exemption for labelled MT, so do not claim one.
- Machine-translated UI strings: those are i18n, not "content".
- Content with `lang="auto"` if the audit can't fetch a fallback
  signal (be conservative; don't claim what we can't verify).

## Cross-skill delegation

- For per-page hreflang validation, stay inside `seo-hreflang`.
- For broader scaled-content scoring (entropy of translated pages,
  AI-pattern detection in body), defer to `seo-content` via
  `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run content_quality.py`.
- For "is this translated by Google's own auto-translate widget"
  detection, look for the `.goog-te-banner-frame` iframe. There is **no
  per-mechanism exemption**: in June 2025 Google removed the
  robots.txt-blocking guidance for auto-translated pages, and auto/AI-
  translated content is now judged **case-by-case on user value**. Use
  page-level `noindex` for low-value translated pages, not sitewide blocks;
  the widget also produces poor passage-citability.

## Primary sources

- Quality Rater Guidelines, December 10, 2026 (189 pages): https://guidelines.raterhub.com/searchqualityevaluatorguidelines.pdf (the services.google.com hsw-sqrg.pdf file is the 36-page 2023 Overview, not the guidelines)
- Spam policies, scaled content abuse: https://developers.google.com/search/docs/essentials/spam-policies

Last verified: 2026-12-22.
