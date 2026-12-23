"""Keyword Planner setup: no developer token, but the Google Ads scope."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import google_auth  # noqa: E402
import keyword_planner  # noqa: E402

ADS = "https://www.googleapis.com/auth/adwords"
READ = "https://www.googleapis.com/auth/webmasters.readonly"
INDEXING = "https://www.googleapis.com/auth/indexing"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    client = tmp_path / "client_secret.json"
    client.write_text(json.dumps({"installed": {"client_id": "id", "client_secret": "secret"}}))
    config = {"ads_customer_id": "123-456-7890", "oauth_client_path": str(client)}
    built = []

    class FakeAdsClient:
        @staticmethod
        def load_from_dict(data):
            built.append(data)
            return "client"

    monkeypatch.setattr(google_auth, "TOKEN_PATH", str(tmp_path / "oauth-token.json"))
    monkeypatch.setattr(google_auth, "CONFIG_PATH", str(tmp_path / "google-api.json"))
    monkeypatch.setenv("CLOUDSDK_CONFIG", str(tmp_path / "no-gcloud"))
    monkeypatch.setattr(google_auth, "load_config", lambda: config)
    monkeypatch.setattr(keyword_planner, "load_config", lambda: config)
    monkeypatch.setattr(keyword_planner, "HAS_GOOGLE_ADS", True)
    monkeypatch.setattr(keyword_planner, "GoogleAdsClient", FakeAdsClient, raising=False)

    def token(scope):
        (tmp_path / "oauth-token.json").write_text(json.dumps(
            {"access_token": "at", "refresh_token": "rt", "scope": scope}))

    return SimpleNamespace(token=token, built=built, config=config)


def test_no_developer_token_is_needed(setup) -> None:
    setup.token(f"{READ} {ADS}")
    assert keyword_planner._build_ads_client() == ("client", "1234567890")
    assert "developer_token" not in setup.built[0]
    setup.config["ads_developer_token"] = "old"
    keyword_planner._build_ads_client()
    assert setup.built[1]["developer_token"] == "old"


def test_customer_ids_may_be_written_as_numbers(setup) -> None:
    setup.token(f"{READ} {ADS}")
    setup.config.update(ads_customer_id=1234567890, ads_login_customer_id=9876543210)
    assert keyword_planner._build_ads_client() == ("client", "1234567890")
    assert setup.built[0]["login_customer_id"] == "9876543210"


def test_an_empty_customer_id_is_still_reported_as_missing(setup) -> None:
    setup.config["ads_customer_id"] = None
    with pytest.raises(keyword_planner.AdsSetupError, match="No Google Ads customer ID"):
        keyword_planner._build_ads_client()


@pytest.mark.parametrize("call", [
    keyword_planner.generate_keyword_ideas, keyword_planner.get_keyword_volumes,
])
def test_a_missing_scope_names_the_command(setup, call) -> None:
    setup.token(READ)
    error = call(["seo"])["error"]
    assert ADS in error and "--auth --ads --creds" in error
    assert setup.built == []


def test_no_sign_in_names_the_command(setup) -> None:
    assert "--auth --ads --creds" in keyword_planner.get_keyword_volumes(["seo"])["error"]


def test_a_new_sign_in_keeps_the_other_opt_in_scope(setup) -> None:
    setup.token(f"{READ} {INDEXING}")
    assert "--auth --indexing --ads --creds" in google_auth.ads_sign_in_error(setup.config)
    setup.token(f"{READ} {ADS}")
    assert "--auth --indexing --ads --creds" in google_auth.indexing_scope_error()


def test_keyword_planner_is_reported_apart_from_the_tier(setup) -> None:
    setup.token(READ)
    info = google_auth.detect_tier()
    assert info["tier"] == 1 and info["keyword_planner"]["configured"] is False
    assert "Keyword Planner" not in info["capabilities"]
    setup.token(f"{READ} {ADS}")
    info = google_auth.detect_tier()
    assert info["tier"] == 1 and info["keyword_planner"] == {"configured": True, "missing": None}
    assert "Keyword Planner" in info["capabilities"]


def test_ads_scope_is_opt_in() -> None:
    assert ADS not in google_auth.oauth_scopes().split()
    assert ADS in google_auth.oauth_scopes(include_ads=True).split()


def test_ads_flag_without_auth_is_an_error(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "argv", ["google_auth.py", "--ads"])
    with pytest.raises(SystemExit) as exc:
        google_auth.main()
    assert exc.value.code == 1 and "--auth" in capsys.readouterr().err


def test_a_low_access_level_is_explained() -> None:
    def error(name):
        code = SimpleNamespace(authorization_error=SimpleNamespace(name=name))
        return SimpleNamespace(failure=SimpleNamespace(
            errors=[SimpleNamespace(message="Not allowed", error_code=code)]))

    assert "Basic or Standard access" in keyword_planner._ads_error_text(error("DEVELOPER_TOKEN_NOT_APPROVED"))
    assert keyword_planner._ads_error_text(error("USER_PERMISSION_DENIED")) == "Not allowed"
