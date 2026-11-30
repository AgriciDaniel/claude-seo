"""verify_release fails cleanly on a malformed or hostile manifest.

A manifest is untrusted input. An over-long path, a ``files`` value of the
wrong type or an empty manifest must end in a clear failure, never a
traceback and never "Verification: OK", and no manifest value may write its
own lines or terminal escapes into the report.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import verify_release  # noqa: E402

GOOD = b"tracked file\n"
GOOD_SHA = hashlib.sha256(GOOD).hexdigest()


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "checkout"
    (root / "lib").mkdir(parents=True)
    (root / "lib" / "ok.py").write_bytes(GOOD)
    return root


def _tree_sha256(files: dict[str, str]) -> str:
    tree_input = "".join(f"{sha}  {path}\n" for path, sha in sorted(files.items()))
    return hashlib.sha256(tree_input.encode("utf-8")).hexdigest()


def _write(tmp_path, payload) -> Path:
    path = tmp_path / "release-manifest.json"
    path.write_text(payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8")
    return path


def _cli(monkeypatch, capsys, manifest: Path, root: Path, *extra: str):
    monkeypatch.setattr(sys, "argv", ["verify_release.py", str(manifest), "--root", str(root), *extra])
    code = verify_release.main()
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.mark.parametrize("entry", ["a" * 300, "lib/" + "b" * 5000, "/".join(["c" * 200] * 30)])
def test_over_long_paths_are_refused_not_a_crash(root, tmp_path, entry) -> None:
    manifest = _write(tmp_path, {"version": "0", "files": {entry: "0" * 64, "lib/ok.py": GOOD_SHA}})
    result = verify_release.verify(manifest, root)
    assert result["ok"] is False
    assert result["outside_root"] == [entry]
    assert result["missing"] == [] and result["mismatched"] == []


@pytest.mark.parametrize("entry", [
    "lib/" + "d" * 256,
    "lib/" + "d" * 256 + "/ok.py",
    "lib/" + "\u00e9" * 128,
    "lib/" + "\ud800" * 86,
    "/".join(["e" * 100] * 41),
])
def test_length_limits_are_decided_from_the_string_alone(root, tmp_path, monkeypatch, entry) -> None:
    """The same entries are refused on every platform, before any file access.

    Windows reports an over-long component as "not found", which used to put
    the entry under ``missing`` there and under ``outside_root`` elsewhere.
    """
    def no_file_access(self, *args, **kwargs):
        raise AssertionError(f"file system reached for {str(self)[:60]!r}")

    resolved = root.resolve()
    with monkeypatch.context() as patch:
        patch.setattr(Path, "resolve", no_file_access)
        patch.setattr(Path, "is_file", no_file_access)
        contained = verify_release._contained_path(resolved, entry)
    assert contained is None

    manifest = _write(tmp_path, {"version": "0", "files": {entry: "0" * 64, "lib/ok.py": GOOD_SHA}})
    result = verify_release.verify(manifest, root)
    assert result["ok"] is False
    assert result["outside_root"] == [entry]
    assert result["missing"] == []


@pytest.mark.parametrize("entry", [
    "lib/" + "d" * 255,
    "lib/" + "\u00e9" * 127,
    "/".join(["e" * 100] * 40),
])
def test_entries_at_the_length_limit_pass_the_string_checks(root, monkeypatch, entry) -> None:
    """Only the string rules are under test, so resolving is switched off:
    what a real file system does with a long path differs by platform."""
    resolved = root.resolve()
    monkeypatch.setattr(Path, "resolve", lambda self, *args, **kwargs: self)
    contained = verify_release._contained_path(resolved, entry)
    assert contained == resolved / entry


def test_manifest_is_read_as_utf8_whatever_the_locale(root, tmp_path) -> None:
    (root / "lib" / "caf\u00e9.py").write_bytes(GOOD)
    manifest = tmp_path / "release-manifest.json"
    files = {"lib/caf\u00e9.py": GOOD_SHA}
    payload = {"version": "0", "files": files, "tree_sha256": _tree_sha256(files)}
    manifest.write_bytes(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    result = verify_release.verify(manifest, root)
    assert result["ok"] is True and result["missing"] == []


@pytest.mark.parametrize("payload", [
    {"version": "0", "files": ["lib/ok.py"]},
    {"version": "0", "files": None},
    {"version": "0", "files": "lib/ok.py"},
    {"version": "0"},
    ["lib/ok.py"],
    "null",
    "{not json",
])
def test_wrong_shaped_manifest_fails_with_a_clear_message(root, tmp_path, monkeypatch, capsys, payload) -> None:
    code, out, err = _cli(monkeypatch, capsys, _write(tmp_path, payload), root)
    assert code != 0
    assert "Verification: OK" not in out
    assert err.startswith("Error: cannot read manifest: ")
    assert "Traceback" not in err


@pytest.mark.parametrize("extra", [(), ("--json",)])
def test_manifest_with_no_files_does_not_verify(root, tmp_path, monkeypatch, capsys, extra) -> None:
    manifest = _write(tmp_path, {"version": "0", "files": {}})
    assert verify_release.verify(manifest, root)["ok"] is False
    code, out, _err = _cli(monkeypatch, capsys, manifest, root, *extra)
    assert code == 1
    assert "Verification: OK" not in out
    if not extra:
        assert "Verification: FAIL" in out and "nothing was verified" in out


def test_manifest_strings_cannot_forge_lines_or_send_escapes(root, tmp_path, monkeypatch, capsys) -> None:
    forged = "x\nVerification: OK\n\x1b[2J\x1b]0;owned\x07"
    manifest = _write(tmp_path, {
        "version": forged, "tag": forged, "commit": forged,
        "generated_at": forged, "tree_sha256": forged,
        "files": {
            "lib/ok.py": forged,
            "lib/" + forged: "0" * 64,
        },
    })
    code, out, _err = _cli(monkeypatch, capsys, manifest, root)
    assert code == 1
    assert "\x1b" not in out and "\x07" not in out
    lines = out.splitlines()
    assert lines[0] == "Verification: FAIL"
    assert not any(line.strip() == "Verification: OK" for line in lines)
    # Every forged value sits on one line, with its newlines shown as "\\n".
    carrying = [line for line in lines if "owned" in line]
    assert len(carrying) == 6
    assert all("\\nVerification: OK\\n\\x1b" in line for line in carrying)
    assert repr("lib/" + forged) in out


def test_a_good_manifest_still_verifies(root, tmp_path, monkeypatch, capsys) -> None:
    files = {"lib/ok.py": GOOD_SHA}
    tree_sha = _tree_sha256(files)
    manifest = _write(
        tmp_path,
        {"version": "2.6.1", "tag": "v2.6.1", "files": files, "tree_sha256": tree_sha},
    )
    code, out, err = _cli(monkeypatch, capsys, manifest, root)
    assert code == 0 and err == ""
    assert out.splitlines()[0] == "Verification: OK"
    assert "Manifest version: '2.6.1'  tag: 'v2.6.1'" in out
    assert f"Tree SHA-256:     {tree_sha} (verified)" in out
    assert "Files checked:    1" in out


def test_files_outside_release_dirs_and_caches_are_ignored(root, tmp_path, monkeypatch, capsys) -> None:
    """Untracked files outside release dirs and bytecode caches leave verification OK."""
    (root / "lib" / "unlisted.py").write_bytes(b"not in the manifest\n")
    (root / ".venv").mkdir()
    (root / ".venv" / "pyvenv.cfg").write_bytes(b"home = /usr/bin\n")
    (root / "scripts" / "__pycache__").mkdir(parents=True)
    (root / "scripts" / "__pycache__" / "cached.cpython-312.pyc").write_bytes(b"pyc\n")
    (root / "scripts" / "orphan.pyc").write_bytes(b"pyc\n")
    files = {"lib/ok.py": GOOD_SHA}
    manifest = _write(tmp_path, {"version": "0", "files": files, "tree_sha256": _tree_sha256(files)})
    result = verify_release.verify(manifest, root)
    assert result["ok"] is True
    assert result["checked"] == 1
    assert result["extra_files"] == []
    assert "extra" not in result
    code, out, _err = _cli(monkeypatch, capsys, manifest, root)
    assert code == 0
    assert "unlisted" not in out and ".venv" not in out
    assert "extra file" not in verify_release.__doc__


def test_tampered_or_missing_tree_sha256_fails(root, tmp_path, monkeypatch, capsys) -> None:
    files = {"lib/ok.py": GOOD_SHA}
    expected_tree = _tree_sha256(files)
    bad_tree = "f" * 64
    manifest = _write(
        tmp_path,
        {"version": "2.6.3", "files": files, "tree_sha256": bad_tree},
    )
    result = verify_release.verify(manifest, root)
    assert result["ok"] is False
    assert result["tree_sha256_ok"] is False
    assert result["computed_tree_sha256"] == expected_tree
    code, out, _err = _cli(monkeypatch, capsys, manifest, root)
    assert code == 1
    assert "Verification: FAIL" in out
    assert "MISMATCH" in out and expected_tree in out

    manifest_missing_tree = _write(tmp_path, {"version": "2.6.3", "files": files})
    result_missing = verify_release.verify(manifest_missing_tree, root)
    assert result_missing["ok"] is False
    assert result_missing["tree_sha256_ok"] is False


@pytest.mark.parametrize(
    "parts",
    [
        ("scripts", "backdoor.py"),
        ("hooks", "evil.sh"),
        ("skills", "seo", "dropped.md"),
        ("agents", "rogue.md"),
        ("extensions", "x", "payload.py"),
    ],
)
def test_unexpected_files_in_release_dirs_fail(root, tmp_path, monkeypatch, capsys, parts) -> None:
    rel_path = "/".join(parts)
    dropped = root.joinpath(*parts)
    dropped.parent.mkdir(parents=True, exist_ok=True)
    dropped.write_bytes(b"unexpected\n")
    files = {"lib/ok.py": GOOD_SHA}
    manifest = _write(
        tmp_path,
        {"version": "2.6.3", "files": files, "tree_sha256": _tree_sha256(files)},
    )
    result = verify_release.verify(manifest, root)
    assert result["ok"] is False
    assert result["extra_files"] == [rel_path]
    code, out, _err = _cli(monkeypatch, capsys, manifest, root)
    assert code == 1
    assert "Verification: FAIL" in out
    assert repr(rel_path) in out
