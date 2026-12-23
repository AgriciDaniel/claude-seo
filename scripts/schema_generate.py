#!/usr/bin/env python3
"""
JSON-LD generators for the four high-leverage v2 Schema.org types:

  - Reservation       (FoodEstablishmentReservation, etc.)
  - OrderAction       (an "Order this" potentialAction)
  - DiscussionForumPosting  (community/forum content, promoted to
                              first-class rich result in 2024)
  - ProfilePage       (author/entity pages with sameAs + knowsAbout
                       for AI citation entity graphs)

Per the v2 gap analysis (May 2026):
  - Internal hypothesis: Reservation + potentialAction markup may help
    machine readability for restaurant booking flows. This is not confirmed
    Google guidance for AI Mode.
  - The "Discussions and forums" SERP feature is live; sites that mark
    up community content with DiscussionForumPosting are eligible.
  - ProfilePage with sameAs / knowsAbout is the cheapest entity-graph
    builder for AI citation correlation.

Usage::

    python scripts/schema_generate.py reservation \\
        --provider "Marea NYC" --start 2026-06-04T19:30:00-04:00 \\
        --party-size 4 --reservation-id RX-12345

    python scripts/schema_generate.py order \\
        --merchant "Acme Pizza" --order-url https://acme.example/order

    python scripts/schema_generate.py discussion \\
        --headline "How do you score INP correctly?" \\
        --author "Sara Park" \\
        --author-url https://forum.example.com/u/sara \\
        --url https://forum.example.com/t/123 \\
        --date 2026-05-12T14:00:00Z \\
        --text "The full text of the post"

    python scripts/schema_generate.py profile \\
        --name "Daniel Agrici" \\
        --url https://agricidaniel.com/about \\
        --same-as https://github.com/AgriciDaniel \\
                  https://twitter.com/agricidaniel \\
        --knows-about "SEO" "Schema markup" "Core Web Vitals"

All generators emit JSON-LD with ``@context: https://schema.org`` and
absolute URLs, the same conventions Google's Rich Results Test enforces.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Optional

# Reserved object, start/end property names, and whether the times belong
# on reservationFor rather than the booking. See each subtype's examples at
# https://schema.org/Reservation. Only food reservations use startTime/endTime.
_RESERVATION_SHAPES = {
    "FoodEstablishmentReservation": ("FoodEstablishment", "startTime", "endTime", False),
    "LodgingReservation": ("LodgingBusiness", "checkinTime", "checkoutTime", False),
    "RentalCarReservation": ("Car", "pickupTime", "dropoffTime", False),
    "TaxiReservation": ("TaxiService", "pickupTime", None, False),
    "EventReservation": ("Event", "startDate", "endDate", True),
    "TrainReservation": ("TrainTrip", "departureTime", "arrivalTime", True),
    "FlightReservation": ("Flight", "departureTime", "arrivalTime", True),
}

# Google's consumer of Reservation markup is Gmail, not Search, and Gmail's
# markup reference names two fields differently from schema.org. Both names
# are emitted: the schema.org one for schema.org consumers, Gmail's for
# Gmail (developers.google.com/workspace/gmail/markup/reference/...).
# Gmail marks checkinDate/checkoutDate required for hotels and
# reservationNumber required for restaurants, hotels, rental cars and trains.
_GMAIL_TIME_ALIASES = {
    "LodgingReservation": {"checkinTime": "checkinDate", "checkoutTime": "checkoutDate"},
}

# Fields Gmail's reference marks "(Required)" that this generator has no
# input for, or that are optional on its CLI. Listed only where a row was
# read on the reference page itself (examples alone do not count); the CLI
# prints them as a note so they can be added by hand.
# - restaurant-reservation and hotel-reservation: full table read.
# - rental-car: table read from reservationFor on; the underName rows were
#   not visible, so whether Gmail requires underName.name there is unknown.
# - train-reservation: reservationNumber and reservationStatus are required;
#   underName.name is only "recommended for confirmation cards".
# - flight-reservation, event-reservation: the required rows could not be
#   read (event: only reservationFor itself), so no list is kept.
_GMAIL_REQUIRED_EXTRA = {
    "FoodEstablishmentReservation": (
        "reservationFor.address", "partySize", "reservationNumber", "underName.name",
    ),
    "LodgingReservation": (
        "reservationFor.address", "reservationFor.telephone", "checkoutDate",
        "reservationNumber", "underName.name",
    ),
    "RentalCarReservation": (
        "pickupLocation.name", "pickupLocation.address",
        "dropoffLocation.name", "dropoffLocation.address", "dropoffTime",
        "reservationFor.brand.name", "reservationFor.model",
        "reservationFor.rentalCompany.name", "reservationNumber", "potentialAction",
    ),
    "TrainReservation": ("reservationNumber",),
}

# Kinds whose Gmail table was read in full. For the others the note says
# the list may be incomplete.
_GMAIL_TABLE_READ_IN_FULL = frozenset({"FoodEstablishmentReservation", "LodgingReservation"})

# Other differences from Gmail's reference worth saying on the CLI.
_GMAIL_EXTRA_NOTES = {
    "RentalCarReservation": (
        "Gmail's rental-car examples type reservationFor as RentalCar, not "
        "schema.org's Car"
    ),
}


def reservation(
    provider: str,
    start: str,
    *,
    end: Optional[str] = None,
    party_size: Optional[int] = None,
    reservation_id: Optional[str] = None,
    reservation_for_name: Optional[str] = None,
    customer_name: Optional[str] = None,
    customer_email: Optional[str] = None,
    kind: str = "FoodEstablishmentReservation",
) -> dict:
    """Build subtype-specific Reservation JSON-LD from supplied booking details.

    start/end refer to the reserved experience: check-in/out for lodging,
    pickup/dropoff for a rental car, event dates, or trip departure/arrival.
    TaxiReservation has a pickup time only. party_size is supported for food
    and taxi reservations; it does not describe rooms, tickets or passengers
    on the other subtypes.

    Where Gmail's reservation markup uses another name for the same field,
    the value is written under both names: ``reservationId`` and
    ``reservationNumber``, and for lodging ``checkinTime``/``checkoutTime``
    and ``checkinDate``/``checkoutDate``. The schema.org names stay, so
    schema.org consumers keep working; a schema.org validator may list the
    Gmail names as unrecognised properties. A rental car stays schema.org's
    ``Car``; Gmail's rental-car markup types it ``RentalCar`` and also needs
    its brand, model and rental company, which :func:`gmail_note` lists.

    Raises ``ValueError`` for an unknown kind, an end time on a taxi, or a
    party size on a kind other than food or taxi.
    """
    if kind not in _RESERVATION_SHAPES:
        raise ValueError(f"Unsupported reservation kind: {kind!r}")
    object_type, start_key, end_key, nested = _RESERVATION_SHAPES[kind]
    if end and end_key is None:
        raise ValueError(f"{kind} has no end-time property; omit --end")
    if party_size is not None and kind not in ("FoodEstablishmentReservation", "TaxiReservation"):
        raise ValueError("--party-size is supported only for FoodEstablishmentReservation and TaxiReservation")

    payload: dict = {
        "@context": "https://schema.org",
        "@type": kind,
        "reservationStatus": "https://schema.org/ReservationConfirmed",
        "provider": {"@type": "Organization", "name": provider},
        "reservationFor": {
            "@type": object_type,
            "name": reservation_for_name or provider,
        },
    }
    time_target = payload["reservationFor"] if nested else payload
    aliases = _GMAIL_TIME_ALIASES.get(kind, {})
    time_target[start_key] = start
    if start_key in aliases:
        time_target[aliases[start_key]] = start
    if end:
        time_target[end_key] = end
        if end_key in aliases:
            time_target[aliases[end_key]] = end
    if party_size is not None:
        payload["partySize"] = int(party_size)
    if reservation_id:
        payload["reservationId"] = reservation_id
        payload["reservationNumber"] = reservation_id
    if customer_name or customer_email:
        person: dict = {"@type": "Person"}
        if customer_name:
            person["name"] = customer_name
        if customer_email:
            person["email"] = customer_email
        payload["underName"] = person
    return payload


def gmail_missing_fields(payload: dict) -> list[str]:
    """Fields Gmail's markup reference requires that ``payload`` lacks.

    Covers only the subtypes and fields in ``_GMAIL_REQUIRED_EXTRA``; an
    empty list is not proof that Gmail will accept the markup.
    :func:`gmail_note` says so for kinds that list is partial or silent on.
    """
    missing = []
    for path in _GMAIL_REQUIRED_EXTRA.get(payload.get("@type", ""), ()):
        node = payload
        for part in path.split("."):
            node = node.get(part) if isinstance(node, dict) else None
        if node in (None, ""):
            missing.append(path)
    return missing


def gmail_note(payload: dict) -> Optional[str]:
    """One stderr line on what Gmail's markup reference still needs, or None.

    Names the missing required fields for kinds in ``_GMAIL_REQUIRED_EXTRA``
    and says when that list is partial. For a kind with no list (flight,
    event, taxi) it says Gmail's requirements were not checked, so silence
    is never read as "complete".
    """
    kind = payload.get("@type", "")
    sentences = []
    if kind in _GMAIL_REQUIRED_EXTRA:
        missing = gmail_missing_fields(payload)
        if missing:
            line = "Gmail's reservation markup also requires " + ", ".join(missing)
            if kind not in _GMAIL_TABLE_READ_IN_FULL:
                line += ", and may require more (its table was checked only in part)"
            sentences.append(line + "; add them by hand if the markup is for Gmail.")
    else:
        sentences.append(
            f"Gmail's required fields for {kind} were not checked; see Gmail's "
            "email markup reference if the markup is for Gmail."
        )
    if kind in _GMAIL_EXTRA_NOTES:
        sentences.append(_GMAIL_EXTRA_NOTES[kind] + ".")
    if not sentences:
        return None
    return "note: " + " ".join(sentences)


def order_action(
    merchant: str,
    *,
    order_url: str,
    name: str = "Order online",
    accepted_payment_method: Optional[list[str]] = None,
    delivery_method: Optional[list[str]] = None,
) -> dict:
    """Build an OrderAction potentialAction block.

    Attach the result to a Product or Service via:

        {"@type": "Product", "potentialAction": <this dict>}
    """
    payload: dict = {
        "@context": "https://schema.org",
        "@type": "OrderAction",
        "name": name,
        "target": {
            "@type": "EntryPoint",
            "urlTemplate": order_url,
            "inLanguage": "en-US",
            "actionPlatform": [
                "https://schema.org/DesktopWebPlatform",
                "https://schema.org/MobileWebPlatform",
            ],
        },
        "deliveryMethod": delivery_method or [
            "https://schema.org/OnSitePickup",
            "https://schema.org/ParcelService",
        ],
        "priceSpecification": {
            "@type": "PriceSpecification",
            "eligibleTransactionVolume": {
                "@type": "PriceSpecification",
                "minPrice": 0,
                "priceCurrency": "USD",
            },
        },
        "merchant": {"@type": "Organization", "name": merchant},
    }
    if accepted_payment_method:
        payload["acceptedPaymentMethod"] = [
            {"@type": "PaymentMethod", "name": m}
            for m in accepted_payment_method
        ]
    return payload


# Values Google supports for digitalSourceType on forum posts. Without the
# property Google assumes that a person wrote the post.
_DIGITAL_SOURCE_TYPES = (
    "TrainedAlgorithmicMediaDigitalSource",
    "AlgorithmicMediaDigitalSource",
)


def discussion(
    headline: str,
    author: str,
    *,
    url: str,
    date_published: str,
    text: Optional[str] = None,
    date_modified: Optional[str] = None,
    interaction_count: Optional[dict] = None,
    comment_count: Optional[int] = None,
    image: Optional[str] = None,
    video: Optional[str] = None,
    author_url: Optional[str] = None,
    digital_source_type: Optional[str] = None,
) -> dict:
    """Build a DiscussionForumPosting JSON-LD block.

    Google requires at least one of text, image or video:
    https://developers.google.com/search/docs/appearance/structured-data/discussion-forum
    ``video`` is the URL of the video file, not of the page that shows it.

    Raises ``ValueError`` when all three are missing or the digital source
    type is not one Google supports.
    """
    if not (text or image or video):
        raise ValueError("Google requires the content of the post: give --text, --image or --video")
    if digital_source_type and digital_source_type not in _DIGITAL_SOURCE_TYPES:
        raise ValueError(f"Unsupported digital source type: {digital_source_type!r}")
    payload: dict = {
        "@context": "https://schema.org",
        "@type": "DiscussionForumPosting",
        "headline": headline,
        "author": {"@type": "Person", "name": author},
        "datePublished": date_published,
        "url": url,
        "mainEntityOfPage": {"@type": "WebPage", "@id": url},
    }
    if author_url:
        payload["author"]["url"] = author_url
    if text:
        payload["text"] = text
    if image:
        payload["image"] = image
    if video:
        payload["video"] = {"@type": "VideoObject", "contentUrl": video}
    if digital_source_type:
        payload["digitalSourceType"] = f"https://schema.org/{digital_source_type}"
    if date_modified:
        payload["dateModified"] = date_modified
    if comment_count is not None:
        payload["commentCount"] = int(comment_count)
    if interaction_count:
        payload["interactionStatistic"] = [
            {
                "@type": "InteractionCounter",
                "interactionType": f"https://schema.org/{k}",
                "userInteractionCount": int(v),
            }
            for k, v in interaction_count.items()
        ]
    return payload


def profile(
    name: str,
    *,
    url: str,
    description: Optional[str] = None,
    same_as: Optional[list[str]] = None,
    knows_about: Optional[list[str]] = None,
    works_for: Optional[str] = None,
    image: Optional[str] = None,
    job_title: Optional[str] = None,
) -> dict:
    """Build a ProfilePage JSON-LD block.

    sameAs + knowsAbout is the entity-graph helper recommended by the
    v2 gap analysis for AI citation correlation. Wikipedia, GitHub,
    LinkedIn, and ORCID URLs in sameAs disambiguate the person across
    knowledge graphs.
    """
    person: dict = {"@type": "Person", "name": name, "url": url}
    if description:
        person["description"] = description
    if same_as:
        person["sameAs"] = list(same_as)
    if knows_about:
        person["knowsAbout"] = list(knows_about)
    if works_for:
        person["worksFor"] = {"@type": "Organization", "name": works_for}
    if image:
        person["image"] = image
    if job_title:
        person["jobTitle"] = job_title

    return {
        "@context": "https://schema.org",
        "@type": "ProfilePage",
        "mainEntity": person,
        "url": url,
    }


def _strip_nones(payload: dict) -> dict:
    """Recursively remove keys with value None: keeps the JSON-LD output
    tight without us writing manual ``if x is not None`` guards above."""
    if isinstance(payload, dict):
        return {k: _strip_nones(v) for k, v in payload.items() if v is not None}
    if isinstance(payload, list):
        return [_strip_nones(v) for v in payload]
    return payload


def _script_safe_json(output: str) -> str:
    """Escape characters that can break out of an HTML <script> block."""
    return (
        output.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _print(payload: dict, args) -> int:
    cleaned = _strip_nones(payload)
    output = json.dumps(cleaned, indent=args.indent, ensure_ascii=False)
    if args.script_tag:
        print('<script type="application/ld+json">')
        print(_script_safe_json(output))
        print("</script>")
    else:
        print(output)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Schema.org JSON-LD generators for v2 high-leverage types."
    )
    parser.add_argument(
        "--indent", type=int, default=2,
        help="JSON indentation (default 2).",
    )
    parser.add_argument(
        "--script-tag", action="store_true",
        help="Wrap output in <script type=application/ld+json> for pasting.",
    )
    sub = parser.add_subparsers(dest="kind", required=True)

    res = sub.add_parser("reservation",
                         help="FoodEstablishmentReservation et al.")
    res.add_argument("--provider", required=True)
    res.add_argument("--start", required=True,
                     help="ISO 8601 start, check-in, pickup, or departure time for the selected kind.")
    res.add_argument("--end", help="ISO 8601 end, checkout, dropoff, or arrival time (not for taxis).")
    res.add_argument("--party-size", type=int, help="Party size for food or taxi reservations only.")
    res.add_argument("--reservation-id")
    res.add_argument("--reservation-for-name")
    res.add_argument("--customer-name")
    res.add_argument("--customer-email")
    res.add_argument(
        "--reservation-kind", dest="reservation_kind",
        default="FoodEstablishmentReservation",
        choices=tuple(_RESERVATION_SHAPES),
    )

    ord_p = sub.add_parser("order", help="OrderAction (potentialAction).")
    ord_p.add_argument("--merchant", required=True)
    ord_p.add_argument("--order-url", required=True)
    ord_p.add_argument("--name", default="Order online")
    ord_p.add_argument("--accepted-payment-method", nargs="*", default=None)
    ord_p.add_argument("--delivery-method", nargs="*", default=None)

    disc = sub.add_parser("discussion", help="DiscussionForumPosting.")
    disc.add_argument("--headline", required=True)
    disc.add_argument("--author", required=True)
    disc.add_argument("--url", required=True)
    disc.add_argument("--date", dest="date_published", required=True)
    disc.add_argument("--author-url", help="Profile page of the author.")
    disc.add_argument("--text", help="Text of the post. Text, image or video is required.")
    disc.add_argument("--image", help="URL of an image in the post.")
    disc.add_argument("--video", help="URL of the video file in the post, not of its page.")
    disc.add_argument(
        "--digital-source-type", choices=_DIGITAL_SOURCE_TYPES,
        help="Only for posts made by AI (Trained...) or by a simple bot (Algorithmic...).",
    )
    disc.add_argument("--date-modified")
    disc.add_argument("--comment-count", type=int)
    disc.add_argument(
        "--likes", type=int, dest="likes", default=None,
        help="LikeAction count (interactionStatistic).",
    )

    prof = sub.add_parser("profile", help="ProfilePage with sameAs / knowsAbout.")
    prof.add_argument("--name", required=True)
    prof.add_argument("--url", required=True)
    prof.add_argument("--description")
    prof.add_argument("--same-as", nargs="*", default=None)
    prof.add_argument("--knows-about", nargs="*", default=None)
    prof.add_argument("--works-for")
    prof.add_argument("--image")
    prof.add_argument("--job-title")

    args = parser.parse_args()

    if args.kind == "reservation":
        try:
            payload = reservation(
                args.provider, args.start, end=args.end, party_size=args.party_size,
                reservation_id=args.reservation_id,
                reservation_for_name=args.reservation_for_name,
                customer_name=args.customer_name, customer_email=args.customer_email,
                kind=args.reservation_kind,
            )
        except ValueError as exc:
            res.error(str(exc))
        note = gmail_note(payload)
        if note:
            print(note, file=sys.stderr)
    elif args.kind == "order":
        payload = order_action(
            args.merchant, order_url=args.order_url, name=args.name,
            accepted_payment_method=args.accepted_payment_method,
            delivery_method=args.delivery_method,
        )
    elif args.kind == "discussion":
        ic: dict | None = {"LikeAction": args.likes} if args.likes else None
        try:
            payload = discussion(
                args.headline, args.author, url=args.url,
                date_published=args.date_published,
                text=args.text, date_modified=args.date_modified,
                interaction_count=ic, comment_count=args.comment_count,
                image=args.image, video=args.video, author_url=args.author_url,
                digital_source_type=args.digital_source_type,
            )
        except ValueError as exc:
            disc.error(str(exc))
        if args.video:
            print("note: Google's VideoObject also requires name, thumbnailUrl and "
                  "uploadDate; add them by hand.", file=sys.stderr)
    elif args.kind == "profile":
        payload = profile(
            args.name, url=args.url, description=args.description,
            same_as=args.same_as, knows_about=args.knows_about,
            works_for=args.works_for, image=args.image,
            job_title=args.job_title,
        )
    else:  # pragma: no cover (argparse rejects unknown sub-commands)
        parser.error(f"Unknown kind {args.kind!r}")
        return 2

    return _print(payload, args)


if __name__ == "__main__":
    sys.exit(main())
