from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, override

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError

from ..const import DOMAIN
from ..coordinator import GLinetHub
from ..entity import GLinetEntity

VPN_SETTLE_DELAY = 10


class GLinetSwitchBase(GLinetEntity, SwitchEntity):
    def __init__(self, hub: GLinetHub) -> None:
        super().__init__(hub)
        self._hub = hub

    @property
    @override
    def entity_category(self) -> EntityCategory:
        return EntityCategory.CONFIG

    async def _safe_set(
        self,
        op: Callable[..., Awaitable[Any]],
        failure_label: str,
        *args: Any,
    ) -> None:
        await self._apply(op, failure_label, *args)

    async def _safe_set_with_delay(
        self,
        op: Callable[..., Awaitable[Any]],
        failure_label: str,
        *args: Any,
    ) -> None:
        await self._apply(op, failure_label, *args, refresh=False)
        await asyncio.sleep(VPN_SETTLE_DELAY)
        await self._hub.async_request_refresh()

    async def _apply(
        self,
        op: Callable[..., Awaitable[Any]],
        failure_label: str,
        *args: Any,
        refresh: bool = True,
    ) -> None:
        try:
            await op(*args)
        except (OSError, HomeAssistantError) as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="switch_action_failed",
                translation_placeholders={"action": failure_label, "error": str(err)},
            ) from err
        if refresh:
            await self._hub.async_request_refresh()
