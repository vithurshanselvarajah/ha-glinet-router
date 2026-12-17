from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.glinet_router.const import (
    FEATURE_ADGUARD,
    FEATURE_FIREWALL,
    FEATURE_OVPN_CLIENT,
    FEATURE_OVPN_SERVER,
    FEATURE_PARENTAL_CONTROL,
    FEATURE_REPEATER,
    FEATURE_WG_CLIENT,
    FEATURE_WG_SERVER,
)
from custom_components.glinet_router.entities import binary_sensor as binary_platform
from custom_components.glinet_router.entities import button as button_platform
from custom_components.glinet_router.entities import select as select_platform
from custom_components.glinet_router.entities import sensor as sensor_platform
from custom_components.glinet_router.entities import switch as switch_platform


def _hub(*, features):
    enabled = set(features)
    hub = MagicMock()
    hub.feature_enabled.side_effect = lambda feature: feature in enabled
    hub.device_mac = "00:11:22:33:44:55"
    hub.device_info = {"identifiers": {("glinet_router", "aa")}}
    hub.wan_status_monitors = None
    hub.kmwan_status = {"interfaces": []}
    hub.is_firmware_4_9_or_above = False
    hub.cellular_status = {"modems": []}
    hub.wifi_interfaces = {}
    hub.vpn_tunnels = {}
    hub.vpn_clients = {}
    hub.ovpn_clients = {}
    hub.parental_groups = {}
    hub.tracked_devices = {}
    hub.traffic_sim_data = {}
    hub.has_tailscale = False
    hub.has_zerotier = False
    hub.router_status = None
    hub.repeater_status = None
    hub.router_api = SimpleNamespace()
    hub.hass = MagicMock()
    hub.hass.async_create_task = MagicMock()
    hub.event_device_added = "e1"
    hub.event_vpn_tunnels_updated = "e2"
    hub.event_cellular_traffic_config_updated = "e3"
    hub.event_cellular_status_updated = "e4"
    return hub


def _entry(hub):
    return SimpleNamespace(runtime_data=hub, async_on_unload=lambda fn: None, entry_id="e")


async def test_sensor_platform_registers_entities() -> None:
    hub = _hub(features=[])
    add = MagicMock()
    await sensor_platform.async_setup_entry(MagicMock(), _entry(hub), add)
    assert add.called


async def test_binary_sensor_platform_registers_entities() -> None:
    hub = _hub(features=[FEATURE_REPEATER])
    add = MagicMock()
    await binary_platform.async_setup_entry(MagicMock(), _entry(hub), add)
    assert add.called


async def test_button_platform_registers_entities() -> None:
    hub = _hub(features=[])
    add = MagicMock()
    await button_platform.async_setup_entry(MagicMock(), _entry(hub), add)
    assert add.called


async def test_select_platform_registers_entities() -> None:
    hub = _hub(features=[FEATURE_REPEATER])
    add = MagicMock()
    await select_platform.async_setup_entry(MagicMock(), _entry(hub), add)
    assert add.called


async def test_switch_platform_registers_legacy_clients() -> None:
    hub = _hub(features=[FEATURE_WG_CLIENT, FEATURE_OVPN_CLIENT])
    hub.vpn_clients = {1: MagicMock()}
    hub.ovpn_clients = {1: MagicMock()}
    add = MagicMock()

    await switch_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    assert add.called


async def test_switch_platform_registers_feature_switches() -> None:
    hub = _hub(
        features=[
            FEATURE_WG_SERVER,
            FEATURE_OVPN_SERVER,
            FEATURE_REPEATER,
            FEATURE_ADGUARD,
            FEATURE_FIREWALL,
            FEATURE_PARENTAL_CONTROL,
        ]
    )
    hub.has_tailscale = True
    hub.has_zerotier = True
    add = MagicMock()

    await switch_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    created = add.call_args_list[0].args[0]
    names = {type(entity).__name__ for entity in created}
    assert {
        "WireGuardServerSwitch",
        "OpenVpnServerSwitch",
        "RepeaterAutoSwitchSwitch",
        "AdGuardEnabledSwitch",
        "GLinetDMZSwitch",
        "GLinetParentalControlGlobalSwitch",
        "LedSwitch",
    } <= names


async def test_switch_platform_skips_disabled_optional_features() -> None:
    hub = _hub(features=[])
    hub.has_tailscale = True
    hub.has_zerotier = True
    add = MagicMock()

    await switch_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    names = {type(entity).__name__ for entity in add.call_args_list[0].args[0]}
    assert "TailscaleSwitch" not in names
    assert "ZeroTierSwitch" not in names
    assert "LedSwitch" in names


async def test_switch_platform_uses_dashboard_tunnels_when_present() -> None:
    from custom_components.glinet_router.models import VpnTunnel, VpnTunnelType

    hub = _hub(features=[FEATURE_WG_CLIENT])
    tunnel = VpnTunnel(
        tunnel_id=1,
        name="wg1",
        tunnel_type=VpnTunnelType.WIREGUARD,
        enabled=True,
        connected=True,
    )
    hub.vpn_tunnels = {1: tunnel}
    add = MagicMock()

    await switch_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    names = {type(entity).__name__ for entity in add.call_args_list[0].args[0]}
    assert "VpnTunnelSwitch" in names


@pytest.mark.parametrize(
    "module_name",
    ["sensor", "switch", "binary_sensor", "button", "select", "device_tracker"],
)
def test_platform_shim_exposes_setup_entry(module_name) -> None:
    module = __import__(
        f"custom_components.glinet_router.{module_name}", fromlist=["async_setup_entry"]
    )
    entity_module = __import__(
        f"custom_components.glinet_router.entities.{module_name}",
        fromlist=["async_setup_entry"],
    )
    assert module.async_setup_entry is entity_module.async_setup_entry
    assert module.PARALLEL_UPDATES >= 0


