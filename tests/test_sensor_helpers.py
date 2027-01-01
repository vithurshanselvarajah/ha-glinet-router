from __future__ import annotations

import sys
import types
from dataclasses import dataclass

from custom_components.glinet_router.utils import get_first_int, get_first_value


def _install_sensor_dependency_stubs() -> None:
    if _homeassistant_is_importable():
        return

    @dataclass(frozen=True, kw_only=True)
    class SensorEntityDescription:
        key: str
        name: str | None = None
        has_entity_name: bool | None = None
        icon: str | None = None
        entity_category: str | None = None
        device_class: str | None = None
        native_unit_of_measurement: str | None = None
        state_class: str | None = None
        suggested_display_precision: int | None = None
        options: list[str] | None = None

    sensor = types.ModuleType("homeassistant.components.sensor")
    sensor.SensorDeviceClass = types.SimpleNamespace(
        DATA_RATE="data_rate",
        DATA_SIZE="data_size",
        ENUM="enum",
        TEMPERATURE="temperature",
        TIMESTAMP="timestamp",
    )
    sensor.SensorEntity = object
    sensor.SensorEntityDescription = SensorEntityDescription
    sensor.SensorStateClass = types.SimpleNamespace(
        MEASUREMENT="measurement",
        TOTAL_INCREASING="total_increasing",
        TOTAL="total",
    )
    sys.modules.setdefault("homeassistant.components.sensor", sensor)

    const = sys.modules["homeassistant.const"]
    const.PERCENTAGE = "%"
    const.EntityCategory = types.SimpleNamespace(DIAGNOSTIC="diagnostic", CONFIG="config")
    const.UnitOfTemperature = types.SimpleNamespace(CELSIUS="C")

    core = types.ModuleType("homeassistant.core")
    core.HomeAssistant = object
    core.callback = lambda func: func
    sys.modules.setdefault("homeassistant.core", core)

    entity_platform = types.ModuleType("homeassistant.helpers.entity_platform")
    entity_platform.AddEntitiesCallback = object
    sys.modules.setdefault("homeassistant.helpers.entity_platform", entity_platform)


def _homeassistant_is_importable() -> bool:
    import importlib.util

    try:
        spec = importlib.util.find_spec("homeassistant")
    except ValueError, ImportError:
        return False
    if spec is None:
        return False
    module = sys.modules.get("homeassistant")
    if module is not None and getattr(module, "__spec__", None) is None:
        return False
    return True


_install_sensor_dependency_stubs()


def test_first_int_searches_nested_payloads() -> None:
    payload = {"wan": {"status": {"traffic": {"bytes_rx": 1234}}}}

    assert get_first_int(payload, ("bytes_rx",)) == 1234


def test_first_value_searches_nested_payloads() -> None:
    payload = {"modem": {"details": {"operator_name": "Example Mobile"}}}

    assert get_first_value(payload, ("operator_name",)) == "Example Mobile"


def test_wan_status_helpers_report_interface_protocol_state() -> None:
    from custom_components.glinet_router.entities.sensor import (
        WanStatusSensor,
        _wan_interface_by_name,
        _wan_protocol_status,
    )

    hub = types.SimpleNamespace(
        kmwan_status={
            "interfaces": [
                {"interface": "wan", "status_v4": 0, "status_v6": 1},
                {"interface": "wwan", "status_v4": 1, "status_v6": 0},
            ]
        }
    )

    wan = _wan_interface_by_name(hub, "wan")
    assert _wan_protocol_status(wan, "ipv4") == "Up"
    assert _wan_protocol_status(wan, "ipv6") == "Down"

    wwan = _wan_interface_by_name(hub, "wwan")
    assert _wan_protocol_status(wwan, "ipv4") == "Down"
    assert _wan_protocol_status(wwan, "ipv6") == "Up"

    assert _wan_protocol_status(None, "ipv4") == "Unknown"

    hub.device_mac = "00:11:22:33:44:55"
    hub.device_info = {}
    hub.hass = object()
    sensor = WanStatusSensor(hub, "wan", {"ipv4", "ipv6"})

    assert sensor._attr_name == "Ethernet 1 status"
    assert sensor.unique_id == "uid/00:11:22:33:44:55/wan_status_wan"
    assert sensor.native_value == "Up"
    assert sensor.extra_state_attributes == {
        "interface": "wan",
        "interface_name": "Ethernet 1",
        "requested_interface": "wan",
        "monitored_protocols": ["ipv4", "ipv6"],
        "ipv4_status": "Up",
        "ipv6_status": "Down",
        "status_v4": 0,
        "status_v6": 1,
    }

    sensor = WanStatusSensor(hub, "wan", {"ipv6"})
    assert sensor.native_value == "Down"

    unknown_sensor = WanStatusSensor(hub, "custom_wan", {"ipv4"})
    assert unknown_sensor._attr_name == "custom_wan status"


def test_sms_sensor_counts_only_unread_messages() -> None:
    from custom_components.glinet_router.entities.sensor import HUB_SENSORS
    from custom_components.glinet_router.models import SmsMessage

    desc = next(d for d in HUB_SENSORS if d.key == "sms_messages")

    unread = SmsMessage(message_id="1", phone_number="+44123", text="a", status=0)
    read = SmsMessage(message_id="2", phone_number="+44456", text="b", status=1)
    sent = SmsMessage(message_id="3", phone_number="+44789", text="c", status=2)

    hub = types.SimpleNamespace(
        sms_messages={"1": unread, "2": read, "3": sent},
    )

    assert desc.value_fn(hub) == 1
    attrs = desc.extra_attributes_fn(hub)
    assert attrs["unread_count"] == 1
    assert attrs["message_count"] == 3
    assert attrs["incoming_count"] == 2
    assert attrs["outgoing_count"] == 1


def test_sms_sensor_returns_zero_when_no_unread() -> None:
    from custom_components.glinet_router.entities.sensor import HUB_SENSORS
    from custom_components.glinet_router.models import SmsMessage

    desc = next(d for d in HUB_SENSORS if d.key == "sms_messages")

    read = SmsMessage(message_id="1", phone_number="+44123", text="a", status=1)
    sent = SmsMessage(message_id="2", phone_number="+44456", text="b", status=2)

    hub = types.SimpleNamespace(
        sms_messages={"1": read, "2": sent},
    )

    assert desc.value_fn(hub) == 0
    assert desc.extra_attributes_fn(hub)["unread_count"] == 0


def test_cellular_ip_sensors_are_enabled() -> None:
    from custom_components.glinet_router.entities.sensor import HUB_SENSORS, _sensor_is_enabled

    desc_v4 = next(d for d in HUB_SENSORS if d.key == "cellular_ipv4")
    desc_v6 = next(d for d in HUB_SENSORS if d.key == "cellular_ipv6")

    hub = types.SimpleNamespace(
        wan_status_monitors=None,
        feature_enabled=lambda _: True,
        kmwan_status={
            "interfaces": [
                {"interface": "wan"},
                {"interface": "modem_0001"},
            ]
        },
    )
    assert _sensor_is_enabled(hub, desc_v4) is True
    assert _sensor_is_enabled(hub, desc_v6) is True

    hub = types.SimpleNamespace(
        wan_status_monitors=None,
        feature_enabled=lambda _: False,
        kmwan_status={"interfaces": [{"interface": "modem_0001"}]},
    )
    assert _sensor_is_enabled(hub, desc_v4) is False
    assert _sensor_is_enabled(hub, desc_v6) is False

    hub = types.SimpleNamespace(
        wan_status_monitors=None,
        feature_enabled=lambda _: True,
        kmwan_status={
            "interfaces": [
                {"interface": "wan"},
                {"interface": "wwan"},
            ]
        },
    )
    assert _sensor_is_enabled(hub, desc_v4) is False
    assert _sensor_is_enabled(hub, desc_v6) is False

    hub = types.SimpleNamespace(
        wan_status_monitors={"modem_0001:ipv4", "wan:ipv4"},
        feature_enabled=lambda _: True,
        kmwan_status={},
    )
    assert _sensor_is_enabled(hub, desc_v4) is True
    assert _sensor_is_enabled(hub, desc_v6) is False

    hub = types.SimpleNamespace(
        wan_status_monitors={"modem_0001:ipv6", "wwan:ipv4"},
        feature_enabled=lambda _: True,
        kmwan_status={},
    )
    assert _sensor_is_enabled(hub, desc_v4) is False
    assert _sensor_is_enabled(hub, desc_v6) is True


