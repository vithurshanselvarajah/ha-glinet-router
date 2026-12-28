from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.glinet_router.api import NonZeroResponse, TokenError
from custom_components.glinet_router.api.exceptions import AuthenticationError
from custom_components.glinet_router.coordinator import GLinetHub


async def _passthrough(callable_, **_):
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
        return_value=SimpleNamespace(
            model="mr200", firmware_version="4.8.0", mac="AA:BB", sn="SN12345"
        )
    )
    hub._create_api_client = lambda: SimpleNamespace(
        authenticate=AsyncMock(), system=SimpleNamespace(get_info=AsyncMock())
    )

    await hub._async_load_router_info()

    assert hub._model == "mr200"
    assert hub._sw_version == "4.8.0"
    assert hub._factory_mac == "AA:BB"
    assert hub._serial_number == "SN12345"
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


def _ovpn_hub(clients, state) -> GLinetHub:
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._token_error = False
    hub._connect_error = False
    hub._ovpn_clients = {}
    hub._ovpn_raw_clients = {}
    hub._ovpn_connections = None
    hub._ovpn_client_status = {}
    hub._api = SimpleNamespace(
        ovpn_client=SimpleNamespace(
            get_ovpn_clients=AsyncMock(return_value=clients),
            get_status=AsyncMock(return_value=state),
        )
    )
    return hub


async def test_ovpn_clients_parses_fields() -> None:
    hub = _ovpn_hub(
        [
            {
                "group_id": 1,
                "client_id": 2,
                "name": "London",
                "location": "uk ; ie",
                "remote": "vpn.example.com",
                "raw_data": {"x": 1},
            }
        ],
        [],
    )

    await hub.fetch_ovpn_clients()

    client = hub._ovpn_clients["1_2"]
    assert client.locations == ["uk", "ie"]
    assert client.remotes == ["vpn.example.com"]
    assert hub._ovpn_raw_clients["1_2"] == {"x": 1}
    assert hub._ovpn_connections == []


async def test_ovpn_clients_accepts_remote_lists() -> None:
    hub = _ovpn_hub(
        [
            {
                "group_id": 1,
                "client_id": 1,
                "name": "A",
                "remote": ["a", "b"],
                "raw_data": {},
            }
        ],
        [],
    )

    await hub.fetch_ovpn_clients()

    assert hub._ovpn_clients["1_1"].remotes == ["a", "b"]


async def test_ovpn_clients_marks_connected_from_status() -> None:
    hub = _ovpn_hub(
        [{"group_id": 1, "client_id": 1, "name": "A", "raw_data": {}}],
        [{"type": "openvpn", "status": 1, "group_id": 1, "client_id": 1, "tunnel_id": 9}],
    )

    await hub.fetch_ovpn_clients()

    assert hub._ovpn_clients["1_1"].connected is True
    assert hub._ovpn_clients["1_1"].tunnel_id == 9
    assert hub._ovpn_connections == [hub._ovpn_clients["1_1"]]


async def test_ovpn_clients_skips_other_tunnel_types() -> None:
    hub = _ovpn_hub(
        [{"group_id": 1, "client_id": 1, "name": "A", "raw_data": {}}],
        [{"type": "wireguard", "status": 1, "group_id": 1, "client_id": 1}],
    )

    await hub.fetch_ovpn_clients()

    assert hub._ovpn_connections == []


async def test_ovpn_clients_handles_missing_status() -> None:
    hub = _ovpn_hub([{"group_id": 1, "client_id": 1, "name": "A", "raw_data": {}}], None)

    await hub.fetch_ovpn_clients()

    assert hub._ovpn_client_status == {}
    assert hub._ovpn_connections is None


async def test_ovpn_clients_bails_when_client_list_missing() -> None:
    hub = _ovpn_hub(None, [])

    await hub.fetch_ovpn_clients()

    assert hub._ovpn_clients == {}


