from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.glinet_router.const import DOMAIN, FEATURE_REPEATER
from custom_components.glinet_router.entities.button import (
    DisconnectRepeaterButton,
    RebootButton,
    ScanWifiButton,
    async_setup_entry,
)
from custom_components.glinet_router.entities.button import TestFanButton as FanTestButton


def _hub() -> MagicMock:
    hub = MagicMock()
    hub.device_mac = "00:11:22:33:44:55"
    hub.device_info = {"identifiers": {("glinet_router", "aa")}}
    hub.reboot = AsyncMock()
    hub.disconnect_wifi = AsyncMock()
    hub.scan_wifi_networks = AsyncMock()
    hub.test_fan = AsyncMock()
    return hub


@pytest.mark.parametrize(
    ("cls", "unique_suffix", "name", "call"),
    [
        (RebootButton, "reboot", "Reboot", "reboot"),
        (DisconnectRepeaterButton, "disconnect_repeater", "Disconnect repeater", "disconnect_wifi"),
        (ScanWifiButton, "scan_wifi", "Scan WiFi networks", "scan_wifi_networks"),
    ],
)
async def test_button_identity_and_action(cls, unique_suffix, name, call) -> None:
    hub = _hub()
    button = cls(hub)

    assert button.unique_id == f"uid/00:11:22:33:44:55/{unique_suffix}"
    assert button.name == name
    assert button.entity_category == "config"

    await button.async_press()

    getattr(hub, call).assert_awaited_once()


async def test_fan_test_button_presses_with_duration() -> None:
    hub = _hub()
    button = FanTestButton(hub)

    assert button.unique_id == "uid/00:11:22:33:44:55/test_fan"
    assert button.entity_category == "diagnostic"

    await button.async_press()

    hub.test_fan.assert_awaited_once_with(duration=10)


async def test_button_platform_without_repeater(hass: HomeAssistant) -> None:
    hub = _hub()
    hub.feature_enabled.return_value = False
    entry = MockConfigEntry(domain=DOMAIN, unique_id="aa", data={})
    entry.add_to_hass(hass)
    entry.runtime_data = hub
    add = MagicMock()

    await async_setup_entry(hass, entry, add)

    names = {type(entity).__name__ for entity in add.call_args_list[0].args[0]}
    assert names == {"RebootButton", "TestFanButton"}


async def test_button_platform_with_repeater(hass: HomeAssistant) -> None:
    hub = _hub()
    hub.feature_enabled.side_effect = lambda feature: feature == FEATURE_REPEATER
    entry = MockConfigEntry(domain=DOMAIN, unique_id="aa", data={})
    entry.add_to_hass(hass)
    entry.runtime_data = hub
    add = MagicMock()

    await async_setup_entry(hass, entry, add)

    names = {type(entity).__name__ for entity in add.call_args_list[0].args[0]}
    assert names == {
        "RebootButton",
        "TestFanButton",
        "DisconnectRepeaterButton",
        "ScanWifiButton",
    }
