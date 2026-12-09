from __future__ import annotations

import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.glinet_router.api.client import GLinetApiClient
from custom_components.glinet_router.api.exceptions import NonZeroResponse
from custom_components.glinet_router.api.modules.modem import ModemModule
from custom_components.glinet_router.const import CONF_PARALLEL_REQUESTS, FEATURE_CELLULAR
from custom_components.glinet_router.diagnostics import async_get_config_entry_diagnostics
from custom_components.glinet_router.entities.sensor_descriptions import (
    HUB_SENSORS,
    _sensor_is_enabled,
)
from custom_components.glinet_router.hub import GLinetHub
from tests.test_api_client import FakeSession

# GL-X2000 / 4.7.19 capture: personal identifiers omitted; cell IDs substituted.
CELL = {"type": "servingcell", "mode": "LTE FDD", "band": 28, "id": "ABCDEF"}
NEIGHBOUR = {"id": 123, "type": "neighbourcell", "mode": "LTE"}
SENSORS = {d.key: d for d in HUB_SENSORS}


def values(hub):
    return tuple(SENSORS[key].value_fn(hub) for key in ("cellular_band", "cellular_cell_id"))


def make_hub(firmware="4.7.19"):
    hub = GLinetHub.__new__(GLinetHub)
    hub._sw_version = firmware
    hub._settings = {}
    hub._cached_modem_info = None
    hub._api = SimpleNamespace(
        modem=SimpleNamespace(
            get_info=AsyncMock(return_value={"modems": [{"bus": "2-1"}]}),
            get_status=AsyncMock(return_value={"modems": [{"bus": "2-1", "network_type": "LTE"}]}),
            get_serving_cell=AsyncMock(return_value=deepcopy(CELL)),
        )
    )
    hub.fetch_traffic_config = AsyncMock()
    hub._apply_49_sim_config_to_modems = AsyncMock()
    return hub


async def test_captured_cells_reach_both_sensors_through_legacy_rpc():
    session = FakeSession(
        [
            {"result": {"modems": [{"bus": "2-1", "vendor": "quectel"}]}},
            {"result": {"modems": [{"bus": "2-1", "network_type": "LTE"}]}},
            {"result": {"cells": [NEIGHBOUR, CELL]}},
        ]
    )
    client = GLinetApiClient("http://router/rpc", session, sid="sid-1")
    client._firmware_version = (4, 7, 19, 0)
    hub = make_hub()
    hub._api = client
    await hub.fetch_cellular_status()
    assert values(hub) == ("28", "ABCDEF")
    assert session.requests[-1]["json"]["params"] == [
        "sid-1",
        "modem",
        "get_cells_info",
        {"bus": "2-1"},
    ]
    assert len(session.requests) == 3  # One extra read; no AT commands.


@pytest.mark.parametrize(
    "response", [None, {}, {"cells": None}, {"cells": {}}, {"cells": [None, {}, NEIGHBOUR]}]
)
async def test_missing_or_malformed_serving_cell(response):
    modem = ModemModule(SimpleNamespace())
    modem._call = AsyncMock(return_value=response)
    assert await modem.get_serving_cell("2-1") == {}


async def test_cell_id_is_refreshed_even_while_band_stays_the_same():
    hub = make_hub()
    await hub.fetch_cellular_status()
    assert values(hub) == ("28", "ABCDEF")
    hub.router_api.modem.get_serving_cell.return_value = {**CELL, "id": "ABCDE0"}
    await hub.fetch_cellular_status()
    assert values(hub) == ("28", "ABCDE0")
    hub.router_api.modem.get_info.assert_awaited_once()
    hub.router_api.modem.get_serving_cell.assert_awaited_with("2-1")
    hub.router_api.modem.get_serving_cell.return_value = {**CELL, "band": 3, "id": "123456"}
    await hub.fetch_cellular_status()
    assert values(hub) == ("3", "123456")


@pytest.mark.parametrize("error", [NonZeroResponse("Unsupported"), TimeoutError()])
async def test_query_failure_clears_previous_cell_and_keeps_monitoring(error):
    hub = make_hub()
    await hub.fetch_cellular_status()
    hub.router_api.modem.get_serving_cell.side_effect = error
    await hub.fetch_cellular_status()
    assert values(hub) == (None, None)
    assert hub.fetch_traffic_config.await_count == 2