async def test_switch_platform_registers_parental_device_switches() -> None:
    from custom_components.glinet_router.models import ClientDeviceInfo

    hub = _hub(features=[FEATURE_PARENTAL_CONTROL])
    hub.tracked_devices = {"aa:bb:cc:dd:ee:ff": ClientDeviceInfo("aa:bb:cc:dd:ee:ff", "Phone")}
    add = MagicMock()

    await switch_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    created = [type(entity).__name__ for call in add.call_args_list for entity in call.args[0]]
    assert "GLinetClientInternetAccessSwitch" in created


async def test_switch_platform_reconciles_new_and_stale_tunnels() -> None:
    from unittest.mock import patch

    from custom_components.glinet_router.models import VpnTunnel, VpnTunnelType

    def tunnel(tunnel_id, name):
        return VpnTunnel(
            tunnel_id=tunnel_id,
            name=name,
            tunnel_type=VpnTunnelType.WIREGUARD,
            enabled=True,
            connected=False,
        )

    hub = _hub(features=[FEATURE_WG_CLIENT])
    hub.vpn_tunnels = {1: tunnel(1, "one")}
    dispatchers: dict[str, object] = {}
    hub.hass = MagicMock()
    hub.hass.async_create_task = MagicMock()

    add = MagicMock()
    entry = _entry(hub)

    with patch(
        "custom_components.glinet_router.entities.switch.async_dispatcher_connect",
        side_effect=lambda _hass, event, handler: dispatchers.setdefault(event, handler),
    ):
        await switch_platform.async_setup_entry(MagicMock(), entry, add)

    reconcile = dispatchers[hub.event_vpn_tunnels_updated]
    assert callable(reconcile)

    # A new tunnel appears alongside the existing one.
    hub.vpn_tunnels = {1: tunnel(1, "one"), 2: tunnel(2, "two")}
    reconcile()
    scheduled = hub.hass.async_create_task.call_args.args[0]
    await scheduled

    created = [type(entity).__name__ for call in add.call_args_list for entity in call.args[0]]
    assert created.count("VpnTunnelSwitch") == 2


@pytest.mark.parametrize(
    ("tunnel_type_name", "features", "expected"),
    [
        ("WIREGUARD", [FEATURE_WG_CLIENT], ["wg"]),
        ("WIREGUARD", [FEATURE_OVPN_CLIENT], []),
        ("OPENVPN", [FEATURE_OVPN_CLIENT], ["ovpn"]),
        ("OPENVPN", [FEATURE_WG_CLIENT], []),
        ("UNKNOWN", [FEATURE_WG_CLIENT], ["unknown"]),
        ("UNKNOWN", [], []),
    ],
)
async def test_tunnel_candidates_follow_enabled_features(
    tunnel_type_name, features, expected
) -> None:
    from custom_components.glinet_router.models import VpnTunnel, VpnTunnelType

    hub = _hub(features=features)
    hub.vpn_tunnels = {
        1: VpnTunnel(
            tunnel_id=1,
            name="t",
            tunnel_type=VpnTunnelType[tunnel_type_name],
            enabled=True,
            connected=False,
        )
    }

    candidates = switch_platform._candidate_tunnels_for_features(hub)
    tokens = [
        "wg"
        if t.tunnel_type is VpnTunnelType.WIREGUARD
        else "ovpn"
        if t.tunnel_type is VpnTunnelType.OPENVPN
        else "unknown"
        for t in candidates
    ]
    assert tokens == expected


async def test_switch_platform_registers_wifi_and_led_when_no_features() -> None:
    from custom_components.glinet_router.models import WifiInterface

    hub = _hub(features=[])
    hub.wifi_interfaces = {
        "wifi0": WifiInterface(
            name="wifi0", enabled=True, ssid="home", guest=False, hidden=False, encryption="wpa2"
        )
    }
    add = MagicMock()

    await switch_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    names = [type(e).__name__ for c in add.call_args_list for e in c.args[0]]
    assert names == ["WifiApSwitch", "LedSwitch"]


async def test_switch_platform_removes_stale_tunnels() -> None:
    from unittest.mock import patch

    from custom_components.glinet_router.models import VpnTunnel, VpnTunnelType

    def tunnel(tunnel_id):
        return VpnTunnel(
            tunnel_id=tunnel_id,
            name=f"t{tunnel_id}",
            tunnel_type=VpnTunnelType.WIREGUARD,
            enabled=True,
            connected=False,
        )

    hub = _hub(features=[FEATURE_WG_CLIENT])
    hub.vpn_tunnels = {1: tunnel(1), 2: tunnel(2)}
    hub.hass = MagicMock()
    hub.hass.async_create_task = MagicMock()
    dispatchers: dict[str, object] = {}
    add = MagicMock()

    registry = MagicMock()

    with (
        patch(
            "custom_components.glinet_router.entities.switch.async_dispatcher_connect",
            side_effect=lambda _hass, event, handler: dispatchers.setdefault(event, handler),
        ),
        patch(
            "custom_components.glinet_router.entities.switch.async_get_entity_registry",
            return_value=registry,
        ),
    ):
        await switch_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    reconcile = dispatchers[hub.event_vpn_tunnels_updated]

    # Tunnel 2 disappears; its switch must be removed from the registry.
    hub.vpn_tunnels = {1: tunnel(1)}
    reconcile({1})
    scheduled = hub.hass.async_create_task.call_args.args[0]

    with patch.object(
        switch_platform.VpnTunnelSwitch,
        "async_remove",
        AsyncMock(),
    ) as remove:
        await scheduled

    remove.assert_awaited()
    assert remove.await_args.kwargs == {"force_remove": True}
