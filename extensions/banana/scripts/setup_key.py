#!/usr/bin/env python3
"""Store the Google AI API key for the image scripts, and retire the old server.

generate.py, edit.py and batch.py read the key from GOOGLE_AI_API_KEY, then
from GOOGLE_API_KEY, then from banana.json in the claude-seo config folder
(~/.config/claude-seo, or CLAUDE_SEO_PROFILE_DIR). This script writes that file.

Releases up to v3.0.0 registered the MCP server nanobanana-mcp with the key in
its entry. That server can only call two models that Google shut down on
2026-06-25. --migrate moves the key to banana.json and removes the entry, but
only when it is exactly the entry our installer wrote.

Usage:
    python3 setup_key.py                # ask for the key (your own terminal window)
    python3 setup_key.py --key-stdin    # read the key from stdin
    python3 setup_key.py --migrate      # move the key out of the old server entry
    python3 setup_key.py --check        # say what is set, never show the key

Uses only the Python standard library.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

KEY_NAME = "GOOGLE_AI_API_KEY"
ENV_NAMES = (KEY_NAME, "GOOGLE_API_KEY")
MCP_NAME = "nanobanana-mcp"
MCP_PACKAGE = "@ycse/nanobanana-mcp"
# Releases before v2.3.0 wrote the entry to settings.json, where it never loaded.
MCP_FILES = (Path.home() / ".claude.json", Path.home() / ".claude" / "settings.json")
_WINDOWS_SID_RE = re.compile(r"S-\d-\d+(?:-\d+)+")


class ConfigError(RuntimeError):
    """A config file that cannot be used safely. Nothing was changed."""


def key_file() -> Path:
    """banana.json in the config folder that the core scripts use."""
    here = Path(__file__).resolve()
    if here.parents[2].name == "extensions":
        core = here.parents[3] / "scripts"
    else:  # copied by install.sh: ~/.claude/skills/seo-image-gen/scripts
        core = here.parents[2] / "seo" / "scripts"
    if str(core) not in sys.path:
        sys.path.append(str(core))
    from profile_paths import profile_dir_or_exit

    return profile_dir_or_exit() / "banana.json"


def _read_object(path: Path) -> dict:
    """The JSON object in `path`, or an empty one when there is no file."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ConfigError(
            f"{path} cannot be read as JSON ({type(exc).__name__}). Nothing was changed; fix it and rerun."
        ) from None
    if not isinstance(data, dict):
        raise ConfigError(f"{path} is not a JSON object. Nothing was changed; fix it and rerun.")
    return data


def _restrict_to_current_user_windows(path: str) -> None:
    """Best effort: only the current user may open the file (0600 has no effect on Windows)."""
    if os.name != "nt":
        return
    try:
        whoami = subprocess.run(
            ["whoami", "/user", "/fo", "csv", "/nh"], check=False, capture_output=True, text=True, timeout=10
        )
        sid = _WINDOWS_SID_RE.search(whoami.stdout or "")
        if sid:
            subprocess.run(
                ["icacls", path, "/inheritance:r", "/grant:r", f"*{sid.group(0)}:F"],
                check=False, capture_output=True, text=True, timeout=10,
            )
    except (OSError, subprocess.SubprocessError):
        pass


def _write_object(path: Path, data: dict) -> None:
    """Replace `path` in one step, readable by the current user only."""
    path = path.resolve()  # a linked file (dotfiles) stays a link
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")  # 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
        _restrict_to_current_user_windows(tmp)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def stored_key() -> str | None:
    """The key in banana.json, or None."""
    value = _read_object(key_file()).get(KEY_NAME)
    return value.strip() or None if isinstance(value, str) else None


def save_key(key: str) -> None:
    path = key_file()
    data = _read_object(path)
    data[KEY_NAME] = key
    _write_object(path, data)
    print(f"  Saved the API key in {path}")


def _written_by_us(entry: object) -> bool:
    """True for the entry that install.sh and setup_mcp.py wrote up to v3.0.0."""
    if not isinstance(entry, dict) or set(entry) != {"command", "args", "env"}:
        return False
    args, env = entry["args"], entry["env"]
    return (
        entry["command"] == "npx"
        and isinstance(args, list) and len(args) == 2 and args[0] == "-y"
        and (args[1] == MCP_PACKAGE or str(args[1]).startswith(MCP_PACKAGE + "@"))
        and isinstance(env, dict) and KEY_NAME in env
        # NANOBANANA_MODEL is the one setting our docs told people to add.
        and set(env) <= {KEY_NAME, "NANOBANANA_MODEL"}
    )


def _old_entry(path: Path) -> tuple[dict, object]:
    """The settings in `path` and their nanobanana-mcp entry, or None."""
    settings = _read_object(path)
    servers = settings.get("mcpServers")
    return settings, servers.get(MCP_NAME) if isinstance(servers, dict) else None


def migrate() -> None:
    """Move the key out of our old server entries, then remove them."""
    for path in MCP_FILES:
        settings, entry = _old_entry(path)
        if entry is None:
            continue
        if not _written_by_us(entry):
            print(f"  Left in place (not written by Claude SEO): the {MCP_NAME} server in {path}")
            continue
        key = str(entry["env"][KEY_NAME] or "").strip()
        current = stored_key()
        if key and current and key != current:
            print(f"  Left in place: the {MCP_NAME} server in {path} holds a different API key than {key_file()}.")
            print("  When you no longer need that key, delete that entry.")
            continue
        if key and not current:
            save_key(key)
        del settings["mcpServers"][MCP_NAME]
        if not settings["mcpServers"]:
            del settings["mcpServers"]
        _write_object(path, settings)
        print(f"  Removed the {MCP_NAME} server from {path} (its models were shut down)")


def check() -> bool:
    """Say where the key comes from. Never prints any part of it."""
    source = next((name for name in ENV_NAMES if os.environ.get(name)), None)
    if source is None and stored_key():
        source = str(key_file())
    print(f"API key: {'set, from ' + source if source else 'not set'}")
    print("Not checked: whether Google accepts the key and whether its project has billing enabled.")
    for path in MCP_FILES:
        if _written_by_us(_old_entry(path)[1]):
            print(f"Old {MCP_NAME} server in {path}: it no longer works. Run setup_key.py --migrate to remove it.")
    return source is not None


def main() -> int:
    parser = argparse.ArgumentParser(description="Store the Google AI API key for the image scripts")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--key-stdin", action="store_true", help="Read the key from stdin")
    mode.add_argument("--migrate", action="store_true", help="Move the key out of the old MCP server entry")
    mode.add_argument("--check", action="store_true", help="Say whether a key is set (exit 1 when not)")
    args = parser.parse_args()
    try:
        if args.check:
            return 0 if check() else 1
        if args.migrate:
            migrate()
            return 0
        if args.key_stdin:
            key = sys.stdin.read().strip()
        elif sys.stdin.isatty():
            print("Create a key at https://aistudio.google.com/apikey (images need a project with billing enabled).")
            key = getpass.getpass("Google AI API key: ").strip()
        else:
            print("No terminal. Run this in your own terminal window, or use --key-stdin.", file=sys.stderr)
            return 1
        if not key:
            print("The API key is empty. Nothing was changed.", file=sys.stderr)
            return 1
        save_key(key)
        return 0
    except ConfigError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
