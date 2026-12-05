#!/usr/bin/env python3
"""
Validate that the Claude Banana MCP server is properly configured.

Checks:
1. Claude Code ~/.claude.json has the MCP entry
2. API key is present
3. Node.js/npx is available
4. Output directory exists or can be created

Usage:
    python3 validate_setup.py
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

SETTINGS_PATH = Path.home() / ".claude.json"
MCP_NAME = "nanobanana-mcp"
MCP_PACKAGE = "@ycse/nanobanana-mcp@1.1.1"
OUTPUT_DIR = Path.home() / "Documents" / "nanobanana_generated"


def check(label: str, passed: bool, detail: str = "") -> bool:
    status = "PASS" if passed else "FAIL"
    msg = f"  [{status}] {label}"
    if detail:
        msg += f": {detail}"
    print(msg)
    return passed


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate the Claude Banana MCP server setup."
    )
    return parser.parse_args()


def main() -> int:
    parse_args()

    print("Claude Banana - Setup Validation")
    print("=" * 40)
    results = []

    # 1. Settings file exists
    results.append(check(
        "Claude Code ~/.claude.json exists",
        SETTINGS_PATH.exists(),
        str(SETTINGS_PATH),
    ))

    if not SETTINGS_PATH.exists():
        print("\nCannot continue without ~/.claude.json.")
        return 1

    # 2. Load and parse settings
    try:
        with open(SETTINGS_PATH) as f:
            settings = json.load(f)
        results.append(check("~/.claude.json is valid JSON", True))
    except json.JSONDecodeError as e:
        results.append(check("~/.claude.json is valid JSON", False, str(e)))
        return 1

    # 3. MCP entry exists
    servers = settings.get("mcpServers", {})
    has_mcp = MCP_NAME in servers
    results.append(check(f"MCP server '{MCP_NAME}' configured", has_mcp))

    if has_mcp:
        mcp = servers[MCP_NAME]

        # 4. Command is npx
        results.append(check(
            "Command is 'npx'",
            mcp.get("command") == "npx",
            mcp.get("command", "(missing)"),
        ))

        # 5. Package is pinned to expected version
        args = mcp.get("args", [])
        has_pinned_pkg = MCP_PACKAGE in args
        has_unpinned_pkg = any(
            isinstance(a, str)
            and (a == "@ycse/nanobanana-mcp" or (a.startswith("@ycse/nanobanana-mcp@") and a != MCP_PACKAGE))
            for a in args
        )
        if has_pinned_pkg:
            pkg_detail = str(args)
        elif has_unpinned_pkg:
            pkg_detail = (
                f"WARNING: unpinned or mismatched package spec in {args}; "
                f"expected pinned {MCP_PACKAGE}"
            )
        else:
            pkg_detail = str(args)
        results.append(check(
            f"Package is pinned to {MCP_PACKAGE}",
            has_pinned_pkg,
            pkg_detail,
        ))

        # 6. API key present
        env = mcp.get("env", {})
        results.append(check(
            "GOOGLE_AI_API_KEY is set",
            bool(env.get("GOOGLE_AI_API_KEY")),
        ))

        # 7. Model configured
        model = env.get("NANOBANANA_MODEL", "")
        results.append(check(
            "NANOBANANA_MODEL is set",
            bool(model),
            model or "(not set, will use package default)",
        ))

    # 8. Node.js/npx available
    has_npx = shutil.which("npx") is not None
    results.append(check(
        "npx is available in PATH",
        has_npx,
        shutil.which("npx") or "not found",
    ))

    # 9. Output directory
    if OUTPUT_DIR.exists():
        results.append(check("Output directory exists", True, str(OUTPUT_DIR)))
    else:
        try:
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            results.append(check("Output directory created", True, str(OUTPUT_DIR)))
        except OSError as e:
            results.append(check("Output directory writable", False, str(e)))

    # Summary
    passed = sum(1 for r in results if r)
    total = len(results)
    print(f"\n{'=' * 40}")
    print(f"Results: {passed}/{total} checks passed")

    if passed == total:
        print("Status: Ready to generate images!")
        return 0
    else:
        print("Status: Some checks failed. Fix the issues above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
