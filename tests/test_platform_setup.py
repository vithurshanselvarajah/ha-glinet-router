from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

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
