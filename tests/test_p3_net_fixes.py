"""Offline regressions for network decisions, parallel batches and CLI startup."""

import gzip
import io
import json
import socket
import subprocess
import sys
import threading
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests
from googleapiclient.errors import HttpError
from httplib2 import Response

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import agentic_check as agent  # noqa: E402
import bing_webmaster as bing  # noqa: E402
import commoncrawl_graph as graph  # noqa: E402
import crawl_site as crawl  # noqa: E402
import crux_history as history  # noqa: E402
import fetch_page  # noqa: E402
import gsc_inspect as gsc  # noqa: E402
import image_duplicates as images  # noqa: E402
import indexing_notify as notify  # noqa: E402
import matomo_auth as matomo  # noqa: E402
import pagespeed_check as speed  # noqa: E402
import parse_html as html  # noqa: E402
import render_page as render  # noqa: E402
import sitemap_discovery as maps  # noqa: E402
import transport_check as transport  # noqa: E402
import unlighthouse_run as unlighthouse  # noqa: E402
import url_safety  # noqa: E402
import verify_backlinks as links  # noqa: E402

ROOT = "https://example.com"
TARGET = "https://example.org/post"
TARGET_URL = ROOT + "/product"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail("Unexpected network access")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    for module in (crawl, history, gsc, notify, speed, links):
        monkeypatch.setattr(module, "validate_url", lambda url: True)
    monkeypatch.setattr(links, "_domain_last_request", {})


def response(status=200, data=None):
    resp = requests.Response()
    resp.status_code = status
    resp.url = ROOT
    resp.raw = io.BytesIO(json.dumps(data).encode())
    return resp


def api_error(status, message):
    payload = json.dumps({"error": {"code": status, "message": message}}).encode()
    return HttpError(Response({"status": str(status), "retry-after": "60"}), payload)


@pytest.mark.parametrize("status", [200, 429])
def test_redirect_checks_each_new_origin_before_fetching(status):
    calls = []

    def fetch(url):
        calls.append(url)
        if url == "http://example.com/":
            return {"status": 301, "headers": {"Location": ROOT + "/private"}}
        if url == ROOT + "/robots.txt":
            return {"status": status, "body": "User-agent: *\nDisallow: /private", "headers": {"retry-after": "42"}}
        return {"status": 404}

    meta = crawl.crawl_site("http://example.com/", fetcher=fetch)["meta"]
    assert calls == ["http://example.com/robots.txt", "http://example.com/", ROOT + "/robots.txt"]
    assert meta["pages_crawled"] == 0 and not meta["crawl_complete"]
    if status == 429:
        assert meta["rate_limited"] and meta["robots_retry_after"] == "42"


def test_crawl_robots_rate_limit_blocks_both_start_and_sitemap():
    fetch = Mock(return_value={"status": 429, "headers": {"Retry-After": "60"}})
    meta = crawl.crawl_site(ROOT, fetcher=fetch)["meta"]
    fetch.assert_called_once_with(ROOT + "/robots.txt")
    assert meta["robots_http_status"] == 429 and meta["robots_retry_after"] == "60"
    assert meta["rate_limited"] and not meta["crawl_complete"]


@pytest.mark.parametrize("status", [401, 403])
def test_denied_hub_keeps_unlinked_sitemap_pages_unverified(status):
    pages = {
        ROOT + "/": {"status": 200, "body": '<html><a href="/shop">shop</a></html>'},
        ROOT + "/shop": {"status": status},
        ROOT + "/sitemap.xml": {"status": 200, "body": f"<urlset><url><loc>{TARGET_URL}</loc></url></urlset>"},
    }
    result = crawl.crawl_site(ROOT, fetcher=lambda url: pages.get(url, {"status": 404}))
    assert result["meta"]["inaccessible_pages"] == 1
    assert not result["meta"]["crawl_complete"]
    summary = result["summary"]
    assert not summary["orphans_verified"] and not summary["orphan_urls"]
    assert summary["unverified_orphan_candidates"] == [TARGET_URL]


def test_malformed_redirect_records_a_page_error():
    def fetch(url):
        return {"status": 404} if url.endswith("robots.txt") else {"status": 302, "headers": {"Location": "http://["}}

    result = crawl.crawl_site(ROOT, fetcher=fetch, include_sitemap=False)
    assert result["meta"]["errors_count"] == 1
    assert "invalid redirect" in result["pages"][0]["error"]


