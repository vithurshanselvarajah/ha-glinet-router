from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.glinet_router.api.models import RouterStatus
from custom_components.glinet_router.const import (
    DOMAIN,
    FEATURE_MCU_BATTERY,
    FEATURE_PARENTAL_CONTROL,
    FEATURE_REPEATER,
)
from custom_components.glinet_router.entities.binary_sensor import (
    FanRunningBinarySensor,
    GLinetBatteryAbnormalBinarySensor,
    GLinetParentalControlGroupOverrideBinarySensor,
    RepeaterBareModeBinarySensor,
    RepeaterConnectedBinarySensor,
    async_setup_entry,
)
from custom_components.glinet_router.models import ParentalGroup


def _hub(**overrides) -> MagicMock:
    hub = MagicMock()
    hub.device_mac = "00:11:22:33:44:55"
    hub.device_info = {"identifiers": {("glinet_router", "aa")}}
    hub.parental_groups = {}
    hub.repeater_status = None
    hub.router_status = None
    hub.feature_enabled.return_value = True
    for key, value in overrides.items():
        setattr(hub, key, value)
    return hub


async def test_repeater_connected_exposes_status_attributes() -> None:
    status = SimpleNamespace(
        ssid="cafe",
        bssid="aa:bb",
        signal=-55,
        wifi_generation="wifi6",
        eap=False,
        bare_mode=True,
    )
    hub = _hub(repeater_connected=True, repeater_status=status)
    sensor = RepeaterConnectedBinarySensor(hub)

    assert sensor.is_on is True
    assert sensor.unique_id == "uid/00:11:22:33:44:55/repeater_connected"
    attrs = sensor.extra_state_attributes
    assert attrs["ssid"] == "cafe"
    assert attrs["bssid"] == "aa:bb"
    assert attrs["signal"] == -55
    assert attrs["wifi_generation"] == "wifi6"
    assert attrs["eap"] is False
    assert attrs["bare_mode"] is True


async def test_repeater_connected_without_status_has_no_attributes() -> None:
    sensor = RepeaterConnectedBinarySensor(_hub(repeater_connected=False))
    assert sensor.is_on is False
    assert sensor.extra_state_attributes is None


async def test_repeater_connected_omits_empty_fields() -> None:
    status = SimpleNamespace(
        ssid="",
        bssid="",
        signal=None,
        wifi_generation="",
        eap=None,
        bare_mode=None,
    )
    sensor = RepeaterConnectedBinarySensor(_hub(repeater_status=status))
    assert sensor.extra_state_attributes is None


async def test_repeater_bare_mode_reports_flag() -> None:
    sensor = RepeaterBareModeBinarySensor(_hub(repeater_bare_mode=True))
    assert sensor.is_on is True
    assert sensor.unique_id == "uid/00:11:22:33:44:55/repeater_bare_mode"


async def test_fan_running_exposes_speed_and_threshold() -> None:
    hub = _hub(fan_running=True, fan_speed=1200, fan_temperature_threshold=80)
    sensor = FanRunningBinarySensor(hub)

    assert sensor.is_on is True
    assert sensor.unique_id == "uid/00:11:22:33:44:55/fan_running"
    assert sensor.extra_state_attributes == {"speed": 1200, "temperature_threshold": 80}


async def test_fan_running_without_values_has_no_attributes() -> None:
    hub = _hub(fan_running=False, fan_speed=None, fan_temperature_threshold=None)
    assert FanRunningBinarySensor(hub).extra_state_attributes is None


async def test_battery_abnormal_reports_unknown_without_mcu_data() -> None:
    hub = _hub(router_status=RouterStatus())
    sensor = GLinetBatteryAbnormalBinarySensor(hub)

    assert sensor.is_on is None
    assert sensor.unique_id == "uid/00:11:22:33:44:55/battery_abnormal"


async def test_battery_abnormal_reports_flag_and_type() -> None:
    status = RouterStatus()
    status.mcu = {"abnormal": 1, "abnormal_type": 2}
    sensor = GLinetBatteryAbnormalBinarySensor(_hub(router_status=status))

    assert sensor.is_on is True
    assert sensor.extra_state_attributes == {"abnormal_type": 2}


async def test_battery_abnormal_without_router_status() -> None:
    sensor = GLinetBatteryAbnormalBinarySensor(_hub(router_status=None))
    assert sensor.is_on is None
    assert sensor.extra_state_attributes is None


async def test_parental_override_reports_group_state() -> None:
    group = ParentalGroup(id="g1", name="Kids")
    group.brief = True
    group.rule = "block_all"
    group.active_rule_id = 3
    group.active_schedule_ids = [1, 2]

    hub = _hub(parental_groups={"g1": group})
    sensor = GLinetParentalControlGroupOverrideBinarySensor(hub, group)

    assert sensor.is_on is True
    assert sensor.name == "Parental control Kids override"
    assert sensor.unique_id == "uid/00:11:22:33:44:55/parental_control_group_g1_override"
    assert sensor.extra_state_attributes == {
        "rule": "block_all",
        "active_rule_id": 3,
        "active_schedule_ids": [1, 2],
    }


async def test_parental_override_without_details_has_no_attributes() -> None:
    group = ParentalGroup(id="g1", name="Kids")
    group.brief = False

    hub = _hub(parental_groups={})
    sensor = GLinetParentalControlGroupOverrideBinarySensor(hub, group)

    assert sensor.is_on is False
    assert sensor.extra_state_attributes is None


async def test_binary_sensor_platform_gates_optional_features(hass: HomeAssistant) -> None:
    hub = _hub()
    hub.feature_enabled.side_effect = lambda feature: (
        feature
        in {
            FEATURE_REPEATER,
            FEATURE_PARENTAL_CONTROL,
            FEATURE_MCU_BATTERY,
        }
    )
    hub.parental_groups = {"g1": ParentalGroup(id="g1", name="Kids")}
    entry = MockConfigEntry(domain=DOMAIN, unique_id="aa", data={})
    entry.add_to_hass(hass)
    entry.runtime_data = hub
    add = MagicMock()

    await async_setup_entry(hass, entry, add)

    names = {type(entity).__name__ for entity in add.call_args_list[0].args[0]}
    assert {
        "RepeaterConnectedBinarySensor",
        "RepeaterBareModeBinarySensor",
        "FanRunningBinarySensor",
        "GLinetParentalControlGroupOverrideBinarySensor",
        "GLinetBatteryAbnormalBinarySensor",
    } <= names


async def test_binary_sensor_platform_skips_disabled_features(hass: HomeAssistant) -> None:
    hub = _hub()
    hub.feature_enabled.return_value = False
    entry = MockConfigEntry(domain=DOMAIN, unique_id="aa", data={})
    entry.add_to_hass(hass)
    entry.runtime_data = hub
    add = MagicMock()

    await async_setup_entry(hass, entry, add)

    names = {type(entity).__name__ for entity in add.call_args_list[0].args[0]}
    assert names == {"FanRunningBinarySensor"}
