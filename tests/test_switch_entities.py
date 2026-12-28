from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.glinet_router.entities.switch_core import LedSwitch, WifiApSwitch
from custom_components.glinet_router.entities.switch_features import (
    AdGuardDnsEnabledSwitch,
    AdGuardEnabledSwitch,
    RepeaterAutoSwitchSwitch,
    RepeaterBareModeSwitch,
    RepeaterSmartReconnectSwitch,
)
from custom_components.glinet_router.entities.switch_firewall import (
    GLinetDMZSwitch,
    GLinetWANAccessSwitch,
)
from custom_components.glinet_router.entities.switch_parental import (
    GLinetClientInternetAccessSwitch,
    GLinetParentalControlGlobalSwitch,
    GLinetParentalControlGroupSwitch,
)
from custom_components.glinet_router.models import ClientDeviceInfo, ParentalGroup, WifiInterface


def _hub(**overrides) -> MagicMock:
    hub = MagicMock()
    hub.device_mac = "00:11:22:33:44:55"
    hub.router_device_id = "dev"
    hub.device_info = {"identifiers": {("glinet_router", "aa")}}
    hub.wifi_interfaces = {}
    hub.led_enabled = True
    hub.adguard_status = SimpleNamespace(enabled=True, dns_enabled=False)
    hub._dmz_config = {"enabled": True, "dest_ip": "10.0.0.2"}
    hub._wan_access = {"enable_ping": True}
    hub.parental_control_enabled = True
    hub.parental_groups = {}
    hub.async_request_refresh = AsyncMock()
    hub.set_wifi_interface_enabled = AsyncMock()
    hub.set_led_enabled = AsyncMock()
    hub.set_repeater_auto_switch = AsyncMock()
    hub.set_repeater_bare_mode = AsyncMock()
    hub.set_repeater_smart_reconnect = AsyncMock()
    hub.set_adguard_enabled = AsyncMock()
    hub.set_adguard_dns_enabled = AsyncMock()
    hub.set_dmz_config = AsyncMock()
    hub.set_wan_access = AsyncMock()
    hub.set_parental_control_enabled = AsyncMock()
    hub.set_group_enabled = AsyncMock()
    for key, value in overrides.items():
        setattr(hub, key, value)
    return hub


def _iface(name="wifi0", ssid="home", enabled=True) -> WifiInterface:
    return WifiInterface(
        name=name,
        enabled=enabled,
        ssid=ssid,
        guest=False,
        hidden=False,
        encryption="wpa2",
    )


async def test_wifi_switch_identity_and_state() -> None:
    hub = _hub(wifi_interfaces={"wifi0": _iface()})
    switch = WifiApSwitch(hub, "wifi0", _iface())

    assert switch.unique_id == "uid/00:11:22:33:44:55/iface_wifi0"
    assert switch.name == "home"
    assert switch.is_on is True
    assert switch.extra_state_attributes["interface"] == "wifi0"
    assert switch.extra_state_attributes["encryption"] == "wpa2"


async def test_wifi_switch_falls_back_to_interface_name() -> None:
    switch = WifiApSwitch(_hub(), "wifi0", _iface(ssid=""))
    assert switch.name == "wifi0"


async def test_wifi_switch_turns_on_and_off() -> None:
    hub = _hub(wifi_interfaces={"wifi0": _iface()})
    switch = WifiApSwitch(hub, "wifi0", _iface())

    await switch.async_turn_on()
    hub.set_wifi_interface_enabled.assert_awaited_with("wifi0", True)

    await switch.async_turn_off()
    hub.set_wifi_interface_enabled.assert_awaited_with("wifi0", False)


async def test_wifi_switch_raises_on_failure() -> None:
    hub = _hub(wifi_interfaces={"wifi0": _iface()})
    hub.set_wifi_interface_enabled = AsyncMock(side_effect=OSError("down"))
    switch = WifiApSwitch(hub, "wifi0", _iface())

    with pytest.raises(HomeAssistantError) as err:
        await switch.async_turn_on()

    assert err.value.translation_key == "switch_action_failed"
    assert err.value.translation_placeholders["action"] == "Unable to enable WiFi interface wifi0"


