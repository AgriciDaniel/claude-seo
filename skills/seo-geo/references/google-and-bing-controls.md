# Google and Bing AI controls, and wrong AI answers

Checked 2026-12-22. Pick the control by the owner's goal. Never recommend an
opt-out by default: it lowers visibility.

## Google: goal to control

| Goal | How to set it |
|---|---|
| Stay in Search, including AI Overviews and AI Mode, and allow training | Nothing: let Googlebot in, do not disallow `Google-Extended`, do not exclude the site |
| Stay in Search, leave AI Overviews and AI Mode | Search Console, "Search generative AI": exclude the site (all sites since 2026-08-31). It is not a ranking signal and not a training control |
| Stay in Search and AI Overviews, limit training and grounding in other Google AI products | `Disallow` for `Google-Extended` in robots.txt. It does not affect inclusion or ranking in Google Search |
| Leave the AI features and limit training | Both of the two rows above |
| Shorten the text used, or keep one passage out | `max-snippet`, `nosnippet` or `data-nosnippet`. These also stop direct input to AI Overviews and AI Mode, and they shorten ordinary snippets |
| Leave Search completely | `noindex` |
| Show paywalled content in AI features | Paywalled structured data with `data-nosnippet` or `max-snippet` |

Sources: https://developers.google.com/search/docs/fundamentals/gen-ai-controls
(updated 2026-11-24) and https://support.google.com/webmasters/answer/16908024.

## Bing and Copilot: page-level preferences

Microsoft replaces its use of `noarchive` and `nocache` for AI.

| Date | What changes |
|---|---|
| 2027-02-01 | Microsoft honours the new preferences. As soon as a site states one, `noarchive` and `nocache` are disregarded for it |
| 2027-03-01 | Microsoft stops reading `noarchive` and `nocache` for AI use. Publish the new preference by this date |
| 2027-09-30 | Last day of a temporary grounding preference recorded in Bing Webmaster Tools (it ends earlier when the page is recrawled) |

- **Training**: the `__usage_ai-training` group in robots.txt, for a site or a
  path (see `ai-crawlers.md`), or the page value `ai-training:disallow`.
- **Grounding** (use in AI answers), page level only:
  `<meta name="Bingbot" content="ai-grounding:disallow">` or the header
  `X-Robots-Tag: Bingbot: ai-grounding:disallow`. There is no site-wide form.
  `ai-grounding:disallowextended` keeps Microsoft's own products (Copilot, AI
  Mode, Microsoft 365) and stops only the grounding services it sells to others.
- A page-level training value overrides robots.txt. The default for both is
  Allow. An Allow does not lift a robots.txt block on Bingbot.
- Neither changes eligibility for Bing search. Disallowing grounding lowers
  visibility in Copilot answers.
- The temporary preference is open to sites that used the old tags on
  2026-12-15. Without it, such pages default to Allow for grounding after
  2027-03-01 until Bing recrawls them and finds the new value.
- `page_checks.py` reads the robots meta tags and `X-Robots-Tag` headers of a
  page. Use its result to find pages that still rely on the old tags, then ask
  the owner what they want for training and for grounding, separately.

Source: https://blogs.bing.com/search/ (post of 2026-10-30, "Your content, your
choice").

## An AI answer is wrong or credits the wrong site

Work through this in order (Google: "Attribution and factuality in Search
generative AI features", updated 2026-12-10,
https://developers.google.com/search/docs/fundamentals/gen-ai-attribution-factuality):

1. **Save the evidence**: the query, date, country, device, the answer text and
   its links. Answers change between runs.
2. **Is your own page wrong or unclear?** Fix the page, then request a recrawl.
   Only if it is urgent, use the Removals tool. It hides the page from all of
   Search for about six months, not only from AI answers.
3. **Is the page right and the answer wrong?** Use the Feedback link under the
   AI response. There is no guaranteed correction or deadline.
4. **Is a syndication partner credited?** Ask the partner to block indexing of
   the copy. A canonical tag on the copy is only a hint.
5. **Is a copied page credited?** The owner may file a copyright request. That
   is a legal decision for them, not for this audit.
6. **Should part of a page not be shown?** Use `nosnippet`, `data-nosnippet` or
   `max-snippet`.

## Measuring

- **Google**: the Generative AI performance report in Search Console shows how
  AI Overviews and AI Mode display the site (fields and limits: `seo-google`).
  The AI optimization guide adds the Insights report for trending query groups
  and impression share by topic, and how to identify Search traffic in logs.
- **Bing**: the AI Performance report in Bing Webmaster Tools (public preview
  since 2026-02-10) shows total citations, average cited pages, a sample of
  grounding queries and citations per page. Since 2026-06-16 it also previews
  Intents, Topics, Citation Share and Compare. The public API lists no method
  for it, so the owner has to open or export it. "Not provided" is not zero.

## Favorites (was Preferred Sources)

A reader can mark a site as a favorite in Google Search. Google shows a
"Favorite" badge and is more likely to show the site in Top Stories and as a
supporting link in AI Mode and AI Overviews, for that reader. Only a domain or
subdomain qualifies, and the Search generative AI control must allow use. The
button is an attribute, not a class: `<div google-favorites-btn></div>`, plus
Google's script. The older `google-add-preferred-source-btn` attribute still works. Own artwork must say "Add to
favorites". Source: https://developers.google.com/search/docs/appearance/favorites
(updated 2026-12-04, read 2026-12-23).
