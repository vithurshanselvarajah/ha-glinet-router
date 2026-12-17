from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.glinet_router.api.exceptions import NonZeroResponse
from custom_components.glinet_router.api.modules.modem import ModemModule


def _module(firmware_49=False):
    client = SimpleNamespace(
        sid="sid",
        _is_firmware_at_least=AsyncMock(return_value=firmware_49),
        _build_sid_payload=lambda *args: {"params": args},
        _send_request=AsyncMock(return_value={"ok": 1}),
    )
    return ModemModule(client)


async def test_get_serving_cell_returns_first_match() -> None:
    module = _module()
    module._call = AsyncMock(
        return_value={
            "cells": [
                {"type": "neighbourcell"},
                {"type": "servingcell", "band": 3},
                {"type": "servingcell", "band": 78},
            ]
        }
    )

    assert await module.get_serving_cell("bus") == {"type": "servingcell", "band": 3}


async def test_get_serving_cell_without_matches() -> None:
    module = _module()
    module._call = AsyncMock(return_value={"cells": []})
    assert await module.get_serving_cell("bus") == {}

    module._call = AsyncMock(return_value=None)
    assert await module.get_serving_cells("bus") == []


async def test_legacy_status_and_info_paths() -> None:
    module = _module(firmware_49=False)
    module._call = AsyncMock(return_value={"modems": []})

    assert await module.get_status() == {"modems": []}
    assert await module.get_info() == {"modems": []}


async def test_49_status_and_info_delegate() -> None:
    module = _module(firmware_49=True)
    module._get_status_49 = AsyncMock(return_value={"modems": []})
    module._get_info_49 = AsyncMock(return_value={"modems": [{"bus": "1"}]})

    assert await module.get_status() == {"modems": []}
    assert await module.get_info() == {"modems": [{"bus": "1"}]}


async def test_sim_and_traffic_config_calls() -> None:
    module = _module()
    module._call = AsyncMock(return_value={"apn": "internet"})

    assert await module.get_sim_config("bus") == {"apn": "internet"}
    assert await module.get_traffic_config("bus") == {"apn": "internet"}
    module._call.assert_awaited_with("modem", "get_traffic_config", {"bus": "bus"})


async def test_get_modem_info_merges_and_normalises() -> None:
    module = _module()
    module.get_info = AsyncMock(
        return_value={
            "modems": [
                {"bus": "1-1", "model": "RM520", "imei": "111"},
                {"bad": True},
            ]
        }
    )
    module.get_status = AsyncMock(
        return_value={
            "modems": [
                {
                    "bus": "1-1",
                    "simcard": {
                        "iccid": "8986",
                        "network_type": "LTE",
                        "apn": "internet",
                    },
                }
            ]
        }
    )

    infos = await module.get_modem_info()

    assert len(infos) == 1
    assert infos[0].model == "RM520"
    assert infos[0].iccid == "8986"
    assert infos[0].network_type == "LTE"
    assert infos[0].apn == "internet"


async def test_get_modem_info_falls_back_to_signal_network_type() -> None:
    module = _module()
    module.get_info = AsyncMock(return_value={"modems": [{"bus": "1-1"}]})
    module.get_status = AsyncMock(
        return_value={"modems": [{"bus": "1-1", "simcard": {"signal": {"network_type": "5G"}}}]}
    )

    infos = await module.get_modem_info()

    assert infos[0].network_type == "5G"


async def test_legacy_sms_list_handles_both_shapes() -> None:
    module = _module(firmware_49=False)
    module._call = AsyncMock(return_value=[{"id": 1}])
    assert await module.get_sms_list() == [{"id": 1}]

    module._call = AsyncMock(return_value={"list": [{"id": 2}]})
    assert await module.get_sms_list() == [{"id": 2}]


async def test_49_sms_list_delegates() -> None:
    module = _module(firmware_49=True)
    module._get_sms_list_49 = AsyncMock(return_value=[{"id": 3}])
    assert await module.get_sms_list() == [{"id": 3}]


async def test_send_sms_builds_payload() -> None:
    module = _module()

    result = await module.send_sms("bus", "123", "hi", timeout=20)

    assert result == {"ok": 1}
    payload = module._client._send_request.await_args.args[0]
    assert payload["params"] == (
        "call",
        ["modem", "send_sms", {"bus": "bus", "phone_number": "123", "body": "hi", "timeout": 20}],
        "sid",
    )
    assert module._client._send_request.await_args.kwargs["timeout_seconds"] == 22


@pytest.mark.parametrize(("slot", "expected"), [("2", 2), (1, 1), (None, None)])
async def test_send_sms_coerces_slot(slot, expected) -> None:
    module = _module()

    await module.send_sms("bus", "123", "hi", slot=slot)

    params = module._client._send_request.await_args.args[0]["params"][1][2]
    assert params.get("slot") == expected


async def test_remove_sms_includes_message_id() -> None:
    module = _module()
    module._call = AsyncMock(return_value={"ok": 1})

    await module.remove_sms("bus", 10, "m1")
    module._call.assert_awaited_with(
        "modem", "remove_sms", {"bus": "bus", "scope": 10, "name": "m1"}
    )

    await module.remove_sms("bus", 1)
    module._call.assert_awaited_with("modem", "remove_sms", {"bus": "bus", "scope": 1})


