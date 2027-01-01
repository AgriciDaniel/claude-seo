<!-- Updated: 2026-03-23 -->
# Local Schema Types & Industry-Specific Patterns (March 2026)

**Contents:** Google-Supported LocalBusiness Subtypes; Required vs Recommended Properties; Industry-Specific Schema Patterns; Industry-Specific Citation Sources

Schema is NOT a direct ranking factor (Confirmed: John Mueller, Gary Illyes). It indirectly impacts visibility through rich results, better entity understanding, and AI search features. One unnamed plumbing company had 43% higher CTR from local searches after adding schema (Webstix blog, no method or period given).

---

## Google-Supported LocalBusiness Subtypes

### Food & Dining

| Schema Type | Use For |
|-------------|---------|
| `Restaurant` | Full-service restaurants |
| `CafeOrCoffeeShop` | Coffee shops, cafes |
| `BarOrPub` | Bars, pubs, taverns |
| `Bakery` | Bakeries |
| `FastFoodRestaurant` | Fast food, quick service |
| `IceCreamShop` | Ice cream, frozen yogurt |
| `FoodEstablishment` | Generic food (avoid if specific subtype exists) |

### Healthcare

| Schema Type | Use For |
|-------------|---------|
| `MedicalClinic` | Clinics, urgent care (eligible for rich results) |
| `Hospital` | Hospitals (eligible for rich results) |
| `Dentist` | Dental offices (eligible for rich results) |
| `Physician` | Individual doctor pages (use with Person) |
| `Optician` | Eye care, optical shops |
| `Pharmacy` | Pharmacies |
| `MedicalBusiness` | Generic medical (avoid if specific subtype exists) |

### Legal

| Schema Type | Use For | Notes |
|-------------|---------|-------|
| `LegalService` | Law firms, legal practices | **Correct type** |
| ~~`Attorney`~~ | ~~Individual attorneys~~ | **DEPRECATED by Schema.org. Use `LegalService` + `Person`** |

### Home Services

| Schema Type | Use For |
|-------------|---------|
| `Plumber` | Plumbing services |
| `Electrician` | Electrical services |
| `HVACBusiness` | Heating, ventilation, AC |
| `RoofingContractor` | Roofing |
| `GeneralContractor` | General contracting |
| `HousePainter` | Painting services |
| `Locksmith` | Locksmith services |
| `MovingCompany` | Moving services |
| `HomeAndConstructionBusiness` | Generic (avoid if specific subtype exists) |

### Real Estate

| Schema Type | Use For | Notes |
|-------------|---------|-------|
| `RealEstateAgent` | Both agents AND brokerages | No `RealEstateBrokerage` type exists |

### Automotive

| Schema Type | Use For |
|-------------|---------|
| `AutoDealer` | Sales departments |
| `AutoRepair` | Service departments |
| `AutoPartsStore` | Parts departments |

### Other Common Local Types

`AnimalShelter`, `BeautySalon`, `ChildCare`, `DaySpa`, `DryCleaningOrLaundry`, `EmergencyService`, `EmploymentAgency`, `EntertainmentBusiness`, `FinancialService`, `FireStation`, `FurnitureStore`, `GasStation`, `GolfCourse`, `GovernmentOffice`, `HealthClub`, `Hotel`, `InsuranceAgency`, `Library`, `LodgingBusiness`, `NightClub`, `PetStore`, `PoliceStation`, `PostOffice`, `RecyclingCenter`, `ShoppingCenter`, `SkiResort`, `SportsActivityLocation`, `Store`, `TouristInformationCenter`, `TravelAgency`, `VeterinaryCare`

---

## Required vs Recommended Properties

