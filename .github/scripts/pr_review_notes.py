#!/usr/bin/env python3
"""Print what a pull request adds that a person must look at one by one.

New URLs and hosts, dependency and install lines, and changes to hooks,
installers, workflows, scripts and instruction files. It is a help for the
reviewer and never a verdict: it always says what it does not see.

The pull request is only read as git data, never run. Everything taken from it
is reduced to harmless text before printing, because GitHub reads some log
lines (`::name::`, `##[name]`) as commands.

Usage: python3 -I .github/scripts/pr_review_notes.py <base commit> <head commit> [repo]
"""

from __future__ import annotations

import re
import secrets
import subprocess
import sys

MAX_ITEMS = 200
MAX_TEXT = 200
URL = re.compile(r"(?i)\b(?:https?|wss?|ftp|ssh|git)://[^\s\"'<>()\[\]`|\\]+")
INSTALL = re.compile(
    r"(?i)\b(?:pip3?|pipx|uv|npm|pnpm|yarn|bun|brew|apt|apt-get|cargo|gem|go|winget|choco)\s+(?:-\S+\s+)*"
    r"(?:install|add|i|exec|dlx|get|tool)\s|\b(?:npx|uvx|bunx)\s|^\s*-?\s*uses:"
)
DEPENDENCY = re.compile(
    r"(^|/)(requirements[^/]*\.txt|pyproject\.toml|package(-lock)?\.json|[^/]*\.lock)$")
# Checked in this order; a file is listed once, under the first group that fits.
GROUPS = (
    ("Workflows and repository rules", re.compile(r"^\.github/|^\.gitleaksignore$|^\.gitattributes$")),
    ("Hooks", re.compile(r"(^|/)hooks/")),
    ("Installers and launchers", re.compile(
        r"(^|/)(un)?install\.(sh|ps1)$|^extensions/common\.|^scripts/(claude-seo|runtime\.py)$|^\.devcontainer/")),
    ("Manifests and MCP settings", re.compile(
        r"^\.(claude|codex)-plugin/|^\.agents/|(^|/)\.?mcp\.json$|(^|/)settings[^/]*\.json$")),
    ("Dependency files", DEPENDENCY),
    ("Instructions a model reads", re.compile(
        r"(^|/)(SKILL|CLAUDE|AGENTS)\.md$|(^|/)agents/[^/]+\.md$|(^|/)references/|^evals/")),
    ("Scripts", re.compile(r"\.(py|sh|ps1|js|cjs|mjs|ts|bat|cmd)$")),
)


def safe(text: str) -> str:
    """Return printable ASCII that GitHub cannot read as a log command."""
    text = text[:MAX_TEXT] + ("..." if len(text) > MAX_TEXT else "")
    text = "".join(c if " " <= c <= "~" else f"\\u{ord(c):04x}" for c in text)
    return re.sub(r"#(?=#)", "# ", re.sub(r":(?=:)", ": ", text))


def git(repo: str, *args: str, no_match_ok: bool = False) -> str:
    result = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    if result.returncode and not (no_match_ok and result.returncode == 1):
        raise subprocess.CalledProcessError(result.returncode, "git")
    return result.stdout.decode("utf-8", "replace")


def host(url: str) -> str:
    return re.split(r"[/?#]", url.split("://", 1)[1], maxsplit=1)[0].rpartition("@")[2].lower()


def urls_in(text: str) -> list[str]:
    return [match.rstrip(".,;:*_") for match in URL.findall(text)]


def collect(repo: str, base: str, head: str) -> dict[str, list[str]]:
    """Return section title -> items for the changes between the merge base and head."""
    start = git(repo, "merge-base", base, head).strip()
    fields = git(repo, "diff", "--no-renames", "--name-status", "-z", start, head).split("\0")
    base_urls = git(repo, "grep", "-hIoE", "[a-zA-Z]+://[^][:space:]\"'<>()`|\\[]+", start, no_match_ok=True)
    known = {host(url) for url in urls_in(base_urls)}

    out: dict[str, list[str]] = {"New hosts": [], "New URLs on known hosts": [],
                                 "Dependency and install lines": []}
    groups: dict[str, list[str]] = {title: [] for title, _ in GROUPS}
    seen: set[str] = set()
    for status, path in zip(fields[0::2], fields[1::2]):
        # One diff per file, so that a crafted line cannot pose as a file header.
        diff = git(repo, "--literal-pathspecs", "diff", "--no-renames", "--no-ext-diff", "--no-textconv",
                   "--no-color", "--text", "-U0", start, head, "--", path)
        _, _, body = diff.partition("\n@@")
        lines = [line[1:] for line in body.split("\n") if line.startswith("+")]
        for line in lines:
            for url in urls_in(line):
                if url not in seen:
                    seen.add(url)
                    title = "New URLs on known hosts" if host(url) in known else "New hosts"
                    out[title].append(f"{url}  (in {path})")
            listed = DEPENDENCY.search(path) and not path.endswith(".lock") and line.strip()
            if listed or INSTALL.search(line):
                out["Dependency and install lines"].append(f"{path}: {line.strip()}")
        for title, pattern in GROUPS:
            if pattern.search(path):
                word = {"A": "new", "D": "deleted"}.get(status[:1], "changed")
                groups[title].append(f"{path}  ({word}, {len(lines)} added lines)")
                break
    return {**out, **groups}


def main(argv: list[str]) -> int:
    base, head = argv[1], argv[2]
    repo = argv[3] if len(argv) > 3 else "."
    if not all(re.fullmatch(r"[0-9a-f]{40}", commit) for commit in (base, head)):
        print("base and head must be full commit hashes: nothing was checked")
        return 2
    try:
        sections = collect(repo, base, head)
    except subprocess.CalledProcessError as exc:
        print(f"git failed with exit code {exc.returncode}: nothing was checked")
        return 2
    total = sum(len(items) for items in sections.values())
    if total:
        print(f"::warning title=Review by hand::{total} items need a look one by one. The list is in this log.")
    # Second line of defence: GitHub reads no commands until this random word returns.
    token = secrets.token_hex(16)
    print(f"::stop-commands::{token}")
    for title, items in sections.items():
        print(f"{title}: {len(items)}")
        for item in items[:MAX_ITEMS]:
            print(f"  - {safe(item)}")
        if len(items) > MAX_ITEMS:
            print(f"  ... {len(items) - MAX_ITEMS} more not shown")
    print("Not seen by this list: hosts written without a scheme or put together in code, "
          "and what any of this does. Read the diff.")
    print(f"::{token}::")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