def test_get_cellular_ip_resolves_correctly() -> None:
    from custom_components.glinet_router.entities.sensor_descriptions import _get_cellular_ip

    hub = types.SimpleNamespace(
        cellular_status={
            "modems": [
                {
                    "bus": "0001:01:00.0",
                    "network": {
                        "status": 0,
                        "ipv4": {
                            "gateway": "10.164.158.132",
                            "ip": "10.164.158.131",
                        },
                    },
                }
            ]
        }
    )

    assert _get_cellular_ip(hub, "ipv4") == "10.164.158.131"
    assert _get_cellular_ip(hub, "ipv6") is None

    hub = types.SimpleNamespace(
        cellular_status={
            "modems": [
                {
                    "bus": "0001:01:00.0",
                    "network": {
                        "status": 0,
                        "ipv4": {
                            "ip": "10.164.158.131",
                        },
                        "ipv6": {
                            "ip": "2001:db8::1",
                        },
                    },
                }
            ]
        }
    )

    assert _get_cellular_ip(hub, "ipv4") == "10.164.158.131"
    assert _get_cellular_ip(hub, "ipv6") == "2001:db8::1"

    hub = types.SimpleNamespace(
        cellular_status={
            "modems": [
                {
                    "bus": "0001:01:00.0",
                    "network_interface": "modem_0001_s1",
                    "ipv4": {
                        "ip": "10.77.58.41",
                        "gateway": "10.77.58.42",
                        "netmask": "255.255.255.252",
                    },
                    "ipv6": {
                        "ip": "2001:db8::42",
                    },
                }
            ]
        }
    )

    assert _get_cellular_ip(hub, "ipv4") == "10.77.58.41"
    assert _get_cellular_ip(hub, "ipv6") == "2001:db8::42"


async def test_legacy_cellular_sensors_registered_only_on_firmware_4_8() -> None:
    from custom_components.glinet_router.entities.sensor import HUB_SENSORS

    keys = {d.key for d in HUB_SENSORS}
    for legacy in ("cellular_rssi", "cellular_network"):
        assert legacy in keys
    assert "cellular_signal" not in keys
    for expected in (
        "cellular_mode",
        "cellular_band_lte",
        "cellular_band_nr",
        "cellular_rsrp_lte",
        "cellular_rsrp_nr",
        "cellular_rsrq_lte",
        "cellular_sinr_lte",
        "cellular_apn",
    ):
        assert expected in keys
    for superseded in (
        "cellular_band",
        "cellular_rsrp",
        "cellular_rsrq",
        "cellular_sinr",
        "cellular_signal",
    ):
        assert superseded not in keys


async def test_legacy_cellular_sensors_enabled_only_on_firmware_4_8() -> None:
    from custom_components.glinet_router.entities.sensor import HUB_SENSORS, _sensor_is_enabled

    legacy_descriptions = [
        next(d for d in HUB_SENSORS if d.key == key)
        for key in ("cellular_rssi", "cellular_network")
    ]

    hub_48 = types.SimpleNamespace(
        wan_status_monitors=None,
        kmwan_status={"interfaces": []},
        is_firmware_4_9_or_above=False,
        feature_enabled=lambda feature: True,
    )
    for description in legacy_descriptions:
        assert _sensor_is_enabled(hub_48, description) is True

    hub_49 = types.SimpleNamespace(
        wan_status_monitors=None,
        kmwan_status={"interfaces": []},
        is_firmware_4_9_or_above=True,
        feature_enabled=lambda feature: True,
    )
    for description in legacy_descriptions:
        assert _sensor_is_enabled(hub_49, description) is False

    hub_48_feature_off = types.SimpleNamespace(
        wan_status_monitors=None,
        kmwan_status={"interfaces": []},
        is_firmware_4_9_or_above=False,
        feature_enabled=lambda feature: False,
    )
    for description in legacy_descriptions:
        assert _sensor_is_enabled(hub_48_feature_off, description) is False


async def test_legacy_cellular_sensors_resolve_values_from_firmware_4_8_payload() -> None:
    from custom_components.glinet_router.entities.sensor import HUB_SENSORS

    legacy_keys = {"cellular_rssi", "cellular_network"}
    descriptions = {d.key: d for d in HUB_SENSORS if d.key in legacy_keys}

    hub = types.SimpleNamespace(
        cellular_status={
            "modems": [
                {
                    "bus": "0001:01:00.0",
                    "slot": "1",
                    "signal": 4,
                    "network_type": "LTE",
                    "simcard": {
                        "apn": "internet",
                        "carrier": "Vodafone",
                        "band": "LTE Band 4",
                        "signal": {
                            "rssi": -71,
                            "rsrp": -100,
                            "rsrq": -8,
                            "sinr": 17,
                            "strength": 4,
                            "network_type": "LTE",
                        },
                    },
                }
            ]
        }
    )

    assert descriptions["cellular_rssi"].value_fn(hub) == -71
    assert descriptions["cellular_network"].value_fn(hub) == "Vodafone"


def test_cellular_rsrp_remains_enabled_on_firmware_4_9() -> None:
    from custom_components.glinet_router.entities.sensor import HUB_SENSORS, _sensor_is_enabled

    desc_rsrp = next(d for d in HUB_SENSORS if d.key == "cellular_rsrp_lte")
    desc_band = next(d for d in HUB_SENSORS if d.key == "cellular_band_lte")
    desc_apn = next(d for d in HUB_SENSORS if d.key == "cellular_apn")

    hub_49_enabled = types.SimpleNamespace(
        wan_status_monitors=None,
        kmwan_status={"interfaces": []},
        is_firmware_4_9_or_above=True,
        feature_enabled=lambda feature: True,
    )
    assert _sensor_is_enabled(hub_49_enabled, desc_rsrp) is True
    assert _sensor_is_enabled(hub_49_enabled, desc_band) is True
    assert _sensor_is_enabled(hub_49_enabled, desc_apn) is True

    hub_49_disabled = types.SimpleNamespace(
        wan_status_monitors=None,
        kmwan_status={"interfaces": []},
        is_firmware_4_9_or_above=True,
        feature_enabled=lambda feature: False,
    )
    assert _sensor_is_enabled(hub_49_disabled, desc_rsrp) is False
    assert _sensor_is_enabled(hub_49_disabled, desc_band) is False
    assert _sensor_is_enabled(hub_49_disabled, desc_apn) is False


