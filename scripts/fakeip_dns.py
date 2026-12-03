"""Real-address resolution for hosts behind a fake-IP DNS proxy.

Proxy clients such as mihomo, Clash, sing-box and Surge can run their DNS in
"fake-ip" mode: every hostname resolves to a placeholder address from a
reserved range (198.18.0.0/15 by default), and the proxy maps the placeholder
back to the hostname when a connection arrives. A URL safety check that judges
the address the system resolver returns sees only the placeholder, which is
not a public address, so it refuses every site.

:func:`translate` repairs that one case. When an answer from the system
resolver contains a fake-IP placeholder, the hostname is resolved again over
DNS-over-HTTPS and the real addresses replace the placeholders. Callers then
apply their own address policy to the real addresses and connect to them, so
every existing check (public-address rules, DNS pinning, redirect validation)
keeps working on real data. Connections to a real address still pass through
the proxy's TUN interface, which routes them by IP.

The check fails closed: if a placeholder is seen and no resolver answers,
the lookup raises ``socket.gaierror`` instead of returning the placeholder.

Configuration (environment, read on every call):

``FAKEIP_RANGES``
    Comma-separated CIDR ranges treated as fake-IP placeholders. Default
    ``198.18.0.0/15``, the RFC 2544 benchmarking range that no public host
    uses, so the default never changes behavior on a machine without a
    fake-IP proxy. ``off`` disables translation.

``FAKEIP_DOH_URLS``
    Comma-separated DNS-over-HTTPS JSON endpoints, tried in order. Default
    ``https://1.1.1.1/dns-query`` (Cloudflare) alone; any other resolver is
    used only when listed here, so no lookup goes to a resolver the user did
    not choose. Each must be an ``https`` URL whose host is an IP literal, so
    querying it needs no DNS lookup of its own (which would return another
    placeholder). A redirect from an endpoint counts as no answer, so a
    lookup never leaves the configured endpoint.

This file is shipped identically wherever it is used; a test compares the
copies.
"""

from __future__ import annotations

import ipaddress
import json
import os
import socket
import ssl
import threading
import time
import urllib.parse
import urllib.request
from typing import Any, Callable, Iterable, Optional

RANGES_ENV = "FAKEIP_RANGES"
DOH_ENV = "FAKEIP_DOH_URLS"
DEFAULT_RANGES = "198.18.0.0/15"
DEFAULT_DOH_URLS = "https://1.1.1.1/dns-query"

_DOH_TIMEOUT_SECONDS = 5.0
_MAX_RESPONSE_BYTES = 64 * 1024
_MAX_CACHE_SECONDS = 300
_MIN_CACHE_SECONDS = 5
_RR_TYPES = {socket.AF_INET: 1, socket.AF_INET6: 28}

_cache: dict[tuple[str, int], tuple[float, tuple[str, ...]]] = {}
_cache_lock = threading.Lock()


def fake_ranges() -> tuple[ipaddress._BaseNetwork, ...]:
    """The configured placeholder ranges; empty when translation is off."""
    raw = os.environ.get(RANGES_ENV, DEFAULT_RANGES).strip()
    if raw.lower() in ("", "off", "none", "0", "false"):
        return ()
    networks = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            networks.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            continue  # A malformed entry marks nothing as fake.
    return tuple(networks)


