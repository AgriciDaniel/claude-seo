#!/usr/bin/env python3
"""
Product schema validator focused on Google merchant-listing fields.

Rules follow Google's merchant listing documentation (page dated 2026-09-08,
checked 2026-12-22):
https://developers.google.com/search/docs/appearance/structured-data/merchant-listing

  - ``name`` + ``image`` + ``offers``   (required)
  - ``offers.@type`` must be ``Offer``  (not ``AggregateOffer``)
  - an active price above zero with its currency, on the Offer or in its
    ``priceSpecification``              (required)
  - ``description``, ``availability``   (recommended)
  - ``hasMerchantReturnPolicy``         (recommended; inline fields checked)
  - ``shippingDetails``                 (recommended; inline fields checked)
  - ``MemberProgram``                    (belongs under Organization, not Product)
  - ``hasCertification``                 (EPREL energy labels in ``--eu`` mode;
                                          legacy energy markup also supported)
  - ``ProductGroup`` for size/colour variants

The Rich Results Test catches structural errors. This validator catches
the *policy* errors: fields that parse fine but disqualify the product
from a rich feature. A policy or variant that is only referenced on another
page is reported as Info "not checked", never as a pass. It also flags the
deprecated v1.x types (Vehicle Listing, Estimated Salary, Learning Video,
Special Announcement; Claim Review only as a warning, because Google's Fact
Check Explorer still reads it). Course is not flagged: Google retired Course
Info, which has no type of its own, and Course list is still live.

Usage::

    cat product.json | python scripts/schema_ecommerce_validate.py
    python scripts/schema_ecommerce_validate.py product.json --eu
    python scripts/schema_ecommerce_validate.py product.json --json

Exit code 0 on PASS, 1 on at least one Critical or High finding.

``--eu`` checks energy-label markup for products the caller has already
identified as in scope. It does not determine regulatory applicability or
verify a certification against the EPREL registry.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

# Types Google retired June 2025 (announced via developers.google.com/search/blog
# /2025/06/simplifying-search-results). Generating any of these in 2026 is a
# Critical finding because the rich result no longer renders. ClaimReview is a
# warning: https://developers.google.com/search/docs/appearance/structured-data/factcheck
# says it "remains supported by the Factcheck Explorer Tool".
# Course is excluded: only Course Info was retired; Course list remains live.
# Vehicle is excluded: it is a valid type, for example in isAccessoryOrSparePartFor.
# Three of the names are what people call the feature. Real pages never carried them, so
# finding one means that the markup was made up. The types those pages did use are still
# valid, except OccupationAggregationByEmployer, which only that Google feature read.
_NO_TYPE = "This is not a schema.org type. "
_DEPRECATED_TYPES: dict[str, str] = {
    "VehicleListing": _NO_TYPE + "Google's Vehicle Listing result, retired June 2025, read Car with Offer; "
                      "both are still valid markup.",
    "ClaimReview": (
        "Claim Review rich result retired June 2025. Google's Fact Check "
        "Explorer still reads the markup, so fact-checking publishers may keep it."
    ),
    "EstimatedSalary": _NO_TYPE + "Google's Estimated Salary result, retired June 2025, read Occupation and "
                       "OccupationAggregationByEmployer.",
    "OccupationAggregationByEmployer": "Markup of the Estimated Salary rich result, retired June 2025.",
    "LearningVideo": _NO_TYPE + "Google's Learning Video result, retired June 2025, read VideoObject with "
                     "LearningResource; both are still valid markup.",
    "SpecialAnnouncement": (
        "Special Announcement rich result deprecated July 2025."
    ),
}


_EMPTY = (None, "", [])
_REQUIRED_PRODUCT_FIELDS = ("name", "image", "offers")
_RECOMMENDED_PRODUCT_FIELDS = ("description",)
_RECOMMENDED_OFFER_FIELDS = ("availability",)
_REQUIRED_RETURN_POLICY_FIELDS = (
    "applicableCountry",
    "returnPolicyCategory",
)
_REQUIRED_SHIPPING_FIELDS = (
    "shippingDestination",
    "deliveryTime",
    "shippingRate",
)
# A product under one of these is only mentioned by another item. It is not
# sold here, so the listing rules do not apply to it.
_RELATION_PROPERTIES = frozenset({
    "isRelatedTo", "isSimilarTo", "isAccessoryOrSparePartFor", "isConsumableFor",
    "itemReviewed",
})
_EU_ENERGY_CATEGORIES = {
    f"{namespace}EUEnergyEfficiencyCategory{category}"
    for namespace in ("https://schema.org/", "http://schema.org/")
    for category in ("A", "A1Plus", "A2Plus", "A3Plus", "B", "C", "D", "E", "F", "G")
}


def _node_types(payload: dict) -> list[str]:
    """Normalize Schema.org type IRIs without conflating other vocabularies."""
    kinds = payload.get("@type", [])
    if isinstance(kinds, str):
        kinds = [kinds]
    if not isinstance(kinds, list):
        return []
    names = []
    for kind in kinds:
        if not isinstance(kind, str):
            continue
        for namespace in ("https://schema.org/", "http://schema.org/"):
            if kind.startswith(namespace):
                kind = kind[len(namespace):]
                break
        names.append(kind)
    return names


def _iter_typed(payload, target_type: str, skip: frozenset = frozenset()):
    """Yield every dict in ``payload`` whose @type matches ``target_type``.

    Properties named in ``skip`` are not entered.
    """
    if isinstance(payload, dict):
        if _has_type(payload, target_type):
            yield payload
        for key, v in payload.items():
            if key not in skip:
                yield from _iter_typed(v, target_type, skip)
    elif isinstance(payload, list):
        for v in payload:
            yield from _iter_typed(v, target_type, skip)


def _all_types(payload) -> list[str]:
    types: list[str] = []
    if isinstance(payload, dict):
        types.extend(_node_types(payload))
        for v in payload.values():
            types.extend(_all_types(v))
    elif isinstance(payload, list):
        for v in payload:
            types.extend(_all_types(v))
    return types


def _as_dicts(value) -> list[dict]:
    """JSON-LD repeats a property as either one object or a list of objects."""
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def _reference_resolver(payload):
    """Resolve exact local @id references within their graph, without fetching.

    Only unambiguous definitions are used. This deliberately does not expand
    contexts/relative IRIs or merge partial definitions of the same node.
    References are read on demand, so cycles do not expand the input tree.
    """
    scopes: dict[int, dict[str, dict | None]] = {}
    has_base_context = False

    def has_base(value):
        if isinstance(value, dict):
            return "@base" in value or any(has_base(child) for child in value.values())
        return isinstance(value, list) and any(has_base(child) for child in value)

    def visit(value, definitions, *, document=False):
        nonlocal has_base_context
        if isinstance(value, dict):
            has_base_context |= has_base(value.get("@context"))
            scopes[id(value)] = definitions
            node_id = value.get("@id")
            if isinstance(node_id, str) and node_id and set(value) - {"@id", "@context"}:
                if node_id not in definitions:
                    definitions[node_id] = value
                elif definitions[node_id] != value:
                    definitions[node_id] = None
            for key, child in value.items():
                if key in ("@context", "@value"):
                    continue
                # A document's bare @graph is its default graph. Embedded
                # graphs have their own definitions, even for the same @id.
                if key == "@graph" and not (
                    document and set(value) <= {"@context", "@graph"}
                ):
                    visit(child, {})
                else:
                    visit(child, definitions)
        elif isinstance(value, list):
            for child in value:
                visit(child, definitions)

    visit(payload, {}, document=True)

    def resolve(value):
        if isinstance(value, dict) and set(value) == {"@id"}:
            node_id = value["@id"]
            if isinstance(node_id, str):
                # A compact IRI prefix can be rebound by a local context.
                # Resolving those requires context expansion, not string keys.
                explicit_id = node_id.startswith(("https://", "http://", "_:"))
                if ":" in node_id and not explicit_id:
                    return value
                # Relative IDs can mean different nodes under scoped @base
                # contexts. Leave them unresolved without JSON-LD expansion.
                if has_base_context and not explicit_id:
                    return value
                return scopes.get(id(value), {}).get(node_id) or value
        return value

    return resolve


def _has_loyalty_price(offer: dict, resolve) -> bool:
    return any(
        _has_type(spec, "UnitPriceSpecification") and spec.get("validForMemberTier")
        for spec in (resolve(value) for value in _as_dicts(offer.get("priceSpecification")))
    )


def _has_type(payload: dict, target_type: str) -> bool:
    return target_type in _node_types(payload)


def _is_reference(value) -> bool:
    """True for a bare ``{"@id": ...}`` that points at a node defined elsewhere."""
    return isinstance(value, dict) and set(value) == {"@id"}


def _is_variant_link(product: dict) -> bool:
    """Google's multi-page variant pattern: only a link to the variant's own page.

    https://developers.google.com/search/docs/appearance/structured-data/product-variants
    """
    return bool(product.get("url")) and set(product) <= {
        "@context", "@type", "@id", "url", "isVariantOf", "inProductGroupWithID",
    }


def _active_price_source(offer: dict, resolve) -> dict | None:
    """The object holding the active price, or None when no price is declared.

    Google reads ``offers.price`` first. Otherwise the active price is the
    price specification with neither ``priceType`` (strikethrough price) nor
    ``validForMemberTier`` (member price).
    """
    if offer.get("price") not in _EMPTY:
        return offer
    for value in _as_dicts(offer.get("priceSpecification")):
        spec = resolve(value)
        if (spec.get("price") not in _EMPTY and not spec.get("priceType")
                and not spec.get("validForMemberTier")):
            return spec
    return None


def _price_findings(offer: dict, resolve) -> list[dict]:
    """Check the active price of one Offer against the merchant listing rules."""
    source = _active_price_source(offer, resolve)
    if source is None:
        if any(_is_reference(resolve(v)) for v in _as_dicts(offer.get("priceSpecification"))):
            return [{
                "severity": "Medium",
                "rule": "offer-price-not-checked",
                "message": "priceSpecification points to an @id that is not defined in "
                           "this markup, so the required price was not checked.",
            }]
        return [{
            "severity": "High",
            "rule": "missing-offer-price",
            "message": "Offer has no active price. Merchant listings require price, on "
                       "the Offer or in a priceSpecification without priceType and "
                       "validForMemberTier.",
        }]

    findings: list[dict] = []
    price = source["price"]
    try:
        number = math.nan if isinstance(price, bool) else float(price)
    except (TypeError, ValueError, OverflowError):
        number = math.nan
    if not math.isfinite(number):
        findings.append({
            "severity": "High",
            "rule": "offer-price-unreadable",
            "message": f"Offer price {price!r} is not a plain number such as 39.99. "
                       "Google requires a price greater than zero. Remove currency "
                       "symbols, thousands separators and template placeholders.",
        })
    elif number <= 0:
        findings.append({
            "severity": "High",
            "rule": "offer-price-not-positive",
            "message": f"Offer price is {price!r}. Merchant listings require a price "
                       "greater than zero.",
        })
    currency = source.get("priceCurrency")
    if currency in _EMPTY:
        findings.append({
            "severity": "High",
            "rule": "missing-offer-priceCurrency",
            "message": "The active price has no priceCurrency beside it (three-letter "
                       "ISO 4217 code). Google requires it with the price.",
        })
    elif not (isinstance(currency, str) and re.fullmatch(r"[A-Z]{3}", currency)):
        findings.append({
            "severity": "High",
            "rule": "offer-priceCurrency-invalid",
            "message": f"priceCurrency {currency!r} is not a three-letter ISO 4217 code in "
                       "capitals, such as EUR.",
        })
    return findings


def _has_eu_energy_label(product: dict, resolve) -> bool:
    """Recognize Google's EPREL markup and supported legacy energy categories.

    https://developers.google.com/search/docs/appearance/structured-data/merchant-listing#certification
    This is a markup-presence check, not verification of an EPREL registration.
    Rating-only certificates are an alternative for NO/CH/UK, not EU labels.
    """
    for value in _as_dicts(product.get("hasCertification")):
        certificate = resolve(value)
        if not _has_type(certificate, "Certification") or certificate.get("name") != "EPREL":
            continue
        code = certificate.get("certificationIdentification")
        if not isinstance(code, str) or not code.strip():
            continue
        for value in _as_dicts(certificate.get("issuedBy")):
            issuer = resolve(value)
            if _has_type(issuer, "Organization") and issuer.get("name") in ("EC", "European_Commission"):
                return True

    # Google still accepts hasEnergyConsumptionDetails. Do not require
    # merchants using that representation to invent energyEfficiencyClass.
    for value in _as_dicts(product.get("hasEnergyConsumptionDetails")):
        details = resolve(value)
        if not _has_type(details, "EnergyConsumptionDetails"):
            continue
        categories = details.get("hasEnergyEfficiencyCategory")
        if not isinstance(categories, list):
            categories = [categories]
        for category in categories:
            if isinstance(category, dict):
                category = category.get("@id")
            if isinstance(category, str) and category in _EU_ENERGY_CATEGORIES:
                return True
    return False


def validate(payload: dict | list, *, require_eu_energy: bool = False) -> dict:
    findings: list[dict] = []
    resolve = _reference_resolver(payload)

    # 1. Deprecated rich-result type generation.
    for kind in _all_types(payload):
        if kind in _DEPRECATED_TYPES:
            findings.append({
                "severity": "Medium" if kind == "ClaimReview" else "Critical",
                "rule": "deprecated-type",
                "message": f"@type={kind!r}: {_DEPRECATED_TYPES[kind]}",
            })

    every_product = list(_iter_typed(payload, "Product"))
    products = list(_iter_typed(payload, "Product", _RELATION_PROPERTIES))
    related = len(every_product) - len(products)
    if related:
        findings.append({
            "severity": "Info",
            "rule": "related-product-not-checked",
            "message": f"{related} product(s) only named as related, similar or reviewed "
                       "items were not checked as listings.",
        })
    if not every_product:
        findings.append({
            "severity": "High",
            "rule": "missing-product",
            "message": "No @type=\"Product\" block found in the JSON-LD.",
        })

    group_variants = {
        id(variant)
        for group in _iter_typed(payload, "ProductGroup")
        for variant in _as_dicts(group.get("hasVariant"))
    }
    linked = [p for p in products if _is_variant_link(p)
              and (id(p) in group_variants or "isVariantOf" in p or "inProductGroupWithID" in p)]
    if linked and len(linked) == len(products):
        findings.append({
            "severity": "High",
            "rule": "missing-product",
            "message": "Every variant here is only a link. Google's multi-page pattern "
                       "needs full Product markup for the variant this page sells.",
        })

    for prod in products:
        if any(prod is variant for variant in linked):
            findings.append({
                "severity": "Info",
                "rule": "variant-not-checked",
                "message": f"Variant {prod['url']!r} is only linked here. Its markup is on "
                           "its own page and was not checked.",
            })
            continue

        # 2. Required base Product fields.
        for field in _REQUIRED_PRODUCT_FIELDS:
            if field not in prod or prod[field] in (None, "", []):
                findings.append({
                    "severity": "High",
                    "rule": f"missing-product-{field}",
                    "message": f"Product is missing required {field!r}.",
                })

        for field in _RECOMMENDED_PRODUCT_FIELDS:
            if field not in prod or prod[field] in (None, "", []):
                findings.append({
                    "severity": "Medium",
                    "rule": f"recommended-product-{field}",
                    "message": f"Product is missing recommended {field!r}.",
                })

        # 3. Offers must use @type Offer and carry an active price above zero
        # with its currency. Availability is recommended.
        offers = prod.get("offers", [])
        if isinstance(offers, dict):
            offers_list = [offers]
        elif isinstance(offers, list):
            offers_list = offers
        else:
            # Keep invalid scalar values so the same shape check used for
            # list entries reports them instead of silently passing.
            offers_list = [offers]

        offers_list = [resolve(offer) for offer in offers_list]
        for offer in offers_list:
            if not isinstance(offer, dict):
                findings.append({
                    "severity": "High",
                    "rule": "malformed-offer",
                    "message": "Each entry in offers must be a JSON object, "
                               f"got {type(offer).__name__}.",
                })
                continue
            if _has_type(offer, "AggregateOffer"):
                findings.append({
                    "severity": "High",
                    "rule": "merchant-listing-offer-type",
                    "message": "Merchant listings require offers.@type='Offer', "
                               "not 'AggregateOffer'.",
                })
            elif not _has_type(offer, "Offer"):
                findings.append({
                    "severity": "High",
                    "rule": "merchant-listing-offer-type",
                    "message": "Merchant listings require offers.@type='Offer'.",
                })
            # AggregateOffer has lowPrice instead, and already failed above.
            if not _has_type(offer, "AggregateOffer"):
                findings.extend(_price_findings(offer, resolve))
            for field in _RECOMMENDED_OFFER_FIELDS:
                if field not in offer or offer[field] in (None, "", []):
                    findings.append({
                        "severity": "Medium",
                        "rule": f"recommended-offer-{field}",
                        "message": f"Offer is missing recommended {field!r}.",
                    })

        # Non-object offers were reported above; the offer-level fallbacks
        # below read the first offer that is an object.
        first_offer = next((o for o in offers_list if isinstance(o, dict)), {})

        # 4. hasMerchantReturnPolicy (recommended). Google prefers one policy
        # under Organization, which an Offer references by @id only.
        return_policy = prod.get("hasMerchantReturnPolicy") or first_offer.get(
            "hasMerchantReturnPolicy"
        )
        if not return_policy:
            findings.append({
                "severity": "Medium",
                "rule": "missing-return-policy",
                "message": "No hasMerchantReturnPolicy on the Product or its Offer. "
                           "No action is needed if the policy is set under "
                           "Organization, in Merchant Center or in Search Console.",
            })
        else:
            for value in _as_dicts(return_policy):
                policy = resolve(value)
                if _is_reference(policy):
                    findings.append({
                        "severity": "Info",
                        "rule": "return-policy-not-checked",
                        "message": f"Return policy {policy['@id']!r} is not defined in this "
                                   "markup, so its fields were not checked.",
                    })
                    continue
                # Under Organization, merchantReturnLink alone is a complete policy.
                if policy is not value and policy.get("merchantReturnLink"):
                    continue
                required = _REQUIRED_RETURN_POLICY_FIELDS
                if str(policy.get("returnPolicyCategory")).endswith(
                    "MerchantReturnFiniteReturnWindow"
                ):
                    required += ("merchantReturnDays",)
                for field in required:
                    if policy.get(field) in _EMPTY:
                        findings.append({
                            "severity": "Medium",
                            "rule": f"return-policy-{field}",
                            "message": f"MerchantReturnPolicy is missing {field!r}.",
                        })

        # 5. shippingDetails (recommended). Google prefers one policy under
        # Organization, referenced through hasShippingService.
        shipping = prod.get("shippingDetails") or first_offer.get("shippingDetails")
        if not shipping:
            findings.append({
                "severity": "Medium",
                "rule": "missing-shipping-details",
                "message": "No shippingDetails on the Product or its Offer. "
                           "No action is needed if shipping is set under "
                           "Organization, in Merchant Center or in Search Console.",
            })
        else:
            for details in _as_dicts(shipping):
                details = resolve(details)
                if _is_reference(details) or details.get("hasShippingService"):
                    findings.append({
                        "severity": "Info",
                        "rule": "shipping-not-checked",
                        "message": "Shipping is defined in a referenced shipping policy. "
                                   "Its fields were not checked.",
                    })
                    continue
                for field in _REQUIRED_SHIPPING_FIELDS:
                    if details.get(field) in _EMPTY:
                        findings.append({
                            "severity": "Medium",
                            "rule": f"shipping-{field}",
                            "message": f"OfferShippingDetails is missing {field!r}.",
                        })

        # 6. Loyalty. Google reads MemberProgram under Organization, on the page
        # with the shop's policies, or from Merchant Center. Most shops have no
        # program, so its absence is not a finding.
        if prod.get("hasMemberProgram"):
            findings.append({
                "severity": "Info",
                "rule": "member-program-on-product",
                "message": "hasMemberProgram belongs under Organization, not Product. "
                           "On the Offer, mark the member price with validForMemberTier.",
            })
        elif any(_has_loyalty_price(o, resolve) for o in offers_list if isinstance(o, dict)):
            findings.append({
                "severity": "Info",
                "rule": "member-program-not-checked",
                "message": "Member price found. The program must be defined in Merchant "
                           "Center or as MemberProgram under Organization; this was not "
                           "checked.",
            })

        # 7. Energy markup for products the caller selected with --eu.
        if require_eu_energy and not _has_eu_energy_label(prod, resolve):
            findings.append({
                "severity": "High",
                "rule": "missing-eu-energy-class",
                "message": "EU mode: no supported energy-label markup found. "
                           "Use hasCertification with an EPREL identifier and "
                           "EC/European_Commission issuer, or legacy "
                           "hasEnergyConsumptionDetails with an EU energy category.",
            })

    # 8. ProductGroup variant guidance: emit as Info if a Product is found
    # without any variant declaration.
    has_product_group = bool(list(_iter_typed(payload, "ProductGroup")))
    if products and not has_product_group:
        findings.append({
            "severity": "Info",
            "rule": "no-product-group",
            "message": "Consider ProductGroup if the product has variants such as "
                       "size or colour.",
        })

    severities = [f["severity"] for f in findings]
    return {
        "ok": all(s not in ("Critical", "High") for s in severities),
        "findings": findings,
        "summary": {
            "critical": severities.count("Critical"),
            "high":     severities.count("High"),
            "medium":   severities.count("Medium"),
            "info":     severities.count("Info"),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate Product JSON-LD against Google merchant rules."
    )
    parser.add_argument("source", nargs="?", default="-",
                        help="JSON-LD file path or '-' for stdin (default '-').")
    parser.add_argument("--eu", action="store_true",
                        help="Check EU energy-label markup for products already identified as in scope.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    raw = sys.stdin.read() if args.source == "-" \
        else Path(args.source).read_text(encoding="utf-8-sig")

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"Error: invalid JSON ({exc})", file=sys.stderr)
        return 2

    result = validate(payload, require_eu_energy=args.eu)

    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        status = "PASS" if result["ok"] else "FAIL"
        s = result["summary"]
        print(f"Status: {status}  ({s['critical']} critical, {s['high']} high, "
              f"{s['medium']} medium, {s['info']} info)")
        for f in result["findings"]:
            print(f"  [{f['severity']:<8}] {f['rule']}: {f['message']}")

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
