from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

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
from custom_components.glinet_router.entities import device_tracker as device_tracker_platform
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


def _sensor_hub(**overrides):
    hub = _hub(features=[])
    hub.router_status = None
    hub.traffic_sim_data = {}
    hub.last_wan_scan = None
    for key, value in overrides.items():
        setattr(hub, key, value)
    return hub


async def test_sensor_platform_registers_wan_status_per_interface() -> None:
    hub = _sensor_hub()
    hub.kmwan_status = {"interfaces": [{"interface": "wan"}, {"interface": "wwan"}]}
    hub.wan_status_monitors = None
    add = MagicMock()

    await sensor_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    names = [type(e).__name__ for c in add.call_args_list for e in c.args[0]]
    assert names.count("WanStatusSensor") == 2


async def test_sensor_platform_uses_monitor_selection() -> None:
    hub = _sensor_hub()
    hub.wan_status_monitors = {"wan:ipv4", "wan:ipv6", "wwan:ipv4"}
    add = MagicMock()

    await sensor_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    names = [type(e).__name__ for c in add.call_args_list for e in c.args[0]]
    assert names.count("WanStatusSensor") == 2


async def test_sensor_platform_skips_malformed_monitors() -> None:
    hub = _sensor_hub()
    hub.wan_status_monitors = {"bad", "wan:ipv4"}
    add = MagicMock()

    await sensor_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    names = [type(e).__name__ for c in add.call_args_list for e in c.args[0]]
    assert names.count("WanStatusSensor") == 1


async def test_sensor_platform_adds_cellular_traffic_sensors() -> None:
    from custom_components.glinet_router.const import FEATURE_CELLULAR

    hub = _sensor_hub()
    hub.feature_enabled.side_effect = lambda f: f == FEATURE_CELLULAR
    hub.traffic_sim_data = {
        1: {"slot": 1, "present": True, "sim_type": 0, "limit_enabled": True},
        "2": {"slot": 2, "present": False},
        3: "not-a-dict",
    }
    add = MagicMock()

    await sensor_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    names = [type(e).__name__ for c in add.call_args_list for e in c.args[0]]
    assert "CellularTrafficSensor" in names


async def test_sensor_platform_registers_client_sensors() -> None:
    from custom_components.glinet_router.models import ClientDeviceInfo

    hub = _sensor_hub()
    hub.tracked_devices = {"aa:bb:cc:dd:ee:ff": ClientDeviceInfo("aa:bb:cc:dd:ee:ff", "Phone")}
    add = MagicMock()

    await sensor_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    names = [type(e).__name__ for c in add.call_args_list for e in c.args[0]]
    assert "ClientSensor" in names


async def test_sensor_platform_adds_repeater_channel_when_enabled() -> None:
    from custom_components.glinet_router.const import FEATURE_REPEATER

    hub = _sensor_hub()
    hub.feature_enabled.side_effect = lambda f: f == FEATURE_REPEATER
    add = MagicMock()

    await sensor_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    names = [type(e).__name__ for c in add.call_args_list for e in c.args[0]]
    assert "RepeaterChannelSensor" in names


async def test_client_sensor_callback_skips_already_tracked() -> None:
    from custom_components.glinet_router.models import ClientDeviceInfo

    hub = _sensor_hub()
    hub.tracked_devices = {"aa:bb:cc:dd:ee:ff": ClientDeviceInfo("aa:bb:cc:dd:ee:ff", "Phone")}
    add = MagicMock()
    entry = _entry(hub)
    captured: dict[str, object] = {}

    import custom_components.glinet_router.entities.sensor as sensor_module

    with patch.object(
        sensor_module,
        "async_dispatcher_connect",
        side_effect=lambda _hass, event, handler: captured.setdefault(event, handler),
    ):
        await sensor_platform.async_setup_entry(MagicMock(), entry, add)

    handler = captured[hub.event_device_added]
    before = sum(len(c.args[0]) for c in add.call_args_list)
    handler()
    after = sum(len(c.args[0]) for c in add.call_args_list)
    assert after == before


async def test_rat_sensor_callback_skips_disabled_feature() -> None:
    from custom_components.glinet_router.entities.sensor import (
        _make_register_cellular_rat_sensors_callback,
    )

    hub = _sensor_hub()
    hub.feature_enabled.return_value = False
    add = MagicMock()
    registered: set[str] = set()

    callback = _make_register_cellular_rat_sensors_callback(hub, add, registered)
    callback()

    add.assert_not_called()


async def test_limit_sensor_callback_skips_disabled_feature() -> None:
    from custom_components.glinet_router.entities.sensor import (
        _make_register_cellular_limit_sensors_callback,
    )

    hub = _sensor_hub()
    hub.feature_enabled.return_value = False
    add = MagicMock()

    callback = _make_register_cellular_limit_sensors_callback(hub, add)
    callback()

    add.assert_not_called()


def _tracking_off_hub():
    from custom_components.glinet_router.models import ClientDeviceInfo

    hub = _hub(features=[FEATURE_PARENTAL_CONTROL])
    hub.track_devices = False
    hub.tracked_devices = {"aa:bb:cc:dd:ee:ff": ClientDeviceInfo("aa:bb:cc:dd:ee:ff", "Phone")}
    return hub


def _registered_ids(add):
    return {
        entity.unique_id
        for call in add.call_args_list
        for entity in call.args
        if hasattr(entity, "unique_id")
    }


async def test_device_tracker_platform_creates_nothing_when_tracking_is_off() -> None:
    hub = _tracking_off_hub()
    add = MagicMock()

    await device_tracker_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    assert _registered_ids(add) == set()


async def test_client_sensors_are_not_created_when_tracking_is_off() -> None:
    hub = _tracking_off_hub()
    add = MagicMock()

    await sensor_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    assert not any("uid/client/" in unique_id for unique_id in _registered_ids(add))


async def test_client_parental_entities_are_not_created_when_tracking_is_off() -> None:
    hub = _tracking_off_hub()

    select_add = MagicMock()
    await select_platform.async_setup_entry(MagicMock(), _entry(hub), select_add)
    switch_add = MagicMock()
    await switch_platform.async_setup_entry(MagicMock(), _entry(hub), switch_add)

    assert not any("uid/client/" in uid for uid in _registered_ids(select_add))
    assert not any("uid/client/" in uid for uid in _registered_ids(switch_add))


async def test_client_aggregate_sensors_are_not_created_when_tracking_is_off() -> None:
    hub = _hub(features=[])
    hub.track_devices = False
    add = MagicMock()

    await sensor_platform.async_setup_entry(MagicMock(), _entry(hub), add)

    registered = _registered_ids(add)
    assert not any(key in registered for key in ("/connected_clients", "/wan_download_rate"))
