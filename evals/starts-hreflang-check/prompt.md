---
description: A question about language versions starts seo-hreflang and finds the missing return link
tags: [trigger]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

Our German visitors keep landing on the English page. These are the language link tags in the two pages. What is wrong, and what are the full corrected tags for both, with a fallback for visitors from other countries? Please work from this text only.

https://shop.example/en/
```html
<link rel="alternate" hreflang="en" href="https://shop.example/en/">
<link rel="alternate" hreflang="de" href="https://shop.example/de/">
```

https://shop.example/de/
```html
<link rel="alternate" hreflang="de" href="https://shop.example/de/">
```
