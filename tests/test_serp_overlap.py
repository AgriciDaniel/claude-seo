"""Saved SERPs produce deterministic overlap evidence without network requests."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from serp_overlap import MAX_KEYWORDS, MIN_RESULTS, analyse, normalise_url  # noqa: E402


def _serp(keyword, prefix):
    return {"keyword": keyword, "urls": [f"https://example.com/{prefix}/{rank}" for rank in range(10)]}


@pytest.mark.parametrize("shared, relationship", [
    (0, "separate"), (1, "separate"), (2, "interlink"), (3, "interlink"),
    (4, "same_cluster"), (5, "same_cluster"), (6, "same_cluster"),
    (7, "same_post"), (8, "same_post"), (9, "same_post"), (10, "same_post"),
])
def test_exact_overlap_thresholds_and_symmetric_matrix(shared, relationship):
    left, right = _serp("Left keyword", "left"), _serp("Right keyword", "right")
    right["urls"][:shared] = left["urls"][:shared]

    result = analyse({"serps": [left, right]})

    assert result["serp_matrix"] == {
        "keywords": ["Left keyword", "Right keyword"],
        "scores": [[10, shared], [shared, 10]],
    }
    pair = result["pairs"][0]
    assert pair["relationship"] == relationship
    assert pair["score"] == pair["observed_shared_count"] == shared
    assert pair["shared_urls"] == left["urls"][:shared]
    assert pair["needs_review"] is (shared in {3, 4})
    assert result["complete"] is True


@pytest.mark.parametrize("url", [
    "HTTPS://EXAMPLE.COM:443/%7euser?utm_source=mail&id=7#heading",
    "https://example.com/~user?id=7&gclid=click",
    "https://example.com/~user?UTM_MEDIUM=email&id=7&fbclid=click",
])
def test_equivalent_spelling_and_attribution_do_not_hide_overlap(url):
    assert normalise_url(url) == "https://example.com/~user?id=7"


def test_unicode_host_and_path_match_the_encoded_url():
    assert normalise_url("https://bücher.example/café") == "https://xn--bcher-kva.example/caf%C3%A9"
    assert normalise_url("https://example.com/?q=café") == "https://example.com/?q=caf%C3%A9"


def test_ipv6_and_default_port_normalization():
    assert normalise_url("http://[2001:db8:0:0::1]:80/#x") == "http://[2001:db8::1]/"
    assert normalise_url("https://example.com:8443/") == "https://example.com:8443/"


@pytest.mark.parametrize("different", [
    "http://example.com/Product?id=1",
    "https://example.com/product?id=1",
    "https://example.com/Product/?id=1",
    "https://example.com/Product?id=2",
    "https://www.example.com/Product?id=1",
    "https://example.com/Product?id=1&id=2",
])
def test_distinct_resource_identities_are_not_merged(different):
    assert normalise_url(different) != normalise_url("https://example.com/Product?id=1")


@pytest.mark.parametrize("bad", [
    "relative/page", "mailto:hello@example.com", "https://[bad/page",
    "https://example.com:bad/", "https://user:password@example.com/",
    "https://example.com/a b", "https://example.com/%zz", "\x00https://example.com/", None,
])
def test_invalid_urls_are_coverage_gaps_without_backfilling(bad):
    left, right = _serp("Left", "left"), _serp("Right", "right")
    left["urls"][0] = bad
    # Rank 11 would match the other SERP; it must not fill the gap.
    left["urls"].append(right["urls"][0])

    result = analyse({"serps": [left, right]})

    assert result["serp_matrix"]["scores"] == [[10, 0], [0, 10]]
    assert result["coverage"][0]["unique_top_ten_urls"] == 9
    assert result["coverage"][0]["invalid_results"][0]["rank"] == 1
    assert result["coverage"][0]["complete"] is False
    assert result["coverage"][0]["usable"] is True
    assert result["pairs"][0]["observed_shared_count"] == 0
    assert result["pairs"][0]["compared_depth"] == 10
    assert result["pairs"][0]["depths"] == [9, 10]
    assert result["pairs"][0]["relationship"] == "separate"
    assert result["complete"] is False
    assert result["usable"] is True


def test_duplicate_urls_cannot_inflate_the_overlap_score():
    repeated = {"keyword": "Repeated", "urls": [f"https://example.com/?utm_source={i}" for i in range(10)]}
    full = _serp("Full", "full")
    full["urls"][0] = "https://example.com/"

    result = analyse({"serps": [repeated, full]})

    assert result["coverage"][0]["duplicate_results"] == 9
    assert result["coverage"][0]["unique_top_ten_urls"] == 1
    assert result["pairs"][0]["observed_shared_count"] == 1
    assert result["pairs"][0]["score"] is None


@pytest.mark.parametrize("count", [0, 1, MIN_RESULTS - 1])
def test_too_few_results_are_not_evidence_for_separate_pages(count):
    row = _serp("Incomplete", "same")
    row["urls"] = row["urls"][:count]

    result = analyse({"serps": [row, _serp("Complete", "same")]})

    assert result["coverage"][0]["usable"] is False
    assert result["serp_matrix"]["scores"][0] == [None, None]
    assert result["pairs"][0]["score"] is None
    assert result["pairs"][0]["relationship"] == "inconclusive"
    assert result["pairs"][0]["observed_shared_count"] == count
    assert result["pairs"][0]["needs_review"] is True


@pytest.mark.parametrize("count, relationship, review", [
    (MIN_RESULTS, "same_cluster", True),
    (7, "same_post", False),
    (9, "same_post", False),
])
def test_a_short_page_one_is_compared_on_the_urls_present(count, relationship, review):
    row = _serp("Short", "same")
    row["urls"] = row["urls"][:count]

    result = analyse({"serps": [row, _serp("Complete", "same")]})

    pair = result["pairs"][0]
    # Against a full page one the score is the raw shared count.
    assert pair["compared_depth"] == 10
    assert pair["depths"] == [count, 10]
    assert pair["observed_shared_count"] == count
    assert pair["score"] == count
    assert pair["scaled"] is False
    assert pair["relationship"] == relationship
    # Wholly inside the longer SERP, the 5-URL side would be same post at its
    # own depth, so the disagreement goes to review.
    assert pair["needs_review"] is review
    assert result["serp_matrix"]["scores"] == [[10, count], [count, 10]]
    assert result["coverage"][0]["complete"] is False
    assert result["coverage"][0]["usable"] is True


def test_two_keywords_with_the_same_nine_urls_are_the_same_post():
    """Phase 1 repro: this pair came out inconclusive with an exact-10 rule."""
    urls = [f"https://site{rank}.example/guide" for rank in range(9)]
    result = analyse({"serps": [
        {"keyword": "crm for startups", "urls": list(urls)},
        {"keyword": "startup crm", "urls": list(reversed(urls))},
    ]})

    pair = result["pairs"][0]
    assert pair["score"] == 10
    assert pair["observed_shared_count"] == 9
    assert pair["compared_depth"] == 9
    assert pair["relationship"] == "same_post"
    assert pair["needs_review"] is False
    assert result["serp_matrix"]["scores"] == [[10, 10], [10, 10]]


@pytest.mark.parametrize("depth, shared, score, relationship, review", [
    (9, 7, 7.8, "same_post", False),
    (9, 6, 6.7, "same_cluster", False),
    (9, 4, 4.4, "same_cluster", True),
    (9, 3, 3.3, "interlink", True),
    (9, 2, 2.2, "interlink", False),
    (9, 1, 1.1, "separate", False),
    (8, 4, 5, "same_cluster", False),
    (7, 3, 4.3, "same_cluster", True),
    # Scaled into a stronger band than the raw count (5 is same_cluster): review.
    (7, 5, 7.1, "same_post", True),
    (7, 6, 8.6, "same_post", True),
    (8, 6, 7.5, "same_post", True),
    # Below depth 7 one URL moves the score by 1.7 points or more: review.
    (6, 4, 6.7, "same_cluster", True),
    (6, 5, 8.3, "same_post", True),
    (5, 2, 4, "same_cluster", True),
    (5, 1, 2, "interlink", True),
])
def test_bands_scale_with_the_compared_depth(depth, shared, score, relationship, review):
    left = {"keyword": "Left", "urls": [f"https://example.com/l/{i}" for i in range(depth)]}
    right = {"keyword": "Right", "urls": [f"https://example.com/r/{i}" for i in range(depth)]}
    right["urls"][:shared] = left["urls"][:shared]

    pair = analyse({"serps": [left, right]})["pairs"][0]

    assert pair["score"] == score
    assert pair["observed_shared_count"] == shared
    assert pair["relationship"] == relationship
    assert pair["needs_review"] is review


def test_unequal_depths_compare_at_the_longer_serp():
    full = _serp("Full", "same")
    short = {"keyword": "Short", "urls": full["urls"][3:9]}

    pair = analyse({"serps": [full, short]})["pairs"][0]

    assert pair["compared_depth"] == 10
    assert pair["depths"] == [10, 6]
    assert pair["observed_shared_count"] == 6
    assert pair["score"] == 6
    assert pair["relationship"] == "same_cluster"
    assert pair["needs_review"] is True


@pytest.mark.parametrize("shared, score, relationship", [
    (4, 4, "same_cluster"),
    (3, 3, "interlink"),
])
def test_a_short_serp_cannot_inflate_a_pair_into_same_post(shared, score, relationship):
    """Review repro: 10 against 5 URLs with 4 shared scored 8, same_post."""
    full = _serp("Full", "full")
    short = {
        "keyword": "Short",
        "urls": full["urls"][:shared] + [f"https://other{i}.example/" for i in range(5 - shared)],
    }

    pair = analyse({"serps": [full, short]})["pairs"][0]

    assert pair["compared_depth"] == 10
    assert pair["observed_shared_count"] == shared
    assert pair["score"] == score
    assert pair["relationship"] == relationship
    # At the shorter depth it would read stronger, so it is flagged.
    assert pair["needs_review"] is True


def test_fetch_errors_remain_inconclusive_even_with_ten_saved_urls():
    row = _serp("Failed refresh", "same")
    row["error"] = "Provider request timed out"

    result = analyse({"serps": [row, _serp("Complete", "same")]})

    assert result["coverage"][0]["error"] == row["error"]
    assert result["pairs"][0]["observed_shared_count"] == 10
    assert result["pairs"][0]["score"] is None


def test_only_the_first_ten_organic_results_are_compared():
    rows = [_serp("Left", "left"), _serp("Right", "right")]
    for row in rows:
        row["urls"].extend(f"https://example.com/common/{i}" for i in range(10))

    result = analyse({"serps": rows})

    assert result["pairs"][0]["score"] == 0


def test_all_pairs_are_computed_once_without_mutating_input():
    payload = {"serps": [_serp(f"Keyword {i}", f"term-{i}") for i in range(40)]}
    before = json.dumps(payload)

    result = analyse(payload)

    assert result["comparisons"] == 780
    assert len(result["pairs"]) == 780
    assert json.dumps(payload) == before
    assert result == analyse(payload)


@pytest.mark.parametrize("payload", [
    [], {}, {"serps": []}, {"serps": [{}]},
    {"serps": [{"keyword": "   ", "urls": []}]},
    {"serps": [{"keyword": "One", "urls": "https://example.com/"}]},
    {"serps": [{"keyword": "One", "error": True}]},
    {"serps": [{"keyword": "One"}, {"keyword": " one "}]},
    {"serps": [{"keyword": "One Two"}, {"keyword": "one  two"}]},
])
def test_invalid_input_is_rejected(payload):
    with pytest.raises(ValueError):
        analyse(payload)


def test_keyword_count_is_bounded():
    with pytest.raises(ValueError, match=str(MAX_KEYWORDS)):
        analyse({"serps": [_serp(str(i), str(i)) for i in range(MAX_KEYWORDS + 1)]})


def test_cli_reads_stdin_and_writes_strict_json():
    payload = {"serps": [_serp("Left", "same"), _serp("Right", "same")]}
    process = subprocess.run(
        [sys.executable, str(ROOT / "scripts/serp_overlap.py"), "-"],
        input=json.dumps(payload), capture_output=True, text=True, check=True,
    )

    assert json.loads(process.stdout)["pairs"][0]["score"] == 10
    assert process.stderr == ""


def test_cli_preserves_unicode_keywords_on_an_ascii_console():
    payload = {"serps": [_serp("词典迭代", "same")]}
    process = subprocess.run(
        [sys.executable, str(ROOT / "scripts/serp_overlap.py"), "-"],
        input=json.dumps(payload), capture_output=True, text=True,
        env={**os.environ, "PYTHONIOENCODING": "ascii"},
    )

    assert process.returncode == 0, process.stderr
    assert json.loads(process.stdout)["serp_matrix"]["keywords"] == ["词典迭代"]


def test_cli_accepts_a_utf8_bom_file(tmp_path):
    source = tmp_path / "results.json"
    source.write_text(json.dumps({"serps": [_serp("Single", "one")]}), encoding="utf-8-sig")
    process = subprocess.run(
        [sys.executable, str(ROOT / "scripts/serp_overlap.py"), str(source)],
        capture_output=True, text=True, check=True,
    )

    assert json.loads(process.stdout)["serp_matrix"]["scores"] == [[10]]


def test_cli_reports_bad_input_as_json_with_nonzero_status():
    process = subprocess.run(
        [sys.executable, str(ROOT / "scripts/serp_overlap.py"), "-"],
        input="{invalid", capture_output=True, text=True,
    )

    assert process.returncode == 2
    assert "error" in json.loads(process.stdout)


def test_a_short_serp_inside_another_short_serp_is_flagged():
    """Recheck repro: 6 URLs wholly inside 7 scored 8.6, same_post, unflagged."""
    seven = {"keyword": "Seven", "urls": [f"https://example.com/s/{i}" for i in range(7)]}
    six = {"keyword": "Six", "urls": seven["urls"][:6]}

    pair = analyse({"serps": [seven, six]})["pairs"][0]

    assert pair["score"] == 8.6
    assert pair["relationship"] == "same_post"
    assert pair["needs_review"] is True
