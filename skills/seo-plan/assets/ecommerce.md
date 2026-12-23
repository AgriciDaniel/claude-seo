<!-- Updated: 2026-12-22 -->
# E-commerce SEO Strategy Template

## Industry Characteristics

- High transaction intent
- Product comparison behavior
- Price sensitivity
- Visual-first decision making
- Seasonal demand patterns
- Competitive marketplace listings

## Recommended Site Architecture

```
/
├── Home
├── /collections (or /categories)
│   ├── /category-1
│   │   ├── /subcategory-1
│   │   └── ...
│   ├── /category-2
│   └── ...
├── /products
│   ├── /product-1
│   ├── /product-2
│   └── ...
├── /brands
│   ├── /brand-1
│   └── ...
├── /sale (or /deals)
├── /new-arrivals
├── /best-sellers
├── /gift-guide
├── /blog
│   ├── /buying-guides
│   ├── /how-to
│   └── /trends
├── /about
├── /contact
├── /shipping
├── /returns
└── /faq
```

## Schema Recommendations

| Page Type | Schema Types |
|-----------|-------------|
| Product Page | Product, Offer, AggregateRating, Review, BreadcrumbList |
| Category Page | CollectionPage, ItemList, BreadcrumbList |
| Brand Page | Brand, Organization |
| Blog | Article, BlogPosting |

### Additional E-commerce Schema

- **ProductGroup**: Use for products with variants (size, color). Wraps individual Product entries with `variesBy` and `hasVariant` properties. See `schema/templates.json`.
- **Certification**: `hasCertification` for EU energy labels (EPREL) and vehicle CO2 classes. Google does not use other certificates.
- **Shipping and returns**: set them once for the shop, under Organization, in Merchant Center or in Search Console. Use `OfferShippingDetails` and `hasMerchantReturnPolicy` on an Offer only for exceptions.
- **Images**: at least 500 x 500 pixels for Merchant Center from 2027-01-31.
- Field rules, dates and the feed checklist: `${CLAUDE_PLUGIN_ROOT}/skills/seo-ecommerce/references/product-rules.md`.

> **Google Merchant Center Free Listings:** Products can appear in Google Shopping for free. Ensure a purchase page and Product structured data in the initial server-rendered HTML (not JavaScript-injected): Product with `name`, `image`, and `offers`; Offer with a `price` greater than zero and `priceCurrency`, plus `availability` and `url`.

> **JS Rendering Note:** Product structured data should be in initial server-rendered HTML: not dynamically injected via JavaScript (per December 2025 Google JS SEO guidance).

### Product Schema Example
```json
{
  "@context": "https://schema.org",
  "@type": "Product",
  "name": "Product Name",
  "image": ["https://example.com/product.jpg"],
  "description": "Product description",
  "sku": "SKU123",
  "brand": {
    "@type": "Brand",
    "name": "Brand Name"
  },
  "offers": {
    "@type": "Offer",
    "price": "99.99",
    "priceCurrency": "USD",
    "availability": "https://schema.org/InStock",
    "url": "https://example.com/product"
  },
  "aggregateRating": {
    "@type": "AggregateRating",
    "ratingValue": "4.5",
    "reviewCount": "42"
  }
}
```

## Content Requirements

Planning lengths, which are not minimums: `${CLAUDE_PLUGIN_ROOT}/skills/seo/references/quality-gates.md`.

### Product Pages
- Unique product descriptions (not manufacturer copy)
- Feature highlights
- Use cases / who it's for
- Specifications table
- Size/fit guide (for apparel)
- Care instructions
- Customer reviews

### Category Pages
- Category introduction
- Buying guide excerpt
- Featured products
- Subcategory links
- Filter/sort options

## Technical Considerations

### Pagination
- Link pages with crawlable `<a href>` links (no `nofollow`), and link every page back to page 1
- Give each paginated page a self-referencing canonical (do not canonicalize page 2+ to page 1)
- Google no longer uses rel="next"/rel="prev" (fine to keep for other engines, not required)
- Use a unique URL per page (e.g. `?page=2`), never `#` fragments; load-more and infinite scroll need paginated URLs behind them
- Keep filter and sort variants out of the index (noindex or robots.txt), not the pagination itself

### Faceted Navigation
- Noindex filter combinations that create duplicate content
- Use canonical tags appropriately
- Ensure popular filters are indexable

### Product Variations
- Single URL for parent product with variants
- Or separate URLs with canonical to parent
- Structured data for all variants

## Content Priorities

### High Priority
1. Category pages (top level)
2. Best-selling product pages
3. Homepage
4. Buying guides for main categories

### Medium Priority
1. Subcategory pages
2. Brand pages
3. Comparison content
4. Seasonal landing pages

### Blog Topics
- Buying guides ("How to Choose...")
- Product comparisons
- Trend reports
- Use cases and inspiration
- Care and maintenance guides

## Key Metrics to Track

- Revenue from organic search
- Product page rankings
- Category page rankings
- Click-through rate (rich results)
- Average order value from organic

## Generative Engine Optimization (GEO) for E-commerce

AI search platforms increasingly answer product queries directly. Optimize for AI citation:

- [ ] Include clear product specifications, dimensions, materials in structured format
- [ ] Use ProductGroup schema for variant products
- [ ] Provide original product photography with descriptive alt text
- [ ] Include genuine customer review content (AggregateRating schema)
- [ ] Maintain consistent product entity data across all platforms (site, Amazon, Merchant Center)
- [ ] Structure comparison content with clear feature tables AI can parse
- [ ] Consider a UCP profile once Merchant Center is in place (`/seo ecommerce <url>` checks it)
- [ ] Add detailed FAQ content for common product questions
