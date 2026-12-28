<!-- Updated: 2026-12-22 -->
# Free Maps APIs for claude-seo

**Contents:** Source Key; Overpass API (Best Free Option for Competitor Discovery); Nominatim (Geocoding Only); Comparison Table

## Source Key

- **Docs**: Official API documentation for each service
- **Policy**: Official usage policies and terms

---

## Overpass API (Best Free Option for Competitor Discovery)

**Base URL:** `https://overpass-api.de/api/interpreter`
**Docs:** https://wiki.openstreetmap.org/wiki/Overpass_API
**License:** ODbL (attribution required: "Data from OpenStreetMap")

### Rate Limits

- Slot-based: ~2 concurrent queries per IP
- Guideline: ~10,000 requests/day, ~1 GB/day download
- Default timeout: 180 seconds, 512 MiB memory per query
- Use `[timeout:25]` for lighter queries

### Request

Write the query to a file with the Write tool, then send the file. Names from a
page never go into the shell command. The `User-Agent` is required: the server
refuses curl's own one with 406 (tested 2026-12-22).

```bash
curl -s -A "claude-seo" -o overpass.json -w '%{http_code}\n' \
  "https://overpass-api.de/api/interpreter" --data-urlencode "data@query.txt"
```

| Status | Meaning | Do |
|--------|---------|----|
| 200 | OK | Read `overpass.json`. An empty `elements` list means OSM has no match, not that there are no competitors |
| 406 | The server refuses this client | Stop. Do not retry and do not try another User-Agent |
| 429, 502, 504 | Busy | Wait 30 seconds, then 60, then stop |

After a stop, report competitor discovery as "Not checked (Overpass status
<code>)", never as zero competitors.

### Query Templates

**Restaurants within 5km radius:**
```
[out:json][timeout:25];nwr["amenity"="restaurant"](around:5000,LAT,LNG);out center tags;
```

**All businesses on a street:**
```
[out:json][timeout:25];nwr["addr:street"="STREET_NAME"]["addr:city"="CITY"]["name"];out center tags;
```

**Competitor POIs by category in bounding box:**
```
[out:json][timeout:25];nwr["amenity"="dentist"](SOUTH,WEST,NORTH,EAST);out center tags;
```

### Key OSM Tags for Local SEO

| Category | OSM Tag | Examples |
|----------|---------|---------|
| Food & Drink | `amenity=restaurant`, `amenity=cafe`, `amenity=fast_food` | Restaurants, cafes, takeaway |
| Healthcare | `amenity=dentist`, `amenity=doctors`, `amenity=pharmacy` | Dental, medical, pharmacy |
| Legal | `office=lawyer`, `office=notary` | Law firms, notaries |
| Home Services | `craft=plumber`, `craft=electrician`, `craft=hvac` | Trades, contractors |
| Retail | `shop=supermarket`, `shop=clothes`, `shop=car` | All retail types |
| Automotive | `shop=car`, `shop=car_repair`, `amenity=fuel` | Dealers, repair, gas |
| Hospitality | `tourism=hotel`, `tourism=motel`, `tourism=guest_house` | Accommodation |
| Financial | `amenity=bank`, `office=insurance`, `office=accountant` | Banks, insurance, accounting |

### Response Fields

Each element returns: `id`, `lat`/`lon` (nodes) or a `center` object (ways, with `out center`), `tags` object containing `name`, `phone`, `website`, `opening_hours`, `addr:street`, `addr:housenumber`, `addr:city`, `addr:postcode`, `cuisine`, `brand`, etc.

### Limitations

- No reviews, ratings, or popularity data
- No GBP-specific information
- Data quality varies by region (excellent in Europe, inconsistent elsewhere)
- Volunteer-contributed data; may be outdated
- OpenStreetMap is the only business listing source in the free tier: no aggregated POI dataset, place details or formatted addresses beyond the OSM `addr:*` tags
- Interactive tester: https://overpass-turbo.eu/

---

## Nominatim (Geocoding Only)

**Base URL:** `https://nominatim.openstreetmap.org`
**Docs:** https://nominatim.org/release-docs/latest/api/Overview/
**Policy:** https://operations.osmfoundation.org/policies/nominatim/
**License:** ODbL (attribution required: "Data from OpenStreetMap")

### Usage Rules (STRICT)

**Before the first call, show the user the policy link above and these limits.**
The policy (read 2026-12-22) says an LLM may suggest this service only if it
"prominently" points to the policy and explains its restrictions:

- At most **1 request per second**, one at a time, with a `User-Agent` that names the application
- Results **must be cached**; repeating the same query can get the client blocked
- **Forbidden:** auto-complete, reverse queries in a grid, and searching for complete lists. Never reverse geocode geo-grid points
- Bulk geocoding is discouraged. A small one-time batch may be fine with a single thread and caching
- Do not send personal or confidential data. Regular or commercial use needs another provider or an own server

If the user has the coordinates, use them and skip Nominatim.

### Forward Geocoding

Write the address to a file with the Write tool:

```bash
curl -sG -A "claude-seo" -o geocode.json -w '%{http_code}\n' \
  "https://nominatim.openstreetmap.org/search" \
  --data-urlencode "q@address.txt" -d format=jsonv2 -d addressdetails=1
```

Keep the response file and read it again instead of asking twice. For several
addresses, use one file pair per address, skip an address whose response file
exists, and `sleep 1.1` between requests. On 403 or 429, stop.

### Reverse Geocoding

One known point only, for example to check a business address:

```bash
curl -s -A "claude-seo" -o reverse.json \
  "https://nominatim.openstreetmap.org/reverse?lat=40.7128&lon=-74.0060&format=jsonv2"
```

### Response Fields

`place_id`, `lat`, `lon`, `display_name`, `importance`, `category`, `type`, `address` object (house_number, road, city, state, postcode, country)

### Best Use

- Address-to-coordinates conversion for geo-grid center point
- Reverse geocoding to validate business addresses
- **NOT suitable** for business listing discovery (use Overpass)

---

## Comparison Table

| Feature | Overpass | Nominatim |
|---------|---------|-----------|
| Business discovery | Yes (tags) | Limited |
| Reviews/ratings | No | No |
| Geocoding | No | **Best** |
| Rate limit | ~10k/day | 1 req/sec |
| Auth required | No | No |
| Caching allowed | Yes | **Required** |
| Data quality | Regional | Regional |
| Best for | Radius competitor search | Address resolution |
