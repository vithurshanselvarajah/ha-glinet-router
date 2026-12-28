from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.glinet_router.coordinator import GLinetHub


def _hub() -> GLinetHub:
    hub = GLinetHub.__new__(GLinetHub)
    hub._host = "router"
    hub._invoke_api = AsyncMock()
    hub._invoke_optional_api = AsyncMock()
    hub.fetch_upgrade_info = AsyncMock()
    hub.fetch_zerotier_status = AsyncMock()
    hub.fetch_led_status = AsyncMock()
    hub.fetch_wifi_interfaces = AsyncMock()
    hub.fetch_adguard_status = AsyncMock()
    hub.fetch_access_control_config = AsyncMock()
    hub.fetch_parental_control_status = AsyncMock()
    hub.fetch_mwan3_config = AsyncMock()
    hub.fetch_mwan3_status = AsyncMock()
    hub.fetch_kmwan_status = AsyncMock()
    hub.fetch_repeater_config = AsyncMock()
    hub.fetch_repeater_status = AsyncMock()
    hub.fetch_wireguard_clients = AsyncMock()
    hub.fetch_ovpn_clients = AsyncMock()
    hub.fetch_ovpn_server_status = AsyncMock()
    hub.fetch_wg_server_status = AsyncMock()
    hub.fetch_tailscale_state = AsyncMock()
    hub.fetch_all_data = AsyncMock()
    hub._upgrade_info = {}
    hub._upgrade_config = {}
    hub._upgrade_status = {}
    hub._zerotier_status = None
    hub._led_enabled = True
    hub._api = SimpleNamespace(
        upgrade=SimpleNamespace(
            check_firmware_online=AsyncMock(),
            get_config=AsyncMock(),
            get_online_upgrade_status=AsyncMock(),
            upgrade_online=AsyncMock(),
        ),
        zerotier=SimpleNamespace(
            get_config=AsyncMock(), get_status=AsyncMock(), set_config=AsyncMock()
        ),
        led=SimpleNamespace(set_config=AsyncMock()),
        wifi=SimpleNamespace(set_interface_enabled=AsyncMock()),
        adguard=SimpleNamespace(set_config=AsyncMock()),
        black_white_list=SimpleNamespace(set_config=AsyncMock(), set_single_mac=AsyncMock()),
        parental_control=SimpleNamespace(set_group=AsyncMock()),
        kmwan=SimpleNamespace(
            set_config=AsyncMock(), set_interface=AsyncMock(), set_sensitivity=AsyncMock()
        ),
        mwan3=SimpleNamespace(set_config=AsyncMock(), set_interface=AsyncMock()),
        wg_client=SimpleNamespace(
            start_wireguard_client=AsyncMock(), stop_wireguard_client=AsyncMock()
        ),
        ovpn_client=SimpleNamespace(start=AsyncMock(), stop=AsyncMock()),
        ovpn_server=SimpleNamespace(start=AsyncMock(), stop=AsyncMock()),
        tailscale=SimpleNamespace(
            set_config=AsyncMock(), connect=AsyncMock(), disconnect=AsyncMock()
        ),
        fan=SimpleNamespace(set_config=AsyncMock()),
        repeater=SimpleNamespace(set_config=AsyncMock()),
    )
    hub._adguard_status = None
    hub._access_control_mode = "black"
    hub._black_mac = []
    hub._white_mac = []
    hub._parental_status = SimpleNamespace(groups={})
    hub._repeater_config = {}
    hub._repeater_status = None
    hub._tailscale_config = {}
    hub._tailscale_connection = None
    return hub


async def test_fetch_upgrade_info_without_api_clears_state() -> None:
    hub = _hub()
    hub.fetch_upgrade_info = GLinetHub.fetch_upgrade_info.__get__(hub)
    hub._api = None

    await hub.fetch_upgrade_info()

    assert hub._upgrade_info == {}


async def test_fetch_upgrade_info_reads_all_three() -> None:
    hub = _hub()
    hub.fetch_upgrade_info = GLinetHub.fetch_upgrade_info.__get__(hub)
    hub._invoke_optional_api = AsyncMock(side_effect=[{"a": 1}, {"b": 2}, {"c": 3}])

    await hub.fetch_upgrade_info()

    assert hub._upgrade_info == {"a": 1}
    assert hub._upgrade_config == {"b": 2}
    assert hub._upgrade_status == {"c": 3}


