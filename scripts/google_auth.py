#!/usr/bin/env python3
"""
Google API credential management for Claude SEO.

Loads and validates credentials for Google Search Console, PageSpeed Insights,
CrUX, Indexing API, and GA4. Supports service accounts, OAuth web credentials
with token refresh, API keys, and environment variable fallbacks.

Usage:
    python google_auth.py --check                  # Check all credentials
    python google_auth.py --check gsc              # Check specific service
    python google_auth.py --check --json            # JSON output
    python google_auth.py --setup                   # Show setup instructions
    python google_auth.py --tier                    # Show detected credential tier
    python google_auth.py --auth --creds /path/to/client_secret.json  # OAuth browser flow (read-only)
    python google_auth.py --auth --indexing --creds /path/to/client_secret.json  # also grant the Indexing API
    python google_auth.py --auth --ads --creds /path/to/client_secret.json  # also grant the Google Ads API
"""

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from typing import Optional

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
from profile_paths import config_dir_fields, describe_config_dir, profile_dir_or_exit  # noqa: E402

_PROFILE_DIR = profile_dir_or_exit()
CONFIG_PATH = str(_PROFILE_DIR / "google-api.json")
TOKEN_PATH = str(_PROFILE_DIR / "oauth-token.json")

# Service-to-scope mapping
SCOPES = {
    "gsc_readonly": "https://www.googleapis.com/auth/webmasters.readonly",
    "indexing": "https://www.googleapis.com/auth/indexing",
    "ga4": "https://www.googleapis.com/auth/analytics.readonly",
    "ads": "https://www.googleapis.com/auth/adwords",
}

# Permissions that a saved sign-in may hold, also from Claude Blog. Messages print from this list,
# so nothing of the saved file itself is shown.
KNOWN_SCOPES = (*SCOPES.values(), "https://www.googleapis.com/auth/webmasters")

# Which services need which auth type
SERVICE_AUTH = {
    "psi": "api_key",
    "crux": "api_key",
    "crux_history": "api_key",
    "gsc": "oauth_or_sa",
    "indexing": "oauth_or_sa",
    "ga4": "oauth_or_sa",
}

# Least privilege: the default sign-in can only read. No script calls a
# Search Console write method, and only indexing_notify.py publishes, so the
# Indexing scope is granted on request with `--auth --indexing`. The Google Ads
# API has one scope, which is not read-only, so it is opt-in too (`--auth --ads`).
OAUTH_SCOPES = f"{SCOPES['gsc_readonly']} {SCOPES['ga4']}"
INDEXING_SCOPE = SCOPES["indexing"]
ADS_SCOPE = SCOPES["ads"]
INDEXING_AUTH_COMMAND = (
    "python scripts/google_auth.py --auth --indexing --creds /path/to/client_secret.json"
)
OAUTH_REDIRECT_URI = "http://localhost:8085"
ALLOWED_TOKEN_URIS = frozenset({
    "https://oauth2.googleapis.com/token",
    "https://www.googleapis.com/oauth2/v4/token",
})
ALLOWED_AUTH_URIS = frozenset({
    "https://accounts.google.com/o/oauth2/auth",
    "https://accounts.google.com/o/oauth2/v2/auth",
})
# How long --auth waits for the browser redirect, and how long the pending
# sign-in (state + PKCE verifier) stays usable for a manual --exchange.
SIGNIN_WAIT_SECONDS = 300
SIGNIN_PENDING_MAX_AGE = 600
# A redirect connection that sends no request is dropped after this many
# seconds, so it cannot hold the single-threaded server.
SIGNIN_REQUEST_TIMEOUT = 10

# Human-readable service names
SERVICE_NAMES = {
    "psi": "PageSpeed Insights v5",
    "crux": "Chrome UX Report (CrUX) API",
    "crux_history": "CrUX History API",
    "gsc": "Google Search Console API",
    "indexing": "Google Indexing API v3",
    "ga4": "GA4 Data API v1beta",
}

_GOOGLE_API_KEY_PREFIX = "AI" + "za"
_GOOGLE_API_KEY_RE = re.compile(_GOOGLE_API_KEY_PREFIX + r"[0-9A-Za-z_-]+")
_GOOGLE_KEY_QUERY_RE = re.compile(r"([?&])key=[^&\s'\"<>)]*(&?)")
_GOOGLE_KEY_BARE_RE = re.compile(r"\bkey=[^&\s'\"<>)]*")
_OAUTH_JSON_SECRET_RE = re.compile(
    r'("(?:access_token|refresh_token|client_secret|id_token|code_verifier|code)"\s*:\s*")[^"]*(")',
    re.IGNORECASE,
)
_OAUTH_PARAM_SECRET_RE = re.compile(
    r"\b(access_token|refresh_token|client_secret|id_token|code_verifier|token|secret)=[^&\s'\"<>)]+",
    re.IGNORECASE,
)
_OAUTH_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._~+/-]+=*", re.IGNORECASE)
_OAUTH_TOKEN_LITERAL_RE = re.compile(
    r"(?:ya29\.[0-9A-Za-z._-]+|1//[0-9A-Za-z._-]+|GOCSPX-[0-9A-Za-z._-]+)"
)
_WINDOWS_SID_RE = re.compile(r"S-\d-\d+(?:-\d+)+")


def google_api_key_headers(api_key: str) -> dict:
    """Return the canonical header form for Google API key auth."""
    return {"X-Goog-Api-Key": api_key}


def redact_google_api_key(value: object) -> str:
    """Remove Google API keys from exception/output strings."""
    text = str(value)
    def drop_query_key(match: re.Match) -> str:
        separator, trailing_amp = match.groups()
        if separator == "?" and trailing_amp:
            return "?"
        if separator == "&" and trailing_amp:
            return "&"
        return ""

    text = _GOOGLE_KEY_QUERY_RE.sub(drop_query_key, text)
    text = text.replace("?&", "?")
    text = _GOOGLE_KEY_BARE_RE.sub("google_api_key_redacted", text)
    return _GOOGLE_API_KEY_RE.sub("GOOGLE_API_KEY_REDACTED", text)


def _redact_oauth_exception(exc: BaseException, max_len: int = 200) -> str:
    """Format an OAuth exception safely with tokens/secrets redacted and bounded length."""
    detail = redact_google_api_key(exc)
    detail = _OAUTH_JSON_SECRET_RE.sub(r"\1<redacted>\2", detail)
    detail = _OAUTH_PARAM_SECRET_RE.sub(r"\1=<redacted>", detail)
    detail = _OAUTH_BEARER_RE.sub("Bearer <redacted>", detail)
    detail = _OAUTH_TOKEN_LITERAL_RE.sub("<redacted>", detail)
    detail = " ".join(detail.split())
    prefix = type(exc).__name__
    msg = f"{prefix}: {detail}" if detail else prefix
    if len(msg) > max_len:
        msg = msg[: max_len - 3] + "..."
    return msg


