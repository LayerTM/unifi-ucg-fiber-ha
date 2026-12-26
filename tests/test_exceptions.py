"""Tests for the exception hierarchy."""

from __future__ import annotations

import socket
import ssl

import aiohttp
import pytest
from aiohttp.client_reqrep import ConnectionKey

from aiounifigw.exceptions import (
    GwApiError,
    GwAuthError,
    GwCapabilityError,
    GwConnectionError,
    GwError,
    describe,
)


def test_hierarchy() -> None:
    for exc in (GwConnectionError, GwAuthError, GwApiError, GwCapabilityError):
        assert issubclass(exc, GwError)


def test_api_error_status() -> None:
    err = GwApiError("boom", status=502)
    assert err.status == 502
    assert str(err) == "boom"


def test_api_error_status_default_none() -> None:
    assert GwApiError("x").status is None


def test_describe_keeps_a_message() -> None:
    assert describe(OSError("Connection refused")) == "Connection refused"


def test_describe_never_returns_empty() -> None:
    assert describe(TimeoutError()) == "TimeoutError"


_PIN = aiohttp.Fingerprint(b"\0" * 32)


def _closed_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _key(ssl_setting: bool | aiohttp.Fingerprint) -> ConnectionKey:
    return ConnectionKey("console.test", 443, True, ssl_setting, None, None, None)


@pytest.mark.parametrize(
    ("scheme", "ssl_setting"),
    [("https", _PIN), ("https", True), ("http", True)],
    ids=["pinned", "default-tls", "no-tls"],
)
async def test_describe_names_host_and_cause_of_a_refused_connection(
    scheme: str, ssl_setting: bool | aiohttp.Fingerprint
) -> None:
    port = _closed_port()
    async with aiohttp.ClientSession() as session:
        with pytest.raises(aiohttp.ClientConnectorError) as caught:
            await session.get(f"{scheme}://127.0.0.1:{port}/", ssl=ssl_setting)

    text = describe(caught.value)

    assert text == f"Cannot connect to host 127.0.0.1:{port}: {caught.value.os_error}"
    assert "ssl:" not in text and "<aiohttp" not in text


def test_describe_keeps_the_cause_of_a_dns_failure() -> None:
    # Absent before aiohttp 3.10, where a DNS failure is the plain connector error.
    dns_error = getattr(aiohttp, "ClientConnectorDNSError", aiohttp.ClientConnectorError)
    err = dns_error(_key(_PIN), OSError(None, "DNS lookup failed"))

    assert describe(err) == (
        "Cannot connect to host console.test:443: [Errno None] DNS lookup failed"
    )


def test_describe_keeps_the_cause_of_a_refused_certificate() -> None:
    cause = ssl.SSLCertVerificationError("self-signed certificate")
    err = aiohttp.ClientConnectorCertificateError(_key(True), cause)

    text = describe(err)

    assert text.startswith("Cannot connect to host console.test:443: SSLCertVerificationError: ")
    assert "self-signed certificate" in text


def test_describe_names_a_connector_error_that_has_no_text() -> None:
    err = aiohttp.ClientConnectorError(_key(_PIN), OSError())

    assert describe(err) == "Cannot connect to host console.test:443: OSError"
