from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.glinet_router.api import NonZeroResponse, TokenError
from custom_components.glinet_router.api.exceptions import AuthenticationError
from custom_components.glinet_router.coordinator import GLinetHub


async def _passthrough(callable_):
    return await callable_()


def _hub() -> GLinetHub:
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._token_error = False
    hub._connect_error = False
    hub.refresh_session_token = AsyncMock()
    return hub


@pytest.mark.parametrize(
    ("error", "token_error", "connect_error"),
    [
        (TimeoutError(), False, True),
        (TokenError("x"), True, True),
        (AuthenticationError("x"), True, True),
        (NonZeroResponse("x"), False, True),
        (RuntimeError("boom"), False, True),
        (OSError("down"), False, True),
    ],
)
async def test_invoke_api_records_failure_state(error, token_error, connect_error) -> None:
    hub = _hub()
    result = await hub._invoke_api(AsyncMock(side_effect=error))
    assert result is None
    assert hub._token_error is token_error
    assert hub._connect_error is connect_error


async def test_invoke_api_returns_response_and_clears_flags() -> None:
    hub = _hub()
    hub._token_error = True
    hub._connect_error = True

    result = await hub._invoke_api(AsyncMock(return_value={"ok": True}))

    assert result == {"ok": True}
    assert hub._token_error is False
    assert hub._connect_error is False


async def test_invoke_api_refreshes_token_before_calling() -> None:
    hub = _hub()
    hub._connect_error = True
    callable_ = AsyncMock(return_value=1)

    await hub._invoke_api(callable_)

    hub.refresh_session_token.assert_awaited_once()
    callable_.assert_awaited_once()


async def test_invoke_api_propagates_auth_failure() -> None:
    hub = _hub()
    with pytest.raises(ConfigEntryAuthFailed):
        await hub._invoke_api(AsyncMock(side_effect=ConfigEntryAuthFailed()))


async def test_update_data_wraps_unexpected_errors() -> None:
    hub = _hub()
    hub.fetch_all_data = AsyncMock(side_effect=RuntimeError("boom"))
    hub._async_cleanup_stale_devices = AsyncMock()

    with pytest.raises(UpdateFailed):
        await hub._async_update_data()


async def test_update_data_reraises_auth_failure() -> None:
    hub = _hub()
    hub.fetch_all_data = AsyncMock(side_effect=ConfigEntryAuthFailed())
    hub._async_cleanup_stale_devices = AsyncMock()

    with pytest.raises(ConfigEntryAuthFailed):
        await hub._async_update_data()


async def test_update_data_runs_stale_cleanup() -> None:
    hub = _hub()
    hub.fetch_all_data = AsyncMock()
    hub._async_cleanup_stale_devices = AsyncMock()

    await hub._async_update_data()

    hub.fetch_all_data.assert_awaited_once()
    hub._async_cleanup_stale_devices.assert_awaited_once()


@pytest.mark.parametrize("error", [TokenError("x"), AuthenticationError("x"), NonZeroResponse("x")])
async def test_refresh_session_token_raises_after_retries(error) -> None:
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._api = SimpleNamespace(authenticate=AsyncMock(side_effect=error))
    hub._settings = {"password": "x"}

    with pytest.raises(ConfigEntryAuthFailed):
        await hub.refresh_session_token()

    assert hub._api.authenticate.await_count == 3


async def test_refresh_session_token_succeeds_after_a_retry() -> None:
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._settings = {"password": "x"}
    hub._api = SimpleNamespace(
        authenticate=AsyncMock(side_effect=[TokenError("x"), None]),
    )

    await hub.refresh_session_token()

    assert hub._api.authenticate.await_count == 2


async def test_refresh_session_token_lets_connection_errors_propagate() -> None:
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._settings = {"password": "x"}
    hub._api = SimpleNamespace(authenticate=AsyncMock(side_effect=OSError("offline")))

    with pytest.raises(OSError):
        await hub.refresh_session_token()

    assert hub._api.authenticate.await_count == 1


async def test_load_router_info_maps_connection_errors() -> None:
    from homeassistant.exceptions import ConfigEntryNotReady

    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._settings = {"password": "x"}
    hub._create_api_client = lambda: SimpleNamespace(authenticate=AsyncMock(side_effect=OSError))

    with pytest.raises(ConfigEntryNotReady):
        await hub._async_load_router_info()


async def test_load_router_info_maps_auth_errors() -> None:
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._settings = {"password": "x"}
    hub._create_api_client = lambda: SimpleNamespace(
        authenticate=AsyncMock(side_effect=AuthenticationError("bad"))
    )

    with pytest.raises(ConfigEntryAuthFailed):
        await hub._async_load_router_info()


