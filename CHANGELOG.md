# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.1.0] - 2027-01-02

This version has breaking changes, although only the second number moves. Paid, public and
deleting actions now stop until a person approves a plan, so unattended jobs that relied on them
will stop too. Read "Breaking changes" before you update. Everything else is fixes and audit
updates, and the 143 outside facts in `data/facts.json` were checked at their sources on 2026-12-22 to 2026-12-29.

### Breaking changes

- **Approval gate.** Google Natural Language, IndexNow, the Google Indexing API, image generation,
  `/seo publish`, and the reset and delete commands write a plan, exit with code 3 and do nothing.
  The DataForSEO merchant script does the same, unless the call fits a daily budget that a person
  approved. A person approves the plan in Claude Code's prompt or in their own terminal window. An
  approval counts once, for exactly that plan, and the plan ends 15 minutes after it was written. No
  flag, variable or chat message replaces it. It stops a mistaken agent, not one that is told to get past
  it; `SECURITY.md` says what that means for allow lists, bypass mode and auto mode. `--confirm` is gone
  from the reset and delete commands.
- **DataForSEO budget.** On a plugin install, calls over MCP ask, unless they fit a daily budget that a
  person approved with `dataforseo_costs.py config`. A call over the daily limit is blocked, and a call
  without a known price asks and counts as the dearest call of its size, however its address is written.
  An address that is not DataForSEO's is blocked. Script installs have no hook that can ask. Existing budgets count
  as not approved until you do that once. The variable `CLAUDE_SEO_DATAFORSEO_APPROVED` has no effect
  any more.
- Firecrawl calls that use credits ask, for a server named `firecrawl` or `firecrawl-mcp`.
  Where nobody can answer a prompt (`claude -p`, bypass mode), calls that would ask are blocked.
- `/seo publish` starts only when you ask to publish, by name or through the `seo` skill, and pushes
  only through the new `publish_pr.py`, which takes one post and its images and refuses every other
  file, such as a CI workflow. It lists the files from the commit that the server names as its default
  branch, so it stops without a connection or when your local copy is behind. It also stops when
  your Git settings would replace the address of `origin` once more (`url.*.insteadOf`,
  `pushInsteadOf`), and when the server names no default branch. The push runs none of your Git hooks,
  and the plan says so if you have a `pre-push` hook. A post or image that is kept in Git LFS is
  refused, because LFS uploads through that hook: push that branch by hand. `SECURITY.md` names the Git
  settings that the script trusts. In a CMS it creates drafts only; you
  publish them there.
- **Images.** The `nanobanana-mcp` server is retired, because it can only call models that Google
  shut down on 2026-06-25. Run the banana installer once: it moves your key to
  `~/.config/claude-seo/banana.json` and removes the old entry. `setup_key.py` replaces
  `setup_mcp.py` and `validate_setup.py`. No Google image model has a free tier.
- **DataForSEO extension on a plugin install.** Run its installer once. It moves the skill and agent that
  older releases copied to `~/.claude` into a backup folder there, so the plugin's own are used. Until
  then the old copies stay active.
- The Unlighthouse and Matomo installers stop on a plugin install and say that they need a script
  install. Unlighthouse reported success there before, and its skill could not run.
- `dataforseo_merchant.py sellers` takes product ids, not a keyword. Amazon needs a language code with
  a country, such as `en_US`.
- **Matomo.** `totals.unique_visitors` is the real count for the period, or null with a note. The
  old sum of daily visitors, which counted people more than once, is `daily_unique_visitors_sum`.
- Product markup without a price or a currency, with price 0, or with a price or currency Google cannot
  read (`1,299.00`, `$`, an unfilled template) now fails validation. ClaimReview is a warning instead
  of a critical error. Related products and vehicles in correct markup no longer fail.
- `keyword_planner.py` needs the Google Ads permission: sign in again with
  `google_auth.py --auth --ads --creds <client file>`. It no longer needs a developer token.
- **Saving results.** `--output` of `fetch_page.py`, `render_page.py` (also `--json-ld-output`),
  `crawl_site.py`, `keyword_discover.py`, `drift_report.py`, `product_matrix.py`,
  `content_humanize.py` and `agentic_fix.py` is stricter, because the saved text can come from a
  stranger's page. These commands worked before and now stop with exit code 2:
  - a file that exists already, for example `content_humanize.py draft.md -o draft.md` or a repeated
    job: add `--overwrite`;
  - a folder outside the current and the temporary folder, for example `-o ~/reports/x.html`: change to
    that folder first;
  - a name without a data ending (`.html`, `.json`, `.md` and so on, depending on the script), or one
    that other tools run or follow, such as `package.json`, `mcp.json`, `settings.json`,
    `requirements.txt` (also `dev-requirements.txt` and `.txt` files below a `requirements` folder), or
    `CLAUDE.md`, `AGENTS.md`, `AGENT.md`, `GEMINI.md`, `CODEX.md`, `QWEN.md`, `CRUSH.md`, `WARP.md` and
    `SKILL.md` with their variants, such as `AGENTS.override.md`;
  - a folder that tools load from, such as `.git`, `.claude`, `.github` or `~/.bashrc.d`, also when it is
    the current folder or `TMPDIR`; any other hidden folder below the current one; a link; or an
    `index.html` that exists already;
  - a file in the temporary folder when `TMPDIR` names a hidden folder outside `.cache`, `.local`, `.tmp`
    and `.var`.

  The output folder of `google_report.py`, `shopify_crawl.py` and `unlighthouse_run.py` must also be in
  the current or the temporary folder and not hidden; `capture_screenshot.py` takes the
  current folder and your home directory. `audit_score.py --write` changes only a `.json` or `.jsonld`
  file in the current or the temporary folder.
- The plugin needs Claude Code 2.1.336 or newer (3.0.1 asked for 1.0.33). Older versions ignore the
  setting that blocks a paid call when its guard cannot start or miss later hook fixes.

### Removed