async def test_existing_band_is_preserved_if_cells_query_is_unavailable():
    hub = make_hub()
    hub.router_api.modem.get_status.return_value = {
        "modems": [{"bus": "2-1", "simcard": {"band": "LTE Band 4"}}]
    }
    hub.router_api.modem.get_serving_cell.return_value = {}
    await hub.fetch_cellular_status()
    assert values(hub) == ("LTE Band 4", None)


async def test_current_status_cell_info_is_preserved_if_cells_query_is_unavailable():
    hub = make_hub()
    hub.router_api.modem.get_status.return_value = {"modems": [{"bus": "2-1", "cell_info": CELL}]}
    hub.router_api.modem.get_serving_cell.return_value = {}
    await hub.fetch_cellular_status()
    assert values(hub) == ("28", "ABCDEF")


async def test_serving_cell_rpc_is_skipped_when_status_already_carries_cell_info():
    hub = make_hub()
    hub.router_api.modem.get_status.return_value = {"modems": [{"bus": "2-1", "cell_info": CELL}]}

    await hub.fetch_cellular_status()

    hub.router_api.modem.get_serving_cell.assert_not_awaited()
    assert values(hub) == ("28", "ABCDEF")


async def test_firmware_49_reuses_cell_info_without_extra_requests():
    hub = make_hub("4.9.0")
    hub.router_api.modem.get_status.return_value = {
        "modems": [{"bus": "2-1", "network_type": "LTE", "cell_info": CELL}]
    }
    await hub.fetch_cellular_status()
    assert values(hub) == ("28", "ABCDEF")
    hub.router_api.modem.get_serving_cell.assert_not_awaited()


async def test_multiple_routers_do_not_share_cell_data():
    first, second = make_hub(), make_hub()
    second.router_api.modem.get_serving_cell.return_value = {**CELL, "band": 3, "id": "123456"}
    await first.fetch_cellular_status()
    await second.fetch_cellular_status()
    assert values(first) == ("28", "ABCDEF")
    assert values(second) == ("3", "123456")


async def test_empty_modem_list_does_not_request_cell_data():
    hub = make_hub()
    hub.router_api.modem.get_info.return_value = {}
    hub.router_api.modem.get_status.return_value = {}
    await hub.fetch_cellular_status()
    assert values(hub) == (None, None)
    hub.router_api.modem.get_serving_cell.assert_not_awaited()


async def test_missing_serving_id_does_not_use_neighbour_id():
    modem = ModemModule(SimpleNamespace())
    modem._call = AsyncMock(
        return_value={"cells": [NEIGHBOUR, {k: v for k, v in CELL.items() if k != "id"}]}
    )
    hub = make_hub()
    hub.router_api.modem.get_serving_cell = modem.get_serving_cell
    await hub.fetch_cellular_status()
    assert values(hub) == ("28", None)


@pytest.mark.parametrize("malformed", [{"model": "no-bus"}, {}, {"bus": ""}, None, "1-1"])
async def test_malformed_router_modem_payloads_do_not_abort_the_update(malformed):
    hub = make_hub()
    hub.router_api.modem.get_info.return_value = {"modems": [malformed]}
    hub.router_api.modem.get_status.return_value = {"modems": [malformed, {"bus": "2-1"}]}

    await hub.fetch_cellular_status()

    # The bus-less entry is dropped, the healthy one still updates the sensors.
    assert list(hub._modems) == ["2-1"]
    assert values(hub) == ("28", "ABCDEF")
    assert hub.fetch_traffic_config.await_count == 1


async def test_serving_cell_is_read_once_per_distinct_bus():
    hub = make_hub()
    hub.router_api.modem.get_info.return_value = {
        "modems": [{"bus": "2-1", "slot": 1}, {"bus": "2-1", "slot": 2}, {"bus": "3-1"}]
    }
    hub.router_api.modem.get_status.return_value = {"modems": []}

    await hub.fetch_cellular_status()

    # One RPC per distinct bus (2-1 and 3-1), not one per modem record.
    assert hub.router_api.modem.get_serving_cell.await_count == 2
    assert [c.args[0] for c in hub.router_api.modem.get_serving_cell.await_args_list] == [
        "2-1",
        "3-1",
    ]
    assert [m["cell_info"] for m in hub._cellular_status["modems"]] == [
        deepcopy(CELL),
        deepcopy(CELL),
        deepcopy(CELL),
    ]


