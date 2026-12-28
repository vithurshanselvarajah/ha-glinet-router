from __future__ import annotations

from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import GLinetHub


class GLinetEntity(CoordinatorEntity[GLinetHub]):
    _attr_has_entity_name = True

    def __init__(self, hub: GLinetHub) -> None:
        super().__init__(hub)
        self.hub = hub
        self._attr_device_info = hub.device_info
