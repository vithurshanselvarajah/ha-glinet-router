from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.glinet_router.api.modules.ovpn_client import OvpnClientModule, OvpnModule


def _module(groups, clients, tunnels, status=None):
    client = SimpleNamespace()
    module = OvpnClientModule(client)
    module.ovpn_legacy = SimpleNamespace(
        get_group_list=AsyncMock(return_value={"groups": groups}),
        get_config_list=AsyncMock(return_value={"clients": clients}),
    )
    module.vpn_client = SimpleNamespace(
        get_tunnel=AsyncMock(return_value={"tunnels": tunnels}),
        get_status=AsyncMock(return_value={"status_list": status or []}),
        set_tunnel=AsyncMock(return_value={"ok": 1}),
    )
    return module


async def test_legacy_module_readers() -> None:
    module = OvpnModule(SimpleNamespace())
    module._call = AsyncMock(return_value={"ok": 1})

    assert await module.get_all_config_list() == {"ok": 1}
    assert await module.get_group_list() == {"ok": 1}
    assert await module.get_config_list(3) == {"ok": 1}
    module._call.assert_awaited_with("ovpn-client", "get_config_list", {"group_id": 3})


async def test_clients_flatten_groups() -> None:
    module = _module(
        groups=[{"group_id": 1, "group_name": "UK"}],
        clients=[{"name": "London", "client_id": 2, "location": "uk", "remote": "r"}],
        tunnels=[{"tunnel_id": 9, "via": {"type": "openvpn"}}],
    )

    clients = await module.get_ovpn_clients()

    assert len(clients) == 1
    assert clients[0]["group_name"] == "UK"
    assert clients[0]["tunnel_id"] == 9
    assert clients[0]["type"] == "ovpn"


async def test_clients_fall_back_to_primary_tunnel() -> None:
    module = _module(
        groups=[{"group_id": 1, "group_name": "UK"}],
        clients=[{"name": "London", "client_id": 2}],
        tunnels=[{"tunnel_id": 5, "name": "Primary Tunnel"}],
    )

    clients = await module.get_ovpn_clients()

    assert clients[0]["tunnel_id"] == 5


async def test_clients_leave_tunnel_unset_when_none_found() -> None:
    module = _module(
        groups=[{"group_id": 1, "group_name": "UK"}],
        clients=[{"name": "London", "client_id": 2}],
        tunnels=[],
    )

    clients = await module.get_ovpn_clients()

    assert clients[0]["tunnel_id"] is None


async def test_status_extracts_entries() -> None:
    module = _module([], [], [], status=[{"type": "openvpn", "status": 1}])
    assert await module.get_status() == [{"type": "openvpn", "status": 1}]


async def test_start_resolves_tunnel_automatically() -> None:
    module = _module([], [], [{"tunnel_id": 7, "via": {"type": "openvpn"}}])

    assert await module.start(1, 2) == {"ok": 1}
    module.vpn_client.set_tunnel.assert_awaited_once_with(
        7, True, via={"group_id": 1, "client_id": 2, "type": "openvpn"}
    )


async def test_start_uses_explicit_tunnel() -> None:
    module = _module([], [], [])

    await module.start(1, 2, tunnel_id=4)

    module.vpn_client.set_tunnel.assert_awaited_once_with(
        4, True, via={"group_id": 1, "client_id": 2, "type": "openvpn"}
    )


async def test_start_raises_without_a_tunnel() -> None:
    module = _module([], [], [])

    with pytest.raises(ValueError):
        await module.start(1, 2)


async def test_stop_finds_active_tunnel() -> None:
    module = _module([], [], [], status=[{"type": "openvpn", "status": 1, "tunnel_id": 6}])

    assert await module.stop(1, 2) == {"ok": 1}
    module.vpn_client.set_tunnel.assert_awaited_once_with(6, False)


async def test_stop_returns_ok_without_active_tunnel() -> None:
    module = _module([], [], [], status=[])

    assert await module.stop(1, 2) == {"ok": True}
    module.vpn_client.set_tunnel.assert_not_awaited()


async def test_stop_uses_explicit_tunnel() -> None:
    module = _module([], [], [])

    await module.stop(1, 2, tunnel_id=8)

    module.vpn_client.set_tunnel.assert_awaited_once_with(8, False)
