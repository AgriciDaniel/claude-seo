# Judging a Google update

The one procedure for "did an update hit us?". Rules marked **Google** come from its
[core updates page](https://developers.google.com/search/docs/ranking/core-updates) and
[stay informed page](https://developers.google.com/search/docs/ranking/stay-informed), both
dated 2026-12-01, read 2026-12-23 and 2026-12-29. Section 4 is what SEOs saw, not Google's word.

## 1. Get the dates

`"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run seo_updates.py --since <yyyy-mm> --limit 0 --json`

- `date` is the announcement. The rollout began on `released` when that field is there.
- `freshness.stale`: the ledger may miss recent updates, check status.search.google.com.
- `shares_weeks_with`: another update ran in the same weeks. Name both and assign the change
  to neither. A date overlap is a hypothesis, never proof of cause.

## 2. Wait, then compare the right weeks

- **Google:** wait until the update is marked complete, then at least a full week more.
  `first_full_week_ends` gives the day. Before it, say "too early to judge".
- **Google:** compare that week with the week before the update started.
- **Google:** look at each search type on its own (web, image, video, news). Also compare overall web performance (which includes AI traffic) alongside its `--scope generativeAi` subset: major broad core shifts can move organic pages, AI Overviews, and AI Mode together. For sites serving UK users, check CMA conduct requirement notices and `googsrc=ai-uk` attribution rules where applicable.
- Run the same query for both weeks (and add `--scope generativeAi` for the AI subset):
  `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run gsc_query.py --domain <audited-domain> --type web --dimensions page --start-date <yyyy-mm-dd> --end-date <yyyy-mm-dd> --json`
- Check the known data errors in `${CLAUDE_PLUGIN_ROOT}/skills/seo-google/references/search-console-api.md`
  for those weeks first.
- SEOs report, not Google: since 2026-12-16 signed-out visitors meet a sign-in page past page 3
  of the results, so rank trackers may show old or no positions below 30
  ([SER](https://www.seroundtable.com/google-search-login-30-results-42783.html), read
  2026-12-23). Trust Search Console over a tracker for that time.
- **Google:** review the top pages and queries before and after. Name the pages that were most
  impacted and look at those first: which other pages now answer the searcher better?

## 3. Advise with care

- **Google:** a small drop (position 2 to 4) means there is no need to take drastic action.
  Google recommends not to change content that is already performing well. Correct wrong facts anyway.
- **Google:** a large, lasting drop needs a look at the whole site, not only at single pages, with
  the [self-assessment questions](https://developers.google.com/search/docs/fundamentals/creating-helpful-content).
  Suggest that somebody the owner trusts, unaffiliated with the site, answers them too.
- **Google:** avoid "quick fix" changes, such as removing a page element because somebody
  heard it was bad for SEO. Prefer changes that make sense for users and last.
- **Google:** "Deleting content is a last resort", only when the content cannot be saved.
  Our advice: propose improving or merging first, and never put mass deletion in an action plan as a
  reaction to an update. If an entire section was made for search engines and not for people, and
  cannot be saved, removing it can help the good content. The owner decides, not the audit.
- **Google:** some changes work in days, others can take several months. With no effect after a few
  months, it can mean waiting until the next core update. Google also makes smaller core updates
  all the time without announcing them, so improvements can show earlier. Promise no date and no
  result: there is no guarantee that a change has an effect.
- To report a problem to Google, a verified site owner uses `Submit Feedback` in Search Console with the
  update's `hashtag` ([submit feedback](https://developers.google.com/search/docs/ranking/submit-feedback),
  page dated 2026-12-03, read 2026-12-29). Google asks for: a snapshot of the performance report, the exact
  queries with country and language, your URLs next to the competing ones, when and how the URLs were hit,
  why the results fail searchers, and the effect on a UK market if there is one. It leads to no manual
  change for a single URL. A manual action is another case: its report in Search Console has its own review request.

## 4. What SEOs saw in 2026

Observations by two SEOs, not Google. Use them as questions for the audit, name the source, and
never as a Google rule or as the proven cause of a drop.

**November 2026 core update, Glenn Gabe** ([GSQi](https://www.gsqi.com/marketing-blog/twas-the-core-before-core-google-november-2026-core-update-analysis-case-studies/), 2026-12-01, read 2026-12-29):

- Core updates look at months of data. What a site changes a week or two before one will probably not count in it.
- First find out what kind of drop it is: quality problems, relevancy adjustments or intent shifts. If
  quality is the issue, improve the whole site instead of picking single changes.
- A new domain is no reliable way out. Most such moves he knows did not help or helped only for a while,
  and one site that had risen after its move fell with this update.
- Loaded FAQ blocks at the end of every page, which his detector rated as AI-written, are a pattern he
  has often seen with scaled content. Our advice: keep a short FAQ that answers real customer questions.

**November 2026 core update, Marie Haynes** ([Search Engine Journal](https://www.searchenginejournal.com/november-core-update-hit-scaled-and-commodity-content-patterns-from-30-sites/600622/), 2026-12-09, read 2026-12-29), over 30 sites:

- Many sites that lost had well-written articles that could stand unchanged under a competitor's logo.
  At quite a few of them the core service pages gained at the same time.
- Pages that gave the answer early tended to do well, and so did doctors and lawyers in their own field.
- Compare with the same weeks of the year before first, because a season can look like a drop or a gain.
- Some pages kept their positions and got fewer clicks. That is not a lost ranking: look at the results page before a rewrite.

**Falling out of the index, Glenn Gabe** ([GSQi](https://www.gsqi.com/marketing-blog/google-algorithmically-deindexed/), 2026-12-16, read 2026-12-29), at any time, not tied to a core update:

- Look at the Page indexing report over time. Many URLs that move from indexed to `Crawled - currently not indexed`
  or `Discovered - currently not indexed` are another problem than lower positions. He names quality and crawl budget as what to check.