def _wg_hub(clients, state) -> GLinetHub:
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._token_error = False
    hub._connect_error = False
    hub._wireguard_clients = {}
    hub._wireguard_connections = None
    hub._api = SimpleNamespace(
        wg_client=SimpleNamespace(
            get_wireguard_clients=AsyncMock(return_value=clients),
            get_wireguard_state=AsyncMock(return_value=state),
        )
    )
    return hub


async def test_wireguard_clients_keyed_by_peer() -> None:
    hub = _wg_hub(
        [{"peer_id": "7", "group_id": "1", "name": "Home", "tunnel_id": "3"}],
        [],
    )

    await hub.fetch_wireguard_clients()

    client = hub._wireguard_clients[7]
    assert client.name == "Home"
    assert client.tunnel_id == 3
    assert hub._wireguard_connections == []


async def test_wireguard_connected_by_status() -> None:
    hub = _wg_hub([{"peer_id": 7, "group_id": 1, "name": "Home"}], [{"peer_id": 7, "status": 1}])

    await hub.fetch_wireguard_clients()

    assert hub._wireguard_clients[7].connected is True
    assert hub._wireguard_connections == [hub._wireguard_clients[7]]


async def test_wireguard_connected_by_enabled_flag() -> None:
    hub = _wg_hub(
        [{"peer_id": 7, "group_id": 1, "name": "Home"}], [{"peer_id": 7, "enabled": True}]
    )

    await hub.fetch_wireguard_clients()

    assert hub._wireguard_clients[7].connected is True


async def test_wireguard_ignores_other_tunnel_types() -> None:
    hub = _wg_hub(
        [{"peer_id": 7, "group_id": 1, "name": "Home"}],
        [{"type": "openvpn", "peer_id": 7, "status": 1}],
    )

    await hub.fetch_wireguard_clients()

    assert hub._wireguard_connections == []


async def test_wireguard_ignores_unknown_peers() -> None:
    hub = _wg_hub([{"peer_id": 7, "group_id": 1, "name": "Home"}], [{"peer_id": 99, "status": 1}])

    await hub.fetch_wireguard_clients()

    assert hub._wireguard_connections == []


async def test_wireguard_handles_missing_state() -> None:
    hub = _wg_hub([{"peer_id": 7, "group_id": 1, "name": "Home"}], None)

    await hub.fetch_wireguard_clients()

    assert hub._wireguard_connections is None


async def test_wireguard_bails_when_client_list_missing() -> None:
    hub = _wg_hub(None, [])

    await hub.fetch_wireguard_clients()

    assert hub._wireguard_clients == {}


def _sms_hub(messages=None, send_response=True, _sms_empty=False) -> GLinetHub:
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._token_error = False
    hub._connect_error = False
    hub._sms_messages = {}
    hub._default_modem_bus = "2-1"
    hub._default_modem_slot = None
    hub._api = SimpleNamespace(
        modem=SimpleNamespace(
            get_sms_list=AsyncMock(return_value=messages),
            send_sms=AsyncMock(return_value={"ok": 1} if send_response else None),
            remove_sms=AsyncMock(return_value={"ok": 1}),
        )
    )
    return hub


async def test_sms_messages_parsed_with_fallbacks() -> None:
    hub = _sms_hub(
        [
            {"name": "a", "phone_number": "123", "body": "hi", "status": 0, "date": "d"},
            {"id": "b", "sender": "456", "body": "yo"},
            {"body": "no id"},
        ]
    )

    await hub.fetch_sms_messages()

    assert set(hub._sms_messages) == {"a", "b", "2"}
    assert hub._sms_messages["a"].phone_number == "123"
    assert hub._sms_messages["a"].read is False
    assert hub._sms_messages["b"].phone_number == "456"


async def test_sms_messages_keeps_previous_on_failure() -> None:
    hub = _sms_hub(None)
    hub._sms_messages = {"keep": object()}

    await hub.fetch_sms_messages()

    assert set(hub._sms_messages) == {"keep"}


