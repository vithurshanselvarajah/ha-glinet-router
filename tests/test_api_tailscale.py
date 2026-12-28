from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.glinet_router.api.exceptions import APIClientError
from custom_components.glinet_router.api.models import TailscaleConnection
from custom_components.glinet_router.api.modules.tailscale import TailscaleModule


def _module(*responses):
    module = TailscaleModule(SimpleNamespace())
    module._call = AsyncMock(side_effect=list(responses))
    return module


async def test_get_config_and_set_config() -> None:
    module = _module({"enabled": True}, {"ok": 1})
    assert await module.get_config() == {"enabled": True}
    assert await module.set_config({"enabled": True}) == {"ok": 1}


async def test_get_status_handles_list_and_dict() -> None:
    module = _module([], {"status": 3})
    assert await module.get_status() == []
    assert await module.get_status() == {"status": 3}


async def test_get_connection_maps_status() -> None:
    module = _module({"status": 3})
    assert await module.get_connection() is TailscaleConnection.CONNECTED


async def test_get_connection_empty_list_is_disconnected() -> None:
    module = _module([])
    assert await module.get_connection() is TailscaleConnection.DISCONNECTED


async def test_is_configured_true_when_status_present() -> None:
    module = _module({"status": 3})
    assert await module.is_configured() is True


async def test_is_configured_falls_back_to_config() -> None:
    module = _module({}, {"enabled": False})
    assert await module.is_configured() is True


async def test_is_configured_false_when_api_fails() -> None:
    module = _module(APIClientError("nope"))
    assert await module.is_configured() is False


async def test_is_configured_false_when_config_fails() -> None:
    module = _module({}, APIClientError("nope"))
    assert await module.is_configured() is False


async def test_get_details_none_when_not_configured() -> None:
    module = _module(APIClientError("nope"))
    assert await module.get_details() is None


async def test_get_details_returns_config_and_connection() -> None:
    module = _module({"status": 3}, {"enabled": True}, {"status": 3})
    details = await module.get_details()
    assert details["config"] == {"enabled": True}
    assert details["connection"] is TailscaleConnection.CONNECTED


async def test_connect_returns_true_when_already_connected() -> None:
    module = _module({"status": 3})
    assert await module.connect() is True


async def test_connect_enables_then_succeeds() -> None:
    module = _module({}, {"ok": 1}, {"status": 3})
    with patch("custom_components.glinet_router.api.modules.tailscale.asyncio.sleep", AsyncMock()):
        assert await module.connect() is True
    module._call.assert_any_await("tailscale", "set_config", {"enabled": True})


async def test_connect_waits_out_connecting_state() -> None:
    module = _module({"status": 4}, {"status": 3})
    with patch("custom_components.glinet_router.api.modules.tailscale.asyncio.sleep", AsyncMock()):
        assert await module.connect() is True


async def test_connect_raises_when_connecting_stalls() -> None:
    module = _module({"status": 4}, {"status": 4})
    with (
        patch("custom_components.glinet_router.api.modules.tailscale.asyncio.sleep", AsyncMock()),
        pytest.raises(ConnectionError),
    ):
        await module.connect()


async def test_connect_raises_when_authorization_incomplete() -> None:
    module = _module({"status": 1})
    with pytest.raises(ConnectionAbortedError):
        await module.connect()


async def test_connect_raises_on_unknown_status() -> None:
    module = _module({"status": 99})
    with pytest.raises(ConnectionError):
        await module.connect()


async def test_connect_gives_up_after_ten_attempts() -> None:
    module = TailscaleModule(SimpleNamespace())
    module._call = AsyncMock(return_value={})
    with pytest.raises(ConnectionError):
        await module.connect(depth=11)


async def test_disconnect_returns_true_when_already_off() -> None:
    module = _module({})
    assert await module.disconnect() is True


async def test_disconnect_disables_then_succeeds() -> None:
    module = _module({"status": 3}, {"ok": 1}, {})
    with patch("custom_components.glinet_router.api.modules.tailscale.asyncio.sleep", AsyncMock()):
        assert await module.disconnect() is True
    module._call.assert_any_await("tailscale", "set_config", {"enabled": False})


async def test_disconnect_raises_when_authorization_incomplete() -> None:
    module = _module({"status": 1})
    with pytest.raises(ConnectionAbortedError):
        await module.disconnect()


async def test_disconnect_gives_up_after_ten_attempts() -> None:
    module = TailscaleModule(SimpleNamespace())
    module._call = AsyncMock(return_value={})
    with pytest.raises(ConnectionError):
        await module.disconnect(depth=11)


async def test_connect_enables_the_service_when_disconnected() -> None:
    module = _module({"status": 0}, {}, {"status": 3})
    assert await module.connect() is True
    module._call.assert_any_await("tailscale", "set_config", {"enabled": True})


async def test_connect_enables_the_service_on_an_empty_payload() -> None:
    module = _module([], {}, {"status": 3})
    assert await module.connect() is True
    module._call.assert_any_await("tailscale", "set_config", {"enabled": True})


async def test_disconnect_returns_immediately_when_already_disconnected() -> None:
    module = _module({"status": 0})
    assert await module.disconnect() is True
    module._call.assert_awaited_once_with("tailscale", "get_status")


async def test_get_connection_handles_string_and_unknown_statuses() -> None:
    module = _module({"status": "3"}, {"status": 99})
    assert await module.get_connection() is TailscaleConnection.CONNECTED
    assert await module.get_connection() is TailscaleConnection.DISCONNECTED


async def test_connect_follows_the_empty_payload_retry_path() -> None:
    # depth > 0 exercises the settle sleep before re-checking the status
    module = _module({}, {}, {}, {}, {}, {}, {"status": 3})
    module._call.side_effect = [
        {},
        {"ok": 1},
        {},
        {"ok": 1},
        {},
        {"ok": 1},
        {"status": 3},
    ]
    assert await module.connect() is True


async def test_status_value_parses_bool_and_rejects_garbage() -> None:
    module = _module({"status": True}, {"status": "not-a-number"}, {"status": 2.5})
    assert await module.get_connection() is TailscaleConnection.LOGIN_REQUIRED
    assert await module.get_connection() is TailscaleConnection.DISCONNECTED
    # A float status is neither an int nor a str, so it reads as disconnected.
    assert await module.get_connection() is TailscaleConnection.DISCONNECTED


async def test_disconnect_waits_for_connecting_then_stops() -> None:
    module = _module({"status": 4}, {"status": 4}, {"ok": 1}, {"status": 0})
    module._call.side_effect = [
        {"status": 4},
        {"status": 4},
        {"ok": 1},
        {"status": 0},
    ]
    assert await module.disconnect() is True
