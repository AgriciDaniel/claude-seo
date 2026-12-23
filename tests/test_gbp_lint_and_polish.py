"""
Tests for v2 Checkpoint 6 (Phase F — local + international + privacy polish):
    scripts/gbp_deprecation_lint.py
    skills/seo-google/references/dma-consent-mode-v2.md
    skills/seo-hreflang/references/machine-translation-qa.md
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[1]
_SCRIPTS = _REPO / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

pytest.importorskip("requests")
import gbp_deprecation_lint as gbp  # noqa: E402

# ---------------------------------------------------------------------------
# gbp_deprecation_lint
# ---------------------------------------------------------------------------


def test_clean_page_returns_ok() -> None:
    result = gbp.scan("<html><body>Contact us at +1-555-1234.</body></html>")
    assert result["ok"] is True
    assert result["findings"] == []


def test_detects_gbp_chat_cta() -> None:
    html = '<a class="cta">Message us on Google</a>'
    result = gbp.scan(html)
    assert result["ok"] is False
    feats = {f["feature"] for f in result["findings"]}
    assert "gbp-chat" in feats
    assert result["summary"]["critical"] >= 1


@pytest.mark.parametrize("domain", ["business.site", "negocio.site"])
def test_retired_gbp_website_is_a_dead_link(domain: str) -> None:
    """Google turned these sites off 2024-03-05; redirects ended 2024-06-10 (E8)."""
    html = f'<a href="https://shopname-456.{domain}/menu">our menu</a>'
    result = gbp.scan(html)
    assert [f["feature"] for f in result["findings"]] == ["business-site-url"]
    assert result["summary"]["high"] == 1
    assert "2024-03-05" in result["findings"][0]["message"]
    assert "not confirmed" not in result["findings"][0]["message"]


def test_host_that_only_starts_like_a_gbp_website_is_not_flagged() -> None:
    html = '<a href="https://shop.business.site.example.com/">a</a> <a href="https://mybusiness.site/">b</a>'
    assert gbp.scan(html)["findings"] == []


def test_chat_finding_names_the_current_chat_options() -> None:
    message = gbp.scan("<a>Message us on Google</a>")["findings"][0]["message"]
    assert "WhatsApp" in message and "Facebook Messenger" in message


@pytest.mark.parametrize("failure", ["http", "network", "file"])
def test_unread_page_is_never_reported_as_clean(monkeypatch, capsys, failure: str) -> None:
    class Response:
        status_code = 503

    def get(url, **kwargs):
        if failure == "network":
            raise gbp.requests.exceptions.ConnectionError("offline")
        return Response()

    monkeypatch.setattr(gbp, "safe_requests_get", get)
    source = ["/no/such/page.html", "--file"] if failure == "file" else ["https://example.com"]
    monkeypatch.setattr(sys, "argv", ["gbp_deprecation_lint.py", *source, "--json"])
    assert gbp.main() == 2
    assert json.loads(capsys.readouterr().out)["ok"] is None


def test_does_not_flag_gbp_qa_embed() -> None:
    html = '<div data-google-business-qa>...</div>'
    result = gbp.scan(html)
    assert result["findings"] == []
    assert result["ok"] is True


def test_does_not_flag_generic_chat_widget() -> None:
    """Intercom / drift / custom chat widgets are fine — we only flag GBP-chat."""
    html = '<div id="intercom"><button>Message us</button></div>'
    result = gbp.scan(html)
    feats = {f["feature"] for f in result["findings"]}
    assert "gbp-chat" not in feats


def test_summary_counts_match_findings() -> None:
    html = (
        '<a href="https://x.business.site/">a</a>'
        '<a href="https://y.business.site/">b</a>'
        '<span>Message us on Google</span>'
    )
    result = gbp.scan(html)
    s = result["summary"]
    assert s["critical"] + s["high"] + s["medium"] == len(result["findings"])
    assert s["critical"] >= 1
    assert s["high"] == 2  # both .business.site URLs are dead links


# ---------------------------------------------------------------------------
# DMA + consent-mode v2 reference
# ---------------------------------------------------------------------------


def test_dma_reference_exists_and_cites_primary_sources() -> None:
    path = _REPO / "skills" / "seo-google" / "references" / "dma-consent-mode-v2.md"
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert "DMA" in text
    assert "consent" in text.lower()
    assert "third-party cookie" in text.lower()
    assert "2024-03-07" in text or "Mar" in text
    # Must cite an official EC URL.
    assert "digital-markets-act.ec.europa.eu" in text
    # Must explicitly soften cookieless framing per the gap analysis.
    assert "abandoned" in text.lower() or "reversal" in text.lower() or \
           "no longer urgent" in text.lower()


# ---------------------------------------------------------------------------
# Machine-translation QA reference
# ---------------------------------------------------------------------------


def test_mt_qa_reference_exists_and_cites_qrg() -> None:
    path = _REPO / "skills" / "seo-hreflang" / "references" / "machine-translation-qa.md"
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert "Jan" in text and "2025" in text
    assert "§4.6.5" in text or "4.6.5" in text
    # Primary source link must point at Google.
    assert "services.google.com" in text
    # Must list at least one signal table.
    assert "hreflang" in text.lower()
    assert "scaled content abuse" in text.lower()