def test_cellular_status_resolves_to_active_slot_on_firmware_4_9() -> None:
    from custom_components.glinet_router.entities.sensor import (
        WanStatusSensor,
        _wan_interface_by_name,
    )

    hub = types.SimpleNamespace(
        device_mac="00:11:22:33:44:55",
        device_info={},
        hass=object(),
        is_firmware_4_9_or_above=True,
        kmwan_status={
            "interfaces": [
                {"interface": "wan", "status_v4": 0, "status_v6": 1},
                {"interface": "wwan", "status_v4": 1, "status_v6": 0},
                {"interface": "modem_0001", "status_v4": 1, "status_v6": 1},
                {"interface": "modem_0001_s1", "status_v4": 0, "status_v6": 1},
                {"interface": "modem_0001_s2", "status_v4": 1, "status_v6": 1},
            ]
        },
    )

    resolved = _wan_interface_by_name(hub, "modem_0001")
    assert resolved is not None
    assert resolved["interface"] == "modem_0001_s1"
    assert resolved["status_v4"] == 0

    sensor = WanStatusSensor(hub, "modem_0001", {"ipv4", "ipv6"})
    assert sensor.native_value == "Up"
    attrs = sensor.extra_state_attributes
    assert attrs["interface"] == "modem_0001_s1"
    assert attrs["requested_interface"] == "modem_0001"
    assert attrs["status_v4"] == 0
    assert attrs["ipv4_status"] == "Up"
    assert attrs["ipv6_status"] == "Down"


def test_cellular_status_falls_back_to_first_slot_when_none_up_on_firmware_4_9() -> None:
    from custom_components.glinet_router.entities.sensor import (
        WanStatusSensor,
        _wan_interface_by_name,
    )

    hub = types.SimpleNamespace(
        device_mac="00:11:22:33:44:55",
        device_info={},
        hass=object(),
        is_firmware_4_9_or_above=True,
        kmwan_status={
            "interfaces": [
                {"interface": "modem_0001", "status_v4": 1, "status_v6": 1},
                {"interface": "modem_0001_s1", "status_v4": 1, "status_v6": 1},
                {"interface": "modem_0001_s2", "status_v4": 1, "status_v6": 1},
            ]
        },
    )

    resolved = _wan_interface_by_name(hub, "modem_0001")
    assert resolved is not None
    assert resolved["interface"] == "modem_0001_s1"

    sensor = WanStatusSensor(hub, "modem_0001", {"ipv4", "ipv6"})
    assert sensor.native_value == "Down"


def test_cellular_status_keeps_aggregate_on_firmware_4_8() -> None:
    from custom_components.glinet_router.entities.sensor import (
        WanStatusSensor,
        _wan_interface_by_name,
    )

    hub = types.SimpleNamespace(
        device_mac="00:11:22:33:44:55",
        device_info={},
        hass=object(),
        is_firmware_4_9_or_above=False,
        kmwan_status={
            "interfaces": [
                {"interface": "modem_0001", "status_v4": 0, "status_v6": 1},
            ]
        },
    )

    resolved = _wan_interface_by_name(hub, "modem_0001")
    assert resolved is not None
    assert resolved["interface"] == "modem_0001"
    assert resolved["status_v4"] == 0

    sensor = WanStatusSensor(hub, "modem_0001", {"ipv4", "ipv6"})
    assert sensor.native_value == "Up"
    attrs = sensor.extra_state_attributes
    assert attrs["interface"] == "modem_0001"
    assert attrs["requested_interface"] == "modem_0001"


def test_normalise_traffic_config_4_8_with_one_sim_present() -> None:
    from custom_components.glinet_router.coordinator_helpers import _normalise_traffic_config

    response = {
        "save_to_flash": True,
        "sim1_traffic_total": 1234,
        "sim1_limit": {
            "enable": True,
            "threshold": 500,
            "unit": "MB",
            "reset_period": "month",
            "day": 15,
            "hour": 4,
        },
        "sim2_traffic_total": 0,
        "sim2_limit": {
            "enable": False,
            "threshold": 0,
            "unit": "GB",
            "reset_period": "month",
            "day": 1,
            "hour": 0,
        },
    }

    sims = _normalise_traffic_config(response, is_firmware_4_9=False)

    assert len(sims) == 2
    sim1, sim2 = sims
    assert sim1["slot"] == 1
    assert sim1["sim_type"] == 0
    assert sim1["traffic_total"] == 1234
    assert sim1["present"] is True
    assert sim1["limit_enabled"] is True
    assert sim1["threshold"] == 500
    assert sim1["unit"] == "MB"
    assert sim1["reset_period"] == "month"
    assert sim1["day"] == 15
    assert sim1["hour"] == 4
    assert sim1["save_to_flash"] is True
    assert isinstance(sim1["days_until_reset"], int)
    assert sim1["days_until_reset"] >= 0

    assert sim2["slot"] == 2
    assert sim2["traffic_total"] == 0
    assert sim2["present"] is False
    assert sim2["limit_enabled"] is False
    assert sim2["days_until_reset"] is None


def test_normalise_traffic_config_4_8_when_no_sim_has_traffic() -> None:
    from custom_components.glinet_router.coordinator_helpers import _normalise_traffic_config

    response = {
        "save_to_flash": False,
        "sim1_traffic_total": 0,
        "sim2_traffic_total": 0,
    }

    sims = _normalise_traffic_config(response, is_firmware_4_9=False)

    assert len(sims) == 2
    assert all(sim["present"] is False for sim in sims)
    assert all(sim["days_until_reset"] is None for sim in sims)
    assert all(sim["save_to_flash"] is False for sim in sims)


def test_normalise_traffic_config_4_8_tolerates_missing_limit_block() -> None:
    from custom_components.glinet_router.coordinator_helpers import _normalise_traffic_config

    response = {
        "sim1_traffic_total": 42,
    }

    sims = _normalise_traffic_config(response, is_firmware_4_9=False)

    sim1 = sims[0]
    assert sim1["slot"] == 1
    assert sim1["traffic_total"] == 42
    assert sim1["limit_enabled"] is False
    assert sim1["threshold"] is None
    assert sim1["unit"] is None
    assert sim1["reset_period"] is None


def test_normalise_traffic_config_4_9_with_traffic_and_limit() -> None:
    from custom_components.glinet_router.coordinator_helpers import _normalise_traffic_config

    response = {
        "save_to_flash": True,
        "traffic": [
            {"slot": 1, "type": 0, "traffic_total": 5000},
            {"slot": 2, "type": 0, "traffic_total": 0},
        ],
        "limit": [
            {
                "slot": 1,
                "type": 0,
                "enable": True,
                "threshold": 10,
                "unit": "GB",
                "reset_period": "month",
                "day": 5,
                "hour": 12,
            }
        ],
    }

    sims = _normalise_traffic_config(response, is_firmware_4_9=True)

    sim1, sim2 = sims
    assert sim1["slot"] == 1
    assert sim1["sim_type"] == 0
    assert sim1["traffic_total"] == 5000
    assert sim1["present"] is True
    assert sim1["limit_enabled"] is True
    assert sim1["threshold"] == 10
    assert sim1["unit"] == "GB"
    assert sim1["reset_period"] == "month"
    assert sim1["day"] == 5
    assert sim1["hour"] == 12
    assert sim1["save_to_flash"] is True

    assert sim2["slot"] == 2
    assert sim2["present"] is False
    assert sim2["limit_enabled"] is False
    assert sim2["threshold"] is None


