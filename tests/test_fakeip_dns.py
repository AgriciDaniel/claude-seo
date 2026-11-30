"""Fake-IP DNS translation in scripts/fakeip_dns.py and its use by url_safety.

Behind a fake-IP DNS proxy the system resolver answers with placeholders
from 198.18.0.0/15. These tests stub both the system resolver and the
DNS-over-HTTPS query, so no test touches the network.
"""

from __future__ import annotations

import ast
import os
import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import fakeip_dns  # noqa: E402
import url_safety  # noqa: E402

PLACEHOLDER = "198.18.0.80"


def _addrinfo(*ips: str, port: int = 443) -> list[tuple]:
    out = []
    for ip in ips:
        if ":" in ip:
            out.append((socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, port, 0, 0)))
        else:
            out.append((socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, port)))
    return out


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    fakeip_dns.clear_cache()
    monkeypatch.delenv(fakeip_dns.RANGES_ENV, raising=False)
    monkeypatch.delenv(fakeip_dns.DOH_ENV, raising=False)
    monkeypatch.setattr(url_safety.requests.utils, "getproxies", lambda: {})
    yield
    fakeip_dns.clear_cache()


@pytest.fixture
def doh(monkeypatch):
    """Stub DoH answers: ``doh[(name, rr_type)] = (ttl, addresses)`` or None for no answer."""
    answers: dict = {}
    calls: list = []

    def fake_query(url, hostname, rr_type):
        calls.append((url, hostname, rr_type))
        return answers.get((hostname, rr_type))

    monkeypatch.setattr(fakeip_dns, "_query_endpoint", fake_query)
    answers["calls"] = calls
    return answers


def test_answer_without_placeholder_is_unchanged(doh):
    results = _addrinfo("93.184.215.14")
    assert fakeip_dns.translate("example.com", results) == results
    assert doh["calls"] == []


def test_placeholder_is_replaced_by_real_ipv4(doh):
    doh[("example.com", 1)] = (60, ("104.20.23.154", "172.66.147.243"))
    out = fakeip_dns.translate("example.com", _addrinfo(PLACEHOLDER, port=8443))
    assert [entry[4] for entry in out] == [("104.20.23.154", 8443), ("172.66.147.243", 8443)]
    assert all(entry[0] == socket.AF_INET for entry in out)


def test_only_families_in_the_system_answer_are_translated(doh):
    doh[("example.com", 1)] = (60, ("104.20.23.154",))
    doh[("example.com", 28)] = (60, ("2606:4700::1",))
    out = fakeip_dns.translate("example.com", _addrinfo(PLACEHOLDER))
    assert {entry[0] for entry in out} == {socket.AF_INET}
    assert all(rr_type == 1 for _url, _host, rr_type in doh["calls"])


def test_no_resolver_answer_fails_closed(doh):
    with pytest.raises(socket.gaierror) as excinfo:
        fakeip_dns.translate("example.com", _addrinfo(PLACEHOLDER))
    assert excinfo.value.errno == socket.EAI_AGAIN


def test_nxdomain_raises_noname(doh):
    doh[("gone.example", 1)] = (5, ())
    with pytest.raises(socket.gaierror) as excinfo:
        fakeip_dns.translate("gone.example", _addrinfo(PLACEHOLDER))
    assert excinfo.value.errno == socket.EAI_NONAME


def test_placeholder_inside_a_doh_answer_is_never_used(doh):
    doh[("example.com", 1)] = (60, ("198.18.0.9",))
    with pytest.raises(socket.gaierror):
        fakeip_dns.translate("example.com", _addrinfo(PLACEHOLDER))


def test_translation_can_be_turned_off(monkeypatch, doh):
    monkeypatch.setenv(fakeip_dns.RANGES_ENV, "off")
    results = _addrinfo(PLACEHOLDER)
    assert fakeip_dns.translate("example.com", results) == results


def test_custom_range(monkeypatch, doh):
    monkeypatch.setenv(fakeip_dns.RANGES_ENV, "28.0.0.0/8")
    doh[("example.com", 1)] = (60, ("104.20.23.154",))
    assert fakeip_dns.translate("example.com", _addrinfo(PLACEHOLDER)) == _addrinfo(PLACEHOLDER)
    assert fakeip_dns.translate("example.com", _addrinfo("28.1.2.3"))[0][4][0] == "104.20.23.154"


