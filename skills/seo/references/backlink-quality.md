# Backlink Quality Scoring Methodology

**Contents:** Toxic Link Indicators (30 Patterns); Anchor Text Mix by Industry (internal heuristic); Link Velocity Red Flags; Disavow Recommendations

## Toxic Link Indicators (30 Patterns)

### Definite Spam (auto-flag)
1. Link from domain with 10,000+ outbound links per page
2. Link from domain with no indexed pages in Google
3. Link from domain registered <30 days ago with 100+ outbound links
4. Exact-match anchor text from 5+ unrelated domains
5. Links from doorway pages (thin content, keyword-stuffed)
6. Links from hacked sites (pharma/casino injections)
7. Links from known link networks (check against known PBN lists)
8. Footer/sidebar site-wide links from unrelated domains
9. Links from auto-generated content (spun articles)
10. Links from domains with manual Google penalties

### Likely Spam (manual review)
11. Links from domains with >90% outbound link ratio
12. Foreign-language domains linking to English content (and vice versa)
13. Links from expired/auctioned domains repurposed for link building
14. Links from pages with >50 outbound links
15. Links from sites with no real traffic (parked domains)
16. Reciprocal link patterns across 10+ domains
17. Links from Web 2.0 properties with thin content
18. Links from article directories (EzineArticles, ArticleBase)
19. Links from low-quality guest post networks
20. Links from unrelated niches (e.g., pet site linking to SaaS)

### Potentially Problematic (monitor)
21. Links from social bookmarking sites at scale
22. Links from forum profiles (not discussions)
23. Links from press release syndication networks
24. Links from coupon/deal aggregators
25. Links from generic directories (not industry-specific)
26. Links with hidden/invisible anchor text
27. Links from pages with cloaked content
28. Links from sites with thin affiliate content
29. Links from comment sections without editorial context
30. Links from nofollow-only domains (Google treats nofollow as a [hint](https://developers.google.com/search/blog/2019/09/evolving-nofollow-new-ways-to-identify), not as zero value)

## Anchor Text Mix by Industry (internal heuristic)

These ranges are this plugin's own starting points. No published source stands
behind them, and Google gives no ratio. Compare with 2 or 3 competitors when you
have their data. A value outside the range is a reason to look at the links, never
a violation. What Google does name is behaviour, such as "links with optimized
anchor text in articles, guest posts, or press releases distributed on other
sites" ([spam policies](https://developers.google.com/search/docs/essentials/spam-policies),
checked 2026-12-22).

| Industry | Branded | URL | Generic | Exact Match | Partial Match |
|----------|---------|-----|---------|-------------|---------------|
| SaaS | 40-55% | 15-20% | 10-15% | 3-8% | 10-15% |
| E-commerce | 35-45% | 15-25% | 10-15% | 5-10% | 10-20% |
| Local Service | 45-60% | 10-15% | 15-20% | 5-10% | 5-10% |
| Publisher/Blog | 30-40% | 20-30% | 10-15% | 3-8% | 10-20% |
| Agency | 40-50% | 15-20% | 10-15% | 5-10% | 10-15% |

Review the links by hand when exact match is above 15% or branded is below 15%.

## Link Velocity Red Flags

| Pattern | Signal | Action |
|---------|--------|--------|
| 10x normal new links in 1 week | Unusual activity | Investigate the source. Not a reason to disavow by itself |
| 50%+ links lost in 1 month | Penalty or site issues | Check GSC for manual actions |
| Zero new links for 3+ months | Content not attracting links | Review content strategy |
| All new links from same TLD | Coordinated link building | Diversify sources |
| Spike from single country | Link network activity | Review geographic sources |

## Disavow Recommendations

**Default: do not disavow.** Google says most sites do not need the tool.
Recommend it only when **both** parts of Google's test are true:

1. The site has a considerable number of spammy, artificial or low-quality links, **and**
2. those links have caused a manual action, or likely will cause one.

Check part 1 in the link data and part 2 in Search Console > Manual actions. If
you cannot see that report, say so and ask the user; do not assume part 2.

A third-party spam score, a "toxic" share of the profile, a traffic drop or a
sudden spike of links is not a reason. Neither are nofollow links, low-authority
links or links Google likely ignores.

**Tell the user before they upload anything:**
- Used wrongly, the tool can harm the site's performance in Google Search.
- First try to get the links removed at the source. Disavow what is left.
- It does not support Domain properties. The upload needs a URL-prefix property.
- An upload replaces the existing list for that property. Download the current
  list first and add to it.
- Never upload for the user. Hand over the file and the reasons per domain.

Source: https://support.google.com/webmasters/answer/2648487 (checked 2026-12-22).

**Disavow file format:**
```
# Domains reviewed by hand for the disavow list
# Date: YYYY-MM-DD
# Total domains disavowed: X
domain:spamsite1.com
domain:linkfarm2.net
domain:pbn-network3.xyz
```