def test_normalise_traffic_config_4_9_handles_only_traffic_array() -> None:
    from custom_components.glinet_router.coordinator_helpers import _normalise_traffic_config

    response = {
        "save_to_flash": False,
        "traffic": [
            {"slot": 1, "type": 0, "traffic_total": 100},
        ],
    }

    sims = _normalise_traffic_config(response, is_firmware_4_9=True)

    assert len(sims) == 1
    sim1 = sims[0]
    assert sim1["slot"] == 1
    assert sim1["traffic_total"] == 100
    assert sim1["present"] is True
    assert sim1["limit_enabled"] is False
    assert sim1["save_to_flash"] is False


def test_normalise_traffic_config_4_9_handles_esim_type() -> None:
    from custom_components.glinet_router.coordinator_helpers import _normalise_traffic_config

    response = {
        "traffic": [
            {"slot": 1, "type": 1, "traffic_total": 2500},
        ],
    }

    sims = _normalise_traffic_config(response, is_firmware_4_9=True)

    assert sims[0]["sim_type"] == 1
    assert sims[0]["present"] is True


def test_normalise_traffic_config_returns_empty_for_non_dict() -> None:
    from custom_components.glinet_router.coordinator_helpers import _normalise_traffic_config

    assert _normalise_traffic_config(None, is_firmware_4_9=True) == []
    assert _normalise_traffic_config("not-a-dict", is_firmware_4_9=False) == []


def test_compute_days_until_reset_disabled_returns_none() -> None:
    from custom_components.glinet_router.coordinator_helpers import _compute_days_until_reset

    record = {
        "limit_enabled": False,
        "reset_period": "month",
        "day": 1,
        "hour": 0,
        "month": 1,
    }
    assert _compute_days_until_reset(record) is None


def test_compute_days_until_reset_unknown_period_returns_none() -> None:
    from custom_components.glinet_router.coordinator_helpers import _compute_days_until_reset

    record = {
        "limit_enabled": True,
        "reset_period": "fortnight",
        "day": 1,
        "hour": 0,
        "month": 1,
    }
    assert _compute_days_until_reset(record) is None


def test_compute_days_until_reset_month_anchor_in_future() -> None:
    from datetime import datetime
    from unittest.mock import patch

    from custom_components.glinet_router.coordinator_helpers import _compute_days_until_reset

    # Pin "now" so the expected day count is exact, not a loose range.
    frozen = datetime(2026, 3, 10, 0, 0, 0)
    with patch("custom_components.glinet_router.coordinator_helpers.utcnow", return_value=frozen):
        record = {
            "limit_enabled": True,
            "reset_period": "month",
            "day": 20,
            "hour": 0,
            "month": 3,
        }
        assert _compute_days_until_reset(record) == 10

        # 2026-03-05 already passed, so the anchor rolls to 2026-04-05: 26 days.
        record["day"] = 5
        assert _compute_days_until_reset(record) == 26


def test_cellular_traffic_sensor_value_fns_return_per_slot_values() -> None:
    from custom_components.glinet_router.entities.sensor import (
        CellularTrafficSensor,
    )
    from custom_components.glinet_router.entities.sensor_descriptions import (
        _build_cellular_traffic_descriptions,
        _get_traffic_sim,
        _traffic_sim_present,
    )

    hub = types.SimpleNamespace(
        device_mac="00:11:22:33:44:55",
        device_info={},
        hass=object(),
        last_update_success=True,
        traffic_sim_data={
            1: {
                "slot": 1,
                "sim_type": 0,
                "traffic_total": 4096,
                "limit_enabled": True,
                "threshold": 10,
                "unit": "GB",
                "reset_period": "month",
                "day": 1,
                "hour": 0,
                "month": 1,
                "save_to_flash": True,
                "present": True,
                "days_until_reset": 12,
            },
            2: {
                "slot": 2,
                "sim_type": 0,
                "traffic_total": 0,
                "limit_enabled": False,
                "threshold": None,
                "unit": None,
                "reset_period": None,
                "day": None,
                "hour": None,
                "month": None,
                "save_to_flash": False,
                "present": False,
                "days_until_reset": None,
            },
        },
    )

    assert _traffic_sim_present(hub, 1) is True
    assert _get_traffic_sim(hub, 1)["traffic_total"] == 4096
    assert _traffic_sim_present(hub, 2) is False

    descs = _build_cellular_traffic_descriptions(1, 0)
    by_key = {d.key: d for d in descs}
    assert by_key["traffic_total"].value_fn(hub, 1, 0) == 4096
    assert by_key["days_until_reset"].value_fn(hub, 1, 0) == 12
    assert by_key["data_limit"].value_fn(hub, 1, 0) == 10 * 1024**3

    for d in descs:
        assert d.value_fn(hub, 2, 0) is None

    traffic_sensor = CellularTrafficSensor(hub=hub, entity_description=by_key["traffic_total"])
    assert traffic_sensor.unique_id == (
        "uid/00:11:22:33:44:55/cellular_traffic_sim_1_0_traffic_total"
    )
    assert traffic_sensor.translation_key == "traffic_total"
    assert traffic_sensor.translation_placeholders == {"sim": "SIM 1"}
    assert traffic_sensor.native_value == 4096
    assert traffic_sensor.available is True

    data_limit_sensor = CellularTrafficSensor(hub=hub, entity_description=by_key["data_limit"])
    attrs = data_limit_sensor.extra_state_attributes
    assert attrs["slot"] == 1
    assert attrs["sim_type"] == 0
    assert attrs["limit_enabled"] is True
    assert attrs["unit"] == "GB"
    assert attrs["reset_period"] == "month"
    assert attrs["day"] == 1
    assert attrs["hour"] == 0
    assert attrs["save_to_flash"] is True

    slot2_sensor = CellularTrafficSensor(
        hub=hub,
        entity_description=_build_cellular_traffic_descriptions(2, 0)[0],
    )
    assert slot2_sensor.available is False
    assert slot2_sensor.native_value is None


def test_cellular_traffic_sensor_unavailable_when_sim_missing() -> None:
    from custom_components.glinet_router.entities.sensor import (
        CellularTrafficSensor,
        _build_cellular_traffic_descriptions,
    )

    hub = types.SimpleNamespace(
        device_mac="AA:BB:CC:DD:EE:FF",
        device_info={},
        hass=object(),
        last_update_success=True,
        traffic_sim_data={},
    )

    descs = _build_cellular_traffic_descriptions(3, 0)
    sensor = CellularTrafficSensor(hub=hub, entity_description=descs[0])
    assert sensor.available is False
    assert sensor.native_value is None


def test_register_cellular_limit_sensors_creates_only_when_limit_enabled() -> None:
    """Drive the real callback: a limit-enabled SIM yields the two limit sensors."""
    from unittest.mock import MagicMock, patch

    import homeassistant.helpers.entity_registry as er_module

    from custom_components.glinet_router.entities import sensor as sensor_module

    registry_store: dict[str, MagicMock] = {}

    def _async_get(_hass):
        return None

    def _async_entries(_registry, _eid):
        return list(registry_store.values())

    hub = MagicMock()
    hub.feature_enabled.return_value = True
    hub.device_mac = "00:11:22:33:44:55"
    hub.hass = MagicMock()
    hub._entry.entry_id = "test_entry"
    hub.traffic_sim_data = {
        1: {
            "slot": 1,
            "sim_type": 0,
            "present": True,
            "limit_enabled": True,
            "traffic_total": 100,
        },
    }

    added: list[str] = []

    def _capture(entities):
        for entity in entities:
            added.append(entity.unique_id)

    callback = sensor_module._make_register_cellular_limit_sensors_callback(hub, _capture)

    with (
        patch.object(er_module, "async_get", _async_get),
        patch.object(er_module, "async_entries_for_config_entry", _async_entries),
    ):
        callback()

    assert any("data_limit" in uid for uid in added)
    assert any("days_until_reset" in uid for uid in added)

    # A SIM without a limit must not create either sensor.
    added.clear()
    hub.traffic_sim_data[1]["limit_enabled"] = False
    with (
        patch.object(er_module, "async_get", _async_get),
        patch.object(er_module, "async_entries_for_config_entry", _async_entries),
    ):
        callback()
    assert added == []


