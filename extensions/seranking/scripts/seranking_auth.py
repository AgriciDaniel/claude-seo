#!/usr/bin/env python3
"""SE Ranking API credential management for Claude SEO.

Checks SERANKING_API_KEY in the environment first, then
~/.config/claude-seo/seranking.json (or $CLAUDE_SEO_PROFILE_DIR/seranking.json).
Never prints or echoes the API key in any output.

Usage:
    python3 seranking_auth.py --status
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

ENV_VAR = "SERANKING_API_KEY"
CONFIG_FILENAME = "seranking.json"
_WINDOWS_SID_RE = re.compile(r"S-\d-\d+(?:-\d+)+")


def get_config_path() -> Path:
    """Return the path to seranking.json (respecting CLAUDE_SEO_PROFILE_DIR)."""
    raw = os.environ.get("CLAUDE_SEO_PROFILE_DIR", "").strip()
    if not raw:
        return Path.home() / ".config" / "claude-seo" / CONFIG_FILENAME
    if raw.startswith("~") and raw[1:2] not in ("", "/", "\\"):
        raise ValueError(f"CLAUDE_SEO_PROFILE_DIR must be an absolute path or start with ~/, got {raw!r}")
    expanded = Path(raw).expanduser()
    if not expanded.is_absolute():
        raise ValueError(f"CLAUDE_SEO_PROFILE_DIR must be an absolute path or start with ~/, got {raw!r}")
    candidate = expanded.resolve()
    home = Path.home().resolve()
    if candidate == Path(candidate.anchor).resolve() or candidate == home:
        raise ValueError(f"CLAUDE_SEO_PROFILE_DIR must name a dedicated directory, not {raw!r}")
    return candidate / CONFIG_FILENAME


def _get_windows_current_user_sid() -> Optional[str]:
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
    if os.name != "nt":
        return
    sid = _get_windows_current_user_sid()
    if sid:
        grantee = f"*{sid}:F"
    else:
        user = os.environ.get("USERNAME", "").strip()
        if not user:
            return
        domain = os.environ.get("USERDOMAIN", "").strip()
        principal = f"{domain}\\{user}" if domain else user
        grantee = f"{principal}:F"
    try:
        subprocess.run(
            ["icacls", path, "/inheritance:r", "/grant:r", grantee],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except Exception:
        pass


def save_api_key(api_key: str, config_path: Optional[Path] = None) -> Path:
    """Save the SE Ranking API key atomically with 0600 / Windows SID ACL permissions."""
    cleaned = (api_key or "").strip()
    if not cleaned:
        raise ValueError("SE Ranking API key cannot be empty")
    target = Path(config_path) if config_path is not None else get_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    data: dict = {}
    if target.exists():
        with open(target, "r", encoding="utf-8") as fh:
            loaded = json.load(fh)
        if isinstance(loaded, dict):
            data = loaded
    data[ENV_VAR] = cleaned
    fd, tmp_path = tempfile.mkstemp(
        dir=str(target.parent), prefix=".seranking.", suffix=".json"
    )
    try:
        fchmod = getattr(os, "fchmod", None)
        if fchmod is not None:
            try:
                fchmod(fd, 0o600)
            except OSError:
                pass
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
            fh.flush()
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        _restrict_to_current_user_windows(tmp_path)
        os.replace(tmp_path, target)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    return target


def load_api_key(config_path: Optional[Path] = None) -> tuple[Optional[str], str]:
    """Return ``(api_key, source)`` where source is 'env', 'config', or 'none'."""
    env_val = os.environ.get(ENV_VAR, "").strip()
    if env_val:
        return env_val, "env"
    target = Path(config_path) if config_path is not None else get_config_path()
    if target.is_file():
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
        _restrict_to_current_user_windows(str(target))
        try:
            with open(target, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                for field in (ENV_VAR, "seranking_api_key", "api_key"):
                    val = data.get(field)
                    if isinstance(val, str) and val.strip():
                        return val.strip(), "config"
        except (json.JSONDecodeError, OSError):
            pass
    return None, "none"


def get_credential_source(config_path: Optional[Path] = None) -> str:
    """Return credential source ('env', 'config', or 'none') without returning the key."""
    if os.environ.get(ENV_VAR, "").strip():
        return "env"
    target = Path(config_path) if config_path is not None else get_config_path()
    if target.is_file():
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
        _restrict_to_current_user_windows(str(target))
        try:
            with open(target, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                for field in (ENV_VAR, "seranking_api_key", "api_key"):
                    val = data.get(field)
                    if isinstance(val, str) and val.strip():
                        return "config"
        except (json.JSONDecodeError, OSError):
            pass
    return "none"


def get_status(config_path: Optional[Path] = None) -> dict:
    """Return credential status without exposing or loading the API key."""
    source = get_credential_source(config_path=config_path)
    return {
        "configured": source != "none",
        "source": source,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="SE Ranking API credential status for Claude SEO"
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Print JSON status (configured/source) without printing the API key",
    )
    args = parser.parse_args()
    if args.status:
        print(json.dumps(get_status()))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
