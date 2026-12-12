#!/usr/bin/env python3
"""
Setup script for Claude Banana MCP server in Claude Code.

Configures @ycse/nanobanana-mcp in Claude Code's ~/.claude.json
with the user's Google AI API key.

Usage:
    python3 setup_mcp.py                    # Interactive (prompts for key)
    python3 setup_mcp.py --key YOUR_KEY     # Non-interactive
    python3 setup_mcp.py --check            # Verify existing setup
    python3 setup_mcp.py --remove           # Remove MCP config
    python3 setup_mcp.py --help             # Show usage
"""

import getpass
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SETTINGS_PATH = Path.home() / ".claude.json"
MCP_NAME = "nanobanana-mcp"
MCP_PACKAGE = "@ycse/nanobanana-mcp@1.1.1"
_WINDOWS_SID_RE = re.compile(r"S-\d-\d+(?:-\d+)+")


def _get_windows_current_user_sid():
    """Resolve current Windows user SID via whoami /user /fo csv /nh."""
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
    """Best-effort Windows NTFS SID-based ACL restriction before os.replace."""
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


def load_settings() -> dict:
    """Load Claude Code ~/.claude.json."""
    if not SETTINGS_PATH.exists():
        return {}
    with open(SETTINGS_PATH, "r") as f:
        return json.load(f)


def save_settings(settings: dict) -> None:
    """Save Claude Code ~/.claude.json atomically with 0600 / Windows SID ACL permissions.

    ~/.claude.json is shared with Claude Code itself and other installers, so
    a write is staged to a temp file in the same directory, restricted to the
    current user (0600 on POSIX, SID-based icacls on Windows), and swapped into
    place with ``os.replace`` (atomic on POSIX and Windows).
    """
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        prefix=".claude.json.", suffix=".tmp", dir=str(SETTINGS_PATH.parent)
    )
    try:
        fchmod = getattr(os, "fchmod", None)
        if fchmod is not None:
            try:
                fchmod(fd, 0o600)
            except OSError:
                pass
        with os.fdopen(fd, "w") as f:
            json.dump(settings, f, indent=2)
            f.flush()
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        _restrict_to_current_user_windows(tmp_path)
        os.replace(tmp_path, SETTINGS_PATH)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    print(f"Settings saved to {SETTINGS_PATH}")


def check_setup() -> bool:
    """Check if MCP is already configured."""
    settings = load_settings()
    servers = settings.get("mcpServers", {})
    if MCP_NAME in servers:
        env = servers[MCP_NAME].get("env", {})
        key_status = "set" if env.get("GOOGLE_AI_API_KEY") else "(not set)"
        print(f"MCP server '{MCP_NAME}' is configured.")
        print(f"  Package: {MCP_PACKAGE}")
        print(f"  API Key: {key_status}")
        model = env.get("NANOBANANA_MODEL")
        print(f"  Model:   {model if model else 'MCP package default'}")
        return True
    print(f"MCP server '{MCP_NAME}' is NOT configured.")
    return False


def remove_mcp() -> None:
    """Remove MCP configuration."""
    settings = load_settings()
    servers = settings.get("mcpServers", {})
    if MCP_NAME in servers:
        del servers[MCP_NAME]
        settings["mcpServers"] = servers
        save_settings(settings)
        print(f"Removed '{MCP_NAME}' from Claude Code settings.")
    else:
        print(f"'{MCP_NAME}' not found in settings.")


def setup_mcp(api_key: str) -> None:
    """Configure MCP server in Claude Code settings."""
    if not api_key or not api_key.strip():
        print("Error: API key cannot be empty.")
        sys.exit(1)

    api_key = api_key.strip()
    settings = load_settings()

    if "mcpServers" not in settings:
        settings["mcpServers"] = {}

    settings["mcpServers"][MCP_NAME] = {
        "command": "npx",
        "args": ["-y", MCP_PACKAGE],
        "env": {
            "GOOGLE_AI_API_KEY": api_key,
        },
    }

    save_settings(settings)
    print(f"\nMCP server '{MCP_NAME}' configured successfully!")
    print(f"  Package: {MCP_PACKAGE}")
    print("  Model:   MCP package default")
    print("\nRestart Claude Code for changes to take effect.")
    print("Generated images will be saved to: ~/Documents/nanobanana_generated/")


def main() -> None:
    args = sys.argv[1:]

    if "--help" in args or "-h" in args:
        print("Usage: python3 setup_mcp.py [OPTIONS]")
        print()
        print("Options:")
        print("  --key-stdin      Read API key from stdin (preferred for non-interactive use)")
        print("  --key KEY        Provide API key on argv (deprecated: visible in process list)")
        print("  --check          Verify existing setup")
        print("  --remove         Remove MCP configuration")
        print("  --help, -h       Show this help message")
        print()
        print("Get a free API key at: https://aistudio.google.com/apikey")
        sys.exit(0)

    if "--check" in args:
        check_setup()
        return

    if "--remove" in args:
        remove_mcp()
        return

    # Get API key
    api_key = None
    for i, arg in enumerate(args):
        if arg == "--key" and i + 1 < len(args):
            print(
                "Warning: --key on the command line is deprecated (visible in process listings); "
                "use GOOGLE_AI_API_KEY or --key-stdin instead.",
                file=sys.stderr,
            )
            api_key = args[i + 1]
            break

    if not api_key and "--key-stdin" in args:
        api_key = sys.stdin.read().strip()

    if not api_key:
        # Check environment
        api_key = os.environ.get("GOOGLE_AI_API_KEY")

    if not api_key:
        print("Claude Banana - MCP Setup")
        print("=" * 40)
        print("\nGet your free API key at: https://aistudio.google.com/apikey")
        print()
        try:
            api_key = getpass.getpass("Enter your Google AI API key: ")
        except (EOFError, KeyboardInterrupt):
            print("\nError: No input received. Provide a key via --key-stdin or set GOOGLE_AI_API_KEY env var.")
            sys.exit(1)

    setup_mcp(api_key)


if __name__ == "__main__":
    main()
