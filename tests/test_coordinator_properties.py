from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.glinet_router.coordinator import GLinetHub
from custom_components.glinet_router.models import (
    OpenVpnClient,
    VpnTunnel,
    VpnTunnelType,
    WireGuardClient,
)


def _hub(**overrides) -> GLinetHub:
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "http://router"
    hub._entry = SimpleNamespace(unique_id="uid-1", entry_id="entry-1")
    hub._factory_mac = "00:11:22:33:44:55"
    hub._model = "mr200"
    hub._sw_version = "4.8.0"
    hub._serial_number = "SN12345"
    hub._api = None
    hub._upgrade_info = {"a": 1}
    hub._upgrade_config = {"b": 2}
    hub._upgrade_status = {"c": 3}
    hub._devices = {}
    hub._wifi_ifaces = {}
    hub._wireguard_clients = {}
    hub._wireguard_connections = None
    hub._vpn_tunnels = {}
    hub._vpn_tunnel_connections = None
    hub._wg_server_status = {}
    hub._wg_server_peers = []
    hub._ovpn_clients = {}
    hub._ovpn_connections = None
    hub._ovpn_server_status = {}
    hub._ovpn_server_users = []
    hub._system_status = None
    hub._kmwan_status = {}
    hub._repeater_status = None
    hub._repeater_config = {}
    hub._scanned_networks = []
    hub._saved_networks = []
    hub._last_wifi_scan = None
    hub._parental_status = SimpleNamespace(groups={})
    hub._fan_status = None
    hub._led_enabled = True
    hub._tailscale_config = {}
    hub._tailscale_connection = None
    hub._zerotier_status = None
    hub._sms_messages = {}
    hub._traffic_sim_data = {}
    hub._traffic_config_save_to_flash = None
    hub._cellular_status = {}
    hub._access_control_mode = "black"
    hub.hass = MagicMock()
    for key, value in overrides.items():
        setattr(hub, key, value)
    return hub


def test_simple_identity_properties() -> None:
    hub = _hub()

    assert hub.router_host == "http://router"
    assert hub.router_id == "uid-1"
    assert hub.router_model == "MR200"
    assert hub.hub_name == "GL.iNet MR200"
    assert hub.firmware_version == "4.8.0"
    assert hub.device_mac == "00:11:22:33:44:55"
    assert hub.upgrade_info == {"a": 1}
    assert hub.upgrade_config == {"b": 2}
    assert hub.upgrade_status == {"c": 3}
    assert hub.tracked_devices == {}
    assert hub.wifi_interfaces == {}
    assert hub.vpn_clients == {}
    assert hub.connected_vpn_clients is None
    assert hub.vpn_tunnels == {}
    assert hub.connected_vpn_tunnels is None
    assert hub.ovpn_clients == {}
    assert hub.connected_ovpn_clients is None
    assert hub.ovpn_server_connected_users == 0
    assert hub.router_status is None
    assert hub.kmwan_status == {}


def test_router_id_falls_back_to_entry_id() -> None:
    hub = _hub(_entry=SimpleNamespace(unique_id=None, entry_id="entry-1"))
    assert hub.router_id == "entry-1"


def test_firmware_version_tuple_variants() -> None:
    assert _hub().firmware_version_tuple == (4, 8, 0, 0)
    assert _hub(_sw_version="UNKNOWN").firmware_version_tuple is None
    assert _hub(_sw_version="").firmware_version_tuple is None


def test_firmware_version_tuple_handles_bad_values() -> None:
    with patch(
        "custom_components.glinet_router.coordinator.decode_firmware_version",
        side_effect=ValueError,
    ):
        assert _hub().firmware_version_tuple is None


def test_is_firmware_4_9_or_above_uses_cached_version() -> None:
    hub = _hub(_sw_version="", _api=SimpleNamespace(_firmware_version=(4, 9, 0, 0)))
    assert hub.is_firmware_4_9_or_above is True

    hub = _hub(_sw_version="", _api=SimpleNamespace(_firmware_version=None))
    assert hub.is_firmware_4_9_or_above is False

    hub = _hub(_sw_version="", _api=None)
    assert hub.is_firmware_4_9_or_above is False


def test_router_api_requires_initialisation() -> None:
    hub = _hub()
    with pytest.raises(RuntimeError):
        assert hub.router_api is not None


def test_router_device_id_resolves_device() -> None:
    hub = _hub()
    hub.hass = "hass"
    with patch("custom_components.glinet_router.coordinator.dr.async_get") as registry:
        registry.return_value.async_get_device_by_identifier.return_value = SimpleNamespace(
            id="dev"
        )
        assert hub.router_device_id == "dev"

        registry.return_value.async_get_device_by_identifier.return_value = None
        assert hub.router_device_id is None