@pytest.mark.parametrize("hit", [False, True])
def test_truncated_backlink_only_proves_presence(monkeypatch, hit):
    monkeypatch.setattr(links, "DOMAIN_DELAY", 0)
    monkeypatch.setattr(links, "_head_check", Mock(return_value=dict(status_code=200, exists=True, redirect_url=None)))
    content = f'<a href="{TARGET}">yes</a>' if hit else '<div id="root">'
    monkeypatch.setattr(links, "fetch_page", Mock(return_value=dict(status_code=200, content=content, too_large=True)))
    batch = links.verify_backlinks(TARGET, [{"source_url": ROOT}])["data"]
    item = batch["results"][0]
    assert item["target_found"] is (True if hit else None)
    assert item["status"] == ("verified" if hit else "error")
    assert batch["summary"]["link_removed"] == 0


def test_normalized_backlink_spacing_includes_redirect_destinations(monkeypatch):
    now = [0.0]
    starts = []

    def head(url, **kwargs):
        starts.append(now[0])
        return dict(exists=True, status_code=200, redirect_url=None)

    monkeypatch.setattr(links, "_head_check", head)
    monkeypatch.setattr(links, "time", Mock(monotonic=lambda: now[0], sleep=lambda n: now.__setitem__(0, now[0] + n)))
    links.verify_single_backlink(ROOT, TARGET, head_only=True)
    links._pace_redirect(Mock(is_redirect=True, url=TARGET, headers={"Location": ROOT + "/next"}))
    links.verify_single_backlink("https://EXAMPLE.COM.:443/page", TARGET, head_only=True)
    assert starts == [0, 2 * links.DOMAIN_DELAY]


@pytest.mark.parametrize("status", [206, 200])
@pytest.mark.parametrize("vertex", [False, True])
def test_partial_graph_is_never_consumed_or_cached(monkeypatch, status, vertex):
    bad = response(status)
    bad.raw = Mock()
    bad.close = Mock()
    if status == 200:
        bad.headers["Content-Range"] = "bytes 0-12/40"
    full = response()
    full.raw = io.BytesIO(gzip.compress(b"1\t0.4\t2\t0.2\torg.other\t3\n"))
    monkeypatch.setattr(graph.requests, "get", Mock(side_effect=[full, bad] if vertex else [bad]))
    save = Mock()
    monkeypatch.setattr(graph, "_save_cache", save)
    result = graph.get_domain_metrics("example.com", release="cc-main-2026-jul-aug-sep", force_update=True)
    assert result["status"] == "error" and result["data"] is None
    bad.raw.read.assert_not_called()
    bad.close.assert_called_once()
    save.assert_not_called()


@pytest.mark.parametrize("status", [200, 204, 206, 304])
def test_partial_image_closed_before_body_read(monkeypatch, status):
    resp = Mock(status_code=status, headers={"Content-Range": "bytes 0-1/5"} if status == 200 else {})
    monkeypatch.setattr(url_safety, "safe_requests_get", Mock(return_value=resp))
    assert images.fetch_image(ROOT)["error"]
    resp.iter_content.assert_not_called()
    resp.close.assert_called_once()


def test_source_page_http_failure_is_a_cli_error(monkeypatch, capsys):
    monkeypatch.setattr(fetch_page, "fetch_page", Mock(return_value={"status_code": 503, "error": None}))
    assert images.main(["--url", ROOT]) == 1
    assert "503" in json.loads(capsys.readouterr().out)["error"]


@pytest.mark.parametrize("path", ["", "/", "/page"])
def test_crux_fallback_only_after_url_404_and_keeps_filter(path, monkeypatch, capsys):
    monkeypatch.setattr(speed, "get_api_key", lambda: "fixture")
    monkeypatch.setattr(speed, "run_pagespeed", Mock(return_value={}))
    post = Mock(side_effect=[response(404), response(data={})])
    monkeypatch.setattr(speed.requests, "post", post)
    monkeypatch.setattr(sys, "argv", ["psi", ROOT + path, "--form-factor", "PHONE", "--json"])
    speed.main()
    expected = [{"origin": ROOT, "formFactor": "PHONE"}]
    if path == "/page":
        expected.insert(0, {"url": ROOT + path, "formFactor": "PHONE"})
    assert [call.kwargs["json"] for call in post.call_args_list] == expected
    assert json.loads(capsys.readouterr().out)["crux"]["form_factor"] == "PHONE"


