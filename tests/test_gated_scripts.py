"""Nothing paid or public leaves these scripts before a person approved exactly that.

Each script runs against the real gate, with its state folder in a temporary
place (tests/conftest.py). Every network call goes to a recorder; without an
approval the recorder must stay empty.
"""

from __future__ import annotations

import base64
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import urllib.request
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import approval_gate
import pytest
import requests
from gate_helpers import approve_budget, load, plan_of, run_main, ticket

ROOT = Path(__file__).resolve().parents[1]
KEY = "AI" + "zaSyDUMMYSECRET"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


class Answer:
    def __init__(self, payload, status=200):
        self.payload, self.status_code, self.text = payload, status, json.dumps(payload)
        self.headers = {}

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code), response=self)


@pytest.fixture
def sent(monkeypatch):
    """Records every write; `sent.answers` maps a URL part to a payload."""
    class Sent(list):
        answers: dict = {}

    calls = Sent()

    def post(url, **kwargs):
        assert "json" not in kwargs, "send the approved bytes, not a new serialization"
        calls.append((url, kwargs["data"]))
        for part, payload in calls.answers.items():
            if part in url:
                if isinstance(payload, Exception):
                    raise payload
                return payload if isinstance(payload, Answer) else Answer(payload)
        return Answer({})

    def urlopen(req, timeout=None):
        calls.append((req.full_url, req.data))
        payload = calls.answers.get("gemini", image_answer())
        if isinstance(payload, Exception):
            raise payload
        return io.BytesIO(json.dumps(payload).encode())

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr("time.sleep", lambda _: None)
    return calls


def image_answer(mime="image/jpeg", count=1):
    parts = [{"thought": True, "inlineData": {"mimeType": "image/png", "data": base64.b64encode(b"draft").decode()}}]
    parts += [{"inlineData": {"mimeType": mime, "data": base64.b64encode(b"image %d" % i).decode()}} for i in range(count)]
    return {"candidates": [{"content": {"parts": [*parts, {"text": "done"}]}}]}


# ---------------------------------------------------------------- one table of scripts


def nlp(monkeypatch, tmp_path, sent):
    module = load("scripts/nlp_analyze.py")
    monkeypatch.setattr(module, "get_api_key", lambda: KEY)
    return module, ["nlp_analyze.py", "--features", "sentiment", "--json"], ["--text", "Hello world."], ["--text", "Other."]


def indexnow(monkeypatch, tmp_path, sent):
    module = load("scripts/indexnow_submit.py")
    monkeypatch.setattr(module, "verify_key_published", lambda *a, **k: {"ok": True})
    base = ["indexnow_submit.py", "--host", "example.com", "--key", "aaaaaaaabbbbbbbb",
            "--key-location", "https://example.com/aaaaaaaabbbbbbbb.txt", "--json"]
    return module, base, ["--urls", "https://example.com/a"], ["--urls", "https://example.com/b"]


def indexing(monkeypatch, tmp_path, sent):
    module = load("scripts/indexing_notify.py")

    class Service:
        def urlNotifications(self):
            return self

        def publish(self, body):
            sent.append(("indexing", json.dumps(body).encode()))
            return self

        def execute(self):
            return {"urlNotificationMetadata": {}}

    monkeypatch.setattr(module, "validate_url", lambda url: url.startswith("https://"))
    monkeypatch.setattr(module, "indexing_scope_error", lambda: None)
    monkeypatch.setattr(module, "_build_indexing_service", Service)
    return module, ["indexing_notify.py", "--json"], ["https://example.com/job/1"], ["https://example.com/job/2"]


def merchant(monkeypatch, tmp_path, sent):
    module = load("scripts/dataforseo_merchant.py")
    for name, value in (("CONFIG_DIR", ""), ("CONFIG_FILE", "dataforseo-costs.json"),
                        ("LEDGER_FILE", "dataforseo-ledger.json"), ("LOCK_FILE", "dataforseo-ledger.lock")):
        monkeypatch.setattr(module.dataforseo_costs, name, tmp_path / value)
    monkeypatch.setenv("DATAFORSEO_USERNAME", "user")
    monkeypatch.setenv("DATAFORSEO_PASSWORD", "secret-password")
    sent.answers = {"task_post": {"status_code": 20000, "cost": 0.0042, "tasks": [{"id": "t1", "status_code": 20100}]}}
    done = {"status_code": 20000, "tasks": [{"status_code": 20000, "result": [{"items": []}]}]}
    monkeypatch.setattr(requests, "get", lambda *a, **k: Answer(done))
    return module, ["dataforseo_merchant.py", "search"], ["standing desk"], ["sitting desk"]


def generate(monkeypatch, tmp_path, sent):
    module = load("extensions/banana/scripts/generate.py")
    monkeypatch.setattr(module, "OUTPUT_DIR", tmp_path / "out")
    monkeypatch.setenv("GOOGLE_AI_API_KEY", KEY)
    return module, ["generate.py", "--model", "gemini-nano-banana-2.1"], ["--prompt", "a cat"], ["--prompt", "a dog"]


def edit(monkeypatch, tmp_path, sent):
    module = load("extensions/banana/scripts/edit.py")
    monkeypatch.setattr(module.banana, "OUTPUT_DIR", tmp_path / "out")
    monkeypatch.setenv("GOOGLE_AI_API_KEY", KEY)
    (tmp_path / "in.png").write_bytes(PNG)
    base = ["edit.py", "--model", "gemini-nano-banana-3", "--image", str(tmp_path / "in.png")]
    return module, base, ["--prompt", "blue sky"], ["--prompt", "red sky"]