async def test_send_sms_chunks_long_text() -> None:
    hub = _sms_hub()
    hub._api.modem.send_sms = AsyncMock(return_value={"ok": 1})
    hub.fetch_sms_messages = AsyncMock()

    await hub.send_sms("123", "x" * 400)

    assert hub._api.modem.send_sms.await_count == 3
    hub.fetch_sms_messages.assert_awaited_once()


async def test_send_sms_passes_slot_when_known() -> None:
    hub = _sms_hub()
    hub._default_modem_slot = 2
    hub._api.modem.send_sms = AsyncMock(return_value={"ok": 1})

    await hub.send_sms("123", "hi")

    hub._api.modem.send_sms.assert_awaited_once_with("2-1", "123", "hi", slot=2)


async def test_send_sms_raises_without_modem() -> None:
    hub = _sms_hub()
    hub._default_modem_bus = None
    hub.fetch_cellular_status = AsyncMock()

    with pytest.raises(HomeAssistantError):
        await hub.send_sms("123", "hi")


async def test_send_sms_raises_when_router_rejects() -> None:
    hub = _sms_hub(send_response=False)
    hub._api.modem.send_sms = AsyncMock(return_value=None)

    with pytest.raises(HomeAssistantError):
        await hub.send_sms("123", "hi")


async def test_remove_sms_pops_locally_for_scope_10() -> None:
    hub = _sms_hub()
    hub.fetch_sms_messages = AsyncMock()
    message = SimpleNamespace(bus="3-1")
    hub._sms_messages = {"m1": message}

    await hub.remove_sms(10, "m1")

    assert hub._sms_messages == {}
    hub._api.modem.remove_sms.assert_awaited_once_with("3-1", 10, "m1")
    hub.fetch_sms_messages.assert_not_awaited()


async def test_remove_sms_refreshes_for_other_scopes() -> None:
    hub = _sms_hub()
    hub.fetch_sms_messages = AsyncMock()

    await hub.remove_sms(1)

    hub.fetch_sms_messages.assert_awaited_once()


async def test_remove_sms_raises_without_bus() -> None:
    hub = _sms_hub()
    hub._default_modem_bus = None
    hub.fetch_cellular_status = AsyncMock()
    hub._default_modem_slot = None

    with pytest.raises(HomeAssistantError):
        await hub.remove_sms(1)


def _orchestration_hub(*, features=(), parallel=False, wifi=False, upgrade_due=False):
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._token_error = False
    hub._connect_error = False
    hub._unreachable = False
    hub._wifi_supported = wifi
    hub._settings = {"enabled_features": list(features), "parallel_requests": parallel}
    from datetime import timedelta

    from homeassistant.util.dt import utcnow

    hub._last_upgrade_check = None if upgrade_due else utcnow() - timedelta(hours=1)
    hub._api = SimpleNamespace(logged_in=True)

    called: list[str] = []

    def recorder(name):
        async def _call(*args, **kwargs):
            called.append(name)

        return _call

    for name in (
        "fetch_system_status",
        "fetch_kmwan_status",
        "fetch_connected_devices",
        "fetch_fan_status",
        "fetch_led_status",
        "fetch_wifi_interfaces",
        "fetch_upgrade_info",
        "fetch_wireguard_clients",
        "fetch_wg_server_status",
        "fetch_ovpn_clients",
        "fetch_vpn_tunnels",
        "fetch_ovpn_server_status",
        "fetch_tailscale_state",
        "fetch_zerotier_status",
        "fetch_cellular_status",
        "fetch_repeater_status",
        "fetch_repeater_config",
        "fetch_saved_networks",
        "fetch_adguard_status",
        "fetch_firewall_rules",
        "fetch_dmz_config",
        "fetch_port_forwards",
        "fetch_wan_access",
        "fetch_zone_list",
        "fetch_parental_control_status",
        "fetch_access_control_config",
        "fetch_sms_messages",
    ):
        setattr(hub, name, recorder(name.replace("fetch_", "")))

    hub.called = called
    return hub