def test_indexing_status_ignores_job_numbers_and_batch_continues(monkeypatch):
    service = Mock()
    api = service.urlNotifications.return_value
    api.publish.return_value.execute.side_effect = [api_error(500, "job 429"), {}]
    api.getMetadata.return_value.execute.side_effect = api_error(500, "job 404")
    monkeypatch.setattr(notify, "_connect", lambda: (service, None))
    monkeypatch.setattr(notify, "indexing_scope_error", lambda: None)
    monkeypatch.setattr(notify, "_build_indexing_service", lambda: service)
    monkeypatch.setattr(notify, "_approve", Mock())
    result = notify.batch_notify([ROOT + "/429", ROOT + "/next"], delay=0)
    assert result["summary"] == {"error": 1, "success": 1}
    assert "quota_exceeded" != result["results"][0].get("error_code")
    metadata = notify.get_notification_metadata(ROOT + "/404")
    assert metadata["error"] and metadata.get("error_code") != "no_notification"


def test_inspection_reuses_service_then_stops_before_sleep(monkeypatch):
    service = Mock()
    execute = service.urlInspection.return_value.index.return_value.inspect.return_value.execute
    execute.side_effect = [{}, api_error(429, "limit")]
    build, sleep = Mock(return_value=service), Mock()
    monkeypatch.setattr(gsc, "_build_inspection_service", build)
    monkeypatch.setattr(gsc.time, "sleep", sleep)
    result = gsc.batch_inspect([ROOT + s for s in ("/1", "/2", "/3")], ROOT)
    build.assert_called_once_with()
    sleep.assert_called_once_with(1.0)
    assert execute.call_count == result["total"] == len(result["results"]) == 2
    assert result["requested_total"] == 3
    for row in (result, result["results"][-1]):
        assert row["rate_limited"] and row["retry_after"] == "60"
        assert "Rate limit exceeded." in row["error"]


def test_bing_invalid_second_page_preserves_first_page_totals(monkeypatch):
    pages = [{"Links": [], "TotalPages": 3}, {"Links": None}]
    monkeypatch.setattr(bing, "_bing_request", Mock(side_effect=[{"status": "success", "data": p} for p in pages]))
    result = bing.get_link_counts(ROOT, "fixture")
    data = result["data"]
    assert result["status"] == "partial" and not data["complete"]
    assert data["pages_fetched"] == 1 and data["total_pages"] == 3


@pytest.mark.parametrize("payload", [None, "", "  ", {}, [], {"value": 1}, {"value": " "}])
def test_matomo_rejects_missing_version(monkeypatch, payload):
    monkeypatch.setattr(matomo, "load_config", lambda: {"matomo_url": ROOT, "matomo_token": "fixture"})
    monkeypatch.setattr(matomo, "post_to_instance", Mock(return_value=response(data=payload)))
    result = matomo.check_credentials()
    assert not result["available"] and not result["verified"] and result.get("version") is None


def test_truncated_well_known_json_is_indeterminate(monkeypatch):
    monkeypatch.setattr(agent, "WELL_KNOWN", agent.WELL_KNOWN[:1])
    monkeypatch.setattr(agent, "fetch", lambda url: {
        "status": 200, "text": "{", "truncated": True, "headers": {"content-type": "application/json"},
    })
    checks, data = agent.audit_well_known(ROOT)
    assert checks[0]["status"] == "info"
    assert next(iter(data.values()))["valid_json"] is None


def test_read_timeout_closes_agent_and_sitemap_responses(monkeypatch):
    resp = Mock(url=ROOT, status_code=200, headers={})
    resp.raw.read.side_effect = requests.Timeout("stalled")
    monkeypatch.setattr(agent, "safe_requests_get", Mock(return_value=resp))
    assert "stalled" in agent.fetch(ROOT)["error"]
    resp.close.assert_called_once()
    resp.close.reset_mock()
    monkeypatch.setattr(maps, "safe_requests_session", lambda url: nullcontext(Mock(get=Mock(return_value=resp))))
    monkeypatch.setattr(maps, "read_bounded", Mock(side_effect=requests.Timeout()))
    assert maps._bounded_fetch(ROOT, 100)["error"] == "Request timed out"
    resp.close.assert_called_once()