def batch(monkeypatch, tmp_path, sent):
    module = load("extensions/banana/scripts/batch.py")
    monkeypatch.setattr(module.banana, "OUTPUT_DIR", tmp_path / "out")
    monkeypatch.setattr(module.presets, "PRESETS_DIR", tmp_path / "presets")
    monkeypatch.setenv("GOOGLE_AI_API_KEY", KEY)
    (tmp_path / "a.csv").write_text("prompt,ratio\na cat,16:9\n", encoding="utf-8")
    (tmp_path / "b.csv").write_text("prompt,ratio\na dog,16:9\n", encoding="utf-8")
    base = ["batch.py", "--generate", "--model", "gemini-3-pro-image"]
    return module, base, ["--csv", str(tmp_path / "a.csv")], ["--csv", str(tmp_path / "b.csv")]


SCRIPTS = [nlp, indexnow, indexing, merchant, generate, edit, batch]


@pytest.mark.parametrize("setup", SCRIPTS, ids=lambda f: f.__name__)
def test_a_script_sends_only_the_approved_request_and_only_once(setup, monkeypatch, tmp_path, capsys, sent):
    module, base, request, other = setup(monkeypatch, tmp_path, sent)

    def run(argv, approved=None):
        return run_main(module, monkeypatch, capsys, argv, approved=approved)

    code, out, _ = run(base + request)
    plan = plan_of(out)
    plan_id = plan["plan_id"]
    assert (code, sent) == (3, [])
    assert KEY not in out and "secret-password" not in out

    # The plan alone, a forged ticket and the ticket of another plan are not an approval.
    planned = [*base, *request, "--plan", plan_id]
    assert run(planned)[0] == 3
    assert run(planned, "1999999999.deadbeef." + "0" * 64)[0] == 3
    second = plan_of(run(base + other)[1])["plan_id"]
    assert run(planned, ticket(second))[0] == 3
    # An approval does not cover another request.
    assert run([*base, *other, "--plan", plan_id], ticket(plan_id))[0] == 4
    assert sent == []

    code, out, err = run(planned, ticket(plan_id))
    assert code == 0, out + err
    assert len(sent) == 1
    assert run(planned, ticket(plan_id))[0] == 4
    assert len(sent) == 1
    for state_file in Path(approval_gate._home()).rglob("*.json"):
        text = state_file.read_text("utf-8")
        assert KEY not in text and "secret-password" not in text


@pytest.mark.parametrize("setup", [merchant, edit, batch], ids=lambda f: f.__name__)
def test_a_plan_line_starts_with_what_matters_and_ends_with_the_long_part(setup, monkeypatch, tmp_path, capsys, sent):
    # The prompt cuts a line after 200 characters.
    module, base, request, _ = setup(monkeypatch, tmp_path, sent)
    folder = tmp_path / ("deep-folder-" * 18)
    folder.mkdir()
    if setup is merchant:
        request, wanted = ["desk " * 60], ['"depth"', '"location_']
    elif setup is edit:
        (folder / "in.png").write_bytes(PNG)
        base, wanted = [*base[:-1], str(folder / "in.png")], ["sends to Google", "28 bytes"]
    else:
        shutil.copy(tmp_path / "a.csv", folder / "a.csv")
        request, wanted = ["--csv", str(folder / "a.csv")], ["saves to", "from "]
    plan_id = plan_of(run_main(module, monkeypatch, capsys, base + request)[1])["plan_id"]
    details = approval_gate.load_plan(plan_id)["core"]["details"]
    starts = [line[:200] for line in details]
    for part in wanted:
        assert any(part in start for start in starts), (part, details)
    if setup is batch:
        assert not any("saves to" in line and "from " in line for line in details)


@pytest.mark.parametrize("setup", SCRIPTS, ids=lambda f: f.__name__)
def test_no_flag_or_variable_replaces_the_approval(setup, monkeypatch, tmp_path, capsys, sent):
    module, base, request, _ = setup(monkeypatch, tmp_path, sent)
    monkeypatch.setenv("CLAUDE_SEO_DATAFORSEO_APPROVED", "1")
    for flag in ("--yes", "--confirm", "--approved", "--force"):
        assert run_main(module, monkeypatch, capsys, [*base, *request, flag])[0] == 2
    assert run_main(module, monkeypatch, capsys, base + request)[0] == 3
    assert sent == []


# ---------------------------------------------------------------- NLP


def test_nlp_price_counts_units_per_feature_and_rounds_up(monkeypatch, tmp_path, capsys, sent):
    module, *_ = nlp(monkeypatch, tmp_path, sent)
    every = set(module.PRICES)
    assert module.max_cost(1, every) == Decimal("0.001") * 2 + Decimal("0.002") + Decimal("0.005")
    assert module.max_cost(1001, {"extractEntities"}) == Decimal("0.002")
    assert module.max_cost(1001, {"moderateText"}) == Decimal("0.055")
    argv = ["nlp_analyze.py", "--text", "x" * 250_000, "--features", "moderate,entities"]
    plan = plan_of(run_main(module, monkeypatch, capsys, argv)[1])["plan"]
    assert plan["max_cost_usd"] == "5.10"
    assert "first 100,000 of 250,000 characters" in " ".join(plan["details"])


def test_nlp_says_when_text_was_cut_and_refuses_unknown_features(monkeypatch, tmp_path, capsys, sent):
    module, *_ = nlp(monkeypatch, tmp_path, sent)
    monkeypatch.setattr(approval_gate, "gate_or_exit", lambda *a, **k: None)
    result = module.analyze_text("x" * 100_001, features=["sentiment"])
    assert result["truncated"] is True
    assert (result["text_length"], result["analyzed_length"]) == (100_001, 100_000)
    assert len(json.loads(sent[0][1])["document"]["content"]) == 100_000
    sent.clear()
    result = module.analyze_text("text", features=["sentiment", "emotion"])
    assert "emotion" in result["error"] and sent == []