def _validate_oauth_endpoint(uri: object, allowed: frozenset, label: str) -> str:
    """Enforce a strict HTTPS allowlist on Google OAuth endpoints from client JSON."""
    if not isinstance(uri, str) or uri not in allowed:
        raise ValueError(
            f"Untrusted OAuth {label} in client credentials: "
            f"must be one of {sorted(allowed)}"
        )
    return uri


def _get_windows_current_user_sid() -> Optional[str]:
    """Resolve the current Windows user SID via `whoami /user /fo csv /nh`."""
    if os.name != "nt":
        return None
    env_sid = os.environ.get("CLAUDE_SEO_WIN_SID", "").strip()
    if env_sid and _WINDOWS_SID_RE.fullmatch(env_sid):
        return env_sid
    try:
        result = subprocess.run(
            ["whoami", "/user", "/fo", "csv", "/nh"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0 and getattr(result, "stdout", None):
            match = _WINDOWS_SID_RE.search(result.stdout)
            if match:
                return match.group(0)
    except Exception:
        pass
    return None


def _restrict_to_current_user_windows(path: str) -> None:
    """Best-effort Windows NTFS ACL restriction to the current user by SID.

    Prefers `*<SID>:F` so renamed, domain, or localized accounts always match.
    Falls back to `USERDOMAIN\\USERNAME` or `USERNAME` only if SID lookup fails.
    """
    if os.name != "nt":
        return
    sid = _get_windows_current_user_sid()
    if sid:
        grantee = f"*{sid}:F"
        label = sid
    else:
        user = os.environ.get("USERNAME", "").strip()
        if not user:
            print(
                f"Warning: could not resolve current user SID and USERNAME is not set; "
                f"could not restrict {path} to the current user",
                file=sys.stderr,
            )
            return
        domain = os.environ.get("USERDOMAIN", "").strip()
        principal = f"{domain}\\{user}" if domain else user
        grantee = f"{principal}:F"
        label = principal
    try:
        result = subprocess.run(
            ["icacls", path, "/inheritance:r", "/grant:r", grantee],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            detail = (getattr(result, "stderr", "") or getattr(result, "stdout", "") or "").strip()
            print(
                f"Warning: icacls could not restrict {path} to {label} "
                f"(exit {result.returncode}): {detail}",
                file=sys.stderr,
            )
    except Exception as exc:
        print(
            f"Warning: could not restrict {path} to the current user via icacls: {exc}",
            file=sys.stderr,
        )


def load_config() -> dict:
    """
    Load configuration from config file with environment variable fallbacks.

    Reads CONFIG_PATH (google-api.json in the profile directory, see
    profile_paths.py) first. Any missing fields are filled from environment
    variables.

    Returns:
        Dictionary with keys: service_account_path, api_key,
        default_property, ga4_property_id. Missing values are None.
    """
    config = {
        "service_account_path": None,
        "api_key": None,
        "default_property": None,
        "ga4_property_id": None,
    }

    # Load from config file
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r") as f:
                file_config = json.load(f)
            config.update({k: v for k, v in file_config.items() if v})
        except (json.JSONDecodeError, IOError) as e:
            print(f"Warning: Could not read config file: {e}", file=sys.stderr)

    # Environment variable fallbacks
    if not config["service_account_path"]:
        config["service_account_path"] = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")

    if not config["api_key"]:
        config["api_key"] = os.environ.get("GOOGLE_API_KEY")

    if not config["ga4_property_id"]:
        config["ga4_property_id"] = os.environ.get("GA4_PROPERTY_ID")

    if not config["default_property"]:
        config["default_property"] = os.environ.get("GSC_PROPERTY")

    return config


def get_service_account_credentials(scopes: list):
    """
    Load Google service account credentials.

    Args:
        scopes: List of OAuth scope URLs.

    Returns:
        google.oauth2.service_account.Credentials object, or None on failure.
    """
    try:
        from google.oauth2 import service_account
    except ImportError:
        print(
            "Error: google-auth library required. "
            "Install with: pip install google-auth",
            file=sys.stderr,
        )
        return None

    config = load_config()
    sa_path = config.get("service_account_path")

    if not sa_path:
        return None

    sa_path = os.path.expanduser(sa_path)
    if not os.path.exists(sa_path):
        print(
            f"Error: Service account file not found: {sa_path}",
            file=sys.stderr,
        )
        return None

    try:
        credentials = service_account.Credentials.from_service_account_file(
            sa_path, scopes=scopes
        )
        return credentials
    except Exception as e:
        print(f"Error loading service account: {e}", file=sys.stderr)
        return None


def _gcloud_adc_path() -> str:
    """Where `gcloud auth application-default login` writes the user's credentials."""
    config_dir = os.path.expanduser(os.environ.get("CLOUDSDK_CONFIG", ""))
    if not config_dir:
        if sys.platform == "win32" and os.environ.get("APPDATA"):
            config_dir = os.path.join(os.environ["APPDATA"], "gcloud")
        else:
            config_dir = os.path.expanduser("~/.config/gcloud")
    return os.path.join(config_dir, "application_default_credentials.json")


def _load_gcloud_adc() -> Optional[dict]:
    """The gcloud user sign-in, if one exists. Only `authorized_user` counts:
    a service account file here is not the person's own access."""
    path = _gcloud_adc_path()
    try:
        with open(path, "r") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    if data.get("type") != "authorized_user" or not data.get("refresh_token"):
        return None
    return data


def _prefers_gcloud() -> bool:
    """CLAUDE_SEO_GOOGLE_AUTH=adc picks the gcloud sign-in even when a service
    account is configured (which may not have access to every property)."""
    return os.environ.get("CLAUDE_SEO_GOOGLE_AUTH", "").strip().lower() in ("adc", "gcloud")


def get_gcloud_credentials(scopes: list):
    """Credentials from the person's own gcloud sign-in
    (`gcloud auth application-default login`), or None.

    Read from the gcloud file directly, never through google.auth.default(),
    which would load GOOGLE_APPLICATION_CREDENTIALS (a service account) first.
    """
    if _load_gcloud_adc() is None:
        return None
    try:
        from google.oauth2.credentials import Credentials
        # Refresh with the scopes granted at `gcloud auth application-default login`:
        # asking for others (say, full webmasters over webmasters.readonly) fails
        # with invalid_scope. `scopes` is accepted for symmetry and not sent.
        return Credentials.from_authorized_user_file(_gcloud_adc_path())
    except Exception as e:
        print(f"gcloud sign-in could not be used: {type(e).__name__}", file=sys.stderr)
        return None


def _load_oauth_client(creds_path: str) -> Optional[dict]:
    """Load OAuth client credentials from a client_secret JSON file."""
    try:
        with open(creds_path, "r") as f:
            data = json.load(f)
        return data.get("web", data.get("installed", {}))
    except (json.JSONDecodeError, IOError) as e:
        print(f"Error reading OAuth client file: {e}", file=sys.stderr)
        return None


def _chmod_quiet(path: str, mode: int) -> None:
    """Best-effort chmod that swallows errors (e.g. on filesystems that don't
    support POSIX permissions). Used to remediate legacy 0o644 token files
    written by v1.9.x without forcing the user to re-auth."""
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _load_oauth_token() -> Optional[dict]:
    """Load saved OAuth token from TOKEN_PATH.

    Also remediates legacy file permissions: v1.9.x wrote tokens with the
    umask default (typically 0o644, world-readable). Each load forces the
    file to 0o600 so users upgrading to v2 are protected without a re-auth.
    """
    if not os.path.exists(TOKEN_PATH):
        return None
    _chmod_quiet(TOKEN_PATH, 0o600)
    _restrict_to_current_user_windows(TOKEN_PATH)
    try:
        with open(TOKEN_PATH, "r") as f:
            token_data = json.load(f)
    except (json.JSONDecodeError, IOError):
        return None
    # A token file holding a JSON string or list is not a token.
    return token_data if isinstance(token_data, dict) else None


def _save_oauth_token(token_data: dict):
    """Save OAuth token to TOKEN_PATH with secure (0o600) permissions.

    The client secret never belongs in the token file. It is dropped here, so
    a hand-edited or foreign token file is cleaned on the next save.
    """
    token_data = {k: v for k, v in token_data.items() if k != "client_secret"}
    _write_private_json(TOKEN_PATH, token_data)


def _write_private_json(path: str, data: dict):
    """Write JSON to ``path`` atomically with secure (0o600 / Windows SID ACL) permissions.

    Stages to a same-directory temp file, applies 0o600 on POSIX and a
    SID-based NTFS ACL on Windows BEFORE ``os.replace``, so the credential
    file is never world-readable or half-written even briefly.
    """
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    if os.path.exists(path):
        _chmod_quiet(path, 0o600)

    prefix = f".{os.path.basename(path)}."
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=prefix, suffix=".tmp")
    try:
        fchmod = getattr(os, "fchmod", None)
        if fchmod is not None:
            try:
                fchmod(fd, 0o600)
            except OSError:
                pass  # FS may not support fchmod (e.g. some Windows filesystems)
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        _chmod_quiet(tmp_path, 0o600)
        _restrict_to_current_user_windows(tmp_path)
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _pending_flow_path() -> str:
    """Where an unfinished --auth keeps its state and PKCE verifier."""
    return os.path.join(os.path.dirname(TOKEN_PATH), "oauth-pending.json")


def _pkce_pair() -> tuple[str, str]:
    """Return a PKCE (code_verifier, S256 code_challenge) pair (RFC 7636)."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _save_pending_flow(state: str, code_verifier: str):
    """Persist the pending sign-in so a manual --exchange can finish it."""
    _write_private_json(_pending_flow_path(), {
        "state": state,
        "code_verifier": code_verifier,
        "redirect_uri": OAUTH_REDIRECT_URI,
        "created_at": time.time(),
    })


def _clear_pending_flow():
    try:
        os.remove(_pending_flow_path())
    except OSError:
        pass


def _load_pending_flow() -> Optional[dict]:
    """Load the pending sign-in, or None when absent, unreadable or expired."""
    path = _pending_flow_path()
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r") as f:
            data = json.load(f)
    except (json.JSONDecodeError, IOError):
        return None
    try:
        age = time.time() - float(data["created_at"])
    except (KeyError, TypeError, ValueError):
        age = -1
    if (
        not isinstance(data, dict)
        or not data.get("state")
        or not data.get("code_verifier")
        or data.get("redirect_uri") != OAUTH_REDIRECT_URI
        or not 0 <= age <= SIGNIN_PENDING_MAX_AGE
    ):
        _clear_pending_flow()
        return None
    return data


def _states_match(returned: str, expected: str) -> bool:
    """Constant-time state check that also handles non-ASCII input.

    hmac.compare_digest refuses str values with non-ASCII characters, so a
    crafted ``state`` would raise instead of being rejected. Compare bytes.
    """
    return hmac.compare_digest(returned.encode("utf-8"), expected.encode("utf-8"))


def _manual_exchange_inputs(code_or_url: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """Turn --exchange --code input into (code, code_verifier, error).

    Accepts the bare code or the full redirect URL from the address bar.
    When a URL is pasted, its ``state`` must match the pending sign-in.
    """
    import urllib.parse

    pending = _load_pending_flow()
    if not pending:
        # Every sign-in sends a PKCE challenge, so Google refuses a code
        # exchanged without its verifier. Say so instead of sending it.
        return None, None, "No pending sign-in (missing or expired). Run --auth again."
    verifier = pending["code_verifier"]
    value = code_or_url.strip()
    if not value.lower().startswith(("http://", "https://")):
        return value, verifier, None
    params = urllib.parse.parse_qs(urllib.parse.urlparse(value).query)
    if "error" in params:
        return None, None, f"Google returned an error: {params['error'][0]}"
    code = params.get("code", [None])[0]
    if not code:
        return None, None, "The pasted URL has no 'code' parameter."
    returned_state = params.get("state", [""])[0]
    if not _states_match(returned_state, pending["state"]):
        return None, None, "The pasted URL does not belong to the pending sign-in. Run --auth again."
    return code, verifier, None


def _persist_oauth_client_path(creds_path: str):
    """
    Persist the absolute path to the OAuth client_secret JSON file in the
    user config so future refresh_token flows can locate the client_secret
    without re-prompting. Stores the PATH only; never the secret itself.

    Closes the bug where every OAuth user 401'd within 1 hour because the
    refresh path could not find oauth_client_path in config.
    """
    abs_path = os.path.abspath(os.path.expanduser(creds_path))
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    config = {}
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r") as f:
                config = json.load(f)
        except (json.JSONDecodeError, IOError):
            config = {}
    config["oauth_client_path"] = abs_path
    _write_private_json(CONFIG_PATH, config)


def _refresh_oauth_token(client: dict, token_data: dict) -> Optional[dict]:
    """Refresh an expired OAuth token using the refresh_token."""
    import urllib.parse
    import urllib.request

    if not token_data.get("refresh_token"):
        return None

    token_uri = _validate_oauth_endpoint(
        client.get("token_uri", "https://oauth2.googleapis.com/token"),
        ALLOWED_TOKEN_URIS,
        "token_uri",
    )

    params = urllib.parse.urlencode({
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "refresh_token": token_data["refresh_token"],
        "grant_type": "refresh_token",
    }).encode()

    try:
        req = urllib.request.Request(token_uri, data=params)
        with urllib.request.urlopen(req, timeout=30) as resp:
            new_data = json.loads(resp.read())
        token_data["access_token"] = new_data["access_token"]
        token_data["expires_at"] = time.time() + new_data.get("expires_in", 3600)
        _save_oauth_token(token_data)
        return token_data
    except Exception as e:
        print(f"Error refreshing OAuth token: {_redact_oauth_exception(e)}", file=sys.stderr)
        return None


def get_oauth_credentials(scopes: list):
    """
    Get OAuth credentials from saved token, refreshing if needed.

    Falls back to service account if no OAuth token is available.

    Args:
        scopes: List of OAuth scope URLs (used for service account fallback).

    Returns:
        google.oauth2.credentials.Credentials or service_account.Credentials, or None.
    """
    config = load_config()

    # An explicit choice of the person's own gcloud sign-in wins.
    if _prefers_gcloud():
        creds = get_gcloud_credentials(scopes)
        if creds is not None:
            return creds

    # Try OAuth token first
    token_data = _load_oauth_token()
    if token_data and token_data.get("access_token"):
        # Check if token needs refresh
        if time.time() > token_data.get("expires_at", 0) - 60:
            oauth_creds_path = config.get("oauth_client_path")
            if oauth_creds_path:
                client = _load_oauth_client(os.path.expanduser(oauth_creds_path))
                if client:
                    token_data = _refresh_oauth_token(client, token_data)
                    if not token_data:
                        print("OAuth token refresh failed. Re-run --auth.", file=sys.stderr)
                        return get_service_account_credentials(scopes)

        if token_data and token_data.get("access_token"):
            try:
                from google.oauth2.credentials import Credentials
                # Read client_secret from client file, never from stored token
                client_secret = None
                oauth_path = config.get("oauth_client_path")
                if oauth_path:
                    client_data = _load_oauth_client(os.path.expanduser(oauth_path))
                    if client_data:
                        client_secret = client_data.get("client_secret")
                return Credentials(
                    token=token_data["access_token"],
                    refresh_token=token_data.get("refresh_token"),
                    token_uri="https://oauth2.googleapis.com/token",
                    client_id=token_data.get("client_id"),
                    client_secret=client_secret,
                )
            except ImportError:
                print("Error: google-auth required. Install with: pip install google-auth", file=sys.stderr)

    # Fall back to service account, then to the person's gcloud sign-in.
    return get_service_account_credentials(scopes) or get_gcloud_credentials(scopes)


def oauth_scopes(include_indexing: bool = False, include_ads: bool = False) -> str:
    """The space-separated scopes --auth asks for: read-only unless
    ``include_indexing`` adds the Indexing API (`--auth --indexing`) or
    ``include_ads`` adds the Google Ads API (`--auth --ads`)."""
    scopes = [OAUTH_SCOPES]
    if include_indexing:
        scopes.append(INDEXING_SCOPE)
    if include_ads:
        scopes.append(ADS_SCOPE)
    return " ".join(scopes)


def _token_has_scope(token_data: Optional[dict], scope: str) -> Optional[bool]:
    """Whether a saved OAuth token was granted ``scope``.

    None when the token does not record its scopes, so the caller can let
    the API decide instead of refusing a token that may well be valid.
    """
    if not isinstance(token_data, dict):
        return None
    granted = token_data.get("scope")
    if isinstance(granted, (list, tuple)):
        granted = " ".join(str(item) for item in granted)
    if not isinstance(granted, str) or not granted.strip():
        return None
    return scope in granted.split()


def _warn_about_lost_scopes(new_scopes: str) -> None:
    """Say which permissions of the saved sign-in the new one will not have."""
    granted = (_load_oauth_token() or {}).get("scope")
    lost = [s for s in granted.split() if s not in new_scopes.split()] if isinstance(granted, str) else []
    if not lost:
        return
    names = [scope for scope in KNOWN_SCOPES if scope in lost]
    if set(lost) - set(KNOWN_SCOPES):
        names.append("access that another tool asked for")
    print(
        "Note: this sign-in replaces the saved one, which Claude Blog uses too. "
        f"The new one will not have: {', '.join(names)}.",
        file=sys.stderr,
    )
    flags = [f for f, s in (("--indexing", INDEXING_SCOPE), ("--ads", ADS_SCOPE)) if s in lost]
    if flags:
        print(f"To keep that access, stop and add {' '.join(flags)}.", file=sys.stderr)


def _reauth_command(token_data: Optional[dict], wanted_scope: str) -> str:
    """The sign-in command that adds ``wanted_scope``.

    A new sign-in replaces the saved token, so an opt-in scope the token
    already has is asked for again.
    """
    flags = [
        flag
        for flag, scope in (("--indexing", INDEXING_SCOPE), ("--ads", ADS_SCOPE))
        if scope == wanted_scope or _token_has_scope(token_data, scope)
    ]
    return (
        f"python scripts/google_auth.py --auth {' '.join(flags)} "
        "--creds /path/to/client_secret.json"
    )


def ads_sign_in_error(config: dict) -> Optional[str]:
    """Why keyword_planner.py cannot use the saved sign-in, with the command
    to run, or None when nothing is known to be missing.

    Keyword Planner reads only the saved OAuth token and its client file. A
    service account or a gcloud sign-in is not used for the Google Ads API.
    """
    token_data = _load_oauth_token()
    command = _reauth_command(token_data, ADS_SCOPE)
    if not token_data or not token_data.get("refresh_token"):
        return f"No saved Google sign-in for the Google Ads API. Sign in with:\n  {command}"
    if _token_has_scope(token_data, ADS_SCOPE) is False:
        return (
            "The saved Google sign-in was not granted the Google Ads API scope "
            f"({ADS_SCOPE}). To grant it, sign in again with:\n  {command}"
        )
    if not config.get("oauth_client_path"):
        return (
            f"No 'oauth_client_path' in {CONFIG_PATH}. Signing in saves it:\n  {command}"
        )
    return None


def keyword_planner_status(config: dict) -> dict:
    """Whether Keyword Planner is configured. It does not depend on the tier.

    ``configured`` says the settings are present. The access level of the
    Google Cloud project is known only to Google and is not checked here.
    """
    if not config.get("ads_customer_id"):
        missing = f"Add 'ads_customer_id' to {CONFIG_PATH}"
    else:
        missing = ads_sign_in_error(config)
    return {"configured": missing is None, "missing": missing}


def indexing_scope_error() -> Optional[str]:
    """A message with the command to run when the saved sign-in cannot use
    the Indexing API, or None when it can or when that cannot be told here.

    Mirrors the order in get_oauth_credentials: a chosen gcloud sign-in and a
    service account are not judged (their scopes are not recorded in a file
    this module reads); a saved OAuth token is, because it is used first.
    """
    if _prefers_gcloud() and _load_gcloud_adc() is not None:
        return None
    token_data = _load_oauth_token()
    if not token_data or not token_data.get("access_token"):
        return None
    if _token_has_scope(token_data, INDEXING_SCOPE) is not False:
        return None
    return (
        "The saved Google sign-in is read-only and was not granted the Indexing "
        f"API scope ({INDEXING_SCOPE}). To grant it, sign in again with:\n"
        f"  {_reauth_command(token_data, INDEXING_SCOPE)}"
    )


def run_oauth_flow(
    creds_path: str, include_indexing: bool = False, include_ads: bool = False,
):
    """
    Run OAuth browser-based authentication flow.

    Opens a browser for consent, captures the auth code via local HTTP server,
    exchanges for tokens, and saves them.

    Args:
        creds_path: Path to the OAuth client_secret JSON file.
        include_indexing: Also ask for the Indexing API scope. Off by
            default, so a plain sign-in is read-only.
        include_ads: Also ask for the Google Ads API scope (Keyword
            Planner). Off by default.
    """
    import http.server
    import urllib.parse
    import urllib.request
    import webbrowser

    client = _load_oauth_client(creds_path)
    if not client:
        print("Error: Could not load OAuth client credentials.", file=sys.stderr)
        sys.exit(1)

    auth_uri = _validate_oauth_endpoint(
        client.get("auth_uri", "https://accounts.google.com/o/oauth2/auth"),
        ALLOWED_AUTH_URIS,
        "auth_uri",
    )
    _validate_oauth_endpoint(
        client.get("token_uri", "https://oauth2.googleapis.com/token"),
        ALLOWED_TOKEN_URIS,
        "token_uri",
    )

    _warn_about_lost_scopes(oauth_scopes(include_indexing, include_ads))

    # state binds the redirect to this run (CSRF); PKCE binds the code to
    # this machine. Both are kept on disk for the manual --exchange path.
    _clear_pending_flow()
    state = secrets.token_urlsafe(32)
    code_verifier, code_challenge = _pkce_pair()
    _save_pending_flow(state, code_verifier)

    auth_url = (
        auth_uri
        + "?"
        + urllib.parse.urlencode({
            "client_id": client["client_id"],
            "redirect_uri": OAUTH_REDIRECT_URI,
            "response_type": "code",
            "scope": oauth_scopes(include_indexing, include_ads),
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        })
    )

    result = {"code": None, "error": None}

    class Handler(http.server.BaseHTTPRequestHandler):
        # A connection that never sends a request must not stall the wait.
        timeout = SIGNIN_REQUEST_TIMEOUT

        def do_GET(self):
            params = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            returned_state = params.get("state", [""])[0]
            if not _states_match(returned_state, state):
                # Not our redirect (a stray request or a forged one): refuse
                # it and keep waiting for the real one.
                self.send_response(400)
                self.end_headers()
                return
            if "error" in params:
                result["error"] = params["error"][0]
                self.send_response(400)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<h1>Authentication was not completed.</h1><p>Close this tab.</p>")
            elif "code" in params:
                result["code"] = params["code"][0]
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<h1>Authentication successful!</h1><p>Close this tab.</p>")
            else:
                self.send_response(400)
                self.end_headers()

        def log_message(self, *a):
            pass

    port = urllib.parse.urlparse(OAUTH_REDIRECT_URI).port or 80
    server = http.server.HTTPServer(("localhost", port), Handler)

    # CodeQL flags this print as clear-text logging because auth_url derives
    # from the OAuth client file. The URL holds only the public client_id,
    # state and PKCE challenge, never the secret; the alert (#1) is dismissed
    # as a false positive and reopens if this line changes.
    print(f"\nOpen this URL in your browser:\n\n{auth_url}\n")
    print(f"Waiting up to {SIGNIN_WAIT_SECONDS} seconds for authentication...")

    try:
        webbrowser.open(auth_url)
    except Exception:
        pass

    deadline = time.monotonic() + SIGNIN_WAIT_SECONDS
    try:
        while result["code"] is None and result["error"] is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            server.timeout = remaining
            server.handle_request()
    finally:
        server.server_close()

    if result["error"]:
        _clear_pending_flow()
        print(f"\nGoogle returned an error: {result['error']}", file=sys.stderr)
        sys.exit(1)

    if not result["code"]:
        # Restart the pending flow's clock so the manual window below is
        # measured from now, not from before the wait.
        _save_pending_flow(state, code_verifier)
        print("\nAuthentication failed or timed out.", file=sys.stderr)
        print("If the browser showed 'localhost refused to connect', copy the full URL")
        print(f"from the browser address bar within {SIGNIN_PENDING_MAX_AGE // 60} minutes and run:")
        print(f"  python scripts/google_auth.py --exchange --creds {creds_path} --code 'THE_FULL_URL'")
        sys.exit(1)

    # Exchange code for tokens
    _exchange_code(client, result["code"], creds_path, code_verifier)


def _exchange_code(
    client: dict,
    code: str,
    creds_path: Optional[str] = None,
    code_verifier: Optional[str] = None,
):
    """Exchange an authorization code for tokens.

    If creds_path is provided, persist its absolute path to the user config
    as 'oauth_client_path' so subsequent refresh flows can locate the
    client_secret file without re-prompting. ``code_verifier`` is the PKCE
    verifier of the sign-in that produced ``code``.
    """
    import urllib.parse
    import urllib.request

    token_uri = _validate_oauth_endpoint(
        client.get("token_uri", "https://oauth2.googleapis.com/token"),
        ALLOWED_TOKEN_URIS,
        "token_uri",
    )

    fields = {
        "code": code,
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "redirect_uri": OAUTH_REDIRECT_URI,
        "grant_type": "authorization_code",
    }
    if code_verifier:
        fields["code_verifier"] = code_verifier
    params = urllib.parse.urlencode(fields).encode()

    try:
        req = urllib.request.Request(token_uri, data=params)
        with urllib.request.urlopen(req, timeout=30) as resp:
            token_data = json.loads(resp.read())
        token_data["expires_at"] = time.time() + token_data.get("expires_in", 3600)
        token_data["client_id"] = client["client_id"]
        # SECURITY: Never store client_secret in token file. It stays in client_secret.json only.
        token_data.pop("client_secret", None)
        _save_oauth_token(token_data)
        _clear_pending_flow()
        print("OAuth token saved successfully!")

        # Persist oauth_client_path so refresh works after process restart.
        # This is the PATH, never the client_secret value itself.
        if creds_path:
            try:
                _persist_oauth_client_path(creds_path)
                print(f"OAuth client path persisted to {CONFIG_PATH}")
            except Exception as e:
                print(
                    f"Warning: Could not persist oauth_client_path: {_redact_oauth_exception(e)}. "
                    f"Add 'oauth_client_path' to {CONFIG_PATH} manually for "
                    f"automatic token refresh.",
                    file=sys.stderr,
                )

        print(f"\nToken saved to: {TOKEN_PATH}")
    except Exception as e:
        print(f"Error exchanging authorization code: {_redact_oauth_exception(e)}", file=sys.stderr)
        sys.exit(1)


def validate_url(url: str) -> bool:
    """
    Validate a URL for use with Google APIs. Rejects private/loopback addresses.

    Args:
        url: URL string to validate.

    Returns:
        True if the URL is a valid public http/https URL, False otherwise.

    Note:
        Back-compat wrapper around :func:`url_safety.validate_url`. The shared
        module is the canonical implementation and adds DNS-rebinding-safe
        helpers (``validate_url_strict``, ``safe_requests_get``) that
        ``fetch_page.py`` and ``render_page.py`` use before opening sockets.
    """
    # Lazy import: avoids a hard requirement on url_safety for callers that
    # only need google_auth's other helpers (e.g. token refresh) and keeps
    # the import graph one-directional.
    from url_safety import validate_url as _validate_url

    return _validate_url(url)


def get_api_key() -> Optional[str]:
    """
    Get the Google API key from config or environment.

    Returns:
        API key string, or None if not configured.
    """
    config = load_config()
    return config.get("api_key")


def build_service(api_name: str, version: str, scopes: list):
    """
    Build a Google API discovery service client.

    Args:
        api_name: API name (e.g., 'searchconsole', 'indexing', 'pagespeedonline').
        version: API version (e.g., 'v1', 'v3', 'v5').
        scopes: OAuth scopes needed.

    Returns:
        googleapiclient.discovery.Resource object, or None on failure.
    """
    try:
        from googleapiclient.discovery import build
    except ImportError:
        print(
            "Error: google-api-python-client required. "
            "Install with: pip install google-api-python-client",
            file=sys.stderr,
        )
        return None

    credentials = get_oauth_credentials(scopes)
    if not credentials:
        return None

    try:
        service = build(api_name, version, credentials=credentials)
        return service
    except Exception as e:
        print(f"Error building {api_name} service: {e}", file=sys.stderr)
        return None


def _service_account_fields_present(config: dict) -> bool:
    """Whether the configured service account file can be read and is complete."""
    sa_path = config.get("service_account_path")
    if not sa_path:
        return False
    try:
        with open(os.path.expanduser(sa_path), "r") as f:
            sa_data = json.load(f)
    except (OSError, ValueError):
        return False
    return isinstance(sa_data, dict) and "client_email" in sa_data and "private_key" in sa_data


def _uses_gcloud_sign_in(config: dict, token_data: Optional[dict]) -> bool:
    """Whether get_oauth_credentials() would use the gcloud sign-in: chosen with
    CLAUDE_SEO_GOOGLE_AUTH=adc, or the only sign-in that can be used."""
    if _load_gcloud_adc() is None:
        return False
    if _prefers_gcloud():
        return True
    if token_data and token_data.get("access_token"):
        return False
    return not _service_account_fields_present(config)


def _gcloud_scope_error(service: str) -> str:
    """Why a gcloud sign-in is not counted for GA4 or the Indexing API."""
    scope = SCOPES["ga4"] if service == "ga4" else INDEXING_SCOPE
    flag = " --indexing" if service == "indexing" else ""
    return (
        "A gcloud sign-in is counted for Search Console only. Its file does not record "
        f"which scopes were granted, so {scope} cannot be confirmed here. Use a service "
        f"account, or run: python scripts/google_auth.py --auth{flag} --creds "
        "/path/to/client_secret.json (and unset CLAUDE_SEO_GOOGLE_AUTH). If you added "
        "that scope to the gcloud sign-in yourself, run the report script directly."
    )


def check_credentials(service: str) -> dict:
    """
    Validate credentials for a specific Google API service.

    Args:
        service: One of 'psi', 'crux', 'crux_history', 'gsc', 'indexing', 'ga4'.

    Returns:
        Dictionary with:
            - available: bool
            - method: 'api_key' or 'service_account'
            - service: service name
            - error: error message or None
    """
    result = {
        "available": False,
        "method": SERVICE_AUTH.get(service, "unknown"),
        "service": SERVICE_NAMES.get(service, service),
        "error": None,
    }

    config = load_config()

    if SERVICE_AUTH.get(service) == "api_key":
        api_key = config.get("api_key")
        if api_key:
            result["available"] = True
        else:
            result["error"] = (
                "No API key found. Set GOOGLE_API_KEY environment variable "
                f"or add 'api_key' to {CONFIG_PATH}"
            )

    elif SERVICE_AUTH.get(service) == "oauth_or_sa":
        # Check OAuth token first
        token_data = _load_oauth_token()
        if _uses_gcloud_sign_in(config, token_data):
            result["method"] = "gcloud_adc"
            result["account"] = _load_gcloud_adc().get("account")
            if service in ("ga4", "indexing"):
                result["error"] = _gcloud_scope_error(service)
            else:
                result["available"] = True
        elif token_data and token_data.get("access_token"):
            result["available"] = True
            result["method"] = "oauth_token"
            expired = time.time() > token_data.get("expires_at", 0) - 60
            if expired and token_data.get("refresh_token"):
                result["note"] = "Token expired but refresh_token available (will auto-refresh)"
            elif expired:
                result["available"] = False
                result["error"] = "OAuth token expired and no refresh_token. Re-run --auth."
            if service == "indexing" and result["available"]:
                scope_error = indexing_scope_error()
                if scope_error:
                    result["available"] = False
                    result["error"] = scope_error
        else:
            # Fall back to service account
            sa_path = config.get("service_account_path")
            if not sa_path:
                result["error"] = (
                    "No OAuth token or service account found. Either:\n"
                    "         1. Run: python scripts/google_auth.py --auth --creds /path/to/client_secret.json\n"
                    f"         2. Or add 'service_account_path' to {CONFIG_PATH}"
                )
            else:
                sa_path = os.path.expanduser(sa_path)
                if not os.path.exists(sa_path):
                    result["error"] = f"Service account file not found: {sa_path}"
                else:
                    try:
                        with open(sa_path, "r") as f:
                            sa_data = json.load(f)
                        if "client_email" not in sa_data or "private_key" not in sa_data:
                            result["error"] = "Service account JSON missing required fields (client_email, private_key)"
                        else:
                            result["available"] = True
                            result["method"] = "service_account"
                            result["client_email"] = sa_data.get("client_email")
                    except (json.JSONDecodeError, IOError) as e:
                        result["error"] = f"Invalid service account file: {e}"

        # GA4 also needs property ID
        if service == "ga4" and result["available"]:
            ga4_id = config.get("ga4_property_id")
            site_map = config.get("sites") or {}
            has_site_ga4 = isinstance(site_map, dict) and any(
                isinstance(site, dict) and site.get("ga4_property_id")
                for site in site_map.values()
            )
            if not ga4_id and not has_site_ga4:
                result["available"] = False
                result["error"] = (
                    "Credentials found but no GA4 property ID configured. "
                    f"Set GA4_PROPERTY_ID or add 'ga4_property_id' or a sites mapping to {CONFIG_PATH}"
                )
    else:
        result["error"] = f"Unknown service: {service}"

    return result


def detect_tier() -> dict:
    """
    Detect the credential tier available.

    Returns:
        Dictionary with:
            - tier: 0, 1, or 2
            - description: human-readable tier description
            - capabilities: list of available API groups
            - missing: what's needed for the next tier
            - keyword_planner: configured and missing (separate from the tier)
    """
    config = load_config()
    info = _detect_api_tier(config)
    info["keyword_planner"] = keyword_planner_status(config)
    if info["keyword_planner"]["configured"]:
        info["capabilities"].append("Keyword Planner")
    return info


def _detect_api_tier(config: dict) -> dict:
    """The tier part of detect_tier(), without Keyword Planner."""
    has_api_key = bool(config.get("api_key"))
    has_ga4 = False
    token_data = _load_oauth_token()

    if _uses_gcloud_sign_in(config, token_data):
        return {
            "tier": 1,
            "description": "Authenticated (gcloud sign-in, Search Console only)",
            "capabilities": [
                *(["PageSpeed Insights", "CrUX", "CrUX History"] if has_api_key else []),
                "Search Console", "URL Inspection", "Sitemaps",
            ],
            "missing": (
                "A gcloud sign-in is not counted for GA4 or the Indexing API. Add a "
                "service account or run --auth to unlock them"
                + ("" if has_api_key else ". Add an 'api_key' to unlock PageSpeed and CrUX")
            ),
        }

    has_authenticated = bool(
        token_data and token_data.get("access_token")
    ) or _service_account_fields_present(config)

    site_map = config.get("sites") or {}
    has_site_ga4 = isinstance(site_map, dict) and any(
        isinstance(site, dict) and site.get("ga4_property_id")
        for site in site_map.values()
    )
    if has_authenticated and (config.get("ga4_property_id") or has_site_ga4):
        has_ga4 = True

    # A read-only sign-in (the default --auth) cannot use the Indexing API.
    indexing = [] if has_authenticated and indexing_scope_error() else ["Indexing API"]

    if has_ga4:
        return {
            "tier": 2,
            "description": "Full (API key + Service Account + GA4)",
            "capabilities": [
                "PageSpeed Insights", "CrUX", "CrUX History",
                "Search Console", "URL Inspection", "Sitemaps",
                *indexing, "GA4 Organic Traffic",
            ],
            "missing": None,
        }
    elif has_authenticated:
        return {
            "tier": 1,
            "description": "Authenticated (API key + OAuth/Service Account)",
            "capabilities": [
                "PageSpeed Insights", "CrUX", "CrUX History",
                "Search Console", "URL Inspection", "Sitemaps",
                *indexing,
            ],
            "missing": "Add 'ga4_property_id' to unlock GA4 organic traffic reports",
        }
    elif has_api_key:
        return {
            "tier": 0,
            "description": "API Key Only",
            "capabilities": [
                "PageSpeed Insights", "CrUX", "CrUX History",
            ],
            "missing": "Add a service account to unlock Search Console, URL Inspection, and Indexing API",
        }
    else:
        return {
            "tier": -1,
            "description": "No credentials configured",
            "capabilities": [],
            "missing": (
                f"Create config at {CONFIG_PATH} with at minimum an 'api_key' field. "
                "Run with --setup for full instructions."
            ),
        }


def _keyword_planner_line(tier_info: dict) -> str:
    """One line on Keyword Planner for the text output."""
    missing = tier_info["keyword_planner"]["missing"]
    if missing is None:
        return "Keyword Planner: configured (the project's Google Ads access level is not checked)"
    return f"Keyword Planner (optional): not configured. {missing}"


def print_setup_instructions():
    """Print step-by-step setup instructions."""
    print("""
Google SEO API Setup Instructions
=================================

FASTEST, FOR PROPERTIES YOU OWN: use your own Google account
   gcloud auth application-default login \\
     --client-id-file=/path/to/client_secret.json \\
     --scopes=https://www.googleapis.com/auth/webmasters.readonly,https://www.googleapis.com/auth/cloud-platform
   The client file is a desktop app OAuth client ID from your own project
   (APIs & Services > Credentials). Google asks for your own client when
   a scope is outside Google Cloud; without it the page may say the app is blocked.
   This sign-in covers Search Console, not GA4 or the Indexing API.
   Then set CLAUDE_SEO_GOOGLE_AUTH=adc (needed only if a service account is
   also configured). Add an API key (step 3) for PageSpeed and CrUX.

1. CREATE A GOOGLE CLOUD PROJECT
   - Go to https://console.cloud.google.com
   - Create a new project (or select existing)
   - Note the project ID

2. ENABLE APIs
   In API Library (APIs & Services > Library), enable:
   - Google Search Console API
   - PageSpeed Insights API
   - Chrome UX Report API
   - Web Search Indexing API (for Indexing API)
   - Google Analytics Data API (for GA4)
   Optional, only for the commands that use them:
   - YouTube Data API v3 (youtube)
   - Cloud Natural Language API (nlp, entities; needs billing)
   - Knowledge Graph Search API (entity)
   - Web Risk API (safety; needs billing)
   - Google Ads API (keywords, volume)

3. CREATE AN API KEY (for PSI, CrUX -- free, no service account needed)
   - APIs & Services > Credentials > Create Credentials > API key
   - Restrict to: PageSpeed Insights API, Chrome UX Report API, and every
     optional API above that you enabled and that uses the key (YouTube Data,
     Cloud Natural Language, Knowledge Graph Search, Web Risk). A restricted
     key cannot call an API that is not on its list.

4. CREATE A SERVICE ACCOUNT (for GSC, Indexing API, GA4)
   - IAM & Admin > Service Accounts > Create Service Account
   - Download JSON key file, store securely

5. GRANT ACCESS
   - Search Console: Settings > Users and permissions > Add user
     Paste the service account client_email, set as Owner (for Indexing API) or Full (read-only)
   - GA4: Admin > Property Access Management > Add
     Paste email, set Viewer role

6. CREATE CONFIG FILE
   mkdir -p """ + '"' + os.path.dirname(CONFIG_PATH) + '"' + """
   Save to """ + CONFIG_PATH + """:

   {
     "service_account_path": "/path/to/service_account.json",
     "api_key": "<GOOGLE_API_KEY>",
     "default_property": "sc-domain:example.com",
     "ga4_property_id": "properties/123456789"
   }

7. VERIFY
   python scripts/google_auth.py --check

ENVIRONMENT VARIABLE ALTERNATIVES:
   GOOGLE_API_KEY              - API key
   GOOGLE_APPLICATION_CREDENTIALS - Path to service account JSON
   GA4_PROPERTY_ID             - GA4 property ID (e.g., properties/123456789)
   GSC_PROPERTY                - Default Search Console property
""")


def main():
    parser = argparse.ArgumentParser(
        description="Google API credential management for Claude SEO"
    )
    parser.add_argument(
        "--check",
        nargs="?",
        const="all",
        metavar="SERVICE",
        help="Check credentials. Optionally specify service: psi, crux, gsc, indexing, ga4",
    )
    parser.add_argument(
        "--setup",
        action="store_true",
        help="Show setup instructions",
    )
    parser.add_argument(
        "--tier",
        action="store_true",
        help="Show detected credential tier",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output as JSON",
    )
    parser.add_argument(
        "--auth",
        action="store_true",
        help="Run OAuth browser-based authentication flow",
    )
    parser.add_argument(
        "--indexing",
        action="store_true",
        help=(
            "With --auth: also grant the Indexing API scope (needed only by "
            "indexing_notify.py). Without it the sign-in is read-only"
        ),
    )
    parser.add_argument(
        "--ads",
        action="store_true",
        help=(
            "With --auth: also grant the Google Ads API scope (needed only by "
            "keyword_planner.py). Google offers no read-only version of this scope"
        ),
    )
    parser.add_argument(
        "--exchange",
        action="store_true",
        help="Manually exchange an auth code for tokens",
    )
    parser.add_argument(
        "--creds",
        help="Path to OAuth client_secret JSON file (for --auth and --exchange)",
    )
    parser.add_argument(
        "--code",
        help="Authorization code, or the full redirect URL from the address bar (for --exchange)",
    )

    args = parser.parse_args()

    if args.indexing and not args.auth:
        print("Error: --indexing only applies together with --auth", file=sys.stderr)
        sys.exit(1)
    if args.ads and not args.auth:
        print("Error: --ads only applies together with --auth", file=sys.stderr)
        sys.exit(1)

    if args.auth:
        if not args.creds:
            print("Error: --creds is required with --auth", file=sys.stderr)
            sys.exit(1)
        run_oauth_flow(args.creds, include_indexing=args.indexing, include_ads=args.ads)
        return

    if args.exchange:
        if not args.creds or not args.code:
            print("Error: --creds and --code are required with --exchange", file=sys.stderr)
            sys.exit(1)
        client = _load_oauth_client(args.creds)
        if client:
            code, code_verifier, error = _manual_exchange_inputs(args.code)
            if error:
                print(f"Error: {error}", file=sys.stderr)
                sys.exit(1)
            _exchange_code(client, code, args.creds, code_verifier)
        return

    if args.setup:
        print_setup_instructions()
        return

    if args.tier:
        tier_info = detect_tier()
        if args.json:
            print(json.dumps(tier_info, indent=2))
        else:
            print(f"Credential Tier: {tier_info['tier']} -- {tier_info['description']}")
            if tier_info["capabilities"]:
                print(f"Available APIs: {', '.join(tier_info['capabilities'])}")
            if tier_info["missing"]:
                print(f"Next tier: {tier_info['missing']}")
            print(_keyword_planner_line(tier_info))
        return

    if args.check:
        services = (
            list(SERVICE_AUTH.keys())
            if args.check == "all"
            else [args.check]
        )

        results = {}
        for svc in services:
            if svc not in SERVICE_AUTH:
                results[svc] = {"available": False, "error": f"Unknown service: {svc}"}
                continue
            results[svc] = check_credentials(svc)

        site_map = load_config().get("sites") or {}
        site_summary = {
            domain: [name for name, key in (("GSC", "gsc_property"), ("GA4", "ga4_property_id"))
                     if isinstance(site, dict) and site.get(key)]
            for domain, site in site_map.items()
        } if isinstance(site_map, dict) else {}
        if args.json:
            tier_info = detect_tier()
            output = {
                "tier": tier_info,
                **config_dir_fields(CONFIG_PATH),
                "services": results,
                "sites": site_summary,
            }
            print(json.dumps(output, indent=2))
        else:
            tier_info = detect_tier()
            print(f"Credential Tier: {tier_info['tier']} -- {tier_info['description']}")
            print(f"Config directory: {describe_config_dir(CONFIG_PATH)}")
            print()
            for svc, result in results.items():
                status = "OK" if result["available"] else "MISSING"
                print(f"  [{status}] {result.get('service', svc)}")
                if result.get("error"):
                    print(f"         {result['error']}")
                if result.get("client_email"):
                    print(f"         Service account: {result['client_email']}")
            if site_summary:
                print("Configured site properties:")
                for domain, services_for_site in sorted(site_summary.items()):
                    print(f"  {domain}: {', '.join(services_for_site) or 'no Google properties'}")
            print(_keyword_planner_line(tier_info))
            print()
            if tier_info["missing"]:
                print(f"Tip: {tier_info['missing']}")
        return

    # Default: show tier
    tier_info = detect_tier()
    if args.json:
        print(json.dumps(tier_info, indent=2))
    else:
        print(f"Credential Tier: {tier_info['tier']} -- {tier_info['description']}")
        if tier_info["missing"]:
            print("Run --setup for configuration instructions.")


if __name__ == "__main__":
    main()
