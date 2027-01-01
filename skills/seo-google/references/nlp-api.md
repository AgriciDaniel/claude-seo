# Google Cloud Natural Language API Reference

Use NLP analysis as an internal diagnostic for entity coverage, content sentiment, and topic classification. Do not present it as Google's E-E-A-T score, a ranking factor, or a proxy for numeric E-E-A-T weights.

## Endpoint

Entities use `POST https://language.googleapis.com/v1/documents:analyzeEntities`.
Sentiment, classification, and moderation use
`POST https://language.googleapis.com/v2/documents:annotateText`.

Send the API key in the `X-Goog-Api-Key` header, not in the URL.

## Language

`nlp_analyze.py` sends no language by default, so the API detects it and the
JSON `language` field reports the detected code. Pass `--language <code>`
(BCP-47, e.g. `en`, `pt-BR`, `zh-Hant`) to override detection. The v1 entity
call takes the code as `document.language`, the v2 call as
`document.languageCode`. Language support differs per feature, so an
unsupported language returns an API error for that feature.

## Features

| Feature | What It Does | SEO Use |
|---------|-------------|---------|
| `extractEntities` | Extract people, orgs, places, events with salience scores | Topic coverage depth, entity optimization |
| `extractDocumentSentiment` | Document + sentence-level sentiment score/magnitude | Content tone assessment |
| `classifyText` | Map content to 1,091 Google categories (v2 model, 11 languages; [release notes](https://docs.cloud.google.com/natural-language/docs/release-notes), read 2026-12-23) | Topic relevance verification |
| `moderateText` | Content safety/moderation categories | Content quality flags |

## Entity Types

PERSON, LOCATION, ORGANIZATION, EVENT, WORK_OF_ART, CONSUMER_GOOD, OTHER, PHONE_NUMBER, ADDRESS, DATE, NUMBER, PRICE

Each entity includes:
- `name`: Entity text
- `type`: Entity type
- `salience`: Importance score (0-1, higher = more relevant)
- `sentiment`: only from `analyzeEntitySentiment`, which the script does not call, so it is `null`
- `metadata`: Wikipedia URL, MID (Knowledge Graph ID)
- `mentions`: Occurrences in the text

## Sentiment Scoring

- **Score**: -1.0 (negative) to +1.0 (positive)
- **Magnitude**: 0 to infinity (emotional intensity, higher = more emotional)
- Neutral content: score ~0, low magnitude
- Mixed content: score ~0, HIGH magnitude (both positive and negative)

## Pricing

| Feature | Free/month | One unit |
|---------|-----------|----------|
| Entity Analysis | 5,000 units | 1,000 characters |
| Sentiment Analysis | 5,000 units | 1,000 characters |
| Content Classification | 30,000 units | 1,000 characters |
| Text Moderation | 50,000 units | **100 characters** |

Each request is rounded up to a full unit, per feature. Prices above the free tier: https://cloud.google.com/products/natural-language/pricing (checked 2026-12-23). The page prints $1.00 under "Price per 1,000-character unit". The script takes that as the price of 1,000 units, because the same table had $0.0010 in [April 2026](https://web.archive.org/web/20260411060652/https://cloud.google.com/natural-language/pricing). Name this doubt when you give a price.

**Text size:** the API accepts 1,000,000 bytes per request and ignores tokens above 100,000 (https://docs.cloud.google.com/natural-language/quotas, checked 2026-12-22). `nlp_analyze.py` sends only the first 100,000 characters to limit cost. That is the script's own cap, so say that a longer page was analyzed in part.

## Enable the API

1. Go to [console.cloud.google.com/apis/library](https://console.cloud.google.com/apis/library)
2. Search for "Cloud Natural Language API"
3. Click Enable
4. **Billing must be enabled** on the project (free tier still applies)

Uses the same API key as PSI/CrUX, if its API restrictions include the Cloud Natural Language API.
