"""SFP optics and WAN IPv6 entities: created when reported, never otherwise."""

from __future__ import annotations

import dataclasses
import json
from typing import Any
from unittest.mock import AsyncMock, patch

from custom_components.unifi_gateway_rest.aiounifigw import Capabilities, Device
from custom_components.unifi_gateway_rest.const import DOMAIN
from custom_components.unifi_gateway_rest.diagnostics import async_get_config_entry_diagnostics
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

CAPS = Capabilities(device=True, health=True, sysinfo=True)
GLOBAL = "2001:db8:1:2::1234"
LINK_LOCAL = "fe80::1234"
OPTICS = ("rx_power", "tx_power", "temperature", "voltage", "current")


def _with_readings(device: Device) -> Device:
    return dataclasses.replace(
        device,
        wans=(
            dataclasses.replace(device.wans[0], ipv6=GLOBAL, ipv6_link_local=LINK_LOCAL),
            *device.wans[1:],
        ),
        sfp_ports=tuple(
            dataclasses.replace(
                p, rx_power=-10.45, tx_power=-6.14, temperature=0.0, voltage=3.29, current=7.5
            )
            if p.port_idx == 6
            else p
            for p in device.sfp_ports
        ),
    )


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, client: AsyncMock) -> None:
    entry.add_to_hass(hass)
    with patch.multiple(
        "custom_components.unifi_gateway_rest",
        GatewayClient=lambda *a, **k: client,
        probe=AsyncMock(return_value=CAPS),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


def _entity(hass: HomeAssistant, entry: MockConfigEntry, key: str) -> Any:
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.unique_id}_{key}")
    return registry.async_get(entity_id) if entity_id else None


async def _refresh(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()


async def test_entities_appear_with_the_readings(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: AsyncMock,
    gateway_models: dict[str, Any],
) -> None:
    await _setup(hass, config_entry, mock_client)
    # a DAC, an empty cage and link-less IPv6 give nothing
    for key in [f"sfp{port}_{field}" for port in (6, 7) for field in OPTICS]:
        assert _entity(hass, config_entry, key) is None
    assert _entity(hass, config_entry, "wan_ipv6") is None
    assert _entity(hass, config_entry, "wan_ipv6_link_local") is None

    reported = _with_readings(gateway_models["device"])
    mock_client.get_device = AsyncMock(return_value=reported)
    await _refresh(hass, config_entry)

    for field in ("rx_power", "tx_power", "temperature"):
        entry = _entity(hass, config_entry, f"sfp6_{field}")
        assert entry.disabled_by is None
    assert hass.states.get(_entity(hass, config_entry, "sfp6_rx_power").entity_id).state == (
        "-10.45"
    )
    assert hass.states.get(_entity(hass, config_entry, "sfp6_temperature").entity_id).state == (
        "0.0"
    )
    for key in ("sfp6_voltage", "sfp6_current", "wan_ipv6", "wan_ipv6_link_local"):
        assert _entity(hass, config_entry, key).disabled_by is not None
    for field in OPTICS:
        assert _entity(hass, config_entry, f"sfp7_{field}") is None
    assert _entity(hass, config_entry, "wan2_ipv6") is None

    # the module is swapped for a DAC: unavailable, not a stale or zero value
    mock_client.get_device = AsyncMock(return_value=gateway_models["device"])
    await _refresh(hass, config_entry)
    state = hass.states.get(_entity(hass, config_entry, "sfp6_rx_power").entity_id)
    assert state.state == "unavailable"


async def test_diagnostics_hide_the_addresses(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: AsyncMock,
    gateway_models: dict[str, Any],
) -> None:
    mock_client.get_device = AsyncMock(return_value=_with_readings(gateway_models["device"]))
    await _setup(hass, config_entry, mock_client)
    blob = json.dumps(await async_get_config_entry_diagnostics(hass, config_entry))
    assert GLOBAL not in blob
    assert LINK_LOCAL not in blob
    assert "-10.45" in blob