def test_named_doh_endpoints_are_ignored(monkeypatch):
    monkeypatch.setenv(fakeip_dns.DOH_ENV, "https://dns.google/resolve,http://1.1.1.1/x,https://9.9.9.9/dns-query")
    assert fakeip_dns.doh_urls() == ("https://9.9.9.9/dns-query",)


def test_ip_literal_host_is_never_translated(doh):
    results = _addrinfo(PLACEHOLDER)
    assert fakeip_dns.translate(PLACEHOLDER, results) == results


def test_gethostbyname_translates(doh):
    doh[("example.com", 1)] = (60, ("104.20.23.154",))
    assert fakeip_dns.gethostbyname("example.com", resolver=lambda _h: PLACEHOLDER) == "104.20.23.154"


def test_answers_are_cached(doh):
    doh[("example.com", 1)] = (60, ("104.20.23.154",))
    fakeip_dns.translate("example.com", _addrinfo(PLACEHOLDER))
    fakeip_dns.translate("example.com", _addrinfo(PLACEHOLDER))
    assert len(doh["calls"]) == 1


# --- url_safety integration -------------------------------------------------


def test_url_safety_accepts_placeholder_backed_by_public_address(monkeypatch, doh):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: _addrinfo(PLACEHOLDER))
    doh[("example.com", 1)] = (60, ("104.20.23.154",))
    normalized, pinned = url_safety.validate_url_strict("https://example.com/")
    assert normalized == "https://example.com/"
    assert pinned == "104.20.23.154"


def test_url_safety_refuses_placeholder_backed_by_private_address(monkeypatch, doh):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: _addrinfo(PLACEHOLDER))
    doh[("internal.example", 1)] = (60, ("192.168.10.20",))
    with pytest.raises(url_safety.URLSafetyError, match="192.168.10.20"):
        url_safety.validate_url_strict("https://internal.example/")


def test_url_safety_refuses_placeholder_when_resolver_is_down(monkeypatch, doh):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: _addrinfo(PLACEHOLDER))
    with pytest.raises(url_safety.URLSafetyError, match="DNS resolution failed"):
        url_safety.validate_url_strict("https://example.com/")


def test_pinned_scope_refuses_redirect_to_placeholder_backed_private_host(monkeypatch, doh):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: _addrinfo(PLACEHOLDER))
    doh[("internal.example", 1)] = (60, ("10.0.0.5",))
    with url_safety._pin_dns("example.com", "104.20.23.154", 443):
        with pytest.raises(socket.gaierror, match="10.0.0.5"):
            socket.getaddrinfo("internal.example", 443)


# --- Guard: every resolver call goes through the translation ----------------

ROOT = Path(__file__).resolve().parent.parent
RESOLVER_FUNCTIONS = {"getaddrinfo", "gethostbyname", "gethostbyname_ex"}


def _is_attribute_call(node: ast.AST, owner: str, names: set[str]) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in names
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == owner
    )


def _untranslated_resolver_calls(path: Path) -> list[int]:
    """Lines that call the system resolver outside a fakeip_dns.translate() argument."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    translated = {
        id(arg)
        for node in ast.walk(tree)
        if _is_attribute_call(node, "fakeip_dns", {"translate"})
        for arg in node.args
    }
    lines = [
        node.lineno
        for node in ast.walk(tree)
        if _is_attribute_call(node, "socket", RESOLVER_FUNCTIONS) and id(node) not in translated
    ]
    lines += [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "socket"
        and any(alias.name in RESOLVER_FUNCTIONS for alias in node.names)
    ]
    return sorted(lines)


def test_every_resolver_call_goes_through_fakeip_translation():
    """A new resolver call site must translate fake-IP placeholders.

    Behind a fake-IP DNS proxy, an address check on a raw system answer
    refuses every host. Wrap the call the way url_safety._system_getaddrinfo
    does: fakeip_dns.translate(host, socket.getaddrinfo(...), family).
    """
    roots = [ROOT / "scripts", *sorted((ROOT / "extensions").glob("*/scripts"))]
    offenders = {
        str(path.relative_to(ROOT)): lines
        for root in roots
        for path in sorted(root.glob("*.py"))
        if path.name != "fakeip_dns.py" and (lines := _untranslated_resolver_calls(path))
    }
    assert not offenders, f"system resolver calls without fakeip_dns.translate(): {offenders}"
