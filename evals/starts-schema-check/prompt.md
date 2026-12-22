---
description: A question about Product markup starts seo-schema and finds the missing price
tags: [trigger]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

Will this product page get a rich result in Google? Here is the structured data that is on it. I cannot open the site from here, so work from this text only.

```html
<script type="application/ld+json">
{"@context": "https://schema.org", "@type": "Product", "name": "Oak desk lamp",
 "image": "https://shop.example/lamp.jpg",
 "offers": {"@type": "Offer", "priceCurrency": "EUR", "availability": "https://schema.org/InStock"}}
</script>
```
