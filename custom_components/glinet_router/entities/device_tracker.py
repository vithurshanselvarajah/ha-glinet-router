from __future__ import annotations

from typing import TYPE_CHECKING, Any, override

from homeassistant.components.device_tracker.const import SourceType as SourceType
from homeassistant.components.device_tracker.entity import ScannerEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo, format_mac
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from ..coordinator import GLinetHub
from ..entity import GLinetEntity
from ..models import ClientDeviceInfo

if TYPE_CHECKING:
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from ..types import GLinetConfigEntry

DEFAULT_DEVICE_NAME = "Unknown device"


async def async_setup_entry(
    _: HomeAssistant,
    entry: GLinetConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    tracked: set[str] = set()

    @callback
    def register_new_devices() -> None:
        if not hub.track_devices:
            return
        new_entities = [
            GLinetDevice(hub, device)
            for mac, device in hub.tracked_devices.items()
            if mac not in tracked
        ]
        for entity in new_entities:
            unique_id = entity.unique_id
            if isinstance(unique_id, str):
                tracked.add(unique_id)
        if new_entities:
            async_add_entities(new_entities)

    register_new_devices()
    entry.async_on_unload(
        async_dispatcher_connect(hub.hass, hub.event_device_added, register_new_devices)
    )


class GLinetDevice(GLinetEntity, ScannerEntity):
    _attr_source_type = SourceType.ROUTER
    _attr_icon = "mdi:radar"

    def __init__(self, hub: GLinetHub, device: ClientDeviceInfo) -> None:
        super().__init__(hub)
        self._hub = hub
        self._device = device
        self._attr_unique_id = device.mac
        self._attr_hostname = device.name or DEFAULT_DEVICE_NAME
        self._attr_ip_address = device.ip_address
        self._attr_mac_address = device.mac
        # GLinetEntity points every entity at the router. A tracker describes the
        # client it tracks, so key the device on the client MAC instead; Home
        # Assistant then merges it with the device the same address already has.
        # ``BaseTrackerEntity`` annotates this as ``None`` on older cores while
        # ``ScannerEntity`` allows device info from 2026.11 onwards, so the
        # assignment is only untyped on the older release.
        self._attr_device_info = self._tracked_device_info(device)  # type: ignore[assignment]

    def _tracked_device_info(self, device: ClientDeviceInfo) -> DeviceInfo:
        connections = {(CONNECTION_NETWORK_MAC, format_mac(device.mac))}
        info = DeviceInfo(
            connections=connections,
            via_device_id=self._hub.router_device_id,  # type: ignore[typeddict-item]
        )
        # Naming an existing device would override the name its own integration
        # gave it, so only name a client this entry has not registered yet. This
        # mirrors Home Assistant's own ScannerEntity fallback.
        already_known = dr.async_get(self.hub.hass).async_get_devices(
            connections=connections,
            config_entry_id=self.hub._entry.entry_id,
        )
        if not already_known:
            info["name"] = device.name or device.mac
        return info

    @property
    @override
    def is_connected(self) -> bool:
        return self._device.is_connected

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        attributes: dict[str, Any] = {"interface_type": str(self._device.interface_type)}
        if self._device.last_activity is not None:
            attributes["last_time_reachable"] = self._device.last_activity.isoformat(
                timespec="seconds"
            )
        return attributes

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        self._device = self._hub.tracked_devices[self._device.mac]
        self._attr_hostname = self._device.name or DEFAULT_DEVICE_NAME
        self._attr_ip_address = self._device.ip_address
        super()._handle_coordinator_update()