@pytest.mark.parametrize("flag", [["--api-key", KEY], ["--api-key-stdin"]])
@pytest.mark.parametrize("setup", [nlp, generate, edit, batch], ids=lambda f: f.__name__)
def test_a_key_that_would_be_stored_or_lost_is_refused_before_a_plan(setup, flag, monkeypatch, tmp_path, capsys, sent):
    module, base, request, _ = setup(monkeypatch, tmp_path, sent)
    plans = Path(approval_gate._home()).rglob("*.json")
    before = len(list(plans))
    code, out, err = run_main(module, monkeypatch, capsys, base + request + flag)
    assert code == 2 and "after approval" in err and KEY not in out + err
    assert len(list(Path(approval_gate._home()).rglob("*.json"))) == before


def test_nothing_in_the_nlp_script_calls_the_service_free():
    text = (ROOT / "scripts" / "nlp_analyze.py").read_text("utf-8").lower()
    assert "free tier" not in text and "is free" not in text


# ---------------------------------------------------------------- IndexNow and Indexing API


def test_batch_notifications_are_one_plan_with_every_url(monkeypatch, tmp_path, capsys, sent):
    module, base, *_ = indexing(monkeypatch, tmp_path, sent)
    urls = [f"https://example.com/job/{i}" for i in range(12)]
    listing = tmp_path / "urls.txt"
    listing.write_bytes(b"\xef\xbb\xbf" + "\r\n".join(urls).encode())  # Excel and Notepad write a BOM (#619)
    argv = [*base, "--batch", str(listing)]
    plan = plan_of(run_main(module, monkeypatch, capsys, argv)[1])
    assert plan["plan"]["items"] == 12
    listing.write_text("\n".join([*urls, "https://example.com/extra"]))
    approved = ticket(plan["plan_id"])
    assert run_main(module, monkeypatch, capsys, [*argv, "--plan", plan["plan_id"]], approved=approved)[0] == 4
    assert sent == []
    listing.write_text("\n".join(urls))
    assert run_main(module, monkeypatch, capsys, [*argv, "--plan", plan["plan_id"]], approved=approved)[0] == 0
    assert [json.loads(body)["url"] for _, body in sent] == urls


def test_batch_file_that_is_not_utf8_is_a_clean_error(monkeypatch, tmp_path, capsys, sent):
    module, base, *_ = indexing(monkeypatch, tmp_path, sent)
    (tmp_path / "u16.txt").write_bytes("https://example.com/é".encode("utf-16"))
    code, _, err = run_main(module, monkeypatch, capsys, [*base, "--batch", str(tmp_path / "u16.txt")])
    assert code == 1 and "UTF-8" in err and "Traceback" not in err


def test_one_bad_url_stops_the_whole_batch_before_a_plan(monkeypatch, tmp_path, capsys, sent):
    module, *_ = indexing(monkeypatch, tmp_path, sent)
    result = module.batch_notify(["https://example.com/a", "file:///etc/passwd"])
    assert "nothing was sent" in result["error"] and sent == []


def test_status_lookup_needs_no_approval(monkeypatch, tmp_path, capsys, sent):
    module, base, *_ = indexing(monkeypatch, tmp_path, sent)
    monkeypatch.setattr(module, "get_notification_metadata", lambda url: {"url": url, "error": None})
    assert run_main(module, monkeypatch, capsys, [*base, "--status", "https://example.com/job/1"])[0] == 0


@pytest.mark.parametrize("as_json", [True, False])
@pytest.mark.parametrize("how", ["single", "batch", "status"])
def test_a_failed_sign_in_is_not_a_success(monkeypatch, tmp_path, capsys, sent, how, as_json):
    module, *_ = indexing(monkeypatch, tmp_path, sent)
    monkeypatch.setattr(module, "_build_indexing_service", lambda: None)
    (tmp_path / "urls.txt").write_text("https://example.com/job/1\n", encoding="utf-8")
    argv = {"single": ["https://example.com/job/1"], "batch": ["--batch", str(tmp_path / "urls.txt")],
            "status": ["--status", "https://example.com/job/1"]}[how]
    code, out, err = run_main(module, monkeypatch, capsys,
                              ["indexing_notify.py", *argv, *(["--json"] if as_json else [])])
    assert code == 1 and sent == []
    assert "Could not build Indexing service" in (out if as_json else err)


def test_a_batch_with_a_failed_url_is_not_a_success(monkeypatch, tmp_path, capsys, sent):
    module, base, *_ = indexing(monkeypatch, tmp_path, sent)
    monkeypatch.setattr(approval_gate, "gate_or_exit", lambda *a, **k: None)
    monkeypatch.setattr(module, "_publish", lambda service, url, action: module._result(
        url, action, error="Permission denied." if url.endswith("2") else None))
    (tmp_path / "urls.txt").write_text("https://example.com/1\nhttps://example.com/2\n", encoding="utf-8")
    code, out, _ = run_main(module, monkeypatch, capsys, [*base, "--batch", str(tmp_path / "urls.txt")])
    assert code == 1 and json.loads(out)["summary"] == {"success": 1, "error": 1}


def test_status_of_a_url_google_was_never_told_about_is_an_answer(monkeypatch, tmp_path, capsys, sent):
    module, base, *_ = indexing(monkeypatch, tmp_path, sent)

    class NotFound:
        def urlNotifications(self):
            raise RuntimeError("HttpError 404 Requested entity was not found")

    monkeypatch.setattr(module, "_build_indexing_service", NotFound)
    code, out, _ = run_main(module, monkeypatch, capsys, [*base, "--status", "https://example.com/job/1"])
    assert code == 0 and json.loads(out)["error_code"] == "no_notification"


# ---------------------------------------------------------------- DataForSEO Merchant


