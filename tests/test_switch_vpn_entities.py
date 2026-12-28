from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.glinet_router.entities.switch_vpn import (
    OpenVpnClientSwitch,
    OpenVpnServerSwitch,
    TailscaleSwitch,
    VpnTunnelSwitch,
    WireGuardServerSwitch,
    WireGuardSwitch,
    ZeroTierSwitch,
)
from custom_components.glinet_router.models import (
    OpenVpnClient,
    VpnTunnel,
    VpnTunnelType,
    WireGuardClient,
)


def _hub(**overrides) -> MagicMock:
    hub = MagicMock()
    hub.device_mac = "00:11:22:33:44:55"
    hub.device_info = {"identifiers": {("glinet_router", "aa")}}
    hub.has_tailscale = True
    hub.tailscale_connected = True
    hub.vpn_clients = {}
    hub.ovpn_clients = {}
    hub.vpn_tunnels = {}
    hub.connected_vpn_clients = None
    hub.wg_server_status = SimpleNamespace(enabled=True)
    hub.ovpn_server_status = SimpleNamespace(enabled=False)
    hub.zerotier_status = SimpleNamespace(
        enabled=True,
        network_id="abc",
        connected=True,
        zerotier_ip="10.1.1.1",
        lan_ip="192.168.8.1",
        wan_ip="1.2.3.4",
    )
    hub.async_request_refresh = AsyncMock()
    for name in (
        "connect_tailscale",
        "disconnect_tailscale",
        "start_vpn_client",
        "stop_vpn_client",
        "start_wg_server",
        "stop_wg_server",
        "start_ovpn_client",
        "stop_ovpn_client",
        "start_ovpn_server",
        "stop_ovpn_server",
        "start_zerotier",
        "stop_zerotier",
        "set_vpn_tunnel",
    ):
        setattr(hub, name, AsyncMock())
    for key, value in overrides.items():
        setattr(hub, key, value)
    return hub


def test_tailscale_switch_identity_and_toggle() -> None:
    hub = _hub()
    switch = TailscaleSwitch(hub)

    assert switch.unique_id == "uid/00:11:22:33:44:55/tailscale"
    assert switch.name == "Tailscale"
    assert switch.is_on is True
    assert switch.entity_registry_enabled_default is True
    assert switch.entity_registry_visible_default is True


async def test_tailscale_switch_actions() -> None:
    hub = _hub()
    switch = TailscaleSwitch(hub)

    await switch.async_turn_on()
    await switch.async_turn_off()

    hub.connect_tailscale.assert_awaited_once()
    hub.disconnect_tailscale.assert_awaited_once()


def test_wireguard_switch_identity_tracks_client() -> None:
    client = WireGuardClient(name="phone", connected=False, group_id=1, peer_id=7)
    hub = _hub()
    switch = WireGuardSwitch(hub, client)

    assert switch.unique_id == "uid/00:11:22:33:44:55/wg_client_7"
    assert switch.name == "WG Client phone"
    assert switch.is_on is False

    connected = WireGuardClient(name="phone", connected=True, group_id=1, peer_id=7)
    hub.vpn_clients = {7: connected}
    assert switch.is_on is True


def test_wireguard_switch_identity_survives_a_rename() -> None:
    hub = _hub()
    before = WireGuardSwitch(hub, WireGuardClient(name="phone", connected=False, peer_id=7))
    after = WireGuardSwitch(hub, WireGuardClient(name="Pixel", connected=False, peer_id=7))

    assert before.unique_id == after.unique_id == "uid/00:11:22:33:44:55/wg_client_7"


async def test_wireguard_switch_starts_and_stops() -> None:
    client = WireGuardClient(name="phone", connected=False, group_id=1, peer_id=7, tunnel_id=3)
    hub = _hub()
    switch = WireGuardSwitch(hub, client)

    await switch.async_turn_on()
    hub.start_vpn_client.assert_awaited_with(1, 7)

    await switch.async_turn_off()
    hub.stop_vpn_client.assert_awaited_with(1, 7)


async def test_wireguard_switch_stops_other_tunnels_first() -> None:
    other = WireGuardClient(name="other", connected=True, group_id=9, peer_id=9)
    client = WireGuardClient(name="phone", connected=False, group_id=1, peer_id=7)
    hub = _hub(connected_vpn_clients=[other])
    switch = WireGuardSwitch(hub, client)

    await switch.async_turn_on()

    hub.stop_vpn_client.assert_awaited_with(9, 9)
    hub.start_vpn_client.assert_awaited_with(1, 7)