async def test_led_switch_toggles() -> None:
    hub = _hub()
    switch = LedSwitch(hub)

    assert switch.unique_id == "uid/00:11:22:33:44:55/led"
    assert switch.name == "System LED"
    assert switch.is_on is True

    await switch.async_turn_on()
    await switch.async_turn_off()

    hub.set_led_enabled.assert_any_await(True)
    hub.set_led_enabled.assert_any_await(False)


@pytest.mark.parametrize(
    ("cls", "suffix", "attr", "setter", "kwargs"),
    [
        (
            RepeaterAutoSwitchSwitch,
            "repeater_auto_switch",
            "repeater_auto_switch",
            "set_repeater_auto_switch",
            {},
        ),
        (
            RepeaterBareModeSwitch,
            "repeater_bare_mode",
            "repeater_bare_mode",
            "set_repeater_bare_mode",
            {},
        ),
        (
            RepeaterSmartReconnectSwitch,
            "repeater_smart_reconnect",
            "repeater_smart_reconnect",
            "set_repeater_smart_reconnect",
            {},
        ),
    ],
)
async def test_repeater_feature_switches(cls, suffix, attr, setter, kwargs) -> None:
    hub = _hub(**{attr: True})
    switch = cls(hub)

    assert switch.unique_id == f"uid/00:11:22:33:44:55/{suffix}"
    assert switch.is_on is True

    await switch.async_turn_on()
    await switch.async_turn_off()

    getattr(hub, setter).assert_any_await(True)
    getattr(hub, setter).assert_any_await(False)


async def test_adguard_switches_reflect_status() -> None:
    hub = _hub()
    enabled = AdGuardEnabledSwitch(hub)
    dns = AdGuardDnsEnabledSwitch(hub)

    assert enabled.is_on is True
    assert dns.is_on is False
    assert enabled.icon == "mdi:shield-check"
    assert dns.icon == "mdi:dns"

    await enabled.async_turn_on()
    await dns.async_turn_off()

    hub.set_adguard_enabled.assert_awaited_with(True)
    hub.set_adguard_dns_enabled.assert_awaited_with(False)


async def test_adguard_switches_unknown_without_status() -> None:
    hub = _hub(adguard_status=None)
    assert AdGuardEnabledSwitch(hub).is_on is None
    assert AdGuardDnsEnabledSwitch(hub).is_on is None


async def test_dmz_switch_reads_config_and_enables_with_a_destination() -> None:
    hub = _hub()
    switch = GLinetDMZSwitch(hub)

    assert switch.unique_id == "uid/00:11:22:33:44:55/firewall_dmz"
    assert switch.is_on is True
    assert switch.extra_state_attributes == {"destination_ip": "10.0.0.2"}

    await switch.async_turn_on()
    hub.set_dmz_config.assert_awaited_with(True)

    await switch.async_turn_off()
    hub.set_dmz_config.assert_awaited_with(False)


async def test_dmz_switch_refuses_to_enable_without_a_destination() -> None:
    hub = _hub()
    hub._dmz_config = {"enabled": False, "dest_ip": None}
    switch = GLinetDMZSwitch(hub)

    with pytest.raises(HomeAssistantError) as err:
        await switch.async_turn_on()

    assert err.value.translation_key == "dmz_requires_destination"
    hub.set_dmz_config.assert_not_called()


async def test_wan_access_switch_toggles_its_protocol() -> None:
    hub = _hub()
    switch = GLinetWANAccessSwitch(hub, "ping", "WAN Ping", "mdi:wan")

    assert switch.unique_id == "uid/00:11:22:33:44:55/wan_access_ping"
    assert switch.name == "WAN Ping"
    assert switch.icon == "mdi:wan"
    assert switch.is_on is True

    await switch.async_turn_off()
    hub.set_wan_access.assert_awaited_once()
    args, _ = hub.set_wan_access.await_args
    assert args[0]["enable_ping"] is False


