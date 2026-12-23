"""Tests for content_humanize.py: phrase swaps + invisible-character strip."""

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from content_humanize import humanize, strip_invisible  # noqa: E402


def test_zero_width_space_removed_inside_word():
    cleaned, removed = strip_invisible("wat​er​mark")
    assert cleaned == "watermark"
    assert removed == {"zero-width-space": 2}


def test_exotic_spaces_normalised():
    cleaned, removed = strip_invisible("10 GW and more")
    assert cleaned == "10 GW and more"
    assert removed["space"] == 2


def test_line_separator_becomes_newline():
    cleaned, _ = strip_invisible("a b")
    assert cleaned == "a\nb"


def test_emoji_sequences_preserved():
    family = "\U0001f468‍\U0001f469‍\U0001f467"
    warning = "⚠️"
    keycap = "1️⃣"
    text = f"{family} {warning} {keycap}"
    cleaned, removed = strip_invisible(text)
    assert cleaned == text
    assert removed == {}


def test_stray_variation_selector_stripped():
    # VS-16 sandwiched between plain ASCII is a fingerprint, not an emoji.
    cleaned, removed = strip_invisible("pla️in")
    assert cleaned == "plain"
    assert removed == {"variation-selector-16": 1}


def test_unicode_tag_characters_stripped():
    # Tag characters (U+E0000 block) are used to smuggle hidden text.
    hidden = "".join(chr(0xE0000 + ord(c)) for c in "hi")
    cleaned, removed = strip_invisible(f"visible{hidden}")
    assert cleaned == "visible"
    assert removed == {"unicode-tag-character": 2}


def test_directional_override_stripped():
    cleaned, removed = strip_invisible("safe‮vil")
    assert cleaned == "safevil"
    assert removed == {"rlo-override": 1}


def test_humanize_strips_invisible_before_phrase_matching():
    # A zero-width space inside "delve" must not defeat the \b pattern.
    result = humanize("Let's del​ve into roofing.")
    assert "delve" not in result["cleaned"]
    assert result["invisible_count"] == 1
    assert any(c["label"] == "delve-into" for c in result["changes"])


def test_humanize_reports_zero_on_clean_text():
    result = humanize("Plain honest prose about roof repair.")
    assert result["cleaned"] == "Plain honest prose about roof repair."
    assert result["invisible_count"] == 0
    assert result["change_count"] == 0


def test_zwnj_preserved_in_persian_orthography():
    # ZWNJ between letters is orthographic in Persian (a "pseudo-space" that
    # blocks glyph joining), not a hidden-text fingerprint. Deleting it
    # changes the word's correct letter-joining shape.
    for word in ("می‌رود", "کتاب‌ها"):
        cleaned, removed = strip_invisible(word)
        assert cleaned == word
        assert removed == {}


def test_zwj_preserved_in_devanagari_conjunct():
    # ZWJ between letters requests an explicit half-form/conjunct in
    # Devanagari; it is orthographic, not a watermark.
    word = "कार्य‍कर्ता"
    cleaned, removed = strip_invisible(word)
    assert cleaned == word
    assert removed == {}


def test_stray_zwj_between_digits_still_stripped():
    # A ZWJ with no letter or emoji neighbour is still a fingerprint.
    cleaned, removed = strip_invisible("12‍34")
    assert cleaned == "1234"
    assert removed == {"zero-width-joiner": 1}


def test_markdown_indentation_survives():
    # Drafts are Markdown: leading spaces are structure (indented code,
    # nested list items), not stray spacing from a deleted phrase.
    text = (
        "Install it:\n"
        "\n"
        "    pip install foo\n"
        "    foo --check\n"
        "\n"
        "- First item\n"
        "    - Nested item\n"
        "        - Deeper item\n"
    )
    result = humanize(text)
    assert result["cleaned"] == text
    assert result["change_count"] == 0


def test_markdown_hard_line_break_survives():
    # Two trailing spaces are a Markdown hard line break.
    text = "Call us today  \nWe answer within the hour."
    assert humanize(text)["cleaned"] == text


def test_indentation_survives_a_phrase_swap_on_the_same_line():
    result = humanize("- Roofing\n    - Delve into the gutters first.\n")
    assert result["cleaned"] == "- Roofing\n    - Explore the gutters first.\n"


def test_spacing_inside_a_line_is_still_tidied():
    assert humanize("Roofs  and gutters , all year.")["cleaned"] == "Roofs and gutters, all year."