async def test_wireguard_switch_skips_stop_when_client_is_active() -> None:
    client = WireGuardClient(name="phone", connected=True, group_id=1, peer_id=7)
    hub = _hub(connected_vpn_clients=[client])
    switch = WireGuardSwitch(hub, client)

    await switch.async_turn_on()

    hub.stop_vpn_client.assert_not_awaited()


def test_wireguard_server_switch_state() -> None:
    hub = _hub()
    switch = WireGuardServerSwitch(hub)

    assert switch.unique_id == "uid/00:11:22:33:44:55/wg_server"
    assert switch.name == "WG Server"
    assert switch.is_on is True

    hub.wg_server_status = None
    assert switch.is_on is None


async def test_wireguard_server_switch_actions_use_delay() -> None:
    hub = _hub()
    switch = WireGuardServerSwitch(hub)

    with patch("custom_components.glinet_router.entities.switch_base.asyncio.sleep", AsyncMock()):
        await switch.async_turn_on()
        await switch.async_turn_off()

    hub.start_wg_server.assert_awaited_once()
    hub.stop_wg_server.assert_awaited_once()


def test_openvpn_client_switch_names() -> None:
    client = OpenVpnClient(name="London", connected=False, group_id=1, client_id=2)
    switch = OpenVpnClientSwitch(_hub(), client)
    assert switch.name == "OpenVPN London"
    assert switch.unique_id == "uid/00:11:22:33:44:55/1_2/ovpn_client"

    grouped = OpenVpnClient(
        name="London", connected=False, group_id=1, client_id=2, group_name="UK"
    )
    assert OpenVpnClientSwitch(_hub(), grouped).name == "OpenVPN UK London"


def test_openvpn_client_switch_state_tracks_client() -> None:
    client = OpenVpnClient(name="London", connected=False, group_id=1, client_id=2)
    hub = _hub()
    switch = OpenVpnClientSwitch(hub, client)
    assert switch.is_on is False

    hub.ovpn_clients = {
        "1_2": OpenVpnClient(name="London", connected=True, group_id=1, client_id=2)
    }
    assert switch.is_on is True


async def test_openvpn_client_switch_actions() -> None:
    client = OpenVpnClient(name="London", connected=False, group_id=1, client_id=2, tunnel_id=5)
    hub = _hub()
    switch = OpenVpnClientSwitch(hub, client)

    with patch("custom_components.glinet_router.entities.switch_base.asyncio.sleep", AsyncMock()):
        await switch.async_turn_on()
        await switch.async_turn_off()

    hub.start_ovpn_client.assert_awaited_with(1, 2)
    hub.stop_ovpn_client.assert_awaited_with(1, 2, 5)


@pytest.mark.parametrize(
    ("tunnel_type", "token"),
    [
        (VpnTunnelType.WIREGUARD, "wg"),
        (VpnTunnelType.OPENVPN, "ovpn"),
        (VpnTunnelType.UNKNOWN, "unknown"),
    ],
)
def test_vpn_tunnel_switch_unique_id(tunnel_type, token) -> None:
    tunnel = VpnTunnel(
        tunnel_id=4, name="t", tunnel_type=tunnel_type, enabled=True, connected=False
    )
    switch = VpnTunnelSwitch(_hub(), tunnel)
    assert switch.unique_id == f"uid/00:11:22:33:44:55/vpn_tunnel/{token}/4"


@pytest.mark.parametrize(
    ("tunnel_type", "expected"),
    [
        (VpnTunnelType.WIREGUARD, "WG Tunnel home"),
        (VpnTunnelType.OPENVPN, "OpenVPN Tunnel home"),
        (VpnTunnelType.UNKNOWN, "VPN Tunnel home"),
    ],
)
def test_vpn_tunnel_switch_names(tunnel_type, expected) -> None:
    tunnel = VpnTunnel(
        tunnel_id=4, name="home", tunnel_type=tunnel_type, enabled=True, connected=False
    )
    assert VpnTunnelSwitch(_hub(), tunnel).name == expected


