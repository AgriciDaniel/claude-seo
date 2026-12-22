"""Product, forum and UCP checks against the rules read on 2026-12-22.

Google's own examples (fixtures/google_structured_data_examples.json) must not
get a false finding, and markup Google rejects must not pass.
"""

import copy
import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import schema_ecommerce_validate as validator  # noqa: E402
import schema_generate  # noqa: E402
import ucp_check  # noqa: E402

GOOGLE = json.loads(
    (ROOT / "tests/fixtures/google_structured_data_examples.json").read_text(encoding="utf-8"))
TEMPLATES = json.loads((ROOT / "schema/templates.json").read_text(encoding="utf-8"))["templates"]


def product(**offer):
    return {
        "@context": "https://schema.org", "@type": "Product", "name": "Mug",
        "image": "https://shop.example/mug.jpg", "description": "A mug.",
        "offers": {"@type": "Offer", "availability": "https://schema.org/InStock", **offer},
    }


def priced(**offer):
    return product(price=12, priceCurrency="EUR", **offer)


def rules(payload):
    return {f["rule"]: f["severity"] for f in validator.validate(payload)["findings"]}


# Price -----------------------------------------------------------------------

def test_offer_without_a_price_fails():
    result = validator.validate(product())
    assert result["ok"] is False
    assert rules(product())["missing-offer-price"] == "High"


@pytest.mark.parametrize("price", [0, "0", "0.00", -5])
def test_price_must_be_greater_than_zero(price):
    payload = product(price=price, priceCurrency="EUR")
    assert validator.validate(payload)["ok"] is False
    assert rules(payload)["offer-price-not-positive"] == "High"


@pytest.mark.parametrize("price", ["$29.99", "1,299.00", "12,99", "[Price]", True, "nan"])
def test_unreadable_price_fails(price):
    payload = product(price=price, priceCurrency="EUR")
    assert rules(payload)["offer-price-unreadable"] == "High"
    assert validator.validate(payload)["ok"] is False


def test_price_needs_a_currency():
    assert rules(product(price=12))["missing-offer-priceCurrency"] == "High"


@pytest.mark.parametrize("currency", ["$", "eur", "Euro", "[Currency Code, e.g. EUR]", " EUR", 978, ["EUR"]])
def test_currency_must_be_three_capital_letters(currency):
    payload = product(price=12, priceCurrency=currency)
    assert rules(payload)["offer-priceCurrency-invalid"] == "High"
    assert validator.validate(payload)["ok"] is False


def test_template_with_its_placeholders_left_in_fails():
    template = next(t["template"] for t in TEMPLATES if t["type"] == "Product (Full E-commerce)")
    found = rules(template)
    assert found["offer-price-unreadable"] == "High"
    assert found["offer-priceCurrency-invalid"] == "High"


def test_price_inside_price_specification_counts():
    spec = {"@type": "UnitPriceSpecification", "price": 10, "priceCurrency": "GBP"}
    found = rules(product(priceSpecification=spec))
    assert not [rule for rule in found if "price" in rule.lower()]


@pytest.mark.parametrize("extra", [
    {"priceType": "https://schema.org/StrikethroughPrice"},
    {"validForMemberTier": {"@type": "MemberProgramTier", "name": "silver"}},
])
def test_strikethrough_or_member_price_is_not_the_active_price(extra):
    spec = {"@type": "UnitPriceSpecification", "price": 10, "priceCurrency": "GBP", **extra}
    assert rules(product(priceSpecification=[spec]))["missing-offer-price"] == "High"


def test_unresolved_price_specification_is_not_a_pass():
    found = rules(product(priceSpecification={"@id": "https://shop.example/#price"}))
    assert found["offer-price-not-checked"] == "Medium"


# Policies --------------------------------------------------------------------

def test_google_reference_pattern_has_no_false_findings():
    offer = {**GOOGLE["offer_with_return_policy_reference"],
             **GOOGLE["offer_with_shipping_service_reference"]}
    offer.pop("@context")
    found = rules(priced(**offer))
    assert found == {"return-policy-not-checked": "Info", "shipping-not-checked": "Info",
                     "no-product-group": "Info"}


def test_finite_return_window_needs_days():
    policy = {"@type": "MerchantReturnPolicy", "applicableCountry": "DE",
              "returnPolicyCategory": "https://schema.org/MerchantReturnFiniteReturnWindow"}
    assert rules(priced(hasMerchantReturnPolicy=policy))["return-policy-merchantReturnDays"] == "Medium"
    policy["returnPolicyCategory"] = "https://schema.org/MerchantReturnNotPermitted"
    assert not [r for r in rules(priced(hasMerchantReturnPolicy=policy)) if "return" in r]


