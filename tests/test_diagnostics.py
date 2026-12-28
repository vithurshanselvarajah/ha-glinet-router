from __future__ import annotations

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.glinet_router.api.models import RouterStatus
from custom_components.glinet_router.const import DOMAIN
from custom_components.glinet_router.diagnostics import async_get_config_entry_diagnostics


async def test_diagnostics_redacts_sensitive_values(hass: HomeAssistant) -> None:
    from types import SimpleNamespace

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data={"host": "http://192.168.8.1", "password": "secret"},
    )
    entry.add_to_hass(hass)
    entry.runtime_data = SimpleNamespace(
        hub_name="Study",
        device_mac="00:11:22:33:44:55",
        router_model="MR200",
        firmware_version="4.8.0",
        router_status=RouterStatus(),
        wifi_interfaces={},
        repeater_connected=False,
        repeater_status=None,
        cellular_status={"modems": [{"bus": "2-1", "cell_info": {"id": "ABC", "band": 3}}]},
        default_modem_bus="2-1",
        active_vpn_connections=[],
        tailscale_connected=False,
        zerotier_status=None,
        adguard_status=None,
        led_enabled=True,
        fan_speed=1,
        fan_running=False,
        fan_temperature_threshold=80,
        wg_server_connected_users=0,
        ovpn_server_connected_users=0,
        sms_messages={},
        tracked_devices={},
        enabled_features=set(),
    )

    data = await async_get_config_entry_diagnostics(hass, entry)

    assert data["entry"]["data"]["password"] == "**REDACTED**"
    assert data["entry"]["data"]["host"] == "**REDACTED**"
    assert data["hub_state"]["router_model"] == "MR200"
    assert data["hub_state"]["cellular"]["modems"][0]["cell_info"]["band"] == 3
    assert data["hub_state"]["cellular"]["modems"][0]["cell_info"]["id"] == "**REDACTED**"


async def test_diagnostics_handles_missing_status(hass: HomeAssistant) -> None:
    from types import SimpleNamespace

    entry = MockConfigEntry(domain=DOMAIN, unique_id="aa", data={})
    entry.add_to_hass(hass)
    entry.runtime_data = SimpleNamespace(
        hub_name="Study",
        device_mac="00:11:22:33:44:55",
        router_model="MR200",
        firmware_version=None,
        router_status=None,
        wifi_interfaces={},
        repeater_connected=False,
        repeater_status=None,
        cellular_status={"modems": []},
        default_modem_bus=None,
        active_vpn_connections=None,
        tailscale_connected=None,
        zerotier_status=None,
        adguard_status=None,
        led_enabled=None,
        fan_speed=None,
        fan_running=None,
        fan_temperature_threshold=None,
        wg_server_connected_users=0,
        ovpn_server_connected_users=0,
        sms_messages={},
        tracked_devices={},
        enabled_features=set(),
    )

    data = await async_get_config_entry_diagnostics(hass, entry)

    assert data["hub_state"]["uptime"] is None
    assert data["hub_state"]["memory"] is None
    assert data["hub_state"]["flash"] is None
    assert data["hub_state"]["repeater"]["status"] is None


async def test_diagnostics_redacts_option_mac_lists_and_tower_ids(hass: HomeAssistant) -> None:
    from types import SimpleNamespace

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data={"host": "http://192.168.8.1"},
        options={
            "unknown_devices_filter_select": ["aa:bb:cc:dd:ee:ff", "11:22:33:44:55:66"],
            "unknown_devices_filter_manual": "aa:bb:cc:dd:ee:ff\n11:22:33:44:55:66",
        },
    )
    entry.add_to_hass(hass)
    entry.runtime_data = SimpleNamespace(
        hub_name="Study",
        device_mac="00:11:22:33:44:55",
        router_model="MR200",
        firmware_version="4.8.0",
        router_status=None,
        wifi_interfaces={},
        repeater_connected=False,
        repeater_status=None,
        cellular_status={
            "modems": [
                {
                    "bus": "2-1",
                    "cell_info": {"id": "ABC", "pci": 123, "tac": "ABCDE0", "band": 3},
                }
            ]
        },
        default_modem_bus="2-1",
        active_vpn_connections=[],
        tailscale_connected=False,
        zerotier_status=None,
        adguard_status=None,
        led_enabled=None,
        fan_speed=None,
        fan_running=None,
        fan_temperature_threshold=None,
        wg_server_connected_users=0,
        ovpn_server_connected_users=0,
        sms_messages={},
        tracked_devices={},
        enabled_features=set(),
    )

    data = await async_get_config_entry_diagnostics(hass, entry)

    options = data["entry"]["options"]
    assert options["unknown_devices_filter_select"] == "<2 MACs redacted>"
    assert options["unknown_devices_filter_manual"] == "<2 MACs redacted>"
    cell = data["hub_state"]["cellular"]["modems"][0]["cell_info"]
    assert cell["pci"] == "**REDACTED**"
    assert cell["tac"] == "**REDACTED**"
    assert cell["band"] == 3