async def test_register_cellular_limit_sensors_recreates_after_cleanup(monkeypatch) -> None:
    from unittest.mock import MagicMock

    import homeassistant.helpers.entity_registry as er_module

    from custom_components.glinet_router.entities import sensor as sensor_module

    registry_store: dict[str, MagicMock] = {}

    def _make_entry(unique_id: str) -> MagicMock:
        entry = MagicMock()
        entry.unique_id = unique_id
        entry.entity_id = f"sensor.{unique_id.split('/')[-1]}"
        registry_store[unique_id] = entry
        return entry

    def _async_get(_hass):
        return None

    def _async_entries(_registry, _eid):
        return list(registry_store.values())

    # monkeypatch restores these even if an assertion fails midway.
    monkeypatch.setattr(er_module, "async_get", _async_get)
    monkeypatch.setattr(er_module, "async_entries_for_config_entry", _async_entries)

    hub = MagicMock()
    hub.feature_enabled.return_value = True
    hub.device_mac = "00:11:22:33:44:55"
    hub.hass = MagicMock()
    hub._entry.entry_id = "test_entry"
    hub.traffic_sim_data = {
        1: {
            "slot": 1,
            "sim_type": 0,
            "present": True,
            "limit_enabled": True,
            "traffic_total": 100,
        },
    }

    added: list = []

    def _capture(entities):
        for entity in entities:
            added.append(entity.unique_id)
            _make_entry(entity.unique_id)

    callback = sensor_module._make_register_cellular_limit_sensors_callback(hub, _capture)

    _make_entry("uid/00:11:22:33:44:55/cellular_traffic_sim_1_0_traffic_total")
    callback()
    assert any("data_limit" in uid for uid in added)
    assert any("days_until_reset" in uid for uid in added)

    added.clear()
    callback()
    assert added == []

    for uid in list(registry_store):
        if "data_limit" in uid or "days_until_reset" in uid:
            registry_store.pop(uid)
    callback()
    assert any("data_limit" in uid for uid in added)
    assert any("days_until_reset" in uid for uid in added)


def test_register_cellular_rat_sensors_adds_only_applicable_radios() -> None:
    from custom_components.glinet_router.entities import sensor as sensor_module

    hub = types.SimpleNamespace(
        feature_enabled=lambda feature: True,
        device_mac="00:11:22:33:44:55",
        device_info={},
        hass=object(),
        consume_removed_cellular_rat_keys=lambda: removed_keys,
        last_update_success=True,
        is_firmware_4_9_or_above=False,
        wan_status_monitors=None,
        kmwan_status={"interfaces": []},
        cellular_status={
            "modems": [
                {
                    "bus": "2-1",
                    "cell_info": {"type": "servingcell", "mode": "LTE FDD", "band": 3},
                    "cell_info_lte": {"type": "servingcell", "mode": "LTE FDD", "band": 3},
                    "cell_info_nr": {},
                }
            ]
        },
        track_devices=True,
    )
    registered: set[str] = set()
    added: list[str] = []
    removed_keys: set[str] = set()

    callback = sensor_module._make_register_cellular_rat_sensors_callback(
        hub, lambda entities: added.extend(e.unique_id for e in entities), registered
    )
    callback()

    assert any(uid.endswith("/cellular_band_lte") for uid in added)
    assert not any(uid.endswith("/cellular_band_nr") for uid in added)

    added.clear()
    callback()
    assert added == []


def test_register_cellular_rat_sensors_restores_a_removed_radio() -> None:
    """A radio that comes back must get its sensors re-added.

    The cleanup rule removes per-RAT sensors when a radio stops serving. If the
    modem serves that radio again the sensors have to return, otherwise a single
    dropout hides 5G until the integration is reloaded.
    """
    from custom_components.glinet_router.entities import sensor as sensor_module

    def _hub(rats: set[str], removed: set[str]) -> types.SimpleNamespace:
        cells = {
            "lte": {"type": "servingcell", "mode": "LTE FDD", "band": 3},
            "nr": {"type": "servingcell", "mode": "NR5G-NSA", "band": 78},
        }
        modem = {"bus": "2-1", "cell_info": {}, "cell_info_lte": {}, "cell_info_nr": {}}
        for rat in rats:
            modem[f"cell_info_{rat}"] = cells[rat]
            modem["cell_info"] = cells[rat]
        return types.SimpleNamespace(
            feature_enabled=lambda feature: True,
            device_mac="00:11:22:33:44:55",
            device_info={},
            hass=object(),
            consume_removed_cellular_rat_keys=lambda: set(removed),
            last_update_success=True,
            is_firmware_4_9_or_above=False,
            wan_status_monitors=None,
            kmwan_status={"interfaces": []},
            cellular_status={"modems": [modem]},
            track_devices=True,
        )

    registered: set[str] = set()
    added: list[str] = []
    hub = _hub({"lte"}, set())
    callback = sensor_module._make_register_cellular_rat_sensors_callback(
        hub, lambda entities: added.extend(e.unique_id for e in entities), registered
    )
    callback()
    assert not any(uid.endswith("/cellular_band_nr") for uid in added)
    assert "cellular_band_nr" not in registered

    added.clear()
    hub = _hub({"lte", "nr"}, {"cellular_band_nr", "cellular_rsrp_nr"})
    callback = sensor_module._make_register_cellular_rat_sensors_callback(
        hub, lambda entities: added.extend(e.unique_id for e in entities), registered
    )
    callback()

    assert any(uid.endswith("/cellular_band_nr") for uid in added)
    assert any(uid.endswith("/cellular_rsrp_nr") for uid in added)


def test_cellular_traffic_data_limit_sensors_require_limit_enabled() -> None:
    from custom_components.glinet_router.entities.sensor import (
        _build_cellular_traffic_descriptions,
    )

    descs = _build_cellular_traffic_descriptions(1, 0)
    by_key = {d.key: d for d in descs}
    assert by_key["traffic_total"].requires_limit is False
    assert by_key["days_until_reset"].requires_limit is True
    assert by_key["data_limit"].requires_limit is True


def test_data_limit_is_reported_in_bytes_using_the_router_unit() -> None:
    from custom_components.glinet_router.entities.sensor_descriptions import (
        _build_cellular_traffic_descriptions,
    )

    desc = {d.key: d for d in _build_cellular_traffic_descriptions(1, 0)}["data_limit"]
    hub = types.SimpleNamespace(
        traffic_sim_data={
            1: {
                "slot": 1,
                "sim_type": 0,
                "limit_enabled": True,
                "threshold": 5,
                "unit": "GB",
                "traffic_total": 1024,
            }
        }
    )
    assert desc.value_fn(hub, 1, 0) == 5 * 1024**3