async def test_fetch_all_data_runs_core_fetches() -> None:
    hub = _orchestration_hub()

    await hub.fetch_all_data()

    assert {
        "system_status",
        "kmwan_status",
        "connected_devices",
        "fan_status",
        "led_status",
    } <= set(hub.called)


async def test_fetch_all_data_skips_wifi_when_unsupported() -> None:
    hub = _orchestration_hub(wifi=False)
    await hub.fetch_all_data()
    assert "wifi_interfaces" not in hub.called

    hub = _orchestration_hub(wifi=True)
    await hub.fetch_all_data()
    assert "wifi_interfaces" in hub.called


async def test_fetch_all_data_respects_upgrade_throttle() -> None:
    hub = _orchestration_hub(upgrade_due=False)
    await hub.fetch_all_data()
    assert "upgrade_info" not in hub.called

    hub = _orchestration_hub(upgrade_due=True)
    await hub.fetch_all_data()
    assert "upgrade_info" in hub.called
    assert hub._last_upgrade_check is not None


async def test_fetch_all_data_clears_disabled_feature_state() -> None:
    hub = _orchestration_hub()
    hub._wireguard_clients = {"stale": 1}
    hub._vpn_tunnels = {"stale": 1}
    hub._cellular_status = {"stale": 1}
    hub._firewall_rules = ["stale"]
    hub._sms_messages = {"stale": 1}

    await hub.fetch_all_data()

    assert hub._wireguard_clients == {}
    assert hub._vpn_tunnels == {}
    assert hub._cellular_status == {}
    assert hub._firewall_rules == []
    assert hub._sms_messages == {}


async def test_fetch_all_data_collects_parallel_errors() -> None:
    hub = _orchestration_hub(parallel=True)

    async def boom():
        raise RuntimeError("nope")

    hub.fetch_system_status = boom

    await hub.fetch_all_data()

    assert "fan_status" in hub.called


async def test_fetch_all_data_refreshes_token_when_logged_out() -> None:
    hub = _orchestration_hub()
    hub._api = SimpleNamespace(logged_in=False)
    hub.refresh_session_token = AsyncMock()

    await hub.fetch_all_data()

    hub.refresh_session_token.assert_awaited_once()
    assert "system_status" in hub.called


async def test_fetch_all_data_reraises_auth_failures() -> None:
    hub = _orchestration_hub()
    hub._api = SimpleNamespace(logged_in=False)
    hub.refresh_session_token = AsyncMock(side_effect=ConfigEntryAuthFailed())

    with pytest.raises(ConfigEntryAuthFailed):
        await hub.fetch_all_data()


def _parental_hub(groups):

    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._token_error = False
    hub._connect_error = False
    hub._parental_status = SimpleNamespace(groups=groups)
    hub._invoke_api = _passthrough
    hub.fetch_parental_control_status = AsyncMock()
    set_group = AsyncMock()
    hub._api = SimpleNamespace(
        parental_control=SimpleNamespace(set_group=set_group),
    )
    hub.set_group_spy = set_group
    return hub


async def test_assign_device_adds_to_target_group() -> None:
    from custom_components.glinet_router.models import ParentalGroup

    group = ParentalGroup(id="g1", name="Kids", macs=["aa:aa:aa:aa:aa:aa"])
    hub = _parental_hub({"g1": group})

    await hub.assign_device_to_parental_group("BB:BB:BB:BB:BB:BB", "g1")

    args, kwargs = hub.set_group_spy.await_args
    assert args[0] == "g1"
    assert "bb:bb:bb:bb:bb:bb" in kwargs["macs"]


