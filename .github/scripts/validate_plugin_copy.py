#!/usr/bin/env python3
"""Run `claude plugin validate` on a copy of this plugin with another name.

The CLI refuses the name claude-seo, because names that start with "claude-" are
reserved. That one known error would hide every other one, so the tracked files
are copied to a temporary folder and only the name is changed there. Needs the
`claude` command, no login and no network.

Usage: python3 -I .github/scripts/validate_plugin_copy.py <repo root> [claude command]
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

REAL_NAME = "claude-seo"
CHECK_NAME = "seo-validate-copy"


def rename(copy: pathlib.Path) -> None:
    manifest = copy / ".claude-plugin" / "plugin.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if data["name"] != REAL_NAME:
        raise SystemExit(f"plugin.json is not named {REAL_NAME}: update or remove this script")
    data["name"] = CHECK_NAME
    manifest.write_text(json.dumps(data), encoding="utf-8")
    market = copy / ".claude-plugin" / "marketplace.json"
    data = json.loads(market.read_text(encoding="utf-8"))
    hits = [plugin for plugin in data["plugins"] if plugin["name"] == REAL_NAME]
    if len(hits) != 1:
        raise SystemExit(f"marketplace.json lists {REAL_NAME} {len(hits)} times, expected once")
    hits[0]["name"] = CHECK_NAME
    market.write_text(json.dumps(data), encoding="utf-8")


def main(argv: list[str]) -> int:
    root = pathlib.Path(argv[1]).resolve()
    claude = shutil.which(argv[2] if len(argv) > 2 else "claude")
    if not claude:
        print("claude command not found: the plugin was not validated")
        return 2
    names = subprocess.run(["git", "-C", str(root), "ls-files", "-z"],
                           capture_output=True, check=True).stdout.decode("utf-8").split("\0")
    with tempfile.TemporaryDirectory(prefix="plugin-validate-") as box:
        copy = pathlib.Path(box) / "plugin"
        for name in filter(None, names):
            if (root / name).is_symlink() or not (root / name).is_file():
                continue
            (copy / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / name, copy / name)
        rename(copy)
        home = pathlib.Path(box) / "home"
        home.mkdir()
        # An empty home and no inherited variables: no login, key or setting is used.
        keep = {key: os.environ[key] for key in ("PATH", "TMPDIR") if key in os.environ}
        result = subprocess.run([claude, "plugin", "validate", str(copy)],
                                env={**keep, "HOME": str(home)}, stdin=subprocess.DEVNULL,
                                timeout=300)
    print(f"validated a copy named {CHECK_NAME}, exit code {result.returncode}")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv))
