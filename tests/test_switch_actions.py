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

    with pytest.raises(HomeAssistantError) as err:
        await switch.async_turn_on()

    assert err.value.translation_key == "switch_action_failed"
    assert err.value.translation_placeholders["action"] == "Unable to enable repeater bare mode"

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


async def test_switch_entities_are_config_category() -> None:
    switch = _switch(AsyncMock())
    assert switch.entity_category == "config"


async def test_delayed_switch_action_sleeps_then_refreshes() -> None:
    from unittest.mock import patch

    op = AsyncMock()
    switch = _switch(op)

    with patch(
        "custom_components.glinet_router.entities.switch_base.asyncio.sleep", AsyncMock()
    ) as sleep:
        await switch._safe_set_with_delay(op, "label")

    sleep.assert_awaited_once_with(10)
    switch.hub.async_request_refresh.assert_awaited_once()
