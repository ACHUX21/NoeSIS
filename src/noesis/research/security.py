"""Outbound URL validation for research tools.

Firecrawl runs locally in Docker and can reach the host and private networks,
so the application must reject unsafe destinations before forwarding a URL.
"""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Iterable
from urllib.parse import urlsplit

from .errors import ResearchError

Resolver = Callable[[str], Awaitable[list[str]]]

_ALLOWED_PORTS = {80, 443}
_BLOCKED_HOSTNAMES = {
    "localhost",
    "host.docker.internal",
    "gateway.docker.internal",
    "metadata.google.internal",
}
_BLOCKED_SUFFIXES = (".localhost", ".internal", ".local")
_CGNAT = ipaddress.ip_network("100.64.0.0/10")


async def _default_resolve(host: str) -> list[str]:
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError) as exc:
        raise ResearchError(f"Could not resolve {host}: {exc}") from exc
    return sorted({info[4][0] for info in infos})


def is_public_ip(address: str) -> bool:
    """Whether an IP address is safe for an outbound research request."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return False
    if isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT:
        return False
    return True


async def validate_public_url(
    url: str,
    *,
    allowlist: Iterable[str] | None = None,
    resolver: Resolver | None = None,
) -> str:
    """Validate an HTTP(S) URL and resolve it to public addresses only.

    `allowlist`, when provided, is a set of hostnames or parent domains that
    are permitted. Subdomains of an allowed hostname are accepted.
    """
    value = url.strip()
    if not value:
        raise ResearchError("URL is empty.")
    if any(ord(character) < 32 for character in value):
        raise ResearchError("URL contains control characters.")

    try:
        parsed = urlsplit(value)
    except ValueError as exc:
        raise ResearchError("URL is malformed.") from exc
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ResearchError("Only http:// and https:// URLs are supported.")
    if parsed.username or parsed.password:
        raise ResearchError("URLs with embedded credentials are not allowed.")
    host = parsed.hostname
    if not host:
        raise ResearchError("URL has no hostname.")
    host = host.rstrip(".").lower()
    if host in _BLOCKED_HOSTNAMES or host.endswith(_BLOCKED_SUFFIXES):
        raise ResearchError(f"Refusing to fetch internal host {host!r}.")

    try:
        port = parsed.port
    except ValueError as exc:
        raise ResearchError("URL has an invalid port.") from exc
    if port is not None and port not in _ALLOWED_PORTS:
        raise ResearchError("Only ports 80 and 443 are allowed.")

    allowed = {item.strip().lower().rstrip(".") for item in (allowlist or []) if item.strip()}
    if allowed and not any(host == item or host.endswith(f".{item}") for item in allowed):
        raise ResearchError(f"Domain {host!r} is not in the research allowlist.")

    addresses: list[str]
    try:
        addresses = [str(ipaddress.ip_address(host))]
    except ValueError:
        addresses = await (resolver or _default_resolve)(host)

    if not addresses:
        raise ResearchError(f"Could not resolve {host}.")
    for address in addresses:
        if not is_public_ip(address):
            raise ResearchError(f"Refusing to fetch non-public address {address}.")
    return value
