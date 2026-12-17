"""The console's own auto-backup schedule, read from the full /api/system payload."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from custom_components.unifi_gateway_rest import coordinator as coordinator_module
from custom_components.unifi_gateway_rest.aiounifigw import (
    Capabilities,
    GwApiError,
    SystemIdentity,
)
from custom_components.unifi_gateway_rest.const import AUTH_PASSWORD, CONF_AUTH_METHOD, DOMAIN
from homeassistant.const import CONF_API_KEY, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

_FX = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "network_11"
WITH_BACKUP = Capabilities(device=True, health=True, sysinfo=True, console_backup=True)
WITHOUT_BACKUP = Capabilities(device=True, health=True, sysinfo=True)


def _identity(name: str) -> SystemIdentity:
    return SystemIdentity.from_api(json.loads((_FX / name).read_text(encoding="utf-8")))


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


def _state(hass: HomeAssistant, entry: MockConfigEntry, platform: str, key: str) -> Any:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{entry.unique_id}_{key}")
    if entity_id is None:
        return None
    return hass.states.get(entity_id).state


async def test_console_backup_entities(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_client: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [1000.0]
    monkeypatch.setattr(coordinator_module.time, "monotonic", lambda: clock[0])
    mock_client.get_identity = AsyncMock(return_value=_identity("api_system_session.json"))
    await _setup(hass, config_entry, mock_client, WITH_BACKUP)

    assert _state(hass, config_entry, "binary_sensor", "console_auto_backup") == "on"
    assert _state(hass, config_entry, "sensor", "console_backup_frequency") == "weekly"
    assert mock_client.get_identity.await_count == 1

    coordinator = config_entry.runtime_data.coordinator
    clock[0] += coordinator_module.BACKUP_REFRESH_S - 1
    await coordinator.async_refresh()
    assert mock_client.get_identity.await_count == 1  # a setting: not re-read every poll

    clock[0] += 1
    good = mock_client.get_identity
    mock_client.get_identity = AsyncMock(side_effect=coordinator_module.GwApiError("busy"))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    # a failed read keeps the last schedule for a while
    assert _state(hass, config_entry, "sensor", "console_backup_frequency") == "weekly"
    assert mock_client.get_identity.await_count == 1

    # still failing more than BACKUP_STALE_S after the last good read: unavailable, not stale
    clock[0] = 1000.0 + coordinator_module.BACKUP_STALE_S + 1
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, config_entry, "sensor", "console_backup_frequency") == "unavailable"
    assert _state(hass, config_entry, "binary_sensor", "console_auto_backup") == "unavailable"
    assert _state(hass, config_entry, "sensor", "cpu") == "20.0"  # the rest is unaffected

    # a read succeeds again: back
    mock_client.get_identity = good
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, config_entry, "sensor", "console_backup_frequency") == "weekly"
    assert _state(hass, config_entry, "binary_sensor", "console_auto_backup") == "on"


async def test_no_console_backup_entities_without_the_schedule(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_client: AsyncMock
) -> None:
    await _setup(hass, config_entry, mock_client, WITHOUT_BACKUP)
    assert _state(hass, config_entry, "binary_sensor", "console_auto_backup") is None
    assert _state(hass, config_entry, "sensor", "console_backup_frequency") is None
    mock_client.get_identity.assert_not_called()


async def test_console_backup_entities_are_removed_when_the_schedule_is_no_longer_offered(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_client: AsyncMock
) -> None:
    """Switching an entry from a local account to an API key leaves them behind otherwise.

    Only a console administrator's session receives the schedule, so after the
    change the platforms stop describing the two entities and the registry
    keeps them on the device page, permanently unavailable.
    """
    config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    stale = [
        registry.async_get_or_create(
            platform,
            DOMAIN,
            f"{config_entry.unique_id}_{key}",
            config_entry=config_entry,
        )
        for platform, key in (
            ("binary_sensor", "console_auto_backup"),
            ("sensor", "console_backup_frequency"),
        )
    ]
    await _setup(hass, config_entry, mock_client, WITHOUT_BACKUP)

    assert all(registry.async_get(entry.entity_id) is None for entry in stale)
    # the rest of the same platforms is untouched
    assert _state(hass, config_entry, "sensor", "cpu") == "20.0"


async def test_console_backup_entities_survive_a_failed_read_of_the_schedule(
    hass: HomeAssistant, config_entry: MockConfigEntry, mock_client: AsyncMock
) -> None:
    """A session entry keeps them when the console answers 500 at setup.

    The probe reads that as "no schedule offered", exactly as it reads an API
    key. Only the entry's auth method is a fact that cannot flicker, so a
    failed read at a reload must leave the registry as it was: before, the
    entities were merely unavailable until the next reload.
    """
    session_entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=config_entry.unique_id,
        title=config_entry.title,
        data={
            **{k: v for k, v in config_entry.data.items() if k != CONF_API_KEY},
            CONF_AUTH_METHOD: AUTH_PASSWORD,
            CONF_USERNAME: "admin",
            CONF_PASSWORD: "secret",
        },
    )
    session_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    kept = [
        registry.async_get_or_create(
            platform,
            DOMAIN,
            f"{session_entry.unique_id}_{key}",
            config_entry=session_entry,
        )
        for platform, key in (
            ("binary_sensor", "console_auto_backup"),
            ("sensor", "console_backup_frequency"),
        )
    ]
    mock_client.get_identity = AsyncMock(side_effect=GwApiError("HTTP 500"))
    with patch("custom_components.unifi_gateway_rest.GatewayClient", lambda *a, **k: mock_client):
        assert await hass.config_entries.async_setup(session_entry.entry_id)
        await hass.async_block_till_done()

    assert session_entry.runtime_data.coordinator.capabilities.console_backup is False
    assert all(registry.async_get(entry.entity_id) is not None for entry in kept)


def test_the_pruned_suffixes_are_the_entities_the_platforms_describe() -> None:
    from custom_components.unifi_gateway_rest.binary_sensor import CONSOLE_BACKUP_BINARY_SENSORS
    from custom_components.unifi_gateway_rest.const import CAPABILITY_GATED_UNIQUE_ID_SUFFIXES
    from custom_components.unifi_gateway_rest.sensor import CONSOLE_BACKUP_SENSORS

    described = {d.key for d in (*CONSOLE_BACKUP_BINARY_SENSORS, *CONSOLE_BACKUP_SENSORS)}
    assert {s.removeprefix("_") for s in CAPABILITY_GATED_UNIQUE_ID_SUFFIXES["console_backup"]} == (
        described
    )
