from __future__ import annotations

import logging
from typing import Any, cast, override

from ..coordinator import GLinetHub
from .switch_base import GLinetSwitchBase

_LOGGER = logging.getLogger(__name__)


class GLinetDMZSwitch(GLinetSwitchBase):
    _attr_icon = "mdi:shield-off"

    @property
    @override
    def unique_id(self) -> str:
        return f"uid/{self._hub.device_mac}/firewall_dmz"

    @property
    @override
    def name(self) -> str:
        return "Firewall DMZ"

    @property
    @override
    def is_on(self) -> bool | None:
        return cast("bool | None", self._hub._dmz_config.get("enabled", False))

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"destination_ip": self._hub._dmz_config.get("dest_ip")}

    @override
    async def async_turn_on(self, **_: Any) -> None:
        _LOGGER.warning(
            "DMZ cannot be enabled without a destination IP. Use the service to configure."
        )

    @override
    async def async_turn_off(self, **_: Any) -> None:
        await self._safe_set(
            lambda: self._hub.set_dmz_config(False),
            "Unable to disable firewall DMZ",
        )


class GLinetWANAccessSwitch(GLinetSwitchBase):
    def __init__(self, hub: GLinetHub, access_type: str, name: str, icon: str) -> None:
        super().__init__(hub)
        self._access_type = access_type
        self._name = name
        self._attr_icon = icon

    @property
    @override
    def unique_id(self) -> str:
        return f"uid/{self._hub.device_mac}/wan_access_{self._access_type}"

    @property
    @override
    def name(self) -> str:
        return self._name

    @property
    @override
    def is_on(self) -> bool | None:
        return cast("bool | None", self._hub._wan_access.get(f"enable_{self._access_type}", False))

    async def _set_wan_access(self, enabled: bool) -> None:
        config = self._hub._wan_access.copy()
        config[f"enable_{self._access_type}"] = enabled
        await self._hub.set_wan_access(config)

    @override
    async def async_turn_on(self, **_: Any) -> None:
        await self._safe_set(
            lambda: self._set_wan_access(True),
            f"Unable to enable WAN {self._access_type} access",
        )

    @override
    async def async_turn_off(self, **_: Any) -> None:
        await self._safe_set(
            lambda: self._set_wan_access(False),
            f"Unable to disable WAN {self._access_type} access",
        )