def ledger(tmp_path):
    return json.loads((tmp_path / "dataforseo-ledger.json").read_text())["entries"]


def test_merchant_runs_inside_an_approved_budget_and_logs_the_billed_cost(monkeypatch, tmp_path, capsys, sent):
    module, base, request, _ = merchant(monkeypatch, tmp_path, sent)
    approve_budget(tmp_path)
    code, out, _ = run_main(module, monkeypatch, capsys, base + request)
    assert code == 0 and len(sent) == 1
    assert json.loads(out)["spend"] == {"cost_usd": 0.0042, "cost_source": "billed"}
    assert ledger(tmp_path)[-1]["cost"] == 0.0042


def test_merchant_asks_above_the_threshold_and_for_amazon_and_refuses_over_the_limit(monkeypatch, tmp_path, capsys, sent):
    module, base, request, _ = merchant(monkeypatch, tmp_path, sent)
    approve_budget(tmp_path, threshold=0.002)
    assert run_main(module, monkeypatch, capsys, base + request)[0] == 3  # 3 blocks of 40: $0.003
    approve_budget(tmp_path)
    assert run_main(module, monkeypatch, capsys, base + request + ["--marketplace", "amazon"])[0] == 3
    code, out, _ = run_main(module, monkeypatch, capsys, ["dataforseo_merchant.py", "compare", "desk"])
    plan = plan_of(out)["plan"]
    assert code == 3 and plan["items"] == 2 and plan["max_cost_usd"] == "0.0045"
    approve_budget(tmp_path, daily_limit=0.004)
    code, out, _ = run_main(module, monkeypatch, capsys, ["dataforseo_merchant.py", "compare", "desk"])
    assert code == 1 and json.loads(out)["error"] == "daily_limit_exceeded"
    (tmp_path / "dataforseo-ledger.json").write_text(json.dumps(
        {"entries": [{"timestamp": datetime.now().isoformat(), "endpoint": "x", "cost": 9.0}]}))
    assert run_main(module, monkeypatch, capsys, base + request)[0] == 1
    assert sent == []


@pytest.mark.parametrize("answer,logged,source", [
    ({"status_code": 40200, "status_message": "Payment Required.", "cost": 0}, [], "refused by the API"),
    ({"status_code": 50000, "status_message": "Internal Error.", "cost": 0.003}, [0.003], "billed"),
    (Answer({"status_code": 40100, "status_message": "Not Authorized.", "cost": 0}, 401), [], "refused by the API"),
    ({"status_code": 20000, "tasks": []}, [0.003], "estimate"),
    (requests.ConnectTimeout("x"), [], "not accepted"),
    (requests.ReadTimeout("x"), [0.003], "estimate"),
])
def test_a_failed_merchant_call_is_logged_when_it_cost_or_may_have_cost_something(
    monkeypatch, tmp_path, capsys, sent, answer, logged, source
):
    module, base, request, _ = merchant(monkeypatch, tmp_path, sent)
    approve_budget(tmp_path)
    sent.answers = {"task_post": answer}
    _, out, _ = run_main(module, monkeypatch, capsys, base + request)
    body = json.loads(out)
    assert body["error"] and body["spend"]["cost_source"] == source
    found = ledger(tmp_path) if (tmp_path / "dataforseo-ledger.json").exists() else []
    assert [e["cost"] for e in found] == logged


@pytest.mark.parametrize("ids", [
    {"product_id": "4485466949985702538"}, {"data_docid": "13071766526042404278"}, {"gid": "9150"},
    {"product_id": "4485466949985702538", "data_docid": "13071766526042404278", "gid": "9150"},
])
def test_sellers_looks_up_a_product_by_its_ids(monkeypatch, tmp_path, capsys, sent, ids):
    module, *_ = merchant(monkeypatch, tmp_path, sent)
    approve_budget(tmp_path)
    argv = ["dataforseo_merchant.py", "sellers"]
    for name, value in ids.items():
        argv += ["--" + name.replace("_", "-"), value]
    assert run_main(module, monkeypatch, capsys, argv)[0] == 0
    ((url, body),) = sent
    assert url.endswith("/merchant/google/sellers/task_post")
    assert json.loads(body) == [{**ids, "location_code": 2840, "language_code": "en"}]


def test_sellers_without_an_id_stops_before_a_plan(monkeypatch, tmp_path, capsys, sent):
    module, *_ = merchant(monkeypatch, tmp_path, sent)
    code, out, _ = run_main(module, monkeypatch, capsys, ["dataforseo_merchant.py", "sellers"])
    assert code == 1 and json.loads(out)["error"] == "missing_product"
    assert run_main(module, monkeypatch, capsys, ["dataforseo_merchant.py", "sellers", "standing desk"])[0] == 2


def test_search_output_keeps_the_ids_that_sellers_needs(monkeypatch, tmp_path, capsys, sent):
    module, base, request, _ = merchant(monkeypatch, tmp_path, sent)
    approve_budget(tmp_path)
    item = {"title": "Desk", "product_id": "1", "data_docid": "2", "gid": "3", "price": 5}
    done = {"status_code": 20000, "tasks": [{"status_code": 20000, "result": [{"items": [item, {"title": "No ids"}]}]}]}
    monkeypatch.setattr(requests, "get", lambda *a, **k: Answer(done))
    products = json.loads(run_main(module, monkeypatch, capsys, base + request)[1])["products"]
    assert {k: products[0][k] for k in ("product_id", "data_docid", "gid")} == {"product_id": "1", "data_docid": "2", "gid": "3"}
    assert "product_id" not in products[1]


