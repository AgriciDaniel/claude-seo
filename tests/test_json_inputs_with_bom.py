"""Files saved by Windows tools start with a byte order mark; our readers must accept it."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BOM = b"\xef\xbb\xbf"


AUDIT = {"categories": [{"name": "Content", "score": 50}]}
PRODUCT = {"@context": "https://schema.org", "@type": "Product", "name": "x"}
PAGES = [{"url": "https://a.test/", "title": "A", "description": "B"}]


@pytest.mark.parametrize("script,option,payload", [
    ("validate_audit_data.py", [], AUDIT), ("audit_score.py", [], AUDIT),
    ("schema_ecommerce_validate.py", [], PRODUCT), ("metadata_template.py", ["--pairs-file"], PAGES),
])
def test_a_byte_order_mark_does_not_change_the_answer(tmp_path, script, option, payload):
    data = json.dumps(payload)
    answers = []
    for start in (b"", BOM):
        path = tmp_path / "in.json"
        path.write_bytes(start + data.encode())
        run = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / script), *option, str(path)], capture_output=True, text=True, timeout=60
        )
        answers.append((run.returncode, run.stdout, run.stderr))
    assert "BOM" not in answers[1][1] + answers[1][2]
    assert answers[0] == answers[1]


def test_shopify_env_keeps_its_first_store(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import shopify_env

    path = tmp_path / ".shopify-env"
    path.write_bytes(b"[shop.example]\nSignature=x\n")
    plain = shopify_env.parse_env_file(path)
    path.write_bytes(BOM + b"[shop.example]\nSignature=x\n")
    assert shopify_env.parse_env_file(path) == plain and "shop.example" in str(plain)