def test_data_limit_is_unknown_without_a_recognised_unit() -> None:
    from custom_components.glinet_router.entities.sensor_descriptions import (
        _build_cellular_traffic_descriptions,
    )

    desc = {d.key: d for d in _build_cellular_traffic_descriptions(1, 0)}["data_limit"]
    hub = types.SimpleNamespace(
        traffic_sim_data={
            1: {
                "slot": 1,
                "sim_type": 0,
                "limit_enabled": True,
                "threshold": 5,
                "unit": None,
                "traffic_total": 1024,
            }
        }
    )
    assert desc.value_fn(hub, 1, 0) is None


def test_nsa_is_labelled_5g_nsa_even_without_the_lte_anchor() -> None:
    from custom_components.glinet_router.entities.sensor_descriptions import HUB_SENSORS

    desc = next(d for d in HUB_SENSORS if d.key == "cellular_mode")
    hub = types.SimpleNamespace(
        cellular_status={"modems": [{"cell_info_nr": {"mode": "NR5G-NSA", "band": 78}}]}
    )
    assert desc.value_fn(hub) == "5G NSA"


def test_every_hub_sensor_declares_an_mdi_icon() -> None:
    from custom_components.glinet_router.entities.sensor_descriptions import (
        CLIENT_BANDWIDTH_SENSORS,
        CLIENT_DIAGNOSTIC_SENSORS,
        HUB_SENSORS,
        SYSTEM_SENSORS,
        _build_cellular_traffic_descriptions,
    )

    descriptions = [
        *HUB_SENSORS,
        *SYSTEM_SENSORS,
        *CLIENT_BANDWIDTH_SENSORS,
        *CLIENT_DIAGNOSTIC_SENSORS,
        *_build_cellular_traffic_descriptions(1, 0),
    ]
    import json
    from pathlib import Path

    icons = json.loads(
        (
            Path(__file__).resolve().parents[1] / "custom_components/glinet_router/icons.json"
        ).read_text()
    )
    sensor_icons = icons["entity"]["sensor"]
    missing = [
        d.translation_key
        for d in descriptions
        if not str(sensor_icons.get(d.translation_key, {}).get("default", "")).startswith("mdi:")
    ]
    assert missing == []


def test_cellular_metrics_use_distinct_icons_per_metric_and_radio() -> None:

    import json
    from pathlib import Path

    sensor_icons = json.loads(
        (
            Path(__file__).resolve().parents[1] / "custom_components/glinet_router/icons.json"
        ).read_text()
    )["entity"]["sensor"]
    keys = (
        "cellular_band_lte",
        "cellular_band_nr",
        "cellular_rsrp_lte",
        "cellular_rsrp_nr",
        "cellular_rsrq_lte",
        "cellular_rsrq_nr",
        "cellular_sinr_lte",
        "cellular_sinr_nr",
    )
    icons = {key: sensor_icons[key]["default"] for key in keys}
    assert icons["cellular_band_lte"] != icons["cellular_band_nr"]
    assert icons["cellular_rsrp_lte"] != icons["cellular_rsrq_lte"] != icons["cellular_sinr_lte"]
    assert icons["cellular_sinr_lte"] != "mdi:signal-3g"
    assert set(icons.values()).isdisjoint({"mdi:signal-3g", "mdi:signal-cellular-outline"})


def test_system_status_sensor_reads_router_status() -> None:
    from custom_components.glinet_router.api.models import RouterStatus
    from custom_components.glinet_router.entities.sensor import SystemStatusSensor
    from custom_components.glinet_router.entities.sensor_descriptions import SYSTEM_SENSORS

    status = RouterStatus()
    status.temperature = 48
    hub = types.SimpleNamespace(
        device_mac="00:11:22:33:44:55", device_info={}, router_status=status
    )
    description = next(d for d in SYSTEM_SENSORS if d.key == "cpu_temp")
    sensor = SystemStatusSensor(hub, description)

    assert sensor.unique_id == "uid/00:11:22:33:44:55/system_cpu_temp"
    assert sensor.native_value == 48


def test_system_status_sensor_attributes_from_description() -> None:
    from custom_components.glinet_router.api.models import RouterStatus
    from custom_components.glinet_router.entities.sensor import SystemStatusSensor
    from custom_components.glinet_router.entities.sensor_descriptions import SYSTEM_SENSORS

    status = RouterStatus()
    status.memory_total = 100
    status.memory_free = 40
    hub = types.SimpleNamespace(
        device_mac="00:11:22:33:44:55", device_info={}, router_status=status
    )
    description = next(d for d in SYSTEM_SENSORS if d.key == "memory_use")
    sensor = SystemStatusSensor(hub, description)

    assert sensor.extra_state_attributes["memory_total"] == 100


def test_system_status_sensor_without_attributes_fn() -> None:
    from custom_components.glinet_router.entities.sensor import SystemStatusSensor
    from custom_components.glinet_router.entities.sensor_descriptions import SYSTEM_SENSORS

    hub = types.SimpleNamespace(device_mac="aa", device_info={}, router_status=None)
    description = next(d for d in SYSTEM_SENSORS if d.key == "cpu_temp")
    assert SystemStatusSensor(hub, description).extra_state_attributes is None


def test_hub_status_sensor_value_and_attributes() -> None:
    from custom_components.glinet_router.entities.sensor import HubStatusSensor
    from custom_components.glinet_router.entities.sensor_descriptions import HUB_SENSORS

    hub = types.SimpleNamespace(
        device_mac="00:11:22:33:44:55",
        device_info={},
        online_client_count=3,
        sms_messages={},
    )
    description = next(d for d in HUB_SENSORS if d.key == "connected_clients")
    sensor = HubStatusSensor(hub, description)

    assert sensor.unique_id == "uid/00:11:22:33:44:55/connected_clients"
    assert sensor.native_value == 3


def test_hub_status_sensor_without_attributes_fn() -> None:
    from custom_components.glinet_router.entities.sensor import HubStatusSensor
    from custom_components.glinet_router.entities.sensor_descriptions import HUB_SENSORS

    hub = types.SimpleNamespace(device_mac="aa", device_info={}, online_client_count=0)
    description = next(d for d in HUB_SENSORS if d.key == "connected_clients")
    assert HubStatusSensor(hub, description).extra_state_attributes is None


def test_hub_status_sensor_availability_rules() -> None:
    from custom_components.glinet_router.entities.sensor import HubStatusSensor
    from custom_components.glinet_router.entities.sensor_descriptions import HUB_SENSORS

    descriptions = {d.key: d for d in HUB_SENSORS}

    hub = types.SimpleNamespace(
        device_mac="aa",
        device_info={},
        cellular_status={"modems": []},
        repeater_status=None,
        last_update_success=True,
    )
    sensor = HubStatusSensor(hub, descriptions["repeater_ssid"])
    assert sensor.available is False

    from custom_components.glinet_router.models import RepeaterState

    hub.repeater_status = types.SimpleNamespace(
        state=RepeaterState.CONNECTED,
        connected=True,
        ssid="x",
        signal=-50,
        bssid="aa",
        ip="1.2.3.4",
        gateway="1.1.1.1",
        dns="8.8.8.8",
    )
    assert sensor.available is True

    ip_sensor = HubStatusSensor(hub, descriptions["repeater_ip"])
    assert ip_sensor.available is True


def test_wan_status_sensor_value_and_attributes() -> None:
    from custom_components.glinet_router.entities.sensor import WanStatusSensor

    hub = types.SimpleNamespace(
        device_mac="00:11:22:33:44:55",
        device_info={},
        wan_status_monitors=None,
        kmwan_status={
            "interfaces": [
                {"interface": "wan", "status_v4": 0, "status_v6": 1},
            ]
        },
    )
    sensor = WanStatusSensor(hub, "wan", {"ipv4", "ipv6"})

    assert sensor.unique_id == "uid/00:11:22:33:44:55/wan_status_wan"
    assert sensor.native_value == "Up"
    attrs = sensor.extra_state_attributes
    assert attrs["interface"] == "wan"
    assert attrs["ipv4_status"] == "Up"
    assert attrs["ipv6_status"] == "Down"