async def test_upgrade_firmware_requires_url_and_id() -> None:
    hub = _hub()
    hub._upgrade_info = {}

    with pytest.raises(ValueError):
        await hub.upgrade_firmware(True, True)


async def test_upgrade_firmware_sends_payload() -> None:
    hub = _hub()
    hub._upgrade_info = {"url": "http://fw", "id": "abc"}

    await hub.upgrade_firmware(True, False)

    hub._invoke_api.assert_awaited_once()
    hub.fetch_upgrade_info.assert_awaited_once()


async def test_fetch_zerotier_status_clears_without_data() -> None:
    hub = _hub()
    hub.fetch_zerotier_status = GLinetHub.fetch_zerotier_status.__get__(hub)
    hub._invoke_optional_api = AsyncMock(return_value=None)
    hub._zerotier_status = SimpleNamespace()

    await hub.fetch_zerotier_status()

    assert hub._zerotier_status is None


async def test_fetch_zerotier_status_builds_model() -> None:
    hub = _hub()
    hub.fetch_zerotier_status = GLinetHub.fetch_zerotier_status.__get__(hub)
    hub._invoke_optional_api = AsyncMock(return_value={"id": "abc", "enable": True})

    await hub.fetch_zerotier_status()

    assert hub._zerotier_status is not None


async def test_start_and_stop_zerotier_require_network_id() -> None:
    hub = _hub()
    hub._zerotier_status = None

    await hub.start_zerotier()
    await hub.stop_zerotier()

    hub._invoke_api.assert_not_awaited()


async def test_start_zerotier_writes_config() -> None:
    hub = _hub()
    hub._zerotier_status = SimpleNamespace(network_id="abc")

    await hub.start_zerotier()

    hub._invoke_api.assert_awaited_once()
    hub.fetch_zerotier_status.assert_awaited_once()


async def test_stop_zerotier_writes_config() -> None:
    hub = _hub()
    hub._zerotier_status = SimpleNamespace(network_id="abc")

    await hub.stop_zerotier()

    hub._invoke_api.assert_awaited_once()
    hub.fetch_zerotier_status.assert_awaited_once()


async def test_set_led_enabled_delegates_and_refreshes() -> None:
    hub = _hub()

    await hub.set_led_enabled(False)

    hub._invoke_api.assert_awaited_once()
    hub.fetch_led_status.assert_awaited_once()


async def test_set_wifi_interface_enabled_refreshes() -> None:
    hub = _hub()

    await hub.set_wifi_interface_enabled("wifi0", True)

    hub.fetch_wifi_interfaces.assert_awaited_once()


async def test_adguard_setters_refresh() -> None:
    hub = _hub()
    hub._adguard_status = SimpleNamespace(enabled=True, dns_enabled=False)

    await hub.set_adguard_enabled(True)
    await hub.set_adguard_dns_enabled(True)

    assert hub.fetch_adguard_status.await_count == 2


async def test_access_control_mode_uses_matching_list() -> None:
    hub = _hub()
    hub._black_mac = ["aa"]
    hub._white_mac = ["bb"]

    await hub.set_access_control_mode("white")

    hub.fetch_access_control_config.assert_awaited_once()


async def test_set_group_schedules_enabled_without_group() -> None:
    hub = _hub()

    await hub.set_group_schedules_enabled("missing", True)

    hub.fetch_parental_control_status.assert_awaited_once()


async def test_set_group_schedules_enabled_with_group() -> None:
    group = SimpleNamespace(with_updates=lambda **kw: {"id": "g1", **kw})
    hub = _hub()
    hub._parental_status = SimpleNamespace(groups={"g1": group})

    await hub.set_group_schedules_enabled("g1", True)

    hub.fetch_parental_control_status.assert_awaited_once()