def test_split_image_signature_stops_as_soon_as_known(monkeypatch):
    def chunks():
        yield b"\x89P"
        yield b"NG\r\n\x1a\n"
        pytest.fail("read past signature")

    resp = Mock(status_code=200, headers={})
    resp.iter_content.return_value = chunks()
    monkeypatch.setattr(html, "safe_requests_get", Mock(return_value=resp))
    assert html.probe_image_format(ROOT)["served_format"] == "png"
    resp.close.assert_called_once()


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_nonfinite_crux_samples_leave_calendar_gaps(monkeypatch, value):
    key = "cumulative_layout_shift"
    data = {"record": {"metrics": {key: {"percentilesTimeseries": {"p75s": ["0.1"] * 7 + [value]}}}}}
    monkeypatch.setattr(history.requests, "post", Mock(return_value=response(data=data)))
    result = history.query_history(ROOT, "fixture")
    assert result["metrics"][key]["latest_p75"] is None
    assert result["trends"][key]["direction"] == "stable"
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("payload", [None, [], {"lighthouseResult": None}, {"lighthouseResult": []}])
def test_invalid_psi_shape_returns_error(monkeypatch, payload):
    monkeypatch.setattr(speed.requests, "get", Mock(return_value=response(data=payload)))
    assert speed.run_pagespeed(ROOT)["error"]


def test_stability_wall_clock_counts_driver_time(monkeypatch):
    clock = [0]
    page = Mock()

    def evaluate(expression, timeout):
        assert 0 < timeout <= 5000 - clock[0]
        clock[0] += min(200, timeout)
        return [0, 1]

    monkeypatch.setattr(render, "time", Mock(monotonic=lambda: clock[0] / 1000))
    page.locator.return_value.evaluate.side_effect = evaluate
    page.wait_for_timeout.side_effect = lambda ms: clock.__setitem__(0, clock[0] + ms)
    assert not render._wait_for_dom_stability(page, 5000)
    assert 4999 <= clock[0] <= 5000
    page.evaluate.assert_not_called()


def test_failed_unlighthouse_ignores_old_routes(monkeypatch, tmp_path):
    (tmp_path / "ci-result.json").write_text('[{"path":"/old","performance":1}]', encoding="utf-8")
    monkeypatch.setattr(unlighthouse, "_check_node", lambda: None)
    monkeypatch.setattr(unlighthouse, "validate_url_strict", lambda url: (url, None))
    monkeypatch.setattr(unlighthouse, "guarded_proxy", lambda: nullcontext("mock"))
    monkeypatch.setattr(unlighthouse.subprocess, "run", Mock(return_value=Mock(returncode=1, stdout="", stderr="")))
    result = unlighthouse.run(ROOT, output_dir=str(tmp_path))
    assert not result["ok"] and not result["routes"] and not result["aggregate_scores"]


def test_transport_keeps_path_parameters():
    assert not transport._same_url(ROOT + "/item;edition=one", ROOT + "/item;edition=two")


def test_raw_auto_forwards_agent_without_mutating_extra_headers(monkeypatch):
    get = Mock(return_value=response())
    monkeypatch.setattr(render, "safe_requests_get", get)
    monkeypatch.setattr(render, "validate_url_strict", lambda url: (url, None))
    monkeypatch.setattr(render, "read_bounded", lambda *args: (b"<html>" + b"word " * 200 + b"</html>", False))
    result = render.render_page(ROOT, user_agent="Audit/1", mode="auto", extract_content=False)
    assert result["mode_used"] == "raw"
    assert get.call_args.kwargs["headers"] == {"User-Agent": "Audit/1"}
    assert get.call_args.kwargs["extra_headers"] is None