async def test_assign_device_removes_from_other_groups() -> None:
    from custom_components.glinet_router.models import ParentalGroup

    target = ParentalGroup(id="g1", name="Kids", macs=[])
    other = ParentalGroup(id="g2", name="Teens", macs=["bb:bb:bb:bb:bb:bb"])
    hub = _parental_hub({"g1": target, "g2": other})

    await hub.assign_device_to_parental_group("bb:bb:bb:bb:bb:bb", "g1")

    calls = hub.set_group_spy.await_args_list
    assert any(c.args[0] == "g2" and "bb:bb:bb:bb:bb:bb" not in c.kwargs["macs"] for c in calls)


async def test_assign_device_with_no_target_removes_everywhere() -> None:
    from custom_components.glinet_router.models import ParentalGroup

    group = ParentalGroup(id="g1", name="Kids", macs=["bb:bb:bb:bb:bb:bb"])
    hub = _parental_hub({"g1": group})

    await hub.assign_device_to_parental_group("bb:bb:bb:bb:bb:bb", None)

    assert hub.set_group_spy.await_args.kwargs["macs"] == []


async def test_assign_device_skips_groups_already_correct() -> None:
    from custom_components.glinet_router.models import ParentalGroup

    group = ParentalGroup(id="g1", name="Kids", macs=["bb:bb:bb:bb:bb:bb"])
    hub = _parental_hub({"g1": group})

    await hub.assign_device_to_parental_group("bb:bb:bb:bb:bb:bb", "g1")

    hub.set_group_spy.assert_not_awaited()
    hub.fetch_parental_control_status.assert_awaited_once()


def _vpn_hub(tunnels, status, supported=True):
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub.hass = SimpleNamespace()
    hub._vpn_tunnels = {}
    hub._vpn_tunnel_connections = None
    hub._is_dashboard_supported = AsyncMock(return_value=supported)
    hub._dashboard_vpn_client = lambda: SimpleNamespace(
        get_tunnel=AsyncMock(return_value=tunnels),
        get_status=AsyncMock(return_value=status),
    )
    hub._factory_mac = "AA:BB"
    return hub


def test_vpn_tunnels_disabled_when_dashboard_unsupported() -> None:
    import asyncio

    hub = _vpn_hub(None, None, supported=False)
    asyncio.run(hub.fetch_vpn_tunnels())
    assert hub._vpn_tunnels == {}
    assert hub._vpn_tunnel_connections == []


def test_vpn_tunnels_cleared_when_response_empty() -> None:
    import asyncio

    hub = _vpn_hub(None, None)
    asyncio.run(hub.fetch_vpn_tunnels())
    assert hub._vpn_tunnels == {}


def test_vpn_tunnels_marked_connected_from_status_dict() -> None:
    import asyncio
    from unittest.mock import patch

    payload = {
        "default_tunnels": [{"tunnel_id": 1, "name": "A"}],
        "tunnels": [{"tunnel_id": 2, "name": "B"}],
    }
    hub = _vpn_hub(payload, {"status_list": [{"tunnel_id": 1, "status": 1}]})

    with patch("custom_components.glinet_router.coordinator.async_dispatcher_send") as dispatch:
        asyncio.run(hub.fetch_vpn_tunnels())

    assert hub._vpn_tunnels[1].connected is True
    assert hub._vpn_tunnels[2].connected is False
    assert hub._vpn_tunnel_connections == [hub._vpn_tunnels[1]]
    dispatch.assert_called_once()


def test_vpn_tunnels_accepts_status_list_and_enabled_flag() -> None:
    import asyncio
    from unittest.mock import patch

    payload = {"tunnels": [{"tunnel_id": 3, "name": "C"}]}
    hub = _vpn_hub(payload, [{"tunnel_id": 3, "enabled": True}])

    with patch("custom_components.glinet_router.coordinator.async_dispatcher_send"):
        asyncio.run(hub.fetch_vpn_tunnels())

    assert hub._vpn_tunnels[3].connected is True


def test_vpn_tunnels_skips_malformed_entries() -> None:
    import asyncio
    from unittest.mock import patch

    payload = {"default_tunnels": ["bad", {"tunnel_id": 0}], "tunnels": [None]}
    hub = _vpn_hub(payload, {})

    with patch("custom_components.glinet_router.coordinator.async_dispatcher_send"):
        asyncio.run(hub.fetch_vpn_tunnels())

    assert hub._vpn_tunnels == {}