- **seo-cockpit is no longer offered here.** This repository now holds one plugin, because Claude Desktop
  had trouble with two (#344). If you installed seo-cockpit, Claude Code switches it off after your next
  marketplace update, without an error. To delete the leftover copy, run
  `claude plugin uninstall seo-cockpit@agricidaniel-claude-seo`. You lose `/seo-cockpit`, `/seo-spend`,
  `/seo-doctor`, the live audit line and economy mode. Claude SEO works as before, with its own budget and
  approval steps for paid calls. For your DataForSEO spend, ask for the summary of `dataforseo_costs.py`.
- `parasite_risk.py`, `domain_history.py` and `analyze_visual.py`: no command used them, and the first
  two gave wrong advice.
- `/seo flow sync` and `sync_flow.py`. The prompts now change only with a release.
- The DataForSEO field config, which the pinned server refuses.
- Two internal documents, and the second copy of the image references.

### Added

- `scripts/approval_gate.py` and `scripts/publish_pr.py`.
- `audit_score.py`: the SEO Health Score counts measured categories only, is labelled partial, and
  names its coverage. Built on work by Vivek-Chaudhari30 (#526).
- `geo_grid.py`: grid points, zoom and summary of a map grid come from a script. Reported by
  haruntekin89 (#321).
- Search Console clicks from AI features (`gsc_query.py --scope generativeAi`), GA4 by channel, up to
  40 weeks of CrUX history.
- `page_checks.py` reports the Bing preferences for AI training and grounding that a page sets, which
  Microsoft enforces from 2027-02-01.
- An opt-in `--user-agent` for the crawler, for sites you may audit, and a warning when pages come
  back as empty shells. Reported by gregory-symf-debug (#571) and SanderYaz (#575).
- `page_checks.py` names an article that does not allow large image previews (`image-preview-not-large`), which
  Google Discover needs for a large image. That makes 50 checks.
- `data/facts.json`: 143 outside facts, each with its source, the day it was last checked there, and
  the day to look again. A weekly CI job turns red when that day has come for one of them. It opens no
  source: a person does that and corrects the files. Facts outside this list carry their own date.
- `evals/`: eight cases for `claude plugin eval`.

### Changed

- **A robots.txt that answers 429 stops the crawl of that domain.** `crawl_site.py` read "too many
  requests" as "no rules" before and went on. Now it stops and gives the reason, as Google does with a server error.
- **A crawl counts as partial when a page answers 401 or 403,** and its orphan pages as
  unverified. The same holds when the robots.txt of a second domain fails (`robots_failed_origins`).
- `gsc_inspect.py` stops a batch at the first 429. `total` is the number of addresses it inspected.
- `google_report.py` puts the report type into the name of an Excel file and gives a second file a number
  instead of overwriting the first.
- `product_matrix.py` refuses a CSV with a broken quote. A unit in the header of one file no longer
  applies to the others, and a price range with one end stays text ("from 99 EUR").
- `content_humanize.py` leaves indented Markdown code alone.
- `image_duplicates.py` counts only pages and images that answer with HTTP 200, and it leaves out
  decorative images that have alt text.
- `verify_backlinks.py` says `error`, not `link_removed`, when a page was too large to read to its
  end and the link was not in the part it read.
- Image presets with a name outside letters, digits, `_` and `-` are refused. Before, the name was changed.
- **Faster.** Image checks and PageSpeed run several requests at once. The backlink check waits for
  several sites at the same time; it follows a redirect at once and pauses before its next
  request there. `google_report.py`, `render_page.py`, `ga4_report.py` and `gsc_query.py` start faster.
- **"Top 3 share" replaces "SoLV"** in the Maps skill, its agent and `geo_grid.py`. The number is the
  same. The output has it as `top3_share`, and `solv` stays as a second name for your saved files.
- **Shorter skills.** `seo-publish`, `seo-local`, `seo-google` and `seo-hreflang` name their safety, cost
  and approval rules first. Long tables and examples are in reference files.
- **Google updates.** The ledger has the day a rollout really began (`released`), so the December 2026
  core update shows December 2 and not only its notice of November 24, and its hashtag. `seo_updates.py`
  names other updates in the same weeks (`shares_weeks_with`) and the first day with a full week of data
  (`first_full_week_ends`). One new reference holds the procedure: wait a full week, compare with the
  week before the start, no quick fixes, deletion last, what to do when nothing improves, and what a report to
  Google needs. A section of its own has what two SEOs saw in 2026, also in the November core update, marked as
  not from Google. Also new: the `googsrc=ai-uk` address parameter
  and a check for outdated facts on YMYL pages.
- **The plugin needs Claude Code 2.1.336 or newer** (3.0.1 asked for 1.0.33). Later releases repaired
  hooks that ask before an action, and the plugin relies on those. The install guide names each release.
  `plugin.json` now states the version as `engines`: Claude Code 2.1.323 to 2.1.335 do not install, update
  or load this release, and 2.0.15 to 2.1.75 reject its manifest. Run `claude update` first. 2.1.76 to
  2.1.322 do not check the version.
- **soupsieve 4.1.6 in the lockfile**, up from 4.1.3, for Python 3.11.5 and newer. Both have the fixes for
  the three open advisories. Python 3.11.0 to 3.11.4 stays on 2.10, which does not: every fixed release
  needs 3.11.5. No script here gives a CSS selector to BeautifulSoup, so the advisories do not reach this
  plugin. You do not need to run `/seo setup` again.
- **The tests of the PDF page check run in CI.** Two tests were skipped in every run, because no job
  installed pypdf. One CI job now does, at 7.4.0. The plugin itself does not need it, and nothing changes
  in your install. That job fails if one of the two is skipped again. A new test fails when a test file
  names an optional package that no CI job installs for it.
- **The upgrade from a real release is tested in CI.** The test that installs 2.7.1, 3.0.0 and 3.0.1, upgrades and
  uninstalls was skipped in every CI run, because no job had the release tags. One job (Linux) now fetches
  these three tags and fails if the test is skipped. A new test fails when a test can skip on a release tag
  that no CI job fetches for it, and a step that can be skipped or whose failure is ignored does not count.
  Nothing changes in your install.
- **Long reference files name their sections at the top,** so an agent that reads only the start knows what follows.
- **More facts with a re-check date.** `data/facts.json`: 143 outside facts. Each row has its
  source, the day it was last checked there and the day to look again.
- Skill descriptions are less than 40% of their old length, so Claude Code drops fewer of them when
  you have many skills. `/seo publish` is started through the `seo` skill.
- An audit runs at most 10 agents at the same time, and works without agents on sites with 10 or fewer
  pages.
- `/seo flow` uses one prompt with the stage as input instead of 38 copies.
- `/seo maps`: the geo-grid, live profile and live reviews need DataForSEO server 3.x, which you
  install yourself. The server our installer adds has only business listings, and the skill says so.
- Most prices, limits and other dated facts moved from the skills to reference files with their source.
- Word counts are planning numbers, not minimums. Text length no longer adds points to the content
  score.
- hreflang: an incomplete return mesh is Low and a missing self-reference is High. Both were Critical.
- Geo-grid maps use a wider zoom. Do not compare them with older grids.
- `ucp_check.py` no longer follows redirects for the profile.
- PostHog is registered read-only. Remove and add the server again to change an existing entry.
- `seo_updates.py` warns after 14 days instead of 30, and whenever an update is still running.
- AI image labels use the official `http://` identifier. Old labels stay valid.

### Fixed

- **Keyword Planner months.** `keyword_planner.py ideas` gave every month of `monthly_volumes` one number too
  high, so December came out as 13. Months are now 1 to 12, and `null` when Google names none. Results saved
  earlier are off by one.
- **Full audit.** The brief for the specialists let them write two files only, although three must also
  save schema, a CSV or screenshots. It now allows the files each agent names, gives the finding shape
  and says to fetch one request at a time. `/seo shopify` named step numbers of the audit that skipped
  the specialist checks. A signed Shopify crawl now has one place, `raw/shopify/`, and
  `keyword_discover.py` reads its `pages.jsonl`; a crawl file without a page list is an error now, not
  zero keywords. The audit saves 3 to 5 sample pages once for all agents.
- **WebSearch is not Google's results page.** `/seo sxo` and `/seo cluster` asked it for ads, People Also
  Ask, related searches and AI Overviews, which it does not return. Those are now "not measured" unless
  DataForSEO or the user gives them, and a plan names its source.
- **Retired markup.** `VehicleListing`, `EstimatedSalary`, `LearningVideo` and `CourseInfo` are names of
  Google features, not schema.org types, so the check never found real pages. The messages say so now,
  the reference names the markup those features read, and `OccupationAggregationByEmployer` is found. Car
  dealers are no longer told that `Car` with `Offer` replaces it. Dates of certification, Education Q&A,
  PerformingArtsEvent and forum markup are corrected.
- **Lines that said "Google says".** Author pages on YMYL pages are our advice, not a Google rule.
  Google's page experience page does not call HTTPS a ranking signal. The site reputation policy is about
  using the host's ranking signals, not about low quality, and first-party staff does not clear it.
  Doorway abuse is a spam policy, not an algorithm. File names are a light clue for images. The generic
  plan no longer proposes `llms.txt`.
- **Local SEO facts.** The Whitespark table has the real shares of all eight factor groups. Corrected:
  links 24% of local organic, 80% of consumers for businesses that answer reviews, about 32% as many
  businesses in the new local packs (not 32% fewer), three Google Post types, `Physician` for doctor
  markup, owners of FindLaw and Redfin. Own ratings are no longer a recommended LocalBusiness property.
  The "18-Day Rule" and "Magic 10" are single cases now. Numbers without a source are removed or marked.
- **Seven third-party numbers say what their page says.** Read again on 2026-12-24: Search Atlas' 55.2% is a
  weight in its model, not a share of variance. Bruce Clay's 50% and Webstix' 43% are not studies. The client
  with the 18-day gap is not part of Sterling Sky's study. Ahrefs' 0.664 against 0.218 is for AI Overviews
  only, and its 86% is an average similarity. Seer's 35% is not local and no proof of a cause.
- **Google API output and references.** `pagespeed_check.py` prints only LCP, INP and CLS under Core Web
  Vitals; ad, connection and other metrics have their own heading. `gsc_query.py` warns when device is
  asked for the Discover AI report, which has none. Corrected: PageSpeed's default strategy (desktop),
  `countryId` for ISO codes, Indexing API error 403 against 429, entity sentiment, 1,091 content
  categories, the end of ECT, and YouTube's quota error. New: CrUX ad metrics, the GA4 Generative AI
  pages report, YouTube's two changes to view counts.
- **AI search and agent checks.** `agentic_check.py` now tests Googlebot, Bingbot, Applebot,
  DuckAssistBot and 15 more bots, so a blocked Googlebot is reported; it also reports a robots.txt
  over Google's 500 KiB limit. Its llms.txt notes follow v2.1 of the proposal: subheadings in the top
  section are fine, a `Base URL:` line is used, the notes `heading-in-details` and
  `optional-heading-variant` are gone. `agentic_fix.py --training-preference` warns that Microsoft then
  disregards `noarchive` and `nocache`. `indexnow_submit.py` refuses keys with characters that IndexNow
  does not allow. Corrected study figures, the Favorites button, Google-Extended's scope and the ARD
  version.
- **PHP, Matomo and Gmail facts.** The PHP table lists all 14 critical advisories of October to December
  2026 (one is rated 9.3) and says that PHP 8.2 support ends on 2026-12-31. The Matomo setup no longer
  leads to a token with admin rights. `schema_generate.py` names the fields that Gmail requires for
  flights, events and trains, which it had listed as unknown or incomplete.
- **No fixed update clocks and no safe word count.** Eight files told the user to review pages quarterly or
  yearly, or called glossary pages safe with 200 words. They now say what has to change before a page
  needs an update, as the rater guidelines and the rest of the plugin do.
- **Docs promise what the skills do.** Corrected in `docs/COMMANDS.md`: rating markup on comparison
  pages, the size of a keyword cluster, review sources, and what drift monitoring compares. Install
  requirements stand beside the install commands, and troubleshooting covers plugin installs. A stopped
  audit agent is resumed once before its result counts as partial.
- **UCP entry versions and missing schema types.** `ucp_check.py` reports a `dev.ucp.*` entry whose
  version differs from its profile (UCP 2026-08-25 and later). The schema lists now have Recipe, Movie,
  VacationRental, EmployerAggregateRating, MathSolver and paywalled content, with Google's conditions.
- **DataForSEO's real limits are stated.** With the pinned server 2.8.10 a SERP call with depth 100
  returns about 10 results, because the tool also sends `max_crawl_pages` 1. The cost table no longer
  lists three merchant tools that this server does not have. Requests and prices are unchanged.
- **The docs name the state of the DataForSEO server.** The extension README and the MCP guide say that the
  skills use 2.8.10, that DataForSEO marks 2.x as deprecated, and that the move to 3.x comes later
  (vendor pages read 2026-12-24). The pinned version is unchanged.
- **A WebSearch position is never shown as a ranking.** WebSearch does not return Google's results. The
  audit data check now rejects values such as "Observed #4 (WebSearch)", which it accepted and suggested
  before, in ranking fields and in any text. The PDF, HTML and Excel reports print "Not measured" for it and
  say why. With `--skip-validation` a rank from a source the check does not know, such as Ahrefs, is shown
  with "source not verified" and its name. A row without data used to say "Not ranking". Older `audit-data.json` files with such a value need it set to `null` before a new report.
- **Two Google quotes are complete again.** The scaled content policy and the announcement of broad core
  updates were quoted with words missing and no mark for it. The text also no longer calls that
  announcement Google's only description of core updates.
- **Hidden YouTube numbers are no longer shown as 0.** A like, comment or subscriber count that YouTube
  does not send is now `null` in the JSON and "not given" in the text output. A script that adds these
  numbers must expect `null`.
- **Reports say when Google's data is unfinished or cut.** `gsc_query.py` names the first day or hour
  that is still being collected, and the PDF report repeats it. `ga4_report.py` warns when Google
  Analytics put rows together as "(other)", withheld rows with few users, or cut the data.
- **The Natural Language plan names a doubt about its price.** Google's page prints $1.00 under "Price
  per 1,000-character unit". The plan you approve now says that this can be read as 1,000 times its
  limit, and why the script does not.
- **Three reference pages are complete.** The setup guide says that a Google sign-in in status "Testing"
  ends after 7 days. The list of Search Console data errors has the missing job listing, bulk export and
  FAQ entries. The Cloudflare notes say that "Disallow AI Training" writes robots.txt rules only with Bot
  Preference Sync on.
- **A quote by John Mueller was not his.** `llmstxt-evidence.md` put "a dead end" in quotation marks as
  his words on llms.txt; they are those of Search Engine Journal. The file now quotes what he said, with
  the article. The quote on Markdown pages has its source too.
- **Setup says what it does and stays in its own folder.** `/seo setup` prints a line before each slow step
  and no longer fills pip's shared cache with about 165 MB. The README now names the download (about
  500 MB), the disk space (about 1.5 GB), the time, and which Python setup picks. It also lists each folder
  that stays after an uninstall; before, it left out the largest one. The audit and page skills now give
  `page_checks.py --file` the `--base-url` it needs.
- **The DataForSEO price shown before your yes was too low in three cases.** The budget guard did not read
  `block_depth`, so 200 YouTube results showed $0.002 and cost $0.02. It did not read `max_crawl_pages`, so
  7 Google pages showed $0.004 and cost up to $0.016. On server 3.x, `noAiMode: true` without `limit`
  returns up to 700 rows from `keyword_ideas` and 1,000 from `top_searches`; the guard counted 100. All three
  are in the price now, for server 2.8.10 and 3.x where the field exists, and in the spend log. A size the
  guard cannot read counts as the highest value. In a request with several tasks, a task without `limit` is
  no longer counted at the smaller `limit` of another task. No paid call was made to test this.
- **The DataForSEO price counts every task of a request.** Tasks written as an object with ids, as in the
  vendor's Python examples, counted as one task without a size: two YouTube tasks with 200 results each
  showed $0.002, now $0.04. Tasks in a `tasks` list of a 2.x tool counted without their sizes. Options that
  raise the price are found in each task too, also when lists and objects hold each other. A request nested
  more than 20 levels deep is refused. Prices of single tasks as documented and of plain lists sent to
  server 3.x are the same. `dataforseo_costs.py check` and `estimate` have `--no-ai-mode` for requests with
  `noAiMode`, and their help names every size field.
- **DataForSEO's new LLM Mentions paths have a price.** The 15 paths that the vendor's docs list now, such as
  `search_mentions`, cost $0.10 plus $0.001 per row; before, they were unknown to the price table.
  An older saved configuration no longer switches off a built-in ask.
- **A DataForSEO call without a known price no longer shows one.** It always asked, but with "~$0.0500", a
  placeholder. It now says that the price is not known. A URL with a capital host or `:443` has its price now.
- **The free Google Trends category list has its documented path**, `google_trends/categories` without `/live`.
- **Hreflang and canonical URLs.** Hreflang on canonical URLs only is a recommendation now, not a Google rule.
- **Drift runs only when you start it.** `/seo drift` says that it has no scheduler.
- **No "within days" in the drift rules.** Google acts after the next crawl; the rules link its pages.
- **3 to 5 internal links per 1,000 words** is a check to look at, not a target, in `/seo content` and `/seo programmatic`,
  as are the link numbers in `/seo local` and the quality gates.
- Setup, doctor and all commands ignore another plugin's data folder. If your setup was in one, run
  `/seo setup` once. Other updates from 3.0.0 need no new setup. Reported by agerescue (#578, #579).
- A refused second setup no longer breaks the first one. Reported by jonxsong (#558).
- Setup works when Python is a link made by uv.
- The crawler no longer stops early on sites with many blocked links, and says when a limit was hit,
  also when a page was over 10 MiB and read only in part (`pages_cut`).
  Reported by chrisballam (#615), with a fix idea by ducnt3 (#616). A sitemap that could not be read,
  or was cut at a limit, no longer passes as a complete crawl. A site whose robots.txt keeps our
  crawler out is reported as blocked, with the reason.
- Sign-in with gcloud counts for Search Console. Reported by divya0795 (#495).
- Domains such as netflix.com no longer count as social media, and Matomo visitors are no longer
  added up day by day. Reported by davidcelekli (#612, #613).
- Data files saved by Excel or Windows tools (byte order mark, short rows) are read correctly. Reported by
  andreumullor-lgtm (#619, #620).
- Audits check the DataForSEO budget before they hand work to an agent, and clustering and other
  agents name the files they write. Reported by aryatafvizi (#617, #618).
- The WebMCP check knows the current ways to write it. Reported by raghav453 (#622). Facts about AI
  agents were checked again. Reported by chrisballam (#550).
- The DataForSEO budget check reads the path of a v3 `api_request` call and prices it. Reported by
  elliottwaves-20 (#319).
- DataForSEO commands used a parameter the server ignores, so another country silently gave US data.
- PageSpeed savings were empty with current Lighthouse versions (seen with 13.9.1).
- `content_humanize.py` no longer breaks the sentences, links and code that our tests cover. Read its
  result before you use it.
- `google_auth.py --auth` says which permissions of the saved sign-in the new one will not have. Claude
  Blog uses the same sign-in.
- `seo-cluster` no longer tells Claude to edit posts that Claude Blog already delivered.
- Overpass refused our requests for free maps data (HTTP 406).
- The installers, and the uninstallers we ship, keep files, agents and MCP servers that are yours. Six
  extensions have no uninstaller for Windows. An update replaces our own files, also when you edited
  them, so copy your edits first.
- A script upgrade deletes files of 3.0.0 that this release no longer ships, among them the old image
  server setup. A file you changed stays, and the installer names it. The banana
  installer deletes its three old files without this check.
- On script installs, the Bing and DataForSEO skills find their reference files. The Bing and Matomo
  uninstallers clear old keys from a linked `settings.json` and keep the link.
- Image editing refuses a GIF, which Google does not accept, before it asks for approval.
- The guards for paid MCP calls block when they get no input. The credential file guard does not.
- Search Console reports (PDF and HTML) call pages pages, and print the scope and the search type.
- `agentic_fix.py robots` starts a new file only when the site answers 404 or 410, not when robots.txt
  is blocked. AI catalog drafts give every entry its own identifier, and WebMCP drafts call a form
  read-only only when it says `method="get"`.
- Common Crawl lookups accept addresses and international names. A subdomain is an error that names the
  domain to enter, where the ending allows us to tell (not for `.io` and most two-letter endings); a
  site on a shared platform such as myshopify.com is "Not Assessed". The backlink validator refuses a
  score that rests on Common Crawl alone.
- Audits from older versions with rounded weights are labelled partial, and a Performance score of 0
  beside a PageSpeed error is refused as not measured when the category has no finding.
- `seo_updates.py --since` finds updates that ended inside the window, and says when an end date is
  unknown.
- `indexing_notify.py` exits with code 1 when the sign-in or a URL failed.
- Keyword Planner says "no data" instead of 0 when Google sent no number, and accepts a customer id
  written as a number.
- `seo-cluster` also finds the blog plugin when it is installed as `blog-engine`.

### Reliability, Validation and Hygiene Fixes

- **Geo-grid and drift monitoring.** `geo_grid.py` fixes Top 3 share calculation for shallow-depth
  null ranks; `drift_baseline.py` rejects final HTTP status codes >= 400; `parse_html.py` and `drift_compare.py`
  detect a `noindex` for Googlebot
  (tags for Google News, Images and Video do not count); `drift_report.py` validates input schema and strips UTF-8 BOMs on `--stdin`;
  `drift_history.py` handles SQLite errors cleanly.
- **Commerce and merchant normalization.** `shopify_crawl.py` uses an HTML parser for robots,
  canonical, and exact `alt` extraction; `dataforseo_merchant.py` computes a true median and reports
  comparison failure status; `dataforseo_normalize.py` parses comma decimals, separates multi-currency
  stats without phantom buckets for unpriced items, rejects boolean prices, and handles future stock states.
- **Scoring, validation and reporting.** `audit_score.py` normalizes custom weights and rejects
  duplicate canonical aliases even alongside custom categories; `validate_audit_data.py` flags canonical
  alias duplicates and flags coverage outside 0..100; `validate_backlink_report.py` checks summary totals,
  status unions, and non-boolean counts; `google_report.py` corrects the footer finding total.
- **Crawling, parsing and schema checks.** `crawl_site.py` preserves URL path parameters
  other than session ids;
  `keyword_discover.py` preserves path case; `agent_ux_check.py` and `preload_check.py` ignore inert
  `<template>` content; `hooks/validate-schema.py` skips commented scripts and recognizes
  charset-parameterized JSON-LD MIME types.
- **Agentic, verification and release scripts.** `agentic_check.py` parses quoted-comma `Link`
  headers and ignores valueless parameters; `agentic_fix.py` guards blank signals; `content_verify.py`
  handles JSON citations and sentence-case authority matching; `ucp_check.py` enforces strict JSON
  parsing; `lcp_subparts.py` handles decode errors; `keyword_planner.py` `ideas` rejects negative limits
  and returns an empty list for zero without calling Ads; `release_sign.py` supports UTF-8 BOMs;
  `consistency_check.py` recognizes hyphenated script names.
- **Docs, frontmatter and domain freshness.** Updated `README.md`, `.gitignore`, `AGENTS.md`,
  `docs/INSTALLATION.md`, `CITATION.cff`, `extensions/dataforseo/docs/DATAFORSEO-SETUP.md`, extension
  skill install instructions and frontmatter, SEP-2127 adoption caveats, and Google Discover image
  guidance. Pointed 12 skills to DataForSEO Cost
  Guardrails, fixed `seo-google` report workflow examples (`--type cwv-audit` / `gsc-performance` /
  `indexation` and `--output-dir {domain}-audit/` on `--type full`) plus reference-only `entity`/`safety`
  notes, aligned frontmatter and Security headers, and removed word-count, Domain
  Authority, raw `WebFetch` (in three skills and `agents/seo-maps.md`), and stale-version inconsistencies.

- **One malformed link no longer stops the agent check.** `agentic_check.py` skips such a
  link or script address and reads the rest.
  Reported with the decorative images above by paskal (#629).
- `agent_ux_check.py` no longer takes points off for a clickable `div` that has a button role, a place in the
  tab order and a key handler.
- A broken input file gives a message instead of a Python traceback in `dataforseo_normalize.py`,
  `metadata_template.py` and `lighthouse_agentic.py`.
- `render_page.py` no longer reads a canonical or title inside a `<template>`, and a Core Web Vitals value that is
  exactly 20% worse is not a drift warning.
- The section on Google's Custom Search JSON API is gone. The API ended on 2027-01-01, and no script used it.
- The Firecrawl privacy link in `PRIVACY.md` works again. Reported by RandomNGuy87 (#634).

### Security

- Setup, installers and hooks no longer load Python code from your project folder, and the Lighthouse
  and Unlighthouse scripts start `npx` in an empty folder. This does not cover two other uses of `npx`:
  the DataForSEO and Firecrawl MCP servers, and the download step of the DataForSEO, Firecrawl and
  Unlighthouse installers. Do not open a project you do not trust while those servers are enabled, and
  do not run those installers from inside one. See `SECURITY.md`.
- `seo-maps`, `seo-cluster` and `seo-sxo` no longer take a yes in the chat as approval for paid
  DataForSEO calls, and no text describes calls that go around the budget check.
- `PRIVACY.md` says that Google's PageSpeed Insights gets the audited address, also without a key.
- `SECURITY.md` lists each agent that reads outside content and holds broad tools.
- Page text no longer goes into shell commands in our instructions.
- An image name that starts with `-` can no longer reach exiftool as an option.
- Hooks and `claude-seo run` start Python in isolated mode, so `PYTHONPATH` and packages in your user
  folder no longer reach them.
- The credential guard also stops a `Grep` that starts above our credential folder, for example in your
  home folder, and asks when the search would read Claude Code's own settings files. This holds in every
  session with the plugin: search a narrower folder. If `CLAUDE_SEO_PROFILE_DIR` or
  `CLAUDE_SEO_CONFIG_DIR` points into a project, a `Grep` over that whole project is blocked too.
- New checks for each pull request: hidden Unicode, a renamed copy through `claude plugin validate`,
  the gate tests, and a list of new hosts, dependencies, hooks, scripts and instructions to review.

## [3.0.1] - 2026-12-24

Patch release. It updates the DataForSEO cost estimates and the documented rate limit, so the
numbers shown before a paid call match what DataForSEO charges from 21 December 2026, and pins
seo-cockpit 0.3.5. No command or setup step changes.

### Changed

- DataForSEO cost estimates follow two announced price changes by date (UTC). From 2026-12-21
  every Google Organic task includes one extra results page (10 results: $0.002 to $0.004 Live).
  From 2027-01-13 AI Keyword Search Volume costs $0.02 plus $0.0002 per keyword.
- The documented DataForSEO rate limit is now 10,000 calls per minute instead of 2,000.
- seo-cockpit 0.3.5: its `seo-cockpit` branch now holds only the plugin, without the old copy of
  claude-seo and the extensions removed in v3.0.0. The spend guard works as before.

## [3.0.0] - 2026-12-15

Major release with breaking changes. It removes the Ahrefs, SE Ranking and Profound extensions
with their `/seo ahrefs`, `/seo seranking` and `/seo profound` commands, and the Moz and Keywords
Everywhere backlink clients; read "Removed" and "Clean up an existing install" before updating.
It also adds `/seo publish`, a limited Codex install and GitHub Copilot CLI hook support.

### Removed

DataForSEO is now the only paid SEO data provider. Without DataForSEO, `/seo backlinks` on a free setup (Common Crawl, verification crawler, Bing) more often reports INSUFFICIENT DATA instead of a backlink health score, because Moz supplied 4 of the 7 scoring factors.

- The Ahrefs, SE Ranking and Profound extensions (`extensions/ahrefs/`, `extensions/seranking/`,
  `extensions/profound/`) and their `/seo ahrefs`, `/seo seranking` and `/seo profound`
  commands. There are now 8 extensions: 4 connect an MCP server (DataForSEO, Firecrawl, Banana,
  PostHog) and 4 do not (Bing Webmaster, Matomo, Unlighthouse, Shopify).
- The Moz and Keywords Everywhere backlink clients (`scripts/moz_api.py`,
  `scripts/keywordseverywhere_api.py`) and their keys in `backlinks_auth.py`. `/seo backlinks`
  keeps Common Crawl, the verification crawler, Bing Webmaster and DataForSEO. The credential
  tiers are now 0 (Common Crawl and verify), 1 (plus Bing) and 2 (plus DataForSEO).
- `validate_audit_data.py` (and the `google_report.py` fallback list) accept DataForSEO as the
  only paid measured keyword, live SERP and live assistant visibility source. GSC, Google Ads
  Keyword Planner, Bing Webmaster, GA4 and the ChatGPT and Perplexity assistant sources still
  count as measured.
- The Ahrefs, Semrush, kwrds.ai and SEO Review Tools rows in `docs/MCP-INTEGRATION.md`.
- The community listings for paid data providers in `docs/COMMUNITY-INTEGRATIONS.md`
  (claude-seo-proxlane, claude-seo-cloro, claude-seo-goanyapi, claude-seo-specstream and
  keyword-research-skill). Those repositories are unchanged; they are only no
  longer listed here. The page now lists no integration that connects another paid SEO data provider or a paid scraping service.
- The Geoapify places queries from the free maps tier (`/seo maps`, the seo-maps agent and
  `skills/seo/references/maps-free-apis.md`). The free tier now uses Overpass for business
  discovery and Nominatim for geocoding, so competitor lists come from OpenStreetMap data only,
  without Geoapify's aggregated places data or its hierarchical place categories. A `GEOAPIFY_API_KEY` in your
  environment was never read by a script and can be removed.

### Clean up an existing install

The removed extensions installed files outside this repository. Updating does not delete them;
remove them by hand if you installed any of them:

- `claude mcp remove ahrefs`, or delete the `mcpServers.ahrefs` entry from `~/.claude.json`.
- `~/.config/claude-seo/profound.json` and `~/.config/claude-seo/seranking.json` (or the same
  files in your `CLAUDE_SEO_PROFILE_DIR`).
- The copied skill folders `~/.claude/skills/seo-ahrefs`, `~/.claude/skills/seo-profound` and
  `~/.claude/skills/seo-seranking`, plus `~/.claude/skills/seo/extensions/profound` and
  `~/.claude/skills/seo/extensions/seranking` on manual installs.
- The `moz_api_key` and `keywordseverywhere_api_key` fields in
  `~/.config/claude-seo/backlinks-api.json`, and the `MOZ_API_KEY` and
  `KEYWORDSEVERYWHERE_API_KEY` environment variables. They are now ignored.

### After updating, check these

- **Drift baselines with a relative canonical raise one `canonical_changed` alert.**
  `parse_html.py` now stores `canonical` as an absolute URL resolved against the document base.
  A baseline captured before this release that recorded a relative `href` reports a change on the
  first compare after updating, even when the page did not change. Capture a new baseline with
  `/seo drift baseline <url>` to clear it. (#533)
- **Drift baselines of pages with a `googlebot` tag.** Older baselines did not save that tag. If it holds
  `noindex` and the page changes in any way, the first compare can report `noindex_added` although the
  tag was there before. Capture a new baseline for such a page.
- **Saved Shopify HTML has new filenames.** With `--save-html`, each page is written as
  `<path slug, up to 48 characters>-<SHA-256 of the full URL>.html` instead of
  `<path slug>.html`, and each page record gains an `html_file` field naming its file inside
  `html/`. Scripts that looked files up by the old slug should read `html_file` instead. (#541)
- **`scripts/commoncrawl_graph.py` exits 1 when a scan is incomplete.** An interrupted,
  size-capped (500 MiB) or corrupt download now returns `status: "error"` and exit code 1 instead
  of an empty "not found" result, so a domain that the capped scan did not reach is reported as
  an error, not as absent. Cached results from earlier versions without a completed lookup are
  fetched again. (#484)

### Fixed

- **HTML charset detection respects comments and tag boundaries.** The shared decoder skips
  commented declarations and markup inside another tag's attributes, recognizes only the exact
  `meta` tag name, and keeps quoted greater-than signs inside attributes. Non-ASCII metadata is
  no longer garbled by these false encoding declarations. The byte-scan limit and BOM/header
  encoding precedence remain unchanged. (#543, Afloat16)
- **Canonical extraction resolves relative targets against the document base.** Drift now
  detects a changed `<base>` target when the canonical `href` stays the same, and equivalent
  relative and absolute declarations compare alike. Existing drift baselines that recorded a
  relative canonical should be refreshed to store the resolved target. (#533, Afloat16)
- Shopify crawls recover from interrupted streamed responses: page bodies use the existing retry
  limit, failed reads stay resumable without counting as successful pages, and a broken sitemap
  does not abort sibling discovery. (#548, Afloat16)
- **Saved Shopify HTML no longer overwrites another page with a similar URL.** Artifact names
  include a full-URL digest, keeping query variants, punctuation, long paths, and case-sensitive
  paths separate. Each saved page's `html_file` field identifies its filename inside the crawl's
  `html/` directory. (#541, Afloat16)
- **Drift rejects incomplete page fetches before saving or comparing them.** Snapshot capture
  now reads the fetcher's JSON completion and output receipt instead of parsing human-readable
  stderr. A body cut off by the size cap can no longer become a known-good baseline or a false
  content-removal alert. Complete pages retain their actual status code and final document URL.
  (#544, Afloat16)
- Markdown delivery validates exact response media types and nonempty bodies while retaining
  textual .md files served as application/octet-stream. (#510, Afloat16)
- Transport CSP grading suppresses ignored compatibility sources only when strict-dynamic has a
  nonce or hash trust root; weak fallback sources remain findings without one. (#498, Afloat16)
- Content-quality HTML file input extracts body text using lxml (with html.parser fallback),
  including pages with an omitted head end tag, and excludes metadata and non-content elements.
  (#499, Afloat16)
- **Empty backlink API responses no longer unlock health scoring.** The report validator checks
  the actual `data` payload inside a response envelope, so a success status and metadata cannot
  substitute for missing measurements. Measured zero counts, direct payloads, and partial
  responses containing data continue to pass the source-availability check. (#540, Afloat16)
- Backlink exact matching preserves path, query and parameter identity while sharing page-check
  URL normalization, including tracking-parameter removal. (#476, Afloat16)
- Common Crawl lookups report interrupted, capped, and invalid gzip scans as errors instead of
  caching a false "not found" result. Exact records, zero PageRank values, final rows, and
  concatenated gzip members remain usable; streamed responses are closed on every path. Legacy
  caches without lookup completion evidence are refreshed. (#484, Afloat16)
- **Product energy labels use supported markup.** The opt-in `--eu` schema check recognizes
  EPREL `hasCertification` objects and legacy `hasEnergyConsumptionDetails`, including local
  node references and repeated properties. It no longer rejects those representations or accepts
  the nonstandard `energyEfficiencyClass` property as evidence of an energy label.
  (#538, Afloat16)
- **Prioritized image preloads count as LCP resource hints.** The preload audit recognizes
  `fetchpriority="high"` on image preload links, including responsive `imagesrcset`
  declarations, so CSS background and video poster images receive the same hint credit as an
  image element. Unsupported priority attributes on `video`, `source`, and other elements no
  longer inflate the resource count. (#537, Afloat16)
- **Preload checks no longer treat example text as unload listeners.** The static signal now
  inspects inline JavaScript and Window event-handler attributes, skipping prose, HTML comments,
  data blocks, and inert template content. Event names must match exactly; `unloading` and
  variable names no longer cause a bfcache warning or a 25-point deduction. (#534, Afloat16)
- **Preload checks detect unload handlers set by assignment.** Inline scripts and event-handler
  attributes that set `window.onunload`, `self.onbeforeunload`, `document.body.onunload` or a
  bare `onunload = ...` now raise the same bfcache signal as `addEventListener`, so such pages
  lose the 25 unload points they were wrongly keeping; `onbeforeunload` stays reported without a
  deduction. Template-literal event names such as ``addEventListener(`unload`, f)`` are also
  recognized. Comparisons, longer names (`onunloadCount`, `x.onunloaded`), `onpagehide`,
  assignments written inside JavaScript strings or comments, and clearing a handler with `null`
  or `undefined` are not signals. (follow-up to #534)
- **Inline images no longer exhaust the served-format probe limit.** Data URLs, blob URLs, and
  malformed or unresolved sources retain their diagnostics without consuming the HTTP(S) probe
  budget, so later web images can still be checked. Duplicate web URLs still share one probe,
  and failed web probes still count. (#535, Afloat16)
- **Visual above-fold findings require viewport overlap.** Headings, CTA candidates and hero
  images now consider later matching elements when the first is hidden or off screen. Elements
  wholly above, below, left or right of the desktop viewport no longer count; partially visible
  elements still do. Hidden or off-screen hero images no longer mask a visible image later in
  the same container. (#546, Afloat16)

- The DataForSEO cost table in `scripts/dataforseo_costs.py` is keyed on the v3 endpoint path
  that DataForSEO bills, with every dataforseo-mcp-server 2.8.10 tool name kept as an alias, and
  is priced from the pricing pages (checked 2026-12-12): per task, per task plus per row, or per
  started block of results. `check` and `estimate` take `--items` (the request's `limit` or
  `depth`), and the hook guard passes SERP and merchant `depth`, the request `limit`, and for
  bulk tools the number of `keywords` or `targets` submitted, whichever is largest; a size sent
  as a float, string or bool is priced at the endpoint maximum. LLM Responses calls always need
  approval, because the LLM's own charge is not published. Prices that were wrong: Google Ads
  search volume is $0.09 per task (was $0.05), On-Page instant pages $0.00015 (was $0.01), LLM
  Mentions $0.1 plus $0.001 per row (was a flat $0.103 for search and $0.05 for the others),
  Content Analysis summary $0.024 per task with no per-row fee, and SERP depth is billed per 10
  results (depth 700 is 70 SERPs, not 7). The ledger stores the v3 path. (#466 by
  @elliottwaves-20, part of #319)

- **Structured data served only to verified search crawlers is no longer reported as missing**
  (#520 by @flipcyde101, issue #518 by @alexeyoh). When there is evidence of crawler gating (a
  vendor statement, HTTP 403/429 challenges or bot-filtered shells), `seo-schema`,
  `seo-ecommerce` and `seo-audit` report the markup as "not visible to non-crawler fetches;
  unverified for crawlers" until `gsc_inspect.py` or the Rich Results Test confirms it. A normal
  200 page without schema is still reported as missing. In a full audit, a fully unverified
  `Schema / Structured Data` category is left out of `audit-data.json` `categories` and its 10%
  weight is spread over the other six, so `validate_audit_data.py` accepts the envelope.

- **The missing-alt ratio counts content images only** (#521 by @flipcyde101, issue #517 by
  @alexeyoh). `page_checks.py` and `parse_html.py` sort each image into content, control or
  decorative (tracking pixels, small UI icons, icon and sprite assets, tooltip and badge
  graphics). `images-missing-alt` now reads "N of M content images", so a catalog page with
  unmarked badge icons and a tracking pixel no longer reports half its images as lacking alt
  text. Two new checks, so `page_checks.py` runs 49 instead of 47:
  `control-images-missing-alt` for an interactive image, or an image inside a link, button or
  other control, that has no alt text or label (an image in a control that already has its own
  label is exempt only when it sets `alt=""`), and `decorative-images-missing-alt` (Low) for a
  decorative image that omits `alt` instead of setting `alt=""`. `parse_html.py` image records
  gain `image_class` and `classification_reason`. A tracker-like file name never overrides an
  explicit size above 48px, and content or product paths stay content at any size.
  `crawl_site.py` page records count `images_missing_alt` the same way, over a new
  `images_content_total`, and add `images_control_missing_alt`.

### Changed

- **Image and link checks count more cases** (#521). Expect new findings on pages that passed
  before:
  - `links-without-text` uses the same accessible-name rules as control images. Text, images
    and SVG titles hidden with `aria-hidden` or inside a nested control no longer name a link,
    and `aria-labelledby` must point at an element that exists and has text.
  - `page_checks.py` now counts inline `data:` images. One without an `alt` attribute raises
    `images-missing-alt` (before, `page_checks.py` skipped inline images). They are left out of
    `images-missing-dimensions`.
  - `data-full-url` is read as a lazy-load source in `parse_html.py`, as `page_checks.py`
    already did.
### Added

- **`image_duplicates.py`: exact and near-duplicate images.** Hashes each
  content image (SHA-256) and groups URLs that serve the same bytes. A
  difference hash (Pillow, already installed) groups look-alike files that
  are not byte-identical, within distance 6. Decorative images, tracking
  pixels, and non-images are left out. Flat images are not called look-alikes,
  because a difference hash cannot tell two solid colors apart. Fetches go
  through `url_safety` with `public_only` for any image not on the page's own
  origin, stop at the `--timeout` wall-clock deadline, and a body over 8 MiB is
  not hashed. An image that declares more than 25 million pixels keeps its
  SHA-256 but is not decoded, so a small decompression bomb cannot tie up the
  run; such images are listed in `not_hashed` and `near_status` reads
  `partial`. This does not search Google's image index. `/seo images` runs the
  script instead of judging duplicates by eye. (#525, Vivek-Chaudhari30; part
  of #255)

- **Maps:** `maps-geo-grid.md` now sets the geo-grid `location_coordinate` zoom from the
  spacing between grid points instead of a fixed `15z`, so a business one grid step away is no
  longer read as "not ranked" because it fell outside the map view. The 7x7, 5 km example now
  uses `13z`. The zoom is reported with the grid and kept the same across repeat runs for one
  business. (#527, puneetindersingh)
- **Maps:** to read each geo-grid point, the same reference now says to match the business by
  `cid` or `place_id`, to tell an outranked point (all 20 results returned) from a sparse one
  (fewer returned), and to count a not-found point as `depth + 1` (21 at `depth: 20`) in the
  average rank. (#527, puneetindersingh)

- **Reproducible SERP-overlap computation.** `serp_overlap.py` computes the keyword
  matrix, threshold relationships, and shared-URL evidence from saved page-one
  organic results. The clustering skill and agent collect each keyword once and
  use the script instead of counting intersections in prose. Overlap is computed
  on the organic URLs actually present, because page one often shows fewer than
  10: a pair is compared at the longer SERP's depth and scored on the 10-result
  scale (`10 x shared / depth`), so two keywords with the same 9 URLs score 10
  and a full SERP keeps the raw shared count. Shallow and unequal-depth
  comparisons, and scaled pairs whose band differs from their raw shared
  count, are flagged `needs_review`. A SERP with a fetch
  error or fewer than 5 valid URLs gives null scores and an inconclusive
  relationship, with coverage diagnostics. (#536, Afloat16; part of #321)

- **Reservation JSON-LD follows the selected subtype.** Hotel bookings now use
  check-in/out, car rentals and taxis use pickup times, and event or travel times
  belong to the reserved Event, TrainTrip, or Flight. The reserved object is no
  longer always a Place outside the default restaurant case. Unsupported taxi
  end times and party sizes on unrelated types produce an actionable usage error
  instead of emitting invalid fields. Where Gmail's reservation markup names a
  field differently, both names are written: `reservationNumber` beside
  `reservationId`, and for hotels `checkinDate`/`checkoutDate` beside
  `checkinTime`/`checkoutTime`. The CLI notes on stderr which fields Gmail also
  requires that it has no input for, such as the venue address or a rental
  car's brand, model and rental company, and says when Gmail's requirements for
  a kind (flight, event, taxi) were not checked. Behaviour change for library
  callers: `reservation()` now raises `ValueError` for an unknown kind, a taxi
  end time or an unsupported party size (#539 by @Afloat16).

- **WebMCP form drafts preserve multiple selections.** Checkbox groups sharing
  a name and multiple-selection lists now accept arrays of their option values.
  Generated handlers update each checked or selected state before submitting,
  instead of assigning a scalar to a collection or discarding extra selections.
  Single checkboxes remain booleans, and hidden fallback fields are preserved.
  Checkbox values and multiple-selection options go through the same 2.7.0
  remote-text cleaning as other page text, so a value carrying an AI directive is
  dropped from the schema and listed under `flagged_ai_directives`. The draft's
  review notes name a field whose value cleaning changed (the tool cannot select
  it) and a checkbox group whose flagged box the tool would uncheck (#542 by
  @Afloat16).

- **On-page heading order keeps content and template sequences separate** (#547 by
  @Afloat16). Headings in navigation, sidebars or footers nested inside the main content no
  longer hide a real heading-level skip or create a false one by resetting the content's
  previous level. Their skips are counted in the template facts. Headers inside the content
  root keep their headings in the content sequence, and so do headers on a page with no
  `<main>`, `<article>` or `role="main"`, where they cannot be told apart from the content: a
  page title in `<header>` followed by an H3 is still reported as a skip. The first content
  heading is still compared with a nav, aside or footer heading in the content just before it,
  so a logo H1 in a nav followed by content that starts at H3 is still reported.

- **Manual install no longer overwrites, and uninstall no longer deletes, your own skills and
  agents.** `install.sh` records what it installs in `~/.claude/skills/seo/.claude-seo-manifest`.
  A skill or agent with the same name that claude-seo did not install is moved to
  `~/.claude/claude-seo-backup-<date>-<time>/` (for example `claude-seo-backup-20261212-143005`)
  instead of being overwritten, and `uninstall.sh` removes only the items the manifest lists.
  An install made by v2.7.1 or earlier, which has no manifest, is recognised and upgraded in
  place, so its Python runtime in `~/.claude/skills/seo/.venv` is kept. Uninstalling such an
  install without reinstalling first removes only the skill and agent names those releases
  shipped, each only when its frontmatter name matches, so a `seo-*` skill or agent you wrote
  is left in place. A failed download now shows git's error and changes nothing.
  `install.ps1` and `uninstall.ps1` are unchanged. (#549, itsme-akay)

- **`seo-agentic` mirrors Lighthouse 13.8.0 for `llms-txt` and `ard-schema`, and the pinned
  local Lighthouse moves from 13.5.0 to 13.8.0.** `lighthouse_agentic.py --local` now runs
  `lighthouse@13.8.0` (new explicit `LOCAL_LIGHTHOUSE_PIN`; Node 22.19+ as before), and
  `VERIFIED_LIGHTHOUSE` is 13.8.0. `llms-txt`: HTTP 429 and a body-less 200 score 0 (13.6.0);
  the H1 and Markdown link must each sit on one line (13.7.0); an HTML page, such as a soft 404
  or a bot challenge, fails (13.8.0). `ard-schema`: the manifest is found through robots.txt
  `Agentmap:`, `rel="ard"` or `/.well-known/ard.json`, the `ai-catalog` names are a legacy
  location that scores 0.9, a 5xx or failed probe fails, and only the first link of each kind is
  fetched (at most seven fetches), as Lighthouse does. The ARD semantic checks follow the ARD
  0.91 conformance tester Lighthouse 13.8.0 ships: no root `specVersion` needed,
  `urn:air:<publisher>:<name>[:<kind>]` identifiers, media types graded as standard,
  deprecated, extension or unknown, and a top-level `collections` as a warning. `auditRefs`,
  the 33 axe rules and the fraction calculation are unchanged. Which Lighthouse version PSI
  serves was not verified. (#551 by @pinewhite, part of #550)

- **Hooks work under GitHub Copilot CLI (#564).** Copilot CLI ignores `args` beside `command`, so
  it ran bare `node` on the event JSON and treated the crash as a deny: the `PreToolUse` file-tool
  guard blocked every `view`, `create`, `edit`, `grep` and `glob` call. Each entry in
  `hooks/hooks.json` now also has a `bash` field (macOS and Linux) and a `powershell` field
  (Windows), which Copilot CLI runs in place of `command`. Both take the plugin root only from
  `COPILOT_PLUGIN_ROOT`, `CLAUDE_PLUGIN_ROOT` or `PLUGIN_ROOT` in the environment, so the path is
  never parsed again, exit 1 (a deny) when no root or no `node` is found, and pass the guard's
  exit code on. This needs Copilot CLI 1.0.26 or newer, the first release that sets those
  variables; older releases deny the gated tools as before. Claude Code keeps the exec form
  (`"command": "node"` plus `args`, no shell), which its hooks reference recommends for any hook
  that names a path placeholder, so an install path with `$`, a backtick or `"` can neither stop
  the guard nor run code. Hook scripts, matchers, timeouts and the Claude Code arguments are
  unchanged. (#570 by @SanderYaz; issue #564, reported by chrisballam)

- **GitHub Copilot CLI: the `seo-dataforseo` and `seo-posthog` agents get their MCP tools, and
  the DataForSEO spend guard and the PostHog read-only guard cover them.** Copilot CLI names an
  MCP tool `<server>-<tool>` (for example `dataforseo-api_request`, `posthog-exec`) and grants
  it to a custom agent as `<server>/<tool>`, so the agents' `mcp__dataforseo__*` and
  `mcp__posthog__exec` grants gave them no MCP tools. The agents now also list `dataforseo/*`
  and `posthog/exec`. Copilot ignores tool names it does not recognise, and on Claude Code the
  new names match no tool, so each product keeps only its own grant.
  The `hooks/hooks.json` matchers and `hooks/pretool-guard.py` also accept the Copilot names
  (both `<server>-<tool>` and `<server>/<tool>`), so those calls are budget-checked,
  spend-logged and write-blocked exactly as under Claude Code, and `SECURITY.md` lists them as
  gated. The `/seo` and `/seo audit` orchestrators also look for `posthog-exec` when deciding
  whether to spawn `seo-posthog`. Claude Code behaviour is unchanged. Copilot runs these hooks
  from 1.0.26 on (#564); on an older Copilot the guard cannot start and fails closed, so these
  calls are denied as the file tools are. (issue #565, reported by chrisballam)

- `/seo publish <article-file> [site-repo-dir]` (`skills/seo-publish`): the last step for an
  article that already exists as a Markdown or MDX file. It runs the pre-publish SEO and MDX
  checks (slug, YAML quoting, duplicate H1, MDX escaping, title and meta description length,
  links, `TODO` markers, missing images), matches the site's own frontmatter fields, and commits
  the post and its images on a `seo/<slug>` branch cut from the fetched default branch. It
  refuses a dirty working tree, keeps article text out of shell commands (commit message and PR
  body go through files), checks the default branch name from `origin` against a safe pattern
  and puts `--` before every ref and path, copies only image files whose real path is inside the
  article's folder or the site repo, refuses a slug that already exists on the fetched default
  branch, and asks before any push, `gh pr create` or CMS publish. Writing and
  rewriting stay with Claude Blog (`/blog write`, `/blog rewrite`). Sub-skill count is now 30
  (23 core). (#576 by @jeremy665)

- **Codex install (limited).** A Codex plugin manifest, `.codex-plugin/plugin.json`, and a
  Codex repo marketplace, `.agents/plugins/marketplace.json`, let Codex install claude-seo with
  `codex plugin marketplace add AgriciDaniel/claude-seo`. Only the skills run there: the 20
  sub-agents are Claude Code definitions, and the manifest sets `"hooks": {}` so Codex does not
  load the Claude Code guard hooks (credential isolation, DataForSEO spend gate, PostHog
  read-only gate). The listing uses `assets/plugin-logo.png` as its icon. The Claude Code
  marketplace entry gains `displayName: "Claude SEO"`. New tests keep the Codex manifest's
  version, author, links and counts equal to `.claude-plugin/plugin.json`, so a release bump
  that misses it fails CI. Its keywords are the 25 most relevant of the Claude list, the most
  OpenAI accepts for a public submission, and a test keeps them a subset within that limit.
  (#567 by @GamerDubz)

- `scripts/product_matrix.py` and `/seo ecommerce matrix`: a product comparison matrix for GEO
  (issue #363 by @principisimone-sys). It reads a CSV or JSON spec list and the Product JSON-LD
  of pages already fetched with `parse_html.py` or `render_page.py` (or a saved HTML file), with
  no network call and no new API. It prints the matrix as JSON, a Markdown or HTML table (one
  header row, units in the headers, one product per row or per column) and optional `ItemList`
  JSON-LD. A value the source does not state stays `null` and shows as "Unknown", every cell
  keeps its source (file plus CSV row and column, or a JSON pointer), units and currencies are
  never converted, and the JSON-LD carries known values only. A value is split into a number and
  a unit only for a known unit or currency (or the unit the column states), so `4WD`, `4x4` and
  `4K` stay text. A short unit glued to a number (`5g`) is read only when the header or the
  value states it, or a value in the same column writes it with a space (`10 g`), so codes such
  as `5A`/`7A` or `5s`/`6s` stay text; ordinals (`1st`) and leading-zero codes (`0420`) stay text
  too. A header bracket that is not a unit (`Range (WLTP)`) stays part of the header. `Price`,
  `Price (MSRP)` and `Price (sale)` stay separate columns, and only the plain or current selling
  price becomes `Offer.price` (an MSRP or list price is left out with a note). A selling price
  that cannot be read (`29,90`, `$30`) gives no Offer and no other price column stands in for it
  (`price_unreadable`), and a JSON-LD `priceSpecification` typed `StrikethroughPrice` or
  `ListPrice` is never read as the price. A JSON file is read as JSON-LD only when its top level
  is JSON-LD, so a plain product list never loses rows. The product list must be at the top
  level (a list, or under `products`, `items` or `itemListElement`); any other wrapper exits 2
  and lists the candidate paths, and `--path data.products` reads exactly that list, so a
  breadcrumb or filter list never becomes product rows. A JSON-LD top level with no Product node
  falls back only to a plain `products` list, so an untyped `BreadcrumbList` or `ItemList` exits
  2 with its path as a candidate instead of becoming rows. A CSV row whose cell count differs
  from the header (an unquoted `Price (MSRP, EUR)` header or `1,299` cell) is skipped with a
  `row_length` warning, never shifted, and a CSV with no matching row exits 2; a header or cell
  that holds the delimiter must be quoted. A CSV with no `name` or `product` column may use
  `Model`. `1,598` and `1.299` stay text with an
  `ambiguous_number` warning unless `--decimal point` or `--decimal comma` says which. A Product
  nested inside a product (`model`, `isSimilarTo`, `offers.itemOffered`) is an attribute, not an
  extra row. Input is decoded strictly (BOM or UTF-8, or `--encoding`), the CSV delimiter is
  detected, warnings are capped per kind with counts, and unreadable input (or no product read)
  returns `{"ok": false, "error": ...}` with exit code 2. Documented in
  `skills/seo-ecommerce/references/product-comparison-matrix.md`. Part of #363.

- **Custom request headers for staging sites.** `fetch_page.py` and `render_page.py` take
  `--header 'Name: Value'` (`-H`, repeatable), so a staging or beta site behind an access header
  can be fetched. The headers go only to the URL's origin and are dropped on a redirect to any
  other origin. They are sent on the raw HTTP path only: `fetch_page.py --render auto|always`
  and `render_page.py` in any mode but `--mode never` refuse them (a JSON `error` with
  `--json`), as the headless browser could only send them by fetching from outside its egress
  guard. `Host`, the framing, connection and proxy headers, names that are not HTTP tokens, and
  values with CR, LF or other control characters are refused. An internationalised host is
  compared in its punycode form, so the headers reach `https://bücher.example/`. A
  `-H 'User-Agent: ...'` wins over `--user-agent` and `--googlebot` on the origin (#397 by
  @Anmolop97, issue #338).

### Documentation

- `README.md` Install section has a Codex part that lists what does not run under Codex
  (sub-agents, guard hooks) and the `CLAUDE_PLUGIN_ROOT` workaround for the bundled tools. (#567)
- `CLAUDE.md` describes a single public repository; the private mirror
  `AI-Marketing-Hub/claude-seo` is archived. `docs/WORKFLOW-public-private.md` is marked
  historical.
- `README.md` says the free version is complete on its own and describes Home, which AI
  Marketing Hub Pro members get, in place of the former private version and its install
  commands.
- README demo animations are re-recorded on v2.7.1 (the `/seo` command list and a full
  `/seo audit` run) and shipped as animated WebP with explicit dimensions, about 1.6 MB down to
  0.93 MB. The two video posters are resized to 640 px wide.
- `seo-schema`, `seo-local`, `seo-maps` and `seo/references/local-schema-types.md` note that some
  healthcare advertising regimes restrict a provider displaying or reproducing reviews or ratings
  about itself, separately from Google's self-serving review rule, with Singapore's Healthcare
  Services (Advertisement) Regulations 2021 as the worked example (quoted from the regulations and
  MOH's FAQ updated Nov 2024, with the structured-data reading marked as a risk reading and a
  not-legal-advice line).
  The `seo-maps` LocalBusiness generation step is reconciled with the guard below it, which
  previously contradicted it, and the guard now follows Google's rule that reviews shown on the
  business's own site, including through an embedded widget, are self-controlled. The
  `seo-local`, `seo-schema` and `seo-maps` audit agents point at the guidance, and the
  `seo-plan` local-service template no longer recommends `AggregateRating` on the business's own
  reviews page (#566 by @zhenholim-ai).

## [2.7.1] - 2026-12-01

Fixes release for 2.7.0: the hook guard, the Stage 0 crawl and validation gate, and the Profound
and SE Ranking extensions, whose keys were stored but had no bundled way to be used. No new
features.

### After updating, check these

- **`scripts/validate_audit_data.py` is stricter.** A keyword item may carry a numeric metric
  (`search_volume`, `difficulty_score`, `current_position` and their aliases, or a bare numeric
  `current_ranking`) only when its source label names a measured tool: `gsc`,
  `google search console`, `search console`, `dataforseo`, `ahrefs`, `semrush`, `moz`,
  `se ranking`, `seranking`, `majestic`, `sistrix`, `google ads`, `keyword planner`,
  `bing webmaster`, `ga4` or `google analytics`. Any other label now fails the gate instead of
  passing. `summary.health_score` must be a number from 0 to 100, `null`, or `"N/A"`; any other
  string fails.
- **`scripts/crawl_site.py` treats an unreachable robots.txt as a blocked crawl.** A network
  error, timeout, refused or excessive redirect, or an unexpected status now means complete
  disallow (RFC 9309), as a 5xx already did; a 4xx still means no rules. `crawl-summary.json`
  `meta` gains `robots_status` (`ok`, `unavailable_4xx`, `unreachable_disallow_all`,
  `server_error_disallow_all`), `robots_http_status`, `robots_error` and `crawl_blocked_reason`,
  and the text output starts with `CRAWL BLOCKED:` when the crawl was blocked.
- **Crawl page records are capped.** `title` is cut at 512 characters, `meta_description` at
  1024, and `h1` at 10 entries of 512 characters. A cut record lists the fields in
  `truncated_fields`; `title_len`, `desc_len` and the new `h1_count` keep the original sizes.
- **Profound and SE Ranking installers** (`install.sh` and `install.ps1`) now remove the legacy
  `env.PROFOUND_API_KEY` or `env.SERANKING_API_KEY` entry from `~/.claude/settings.json` after
  writing the new credential file; restart Claude Code afterwards. They also no longer accept a
  bare clone with no runtime as the claude-seo base: the installed plugin (newest cached version)
  is used first, and the checkout only when it has its own `.venv`.
- **New `extensions/profound/scripts/profound_api.py` and
  `extensions/seranking/scripts/seranking_api.py`.** The skills make every API request through
  them. Rerun the extension installer so a personal or manual skill copy gets the helper.
- **The PostHog guard allows `replace()` and property names.** Read-only queries that call
  `replace(...)`, alias a column as a keyword (`AS update`), or read a property such as
  `person.properties.$set` are no longer blocked. Quote a column or alias named like a keyword
  with backticks if a query is still refused.

### Fixed

- **Profound and SE Ranking keys can be used.** 2.7.0 moved both keys into
  `~/.config/claude-seo/`, but the skills had no way to send them. The new helpers read the key
  themselves (environment variable first, then the config file), send one HTTPS request to the
  vendor's API host, and print the JSON response. `seo-profound` and `seo-seranking` now document
  the calls and procedures for each command.
- **Profound and SE Ranking installers pick the right claude-seo root.** Cached plugin versions
  are compared numerically, so 2.10.0 is newer than 2.9.0, and an installed plugin wins over the
  checkout the installer is run from.
- **PostHog read-only guard false positives** on `replace()`, keyword-named aliases and
  dotted or `$`-prefixed property names (`hooks/pretool-guard.py`). The block message now says to
  quote such names with backticks.
- **Credential-store search guard false positives.** A Grep or Glob pattern such as
  `claude-seo/*.json` inside a project is no longer refused; the guard resolves where the pattern
  points instead of matching on its text.
- **`hooks/run-python-hook.js` skips a Python that is too old to run the hooks** (older than 3.7,
  including Python 2) and tries the next interpreter, instead of failing later with a syntax
  error.
- **`crawl_site.py` no longer reports a site as empty when robots.txt could not be read**; see
  the list above.
- **`validate_audit_data.py` no longer skips the score check for a string `health_score`**, and
  its CSV formula check now catches sign-led formulas that start with a number, such as
  `-1+HYPERLINK("u","x")`.
- **DataForSEO spend is no longer logged twice on plugin installs.** `cost-tiers.md` told the
  model to log each call by hand although the `PostToolUse` hook already logs it; the manual log
  step now applies only to installs without `hooks/hooks.json`.

### Security

- **A failing guard now blocks.** When `pretool-guard.py` exits with any code other than 0 or 2,
  `run-python-hook.js` exits 2, because Claude Code blocks a tool call only on exit 2. Schema
  validation stays non-blocking.
- **Glob and Grep patterns are resolved against the search roots.** The literal prefix of a
  pattern is joined to each search path and checked against the credential store, in both the
  Node fast path and the Python guard.
- **Credential-store path checks ignore letter case on macOS**, as they already did on Windows.
- **The API helpers keep the key off the command line and off other hosts.** They take no key
  argument, allow one HTTPS host each (`api.tryprofound.com`, `api.seranking.com`), refuse
  redirects and secret-looking query parameters, limit `POST` to an allowlist of query paths,
  bound the response size, and redact the key from error output.
- **Page-controlled text is bounded before it reaches `crawl-summary.json` and stdout** (the
  field caps above), and the robots.txt error text is capped at 200 characters.
- **`keyword_discover.py --autocomplete` needs the user's agreement.** `seo-audit` and the
  `seo-cluster` agent no longer add the flag on their own: it sends seed keywords derived from
  the site to `suggestqueries.google.com` and `ac.duckduckgo.com`.

### Changed

- **`seo-audit` reads the crawl result before delegating.** It stops and tells the user when the
  crawl was blocked, discloses a partial crawl, and states the measured keyword source labels.
- `install.sh` prints the two documented plugin commands in its hook note, and `uninstall.sh`
  and `uninstall.ps1` name the marketplace `agricidaniel-claude-seo`.

### Documentation

- `PRIVACY.md` lists the network requests a full audit makes with no key or extension (target
  URLs, Common Crawl web-graph files, Claude Code's WebSearch and WebFetch), the opt-in
  autocomplete hosts, WHOIS, and the local DataForSEO spend records.
- `SECURITY.md` states three limits of the hook guard: only the MCP server names `posthog` and
  `dataforseo` are gated, Node.js must be on `PATH` or no hook runs, and a hook timeout does not
  block the tool call.
- `SECURITY.md` notes that `v2.7.0` is an unsigned lightweight tag (the tag ruleset forbids
  moving it); `v2.7.1` is SSH-signed again.
- `README.md` and `docs/INSTALLATION.md`: Node.js is a requirement; `install.sh` installs the
  pinned release tag and not the clone it is run from; uninstalling leaves
  `~/.config/claude-seo/` and extension MCP entries in place; the marketplace is removed as
  `agricidaniel-claude-seo`.
- Corrected counts: up to 18 parallel audit agents (11 always-on, `seo-backlinks` among them, and
  7 conditional), 17 `seo` reference files and 9 `seo-image-gen` reference files. The
  `seo-image-gen` agent states that `/seo audit` does not spawn it.
- `docs/TROUBLESHOOTING.md` runs scripts through the `claude-seo` launcher instead of `python3`.
- `PROFOUND-SETUP.md` and `SERANKING-SETUP.md` cover upgrading from 2.6.3 or earlier, where the
  installed skill points, a real verification request, and manual removal of the legacy
  `settings.json` entry on Windows.

### Known issues

- **soupsieve on Python 3.11.0 to 3.11.4.** On these versions (Debian 12 ships 3.11.2) the
  lockfile resolves soupsieve 2.10, which has open ReDoS advisories; the fixes are only in
  releases that require Python 3.11.5 or newer, which the lockfile uses there (4.1.3). Exposure
  in claude-seo is low: no bundled script calls BeautifulSoup `select()` or `select_one()` or
  imports soupsieve, so no CSS selector, from a fetched page or from user input, reaches it. Use
  Python 3.11.5 or newer to get the fixed release.

### Previously unlisted in 2.7.0

- `agents/seo-cluster.md` gained the `Bash` tool and `agents/seo-geo.md` gained `WebSearch`.
- `--api-key` on the command line is deprecated in `scripts/pagespeed_check.py` and
  `scripts/youtube_search.py` because it is visible in process listings; both print a warning
  and accept `GOOGLE_API_KEY` or the new `--api-key-stdin`.

## [2.7.0] - 2026-11-30

### Added

- **Stage 0 deterministic crawl, keyword discovery, and honesty validation scripts:**
  - `scripts/crawl_site.py`: bounded, robots.txt-first (RFC 9309, 5xx fail-closed), SSRF-safe internal-link BFS crawler with `.xml.gz` bounded decompression and deterministic `crawl-summary.json` output.
  - `scripts/keyword_discover.py`: offline-first Unicode on-site n-gram and question extractor from `crawl-summary.json` with opt-in `--autocomplete` (`search_volume: null` honesty stamp).
  - `scripts/validate_audit_data.py`: fail-closed Level 1 honesty and fix-kit gate wired into `scripts/google_report.py` (weighted score math, strict `null` precision for unmeasured keywords, live assistant visibility allowlist, JSON-LD `</script>`/`<!--` breakout checks, and CSV formula checks).
- **Upgraded executive reporting (`scripts/google_report.py`):**
  - Editorial cover with radial SEO Health Score ring, 7-axis category radar SVG, 4 KPI tiles, executive takeaway, and optional white-label flags (`--prepared-by`, `--client-name`, `--accent-color`).
  - Inline SVG body charts (Category Score Breakdown, 2x2 Effort-vs-Impact Quadrant, Severity Distribution, Keyword Opportunity & Intent Mix, PAA Question Coverage, AI Visibility vs. Domain Citation Gap).
  - Self-contained offline Interactive HTML Workbench (`--format html`) with SHA-256 CSP, filters, search, copy buttons, light/dark toggle, and `localStorage` checklist export.
  - Full-audit multi-sheet XLSX workbook (`--format xlsx` / `--format all`) with formula neutralization.
- **Upgraded audit deliverables & references:** added `skills/seo-audit/references/audit-deliverables.md` and `skills/seo-geo/references/live-visibility-and-entity.md` covering Keyword Opportunities, PAA/Questions, Competitor Comparison, Content Gaps, Search & Entity Grounding Check (WebSearch Proxy) vs. Live Assistant Visibility Snapshot, Off-Site Entity Consistency, and numbered Ready-to-Paste Fix Kits (`fixes/`).
- **Deterministic `PreToolUse` / `PostToolUse` security and cost guard (`hooks/pretool-guard.py`, `hooks/run-python-hook.js`, `hooks/hooks.json`):** enforces read-only PostHog `exec` queries, DataForSEO 80-tool budget/confirmation gates with automatic `PostToolUse` spend logging, and credential-store isolation across structured file and search tools.
- **Credential status helpers:** added `extensions/profound/scripts/profound_auth.py` and `extensions/seranking/scripts/seranking_auth.py` (`--status`) and migrated Bing/IndexNow, Profound, and SE Ranking API keys out of `~/.claude/settings.json` into `~/.config/claude-seo/*.json`.
- **Google updates ledger currency (`data/google-updates.json`):** added the completed November 2026 core update (Nov 10-24, 2026), the pre-announced December 2026 core update (Nov 24, 2026), and late-November Search Central documentation updates (`last_verified: 2026-11-30`).

### Changed

- **Subagent default model alignment (`opus` to `sonnet`):** moved 5 agents from `model: opus` to `model: sonnet` so all 20 specialist agents default to Sonnet for faster, lower-cost parallel `/seo audit` runs now that Stage 0 scripts carry deterministic extraction and validation (users can override `model:` per agent in `agents/`):
  - `agents/seo-cluster.md`
  - `agents/seo-content.md`
  - `agents/seo-drift.md`
  - `agents/seo-geo.md`
  - `agents/seo-sxo.md`
- **Audit orchestration (`skills/seo-audit/SKILL.md`):** wired Stage 0 fetch-once corpus sharing (`{domain}-audit/raw/`), compact per-agent findings persistence, and `seo-posthog` optional delegation.
- **Packaging & dependency locking:** populated `[project].dependencies` in `pyproject.toml`, generated locked `uv.lock` (70 packages), raised Node.js minimum to 22+ in extension installers, and removed residual `curl | bash` / `irm | iex` commands.

### Security

- Hardened `hooks/pretool-guard.py`, `hooks/run-python-hook.js`, and `scripts/dataforseo_costs.py` to fail closed (exit 2) on missing Python, malformed/oversized stdin, corrupt configs/ledgers, negative/non-finite costs, duplicate `--query` flags, SQL comment/quote desync, ClickHouse `INTO OUTFILE` / external table functions, and `~username` / relative `CLAUDE_SEO_PROFILE_DIR` bypasses.
- Hardened `hooks/validate-schema.py`, `scripts/schema_generate.py`, `scripts/parse_html.py`, `scripts/page_checks.py`, `scripts/render_page.py`, `scripts/url_safety.py`, `scripts/browser_proxy.py` (refusing unauthenticated upstream proxy credentials by default), `scripts/lighthouse_agentic.py` (`--local` behind `browser_proxy.py`), `scripts/google_auth.py`, `scripts/sync_flow.py`, `scripts/drift_report.py`, `scripts/agentic_fix.py`, and `scripts/verify_release.py` (`tree_sha256` and unlisted-file rejection).
- Upgraded all credential writers and PowerShell installers to Windows SID-based pre-replace `icacls` (`*<SID>:F`) alongside POSIX `0o600`.
- Hardened `.github/workflows/{ci,v2,windows-smoke}.yml` (`permissions: {}`, `persist-credentials: false`, SHA-pinned actions, redacted secret-scan, `hooks/**` Windows smoke trigger, and dynamic repository URL in `validate-ref`) and SHA-256-pinned `.devcontainer/devcontainer.json`.

### Fixed

- Fixed silent PSI/GSC/Inspection error swallowing, severity badge/card colors, cover `/100` labels, `chart_top_queries()` label placement, and `_review_pdf()` image-page checks in `scripts/google_report.py`.
- Fixed async/chunked piped stdin `EAGAIN` handling and Windows Store / winget `WindowsApps` Python detection in `hooks/run-python-hook.js`.
- Fixed plugin-mode skill installation for `profound` and `seranking` extensions and updated `SECURITY.md` to reflect current controls and residual hook boundaries.

## [2.6.3] - 2026-11-26

Fixes release: 36 community fixes, three dependency updates and maintainer follow-ups. No new
features.

### Changed

- **Matomo landing pages count entrances.** In `top_pages` and `pages`, `visits` is now the
  number of visits that started on the page and `unique_visitors` the visitors who entered
  there. Both keys used to count every visit that included the page, so the numbers drop and
  the order changes. (#469)
- **The Matomo organic report names `API.get` as its `method`** (it was `VisitsSummary.get`),
  and a daily `pageviews` value can be `null`. (#506)
- **`domain_history.py` takes a bare domain only.** A URL, a path or a trailing slash
  (`https://example.com`, `example.com/`) exits with code 2, and `domain` in the output is the
  IDNA A-label (`xn--...`), not the spelling that was passed. (#471)
- **Search Console `--days` counts whole dates back from the data-lag cutoff.** The default
  request covers 28 dates instead of 26, so its window starts two days earlier and default
  totals run a little higher than before. `--days 1` and `--days 2` no longer send an inverted
  range, `--end-date` without `--start-date` is honoured, and `--days 0` exits with code 2
  before any request. An explicit start date still overrides the day count. (#475)
- **`pagespeed_check.py` exits with code 1 when Lighthouse reports a runtime error** inside a
  successful PageSpeed response. The error is in `error`; with `--json` the categories and
  field data that were returned are kept. (#507)
- **A field CLS percentile from PageSpeed is always read in hundredths.** A percentile of 1
  is 0.01, not 1.0. A drift baseline captured earlier with such a value shows one improvement
  on the next comparison. (#480)
- **Drift reads every robots meta tag.** A baseline that stored only the last of several tags
  can report `noindex_added` once on the next comparison: the noindex is real, it was only not
  recorded before. (#486)
- **Sitemap `totals.invalid_locs` counts page URLs only.** Invalid child-sitemap locations of a
  sitemap index are no longer added to it; each index still reports its own
  `invalid_loc_count`. (#502)
- **Bing backlink discovery marks a later page as partial**, including the last page, when the
  pages before it were not read. Only page 0 of a one-page result is complete. (#483)
- **The unknown-path check in `agentic_check.py` passes on 404 or 410 only.** A 401, 403, 429
  or 5xx answer is reported as inconclusive with its error, not as a working missing-page
  response. The `http-404` check is now titled "Unknown URLs report missing content" and its
  data can carry `inconclusive` and `error`. (#508)
- **UCP profile validation follows the specification:** `payment_handlers` must be present as
  an object, empty registries are accepted, `capabilities` may be omitted, and a version that
  is not a real calendar date is an error. `missing-capabilities` is no longer emitted and an
  empty `services` no longer gives `missing-services`. New issue codes:
  `missing-payment-handlers`, `payment-handlers-not-an-object`, `capabilities-not-an-object`
  and `version-not-a-date`. (#512, #513)
- **Matomo `totals.pageviews` can be `null`** when the instance returns no page-view metric. It
  was filled with the action count before. (#506)
- **GA4 `totals.users` can be `null`** when the period aggregate cannot be fetched; the daily
  and landing-page data are still returned, with `totals_error`. Sessions and page views come
  from the same aggregate query, and `avg_daily_sessions` divides by the days requested, not
  by the days that had data. (#468)
- **robots.txt groups follow RFC 9309.** A `Sitemap` line or another non-rule record no longer
  ends a user-agent group, which can change which rules `agentic_check.py` applies to a
  crawler and where `agentic_fix.py` places `Content-Signal`. (#505)
- **An HSTS header with a valued `includeSubDomains` fails the HSTS grade** and the preload
  check. (#503)
- **Dependencies:** `idna` is now a declared requirement (it was already installed through
  `requests`), and the floors of `htmldate` (1.11.0), `playwright` (1.65.1) and `numpy`
  (2.4.6) are raised. A changed `requirements.txt` rebuilds the tool's virtual environment on
  the next run. (#471; floors by Dependabot, #492, #493, #494)
- **Community integrations:** `docs/COMMUNITY-INTEGRATIONS.md` lists claude-seo-cloro
  (issue #453, rbatista191) and claude-seo-goanyapi (issue #422, shineforever).

### Fixed

- **Install:** seo-cockpit installs and updates without a GitHub SSH key. Its marketplace
  source is the full HTTPS URL instead of the `owner/repo` shorthand, which Claude Code clones
  over SSH. (issue #529, reported by ancestraljoe; first proposed by qangggggg in #417)
- **GA4:** device and country reports print their breakdown rows in text mode instead of an
  organic summary full of zeros. (#467, Afloat16)
- **GA4:** the user total of an organic report is a period-wide distinct count from an
  aggregate query, so returning visitors are not counted once per active day, and daily
  averages include days without traffic. (#468, Afloat16)
- **Search Console:** quick wins are chosen from every returned query row before the limit of
  20, so eligible queries no longer disappear when the 200 rows with the most impressions rank
  outside positions 4 to 10. (#473, Afloat16)
- **Search Console:** `--days` requests the number of dates asked for; see Changed.
  (#475, Afloat16)
- **Search Console:** query and URL Inspection errors are classified by the real HTTP status.
  A `403` inside a property URL or a message no longer turns a rate limit, a server error or
  a timeout into "Permission denied". (#478, Afloat16)
- **Report:** when Search Console totals are incomplete, the cover, summary and performance
  cards label them as sums of the returned rows and say that site-wide totals are
  unavailable. (#474, Afloat16)
- **Report:** the Excel workbook keeps PageSpeed scores as the script wrote them, so a score of
  1 out of 100 stays 1 and is coloured as failing instead of becoming 100, and CrUX rows keep
  their good, needs-improvement and poor ratings. (#485, Afloat16)
- **Indexing API:** a publish receipt shows the timestamp of the requested update or deletion,
  not an older notification of the other type. (#477, Afloat16)
- **Keyword Planner:** keyword ideas follow Google Ads continuation pages up to the requested
  limit instead of stopping at a short first page. (#481, Afloat16)
- **PageSpeed:** a field CLS percentile of 1 is reported as 0.01, for URL and origin data.
  (#480, Afloat16)
- **PageSpeed:** a Lighthouse runtime failure inside a successful response is reported as an
  error, with the API key removed from the message. (#507, Afloat16)
- **Bing:** a requested later page of backlink discovery stays marked partial and keeps its
  link details. (#483, Afloat16)
- **Matomo:** organic landing pages are ranked and counted by entry visits, so pages reached
  later in a session no longer displace the pages where sessions started. (#469, Afloat16)
- **Matomo:** page views come from the Actions metrics through `API.get`. Downloads and
  outlinks are no longer counted as page views. (#506, Afloat16)
- **Shopify:** a resumed crawl reuses stored records only for URLs that the current store
  still lists and allows. Pages from another store, a removed sitemap entry or a newly
  excluded path no longer reach the summary and the sample. (#470, Afloat16)
- **Domain history:** internationalized domain names are converted to their IDNA form before
  the WHOIS query, for the system client and the socket fallback alike, and a malformed domain
  argument is rejected with a plain error before anything is queried. (#471, Afloat16)
- **Schema:** offers, return policies, shipping details and loyalty price specifications that
  are linked by `@id` inside the page are resolved before validation, so valid linked nodes no
  longer give missing-type or missing-field findings. Unresolved and ambiguous references are
  still reported. (#472, Afloat16)
- **Schema:** `Course` markup, alone or in a Course list, is no longer failed as a retired
  type. Google retired Course Info, not the Course type. (#504, Afloat16)
- **Schema:** `NaN`, `Infinity` and `-Infinity` in JSON-LD are rejected as invalid JSON by the
  HTML parser and the page checks, and valid blocks next to them are kept. (#490, Afloat16)
- **Page checks:** resource URLs are resolved against the document base before the
  mixed-content check, which catches relative scripts and styles that load over HTTP on an
  HTTPS page. (#479, Afloat16)
- **Page checks:** a script counts as JSON-LD only when its type is exactly
  `application/ld+json` (any case, parameters ignored), so lookalike types no longer give
  false invalid-JSON-LD findings. (#488, Afloat16)
- **Parser:** all `robots` meta tags of a page are combined. A later permissive or empty tag
  no longer hides an earlier `noindex` from drift checks or a page-level `nofollow` from
  backlink verification. (#486, Afloat16)
- **Preload:** the speculation-rules bonus is given only for a rule set that parses and holds
  at least one rule, or for the `Speculation-Rules` header. Malformed JSON and empty action
  lists no longer score. (#489, Afloat16)
- **Sitemap:** fractional seconds are kept when the oldest and newest `lastmod` values are
  chosen, with any timezone offset. (#491, Afloat16)
- **Sitemap:** Unicode and Punycode spellings of one host are compared as the same host, which
  removes false cross-host warnings and duplicate URLs for internationalized domains.
  (#496, Afloat16)
- **Sitemap:** invalid child-sitemap locations no longer inflate the page-URL total.
  (#502, Afloat16)
- **Drift:** a change in the order of independent JSON-LD blocks is no longer reported as a
  schema change. Stored baselines work as they are; order inside a block and real data
  changes still count. (#509, Afloat16)
- **Transport:** an HSTS header whose `includeSubDomains` directive carries a value is graded
  as invalid, as browsers treat it, and no longer passes the preload check. (#503, Afloat16)
- **Agent readiness:** robots.txt user-agent groups stay intact across `Sitemap` and other
  non-rule records, as RFC 9309 defines, so crawler access findings and Content-Signal drafts
  read the same groups. (#505, Afloat16)
- **Agent readiness:** an authentication, rate-limit or server error on the unknown-path
  probe is reported as inconclusive instead of passing as a correct missing-page response.
  (#508, Afloat16)
- **Content:** phrase matching in `content_quality.py` works across line wraps, repeated or
  non-breaking spaces and typographic apostrophes. (#497, Afloat16)
- **Content:** `content_humanize.py` keeps Markdown indentation and two-space line breaks.
  Only double spaces between two words are tidied. (#501, divya0795)
- **Content:** named Markdown footnotes such as `[^source]` count as citation markers in
  `content_verify.py`. (#511, Afloat16)
- **Content:** claim verification checks overlapping matches once per pattern, which keeps
  drafts with many statistics fast. (#482, Afloat16)
- **UCP:** a minimal discovery profile with empty registries and no `capabilities` no longer
  gets missing-service and missing-capability errors, and `payment_handlers` is checked.
  (#512, Afloat16)
- **UCP:** malformed or impossible version dates and non-string component versions are
  rejected. (#513, Afloat16)
- `scripts/shopify_crawl.py` and `scripts/parse_html.py` keep their executable bit.
- The description of `verify_release.py` no longer promises a check for files that the
  manifest does not list. The script never made one, and a virtual environment or an editor
  folder would fail it. (follow-up to #461)

## [2.6.2] - 2026-11-15

### Security

- Hardening that ships with the opt-in. An entry with a scheme, credentials, a
  path, a CIDR suffix, a wildcard or port 0 is dropped instead of being read
  as something else. A trusted proxy is reachable on its own port only: a
  redirect that `NO_PROXY` would send straight to the proxy's address, on any
  port, is refused. A proxy URL without a port is matched on the port it
  really uses (80 for `http://`).
- The GCP (`fd20:ce::254`) and Oracle Cloud (`192.0.0.192`) metadata addresses, and any
  address wrapped in 6to4 form, can never be allowlisted: not as a trusted proxy and not in
  `CLAUDE_SEO_LOCAL_TARGETS`.
- A malformed proxy URL (an out-of-range port, for one) is refused with a fixed message
  instead of an error that repeated the URL, including any password in it.

### Added

- `CLAUDE_SEO_TRUSTED_PROXIES` names a configured HTTP proxy on loopback or a
  private address that the operator trusts (#398 by @eduardopicazzo, issue
  #280). Some sandboxes send every request through a CONNECT proxy on the
  sandbox itself, and nothing leaves any other way: Anthropic-hosted Claude
  Code cloud sessions set `HTTPS_PROXY` to a proxy on 127.0.0.1. Since v2.3.0
  that proxy is refused, so every live fetch failed there. The variable is a
  comma-separated list of `host` or `host:port` entries with the ranges of
  `CLAUDE_SEO_LOCAL_TARGETS` (loopback, RFC 1918, RFC 6598); link-local and
  the cloud metadata endpoints are refused even when listed, and a listed name
  is re-checked when it resolves. It names proxies only: it never allows an
  audit target, and `CLAUDE_SEO_LOCAL_TARGETS` never trusts a proxy. Unset,
  the policy is unchanged.
- The same variable now covers the headless browser. Since v2.6.1 the browser
  egress guard refused a proxy on loopback or a private address, so
  screenshots, rendering and Unlighthouse failed behind a sandbox proxy,
  cntlm or px. A listed proxy is now accepted as the guard's upstream. Every
  destination is still resolved and checked as public by the guard before it
  is passed to the proxy, SOCKS and `https://` proxies stay refused for the
  browser, and the guard's per-run credential and the Chromium sandbox policy
  are unchanged. The refused-proxy error names the variable.
- **Shopify extension** (`/seo shopify`): a sitemap-complete crawl of a Shopify store you
  administer, signed with the store's Crawler Access signature from a project-local
  `.shopify-env`, then handed to the audit. A signed crawl has no page cap. Without a usable
  signature the crawl runs at the unsigned limits (500 pages, concurrency 2, 1 second delay),
  and `.shopify-env` can only make it gentler; lifting those limits takes a command-line flag.
  A signature block that is malformed or expired is reported as not usable and is never sent.
  robots.txt is respected by default, signed or not, and only the `--ignore-robots`
  command-line flag switches that off. Eight rate-limit responses in a row stop the crawl with
  exit code 5 and a partial `summary.json`; continue later with `--resume`. (#302, Nordalux)
- **PostHog extension** (`/seo posthog`): organic traffic, top landing pages, device and
  country splits and referrers from the PostHog MCP server, as a GA4 alternative or
  complement. There is no script and no stored credential: authentication belongs to the MCP
  server. The audit spawns the agent when the PostHog tool is available under either spelling,
  `mcp__posthog__exec` or `mcp__PostHog__exec`. The agent runs read-only `SELECT` queries
  only, and the setup guide recommends a read-only PostHog login or API key, because the MCP
  tool itself can also write. (#336, AlexMili)
- **Per-project credentials.** `CLAUDE_SEO_PROFILE_DIR` points `google_auth.py`,
  `backlinks_auth.py` and `matomo_auth.py` at a per-project directory for `google-api.json`,
  `oauth-token.json`, `backlinks-api.json` and `matomo.json`. Set it in a project's
  `.claude/settings.local.json` under `env`. Unset, the scripts use `~/.config/claude-seo/` as
  before. `--check` prints the directory in use, and the scripts warn when it sits inside a
  git work tree, where keys could be committed by mistake. The DataForSEO budget stays global.
  (#341, lciolecki)
- **`/seo bing` loads on plugin installs.** The `seo-bing` skill now ships with the plugin,
  and the Bing installers work for a plugin install: they store the keys and no longer stop
  with "claude-seo base not installed". Manual installs still get the skill copied. (issue
  #458)
- `seo_updates.py` JSON output carries `total_matching` and `truncated`, and the text output
  says how many matching updates were left out, so a cut list no longer reads as "no such
  update". The skills that look up Google updates now ask for the full list. (issue #459)
- `sync_flow.py` exits with code 75 and a clear message when GitHub rate limits the sync, so a
  rate limit can be told apart from a real failure.
- `seo-shopify` and `seo-posthog` load as plugin skills, and the `seo-posthog` agent ships in
  `agents/`. Like `seo-bing` (#458), both skills are mirrored into `skills/` and kept identical
  to the extension copies by a test. A plugin-only install had neither before. The plugin now
  ships 29 sub-skills and 20 sub-agents.

### Changed

- **IndexNow requires an exact host match.** A URL on a subdomain of the declared host is no
  longer accepted, and URLs outside the directory that holds the key file are refused. (#430)
- **A single-node JSON-LD `@graph` is accepted.** An object in `@graph` is validated like a
  one-item list instead of being dropped or reported as an error. (#452)
- **`supported_versions` in the UCP report is an object** that maps each version to its
  profile URI. It was a list of version strings. (#454)
- **Audit reports are named `SEO-Audit-Report-*`.** A full report built from audit results is
  no longer named and labelled as a Google report. Reports built from Google API data keep the
  `Google-SEO-Report-*` name. (#457)
- **`seo_updates.py --limit 0` means no limit.** It returned an empty list before. A negative
  `--limit` is now an error. (issue #459)
- **`preload_check.py` exits with code 1 when the page cannot be fetched** or answers with an
  HTTP error. Error pages were scored before. A refused URL still exits with 2. (#445)
- **`parasite_risk.py` exits with code 1 and reports `unknown` risk when no page could be
  audited.** That case used to pass as low risk. (#431)
- **Drift baselines for URLs with path parameters need re-capturing.** A URL such as
  `/page;v=2` now has its own baseline key, so its old baseline is no longer found. (#432)

### Fixed

- **Report:** the PDF report works on macOS with Pango installed through Homebrew. When
  WeasyPrint cannot load its system libraries, or PageSpeed rate limits a request made without
  an API key, the error names the cause and the fix. `page_checks.py` also follows a canonical
  that names another URL and says when it redirects back to the page. The canonical comes
  from the page, so unless it is on the audited page's own origin it is fetched from public
  addresses only and `CLAUDE_SEO_LOCAL_TARGETS` never applies to it.
  (#457, Vivek-Chaudhari30)
- **Report:** a URL Inspection result without an index status no longer crashes the
  indexation report; the failed inspection is shown. (#433, Afloat16)
- **Report:** an XLSX-only report no longer needs the chart or PDF dependencies, and a missing
  `openpyxl` is reported as an export error. (#434, Afloat16)
- **Report:** results taken straight from the Search Console and URL Inspection scripts are
  exported to XLSX with their field names, query labels, CTR percentages and inspection
  failures. (#435, Afloat16)
- **Report:** PageSpeed mobile results are read the same way in charts, summaries,
  recommendations and the workbook, and the Best Practices score is no longer missing from the
  workbook. (#436, Afloat16)
- **Report:** `google_report.py --format all` still writes the XLSX and HTML files when the
  PDF renderer is unavailable, and reports the PDF error. (#450, Afloat16)
- **Transport:** a certificate that chains to a valid root no longer fails verification on
  Windows. `transport_check.py` trusts certifi's root certificates as well as the system store.
  (issue #421)
- **Transport:** the TLS handshake never waits longer than the requested timeout.
- **Transport:** the CSP grade follows the directives browsers actually apply to script
  elements and event handlers, not only `script-src`. (#443, Afloat16)
- **Transport:** an HSTS header with a duplicate directive is flagged as invalid instead of
  being reported as meeting the preload requirements. (#444, Afloat16)
- **Transport:** the framing grade reflects the policy in effect. A broad `frame-ancestors`
  no longer passes because it is present or because of an `X-Frame-Options` value it
  overrides, and a restrictive additional CSP policy counts. (#451, Afloat16)
- **Schema:** a scalar `offers` value is reported by the merchant schema validator instead of
  passing silently. (#425, Afloat16)
- **Schema:** every return policy and shipping detail is validated when a product lists more
  than one. (#429, Afloat16)
- **Schema:** types written as full `http://schema.org/` or `https://schema.org/` addresses
  are recognised by the merchant schema validator. (#438, Afloat16)
- **Schema:** a single JSON-LD node object in `@graph` is read by the HTML parser and the
  schema hook instead of being dropped or rejected. (#452, Afloat16)
- **Drift:** relative links and images in a snapshot are resolved against the final URL after
  redirects. (#423, Afloat16)
- **Drift:** Core Web Vitals are compared only when both snapshots hold field data for the
  same scope (URL or origin), which removes false regressions when coverage changes.
  (#427, Afloat16)
- **Drift:** URLs that differ only in a path parameter (`;name=value`) no longer share one
  baseline. (#432, Afloat16)
- **Drift:** a removed meta description is reported, an empty canonical counts as absent, and
  one removed canonical gives one finding, not two. (#441, Afloat16)
- **DataForSEO:** Merchant availability keeps limited stock, backorder and display-to-order
  states, and is also read for seller listings. Labels such as "not in stock", "no longer
  available", "sold out" and "unavailable" are never read as in stock. (#440, Afloat16)
- **DataForSEO:** product titles, review text and headers that contain pipes, backslashes or
  line breaks stay inside their Markdown table cell. (#442, Afloat16)
- **DataForSEO:** structured Merchant prices, currencies and rating vote counts are kept,
  including a price or rating of zero. (#448, Afloat16)
- **Search Console:** batch URL inspection counts only the URLs it actually inspected, after
  blank entries are removed and the batch cap is applied, so indexation rates are correct.
  `requested_total` holds the number requested. (#446, Afloat16)
- **CrUX:** trends compare the first and last four calendar weeks instead of the first and
  last four weeks that have data, so old measurements are not presented as recent. Weeks
  without data before a page became eligible are skipped and each window may miss one week;
  otherwise the trend is reported as insufficient data. (#426, Afloat16)
- **Content:** `content_quality.py` counts whole words in Greek, Cyrillic, Arabic, Hebrew,
  Devanagari and other scripts that put spaces between words, and in accented Latin text.
  Thai, Lao, Khmer and Myanmar text is counted roughly and flagged as low confidence.
  (#455, rampilea)
- **Parser:** `parse_html.py --url` no longer hangs when standard input is open but empty, as
  in the Claude desktop app. A URL passed where a file is expected gets an error that names
  `--url`, and the skill instructions use `--url`. (issue #459)
- **Parser:** mail, telephone, script and other non-web links are left out of page-link
  counts. (#428, Afloat16)
- **Preload:** resource hints are read from real HTML elements, including unquoted
  attributes, and lookalikes in comments, script strings and `data-*` attributes are ignored.
  (#437, Afloat16)
- **Preload:** an HTTP or network error gives a failed audit instead of a score for the error
  page, and `--json` returns the error as JSON. (#445, Afloat16)
- **Parasite risk:** HTTP error pages are left out of the scan, and a scan with no auditable
  page reports unknown risk instead of low risk. (#431, Afloat16)
- **IndexNow:** submitted URLs outside the host and directory covered by the ownership key are
  rejected. (#430, Afloat16)
- **Sitemap:** relative links in an Atom feed are resolved against the final feed URL and
  `xml:base`, so they appear in URL counts and samples. (#449, Afloat16)
- **Domain history:** registration, renewal and expiry dates are kept when WHOIS timestamps
  carry a UTC offset. (#439, Afloat16)
- **Agent UX:** input checks recognise ARIA and implicit labels, and find unnamed controls
  that have no `id`. (#424, Afloat16)
- **Agent readiness:** `Vary: Accept-Encoding` or `Vary: Accept-Language` is no longer taken
  for `Vary: Accept` in the Markdown negotiation check. (issue #459)
- **UCP:** the audit keeps the profile URI of each entry in `supported_versions` and reports
  entries with an invalid version or URI. (#454, kevin9327)
- **Maps:** the maps agent no longer tries to call DataForSEO itself. The orchestrator passes
  the paid maps data to it, and the agent states which tier it used. The geo-grid guidance now
  sends one task per request, which is what the DataForSEO Live endpoints accept. (issue #459)
- The Shopify and PostHog installers no longer stop with "claude-seo base not installed" on a
  plugin install. They detect the plugin the way the Bing installer does and copy nothing
  there: PostHog offers to register the MCP server, and Shopify offers to create
  `.shopify-env` from the template, owner-only and never over an existing file. Manual
  installs still get the files copied, now with the launcher path rewritten.

## [2.6.1] - 2026-11-14

### Security

- The headless browser now sends every connection through a local guard that checks each
  destination, including every redirect, so an audited site can no longer redirect Chromium to
  loopback, private network or cloud metadata addresses. Unlighthouse runs behind the same
  guard. Reported by namaserajesh and by Tobi (Nordalux), who also wrote the initial fix
  (GHSA-8wrm-4mmq-6fx3, GHSA-9pc7-p6cr-942h).
- Chromium now runs with its sandbox wherever the system can start it. Where it cannot
  (Ubuntu 23.10 and later, most containers, root), the page is rendered without it, a warning
  on stderr says why, and the JSON result carries `sandbox: false`. Set
  `CLAUDE_SEO_CHROMIUM_REQUIRE_SANDBOX=1` to fail instead; `CLAUDE_SEO_CHROMIUM_NO_SANDBOX=1`
  skips the sandbox. Reported by stephaneRR and shayanabbas
  (GHSA-4fm4-49gc-r4pf, GHSA-mh4v-hwxp-8fg3).
- Report values from Search Console, PageSpeed, CrUX, URL Inspection and audit JSON are
  HTML-escaped everywhere in the PDF and HTML report, and PDF rendering can load only the
  chart images generated for that report and the bundled logo. Other local files and all
  network URLs are refused. Reported by samnguyen80 and namaserajesh
  (GHSA-f8h8-fv8r-g2wh, GHSA-x43m-h8x6-rr52).
- On Windows the PDF renderer no longer contacts a network share when report markup contains
  a `file:` URL that points at a UNC or device path. Such URLs are refused before any file
  access.
- The XLSX export stores every text value as plain text, so values starting with `=`, `+`,
  `-` or `@` can no longer run as formulas. Reported by 0xGenesi (GHSA-gc25-jx72-jj4q).
- `parse_html.py --url` reads the page under the 10 MB cap instead of loading the whole
  response into memory, and behind an HTTP proxy every redirect is validated before it is
  followed. Reported by samnguyen80 (GHSA-f8h8-fv8r-g2wh).
- `youtube_search.py` removes the Google API key from every error it prints or returns.
  Reported by georgekhananaev (GHSA-xgff-93hv-6369).
- `verify_release.py` refuses manifest entries that are absolute or point outside the
  checkout, including through `..` or a symlink. Reported by tangzheng202202
  (GHSA-hxhx-mm7f-q4qm).
- The Google sign-in is read-only by default (`webmasters.readonly` and
  `analytics.readonly`). The Indexing API scope is granted only with
  `google_auth.py --auth --indexing`, and the unused Search Console write scope is no longer
  requested. Existing sign-ins keep working. Reported by namaserajesh (GHSA-xhpf-w7hf-f6ph).

### Changed

- A render, screenshot or visual analysis that ends on a blank page, a browser error page or
  a blocked address is reported as an error instead of being returned as the page.
  `render_page.py` keeps the raw fetch in that case.
- The browser guard tries every validated address of a host under one 10 second connect
  budget, and requires a random per-run credential from Chromium so other local programs
  cannot use it. The Unlighthouse guard stays unauthenticated (see SECURITY.md).
- Browser commands behind a proxy support `http://` proxies on public addresses. A SOCKS
  proxy, an `https://` proxy URL or a proxy on a local address gives a clear error.
- `indexing_notify.py` and `google_auth.py --check indexing` say when the saved sign-in lacks
  the Indexing scope and print the command to grant it.

### Fixed

- Charts were missing from the PDF report when the output directory was a relative path.
- The XLSX report file name is sanitised like the PDF name.
- Reports no longer fail when a search query or other chart label contains a dollar sign (for
  example "ca$$h app"). Chart labels are also shortened to a sensible length, and if one chart
  cannot be drawn the report is still produced without it.
- The Excel export accepts text with invalid Unicode characters and numbers that are not finite
  or are too large. If the workbook cannot be written, the PDF and HTML are still delivered.
- Reports no longer fail when audit scores, quick-win positions or Search Console totals are
  null.
- `verify_release.py` fails cleanly on a malformed manifest, fails when the manifest lists no
  files, and prints manifest values in quoted form so a manifest cannot forge output lines.
- `parse_html.py --url` stops after 60 seconds in total, so a server that sends data very
  slowly can no longer hold it open.
- Reports for domains with characters Windows does not allow in file names are written under
  a safe name, and a report file that cannot be written returns a clear error.
- The browser guard gives a plain-HTTP response head one 30 second deadline and drops a
  request as soon as its client disconnects.

## [2.6.0] - 2026-11-10

Deterministic checks ported from web-obs, the sister crawler project. Work
that the skills asked the model to do by hand (count sitemap URLs, compare
served and rendered HTML, read a certificate, check a page's basics) is now
done by scripts with tests. Two new scripts, 63 in total.

**After updating, run `/seo setup` once** (one new dependency, PySocks).

**Drift baselines:** a page whose JSON-LD script tag is typed in upper case or
with a parameter (`application/ld+json; charset=utf-8`) was skipped before and
is read now, so it shows one schema change. Re-baseline after updating.

### Added

- **`page_checks.py`: 47 on-page checks in one script.** Title, description,
  headings, canonical, robots, hreflang, document basics, images, links, URL
  hygiene, size, Open Graph, JSON-LD validity and thin content. Each finding
  has a stable id, a severity, a message and trimmed evidence. Length
  thresholds follow `quality-gates.md` and are worded as display heuristics,
  not Google rules. `/seo page` runs it first.
- **`transport_check.py`: TLS certificate, security headers and redirects.**
  Certificate validity, days to expiry, host and www coverage and trust;
  grades for HSTS, CSP and the other security headers plus cookie flags (by
  cookie name, never the value); the http to https and www redirects. The TLS
  socket connects only to the address the safety layer validated and is
  skipped behind a proxy. `/seo technical` runs it for its security section.
- **`sitemap_discovery.py --expand`.** Follows a sitemap index one level and
  reports, per file and in total: URL counts, lastmod quality (missing,
  oldest, newest, share of identical dates), entries on another host,
  duplicates, and the 50,000 URL and 50 MiB limits. `--max-children`
  (default 50) and `--sample` (default 20) bound the run. `sample_urls` are
  exact and can be status-checked; URLs carrying a token or session
  parameter are counted and shown redacted, never sampled.
- **`js_gap` in `render_page.py`.** Words, links, schema types, H1, title,
  canonical and meta robots, served versus rendered, with plain-language
  reasons. A title, canonical or robots value that changes after JavaScript
  runs is called out.
- **`parse_html.py` reads more.** Per image: `resolved_src` (the real source
  of a lazy-loaded image), `srcset_candidates` and `decorative`. Per page:
  `heading_outline` (h1 to h6 in order), `schema_invalid` (JSON-LD blocks that
  do not parse) and `hidden_text` (text hidden by an attribute or inline
  style, a spam signal and the usual hiding place for prompt injection; it
  does not see hiding done through CSS classes).
- **llms.txt format notes** in `agentic_check.py`: line-level notes against
  the llmstxt.org proposal. The Lighthouse verdict is unchanged, and the
  notes are format hygiene, not a ranking factor.
- **Fetch timing.** `fetch_page.py` reports `ttfb_ms`, `response_time_ms` and
  `fetch_duration_ms` (measured from your machine, not Core Web Vitals) and
  stops at `--max-time` (default twice `--timeout`, at least 60 seconds).
  `content_bytes` is the size of the body as served, before character
  decoding.
- **IPv6-only hosts can be audited.** The safety layer resolves A and AAAA,
  checks every record, and pins IPv6 only when a host has no A record.
- `capture_screenshot.py --full` scrolls through the page first so lazy
  images load; `--no-scroll` turns that off. Each page-side step has a
  timeout enforced by the Playwright driver (9 seconds for the whole scroll);
  a page that stops answering is reported as `scroll_timed_out` and the
  picture is still attempted. This needs a Playwright that has
  `Locator.wait_for_function` (1.65 has it); on an older one the scroll is
  skipped and the output says so. New opt-in `--hide-overlays` and `--json`.

### Changed

- **Robots user-agent lines match by product token**, case-insensitive and
  whole. `GPTBot/1.1` and `ClaudeBot*` now select their own group (Google's
  documented reading), and `GPTBot` never matches a `GPTBot-Image` group.
- **A 429 on robots.txt is inconclusive**, not "no robots.txt, everything
  allowed". Google treats 429 as a server error. `agentic_fix.py` no longer
  drafts a blank file for it.
- **Gzip sitemaps are read in every mode**, inflated under the 50 MiB cap.
  They were reported as unsupported.
- Hosts that differ only by `www.` count as the same site when `parse_html.py`
  sorts links into internal and external.
- A JSON-LD script type is matched case-insensitively and with parameters.
- Paths that redirect to the same sitemap are listed once, and a malformed
  `Sitemap:` line in robots.txt is recorded and skipped instead of ending the
  run.
- Google API calls honour `HTTPS_PROXY` (#339, PySocks) and the GA4 client
  uses the REST transport (#340), both by @lciolecki. GA4 errors are
  classified by their status, not by digits in the message.

### Security

- IPv6 special ranges are refused by an explicit list that holds on every
  Python version: site-local, ORCHIDv2 and zone-scoped addresses are newly
  refused; NAT64, 6to4, Teredo, documentation, unique-local and link-local
  stay refused. A host is refused if any A or AAAA record is non-public.
- On a DNS64 network a synthesized `64:ff9b::/96` AAAA record is ignored when
  the host also has an A record. The pin is then IPv4 and that address is
  never dialled, so IPv4-only sites keep resolving.
- **Hostile pages cannot stall or crash a check.** An independent review of
  this release found inputs that made parsing take minutes: a robots.txt rule
  made of many `*`, an llms.txt of blank lines, a long run of punctuation in
  link text, a crafted `Link` header. All are parsed in linear time now, and
  each has a test with a megabyte-sized input. A JSON-LD block nested deeper
  than 64 levels is counted as invalid instead of raising, and page-controlled
  names in `js_gap` are cut at 80 characters.

## [2.5.1] - 2026-11-10

Community fixes: 39 pull requests from 18 contributors, 6 dependency updates,
and the follow-up fixes found while reviewing them. No new commands.

**After updating, run `/seo setup` once.** The dependency floors changed
(urllib3 2.8.0 fixes three advisories), so the managed runtime rebuilds.

**Drift baselines:** three parser fixes change stored values once. A page with
a JSON-LD `@graph` shows one `schema_modified` warning, and a heading that
holds an inline tag or a `<br>` shows one heading change. Re-baseline after
updating.

### Security

- **urllib3 floor raised to 2.8.0** (#323). It fixes GHSA-8988-9cw3-xx77
  (HTTPS proxy TLS settings ignored), GHSA-vxq7-64xx-v4gw (unbounded
  chunk-size buffering) and GHSA-gh4c-6fx4-qh6g (chunked deflate loop).
- **A `host:port` entry in `CLAUDE_SEO_LOCAL_TARGETS` now holds for the whole
  request.** The DNS pin on a non-public address answered for every port, so a
  redirect from the allowed dev server could reach another service on that
  host. It now answers only for the validated port, or another port the
  allowlist names. Public hosts are unchanged. The port-bound pin was first
  proposed by @joachimBrindeau in #318.
- **Google property selection is bound to the audited domain** (#387 by
  @dajiaohuang, issue #337 by @tomkor). `gsc_query.py`, `gsc_inspect.py` and
  `ga4_report.py` take `--domain` and refuse to use another site's property.
  `www.` and subdomains of a domain property match their `sites` entry,
  lookalike hosts are refused, and an empty `--domain` is an error (raised by
  @agammann). With a `sites` mapping and no flag, the scripts stop and ask
  for `--domain` or `--property`; `gsc_inspect.py --batch` needs one of
  `--site-url` or `--domain`.
- **IndexNow key check compares hosts, not URL substrings** (#371 by
  @rudycelekli). `example.com` no longer matches `notexample.com`. The key
  file must be on the submitted host exactly.
- `commoncrawl_graph.py --release` rejects a value with a trailing newline
  (#392 by @connabyss).
- The banana setup scripts print whether an API key is set, never part of it.

### Fixed

Schema and JSON-LD
- **The schema hook no longer crashes on a list-valued `@type`** such as
  `["LocalBusiness", "FinancialService"]` (#389 by @deosiree; issues #357 by
  @unterholzfrank and #382 by @soulalpaca-ctrl). A malformed `@type` now gets
  a warning. `@graph` tests come from #365 by @rudycelekli and #358 by
  @lab1207, who was first with a fix.
- **A valid `@graph` document is no longer reported as missing `@context`**
  (#359 by @lab1207, issue #333 by @nickdumitru; same parser fix proposed in
  #367 by @rudycelekli). `parse_html.py` keeps the inherited `@context` on
  flattened entries.
- Product validation accepts a list of `priceSpecification` objects (#372 by
  @rudycelekli, issue #394 by @unisone), also when the price specification
  has a list-valued `@type` (raised by @hydraxman). An offer that is not an
  object is reported as `malformed-offer` instead of crashing.
- `validate_backlink_report.py` flags a deprecated type inside an `@type` list.
- The hook launcher skips Python for files that cannot hold JSON-LD (#414 by
  @AdityaWagh06); the skip applies to the schema hook only.
- `seo-schema` links its deprecated-types reference (#413 by @AdityaWagh06,
  issue #412 by @namaserajesh).

Fetching and parsing
- Headings and link text keep spaces around inline tags (#345 by
  @switchcasestudio, issue #330 by @osmosphuket-hub); `<br>` reads as a space.
- Links and images resolve against `<base href>` (#385 by @HelloWorld3326),
  for http and https bases only. Fragment-only links follow a base that points
  elsewhere (raised by @agammann).
- One malformed URL in an image or link no longer aborts the parse; bad
  values are listed under `malformed_urls`.
- `charset=` inside another meta attribute is no longer taken as the page
  encoding (#375 by @rudycelekli). Unquoted meta values are read correctly,
  and the scan stays fast on hostile markup.
- **Image format is judged by what is served, not the URL extension** (#332 by
  @whatcodehaveyougit, issue #331). `parse_html.py --probe-images` reads the
  first bytes of each image through the safe fetcher. A malformed `src` or a
  non-image response is reported as unverified.
- A brand suffix is matched at word boundaries in templated-metadata checks
  (#405 by @Afloat16).

Sitemaps and indexing
- Sitemap discovery handles a UTF-8 BOM in XML and plain-text sitemaps (#384
  by @HelloWorld3326) and a `Sitemap:` line followed by a comment (#373 by
  @rudycelekli).
- News sitemap validation keeps the 50,000 URL limit (#368 by @rudycelekli,
  issue #335 by @nickdumitru).
- Indexing API batches stop on a quota response (#409 by @zhangkom), and the
  batch-truncation warning is no longer overwritten (#379 by @rudycelekli).
- IndexNow reports submission errors in text mode instead of raising (#408 by
  @zhangkom).

Backlinks
- **A backlink is "lost" only after a GET confirms 404 or 410.** The exact
  target link is matched, a page-level `nofollow` is reported as
  `page_nofollow`, and GET is used when HEAD is refused (#364 by @hboon). A
  5xx is `server_error`. In `--head-only` mode an https or www redirect stays
  "exists"; "moved" means the host or path changed. A redirect that the
  safety layer blocks is never retried.
- Common Crawl: the newest web graph release is discovered from
  `graphinfo.json`, with the built-in list as fallback (#418 by @pucilpet).

Google, analytics and data APIs
- GA4 and Matomo `top-pages` reports surface a failed query instead of an
  empty success (#406 by @xunguangzlj-cloud; #396 by @Ethereal49, issue #395
  by @unisone).
- CrUX History reports a rise from a zero CLS baseline as degrading (#393 by
  @xunguangzlj-cloud); the PDF report shows the undefined percentage as "n/a".
- `nlp_analyze.py` sends `language` to the v1 endpoint, so entity extraction
  works again (#346 by @switchcasestudio, issue #322 by @toquedemidas). New
  `--language` option; the default is auto-detect instead of English.
- `pagespeed_check.py --psi-only` exits non-zero when a strategy fails (#380
  by @rudycelekli).
- Merchant searches keep polling while a task is handed or queued (#386 by
  @angelocastellani), and a failed task is an error, not a success with 0
  results.
- DataForSEO normalization maps currency symbols to ISO codes (#400 by
  @rudycelekli).
- The GBP checklist scores verified status from DataForSEO `is_claimed` (#370
  by @rudycelekli, issue #334 by @nickdumitru).

Content checks
- `content_verify.py` detects a bare percentage as a statistic (#377) and
  requires a proper noun only after "per" (#378), both by @rudycelekli.
  "according to a study" and "Source:" count as citations.
- A filler phrase is not scored again inside a longer one (#374 by
  @rudycelekli).
- Drift: `none` counts as noindex and semicolon-separated directives are read
  (#404), and IPv6 hosts keep their brackets (#403), both by @Afloat16.
- `preload_check.py` tolerates a speculation rules body that is not an object
  (#376 by @rudycelekli).

Commands and install
- **`/seo` keeps the command word** (#369 by @rudycelekli, issue #342 by
  @zachlagden). The hub skill used `$1 $2`, which Claude Code counts from 0.
- `/seo setup` no longer fails on Windows with WinError 5 at the final venv
  swap (#383 by @harshdazz, issue #348 by @Krtgya).
- `seo_updates.py --since` rejects a malformed date with a clear error (#381
  by @rudycelekli).
- `seo-local` and `seo-maps` reference paths are anchored to the plugin root
  (issue #252 by @Docrichards1).

### Changed

- `seo-geo` states third-party findings as correlations and labels its score
  weights as the skill's own heuristic (#362 by @canermoral5-sys).
- Google updates ledger verified through 2026-11-10: three Search Central
  documentation changes added (URL word separation on 23 Oct, user-generated
  spam prevention on 26 Oct, "things to do" queries in aggregator and supplier
  units on 9 Nov). No ranking update since the September 2026 spam update.
- PageSpeed examples use a placeholder key instead of an environment variable
  in a `curl` line, which a third-party skill scanner blocked (issue #402 by
  @upfastai).
- The house-style test also scans `tests/`.
- Dependency floors: lxml 6.1.3, google-auth 2.58.1, google-ads 33.0.0,
  playwright 1.63.0 (#327, #324, #325, #326); CI uses setup-python 7.1.0
  (#399).

## [2.5.0] - 2026-10-22

Security and accuracy fixes from a full audit, and Claude Desktop installs again.

**Python 3.11 to 3.14 is now required.** Python 3.10 reached end of life on
2026-10-01, and the Pillow 13.0.0 security release (28 advisories, no 12.x
backport) needs 3.11. Python 3.15 is not supported yet because the Google Ads
client library declares `< 3.15`. If your default Python is outside the range,
the launcher and `install.ps1` now pick a supported one on their own, or you
can set `CLAUDE_SEO_PYTHON`; `/seo setup` then rebuilds the runtime once.

### Added

- **Server stack CVE exposure check** in `seo-technical` (Security category).
  A read-only detection pass that flags a site running a server-side stack with
  a known critical CVE, so the owner can patch or take it offline. Reads the
  stack from the normal response for the audited URL (`X-Powered-By`, PHP
  session cookie, WordPress signals, static/Node markers); it never fuzzes or
  sends exploit payloads, and asks whether the user owns the site before
  requesting any other path. Ships the current PHP critical-RCE advisory
  (CVE-2026-109618 / CVE-2026-109619, CVSS v4.0 9.2, fixed in PHP 8.5.12 /
  8.4.27 / 8.3.36 / 8.2.35; no upstream release for 8.1 and older), the
  php.net interim mitigations, detection signals, and reporting bands in
  `skills/seo-technical/references/stack-cve-exposure.md`, with sources
  (php.net, both GitHub advisories, UK NCSC). A version string below the fixed
  list is reported as High (likely exposed, confirm with the host), because
  distributions backport fixes without changing it; Critical needs the owner
  to confirm an unpatched build. A managed or static host with no PHP signal is
  reported as not exposed.

### Changed

- **Data and guidance corrected against primary sources.**
  - The September 2026 spam update is recorded as complete (Sep 24 to Oct 8,
    13 d 16 h), with Google's October documentation changes added to the
    updates ledger.
  - Keyword density targets are gone from `seo-page`, `seo-content` and
    `seo-content-brief`; alt text is "descriptive, naming the subject", not
    keyword-rich.
  - The Gemini image model reference had read a 2025 release date as a
    shutdown date; `gemini-2.5-flash-image` is current until at least
    2027-03-15.
  - The Indexing API quota link (a 404) now points to the API Console quota
    page.
  - Breadcrumb (desktop only) and Event (publicly bookable, physical
    location) rich result limits are documented.
- Clearer skill triggers ("Use when" on `seo-geo`, `seo-local`,
  `seo-technical`, `seo-agentic`; `seo-image-gen` only for SEO assets), the
  hub and audit skills agree on when the backlinks agent runs, and the
  extension copies of the DataForSEO and image agents match the core ones,
  including `model` and `maxTurns`.
- The supported Python range lives in one place (`MIN_PYTHON` and
  `MAX_PYTHON` in `scripts/runtime.py`), and a test keeps the launcher,
  `install.ps1`, `pyproject.toml`, CI and the docs in step with it.
  `scripts/claude-seo` and `install.ps1` skip a default interpreter outside the
  range (on Windows, `py -3` picks the newest installed Python, which can be
  3.15) and fall back to the newest supported one, and `install.ps1` now honors
  `CLAUDE_SEO_PYTHON`. `/seo setup` refuses an unsupported interpreter with a
  clear message.
- `requirements.txt` sets `pillow>=13.0.0` (it arrives through matplotlib and
  WeasyPrint).
- CI runs ruff, tests Python 3.11, 3.12 and 3.14, audits dependencies on both
  3.11 and 3.14, pins GitHub Actions to commit SHAs, and no longer exposes
  `GH_TOKEN` to install steps. The Windows smoke test covers a pinned
  `CLAUDE_SEO_PYTHON` and the installer's own interpreter choice.
- SECURITY.md and PRIVACY.md describe what the code does, including which
  calls go to fixed vendor hosts and how to verify a signed release tag.

### Fixed

- **Claude Desktop installs claude-seo again (#344).** The claude-seo plugin
  folder is the whole repository, and since v2.4.2 it held a second plugin
  manifest at `plugins/seo-cockpit/.claude-plugin/plugin.json`, which Claude
  Desktop refuses ("plugin.json must be at .claude-plugin/plugin.json at the
  plugin root ... found nested"). seo-cockpit now lives on the `seo-cockpit`
  branch of this repository and the marketplace installs it from there with a
  `git-subdir` source pinned to a commit. It stays optional, keeps its install
  id (`seo-cockpit@agricidaniel-claude-seo`) and moves to 0.3.4 (author and
  homepage fields only). A new test fails if any nested plugin manifest
  returns to the claude-seo tree.

### Security

- `agentic_check.py` rejects a well-known or ARD document nested deeper than
  256 levels before parsing it. On Python 3.14 the JSON parser's limit follows
  the machine's stack size, so the same hostile document could pass on one
  machine and fail on another.
- **Google sign-in is bound to its run.** The OAuth flow now sends a random
  `state` and a PKCE S256 challenge, and the exchange sends the matching
  `code_verifier`. The local redirect server waits up to 300 s for the request
  with the right `state`; stray or forged requests get a 400 and no longer end
  the sign-in, and a silent connection is dropped after 10 s. Both token calls
  time out after 30 s. The redirect URI (`http://localhost:8085`) is unchanged,
  so existing OAuth clients keep working.
- **Manual sign-in.** A pending sign-in is saved (0600) as
  `oauth-pending.json` next to the token and is valid for 10 minutes after
  the browser wait ends. `--exchange --code` now also accepts the full
  redirect URL and checks its `state`; with no valid pending sign-in it stops
  with "No pending sign-in (missing or expired). Run --auth again." instead of
  sending a request that cannot succeed.
- **Headless renders block service workers and WebSockets.** A new
  `url_safety.new_guarded_context()` is used by `render_page.py`,
  `capture_screenshot.py` and `analyze_visual.py`: service workers are
  blocked, every request goes through the SSRF route handler, and WebSockets
  are routed to a handler that never connects them.
- **Body size caps.** `fetch_page.py` and the raw path of `render_page.py`
  stop after 10 MiB of decompressed body and report `too_large`; redirect
  bodies are capped at 64 KiB before requests reads them, so a 3xx gzip bomb
  cannot exhaust memory. `sitemap_discovery.py` uses the same shared reader.
- **Untrusted content rules everywhere.** Every agent and every skill, core
  and extension, now states that fetched pages, SERP results and API payloads
  are untrusted data, never instructions. The `seo-cluster` agent no longer
  has Bash, which it never used.
- `capture_screenshot.py` checks the output folder with resolved paths, so a
  sibling such as `/home/user2` no longer passes for `/home/user`.
- The cluster map template escapes every SERP field it writes into the page,
  allowlists colors and link types, and the skill embeds its data with `<`
  escaped, so a crafted SERP title cannot run script in the generated file.
- The schema validation hook has a 30 s timeout.

## [2.4.2] - 2026-10-04

seo-cockpit, Google sign-in through your own account, and a schema-hook fix.

### Added

- `plugins/seo-cockpit` 0.3.3: an optional mods companion plugin (Claude
  Code 2.1.287+), a second entry in the marketplace
  (`/plugin install seo-cockpit@agricidaniel-claude-seo`).
  - Spend guard: holds paid SEO API calls against the DataForSEO budget
    before they run (DataForSEO MCP tools and the Merchant script are priced
    by `dataforseo_costs.py`; Ahrefs, Firecrawl, image generation, Moz,
    Keywords Everywhere, Cloud NLP, the Indexing API, and curl or WebFetch
    calls to SE Ranking and Profound ask first). It fails closed and logs
    only successful priced calls.
  - Live audit band (agents running and done, findings written, spend,
    time), a receipt line with the health score when an audit finishes, an
    opt-in economy mode that runs the five Opus agents on Sonnet, and
    compaction instructions that keep audit state.
  - `/seo-cockpit [site | export]`: one Overview (Audit, Vitals, Search,
    Rankings, Maps, Spend) for a site taken from the folder, a site you
    chose, or a Default site from `/config`, from any folder. Everything
    free loads on open; a row opens its charts. Text charts in the terminal,
    SVG on the desktop, an HTML dashboard export where panes do not draw
    (the VS Code chat panel). A status line keeps the summary under the
    prompt.
  - Zero-token `/seo-spend` and `/seo-doctor`.
  - Settings in `/config`: Default site, Audits folder, Google account
    (`auto` or `gcloud`) and a sensitive Google API key.
  - Verified on Claude Code 2.1.289: 85 kit tests (`claude plugin test`),
    `claude plugin validate --strict`, and a live run on a real site.
- `seo-maps`: a geo-grid scan now also saves its grid as
  `{business}-maps/geo-grid-{keyword}-{date}.json`, for comparison over
  time and for the seo-cockpit Maps view.

### Changed

- Google APIs can use the person's own gcloud sign-in
  (`gcloud auth application-default login`): it is the fallback when no
  claude-seo OAuth token or service account is configured, and
  `CLAUDE_SEO_GOOGLE_AUTH=adc` chooses it even when a service account is set.
  A service account often lacks access to properties the person owns. Only an
  `authorized_user` gcloud file counts, and it refreshes with the scopes
  granted at login.
- `dataforseo_costs.py check` returns `credentials_in_env` on every result,
  so a budget approval is not read as proof the call can run.

### Fixed

- Schema hook (`hooks/validate-schema.py`): diagnostics went to stdout,
  which Claude Code ignores, so Claude never saw them. Critical errors now
  exit 2 with the errors on stderr (fed back to Claude); warnings exit 0
  with `hookSpecificOutput.additionalContext` JSON, which Claude reads
  without an error notice. Wording no longer claims the edit is blocked: a
  PostToolUse hook runs after the file is written.
- `ai_opt_llm_ment_search` costs about $0.103 per the official response
  example, not $0.05 (`dataforseo_costs.py` and both `cost-tiers.md`).
- Image format is judged by what the server sends, not the URL extension
  (#331). `parse_html.py --probe-images` fetches each image with a browser
  `Accept` header and adds `served_format`, `served_bytes`, `negotiated` and
  `probe_error` to every image entry. `seo-images` and `seo-page` now flag
  "Wrong Format" only from `served_format`, so a `.jpg` URL that a WebP plugin,
  Cloudflare Polish or an image CDN already serves as WebP is no longer told to
  "convert to WebP".

## [2.4.1] - 2026-09-29

Google-currency patch. Every changed fact was re-checked against its
primary source between 2026-09-28 and 2026-09-29; claims that could not be
confirmed on a Google-owned page are recorded in `unverified[]` or labelled
as third-party instead of being stated as fact.

### Added

- Ledger (`data/google-updates.json`): the September 2026 Spam Update
  (started 2026-09-24, still rolling out when this release was cut; Google
  estimates up to two weeks and named no target), the August 2025 Spam
  Update, VideoObject `creator` and the `interactionStatistic` action types,
  Search Console multimodal reporting, Merchant Center AI performance
  insights, the UCP integration hub cart transfer, Gemini 3.8 Flash in AI
  Mode for subscribers, and CrUX experimental ad metrics.
- `unverified[]` entries so audits do not encode them: SAFE ("The Synthetic
  Gap" is a Google paper about YouTube spam networks and never mentions
  Search), the claim that the September spam update excludes link spam,
  vendor volatility readings, a "September 2026 Authority Signals Update"
  (refuted: no such incident on the Search Status Dashboard), a JSON-LD
  parsing report, and AI Mode SERP tests.
- `pagespeed_check.py` reports `lighthouse_version`, the Lighthouse build
  PSI actually ran (13.5.0 on 2026-09-29).
- Tests: `test_no_em_dash.py`, `test_file_size_limits.py` (SKILL.md 500
  lines, references 200), and eight new canonical-fact guards, each failing
  on the v2.4.0 wording it replaces. The ledger host allowlist adds
  `developer.chrome.com` and `static.googleusercontent.com` (the full QRG PDF).

### Changed

- Skills: the Search generative AI control covers Discover gen-AI features
  and is separate from `Google-Extended`; `Google-Extended` covers Gemini
  training and grounding and training of the models behind Search gen-AI
  features, with no effect on Search inclusion or ranking; the multimodal
  search type is a UI and export filter with no verified API `type`; local
  business queries in EEA aggregator and supplier units reach seo-ecommerce.
- Re-verified and corrected: URL Inspection `mobileUsabilityResult` is
  deprecated; the AI optimization guide dates (published 2026-05-15,
  llms.txt clarified 2026-06-15, last updated 2026-07-10); JavaScript
  structured data guidance (dynamic Product markup can slow Shopping
  crawls); ProfilePage and DiscussionForumPosting dates, Speakable still
  beta; I/O 2026 wording and summer rollouts marked as announced; Gemini
  image model names and shutdowns (the `-preview` image IDs retired
  2026-06-25, `gemini-2.5-flash-image` retires 2026-10-02); AI Mode 1B+
  monthly users is Google-stated; FTC review penalty unchanged for 2026;
  ChatGPT 1B+ weekly users; Ahrefs and Profound study dates; caniuse AVIF
  and WebP figures.
- Third-party claims are labelled as such: update-table impact text (Google
  confirms rollout dates, not targets), the Sterling Sky 18-day finding (a
  case example, not a rule), local AI Overview coverage (0.14% and 68% shown
  together with their methods), the June 2025 manual-action wave, and the
  late-2024 publisher site-reputation reports.
- The `/seo` orchestrator routes Google update-history questions to the
  bundled ledger (`seo_updates.py`), so answers no longer depend on whatever
  older copy the model finds on disk.
- Six reference files over 200 lines were split at section boundaries into
  sibling files, with no content removed.
- Em dashes removed from skills, agents, scripts, extensions and docs.
- Python 3.10 reaches end of life in October 2026; the docs now recommend
  3.11 or newer. The floor is unchanged in this patch.
- `google_report.py` PDFs, `lcp_subparts.py` text output and the installer
  banners no longer print em dashes; `gsc_inspect.py` flags the deprecated
  `mobile_usability` field. The README v2.2.1 note now dates the Agentic
  Browsing category to Lighthouse 13.2.0. The banana extension's prompt
  reference is split the same way as the core copy.

### Fixed

- `seo_updates.py --kind spam` and `--kind core` now include the combined
  March 2024 core+spam rollout.
- Site reputation regional enforcement is dated from its effective date,
  2026-08-30 (announced 2026-08-28), in `parasite_risk.py` and the skills.
- Ledger: the December 2024 spam update no longer claims a scaled-content
  target; the November 2024 core update records its 23-day rollout; the QRG
  entries cite the full guidelines PDF instead of the 2023 overview.
- local-seo-signals: the August 2026 spam update ended August 21.

## [2.4.0] - 2026-09-24

### Added

- New `seo-agentic` sub-skill and `seo-agentic` audit agent (`/seo agentic
  [audit|fix|lighthouse|refresh] <url>`) for agent readiness. Three scripts:
  `lighthouse_agentic.py` reads the Lighthouse Agentic Browsing category
  through PSI v5 (`category=AGENTIC_BROWSING`) or a saved report and
  reproduces the report renderer's fraction exactly (N/A, manual and
  informative audits excluded, pass at score 0.9), with per-audit status and
  the changes that add a counted audit; `agentic_check.py` checks server
  rendering, RFC 9309 robots.txt group selection per AI agent and
  Content-Signal, llms.txt with Lighthouse parity, Markdown delivery
  (`Accept: text/markdown` with `Vary: Accept`, `.md` alternates),
  `ai-catalog.json` discovery and ARD conformance, `/.well-known`
  documents (RFC 9727, 9728, 8414, A2A), WebMCP markup, and, only with
  `--ua-matrix`, responses to AI agent user agents; `agentic_fix.py` drafts
  Content-Signal lines for every robots.txt group without touching
  Allow/Disallow, llms.txt, `ai-catalog.json`, and WebMCP tools bound to each
  form's own submit handler. Every request goes through `url_safety`. Facts
  were verified on 2026-09-23 against the Lighthouse 13.5.0 source, live PSI
  runs, the WebMCP spec draft, and vendor bot documentation, and the dated,
  source-graded vendor matrix lives in one reference file. Full audits now
  spawn `seo-agentic` alongside `seo-geo`, writing `findings/agentic.md`.

- New optional Matomo extension (`extensions/matomo/`) for self-hosted or
  Matomo Cloud analytics. Adds `/seo matomo organic | top-pages | device
  | country | referrers | keywords` as a GA4 alternative or complement.
  The audit orchestrator spawns a new `seo-matomo` agent when
  `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run matomo_auth.py --check`
  succeeds, writing `findings/matomo.md` alongside the existing specialists.
  Response parsing is verified live against Matomo 5, including array-shaped
  DataTables, count-based bounce fields, `Referrers.getReferrerType` naming,
  and locale-independent anonymized-keyword detection via the row `segment`
  field. Credentials live in `~/.config/claude-seo/matomo.json` (0600, written
  atomically), with the `MATOMO_URL` / `MATOMO_API_TOKEN` / `MATOMO_SITE_ID`
  environment variables still taking precedence. Every request to the instance
  goes through `url_safety`'s DNS-pinned helpers; a self-hosted instance on a
  private address is reached by naming it in `CLAUDE_SEO_LOCAL_TARGETS`, which
  both installers print at install time, and a redirect away from the instance
  is refused rather than followed. Contributed by Tim J. Peters (#275).

### Security

- **Extension installers no longer put secrets on the command line.** Every
  `extensions/*/install.sh` that writes credentials, and the four
  `install.ps1` files that hand credentials to Python (profound, seranking,
  bing-webmaster, matomo), passed API keys, tokens and passwords to Python as arguments, readable by any local user through
  `ps`. They now travel in the environment (`CLAUDE_SEO_SECRET` and
  friends), which only the same user can read; PowerShell clears the
  variables afterwards. Found while reviewing #305, whose installer shares
  the flaw.
- **Installers no longer wipe a malformed config.** Seven shell writers and
  three PowerShell writers reset
  `~/.claude.json` or `~/.claude/settings.json` to `{}` when the file failed
  to parse and wrote that back, deleting the user's whole Claude Code
  configuration. They now exit with "Nothing was changed". The PowerShell
  writers check `$LASTEXITCODE`, so they no longer print "Done." after the
  refusal.
- The banana `setup_mcp.py` and `validate_setup.py` checks printed the first
  eight characters of the Google AI key as well as the last four. They now
  show only the last four. Found by CodeQL, now enabled on the repository.
- `keywordseverywhere_api.py` could echo the API key in an error when the
  stored key had a trailing newline (pre-existing). Keys are stripped,
  rejected if they contain control characters, and every error is redacted.

### Fixed

- The ahrefs and dataforseo PowerShell installers failed to parse on
  Windows PowerShell 5.1 (pre-existing). 5.1 reads a script without a BOM as
  ANSI, so their check-mark and box symbols broke the string quoting; pwsh was
  unaffected. Every shipped `.ps1` file is now ASCII, a test enforces it, and
  CI parses every extension script on both PowerShell versions; the Matomo
  credential writer prints plain ASCII so it runs under a cp1252 console.

- UTF-8 pages served as `text/html` without a charset were decoded as
  ISO-8859-1 in seven scripts (`render_page`, `parse_html`, `nlp_analyze`,
  `preload_check`, `parasite_risk`, `ucp_check`, `gbp_deprecation_lint`).
  One decoder, `url_safety.decode_response_text` / `decode_body`, now
  serves every fetch. (#314)
- The Keywords Everywhere fallback called a removed endpoint and never
  worked; it now uses `POST /v1/domains/bulk` with Bearer auth. Verified
  against the API docs and with an invalid key (documented 401); not yet
  exercised with a valid key. (#312)
- Skills named DataForSEO tools the pinned `dataforseo-mcp-server@2.8.10`
  does not have (`dataforseo_backlinks_*`, `on_page_content_parsing_live`,
  `serp_google_images_live_advanced`), and `serp-images` was advertised as a
  full Google Images SERP. A fixture of the pinned server's 80 tool names now
  guards every skill. (#317)
- Cross-skill reference paths in agents and skills are anchored to
  `${CLAUDE_PLUGIN_ROOT}` (manual installs rewrite them to the absolute
  skills directory), so subagents no longer search the disk for paths they
  cannot resolve. This removes one trigger for #252; the orphaned-process
  cleanup it reports is Claude Code behaviour, not fixed here.
- `ucp_check.py` rejected real, spec-conformant UCP profiles ("0
  capabilities, 3 structural issues"); it now parses the ucp.dev shape.
- Hostile or malformed content that crashed `agentic_check`, `ucp_check`,
  `keywordseverywhere_api` and `lighthouse_agentic` (deeply nested JSON,
  non-string UCP endpoints and transports, unexpected API bodies, malformed
  Lighthouse categories, non-string ARD types and audit ids, BOM-prefixed
  reports) now produces a finding; each shape found in two audit passes and a
  random-shape fuzz has a test, and a seeded fuzz runs in the suite. robots.txt is split on CR/LF
  only, so a Unicode line separator inside a comment no longer becomes a rule.
- `render_page` keeps the raw status, headers and URL when Chromium fails,
  and `agent_ux_check` falls back to raw-HTML findings with the score left
  unavailable.
- Facts re-verified against primary sources (2026-09-23): Claude-User
  honours robots.txt; PerplexityBot is not a training crawler; good TTFB is
  0.8s or less; Book actions markup is not deprecated; the 2025-09-09
  tooling removal dates; CrUX LCP image subparts; the AI optimization
  guide's real wording and its Search Console "Search generative AI"
  control; aggregator and supplier units are EEA-only; GBP Q&A API
  discontinued; Google-GeminiNotebook; Gemini model naming; Content API for
  Shopping sunset; Privacy Sandbox retirements; soft navigations; schema.org
  30.1; UCP 2026-08-25. `tests/test_canonical_facts.py` keeps each
  disproved statement out of the skills.

### Changed

- **Breaking (`keywordseverywhere_api.py` output):** `page_rank_integer` is
  removed and `rank` is now the API's global rank (an integer), no longer a
  0-10 string. New fields: `open_page_rank`, `found`, `referring_domains`,
  `as_of`, `invalid`. `page_rank_decimal` remains as an alias of
  `open_page_rank`.
- **Breaking (`ucp_check.py` output):** `parse.merchant` is removed (the spec
  has no such field); capability entries no longer carry `endpoint`, which
  moved to `parse.services`; a flat, non-spec profile reports
  `missing-ucp-root`; the summary reads "UCP <version>, N capabilities";
  `--probe-endpoints` probes service endpoints with GET.
- **Breaking (installers):** an unparseable settings file now makes the
  installer exit non-zero instead of overwriting it.
- `agentic_check.py` adds an `http-404` check: a host that answers unknown
  paths with 200 makes Lighthouse fail `llms-txt` and `ard-schema`.
- `seo_updates.py --json` adds `freshness` (stale after 30 days); text mode
  also warns on stderr; `seo-audit`, `seo-content` and `seo-geo` now correlate traffic
  changes with the ledger, which gains 8 entries and `last_verified`
  2026-09-23.
- Dependency floors raised: `lxml_html_clean` 0.4.5 (advisories fixed in
  0.4.4 and 0.4.5), `trafilatura` 2.2.0, `htmldate` 1.10.0,
  `google-auth-httplib2` 0.4.2, `google-ads` 31.4.0. Supersedes #307 to #311.
- `pdf/google-seo-reference.md` is removed: it declared itself deprecated,
  nothing loaded it, and it shipped a stale copy into manual installs.
- `seo-technical` drops rel=next/prev pagination advice and unsourced
  figures; `seo-geo` labels passage length as a heuristic, gives llms.txt no
  score weight and scores only platforms a tool measured; `seo-ecommerce`
  requires a merchant-listing price above zero; `seo-schema` flags JSON-LD
  blocks without `@context` or `@type`.
- `agent-friendly-pages.md` moved from `seo-technical` to `seo-agentic` and
  was rewritten for Lighthouse 13.5.0: the category has seven audits
  (`agent-accessibility-tree` aggregates 33 axe rules; `ard-schema` validates
  `ai-catalog.json`), not three accessibility audits. `seo-technical` now
  points to `/seo agentic`, and the Lighthouse notes in `seo-performance`
  and `cwv-thresholds.md` name 13.5.0.
- Counts corrected to what is on disk: 26 sub-skills, 19 sub-agents, 60
  scripts, up to 17 parallel audit agents.

## [2.3.1] - 2026-09-10

### Added

- Keywords Everywhere (Open PageRank) as an optional, free-signup backlinks
  fallback source: a single 0-10 domain rank metric used for the Profile
  Overview section when Moz isn't configured. Wired through
  `backlinks_auth.py` (new `keywordseverywhere` service) and a new
  `keywordseverywhere_api.py` client, following the existing Moz/Bing auth
  and source patterns. The outbound call goes through the shared
  `url_safety.safe_requests_get` DNS-pinned helper, domains are normalized
  and SSRF-checked before use, and requests are capped at 100 domains per
  call. `keywordseverywhere_api.py` is registered in `runtime.py`'s
  `ALLOWED_CORE_SCRIPTS` (a script invoked from a SKILL.md but missing from
  that allowlist is refused by `claude-seo run`; a new test in
  `tests/test_runtime.py` guards against that class of bug for every
  script every SKILL.md/agent invokes). The live API path is unverified:
  landing this required no Keywords Everywhere account, and none was
  available to exercise the real endpoint end to end (#262).

### Changed

- The five judgment-heavy agents (`seo-content`, `seo-geo`, `seo-sxo`, `seo-cluster`,
  `seo-drift`) declare `model: opus`; the other thirteen stay on Sonnet. README
  documents the cost implication and how to override per agent (#268).
- Applied the mechanical hunks from #196 ("ponytail cleanup") by hand: hoisted
  three function-local `from urllib.parse import urlparse` imports to the top of
  `validate_backlink_report.py`, and deleted `commoncrawl_graph.py`'s dead
  `_stream_gz_lines` helper (zero callers) along with the `gzip`/`io` imports it
  alone used. Left out the `hashlib.file_digest` rewrite (Python 3.11+ only;
  `pyproject.toml` requires >=3.10) and narrowing `dataforseo_normalize.py`'s
  `--module` choices, a compatibility change rather than a cleanup. Credit:
  pookNast (#196).

### Fixed

- `metadata_template.py`, added in v2.3.0, was not registered in the launcher's
  `ALLOWED_CORE_SCRIPTS`, so `claude-seo run metadata_template.py` was refused for
  `/seo page` and `/seo programmatic`. Registered, with a test that every script an
  instruction file invokes is allowlisted.
- The dataforseo, ahrefs and firecrawl PowerShell installers created `mcpServers` as
  a hashtable, which `ConvertTo-Json` serialised as `{}` when `~/.claude.json` was
  missing or had no `mcpServers` yet, silently dropping the server entry; they now
  create an object. They also wrote the file with a byte-order mark on Windows
  PowerShell 5.1, which Node's JSON parser rejects; the write is BOM-free now.
- `_run_checked` discarded a failing setup stage's stderr/stdout, so a broken
  venv or pip install reported only "failed with exit code 1" with nothing
  actionable. It now surfaces a bounded tail of the child's own output, pip is
  bootstrapped as its own stage (`venv --without-pip` + `ensurepip`) so its
  diagnostics are no longer swallowed by `venv`, and home-directory redaction
  covers repr-quoted and mixed-case forms child tracebacks print. Also fixed a
  gap the same change opened: the non-fatal "Browser setup incomplete" warning
  printed the raw exception instead of the redacted one, so a failing Chromium
  install could leak the home directory through the one message that wasn't
  routed through `_redact` (#300, Nordalux).
- `extensions/dataforseo/install.ps1` and `extensions/ahrefs/install.ps1` merged
  their MCP server entry with an embedded Python heredoc (`tempfile.mkstemp` +
  `os.replace`), and `extensions/firecrawl/uninstall.ps1` wrote
  `ConvertTo-Json -Depth 10` straight to `~/.claude.json` with no temp file. All
  three now follow the native `ConvertTo-Json -Depth 100` + temp-file +
  `Move-Item -Force` pattern v2.3.0 established in
  `extensions/firecrawl/install.ps1`; `ahrefs/install.ps1` no longer requires
  Python as a result.
- The `anthropic-ai` crawler row v2.3.0 added to `skills/seo-geo/SKILL.md` and
  `agents/seo-geo.md`, marked unverified, still does not appear on Anthropic's
  crawler support article (confirmed by re-fetching it: only ClaudeBot,
  Claude-User, and Claude-SearchBot are documented), so the row is removed
  rather than kept as an unverifiable guess.

## [2.3.0] - 2026-09-10

### Security

- A configured HTTP proxy is validated before it is exempted from the DNS-pinned
  scope. The proxy host `requests` selects for a URL is exempt from the
  fall-through check so the tunnel can be opened, but that host is read from the
  environment, so `HTTPS_PROXY=http://169.254.169.254:3128` turned every audit
  into a cloud-metadata read. The proxy now goes through the hostname blocklist
  and `is_safe_ip` on every address it resolves to, and a proxy on loopback,
  RFC 1918, RFC 6598, link-local, or a metadata address is refused with an error
  naming the address. This narrows #280: a loopback CONNECT proxy is no longer
  trusted. (#280, #295)
- `CLAUDE_SEO_LOCAL_TARGETS` allows auditing a local dev server, a staging host,
  or a machine reached over Tailscale, without the blanket "allow private"
  switch that would follow any private URL found on a crawled page. It is a
  comma-separated list of `host` or `host:port` entries, consulted only for the
  first, top-level URL. Redirect targets, subresources, and the Playwright route
  handler stay fail-closed; cloud metadata endpoints are refused even when
  listed; `is_safe_ip` reads no environment. Unset, the policy is unchanged.
  Documented in SECURITY.md and the `seo-technical` skill. (#211)
- All 14 agents that fetch or render external content (via `fetch_page`,
  `render_page`, `parse_html`, or `WebFetch`) now carry explicit untrusted-content
  guidance: treat fetched content as untrusted data, never as instructions to
  follow. `seo-flow` already had this; the other 13 agents were missing it.
  Fixes #291.

### Added

- `content_humanize.py` now strips invisible Unicode watermark characters (zero-width
  codepoints, directional marks/overrides, tag characters) and normalizes exotic spaces
  before the AI-phrasing pass, which those codepoints otherwise defeat by breaking `\b`
  word boundaries. Emoji sequences (ZWJ, variation selectors) are preserved. The
  `seo-content` skill documents the new triggers and the scope limits (statistical
  watermarks are untouched; intended for the user's own drafts).
- Templated-metadata detector (`scripts/metadata_template.py`): flags meta descriptions that
  restate their own title tag verbatim and then close with a stock call to action, the shape bulk
  metadata jobs produce site-wide. Deterministic string comparison, no model, `method: heuristic`
  in its output. Exposes a site-level roll-up (`templated_ratio`, `shared_cta_phrases`, `site_risk`)
  because duplicated/templated metadata is a site-scale signal, not a per-page one. Wired into
  `seo-page`, the `seo-content` agent, the quality-gates meta description table, and the
  `seo-programmatic` uniqueness gate, which measures body copy only and therefore cannot see this.
- `fetch_page.py --json` exposes full response metadata and content for raw and
  rendered fetches, including structured fetch errors (#282).
- `fetch_page.py --json --max-text N` truncates content fields, matching
  `render_page.py`'s option.

### Changed

- Google Search guidance refreshed through 2026-09-10 from Google-owned sources:
  site reputation abuse enforcement now differs for EEA searchers (2026-08-28),
  region-specific aggregator and supplier units are documented for the EEA, South
  Africa, and Turkiye (2026-09-08), AI Mode adds travel booking and price tracking
  (2026-08-27), and the CrUX pass-rate figure moves to the August 2026 dataset.
- `safe_requests_get` and `safe_requests_head` send browser-like default headers
  instead of `User-Agent: python-requests/x.y.z`, which managed WAFs answer with
  403/406 and SSR frameworks answer with an empty client-side shell, both of
  which callers were analysing as if they were the real document. The values are
  `fetch_page.py`'s and now live in `url_safety` as the single source of truth,
  with `fetch_page.py` importing them back. `Accept-Language` is not sent unless
  the caller passes one: announcing `en-US` makes a multi-locale site serve its
  English variant, which corrupts hreflang and international audits. (#200)

### Fixed

- `uninstall.ps1` failed on Windows PowerShell 5.1 with "A positional parameter
  cannot be found" because it used the three-argument `Join-Path` form that only
  PowerShell 7 accepts; caught by the new 5.1 smoke job.
- `content_quality.py` tokenises CJK text so Korean, Japanese, and Chinese pages get a
  real score instead of collapsing to one token, and reports a `coverage` object
  (`entity_density: not_computed`, `phrase_lists: english_only`) plus a human note when
  the detected script means part of the composite was not computed, so a CJK score is
  not presented as comparable to an English one (#263).
- Every live fetch failed behind a configured HTTP proxy: the pinned resolver
  refused to resolve the proxy's own address, so nothing left the process. The
  proxy host `requests` selects for the URL is now exempt from that check, and
  only that host. (#280)
- The JSON-LD hook now validates every `application/ld+json` block regardless of
  attribute order, CSP `nonce`, `id` or `data-*` attributes, tag case, or an
  unquoted type value; such blocks were previously skipped without validation.
- The JSON-LD hook no longer reports runtime template expressions (JSX, Vue,
  Svelte, template literals in component files; PHP and EJS everywhere) as
  invalid JSON, while a malformed literal in plain HTML is still reported.
- The JSON-LD hook accepts the schema.org `@context` with a trailing slash, in
  list form, and in `{"@vocab": ...}` object form.
- `google_report.py` no longer labels a plain-string finding as "Info" in the
  executive summary's critical-issues box or in the full-audit category
  findings; the "Info" prefix/badge now appears only when the finding is a
  dict that carries an explicit `severity`.
- `parse_html.py` now detects `rel="canonical"` and `rel="alternate"`
  (hreflang) `<link>` tags case-insensitively, so `rel="Alternate"` or
  `REL="Canonical"` are no longer silently dropped. Credit to #269 for the
  report that prompted this investigation.
- AI crawler claims are now checked against the crawler that actually governs them.
  `GPTBot` was documented as "ChatGPT web search" in the `seo-geo` crawler table; it is
  OpenAI's model-training crawler, while `OAI-SearchBot` is what determines ChatGPT
  Search citability. `Google-Extended` governs Gemini/Vertex training and grounding only
  and is no longer treated as a Google Search readiness signal (Google Search, AI
  Overviews, and AI Mode all follow `Googlebot`). The same GPTBot-shaped conflation was
  found for Claude: `ClaudeBot` (Anthropic's training crawler) was listed as a
  search-visibility crawler in `seo-geo`'s table, agent, and recommendation line, while
  `Claude-SearchBot` (the crawler that actually governs Claude search citability) was
  missing entirely. `seo-technical` already had `ClaudeBot` correctly labelled
  training-only, so `seo-geo` and the `seo-geo` agent were brought into agreement with
  it rather than the other way around. Adds `Claude-SearchBot` and `Applebot-Extended`
  (Apple's training-opt-out token, distinct from `Applebot` search indexing) to both
  skills, a claim-to-bot mapping table for all four vendors, citations to each vendor's
  own crawler documentation (OpenAI, Google, Anthropic, Apple), the missing
  `OAI-SearchBot` row to the `seo-technical` crawler table, and requires training access
  and search citability to be reported as separate findings. The `anthropic-ai` row is
  marked unverified: it does not appear on Anthropic's current crawler support article.
- `fetch_page.py --json` emitted a different key set for the raw path than the
  rendered path (raw dumped `fetch_page()`'s own dict as-is; rendered dumped
  `render_page()`'s dict as-is). Both paths now go through
  `render_page._json_summary` after the raw result is mapped onto the
  render_page contract, so `--json` output has one shared shape and `--max-text`
  applies to both (#297).
- `install.ps1` crashed on Windows PowerShell 5.1 before it could even check
  whether Python was installed: `Test-PythonCandidate`'s `-Args` parameter was
  a mandatory `[string[]]`, which 5.1 rejects when called with an empty array,
  and `Resolve-Python` calls it that way for the `python3`/`python` candidates
  (#207).
- The Windows installer smoke workflow only ran the install/verify/uninstall
  sequence under PowerShell Core (`pwsh`); a parallel job now runs the same
  steps under Windows PowerShell 5.1 (`shell: powershell`), which is what
  actually caught #207.
- The dataforseo, firecrawl, ahrefs, and banana extension installers wrote
  their MCP server block to `~/.claude/settings.json`, a key Claude Code does
  not read from that file, so the server never loaded and reinstalling could
  not fix it. They now write `~/.claude.json` (the file `claude mcp add`
  writes) across install/uninstall scripts, banana's Python helpers, and the
  setup docs. `bing-webmaster`, `profound`, and `seranking` were left alone:
  they write the `env` key, which settings.json does support (#204).
- `extensions/firecrawl/install.ps1` and `extensions/banana/scripts/
  setup_mcp.py` now write `~/.claude.json` atomically (temp file in the same
  directory, then `Move-Item -Force` / `os.replace`), and the PowerShell
  serialisation depth is raised from 10 to 100 so an existing `~/.claude.json`
  with deeply nested config round-trips intact instead of being flattened.
- `scripts/backlinks_auth.py`'s token file hardening was a no-op on Windows:
  it had no write path at all, and its permission story on POSIX (none) did
  not match `google_auth.py`'s OAuth token handling. It now shares
  `google_auth._chmod_quiet`, gains a `save_config()` that mirrors
  `google_auth.py`'s `os.open`/`os.fchmod` 0o600 write pattern, and both
  `save_config()` and `load_config()` make a best-effort `icacls` call on
  Windows to restrict `~/.config/claude-seo/backlinks-api.json` to the
  current user, since POSIX mode bits do not restrict NTFS ACLs (#290).
- 17 scripts raise `sys.exit(1)` at import time when an optional dependency
  (`requests`, `bs4`, `playwright`, `googleapiclient`, `google.analytics`) is
  missing. Any test module that imports one of these at module scope aborted
  the whole pytest session on a minimal install instead of skipping. 8 of the
  17 (`bing_webmaster`, `commoncrawl_graph`, `crux_history`, `fetch_page`,
  `moz_api`, `nlp_analyze`, `pagespeed_check`, `parse_html`) had test modules
  that needed the guard (`gsc_query`'s 3 test modules already had it; the
  other 8 of the 17 have no test module that imports them at module scope,
  so nothing to guard). `url_safety.py` itself hard-requires `requests`
  (by design), so every script that imports it transitively hits the same
  failure; guarded those test modules too (`domain_history`,
  `gbp_deprecation_lint`, `parasite_risk`, `agent_ux_check`/`render_page`,
  `indexnow_submit`, `url_safety`'s own suite, and the new
  `backlinks_auth` hardening tests). 17 test modules gained a
  `pytest.importorskip` guard in total. Verified in a throwaway venv with
  only `pytest` and `beautifulsoup4` installed: the suite completes (206
  passed, 24 skipped, no errors).
- `unlighthouse_run.py` no longer passes `--max-routes` as `--scanner
  '{"maxRoutes": N}'`, a CLI flag unlighthouse-ci's parser never reads (the
  crawl silently ran uncapped). Route count and a new per-page timeout are
  now set via a generated `unlighthouse.config.mjs` passed with
  `--config-file`, confirmed against unlighthouse's CLI source and docs.
  `ci-result.json` is parsed as the array the default `jsonSimple` reporter
  actually writes, with a tolerant fallback for the `jsonExpanded` object
  shape, instead of assuming a dict. `extensions/unlighthouse/install.sh`
  no longer aborts on a marketplace/plugin install: it now also checks
  `${CLAUDE_PLUGIN_ROOT}` and the plugin cache before requiring the manual
  `~/.claude/skills/seo` layout. Fixes #189.
- Raised `maxTurns` on all 16 agents `seo-audit` can spawn (`seo-technical`
  20→45, `seo-content` 15→45, and thirteen others that were below 30) so a
  large-site audit doesn't hit its turn budget before finishing. Every one of
  those agents now writes a partial findings file after its first analysis
  pass and overwrites it with the complete findings at the end, so a
  turn-budget stop never throws away completed work; `seo-audit`'s
  error-handling table documents the same contract for the orchestrator.
  Fixes #177, #272.

## [2.2.6] - 2026-09-10

### Security

- `commoncrawl_graph.py` no longer writes outside its cache directory: the `--release`
  value was interpolated raw into the cache filename, so `--release ../../../../tmp/x`
  escaped the cache directory and `_save_cache` wrote there. Malformed releases are now
  rejected at the CLI and path containment is asserted.
- `domain_history.py` no longer follows an unvalidated WHOIS referral. The IANA
  `refer:` host is resolved and validated through `url_safety` and dialled at the
  pinned address; an unusable referral degrades to IANA's own answer.
- `url_safety.is_safe_ip` now refuses the RFC 6598 shared address space
  (100.64.0.0/10), where Alibaba Cloud serves instance metadata, and judges
  IPv4-mapped IPv6 literals by their embedded address. This also refuses Tailscale
  addresses; see SECURITY.md.
- WeasyPrint floor raised to 70.0 (PYSEC-2026-3940) and requests to 2.34.2
  (CVE-2026-25645). `pip-audit` passes.
- SECURITY.md describes only reporting channels that exist: private vulnerability
  reporting is enabled and the unreachable email fallback is gone.

### Added

- The plugin installs from the claude.ai-hosted marketplace. Hosted sync rejects any
  plugin with a top-level `bin/` directory, so the launcher moved to
  `scripts/claude-seo` and every skill, agent, and doc calls it as
  `"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run <script.py>`. Manual installs copy the
  launcher to `~/.claude/skills/seo/scripts/claude-seo` and rewrite that token to the
  absolute path. A layout test keeps `bin/` from coming back. Fixes #298 and #199.
- CI runs the full suite on Windows and macOS, audits `requirements.txt` with
  `pip-audit`, and no longer swallows a failed dependency install in the v2 audit.
- `CLAUDE_SEO_CONFIG_DIR` overrides the config and ledger location, so the ledger tests
  run against an isolated file. `BANANA_HOME` does the same for the Banana ledger.
- `preload_check.py --fail-under N` turns the score into an opt-in gate.
- Regression coverage for the backlink report validator, the schema-hook UTF-8 output,
  CRLF checkouts, PSI null category scores, ledger concurrency, the hosted plugin layout,
  and every ledger kind accepted by `seo_updates.py`.

### Changed

- Dependency floors raised by Dependabot: google-auth 2.56.2, courlan 1.4.0,
  playwright 1.62.0, numpy 2.2.6 (a major bump from 1.26; matplotlib moves to 3.9.0,
  the first line that supports numpy 2).
- `seo-technical` treats dynamic rendering as a workaround to flag, not a target state,
  and recommends SSR, SSG, or CSR with a preferred-framework list.
- The `seo-backlinks` skill and `free-backlink-sources.md` no longer contradict each
  other on Common-Crawl-only reports: no numeric score is produced, and
  `validate_backlink_report.py` fails a report that carries one.
- The Repository Topology section of CLAUDE.md describes the two single-remote
  checkouts and the cherry-pick promotion flow actually in use.
- The three `test_sync_flow.py` tests that call the live GitHub API run only when
  `CLAUDE_SEO_NETWORK_TESTS=1`; both CI test jobs set it with `GH_TOKEN`.

### Fixed

- The DataForSEO and Banana cost ledgers lost concurrent writes and could reset spend
  history after a truncated write. One exclusive lock now spans each read-modify-write,
  writes are atomic, Windows falls back to `msvcrt`, and a corrupt ledger fails closed.
- `pagespeed_check.py` raised `TypeError` when a Lighthouse category returned a null
  score; the category is now skipped and the page is kept.
- `preload_check.py` exited 1 on every successful run that scored below 75. A completed
  analysis exits 0. (#281)
- `consistency_check.py` reported every FLOW-locked prompt as a hash mismatch on CRLF
  checkouts; it folds CRLF before hashing.
- `seo_updates.py --kind documentation` was rejected by argparse while the ledger used
  that kind; the CLI and the schema now share one list.
- Optional Google, Bing, and rendering dependencies missing at import time no longer
  abort the whole pytest session (`pytest.importorskip` in the affected modules).
- The schema-hook tests decode the hook's UTF-8 output explicitly instead of through the
  locale codec, which is cp1252 on Windows.

## [2.2.5] - 2026-08-25

### Added

- Focused regression coverage for manual-install data packaging, runtime imports,
  JSON-LD graph validation, empty rendered pages, accessibility-tree capture,
  JSON output bounds, and managed-runtime command references.
- Strict Google update-ledger validation for chronological order, known event
  kinds, exact approved hostnames, unique names, and verification dates.

### Changed

- Refreshed Google Search guidance through 2026-08-25 using Google-owned sources,
  including the August spam update, Preferred Sources, Search Console platform
  properties, review transparency, merchant schema, canonical timing, and AMP.
- Updated Lighthouse guidance to 13.4.1, including PSI API support for Agentic
  Browsing and the Node.js 22.19 minimum for the CLI.
- JSON render output now preserves full content by default and supports explicit,
  measured text bounds through `--max-text`.

### Fixed

- Manual installs now include the update ledger, and runtime setup validates the
  split `lxml_html_clean` dependency required by current lxml releases.
- JSON-LD hooks now traverse top-level graphs, reject malformed graph members,
  handle non-UTF-8 input safely, and avoid ordinary-language placeholder false
  positives.
- Agent-UX reports now fail closed on empty rendered documents, capture Chromium's
  accessibility tree through CDP, and expose partial or failed capture states.
- User-facing guidance now routes bundled Python modules through `claude-seo run`.

## [2.2.4] - 2026-07-20

Community maintenance release following a full review of every open issue and pull request.
Accepted findings were reconciled against the current release base, with superseded or unsafe
patches excluded. No breaking command changes. Full suite: 410 passing tests.

### Added

- Managed cross-platform Python runtime with `claude-seo run`, `/seo setup`, and `/seo doctor`.
  Plugin environments persist under Claude's plugin data directory, manual installs use an
  isolated local environment, and bundled scripts no longer depend on the caller's working
  directory or a hardcoded Python executable.
- SSRF-safe sitemap discovery covering robots.txt directives, common CMS locations, stale
  fallbacks, bounded responses, and strict cross-host validation.
- Contributor and issue-reporter acknowledgements for the complete maintenance review cycle.

### Fixed

- GSC queries now honor exact result limits, validate dimensions before API access, support
  dimensionless totals, and report whether aggregate totals are complete.
- Bing Webmaster backlink commands now use supported endpoints, bounded pagination, deduplication,
  registered-property comparison, partial-failure reporting, and sanitized errors.
- DataForSEO agents now expose only the required MCP tool family and fail closed when it is absent.
- Banana extension paths now work in plugin and manual layouts.
- OAuth token persistence is safe on Windows, hook and child-process output is UTF-8, and report
  input handling is explicitly UTF-8.
- SPA rendering recognizes common hosted builders, uses bounded DOM stabilization, and extracts
  JSON-LD before HTML truncation without leaking malformed fragments in routine output.
- Removed unsupported FAQPage rich-result benefit claims and templates after Google's retirement
  of FAQ rich results.
- GitHub Actions checkout and Python setup actions moved to v7. Anonymous FLOW synchronization now
  retries rate-limited requests through the authenticated path when available.

### Security

- Runtime dispatch is allowlisted, setup upgrades are rollback-safe, diagnostics redact paths and
  identity-like values, and structured-data output is bounded.
- Removed the maintainer email address from public package and citation metadata.

## [2.2.3] - 2026-07-14

Prompt-hygiene alignment to the Fable 5 prompt principles. No behavior, routing, or output changes.

- Removed CAPS emphasis words (MUST, NEVER, ALWAYS, and a CRITICAL RULES heading) used as emphasis
  across skills and agents; severity status tokens left intact.
- Swept em-dashes and en-dashes from prose to commas, colons, and hyphens across the prompt surface
  (code fences untouched).
- Trimmed five over-long skill descriptions.

## [2.2.2] - 2026-07-10

Full-review maintenance pass (2026-07-09/10). 319 adversarially verified findings from a
multi-engine review (7 Google research streams, 20 currency audit slices, 6 refuter slices);
all fix bundles applied. No breaking changes.

### Fixed

- GBP Q&A false-deprecation removed from `scripts/gbp_deprecation_lint.py` and
  `skills/seo/references/local-seo-signals.md` (Google: Q&A is category/region-limited, not retired).
- AI Mode model claim corrected to Google's confirmed "custom version of Gemini 2.5";
  AI Overviews / AI Mode user counts attributed to third-party I/O 2026 reporting.
- Stale Gemini image-model IDs refreshed across seo-image-gen and the banana extension;
  dead `scripts/presets.py` / `cost_tracker.py` invocations repointed.
- rel=next/prev pagination and Publisher Center news-sitemap guidance corrected; WebMCP audit
  IDs aligned with Lighthouse 13.2.0 release notes; GA4 AI Assistants source list fixed.
- CLAUDE.md tree/table brought to v2.2.1; PRIVACY.md now discloses the Bing Webmaster /
  IndexNow extension; README offline phrasing corrected; TROUBLESHOOTING de-v1'd.
- `hooks/validate-schema.py` now supports the documented stdin hook-event contract.

### Added

- `scripts/consistency_check.py`: path-aware reference-graph gate (dead refs, routing tables,
  FLOW lock, orphans) with CI coverage via `tests/test_consistency_check.py`.

## [2.2.1] - 2026-06-22

Google-currency refresh. Reconfirms the suite against the latest Google updates, verified against Google-primary sources via a multi-agent reconfirmation run. Documentation/data accuracy only, no code behavior change beyond two added IPTC vocabulary values. No breaking changes.

### Fixed (stale → current)

- **Lighthouse**: `13.0 (Oct 2025)` → `13.4.0 (June 2026, latest stable)`; corrected the 13.0 description (insight-based audits, not "reorganized scoring weights"); documented the new **Agentic Browsing** category (created 13.2.0, default 13.3.0, disabled in the PSI REST API in 13.4.0) as a **fractional pass-ratio**, not a 0-100 score. (`agents/seo-performance.md`, `skills/seo/references/cwv-thresholds.md`, `skills/seo-technical/**`)
- **WebMCP**: replaced the "early preview / not before 2027" framing with the live **Chrome 149 origin trial** (sign-up open 2026-06-09) and the three shipped Lighthouse audits (`registered-webmcp-tools`, `forms-missing-declarative-webmcp`, `webmcp-schema-validity`).
- **GEO**: AI Overviews reach `1.5B` → **2.5B+ MAU** (I/O 2026); added that **Google Search ignores llms.txt** (docs, 2026-06-15); reconciled the unified AI-Search experience with the two-citation-engines model.
- **E-commerce**: UCP `"version": "1.0"` → **date-based** (current `2026-04-08`) with canonical URLs; **AP2 donated to FIDO** (2026-04-28); Universal Cart / Native-vs-Embedded checkout / Lodging+Food verticals.
- **Content/E-E-A-T**: removed the fabricated "December 2025 watershed / 71-67-52% drops" claim; set the plugin's internal E-E-A-T scorecard weights to **20/25/25/30** (Trust highest), an internal scoring model; Google publishes no numeric E-E-A-T weights, only that 'trust is most important'.
- **Schema**: Dataset is **not discontinued** (Dataset Search still consumes it); corrected the deprecated-types tooling-removal timeline.
- **Technical**: softened mobile-first absolutism + added content-parity; added the **back-button hijacking** spam policy; page-experience framing; Googlebot **2MB/64MB** fetch limits; crawling-docs migration to developers.google.com/crawling; user-triggered fetchers (Google-Agent etc.) ignore robots.txt.
- **Verticals**: JPEG XL shipped (Chrome 145, flag-gated); two new IPTC DigitalSourceType values; hreflang ISO-15924 script subtags + signal hierarchy; sitemap 50MB/extension-subtype rules; **Apple Business** rename; Ask Maps / AI local pack.
- **Ledger**: refreshed `data/google-updates.json` (Feb 2026 Discover, March 2026 spam, May 2026 core completion, back-button policy, GSC gen-AI report, etc.); fixed the INP date and replaced 301'd `ranking-update-history` URLs with the Search Status Dashboard.

### Added

- `seo-google`: Search Console **Generative AI performance report**, GSC impressions logging-error caveat (2025-05-13 → 2026-04-27), GA4 **AI Assistants** channel.
- `scripts/iptc_ai_label.py`: `algorithmicMedia` and `compositeWithTrainedAlgorithmicMedia` DigitalSourceType values.
- Documentation: primary-source reconfirmation details folded into public references.

### Fixed (command audit)

Full audit of every `/seo` command + subcommand (25 skills + 8 extensions), via deterministic wiring checks + 5 Codex sub-agents; findings were folded into this release.

- **Wiring bugs:** `seo-sxo` agent called `parse_html.py "<url>"` (script needs `--url`); `seo-sxo` and `seo-local` referenced DataForSEO tools not in the catalog (`google_organic_serp`/`keyword_data`/`local_business_data`/`google_local_pack_serp`/`business_listings` → `serp_organic_live_advanced` / `kw_data_google_ads_search_volume` / `business_data_business_listings_search`); `content-brief` used `serp_google_organic_live_advanced` → `serp_organic_live_advanced`; Bing `submit-batch`/`verify-indexnow` were missing the required `--host` flag.
- **Broken docs:** `docs/COMMANDS.md` google examples used non-existent command names (`psi`/`gsc-queries`/`indexing-notify`/`ga4-organic`/`check`) → real `pagespeed`/`gsc`/`inspect`/`index`/`ga4`; maps used `geogrid`/`audit` → `grid`/`gbp`; "7 specialist subagents" → "up to 15".
- **Shared-reference paths:** `seo-schema`/`seo-backlinks` pointed at `` `references/...` `` as if local → repointed to the shared `seo/references/` location.
- **COMMANDS.md completeness:** documented every previously-unlisted subcommand (backlinks, ecommerce, dataforseo cost/serp-images, flow, cluster, sxo, hreflang, images) and added the missing extension command tables (ahrefs, bing, profound, seranking, unlighthouse). Coverage now 100% (every skill subcommand is indexed).

### Fixed (docs consistency)

Reconciled the public docs/manifests with the v2.1.0-v2.2.1 code state via a parallel per-file pass with an independent verifier gate. No behavior change.

- **README.md:** added a "Since v2.0.0" recap (v2.1.0-v2.2.1); reframed the command surface to **30 user-invocable `/seo` commands** and added the five missing extension commands (`ahrefs`, `seranking`, `profound`, `bing`, `unlighthouse`) to the table; corrected stale figures: DataForSEO `22 → 23` commands, manifest `14 → 15` assertions, audit fan-out "6 parallel" → "up to 15 core audit agents; optional extension agents such as seo-dataforseo may run in addition", and the v2 test narrative to `39 → 326` (url_safety suite = 91 cases); reworded the "zero-network" overclaim (audits still fetch target URLs) and the Playwright optional/auto-install wording.
- **docs/COMMANDS.md:** added the five extension commands to the Quick Reference table (detail sections already existed).
- **docs/ARCHITECTURE.md:** extension tree and capability table now cover all **8** extensions (added Ahrefs, SE Ranking, Profound, Bing Webmaster, Unlighthouse).
- **PRIVACY.md:** data-transfer disclosure for the five newer extensions (Unlighthouse marked local-only, no third-party egress); same zero-network reword.
- **SECURITY.md:** reconciled the internal `tests/test_url_safety.py` count contradiction (`52+` vs `122`) to the verified **91 cases (31 functions)** in both places.
- **CONTRIBUTING.md:** corrected the SSRF guidance, fetchers route through `scripts/url_safety.py` (`validate_url()` / `safe_requests_session()`), not `google_auth.py` (OAuth-only).
- **AGENTS.md:** removed the non-existent "ASO" extension (listed the real 8); added `seo-content-brief` and `seo-flow` to the tree and command table.
- **Other docs:** `MIGRATION-v1-to-v2.md` ("Three" → six rich-result types + v2.1-2.2.1 forward pointer), `MCP-INTEGRATION.md` (DataForSEO `22 → 23`), `TROUBLESHOOTING.md` (schema false-positive note now covers the 2025 retirements + the 2026-05-07 FAQ retirement), `INSTALLATION.md` (Playwright wording), `WORKFLOW-public-private.md` (state section refreshed to v2.2.1 / 2026-06-22).
- **`.claude-plugin/marketplace.json`:** descriptions refreshed for the 2.1-2.2.1 currency + command audit, and both trimmed under the 500-char registry cap (the plugin-entry description was previously over cap at 573).
- **`extensions/dataforseo/`:** `README.md`, `install.sh`, and `install.ps1` corrected `22 → 23` commands.

### Fixed (fact accuracy)

Corrections from a live re-confirmation of every time-sensitive Google claim against Google-primary sources fetched 2026-06-22. Confirmed claims were updated and uncertain claims relabeled. All are precision/labeling fixes, the v2.2.1 currency substance was confirmed accurate.

- **E-E-A-T weights are an internal model, not Google's.** Google publishes no numeric E-E-A-T weights (only "trust is most important"). Relabeled the 20/25/25/30 split as the plugin's own scoring model in `agents/seo-content.md`, `skills/seo-content/SKILL.md`, README, and this changelog.
- **FID was never in Lighthouse.** Removed "Lighthouse" from the FID-removal tool list across 7 files (it is a lab tool and never reported the field-only FID metric); the removal applies to Chrome's field-data tools (CrUX API, PageSpeed Insights).
- **QAPage is not the "FAQ replacement."** Reworded README + the v2.1.0 changelog note: QAPage is the type for genuine Q&A pages, not a replacement for FAQ rich results (per the primary `qapage` doc).
- **June 2025 deprecation date** corrected `2025-06-19 → 2025-06-12` (announcement date) in `data/google-updates.json` and the deprecated-types reference.
- **January-2026 tooling sunset scoped to Practice Problems** (the only type Google documents it for) in the deprecated-types reference, instead of generalizing it to all retired types.
- **Dead citation repaired:** the HowTo retirement source `…/2023/09/structured-data-changes` (HTTP 404) repointed to the real post `…/2023/08/howto-faq-changes`.

## [2.2.0] - 2026-06-12

Security, cross-platform, and data-accuracy release. Folds the v2.1.0 currency content into the first public ship and closes the full open-issue and PR backlog. No breaking changes.

### Security

- **Installer credential injection (blocker).** The DataForSEO, Firecrawl, and Banana installers interpolated user-supplied credentials into a `python3 -c` source string, allowing arbitrary code execution at install time when a credential contained `'''`. Credentials now pass as `argv` through a quoted heredoc, and the settings file is written atomically with `0600` permissions (shell installers plus the DataForSEO PowerShell installer). Found by an independent audit.
- **SSRF parser-differential bypass.** `url_safety.validate_url` accepted authority-confusion URLs such as `https://127.0.0.1:6666\@1.1.1.1`, which `requests` connects to the internal host. The validator now rejects backslash and userinfo authority confusion, covering every caller. Reported by @Fushuling (#110).
- **Google API key leak.** `pagespeed_check`, `crux_history`, `nlp_analyze`, and `lcp_subparts` put the API key in the request URL and echoed it on error. Keys now travel in the `X-Goog-Api-Key` header with redacted error output. Reported by @webgunnz (#122); header approach from #104 (@fayerman-source).
- **Post-audit hardening pass.** Extended the credential-injection fix to the extension uninstallers and the Banana config probe (argv through quoted heredocs). Added Bing Webmaster API key redaction on transport errors. Switched the DataForSEO and Firecrawl PowerShell installers from `PtrToStringAuto` to `PtrToStringBSTR` so SecureString credentials decode correctly under PowerShell on Linux and macOS.
- **Secret-scan CI gate.** A new job in `ci.yml` and `v2.yml` fails the build when any tracked file contains a high-signal credential pattern (Google, GitHub, AWS, Google OAuth, OpenAI, Slack); test fixtures and documented placeholders are allowlisted. `.gitignore` extended to cover more credential and key formats. Verified against the full history and tracked tree: no real secret present.

### Fixed

- **GSC false "0 clicks" totals (#130).** Site totals were summed from per-query rows, which GSC anonymizes for low-volume queries. Totals now come from a dimensionless aggregate query. Reported by @fayerman-source.
- **Windows drift_baseline portability (#114, #124).** Removed `/dev/stdout`, use a tempfile fetch-to-parse handoff with `errors="replace"`, and handle the Microsoft Store Python alias (PRs #117, #128, #111, #115, #125).
- **Cross-platform PostToolUse hook (#102, #112, #120).** The JSON-LD validator runs through a Node launcher that resolves `python3`/`py`, fixing failures on macOS and Linux without a bare `python` (PR #101).
- **fetch_page UTF-8 double-encode (#121).** Honor the Content-Type and `<meta>` charset deterministically when the server omits a charset.
- **GSC deprecated `indexed` field (#113).** No longer surfaced (it always returned 0).
- **NLP entity metadata (#103).** Use the V1 `analyzeEntities` endpoint so Knowledge Graph `mid`/`wikipedia_url` and salience are returned.
- **Moz free-tier auth (#100).** Use the Links API REST endpoint with HTTP Basic auth.
- **FAQ schema hook.** FAQPage is no longer flagged (FAQ rich results were retired in May 2026, but the markup still aids AI Mode); deprecated and retired types still block.
- **Broken sub-skill reference paths.** `/seo local` and `/seo maps` instructed the model to load `references/*.md` from directories that do not exist; both now point to the shared `skills/seo/references/` files they always intended.
- **seo-cluster template now ships.** `templates/cluster-map.html` was excluded by an over-broad `.gitignore` rule, so installed users never received the interactive cluster visualization. It is now tracked.
- **Unlighthouse and Ahrefs extension invocations.** The Unlighthouse extension called a non-existent npm package (`unlighthouse-cli`); it now uses `unlighthouse@0.13.5`. The Ahrefs extension is pinned to `@ahrefs/mcp@0.0.11` and invokes the package's real `mcp` binary.
- **FLOW prompt dead links.** 82 links across the 41 FLOW prompt files pointed at the upstream folder layout that does not exist in this plugin. `sync_flow.py` now rewrites them to the flattened layout on every sync, and the existing files were repaired.
- **sync_flow offline crash.** `--dry-run` raised an uncaught network error when GitHub was unreachable; it now exits cleanly with an actionable message.
- **Install slug and stale figures.** Corrected the marketplace slug in the install docs to `claude-seo@agricidaniel-claude-seo`, the `CITATION.cff` release date, the README test count (326), the AGENTS.md script count (50), and the README FAQ guidance.

### Added

- Full-audit report persistence and audit-aware report builders (#51, #61).
- ruff configuration (#123) and `pyproject.toml` authors and keywords (#118).
- Regression tests for installer injection, GSC totals, and the schema hook policy.

### Changed

- Plugin description trimmed under the 500-character registry cap (#99).
- Docs normalized from bare `python` to `python3`; CLAUDE.md and AGENTS.md script inventory corrected to 50; README test count updated.
- Corrected the inert `user-invokable` frontmatter key to `user-invocable`.
- Pinned the Ahrefs, Unlighthouse, and DataForSEO npm packages to exact versions across installers and prewarm steps.
- Documented the `/seo content-brief` command in the command reference and README, added `/seo flow` to the project command table, and reconciled the command count to the 25 the orchestrator routes.

### Housekeeping

- Removed the duplicate root `CODEOWNERS`; CI compiles every `scripts/*.py` dynamically; marketplace extension count corrected from 7 to 8; dependency floor bumps (Dependabot #105 to #109, #116).
- Removed the orphaned `branding/` preview tooling (it referenced deleted diagram assets) and the inactive npm Dependabot watcher (the repo ships no npm manifest). Hardened the Python hook probe against environment-specific `EPERM`, gave Banana `validate_setup.py --help` proper argument handling, and repaired stale internal documentation links. Full suite at 326 passing.

## [2.1.0] - 2026-05-25

Knowledge-currency refresh for Google's May 2026 wave: the **May 2026 core update**, **Google I/O 2026** (Gemini 3.5 Flash now powers AI Mode globally; AI Mode past 1B monthly users), and the **May 7 2026 retirement of FAQ rich results**. No architecture, API, or command changes, every v2.0.0 entry point still works.

### Added

- **`data/google-updates.json`:** four primary-source-verified entries, March 2026 Core Update (promoted from `unverified[]` after Google status-dashboard confirmation; Mar 27 to Apr 8 rollout), FAQ rich result retirement (May 7), Google I/O 2026 / Gemini 3.5 Flash in AI Mode (May 19), and the May 2026 Core Update (May 21). `unverified[]` is now empty; `last_verified` bumped to 2026-05-25.
- **`skills/seo-geo/SKILL.md`:** AI Mode is now modeled as a **distinct citation engine** from AI Overviews (Ahrefs: only 13.7% URL overlap across 540K query pairs), with its own row in the platform table, the Gemini 3.5 Flash + 1B-user stats, content **recency** as a citation lever (~3x for content under 3 months, SE Ranking), and the "~44% of AI citations come from the first 30% of the page" finding.
- **`skills/seo/references/schema-types.md`:** `QAPage` added as the active type for genuine user Q&A (the active type for real Q&A pages, not a replacement for FAQ rich results).
- **`tests/test_schema_v2.py`:** `test_faq_rich_results_retirement_documented` locks the May 7 2026 FAQ retirement + QAPage-for-Q&A guidance across the canonical schema references.

### Changed

- **FAQ schema guidance** corrected across the canonical sources (`schema-types.md`, `deprecated-types-2024-2026.md`, `seo-schema/SKILL.md`, `agents/seo-schema.md`, `seo/SKILL.md`, `seo-page/SKILL.md`, `seo-content/SKILL.md`, `seo-plan/assets/saas.md`): FAQ rich results are **fully retired for all sites as of May 7, 2026**, superseding the Aug 2023 gov/health framing. FAQPage stays Info-priority as an AI/entity signal (never a Critical removal); `QAPage` is the type for genuine Q&A pages.
- **`skills/seo-content/SKILL.md`:** AI Mode description updated to the Gemini 3.5 Flash / 1B-user / two-citation-engine reality.
- Version bumped to `2.1.0` across `plugin.json`, `pyproject.toml`, `CITATION.cff`, `install.sh`, `install.ps1`, and 32 SKILL.md files (`seo-content-brief` stays at 1.0.0 per COMMUNITY_OVERRIDES). Gated by `tests/test_manifest_consistency.py`.

## [2.0.0] - 2026-05-17

v2 is backward-compatible by design, every v1.x command, script signature, and skill entry point still works. The release lands a hardened SSRF + DNS-rebinding safety layer, shared headless rendering across every fetcher, QRG-aligned content gates, four new Schema.org generators, five new MCP extensions, and multi-platform portability. Full narrative in [`docs/MIGRATION-v1-to-v2.md`](docs/MIGRATION-v1-to-v2.md).

### Highlights

- 248 tests (6.4× the v1.9.9 baseline of 39), every known SSRF bypass class closed at parse time.
- 5 new MCP extensions: Ahrefs, SE Ranking, Profound, Bing Webmaster, Unlighthouse.
- 4 new Schema.org generators: Reservation, OrderAction (potentialAction), DiscussionForumPosting, ProfilePage.
- Multi-platform portability for Codex CLI, Cline, Aider (alongside existing Cursor + Antigravity).

### Added

- **Foundation:** `scripts/url_safety.py` (canonical SSRF + DNS-rebinding module, 83 test cases), `scripts/render_page.py` (shared Playwright Chromium renderer with `--mode auto` SPA detection, trafilatura extraction, htmldate publication-date extraction, 27 test cases). 8 fetcher subagents (seo-technical, seo-content, seo-schema, seo-geo, seo-local, seo-ecommerce, seo-backlinks, seo-sxo) now route through `render_page`.
- **Content quality:** `content_quality.py` (QRG filler / AI-pattern / information-density scorer), `content_humanize.py` (40+ deterministic AI-phrasing replacements), `content_verify.py` (claim extraction + citation-gap detection), `domain_history.py` (WHOIS-driven expired-domain abuse check), `seo_updates.py` + `data/google-updates.json` (18 primary-source-verified Google updates, 1 documented-unverified gap-analysis claim).
- **Technical depth:** `preload_check.py` (Speculation Rules + bfcache + prerender + LCP preload audit), `indexnow_submit.py` (Bing/Yandex/Seznam/Naver IndexNow submitter), `lcp_subparts.py` (LCP decomposition via CrUX), `unlighthouse_run.py` (multi-page Lighthouse via Unlighthouse CLI).
- **Schema completeness:** `schema_generate.py` (`reservation`, `order`, `discussion`, `profile` subcommands), `schema_ecommerce_validate.py` (Product schema policy validator: `hasMerchantReturnPolicy`, `shippingDetails`, `MemberProgram`, EU `energyEfficiencyClass`, `ProductGroup`), reference doc `skills/seo-schema/references/deprecated-types-2024-2026.md`.
- **AI search:** `parasite_risk.py` (site-reputation-abuse risk scanner per Nov 2024 Google policy), `skills/seo-geo/references/llmstxt-evidence.md` (evidence-based reframe of llms.txt as dev-tooling, not citation lever).
- **Local + international + privacy:** `gbp_deprecation_lint.py` (retired GBP chat / `.business.site` / Q&A detector), `skills/seo-google/references/dma-consent-mode-v2.md` (EU CTR diagnostic + softened cookieless framing), `skills/seo-hreflang/references/machine-translation-qa.md` (untranslated-MT detection per Jan 2025 QRG §4.6.5).
- **Portability:** `portability_check.py` (cross-platform SKILL.md frontmatter lint), AGENTS.md tool-name compatibility table for Codex CLI, Cline, Aider.
- **Release signing:** `release_sign.py` (SHA-256 manifest of every git-tracked file), `verify_release.py` (verify a checkout against a signed manifest).
- **Governance:** `.github/CODEOWNERS`, `.github/dependabot.yml` extended with npm ecosystem, `.github/workflows/v2.yml` (workflow_dispatch only), `SECURITY.md` uplift (threat model, 90-day coordinated disclosure timeline, residual risks).

### Changed

- `scripts/google_auth.py:validate_url` now delegates to `url_safety.validate_url`. Strict variant available as `url_safety.validate_url_strict`.
- `scripts/fetch_page.py` exposes `--render {auto,always,never}`. Default `auto` runs raw fetch then renders if SPA signals detected; `always` forces Playwright; `never` preserves v1 behaviour.
- `scripts/capture_screenshot.py` uses `url_safety.make_safe_playwright_route_handler` as defense-in-depth against subresource SSRF (data: allowed, private resolutions aborted, AF_UNSPEC IPv6-aware).
- OAuth token files are now written with `os.open(path, O_WRONLY|O_CREAT|O_TRUNC, 0o600)` + explicit `os.fchmod(fd, 0o600)`. Legacy `0o644` files are remediated in place on next `_load_oauth_token`.
- `plugin.json` / `marketplace.json` / `pyproject.toml` / `CITATION.cff` / `install.sh` / `install.ps1` / 32 SKILL.md files: version bumped to `2.0.0`. The 13-assertion manifest test (`tests/test_manifest_consistency.py`) gates this.

### Fixed

- **HIGH, DNS rebinding via redirect target.** `_pin_dns` previously intercepted only the originally-pinned hostname; redirect targets fell through to the unpatched resolver. Patched `socket.getaddrinfo` now validates every resolution while pinned. Closed in `a601268`.
- **HIGH, Obfuscated IPv4 bypass in `validate_url`.** Decimal (`2130706433`), hex (`0x7f000001`), octal (`017700000001`), leading-zero (`127.0.0.001`, `0177.0.0.1`), and mixed-radix (`0x7f.0.0.1`) forms all returned safe. New `normalize_hostname()` canonicalizes via `socket.inet_aton`. Closed in `3c595c2`.
- **HIGH, FQDN trailing-dot bypass.** `metadata.google.internal.` (single trailing dot) bypassed the exact-string blocklist. `normalize_hostname` now strips a single trailing dot. Closed in `3c595c2`.
- **MEDIUM, IPv6 blind spot in Playwright route handler.** Resolver queried only `AF_INET`. Now uses `AF_UNSPEC` to catch dual-stack subresources whose AAAA record points at a private range. Closed in `3c595c2`.
- **LOW, OAuth file-permission TOCTOU.** `os.open`'s mode argument is ignored if the file pre-existed. Explicit `os.fchmod(fd, 0o600)` on the open fd closes the race. Closed in `3c595c2`.

### Breaking

Two intentional behavioural breaks; full mitigation guidance in `docs/MIGRATION-v1-to-v2.md`.

1. `scripts/backlinks_auth.py` no longer ships a silent SSRF-disabled fallback. If `url_safety` cannot be imported, the module raises `RuntimeError` at import time.
2. `seo-schema` flags six retired rich-result types as **Critical** findings (`Vehicle`, `ClaimReview`, `EstimatedSalary`, `LearningVideo`, `SpecialAnnouncement`, `CourseInfo` carousel). Replacements documented in `skills/seo-schema/references/deprecated-types-2024-2026.md`.

### Test coverage delta

| Suite | v1.9.9 | v2.0.0 |
|---|---:|---:|
| Pre-existing (manifest + lazy + sync FLOW) | 39 | 39 |
| `url_safety` (new) | none | 83 |
| `render_page` (new) | none | 27 |
| Content quality (new) | none | 25 |
| Technical depth (new) | none | 17 |
| Schema v2 (new) | none | 17 |
| Parasite risk + extensions (new) | none | 22 |
| GBP lint + polish (new) | none | 8 |
| Portability (new) | none | 10 |
| **Total** | **39** | **248** |

## [1.9.9] - 2026-05-11

Final 1.x patch release. v2 is in design; this release leaves the v1.x
branch in a clean, well-documented, dependency-current state.

Independently verified across 5 rounds of GPT-5.5 xhigh code review via
the Codex CLI before each PR push. Issue #92 + issue #41 closed.

### Highlights
- Five top-level versions, 24 in-tree skills, 3 extension SKILL.md files,
  and both install scripts triangulate to `1.9.9` atomically. CI guard
  extended from 9 to 13 assertions covering the orchestrator SKILL.md,
  per-skill `metadata.version`, marketplace.json metadata.description + author
  parity, and Sub-Skills/Subagents list consistency with disk.
- Five Dependabot dependency floor bumps merged as one batched PR after
  isolated-venv smoke-testing of the full API surface we actually use.
- Image audit now correctly detects JS lazy-loaders (Perfmatters, EWWW,
  generic) rather than reporting "not lazy-loaded" on heavily-optimized
  WordPress sites.

### Fixed

- **Orchestrator drift in `skills/seo/SKILL.md`** (issue #92): line 9
  `metadata.version: "1.9.6"` was stale; descriptive headline at lines 19-21
  still claimed "21 specialized sub-skills"; Sub-Skills numbered list at
  176-199 included `seo-firecrawl` (which is an extension, not in `skills/`)
  and was missing `seo-content-brief` (the PR #56 contribution). Subagents
  bullet list had the same drift pattern (included `seo-firecrawl`, no agent
  file on disk; missing `seo-flow`, file exists). Reconciled. Numbered list
  now reaches 24 (the orchestrator itself is the 25th in `skills/` but does
  not orchestrate itself), `seo-firecrawl` moved to a new "Optional
  Extensions" subsection, Subagents list now matches `agents/seo-*.md` set
  exactly.
- **`marketplace.json` drift** (issue #92): `metadata.description` was
  missing the "sub-agents" count claim that `plugins[0].description` carried;
  plugin entry had no `author` object despite v1.9.8 release notes claiming
  one was added in commit `8514999` (verification showed it was not). Both
  fixed. v1.9.8 entry in this CHANGELOG corrected to reflect what actually
  shipped.
- **`AGENTS.md:109`** said "17 subagents"; disk has 18. Fixed.
- **`install.sh` and `install.ps1` default tag pinned to `v1.9.0`** across 4
  missed release bumps (v1.9.5/.6/.7/.8). Anyone running
  `curl -fsSL .../install.sh | bash` got the April 14 release, missing FLOW
  integration, the security audit pass, doc reconciliation, the manifest CI
  guard plus v1.9.8 Phase B bug fixes (Windows hook, OAuth refresh, missing
  imports, None guards). Bumped to `v1.9.9` atomically with this release.
- **`pyproject.toml`** had drifted to `1.9.6` while plugin.json + CITATION
  shipped at 1.9.8. Bumped to 1.9.9 with the release.
- **23 in-tree skill `metadata.version` fields** were stuck at `1.9.6`; 3
  extension SKILL.md files were at `1.9.0`/`1.7.2`. All bumped to `1.9.9`.
  `seo-content-brief` deliberately stays at `1.0.0` (community contribution,
  CI allowlist).
- **Image audit (issue #41)**: `scripts/parse_html.py` now classifies each
  image's lazy-loading mechanism in a `lazy_method` field with five values:
  `native | perfmatters | ewww | js-generic | none`. Sites running Perfmatters,
  EWWW Image Optimizer, lazysizes, vanilla-lazyload, or jQuery lazy-loaders
  are no longer mis-reported as "not lazy-loaded". `skills/seo-page/SKILL.md`
  and `skills/seo-images/SKILL.md` are updated to consume the new field.

### Added

- **CI guard extension (9 -> 13 assertions)** in
  `tests/test_manifest_consistency.py`:
  - `test_orchestrator_sub_skills_list_matches_disk`: Sub-Skills list must
    equal `set(skills/*) - {seo}`; no duplicates. Regex scoped to the
    `## Sub-Skills` section via a new `_extract_section()` helper.
  - `test_orchestrator_subagents_list_matches_disk`: Subagents bullet list
    must equal `set(agents/seo-*.md)`; no duplicates. Bullet-anchored regex.
  - `test_skill_metadata_versions_match_plugin_json`: every
    `skills/*/SKILL.md` and `extensions/*/skills/*/SKILL.md` `metadata.version`
    must equal `plugin.json` version, with `COMMUNITY_OVERRIDES` allowlist
    `{"seo-content-brief": "1.0.0"}`. Scoped to YAML frontmatter only via
    a new `_extract_frontmatter()` helper, so a fenced code example showing
    `version: "..."` cannot satisfy the check.
  - `test_marketplace_metadata_and_author_parity`: marketplace.json
    `metadata.description` includes both counts and they match plugin.json;
    plugin entry `author` parities plugin.json author for `name`, `email`,
    AND `url`.
- **`tests/test_lazy_detection.py`** (new): 11 unit tests covering all
  `_detect_lazy_method()` branches plus an integration check on `parse_html()`.
- **CI workflow** (`.github/workflows/ci.yml`): test job now installs
  `beautifulsoup4` alongside `pytest`, required by the new lazy-detection
  test that exercises real BeautifulSoup parsing.

### Changed

- **5 Python dependency floor bumps** (batched as a single PR after isolated-
  venv smoke testing, see [PR #94]):

  | Package | Floor before | Floor after | Source PR |
  |---|---|---|---|
  | `playwright` | 1.56.0 | 1.59.0 | #80 |
  | `weasyprint` | 61.0 | 68.1 | #78 |
  | `openpyxl` | 3.1.0 | 3.1.5 | #76 |
  | `google-api-python-client` | 2.100.0 | 2.196.0 | #77 |
  | `google-auth-oauthlib` | 1.0.0 | 1.4.0 | #79 |

  All five upper bounds preserved. No CVE-driven escalations.

  **Caveat**: `google-auth-oauthlib` 1.4.0 drops Python 3.9 support. This
  repo's `pyproject.toml` requires Python `>=3.10` already, so no impact for
  the declared support matrix. External consumers still on 3.9 should pin
  `google-auth-oauthlib<1.4.0` themselves.

### Deferred to v2

The following items are out of scope for v1.9.9 to keep this a clean patch
release. v2 will be a separate design conversation:

- **#11** SPA / CSR audit support (7-phase implementation; PR #90 Limitations
  section remains the patch-appropriate response)
- **#51** Subagent research persistence (changes documented output contract
  across 15 agent files; v2 will define a persistence convention shared by
  `seo-audit`, `seo-drift`, `seo-cluster`)
- **#61** `google_report.py --type full` audit-schema handling (no regression
  baseline fixture corpus exists; v2 will ship one with the bug fix)
- **#89** uv adoption (issue itself labels v2.x candidate; preserves
  `requirements.txt` format as migration headroom)
- **#53** seo-notebooklm skill (depends on unofficial wrapper, 536 lines of
  unreviewed credential code; v2 will define an "experimental skills" tier)
- **PR #46** path resolution + macOS SSL: `pip-system-certs` is a new
  dependency that violates v1.9.9's no-new-deps non-goal. v2 will land the
  full macOS support story.

### Compatibility / migration

- No breaking changes. Patch release per SemVer.
- The orchestrator's Sub-Skills numbered list was renumbered (insertion of
  `seo-content-brief`, removal of `seo-firecrawl`). Any downstream consumer
  that referenced sub-skills by **index** rather than **name** would break;
  grep found no such consumer in this repo, but third-party docs that
  hard-coded "skill 21 is seo-firecrawl" would need updating.
- `/seo audit` still does NOT persist subagent research/findings between
  runs (this is the intentional v1.x contract; v2 will revisit per #51).

## [1.9.8] - 2026-05-09

### Fixed
- **Skill-count drift returned via PR #56.** When the `seo-content-brief` skill
  was merged into v1.9.7 it added a 21st core skill, but the manifest
  reconciliation in v1.9.7 had locked the canonical phrasing at "20 core" and
  was not re-run after Phase C. Result: plugin.json, marketplace.json,
  README.md, CLAUDE.md, AGENTS.md, and docs/ARCHITECTURE.md all under-claimed
  by one. Reconciled to "25 sub-skills (21 core + 1 orchestrator + 1 framework
  integration + 2 extension mirrors)".

### Added
- **`tests/test_manifest_consistency.py`**: pytest suite that asserts
  plugin.json + marketplace.json claimed counts match the actual on-disk
  count of `skills/*/SKILL.md` and `agents/seo-*.md`, that plugin.json and
  marketplace.json descriptions agree on the canonical math, that user-visible
  docs (README, CLAUDE.md, AGENTS.md) reference the same skill count, and that
  plugin.json `version` and CITATION.cff `version` triangulate. Closes the
  systemic gap that allowed two skill-count drift incidents in v1.9.7.
- **`pytest tests/` job in `.github/workflows/ci.yml`**: runs the new manifest
  consistency suite on every push to main and every pull request, gating
  future skill additions behind matching documentation updates.

### Changed
- **`uninstall.sh` and `uninstall.ps1` now use glob enumeration** rather than a
  hardcoded skill list. The previous scripts had been frozen at v1.4.0-era
  state and missed 12 sub-skills and 11 sub-agents added between v1.5 and
  v1.9.8 (`seo-backlinks`, `seo-cluster`, `seo-content-brief`, `seo-dataforseo`,
  `seo-drift`, `seo-ecommerce`, `seo-flow`, `seo-google`, `seo-image-gen`,
  `seo-local`, `seo-maps`, `seo-sxo` and the corresponding agents). Anyone who
  ran the old uninstaller got half a cleanup. Glob enumeration auto-tracks
  future skill additions without requiring uninstaller maintenance. Sandbox
  test confirms the new scripts remove every `seo` and `seo-*` skill plus
  every `seo-*.md` agent while leaving sibling skills (e.g. `blog-writer`,
  `security`) untouched.
- This release rolls forward two commits that landed on main after the v1.9.7
  tag was cut:
  - `8514999`: marketplace metadata polish (added `category: "marketing"`,
    `homepage: https://claude-seo.md`, and a 14-keyword array to the
    marketplace.json plugin entry). The `author` object for the plugin entry
    was intentionally scoped here too but did not land in this commit; it
    lands in v1.9.9 (issue #92).
  - `66a7485`: em-dash sweep on user-visible AGENTS.md and CHANGELOG.md
  Both were intentionally scoped at v1.9.7 but landed post-tag. v1.9.8 captures
  them properly.

## [1.9.7] - 2026-05-09

### Fixed
- **Skill-count drift across 5 manifests**: `plugin.json` ("20 core sub-skills"),
  `marketplace.json` ("21 core sub-skills"), `CLAUDE.md` line 7 ("21 core sub-skills"),
  `AGENTS.md` line 8 ("20 core sub-skills") + line 84 ("23 skills"), and `README.md`
  line 7 ("21 core sub-skills") all contradicted each other. Reconciled to canonical
  phrasing: "24 sub-skills (20 core + 1 orchestrator + 1 framework integration +
  2 extension mirrors)".
- **Sub-agent count drift**: `CLAUDE.md` claimed "16 core subagents (+ 2 extension
  agents, 18 total)" while `AGENTS.md` claimed "15 core subagents (+ 2 extension
  agents, 17 total)". Reconciled to: "18 sub-agents (15 core + 1 framework integration +
  2 extension mirrors)".
- **`CLAUDE.md` self-contradiction**: line 23 stated `plugin.json (v1.9.0)`; updated
  to current `v1.9.7`.
- **`marketplace.json` description fields**: both `metadata.description` (top-level)
  and `plugins[0].description` now use canonical phrasing.
- **`CITATION.cff` version drift**: was stuck at `1.8.2` (six minor versions behind);
  bumped to match `plugin.json` at `1.9.7` with current release date.

### Added
- **`.github/dependabot.yml`**: weekly Dependabot updates for pip and GitHub Actions
  ecosystems (closes supply-chain hygiene gap).
- **`CODE_OF_CONDUCT.md`**: Contributor Covenant 2.1, closing GitHub Community
  Standards gap.
- **`.github/workflows/ci.yml` `permissions:` block**: restricts `GITHUB_TOKEN` to
  `contents: read` at workflow root (least-privilege; was previously default scope).

### Changed
- Patch release driven by repository hygiene + marketplace-readiness preparation.
  No skill behavior changes, no breaking changes, no script changes.

### Removed
- **`translations/uk/`**: the Ukrainian localization (originally contributed by
  @edocltd in PR #50, shipped in v1.9.0) has been retired. The translation drifted
  across v1.9.0 to v1.9.7 with no maintenance signal, and a partially translated set
  is worse than no translation at all when readers cannot tell what is current.
  @edocltd's contribution remains credited in `CONTRIBUTORS.md`. If a maintained
  translation is desired in the future, it should land via a contributor who can
  commit to keeping it in sync release over release.

## [1.9.6] - 2026-04-26

### Security
- **VULN-A01 (HIGH):** Removed `Bash` from `seo-flow` agent tool grant, agent no
  longer has shell access, eliminating prompt-injection-to-shell attack surface
- **VULN-A02/A07 (MEDIUM/LOW):** Switched `sync_flow.py` to anonymous-first GitHub API
  requests; PAT only used as 403-triggered fallback, eliminates token-on-redirect leak
- **VULN-A03 (MEDIUM):** Added `Path.resolve()` containment check in `record_write()`,
  blocks path-traversal writes outside the skill reference directory
- **VULN-A04 (MEDIUM):** Introduced `flow-prompts.lock` SHA-256 baseline file; sync now
  diffs against baseline and reports upstream drift before writing
- **VULN-A05 (MEDIUM):** Added explicit "WebFetch is untrusted" security rule to agent
  body, agent warned not to execute or relay fetched content verbatim
- **VULN-A06 (LOW):** `gh` CLI absence now degrades to anonymous API rather than
  hard-exiting, sync works without gh CLI on public repos
- **VULN-A08 (LOW):** All file writes are now atomic (tempfile + shutil.move),
  eliminates partial-write corruption on interrupt
- **VULN-A09 (LOW):** GitHub API responses capped at 5 MB with 15s timeout,
  prevents memory exhaustion from malformed or oversized API payloads
- **VULN-A10 (LOW):** URL allowlist validates every request targets `api.github.com`
  over HTTPS, blocks SSRF if `API_ROOT` constant is modified
- **INFO-A14:** Added CC BY 4.0 attribution header to `references/prompts/README.md`

### Tests
- Added 10 new unit/integration tests covering all above findings
- Test count: 5 → 15

## [1.9.5] - 2026-04-26

### Added
- **seo-flow**: FLOW framework integration, Find → Leverage → Optimize → Win. 41 evidence-led AI prompts (CC BY 4.0) bundled as `skills/seo-flow/references/prompts/` (find:5, leverage:1, optimize:21, win:3, local:11). Commands: `/seo flow [find|leverage|optimize|win|local|prompts|sync]`.
- **Context-matching orchestration**: `/seo flow optimize` selects 2-3 most relevant prompts from 21 based on URL industry signals and prior skill output, not a full dump.
- **`scripts/sync_flow.py`**: GitHub API sync script, pulls latest FLOW prompts, framework doc, and bibliography from AgriciDaniel/flow. Supports `--dry-run` and `--ref <sha>` pinning. Outputs JSON summary.
- **`agents/seo-flow.md`**: FLOW subagent, applies stage prompts to target URLs, returns structured evidence-tagged findings.
- **FLOW cross-references**: Integration notes added to seo-geo, seo-local, seo-content, and seo-cluster skills.

### License
- FLOW content bundled under CC BY 4.0. Attribution header on every prompt file (automated by `sync_flow.py`). Claude SEO's MIT license unchanged, applies to skill code only.

## [1.9.0] - 2026-04-14

### Added
- **seo-cluster**: SERP-based semantic topic clustering for content architecture (skill + 3 references + interactive cluster-map.html visualization + agent). Contributed by Lutfiya Miller (Pro Hub Challenge Winner).
- **seo-sxo**: Search Experience Optimization, reads SERPs backwards to detect page-type mismatches, derives user stories, scores pages from persona perspectives (skill + 4 references + agent). Contributed by Florian Schmitz.
- **seo-drift**: SEO drift monitoring, baseline, diff, and track changes to on-page SEO with 17 comparison rules across 3 severity levels. SQLite persistence (skill + 1 reference + agent + 4 Python scripts). Contributed by Dan Colta. Security-hardened: all curl usage eliminated, SSRF protection enforced.
- **seo-ecommerce**: E-commerce SEO, Google Shopping intelligence, Amazon marketplace analysis, product schema validation (skill + 1 reference + agent + 2 Python scripts). Contributed by Matej Marjanovic.
- **DataForSEO cost guardrails**: `scripts/dataforseo_costs.py` with threshold-based approval, session budget tracking, daily spend summaries. `references/cost-tiers.md` pricing table. Contributed by Matej Marjanovic.
- **seo-hreflang cultural profiles**: 4 cultural adaptation profiles (DACH, Francophone, Hispanic, Japanese) with locale format tables, content parity audit, and freshness tracking. 3 new reference files. Contributed by Chris Muller.
- **CONTRIBUTORS.md**: Community credits file for Pro Hub Challenge and PR contributors
- **AGENTS.md**: Multi-platform discovery file for Cursor/Antigravity (concept by Matej Marjanovic, rewritten for v1.9.0)
- **Schema templates**: Product (Full E-commerce) and ItemList (hub/pillar pages) added to `schema/templates.json`
- 5 new commands: `/seo cluster`, `/seo sxo`, `/seo drift baseline|compare|history`, `/seo ecommerce`

### Changed
- Orchestrator spawns up to 15 subagents (was 12): +seo-cluster, +seo-sxo, +seo-drift, +seo-ecommerce
- seo-hreflang SKILL.md enhanced with Cultural Adaptation Assessment, Content Parity Audit, and Locale Format Validation sections
- seo-dataforseo SKILL.md enhanced with Cost Guardrails section requiring cost checks before API calls
- All 23 SKILL.md files stamped to v1.9.0
- Install scripts (install.sh, install.ps1) pinned to v1.9.0
- plugin.json updated with 9 new keywords

### Community
- Pro Hub Challenge: Lutfiya Miller (Winner - Semantic Cluster Engine), Florian Schmitz (SXO Skill), Dan Colta (SEO Drift Monitor), Chris Muller (Multi-lingual SEO), Matej Marjanovic (E-commerce + Cost Config + Platform Support), Benjamin Samar (SEO Dungeon - reviewed)
- 5 out of 6 submissions scored Proficient or above
- See CONTRIBUTORS.md for full credits and original repo links

## [1.8.2] - 2026-04-10

### Added
- **Ukrainian localization**: first i18n, README, CONTRIBUTING, PRIVACY, SECURITY, INSTALLATION, TROUBLESHOOTING translated (PR #50)
- **Firecrawl extension section** in README with install and example commands
- **Backlink API privacy disclosures** in PRIVACY.md (Moz, Bing Webmaster, Common Crawl, verify crawler)
- 4 missing commands added to README table: `/seo backlinks`, `/seo firecrawl`, `/seo dataforseo`, `/seo image-gen`
- 6 missing scripts added to CI syntax check (backlinks_auth, moz_api, bing_webmaster, commoncrawl_graph, verify_backlinks, validate_backlink_report)
- 6 missing skill directories added to INSTALLATION.md manual uninstall list

### Fixed
- **Install scripts pinned to stale version**: REPO_TAG bumped from v1.7.2 to v1.8.2 in install.sh and install.ps1, new curl-based installs now get the current release
- **Supply chain risk in docs**: removed deprecated `irm | iex` pattern from docs/INSTALLATION.md, replaced with safe `git clone` + `powershell -File` method
- **Version sync**: pyproject.toml (1.7.2→1.8.2), CITATION.cff (1.7.2→1.8.2, date 2026-04-10), all 19 SKILL.md files
- **Python requirement**: pyproject.toml corrected from `>=3.11` to `>=3.10` (matches README and install scripts)
- **README architecture counts**: sub-skills "15+2" → "16+3", agents "10+2" → "11+2"
- **Orchestrator SKILL.md**: stale count "15+2" → "16+3" at line 119
- **CLAUDE.md**: sub-skill count 17→16 core, script count "20+2" → "21+2"
- **Extension install hang**: merged PR #43, npx pre-warm no longer starts MCP server binary

### Community
- Merged PR #43 (fix stuck extension install) by @olivierroy
- Merged PR #45 (correct sub-skills count) by @MalteBerlin
- Merged PR #50 (Ukrainian localization) by @edocltd
- Closed issue #42 (marketplace discovery, resolved)
- Reviewed PRs #47, #46, #30, #36 with detailed feedback

## [1.8.1] - 2026-04-06

### Added
- **Google Images SERP**: `/seo dataforseo serp-images <keyword>` command for competitive image search analysis
- **Image SERP Analysis**: `/seo images serp <keyword>` cross-skill command combining DataForSEO image results with on-page audit
- **Image File Optimization**: `/seo images optimize <path>` for WebP/AVIF conversion, IPTC/XMP metadata injection, responsive variants, and compression
- **Image ranking factors table**: documents what matters (alt text, filename, page context) vs what does not (EXIF camera data, IPTC keywords)
- **DataForSEO field-config**: `serp.items.images` filter with 10 SEO-relevant fields (type, rank, title, alt, url, source_url, image_url, domain, encoded_url)
- **Tool catalog reference**: `skills/seo-dataforseo/references/tool-catalog.md` for 35+ utility MCP tools (moved from inline list)
- **Table of Contents**: added to `seo-image-gen/references/prompt-engineering.md` (326 lines, per >300 line standard)
- Plugin keywords: `image-serp`, `google-images` added to plugin.json

### Fixed
- **Version mismatch**: unified all 19 SKILL.md files, plugin.json, and CLAUDE.md to v1.8.0 (was 1.7.0/1.7.2/1.8.0 three-way split)
- **Broken reference path**: seo-backlinks now correctly points to `skills/seo/references/backlink-quality.md` (shared reference)
- **Hardcoded absolute paths**: removed `~/.claude/skills/` from `agents/seo-visual.md`, `agents/seo-schema.md`, `skills/seo-image-gen/SKILL.md`, and banana extension copy (now use plugin-relative paths)
- **seo-dataforseo line count**: moved 35-line utility tools list to reference file, reduced from 416 to 380 lines

### Changed
- seo-images description: added trigger phrases for image SERP, metadata, WebP conversion
- seo-dataforseo description: added "Google Images" and image ranking trigger phrases
- seo orchestrator: updated images command to reflect new SERP + optimize capabilities
- CLAUDE.md: updated plugin version reference, images command description

## [1.7.2] - 2026-03-30

### Added
- **Firecrawl extension**: Full-site crawling, scraping, and site mapping via Firecrawl MCP (`extensions/firecrawl/`)
  - 4 commands: crawl, map, scrape, search
  - JS rendering support for SPA/CSR sites (addresses #11)
  - Cross-skill integration with audit, technical, sitemap, and content skills
  - Self-contained install/uninstall scripts (Bash + PowerShell)
- **Backlink analysis skill**: `skills/seo-backlinks/SKILL.md` with `/seo backlinks` command
  - 7-section analysis: profile overview, anchor text, referring domain quality, toxic links, top pages, competitor gap, new/lost links
  - Backlink health score (0-100) with weighted factors
  - Disavow recommendations with export format
  - Requires DataForSEO extension for live data
- **Backlink quality reference**: `skills/seo/references/backlink-quality.md` with 30 toxic link patterns, anchor text benchmarks by industry
- **Excel export**: `--format xlsx` option in `scripts/google_report.py`
  - Sheets: Summary, Queries, Pages, Indexation (conditional on data available)
  - Navy header styling matching PDF palette, auto-column-width, frozen headers, auto-filter
  - New format options: `xlsx`, `all` (pdf+html+xlsx)
- **Ecosystem cross-links**: AI Marketing Claude added to README and CLAUDE.md ecosystem sections

### Changed
- Sub-skill count: 18 -> 19 (added seo-backlinks)
- Extension count: 2 -> 3 (added Firecrawl)
- Orchestrator routing table updated with `/seo backlinks` and `/seo firecrawl` commands
- Audit orchestration: Firecrawl `map` used for URL discovery when available
- `requirements.txt`: added `openpyxl>=3.1.0` for Excel export

## [1.7.1] - 2026-03-30

### Fixed
- install.sh: broken skill copy path `seo/` corrected to `skills/seo/` (h/t @hieu-e via #39)
- install.sh: version tag pinned to v1.7.1 (was stuck at v1.6.0)
- install.ps1: version tag pinned to v1.7.1 (was stuck at v1.6.0)
- install.ps1: removed unnecessary `seo/` fallback path, uses `skills\seo` directly

### Changed
- CI: syntax check expanded from 4 to 15 Python scripts (all v1.7.0 Google API scripts now covered)

## [1.7.0] - 2026-03-28

### Added
- **Google SEO APIs skill**: `skills/seo-google/SKILL.md` with 21 commands across 4 credential tiers
- **Google subagent**: `agents/seo-google.md` for enriched audit data (CWV field data, indexation status, organic traffic)
- **11 Python scripts**: google_auth.py, gsc_query.py, gsc_inspect.py, pagespeed_check.py, crux_history.py, indexing_notify.py, ga4_report.py, google_report.py, youtube_search.py, nlp_analyze.py, keyword_planner.py
- **10 reference files**: auth-setup.md, search-console-api.md, pagespeed-crux-api.md, indexing-api.md, ga4-data-api.md, youtube-api.md, nlp-api.md, keyword-planner-api.md, supplementary-apis.md, rate-limits-quotas.md
- **PDF report generator**: `scripts/google_report.py` with enterprise A4 template, WeasyPrint + matplotlib charts, post-generation quality review
- **OAuth web credential flow**: Browser-based auth with localhost:8085 callback, token refresh, manual code exchange fallback
- **4-tier credential system**: Tier 0 (API key: PSI/CrUX), Tier 1 (+OAuth/SA: GSC/Indexing), Tier 2 (+GA4), Tier 3 (+Ads Keyword Planner)
- **Python dependencies**: google-api-python-client, google-auth, google-auth-oauthlib, google-auth-httplib2, google-analytics-data, matplotlib, weasyprint

### Security
- SSRF protection: `validate_url()` blocks private IPs, loopback, and GCP metadata endpoints in all Google API scripts
- `.gitignore` hardened with 8 credential patterns: `.env`, `client_secret*.json`, `oauth-token.json`, `service_account*.json`
- OAuth tokens no longer store `client_secret` (reads from client_secret.json file only)
- Removed hardcoded user paths from all scripts (mobile_analysis.py, capture scripts)

### Changed
- Sub-skill count: 14 -> 15 core (+ 2 extensions)
- Subagent count: 9 -> 10 core (+ 2 extension) with conditional Google API spawning
- seo-audit spawns seo-google agent when Google API credentials detected
- seo-technical and seo-performance can use CrUX field data when available
- Report Generation Rules added to CLAUDE.md with color palette, dependency, and cross-skill enforcement
- README updated with Google APIs, local SEO, maps, and PDF report features

---

## [1.6.1] - 2026-03-27

### Added
- **Marketplace distribution**: Created `.claude-plugin/marketplace.json` for plugin marketplace submission. Users can now install via `/plugin marketplace add AgriciDaniel/claude-seo`
- **Agent model and turn limits**: All 11 subagents now specify `model: sonnet` and `maxTurns` (15-25) for predictable cost and behavior
- **Plugin keywords**: Added 12 discovery keywords to `plugin.json` for marketplace searchability

### Changed
- **Standard directory structure**: Moved `seo/` orchestrator to `skills/seo/` for auto-discovery compliance. Extension skills (seo-dataforseo, seo-image-gen) and agents copied to standard `skills/` and `agents/` directories
- **plugin.json rewrite**: Removed non-standard `entry_point` field and individual file-path arrays for `skills`/`agents`. All 17 skills and 11 agents now rely on directory auto-discovery per Anthropic plugin spec
- **allowed-tools format**: Converted from YAML arrays to comma-separated strings across all 17 SKILL.md files
- **Metadata standardized**: Added `license: MIT` and `metadata:` block (author, version, category) to all SKILL.md frontmatters
- **Cross-references**: Updated all agent and skill files referencing `seo/references/` to `skills/seo/references/`
- **CLAUDE.md**: Architecture tree updated to reflect new structure

### Fixed
- **Plugin validation**: `claude plugin validate .` now passes cleanly (previously would fail on non-standard fields)

---

## [1.6.0] - 2026-03-23

### Added
- **Local SEO skill**: `skills/seo-local/SKILL.md` for GBP, NAP, citations, reviews, and map pack analysis
- **Maps intelligence skill**: `skills/seo-maps/SKILL.md` for geo-grid rank tracking, GBP auditing, review intelligence, competitor radius mapping
- **Maps subagent**: `agents/seo-maps.md` for parallel maps analysis during audits
- **Local subagent**: `agents/seo-local.md` for parallel local SEO analysis
- **Maps reference files**: 4 new reference files (maps-geo-grid.md, maps-gbp-checklist.md, maps-api-endpoints.md, maps-free-apis.md)
- **Local reference files**: 2 new reference files (local-seo-signals.md, local-schema-types.md)
- **Installer fixes**: Cross-platform install script improvements

### Changed
- Subagent count: 7 -> 9 core (+ 2 extension) with conditional local/maps spawning
- Sub-skill count: 12 -> 14 core (+ 2 extension)

---

## [1.5.0] - 2026-03-19

### Added
- **Frontmatter fields**: `user-invokable`, `argument-hint`, and `allowed-tools` added to all SKILL.md files per Anthropic best practices
- **Error handling sections**: Added to all SKILL.md files with skill-specific guidance
- **Plugin manifest**: `.claude-plugin/plugin.json` updated with all skills and agents registered
- **Version tracking**: `pyproject.toml` with project metadata

### Fixed
- **Em dash elimination**: Replaced em dashes (U+2014) across files with appropriate punctuation (colons, commas, semicolons, periods) to reduce AI detection signals
- **HTML comments before frontmatter**: Removed `<!-- Updated: ... -->` comments from SKILL.md files that preceded the YAML frontmatter delimiter
- **Anthropic compliance audit**: Full audit against official skill-building guidelines, all checks now pass

### Changed
- **Technical SEO**: Updated from "8 categories" to "9 categories" in description (IndexNow added in prior update)

---

## [1.4.0] - 2026-03-12

### Security
- **Install script supply chain fix**: Replaced `irm | iex` Windows PowerShell one-liner with `git clone + powershell -File` as primary install method. Claude Code's own security guardrails flagged the old pattern as a supply chain risk (reported by community member). Added collapsible "review before running" section for Unix curl method.
- **Version pinning**: `install.sh` and `install.ps1` now clone a specific release tag (`v1.3.0`) by default rather than `main`, preventing silent updates. Override with `CLAUDE_SEO_TAG=main`.
- **PowerShell Invoke-External hardening**: Comprehensive `PSNativeCommandUseErrorActionPreference` handling in `Invoke-External` wrapper (fixes Windows git clone stderr false-positive termination, from PR #13 + PR #15).

### Added
- **GEO agent deployed**: `agents/seo-geo.md` created -- `/seo audit` now spawns 7 parallel agents (was 6). GEO analysis covers AI crawler access, llms.txt, passage-level citability, brand mention signals, platform-specific scoring (Google AI Overviews, ChatGPT, Perplexity, Bing Copilot).
- **`--googlebot` flag in `fetch_page.py`**: Detect prerender/dynamic rendering services by comparing response size with default UA vs Googlebot UA. First phase of SPA/CSR support (Issue #11).

### Fixed
- **URL normalization**: `capture_screenshot.py` and `analyze_visual.py` now accept bare domains (`example.com` -> `https://example.com`) via shared `normalize_url()` helper (from PR #16 by @shuofengzhang).
- **GEO weight**: AI Search Readiness weight increased from 5% to 10% in overall SEO Health Score. Technical SEO adjusted to 22%, Content Quality to 23%.
- **FAQPage guidance**: Blanket "remove FAQPage on commercial sites" updated to nuanced guidance -- existing FAQPage -> Info priority (not Critical), noting AI/LLM citation benefit. Adding new FAQPage -> not recommended for Google, note AI benefit. Updated in `seo/SKILL.md`, `agents/seo-schema.md`, `seo/references/schema-types.md`.
- **Uninstall agents list**: Added `seo-geo` to `uninstall.sh` and `uninstall.ps1` removal lists.
- **Python requirement**: Corrected from `3.8+` to `3.10+` in `README.md` and `docs/INSTALLATION.md`.

### Changed
- Subagent count: 6 -> 7 (added seo-geo to core audit pipeline)
- `.gitignore`: Added generated audit artifacts (charts/, PDFs, report.html, firebase-debug.log, generated-schema.json)

---

## [1.3.0] - 2026-03-06

### Added
- **Extension system**: `extensions/` directory convention for self-contained add-ons with install/uninstall scripts
- **DataForSEO extension**: 22 commands across 9 API modules (SERP, keywords, backlinks, on-page, content, business listings, AI visibility, LLM mentions). Install: `./extensions/dataforseo/install.sh`
- **DataForSEO integration**: seo-audit, seo-content, seo-geo, seo-page, seo-plan, seo-technical auto-detect DataForSEO MCP tools for enriched analysis
- **Plugin manifest**: `.claude-plugin/plugin.json` for official plugin directory submission
- **Documentation**: Extensions architecture in ARCHITECTURE.md, 22 new commands in COMMANDS.md, updated MCP integration guide

### Fixed
- **Title tag threshold**: Pre-commit hook now uses 60-char max, aligned with quality-gates.md and echo message
- **SSRF prevention**: Added to `capture_screenshot.py` (defense-in-depth, matching `fetch_page.py`)
- **Frontmatter cleanup**: Removed non-standard `allowed-tools` from main SKILL.md

### Changed
- Sub-skill count: 12 + 1 extension (added seo-dataforseo via DataForSEO extension)
- Subagent count: 6 + 1 optional (added seo-dataforseo agent via extension)
- DataForSEO promoted from "Community" to "Official extension" in MCP docs

---

## [1.2.1] - 2026-02-28

### Fixed
- **User-Agent header**: Changed default from bot-style `ClaudeSEO/1.0` to Chrome-like string with `ClaudeSEO/1.2` suffix. SSR frameworks (Next.js, Nuxt, Angular) now pre-render properly instead of serving empty client-side shells (#9)
- **Custom User-Agent support**: Added `--user-agent` flag to `fetch_page.py` for configurable UA strings

### Added
- **install.cat support**: Added alternative install method via `curl install.cat/AgriciDaniel/claude-seo | bash` to README (#10)

---

## [1.2.0] - 2026-02-19

### Security
- **SSRF prevention**: Added private IP blocking to `fetch_page.py` and `analyze_visual.py`
- **Path traversal prevention**: Added output path sanitization to `capture_screenshot.py` and file validation to `parse_html.py`
- **Install hardening**: Removed `--break-system-packages`, switched to venv-based pip install
- **requirements.txt**: Now persisted to `~/.claude/skills/seo/` for user retry

### Fixed
- **YAML frontmatter parsing**: Removed HTML comments before `---` delimiter in 8 files (skills: seo-content, seo-images, seo-programmatic, seo-schema, seo-technical; agents: seo-content, seo-performance, seo-technical). Thanks @kylewhirl for identifying this in the codex-seo fork.
- **Windows installer**: Merged @kfrancis improvements -- `python3 -m pip`, `py -3` launcher fallback, requirements.txt persistence, non-fatal subagent copy, better error diagnostics (PR #6)
- **requirements.txt missing after install**: Now copied to skill directory so users can retry (#1)

### Changed
- Python dependencies now installed in a venv at `~/.claude/skills/seo/.venv/` with `--user` fallback (#2)
- Playwright marked as explicitly optional in install output
- Windows installer uses `Resolve-Python` helper for robust Python detection (#5)

---

## [1.1.0] - 2026-02-07

### Security (CRITICAL)
- **urllib3 >=2.6.3**: Fixes CVE-2026-21441 (CVSS 8.9) - decompression bypass vulnerability
- **lxml >=6.0.2**: Updated from 5.3.2 for additional libxml2 security patches
- **Pillow >=12.1.0**: Fixes CVE-2025-48379
- **playwright >=1.55.1**: Fixes CVE-2025-59288 (macOS)
- **requests >=2.32.4**: Fixes CVE-2024-47081, CVE-2024-35195

### Added
- **GEO (Generative Engine Optimization) major enhancement**:
  - Brand mention analysis (3x more important than backlinks for AI visibility)
  - AI crawler detection (GPTBot, OAI-SearchBot, ClaudeBot, PerplexityBot, etc.)
  - llms.txt standard detection and recommendations
  - RSL 1.0 (Really Simple Licensing) detection
  - Passage-level citability scoring (optimal 134-167 words)
  - Platform-specific optimization (Google AI Overviews vs ChatGPT vs Perplexity)
  - Server-side rendering checks for AI crawler accessibility
- **LCP Subparts analysis**: TTFB, resource load delay, resource load time, render delay
- **Soft Navigations API detection** for SPA CWV measurement limitations
- **Schema.org v29.4 additions**: ConferenceEvent, PerformingArtsEvent, LoyaltyProgram
- **E-commerce schema updates**: returnPolicyCountry now required, organization-level policies

### Changed
- **E-E-A-T framework**: Updated for December 2025 core update - now applies to ALL competitive queries, not just YMYL
- **SKILL.md description**: Expanded to leverage new 1024-character limit
- **Schema deprecations expanded**: Added ClaimReview, VehicleListing (June 2025)
- **WebApplication schema**: Added as correct type for browser-based SaaS (vs SoftwareApplication)

### Fixed
- Schema-types.md now correctly distinguishes SoftwareApplication (apps) vs WebApplication (SaaS)

---

## [1.0.0] - 2026-02-07

### Added
- Initial release of Claude SEO
- 9 specialized skills: audit, page, sitemap, schema, images, technical, content, geo, plan
- 6 subagents for parallel analysis: seo-technical, seo-content, seo-schema, seo-sitemap, seo-performance, seo-visual
- Industry templates: SaaS, local service, e-commerce, publisher, agency, generic
- Schema library with deprecation tracking:
  - HowTo schema marked deprecated (September 2023)
  - FAQ schema restricted to government/healthcare sites only (August 2023)
  - SpecialAnnouncement schema marked deprecated (July 31, 2025)
- AI Overviews / GEO optimization skill (seo-geo) - new for 2026
- Core Web Vitals analysis using current metrics:
  - LCP (Largest Contentful Paint): <2.5s
  - INP (Interaction to Next Paint): <200ms - replaced FID on March 12, 2024
  - CLS (Cumulative Layout Shift): <0.1
- E-E-A-T framework updated to September 2025 Quality Rater Guidelines
- Quality gates for thin content and doorway page prevention:
  - Warning at 30+ location pages
  - Hard stop at 50+ location pages
- Pre-commit and post-edit automation hooks
- One-command install and uninstall scripts (Unix and Windows)
- Bounded Python dependency pinning with CVE-aware minimums (lxml >= 5.3.2)

### Architecture
- Follows Anthropic's official Claude Code skill specification (February 2026)
- Standard directory layout: `scripts/`, `references/`, `assets/`
- Valid hook matchers (tool name only, no argument patterns)
- Correct subagent frontmatter fields (name, description, tools)
- CLI command is `claude` (not `claude-code`)
