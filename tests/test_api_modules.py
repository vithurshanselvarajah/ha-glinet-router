from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.glinet_router.api.modules.adguard import AdGuardModule
from custom_components.glinet_router.api.modules.diag import DiagModule
from custom_components.glinet_router.api.modules.fan import FanModule
from custom_components.glinet_router.api.modules.macclone import MacCloneModule
from custom_components.glinet_router.api.modules.ovpn_server import OvpnServerModule
from custom_components.glinet_router.api.modules.wg_server import WgServerModule
from custom_components.glinet_router.api.modules.wifi import WifiModule


def _module(cls, response):
    module = cls(SimpleNamespace())
    module._call = AsyncMock(return_value=response)
    return module


@pytest.mark.parametrize(
    ("cls", "method", "expected"),
    [
        (FanModule, "get_status", {"speed": 1}),
        (FanModule, "get_config", {"temperature": 80}),
        (AdGuardModule, "get_config", {"enabled": True}),
        (MacCloneModule, "get_mac", {"mac": "aa:bb"}),
        (WgServerModule, "get_status", {"status": 1}),
        (WgServerModule, "get_config", {"port": 51820}),
        (OvpnServerModule, "get_status", {"status": 1}),
        (OvpnServerModule, "get_config", {"port": 1194}),
        (WifiModule, "get_config", {"res": []}),
    ],
)
async def test_read_helpers_return_payload(cls, method, expected) -> None:
    module = _module(cls, expected)
    assert await getattr(module, method)() == expected


@pytest.mark.parametrize(
    ("cls", "method"),
    [
        (WgServerModule, "start"),
        (WgServerModule, "stop"),
        (OvpnServerModule, "start"),
        (OvpnServerModule, "stop"),
    ],
)
async def test_server_start_stop_return_payload(cls, method) -> None:
    module = _module(cls, {"ok": 1})
    assert await getattr(module, method)() == {"ok": 1}


async def test_fan_set_config_and_test_return_empty_on_no_payload() -> None:
    module = _module(FanModule, None)
    assert await module.set_config(80) == {}
    assert await module.set_test() == {}


async def test_fan_set_config_sends_temperature() -> None:
    module = _module(FanModule, {"ok": 1})
    await module.set_config(85)
    module._call.assert_awaited_once_with("fan", "set_config", {"temperature": 85})


async def test_fan_set_test_sends_flags() -> None:
    module = _module(FanModule, {"ok": 1})
    await module.set_test(False, 5)
    module._call.assert_awaited_once_with("fan", "set_test", {"test": False, "time": 5})


async def test_adguard_set_config_sends_both_flags() -> None:
    module = _module(AdGuardModule, {"ok": 1})
    await module.set_config(True, False)
    module._call.assert_awaited_once_with(
        "adguardhome", "set_config", {"enabled": True, "dns_enabled": False}
    )


async def test_ovpn_server_user_list_extracts_entries() -> None:
    module = _module(OvpnServerModule, {"user_list": [{"name": "a"}, {"name": "b"}]})
    assert await module.get_user_list() == [{"name": "a"}, {"name": "b"}]


async def test_ovpn_server_user_list_defaults_to_empty() -> None:
    module = _module(OvpnServerModule, {})
    assert await module.get_user_list() == []


async def test_wg_server_set_config_omits_optional_fields() -> None:
    module = _module(WgServerModule, {"ok": 1})
    await module.set_config("10.0.0.1", 51820)
    module._call.assert_awaited_once_with(
        "wg-server", "set_config", {"address_v4": "10.0.0.1", "port": 51820}
    )


async def test_diag_ping_reports_success() -> None:
    client = SimpleNamespace(
        sid="s",
        _build_sid_payload=lambda *args: {"args": args},
        _send_request=AsyncMock(return_value=[{"result": 0}]),
    )
    module = DiagModule(client)
    assert await module.ping("1.1.1.1") is True


async def test_diag_ping_reports_empty_response() -> None:
    client = SimpleNamespace(
        sid="s",
        _build_sid_payload=lambda *args: {"args": args},
        _send_request=AsyncMock(return_value=[]),
    )
    module = DiagModule(client)
    assert await module.ping("1.1.1.1") is False


async def test_wifi_interfaces_parsed_from_config() -> None:
    module = _module(
        WifiModule,
        {
            "res": [
                {
                    "ifaces": [
                        {
                            "name": "wifi0",
                            "enabled": 1,
                            "ssid": "home",
                            "guest": False,
                            "hidden": True,
                            "encryption": "wpa2",
                        },
                        {"no_name": True},
                    ]
                }
            ]
        },
    )

    ifaces = await module.get_interfaces()

    assert set(ifaces) == {"wifi0"}
    assert ifaces["wifi0"].enabled is True
    assert ifaces["wifi0"].ssid == "home"
    assert ifaces["wifi0"].hidden is True
    assert ifaces["wifi0"].encryption == "wpa2"


async def test_wifi_set_interface_enabled_rejects_unknown_interface() -> None:
    module = _module(WifiModule, {"res": []})
    with pytest.raises(ValueError):
        await module.set_interface_enabled("wifi9", True)


async def test_wifi_set_interface_enabled_writes_config() -> None:
    module = _module(WifiModule, {"res": [{"ifaces": [{"name": "wifi0"}]}]})
    module._call = AsyncMock(
        side_effect=[
            {"res": [{"ifaces": [{"name": "wifi0"}]}]},
            {"ok": 1},
        ]
    )

    result = await module.set_interface_enabled("wifi0", False)

    assert result == {"ok": 1}


