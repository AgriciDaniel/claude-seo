# Google Search Console Performance Report

**Property:** {property}
**Date Range:** {start_date} to {end_date}
**Search Type:** {search_type}
**Scope:** {scope}

Write "not reported" where position is null (generative AI, Discover, Google News). Those exports
have no queries either: leave out "Top Queries" and "Quick Wins" and never call pages queries.

## Summary

| Metric | Value |
|--------|-------|
| Total Clicks | {total_clicks} |
| Total Impressions | {total_impressions} |
| Average CTR | {avg_ctr}% |
| Average Position | {avg_position} |

## Top Queries

| # | Query | Clicks | Impressions | CTR | Position |
|---|-------|--------|-------------|-----|----------|
{queries_table}

## Top Pages

| # | Page | Clicks | Impressions | CTR | Position |
|---|------|--------|-------------|-----|----------|
{pages_table}

## Quick Wins (Position 4-10, High Impressions)

These queries rank on page 1 but below position 3. A small ranking improvement could yield significant traffic gains.

| Query | Position | Impressions | Clicks | CTR | Opportunity |
|-------|----------|-------------|--------|-----|-------------|
{quick_wins_table}

## Device Breakdown

| Device | Clicks | Impressions | CTR | Position |
|--------|--------|-------------|-----|----------|
{device_table}

---
*Data freshness: Search Analytics has a 2-3 day lag. Data available for ~16 months.*
*{data_warnings}* (every `warnings` entry of the script output, or "No known data errors in this period.")
*Generated {timestamp} via Google Search Console API.*
