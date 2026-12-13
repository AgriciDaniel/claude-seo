"""Unload signals must come from executable markup, not examples or data."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from preload_check import analyse  # noqa: E402


@pytest.mark.parametrize("event", ["unload", "beforeunload"])
@pytest.mark.parametrize(
    "wrapper",
    [
        "<pre><code>{code}</code></pre>",
        "<!-- {code} -->",
        '<div data-example="{code}">Documentation</div>',
        '<script type="application/json">{code}</script>',
        '<script type="application/ld+json">{code}</script>',
        '<script src="/app.js">{code}</script>',
        "<template><script>{code}</script></template>",
        "<noscript><script>{code}</script></noscript>",
        "<textarea><script>{code}</script></textarea>",
    ],
)
def test_examples_and_inert_content_do_not_report_listeners(event, wrapper):
    code = f"window.addEventListener('{event}', cleanup);"
    result = analyse(wrapper.format(code=code))

    assert result["bfcache_signals"][f"{event}_listener"] is False
    assert result["score"] == analyse("")["score"]
    assert not any("listener" in advice for advice in result["recommendations"])


@pytest.mark.parametrize("event", ["unload", "beforeunload"])
@pytest.mark.parametrize("attrs", ["", 'type="module"', 'type="TEXT/JAVASCRIPT"', 'language="javascript"'])
def test_inline_executable_scripts_keep_their_listener_signals(event, attrs):
    result = analyse(f'<script {attrs}>window.addEventListener("{event}", cleanup);</script>')

    assert result["bfcache_signals"][f"{event}_listener"] is True
    expected = analyse("")["score"] - (25 if event == "unload" else 0)
    assert result["score"] == expected


@pytest.mark.parametrize("event", ["unload", "beforeunload"])
@pytest.mark.parametrize("tag", ["body", "frameset"])
def test_window_event_handler_attributes_are_detected(event, tag):
    result = analyse(f'<{tag} on{event}="cleanup()"></{tag}>')

    assert result["bfcache_signals"][f"{event}_listener"] is True


@pytest.mark.parametrize("argument", ['"unloading"', '"unload-custom"', "unloadCallback", '"UNLOAD"'])
def test_other_event_names_and_variable_names_are_not_unload(argument):
    result = analyse(f"<script>window.addEventListener({argument}, cleanup);</script>")

    assert result["bfcache_signals"]["unload_listener"] is False
    assert result["score"] == analyse("")["score"]


def test_single_quoted_jquery_listener_is_still_detected():
    result = analyse("<script>$(window).on('unload', cleanup);</script>")

    assert result["bfcache_signals"]["unload_listener"] is True


def test_template_handler_attributes_are_inert():
    result = analyse('<template><body onunload="cleanup()"></body></template>')

    assert result["bfcache_signals"]["unload_listener"] is False


def test_registration_inside_an_event_handler_is_still_detected():
    result = analyse('''<button onclick="window.addEventListener('unload', cleanup)">Save</button>''')

    assert result["bfcache_signals"]["unload_listener"] is True


@pytest.mark.parametrize(
    ("code", "event"),
    [
        ("window.onunload = cleanup;", "unload"),
        ("window.onbeforeunload = function () { return 'Leave?'; };", "beforeunload"),
        ("self.onunload=cleanup", "unload"),
        ("document.body.onunload = cleanup;", "unload"),
        ("globalThis.onbeforeunload = () => true;", "beforeunload"),
        ("window\n  .onunload\n  = cleanup;", "unload"),
        ("window['onunload'] = cleanup;", "unload"),
        ("window[`onbeforeunload`] = cleanup;", "beforeunload"),
        ("window.onunload ||= cleanup;", "unload"),
        ("onunload = cleanup;", "unload"),
        ("init(); onbeforeunload = cleanup;", "beforeunload"),
        ("var pattern = /'/g; window.onunload = cleanup;", "unload"),
        ('var half = width / 2; var path = "a/b"; window.onunload = cleanup;', "unload"),
        ("window.onunload = nullHandler;", "unload"),
    ],
)
def test_handler_property_assignments_are_detected(code, event):
    other = "beforeunload" if event == "unload" else "unload"
    result = analyse(f"<script>{code}</script>")

    assert result["bfcache_signals"][f"{event}_listener"] is True
    assert result["bfcache_signals"][f"{other}_listener"] is False
    expected = analyse("")["score"] - (25 if event == "unload" else 0)
    assert result["score"] == expected


@pytest.mark.parametrize("event", ["unload", "beforeunload"])
def test_template_literal_event_names_are_detected(event):
    result = analyse(f"<script>window.addEventListener(`{event}`, cleanup);</script>")

    assert result["bfcache_signals"][f"{event}_listener"] is True


@pytest.mark.parametrize(
    "code",
    [
        "window.onpagehide = cleanup;",
        "window.onpageshow = restore;",
        "onunloadCount = 1;",
        "x.onunloaded = true;",
        "x.myonunload = cleanup;",
        "window.onunloadHandler = cleanup;",
        "window.onBeforeUnload = cleanup;",
        "if (window.onunload == null) { init(); }",
        "if (window.onbeforeunload === cleanup) { init(); }",
        "if (window.onunload != null) { init(); }",
        "var saved = window.onunload;",
        "let onunload = 1;",
        "var note = 'window.onunload = cleanup';",
        "var tip = `set window.onbeforeunload = ${handler}`;",
        "// window.onunload = cleanup;",
        "/* window.onbeforeunload = cleanup; */",
        "window.onunload = null;",
        "window.onbeforeunload = undefined;",
        "window.onunload = void 0;",
        "window.onbeforeunload = window.onunload = null;",
        "window.addEventListener(`unloading`, cleanup);",
    ],
)
def test_lookalikes_comparisons_and_cleared_handlers_are_not_signals(code):
    result = analyse(f"<script>{code}</script>")

    assert result["bfcache_signals"]["unload_listener"] is False
    assert result["bfcache_signals"]["beforeunload_listener"] is False
    assert result["score"] == analyse("")["score"]


@pytest.mark.parametrize("event", ["unload", "beforeunload"])
@pytest.mark.parametrize(
    "wrapper",
    [
        "<p>{code}</p>",
        "<pre><code>{code}</code></pre>",
        "<!-- {code} -->",
        '<script type="application/json">{code}</script>',
        '<script type="text/plain">{code}</script>',
        '<script src="/app.js">{code}</script>',
        "<template><script>{code}</script></template>",
        "<noscript><script>{code}</script></noscript>",
        "<textarea><script>{code}</script></textarea>",
        "<title>{code}</title>",
    ],
)
def test_handler_assignments_outside_executable_scripts_are_ignored(event, wrapper):
    result = analyse(wrapper.format(code=f"window.on{event} = cleanup;"))

    assert result["bfcache_signals"][f"{event}_listener"] is False
    assert result["score"] == analyse("")["score"]


@pytest.mark.parametrize("event", ["unload", "beforeunload"])
def test_handler_assignment_inside_an_event_attribute_is_detected(event):
    result = analyse(f'<button onclick="window.on{event} = cleanup">Edit</button>')

    assert result["bfcache_signals"][f"{event}_listener"] is True


@pytest.mark.parametrize("attrs", ['type="module"', 'language="javascript"'])
def test_handler_assignment_in_module_and_language_scripts_is_detected(attrs):
    result = analyse(f"<script {attrs}>window.onunload = cleanup;</script>")

    assert result["bfcache_signals"]["unload_listener"] is True
