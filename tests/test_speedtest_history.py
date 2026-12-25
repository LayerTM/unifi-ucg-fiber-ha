"""The v2 speedtest history: every run of every WAN, newest result per uplink."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from _fake import FakeSession
from aiounifigw import ApiKeyAuth, GatewayClient, GwApiError, probe
from aiounifigw.models import Device, SpeedtestHistory

_FX = Path(__file__).parent / "fixtures" / "network_11"
URL = "https://gw.local/proxy/network/v2/api/site/default/speedtest"
DAY_MS = 86_400_000
T0 = 1_700_000_000_000


def _load(name: str) -> Any:
    return json.loads((_FX / name).read_text(encoding="utf-8"))


def _row(group: str, ifname: str, time_ms: Any, **over: Any) -> dict[str, Any]:
    row = {
        "wan_networkgroup": group,
        "interface_name": ifname,
        "time": time_ms,
        "download_mbps": 100,
        "upload_mbps": 50,
        "latency_ms": 9,
    }
    row.update(over)
    return row


def _at(time_ms: int) -> datetime:
    return datetime.fromtimestamp(time_ms / 1000, tz=UTC)


@pytest.fixture
def device() -> Device:
    data = _load("stat_device.json")["data"]
    return Device.from_api(next(d for d in data if d.get("type") == "udm"))


def _latest(payload: Any, device: Device) -> dict[str, Any]:
    history = SpeedtestHistory.from_api(payload)
    assert history is not None
    return history.latest_by_wan(device.wans)


def test_each_wan_gets_its_own_newest_run(device: Device) -> None:
    latest = _latest(_load("speedtest_history.json"), device)
    assert set(latest) == {"WAN", "WAN2"}
    assert latest["WAN"].download_mbps == 935
    assert latest["WAN"].upload_mbps == 902
    assert latest["WAN"].ping_ms == 3
    assert latest["WAN"].time == _at(T0 + DAY_MS)


def test_a_zero_row_is_skipped_and_the_older_good_run_keeps_its_time(device: Device) -> None:
    latest = _latest(_load("speedtest_history.json"), device)
    assert latest["WAN2"].download_mbps == 320
    assert latest["WAN2"].time == _at(T0 + DAY_MS + 65_000)


@pytest.mark.parametrize("field", ["download_mbps", "upload_mbps", "latency_ms", "time"])
@pytest.mark.parametrize("bad", [0, -1, None, "n/a", "nan", "inf", True])
def test_a_row_without_a_real_value_is_skipped(device: Device, field: str, bad: Any) -> None:
    good = _row("WAN", "eth0", T0)
    newer = _row("WAN", "eth0", T0 + DAY_MS, **{"download_mbps": 200})
    newer[field] = bad
    assert _latest({"data": [good, newer]}, device)["WAN"].download_mbps == 100


def test_order_in_the_answer_does_not_matter(device: Device) -> None:
    rows = [_row("WAN", "eth0", T0 + DAY_MS, download_mbps=2), _row("WAN", "eth0", T0)]
    assert _latest({"data": rows}, device)["WAN"].download_mbps == 2


@pytest.mark.parametrize(
    "shape",
    [lambda rows: {"data": rows}, lambda rows: [{"data": rows}], lambda rows: rows],
    ids=["object", "list-of-objects", "rows"],
)
def test_every_known_answer_shape(device: Device, shape: Any) -> None:
    assert set(_latest(shape([_row("WAN", "eth0", T0)]), device)) == {"WAN"}


@pytest.mark.parametrize("payload", [None, "html", {}, {"data": "x"}, [1]])
def test_an_answer_of_another_shape_is_not_a_history(payload: Any) -> None:
    assert SpeedtestHistory.from_api(payload) is None


def test_a_row_is_matched_by_group_then_interface(device: Device) -> None:
    rows = [
        _row("WAN2", "eth0", T0, download_mbps=1),  # the group wins over the interface
        _row("", "eth0", T0, download_mbps=2),  # no known group: the interface
        _row("WAN9", "eth9", T0 + DAY_MS, download_mbps=3),  # neither: ignored
    ]
    latest = _latest({"data": rows}, device)
    assert {wan: run.download_mbps for wan, run in latest.items()} == {"WAN": 2, "WAN2": 1}


def _client(session: FakeSession) -> GatewayClient:
    return GatewayClient(session, "gw.local", ApiKeyAuth("k"), ssl=False)  # type: ignore[arg-type]


async def test_client_reads_the_history() -> None:
    session = FakeSession()
    session.add("GET", URL, payload=_load("speedtest_history.json"))
    history = await _client(session).get_speedtest_history()
    assert len(history.runs) == 4  # the zero row is not a run


async def test_client_rejects_an_answer_without_rows() -> None:
    session = FakeSession()
    session.add("GET", URL, payload={"meta": {}})
    with pytest.raises(GwApiError):
        await _client(session).get_speedtest_history()


@pytest.mark.parametrize(
    ("answer", "offered"),
    [
        ({"payload": {"data": []}}, True),
        ({"status": 404}, False),
        ({"status": 403}, False),
        ({"payload": {"meta": {}}}, False),
    ],
    ids=["empty-history", "absent", "forbidden", "other-shape"],
)
async def test_probe_offers_the_history(
    stat_device: dict[str, Any], answer: dict[str, Any], offered: bool
) -> None:
    base = "https://gw.local/proxy/network/api/s/default"
    session = FakeSession()
    session.add("GET", f"{base}/stat/device", payload=stat_device)
    for path in (f"{base}/stat/health", f"{base}/stat/sysinfo"):
        session.add("GET", path, payload={"data": []})
    session.add(
        "GET",
        "https://gw.local/proxy/network/v2/api/site/default/aggregated-dashboard"
        "?historySeconds=3600&widgets=wan_activity,cybersecure",
        status=404,
    )
    session.add(
        "POST", "https://gw.local/proxy/network/v2/api/site/default/system-log/all", status=404
    )
    session.add("GET", "https://gw.local/api/system", status=404)
    session.add("GET", URL, **answer)
    assert (await probe(_client(session))).speedtest_history is offered
