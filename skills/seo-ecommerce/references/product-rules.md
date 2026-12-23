# Product markup, image and feed rules

The one home for these facts. All sources opened 2026-12-22.

## Image size

| Surface | Minimum | Notes |
|---|---|---|
| Google Search, Product markup | 50,000 pixels (width x height), several images in 16x9, 4x3 and 1x1 | A recommendation "for best results", not a size gate. [Merchant listing](https://developers.google.com/search/docs/appearance/structured-data/merchant-listing), page dated 2026-09-08 |
| Merchant Center: Shopping ads and free listings | 500 x 500 pixels, every category | Warnings since 2026-04-14, enforced from **2027-01-31**. Google recommends 1500 x 1500 or more. At most 64 megapixels and 16 MB. [Specification update](https://support.google.com/merchants/answer/16989427), [image link](https://support.google.com/merchants/answer/6324350) |

Always say which surface a size problem affects. A 400 x 400 image passes the
Search minimum and fails the Merchant Center one. Google may enlarge some small
images itself and marks them in "Needs attention".

## AI-generated product content (Merchant Center)

- Every image made with generative AI must carry IPTC `DigitalSourceType` with
  `TrainedAlgorithmicMedia`. Never strip the label when converting or resizing.
  Google says to keep `CompositeSynthetic` and `AlgorithmicMedia` labels too.
- AI-written titles and descriptions go in `structured_title` and
  `structured_description` with `digital_source_type` set to
  `trained_algorithmic_media`.
- Source: https://support.google.com/merchants/answer/14743464

## Product markup for merchant listings

`schema_ecommerce_validate.py` checks the rows marked with a star.

| Level | Required | Recommended |
|---|---|---|
| Product | `name`\*, `image`\*, `offers`\* as `Offer`, not `AggregateOffer`\* | `description`\*, `brand.name`, `sku`, `gtin`/`mpn`, `aggregateRating`, `review`, `color`, `size`, `material`, `category` |
| Offer | Active price greater than zero\* and its `priceCurrency`\*, on the Offer or in `priceSpecification` | `availability`\*, `url`, `itemCondition`, `shippingDetails`\*, `hasMerchantReturnPolicy`\*, `validFrom`, `validThrough` or `priceValidUntil` |
| Return policy, if given | `applicableCountry`\* and `returnPolicyCategory`\*; `merchantReturnDays`\* for a finite window | `returnFees`, `returnMethod` |
| Shipping, if given | `shippingRate`\*, `shippingDestination`\*, `deliveryTime`\* | |
| Certification, if given | `name` and `issuedBy` | `certificationIdentification` (required for EU energy labels) |

- **Price:** a plain number such as `39.99`, no currency symbol or thousands
  separator. `priceCurrency` is a three-letter code in capitals, such as `EUR`. The
  validator reports both as High when they break this. A specification with `priceType` is the old, struck-through price
  and one with `validForMemberTier` is a member price; neither is the active price.
- **Return and shipping policies:** Google recommends one shop-wide policy under
  `Organization`. An Offer then only points to it, with
  `"hasMerchantReturnPolicy": {"@id": "..."}` or `shippingDetails.hasShippingService`.
  Under `Organization`, `merchantReturnLink` alone is also a valid return policy
  and `returnPolicyCountry` is only recommended
  ([return policy](https://developers.google.com/search/docs/appearance/structured-data/return-policy)).
  Policies set in Merchant Center or Search Console override markup.
- **Loyalty:** `MemberProgram` with `hasTiers` goes under `Organization` or in
  Merchant Center, never on Product. The Offer marks the member price
  ([loyalty program](https://developers.google.com/search/docs/appearance/structured-data/loyalty-program)).
- **Certification:** Google supports the names `EPREL` (issuer `EC` or
  `European_Commission`), `Vehicle_CO2_Class` and
  `Vehicle_CO2_Class_Discharged_Battery` (issuer `ADEME` or `BMWK`). Energy Star,
  organic or safety certificates are valid schema.org without a Google effect. The
  older `hasEnergyConsumptionDetails` still works.
- **Adult products:** `hasAdultConsideration` is required for them; Google supports
  only `https://schema.org/SexualContentConsideration`.
- **Category:** text for your own product types; `CategoryCode` with Google's
  taxonomy URL and `codeValue` for Google Product Categories. Both can be mixed.
- **Availability:** one schema.org value, for example `https://schema.org/InStock`.
- **Ratings:** `aggregateRating` needs `ratingValue` and `reviewCount` or
  `ratingCount`.
- **Variants on several pages:** each page carries the full `ProductGroup` and its
  own variants, and links the others with only `url`
  ([product variants](https://developers.google.com/search/docs/appearance/structured-data/product-variants)).

## Merchant Center feed checklist

These need the shop's feed or Merchant Center. Without access, list them as
"not checked". Google promises no ranking effect for the optional ones.

| Attribute | Status | Use |
|---|---|---|
| `price`, `sale_price` | Keep equal to the page | A mismatch can switch off UCP checkout |
| `gtin`, or `mpn` with `brand` | Send when the maker assigned one | Product matching |
| `video_link` | Optional, serving since 2026-06-30 | Product videos |
| `question_and_answer`, `document_link`, `related_product`, `popularity_rank` | Optional, added May 2026 | Conversational attributes |
| `item_group_title`, `variant_option` | Optional, added May 2026 | Variant names; Google strongly recommends `variant_option` for UCP |
| `native_commerce(checkout_eligibility)` | Needed for UCP checkout, default FALSE | See `ucp-universal-commerce-protocol.md` |

Sources: [Merchant API updates](https://developers.google.com/merchant/api/latest-updates)
(page dated 2026-12-14), [specification update](https://support.google.com/merchants/answer/16989427),
[UCP account setup](https://developers.google.com/merchant/ucp/guides/overview/merchant-center)
(page dated 2026-12-11).