async def test_kmwan_and_mwan3_setters() -> None:
    hub = _hub()

    await hub.set_kmwan_config({"a": 1})
    await hub.set_kmwan_interface({"b": 2})
    await hub.set_kmwan_sensitivity({"c": 3})
    await hub.set_mwan3_config({"d": 4})
    await hub.set_mwan3_interface({"e": 5})

    # Every policy setter refreshes the aggregate kmwan status feed.
    assert hub.fetch_kmwan_status.await_count == 5


async def test_vpn_client_start_stop_refreshes() -> None:
    hub = _hub()

    await hub.start_vpn_client(1, 2)
    await hub.stop_vpn_client(1, 2)

    assert hub.fetch_wireguard_clients.await_count == 2


async def test_ovpn_client_start_stop_refreshes() -> None:
    hub = _hub()
    hub._ovpn_clients = {}
    hub._ovpn_connections = None

    await hub.start_ovpn_client(1, 2)
    await hub.stop_ovpn_client(1, 2, 3)

    assert hub.fetch_ovpn_clients.await_count == 2


async def test_tailscale_connect_disconnect() -> None:
    hub = _hub()

    await hub.connect_tailscale()
    await hub.disconnect_tailscale()

    assert hub.fetch_tailscale_state.await_count == 2


async def test_set_vpn_tunnel_requires_dashboard() -> None:
    from homeassistant.exceptions import HomeAssistantError

    hub = _hub()
    hub._api = None

    with pytest.raises(HomeAssistantError):
        await hub.set_vpn_tunnel(1, True)


async def test_dashboard_vpn_client_resolution() -> None:
    hub = _hub()
    assert hub._dashboard_vpn_client() is None

    hub._api = SimpleNamespace()
    assert hub._dashboard_vpn_client() is None

    client = SimpleNamespace(set_tunnel=AsyncMock())
    hub._api = SimpleNamespace(
        wg_client=SimpleNamespace(vpn_client=client),
        _is_firmware_at_least=AsyncMock(return_value=True),
    )
    hub.fetch_vpn_tunnels = AsyncMock()
    hub.feature_enabled = lambda _feature: False

    await hub.set_vpn_tunnel(4, True)

    hub._invoke_api.assert_awaited_once()
    hub.fetch_vpn_tunnels.assert_awaited_once()


async def test_set_vpn_tunnel_writes_state() -> None:
    hub = _hub()
    client = SimpleNamespace(set_tunnel=AsyncMock())
    hub._api = SimpleNamespace(
        wg_client=SimpleNamespace(vpn_client=client),
        _is_firmware_at_least=AsyncMock(return_value=True),
    )
    hub.fetch_vpn_tunnels = AsyncMock()
    hub.feature_enabled = lambda _feature: False

    await hub.set_vpn_tunnel(4, True)

    hub._invoke_api.assert_awaited_once()
    hub.fetch_vpn_tunnels.assert_awaited_once()


async def test_ovpn_server_start_stop_refreshes() -> None:
    hub = _hub()
    hub._ovpn_server_status = {}

    await hub.start_ovpn_server()
    await hub.stop_ovpn_server()

    assert hub.fetch_ovpn_server_status.await_count == 2


async def test_scan_wifi_networks_stores_results() -> None:
    hub = _hub()
    hub._api = SimpleNamespace(repeater=SimpleNamespace(scan=AsyncMock()))
    hub._invoke_api = AsyncMock(
        return_value=[{"ssid": "cafe", "bssid": "aa", "signal": 50, "band": "5ghz"}]
    )
    hub._scanned_networks = []
    hub._factory_mac = "AA:BB"
    hub.hass = MagicMock()

    networks = await hub.scan_wifi_networks(all_band=True, dfs=True)

    assert len(networks) == 1
    assert hub._scanned_networks


async def test_scan_wifi_networks_keeps_cache_on_failure() -> None:
    hub = _hub()
    hub._api = SimpleNamespace(repeater=SimpleNamespace(scan=AsyncMock()))
    hub._invoke_api = AsyncMock(return_value=None)
    hub._scanned_networks = ["cached"]

    assert await hub.scan_wifi_networks() == ["cached"]


async def test_scan_wifi_networks_skips_storing() -> None:
    hub = _hub()
    hub._api = SimpleNamespace(repeater=SimpleNamespace(scan=AsyncMock()))
    hub._invoke_api = AsyncMock(return_value=[])
    hub._scanned_networks = ["cached"]

    await hub.scan_wifi_networks(store_results=False)

    assert hub._scanned_networks == ["cached"]


