"""WebMCP entry points, the shared training preference and the ARD rules of Lighthouse 13.9.1.

Sources read 2026-12-22: the v13.9.1 tag of GoogleChrome/lighthouse
(core/gather/gatherers/agentic/ard.js, core/gather/gatherers/webmcp.js,
third-party/ard/ard.js), the WebMCP draft of 2026-12-18 and
draft-kelley-aipref-training-preference-signal-00. No live network.
"""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

pytest.importorskip("requests")
pytest.importorskip("bs4")
import agentic_check as ac  # noqa: E402
import agentic_fix as af  # noqa: E402


def _entry_point(js: str) -> tuple[str, dict]:
    data: dict = {}
    checks = ac._webmcp_markup(ac._soup(f"<script>{js}</script>"), "https://example.com/", data)
    return next(c["status"] for c in checks if c["id"] == "webmcp-entry-point"), data["webmcp"]


# --------------------------------------------------------------------------- WebMCP


@pytest.mark.parametrize("js", [
    "document.modelContext.registerTool({})",
    "document?.modelContext?.registerTool({})",
    "document ?. modelContext",
    "document\n  .modelContext",
    "window.document.modelContext",
    'document["modelContext"]',
    "document?.['modelContext']",
    'if("modelContext"in document)a()',
    "if ('modelContext' in document) a()",
])
def test_every_document_model_context_form_is_detected(js):
    status, data = _entry_point(js)
    assert status == "pass" and data["document_modelContext"]


@pytest.mark.parametrize("js", [
    "window.toolManager.registerTool({})",
    "window?.toolManager?.registerTool({})",
    'self["toolManager"]',
    'if("toolManager"in window)a()',
    "globalThis.toolManager",
])
def test_window_tool_manager_is_the_current_entry_point(js):
    status, data = _entry_point(js)
    assert status == "pass" and data["window_toolManager"]


@pytest.mark.parametrize("js", [
    "document.modelContextProvider",
    "mydocument.modelContext",
    "$document.modelContext",
    'if("modelContexts"in document)a()',
    'if("modelContext"in documents)a()',
    # A name many agent frameworks use for their own object.
    "const toolManager = make(); toolManager.registerTool({}); this.toolManager.run()",
    "window.toolManagers",
])
def test_longer_or_foreign_names_are_not_an_entry_point(js):
    assert _entry_point(js)[0] == "na"


def test_navigator_with_the_new_entry_point_gets_no_warning():
    assert _entry_point("window.toolManager ?? navigator.modelContext")[0] == "pass"
    assert _entry_point("navigator?.modelContext?.registerTool({})")[0] == "warn"


@pytest.mark.parametrize("js", ["mc.registerTool({})", "mc.registerTool?.({})",
                                'mc["registerTool"]({})'])
def test_register_tool_call_forms_are_counted(js):
    assert _entry_point(js)[1]["registerTool_call_sites"] == 1


@pytest.mark.parametrize("unit", ["document ", "document" + " " * 200, '"modelContext" ',
                                  "document?.[", "window[ "])
