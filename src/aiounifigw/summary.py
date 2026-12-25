"""Dependency-light helpers shared by the CLI and MCP server.

No third-party imports beyond aiohttp — so importing this never pulls in the
optional ``cli`` (typer/rich) or ``mcp`` extras.
"""

from __future__ import annotations

import os
from typing import Any

import aiohttp

from .actions import GatewayActionClient
from .auth import AbstractAuth, ApiKeyAuth, SessionAuth
from .client import GatewayClient
from .const import DEFAULT_PORT, DEFAULT_SITE
from .models import Device, Health, SpeedtestHistory, SpeedtestRun, SysInfo
from .tls import TlsMode, ssl_param


def env_host() -> str:
    host = os.environ.get("UNIFI_GW_HOST")
    if not host:
        raise ValueError("set UNIFI_GW_HOST")
    return host


def env_auth() -> AbstractAuth:
    key = os.environ.get("UNIFI_GW_APIKEY")
    if key:
        return ApiKeyAuth(key)
    user, password = os.environ.get("UNIFI_GW_USER"), os.environ.get("UNIFI_GW_PASS")
    if user and password:
        return SessionAuth(user, password)
    raise ValueError("set UNIFI_GW_APIKEY, or UNIFI_GW_USER + UNIFI_GW_PASS")


def env_site() -> str:
    return os.environ.get("UNIFI_GW_SITE", DEFAULT_SITE)


def env_port() -> int:
    raw = os.environ.get("UNIFI_GW_PORT")
    return int(raw) if raw else DEFAULT_PORT


def ssl_from_env() -> bool | aiohttp.Fingerprint:
    """TLS trust for the command-line tools, read from the environment.

    ``UNIFI_GW_CERT_FINGERPRINT`` pins that SHA-256; ``UNIFI_GW_VERIFY_SSL=1``
    verifies against the CA store; with neither set the connection is
    **unverified**, which is the historical behaviour of these developer tools
    against local hardware and is why it is documented rather than assumed. Home
    Assistant does not take this path — it stores a pinned fingerprint per entry.

    Lives here rather than in ``tls.py`` because ``tls.py`` is vendored into the
    Home Assistant integration, which must never read process environment; this
    module is the command-line layer and is excluded from that copy.
    """
    fingerprint = os.environ.get("UNIFI_GW_CERT_FINGERPRINT")
    if fingerprint:
        return ssl_param(TlsMode.FINGERPRINT, fingerprint)
    if os.environ.get("UNIFI_GW_VERIFY_SSL", "").lower() in ("1", "true", "yes", "on"):
        return ssl_param(TlsMode.CA)
    return ssl_param(TlsMode.INSECURE)


def make_client(session: aiohttp.ClientSession) -> GatewayClient:
    return GatewayClient(
        session,
        env_host(),
        env_auth(),
        site=env_site(),
        port=env_port(),
        ssl=ssl_from_env(),
    )


def make_action_client(session: aiohttp.ClientSession) -> GatewayActionClient:
    return GatewayActionClient(
        session,
        env_host(),
        env_auth(),
        site=env_site(),
        port=env_port(),
        ssl=ssl_from_env(),
    )


async def read_all(
    client: GatewayClient,
) -> tuple[Device, Health | None, SysInfo | None, SpeedtestHistory | None]:
    """Read device + (best-effort) health + sysinfo + speedtest history."""
    device = await client.get_device()
    health: Health | None
    sysinfo: SysInfo | None
    try:
        health = await client.get_health()
    except Exception:
        health = None
    try:
        sysinfo = await client.get_sysinfo()
    except Exception:
        sysinfo = None
    history: SpeedtestHistory | None
    try:
        history = await client.get_speedtest_history()
    except Exception:
        history = None
    return device, health, sysinfo, history


def _run_payload(run: SpeedtestRun | None) -> dict[str, Any] | None:
    if run is None:
        return None
    return {
        "download_mbps": run.download_mbps,
        "upload_mbps": run.upload_mbps,
        "ping_ms": run.ping_ms,
        "time": run.time.isoformat(),
    }


def status_payload(
    device: Device,
    health: Health | None,
    sysinfo: SysInfo | None,
    history: SpeedtestHistory | None = None,
) -> dict[str, Any]:
    """Assemble a machine-readable gateway/WAN/internet status dict."""
    active = device.active_wan
    speedtests = history.latest_by_wan(device.wans) if history else {}
    return {
        "console": {
            "model": device.model,
            "name": device.name,
            "firmware": device.firmware_version,
            "network_version": sysinfo.netapp_version if sysinfo else None,
            "online": device.online,
            "cpu_percent": device.cpu_percent,
            "memory_percent": device.memory_percent,
            "loadavg": [device.loadavg_1, device.loadavg_5, device.loadavg_15],
            "temperatures": {t.name: t.value for t in device.temperatures},
            "clients": device.num_clients,
            "overheating": device.overheating,
            "update_available": sysinfo.update_available if sysinfo else None,
        },
        "internet": {
            "up": health.internet_up if health else None,
            "isp": health.isp.name if health else None,
            "asn": health.isp.asn_label if health else None,
            "latency_ms": health.internet_latency_ms if health else None,
            "speedtest": {
                "status": health.speedtest.status if health else None,
                "download_mbps": health.speedtest.download_mbps if health else None,
                "upload_mbps": health.speedtest.upload_mbps if health else None,
                "ping_ms": health.speedtest.ping_ms if health else None,
            },
        },
        "active_wan": active.id if active else None,
        "failover_active": device.failover_active,
        "wans": [
            {
                "id": w.id,
                "up": w.up,
                "active": w.is_active,
                "media": w.media,
                "speed_mbps": w.speed,
                "latency_ms": w.latency_ms,
                "availability": w.availability,
                "speedtest": _run_payload(speedtests.get(w.id)),
            }
            for w in device.wans
        ],
        "sfp_ports": [
            {
                "port": p.port_idx,
                "vendor": p.vendor,
                "part": p.part,
                "problem": p.has_problem,
                "rx_power_dbm": p.rx_power,
                "tx_power_dbm": p.tx_power,
                "temperature_c": p.temperature,
                "voltage_v": p.voltage,
                "current_ma": p.current,
            }
            for p in device.sfp_ports
        ],
    }
