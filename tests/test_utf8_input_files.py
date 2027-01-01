"""Input files are UTF-8, with or without a byte order mark.

Without an explicit encoding Python uses the system code page on Windows, so
accented text was corrupted or the script crashed. Excel ("CSV UTF-8") and
PowerShell write a BOM, which broke the first value on every system.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import gsc_inspect  # noqa: E402
import indexing_notify  # noqa: E402
import validate_backlink_report  # noqa: E402
import verify_backlinks  # noqa: E402

# "Á" is C3 81 in UTF-8, and 81 is undefined in cp1252: reading it with the
# Windows code page raises instead of returning the wrong characters.
TEXT = "Café Ángel"
URL = "https://example.com/café-ángel"

with_and_without_bom = pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])


def _run(script: Path, *argv: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
    return subprocess.run(
        [sys.executable, str(script), *argv], capture_output=True, text=True, env=env, timeout=60
    )


@with_and_without_bom
def test_banana_batch_reads_the_prompt(tmp_path, encoding) -> None:
    csv_file = tmp_path / "requests.csv"
    csv_file.write_text(f"prompt,ratio\n{TEXT},16:9\n", encoding=encoding)

    result = _run(
        ROOT / "extensions" / "banana" / "scripts" / "batch.py", "--csv", str(csv_file), "--model", "m"
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout)["rows"][0]["prompt"] == TEXT


@with_and_without_bom
def test_dataforseo_normalize_reads_the_title(tmp_path, encoding) -> None:
    items = tmp_path / "results.json"
    items.write_text(json.dumps([{"title": TEXT}], ensure_ascii=False), encoding=encoding)

    result = _run(SCRIPTS / "dataforseo_normalize.py", str(items), "--module", "merchant")

    assert result.returncode == 0, result.stderr
    assert TEXT in json.dumps(json.loads(result.stdout), ensure_ascii=False)


@with_and_without_bom
def test_backlink_report_is_read(tmp_path, monkeypatch, encoding) -> None:
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"anchor": TEXT}, ensure_ascii=False), encoding=encoding)
    seen = []

    def validate_report(data):
        seen.append(data)
        return {"status": "ok", "data": {}}

    monkeypatch.setattr(validate_backlink_report, "validate_report", validate_report)
    monkeypatch.setattr(sys, "argv", ["validate_backlink_report.py", "--report", str(report), "--json"])
    validate_backlink_report.main()

    assert seen == [{"anchor": TEXT}]


@with_and_without_bom
def test_backlink_links_are_read(tmp_path, monkeypatch, encoding) -> None:
    links = tmp_path / "links.json"
    links.write_text(json.dumps([{"source_url": URL}], ensure_ascii=False), encoding=encoding)
    seen = []

    def verify(target_url, links, **kwargs):
        seen.extend(links)
        return {"status": "ok"}

    monkeypatch.setattr(verify_backlinks, "validate_url", lambda url: True)
    monkeypatch.setattr(verify_backlinks, "verify_backlinks", verify)
    monkeypatch.setattr(
        sys,
        "argv",
        ["verify_backlinks.py", "--target", "https://example.com", "--links", str(links), "--json"],
    )
    verify_backlinks.main()

    assert seen == [{"source_url": URL}]


BATCH_SCRIPTS = [
    pytest.param(gsc_inspect, "batch_inspect", ["--site-url", "https://example.com/"], id="gsc_inspect"),
    pytest.param(indexing_notify, "batch_notify", [], id="indexing_notify"),
]


@with_and_without_bom
@pytest.mark.parametrize(("module", "batch_function", "argv"), BATCH_SCRIPTS)
def test_url_batch_is_read(tmp_path, monkeypatch, module, batch_function, argv, encoding) -> None:
    batch = tmp_path / "urls.txt"
    batch.write_text(f"{URL}\n", encoding=encoding)
    seen = []

    def process(urls, *args, **kwargs):
        seen.extend(urls)
        return {}

    monkeypatch.setattr(module, batch_function, process)
    monkeypatch.setattr(sys, "argv", [module.__name__, *argv, "--batch", str(batch), "--json"])
    module.main()

    assert seen == [URL]


@pytest.mark.parametrize(("module", "batch_function", "argv"), BATCH_SCRIPTS)
def test_url_batch_in_another_encoding_is_reported(
    tmp_path, monkeypatch, capsys, module, batch_function, argv
) -> None:
    batch = tmp_path / "urls.txt"
    batch.write_text(f"{URL}\n", encoding="cp1252")
    monkeypatch.setattr(module, batch_function, lambda *args, **kwargs: pytest.fail("batch was processed"))
    monkeypatch.setattr(sys, "argv", [module.__name__, *argv, "--batch", str(batch), "--json"])

    with pytest.raises(SystemExit) as stopped:
        module.main()

    assert stopped.value.code == 1
    assert "Error reading batch file" in capsys.readouterr().err