def test_the_entry_point_scan_stays_linear(unit):
    text = (unit * (2_000_000 // len(unit)))[:2_000_000]
    start = time.perf_counter()
    for pattern in (ac._TOOL_MANAGER, ac._DOCUMENT_CONTEXT, ac._NAVIGATOR_CONTEXT,
                    ac._REGISTER_TOOL):
        pattern.search(text)
    assert time.perf_counter() - start < 5


def _run_draft(host_setup: str) -> dict:
    """Run a drafted module in node with a fake form and one fake host API."""
    draft = af.draft_webmcp("https://e.test/", '<form id="f"><input name="q" required></form>')[0]
    module = draft["imperative_js"].split('<script type="module">')[1].split("</script>")[0]
    setup = ("globalThis.RadioNodeList=class{};globalThis.window=globalThis;let got={};"
             "globalThis.document={getElementById:()=>({elements:{namedItem:()=>null},"
             "requestSubmit(){got.submitted=true}})};" + host_setup)
    tail = "const out=await got.tool.execute({});console.log(JSON.stringify({...got,out}));"
    proc = subprocess.run([shutil.which("node"), "--input-type=module", "-e",
                           setup + module + tail],
                          capture_output=True, text=True, timeout=60, check=True)
    return json.loads(proc.stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_draft_registers_the_nested_shape_on_the_tool_manager():
    got = _run_draft("window.toolManager={registerTool(t){got.tool=t;got.via='manager'}};"
                     "document.modelContext={registerTool(t){got.via='document'}};")
    assert got["via"] == "manager" and got["submitted"]
    nested = got["tool"]["naturalLanguageProperties"]
    assert {"description", "inputSchema", "outputSchema", "annotations"} == set(nested)
    assert "description" not in got["tool"]
    assert set(got["out"]) == set(nested["outputSchema"]["required"])


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_draft_falls_back_to_the_older_flat_shape():
    got = _run_draft("document.modelContext={registerTool(t){got.tool=t}};")
    assert got["tool"]["inputSchema"]["required"] == ["q"] and got["tool"]["description"]


def test_draft_no_longer_uses_navigator():
    draft = af.draft_webmcp("https://e.test/", '<form id="f"><input name="q"></form>')[0]
    assert "navigator.modelContext" not in draft["imperative_js"]


# --------------------------------------------------------------------------- training preference


def _preference(robots: str) -> dict:
    return ac.training_preference(ac.parse_robots(robots))


def test_a_star_group_never_states_the_training_preference():
    pref = _preference("User-agent: *\nDisallow: /\n")
    assert pref["stated"] is False and pref["root_allowed"] is None
    check, _ = ac._training_preference_check(ac.parse_robots("User-agent: *\nDisallow: /\n"))
    assert check["status"] == "info" and "ask the site owner" in check["fix"]


@pytest.mark.parametrize("rule,allowed", [("Disallow: /", False), ("Allow: /", True)])
def test_a_named_group_states_the_training_preference(rule, allowed):
    pref = _preference(f"User-Agent: __USAGE_AI-Training\n{rule}\n")
    assert pref["stated"] is True and pref["root_allowed"] is allowed


def test_a_rule_that_names_the_bot_wins_over_the_shared_preference():
    robots = ("User-agent: __usage_ai-training\nDisallow: /\n\n"
              "User-agent: ClaudeBot\nAllow: /\n\nUser-agent: GPTBot\nDisallow: /\n")
    check, pref = ac._training_preference_check(ac.parse_robots(robots))
    assert pref["own_rule_differs"] == ["ClaudeBot"]
    assert check["status"] == "info" and "ClaudeBot" in check["fix"]


def test_the_preference_does_not_change_what_a_crawler_may_fetch():
    parsed = ac.parse_robots("User-agent: __usage_ai-training\nDisallow: /\n")
    selected = ac.select_group(parsed, "GPTBot")
    assert selected["matched"] == "none" and ac.is_allowed(selected["rules"], "/")


def test_audit_reports_the_training_preference():
    rec = {"url": "", "status": 200, "headers": {}, "final_url": None, "error": None,
           "text": "User-agent: __usage_ai-training\nDisallow: /\n"}
    with patch.object(ac, "fetch", return_value=rec):
        checks, data = ac.audit_robots("https://example.com")
    row = next(c for c in checks if c["id"] == "ai-training-preference")
    assert row["status"] == "pass" and data["training_preference"]["root_allowed"] is False


def test_robots_draft_adds_the_preference_only_on_request(tmp_path, capsys, monkeypatch):
    robots = tmp_path / "robots.txt"
    robots.write_text("User-agent: GPTBot\nDisallow: /\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["agentic_fix.py", "robots", "--file", str(robots)])
    af.main()
    assert "__usage_ai-training" not in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["agentic_fix.py", "robots", "--file", str(robots),
                                      "--training-preference", "disallow"])
    af.main()
    out = capsys.readouterr().out
    assert out.endswith("\nUser-agent: __usage_ai-training\nDisallow: /\n")
    assert out.startswith("User-agent: GPTBot\n")


@pytest.mark.parametrize("robots", [
    "User-agent: *\nDisallow: /a\n",
    "User-agent: *\nDisallow: /a\n\nUser-agent: GPTBot",  # no rule: an appended group would join it
    "User-agent: *\nDisallow: /a\n\nUser-agent: GPTBot\nContent-Signal: search=yes\n",
    "Sitemap: https://e.test/s.xml\n",
    "",
])
def test_adding_the_preference_changes_no_crawler_rule(robots):
    result = af.add_training_preference(robots, "disallow")
    before, after = ac.parse_robots(robots), ac.parse_robots(result["robots_txt"])
    assert result["added"] and ac.training_preference(after)["root_allowed"] is False
    for token, *_ in ac.AI_AGENTS:
        assert ac.select_group(before, token) == ac.select_group(after, token), token
    assert before["sitemap"] == after["sitemap"]


def test_an_existing_preference_is_left_alone():
    robots = "User-agent: __usage_ai-training\nAllow: /\n"
    assert af.add_training_preference(robots, "disallow") == {"robots_txt": robots, "added": False}
    signalled = af.add_content_signal(robots + "\nUser-agent: *\nAllow: /\n", "search=yes")
    assert signalled["groups_changed"] == [["*"]]


# --------------------------------------------------------------------------- ARD


ENTRY = {"identifier": "urn:air:example.com:docs", "displayName": "Docs",
         "type": "application/mcp-server-card+json", "url": "https://example.com/card",
         "representativeQueries": ["a", "b"]}


def _validate(*entries, **root) -> dict:
    return ac.validate_ai_catalog(json.dumps({"specVersion": "1.0", "entries": entries, **root}))


def _with(**changes) -> dict:
    return {**copy.deepcopy(ENTRY), **changes}


def _without(key: str, **changes) -> dict:
    return {k: v for k, v in _with(**changes).items() if k != key}


def test_an_entry_13_9_1_accepts_with_a_warning_is_not_an_error():
    result = _validate(_without("displayName", identifier="https://example.com/docs"))
    assert result["errors"] == []
    assert any("does not follow" in w for w in result["warnings"])
    assert any("displayName" in i for i in result["infos"])
    # A type whose artifact carries no name of its own warns instead.
    result = _validate(_without("displayName", type="application/ai-registry"))
    assert result["errors"] == [] and any("displayName" in w for w in result["warnings"])


def test_spec_version_is_recommended_and_must_be_a_string():
    assert _validate(ENTRY)["warnings"] == []
    missing = ac.validate_ai_catalog(json.dumps({"entries": [ENTRY]}))
    assert missing["errors"] == [] and "specVersion" in missing["warnings"][0]
    assert _validate(ENTRY, specVersion=1)["errors"]


def test_trust_manifests_plural_replaces_the_singular():
    old = _validate(_with(trustManifest={}))
    assert old["errors"] == [] and any("singular" in w for w in old["warnings"])
    good = {"contributor": "https://example.com", "signature": {"signer": "https://example.com"}}
    assert _validate(_with(trustManifests=[good]))["errors"] == []
    for bad in ({}, [{}], ["x"], [{**good, "signature": {"signer": "https://other.test"}}]):
        assert len(_validate(_with(trustManifests=bad))["errors"]) == 1, bad


@pytest.mark.parametrize("versions,errors,warnings", [
    ([{"version": "1.0.0"}, {"version": "1.1.0"}], 0, 0),
    ([{"version": "1.0.0"}, {}], 1, 0),
    ([{"version": "1.0.0"}, {"version": "1.0.0"}], 1, 0),
    ([{"version": 1}], 1, 0),
    ([{"version": "1.0.0+a"}, {"version": "1.0.0+b"}], 0, 1),
    ([{"version": "beta"}, {"version": "gamma"}], 0, 1),
    ([{"version": "1.0.0"}, {"version": "gamma"}], 0, 2),
    ([{"version": "beta", "updatedAt": "2026-12-01T00:00:00Z"},
      {"version": "gamma", "updatedAt": "2026-12-01T00:00:00.5Z"}], 0, 0),
    # The same instant in two zones cannot order two versions.
    ([{"version": "beta", "updatedAt": "2026-12-01T00:00:00Z"},
      {"version": "gamma", "updatedAt": "2026-12-01T02:00:00+02:00"}], 0, 1),
    ([{"version": "beta", "updatedAt": "2026-02-30T00:00:00Z"},
      {"version": "gamma", "updatedAt": "2026-12-01T00:00:00Z"}], 0, 1),
])
def test_version_ordering(versions, errors, warnings):
    result = _validate(*[_with(**v) for v in versions])
    assert (len(result["errors"]), len(result["warnings"])) == (errors, warnings), result


def _audit(by_path: dict, agentmap=(), links=None):
    seen = []

    def fake(url, headers=None):
        path = url.split("example.com", 1)[1]
        seen.append(path)
        status, text = by_path.get(path, (404, ""))
        return {"url": url, "status": status, "text": text, "headers": {}, "final_url": url,
                "error": None}

    with patch.object(ac, "fetch", side_effect=fake):
        checks, data = ac.audit_ard("https://example.com", list(agentmap),
                                    {"soup_links": links or {}})
    return checks[0], data, seen


MANIFEST = json.dumps({"specVersion": "1.0", "entries": [ENTRY]})
AI_CATALOG, ARD_JSON = "/.well-known/ai-catalog.json", "/.well-known/ard.json"


def test_discovery_order_matches_13_9_1():
    links = {"ard_links": ["/a"], "ard_header_links": ["/b"], "ai_catalog_html": ["/c"],
             "ai_catalog_header_links": ["/d"]}
    _, _, seen = _audit({}, ["/map"], links)
    assert seen == ["/map", "/d", "/b", "/c", "/a", AI_CATALOG, ARD_JSON]


def test_two_different_manifests_warn_and_equal_ones_pass():
    other = json.dumps({"specVersion": "1.0", "entries": []})
    check, data, _ = _audit({AI_CATALOG: (200, MANIFEST), ARD_JSON: (200, other)})
    assert check["status"] == "warn" and "same manifest at both paths" in check["fix"]
    assert data["conflicting_well_known_url"].endswith(ARD_JSON)
    check, data, _ = _audit({AI_CATALOG: (200, MANIFEST), ARD_JSON: (200, MANIFEST)})
    assert check["status"] == "pass" and data["conflicting_well_known_url"] is None


def test_a_json_manifest_beats_a_catch_all_page_at_the_other_path():
    check, data, _ = _audit({AI_CATALOG: (200, "<html>app</html>"), ARD_JSON: (200, MANIFEST)})
    assert check["status"] == "pass" and data["discovery_source"] == "wellKnown"


def test_a_server_error_at_one_well_known_path_is_a_failure():
    assert _audit({ARD_JSON: (503, "")})[0]["status"] == "fail"


# --------------------------------------------------------------------------- catalog draft


@pytest.mark.parametrize("value,host", [("Example.com", "example.com"),
                                        ("docs.example.co.uk.", "docs.example.co.uk"),
                                        ("bücher.example", "xn--bcher-kva.example")])
def test_publisher_keeps_its_dots(value, host):
    assert af.publisher_domain(value) == host


@pytest.mark.parametrize("value", ["", "example", "https://example.com", "exa mple.com",
                                   "-a.com", "example.com/x", "a" * 64 + ".com"])
def test_publisher_must_be_a_host_name(value):
    with pytest.raises(ValueError, match="host name"):
        af.publisher_domain(value)
