# UCP: Universal Commerce Protocol

**Contents:** Versions; Where Google uses it; How a shop joins; The profile at `/.well-known/ucp`; What to audit; Related protocols

UCP is an open standard that Google developed with Shopify, Etsy, Wayfair, Target
and Walmart. AI agents use it to find a shop's capabilities and check out without a
custom integration. The shop stays merchant of record. UCP works with A2A, AP2 and
MCP. It is not a payment processor, not a replacement for Merchant Center feeds, and
Google has not called it a ranking factor.

Facts checked 2026-12-22. Primary sources:
[Google's merchant guide](https://developers.google.com/merchant/ucp),
[its update log](https://developers.google.com/merchant/ucp/latest-updates) and
[the specification](https://ucp.dev/latest/specification/overview/).

## Versions

Versions are dates; a literal `"1.0"` is not a UCP release. The latest release is
**2026-08-25**. Google's checkout guides cover **2026-04-08** and 2026-01-23; its
grocery guide uses 2026-08-25. Older versions belong in `supported_versions`.

## Where Google uses it

- **Universal Cart** launched in the US on 2026-10-15, in Google Search and the
  Gemini app ([Google](https://blog.google/products-and-platforms/products/shopping/universal-cart-launch/)).
- **UCP checkout** works in the Gemini app, AI Mode and organic product listings on
  Search. In the week of 2026-12-10 it began general rollout in YouTube Ads in the
  US. Shopify is extending it to all eligible merchants in the US, Canada and
  Australia ([Google](https://blog.google/products-and-platforms/products/shopping/ucp-checkout-expansion/)).
- **Lodging and Food** are the next verticals, by waitlist.
- Not confirmed: Universal Cart in YouTube or Gmail.

## How a shop joins

1. **Platform:** Shopify, BigCommerce, Salesforce and Stripe have integrations;
   Google announced PayPal and WooCommerce as next. Ask the platform first.
2. **Integration hub in Merchant Center:** rolling out gradually in the US, with
   Australia and Canada announced for early 2027. It tests endpoints and reports status
   ([hub](https://developers.google.com/merchant/ucp/guides/merchant-center/overview), page dated 2026-11-17).
3. **Direct API with the interest form or waitlist** on Google's merchant guide, for
   everyone else.

Two checkout types exist: **native** (default) and **embedded** (an iframe, for
approved merchants).

Merchant Center must also have
([account setup](https://developers.google.com/merchant/ucp/guides/overview/merchant-center), page dated 2026-12-11):

- Products approved for free listings.
- A return policy with cost, window and a link to the full policy.
- At least one customer support contact: page, email or phone.
- `native_commerce(checkout_eligibility)` set to TRUE for each product. Missing means
  FALSE. Cart transfer works the other way: products are included unless
  `native_commerce(cart_eligibility)` is FALSE. Send both flags in every upload.
- No excluded products, for example subscriptions, personalized, used, refurbished,
  final sale, pre-order, age-restricted or digital goods.

## The profile at `/.well-known/ucp`

```json
{
  "ucp": {
    "version": "2026-08-25",
    "supported_versions": {"2026-04-08": "https://shop.example/.well-known/ucp/2026-04-08"},
    "services": {
      "dev.ucp.shopping": [
        {"version": "2026-08-25", "spec": "https://ucp.dev/2026-08-25/specification/overview/",
         "transport": "mcp", "endpoint": "https://shop.example/api/ucp/mcp",
         "schema": "https://ucp.dev/2026-08-25/services/shopping/mcp.openrpc.json"}
      ]
    },
    "capabilities": {
      "dev.ucp.shopping.checkout": [
        {"version": "2026-08-25",
         "spec": "https://ucp.dev/2026-08-25/specification/shopping/checkout/",
         "schema": "https://ucp.dev/2026-08-25/schemas/shopping/checkout.json"}
      ]
    },
    "payment_handlers": {}
  }
}
```

- `version`, `services` and `payment_handlers` are required, the last two even when
  empty. A shop that takes payments lists its handlers, such as Google Pay.
- A capability needs `version`, `spec` and `schema`. A service also needs a
  `transport` (`rest`, `mcp`, `a2a` or `embedded`) and usually an `endpoint`.
- Since release 2026-08-25 every `dev.ucp.*` entry has the same version as
  `ucp.version`; older versions belong only in `supported_versions`
  ([spec](https://ucp.dev/2026-08-25/specification/overview/), read 2026-12-23). The
  script reports `version-differs-from-profile`. Vendor entries keep their own version.
- Public signing keys go in a top-level `keys[]` array, beside `ucp`.
- Serve it over HTTPS, public, **without any redirect**, with
  `Cache-Control: public, max-age=60` or longer.

`ucp_check.py` holds the capability names of the releases. Common ones are
`dev.ucp.shopping.checkout`, `.cart`, `.fulfillment`, `.discount`, `.order` and
`dev.ucp.common.loyalty`. Vendors add names under their own domain, so an unknown
name is something to look up, not an error.

## What to audit

1. Does the profile answer with 200 and valid JSON? `profile-redirects` means that
   no platform can use it at that address: check the store's main host next.
2. Structural issues, version and cache header, from the script.
3. Declared capabilities. Missing ones are opportunities.
4. Service endpoints, with `--probe-endpoints`: HTTPS and no 5xx.
5. The Merchant Center list above. Without account access, report it as not checked.
6. Firewall rules: `${CLAUDE_PLUGIN_ROOT}/skills/seo-agentic/references/access-policy.md`
   lists Google's UCP agents. Google does not retry a blocked checkout call.

A missing profile is never a critical failure:

| Shop | Advice |
|---|---|
| On Merchant Center | Recommend UCP as an opportunity, by the first route that fits |
| Not on Merchant Center | Merchant Center first |
| Informational or B2B site | Skip. For hotels and restaurants, mention the waitlist |

## Related protocols

- **AP2** proves that the buyer agreed to a payment. v0.2 is the current release.
  Google contributed AP2 and Mastercard contributed Verifiable Intent to the FIDO
  Alliance on 2026-04-28 ([FIDO](https://fidoalliance.org/fido-alliance-to-develop-standards-for-trusted-ai-agent-interactions/),
  [AP2](https://ap2-protocol.org/)). In UCP it is
  `dev.ucp.common.payment.ap2_mandate` (`dev.ucp.shopping.ap2_mandate` up to 2026-04-08).
- **ChatGPT:** ChatGPT Wallet pays on the shop's existing checkout page and needs no
  integration ([OpenAI](https://developers.openai.com/commerce/guides/accept-payments)).
  So a working checkout that does not block its browser matters more than ACP, which is an
  optional beta (latest version 2026-04-17).
- **Shopify stores:** agentic storefronts are on by default for eligible stores and
  cover ChatGPT, Google, Microsoft Copilot and Meta, each with its own requirements
  ([Shopify](https://help.shopify.com/en/manual/online-sales-channels/agentic-storefronts)).

Check again when a new UCP release appears, or by 2027-02-01 for the hub rollout.
