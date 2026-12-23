# DataForSEO Merchant API reference

Checked 2026-12-22 against DataForSEO's docs (pages modified 2026-07-29).

**Prices** are only in
`${CLAUDE_PLUGIN_ROOT}/skills/seo-dataforseo/references/cost-tiers.md`. Our script uses
the standard queue. Google Shopping has no live mode; the priority queue costs twice
the standard price.

## Requests

| | Google Shopping products | Google Shopping sellers | Amazon products |
|---|---|---|---|
| Cost key | `merchant_google_products_search` | `merchant_google_sellers_search` | `merchant_amazon_products_search` |
| Looks up | A keyword | **One product**, not a keyword | A keyword |
| Required | `keyword` | One of `product_id`, `data_docid`, `gid`; all three together work best | `keyword` |
| `depth` (API) | Default 40, maximum 120 | Default 10, maximum 200 | Default 100, maximum 700 |
| `sort_by` | `review_score`, `price_low_to_high`, `price_high_to_low` | none | `relevance`, `price_low_to_high`, `price_high_to_low`, `featured`, `avg_customer_review`, `newest_arrival` |
| `price_min`, `price_max` | Whole numbers | none | Whole numbers |

All three take `location_code` (2840 is the US) and `language_code`. Amazon language
codes include the region, such as `en_US`. Billing goes by block of results, so a depth
above one block costs more.

Take the seller ids from a product search first:

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run dataforseo_merchant.py search "<keyword>" --marketplace google
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run dataforseo_merchant.py sellers --product-id <id> --data-docid <id> --gid <id>
```

Docs: [products](https://docs.dataforseo.com/v3/merchant/google/products/task_post/),
[sellers](https://docs.dataforseo.com/v3/merchant/google/sellers/task_post/),
[Amazon](https://docs.dataforseo.com/v3/merchant/amazon/products/task_post/).

## Output fields

- **search:** `marketplace`, `title`, `price`, `currency`, `seller`, `rating` (0 to 5),
  `reviews_count`, `url`, `image_url`, `availability`, and the ids for a sellers lookup.
- **sellers:** `seller_name`, `seller_rating`, `seller_reviews_count`, `price`,
  `delivery_info`, `url`, `availability`.
- `availability` is `in_stock`, `out_of_stock`, `preorder`, `limited_stock`,
  `backordered`, `on_display_to_order` or `unknown`. `unknown` is not "out of stock".
- A missing rating or review count is shown as 0. Do not report it as a bad rating.
- Compare prices only within one currency.

For a raw DataForSEO response saved to a file (adds `asin` and `is_prime` for Amazon):

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run dataforseo_normalize.py results.json --module merchant
```

## Task pattern and limits

The script posts a task, then asks for the result with growing pauses for about 11
minutes. DataForSEO says a standard task can take up to 45 minutes, so `poll_timeout`
can happen. It means "not ready", not "no results". Posting the task again costs again.

DataForSEO allows 10,000 API calls per minute and 100 tasks per POST.