def is_fake_ip(ip_text: str) -> bool:
    """True when ``ip_text`` is inside a configured placeholder range."""
    try:
        ip = ipaddress.ip_address(str(ip_text).split("%", 1)[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return any(ip.version == net.version and ip in net for net in fake_ranges())


def doh_urls() -> tuple[str, ...]:
    """The configured DoH endpoints that are https URLs on an IP literal."""
    raw = os.environ.get(DOH_ENV, DEFAULT_DOH_URLS)
    urls = []
    for part in raw.split(","):
        url = part.strip()
        if not url:
            continue
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname:
            continue
        try:
            ipaddress.ip_address(parsed.hostname)
        except ValueError:
            continue  # A named endpoint would itself resolve to a placeholder.
        urls.append(url)
    return tuple(urls)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse redirects, so a DoH query never leaves the endpoint ``doh_urls()`` approved.

    A 3xx then reaches urllib's default error handler, which raises
    ``HTTPError``; ``_query_endpoint`` treats that as no answer.
    """

    def http_error_301(self, req, fp, code, msg, headers):  # noqa: D401
        return None

    http_error_302 = http_error_301
    http_error_303 = http_error_301
    http_error_307 = http_error_301
    http_error_308 = http_error_301


def _query_endpoint(url: str, hostname: str, rr_type: int) -> Optional[tuple[int, tuple[str, ...]]]:
    """One DoH JSON query: ``(ttl, addresses)``, or None when it gave no usable answer.

    Redirects are not followed: a 3xx is no answer.
    """
    sep = "&" if urllib.parse.urlparse(url).query else "?"
    query = urllib.parse.urlencode({"name": hostname, "type": str(rr_type)})
    request = urllib.request.Request(
        f"{url}{sep}{query}",
        headers={"accept": "application/dns-json", "user-agent": "fakeip-dns/1"},
    )
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
        _NoRedirectHandler(),
    )
    try:
        with opener.open(request, timeout=_DOH_TIMEOUT_SECONDS) as response:
            if response.status != 200:
                return None
            body = response.read(_MAX_RESPONSE_BYTES + 1)
    except (OSError, ValueError):
        return None
    if len(body) > _MAX_RESPONSE_BYTES:
        return None
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    status = data.get("Status")
    if status == 3:  # NXDOMAIN: an authoritative "no such name".
        return (_MIN_CACHE_SECONDS, ())
    if status != 0:
        return None
    version = 4 if rr_type == 1 else 6
    addresses: list[str] = []
    ttls: list[int] = []
    for record in data.get("Answer") or []:
        if not isinstance(record, dict) or record.get("type") != rr_type:
            continue
        try:
            ip = ipaddress.ip_address(str(record.get("data", "")).strip())
        except ValueError:
            continue
        if ip.version != version:
            continue
        text = str(ip)
        if text not in addresses:
            addresses.append(text)
        ttl = record.get("TTL")
        if isinstance(ttl, int) and ttl >= 0:
            ttls.append(ttl)
    ttl = min(ttls) if ttls else _MIN_CACHE_SECONDS
    return (max(_MIN_CACHE_SECONDS, min(ttl, _MAX_CACHE_SECONDS)), tuple(addresses))


def real_addresses(hostname: str, family: int) -> tuple[str, ...]:
    """Real addresses of ``hostname`` in one family, from the DoH endpoints.

    Raises ``socket.gaierror`` when no endpoint answers, so the caller fails
    closed rather than falling back to the placeholder.
    """
    name = hostname.rstrip(".").lower()
    key = (name, family)
    now = time.monotonic()
    with _cache_lock:
        cached = _cache.get(key)
        if cached and cached[0] > now:
            return cached[1]
    rr_type = _RR_TYPES[family]
    endpoints = doh_urls()
    for url in endpoints:
        answer = _query_endpoint(url, name, rr_type)
        if answer is None:
            continue
        ttl, addresses = answer
        with _cache_lock:
            _cache[key] = (now + ttl, addresses)
        return addresses
    raise socket.gaierror(
        socket.EAI_AGAIN,
        f"fakeip_dns: {hostname} resolved to a fake-IP placeholder and no "
        f"DNS-over-HTTPS endpoint answered ({DOH_ENV}: {', '.join(endpoints) or 'none usable'})",
    )


def _is_ip_literal(host: Any) -> bool:
    try:
        ipaddress.ip_address(str(host).strip("[]").split("%", 1)[0])
    except ValueError:
        return False
    return True


def translate(host: Any, results: Iterable[tuple], family: int = 0) -> list[tuple]:
    """Replace fake-IP placeholders in a ``getaddrinfo`` result with real addresses.

    ``results`` is what ``socket.getaddrinfo(host, ...)`` returned and
    ``family`` the family that call asked for (0 for any). A result without
    placeholders is returned unchanged. Otherwise the returned list holds one
    entry per real address and per socket type and protocol seen in
    ``results``, in ``getaddrinfo`` tuple form, limited to the address
    families ``results`` contains. A name with no real address raises
    ``socket.gaierror(EAI_NONAME)``.
    """
    results = list(results)
    if not results or not isinstance(host, str) or _is_ip_literal(host):
        return results
    if not any(entry[4] and is_fake_ip(entry[4][0]) for entry in results):
        return results

    port = results[0][4][1] if len(results[0][4]) > 1 else 0
    shapes: list[tuple[int, int]] = []
    for entry in results:
        shape = (entry[1], entry[2])
        if shape not in shapes:
            shapes.append(shape)

    # Translate only into the families the system answer holds: a fake-IP
    # proxy that answers with IPv4 placeholders alone is routing IPv4, and an
    # IPv6 address it never offered may not be reachable through it.
    present = [fam for fam in (socket.AF_INET, socket.AF_INET6) if any(entry[0] == fam for entry in results)]
    wanted = present if family in (0, socket.AF_UNSPEC) else [fam for fam in present if fam == family]
    translated: list[tuple] = []
    for fam in wanted:
        if fam not in _RR_TYPES:
            continue
        for address in real_addresses(host, fam):
            if is_fake_ip(address):
                continue  # A placeholder in a DoH answer is never trusted.
            sockaddr: tuple = (address, port) if fam == socket.AF_INET else (address, port, 0, 0)
            for socktype, proto in shapes:
                translated.append((fam, socktype, proto, "", sockaddr))
    if not translated:
        raise socket.gaierror(
            socket.EAI_NONAME,
            f"fakeip_dns: {host} has no real address (fake-IP placeholder from the system resolver)",
        )
    # IPv4 first, matching the order most callers pin on.
    translated.sort(key=lambda entry: entry[0] != socket.AF_INET)
    return translated


def getaddrinfo(
    host: Any,
    port: Any,
    family: int = 0,
    type: int = 0,  # noqa: A002 - mirrors socket.getaddrinfo
    proto: int = 0,
    flags: int = 0,
    *,
    resolver: Optional[Callable[..., list]] = None,
) -> list[tuple]:
    """``socket.getaddrinfo`` with fake-IP placeholders replaced by real addresses.

    ``resolver`` is the function to call for the system answer; it defaults
    to ``socket.getaddrinfo`` as it is at call time, so a test that stubs
    ``socket.getaddrinfo`` is honored.
    """
    lookup = resolver or socket.getaddrinfo
    return translate(host, lookup(host, port, family, type, proto, flags), family)


def gethostbyname(host: str, *, resolver: Optional[Callable[[str], str]] = None) -> str:
    """``socket.gethostbyname`` with a fake-IP placeholder replaced by a real IPv4 address."""
    lookup = resolver or socket.gethostbyname
    address = lookup(host)
    if not is_fake_ip(address) or _is_ip_literal(host):
        return address
    real = [a for a in real_addresses(host, socket.AF_INET) if not is_fake_ip(a)]
    if not real:
        raise socket.gaierror(
            socket.EAI_NONAME,
            f"fakeip_dns: {host} has no real IPv4 address (fake-IP placeholder from the system resolver)",
        )
    return real[0]


def clear_cache() -> None:
    """Forget cached DoH answers (tests use this between cases)."""
    with _cache_lock:
        _cache.clear()


def _main(argv: Optional[list[str]] = None) -> int:
    """Diagnostic CLI: show what the system resolver and the translation return."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Resolve a hostname the way the URL safety checks do behind a fake-IP DNS proxy."
    )
    parser.add_argument("hostname")
    parser.add_argument("--port", type=int, default=443)
    args = parser.parse_args(argv)

    report: dict[str, Any] = {
        "hostname": args.hostname,
        "fake_ranges": [str(net) for net in fake_ranges()],
        "doh_urls": list(doh_urls()),
    }
    try:
        system = socket.getaddrinfo(args.hostname, args.port, 0, socket.SOCK_STREAM)
        report["system"] = sorted({entry[4][0] for entry in system})
        report["fake"] = any(is_fake_ip(ip) for ip in report["system"])
        report["resolved"] = sorted({entry[4][0] for entry in translate(args.hostname, system)})
        report["ok"] = True
    except (socket.gaierror, UnicodeError) as exc:
        report["ok"] = False
        report["error"] = str(exc)
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(_main())