def test_scalar_properties_reflect_internal_state() -> None:
    from custom_components.glinet_router.api.models import RouterStatus

    hub = GLinetHub.__new__(GLinetHub)
    hub._all_clients_raw = [{"online": True}, {"online": "false"}, {"online": 1}]
    hub._all_connected_clients = {
        "a": {"rx": 10, "tx": 20, "total_rx": 100, "total_tx": 200},
        "b": {"rx": 1, "tx": 2, "total_rx": 10, "total_tx": 20},
    }
    hub._traffic_sim_data = {1: {"slot": 1}}
    hub._traffic_config_save_to_flash = True
    hub._tailscale_config = {"enabled": True}
    hub._tailscale_connection = True
    hub._zerotier_status = SimpleNamespace(connected=True)
    hub._sms_messages = {"m": object()}
    hub._router_status = RouterStatus()

    assert hub.online_client_count == 2
    assert hub.current_traffic_download == 11
    assert hub.current_traffic_upload == 22
    assert hub.total_traffic_download == 110
    assert hub.total_traffic_upload == 220
    assert hub.traffic_sim_data == {1: {"slot": 1}}
    assert hub.traffic_config_save_to_flash is True
    assert hub.has_tailscale is True
    assert hub.tailscale_settings == {"enabled": True}
    assert hub.tailscale_connected is True
    assert hub.has_zerotier is True
    assert hub.zerotier_connected is True
    assert hub.sms_messages == {"m": hub.sms_messages["m"]}


def test_zerotier_connected_is_none_without_status() -> None:
    hub = GLinetHub.__new__(GLinetHub)
    hub._zerotier_status = None
    assert hub.zerotier_connected is None
    assert hub.has_zerotier is False


def test_traffic_counters_tolerate_missing_values() -> None:
    hub = GLinetHub.__new__(GLinetHub)
    hub._all_connected_clients = {"a": {}, "b": SimpleNamespace()}
    assert hub.current_traffic_download == 0
    assert hub.current_traffic_upload == 0
    assert hub.total_traffic_download == 0
    assert hub.total_traffic_upload == 0


def _ovpn_control_hub(connections=None):
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._token_error = False
    hub._connect_error = False
    hub._ovpn_clients = {"1_2": SimpleNamespace(tunnel_id=5)}
    hub._ovpn_connections = connections
    hub._invoke_api = _passthrough
    hub.fetch_ovpn_clients = AsyncMock()
    start = AsyncMock()
    stop = AsyncMock()
    hub._api = SimpleNamespace(
        ovpn_client=SimpleNamespace(start=start, stop=stop),
        ovpn_server=SimpleNamespace(start=AsyncMock(), stop=AsyncMock(), get_status=None),
    )
    hub.start_spy, hub.stop_spy = start, stop
    return hub


async def test_start_ovpn_client_stops_everything_first() -> None:
    hub = _ovpn_control_hub(connections=[])

    await hub.start_ovpn_client(1, 2)

    hub.stop_spy.assert_not_awaited()
    hub.start_spy.assert_awaited_once_with(1, 2, 5)
    hub.fetch_ovpn_clients.assert_awaited_once()


async def test_stop_all_ovpns_stops_each_connection() -> None:
    conns = [
        SimpleNamespace(group_id=1, client_id=2, tunnel_id=5),
        SimpleNamespace(group_id=3, client_id=4, tunnel_id=6),
    ]
    hub = _ovpn_control_hub(connections=conns)

    await hub.stop_all_ovpns()

    assert hub.stop_spy.await_count == 2
    hub.fetch_ovpn_clients.assert_awaited_once()


async def test_stop_all_ovpns_is_noop_without_connections() -> None:
    hub = _ovpn_control_hub(connections=None)

    await hub.stop_all_ovpns()

    hub.stop_spy.assert_not_awaited()