def test_unknown_device_filter_builds_set() -> None:
    hub = _hub()
    hub._settings = {
        "unknown_devices_filter_select": ["AA:BB"],
        "unknown_devices_filter_manual": " cc:dd \n\n ee:ff ",
    }

    assert hub._get_unknown_devices_filter() == {"aa:bb", "cc:dd", "ee:ff"}


def test_unknown_device_allowed_blacklist_and_whitelist() -> None:
    hub = _hub()
    hub._settings = {
        "add_all_devices": True,
        "unknown_devices_filter_mode": "blacklist",
        "unknown_devices_filter_select": ["aa"],
    }
    assert hub._unknown_device_allowed("bb") is True
    assert hub._unknown_device_allowed("AA") is False

    hub._settings["unknown_devices_filter_mode"] = "whitelist"
    assert hub._unknown_device_allowed("aa") is True
    assert hub._unknown_device_allowed("bb") is False


def test_unknown_device_allowed_when_discovery_disabled() -> None:
    hub = _hub()
    hub._settings = {"add_all_devices": False}
    assert hub._unknown_device_allowed("aa") is False


def test_parental_group_lookups() -> None:
    from custom_components.glinet_router.models import ParentalGroup

    group = ParentalGroup(id="g1", name="Kids", macs=["aa:bb"])
    hub = _hub()
    hub._parental_status = SimpleNamespace(groups={"g1": group})

    assert hub.parental_group_for_device("AA:BB") is group
    assert hub.parental_group_for_device("cc") is None
    assert hub.parental_group_by_name_or_id("g1") is group
    assert hub.parental_group_by_name_or_id("kids") is group
    assert hub.parental_group_by_name_or_id(None) is None
    assert hub.parental_group_by_name_or_id("missing") is None


def test_device_internet_access_enabled() -> None:
    hub = _hub()
    hub._access_control_mode = "black"
    hub._black_mac = ["aa"]
    hub._white_mac = []

    assert hub.device_internet_access_enabled("bb") is True
    assert hub.device_internet_access_enabled("AA") is False

    hub._access_control_mode = "white"
    assert hub.device_internet_access_enabled("aa") is False


async def test_test_fan_calls_api() -> None:
    hub = _hub()
    hub._api = SimpleNamespace(fan=SimpleNamespace(set_test=AsyncMock()))

    await hub.test_fan(duration=5)

    hub._invoke_api.assert_awaited_once()


async def test_fetch_fan_and_led_status() -> None:
    hub = _hub()
    hub._api = SimpleNamespace(
        fan=SimpleNamespace(get_status=AsyncMock(), get_config=AsyncMock()),
        led=SimpleNamespace(get_config=AsyncMock()),
    )
    hub._invoke_optional_api = AsyncMock(
        side_effect=[{"speed": 1}, {"temperature": 80}, {"led_enable": True}]
    )
    hub.fetch_fan_status = GLinetHub.fetch_fan_status.__get__(hub)
    hub.fetch_led_status = GLinetHub.fetch_led_status.__get__(hub)

    await hub.fetch_fan_status()
    await hub.fetch_led_status()

    assert hub.fan_status is not None
    assert hub.led_enabled is True


async def test_fetch_traffic_config_without_bus_clears_state() -> None:
    hub = _hub()
    hub._modems = {}
    hub._default_modem_bus = None
    hub._traffic_sim_data = {"stale": 1}
    hub._traffic_config_save_to_flash = True
    hub.fetch_traffic_config = GLinetHub.fetch_traffic_config.__get__(hub)

    await hub.fetch_traffic_config()

    assert hub._traffic_sim_data == {}
    assert hub._traffic_config_save_to_flash is None


async def test_apply_49_sim_config_skips_duplicate_buses() -> None:
    hub = _hub()
    hub._api = SimpleNamespace(
        modem=SimpleNamespace(get_sim_config=AsyncMock(return_value={"iccid": {"apn": "net"}}))
    )
    hub._invoke_optional_api = AsyncMock(return_value={"iccid": {"apn": "net"}})
    modems = {
        "a": {"bus": "0001"},
        "b": {"bus": "0001"},
    }

    await hub._apply_49_sim_config_to_modems(modems)

    assert hub._invoke_optional_api.await_count == 1


