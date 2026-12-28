from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.components.diagnostics import async_redact_data

from custom_components.glinet_router.api.client import GLinetApiClient
from custom_components.glinet_router.api.exceptions import NonZeroResponse
from custom_components.glinet_router.api.modules.modem import ModemModule
from custom_components.glinet_router.const import FEATURE_CELLULAR
from custom_components.glinet_router.coordinator import GLinetHub
from custom_components.glinet_router.diagnostics import TO_REDACT
from custom_components.glinet_router.entities.sensor_descriptions import (
    HUB_SENSORS,
    _sensor_is_enabled,
)
from tests.test_api_client import FakeSession

# GL-X2000 / 4.7.19 capture: personal identifiers omitted; cell IDs substituted.
LTE_CELL = {
    "type": "servingcell",
    "mode": "LTE FDD",
    "band": 3,
    "id": "81202",
    "rsrp": -87,
    "rsrq": -10,
    "sinr": 18,
}
NR_CELL = {
    "type": "servingcell",
    "mode": "NR5G-NSA",
    "band": 78,
    "rsrp": -90,
    "rsrq": -10,
    "sinr": 22,
}
NEIGHBOUR = {"id": 123, "type": "neighbourcell", "mode": "LTE"}
SENSORS = {d.key: d for d in HUB_SENSORS}


def values(hub):
    return {
        key: SENSORS[key].value_fn(hub)
        for key in (
            "cellular_mode",
            "cellular_band_lte",
            "cellular_band_nr",
            "cellular_cell_id",
            "cellular_rsrp_lte",
            "cellular_rsrp_nr",
        )
    }


def make_hub(firmware="4.7.19", cells=None):
    hub = GLinetHub.__new__(GLinetHub)
    hub._sw_version = firmware
    hub._settings = {}
    hub._cached_modem_info = None
    # Fields that GLinetHub.__init__ always sets; the tests build the object with
    # __new__ so they must mirror them explicitly.
    hub.hass = MagicMock()
    hub._entry = SimpleNamespace(entry_id="test_entry", async_on_unload=lambda fn: None)
    hub._factory_mac = "00:11:22:33:44:55"
    hub._slot_configs = {}
    hub._cellular_status = {}
    hub._modems = {}
    hub._default_modem_bus = None
    hub._default_modem_slot = None
    hub._cellular_rats_seen = set()
    hub._removed_cellular_rat_keys = set()
    hub._entity_cleanup_rules = []
    hub._traffic_sim_data = {}
    hub._traffic_config_save_to_flash = None
    hub._api = SimpleNamespace(
        modem=SimpleNamespace(
            get_info=AsyncMock(return_value={"modems": [{"bus": "2-1"}]}),
            get_status=AsyncMock(return_value={"modems": [{"bus": "2-1", "network_type": "LTE"}]}),
            get_serving_cells=AsyncMock(
                return_value=deepcopy([LTE_CELL] if cells is None else cells)
            ),
            get_slot_config=AsyncMock(return_value={}),
        )
    )
    hub.fetch_traffic_config = AsyncMock()
    hub._apply_49_sim_config_to_modems = AsyncMock()
    return hub


async def test_nsa_capture_splits_lte_and_nr_metrics():
    hub = make_hub(cells=[LTE_CELL, NR_CELL])

    await hub.fetch_cellular_status()

    assert values(hub) == {
        "cellular_mode": "5G NSA",
        "cellular_band_lte": "3",
        "cellular_band_nr": "78",
        "cellular_cell_id": "81202",
        "cellular_rsrp_lte": -87,
        "cellular_rsrp_nr": -90,
    }


