"""Tests for the CLI and its shared summary helpers."""

from __future__ import annotations

import asyncio
import copy
import re
import time
from typing import Any
from unittest.mock import AsyncMock, patch

import aiohttp
import pytest
from typer.testing import CliRunner

from _fake import TlsServer
from aiounifigw import summary
from aiounifigw.auth import ApiKeyAuth, SessionAuth
from aiounifigw.cli import app
from aiounifigw.models import Device, Health, SpeedtestHistory, SysInfo

runner = CliRunner()


def _models(stat_device, stat_health, stat_sysinfo):  # type: ignore[no-untyped-def]
    gw = next(d for d in stat_device["data"] if d.get("type") == "udm")
    return (
        Device.from_api(gw),
        Health.from_api(stat_health["data"]),
        SysInfo.from_api(stat_sysinfo["data"]),
        None,
    )


def test_status_payload_shape(stat_device, stat_health, stat_sysinfo) -> None:  # type: ignore[no-untyped-def]
    payload = summary.status_payload(*_models(stat_device, stat_health, stat_sysinfo))
    assert payload["console"]["model"] == "UDMA6A8"
    assert payload["internet"]["isp"] == "Example ISP"
    assert payload["active_wan"] == "WAN"
    assert payload["failover_active"] is False
    assert [w["id"] for w in payload["wans"]] == ["WAN", "WAN2"]
    assert {p["port"] for p in payload["sfp_ports"]} == {6, 7}
    assert any(p["part"] == "DAC-SFP10-1M" for p in payload["sfp_ports"])


def test_status_payload_names_each_wans_speedtest(
    stat_device,
    stat_health,
    stat_sysinfo,  # type: ignore[no-untyped-def]
) -> None:
    device, health, sysinfo, _ = _models(stat_device, stat_health, stat_sysinfo)
    history = SpeedtestHistory.from_api(
        [
            {
                "wan_networkgroup": "WAN2",
                "interface_name": "eth9",
                "time": 1_700_000_000_000,
                "download_mbps": 320,
                "upload_mbps": 48,
                "latency_ms": 17,
            }
        ]
    )
    wans = summary.status_payload(device, health, sysinfo, history)["wans"]
    assert wans[0]["speedtest"] is None
    assert wans[1]["speedtest"] == {
        "download_mbps": 320.0,
        "upload_mbps": 48.0,
        "ping_ms": 17,
        "time": "2023-11-14T22:13:20+00:00",
    }


async def test_read_all_goes_on_without_the_history(
    stat_device,
    stat_health,
    stat_sysinfo,  # type: ignore[no-untyped-def]
) -> None:
    device, health, sysinfo, _ = _models(stat_device, stat_health, stat_sysinfo)
    client = AsyncMock()
    client.get_device.return_value = device
    client.get_health.return_value = health
    client.get_sysinfo.return_value = sysinfo
    client.get_speedtest_history.side_effect = RuntimeError("absent")
    assert await summary.read_all(client) == (device, health, sysinfo, None)


def test_env_helpers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("UNIFI_GW_HOST", raising=False)
    with pytest.raises(ValueError, match="UNIFI_GW_HOST"):
        summary.env_host()
    monkeypatch.setenv("UNIFI_GW_HOST", "gw.local")
    assert summary.env_host() == "gw.local"

    monkeypatch.delenv("UNIFI_GW_APIKEY", raising=False)
    monkeypatch.delenv("UNIFI_GW_USER", raising=False)
    monkeypatch.delenv("UNIFI_GW_PASS", raising=False)
    with pytest.raises(ValueError, match="APIKEY"):
        summary.env_auth()
    monkeypatch.setenv("UNIFI_GW_APIKEY", "k")
    assert isinstance(summary.env_auth(), ApiKeyAuth)
    monkeypatch.delenv("UNIFI_GW_APIKEY")
    monkeypatch.setenv("UNIFI_GW_USER", "admin")
    monkeypatch.setenv("UNIFI_GW_PASS", "pw")
    assert isinstance(summary.env_auth(), SessionAuth)

    monkeypatch.setenv("UNIFI_GW_SITE", "branch")
    assert summary.env_site() == "branch"
    monkeypatch.setenv("UNIFI_GW_PORT", "8443")
    assert summary.env_port() == 8443


def _patch_read(models: tuple[Any, ...]) -> Any:
    return patch.multiple(
        "aiounifigw.cli",
        make_client=lambda _session: object(),
        read_all=AsyncMock(return_value=models),
    )


def test_cli_status_json(stat_device, stat_health, stat_sysinfo) -> None:  # type: ignore[no-untyped-def]
    with _patch_read(_models(stat_device, stat_health, stat_sysinfo)):
        result = runner.invoke(app, ["status", "--json"])
    assert result.exit_code == 0
    assert "UDMA6A8" in result.stdout
    assert "Example ISP" in result.stdout


