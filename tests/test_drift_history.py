"""Offline CLI and database checks for drift history."""

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import drift_baseline as baseline  # noqa: E402
import drift_history as history  # noqa: E402

URL = "https://example.com/Guide?a=1&b=2"
ALIAS = "https://EXAMPLE.com:443/Guide/?b=2&utm_source=test&a=1#top"


def _cli(home, *args):
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPTS / "drift_history.py"), ALIAS, *args],
        env={**os.environ, "HOME": str(home), "USERPROFILE": str(home)},
        capture_output=True, text=True, timeout=10,
    )


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / ".cache/claude-seo/drift/baselines.db"
    monkeypatch.setattr(baseline, "DB_DIR", str(path.parent))
    monkeypatch.setattr(baseline, "DB_PATH", str(path))
    monkeypatch.setattr(history, "DB_PATH", str(path))
    return path


def test_missing_database_returns_empty_history_without_creating_it(db, tmp_path):
    run = _cli(tmp_path)
    assert run.returncode == 0
    data = json.loads(run.stdout)
    assert data["url"] == URL
    assert data["baselines"] == data["comparisons"] == []
    assert data["note"] and not db.exists()


def test_normalized_url_limit_and_newest_first_for_both_tables(db, tmp_path):
    assert baseline.url_hash(ALIAS) == baseline.url_hash(URL)
    with closing(baseline.init_db()) as conn:
        for url in (URL, URL, URL, URL.lower()):
            key = baseline.url_hash(url)
            row = conn.execute(
                "INSERT INTO baselines(url,url_hash,timestamp) VALUES (?,?,CURRENT_TIMESTAMP)",
                (url, key),
            )
            conn.execute(
                "INSERT INTO comparisons(url,url_hash,baseline_id,timestamp,results_json) "
                "VALUES (?,?,?,CURRENT_TIMESTAMP,'{}')", (url, key, row.lastrowid),
            )
        conn.commit()
    run = _cli(tmp_path, "--limit", "2")
    assert run.returncode == 0
    data = json.loads(run.stdout)
    assert data["url"] == URL
    assert [row["id"] for row in data["baselines"]] == [3, 2]
    assert [row["baseline_id"] for row in data["comparisons"]] == [3, 2]


@pytest.mark.parametrize("kind", ["corrupt", "directory"])
def test_unreadable_database_returns_json_and_nonzero_exit(db, tmp_path, kind):
    db.parent.mkdir(parents=True)
    if kind == "corrupt":
        db.write_bytes(b"not a database" * 40)
    else:
        db.mkdir()
    run = _cli(tmp_path)
    assert run.returncode == 1
    assert "Traceback" not in run.stderr
    assert json.loads(run.stdout)["error"]


def test_query_failure_also_returns_error_and_closes_connection(db, monkeypatch):
    db.parent.mkdir(parents=True)
    conn = sqlite3.connect(db)
    monkeypatch.setattr(history, "init_db", lambda: conn)
    assert "no such table" in history.get_history(URL)["error"]
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")


def test_schema_failure_closes_database_before_returning_error(db, monkeypatch):
    db.parent.mkdir(parents=True)
    db.write_bytes(b"broken database" * 40)
    conn = sqlite3.connect(db)
    monkeypatch.setattr(sqlite3, "connect", lambda path: conn)
    assert history.get_history(URL)["error"]
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")