async def test_captured_cells_reach_both_RATs_through_legacy_rpc():
    session = FakeSession(
        [
            {"result": {"modems": [{"bus": "2-1", "vendor": "quectel"}]}},
            {"result": {"modems": [{"bus": "2-1", "network_type": "LTE"}]}},
            {"result": {"cells": [NEIGHBOUR, LTE_CELL, NR_CELL]}},
            {"result": {"current_sim": "1", "sim1": {"iccid": "a"}}},
        ]
    )
    client = GLinetApiClient("http://router/rpc", session, sid="sid-1")
    client._firmware_version = (4, 7, 19, 0)
    hub = make_hub()
    hub._api = client

    await hub.fetch_cellular_status()

    assert values(hub)["cellular_band_lte"] == "3"
    assert values(hub)["cellular_band_nr"] == "78"
    cells_calls = [
        r["json"]["params"] for r in session.requests if r["json"]["params"][2] == "get_cells_info"
    ]
    assert cells_calls == [["sid-1", "modem", "get_cells_info", {"bus": "2-1"}]]
    # One read per bus for the cells, plus one slot-config read; both serving
    # entries come from the same response.
    assert session.requests[-2]["json"]["params"] == [
        "sid-1",
        "modem",
        "get_cells_info",
        {"bus": "2-1"},
    ]
    assert len(session.requests) == 4


async def test_lte_only_reports_a_single_band_and_no_nr_entities():
    hub = make_hub(cells=[LTE_CELL])

    await hub.fetch_cellular_status()

    assert values(hub)["cellular_mode"] == "LTE FDD"
    assert values(hub)["cellular_band_lte"] == "3"
    assert values(hub)["cellular_band_nr"] is None
    assert not _sensor_is_enabled(hub, SENSORS["cellular_band_nr"])
    assert _sensor_is_enabled(hub, SENSORS["cellular_band_lte"])


async def test_sa_reports_only_the_nr_band():
    sa_cell = {**NR_CELL, "mode": "NR5G-SA TDD"}
    hub = make_hub(cells=[sa_cell])

    await hub.fetch_cellular_status()

    assert values(hub)["cellular_mode"] == "5G SA"
    assert values(hub)["cellular_band_nr"] == "78"
    assert values(hub)["cellular_band_lte"] is None
    assert not _sensor_is_enabled(hub, SENSORS["cellular_band_lte"])
    assert _sensor_is_enabled(hub, SENSORS["cellular_band_nr"])


@pytest.mark.parametrize(
    "response", [None, {}, {"cells": None}, {"cells": {}}, {"cells": [None, {}, NEIGHBOUR]}]
)
async def test_missing_or_malformed_serving_cell(response):
    modem = ModemModule(SimpleNamespace())
    modem._call = AsyncMock(return_value=response)
    assert await modem.get_serving_cells("2-1") == []


async def test_cell_id_is_refreshed_even_while_band_stays_the_same():
    hub = make_hub(cells=[LTE_CELL])
    await hub.fetch_cellular_status()
    assert values(hub)["cellular_cell_id"] == "81202"
    hub.router_api.modem.get_serving_cells.return_value = [{**LTE_CELL, "id": "ABCDE0"}]
    await hub.fetch_cellular_status()
    assert values(hub)["cellular_cell_id"] == "ABCDE0"
    hub.router_api.modem.get_info.assert_awaited_once()
    hub.router_api.modem.get_serving_cells.assert_awaited_with("2-1")


@pytest.mark.parametrize("error", [NonZeroResponse("Unsupported"), TimeoutError()])
async def test_query_failure_clears_previous_cell_and_keeps_monitoring(error):
    hub = make_hub(cells=[LTE_CELL, NR_CELL])
    await hub.fetch_cellular_status()
    hub.router_api.modem.get_serving_cells.side_effect = error
    await hub.fetch_cellular_status()
    assert values(hub)["cellular_band_lte"] is None
    assert values(hub)["cellular_band_nr"] is None
    assert hub.fetch_traffic_config.await_count == 2


async def test_existing_status_band_is_not_used_for_the_rat_split():
    hub = make_hub(cells=[])
    hub.router_api.modem.get_status.return_value = {
        "modems": [{"bus": "2-1", "simcard": {"band": "LTE Band 4"}}]
    }
    await hub.fetch_cellular_status()
    assert values(hub)["cellular_band_lte"] is None
    assert values(hub)["cellular_mode"] is None


