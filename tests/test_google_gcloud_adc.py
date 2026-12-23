"""claude-seo can use the person's own gcloud sign-in for Google APIs.

A service account (GOOGLE_APPLICATION_CREDENTIALS) may lack access to a
property the person owns; their `gcloud auth application-default login`
account does have it. These tests never touch the network.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import google_auth  # noqa: E402


def _adc(tmp_path: Path, kind: str = "authorized_user") -> Path:
    data = {"type": kind, "client_id": "id", "client_secret": "s", "refresh_token": "r", "account": "person@example.com"}
    (tmp_path / "application_default_credentials.json").write_text(json.dumps(data))
    return tmp_path


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(google_auth, "CONFIG_PATH", str(tmp_path / "google-api.json"))
    monkeypatch.setattr(google_auth, "TOKEN_PATH", str(tmp_path / "oauth-token.json"))
    for name in ("GOOGLE_APPLICATION_CREDENTIALS", "CLAUDE_SEO_GOOGLE_AUTH", "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    gcloud = tmp_path / "gcloud"
    gcloud.mkdir()
    monkeypatch.setenv("CLOUDSDK_CONFIG", str(gcloud))
    return gcloud


def test_gcloud_user_sign_in_is_found(isolated):
    _adc(isolated)
    assert google_auth._load_gcloud_adc()["account"] == "person@example.com"


def test_a_service_account_in_the_gcloud_file_is_not_the_person(isolated):
    _adc(isolated, kind="service_account")
    assert google_auth._load_gcloud_adc() is None


def test_gcloud_is_the_fallback_when_nothing_else_is_configured(isolated):
    _adc(isolated)
    creds = google_auth.get_oauth_credentials(["https://www.googleapis.com/auth/webmasters.readonly"])
    assert creds is not None and creds.refresh_token == "r"
    check = google_auth.check_credentials("gsc")
    assert check["available"] and check["method"] == "gcloud_adc" and check["account"] == "person@example.com"


def test_explicit_choice_beats_a_configured_service_account(isolated, monkeypatch, tmp_path):
    _adc(isolated)
    sa = tmp_path / "sa.json"
    sa.write_text(json.dumps({"type": "service_account", "client_email": "bot@x.iam.gserviceaccount.com", "private_key": "k"}))
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(sa))
    assert google_auth.check_credentials("gsc")["method"] == "service_account"
    monkeypatch.setenv("CLAUDE_SEO_GOOGLE_AUTH", "adc")
    assert google_auth.check_credentials("gsc")["method"] == "gcloud_adc"
    creds = google_auth.get_oauth_credentials(["https://www.googleapis.com/auth/webmasters.readonly"])
    assert creds is not None and getattr(creds, "refresh_token", None) == "r"


def test_no_sign_in_anywhere_still_explains_the_options(isolated):
    check = google_auth.check_credentials("gsc")
    assert not check["available"] and "service account" in check["error"]


def test_cloudsdk_config_expands_a_leading_tilde(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("CLOUDSDK_CONFIG", "~/gcloud-xyz")
    expected = os.path.join(str(tmp_path), "gcloud-xyz", "application_default_credentials.json")
    assert os.path.normpath(google_auth._gcloud_adc_path()) == os.path.normpath(expected)


def test_gcloud_sign_in_is_tier_1_for_search_console_only(isolated):
    """#495: the sign-in worked but was reported as API Key Only."""
    _adc(isolated)
    (isolated.parent / "google-api.json").write_text(
        json.dumps({"api_key": "k", "ga4_property_id": "properties/1"}))
    tier = google_auth.detect_tier()
    assert tier["tier"] == 1
    assert "Search Console" in tier["capabilities"]
    assert not {"Indexing API", "GA4 Organic Traffic"} & set(tier["capabilities"])
    assert google_auth.check_credentials("gsc")["available"] is True
    for service in ("ga4", "indexing"):
        check = google_auth.check_credentials(service)
        assert check["available"] is False and "Search Console only" in check["error"], service


def test_gcloud_choice_and_other_sign_ins_agree_with_the_tier(isolated, monkeypatch, tmp_path):
    _adc(isolated)
    sa = tmp_path / "sa.json"
    sa.write_text(json.dumps({"client_email": "bot@example.com", "private_key": "k"}))
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(sa))
    monkeypatch.setenv("GA4_PROPERTY_ID", "properties/1")
    # The service account is used first, so GA4 and Indexing count.
    assert google_auth.detect_tier()["tier"] == 2
    assert google_auth.check_credentials("ga4")["available"] is True
    monkeypatch.setenv("CLAUDE_SEO_GOOGLE_AUTH", "adc")
    assert google_auth.detect_tier()["tier"] == 1
    assert google_auth.check_credentials("indexing")["available"] is False
    # A service account file that cannot be used falls back to gcloud.
    monkeypatch.delenv("CLAUDE_SEO_GOOGLE_AUTH")
    sa.unlink()
    assert google_auth.detect_tier()["tier"] == 1
    assert google_auth.check_credentials("gsc")["method"] == "gcloud_adc"


def test_setup_text_uses_an_own_oauth_client_for_gcloud(capsys):
    google_auth.print_setup_instructions()
    out = capsys.readouterr().out
    assert "--client-id-file=/path/to/client_secret.json \\\n" in out
    assert "YouTube Data API v3" in out and "Cloud Natural Language API" in out