def test_cli_status_table(stat_device, stat_health, stat_sysinfo) -> None:  # type: ignore[no-untyped-def]
    with _patch_read(_models(stat_device, stat_health, stat_sysinfo)):
        result = runner.invoke(app, ["status"])
    assert result.exit_code == 0
    assert "WAN uplinks" in result.stdout
    assert "Active WAN" in result.stdout


def _table_output(models: tuple[Any, ...]) -> str:
    with _patch_read(models):
        result = runner.invoke(app, ["status"])
    assert result.exit_code == 0, result.output
    assert "\u2026" not in result.stdout  # nothing cut off
    assert max(len(line) for line in result.stdout.splitlines()) <= 80
    return result.stdout


def _rows(output: str, title: str) -> list[list[str]]:
    """The body rows of the table under *title*, as stripped cells."""
    rows: list[list[str]] = []
    inside = False
    for line in output.splitlines():
        if line.strip() == title:
            inside = True
        elif inside and line.startswith("\u2502"):
            rows.append([cell.strip() for cell in line.strip("\u2502").split("\u2502")])
        elif inside and line.startswith("\u2514"):
            break
    return rows


def _with_optics(stat_device: dict[str, Any], **ports: dict[str, Any]) -> dict[str, Any]:
    device = copy.deepcopy(stat_device)
    gw = next(d for d in device["data"] if d.get("type") == "udm")
    for port in gw["port_table"]:
        port.update(ports.get(f"port{port['port_idx']}", {}))
    return device


def test_cli_status_table_shows_the_sfp_optics(stat_device, stat_health, stat_sysinfo) -> None:  # type: ignore[no-untyped-def]
    device = _with_optics(
        stat_device,
        port6={"sfp_rxpower": -10.45, "sfp_txpower": 0, "sfp_temperature": "63.34"},
        port7={},
    )
    output = _table_output(_models(device, stat_health, stat_sysinfo))
    # A reported 0 is a value; a missing one is "-"; a port with none has no row.
    assert _rows(output, "SFP optics") == [["6", "-10.45", "0.0", "63.34", "-", "-"]]


def test_cli_status_table_without_optics_has_no_sfp_table(  # type: ignore[no-untyped-def]
    stat_device, stat_health, stat_sysinfo
) -> None:
    output = _table_output(_models(stat_device, stat_health, stat_sysinfo))
    assert "SFP optics" not in output


