"""Outbound HTTP transport that enforces the SSRF policy at connect time.

`assert_safe_public_url` checks a URL before a request is made, but the hostname is resolved a
second time when the socket opens. A DNS record with a short TTL could answer with a public IP
for the check and an internal one for the connection (DNS rebinding). This transport resolves
the hostname itself, rejects the connection if any resolved address is internal, and connects to
the address it checked, so the check and the connection always use the same IP. TLS still uses
the original hostname for SNI and certificate verification.
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Iterable

import anyio
import httpcore
import httpx

from contextbridge.domain import DomainError, ErrorCode

_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def is_disallowed_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _blocked(message: str) -> DomainError:
    return DomainError(code=ErrorCode.SSRF_BLOCKED, message=message, http_status=403)


def pick_safe_address(host: str, addresses: Iterable[str], *, allow_http_local: bool) -> str:
    """Return the address to connect to, or raise if any resolved address is internal."""
    resolved = [ipaddress.ip_address(a.split("%", 1)[0]) for a in addresses]
    if not resolved:
        raise _blocked(f"'{host}' did not resolve to any address.")
    if allow_http_local and host.lower() in _LOCAL_HOSTS:
        return str(resolved[0])
    for ip in resolved:
        if is_disallowed_ip(ip):
            raise _blocked(
                f"Resolved destination IP '{ip}' for '{host}' is blocked by SSRF policy."
            )
    return str(resolved[0])


class _GuardedBackend(httpcore.AsyncNetworkBackend):
    def __init__(self, *, allow_http_local: bool) -> None:
        self._inner = httpcore.AnyIOBackend()
        self._allow_http_local = allow_http_local

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,  # noqa: ASYNC109 - httpcore backend interface
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        try:
            literal = ipaddress.ip_address(host)
        except ValueError:
            literal = None
        if literal is not None:
            address = pick_safe_address(host, [host], allow_http_local=self._allow_http_local)
        else:
            try:
                with anyio.fail_after(timeout):
                    infos = await anyio.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            except (OSError, TimeoutError) as exc:
                raise httpcore.ConnectError(f"Could not resolve '{host}'.") from exc
            address = pick_safe_address(
                host,
                [str(info[4][0]) for info in infos],
                allow_http_local=self._allow_http_local,
            )
        return await self._inner.connect_tcp(
            address,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,  # noqa: ASYNC109 - httpcore backend interface
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        raise _blocked("Unix socket connections are not permitted.")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


def guarded_async_transport(*, allow_http_local: bool = False) -> httpx.AsyncHTTPTransport:
    """An httpx transport whose connections are checked against the SSRF policy."""
    transport = httpx.AsyncHTTPTransport()
    # httpx does not expose httpcore's network_backend option, so set it on the pool it built.
    transport._pool._network_backend = _GuardedBackend(allow_http_local=allow_http_local)
    return transport


def outbound_transport(
    injected: httpx.AsyncBaseTransport | None, *, allow_http_local: bool
) -> httpx.AsyncBaseTransport:
    """The transport for one outbound request: an injected one (tests) or a fresh guarded one."""
    if injected is not None:
        return injected
    return guarded_async_transport(allow_http_local=allow_http_local)