def test_vpn_tunnel_switch_falls_back_to_id_in_name() -> None:
    tunnel = VpnTunnel(
        tunnel_id=4, name="", tunnel_type=VpnTunnelType.WIREGUARD, enabled=True, connected=False
    )
    assert VpnTunnelSwitch(_hub(), tunnel).name == "WG Tunnel Tunnel 4"


def test_vpn_tunnel_switch_exposes_attributes() -> None:
    tunnel = VpnTunnel(
        tunnel_id=4,
        name="home",
        tunnel_type=VpnTunnelType.WIREGUARD,
        enabled=True,
        connected=True,
        killswitch=True,
        is_default=True,
        via={"type": "wan"},
    )
    attrs = VpnTunnelSwitch(_hub(), tunnel).extra_state_attributes

    assert attrs["tunnel_id"] == 4
    assert attrs["tunnel_type"] == "wireguard"
    assert attrs["connected"] is True
    assert attrs["killswitch"] is True
    assert attrs["is_default"] is True
    assert attrs["via"] == {"type": "wan"}


async def test_vpn_tunnel_switch_actions() -> None:
    tunnel = VpnTunnel(
        tunnel_id=4, name="home", tunnel_type=VpnTunnelType.WIREGUARD, enabled=True, connected=False
    )
    hub = _hub()
    switch = VpnTunnelSwitch(hub, tunnel)

    await switch.async_turn_on()
    hub.set_vpn_tunnel.assert_awaited_with(4, True)

    await switch.async_turn_off()
    hub.set_vpn_tunnel.assert_awaited_with(4, False)


def test_vpn_tunnel_switch_caches_tunnel_when_missing() -> None:
    tunnel = VpnTunnel(
        tunnel_id=4, name="home", tunnel_type=VpnTunnelType.WIREGUARD, enabled=True, connected=False
    )
    switch = VpnTunnelSwitch(_hub(), tunnel)
    assert switch.is_on is True


def test_openvpn_server_switch_state() -> None:
    hub = _hub()
    switch = OpenVpnServerSwitch(hub)

    assert switch.unique_id == "uid/00:11:22:33:44:55/ovpn_server"
    assert switch.name == "OpenVPN Server"
    assert switch.is_on is False

    hub.ovpn_server_status = None
    assert switch.is_on is None


async def test_openvpn_server_switch_actions_use_delay() -> None:
    hub = _hub()
    switch = OpenVpnServerSwitch(hub)

    with patch("custom_components.glinet_router.entities.switch_base.asyncio.sleep", AsyncMock()):
        await switch.async_turn_on()
        await switch.async_turn_off()

    hub.start_ovpn_server.assert_awaited_once()
    hub.stop_ovpn_server.assert_awaited_once()


def test_zerotier_switch_state_and_attributes() -> None:
    hub = _hub()
    switch = ZeroTierSwitch(hub)

    assert switch.unique_id == "uid/00:11:22:33:44:55/zerotier"
    assert switch.name == "ZeroTier"
    assert switch.icon == "mdi:lan-connect"
    assert switch.is_on is True
    assert switch.available is True
    attrs = switch.extra_state_attributes
    assert attrs["network_id"] == "abc"
    assert attrs["zerotier_ip"] == "10.1.1.1"
    assert "note" not in attrs


def test_zerotier_switch_without_status() -> None:
    hub = _hub(zerotier_status=None)
    switch = ZeroTierSwitch(hub)

    assert switch.is_on is None
    assert switch.available is False
    assert switch.extra_state_attributes == {}


def test_zerotier_switch_notes_missing_network_id() -> None:
    hub = _hub(
        zerotier_status=SimpleNamespace(
            enabled=True,
            network_id="",
            connected=False,
            zerotier_ip=None,
            lan_ip=None,
            wan_ip=None,
        )
    )
    attrs = ZeroTierSwitch(hub).extra_state_attributes

    assert attrs["note"] == "Add ZeroTier Network ID in router settings"
    assert ZeroTierSwitch(hub).available is False


async def test_zerotier_switch_actions() -> None:
    hub = _hub()
    switch = ZeroTierSwitch(hub)

    await switch.async_turn_on()
    await switch.async_turn_off()

    hub.start_zerotier.assert_awaited_once()
    hub.stop_zerotier.assert_awaited_once()
