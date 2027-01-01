#!/usr/bin/env python3
"""
Google Ads API - Keyword Planner for SEO keyword research.

Gold-standard source for keyword search volume, CPC, and competition data.
Requires a Google Ads account and a Google Cloud project with Basic access to
the Google Ads API. A developer token is no longer needed.

Usage:
    python keyword_planner.py ideas "seo tools" --json
    python keyword_planner.py volume "seo tools,seo audit,seo checker" --json

Prerequisites:
    - Google Ads API enabled in the Cloud project, with Basic or Standard access
    - OAuth sign-in with the Google Ads scope:
      python google_auth.py --auth --ads --creds /path/to/client_secret.json
    - google-ads Python library: pip install google-ads
    - Config: google-api.json in ~/.config/claude-seo/ or $CLAUDE_SEO_PROFILE_DIR, with:
      {
        "ads_customer_id": "123-456-7890",
        "ads_login_customer_id": "123-456-7890"
      }
      ads_login_customer_id is needed only when you reach the account through a
      manager account. An old ads_developer_token is still sent if present;
      Google ignores it.

Note: Accounts without active ad spend receive bucketed volume ranges
(e.g., "1K-10K") instead of exact numbers.
"""

import argparse
import json
import os
import sys

try:
    from google.ads.googleads.client import GoogleAdsClient
    from google.ads.googleads.errors import GoogleAdsException
    HAS_GOOGLE_ADS = True
except ImportError:
    HAS_GOOGLE_ADS = False

try:
    import google_auth
    from google_auth import load_config
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import google_auth
    from google_auth import load_config


class AdsSetupError(Exception):
    """Keyword Planner cannot run with the current setup. The text says why."""


# Google Ads API errors that mean the Cloud project's access level is too low.
_ACCESS_LEVEL_ERRORS = {
    "DEVELOPER_TOKEN_NOT_APPROVED",
    "CLOUD_PROJECT_NOT_APPROVED_FOR_PRODUCTION",
}


def _ads_error_text(error) -> str:
    """The messages of a GoogleAdsException, with a hint on access levels."""
    text = "; ".join(err.message for err in error.failure.errors)
    names = {
        getattr(getattr(getattr(err, "error_code", None), "authorization_error", None), "name", None)
        for err in error.failure.errors
    }
    if names & _ACCESS_LEVEL_ERRORS:
        text += (
            ". Keyword Planner needs Basic or Standard access for your Google Cloud "
            "project. Apply at https://console.cloud.google.com/google/ads-apis/overview"
        )
    return text


def _build_ads_client() -> tuple:
    """Build (client, customer_id) from config, or raise AdsSetupError."""
    if not HAS_GOOGLE_ADS:
        raise AdsSetupError("google-ads library required. Install with: pip install google-ads")

    config = load_config()
    # Optional: Google ended developer tokens on 2026-09-09 and ignores them.
    dev_token = config.get("ads_developer_token")
    # The config file may hold an ID as a number.
    customer_id = str(config.get("ads_customer_id") or "").replace("-", "")
    login_customer_id = str(config.get("ads_login_customer_id") or "").replace("-", "")
    oauth_client_path = config.get("oauth_client_path")

    if not customer_id:
        raise AdsSetupError(
            "No Google Ads customer ID configured. "
            f"Add 'ads_customer_id' (format: 123-456-7890) to {google_auth.CONFIG_PATH}."
        )
    sign_in_error = google_auth.ads_sign_in_error(config)
    if sign_in_error:
        raise AdsSetupError(sign_in_error)

    try:
        # Build from dict configuration
        ads_config = {"use_proto_plus": True}
        if dev_token:
            ads_config["developer_token"] = dev_token
        if login_customer_id:
            ads_config["login_customer_id"] = login_customer_id

        with open(google_auth.TOKEN_PATH) as f:
            token_data = json.load(f)
        with open(os.path.expanduser(oauth_client_path)) as f:
            client_data = json.load(f)
        client_info = client_data.get("web", client_data.get("installed", {}))
        ads_config["client_id"] = client_info.get("client_id")
        ads_config["client_secret"] = client_info.get("client_secret")
        ads_config["refresh_token"] = token_data.get("refresh_token")

        client = GoogleAdsClient.load_from_dict(ads_config)
        return client, customer_id

    except Exception as e:
        raise AdsSetupError(
            f"Error building Google Ads client: {google_auth._redact_oauth_exception(e)}"
        ) from e