def test_organization_policy_with_only_a_link_is_complete():
    policy = {"@id": "#returns", "@type": "MerchantReturnPolicy",
              "merchantReturnLink": "https://shop.example/returns"}
    graph = {"@context": "https://schema.org", "@graph": [
        priced(hasMerchantReturnPolicy={"@id": "#returns"}),
        {"@type": "OnlineStore", "name": "Shop", "hasMerchantReturnPolicy": policy},
    ]}
    assert not [r for r in rules(graph) if "return" in r]


def test_shipping_rate_is_required():
    details = copy.deepcopy(GOOGLE["shipping_details"]["offers"]["shippingDetails"])
    details = details[0] if isinstance(details, list) else details
    assert not [r for r in rules(priced(shippingDetails=details)) if "shipping" in r]
    details.pop("shippingRate")
    assert rules(priced(shippingDetails=details))["shipping-shippingRate"] == "Medium"


# Loyalty, fact checks, variants ----------------------------------------------

def test_loyalty_is_only_reported_where_it_applies():
    assert not [r for r in rules(priced()) if "member" in r]
    wrong_place = priced() | {"hasMemberProgram": {"@type": "MemberProgram", "name": "Club"}}
    assert rules(wrong_place)["member-program-on-product"] == "Info"


def test_claim_review_is_a_warning():
    result = validator.validate([priced(), {"@type": "ClaimReview"}])
    assert result["ok"] is True
    assert rules([priced(), {"@type": "ClaimReview"}])["deprecated-type"] == "Medium"


def test_google_multi_page_variants_pass_and_say_what_was_not_checked():
    result = validator.validate(GOOGLE["variants_on_several_pages"])
    assert result["ok"] is True
    assert [f["rule"] for f in result["findings"]] == ["variant-not-checked"]


def test_only_linked_variants_is_not_a_pass():
    group = {"@type": "ProductGroup", "name": "Coat", "hasVariant": [
        {"@type": "Product", "url": "https://shop.example/coat?c=green"}]}
    assert validator.validate(group)["ok"] is False


@pytest.mark.parametrize("name", [
    "product_page_with_offer", "shipping_details", "return_policy_and_specification_price"])
def test_complete_google_examples_pass_without_field_findings(name):
    result = validator.validate(GOOGLE[name])
    assert result["ok"] is True
    assert {f["rule"] for f in result["findings"]} <= {
        "missing-return-policy", "missing-shipping-details", "no-product-group"}


def test_google_sale_price_example_has_a_valid_price():
    found = rules(GOOGLE["sale_price_in_specifications"])
    assert not [rule for rule in found if "price" in rule.lower()]


# Templates -------------------------------------------------------------------