def test_device_info_shape() -> None:
    hub = _hub()
    info = hub.device_info

    assert info["manufacturer"] == "GL.iNet"
    assert info["model"] == "MR200"
    assert info["configuration_url"] == "http://router"


def test_wireguard_server_properties() -> None:
    hub = _hub(_wg_server_status={"enabled": True}, _wg_server_peers=[{"online": 1}])

    assert hub.wg_server_status is not None
    assert hub.wg_server_connected_users >= 0

    hub = _hub()
    assert hub.wg_server_status is None
    assert hub.wg_server_connected_users == 0


def test_openvpn_server_properties() -> None:
    hub = _hub(_ovpn_server_status={"enabled": True}, _ovpn_server_users=[{"n": 1}, {"n": 2}])

    assert hub.ovpn_server_status is not None
    assert hub.ovpn_server_connected_users == 2

    assert _hub().ovpn_server_status is None


def test_active_vpn_connections_combines_sources() -> None:
    tunnel = VpnTunnel(
        tunnel_id=1, name="t", tunnel_type=VpnTunnelType.WIREGUARD, enabled=True, connected=True
    )
    wg = WireGuardClient(name="w", connected=True, group_id=1, peer_id=1)
    ovpn = OpenVpnClient(name="o", connected=True, group_id=1, client_id=1)

    hub = _hub(
        _vpn_tunnel_connections=[tunnel],
        _wireguard_connections=[wg],
        _ovpn_connections=[ovpn],
    )

    assert hub.active_vpn_connections == [tunnel, wg, ovpn]


def test_active_vpn_connections_empty() -> None:
    assert _hub().active_vpn_connections == []


def test_upgrade_helpers() -> None:
    hub = _hub(_upgrade_info={"status": 1, "percent": 50})

    assert hub.upgrade_status == {"c": 3}


def test_async_poll_update_refreshes() -> None:
    import asyncio

    hub = _hub()
    hub.async_refresh = AsyncMock()

    asyncio.run(hub._async_poll_update(None))

    hub.async_refresh.assert_awaited_once()


async def test_custom_request_delegates() -> None:
    hub = _hub()
    hub._invoke_api = AsyncMock(return_value={"ok": 1})
    hub._api = SimpleNamespace(custom_call=AsyncMock())

    assert await hub.custom_request("x/y", {"a": 1}) == {"ok": 1}


async def test_reboot_delegates() -> None:
    hub = _hub()
    hub._invoke_api = AsyncMock()
    hub._api = SimpleNamespace(system=SimpleNamespace(reboot=AsyncMock()))

    await hub.reboot(3)

    hub._invoke_api.assert_awaited_once()


def test_dashboard_properties() -> None:
    hub = _hub(_vpn_tunnels={1: SimpleNamespace(tunnel_type=VpnTunnelType.WIREGUARD)})
    assert hub.vpn_tunnels


def test_scan_and_saved_network_properties() -> None:
    hub = _hub(_scanned_networks=[1], _saved_networks=[2], _last_wifi_scan="t")

    assert hub.scanned_networks == [1]
    assert hub.saved_networks == [2]
    assert hub.last_wifi_scan == "t"


def test_repeater_properties() -> None:
    from custom_components.glinet_router.models import RepeaterState

    status = SimpleNamespace(state=RepeaterState.CONNECTED, bare_mode=False)
    config = {"auto": True, "smart_reconnect": False, "lock_band": "5g"}
    hub = _hub(_repeater_status=status, _repeater_config=config)

    assert hub.repeater_status is status
    assert hub.repeater_config == config
    assert hub.repeater_auto_switch is True
    assert hub.repeater_smart_reconnect is False
    assert hub.repeater_bare_mode is False
    assert hub.repeater_band == "5g"
    assert hub.repeater_connected is True


def test_repeater_properties_without_status() -> None:
    hub = _hub(_repeater_status=None)
    assert hub.repeater_connected is None
    assert hub.repeater_bare_mode is None


def test_fan_and_led_properties() -> None:
    fan = SimpleNamespace(speed=1, running=True, temperature_threshold=80)
    hub = _hub(_fan_status=fan, _led_enabled=False)

    assert hub.fan_status is fan
    assert hub.fan_speed == 1
    assert hub.fan_running is True
    assert hub.fan_temperature_threshold == 80
    assert hub.led_enabled is False


def test_fan_properties_without_status() -> None:
    hub = _hub()

    assert hub.fan_status is None
    assert hub.fan_speed is None
    assert hub.fan_running is None
    assert hub.fan_temperature_threshold is None