async def test_parental_global_switch_toggles_feature() -> None:
    hub = _hub()
    switch = GLinetParentalControlGlobalSwitch(hub)

    assert switch.unique_id == "uid/00:11:22:33:44:55/parental_control"
    assert switch.is_on is True

    await switch.async_turn_off()
    hub.set_parental_control_enabled.assert_awaited_with(False)


async def test_parental_group_switch_uses_live_group() -> None:
    group = ParentalGroup(id="g1", name="Kids")
    group.enabled = True
    hub = _hub(parental_groups={"g1": group})
    switch = GLinetParentalControlGroupSwitch(hub, group)

    assert switch.unique_id == "uid/00:11:22:33:44:55/parental_control_group_g1"
    assert switch.name == "Parental control Kids"
    assert switch.is_on is True

    await switch.async_turn_on()
    hub.set_group_enabled.assert_awaited_with("g1", True)


async def test_client_internet_access_switch() -> None:
    hub = _hub()
    hub.device_internet_access_enabled = MagicMock(return_value=True)
    hub.access_control_mode = "black"
    hub.set_single_device_block = AsyncMock()
    device = ClientDeviceInfo("aa:bb:cc:dd:ee:ff", "Phone")
    switch = GLinetClientInternetAccessSwitch(hub, device)

    assert switch.unique_id == "uid/client/aa:bb:cc:dd:ee:ff/internet_access"
    assert switch.name == "Internet access"
    assert switch.is_on is True
    assert switch.extra_state_attributes == {"access_control_mode": "black"}

    await switch.async_turn_on()
    hub.set_single_device_block.assert_awaited_with("aa:bb:cc:dd:ee:ff", False)

    await switch.async_turn_off()
    hub.set_single_device_block.assert_awaited_with("aa:bb:cc:dd:ee:ff", True)


async def test_adguard_switches_expose_translation_keys() -> None:
    hub = _hub()
    assert AdGuardEnabledSwitch(hub).translation_key == "adguard_enabled"
    assert AdGuardDnsEnabledSwitch(hub).translation_key == "adguard_dns_enabled"


async def test_adguard_switch_unique_ids() -> None:
    hub = _hub()
    assert AdGuardEnabledSwitch(hub).unique_id == "uid/00:11:22:33:44:55/adguard_enabled"
    assert AdGuardDnsEnabledSwitch(hub).unique_id == "uid/00:11:22:33:44:55/adguard_dns_enabled"


async def test_wan_access_switch_turns_protocol_on() -> None:
    hub = _hub()
    hub._wan_access = {"enable_ping": False}
    switch = GLinetWANAccessSwitch(hub, "ping", "WAN Ping", "mdi:wan")

    await switch.async_turn_on()

    args, _ = hub.set_wan_access.await_args
    assert args[0]["enable_ping"] is True


async def test_parental_global_switch_name() -> None:
    assert GLinetParentalControlGlobalSwitch(_hub()).name == "Parental control"


async def test_parental_group_switch_turns_off() -> None:
    group = ParentalGroup(id="g1", name="Kids")
    group.enabled = False
    hub = _hub(parental_groups={"g1": group})
    switch = GLinetParentalControlGroupSwitch(hub, group)

    await switch.async_turn_off()

    hub.set_group_enabled.assert_awaited_with("g1", False)


async def test_repeater_auto_switch_name() -> None:
    assert RepeaterAutoSwitchSwitch(_hub()).name == "Repeater auto-switch networks"


async def test_adguard_switches_turn_off() -> None:
    hub = _hub()
    await AdGuardEnabledSwitch(hub).async_turn_off()
    await AdGuardDnsEnabledSwitch(hub).async_turn_off()

    hub.set_adguard_enabled.assert_awaited_with(False)
    hub.set_adguard_dns_enabled.assert_awaited_with(False)


async def test_adguard_dns_switch_turns_on() -> None:
    hub = _hub()
    await AdGuardDnsEnabledSwitch(hub).async_turn_on()
    hub.set_adguard_dns_enabled.assert_awaited_with(True)


async def test_parental_global_switch_turns_on() -> None:
    hub = _hub()
    await GLinetParentalControlGlobalSwitch(hub).async_turn_on()
    hub.set_parental_control_enabled.assert_awaited_with(True)
