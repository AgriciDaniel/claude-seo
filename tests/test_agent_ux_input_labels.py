"""Use real input elements and supported label associations in the UX audit."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import agent_ux_check  # noqa: E402


@pytest.mark.parametrize("html", [
    '<input id="q" aria-label="Search">',
    '<span id="name">Name</span><input id="q" aria-labelledby="name">',
    '<label>Name <input id="q"></label>',
    '<label for=q>Name</label><input id=q>',
    '<input id="q" title="Search">',
    '<input id="q" type="submit" value="Send">',
    '<input id="q" type="image" alt="Search">',
    '<input id="token" type="hidden">',
    '<!-- <input id="q"> -->',
])
def test_named_or_noninteractive_input_is_not_penalized(html):
    assert agent_ux_check.analyze_html(html)["inputs_without_label"] == 0


@pytest.mark.parametrize("html", [
    '<input>',
    '<input aria-label=" ">',
    '<input aria-labelledby="missing">',
    '<label for="q"> </label><input id="q">',
    '<label for="other">Name <input></label>',
])
def test_unnamed_input_is_detected_even_without_id(html):
    assert agent_ux_check.analyze_html(html)["inputs_without_label"] == 1


def test_score_deducts_for_an_unnamed_input_without_an_id():
    findings = agent_ux_check.analyze_html('<main><input></main>')
    tree = agent_ux_check.analyze_accessibility_tree(None)
    assert agent_ux_check.score(findings, tree)["score"] == 96


def test_inert_markup_cannot_add_controls_or_landmarks():
    markup = '<nav><button></button><a href="/"></a><input><div onclick="x()"></div></nav>'
    html = f'<!-- {markup} --><template>{markup}</template><script>{markup}</script>'
    assert agent_ux_check.analyze_html(html) == agent_ux_check.analyze_html("")


def test_visible_click_handlers_use_exact_attributes():
    findings = agent_ux_check.analyze_html("""
        <main><span ONCLICK=buy()>Buy</span><div onclick="go()">Go</div>
        <div data-onclick="test()"></div><div data-onclick="test2()"></div><span onclick=" "></span>
        <button>Continue</button><a href="/">Home</a></main>
    """)
    assert findings["semantic_landmarks"] == 1
    assert findings["real_buttons"] == findings["real_anchors"] == 1
    assert findings["div_onclick_widgets"] == 2
    assert agent_ux_check.score(findings, {"tree_present": False})["score"] == 90


def test_a_clickable_div_that_works_like_a_button_costs_nothing():
    findings = agent_ux_check.analyze_html("""
        <main><div onclick="play()" onkeydown="play()" role="button" tabindex="0" aria-label="Play">x</div>
        <div onclick="play()" role="button">no keyboard</div>
        <div onclick="play()" onkeydown="play()" role="button" tabindex="-1">not reachable</div>
        <div onclick="play()" onkeydown="play()" tabindex="0">no role</div></main>
    """)
    assert findings["div_onclick_widgets"] == 3
