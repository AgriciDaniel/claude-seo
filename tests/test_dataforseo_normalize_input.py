"""Input files of dataforseo_normalize.py: encodings, broken files, failed tasks (#619)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "dataforseo_normalize.py"
ITEM = {"title": "Café mug", "price": 9.5, "currency": "EUR", "product_id": "1", "data_docid": "2", "gid": "3"}
RESPONSE = {"tasks": [{"status_code": 20000, "result": [{"items": [ITEM]}]}]}


def _run(path, *args, stdin=None):
    return subprocess.run([sys.executable, str(SCRIPT), str(path), *args], input=stdin,
                          capture_output=True, timeout=60)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
@pytest.mark.parametrize("via_stdin", [False, True])
def test_utf8_is_read_with_and_without_a_byte_order_mark(tmp_path, encoding, via_stdin):
    raw = json.dumps(RESPONSE, ensure_ascii=False).encode(encoding)
    source = tmp_path / "in.json"
    source.write_bytes(raw)
    done = _run("-", stdin=raw) if via_stdin else _run(source)
    assert done.returncode == 0, done.stderr
    item = json.loads(done.stdout)["items"][0]
    assert item["title"] == "Café mug"
    # The sellers lookup needs one of these ids, so they stay in the output.
    assert (item["product_id"], item["data_docid"], item["gid"]) == ("1", "2", "3")


@pytest.mark.parametrize("raw, message", [
    ('{"title": "Café"}'.encode("cp1252"), "not UTF-8"),
    (b'{"tasks": [', "not valid JSON"),
    (b"", "not valid JSON"),
    (b"5", "not a DataForSEO response"),
    (b'["a"]', "not a DataForSEO response"),
    (b'{"tasks": 5}', "not a DataForSEO response"),
])
def test_a_broken_file_gives_a_clear_error(tmp_path, raw, message):
    source = tmp_path / "in.json"
    source.write_bytes(raw)
    done = _run(source)
    assert done.returncode == 1 and done.stdout == b""
    assert message in done.stderr.decode() and "Traceback" not in done.stderr.decode()


def test_a_missing_file_gives_a_clear_error(tmp_path):
    done = _run(tmp_path / "none.json")
    assert done.returncode == 1
    assert "cannot read" in done.stderr.decode() and "Traceback" not in done.stderr.decode()


def test_a_failed_task_is_not_an_empty_result(tmp_path):
    source = tmp_path / "in.json"
    source.write_text(json.dumps({"tasks": [
        *RESPONSE["tasks"], {"status_code": 40501, "status_message": "Invalid Field", "result": None},
    ]}))
    done = _run(source)
    out = json.loads(done.stdout)
    assert out["total_items"] == 1
    assert out["task_errors"] == ["task 2 returned no items: 40501 Invalid Field"]
    assert "Invalid Field" in done.stderr.decode()


def test_a_refused_request_is_not_an_empty_result(tmp_path):
    source = tmp_path / "in.json"
    source.write_text(json.dumps({"status_code": 40100, "status_message": "Not authorized", "tasks": None}))
    out = json.loads(_run(source).stdout)
    assert out["task_errors"] == ["the response has no tasks: 40100 Not authorized"]


def test_a_truncated_list_says_so(tmp_path):
    source = tmp_path / "in.json"
    source.write_text(json.dumps([ITEM] * 50))
    out = json.loads(_run(source, "--max-tokens", "200").stdout)
    assert out["total_items"] < 50 and out["truncated_from"] == 50
    assert "truncated_from" not in json.loads(_run(source).stdout)
