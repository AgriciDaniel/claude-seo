"""Release manifest generation and comparison using local fixtures."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import release_sign  # noqa: E402


def test_manifest_hashes_file_bytes_and_sorted_paths_deterministically(tmp_path, monkeypatch):
    monkeypatch.setattr(release_sign, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(release_sign, "_git_or_none", lambda *args: None)
    files = {"z.txt": b"last\r\n", "a.bin": b"\x00\xff"}
    for name, content in files.items():
        (tmp_path / name).write_bytes(content)
    hashes = {name: hashlib.sha256(content).hexdigest() for name, content in files.items()}
    tree = f"{hashes['a.bin']}  a.bin\n{hashes['z.txt']}  z.txt\n".encode()
    for order in (list(files), list(reversed(files))):
        manifest = release_sign.build_manifest(order)
        assert manifest["files"] == hashes
        assert manifest["tree_sha256"] == hashlib.sha256(tree).hexdigest()
    (tmp_path / "a.bin").write_bytes(b"changed")
    assert release_sign.build_manifest(files)["tree_sha256"] != manifest["tree_sha256"]


def test_compare_reports_only_added_removed_and_changed_files():
    old = {"files": {"same": "1", "edit": "2", "gone": "3"}, "tree_sha256": "old"}
    new = {"files": {"same": "1", "edit": "4", "new": "5"}, "tree_sha256": "new"}
    assert release_sign.compare(old, new) == {
        "added": ["new"], "removed": ["gone"], "changed": ["edit"],
        "tree_sha256_old": "old", "tree_sha256_new": "new",
    }


def _compare(old, new):
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPTS / "release_sign.py"), "--compare", str(old), str(new)],
        capture_output=True, text=True, timeout=10,
    )


def test_compare_accepts_bom_in_both_manifests(tmp_path):
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    old.write_text('{"files": {}}', encoding="utf-8-sig")
    new.write_text('{"files": {"added": "abc"}}', encoding="utf-8-sig")
    run = _compare(old, new)
    assert run.returncode == 0 and not run.stderr
    assert json.loads(run.stdout)["added"] == ["added"]


@pytest.mark.parametrize("content", [None, b"{bad", b"\xff", b"null", b'{"files":[]}', b"{}"])
def test_bad_manifest_fails_cleanly(tmp_path, content):
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    old.write_text('{"files": {}}', encoding="utf-8")
    if content is not None:
        new.write_bytes(content)
    run = _compare(old, new)
    assert run.returncode != 0 and not run.stdout
    assert "new.json" in run.stderr and "Traceback" not in run.stderr
