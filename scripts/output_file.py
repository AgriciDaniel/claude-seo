#!/usr/bin/env python3
"""
One rule for every option that names a file or a folder to write.

What a script saves can hold text a stranger wrote, and the file name can come
from a misled step. So the file must be a data file, in the working folder or the
temporary folder, outside dot folders, and not a link. A file that exists stays
as it is unless the caller passes --overwrite.

Usage:
    output_file.add_overwrite_argument(parser)
    target = output_file.target_or_error(parser, args.output, output_file.PAGE, args.overwrite)
    ...
    output_file.write_text(target, text, args.overwrite)

A script that fills a folder uses the same places, and names the files it will
write there, so that none of them is a link to somewhere else:
    folder = output_file.folder_or_error(parser, args.out, "summary.json", "html")

tests/test_output_file.py fails when a new option of this kind does not use the rule.
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import stat
import tempfile
import unicodedata
from pathlib import Path

PAGE = (".html", ".htm", ".txt", ".xml")
REPORT = (".html", ".htm")
DATA = (".json", ".jsonld")
TEXT = (".md", ".mdx", ".markdown", ".txt", ".html", ".htm")

# Data by their ending, but tools run them or read them as instructions.
REFUSED_NAMES = (
    "requirements*.txt", "*requirements.txt", "constraints*.txt", "*constraints.txt",
    "cmakelists.txt", "mcp.json", "settings.json", "settings.local.json", "package.json", "composer.json", "tsconfig.json", "deno.json", "pom.xml", "build.xml",
)
# AGENTS.md and its variants, such as AGENTS.override.md: coding agents follow them.
INSTRUCTION_RE = re.compile(r"(?:claude|agents?|gemini|codex|qwen|crush|warp|skill)(?:\..*)?\.md")
REFUSED_PARENTS = ("requirements", "constraints")  # requirements/dev.txt
START_PAGES = ("index.html", "index.htm")  # the front of a site; new is fine, replacing is not

# Folders that agents, editors, git, shells or the desktop load from. Refused wherever they stand in
# the resolved path: the working folder and TMPDIR can both be moved into one.
CONTROL_FOLDERS = frozenset((
    ".agents", ".claude", ".codex", ".cursor", ".gemini", ".git", ".github", ".idea", ".vscode", ".windsurf",
    ".amp", ".augment", ".cline", ".clinerules", ".continue", ".factory", ".goose", ".junie", ".kiro", ".opencode", ".qwen", ".roo", ".trae",
    ".githooks", ".husky", ".ssh", ".gnupg",
    ".bashrc.d", ".bash_profile.d", ".bash_aliases.d", ".profile.d", ".zshrc.d", ".zsh",
))
CONTROL_PAIRS = frozenset(
    [(".config", name) for name in ("amp", "autostart", "environment.d", "fish", "git", "goose", "opencode", "systemd")]
    + [(".local", "bin")]
)
WORKTREE_PARENTS = (".claude", ".codex", ".cursor")  # <folder>/worktrees/<name> is a copy of a project
TEMP_PARENTS = (".cache", ".local", ".tmp", ".var")  # the only hidden folders a temporary folder may lie in


class OutputRefused(ValueError):
    """The output path is not allowed; nothing was written."""


def _normal(name: str) -> str:
    """A file or folder name as a file system may read it: look-alike letters, case, dots at the end."""
    folded = unicodedata.normalize("NFKC", name).replace("\u0131", "i").replace("\u0130", "i").casefold()
    return folded.rstrip(" .") or folded


def _control_folder(target: Path) -> str | None:
    """The first folder of a resolved path that tools load from, if there is one."""
    names = [_normal(part) for part in target.parts]
    for i, name in enumerate(names):
        if tuple(names[i:i + 2]) in CONTROL_PAIRS:
            return "/".join(target.parts[i:i + 2])
        in_worktree = name in WORKTREE_PARENTS and names[i + 1:i + 2] == ["worktrees"] and len(names) > i + 2
        if name in CONTROL_FOLDERS and not in_worktree:
            return target.parts[i]
    return None


def _roots() -> list[Path]:
    """The working folder and the temporary folders, resolved. A file system root is not a working folder."""
    folders = [os.getcwd(), tempfile.gettempdir()] + (["/tmp"] if os.name == "posix" else [])
    resolved = [Path(os.path.realpath(folder)) for folder in folders]
    if any(part.startswith(".") and part not in TEMP_PARENTS for part in resolved[1].parts):
        del resolved[1]  # TMPDIR names a hidden folder that is no place for temporary files
    return [folder for folder in resolved if folder != folder.parent]


def _check_place(path: str, target: Path, roots: list[Path], places: str = "the working folder and the temporary folder") -> None:
    inside = [target.relative_to(root).parts for root in roots if target.is_relative_to(root)]
    if not inside:
        raise OutputRefused(f"{path}: outside {places}; change to the folder you want first")
    if control := _control_folder(target):
        raise OutputRefused(f"{path}: lies in {control}, a hidden folder that tools load from; choose a normal folder")
    if all(any(part.startswith(".") for part in parts) for parts in inside):
        raise OutputRefused(f"{path}: hidden files and folders (.git, .claude, .config) are not output folders")


def check_folder(path: str, *written: str, roots: list[Path] | None = None) -> Path:
    """The resolved path of an allowed output folder. `written` are the names (patterns) the script writes there."""
    target = Path(os.path.realpath(os.path.expanduser(path)))
    if roots is None:
        _check_place(path, target, _roots())
    else:
        _check_place(path, target, roots, " and ".join(map(str, roots)))
    if os.path.lexists(target) and not target.is_dir():
        raise OutputRefused(f"{path}: not a folder")
    for pattern in written:
        folder = target / os.path.dirname(pattern)
        for name in os.listdir(folder) if folder.is_dir() else ():
            if fnmatch.fnmatch(name, os.path.basename(pattern)) and (folder / name).is_symlink():
                raise OutputRefused(f"{folder / name}: is a link, and the script would write through it; use another folder")
    return target


def check(path: str, suffixes: tuple[str, ...], overwrite: bool = False) -> Path:
    """The resolved path of an allowed output file. Raises OutputRefused with the reason."""
    given = Path(os.path.abspath(os.path.expanduser(path)))
    name = _normal(given.name)
    if given.suffix.lower() not in suffixes:
        raise OutputRefused(f"{path}: the file name must end in {', '.join(suffixes)}")
    # The folder is resolved, so a linked folder counts as the place it leads to.
    target = Path(os.path.realpath(given.parent)) / given.name
    if INSTRUCTION_RE.fullmatch(name) or any(fnmatch.fnmatchcase(name, pattern) for pattern in REFUSED_NAMES) or (
        given.suffix.lower() == ".txt" and any(_normal(part) in REFUSED_PARENTS for part in target.parent.parts)
    ):
        raise OutputRefused(f"{path}: other tools run or follow a file with this name; choose another name")
    _check_place(path, target, _roots())
    try:
        mode = target.lstat().st_mode
    except FileNotFoundError:
        return target
    except OSError as exc:
        raise OutputRefused(f"{path}: {exc.strerror}") from None
    if not stat.S_ISREG(mode):
        raise OutputRefused(f"{path}: is a link or a folder, not a plain file")
    if not overwrite:
        raise OutputRefused(f"{path}: exists already; choose a new name, or add --overwrite to replace it")
    if name in START_PAGES:
        raise OutputRefused(f"{path}: is the start page of a site and is never replaced; choose another name")
    return target


def add_overwrite_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--overwrite", action="store_true", help="Replace the output file if it exists")


def target_or_error(
    parser: argparse.ArgumentParser, path: str | None, suffixes: tuple[str, ...], overwrite: bool
) -> Path | None:
    """Check --output before any work starts. A refused path ends the script with exit code 2."""
    if not path:
        return None
    try:
        return check(path, suffixes, overwrite)
    except OutputRefused as exc:
        parser.error(str(exc))


def folder_or_error(parser: argparse.ArgumentParser, path: str, *written: str, roots: list[Path] | None = None) -> Path:
    """Check an output folder before any work starts. A refused folder ends the script with exit code 2."""
    try:
        return check_folder(path, *written, roots=roots)
    except OutputRefused as exc:
        parser.error(str(exc))


def write_text(target: Path, text: str, overwrite: bool = False) -> None:
    """Write a checked target. A link or a file that appeared since the check is not followed or replaced."""
    def opener(name: str, flags: int) -> int:
        return os.open(name, flags | getattr(os, "O_NOFOLLOW", 0), 0o666)

    if target.is_symlink():  # Windows has no O_NOFOLLOW
        raise SystemExit(f"Error: cannot write {target}: it is a link")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "w" if overwrite else "x", encoding="utf-8", opener=opener) as handle:
            handle.write(text)
    except OSError as exc:
        raise SystemExit(f"Error: cannot write {target}: {exc.strerror}") from None
