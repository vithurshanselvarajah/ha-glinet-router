from __future__ import annotations

from typing import TYPE_CHECKING, override

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory

from ..const import FEATURE_REPEATER
from ..coordinator import GLinetHub
from ..entity import GLinetEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from ..types import GLinetConfigEntry


async def async_setup_entry(
    _: HomeAssistant, entry: GLinetConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub = entry.runtime_data
    entities = [RebootButton(hub), TestFanButton(hub)]
    if hub.feature_enabled(FEATURE_REPEATER):
        entities.extend([DisconnectRepeaterButton(hub), ScanWifiButton(hub)])
    async_add_entities(entities, True)


class RebootButton(GLinetEntity, ButtonEntity):
    _attr_icon = "mdi:restart"

    def __init__(self, hub: GLinetHub) -> None:
        super().__init__(hub)
        self._hub = hub

    @property
    @override
    def unique_id(self) -> str:
        return f"uid/{self._hub.device_mac}/reboot"

    @property
    @override
    def entity_category(self) -> EntityCategory:
        return EntityCategory.CONFIG

    @property
    @override
    def name(self) -> str:
        return "Reboot"

    @override
    async def async_press(self) -> None:
        await self._hub.reboot()


class DisconnectRepeaterButton(GLinetEntity, ButtonEntity):
    _attr_icon = "mdi:lan-disconnect"

    def __init__(self, hub: GLinetHub) -> None:
        super().__init__(hub)
        self._hub = hub

    @property
    @override
    def unique_id(self) -> str:
        return f"uid/{self._hub.device_mac}/disconnect_repeater"

    @property
    @override
    def entity_category(self) -> EntityCategory:
        return EntityCategory.CONFIG

    @property
    @override
    def name(self) -> str:
        return "Disconnect repeater"

    @override
    async def async_press(self) -> None:
        await self._hub.disconnect_wifi()


class ScanWifiButton(GLinetEntity, ButtonEntity):
    _attr_icon = "mdi:wifi-marker"

    def __init__(self, hub: GLinetHub) -> None:
        super().__init__(hub)
        self._hub = hub

    @property
    @override
    def unique_id(self) -> str:
        return f"uid/{self._hub.device_mac}/scan_wifi"

    @property
    @override
    def entity_category(self) -> EntityCategory:
        return EntityCategory.CONFIG

    @property
    @override
    def name(self) -> str:
        return "Scan WiFi networks"

    @override
    async def async_press(self) -> None:
        await self._hub.scan_wifi_networks()


class TestFanButton(GLinetEntity, ButtonEntity):
    _attr_translation_key = "fan_test"
    _attr_translation_key = "test_fan"
    _attr_icon = "mdi:fan-alert"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub: GLinetHub) -> None:
        super().__init__(hub)
        self._hub = hub

    @property
    @override
    def unique_id(self) -> str:
        return f"uid/{self._hub.device_mac}/test_fan"

    @override
    async def async_press(self) -> None:
        await self._hub.test_fan(duration=10)
