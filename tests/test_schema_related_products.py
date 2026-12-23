"""A product that is only mentioned by another product is not a listing of its own.

The validator failed correct markup: a named product under ``isRelatedTo`` or
``itemReviewed`` was asked for an image and offers, and any ``Vehicle`` was
reported as the retired Vehicle Listing.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from schema_ecommerce_validate import validate  # noqa: E402

NAMED = {"@type": "Product", "name": "Named only"}


def full(**extra):
    return {
        "@context": "https://schema.org", "@type": "Product", "name": "Mug",
        "image": "https://shop.example/mug.jpg", "description": "A mug.",
        "offers": {"@type": "Offer", "price": 12, "priceCurrency": "EUR",
                   "availability": "https://schema.org/InStock"}, **extra,
    }


def rules(payload):
    return {f["rule"]: f["severity"] for f in validate(payload)["findings"]}


@pytest.mark.parametrize("extra", [
    {"isRelatedTo": NAMED},
    {"isSimilarTo": [NAMED, NAMED]},
    {"isAccessoryOrSparePartFor": NAMED},
    {"isConsumableFor": NAMED},
    {"review": {"@type": "Review", "author": "A. Reader", "itemReviewed": NAMED}},
])
def test_mentioned_product_is_not_judged_as_a_listing(extra):
    result = validate(full(**extra))
    assert result["ok"] is True, result["findings"]
    # Not checked is said, never shown as a silent pass.
    assert rules(full(**extra))["related-product-not-checked"] == "Info"


def test_accessory_for_a_vehicle_is_not_a_retired_type():
    payload = full(isAccessoryOrSparePartFor={"@type": "Vehicle", "name": "Van"})
    assert validate(payload)["ok"] is True
    assert "deprecated-type" not in rules(payload)


def test_vehicle_listing_is_still_a_retired_type():
    assert rules([full(), {"@type": "VehicleListing"}])["deprecated-type"] == "Critical"


@pytest.mark.parametrize("payload", [
    NAMED,
    {"@type": "WebPage", "mainEntity": NAMED},
    {"@context": "https://schema.org", "@graph": [full(), NAMED]},
    {"@type": "ItemList", "itemListElement": [{"@type": "ListItem", "position": 1, "item": NAMED}]},
    {"@type": "ProductGroup", "name": "Mugs", "hasVariant": [full(), NAMED]},
])
def test_listed_product_is_still_judged(payload):
    found = rules(payload)
    assert found["missing-product-image"] == "High" and found["missing-product-offers"] == "High"
    assert "related-product-not-checked" not in found


def test_a_review_page_is_not_judged_as_a_shop_listing():
    payload = {"@type": "Review", "author": "A. Reader", "itemReviewed": NAMED}
    assert validate(payload)["ok"] is True
    assert rules(payload) == {"related-product-not-checked": "Info"}
    assert rules({"@type": "WebPage"})["missing-product"] == "High"


def test_the_main_product_is_still_judged_beside_a_related_one():
    found = rules({**NAMED, "isRelatedTo": full()})
    assert found["missing-product-image"] == "High"
