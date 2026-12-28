from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

from custom_components.glinet_router.api.exceptions import APIClientError
from custom_components.glinet_router.api.modules.wg_client import (
    VpnClientModule,
    WgClientModule,
    WireGuardModule,
)


def _vpn_module(response=None, error=None):
    module = VpnClientModule(SimpleNamespace())
    module._call = AsyncMock(return_value=response, side_effect=error)
    return module


async def test_wireguard_module_readers() -> None:
    module = WireGuardModule(SimpleNamespace())
    module._call = AsyncMock(return_value={"ok": 1})

    assert await module.get_all_config_list() == {"ok": 1}
    assert await module.get_status() == {"ok": 1}


async def test_vpn_client_get_tunnel_returns_payload() -> None:
    module = _vpn_module({"tunnels": [{"tunnel_id": 1}]})
    assert await module.get_tunnel() == {"tunnels": [{"tunnel_id": 1}]}


async def test_vpn_client_get_tunnel_swallows_api_errors() -> None:
    module = _vpn_module(error=APIClientError("boom"))
    assert await module.get_tunnel() == {"tunnels": [], "default_tunnels": []}


async def test_vpn_client_set_tunnel_payload() -> None:
    module = _vpn_module({"ok": 1})
    assert await module.set_tunnel(3, True) == {"ok": 1}
    module._call.assert_awaited_with("vpn-client", "set_tunnel", {"enabled": True, "tunnel_id": 3})


async def test_vpn_client_set_tunnel_by_peer_optional_fields() -> None:
    module = _vpn_module({"ok": 1})
    await module.set_tunnel_by_peer(False, "wireguard")
    module._call.assert_awaited_with(
        "vpn-client", "set_tunnel", {"enabled": False, "type": "wireguard"}
    )

    await module.set_tunnel_by_peer(True, "wireguard", group_id=1, peer_id=2, tunnel_id=3)
    module._call.assert_awaited_with(
        "vpn-client",
        "set_tunnel",
        {"enabled": True, "type": "wireguard", "group_id": 1, "peer_id": 2, "tunnel_id": 3},
    )


def _wg_module(firmware_49: bool):
    client = SimpleNamespace(_is_firmware_at_least=AsyncMock(return_value=firmware_49))
    module = WgClientModule(client)
    module.wireguard = SimpleNamespace(
        get_all_config_list=AsyncMock(
            return_value={
                "config_list": [
                    {
                        "group_name": "Home",
                        "group_id": 1,
                        "peers": [{"name": "phone", "peer_id": 7, "tunnel_id": 2}],
                    },
                    {"group_name": "Empty", "group_id": 2, "peers": []},
                ]
            }
        ),
        get_status=AsyncMock(return_value={"status": 1}),
    )
    module.vpn_client = SimpleNamespace(
        get_status=AsyncMock(return_value={"status_list": [{"peer_id": 7, "status": 1}]}),
        set_tunnel_by_peer=AsyncMock(return_value={"ok": 1}),
        set_tunnel=AsyncMock(return_value={"ok": 1}),
    )
    return module


async def test_wireguard_clients_flatten_peers() -> None:
    module = _wg_module(firmware_49=False)

    clients = await module.get_wireguard_clients()

    assert clients == [{"name": "Home/phone", "group_id": 1, "peer_id": 7, "tunnel_id": 2}]


async def test_wireguard_state_uses_vpn_client_on_49() -> None:
    module = _wg_module(firmware_49=True)
    assert await module.get_wireguard_state() == [{"peer_id": 7, "status": 1}]


async def test_wireguard_state_uses_legacy_endpoint_before_49() -> None:
    module = _wg_module(firmware_49=False)
    assert await module.get_wireguard_state() == [{"status": 1}]


async def test_start_wireguard_client_uses_peer_api_on_49() -> None:
    module = _wg_module(firmware_49=True)

    assert await module.start_wireguard_client(1, 7) == {"ok": 1}
    module.vpn_client.set_tunnel_by_peer.assert_awaited_once_with(
        enabled=True, tunnel_type="wireguard", group_id=1, peer_id=7
    )


async def test_stop_wireguard_client_uses_legacy_api_before_49() -> None:
    module = _wg_module(firmware_49=False)

    assert await module.stop_wireguard_client(1, 7) == {"ok": 1}
    module.vpn_client.set_tunnel.assert_awaited_once_with(7, False)


async def test_wireguard_clients_skip_profiles_missing_ids() -> None:
    module = _wg_module(firmware_49=False)
    module.wireguard.get_all_config_list = AsyncMock(
        return_value={
            "config_list": [
                {"peers": [{"name": "no group", "peer_id": 1}]},
                {"group_id": 1, "group_name": "G", "peers": [{"name": "no peer id"}]},
                {
                    "group_id": 2,
                    "group_name": "Home",
                    "peers": [{"peer_id": 7, "tunnel_id": 9}],
                },
            ]
        }
    )

    assert await module.get_wireguard_clients() == [
        {"name": "Home/7", "group_id": 2, "peer_id": 7, "tunnel_id": 9}
    ]


async def test_wireguard_state_accepts_a_list_on_legacy_firmware() -> None:
    module = _wg_module(firmware_49=False)
    module.wireguard.get_status = AsyncMock(return_value=[{"peer_id": 1, "status": 1}])

    assert await module.get_wireguard_state() == [{"peer_id": 1, "status": 1}]