def test_wan_status_sensor_reports_down_and_unknown() -> None:
    from custom_components.glinet_router.entities.sensor import WanStatusSensor

    down_hub = types.SimpleNamespace(
        device_mac="aa",
        device_info={},
        kmwan_status={"interfaces": [{"interface": "wan", "status_v4": 1, "status_v6": 1}]},
    )
    assert WanStatusSensor(down_hub, "wan", {"ipv4"}).native_value == "Down"

    unknown_hub = types.SimpleNamespace(
        device_mac="aa", device_info={}, kmwan_status={"interfaces": []}
    )
    assert WanStatusSensor(unknown_hub, "wan", {"ipv4"}).native_value == "Unknown"


def test_uptime_sensor_tracks_router_uptime() -> None:
    from custom_components.glinet_router.api.models import RouterStatus
    from custom_components.glinet_router.entities.sensor import SystemUptimeSensor
    from custom_components.glinet_router.entities.sensor_descriptions import (
        SystemStatusEntityDescription,
    )

    status = RouterStatus()
    status.uptime = 3600
    hub = types.SimpleNamespace(
        device_mac="aa",
        device_info={},
        router_status=status,
    )
    description = SystemStatusEntityDescription(key="uptime", value_fn=lambda _: None)
    sensor = SystemUptimeSensor(hub, description)

    first = sensor.native_value
    assert first is not None
    assert sensor.native_value == first


def test_uptime_sensor_without_status() -> None:
    from custom_components.glinet_router.entities.sensor import SystemUptimeSensor
    from custom_components.glinet_router.entities.sensor_descriptions import (
        SystemStatusEntityDescription,
    )

    hub = types.SimpleNamespace(device_mac="aa", device_info={}, router_status=None)
    description = SystemStatusEntityDescription(key="uptime", value_fn=lambda _: None)
    assert SystemUptimeSensor(hub, description).native_value is None


def test_repeater_channel_sensor_reports_band() -> None:
    from custom_components.glinet_router.entities.sensor import RepeaterChannelSensor
    from custom_components.glinet_router.models import RepeaterState

    hub = types.SimpleNamespace(
        device_mac="aa",
        device_info={},
        repeater_status=types.SimpleNamespace(state=RepeaterState.CONNECTED, channel=36),
        last_update_success=True,
    )
    sensor = RepeaterChannelSensor(hub)

    assert sensor.unique_id == "uid/aa/repeater_channel"
    assert sensor.native_value == "5ghz"
    assert sensor.extra_state_attributes == {"channel": 36, "band": "5ghz"}
    assert sensor.available is True


def test_repeater_channel_sensor_without_status() -> None:
    from custom_components.glinet_router.entities.sensor import RepeaterChannelSensor

    hub = types.SimpleNamespace(
        device_mac="aa", device_info={}, repeater_status=None, last_update_success=True
    )
    sensor = RepeaterChannelSensor(hub)

    assert sensor.native_value is None
    assert sensor.extra_state_attributes is None
    assert sensor.available is False


def test_client_sensor_value_tracks_device() -> None:
    from custom_components.glinet_router.entities.sensor import ClientSensor
    from custom_components.glinet_router.entities.sensor_descriptions import (
        CLIENT_DIAGNOSTIC_SENSORS,
    )
    from custom_components.glinet_router.models import ClientDeviceInfo

    device = ClientDeviceInfo("aa:bb:cc:dd:ee:ff", "Phone")
    device.apply_update({"online": True, "ip": "10.0.0.5"})
    hub = types.SimpleNamespace(
        device_mac="aa",
        device_info={},
        router_device_id="dev",
        tracked_devices={"aa:bb:cc:dd:ee:ff": device},
    )
    description = next(d for d in CLIENT_DIAGNOSTIC_SENSORS if d.key == "ip_address")
    sensor = ClientSensor(hub, device, description)

    assert sensor.unique_id == "uid/client/aa:bb:cc:dd:ee:ff/ip_address"
    assert sensor.native_value == "10.0.0.5"


def test_get_cellular_ip_handles_malformed_status() -> None:
    from custom_components.glinet_router.entities.sensor_descriptions import _get_cellular_ip

    assert _get_cellular_ip(types.SimpleNamespace(cellular_status=None), "ipv4") is None
    assert _get_cellular_ip(types.SimpleNamespace(cellular_status={"modems": "x"}), "ipv4") is None
    assert (
        _get_cellular_ip(types.SimpleNamespace(cellular_status={"modems": ["bad"]}), "ipv4") is None
    )


def test_get_cellular_ip_reads_flat_and_nested_forms() -> None:
    from custom_components.glinet_router.entities.sensor_descriptions import _get_cellular_ip

    nested = types.SimpleNamespace(
        cellular_status={"modems": [{"network": {"ipv4": {"ip": "10.0.0.1"}}}]}
    )
    assert _get_cellular_ip(nested, "ipv4") == "10.0.0.1"

    flat = types.SimpleNamespace(cellular_status={"modems": [{"ipv4": {"ip": "10.0.0.2"}}]})
    assert _get_cellular_ip(flat, "ipv4") == "10.0.0.2"

    blank = types.SimpleNamespace(cellular_status={"modems": [{"ipv4": {"ip": ""}}]})
    assert _get_cellular_ip(blank, "ipv4") is None


def test_cell_rat_matches_modes() -> None:
    from custom_components.glinet_router.const import CELLULAR_RAT_LTE, CELLULAR_RAT_NR
    from custom_components.glinet_router.entities.sensor_descriptions import _cell_rat_matches

    assert _cell_rat_matches({}, CELLULAR_RAT_LTE) is False
    assert _cell_rat_matches({"mode": ""}, CELLULAR_RAT_NR) is True
    assert _cell_rat_matches({"mode": "NR5G-SA"}, CELLULAR_RAT_NR) is True
    assert _cell_rat_matches({"mode": "LTE FDD"}, CELLULAR_RAT_NR) is False


def test_traffic_helpers_tolerate_missing_records() -> None:
    from custom_components.glinet_router.entities.sensor_descriptions import (
        _cellular_traffic_attributes,
        _get_traffic_sim,
        _traffic_sim_limit_enabled,
        _traffic_sim_present,
    )

    hub = types.SimpleNamespace(traffic_sim_data=None)
    assert _get_traffic_sim(hub, 1) is None
    assert _traffic_sim_present(hub, 1) is False
    assert _traffic_sim_limit_enabled(hub, 1) is False
    assert _cellular_traffic_attributes(hub, 1) is None

    hub = types.SimpleNamespace(traffic_sim_data={1: "not-a-dict"})
    assert _get_traffic_sim(hub, 1) is None


def test_traffic_present_falls_back_to_totals() -> None:
    from custom_components.glinet_router.entities.sensor_descriptions import _traffic_sim_present

    hub = types.SimpleNamespace(traffic_sim_data={1: {"traffic_total": 5}, 2: {"traffic_total": 0}})
    assert _traffic_sim_present(hub, 1) is True
    assert _traffic_sim_present(hub, 2) is False