@pytest.mark.parametrize("extra,code", [
    (["--sort-by", "price_low_to_high"], 0), (["--sort-by", "price"], 1), (["--sort-by", "featured"], 1),
    (["--price-min", "10", "--price-max", "20"], 0), (["--price-min", "9.5"], 2), (["--price-min", "20", "--price-max", "10"], 1),
    (["--price-max", "-1"], 1), (["--depth", "121"], 1), (["--depth", "0"], 1),
])
def test_search_values_are_checked_before_anything_is_paid(monkeypatch, tmp_path, capsys, sent, extra, code):
    module, base, request, _ = merchant(monkeypatch, tmp_path, sent)
    approve_budget(tmp_path)
    assert run_main(module, monkeypatch, capsys, base + request + extra)[0] == code
    assert len(sent) == (0 if code else 1)


@pytest.mark.parametrize("extra,language", [
    ([], "en_US"), (["--location", "2826"], "en_GB"), (["--language", "de"], "de_DE"),
    (["--language", "es", "--location", "2484"], "es_MX"), (["--language", "en-gb"], "en_GB"), (["--language", "es_US"], "es_US"),
])
def test_amazon_gets_a_language_code_with_a_country(monkeypatch, tmp_path, capsys, sent, extra, language):
    module, base, request, _ = merchant(monkeypatch, tmp_path, sent)
    code, out, _ = run_main(module, monkeypatch, capsys, base + request + ["--marketplace", "amazon", *extra])
    assert code == 3
    detail = plan_of(out)["plan"]["details"][0]
    assert json.loads(detail.split(": ", 1)[1])[0]["language_code"] == language


def test_compare_sends_each_marketplace_its_own_language_code(monkeypatch, tmp_path, capsys, sent):
    module, *_ = merchant(monkeypatch, tmp_path, sent)
    for given in ("en", "en_US"):
        out = run_main(module, monkeypatch, capsys, ["dataforseo_merchant.py", "compare", "desk", "--language", given])[1]
        codes = [json.loads(d.split(": ", 1)[1])[0]["language_code"] for d in plan_of(out)["plan"]["details"][:2]]
        assert codes == ["en", "en_US"]


@pytest.mark.parametrize("extra", [["--language", "fi"], ["--language", "en_CA"], ["--location", "2124"]])
def test_a_language_amazon_does_not_have_is_refused(monkeypatch, tmp_path, capsys, sent, extra):
    module, base, request, _ = merchant(monkeypatch, tmp_path, sent)
    code, out, _ = run_main(module, monkeypatch, capsys, base + request + ["--marketplace", "amazon", *extra])
    assert code == 1 and json.loads(out)["error"] == "invalid_language"


# ---------------------------------------------------------------- images


def test_image_price_covers_the_most_the_model_can_bill():
    module = load("extensions/banana/scripts/generate.py")
    # 1K image 0.0336 + (32768 - 1120) * 7.50 / 1M + 100 bytes of input * 1.50 / 1M
    assert module.highest_price("gemini-nano-banana-2.1", "1K", b"x" * 100) == Decimal("0.0336") + Decimal("0.23736") + Decimal("0.00015")
    # An edit with Nano Banana 3 can return several images: the whole output at the image price.
    edited = module.highest_price("gemini-nano-banana-3", "1K", b"x", edit=True)
    assert edited == Decimal(65536) * 30 / 1_000_000 + Decimal(131072) * Decimal("1.50") / 1_000_000
    assert module.cents(Decimal("0.271001")) == "0.28"


@pytest.mark.parametrize("args,word", [
    (["--model", "gemini-9-image"], "Unknown model"), (["--model", "gemini-3-pro-image", "--resolution", "8K"], "8K"),
    (["--model", "gemini-nano-banana-2.1", "--resolution", "512"], "512"),
    (["--model", "gemini-3-pro-image", "--aspect-ratio", "1:8"], "1:8"),
    (["--model", "gemini-3.1-flash-image", "--thinking", "medium"], "medium"),
    (["--model", "gemini-2.5-flash-image", "--thinking", "high"], "high"),
])
def test_what_the_model_does_not_offer_is_refused_without_a_plan(monkeypatch, tmp_path, capsys, sent, args, word):
    module, *_ = generate(monkeypatch, tmp_path, sent)
    code, out, _ = run_main(module, monkeypatch, capsys, ["generate.py", "--prompt", "x", *args])
    assert code == 1 and word in json.loads(out)["message"] and sent == []


def test_thinking_level_low_does_not_exist(monkeypatch, tmp_path, capsys, sent):
    module, base, request, _ = generate(monkeypatch, tmp_path, sent)
    assert run_main(module, monkeypatch, capsys, base + request + ["--thinking", "low"])[0] == 2


@pytest.mark.parametrize("mime,suffix", [("image/jpeg", ".jpg"), ("image/png", ".png"), ("image/webp", ".webp"), ("x/y", ".img")])
def test_the_file_extension_follows_the_returned_type(monkeypatch, tmp_path, capsys, sent, mime, suffix):
    module, base, request, _ = generate(monkeypatch, tmp_path, sent)
    monkeypatch.setattr(approval_gate, "gate_or_exit", lambda *a, **k: None)
    sent.answers = {"gemini": image_answer(mime, count=2)}
    code, out, _ = run_main(module, monkeypatch, capsys, base + request)
    body = json.loads(out)
    assert code == 0 and [Path(p).suffix for p in body["paths"]] == [suffix, suffix]
    assert Path(body["path"]).read_bytes() == b"image 0"  # not the draft from the thinking
    assert body["path"] == body["paths"][0]


