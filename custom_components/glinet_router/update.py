from __future__ import annotations

from typing import TYPE_CHECKING, Any, override

from homeassistant.components.update import (
    UpdateDeviceClass,
    UpdateEntity,
    UpdateEntityFeature,
)

from .coordinator import GLinetHub
from .entity import GLinetEntity
from .utils import pick_first

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .types import GLinetConfigEntry


# The router accepts one firmware action at a time.
PARALLEL_UPDATES = 1


async def async_setup_entry(
    _: HomeAssistant, entry: GLinetConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub = entry.runtime_data
    async_add_entities([GLinetFirmwareUpdateEntity(hub)], True)


class GLinetFirmwareUpdateEntity(GLinetEntity, UpdateEntity):
    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_icon = "mdi:package-up"

    def __init__(self, hub: GLinetHub) -> None:
        super().__init__(hub)
        self._hub = hub

    @property
    @override
    def unique_id(self) -> str:
        return f"uid/{self._hub.device_mac}/firmware"

    @property
    @override
    def title(self) -> str:
        return "Firmware"

    @property
    @override
    def installed_version(self) -> str | None:
        return self._hub.firmware_version or None

    @property
    @override
    def latest_version(self) -> str | None:
        info = self._hub.upgrade_info
        latest = info.get("version_new") or info.get("new_version")
        if latest:
            return str(latest)
        return self.installed_version

    @property
    @override
    def release_url(self) -> str | None:
        model = str(getattr(self._hub, "_model", "") or "").lower()
        if not model:
            return None
        return f"https://dl.gl-inet.com/router/{model}/stable"

    @property
    @override
    def auto_update(self) -> bool:
        return bool(self._hub.upgrade_config.get("upgrade_enable"))

    @property
    @override
    def supported_features(self) -> UpdateEntityFeature:
        features = UpdateEntityFeature.RELEASE_NOTES | UpdateEntityFeature.PROGRESS
        if self._firmware_install_payload() is not None:
            features |= UpdateEntityFeature.INSTALL
        return features

    @property
    @override
    def in_progress(self) -> bool:
        status = self._hub.upgrade_status.get("status")
        return status in {1, 6}

    @property
    @override
    def update_percentage(self) -> int | None:
        percent = self._hub.upgrade_status.get("percent")
        if percent is None:
            return None
        try:
            return int(float(percent))
        except (TypeError, ValueError):
            return None

    def _firmware_install_payload(self) -> dict[str, Any] | None:
        from .coordinator_helpers import _FIRMWARE_INFO_ALIASES

        info = self._hub.upgrade_info
        payload: dict[str, Any] = {
            "keep_config": True,
            "keep_package": True,
        }
        for key, aliases in _FIRMWARE_INFO_ALIASES.items():
            value = pick_first(info, aliases)
            if value is not None:
                payload[key] = value
        if "url" not in payload or "id" not in payload:
            return None
        return payload

    @override
    async def async_install(self, version: str | None, backup: bool, **kwargs: Any) -> None:
        keep_package = bool(kwargs.get("keep_package", True))
        await self._hub.upgrade_firmware(backup, keep_package)
