from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.glinet_router.entities.switch_features import RepeaterBareModeSwitch


def _switch(op) -> RepeaterBareModeSwitch:
    hub = SimpleNamespace(
        device_mac="00:11:22:33:44:55",
        device_info={},
        feature_enabled=lambda _: True,
        async_request_refresh=AsyncMock(),
        set_repeater_bare_mode=op,
    )
    return RepeaterBareModeSwitch(hub)


async def test_switch_action_raises_on_failure() -> None:
    switch = _switch(AsyncMock(side_effect=OSError("router offline")))

    with pytest.raises(HomeAssistantError, match="Unable to enable repeater bare mode"):
        await switch.async_turn_on()

    switch.hub.async_request_refresh.assert_not_awaited()


async def test_switch_action_raises_when_hub_reports_failure() -> None:
    switch = _switch(AsyncMock(side_effect=HomeAssistantError("router rejected it")))

    with pytest.raises(HomeAssistantError):
        await switch.async_turn_on()


async def test_switch_action_refreshes_on_success() -> None:
    op = AsyncMock()
    switch = _switch(op)

    await switch.async_turn_on()

    op.assert_awaited_once_with(True)
    switch.hub.async_request_refresh.assert_awaited_once()
