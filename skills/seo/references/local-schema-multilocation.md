# Local Schema: Multi-Location Pattern and Deprecated Types

> Split from `local-schema-types.md`. Load it for multi-location businesses or when validating existing local markup.

## Multi-Location Schema Pattern

```json
// Homepage: Organization that the locations point to
{
  "@context": "https://schema.org",
  "@type": "Organization",
  "@id": "https://example.com/#org",
  "name": "Brand Name",
  "url": "https://example.com"
}

// Each location page: individual LocalBusiness
{
  "@context": "https://schema.org",
  "@type": "Dentist",
  "@id": "https://example.com/locations/downtown/#location",
  "name": "Brand Name - Downtown",
  "parentOrganization": { "@id": "https://example.com/#org" },
  "address": { ... },
  "geo": { "latitude": "40.71234", "longitude": "-74.00567" },
  "telephone": "+1-555-123-4567",
  "openingHoursSpecification": [ ... ]
}
```

Use `parentOrganization`, not `branchOf`: Schema.org marks `branchOf` as superseded (https://schema.org/branchOf, V30.1, 2026-09-16). Existing `branchOf` markup is not an error; replace it at the next edit.

Use `@id` for unique identifiers per location. Subdirectory structure recommended: `domain.com/locations/city-name/` (subdirectories tend to benefit from the main domain's authority; Bruce Clay, from experience, not a study: a traffic lift of sometimes 50% or more after a move from a subdomain).

---

## Deprecated/Invalid Local Schema

| Type | Status | Date | Use Instead |
|------|--------|------|-------------|
| `Attorney` | Deprecated by Schema.org | -- | `LegalService` + `Person` |
| `Car` + `Offer` (Google's Vehicle Listing result) | Valid markup, rich result removed | June 12, 2025 | None in Search |
| `HowTo` | Rich results removed | September 2023 | None |
| `SpecialAnnouncement` | Deprecated | July 31, 2025 | None |
