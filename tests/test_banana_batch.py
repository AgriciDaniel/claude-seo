"""CSV rows may leave out trailing optional columns."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "extensions" / "banana" / "scripts" / "batch.py"


def _run(csv_file: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--csv", str(csv_file), "--model", "default-model"],
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_short_row_uses_the_defaults(tmp_path) -> None:
    csv_file = tmp_path / "requests.csv"
    csv_file.write_text("prompt,ratio,resolution,model,preset\na cat\na dog,1:1\n", encoding="utf-8")

    result = _run(csv_file)

    assert result.returncode == 0, result.stderr
    cat, dog = json.loads(result.stdout)["rows"]
    assert cat["prompt"] == "a cat"
    assert cat["model"] == "default-model"
    assert cat["preset"] is None
    assert cat["ratio"] and cat["resolution"]
    assert dog["ratio"] == "1:1"
    assert dog["resolution"] == cat["resolution"]


def test_short_row_without_a_prompt_is_reported(tmp_path) -> None:
    csv_file = tmp_path / "requests.csv"
    csv_file.write_text("ratio,prompt\n16:9\n", encoding="utf-8")

    result = _run(csv_file)

    assert result.returncode == 1
    assert "Row 2: missing prompt" in result.stdout
