"""Speedtest sensors of each WAN, from the gateway's speedtest history."""

from __future__ import annotations

import dataclasses
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from custom_components.unifi_gateway_rest import coordinator as coordinator_module
from custom_components.unifi_gateway_rest.aiounifigw import (
    Capabilities,
    GwApiError,
    Health,
    SpeedtestHistory,
)
from custom_components.unifi_gateway_rest.const import DOMAIN
from custom_components.unifi_gateway_rest.diagnostics import async_get_config_entry_diagnostics
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

_FX = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "network_11"
WITH = Capabilities(device=True, health=True, sysinfo=True, speedtest_history=True)
WITHOUT = Capabilities(device=True, health=True, sysinfo=True)
KEYS = ("download", "upload", "ping", "last_run")


def _history(only: str | None = None) -> SpeedtestHistory:
    rows = json.loads((_FX / "speedtest_history.json").read_text(encoding="utf-8"))["data"]
    history = SpeedtestHistory.from_api(
        {"data": [r for r in rows if only is None or r["wan_networkgroup"] == only]}
    )
    assert history is not None
    return history


def _with_run(health: Health, after_s: int = 0) -> Health:
    """The health answer of a gateway whose last speedtest ran *after_s* after T0."""
    run = dataclasses.replace(
        health.speedtest,
        download_mbps=777.0,
        last_run=datetime(2023, 11, 15, tzinfo=UTC) + timedelta(seconds=after_s),
    )
    return dataclasses.replace(health, speedtest=run)


async def _setup(
    hass: HomeAssistant, entry: MockConfigEntry, client: AsyncMock, caps: Capabilities
) -> None:
    entry.add_to_hass(hass)
    with patch.multiple(
        "custom_components.unifi_gateway_rest",
        GatewayClient=lambda *a, **k: client,
        probe=AsyncMock(return_value=caps),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


def _state(hass: HomeAssistant, entry: MockConfigEntry, key: str) -> Any:
    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.unique_id}_{key}")
    if entity_id is None:
        return None
    return hass.states.get(entity_id).state


async def _refresh(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    now = [1000.0]
    monkeypatch.setattr(coordinator_module.time, "monotonic", lambda: now[0])
    return now


async def test_each_wan_shows_its_own_run(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: AsyncMock,
    gateway_models: dict[str, Any],
) -> None:
    mock_client.get_speedtest_history = AsyncMock(return_value=_history())
    mock_client.get_health = AsyncMock(return_value=_with_run(gateway_models["health"]))
    await _setup(hass, config_entry, mock_client, WITH)

    assert _state(hass, config_entry, "wan_speedtest_download") == "935.0"
    assert _state(hass, config_entry, "wan_speedtest_upload") == "902.0"
    assert _state(hass, config_entry, "wan_speedtest_ping") == "3"
    assert _state(hass, config_entry, "wan_speedtest_last_run") == "2023-11-15T22:13:20+00:00"
    # the newest WAN2 row is all zeros: the older result stays, with its own time
    assert _state(hass, config_entry, "wan2_speedtest_download") == "320.0"
    assert _state(hass, config_entry, "wan2_speedtest_last_run") == "2023-11-15T22:14:25+00:00"
    # the gateway-wide sensors keep their ids and source
    assert _state(hass, config_entry, "speedtest_download") == "777.0"


async def test_a_wan_without_a_run_has_no_entity_until_it_has_one(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: AsyncMock,
    clock: list[float],
) -> None:
    mock_client.get_speedtest_history = AsyncMock(return_value=_history("WAN"))
    await _setup(hass, config_entry, mock_client, WITH)
    assert _state(hass, config_entry, "wan_speedtest_download") == "935.0"
    for key in KEYS:
        assert _state(hass, config_entry, f"wan2_speedtest_{key}") is None

    mock_client.get_speedtest_history = AsyncMock(return_value=_history())
    clock[0] += coordinator_module.SPEEDTEST_REFRESH_S
    await _refresh(hass, config_entry)
    assert _state(hass, config_entry, "wan2_speedtest_download") == "320.0"


async def test_the_history_is_read_on_a_new_result_and_otherwise_every_ten_minutes(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: AsyncMock,
    gateway_models: dict[str, Any],
    clock: list[float],
) -> None:
    mock_client.get_speedtest_history = AsyncMock(return_value=_history())
    mock_client.get_health = AsyncMock(return_value=_with_run(gateway_models["health"]))
    await _setup(hass, config_entry, mock_client, WITH)
    read = mock_client.get_speedtest_history
    assert read.await_count == 1

    clock[0] += coordinator_module.SPEEDTEST_REFRESH_S - 1
    await _refresh(hass, config_entry)
    assert read.await_count == 1
    clock[0] += 1
    await _refresh(hass, config_entry)
    assert read.await_count == 2

    mock_client.get_health = AsyncMock(return_value=_with_run(gateway_models["health"], 65))
    await _refresh(hass, config_entry)
    assert read.await_count == 3
    await _refresh(hass, config_entry)
    assert read.await_count == 3

    device = gateway_models["device"]
    mock_client.get_device = AsyncMock(
        return_value=dataclasses.replace(device, speedtest_ifname="eth0")
    )
    await _refresh(hass, config_entry)
    assert read.await_count == 4

    # a health read that fails is not a new result
    mock_client.get_health = AsyncMock(side_effect=GwApiError("busy"))
    await _refresh(hass, config_entry)
    assert read.await_count == 4


async def test_failed_reads_keep_the_last_result_for_a_while(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: AsyncMock,
    clock: list[float],
) -> None:
    mock_client.get_speedtest_history = AsyncMock(return_value=_history())
    await _setup(hass, config_entry, mock_client, WITH)

    mock_client.get_speedtest_history = AsyncMock(side_effect=GwApiError("busy"))
    clock[0] += coordinator_module.SPEEDTEST_REFRESH_S
    await _refresh(hass, config_entry)
    assert mock_client.get_speedtest_history.await_count == 1
    assert _state(hass, config_entry, "wan_speedtest_download") == "935.0"

    clock[0] = 1000.0 + coordinator_module.SPEEDTEST_STALE_S + 1
    await _refresh(hass, config_entry)
    assert _state(hass, config_entry, "wan_speedtest_download") == "unknown"
    assert _state(hass, config_entry, "cpu") == "20.0"

    mock_client.get_speedtest_history = AsyncMock(return_value=_history())
    await _refresh(hass, config_entry)
    assert _state(hass, config_entry, "wan_speedtest_download") == "935.0"


async def test_diagnostics_carry_the_results(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_client: AsyncMock
) -> None:
    mock_client.get_speedtest_history = AsyncMock(return_value=_history())
    await _setup(hass, config_entry, mock_client, WITH)
    report = await async_get_config_entry_diagnostics(hass, config_entry)
    assert report["capabilities"]["speedtest_history"] is True
    assert report["speedtests"]["WAN2"]["download_mbps"] == 320.0


async def test_no_history_no_wan_speedtest_sensors(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_client: AsyncMock
) -> None:
    await _setup(hass, config_entry, mock_client, WITHOUT)
    mock_client.get_speedtest_history.assert_not_awaited()
    for key in KEYS:
        assert _state(hass, config_entry, f"wan_speedtest_{key}") is None