async def test_load_router_info_requires_router_details() -> None:
    from homeassistant.exceptions import ConfigEntryNotReady

    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._settings = {"password": "x"}
    hub._invoke_api = AsyncMock(return_value=None)
    hub._create_api_client = lambda: SimpleNamespace(
        authenticate=AsyncMock(), system=SimpleNamespace(get_info=AsyncMock())
    )

    with pytest.raises(ConfigEntryNotReady):
        await hub._async_load_router_info()


async def test_load_router_info_stores_router_details() -> None:
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._settings = {"password": "x"}
    hub._invoke_api = AsyncMock(
        return_value=SimpleNamespace(model="mr200", firmware_version="4.8.0", mac="AA:BB")
    )
    hub._create_api_client = lambda: SimpleNamespace(
        authenticate=AsyncMock(), system=SimpleNamespace(get_info=AsyncMock())
    )

    await hub._async_load_router_info()

    assert hub._model == "mr200"
    assert hub._sw_version == "4.8.0"
    assert hub._factory_mac == "AA:BB"
    assert hub._late_init_complete is True


async def test_set_single_device_block_uses_blacklist_semantics() -> None:
    hub = GLinetHub.__new__(GLinetHub)
    hub._access_control_mode = "black"
    hub._invoke_api = _passthrough
    hub.fetch_access_control_config = AsyncMock()
    set_single_mac = AsyncMock()
    hub._api = SimpleNamespace(
        black_white_list=SimpleNamespace(set_single_mac=set_single_mac),
    )

    await hub.set_single_device_block("AA:BB:CC:DD:EE:FF", True)

    set_single_mac.assert_awaited_once_with("black", "add", "aa:bb:cc:dd:ee:ff")


async def test_set_single_device_block_uses_whitelist_semantics() -> None:
    hub = GLinetHub.__new__(GLinetHub)
    hub._access_control_mode = "white"
    hub._invoke_api = _passthrough
    hub.fetch_access_control_config = AsyncMock()
    set_single_mac = AsyncMock()
    hub._api = SimpleNamespace(
        black_white_list=SimpleNamespace(set_single_mac=set_single_mac),
    )

    await hub.set_single_device_block("AA:BB:CC:DD:EE:FF", True)

    set_single_mac.assert_awaited_once_with("white", "del", "aa:bb:cc:dd:ee:ff")


def _wifi_hub(response=None, error=None) -> GLinetHub:
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._token_error = False
    hub._connect_error = False
    hub._wifi_supported = False
    hub._wifi_ifaces = {}
    hub.refresh_session_token = AsyncMock()
    get_interfaces = AsyncMock(return_value=response, side_effect=error)
    hub._api = SimpleNamespace(wifi=SimpleNamespace(get_interfaces=get_interfaces))
    return hub


async def test_wifi_poll_marks_api_unsupported_once() -> None:
    hub = _wifi_hub(error=NonZeroResponse("code -32601: Method not found"))
    hub._wifi_supported = True

    await hub.fetch_wifi_interfaces()

    assert hub._wifi_supported is False
    assert hub._wifi_ifaces == {}
    assert hub._connect_error is False


async def test_wifi_poll_flags_other_router_errors() -> None:
    hub = _wifi_hub(error=NonZeroResponse("code -1: boom"))

    await hub.fetch_wifi_interfaces()

    assert hub._connect_error is True
    assert hub._wifi_supported is False


async def test_wifi_poll_flags_timeouts() -> None:
    hub = _wifi_hub(error=TimeoutError())

    await hub.fetch_wifi_interfaces()

    assert hub._connect_error is True


async def test_wifi_poll_flags_token_failures() -> None:
    hub = _wifi_hub(error=TokenError("expired"))

    await hub.fetch_wifi_interfaces()

    assert hub._connect_error is True
    assert hub._token_error is True


async def test_wifi_poll_stores_interfaces_and_clears_flags() -> None:
    hub = _wifi_hub(
        response={
            "wifi0": SimpleNamespace(
                enabled=True, ssid="home", guest=False, hidden=False, encryption="wpa2"
            )
        }
    )
    hub._connect_error = True
    hub._token_error = True

    await hub.fetch_wifi_interfaces()

    assert hub._wifi_supported is True
    assert hub._wifi_ifaces["wifi0"].ssid == "home"
    assert hub._wifi_ifaces["wifi0"].encryption == "wpa2"
    assert hub._connect_error is False
    assert hub._token_error is False


async def test_wifi_poll_keeps_unknown_encryption() -> None:
    hub = _wifi_hub(
        response={
            "wifi0": SimpleNamespace(
                enabled=True, ssid="home", guest=False, hidden=False, encryption=None
            )
        }
    )

    await hub.fetch_wifi_interfaces()

    assert hub._wifi_ifaces["wifi0"].encryption == "UNKNOWN"


async def test_wifi_poll_ignores_empty_response() -> None:
    hub = _wifi_hub(response={})

    await hub.fetch_wifi_interfaces()

    assert hub._wifi_ifaces == {}
    assert hub._wifi_supported is False