def _reported(message, field: str):
    """The value Google sent, or None. An unset number reads as 0 in the SDK."""
    return getattr(message, field) if field in message else None


def _calendar_month(value) -> int | None:
    """1 to 12 from Google's MonthOfYear enum, where JANUARY is 2 and DECEMBER is 13.

    None for UNSPECIFIED (0), UNKNOWN (1) and values Google may add later.
    """
    number = int(value) - 1
    return number if 1 <= number <= 12 else None


def generate_keyword_ideas(
    seed_keywords: list,
    language_id: str = "1000",
    location_id: str = "2840",
    limit: int = 50,
) -> dict:
    """
    Generate keyword ideas from seed keywords.

    Args:
        seed_keywords: List of seed keyword strings.
        language_id: Language ID (1000 = English).
        location_id: Location ID (2840 = United States).
        limit: Max results.

    Returns:
        Dictionary with keyword ideas and metrics.
    """
    result = {
        "seed_keywords": seed_keywords,
        "ideas": [],
        "error": None,
    }
    if limit <= 0:
        if limit < 0:
            result["error"] = "Limit must be zero or greater."
        return result

    try:
        client, customer_id = _build_ads_client()
    except AdsSetupError as e:
        result["error"] = str(e)
        return result

    try:
        kp_service = client.get_service("KeywordPlanIdeaService")
        request = client.get_type("GenerateKeywordIdeasRequest")
        request.customer_id = customer_id
        request.language = f"languageConstants/{language_id}"
        request.geo_target_constants.append(f"geoTargetConstants/{location_id}")
        request.keyword_plan_network = client.enums.KeywordPlanNetworkEnum.GOOGLE_SEARCH
        request.keyword_seed.keywords.extend(seed_keywords)

        response = kp_service.generate_keyword_ideas(request=request)

        # Iterate the SDK pager: .results contains only the current page.
        for idea in response:
            metrics = idea.keyword_idea_metrics
            monthly_volumes = []
            for mv in metrics.monthly_search_volumes:
                monthly_volumes.append({
                    "year": mv.year,
                    "month": _calendar_month(mv.month),
                    "volume": _reported(mv, "monthly_searches"),
                })

            result["ideas"].append({
                "keyword": idea.text,
                "avg_monthly_searches": _reported(metrics, "avg_monthly_searches"),
                "competition": metrics.competition.name if metrics.competition else "UNSPECIFIED",
                "competition_index": _reported(metrics, "competition_index"),
                "low_top_of_page_bid": metrics.low_top_of_page_bid_micros / 1_000_000 if metrics.low_top_of_page_bid_micros else None,
                "high_top_of_page_bid": metrics.high_top_of_page_bid_micros / 1_000_000 if metrics.high_top_of_page_bid_micros else None,
                "monthly_volumes": monthly_volumes[-12:] if monthly_volumes else [],
            })

            if len(result["ideas"]) >= limit:
                break

        # Sort by volume descending
        result["ideas"].sort(key=lambda k: k.get("avg_monthly_searches", 0) or 0, reverse=True)

    except GoogleAdsException as e:
        result["error"] = f"Google Ads API error: {_ads_error_text(e)}"
    except Exception as e:
        result["error"] = f"Keyword Planner error: {e}"

    return result