async def test_ovpn_server_status_clears_when_unavailable() -> None:
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._token_error = False
    hub._connect_error = False
    hub._ovpn_server_status = {"stale": 1}
    hub._ovpn_server_users = ["stale"]
    hub._api = SimpleNamespace(ovpn_server=SimpleNamespace(get_status=AsyncMock(return_value=None)))
    hub._invoke_api = _passthrough

    await hub.fetch_ovpn_server_status()

    assert hub._ovpn_server_status == {}
    assert hub._ovpn_server_users == ["stale"]


async def test_unreachable_router_marks_entities_unavailable() -> None:
    hub = _orchestration_hub()

    async def unreachable():
        hub._unreachable = True

    hub.fetch_system_status = unreachable

    with pytest.raises(UpdateFailed):
        await hub._async_update_data()


async def test_reachable_router_does_not_raise() -> None:
    hub = _orchestration_hub()

    await hub._async_update_data()

    assert hub._unreachable is False
    assert hub._connect_error is False


async def test_lost_connection_is_logged_before_raising() -> None:
    hub = _orchestration_hub()
    hub._connect_error = False

    async def timeout_call():
        raise TimeoutError

    await hub._invoke_api(timeout_call)

    assert hub._unreachable is True
    assert hub._connect_error is True


async def test_successful_call_leaves_the_router_reachable() -> None:
    hub = _orchestration_hub()

    async def call():
        return "ok"

    assert await hub._invoke_api(call) == "ok"
    assert hub._unreachable is False
    assert hub._connect_error is False


async def test_recovery_inside_a_poll_keeps_the_router_available() -> None:
    hub = _orchestration_hub()
    hub.refresh_session_token = AsyncMock()

    async def flaky():
        raise TimeoutError

    async def healthy():
        return "ok"

    await hub._invoke_api(flaky)
    assert hub._unreachable is True

    await hub._invoke_api(healthy)
    assert hub._unreachable is False

    await hub._async_update_data()


async def test_a_failed_action_raises_home_assistant_error() -> None:
    hub = _orchestration_hub()

    async def boom():
        raise NonZeroResponse("code -1: reboot rejected")

    with pytest.raises(HomeAssistantError):
        await hub._invoke_api(boom, action="reboot")


@pytest.mark.parametrize(
    ("raised", "expected_key"),
    [
        (TimeoutError(), "action_no_response"),
        (TokenError("code -1"), "action_credentials_rejected"),
        (NonZeroResponse("code -32001"), "action_router_error"),
        (ValueError("odd payload"), "action_failed"),
    ],
)
async def test_action_failures_carry_a_translatable_error(
    raised: Exception, expected_key: str
) -> None:
    hub = _orchestration_hub()

    async def boom():
        raise raised

    with pytest.raises(HomeAssistantError) as err:
        await hub._invoke_api(boom, action="reboot")

    assert err.value.translation_key == expected_key
    assert err.value.translation_placeholders["action"] == "reboot"
    assert err.value.translation_placeholders["host"] == hub._host


async def test_an_unreachable_action_raises_home_assistant_error() -> None:
    hub = _orchestration_hub()

    async def boom():
        raise TimeoutError

    with pytest.raises(HomeAssistantError):
        await hub._invoke_api(boom, action="reboot")


async def test_a_failed_poll_still_returns_none_instead_of_raising() -> None:
    hub = _orchestration_hub()

    async def boom():
        raise NonZeroResponse("code -1: nope")

    assert await hub._invoke_api(boom) is None


async def test_hub_actions_surface_router_failures() -> None:
    hub = _orchestration_hub()

    async def boom(*_args, **_kwargs):
        raise NonZeroResponse("code -1: rejected")

    hub._api = SimpleNamespace(system=SimpleNamespace(reboot=boom))

    with pytest.raises(HomeAssistantError):
        await hub.reboot()
