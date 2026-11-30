#!/usr/bin/env python3
"""
Verify the integrity of a claude-seo checkout against a release manifest.

Usage
=====

After installing from a tag::

    python scripts/verify_release.py path/to/release-manifest.json

The script returns exit code 0 when every file in the manifest is
present and matches the recorded SHA-256, the recomputed ``tree_sha256``
matches ``manifest["tree_sha256"]``, and no unlisted files exist inside
executable or release directories (``scripts/``, ``hooks/``, ``skills/``,
``agents/``, ``extensions/``). It returns exit code 1 (with a
human-readable report) on any mismatch, missing file, manifest entry that
points outside the checkout, tree hash mismatch, or unexpected file in a
release directory. Untracked files outside those release directories (for
example ``.venv``, editor folders, or scratch outputs) as well as
``__pycache__`` / ``*.pyc`` files leave the result unchanged.

This pairs with ``scripts/release_sign.py`` (used by the maintainer to
generate the manifest at release time) and the GitHub release
attachment workflow that publishes the manifest alongside each tag.

Threat model
============
See SECURITY.md "Tampered install" section. Verification catches tag
force-pushes and partial supply-chain tampering, but does NOT defend
against an attacker who can replace both the source files and the
published manifest. For that level of trust, the manifest must be
signed by the maintainer's GPG key whose fingerprint is published
out of band.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path, PureWindowsPath

REPO_ROOT = Path(__file__).resolve().parents[1]

# Limits for a manifest entry, checked on the string so that every platform
# refuses the same entries. 255 bytes is the longest file name common file
# systems accept; 4096 bytes is the Linux limit for a whole path.
MAX_COMPONENT_BYTES = 255
MAX_ENTRY_BYTES = 4096

# Executable and release directories checked for unlisted files on disk.
RELEASE_DIRS = ("scripts", "hooks", "skills", "agents", "extensions")
IGNORED_DIR_NAMES = frozenset({"__pycache__", ".venv"})
IGNORED_FILE_NAMES = frozenset({".DS_Store", "Thumbs.db"})
IGNORED_FILE_SUFFIXES = (".pyc", ".pyo")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _compute_tree_sha256(hashes: dict[str, str]) -> str:
    """Compute canonical tree SHA-256 matching scripts/release_sign.py."""
    tree_input = "".join(f"{sha}  {path}\n" for path, sha in sorted(hashes.items()))
    return hashlib.sha256(tree_input.encode("utf-8")).hexdigest()


def _find_extra_files(resolved_root: Path, listed_paths: set[str]) -> list[str]:
    """Return sorted unlisted files inside executable/release directories."""
    extras: list[str] = []
    for dirname in RELEASE_DIRS:
        base = resolved_root / dirname
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            current = Path(dirpath)
            next_dirs: list[str] = []
            for d in sorted(dirnames):
                if d in IGNORED_DIR_NAMES:
                    continue
                candidate_dir = current / d
                if candidate_dir.is_symlink():
                    rel = candidate_dir.relative_to(resolved_root).as_posix()
                    if rel not in listed_paths:
                        extras.append(rel)
                    continue
                next_dirs.append(d)
            dirnames[:] = next_dirs
            for filename in sorted(filenames):
                if filename in IGNORED_FILE_NAMES or filename.endswith(IGNORED_FILE_SUFFIXES):
                    continue
                rel = (current / filename).relative_to(resolved_root).as_posix()
                if rel not in listed_paths:
                    extras.append(rel)
    return sorted(extras)


def _contained_path(resolved_root: Path, rel: object) -> Path | None:
    """The path of manifest entry ``rel`` under ``resolved_root``, or None.

    None means the entry must not be read: it is not a string, is empty,
    over-long or absolute, or resolves (through ``..`` or a symlink) outside
    the root.
    A manifest is untrusted input, so this runs before any file is opened.
    """
    if not isinstance(rel, str) or not rel or "\0" in rel:
        return None
    encoded = rel.encode("utf-8", "surrogatepass")
    if len(encoded) > MAX_ENTRY_BYTES:
        return None
    if any(len(part) > MAX_COMPONENT_BYTES for part in encoded.split(b"/")):
        return None
    if Path(rel).is_absolute() or PureWindowsPath(rel).is_absolute():
        return None
    if PureWindowsPath(rel).drive or rel.startswith(("/", "\\")):
        return None
    try:
        candidate = (resolved_root / rel).resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    if candidate == resolved_root or not candidate.is_relative_to(resolved_root):
        return None
    return candidate


def verify(manifest_path: Path, root: Path = REPO_ROOT) -> dict:
    """Compare a manifest against the working tree at ``root``.

    Returns a dict with:
        ok                  : True iff every file in manifest matches,
                              recomputed tree_sha256 matches the manifest,
                              and no unlisted files exist in release dirs.
        manifest            : the manifest payload (for the caller to display
                              version/tag/commit context).
        computed_tree_sha256: SHA-256 recomputed from the verified file hashes,
                              or None when no files were hashed.
        tree_sha256_ok      : True iff computed_tree_sha256 matches
                              manifest["tree_sha256"].
        mismatched          : paths whose SHA-256 differs.
        missing             : paths in manifest but absent from disk.
        outside_root        : manifest entries that are absolute or resolve
                              (through ``..`` or a symlink) to a place outside
                              ``root``. They are never opened or hashed and
                              always fail verification.
        extra_files         : unlisted files found inside release directories
                              (scripts/, hooks/, skills/, agents/, extensions/),
                              ignoring __pycache__, *.pyc, *.pyo, and .venv.
    """
    try:
        with manifest_path.open(encoding="utf-8") as fh:
            manifest = json.load(fh)
    except (ValueError, OSError) as exc:
        raise ValueError(str(exc)) from exc

    # A manifest is untrusted input: the wrong shape is an error, not a crash.
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be a JSON object")
    expected = manifest.get("files")
    if not isinstance(expected, dict):
        raise ValueError('manifest "files" must be an object of path to SHA-256')
    mismatched: list[dict] = []
    missing: list[str] = []
    outside_root: list[str] = []
    actual_hashes: dict[str, str] = {}
    verified_rel_paths: set[str] = set()
    resolved_root = root.resolve()

    for rel, expected_sha in sorted(expected.items()):
        abs_path = _contained_path(resolved_root, rel)
        if abs_path is None:
            outside_root.append(rel)
            continue
        try:
            is_file = abs_path.is_file()
        except (OSError, ValueError):
            # For example a path component too long for the filesystem.
            outside_root.append(rel)
            continue
        if not is_file:
            missing.append(rel)
            continue
        actual_sha = _sha256(abs_path)
        actual_hashes[rel] = actual_sha
        verified_rel_paths.add(abs_path.relative_to(resolved_root).as_posix())
        if actual_sha != expected_sha:
            mismatched.append(
                {"path": rel, "expected": expected_sha, "actual": actual_sha}
            )

    computed_tree_sha256 = (
        _compute_tree_sha256(actual_hashes) if actual_hashes else None
    )
    manifest_tree_sha256 = manifest.get("tree_sha256")
    tree_sha256_ok = (
        isinstance(manifest_tree_sha256, str)
        and computed_tree_sha256 is not None
        and manifest_tree_sha256 == computed_tree_sha256
    )

    listed_paths = verified_rel_paths | {
        rel for rel in expected if isinstance(rel, str)
    }
    extra_files = _find_extra_files(resolved_root, listed_paths)

    return {
        # An empty manifest checks nothing, so it cannot pass.
        "ok": (
            bool(expected)
            and not (mismatched or missing or outside_root or extra_files)
            and tree_sha256_ok
        ),
        "manifest": {
            "version": manifest.get("version"),
            "tag": manifest.get("tag"),
            "commit": manifest.get("commit"),
            "generated_at": manifest.get("generated_at"),
            "tree_sha256": manifest_tree_sha256,
        },
        "computed_tree_sha256": computed_tree_sha256,
        "tree_sha256_ok": tree_sha256_ok,
        "checked": len(expected),
        "mismatched": mismatched,
        "missing": missing,
        "outside_root": outside_root,
        "extra_files": extra_files,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify a claude-seo checkout against a release manifest."
    )
    parser.add_argument(
        "manifest", type=Path, help="Path to release-manifest.json."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root to verify (default: this checkout).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit a JSON report instead of human-readable text.",
    )
    args = parser.parse_args()

    if not args.manifest.is_file():
        print(f"Error: manifest not found: {args.manifest}", file=sys.stderr)
        return 2

    try:
        result = verify(args.manifest, args.root)
    except ValueError as exc:
        print(f"Error: cannot read manifest: {str(exc)!r}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Error: cannot read checkout file: {str(exc)!r}", file=sys.stderr)
        return 2

    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        m = result["manifest"]
        status = "OK" if result["ok"] else "FAIL"
        print(f"Verification: {status}")
        # Manifest values are printed with !r so that a newline or a terminal
        # escape in them is shown, not acted on.
        print(f"  Manifest version: {m['version']!r}  tag: {m['tag']!r}")
        print(f"  Manifest commit:  {m['commit']!r}")
        print(f"  Generated at:     {m['generated_at']!r}")
        if result["tree_sha256_ok"]:
            print(f"  Tree SHA-256:     {result['computed_tree_sha256']} (verified)")
        else:
            print(
                f"  Tree SHA-256:     MISMATCH "
                f"(manifest: {m['tree_sha256']!r}, computed: {result['computed_tree_sha256']!r})"
            )
        print(f"  Files checked:    {result['checked']}")
        if not result["checked"]:
            print("\n  The manifest lists no files, so nothing was verified.")
        if result["mismatched"]:
            print(f"\n  Mismatched ({len(result['mismatched'])}):")
            for row in result["mismatched"]:
                print(f"    - {row['path']!r}")
                print(f"        expected: {row['expected']!r}")
                print(f"        actual:   {row['actual']}")
        if result["missing"]:
            print(f"\n  Missing ({len(result['missing'])}):")
            for path in result["missing"]:
                print(f"    - {path!r}")
        if result["outside_root"]:
            print(f"\n  Outside the checkout, refused ({len(result['outside_root'])}):")
            for path in result["outside_root"]:
                print(f"    - {path!r}")
        if result["extra_files"]:
            print(
                f"\n  Unexpected files in release directories ({len(result['extra_files'])}):"
            )
            for path in result["extra_files"]:
                print(f"    - {path!r}")

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
