# Judging a Google update

The one procedure for "did an update hit us?". Rules marked **Google** come from its
[core updates page](https://developers.google.com/search/docs/appearance/core-updates) and
[stay informed page](https://developers.google.com/search/docs/ranking/stay-informed), both
dated 2026-12-01, read 2026-12-23.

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

## 3. Advise with care

- **Google:** a small drop (position 2 to 4) means there is no need to take drastic action.
  A large, lasting drop needs a look at the whole site, not only at single pages.
- **Google:** avoid "quick fix" changes, such as removing a page element because somebody
  heard it was bad for SEO.
- **Google:** "Deleting content is a last resort", only when the content cannot be saved.
  Propose improving or merging first, and never put mass deletion in an action plan as a
  reaction to an update.
- **Google:** some changes work in days, others can take several months. Promise no date.
- To report a problem to Google, use the update's `hashtag` in
  [submit feedback](https://developers.google.com/search/docs/ranking/submit-feedback).
