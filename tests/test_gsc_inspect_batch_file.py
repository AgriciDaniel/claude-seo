"""URL files for gsc_inspect.py: a byte order mark, and text that is not UTF-8."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
pytest.importorskip("googleapiclient")

import gsc_inspect  # noqa: E402

URLS = ["https://example.com/a", "https://example.com/caf\u00e9"]


def _run(monkeypatch, tmp_path, content: bytes) -> list:
    path = tmp_path / "urls.txt"
    path.write_bytes(content)
    seen = []
    monkeypatch.setattr(
        gsc_inspect, "batch_inspect",
        lambda urls, site, delay: seen.extend(urls) or {"results": []},
    )
    monkeypatch.setattr(sys, "argv", [
        "gsc_inspect.py", "--batch", str(path), "--site-url", "sc-domain:example.com", "--json"])
    gsc_inspect.main()
    return seen


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_the_first_url_is_read_intact(monkeypatch, tmp_path, encoding) -> None:
    assert _run(monkeypatch, tmp_path, "\n".join(URLS).encode(encoding)) == URLS


@pytest.mark.parametrize("encoding", ["cp1252", "utf-16"])
def test_other_encodings_give_a_clean_error(monkeypatch, tmp_path, capsys, encoding) -> None:
    with pytest.raises(SystemExit) as exc:
        _run(monkeypatch, tmp_path, "\n".join(URLS).encode(encoding))
    assert exc.value.code == 1
    assert "not UTF-8" in capsys.readouterr().err


def test_permission_error_asks_for_full_not_owner(monkeypatch) -> None:
    from googleapiclient.errors import HttpError
    from httplib2 import Response

    class Service:
        def __getattr__(self, _name):
            return lambda *a, **k: self

        def execute(self):
            raise HttpError(Response({"status": 403}), b"{}")

    monkeypatch.setattr(gsc_inspect, "validate_url", lambda url: True)
    monkeypatch.setattr(gsc_inspect, "_build_inspection_service", Service)
    error = gsc_inspect.inspect_url(URLS[0], "sc-domain:example.com")["error"]
    assert "Full user" in error and "Owner" not in error