async def test_49_status_swallows_missing_signals() -> None:
    module = _module(firmware_49=True)
    module._get_modem_49_targets = AsyncMock(return_value=[{"bus": "cpu", "slot": 1}])
    module._call = AsyncMock(side_effect=NonZeroResponse("no signals"))
    module._fetch_networks_49 = AsyncMock(return_value=({}, {}))
    module._get_modem_49_status = AsyncMock(return_value={"bus": "cpu"})

    assert await module._get_status_49() == {"modems": [{"bus": "cpu"}]}


async def test_49_targets_fall_back_to_cpu() -> None:
    module = _module(firmware_49=True)
    module._call = AsyncMock(return_value={"interfaces": ["bad-name"]})

    assert await module._get_modem_49_targets() == [
        {"bus": "cpu", "slot": 1},
        {"bus": "cpu", "slot": 2},
    ]


async def test_49_info_lists_modems_from_status() -> None:
    module = _module(firmware_49=True)
    module._get_status_49 = AsyncMock(
        return_value={"modems": [{"bus": "0001", "slot": 1, "iccid": "x"}, {"bad": True}, "nope"]}
    )

    info = await module._get_info_49()

    assert info == {"modems": [{"bus": "0001", "slot": 1, "iccid": "x", "sms_support": True}]}


from custom_components.glinet_router.api.modules import modem as modem_module


def test_latest_signals_by_slot_keeps_newest() -> None:
    signals = [
        {"slot": 1, "timestamp": 10, "v": "old"},
        {"slot": 1, "timestamp": 20, "v": "new"},
        {"slot": 2, "v": "only"},
        {"slot": None},
        "bad",
        {"slot": ""},
    ]

    latest = modem_module._latest_signals_by_slot(signals)

    assert latest["1"]["v"] == "new"
    assert latest["2"]["v"] == "only"
    assert modem_module._latest_signals_by_slot("bad") == {}


@pytest.mark.parametrize(
    ("value", "expected"),
    [({"timestamp": "5"}, 5), ({"timestamp": "bad"}, 0), ({}, 0), ({"timestamp": None}, 0)],
)
def test_signal_timestamp_coercion(value, expected) -> None:
    assert modem_module._signal_timestamp(value) == expected


def test_first_dict_variants() -> None:
    assert modem_module._first_dict([1, {"a": 1}]) == {"a": 1}
    assert modem_module._first_dict({"b": 2}) == {"b": 2}
    assert modem_module._first_dict("nope") == {}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ({"ip": "1.1.1.1"}, {"ip": "1.1.1.1"}),
        ([{"ip": "2.2.2.2"}], {"ip": "2.2.2.2"}),
        (["3.3.3.3"], {"ip": "3.3.3.3"}),
        ([""], {}),
        ("4.4.4.4", {"ip": "4.4.4.4"}),
        (None, {}),
    ],
)
def test_normalize_ip_info(value, expected) -> None:
    assert modem_module._normalize_ip_info(value) == expected


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ([{"id": 1}, "bad"], [{"id": 1}]),
        ({"list": [{"id": 2}]}, [{"id": 2}]),
        ({"list": "bad"}, []),
        ("bad", []),
    ],
)
def test_flatten_sms_messages(response, expected) -> None:
    assert modem_module._flatten_sms_messages(response) == expected


def test_index_networks_by_bus_slot_shapes() -> None:
    indexed = modem_module._index_networks_by_bus_slot(
        {"networks": [{"bus": "1", "slot": "1", "x": 1}, {"bus": None}, "bad"]}
    )
    assert indexed[("1", "1")] == {"bus": "1", "slot": "1", "x": 1}

    # A dict without a networks key has no entries to index.
    assert modem_module._index_networks_by_bus_slot({"bus": "2", "slot": "2"}) == {}

    indexed_flat = modem_module._index_networks_by_bus_slot([{"bus": "2", "slot": "2"}])
    assert any(record["bus"] == "2" for record in indexed_flat.values())

    assert modem_module._index_networks_by_bus_slot("bad") == {}


async def test_fetch_networks_49_swallows_errors() -> None:
    module = _module(firmware_49=True)
    module._call = AsyncMock(side_effect=NonZeroResponse("x"))

    assert await module._fetch_networks_49() == ({}, {})


async def test_49_sms_list_searches_buses() -> None:
    module = _module(firmware_49=True)
    module._get_modem_49_targets = AsyncMock(return_value=[{"bus": "0001", "slot": "1"}])
    module._fetch_networks_49 = AsyncMock(return_value=({}, {("0001", "1"): {"bus": "0001:01"}}))
    module._dispatch_sms_list_49 = AsyncMock(return_value=[{"id": "m1"}])

    messages = await module._get_sms_list_49()

    assert messages == [{"id": "m1"}]


async def test_49_sms_list_tolerates_network_errors() -> None:
    from aiohttp import ClientError

    module = _module(firmware_49=True)
    module._get_modem_49_targets = AsyncMock(return_value=[{"bus": "0001", "slot": "1"}])
    module._fetch_networks_49 = AsyncMock(side_effect=ClientError("down"))
    module._dispatch_sms_list_49 = AsyncMock(return_value={"list": [{"id": "m2"}]})

    messages = await module._get_sms_list_49()

    assert messages == [{"id": "m2"}]


async def test_49_sms_dispatch_swallows_non_zero() -> None:
    module = _module(firmware_49=True)
    module._call = AsyncMock(side_effect=NonZeroResponse("x"))

    assert await module._dispatch_sms_list_49("bus") is None
