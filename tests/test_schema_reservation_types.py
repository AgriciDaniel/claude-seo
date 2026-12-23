"""Reservation subtypes use the time fields and reserved objects in Schema.org.

See https://schema.org/Reservation and each subtype's examples. The API's
generic start/end parameters must not produce restaurant fields for every kind.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import schema_generate  # noqa: E402

START = "2026-12-03T18:30:00+01:00"
END = "2026-12-04T10:00:00+01:00"
CASES = [
    ("FoodEstablishmentReservation", "FoodEstablishment", "startTime", "endTime", False),
    ("LodgingReservation", "LodgingBusiness", "checkinTime", "checkoutTime", False),
    ("RentalCarReservation", "Car", "pickupTime", "dropoffTime", False),
    ("TaxiReservation", "TaxiService", "pickupTime", None, False),
    ("EventReservation", "Event", "startDate", "endDate", True),
    ("TrainReservation", "TrainTrip", "departureTime", "arrivalTime", True),
    ("FlightReservation", "Flight", "departureTime", "arrivalTime", True),
]


@pytest.mark.parametrize("kind,object_type,start_key,end_key,nested", CASES)
def test_subtype_start_fields(kind, object_type, start_key, end_key, nested):
    result = schema_generate.reservation("Provider", START, kind=kind)
    reserved = result["reservationFor"]
    assert result["@type"] == kind
    assert reserved["@type"] == object_type
    target = reserved if nested else result
    assert target[start_key] == START
    if kind != "FoodEstablishmentReservation":
        assert "startTime" not in result
    if nested:
        assert start_key not in result
    if end_key:
        assert end_key not in target


@pytest.mark.parametrize("kind,object_type,start_key,end_key,nested", [case for case in CASES if case[3]])
def test_subtype_end_fields_preserve_the_supplied_time(kind, object_type, start_key, end_key, nested):
    result = schema_generate.reservation("Provider", START, end=END, kind=kind)
    target = result["reservationFor"] if nested else result
    assert target[start_key] == START
    assert target[end_key] == END
    if kind != "FoodEstablishmentReservation":
        assert "endTime" not in result
    if nested:
        assert end_key not in result


@pytest.mark.parametrize("kind", [case[0] for case in CASES])
def test_subtype_keeps_booking_and_customer_details(kind):
    result = schema_generate.reservation(
        "Provider", START, kind=kind, reservation_for_name="Reserved thing",
        reservation_id="booking-123", customer_name="Alex", customer_email="alex@example.com",
    )
    assert result["provider"] == {"@type": "Organization", "name": "Provider"}
    assert result["reservationFor"]["name"] == "Reserved thing"
    assert result["reservationId"] == "booking-123"
    assert result["underName"] == {"@type": "Person", "name": "Alex", "email": "alex@example.com"}
    assert result["reservationStatus"] == "https://schema.org/ReservationConfirmed"


@pytest.mark.parametrize("kind", ["FoodEstablishmentReservation", "TaxiReservation"])
def test_party_size_on_supported_reservation_types(kind):
    result = schema_generate.reservation("Provider", START, kind=kind, party_size=4)
    assert result["partySize"] == 4


@pytest.mark.parametrize("kind", [case[0] for case in CASES if case[0] not in {"FoodEstablishmentReservation", "TaxiReservation"}])
def test_party_size_is_not_emitted_for_unrelated_subtypes(kind):
    with pytest.raises(ValueError, match="party-size"):
        schema_generate.reservation("Provider", START, kind=kind, party_size=4)


def test_taxi_end_time_is_not_silently_discarded_or_mislabelled():
    with pytest.raises(ValueError, match="end"):
        schema_generate.reservation("Provider", START, end=END, kind="TaxiReservation")


def test_unknown_subtype_is_not_emitted_as_a_place():
    with pytest.raises(ValueError, match="Unsupported reservation kind"):
        schema_generate.reservation("Provider", START, kind="MadeUpReservation")


@pytest.mark.parametrize("kind,object_type,start_key,end_key,nested", CASES)
def test_each_cli_subtype_emits_its_own_time_fields(kind, object_type, start_key, end_key, nested):
    args = [
        sys.executable, str(SCRIPTS / "schema_generate.py"), "reservation",
        "--provider", "Provider", "--start", START, "--reservation-kind", kind,
    ]
    if end_key:
        args.extend(["--end", END])
    completed = subprocess.run(args, capture_output=True, text=True, check=False)
    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    target = result["reservationFor"] if nested else result
    assert result["reservationFor"]["@type"] == object_type
    assert target[start_key] == START
    if end_key:
        assert target[end_key] == END


@pytest.mark.parametrize("args", [
    ["--reservation-kind", "TaxiReservation", "--end", END],
    ["--reservation-kind", "LodgingReservation", "--party-size", "4"],
])
def test_cli_invalid_subtype_options_are_usage_errors(args):
    completed = subprocess.run(
        [sys.executable, str(SCRIPTS / "schema_generate.py"), "reservation",
         "--provider", "Provider", "--start", START, *args],
        capture_output=True, text=True, check=False,
    )
    assert completed.returncode == 2
    assert completed.stdout == ""
    assert "error:" in completed.stderr
    assert "Traceback" not in completed.stderr


# Gmail is Google's consumer of Reservation markup. Its reference pages
# (developers.google.com/workspace/gmail/markup/reference/hotel-reservation
# and restaurant-reservation, train-reservation) use checkinDate/checkoutDate
# and reservationNumber where schema.org uses checkinTime/checkoutTime and
# reservationId. Both names must be present.


def test_lodging_emits_gmail_check_in_and_out_dates_beside_schema_org_times():
    result = schema_generate.reservation("Hotel", START, end=END, kind="LodgingReservation")
    assert result["checkinTime"] == START
    assert result["checkoutTime"] == END
    assert result["checkinDate"] == START
    assert result["checkoutDate"] == END


@pytest.mark.parametrize("kind", [case[0] for case in CASES if case[0] != "LodgingReservation"])
def test_gmail_date_names_stay_on_lodging_only(kind):
    end = None if kind == "TaxiReservation" else END
    result = schema_generate.reservation("Provider", START, end=end, kind=kind)
    flat = json.dumps(result)
    assert "checkinDate" not in flat
    assert "checkoutDate" not in flat


@pytest.mark.parametrize("kind", [case[0] for case in CASES])
def test_reservation_id_is_also_gmail_reservation_number(kind):
    result = schema_generate.reservation("Provider", START, kind=kind, reservation_id="B-1")
    assert result["reservationId"] == "B-1"
    assert result["reservationNumber"] == "B-1"


def test_gmail_missing_fields_lists_only_what_was_not_supplied():
    hotel = schema_generate.reservation(
        "Hotel", START, end=END, kind="LodgingReservation",
        reservation_id="H-1", customer_name="Alex",
    )
    assert schema_generate.gmail_missing_fields(hotel) == [
        "reservationFor.address",
        "reservationFor.telephone",
    ]
    food = schema_generate.reservation("Diner", START)
    assert schema_generate.gmail_missing_fields(food) == [
        "reservationFor.address", "partySize", "reservationNumber", "underName.name",
    ]
    taxi = schema_generate.reservation("Cab", START, kind="TaxiReservation")
    assert schema_generate.gmail_missing_fields(taxi) == []


def test_cli_notes_gmail_required_fields_on_stderr_only():
    completed = subprocess.run(
        [sys.executable, str(SCRIPTS / "schema_generate.py"), "reservation",
         "--provider", "Hotel", "--start", START, "--end", END,
         "--reservation-kind", "LodgingReservation"],
        capture_output=True, text=True, check=False,
    )
    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert result["checkinDate"] == START
    assert "Gmail's reservation markup also requires" in completed.stderr
    assert "reservationFor.address" in completed.stderr


def test_rental_car_gmail_fields_include_the_car_and_booking_number():
    """Gmail's rental-car table marks the car's brand, model and rental
    company, the booking number and potentialAction (Required)."""
    car = schema_generate.reservation(
        "Hertz", START, end=END, kind="RentalCarReservation", customer_name="Alex",
    )
    missing = schema_generate.gmail_missing_fields(car)
    for field in (
        "pickupLocation.name", "pickupLocation.address",
        "dropoffLocation.name", "dropoffLocation.address",
        "reservationFor.brand.name", "reservationFor.model",
        "reservationFor.rentalCompany.name", "reservationNumber", "potentialAction",
    ):
        assert field in missing
    assert "dropoffTime" not in missing
    note = schema_generate.gmail_note(car)
    assert "RentalCar" in note
    assert "checked only in part" not in note
    unnamed = schema_generate.reservation("Hertz", START, end=END, kind="RentalCarReservation")
    assert "underName.name" in schema_generate.gmail_missing_fields(unnamed)


# The three tables below were read in full on 2026-12-23 (pages dated 2026-09-10):
# developers.google.com/workspace/gmail/markup/reference/train-reservation,
# /flight-reservation and /event-reservation.


def test_train_gmail_note_does_not_require_the_passenger_name():
    """Gmail marks underName.name only recommended for trains, but both stations "(required)"."""
    train = schema_generate.reservation("Rail", START, kind="TrainReservation")
    assert schema_generate.gmail_missing_fields(train) == [
        "reservationFor.departureStation.name", "reservationFor.arrivalStation.name",
        "reservationFor.arrivalTime", "reservationNumber",
    ]
    booked = schema_generate.reservation(
        "Rail", START, end=END, kind="TrainReservation", reservation_id="T-1",
    )
    booked["reservationFor"]["departureStation"] = {"@type": "TrainStation", "name": "A"}
    booked["reservationFor"]["arrivalStation"] = {"@type": "TrainStation", "name": "B"}
    assert schema_generate.gmail_missing_fields(booked) == []
    assert schema_generate.gmail_note(booked) is None


def test_flight_and_event_lists_follow_gmails_tables():
    flight = schema_generate.reservation(
        "Air", START, end=END, kind="FlightReservation", reservation_id="F-1", customer_name="Alex")
    assert schema_generate.gmail_missing_fields(flight) == [
        "reservationFor.flightNumber", "reservationFor.airline.name", "reservationFor.airline.iataCode",
        "reservationFor.departureAirport.name", "reservationFor.departureAirport.iataCode",
        "reservationFor.arrivalAirport.name", "reservationFor.arrivalAirport.iataCode",
    ]
    bare = schema_generate.reservation("Air", START, kind="FlightReservation")
    assert schema_generate.gmail_missing_fields(bare)[-3:] == [
        "reservationFor.arrivalTime", "reservationNumber", "underName.name",
    ]
    event = schema_generate.reservation("Hall", START, kind="EventReservation")
    assert schema_generate.gmail_missing_fields(event) == [
        "reservationFor.location.name", "reservationFor.location.address",
        "reservationNumber", "underName.name",
    ]


@pytest.mark.parametrize("kind", ["TaxiReservation"])
def test_gmail_note_says_unchecked_kinds_were_not_checked(kind):
    payload = schema_generate.reservation("Provider", START, kind=kind)
    note = schema_generate.gmail_note(payload)
    assert note is not None
    assert f"Gmail's required fields for {kind} were not checked" in note


def test_gmail_note_is_silent_when_a_fully_read_kind_is_complete():
    payload = schema_generate.reservation(
        "Diner", START, party_size=2, reservation_id="R-1", customer_name="Alex",
    )
    payload["reservationFor"]["address"] = {"@type": "PostalAddress"}
    assert schema_generate.gmail_note(payload) is None


def test_cli_notes_flight_requirements_on_stderr():
    completed = subprocess.run(
        [sys.executable, str(SCRIPTS / "schema_generate.py"), "reservation",
         "--provider", "Air", "--start", START, "--end", END,
         "--reservation-kind", "FlightReservation"],
        capture_output=True, text=True, check=False,
    )
    assert completed.returncode == 0, completed.stderr
    json.loads(completed.stdout)
    assert "reservationFor.departureAirport.iataCode" in completed.stderr