async def test_current_status_cell_info_is_preserved_if_cells_query_is_unavailable():
    hub = make_hub(cells=[])
    hub.router_api.modem.get_status.return_value = {
        "modems": [{"bus": "2-1", "cell_info": LTE_CELL}]
    }
    await hub.fetch_cellular_status()
    assert values(hub)["cellular_band_lte"] == "3"


async def test_firmware_49_reuses_cell_info_without_extra_requests():
    hub = make_hub("4.9.0")
    hub.router_api.modem.get_status.return_value = {
        "modems": [{"bus": "2-1", "network_type": "LTE", "cell_info": NR_CELL}]
    }
    await hub.fetch_cellular_status()
    assert values(hub)["cellular_band_nr"] == "78"
    hub.router_api.modem.get_serving_cells.assert_not_awaited()


async def test_multiple_routers_do_not_share_cell_data():
    first = make_hub(cells=[LTE_CELL, NR_CELL])
    second = make_hub(cells=[{**LTE_CELL, "band": 20}])
    await first.fetch_cellular_status()
    await second.fetch_cellular_status()
    assert values(first)["cellular_band_nr"] == "78"
    assert values(second)["cellular_band_lte"] == "20"
    assert values(second)["cellular_band_nr"] is None


async def test_empty_modem_list_does_not_request_cell_data():
    hub = make_hub()
    hub.router_api.modem.get_info.return_value = {}
    hub.router_api.modem.get_status.return_value = {}
    await hub.fetch_cellular_status()
    assert values(hub)["cellular_band_lte"] is None
    hub.router_api.modem.get_serving_cells.assert_not_awaited()


async def test_missing_serving_id_does_not_use_neighbour_id():
    modem = ModemModule(SimpleNamespace())
    modem._call = AsyncMock(
        return_value={"cells": [NEIGHBOUR, {k: v for k, v in LTE_CELL.items() if k != "id"}]}
    )
    hub = make_hub()
    hub.router_api.modem.get_serving_cells = modem.get_serving_cells
    await hub.fetch_cellular_status()
    assert values(hub)["cellular_band_lte"] == "3"
    assert values(hub)["cellular_cell_id"] is None


@pytest.mark.parametrize("malformed", [None, "1-1", 7, []])
def test_cellular_sensors_ignore_malformed_modem_entries(malformed):
    hub = SimpleNamespace(
        cellular_status={
            "modems": [
                malformed,
                {"bus": "2-1", "cell_info": LTE_CELL},
            ]
        }
    )
    assert SENSORS["cellular_band_lte"].value_fn(hub) == "3"
    assert SENSORS["cellular_cell_id"].value_fn(hub) == "81202"


def test_mode_sensor_is_gated_by_cellular_feature_and_has_no_statistics_class():
    hub = SimpleNamespace(
        feature_enabled=lambda feature: feature == FEATURE_CELLULAR, is_firmware_4_9_or_above=False
    )
    description = SENSORS["cellular_mode"]
    assert _sensor_is_enabled(hub, description)
    hub.feature_enabled = lambda feature: False
    assert not _sensor_is_enabled(hub, description)
    assert description.state_class is None


def test_metric_sensors_keep_a_statistics_class():
    for key in ("cellular_rsrp_lte", "cellular_rsrq_lte", "cellular_sinr_lte"):
        assert SENSORS[key].state_class is not None


def test_diagnostics_redact_cell_id_but_keep_band():
    data = async_redact_data({"cell_info": LTE_CELL}, TO_REDACT)
    assert data["cell_info"]["id"] == "**REDACTED**"
    assert data["cell_info"]["band"] == 3


def test_diagnostics_redact_ids_in_both_split_cells():
    data = async_redact_data(
        {"cell_info_lte": LTE_CELL, "cell_info_nr": {**NR_CELL, "id": "5A5A5A"}}, TO_REDACT
    )
    assert data["cell_info_lte"]["id"] == "**REDACTED**"
    assert data["cell_info_nr"]["id"] == "**REDACTED**"
    assert data["cell_info_nr"]["band"] == 78