@pytest.mark.parametrize("kind,width", [("probe", 6), ("backlink", 4), ("duplicate", 4)])
def test_parallel_batches_preserve_order_and_bound_each_host(monkeypatch, capsys, kind, width):
    # Put two spellings of the first host together. A FIFO submission window
    # filled with blocked same-host jobs could never reach this barrier.
    urls = [ROOT + "/a", "https://EXAMPLE.COM.:443/b"]
    urls.extend(f"https://cdn{i}.example.com/c" for i in range(width + 1))
    start = threading.Barrier(width, timeout=4)
    other_finished = threading.Event()
    active, order, done = set(), [], []
    lock = threading.Lock()
    outstanding = set()
    main_thread = threading.get_ident()

    def work(url, *args, **kwargs):
        host = html._host_key(url)
        with lock:
            assert host not in active and len(active) < width
            active.add(host)
            order.append(url)
            first_wave = len(order) <= width
        if first_wave:
            start.wait()
        if url == urls[0]:
            assert other_finished.wait(4)
        with lock:
            active.remove(host)
            done.append(url)
            other_finished.set()
            if kind == "duplicate":
                outstanding.add(url)
                assert len(outstanding) <= width
                return {"body": url.encode()}
        if kind == "backlink":
            return {"source_url": url, "status": "verified" if url == urls[0] else "error"}
        return {"served_format": url}

    rows = [{"src": url} for url in urls]
    if kind == "probe":
        monkeypatch.setattr(html, "probe_image_format", work)
        actual = html.probe_images(rows + [rows[0].copy()], limit=len(urls), base_url=ROOT)
        assert [item["served_format"] for item in actual] == urls + urls[:1]
    elif kind == "backlink":
        monkeypatch.setattr(links, "verify_single_backlink", work)
        result = links.verify_backlinks(TARGET, [{"source_url": url} for url in urls])["data"]
        assert [item["source_url"] for item in result["results"]] == urls
        assert result["summary"]["verified"] == 1 and result["summary"]["error"] == len(urls) - 1
    else:
        def describe(body):
            assert threading.get_ident() == main_thread
            with lock:
                outstanding.remove(body.decode())
            return {"sha256": "same", "bytes": 100, "format": "png", "dhash": None}

        monkeypatch.setattr(images, "images_from_url", lambda *args: (rows, ROOT))
        monkeypatch.setattr(images, "fetch_image", work)
        monkeypatch.setattr(images, "describe_body", describe)
        assert images.main(["--url", ROOT]) == 0
        report = json.loads(capsys.readouterr().out)
        assert report["exact_duplicates"][0]["urls"] == urls
        assert not outstanding
    assert done[0] != urls[0] and done.index(urls[0]) < done.index(urls[1])
    assert len(done) == len(urls)


def test_image_streams_overlap_only_after_dns_pin_is_released(monkeypatch):
    barrier = threading.Barrier(2, timeout=4)

    def get(url, **kwargs):
        assert html._pinned_transport.locked()
        resp = Mock(status_code=200, headers={})

        def stream(chunk_size):
            barrier.wait()
            yield b"GIF89a"

        resp.iter_content.side_effect = stream
        return resp

    monkeypatch.setattr(html, "safe_requests_get", get)
    result = html.probe_images([{"src": ROOT}, {"src": TARGET}])
    assert [row["served_format"] for row in result] == ["gif", "gif"]


@pytest.mark.parametrize("psi_only", [False, True])
def test_psi_error_order_survives_reverse_completion(monkeypatch, capsys, psi_only):
    start = threading.Barrier(2 if psi_only else 3, timeout=4)
    desktop = threading.Event()

    def psi(url, strategy, api_key):
        start.wait()
        if strategy == "mobile":
            assert desktop.wait(4)
        else:
            desktop.set()
        return {"error": strategy}

    def field(url, api_key):
        assert not psi_only
        start.wait()
        return {"error": "insufficient quota", "http_status": 429}

    monkeypatch.setattr(speed, "get_api_key", lambda: "fixture")
    monkeypatch.setattr(speed, "run_pagespeed", psi)
    monkeypatch.setattr(speed, "query_crux", field)
    monkeypatch.setattr(sys, "argv", ["psi", ROOT + "/a", "--json"] + (["--psi-only"] if psi_only else []))
    with pytest.raises(SystemExit) as exit_status:
        speed.main()
    result = json.loads(capsys.readouterr().out)
    assert exit_status.value.code == 1
    assert list(result["psi"]) == ["mobile", "desktop"] and result["error"] == "desktop"
    assert ("crux" in result) is not psi_only