# Sentences the 3.0.0 table broke (audit of 2026-12-22), and the class behind
# them: a swap that needs another article, verb form, word order or capital.
@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        ("This tool is a game-changer for teams.", "This tool is a big step forward for teams."),
        ("Unlock the potential of your data.", "Make better use of your data."),
        ("First and foremost, we test.", "First, we test."),
        ("Last but not least, call us.", "Finally, call us."),
        ("Prix : 10", "Prix : 10"),
        ("Est-ce vrai ? Oui !", "Est-ce vrai ? Oui !"),
        # Article.
        ("It is an ever-evolving field.", "It is a changing field."),
        ("An ever-changing market.", "A changing market."),
        ("There is a world of possibilities.", "There is a range of options."),
        # A removed opener hands its capital to the next word.
        ("In essence, we ship features.", "We ship features."),
        ("It works. Moreover, it lasts.", "It works. It lasts."),
        ("- In summary, **we win**", "- **We win**"),
        ("In conclusion, iPhone sales rose.", "iPhone sales rose."),
        ("Ultimately, example.com grew.", "example.com grew."),
        ("It's worth noting that prices vary.", "Prices vary."),
        ("However, it's worth noting that prices vary.", "However, prices vary."),
        # Verb form.
        ("Let's dive into the details.", "Let's look at the details."),
        ("Let's take a closer look at pricing.", "Let's look at pricing."),
        ("In today's digital age, brands compete.", "Today, brands compete."),
        ("When it comes to SEO, speed helps.", "For SEO, speed helps."),
        ("We use cutting-edge tools.", "We use modern tools."),
    ],
)
def test_a_swap_leaves_a_correct_sentence(draft, expected):
    assert humanize(draft)["cleaned"] == expected


@pytest.mark.parametrize(
    "draft",
    [
        "Let's dive in.",
        "Let's take a closer look.",
        "This is first and foremost a test.",
        "This is, in essence, a test.",
        "She was last but not least on the list.",
        "Transform your data into charts.",
        "Elevate your leg above your heart.",
        "The hotel is at the heart of Paris.",
        "The shop closes at the end of the day.",
        "He laid the cornerstone of the church.",
        "The museum shows a tapestry of the hunt.",
        "They embark on a journey of discovery.",
        "Labs work at the cutting-edge of science.",
        "This beats the state-of-the-art in translation.",
        "It will revolutionize the way in which we work.",
        "Unlock the potential for growth.",
        "Brands win in today's digital landscape of apps.",
        "While we agree, be careful when it comes to money.",
        "In conclusion,\n\nWe win.",
        "Ultimately, <b>we</b> win.",
    ],
)
def test_a_phrase_without_a_safe_swap_is_left_alone(draft):
    result = humanize(draft)
    assert result["cleaned"] == draft
    assert result["change_count"] == 0


@pytest.mark.parametrize(
    "draft",
    [
        "See [the guide](https://example.com/cutting-edge tools/x).",
        "https://example.com/ever-evolving/game-changer.",
        "Run `delve into  x` now.",
        "```\ndelve into  x ,\n```\nDone.",
        "<a title=\"delve into\">x</a>",
        "slug: ever-evolving-seo",
        "Use .NET here.",
        "| a  | b |",
        "    foo  --check",
    ],
)
def test_code_links_and_layout_are_not_changed(draft):
    assert humanize(draft)["cleaned"] == draft


def test_a_wrapped_phrase_matches_but_a_paragraph_break_does_not():
    assert humanize("We delve\ninto it.")["cleaned"] == "We explore it."
    assert humanize("We delve\n\ninto it.")["cleaned"] == "We delve\n\ninto it."


@pytest.mark.parametrize("draft", [
    "When it comes to a stop, the car locks.",
    "When it comes to a complete stop, open the door.",
    "When it comes to the boil, add salt.",
    "When it comes to an end, we archive it.",
    "When it comes to rest, measure the distance.",
    "When it comes to rest on the floor, measure the distance.",
    "When it comes to a stop at the light, the engine turns off.",
    "When it comes to life in spring, water it.",
    "When it comes to light that the data leaked, tell users.",
    "When it comes to rest against the wall, stop the motor.",
    "When it comes to life with colour, people stay longer.",
    "When it comes to pass that nobody answers, call again.",
])
def test_something_that_really_comes_to_a_stop_is_left_alone(draft):
    result = humanize(draft)
    assert result["cleaned"] == draft and result["change_count"] == 0


@pytest.mark.parametrize("draft,expected", [
    ("When it comes to life insurance, compare offers.", "For life insurance, compare offers."),
    ("When it comes to end users, ask them.", "For end users, ask them."),
    ("When it comes to light bulbs, buy LED.", "For light bulbs, buy LED."),
])
def test_an_introduction_that_only_starts_with_such_a_word_is_changed(draft, expected):
    assert humanize(draft)["cleaned"] == expected


@pytest.mark.parametrize("draft,expected", [
    ("It\u2019s worth noting that prices vary.", "Prices vary."),
    ("It\u2019s important to note that prices vary.", "Prices vary."),
    ("However, it\u2019s worth noting that prices vary.", "However, prices vary."),
    ("However, it\u2019s important to note that prices vary.", "However, prices vary."),
    ("Let\u2019s dive into pricing.", "Let\u2019s look at pricing."),
    ("Let\u2019s take a closer look at pricing.", "Let\u2019s look at pricing."),
    ("In today\u2019s digital world, speed helps.", "Today, speed helps."),
])
def test_curly_apostrophes_match_like_straight_ones(draft, expected):
    assert humanize(draft)["cleaned"] == expected
    assert humanize(draft.replace("\u2019", "'"))["cleaned"] == expected.replace("\u2019", "'")


def test_a_long_draft_stays_fast():
    start = time.monotonic()
    humanize("In essence, a `b` delve into c  d. " * 20_000)
    assert time.monotonic() - start < 10
