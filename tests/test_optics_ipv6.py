"""SFP optical readings and WAN IPv6 addresses from stat/device."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from aiounifigw import summary
from aiounifigw.models import Device

GLOBAL = "2001:db8:1:2::1234"
LINK_LOCAL = "fe80::1234"
FIELDS = ("rx_power", "tx_power", "temperature", "voltage", "current")
READINGS = {
    "sfp_rxpower": -10.45,
    "sfp_txpower": -6.14,
    "sfp_temperature": 63.34,
    "sfp_voltage": 3.29,
    "sfp_current": 7.5,
}


def _device(stat_device: dict[str, Any], *, port: dict[str, Any], **wan1: Any) -> Device:
    gw = copy.deepcopy(next(d for d in stat_device["data"] if d.get("type") == "udm"))
    next(p for p in gw["port_table"] if p["port_idx"] == 6).update(port)
    gw["wan1"].update(wan1)
    return Device.from_api(gw)


def _port(device: Device, idx: int) -> Any:
    return next(p for p in device.sfp_ports if p.port_idx == idx)


@pytest.mark.parametrize("as_type", [float, str], ids=["number", "string"])
def test_optics_are_read_as_numbers_or_strings(stat_device: dict[str, Any], as_type: type) -> None:
    device = _device(stat_device, port={k: as_type(v) for k, v in READINGS.items()})
    port = _port(device, 6)
    assert [getattr(port, f) for f in FIELDS] == [-10.45, -6.14, 63.34, 3.29, 7.5]


@pytest.mark.parametrize("bad", ["-inf", "inf", "nan", "n/a", "", None, True])
def test_a_reading_that_is_not_a_finite_number_is_none(
    stat_device: dict[str, Any], bad: Any
) -> None:
    port = _port(_device(stat_device, port=dict.fromkeys(READINGS, bad)), 6)
    assert [getattr(port, f) for f in FIELDS] == [None] * len(FIELDS)


def test_zero_is_a_reading(stat_device: dict[str, Any]) -> None:
    port = _port(_device(stat_device, port=dict.fromkeys(READINGS, 0)), 6)
    assert [getattr(port, f) for f in FIELDS] == [0.0] * len(FIELDS)


def test_a_dac_has_no_optics(stat_device: dict[str, Any]) -> None:
    port = _port(_device(stat_device, port={}), 7)
    assert [getattr(port, f) for f in FIELDS] == [None] * len(FIELDS)


def test_the_first_global_and_link_local_address_of_a_wan(stat_device: dict[str, Any]) -> None:
    addresses = ["junk", "fd00::1", LINK_LOCAL, GLOBAL, "2001:db8::2", "fe80::2"]
    wan = _device(stat_device, port={}, ipv6=addresses).wans[0]
    assert (wan.ipv6, wan.ipv6_link_local) == (GLOBAL, LINK_LOCAL)


@pytest.mark.parametrize("value", [None, [], "2001:db8::1", [5, None], ["fd00::1", "192.0.2.1"]])
def test_a_wan_without_such_addresses(stat_device: dict[str, Any], value: Any) -> None:
    wan = _device(stat_device, port={}, ipv6=value).wans[0]
    assert (wan.ipv6, wan.ipv6_link_local) == (None, None)


@pytest.mark.parametrize(
    "address", ["fd00::1", "fe80::1", "::1", "ff02::1", "::ffff:192.0.2.1", "text"]
)
def test_an_address_outside_global_unicast_is_not_the_global_one(
    stat_device: dict[str, Any], address: str
) -> None:
    assert _device(stat_device, port={}, ipv6=[address]).wans[0].ipv6 is None


def test_status_payload_reports_optics_and_no_addresses(stat_device: dict[str, Any]) -> None:
    device = _device(stat_device, port=READINGS, ipv6=[GLOBAL, LINK_LOCAL])
    payload = summary.status_payload(device, None, None)
    # like the IPv4 address and the MAC, never handed to the CLI or the MCP tool
    assert GLOBAL not in str(payload)
    assert LINK_LOCAL not in str(payload)
    port = next(p for p in payload["sfp_ports"] if p["port"] == 6)
    assert port["rx_power_dbm"] == -10.45
    assert port["tx_power_dbm"] == -6.14
    assert port["temperature_c"] == 63.34
    assert port["voltage_v"] == 3.29
    assert port["current_ma"] == 7.5