def _filled(value):
    if isinstance(value, dict):
        done = {"price": "19.99", "priceCurrency": "EUR"}
        return {k: done[k] if k in done else _filled(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_filled(v) for v in value]
    return value


@pytest.mark.parametrize(
    "template",
    [t["template"] for t in TEMPLATES if "Product" in json.dumps(t["template"])],
    ids=lambda t: t["@type"])
def test_product_templates_have_every_field_google_requires(template):
    found = rules(_filled(template))
    allowed = {"missing-return-policy", "missing-shipping-details", "no-product-group"}
    assert set(found) <= allowed, found


def test_certification_template_passes_the_energy_label_check():
    template = next(t["template"] for t in TEMPLATES if t["type"] == "Certification")
    result = validator.validate(_filled(template), require_eu_energy=True)
    assert "missing-eu-energy-class" not in {f["rule"] for f in result["findings"]}


def test_video_templates_name_the_creator_and_a_timezone():
    videos = [t["template"] for t in TEMPLATES if t["template"]["@type"] == "VideoObject"]
    assert len(videos) == 4
    for video in videos:
        assert {"name", "url"} <= set(video["creator"])
        assert "TZ" in video["uploadDate"]


# Forum posts -----------------------------------------------------------------

FORUM = {"url": "https://forum.example/t/1", "date_published": "2026-12-01T10:00:00Z"}


def test_forum_post_without_content_is_refused():
    with pytest.raises(ValueError, match="--text, --image or --video"):
        schema_generate.discussion("Title", "Ana", **FORUM)
    run = subprocess.run(
        [sys.executable, str(ROOT / "scripts/schema_generate.py"), "discussion",
         "--headline", "T", "--author", "Ana", "--url", FORUM["url"], "--date", "2026-12-01"],
        capture_output=True, text=True, timeout=60)
    assert run.returncode == 2
    assert run.stdout == ""


@pytest.mark.parametrize("content", ["text", "image", "video"])
def test_forum_post_takes_any_of_the_three_content_types(content):
    post = schema_generate.discussion("Title", "Ana", **FORUM, **{content: "https://x.example/a"})
    assert content in post
    assert set(post) - {"image"} <= set(GOOGLE["forum_post_with_video"]) | {"@context"}


def test_forum_author_url_and_ai_label():
    post = schema_generate.discussion(
        "Title", "Bot", **FORUM, text="Hi", author_url="https://forum.example/u/bot",
        digital_source_type="AlgorithmicMediaDigitalSource")
    assert post["author"]["url"] == "https://forum.example/u/bot"
    assert post["digitalSourceType"] == "https://schema.org/AlgorithmicMediaDigitalSource"
    with pytest.raises(ValueError):
        schema_generate.discussion("T", "Bot", **FORUM, text="Hi", digital_source_type="Other")


# UCP -------------------------------------------------------------------------

def _answer(monkeypatch, status, headers, body=b"{}"):
    calls = []

    def get(url, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(status_code=status, headers=headers, content=body)

    monkeypatch.setattr(ucp_check, "validate_url_strict", lambda url: None)
    monkeypatch.setattr(ucp_check, "safe_requests_get", get)
    return calls


def test_redirecting_profile_is_not_reported_as_present(monkeypatch):
    calls = _answer(monkeypatch, 301, {"Location": "https://www.shop.example/.well-known/ucp"})
    report = ucp_check.audit_site("https://shop.example")
    assert calls[0]["allow_redirects"] is False
    assert report["profile_present"] is False
    assert report["redirect_target"] == "https://www.shop.example/.well-known/ucp"
    assert report["summary"].startswith("profile-redirects")


@pytest.mark.parametrize(("header", "good"), [
    ("public, max-age=60", True), ("max-age=3600, public", True),
    (None, False), ("public", False), ("public, max-age=59", False), ("max-age=600", False),
    ("private, max-age=600", False), ("public, max-age=600, no-cache", False),
    ("public, max-age=soon", False),
])
def test_profile_cache_header(monkeypatch, header, good):
    body = b'{"ucp": {"version": "2026-08-25", "services": {}, "payment_handlers": {}}}'
    _answer(monkeypatch, 200, {"Cache-Control": header} if header else {}, body)
    issues = ucp_check.audit_site("https://shop.example")["parse"]["issues"]
    assert (issues == []) is good


def test_known_capabilities_match_the_release():
    known = set(ucp_check.KNOWN_CAPABILITIES)
    assert {"dev.ucp.common.loyalty", "dev.ucp.common.location.search",
            "dev.ucp.common.location.lookup", "dev.ucp.common.payment.ap2_mandate",
            "dev.ucp.shopping.ap2_mandate", "dev.ucp.shopping.permalink"} <= known
    assert not {"dev.ucp.shopping.returns", "dev.ucp.shopping.catalog"} & known


def test_documented_ucp_profile_has_no_issues():
    text = (ROOT / "skills/seo-ecommerce/references/ucp-universal-commerce-protocol.md").read_text(
        encoding="utf-8")
    example = re.search(r"```json\n(.*?)```", text, re.S).group(1)
    report = ucp_check.parse_profile(example)
    assert report["issues"] == []
    assert not [i for item in report["services"] + report["capabilities"] for i in item["issues"]]


# Instruction files -----------------------------------------------------------

def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


@pytest.mark.parametrize("rel", ["skills/seo-ecommerce/SKILL.md", "agents/seo-ecommerce.md",
                                 "skills/seo-ecommerce/references/product-rules.md"])
def test_both_image_limits_are_named_with_their_surface(rel):
    text = _read(rel)
    assert "50,000 pixels" in text and "500 x 500" in text and "2027-01-31" in text
    assert "Merchant Center" in text and "800px" not in text


def test_sellers_lookup_takes_product_ids_not_a_keyword():
    for rel in ("skills/seo-ecommerce/SKILL.md",
                "skills/seo-ecommerce/references/marketplace-endpoints.md"):
        commands = re.findall(r"dataforseo_merchant\.py sellers (.*)", _read(rel))
        assert commands and all(c.startswith("--product-id") for c in commands)


def test_marketplace_reference_holds_no_price_copy():
    assert "$" not in _read("skills/seo-ecommerce/references/marketplace-endpoints.md").replace(
        "${CLAUDE_PLUGIN_ROOT}", "")


@pytest.mark.parametrize("rel", ["skills/seo-ecommerce/SKILL.md", "skills/seo-schema/SKILL.md",
                                 "skills/seo-shopify/SKILL.md", "agents/seo-ecommerce.md",
                                 "agents/seo-schema.md"])
def test_untrusted_data_rule_comes_first(rel):
    first = re.search(r"^## (.*)$", _read(rel), re.M).group(1)
    assert first.startswith("Security")