Per [Google's local business page](https://developers.google.com/search/docs/appearance/structured-data/local-business) (dated 2026-09-08, read 2026-12-23, Confirmed).

### Required (Minimum)

| Property | Type | Notes |
|----------|------|-------|
| `name` | Text | Business name, must match GBP exactly |
| `address` | PostalAddress | With streetAddress, addressLocality, addressRegion, postalCode |

### Recommended

| Property | Type | Notes |
|----------|------|-------|
| `aggregateRating` | AggregateRating | Google: "only recommended for sites that capture reviews about other local businesses". Not for the business's own site. Check the market's rules too, see Healthcare below |
| `geo` | GeoCoordinates | **Minimum 5 decimal places** (Confirmed, ~1.1m accuracy) |
| `openingHoursSpecification` | OpeningHoursSpecification | Standard, late-night, 24h, seasonal |
| `telephone` | Text | Must match GBP and page NAP |
| `url` | URL | Canonical URL for this location |
| `priceRange` | Text | Under 100 characters |
| `image` | URL | Business photo |
| `review` | Review | As above: only for sites that capture reviews about other local businesses |
| `department` | LocalBusiness | For nested departments (auto dealers) |
| `menu` | URL or Menu | Restaurants only |
| `servesCuisine` | Text | Restaurants only |

### SAB-Specific

| Property | Type | Notes |
|----------|------|-------|
| `areaServed` | Place/GeoShape | NOT in Google's official recommended list but supported by Schema.org. Industry-recommended for SABs. Use named cities with `sameAs` links to Wikipedia/Wikidata. |

---

## Industry-Specific Schema Patterns

### Restaurant
```
Restaurant (or specific subtype)
  + Menu > MenuSection > MenuItem (name, price, nutrition, suitableForDiet)
  + ReserveAction (booking capabilities; not a Google-supported rich result, machine-readable data only)
  + OrderAction (takeout/delivery; not a Google-supported rich result, machine-readable data only)
  + servesCuisine, acceptsReservations
```
Note: Google Food Ordering (GFO) direct checkout discontinued June 2024. "Order Online" button now redirects to third-party platforms.

### Healthcare
```
MedicalClinic (or Hospital, Dentist)
  + Physician pages: Physician + medicalSpecialty + hospitalAffiliation + hasCredential
    (schema.org defines the first two on Physician, not on Person; Person + hasCredential is fine for a bio)
  + MedicalSpecialty (helps match "hip replacement surgery" to relevant pages)
  + sameAs: link to NPI Registry entry and medical board page
```
**HIPAA constraint**: Cannot confirm/deny reviewer is a patient in review responses. Fine precedent: $30,000 (Manasa Health Center, 2023).

**Jurisdiction check before `aggregateRating` or `review`**: some healthcare advertising regimes restrict a provider displaying or reproducing reviews or ratings about itself, separately from Google's eligibility rules. Singapore is one: Healthcare Services (Advertisement) Regulations 2021 reg 14(1) says a licensee "must not display, publish or disseminate a review or testimonial, or an endorsement" except as reg 14 allows (organic patient reviews given directly to it, not reproduced), and reg 2 counts "an opinion, expressed using a numerical or other system of rating" as a review. Confirm the market's rules (with counsel; this is not legal advice) before recommending either property. Details: `seo-schema` "RESTRICTED BY JURISDICTION".

### Legal
```
LegalService (NOT Attorney -- deprecated)
  + Person on attorney bio pages: jobTitle, worksFor, alumniOf, hasCredential (bar admissions)
  + makesOffer > Service (one per practice area)
  + Practitioner GBP: unique phone per attorney, not sole lawyer at firm
```
Note: Reviews follow practitioner listing when attorney changes firms.

### Home Services
```
Specific subtype (Plumber, Electrician, etc.)
  + areaServed: named cities with sameAs to Wikipedia/Wikidata
  + Service on individual service pages, linked via provider
  + hasOfferCatalog for service listings
```
**SAB note**: Service area in GBP does NOT currently impact rankings -- rankings based on verification address (Sterling Sky, March 2025).

### Real Estate
```
RealEstateAgent (for both agent and brokerage)
  + Person on agent pages: memberOf (brokerage), credentials
  + RealEstateListing + SingleFamilyResidence/Apartment + Offer (pricing)
  + Event for open houses with organizing agent
```
Note: No `RealEstateBrokerage` type exists on Schema.org.

### Automotive
```
AutoDealer (sales)
  + Car/Vehicle: VIN, mileage, fuelType, vehicleTransmission
  + Offer: price, priceCurrency, availability
  + Separate GBP: AutoRepair (service), AutoPartsStore (parts)
```
Google announced the end of its Vehicle Listing result, which read `Car` with `Offer`, on 2025-06-12 ([Google](https://developers.google.com/search/blog/2025/06/simplifying-search-results), read 2026-12-23). The markup is still valid but gives no rich result in Search.

---

## Industry-Specific Citation Sources

A number without a link was not found at a primary source or not looked up in the check of 2026-12-23: use it as background and do not quote it to a client.

### Restaurant
Yelp, TripAdvisor (1B+ reviews), OpenTable (DA + bookings), DoorDash, UberEats, Grubhub, Foursquare (powers Apple Maps, Uber)

### Healthcare
Healthgrades (50% of Americans who see a doctor visit), Zocdoc (booking + lead gen), WebMD physician directory (high DA), Vitals, Doximity (80% of US physicians), NPI Registry (entity verification source of truth), state medical board directories

### Legal
FindLaw (DA~91, dofollow), Martindale-Hubbell (DA~84, peer review since 1868), Avvo (1-10 ratings, auto-created from bar data), Justia (DA~70, free profiles), Super Lawyers (top 5%, selection-based), state bar directories (entity verification)

Note: Internet Brands (KKR) owns Avvo + Martindale + Lawyers.com + Nolo. Internet Brands also bought FindLaw from Thomson Reuters ([2024-12-02](https://www.thomsonreuters.com/en/press-releases/2024/december/thomson-reuters-sells-findlaw-business-to-internet-brands), read 2026-12-23), so these listings are not independent sources.

### Home Services
Thumbtack ($400M revenue 2024, integrations with ChatGPT/Alexa/Zillow), BBB, Nextdoor, Yelp. **Declining**: Angi (revenue -30% from 2022 peak), Porch (pivoted to insurance), Houzz (pivoted to SaaS)

### Real Estate
Zillow (44% of all RE search traffic, integrated into ChatGPT Oct 2025), Homes.com, Realtor.com, Redfin (part of Rocket Companies since [2025-07-01](https://ir.rocketcompanies.com/news-and-events/press-releases/press-release-details/2025/Rocket-Companies-Completes-Acquisition-of-Redfin/default.aspx)), local MLS sites

### Automotive
Cars.com, AutoTrader, CarGurus, DealerRater (reviews syndicate to Cars.com + OEM sites, supports salesperson ratings), Edmunds, Kelley Blue Book (pricing authority), OEM manufacturer dealer locators (entity verification)

---

Multi-location schema pattern and deprecated or invalid local schema: `local-schema-multilocation.md`.