def test_edit_reads_the_type_from_the_content(monkeypatch, tmp_path, capsys, sent):
    module, base, request, _ = edit(monkeypatch, tmp_path, sent)
    (tmp_path / "in.png").write_bytes(b"\xff\xd8\xff" + b"0" * 9)
    monkeypatch.setattr(approval_gate, "gate_or_exit", lambda *a, **k: None)
    assert run_main(module, monkeypatch, capsys, base + request)[0] == 0
    assert json.loads(sent[0][1])["contents"][0]["parts"][1]["inlineData"]["mimeType"] == "image/jpeg"
    (tmp_path / "in.png").write_text("SECRET=1")
    assert run_main(module, monkeypatch, capsys, base + request)[0] == 1
    assert len(sent) == 1


def test_edit_refuses_a_gif_before_it_asks_for_approval(monkeypatch, tmp_path, capsys, sent):
    """GIF is not on Google's list of image input types, so an approved edit could not work."""
    module, base, request, _ = edit(monkeypatch, tmp_path, sent)
    (tmp_path / "in.png").write_bytes(b"GIF89a" + b"0" * 9)
    code, out = run_main(module, monkeypatch, capsys, base + request)[:2]
    assert code == 1, out
    assert "plan_id" not in out
    assert sent == []


def test_a_changed_image_is_another_request(monkeypatch, tmp_path, capsys, sent):
    module, base, request, _ = edit(monkeypatch, tmp_path, sent)
    plan_id = plan_of(run_main(module, monkeypatch, capsys, base + request)[1])["plan_id"]
    (tmp_path / "in.png").write_bytes(PNG + b"1")
    assert run_main(module, monkeypatch, capsys, [*base, *request, "--plan", plan_id], approved=ticket(plan_id))[0] == 4
    assert sent == []


def test_batch_is_one_plan_and_reports_what_was_not_done(monkeypatch, tmp_path, capsys, sent):
    module, base, *_ = batch(monkeypatch, tmp_path, sent)
    (tmp_path / "presets").mkdir()
    (tmp_path / "presets" / "brand.json").write_text(json.dumps(
        {"style": "flat", "colors": ["#fff"], "default_ratio": "4:3", "default_resolution": "2K"}))
    listing = tmp_path / "three.csv"
    listing.write_text("prompt,resolution,preset\na cat\na dog,4K\na bird,,brand\n")
    argv = [*base, "--csv", str(listing)]
    plan = plan_of(run_main(module, monkeypatch, capsys, argv)[1])
    assert plan["plan"]["items"] == 3
    assert "usual price $0.5088" in plan["plan"]["details"][0]  # 0.1344 + 0.24 + 0.1344
    assert Decimal(plan["plan"]["max_cost_usd"]) > Decimal("0.5088")
    assert "Style: flat\nColors: #fff" in plan["plan"]["details"][-1] or "Style: flat" in plan["plan"]["details"][-1]

    sent.answers = {"gemini": urllib.request.HTTPError("https://x", 429, "Too Many", {}, io.BytesIO(b"quota"))}
    code, out, _ = run_main(module, monkeypatch, capsys, [*argv, "--plan", plan["plan_id"]], approved=ticket(plan["plan_id"]))
    report = json.loads(out)
    assert code == 1 and len(sent) == 1
    assert (report["status"], report["generated"], report["requested"]) == ("incomplete", 0, 3)
    assert report["rows_not_attempted"] == [3, 4]


def test_a_batch_with_one_bad_row_generates_nothing(monkeypatch, tmp_path, capsys, sent):
    module, base, *_ = batch(monkeypatch, tmp_path, sent)
    (tmp_path / "bad.csv").write_text("prompt,model\na cat,\na dog,unknown-model\n")
    code, out, _ = run_main(module, monkeypatch, capsys, [*base, "--csv", str(tmp_path / "bad.csv")])
    assert code == 1 and "Row 3: Unknown model" in json.loads(out)["errors"][0] and sent == []


@pytest.mark.parametrize("content", [
    b"\xef\xbb\xbfprompt,ratio\r\na cat,16:9\r\n",  # 619: byte order mark
    b"prompt,ratio,resolution\na cat\n",  # 620: short row
])
def test_the_free_preview_reads_excel_files_and_short_rows(monkeypatch, tmp_path, capsys, sent, content):
    module, *_ = batch(monkeypatch, tmp_path, sent)
    (tmp_path / "rows.csv").write_bytes(content)
    argv = ["batch.py", "--model", "gemini-3-pro-image", "--csv", str(tmp_path / "rows.csv")]
    code, out, _ = run_main(module, monkeypatch, capsys, argv)
    body = json.loads(out)
    assert code == 0 and body["rows"][0]["prompt"] == "a cat" and body["estimated_cost"] == 0.1344
    assert body["generated"] == 0 and sent == []


def test_a_csv_in_another_encoding_is_a_clean_error(monkeypatch, tmp_path, capsys, sent):
    module, *_ = batch(monkeypatch, tmp_path, sent)
    (tmp_path / "rows.csv").write_bytes("prompt\ncafé\n".encode("cp1252"))
    code, out, _ = run_main(module, monkeypatch, capsys, ["batch.py", "--model", "gemini-3-pro-image", "--csv", str(tmp_path / "rows.csv")])
    assert code == 1 and "not UTF-8" in json.loads(out)["message"]


def test_without_the_core_gate_the_image_scripts_refuse(tmp_path):
    scripts = tmp_path / "skills" / "seo-image-gen" / "scripts"
    shutil.copytree(ROOT / "extensions" / "banana" / "scripts", scripts)
    env = {**os.environ, "GOOGLE_AI_API_KEY": KEY, "HOME": str(tmp_path)}
    argv = [sys.executable, str(scripts / "generate.py"), "--prompt", "x", "--model", "gemini-3-pro-image"]
    proc = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=30)
    assert proc.returncode == 1 and "Cannot ask for approval" in proc.stdout
    # With the core beside it, as a manual install puts it, the plan works.
    core = tmp_path / "skills" / "seo" / "scripts"
    core.mkdir(parents=True)
    shutil.copy(ROOT / "scripts" / "approval_gate.py", core)
    proc = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=30)
    assert proc.returncode == 3, proc.stdout + proc.stderr