def test_repeater_state_value_and_attributes() -> None:
    from custom_components.glinet_router.entities.sensor_descriptions import (
        _repeater_state_attributes,
        _repeater_state_value,
    )
    from custom_components.glinet_router.models import RepeaterState

    hub = types.SimpleNamespace(repeater_status=None)
    assert _repeater_state_value(hub) is None
    assert _repeater_state_attributes(hub) is None

    hub.repeater_status = types.SimpleNamespace(state=RepeaterState.CONNECTED)
    assert _repeater_state_value(hub) == "connected"

    hub.repeater_status = types.SimpleNamespace(
        state=RepeaterState.CONNECTED,
        bssid="aa",
        fail_type=None,
        device="d",
        wifi_generation="wifi6",
        eap=False,
        bare_mode=True,
    )
    attrs = _repeater_state_attributes(hub)
    assert attrs == {
        "bssid": "aa",
        "device": "d",
        "wifi_generation": "wifi6",
        "eap": False,
        "bare_mode": True,
    }

    hub.repeater_status = types.SimpleNamespace(
        state=RepeaterState.CONNECTED,
        bssid="",
        fail_type=None,
        device=None,
        wifi_generation="",
        eap=None,
        bare_mode=None,
    )
    assert _repeater_state_attributes(hub) is None


def test_usage_percent_and_mcu_helpers() -> None:
    from custom_components.glinet_router.api.models import RouterStatus
    from custom_components.glinet_router.entities.sensor_descriptions import (
        _battery_charging_status,
        _calc_usage_percent,
        _mcu_value,
    )

    assert _calc_usage_percent(None, 0) is None
    assert _calc_usage_percent(0, 0) is None
    assert _calc_usage_percent(100, -1) is None
    assert _calc_usage_percent(100, 40) == 60
    assert _calc_usage_percent(100, 200) is None

    assert _mcu_value(types.SimpleNamespace(router_status=None), "x") is None
    status = RouterStatus()
    status.mcu = {"charging_status": 1}
    hub = types.SimpleNamespace(router_status=status)
    assert _mcu_value(hub, "charging_status") == 1
    assert _battery_charging_status(hub) == "charging"

    status.mcu = {"charging_status": 0}
    assert _battery_charging_status(hub) == "not_charging"

    status.mcu = {"charging_status": "weird"}
    assert _battery_charging_status(hub) is None


def test_load_average_helper_handles_missing_values() -> None:
    from custom_components.glinet_router.api.models import RouterStatus
    from custom_components.glinet_router.entities.sensor_descriptions import (
        _load_average_at,
    )

    assert _load_average_at(None, 0) is None
    assert _load_average_at(RouterStatus(load_average=[]), 0) is None
    assert _load_average_at(RouterStatus(load_average=[1.5]), 2) is None
    assert _load_average_at(RouterStatus(load_average=[1.5, 2.5, 3.5]), 2) == 3.5


def test_cellular_ip_sensor_survives_malformed_status() -> None:
    from types import SimpleNamespace

    from custom_components.glinet_router.entities.sensor_descriptions import (
        _get_cellular_ip,
    )

    assert _get_cellular_ip(SimpleNamespace(cellular_status=None), "ipv4") is None
    assert _get_cellular_ip(SimpleNamespace(cellular_status={}), "ipv4") is None
    assert _get_cellular_ip(SimpleNamespace(cellular_status={"modems": []}), "ipv4") is None
    assert _get_cellular_ip(SimpleNamespace(cellular_status={"modems": ["bad"]}), "ipv4") is None


def test_byte_rounding_collapses_recorder_noise() -> None:
    from custom_components.glinet_router.entities.sensor_descriptions import _round_bytes

    # Values inside the same kilobyte must produce the same state, or the
    # recorder stores a row per poll.
    assert _round_bytes(1_000_000) == _round_bytes(1_000_500)
    assert _round_bytes(2048) == 2048
    assert _round_bytes(None) is None
    assert _round_bytes("x") is None


def test_serving_cell_id_prefers_nr_then_falls_back_to_lte() -> None:
    from types import SimpleNamespace

    from custom_components.glinet_router.entities.sensor_descriptions import (
        _serving_cell_id,
    )

    def hub_with(lte, nr):
        modem = {}
        if lte:
            modem["cell_info_lte"] = {"id": lte}
        if nr:
            modem["cell_info_nr"] = {"id": nr}
        return SimpleNamespace(
            cellular_status={"modems": [modem]},
            feature_enabled=lambda _f: True,
        )

    assert _serving_cell_id(hub_with("111", "222")) == "222"
    assert _serving_cell_id(hub_with("111", None)) == "111"
    assert _serving_cell_id(hub_with(None, None)) is None


def test_sensors_only_use_units_home_assistant_recognises() -> None:
    """An unrecognised unit breaks long-term statistics.

    Home Assistant stores statistics keyed on the unit. Introducing a unit where
    there was none (e.g. "clients") makes it refuse to compile new statistics
    against the existing rows, silently stopping the history.
    """
    from homeassistant.const import (
        PERCENTAGE,
        UnitOfInformation,
        UnitOfTemperature,
    )
    from homeassistant.util.unit_conversion import DataRateConverter

    from custom_components.glinet_router.entities.sensor_descriptions import (
        CLIENT_BANDWIDTH_SENSORS,
        CLIENT_DIAGNOSTIC_SENSORS,
        HUB_SENSORS,
        SYSTEM_SENSORS,
    )

    allowed = {
        *UnitOfTemperature,
        *UnitOfInformation,
        PERCENTAGE,
        "",
        None,
        "B/s",
        "dB",
        "dBm",
        "RPM",
        "d",
        "s",
    }
    allowed.update(DataRateConverter.VALID_UNITS)

    descriptions = [
        *SYSTEM_SENSORS,
        *HUB_SENSORS,
        *CLIENT_BANDWIDTH_SENSORS,
        *CLIENT_DIAGNOSTIC_SENSORS,
    ]
    offenders = [
        (d.key, d.native_unit_of_measurement)
        for d in descriptions
        if d.native_unit_of_measurement not in allowed
    ]
    assert offenders == [], (
        "these units are not convertible by Home Assistant, which suppresses "
        f"long-term statistics: {offenders}"
    )


def test_count_sensors_are_statistic_worthy_without_a_bespoke_unit() -> None:
    """Counts stay unitless, which is what their statistics were built on."""
    from custom_components.glinet_router.entities.sensor_descriptions import HUB_SENSORS

    counts = {
        "connected_clients",
        "sms_messages",
        "firewall_rules",
        "port_forwards",
        "wg_server_users",
        "ovpn_server_users",
    }
    for description in HUB_SENSORS:
        if description.key in counts:
            # Counts stay unitless. Home Assistant keys statistics on the unit,
            # so introducing one where there was none suppresses the history.
            assert description.native_unit_of_measurement is None, description.key
            assert description.state_class == "measurement", description.key


def test_battery_charging_status_accepts_numeric_strings() -> None:
    from custom_components.glinet_router.entities.sensor_descriptions import (
        _battery_charging_status,
    )

    def hub(value):
        status = types.SimpleNamespace(mcu={"charging_status": value})
        return types.SimpleNamespace(router_status=status)

    assert _battery_charging_status(hub(1)) == "charging"
    assert _battery_charging_status(hub(0)) == "not_charging"
    assert _battery_charging_status(hub("1")) == "charging"
    assert _battery_charging_status(hub("0")) == "not_charging"
    assert _battery_charging_status(hub("bad")) is None
    assert _battery_charging_status(hub(True)) is None