def get_keyword_volumes(
    keywords: list,
    language_id: str = "1000",
    location_id: str = "2840",
) -> dict:
    """
    Get search volume for specific keywords.

    Args:
        keywords: List of keywords to check.
        language_id: Language ID.
        location_id: Location ID.

    Returns:
        Dictionary with keyword metrics.
    """
    result = {
        "keywords": [],
        "error": None,
    }

    try:
        client, customer_id = _build_ads_client()
    except AdsSetupError as e:
        result["error"] = str(e)
        return result

    try:
        kp_service = client.get_service("KeywordPlanIdeaService")
        request = client.get_type("GenerateKeywordHistoricalMetricsRequest")
        request.customer_id = customer_id
        request.keywords.extend(keywords)
        request.language = f"languageConstants/{language_id}"
        request.geo_target_constants.append(f"geoTargetConstants/{location_id}")
        request.keyword_plan_network = client.enums.KeywordPlanNetworkEnum.GOOGLE_SEARCH

        response = kp_service.generate_keyword_historical_metrics(request=request)

        for kw_result in response.results:
            metrics = kw_result.keyword_metrics
            result["keywords"].append({
                "keyword": kw_result.text,
                "avg_monthly_searches": _reported(metrics, "avg_monthly_searches"),
                "competition": metrics.competition.name if metrics.competition else "UNSPECIFIED",
                "competition_index": _reported(metrics, "competition_index"),
                "low_top_of_page_bid": metrics.low_top_of_page_bid_micros / 1_000_000 if metrics.low_top_of_page_bid_micros else None,
                "high_top_of_page_bid": metrics.high_top_of_page_bid_micros / 1_000_000 if metrics.high_top_of_page_bid_micros else None,
            })

    except GoogleAdsException as e:
        result["error"] = f"Google Ads API error: {_ads_error_text(e)}"
    except Exception as e:
        result["error"] = f"Keyword volume error: {e}"

    return result


def main():
    parser = argparse.ArgumentParser(
        description="Google Ads Keyword Planner - SEO keyword research"
    )
    parser.add_argument(
        "command",
        choices=["ideas", "volume"],
        help="Command: ideas (keyword suggestions), volume (search volume lookup)",
    )
    parser.add_argument("keywords", help="Seed keyword(s), comma-separated for volume")
    parser.add_argument("--limit", type=int, default=50, help="Max results for ideas (default: 50)")
    parser.add_argument("--language", default="1000", help="Language ID (default: 1000 = English)")
    parser.add_argument("--location", default="2840", help="Location ID (default: 2840 = US)")
    parser.add_argument("--json", "-j", action="store_true", help="Output as JSON")

    args = parser.parse_args()

    if args.command == "ideas":
        if args.limit < 0:
            parser.error("--limit must be zero or greater")
        seeds = [k.strip() for k in args.keywords.split(",")]
        result = generate_keyword_ideas(seeds, language_id=args.language, location_id=args.location, limit=args.limit)
    elif args.command == "volume":
        kws = [k.strip() for k in args.keywords.split(",")]
        result = get_keyword_volumes(kws, language_id=args.language, location_id=args.location)

    if result.get("error"):
        print(f"Error: {result['error']}", file=sys.stderr)
        if not args.json:
            sys.exit(1)

    if args.json:
        print(json.dumps(result, indent=2, default=str))
    else:
        if args.command == "ideas":
            print("=== Keyword Ideas ===")
            for i, idea in enumerate(result.get("ideas", [])[:20], 1):
                vol = idea.get("avg_monthly_searches")
                vol = "no data" if vol is None else vol
                comp = idea.get("competition", "?")
                bid_low = idea.get("low_top_of_page_bid")
                bid_high = idea.get("high_top_of_page_bid")
                bid_str = f"${bid_low:.2f}-${bid_high:.2f}" if bid_low and bid_high else "N/A"
                print(f"  {i:2d}. {idea['keyword']:40s} | Vol: {vol:>8} | Comp: {comp:8s} | CPC: {bid_str}")
        elif args.command == "volume":
            print("=== Keyword Volumes ===")
            for kw in result.get("keywords", []):
                vol = kw.get("avg_monthly_searches")
                vol = "no data" if vol is None else vol
                comp = kw.get("competition", "?")
                print(f"  {kw['keyword']:40s} | Vol: {vol:>8} | Comp: {comp}")


if __name__ == "__main__":
    main()
