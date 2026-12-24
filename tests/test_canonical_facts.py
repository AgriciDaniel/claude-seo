"""Known-wrong statements that must not come back (audit of 2026-09-23).

Each pair is a phrase that was found in the skill text, and the primary source
that disproved it. The scan covers every instruction file a model loads:
skills, agents, extension skills and agents, and the shared references.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FILES = [*ROOT.glob("skills/**/*.md"), *ROOT.glob("agents/*.md"),
         *ROOT.glob("extensions/*/skills/**/*.md"), *ROOT.glob("extensions/*/agents/*.md"),
         *ROOT.glob("scripts/*.py")]

WRONG = [
    # (regex, why it is wrong, primary source)
    (r"\|\s*Book Actions\s*\|\s*Deprecated", "Book actions banner removed 2025-11-05",
     "developers.google.com/search/updates"),
    (r"LCP [Ss]ubparts \(February 2025", "January 2025 CrUX release, published 2025-02-11",
     "developer.chrome.com/docs/crux/release-notes"),
    (r"(?i)resource load time", "the subpart is 'resource load duration'",
     "web.dev/articles/optimize-lcp"),
    (r"GA4 4\.x", "GA4 has no 4.x version", "developers.google.com/tag-platform"),
    (r"eu_data_collection_disabled", "no such GA4 field", "GA4 Admin API reference"),
    (r"Sept 2025 QRG addition", "generative-AI guidance predates the Sept 2025 QRG",
     "guidelines.raterhub.com"),
    (r"Rolling out to a subset of properties", "gen-AI report reached all sites 2026-08-31",
     "developers.google.com/search/blog/2026/06/gen-ai-performance-reports"),
    (r"AEO and GEO are rebranded labels", "not a quote from Google's guide",
     "developers.google.com/search/docs/fundamentals/ai-optimization-guide"),
    (r"The guide also covers \*\*WebMCP", "the AI optimization guide never mentions WebMCP",
     "developers.google.com/search/docs/fundamentals/ai-optimization-guide"),
    (r"Privacy Sandbox APIs are still available", "most were retired 2025-10-17",
     "privacysandbox.google.com/blog"),
    (r"GBP Q&A is active where available", "Q&A API discontinued 2025-11-03",
     "developers.google.com/my-business/content/sunset-dates"),
    (r"Content API for Shopping sunsets August 18, 2026", "it was sunset; requests now fail",
     "developers.google.com/merchant/api/guides/compatibility/overview"),
    (r"custom version of Gemini 2\.5", "AI Mode default is Gemini 3.5 Flash since 2026-05-19",
     "blog.google/products-and-platforms/products/search/search-io-2026"),
    (r"(?i)optimal passage length", "a third-party heuristic, not a Google rule",
     "developers.google.com/search/docs/fundamentals/ai-optimization-guide"),
    (r"AI crawlers do NOT execute JavaScript", "Googlebot renders JS and feeds AI features",
     "developers.google.com/search/docs/crawling-indexing/javascript"),
    (r"(?i)(aggregator|supplier) (units?|features?)[^.;|]*(Turkiye|Türkiye)|(Turkiye|Türkiye)[^.;|]*(aggregator|supplier) (units?|features?)|EEA[- ]only[^.;|]*(aggregator|supplier) (units?|features?)|(aggregator|supplier) (units?|features?)[^.;|]*EEA[- ]only",
     "aggregator and supplier features run in the EEA and, since 2026-12-02, in South Africa for hotels and flights",
     "developers.google.com/search/docs/appearance/aggregator-feature"),
    (r"GBP-hosted websites[^\n]*unverified|status was not confirmed from a live Google page", "Google turned GBP websites off 2024-03-05",
     "web.archive.org/web/20240620152702/https://support.google.com/business/answer/14368911"),
    (r"`(is_claimed`[^\n]*Google Verified badge is active)|Google Verified badge active", "is_claimed means owner-verified; the badge belongs to Local Services Ads",
     "support.google.com/localservices/answer/16498018"),
    (r"ignore robots\.txt by design", "Google's docs say 'generally ignore robots.txt rules'",
     "developers.google.com/crawling/docs/crawlers-fetchers/google-user-triggered-fetchers"),
    (r"(?i)M157|milestone 157", "no WebMCP ship milestone is announced", "chromestatus 5117755740913664"),
    (r"Google (has said it )?does not act on (Content-Signal|it)", "no Google statement exists",
     "developers.google.com/crawling/docs/robots-txt/robots-txt-spec"),
    (r"ucp\.dev lists (\*\*)?2026-04-08(\*\*)? as the latest", "ucp.dev latest is 2026-08-25", "ucp.dev/versions.json"),
    (r"GBP Q&A remains available", "Q&A API discontinued 2025-11-03",
     "developers.google.com/my-business/content/sunset-dates"),
    (r"Project Mariner\)", "Mariner's status is secondary-only; describe Google-Agent by function",
     "developers.google.com/crawling"),
    # Review of 2026-09-28.
    (r"(?i)(site reputation|searcher region|EEA)[^\n]{0,400}since 2026-08-28", "regional site reputation enforcement took effect 2026-08-30",
     "developers.google.com/search/blog/2026/08/update-site-reputation-policy"),
    (r"Gemini training \(NOT search\)|Optional block \(training only\)[^\n]*Google-Extended",
     "Google-Extended covers Gemini training and grounding",
     "developers.google.com/crawling/docs/crawlers-fetchers/google-common-crawlers"),
    (r"August 2026 Spam \| Aug 18-20", "the August 2026 spam rollout completed August 21",
     "status.search.google.com/incidents/LEubPCm2octf2uMqCFKE"),
    (r"^\|[^|]*\d{4} (Core|Spam)[^|]*\|[^|]*\|[^|]*\|\s*Confirmed\s*\|\s*$",
     "Google confirms rollout dates, not impact descriptions; label rows 'Dates confirmed'",
     "status.search.google.com/products/rGHU1u87FJnkP6W2GwMi/history"),
    (r"(?i)Google-Extended[^\n]{0,80}grounding( use)? only|training (&|and) grounding only\*\*",
     "Google-Extended also limits training of the models behind Search gen-AI features",
     "support.google.com/webmasters/answer/16908024"),
    (r"canonical selection, mobile usability", "URL Inspection mobileUsabilityResult is deprecated",
     "developers.google.com/webmaster-tools/v1/urlInspection.index/UrlInspectionResult"),
    (r"Nano Banana 2 \(Flash, previous gen\)", "gemini-2.5-flash-image is the original Nano Banana",
     "ai.google.dev/gemini-api/docs/models/gemini-2.5-flash-image"),
    (r"\*\*18-day rule\*\*", "a single Sterling Sky case example, not a rule",
     "sterlingsky.ca/what-gets-you-ranking-for-near-me-2025"),
    (r"December 2025 JS SEO guidance, structured data injected via JavaScript may face delayed",
     "the guide warns about Shopping crawl frequency for dynamic Product markup",
     "developers.google.com/search/docs/appearance/structured-data/generate-structured-data-with-javascript"),
    # Issue #514: e-commerce plan template pagination advice.
    (r'(?i)\buse rel="?next"?\s*/\s*rel="?prev', "Google no longer uses rel=next/prev (since 2019)",
     "developers.google.com/search/docs/specialty/ecommerce/pagination-and-incremental-page-loading"),
    (r"(?i)canonical to (the )?(main )?category page", "give each paginated page its own canonical",
     "developers.google.com/search/docs/specialty/ecommerce/pagination-and-incremental-page-loading"),
    (r"(?i)canonical to (page 1|page one|the first page)", "give each paginated page its own canonical",
     "developers.google.com/search/docs/specialty/ecommerce/pagination-and-incremental-page-loading"),
    # Audit of 2026-12-23: local SEO numbers, compared with the study pages.
    (r"~?26% of local organic", "link signals are 24% of local organic in the 2026 survey",
     "static.whitespark.ca/lsrf-2026/ranking-factor-groups.png"),
    (r"[Uu]p from ~?16%", "review signals were 17% in 2023",
     "static.whitespark.ca/lsrf-2026/change-over-time.png"),
    (r"15-19%", "on-page is 15% of the local pack, down from 18%",
     "static.whitespark.ca/lsrf-2026/change-over-time.png"),
    (r"First time measured|AI Search Signals \| New", "social signals were added back; AI search is an own column, not a pack group",
     "whitespark.ca/local-search-ranking-factors"),
    (r"88% would use", "80% in the 2026 survey", "brightlocal.com/research/local-consumer-review-survey"),
    (r"32% fewer businesses", "about 32% as many: 5,943 against 18,330",
     "sterlingsky.ca/the-state-of-local-seo-in-2026"),
    (r"(?i)18-day rule|no new reviews for 3 weeks", "one dental client and 18 days, not a rule",
     "sterlingsky.ca/what-gets-you-ranking-for-near-me-2025"),
    (r"(?i)magic (10 )?threshold", "one small test from November 2022, not a threshold",
     "seroundtable.com/google-local-reviews-number-34367.html"),
    (r"76% \| Google confirmed", "a 2016 Google figure whose page is gone",
     "thinkwithgoogle.com/consumer-insights/consumer-trends/near-me-searches"),
    (r"Person \+ medicalSpecialty", "medicalSpecialty and hospitalAffiliation belong to Physician",
     "schema.org/hospitalAffiliation"),
    (r"Thomson Reuters owns FindLaw", "sold to Internet Brands, closed 2024-12-02",
     "thomsonreuters.com/en/press-releases/2024/december"),
    (r"Rocket Companies Mar 2025", "the acquisition closed 2025-07-01", "ir.rocketcompanies.com"),
    (r"update, offer, event, product", "Google Posts have three types: update, offer, event",
     "support.google.com/business/answer/7342169"),
    (r"`(aggregateRating|review)` \| (AggregateRating|Review) \| (Rating summary|Individual reviews)",
     "recommended only for sites that capture reviews about other local businesses",
     "developers.google.com/search/docs/appearance/structured-data/local-business"),
    # Same audit: numbers for which no primary source was found.
    (r"\b46%[^\n]*(Study|Industry data)|seek(ing)? local info[^\n]*46%", "no source found", "none"),
    (r"45% more direction requests", "no source found", "none"),
    (r"up to \*\*78%\*\*", "no source found", "none"),
    (r"600%\+", "the vendor's page counts locations, not reviews, and gives another number", "gmbapi.com/news"),
    (r"(?i)powers ChatGPT, Copilot, Alexa|900M queries", "Microsoft names only Bing Maps and Copilot",
     "blogs.bing.com/search/October-2025"),
    (r"(?i)highly cited by AI systems|AI systems preferentially cite", "no source found", "none"),
    (r"Traffic-based KPIs[^\n]*declining in relevance", "no source found", "none"),
    # Same audit: Google API reference files.
    (r"`DESKTOP` or `MOBILE` \(default\)", "desktop is the default strategy",
     "pagespeedonline.googleapis.com/$discovery/rest?version=v5"),
    (r'"fieldName": "country", "stringFilter": \{ "matchType": "EXACT", "value": "US"', "ISO codes belong to countryId",
     "developers.google.com/analytics/devguides/reporting/data/v1/api-schema"),
    (r"(effectiveConnectionType|ECT)[^\n]*\(?Feb(ruary)? 2025", "the CrUX API lost ECT in the September 2024 release",
     "developer.chrome.com/docs/crux/release-notes"),
    (r"700\+ Google categories", "the v2 model that the script calls has 1,091",
     "docs.cloud.google.com/natural-language/docs/release-notes"),
    (r"403 \| Permission denied or quota exceeded", "a spent Indexing API quota is 429; 403 is missing ownership",
     "developers.google.com/search/apis/indexing-api/v3/core-errors"),
    (r"\$5-10/day", "Google names no such amount, and it costs the user money", "none"),
]


@pytest.mark.parametrize("pattern,why,source", WRONG)
def test_known_wrong_statement_is_absent(pattern: str, why: str, source: str) -> None:
    rx = re.compile(pattern)
    hits = [f"{p.relative_to(ROOT)}:{n}"
            for p in FILES
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
            if rx.search(line)]
    assert not hits, f"{why} ({source}): {hits}"


def test_notebooklm_is_only_named_as_the_former_token() -> None:
    hits = [f"{p.relative_to(ROOT)}:{n}"
            for p in FILES
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
            if "Google-NotebookLM" in line and not re.search(r"formerly|replaced|former", line)]
    assert not hits, f"use Google-GeminiNotebook (renamed 2026-07-16): {hits}"


@pytest.mark.parametrize(("path", "quote", "source"), [
    ("skills/seo/references/eeat-framework.md",
     "using generative AI tools or other similar tools to generate many pages without adding value for users",
     "https://developers.google.com/search/docs/essentials/spam-policies, page dated 2026-11-23, read 2026-12-23"),
    *[(f"skills/seo/references/{name}.md",
       "designed to better surface relevant, satisfying content for searchers from all types of sites",
       "https://www.seroundtable.com/google-november-2026-core-update-42504.html quotes Google's post, read 2026-12-23")
      for name in ("eeat-framework", "local-seo-signals")],
])
def test_google_is_quoted_word_for_word(path: str, quote: str, source: str) -> None:
    """Both quotes had words missing without a mark."""
    text = " ".join((ROOT / path).read_text(encoding="utf-8").replace("\n>", "\n").split())
    assert quote in text, source