@pytest.fixture
def local_time_zone(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv("TZ", "Etc/GMT-2")  # UTC+2, no daylight saving
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_cli_status_table_shows_each_wans_run(  # type: ignore[no-untyped-def]
    stat_device, stat_health, stat_sysinfo, local_time_zone
) -> None:
    device, health, sysinfo, _ = _models(stat_device, stat_health, stat_sysinfo)
    history = SpeedtestHistory.from_api(
        [
            {
                "wan_networkgroup": "WAN2",
                "interface_name": "eth3",
                "time": 1_700_000_000_000,
                "download_mbps": 9320.5,
                "upload_mbps": 8948.5,
                "latency_ms": 117,
            }
        ]
    )
    output = _table_output((device, health, sysinfo, history))
    assert _rows(output, "Speedtest by WAN") == [
        ["WAN2", "9320.5", "8948.5", "117 ms", "2023-11-15 00:13"]
    ]


def test_cli_status_table_prints_no_address(stat_device, stat_health, stat_sysinfo) -> None:  # type: ignore[no-untyped-def]
    # Built here so the source carries no address-shaped literal.
    gw_mac, port_mac = (":".join(["02", "00", "00", "00", "00", n]) for n in ("01", "06"))
    device = _with_optics(stat_device, port6={"sfp_rxpower": -1, "mac": port_mac})
    gw = next(d for d in device["data"] if d.get("type") == "udm")
    gw["mac"] = gw_mac
    gw["wan1"].update(ip="192.0.2.10", ipv6=["fe80::1234", "2001:db8:1:2::1234"])
    health = copy.deepcopy(stat_health)
    next(s for s in health["data"] if s["subsystem"] == "wan")["wan_ip"] = "192.0.2.10"
    output = _table_output(_models(device, health, stat_sysinfo))
    octet = r"(?:25[0-5]|2[0-4]\d|1?\d?\d)"
    assert not re.search(rf"(?<![\d.]){octet}(?:\.{octet}){{3}}(?![\d.])", output)
    assert not re.search(r"(?i)(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}", output)
    assert not re.search(r"(?i)[0-9a-f]{1,4}::|(?:[0-9a-f]{1,4}:){3}", output)


def test_cli_speedtest_confirmed() -> None:
    action = AsyncMock()
    with patch("aiounifigw.cli.make_action_client", return_value=action):
        result = runner.invoke(app, ["speedtest", "--yes"])
    assert result.exit_code == 0
    action.run_speedtest.assert_awaited_once()


def test_cli_speedtest_aborts_without_yes() -> None:
    with patch("aiounifigw.cli.make_action_client") as m:
        result = runner.invoke(app, ["speedtest"], input="n\n")
    assert result.exit_code != 0
    m.assert_not_called()


# --- TLS trust for the developer tools, and the command that shows a fingerprint


def test_ssl_from_env_pins_when_a_fingerprint_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UNIFI_GW_CERT_FINGERPRINT", "aa:" * 31 + "aa")
    monkeypatch.delenv("UNIFI_GW_VERIFY_SSL", raising=False)
    assert isinstance(summary.ssl_from_env(), aiohttp.Fingerprint)


@pytest.mark.parametrize("value", ["1", "true", "YES", "on"])
def test_ssl_from_env_verifies_against_the_ca_store(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.delenv("UNIFI_GW_CERT_FINGERPRINT", raising=False)
    monkeypatch.setenv("UNIFI_GW_VERIFY_SSL", value)
    assert summary.ssl_from_env() is True


def test_ssl_from_env_defaults_to_unverified(monkeypatch: pytest.MonkeyPatch) -> None:
    """Documented rather than accidental: these are developer tools."""
    monkeypatch.delenv("UNIFI_GW_CERT_FINGERPRINT", raising=False)
    monkeypatch.delenv("UNIFI_GW_VERIFY_SSL", raising=False)
    assert summary.ssl_from_env() is False


def test_a_pinned_fingerprint_wins_over_ca_verification(monkeypatch: pytest.MonkeyPatch) -> None:
    """Both set is not ambiguous: the specific certificate is the stronger claim."""
    monkeypatch.setenv("UNIFI_GW_CERT_FINGERPRINT", "aa:" * 31 + "aa")
    monkeypatch.setenv("UNIFI_GW_VERIFY_SSL", "1")
    assert isinstance(summary.ssl_from_env(), aiohttp.Fingerprint)


async def test_the_cli_prints_the_fingerprint_it_tells_people_to_compare(
    tls_server: TlsServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The README sends people to this command, so it has to print the value.

    Against the generated certificate, what it prints must equal what the pinning
    path would accept — otherwise the instruction sends them to compare the wrong
    number.
    """
    monkeypatch.setenv("UNIFI_GW_HOST", "127.0.0.1")
    monkeypatch.setenv("UNIFI_GW_PORT", str(tls_server.port))
    # The command calls asyncio.run(), which cannot run inside this test's loop —
    # and a RuntimeError from that would look exactly like a failed connection.
    result = await asyncio.to_thread(CliRunner().invoke, app, ["fingerprint"])
    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == tls_server.fingerprint


async def test_the_cli_fingerprint_reports_an_unreachable_console(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("UNIFI_GW_HOST", "127.0.0.1")
    monkeypatch.setenv("UNIFI_GW_PORT", "9")
    result = await asyncio.to_thread(CliRunner().invoke, app, ["fingerprint"])
    assert result.exit_code == 1
    # Exit 1 must come from the unreachable console, not from a broken harness.
    assert "could not read the certificate" in result.output


def test_a_failing_command_reports_on_stderr_not_stdout(monkeypatch: pytest.MonkeyPatch) -> None:
    """README says `export VAR=$(unifi-gateway fingerprint)`.

    That idiom captures stdout and always exits 0, so an error printed to stdout
    would be exported as the fingerprint — and then pinned.
    """
    monkeypatch.setenv("UNIFI_GW_HOST", "127.0.0.1")
    monkeypatch.setenv("UNIFI_GW_PORT", "9")
    result = CliRunner().invoke(app, ["fingerprint"])
    assert result.exit_code == 1
    assert result.stdout.strip() == ""
    assert "could not read the certificate" in result.stderr


def test_an_unusable_pinned_fingerprint_is_named_not_traced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A malformed UNIFI_GW_CERT_FINGERPRINT is a user's typo, not a crash."""
    monkeypatch.setenv("UNIFI_GW_HOST", "127.0.0.1")
    monkeypatch.setenv("UNIFI_GW_APIKEY", "k")
    monkeypatch.setenv("UNIFI_GW_CERT_FINGERPRINT", "could not read the certificate")
    result = CliRunner().invoke(app, ["status"])
    assert result.exit_code == 1
    assert "not a hex fingerprint" in result.stderr
    assert "Traceback" not in result.stderr


def test_a_missing_host_is_named_not_traced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("UNIFI_GW_HOST", raising=False)
    result = CliRunner().invoke(app, ["fingerprint"])
    assert result.exit_code == 1
    assert "set UNIFI_GW_HOST" in result.stderr