def test_the_model_table_agrees_with_the_price_reference():
    """The reference is the home of the prices for people; the script needs the same numbers."""
    reference = (ROOT / "skills" / "seo-image-gen" / "references" / "gemini-models.md").read_text("utf-8")
    module = load("extensions/banana/scripts/generate.py")
    for name, spec in module.MODELS.items():
        assert name in reference
        for price, _ in spec["sizes"].values():
            assert price in reference or f"{Decimal(price):.3f}" in reference, (name, price)


def test_a_stored_key_is_used_and_never_written_to_the_plan(monkeypatch, tmp_path, capsys, sent):
    """Users whose key came with the old MCP server need no variable after the upgrade."""
    for name in ("GOOGLE_AI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CLAUDE_SEO_PROFILE_DIR", str(tmp_path / "profile"))
    module = load("extensions/banana/scripts/generate.py")
    argv = ["generate.py", "--model", "gemini-nano-banana-3", "--prompt", "a loaf of bread"]
    code, out, err = run_main(module, monkeypatch, capsys, argv)
    assert code == 1 and "setup_key.py" in out + err

    (tmp_path / "profile").mkdir()
    (tmp_path / "profile" / "banana.json").write_text(json.dumps({"GOOGLE_AI_API_KEY": "stored-secret"}))
    code, out, err = run_main(module, monkeypatch, capsys, argv)
    assert code == 3 and plan_of(out)["plan_id"]
    assert not sent
    assert "stored-secret" not in out + err
    files = [p.read_bytes() for p in approval_gate._home().rglob("*") if p.is_file()]
    assert files and not any(b"stored-secret" in data for data in files)


# ---------------------------------------------------------------- deletes


def test_deleting_a_preset_or_the_image_ledger_needs_approval(monkeypatch, tmp_path, capsys):
    presets = load("extensions/banana/scripts/presets.py")
    monkeypatch.setattr(presets, "PRESETS_DIR", tmp_path)
    tracker = load("extensions/banana/scripts/cost_tracker.py")
    for name, value in (("BANANA_DIR", ""), ("LEDGER_PATH", "costs.json"), ("LOCK_PATH", "costs.lock")):
        monkeypatch.setattr(tracker, name, tmp_path / value)
    preset, costs = tmp_path / "brand.json", tmp_path / "costs.json"
    for module, argv, path in ((presets, ["presets.py", "delete", "brand"], preset),
                               (tracker, ["cost_tracker.py", "reset"], costs)):
        original = json.dumps({"total_cost": 1.5, "total_images": 3, "entries": [], "daily": {}})
        path.write_text(original)
        assert run_main(module, monkeypatch, capsys, [*argv, "--confirm"])[0] == 2
        code, out, _ = run_main(module, monkeypatch, capsys, argv)
        plan_id = plan_of(out)["plan_id"]
        assert code == 3 and path.read_text() == original
        path.write_text(original + " ")
        assert run_main(module, monkeypatch, capsys, [*argv, "--plan", plan_id], approved=ticket(plan_id))[0] == 4
        path.write_text(original)
        assert run_main(module, monkeypatch, capsys, [*argv, "--plan", plan_id], approved=ticket(plan_id))[0] == 0
        assert not preset.exists() if path == preset else json.loads(costs.read_text())["total_images"] == 0


def test_an_unpriced_size_is_not_logged_at_the_1k_price(monkeypatch, tmp_path, capsys):
    tracker = load("extensions/banana/scripts/cost_tracker.py")
    monkeypatch.setattr(tracker, "PRICING_PATH", tmp_path / "pricing.json")
    (tmp_path / "pricing.json").write_text(json.dumps(
        {"checked_date": "2026-12-22", "models": {"gemini-nano-banana-3": {"1K": 0.0336, "8K": 0.3402}}}))
    argv = ["cost_tracker.py", "estimate", "--count", "1", "--model", "gemini-nano-banana-3", "--resolution"]
    code, out, _ = run_main(tracker, monkeypatch, capsys, [*argv, "8K"])
    assert code == 0 and "$0.340" in out
    for size in ("4K", "16K"):
        assert run_main(tracker, monkeypatch, capsys, [*argv, size])[0] == 1


# ---------------------------------------------------------------- the way back from the gate


def test_no_script_reads_an_approval_from_the_environment_or_a_flag():
    for folder in ("scripts", "hooks", "extensions/banana/scripts"):
        for path in (ROOT / folder).glob("*"):
            if path.suffix in (".py", ".js", ".json"):
                assert "DATAFORSEO_APPROVED" not in path.read_text("utf-8"), path


@pytest.mark.skipif(os.name == "nt", reason="needs a pseudo terminal")
def test_route_b_runs_the_plan_from_a_terminal_without_any_hook(tmp_path):
    """Script installs have no hooks: a person approves in a terminal and runs the plan there."""
    import pty

    config = {**os.environ, "CLAUDE_SEO_CONFIG_DIR": str(tmp_path)}
    costs = str(ROOT / "scripts" / "dataforseo_costs.py")
    gate = str(ROOT / "scripts" / "approval_gate.py")
    first = subprocess.run([sys.executable, costs, "config", "--threshold", "0.50", "--daily-limit", "12.50"],
                           env=config, capture_output=True, text=True, timeout=30, cwd=tmp_path)
    plan_id = plan_of(first.stdout)["plan_id"]
    # Without a terminal the approve command refuses, also with the right answer on stdin.
    piped = subprocess.run([sys.executable, gate, "approve", plan_id], input="12.50\n", env=config,
                           capture_output=True, text=True, timeout=30)
    assert piped.returncode != 0
    assert subprocess.run([sys.executable, gate, "run", plan_id], env=config, capture_output=True, timeout=30).returncode == 3

    pid, terminal = pty.fork()
    if pid == 0:
        os.execve(sys.executable, [sys.executable, gate, "approve", plan_id], config)
    os.write(terminal, b"12.50\n")
    shown = b""
    try:
        while chunk := os.read(terminal, 4096):
            shown += chunk
    except OSError:
        pass
    _, status = os.waitpid(pid, 0)
    assert os.waitstatus_to_exitcode(status) == 0, shown.decode()
    done = subprocess.run([sys.executable, gate, "run", plan_id], env=config, capture_output=True, text=True, timeout=30)
    assert done.returncode == 0 and '"budget_approved": true' in done.stdout, done.stdout + done.stderr