async def test_wg_server_set_config_includes_optional_fields() -> None:
    module = _module(WgServerModule, {"ok": 1})
    await module.set_config("10.0.0.1", 51820, address_v6="fd00::1", private_key="k")
    module._call.assert_awaited_once_with(
        "wg-server",
        "set_config",
        {
            "address_v4": "10.0.0.1",
            "port": 51820,
            "address_v6": "fd00::1",
            "private_key": "k",
        },
    )


async def test_wg_server_peer_list_and_mutation_helpers() -> None:
    module = _module(WgServerModule, {"peers": [{"id": 1}]})
    assert await module.get_peer_list() == [{"id": 1}]

    module = _module(WgServerModule, {"ok": 1})
    await module.add_peer("phone", allowed_ips="10.0.0.2/32")
    module._call.assert_awaited_once_with(
        "wg-server", "add_peer", {"name": "phone", "allowed_ips": "10.0.0.2/32"}
    )

    await module.remove_peer(3, remove_all=True)
    await module.set_peer(4, enabled=False)


async def test_wg_server_peer_list_defaults_to_empty() -> None:
    module = _module(WgServerModule, {})
    assert await module.get_peer_list() == []


from custom_components.glinet_router.api.modules.repeater import RepeaterModule
from custom_components.glinet_router.api.modules.vpn_client import VpnClientModule


@pytest.mark.parametrize(
    ("method", "expected"),
    [("get_status", {"a": 1}), ("get_tunnel", {"tunnels": []})],
)
async def test_vpn_client_readers(method, expected) -> None:
    module = _module(VpnClientModule, expected)
    assert await getattr(module, method)() == expected


async def test_vpn_client_set_tunnel_without_via() -> None:
    module = _module(VpnClientModule, {"ok": 1})
    await module.set_tunnel(1, True)
    module._call.assert_awaited_once_with(
        "vpn-client", "set_tunnel", {"enabled": True, "tunnel_id": 1}
    )


async def test_vpn_client_set_tunnel_with_via() -> None:
    module = _module(VpnClientModule, {"ok": 1})
    await module.set_tunnel(1, False, via={"type": "wireguard"})
    module._call.assert_awaited_once_with(
        "vpn-client",
        "set_tunnel",
        {"enabled": False, "tunnel_id": 1, "via": {"type": "wireguard"}},
    )


async def test_vpn_client_set_tunnel_by_peer_optional_fields() -> None:
    module = _module(VpnClientModule, {"ok": 1})
    await module.set_tunnel_by_peer(True, "wireguard")
    module._call.assert_awaited_once_with(
        "vpn-client", "set_tunnel", {"enabled": True, "type": "wireguard"}
    )


async def test_vpn_client_set_tunnel_by_peer_includes_ids() -> None:
    module = _module(VpnClientModule, {"ok": 1})
    await module.set_tunnel_by_peer(True, "openvpn", group_id=1, peer_id=2, tunnel_id=3)
    module._call.assert_awaited_once_with(
        "vpn-client",
        "set_tunnel",
        {"enabled": True, "type": "openvpn", "group_id": 1, "peer_id": 2, "tunnel_id": 3},
    )


@pytest.mark.parametrize(
    ("method", "response", "expected"),
    [
        ("get_status", {"a": 1}, {"a": 1}),
        ("get_config", {"ssid": "x"}, {"ssid": "x"}),
        ("set_config", None, {}),
        ("set_config", {"ok": 1}, {"ok": 1}),
        ("disconnect", None, {}),
        ("enter_bare_mode", {"ok": 1}, {"ok": 1}),
        ("exit_bare_mode", None, {}),
        ("get_channel_prompt", {"ok": 1}, {"ok": 1}),
        ("set_channel_prompt", None, {}),
        ("remove_saved_ap", None, {}),
    ],
)
async def test_repeater_helpers(method, response, expected) -> None:
    module = _module(RepeaterModule, response)
    if method in {"set_config", "set_channel_prompt"}:
        assert await getattr(module, method)({}) == expected
    elif method == "remove_saved_ap":
        assert await getattr(module, method)("x") == expected
    else:
        assert await getattr(module, method)() == expected


async def test_repeater_scan_uses_long_timeout_and_extracts_results() -> None:
    client = SimpleNamespace(
        sid="s",
        _build_sid_payload=lambda *args: {"args": args},
        _send_request=AsyncMock(return_value={"res": [{"ssid": "a"}]}),
    )
    module = RepeaterModule(client)

    assert await module.scan({"refresh": True}) == [{"ssid": "a"}]
    assert client._send_request.await_args.kwargs["timeout_seconds"] == 30


async def test_repeater_connect_uses_long_timeout() -> None:
    client = SimpleNamespace(
        sid="s",
        _build_sid_payload=lambda *args: {"args": args},
        _send_request=AsyncMock(return_value={"ok": 1}),
    )
    module = RepeaterModule(client)

    assert await module.connect({"ssid": "x"}) == {"ok": 1}
    assert client._send_request.await_args.kwargs["timeout_seconds"] == 5


async def test_repeater_connect_returns_empty_when_no_payload() -> None:
    client = SimpleNamespace(
        sid="s",
        _build_sid_payload=lambda *args: {"args": args},
        _send_request=AsyncMock(return_value={}),
    )
    assert await RepeaterModule(client).connect({}) == {}


async def test_repeater_saved_ap_list_extracts_entries() -> None:
    module = _module(RepeaterModule, {"res": [{"ssid": "a"}, {"ssid": "b"}]})
    assert await module.get_saved_ap_list() == [{"ssid": "a"}, {"ssid": "b"}]


async def test_repeater_saved_ap_list_defaults_to_empty() -> None:
    module = _module(RepeaterModule, {})
    assert await module.get_saved_ap_list() == []
