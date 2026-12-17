"""
tools/web_utils.py — Shared web access utilities for ZERO.

Provides URL validation with SSRF protection, an HTTP client factory with
bounded timeouts and size limits, and safe redirect handling.

All network logic lives here. UI code and agent orchestration never call
httpx directly.
"""

from __future__ import annotations

import ipaddress
import socket
from typing import Optional
from urllib.parse import urlparse, urlunparse

import httpx
from logger import logger

# ---------------------------------------------------------------------------
# Configuration defaults (overridable via core.config)
# ---------------------------------------------------------------------------

DEFAULT_TIMEOUT = 15.0          # connect + read timeout in seconds
DEFAULT_MAX_BODY = 2_000_000    # 2 MB max response body
DEFAULT_MAX_REDIRECTS = 5       # maximum redirect hops
DEFAULT_USER_AGENT = "ZERO-DesktopAssistant/0.8 (https://github.com/ZERO; contact@example.com)"

# Schemes that are never allowed, full stop.
FORBIDDEN_SCHEMES = {"file", "ftp", "data", "javascript", "mailto", "tel", "ws", "wss"}


# ---------------------------------------------------------------------------
# URL validation / SSRF protection
# ---------------------------------------------------------------------------


# Well-known NAT64 prefix (RFC 6052) used by DNS64 resolvers.
_NAT64_PREFIX = ipaddress.ip_network("64:ff9b::/96")


def is_private_ip(host: str) -> bool:
    """Return True if *host* is an IP address that resolves to a private,
    loopback, link-local, multicast, reserved, or otherwise non-public address.

    For NAT64 (``64:ff9b::/96``) and IPv4-mapped IPv6 (``::ffff:0:0/96``)
    addresses, checks the embedded IPv4 address so public IPv4 destinations
    on DNS64/NAT64 networks are allowed while private ones remain blocked.

    Returns False for hostnames (they must be resolved separately).
    """
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False  # not a literal IP; caller must DNS-resolve

    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_private_ip(str(ip.ipv4_mapped))
        if ip in _NAT64_PREFIX:
            embedded_v4 = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
            return is_private_ip(str(embedded_v4))

    # CGNAT range (RFC 6598) — not public internet
    if isinstance(ip, ipaddress.IPv4Address):
        cgnat = ipaddress.ip_network("100.64.0.0/10")
        if ip in cgnat:
            return True

    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def resolve_hostname(host: str) -> list:
    """Resolve *host* to a list of IP address strings using the system resolver.

    Returns an empty list on DNS failure.
    """
    try:
        infos = socket.getaddrinfo(host, None, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError):
        return []
    ips = []
    for info in infos:
        addr = info[4][0]
        if addr not in ips:
            ips.append(addr)
    return ips


def is_allowed_host(host: str) -> bool:
    """Return True if *host* (a hostname or literal IP) is allowed as a
    destination for outbound web requests.

    Rejects literal private/loopback/link-local/multicast/reserved IPs and
    hostnames that resolve only to non-public addresses.  Fails closed if
    resolution fails.
    """
    if not host or host in ("localhost", "localhost.localdomain"):
        return False

    if is_private_ip(host):
        return False

    ips = resolve_hostname(host)
    if not ips:
        return False
    for ip in ips:
        if is_private_ip(ip):
            return False
    return True


def validate_url(url: str) -> str:
    """Validate and normalize a URL for safe outbound fetching.

    Returns the normalized URL string if valid.

    Raises ValueError with a clear, actionable message for any unsafe or
    malformed URL.
    """
    if not url or not isinstance(url, str):
        raise ValueError("No URL provided.")

    url = url.strip()
    if not url:
        raise ValueError("No URL provided.")

    try:
        parsed = urlparse(url)
    except Exception as exc:
        raise ValueError(f"Malformed URL: {exc}") from exc

    scheme = parsed.scheme.lower()
    if not scheme:
        raise ValueError("URL must include a scheme (http or https).")

    if scheme in FORBIDDEN_SCHEMES:
        raise ValueError(f"Scheme '{scheme}' is not allowed.")

    if scheme not in ("http", "https"):
        raise ValueError(f"Only http and https URLs are supported, not '{scheme}'.")

    if parsed.username or parsed.password:
        raise ValueError("URL credentials (user:password@host) are not allowed.")

    host = parsed.hostname
    if not host:
        raise ValueError("URL must include a hostname.")

    if is_private_ip(host):
        raise ValueError("Private, loopback, or local IP addresses are not allowed.")

    if not is_allowed_host(host):
        raise ValueError(
            f"Host '{host}' resolves to a non-public address or could not be "
            "resolved. Only public internet destinations are allowed."
        )

    path = parsed.path or ""
    if path.startswith("//"):
        raise ValueError("URL path must not start with '//'.")

    normalized = urlunparse(
        (scheme, parsed.netloc.lower(), path, parsed.params, parsed.query, "")
    )
    return normalized


def validate_redirect(original_url: str, redirect_url: str) -> str:
    """Validate a redirect target against the same SSRF rules.

    Returns the normalized redirect URL if safe, or raises ValueError.
    """
    return validate_url(redirect_url)


# ---------------------------------------------------------------------------
# HTTP client factory
# ---------------------------------------------------------------------------


def create_http_client(
    timeout: float = DEFAULT_TIMEOUT,
    max_redirects: int = DEFAULT_MAX_REDIRECTS,
    user_agent: Optional[str] = None,
) -> httpx.Client:
    """Create an httpx.Client configured for safe, bounded web access.

    - Redirects are NOT followed automatically so that each redirect target
      can be validated individually by the caller.
    - Connection and read timeouts are enforced.
    - No cookies, no authentication headers, no proxy forwarding of credentials.
    - A descriptive User-Agent identifies ZERO to remote servers.
    """
    return httpx.Client(
        timeout=httpx.Timeout(timeout, connect=timeout, read=timeout),
        follow_redirects=False,
        max_redirects=max_redirects,
        headers={"User-Agent": user_agent or DEFAULT_USER_AGENT},
    )


# ---------------------------------------------------------------------------
# Bounded fetch
# ---------------------------------------------------------------------------


def fetch_bounded(
    client: httpx.Client,
    url: str,
    max_body: int = DEFAULT_MAX_BODY,
) -> httpx.Response:
    """Fetch *url* and enforce a maximum body size while streaming.

    Reads the response incrementally and aborts as soon as *max_body* bytes
    have been received, so a misleading Content-Length header cannot cause
    memory exhaustion.

    Raises httpx.HTTPStatusError for 4xx/5xx responses.
    Raises ValueError if the body exceeds *max_body*.
    """
    with client.stream("GET", url) as response:
        response.raise_for_status()

        chunks = []
        total = 0
        for chunk in response.iter_bytes():
            chunks.append(chunk)
            total += len(chunk)
            if total > max_body:
                raise ValueError(
                    f"Response body exceeds {max_body / 1_048_576:.0f} MB limit "
                    "and was truncated."
                )

        body = b"".join(chunks)
        response._content = body  # type: ignore[attr-defined]
        return response