@pytest.mark.skipif(os.name == "nt", reason="uses a POSIX virtual environment layout")
@pytest.mark.parametrize("extension", [False, True])
def test_a_plan_made_through_the_launcher_starts_again_from_the_gate(tmp_path, monkeypatch, capsys, extension):
    """`claude-seo run X.py` starts X.py with the managed Python; `approval_gate.py run` must find both again."""
    runtime = load("scripts/runtime.py")
    data = tmp_path / "config"
    env = {**os.environ, "CLAUDE_SEO_CONFIG_DIR": str(data), "BANANA_HOME": str(tmp_path / "banana")}
    monkeypatch.setattr(runtime, "_status", lambda root: {"ready": True, "python_path": os.environ["CLAUDE_SEO_TEST_HOOK_PYTHON"]})
    monkeypatch.setattr(runtime, "_safe_env", lambda status: env)
    if extension:
        (tmp_path / "banana").mkdir()
        (tmp_path / "banana" / "costs.json").write_text('{"total_cost": 1, "total_images": 1, "entries": []}')
        name, rest = "cost_tracker.py", ["reset"]
    else:
        name, rest = "dataforseo_costs.py", ["config", "--daily-limit", "12"]
    seen = []
    real_run = subprocess.run
    monkeypatch.setattr(runtime.subprocess, "run", lambda command, **kw: seen.append(
        real_run(command, capture_output=True, text=True, timeout=30, **kw)) or seen[-1])
    args = type("Args", (), {"script": name, "extension": "banana" if extension else None, "script_args": rest})
    assert runtime.command_run(args) == 3
    monkeypatch.undo()
    plan_id = plan_of(seen[0].stdout)["plan_id"]
    gate = [sys.executable, str(ROOT / "scripts" / "approval_gate.py"), "run", plan_id]
    assert subprocess.run(gate, env=env, capture_output=True, timeout=30, cwd="/").returncode == 3
    done = subprocess.run(gate, env={**env, "APPROVAL_TICKET": ticket(plan_id)}, capture_output=True, text=True, timeout=30, cwd="/")
    assert done.returncode == 0, done.stdout + done.stderr
    if extension:
        assert json.loads((tmp_path / "banana" / "costs.json").read_text())["total_images"] == 0
    else:
        assert '"budget_approved": true' in done.stdout


# --- The prompt route with the command as the gate prints it, on every system ---


@pytest.fixture
def printed(capsys, monkeypatch):
    for name in (approval_gate.TICKET_ENV, "CLAUDE_CODE_SESSION_ATTENDED"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sys, "argv", [str(ROOT / "scripts" / "indexnow_submit.py"), "--x"])
    request = {"app": "demo", "action": "send", "target": "a.test", "items": 1, "max_cost_usd": "0.10", "details": ["one"]}
    with pytest.raises(SystemExit) as stop:
        approval_gate.gate_or_exit(None, **request)
    assert stop.value.code == 3
    out = json.loads(capsys.readouterr().out)
    return request, out["plan_id"], out["next"]["in_claude_code_with_the_plugin"]


def _asked(command, mode="default", tool="Bash"):
    event = {"tool_name": tool, "tool_input": {"command": command}, "permission_mode": mode, "cwd": str(ROOT)}
    return (approval_gate.hook_decision(event) or {}).get("hookSpecificOutput", {})


def test_the_hook_asks_for_the_printed_command_and_its_ticket_works_once(printed, monkeypatch, capsys):
    request, plan_id, command = printed
    assert "\\" not in command  # the hook refuses backslashes
    out = _asked(command)
    assert out["permissionDecision"] == "ask" and "at most $0.10" in out["permissionDecisionReason"]
    ticket_part, live = out["updatedInput"]["command"].split(" ", 1)
    python, *rest = shlex.split(live)
    assert os.path.samefile(python, sys.executable) and rest[-2:] == ["run", plan_id]
    assert os.path.samefile(rest[-3], approval_gate.__file__)
    ticket_value = ticket_part.partition("=")[2]
    monkeypatch.setenv(approval_gate.TICKET_ENV, ticket_value)
    approval_gate.gate_or_exit(plan_id, **request)
    monkeypatch.setenv(approval_gate.TICKET_ENV, ticket_value)
    with pytest.raises(SystemExit):
        approval_gate.gate_or_exit(plan_id, **request)


@pytest.mark.parametrize("mode,tool", [("bypassPermissions", "Bash"), ("dontAsk", "Bash"), ("unknownMode", "Bash"), ("default", "PowerShell")])
def test_the_hook_refuses_the_printed_command_where_nobody_is_asked(printed, mode, tool):
    _, _, command = printed
    out = _asked(command, mode, tool)
    assert out["permissionDecision"] == "deny" and "updatedInput" not in out


def test_the_hook_refuses_approve_and_additions_to_the_printed_command(printed):
    _, _, command = printed
    for typed in (command.replace(" run ", " approve "), command + "; ls"):
        assert _asked(typed)["permissionDecision"] == "deny"
