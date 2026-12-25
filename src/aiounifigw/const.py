"""Constants: endpoint paths, defaults, header names.

All telemetry is read from the *classic* UniFi Network application API
(``/proxy/network/api/s/<site>/stat/*``), which — unlike the newer API-key
"Integration API" (``/integration/v1``) — exposes the full per-WAN, speedtest,
temperature and SFP payload. The classic endpoint is reachable with *either* an
API key (``X-API-Key``) or a local-account session (CSRF + ``TOKEN`` cookie).
"""

from __future__ import annotations

from typing import Final

DEFAULT_PORT: Final = 443
DEFAULT_TIMEOUT: Final = 15
# TLS trust lives in .tls: a gateway's self-signed certificate is pinned by
# SHA-256 on first use rather than waved through. There is deliberately no
# "verification off" default here any more — see TlsMode.
DEFAULT_SITE: Final = "default"

# UniFi OS core
PATH_LOGIN: Final = "/api/auth/login"
PATH_SYSTEM: Final = "/api/system"  # console identity (mac/name/shortname)

# UniFi Network application (reverse-proxied), classic API. `{site}` is the
# internal site name (usually "default").
PATH_SITES: Final = "/proxy/network/api/self/sites"
PATH_STAT_DEVICE: Final = "/proxy/network/api/s/{site}/stat/device"
PATH_STAT_HEALTH: Final = "/proxy/network/api/s/{site}/stat/health"
PATH_STAT_SYSINFO: Final = "/proxy/network/api/s/{site}/stat/sysinfo"

# UniFi Network application v2 API: the site dashboard, read for the two widgets
# that carry per-WAN link quality and threat-detection state. `{window}` is the
# history window in seconds (see models.DASHBOARD_WINDOW_S).
PATH_DASHBOARD: Final = (
    "/proxy/network/v2/api/site/{site}/aggregated-dashboard"
    "?historySeconds={window}&widgets=wan_activity,cybersecure"
)

# UniFi Network application v2 API: the speedtest history, every run of every
# WAN. `stat/health` only keeps the last run of the whole gateway.
PATH_SPEEDTEST_HISTORY: Final = "/proxy/network/v2/api/site/{site}/speedtest"

# UniFi Network application v2 API: the system log. Searched with a POST whose
# body is the query (time window, page, categories); it changes nothing.
PATH_SYSTEM_LOG: Final = "/proxy/network/v2/api/site/{site}/system-log/all"

# System-log categories reported as gateway events. Client connections, roams and
# disconnects (``CLIENT_DEVICES``) are left out: the official `unifi`
# integration tracks clients, and they are most of the log.
SYSTEM_LOG_CATEGORIES: Final = (
    "INTERNET_AND_WAN",
    "POWER",
    "AUDIT",
    "SECURITY",
    "UNIFI_DEVICES",
    "SOFTWARE_UPDATES",
    "UNIFI_ETHERNET_PORTS",
    "VPN",
)

# Write / action endpoint (devmgr command channel). Payloads follow the
# well-established UniFi controller convention; they are NOT triggered during
# read-only operation and require a write-capable auth (session, or a
# write-scoped API key).
PATH_CMD_DEVMGR: Final = "/proxy/network/api/s/{site}/cmd/devmgr"

# Device `type` values that identify a UniFi OS gateway/console in /stat/device.
GATEWAY_TYPES: Final = frozenset({"ugw", "uxg", "ucg", "udm"})

HEADER_API_KEY: Final = "X-API-Key"
HEADER_CSRF: Final = "X-CSRF-Token"
HEADER_CSRF_UPDATED: Final = "X-Updated-CSRF-Token"
COOKIE_TOKEN: Final = "TOKEN"
