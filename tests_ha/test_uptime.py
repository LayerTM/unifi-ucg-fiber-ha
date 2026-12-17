"""The uptime sensors report one boot time per boot, not one per poll."""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from custom_components.unifi_gateway_rest.aiounifigw import Device, models
from custom_components.unifi_gateway_rest.const import DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from .test_coordinator import Capabilities, _setup

_PAYLOAD = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "stat_device.json"
_RAW = next(
    d for d in json.loads(_PAYLOAD.read_text(encoding="utf-8"))["data"] if d.get("type") == "udm"
)

_START = 2_000_000.0


def _device(uptime: int) -> Device:
    """The fixture gateway, with the device and both WANs up for *uptime* seconds."""
    raw = copy.deepcopy(_RAW)
    raw["uptime"] = uptime
    for stats in raw["uptime_stats"].values():
        stats["uptime"] = uptime
    return Device.from_api(raw)


async def test_boot_time_survives_request_jitter_and_follows_a_reboot(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = _START
    monkeypatch.setattr(models, "_now", lambda: now)
    mock_client.get_device = AsyncMock(return_value=_device(86_400))
    # The per-WAN uptime sensors are disabled by default; registering them first
    # enables them on every Home Assistant version under test.
    for wan in ("wan", "wan2"):
        er.async_get(hass).async_get_or_create(
            "sensor", DOMAIN, f"{config_entry.unique_id}_{wan}_uptime"
        )
    await _setup(hass, config_entry, mock_client, Capabilities(True, True, True))
    coordinator = config_entry.runtime_data.coordinator
    registry = er.async_get(hass)
    ids = [
        entry.entity_id
        for entry in er.async_entries_for_config_entry(registry, config_entry.entry_id)
        if entry.translation_key in ("uptime", "wan_uptime")
    ]
    assert len(ids) == 3  # the gateway and its two WANs

    def shown() -> set[str]:
        return {hass.states.get(entity_id).state for entity_id in ids}

    boot = datetime.fromtimestamp(_START - 86_400, tz=UTC)
    assert shown() == {boot.isoformat()}

    # (seconds since the first poll, uptime the gateway reports)
    for elapsed, uptime in ((1.0, 86_401), (1.4, 86_401), (3.4, 86_401), (4.4, 86_406)):
        now = _START + elapsed
        mock_client.get_device.return_value = _device(uptime)
        await coordinator.async_refresh()
        assert shown() == {boot.isoformat()}, (elapsed, uptime)

    now = _START + 600.0
    mock_client.get_device.return_value = _device(120)
    await coordinator.async_refresh()
    rebooted = boot + timedelta(seconds=86_400 + 600 - 120)
    assert shown() == {rebooted.isoformat()}


async def test_boot_time_survives_the_gateways_thirty_second_uptime_step(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The gateway reports uptime in steps of about 30 s, so a boot time wanders by that much.

    One poll that reads a stale value and the next a fresh one differ by the whole
    step plus the request time, which is more than 30 s. Anything within twice the
    step is the same boot; a real restart moves it by the previous uptime.
    """
    now = _START
    monkeypatch.setattr(models, "_now", lambda: now)
    mock_client.get_device = AsyncMock(return_value=_device(86_400))
    await _setup(hass, config_entry, mock_client, Capabilities(True, True, True))
    coordinator = config_entry.runtime_data.coordinator
    entity_id = next(
        entry.entity_id
        for entry in er.async_entries_for_config_entry(er.async_get(hass), config_entry.entry_id)
        if entry.translation_key == "uptime"
    )
    boot = datetime.fromtimestamp(_START - 86_400, tz=UTC)
    assert hass.states.get(entity_id).state == boot.isoformat()

    # a stale first read followed by a fresh one: 30.4 s apart
    now = _START + 30.4
    mock_client.get_device.return_value = _device(86_400)
    await coordinator.async_refresh()
    assert hass.states.get(entity_id).state == boot.isoformat()

    # a restart 90 s later is a new boot, never absorbed as noise
    now = _START + 120.0
    mock_client.get_device.return_value = _device(10)
    await coordinator.async_refresh()
    moved = datetime.fromtimestamp(_START + 120.0 - 10, tz=UTC)
    assert hass.states.get(entity_id).state == moved.isoformat()
