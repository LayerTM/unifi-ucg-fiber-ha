"""Data update coordinator for the UniFi Gateway integration."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .aiounifigw import (
    Capabilities,
    ConsoleBackup,
    Dashboard,
    Device,
    GatewayClient,
    GwApiError,
    GwAuthError,
    GwCapabilityError,
    GwCertificateMismatch,
    GwConnectionError,
    Health,
    SpeedtestHistory,
    SpeedtestRun,
    SysInfo,
    SystemLogCursor,
    SystemLogEntry,
)
from .const import DOMAIN
from .issues import clear_cert_mismatch, raise_cert_mismatch

_LOGGER = logging.getLogger(__name__)

# The console's backup schedule is a setting, and the full /api/system payload
# that carries it is large: it is read every ten minutes, not every poll.
BACKUP_REFRESH_S = 600
# The schedule shown is at most this old: past it, after failed reads, the
# schedule is reported as unknown (its entities unavailable) until a read succeeds.
BACKUP_STALE_S = 3 * BACKUP_REFRESH_S
# The speedtest history (about 30 KB) is read when the gateway reports a new run,
# and otherwise every ten minutes; after failed reads it is unknown past half an hour.
SPEEDTEST_REFRESH_S = 600
SPEEDTEST_STALE_S = 3 * SPEEDTEST_REFRESH_S


@dataclass(slots=True)
class GwData:
    """Snapshot of everything the coordinator fetches each cycle."""

    device: Device
    health: Health | None
    sysinfo: SysInfo | None
    dashboard: Dashboard | None = None
    console_backup: ConsoleBackup | None = None
    speedtests: dict[str, SpeedtestRun] = field(default_factory=dict)
    """The newest speedtest run of each WAN that has one, by WAN id."""
    new_log_entries: tuple[SystemLogEntry, ...] = ()
    """System-log entries first seen in this update, oldest first."""
    boot_time: datetime | None = None
    """When the gateway booted; steady from poll to poll (see `_steady`)."""
    wan_boot_times: dict[str, datetime | None] = field(default_factory=dict)
    """When each WAN link came up, by WAN id; steady like `boot_time`."""


# A boot time is "now minus the reported uptime", with the uptime in whole seconds
# and read a request's duration ago, so it wanders by seconds between polls. A
# real restart or link reset moves it by the whole previous uptime plus the
# outage. The gateway also refreshes its uptime only in steps of about 30 s, so a
# stale read followed by a fresh one differ by more than 30 s. Twice the step is
# above that noise and still far below a restart.
BOOT_TIME_TOLERANCE = timedelta(seconds=60)


def _steady(previous: datetime | None, current: datetime | None) -> datetime | None:
    """Keep *previous* while *current* is only measurement noise away from it."""
    if previous is None or current is None:
        return current
    return previous if abs(current - previous) <= BOOT_TIME_TOLERANCE else current


class GatewayDataUpdateCoordinator(DataUpdateCoordinator[GwData]):
    """Polls the UniFi Network REST API and exposes typed models."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: GatewayClient,
        capabilities: Capabilities,
        scan_interval: int,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=scan_interval),
        )
        self.client = client
        self.capabilities = capabilities
        self._log_cursor = SystemLogCursor()
        self._backup: ConsoleBackup | None = None
        self._backup_read_at: float | None = None
        self._speedtests: SpeedtestHistory | None = None
        self._speedtests_read_at: float | None = None
        self._speedtest_marker: tuple[datetime | None, str] = (None, "")
        """Last-run time and interface the gateway reported at the last read."""
        self.hub_device_id: str | None = None
        """Device-registry id of the hub, set by `async_setup_entry` before the
        platforms load. Sub-devices point at it (see `entity.hub_link`)."""

    async def _optional[T](self, call: Callable[[], Awaitable[T]]) -> T | None:
        """Run a supplementary fetch, degrading to None when the console refuses it.

        Only the core device read decides re-authentication. A supplementary read
        (health, sysinfo, dashboard, system log, console identity) runs after that
        read has succeeded with the same credential, so a 401 here means this one
        endpoint refuses it, not that the credential is wrong: like a scope denial
        or an API error, the field
        degrades to None and the core telemetry stays available. A connection
        error still propagates, so the update is retried.
        """
        try:
            return await call()
        except (GwCapabilityError, GwApiError, GwAuthError) as err:
            _LOGGER.debug("supplementary read unavailable, its entities show unknown: %s", err)
            return None

    async def _async_update_data(self) -> GwData:
        try:
            device = await self.client.get_device()
            # Derived here, right after the read, so the other requests' duration
            # does not count as uptime.
            boot_time = device.uptime_since
            wan_boot_times = {wan.id: wan.uptime_since for wan in device.wans}
            caps = self.capabilities
            start_ms, end_ms = self._log_cursor.window(int(time.time() * 1000))
            backup_due = caps.console_backup and (
                self._backup_read_at is None
                or time.monotonic() - self._backup_read_at >= BACKUP_REFRESH_S
            )
            health, sysinfo, dashboard, log, identity = await asyncio.gather(
                self._optional(self.client.get_health) if caps.health else _none(),
                self._optional(self.client.get_sysinfo) if caps.sysinfo else _none(),
                self._optional(self.client.get_dashboard) if caps.dashboard else _none(),
                self._optional(lambda: self.client.get_system_log_window(start_ms, end_ms))
                if caps.system_log
                else _none(),
                self._optional(self.client.get_identity) if backup_due else _none(),
            )
            # After health and device, which say whether there is a new run.
            marker = (
                health.speedtest.last_run if health else self._speedtest_marker[0],
                device.speedtest_ifname,
            )
            if caps.speedtest_history and (
                self._speedtests_read_at is None
                or marker != self._speedtest_marker
                or time.monotonic() - self._speedtests_read_at >= SPEEDTEST_REFRESH_S
            ):
                history = await self._optional(self.client.get_speedtest_history)
                # A failed read keeps the last results; the next poll tries again.
                if history is not None:
                    self._speedtests = history
                    self._speedtests_read_at = time.monotonic()
                    self._speedtest_marker = marker
        except GwAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except GwCertificateMismatch as err:
            # Must precede GwConnectionError, its base class. A certificate that
            # changes while the integration is running is the same event as one
            # that changes before setup, and it has to reach the user the same
            # way: as a repair naming both fingerprints. Left to the branch
            # below it becomes an ordinary UpdateFailed, and the entities simply
            # go unavailable with the reason buried in the log.
            if self.config_entry is not None:
                raise_cert_mismatch(self.hass, self.config_entry, err)
            raise UpdateFailed(str(err)) from err
        except (GwConnectionError, GwApiError) as err:
            raise UpdateFailed(str(err)) from err
        # Symmetric with raising it above. Without this the repair outlives the
        # condition: the gateway recovers, the entities come back, and a scary
        # notification stays on a healthy system — offering to pin a certificate
        # that is no longer served.
        if self.config_entry is not None:
            clear_cert_mismatch(self.hass, self.config_entry)
        new_entries = self._log_cursor.advance(log) if log is not None else ()
        # A failed read keeps the last schedule for a while; the next poll tries again.
        if backup_due and identity is not None:
            self._backup = identity.backup
            self._backup_read_at = time.monotonic()
        backup_fresh = (
            self._backup_read_at is not None
            and time.monotonic() - self._backup_read_at <= BACKUP_STALE_S
        )
        speedtests: dict[str, SpeedtestRun] = {}
        if (
            self._speedtests is not None
            and self._speedtests_read_at is not None
            and time.monotonic() - self._speedtests_read_at <= SPEEDTEST_STALE_S
        ):
            speedtests = self._speedtests.latest_by_wan(device.wans)
        previous: GwData | None = self.data
        return GwData(
            device=device,
            health=health,
            sysinfo=sysinfo,
            dashboard=dashboard,
            console_backup=self._backup if backup_fresh else None,
            speedtests=speedtests,
            new_log_entries=new_entries,
            boot_time=_steady(previous.boot_time if previous else None, boot_time),
            wan_boot_times={
                wan_id: _steady(previous.wan_boot_times.get(wan_id) if previous else None, since)
                for wan_id, since in wan_boot_times.items()
            },
        )


async def _none() -> None:
    """Awaitable that resolves to None (for disabled optional fetches)."""
    return None