@pytest.mark.parametrize("script,blocked", [
    ("ga4_report", ["google.analytics.data_v1beta"]),
    ("gsc_query", ["googleapiclient.discovery", "googleapiclient.errors"]),
    ("render_page", ["playwright.sync_api", "trafilatura", "htmldate"]),
])
@pytest.mark.parametrize("arg,code", [("--help", 0), ("--bad-option", 2)])
def test_cli_startup_skips_unused_dependencies(script, blocked, arg, code):
    check = """
import runpy, sys
script, arg, code, *blocked = sys.argv[1:]
sys.argv = [script, arg]
try:
    runpy.run_path(script, run_name="__main__")
except SystemExit as exc:
    assert exc.code == int(code), exc
else:
    raise AssertionError("CLI did not exit")
assert not set(blocked).intersection(sys.modules)
"""
    subprocess.run(
        [sys.executable, "-B", "-c", check, f"{script}.py", arg, str(code), *blocked],
        cwd=SCRIPTS, capture_output=True, check=True, timeout=10,
    )


def test_raw_with_no_extraction_never_resolves_optional_dependencies(monkeypatch):
    monkeypatch.setattr(render, "validate_url_strict", lambda url: (url, None))
    monkeypatch.setattr(render, "safe_requests_get", Mock(return_value=response()))
    monkeypatch.setattr(render, "read_bounded", lambda *args: (b"<html>hello</html>", False))
    original = render._dep

    def resolve(name):
        assert name not in render._OPTIONAL
        return original(name)

    monkeypatch.setattr(render, "_dep", resolve)
    assert render.render_page(ROOT, mode="never", extract_content=False)["error"] is None


def test_p4_gsc_query_handles_non_http_error_without_googleapiclient(monkeypatch):
    import builtins

    import gsc_query

    class _FailingRequest:
        def execute(self):
            raise RuntimeError("mock transport boom")

    class _FailingAnalytics:
        def query(self, **kwargs):
            return _FailingRequest()

    class _FailingService:
        def searchanalytics(self):
            return _FailingAnalytics()

    real_import = builtins.__import__

    def block_googleapiclient(name, *args, **kwargs):
        if name == "googleapiclient.errors" or name.startswith("googleapiclient."):
            raise ImportError("blocked for test")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(gsc_query, "_build_gsc_service", lambda: _FailingService())
    monkeypatch.setattr(builtins, "__import__", block_googleapiclient)
    for mod in list(sys.modules):
        if mod == "googleapiclient" or mod.startswith("googleapiclient."):
            monkeypatch.delitem(sys.modules, mod, raising=False)

    res = gsc_query.query_search_analytics("sc-domain:example.com")
    assert res["error"] and "mock transport boom" in res["error"]


def test_p4_crux_history_filters_non_finite_histogram_densities(monkeypatch):
    raw = {
        "record": {
            "key": {"origin": ROOT},
            "metrics": {
                "largest_contentful_paint": {
                    "percentilesTimeseries": {"p75s": [1800, "Infinity"]},
                    "histogramTimeseries": [
                        {"densities": [0.75, "Infinity"]},
                        {"densities": [0.15, "-Infinity"]},
                        {"densities": [0.10, "nan"]},
                    ],
                }
            },
            "collectionPeriods": [
                {"firstDate": {"year": 2026, "month": 11, "day": 1}, "lastDate": {"year": 2026, "month": 11, "day": 28}},
                {"firstDate": {"year": 2026, "month": 11, "day": 8}, "lastDate": {"year": 2026, "month": 12, "day": 5}},
            ],
        }
    }
    monkeypatch.setattr(history.requests, "post", Mock(return_value=response(data=raw)))
    parsed = history.query_history(ROOT, "fixture")
    lcp = parsed["metrics"]["largest_contentful_paint"]
    assert lcp["good_percentages"] == [75.0, None]
    assert lcp["needs_improvement_percentages"] == [15.0, None]
    assert lcp["poor_percentages"] == [10.0, None]
    json.dumps(parsed, allow_nan=False)


def test_p4_render_page_runpy_exposes_lazy_symbols():
    import runpy

    ns = runpy.run_path(str(SCRIPTS / "render_page.py"))
    assert "URLSafetyError" in ns and "sync_playwright" in ns
