#!/usr/bin/env python3
"""Fail when a tracked file holds an invisible or text-reordering character.

Such characters can hide an instruction from a human reader while a model still
reads it. Known, wanted uses (test fixtures, a byte order mark in a parser) are
listed in hidden-unicode-allow.txt as `<path> <code point>`.

Usage: python3 -I .github/scripts/hidden_unicode.py <repo root> [allow file]
"""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys

# Built from code points, so this file holds none of the characters itself:
# soft hyphen, Arabic letter mark, Mongolian vowel separator, zero width and
# direction marks, bidi embeddings and overrides, invisible operators and bidi
# isolates, byte order mark, tag characters and variation selectors above U+E0000.
RANGES = [(0xAD, 0xAD), (0x61C, 0x61C), (0x180E, 0x180E), (0x200B, 0x200F),
          (0x202A, 0x202E), (0x2060, 0x206F), (0xFEFF, 0xFEFF), (0xE0000, 0xE0FFF)]
HIDDEN = re.compile("[" + "".join(f"{chr(a)}-{chr(b)}" for a, b in RANGES) + "]")
BINARY_SUFFIXES = {".png", ".webp", ".gif", ".jpg", ".jpeg", ".ico", ".pdf", ".woff2"}


def tracked(root: pathlib.Path) -> list[str]:
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"],
                         capture_output=True, check=True).stdout
    return [name for name in out.decode("utf-8").split("\0") if name]


def main(argv: list[str]) -> int:
    root = pathlib.Path(argv[1])
    allow: set[str] = set()
    if len(argv) > 2:
        lines = pathlib.Path(argv[2]).read_text(encoding="utf-8").splitlines()
        allow = {line.strip() for line in lines if line.strip() and not line.startswith("#")}
    used: set[str] = set()
    read = skipped = bad = 0
    for name in tracked(root):
        path = root / name
        if path.suffix.lower() in BINARY_SUFFIXES or path.is_symlink():
            skipped += 1
            continue
        try:
            data = path.read_bytes()
        except OSError as exc:
            print(f"{ascii(name)}: cannot read ({type(exc).__name__})")
            bad += 1
            continue
        read += 1
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            # A broken byte must not be a way around the check.
            print(f"{ascii(name)}: not valid UTF-8 and not a known binary type")
            bad += 1
            continue
        for number, line in enumerate(text.split("\n"), 1):
            for code in sorted({f"U+{ord(char):04X}" for char in HIDDEN.findall(line)}):
                key = f"{name} {code}"
                if key in allow:
                    used.add(key)
                else:
                    bad += 1
                    print(f"{ascii(name)}:{number} {code}")
    for key in sorted(allow - used):
        bad += 1
        print(f"allow entry no longer needed, remove it: {ascii(key)}")
    if not read:
        print("no text file was read")
        return 1
    print(f"read {read} files, {skipped} not checked (binary or symlink), {bad} problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
