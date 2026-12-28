from __future__ import annotations

from typing import Any, override

from .switch_base import GLinetSwitchBase


class RepeaterAutoSwitchSwitch(GLinetSwitchBase):
    _attr_icon = "mdi:wifi-sync"

    @property
    @override
    def unique_id(self) -> str:
        return f"uid/{self._hub.device_mac}/repeater_auto_switch"

    @property
    @override
    def name(self) -> str:
        return "Repeater auto-switch networks"

    @property
    @override
    def is_on(self) -> bool | None:
        return self._hub.repeater_auto_switch

    @override
    async def async_turn_on(self, **_: Any) -> None:
        await self._safe_set(
            self._hub.set_repeater_auto_switch,
            "Unable to enable repeater auto-switch",
            True,
        )

    @override
    async def async_turn_off(self, **_: Any) -> None:
        await self._safe_set(
            self._hub.set_repeater_auto_switch,
            "Unable to disable repeater auto-switch",
            False,
        )


class RepeaterBareModeSwitch(GLinetSwitchBase):
    _attr_icon = "mdi:wifi-off"
    _attr_translation_key = "repeater_bare_mode"

    @property
    @override
    def unique_id(self) -> str:
        return f"uid/{self._hub.device_mac}/repeater_bare_mode"

    @property
    @override
    def is_on(self) -> bool | None:
        return self._hub.repeater_bare_mode

    @override
    async def async_turn_on(self, **_: Any) -> None:
        await self._safe_set(
            self._hub.set_repeater_bare_mode,
            "Unable to enable repeater bare mode",
            True,
        )

    @override
    async def async_turn_off(self, **_: Any) -> None:
        await self._safe_set(
            self._hub.set_repeater_bare_mode,
            "Unable to disable repeater bare mode",
            False,
        )


class RepeaterSmartReconnectSwitch(GLinetSwitchBase):
    _attr_icon = "mdi:wifi-refresh"
    _attr_translation_key = "repeater_smart_reconnect"

    @property
    @override
    def unique_id(self) -> str:
        return f"uid/{self._hub.device_mac}/repeater_smart_reconnect"

    @property
    @override
    def is_on(self) -> bool | None:
        return self._hub.repeater_smart_reconnect

    @override
    async def async_turn_on(self, **_: Any) -> None:
        await self._safe_set(
            self._hub.set_repeater_smart_reconnect,
            "Unable to enable repeater smart reconnect",
            True,
        )

    @override
    async def async_turn_off(self, **_: Any) -> None:
        await self._safe_set(
            self._hub.set_repeater_smart_reconnect,
            "Unable to disable repeater smart reconnect",
            False,
        )


class AdGuardEnabledSwitch(GLinetSwitchBase):
    @property
    @override
    def unique_id(self) -> str:
        return f"uid/{self._hub.device_mac}/adguard_enabled"

    @property
    @override
    def translation_key(self) -> str:
        return "adguard_enabled"

    @property
    @override
    def icon(self) -> str:
        return "mdi:shield-check"

    @property
    @override
    def is_on(self) -> bool | None:
        status = self._hub.adguard_status
        return status.enabled if status else None

    @override
    async def async_turn_on(self, **_: Any) -> None:
        await self._safe_set(
            lambda: self._hub.set_adguard_enabled(True),
            "Unable to enable AdGuard Home",
        )

    @override
    async def async_turn_off(self, **_: Any) -> None:
        await self._safe_set(
            lambda: self._hub.set_adguard_enabled(False),
            "Unable to disable AdGuard Home",
        )


class AdGuardDnsEnabledSwitch(GLinetSwitchBase):
    @property
    @override
    def unique_id(self) -> str:
        return f"uid/{self._hub.device_mac}/adguard_dns_enabled"

    @property
    @override
    def translation_key(self) -> str:
        return "adguard_dns_enabled"

    @property
    @override
    def icon(self) -> str:
        return "mdi:dns"

    @property
    @override
    def is_on(self) -> bool | None:
        status = self._hub.adguard_status
        return status.dns_enabled if status else None

    @override
    async def async_turn_on(self, **_: Any) -> None:
        await self._safe_set(
            lambda: self._hub.set_adguard_dns_enabled(True),
            "Unable to enable AdGuard DNS",
        )

    @override
    async def async_turn_off(self, **_: Any) -> None:
        await self._safe_set(
            lambda: self._hub.set_adguard_dns_enabled(False),
            "Unable to disable AdGuard DNS",
        )