async def test_apply_49_sim_config_handles_no_modems() -> None:
    hub = _hub()
    hub._invoke_optional_api = AsyncMock()

    await hub._apply_49_sim_config_to_modems({})

    hub._invoke_optional_api.assert_not_awaited()


async def test_apply_49_sim_config_skips_empty_response() -> None:
    hub = _hub()
    hub._invoke_optional_api = AsyncMock(return_value=None)

    await hub._apply_49_sim_config_to_modems({"a": {"bus": "0001"}})

    assert hub._invoke_optional_api.await_count == 1


def test_merge_sim_config_matches_by_iccid() -> None:
    hub = _hub()
    modem = {"iccid": "8986", "simcard": {}}

    hub._merge_sim_config(modem, {"8986": {"apn": "net", "username": "u"}})

    assert modem["simcard"]["apn"] == "net"
    assert modem["simcard"]["username"] == "u"


def test_merge_sim_config_falls_back_to_first_entry() -> None:
    hub = _hub()
    modem = {"iccid": "other", "simcard": {}}

    hub._merge_sim_config(modem, {"x": {"apn": "net"}})

    assert modem["simcard"]["apn"] == "net"


def test_merge_sim_config_ignores_unusable_responses() -> None:
    hub = _hub()
    modem = {"iccid": "8986", "simcard": {}}

    hub._merge_sim_config(modem, "bad")
    hub._merge_sim_config(modem, {"x": "bad"})
    hub._merge_sim_config(modem, {"x": {"apn": ""}})

    assert "apn" not in modem["simcard"]


def test_merge_sim_config_creates_simcard_block() -> None:
    hub = _hub()
    modem: dict = {}

    hub._merge_sim_config(modem, {"x": {"apn": "net"}})

    assert modem["simcard"]["apn"] == "net"


async def test_fetch_wg_server_status_clears_on_failure() -> None:
    hub = _hub()
    hub._api = SimpleNamespace(wg_server=SimpleNamespace(get_status=AsyncMock()))
    hub._invoke_api = AsyncMock(return_value=None)
    hub._wg_server_status = {"stale": 1}
    hub.fetch_wg_server_status = GLinetHub.fetch_wg_server_status.__get__(hub)

    await hub.fetch_wg_server_status()

    assert hub._wg_server_status == {}


async def test_fetch_wg_server_status_stores_peers() -> None:
    hub = _hub()
    hub._api = SimpleNamespace(wg_server=SimpleNamespace(get_status=AsyncMock()))
    hub._invoke_api = AsyncMock(return_value={"peers": [{"n": 1}]})
    hub.fetch_wg_server_status = GLinetHub.fetch_wg_server_status.__get__(hub)

    await hub.fetch_wg_server_status()

    assert hub._wg_server_peers == [{"n": 1}]


async def test_fetch_ovpn_server_status_clears_on_failure() -> None:
    hub = _hub()
    hub._api = SimpleNamespace(ovpn_server=SimpleNamespace(get_status=AsyncMock()))
    hub._invoke_api = AsyncMock(return_value=None)
    hub._ovpn_server_status = {"stale": 1}
    hub.fetch_ovpn_server_status = GLinetHub.fetch_ovpn_server_status.__get__(hub)

    await hub.fetch_ovpn_server_status()

    assert hub._ovpn_server_status == {}


async def test_set_vpn_tunnel_refreshes_client_lists() -> None:
    hub = _hub()
    client = SimpleNamespace(set_tunnel=AsyncMock())
    hub._api = SimpleNamespace(
        wg_client=SimpleNamespace(vpn_client=client),
        _is_firmware_at_least=AsyncMock(return_value=True),
    )
    hub.fetch_vpn_tunnels = AsyncMock()
    hub.feature_enabled = lambda feature: True

    await hub.set_vpn_tunnel(4, True)

    hub.fetch_wireguard_clients.assert_awaited_once()
    hub.fetch_ovpn_clients.assert_awaited_once()
