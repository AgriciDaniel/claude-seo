"""Template headings cannot change the main content's heading sequence."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
pytest.importorskip("bs4")
import page_checks  # noqa: E402


def check(body):
    return page_checks.run_checks(body, "https://example.com/")


@pytest.mark.parametrize("container", ['main', 'article', 'div role="main"', 'body'])
@pytest.mark.parametrize("region", ["nav", "aside", "footer"])
def test_template_heading_cannot_bridge_a_main_content_skip(container, region):
    close = container.split()[0]
    out = check(f'<{container}><h1>Title</h1><{region}><h2>Widget</h2></{region}>'
                f'<h3>Main subsection</h3></{close}>')

    assert out["facts"]["heading_level_skips"] == 1
    assert out["facts"]["template_heading_level_skips"] == 0
    finding = next(item for item in out["findings"] if item["id"] == "heading-level-skip")
    assert finding["count"] == 1


@pytest.mark.parametrize("region", ["nav", "aside", "footer"])
def test_template_heading_cannot_reset_a_valid_content_sequence(region):
    out = check(f'<main><h1>Title</h1><h2>Section</h2><{region}><h1>Widget</h1></{region}>'
                '<h3>Subsection</h3></main>')

    assert out["facts"]["heading_level_skips"] == 0
    assert not any(item["id"] == "heading-level-skip" for item in out["findings"])
    # Region separation affects the order check, not the existing H1 inventory.
    assert out["facts"]["h1_count"] == 2


def test_template_sequence_is_measured_independently_of_main_headings():
    out = check('<main><h1>Title</h1><nav><h2>Menu</h2></nav><h2>Section</h2><h3>Subsection</h3>'
                '<aside><h4>Widget</h4></aside><h4>Detail</h4></main>')

    assert out["facts"]["heading_level_skips"] == 0
    assert out["facts"]["template_heading_level_skips"] == 1


@pytest.mark.parametrize("container", ['main', 'article', 'div role="main"'])
def test_content_header_still_starts_the_main_heading_sequence(container):
    close = container.split()[0]
    out = check(f'<{container}><header><h1>Article title</h1></header><h3>Skipped section</h3></{close}>')

    assert out["facts"]["heading_level_skips"] == 1
    assert out["facts"]["template_heading_level_skips"] == 0


def test_heading_inside_a_content_header_is_not_a_template_skip():
    out = check('<main><h1>Title</h1><header><h3>Section introduction</h3></header><h4>Detail</h4></main>')

    assert out["facts"]["heading_level_skips"] == 1
    assert out["facts"]["template_heading_level_skips"] == 0


def test_header_inside_a_sidebar_stays_in_the_template_sequence():
    out = check('<main><h1>Title</h1><aside><header><h2>Widget</h2></header><h4>Detail</h4></aside>'
                '<h3>Main subsection</h3></main>')

    assert out["facts"]["heading_level_skips"] == 1
    assert out["facts"]["template_heading_level_skips"] == 1


def test_header_title_skip_is_reported_in_a_document_without_an_explicit_main():
    # With no <main>, <article> or role=main the header cannot be told apart
    # from the content, and it often holds the page title, so H1 -> H3 is kept.
    out = check('<header><h1>Page title</h1></header><h3>Section</h3>')

    assert out["facts"]["heading_level_skips"] == 1
    assert out["facts"]["template_heading_level_skips"] == 0
    finding = next(item for item in out["findings"] if item["id"] == "heading-level-skip")
    assert finding["count"] == 1


def test_header_headings_stay_in_the_content_sequence_without_an_explicit_main():
    out = check('<h1>Title</h1><h2>Section</h2><header><h1>Site title</h1></header><h3>Subsection</h3>')

    assert out["facts"]["heading_level_skips"] == 1
    assert out["facts"]["template_heading_level_skips"] == 0


def test_nav_in_a_header_stays_template_without_an_explicit_main():
    out = check('<header><h1>Page title</h1><nav><h4>Menu</h4></nav></header><h2>Section</h2>')

    assert out["facts"]["heading_level_skips"] == 0


def test_headings_outside_an_explicit_main_remain_template_headings():
    out = check('<header><h2>Site</h2><h4>Widget</h4></header><main><h1>Title</h1><h2>Section</h2></main>'
                '<footer><h3>Footer</h3></footer>')

    assert out["facts"]["heading_level_skips"] == 0
    assert out["facts"]["template_heading_level_skips"] == 1


def test_hidden_and_empty_headings_do_not_reset_either_sequence():
    out = check('<main><h1>Title</h1><h2 aria-hidden="true">Ignored</h2><h2></h2>'
                '<nav><h2>Menu</h2><h3 aria-hidden="true">Ignored</h3><h4>Menu detail</h4></nav>'
                '<h3>Main subsection</h3></main>')

    assert out["facts"]["heading_level_skips"] == 1
    assert out["facts"]["template_heading_level_skips"] == 1


@pytest.mark.parametrize("region", ["nav", "aside", "footer"])
@pytest.mark.parametrize(
    "template",
    ["<main>{lead}<h3>First content</h3></main>", "{lead}<div><h3>First content</h3></div>"],
)
def test_content_starting_two_levels_below_a_template_only_h1_is_still_a_skip(region, template):
    """Review fix-up: the page's only H1 sits in a nav (a logo heading) and the
    content starts at H3. main reports this skip, so isolating the regions must
    not hide it."""
    lead = f"<{region}><h1>Brand</h1></{region}>"
    out = check(template.format(lead=lead))

    assert out["facts"]["heading_level_skips"] == 1
    finding = next(item for item in out["findings"] if item["id"] == "heading-level-skip")
    assert finding["count"] == 1


def test_lead_in_comparison_uses_the_last_template_heading_and_only_the_first_content_heading():
    # Nav H1 then H2 leads into content H3: no skip, as on main.
    out = check("<main><nav><h1>Brand</h1><h2>Menu</h2></nav><h3>First content</h3><h4>Detail</h4></main>")
    assert out["facts"]["heading_level_skips"] == 0
    # After the first content heading, later template headings still do not bridge or reset.
    out = check("<main><nav><h1>Brand</h1></nav><h2>Intro</h2><aside><h3>Note</h3></aside><h4>Deep</h4></main>")
    assert out["facts"]["heading_level_skips"] == 1


def test_site_header_outside_main_does_not_lead_into_the_content_sequence():
    # Unchanged from main: a header outside <main> is template and is not compared.
    out = check("<header><h1>Brand</h1></header><main><h3>First content</h3></main>")
    assert out["facts"]["heading_level_skips"] == 0