@pytest.mark.parametrize("parallel", [False, True], ids=["sequential", "parallel"])
async def test_serving_cell_queries_respect_the_parallel_requests_setting(parallel):
    hub = make_hub()
    hub._settings = {CONF_PARALLEL_REQUESTS: parallel}
    hub.router_api.modem.get_info.return_value = {"modems": [{"bus": "2-1"}, {"bus": "3-1"}]}
    hub.router_api.modem.get_status.return_value = {"modems": []}

    in_flight = 0
    peak = 0

    async def slow(bus):
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0)
        in_flight -= 1
        return {"band": 28, "id": bus}

    hub.router_api.modem.get_serving_cell.side_effect = slow

    await hub.fetch_cellular_status()

    assert peak == (2 if parallel else 1)
    assert hub.router_api.modem.get_serving_cell.await_count == 2


@pytest.mark.parametrize("malformed", [None, "1-1", 7, []])
def test_cellular_sensors_ignore_malformed_modem_entries(malformed):
    hub = SimpleNamespace(
        cellular_status={
            "modems": [
                malformed,
                {"bus": "2-1", "cell_info": CELL},
            ]
        }
    )
    assert SENSORS["cellular_band"].value_fn(hub) == "28"
    assert SENSORS["cellular_cell_id"].value_fn(hub) == "ABCDEF"


def test_new_sensor_is_gated_by_cellular_feature_and_has_no_statistics_class():
    hub = SimpleNamespace(
        feature_enabled=lambda feature: feature == FEATURE_CELLULAR, is_firmware_4_9_or_above=False
    )
    description = SENSORS["cellular_cell_id"]
    assert _sensor_is_enabled(hub, description)
    hub.feature_enabled = lambda feature: False
    assert not _sensor_is_enabled(hub, description)
    assert description.state_class is None


def _diagnostics_hub(modems):
    return SimpleNamespace(
        hub_name="GL.iNet GL-X2000",
        device_mac="AA:BB:CC:DD:EE:FF",
        router_model="GL-X2000",
        firmware_version="4.7.19",
        router_status=None,
        wifi_interfaces={},
        repeater_connected=None,
        repeater_status=None,
        cellular_status={"modems": modems},
        default_modem_bus="2-1",
        active_vpn_connections=[],
        tailscale_connected=None,
        zerotier_status=None,
        adguard_status=None,
        led_enabled=None,
        fan_speed=None,
        fan_running=None,
        fan_temperature_threshold=None,
        wg_server_connected_users=0,
        ovpn_server_connected_users=0,
        sms_messages={},
        tracked_devices={},
        enabled_features={FEATURE_CELLULAR},
    )


async def test_diagnostics_expose_cell_info_without_the_serving_cell_id():
    modem = {
        "bus": "2-1",
        "model": "Quectel RM520N-GL",
        "status": 0,
        "signal": 4,
        "network_type": "LTE",
        "cell_info": deepcopy(CELL),
        "simcard": {"apn": "mob.asm.net"},
    }
    entry = SimpleNamespace(
        runtime_data=_diagnostics_hub([modem]),
        as_dict=lambda: {"entry_id": "entry", "data": {"host": "192.168.8.1"}},
    )

    result = await async_get_config_entry_diagnostics(SimpleNamespace(data={}, options={}), entry)

    cellular = result["hub_state"]["cellular"]
    assert cellular["modems"][0]["cell_info"] == {
        "type": "servingcell",
        "mode": "LTE FDD",
        "band": 28,
        "id": "**REDACTED**",
    }
    assert cellular["default_bus"] == "2-1"
    # The diagnostics document is a redacted copy; hub state must stay intact.
    assert modem["cell_info"]["id"] == "ABCDEF"
    # Other identifying fields are still redacted in the same payload.
    assert cellular["modems"][0]["apn"] == "**REDACTED**"
