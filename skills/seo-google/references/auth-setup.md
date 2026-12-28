# Google API Authentication Setup

**Contents:** Step 1: Create a Google Cloud Project; Step 2: Enable APIs; Step 3: Create an API Key; Step 4: Create a Service Account; Step 5: Grant Search Console Access; Step 6: Grant GA4 Access; Step 7: Create Config File; Step 8: Verify Setup; Per-Project Profiles; Environment Variable Alternatives; gcloud Sign-In (Search Console Only); OAuth Scopes Used; Troubleshooting

These credential types serve different APIs:

| Type | Used By | Cost |
|------|---------|------|
| **API Key** | PageSpeed Insights, CrUX, CrUX History, YouTube, Natural Language, Knowledge Graph, Web Risk | Free tier |
| **Service Account** | Search Console, Indexing API, GA4 | Free |
| **OAuth sign-in** | Search Console, GA4; Indexing API and Google Ads on request | Free |
| **gcloud sign-in** | Search Console only | Free |

## Step 1: Create a Google Cloud Project

1. Go to [console.cloud.google.com](https://console.cloud.google.com)
2. Click **Select a project** > **New Project**
3. Name it (e.g., "Claude SEO") and note the project ID
4. Select the project after creation

## Step 2: Enable APIs

Navigate to **APIs & Services > Library** and enable:

| API | Required For |
|-----|-------------|
| Google Search Console API | GSC Search Analytics, URL Inspection, Sitemaps |
| PageSpeed Insights API | PSI Lighthouse lab data |
| Chrome UX Report API | CrUX field data + History |
| Web Search Indexing API | Indexing API v3 |
| Google Analytics Data API | GA4 organic traffic |
| Knowledge Graph Search API | `entity` (optional) |
| YouTube Data API v3 | `youtube` (optional) |
| Cloud Natural Language API | `nlp`, `entities` (optional, needs billing) |
| Web Risk API | `safety` (optional, needs billing) |
| Google Ads API | `keywords`, `volume` (optional, see `keyword-planner-api.md`) |

## Step 3: Create an API Key

1. **APIs & Services > Credentials > Create Credentials > API key**
2. Click **Restrict key**:
   - Under **API restrictions**, select: PageSpeed Insights API, Chrome UX Report API, and each optional API you enabled that uses the key (YouTube Data API v3, Cloud Natural Language API, Knowledge Graph Search API, Web Risk API). A restricted key cannot call an API that is not selected
3. Copy the generated API key and store it securely

## Step 4: Create a Service Account

1. **IAM & Admin > Service Accounts > Create Service Account**
2. Name: `claude-seo` (or similar)
3. Skip optional permissions steps
4. Click on the created service account > **Keys > Add Key > Create new key > JSON**
5. Download the JSON file and store it securely (e.g., `~/.config/claude-seo/service_account.json`)

The JSON file has `"type": "service_account"`, a `project_id`, a `private_key` and a
`client_email`. The `client_email` field is what you add to GSC and GA4.

## Step 5: Grant Search Console Access

1. Go to [Google Search Console](https://search.google.com/search-console)
2. Select your property
3. **Settings > Users and permissions > Add user**
4. Paste the service account `client_email`
5. Set permission level:
   - **Full** for read-only (Search Analytics, URL Inspection, Sitemaps)
   - **Owner** if you also need the Indexing API

## Step 6: Grant GA4 Access

1. Go to [Google Analytics](https://analytics.google.com)
2. **Admin > Property Access Management > Add users** (the + icon)
3. Paste the service account `client_email`
4. Set role: **Viewer** (minimum for read-only reporting)
5. Note the numeric property ID from **Admin > Property Details** (e.g., `123456789`)

## Step 7: Create Config File

```bash
mkdir -p ~/.config/claude-seo
```

Save to `google-api.json` in the directory that `google_auth.py --check` prints
(`~/.config/claude-seo/` by default, see Per-Project Profiles):

```json
{
  "service_account_path": "~/.config/claude-seo/service_account.json",
  "api_key": "<GOOGLE_API_KEY>",
  "default_property": "sc-domain:example.com",
  "ga4_property_id": "properties/123456789",
  "sites": {
    "example.com": {"gsc_property": "sc-domain:example.com", "ga4_property_id": "properties/123456789"},
    "client.example": {"gsc_property": "sc-domain:client.example", "ga4_property_id": "properties/987654321"}
  }
}
```

For site audits, pass `--domain <audited-domain>` (a host or site URL, never a property) to
`gsc_query.py` and `ga4_report.py`; `gsc_inspect.py` accepts the same flag (or derives the host from
a single inspected URL). `sites` keys are hostnames and map to that site's properties. A key matches
its host with or without `www.`, and an entry whose `gsc_property` is `sc-domain:D` also covers
subdomains of D (`shop.example.com`, never `notexample.com`). If no entry matches, a legacy global
property is usable only when its GSC domain matches the requested domain; otherwise the script fails
closed rather than querying another site's data. Keep explicit `--property` / `--site-url` for
intentional direct property queries outside a domain-specific audit.

With neither flag, `gsc_query.py` and `ga4_report.py` use the global default
and name it on stderr and in the JSON `property` field. Once a `sites` mapping
exists they exit instead and ask for `--domain` or `--property`. An empty flag
value (`--domain ""`) is always an error.

### Property URL Formats

| Format | Example | When to Use |
|--------|---------|-------------|
| Domain property | `sc-domain:example.com` | Covers all URLs on the domain (recommended) |
| URL-prefix property | `https://example.com/` | Covers only that specific prefix |

## Step 8: Verify Setup

```bash
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run google_auth.py --check
```

Expected output at Tier 2 (full):
```
Credential Tier: 2 -- Full (API key + Service Account + GA4)

  [OK] PageSpeed Insights v5
  ... one line per service, [MISSING] with the reason when something is not set up
```

## Per-Project Profiles

To give a project its own Google account and properties, set
`CLAUDE_SEO_PROFILE_DIR` in its `.claude/settings.local.json`:

```json
{"env": {"CLAUDE_SEO_PROFILE_DIR": "~/.config/claude-seo/profiles/project-xyz"}}
```

The scripts then read and write `google-api.json`, `oauth-token.json`, `backlinks-api.json` and
`matomo.json` only there, with no fallback to `~/.config/claude-seo/`, so copy the shared `api_key`
or set `GOOGLE_API_KEY`. The path must be absolute or start with `~/`, and must not be `/` or the
home directory. Keep it outside any git repository, because it holds API keys and the OAuth token.
The scripts warn on stderr when it is inside a git work tree.

The gcloud sign-in lives outside the profile; set `CLOUDSDK_CONFIG` there too for a per-project one.

## Environment Variable Alternatives

Instead of (or in addition to) the config file:

| Variable | Purpose |
|----------|---------|
| `GOOGLE_API_KEY` | API key for PSI/CrUX |
| `GOOGLE_APPLICATION_CREDENTIALS` | Path to service account JSON |
| `GA4_PROPERTY_ID` | GA4 property (e.g., `properties/123456789`) |
| `GSC_PROPERTY` | Default GSC property (e.g., `sc-domain:example.com`) |

## gcloud Sign-In (Search Console Only)

For properties you own, without a service account:

```bash
gcloud auth application-default login --client-id-file=/path/to/client_secret.json \
  --scopes=https://www.googleapis.com/auth/webmasters.readonly,https://www.googleapis.com/auth/cloud-platform
```

Use an OAuth client ID of the desktop app type from your own project: without one, Google may block the sign-in for a scope outside Google Cloud (https://docs.cloud.google.com/docs/authentication/troubleshoot-adc, checked 2026-12-22). Set `CLAUDE_SEO_GOOGLE_AUTH=adc` if another sign-in is configured too. It counts as Tier 1 without GA4 and the Indexing API, because its file does not record the granted scopes.

## OAuth Scopes Used

The OAuth sign-in is read-only by default. The Indexing API and Google Ads
scopes are granted only when you ask for them.

| Scope | APIs | Requested by |
|-------|------|--------------|
| `https://www.googleapis.com/auth/webmasters.readonly` | GSC (read) | `--auth` (default) |
| `https://www.googleapis.com/auth/analytics.readonly` | GA4 (read) | `--auth` (default) |
| `https://www.googleapis.com/auth/indexing` | Indexing API | `--auth --indexing` only |
| `https://www.googleapis.com/auth/adwords` | Google Ads API (Keyword Planner) | `--auth --ads` only |

```bash
# Read-only sign-in. Add --indexing, --ads, or both, for the optional scopes.
"${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run google_auth.py --auth --creds /path/to/client_secret.json
```

A new sign-in replaces the saved token, so pass every optional flag you need each time. A token saved
by an earlier version keeps its scopes. A service account asks only for the scope of the API it calls. While the consent screen of your Google Cloud project is "External" with the publishing status "Testing", the sign-in ends after 7 days and you sign in again ([Google](https://developers.google.com/identity/protocols/oauth2), read 2026-12-23). Google names this limit only for that status. A service account has no such limit.

## Troubleshooting

| Error | Fix |
|-------|-----|
| `403 Forbidden` on GSC | Service account email not added to GSC property, or wrong permission level |
| `403 Forbidden` on GA4 | Service account email not added to GA4 property as Viewer |
| `404 Not Found` on GSC | Wrong property URL format. Use `sc-domain:` or include trailing slash for URL-prefix |
| `404 Not Found` on CrUX | Site has insufficient Chrome traffic. Not a credentials issue. |
| Indexing or Google Ads scope missing | Sign in again with `--indexing` or `--ads` (see above) |
| `429 Rate Limit` | Wait and retry. See rate-limits-quotas.md for per-API limits |
| `API not enabled` | Enable the specific API in GCP Console > APIs & Services > Library |
