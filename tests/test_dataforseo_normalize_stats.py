"""Merchant prices, summary statistics and comparison results, all offline."""

import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import dataforseo_merchant as merchant  # noqa: E402
import dataforseo_normalize as normalize  # noqa: E402


@pytest.mark.parametrize(("values", "expected"), [
    ([], (None, None, None, None, None, None, None)),
    ([10], (10, 10, 10, 10, 10, 10, 0.0)),
    ([0, 100], (0, 100, 50, 25, 50, 75, 50)),
    ([10, 4, 1], (1, 10, 5, 2.5, 4, 7, 3.74)),
    ([40, 10, 30, 20], (10, 40, 25, 17.5, 25, 32.5, 11.18)),
])
def test_population_statistics_and_interpolated_quartiles(values, expected):
    keys = ("min", "max", "mean", "p25", "median", "p75", "std_dev")
    assert normalize.compute_statistics(values) == {**dict(zip(keys, expected)), "count": len(values)}


@pytest.mark.parametrize(("raw", "price"), [
    ("19,99", 19.99), ("1.299,99", 1299.99), ("EUR 19,99", 19.99),
    ("1,299.99", 1299.99), ("1,299", 1299), ("€1 299,90", 1299.90),
    ("1,299,000", 1299000), ("unavailable", None),
])
def test_localized_product_and_seller_prices(raw, price):
    assert merchant._normalize_product({"price": raw}, "google")["price"] == price
    seller = merchant._normalize_seller({"price": raw, "total_price": raw})
    assert seller["price"] == seller["total_price"] == price


def _stats(items, monkeypatch, capsys):
    monkeypatch.setattr(normalize, "read_input", lambda _: items)
    monkeypatch.setattr(sys, "argv", ["dataforseo_normalize.py", "-", "--stats"])
    normalize.main()
    return json.loads(capsys.readouterr().out)


def test_mixed_currencies_have_separate_price_statistics(monkeypatch, capsys):
    result = _stats([{"price": 10, "currency": "USD", "rating": 4},
                     {"price": {"current": 1500, "currency": "JPY"}, "rating": 2},
                     {"price": 0, "currency": "$"}], monkeypatch, capsys)
    stats = result["price_stats"]
    assert stats["mean"] is None and stats["median"] is None
    assert stats["note"]
    assert stats["by_currency"] == {"USD": normalize.compute_statistics([10, 0]),
                                    "JPY": normalize.compute_statistics([1500])}
    assert result["rating_stats"]["mean"] == 3


def test_single_currency_keeps_combined_statistics(monkeypatch, capsys):
    result = _stats([{"price": 10}, {"price": 20}, {"price": None}], monkeypatch, capsys)
    assert result["price_stats"] == normalize.compute_statistics([10, 20])


def test_non_usd_feed_with_unpriced_item_avoids_phantom_usd_bucket(monkeypatch, capsys):
    result = _stats([
        {"price": 10, "currency": "EUR", "rating": 4},
        {"price": 20, "currency": "EUR", "rating": 5},
        {"price": None, "rating": 3},
    ], monkeypatch, capsys)
    assert result["price_stats"] == normalize.compute_statistics([10, 20])
    assert "by_currency" not in result["price_stats"]
    assert "note" not in result["price_stats"]


def test_bool_prices_and_iso_suffix_currency():
    assert normalize._price_parts(True) == (None, None)
    assert normalize._price_parts(False) == (None, None)
    assert normalize._price_parts("$19.99 CAD") == (19.99, "CAD")


def test_explicit_currency_takes_precedence_over_embedded_currency():
    products = normalize.normalize_merchant([
        {"price": "EUR 19,99"}, {"price": "19,99 €"}, {"price": "$19.99", "currency": "CAD"},
    ])
    assert [item["currency"] for item in products] == ["EUR", "EUR", "CAD"]


@pytest.mark.parametrize("label", [
    "Back in stock soon", "coming soon", "available soon", "Pre-order, in stock soon",
    "Back in stock next week", "Will be in stock tomorrow", "Back in stock in 3 days",
    "In stock on May 5", "In stock by Friday",
])
def test_future_availability_is_not_current_stock(label):
    assert normalize._normalize_availability(label) != "in_stock"


def test_in_stock_location_is_not_a_future_date():
    assert normalize._normalize_availability("In stock in store") == "in_stock"


GOOD = {"tasks": [{"result": [{"items": [{"price": 10}, {"price": 30}]}]}]}
BAD = {"error": "task_error", "message": "Invalid Field."}


@pytest.mark.parametrize(("command", "responses", "status", "exit_code"), [
    ("search", [GOOD], "success", 0),
    ("compare", [GOOD, GOOD], "success", 0),
    ("compare", [GOOD, BAD], "partial", 1),
    ("compare", [BAD, GOOD], "partial", 1),
    ("compare", [BAD, BAD], "error", 1),
])
def test_merchant_command_summary(command, responses, status, exit_code, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["merchant.py", command, "cup"])
    monkeypatch.setattr(merchant, "_get_credentials", lambda: ("", ""))
    monkeypatch.setattr(merchant, "_approve", lambda *args: None)
    monkeypatch.setattr(merchant, "_run_task", Mock(side_effect=[(r, {}) for r in responses]))
    code = merchant.main()
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == status
    assert code == exit_code
    if command == "search":
        assert result["summary"]["price_median"] == 20.0
    else:
        for market, response in zip(("google", "amazon"), responses):
            row = result["comparison"][market]
            if "error" in response:
                assert row["error"] == response["message"]
            else:
                assert row["price_median"] == 20.0
