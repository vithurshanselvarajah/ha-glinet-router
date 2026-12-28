from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.glinet_router.const import DOMAIN, FEATURE_PARENTAL_CONTROL, FEATURE_REPEATER
from custom_components.glinet_router.entities.select import (
    BAND_5GHZ,
    BAND_AUTO,
    HEADER_AVAILABLE,
    HEADER_KNOWN,
    NONE_SELECTED,
    GLinetClientParentalGroupSelect,
    RepeaterBandSelect,
    WifiNetworkSelect,
    async_setup_entry,
)
from custom_components.glinet_router.models import ClientDeviceInfo, ScannedNetwork


def _network(ssid, signal=50, saved=False, encryption_enabled=True):
    return ScannedNetwork(
        ssid=ssid,
        bssid="aa:bb:cc:dd:ee:ff",
        signal=signal,
        band="5ghz",
        channel=36,
        encryption_type="wpa2",
        saved=saved,
        encryption_enabled=encryption_enabled,
    )


def _hub(**overrides) -> MagicMock:
    hub = MagicMock()
    hub.device_mac = "00:11:22:33:44:55"
    hub.router_device_id = "dev"
    hub.device_info = {"identifiers": {("glinet_router", "aa")}}
    hub.saved_networks = []
    hub.scanned_networks = []
    hub.repeater_status = None
    hub.repeater_band = None
    hub.parental_groups = {}
    hub.last_wifi_scan = None
    hub.connect_to_wifi = AsyncMock()
    hub.set_repeater_band = AsyncMock()
    hub.assign_device_to_parental_group = AsyncMock()
    hub.async_request_refresh = AsyncMock()
    hub.tracked_devices = {}
    hub.hass = MagicMock()
    hub.event_device_added = "e"
    hub.feature_enabled.return_value = True
    for key, value in overrides.items():
        setattr(hub, key, value)
    return hub


async def test_wifi_select_options_group_known_and_available() -> None:
    hub = _hub(
        saved_networks=[{"ssid": "home"}, {"ssid": "home"}, {"bad": 1}],
        scanned_networks=[_network("home", 80), _network("cafe", 30)],
    )
    select = WifiNetworkSelect(hub)

    assert select.options == [NONE_SELECTED, HEADER_KNOWN, "home", HEADER_AVAILABLE, "cafe"]


async def test_wifi_select_options_skip_empty_state() -> None:
    select = WifiNetworkSelect(_hub())
    assert select.options == [NONE_SELECTED]


async def test_wifi_select_current_option_prefers_repeater_status() -> None:
    hub = _hub(repeater_status=SimpleNamespace(ssid="home"))
    assert WifiNetworkSelect(hub).current_option == "home"


async def test_wifi_select_current_option_falls_back_to_selection() -> None:
    select = WifiNetworkSelect(_hub())
    assert select.current_option == NONE_SELECTED
    select._selected_ssid = "cafe"
    assert select.current_option == "cafe"


async def test_wifi_select_attributes_include_selected_details() -> None:
    hub = _hub(
        repeater_status=SimpleNamespace(ssid="cafe"),
        scanned_networks=[_network("cafe", 42)],
        saved_networks=[{"ssid": "home"}],
    )
    attrs = WifiNetworkSelect(hub).extra_state_attributes

    assert attrs["known_count"] == 1
    assert attrs["scanned_count"] == 1
    assert attrs["selected_signal"] == 42
    assert attrs["selected_band"] == "5ghz"
    assert attrs["selected_channel"] == 36
    assert attrs["selected_encryption"] == "wpa2"


async def test_wifi_select_attributes_skip_header_selection() -> None:
    attrs = WifiNetworkSelect(_hub()).extra_state_attributes
    assert "selected_signal" not in attrs


async def test_wifi_select_header_clears_selection() -> None:
    select = WifiNetworkSelect(_hub())
    select._selected_ssid = "cafe"

    await select.async_select_option(NONE_SELECTED)

    assert select._selected_ssid is None
    select.hub.connect_to_wifi.assert_not_called()


async def test_wifi_select_connects_to_saved_network() -> None:
    hub = _hub(saved_networks=[{"ssid": "home"}])
    select = WifiNetworkSelect(hub)

    await select.async_select_option("home")

    hub.connect_to_wifi.assert_awaited_once_with(ssid="home", remember=True)


async def test_wifi_select_connects_to_open_network() -> None:
    hub = _hub(scanned_networks=[_network("cafe", encryption_enabled=False)])
    select = WifiNetworkSelect(hub)

    await select.async_select_option("cafe")

    hub.connect_to_wifi.assert_awaited_once_with(ssid="cafe", remember=False)


async def test_wifi_select_does_not_connect_when_password_needed() -> None:
    hub = _hub(scanned_networks=[_network("cafe", encryption_enabled=True)])
    select = WifiNetworkSelect(hub)

    await select.async_select_option("cafe")

    hub.connect_to_wifi.assert_not_called()
    assert select._selected_ssid == "cafe"


async def test_repeater_band_select_maps_current_band() -> None:
    hub = _hub(repeater_band="5g")
    assert RepeaterBandSelect(hub).current_option == BAND_5GHZ


async def test_repeater_band_select_defaults_to_auto() -> None:
    assert RepeaterBandSelect(_hub()).current_option == BAND_AUTO


async def test_repeater_band_select_writes_band() -> None:
    hub = _hub()
    select = RepeaterBandSelect(hub)
    select.async_write_ha_state = MagicMock()

    await select.async_select_option(BAND_5GHZ)

    hub.set_repeater_band.assert_awaited_once_with("5g")
    # The hub refreshes the config as part of the setter, so the entity must not
    # publish a state that can disagree with the coordinator.
    select.async_write_ha_state.assert_not_called()


async def test_parental_group_select_lists_groups() -> None:
    hub = _hub(parental_groups={"g1": SimpleNamespace(name="Kids")})
    device = ClientDeviceInfo("aa:bb:cc:dd:ee:ff", "Phone")
    select = GLinetClientParentalGroupSelect(hub, device)

    assert select.options == ["None", "Kids"]


async def test_parental_group_select_current_option() -> None:
    hub = _hub()
    hub.parental_group_for_device.return_value = None
    device = ClientDeviceInfo("aa:bb:cc:dd:ee:ff", "Phone")
    select = GLinetClientParentalGroupSelect(hub, device)

    assert select.current_option == "None"

    hub.parental_group_for_device.return_value = SimpleNamespace(name="Kids")
    assert select.current_option == "Kids"


async def test_parental_group_select_assigns_group() -> None:
    hub = _hub()
    device = ClientDeviceInfo("aa:bb:cc:dd:ee:ff", "Phone")
    select = GLinetClientParentalGroupSelect(hub, device)

    await select.async_select_option("Kids")

    hub.assign_device_to_parental_group.assert_awaited_once_with("aa:bb:cc:dd:ee:ff", "Kids")
    hub.async_request_refresh.assert_awaited_once()


async def test_parental_group_select_clears_group() -> None:
    hub = _hub()
    device = ClientDeviceInfo("aa:bb:cc:dd:ee:ff", "Phone")
    select = GLinetClientParentalGroupSelect(hub, device)

    await select.async_select_option("None")

    hub.assign_device_to_parental_group.assert_awaited_once_with("aa:bb:cc:dd:ee:ff", None)


async def test_select_platform_setup_registers_repeater_selects(hass: HomeAssistant) -> None:
    hub = _hub()
    hub.feature_enabled.side_effect = lambda feature: feature == FEATURE_REPEATER
    entry = MockConfigEntry(domain=DOMAIN, unique_id="aa", data={})
    entry.add_to_hass(hass)
    entry.runtime_data = hub
    add = MagicMock()

    await async_setup_entry(hass, entry, add)

    names = {type(entity).__name__ for entity in add.call_args_list[0].args[0]}
    assert names == {"WifiNetworkSelect", "RepeaterBandSelect"}


async def test_select_platform_registers_parental_selects_for_tracked_devices(
    hass: HomeAssistant,
) -> None:
    hub = _hub()
    hub.feature_enabled.side_effect = lambda feature: feature == FEATURE_PARENTAL_CONTROL
    hub.tracked_devices = {"aa:bb:cc:dd:ee:ff": ClientDeviceInfo("aa:bb:cc:dd:ee:ff", "Phone")}
    entry = MockConfigEntry(domain=DOMAIN, unique_id="aa", data={})
    entry.add_to_hass(hass)
    entry.runtime_data = hub
    add = MagicMock()

    await async_setup_entry(hass, entry, add)

    created = [type(entity).__name__ for call in add.call_args_list for entity in call.args[0]]
    assert "GLinetClientParentalGroupSelect" in created


async def test_wifi_select_unique_id() -> None:
    select = WifiNetworkSelect(_hub())
    assert select.unique_id == "uid/00:11:22:33:44:55/wifi_network"


async def test_repeater_band_select_unique_id() -> None:
    select = RepeaterBandSelect(_hub())
    assert select.unique_id == "uid/00:11:22:33:44:55/repeater_band"


async def test_parental_group_select_unique_id() -> None:
    device = ClientDeviceInfo("aa:bb:cc:dd:ee:ff", "Phone")
    select = GLinetClientParentalGroupSelect(_hub(), device)
    assert select.unique_id == "uid/client/aa:bb:cc:dd:ee:ff/parental_control_group"


def _dual_sim_hub(**overrides) -> MagicMock:
    """Hub stub exposing the real slot-config properties."""
    from custom_components.glinet_router.coordinator import GLinetHub

    hub = _hub(**overrides)
    hub._slot_configs = {
        "0001:01:00.0": {
            "current_sim": "1",
            "sim1": {"iccid": "a"},
            "sim2": {"iccid": "b"},
        }
    }
    hub.installed_sim_slots = GLinetHub.installed_sim_slots.fget(hub)
    hub.current_sim_slot = GLinetHub.current_sim_slot.fget(hub)
    hub.async_select_sim_slot = AsyncMock()
    return hub


def test_sim_select_exposes_only_installed_slots() -> None:
    from custom_components.glinet_router.entities.select import GLinetSimSlotSelect

    hub = _dual_sim_hub()
    hub._slot_configs["0001:01:00.0"]["current_sim"] = "2"
    hub.current_sim_slot = 2
    entity = GLinetSimSlotSelect(hub)

    assert entity.options == ["SIM 1", "SIM 2"]
    assert entity.current_option == "SIM 2"
    assert entity.unique_id == "uid/00:11:22:33:44:55/sim_slot"


def test_sim_select_hidden_when_only_one_slot_is_present() -> None:
    from custom_components.glinet_router.coordinator import GLinetHub

    hub = MagicMock()
    hub._slot_configs = {"bus": {"current_sim": "1", "sim1": {"iccid": "a"}}}

    assert GLinetHub.installed_sim_slots.fget(hub) == [1]
    assert GLinetHub.supports_sim_switch.fget(hub) is False


def test_sim_switch_is_offered_only_for_dual_sim() -> None:
    from custom_components.glinet_router.coordinator import GLinetHub

    def hub_with(configs):
        h = MagicMock()
        h._slot_configs = configs
        # supports_sim_switch consults installed_sim_slots, so bind the real one.
        h.installed_sim_slots = GLinetHub.installed_sim_slots.fget(h)
        return h

    assert GLinetHub.supports_sim_switch.fget(hub_with({"bus": {"sim1": {}, "sim2": {}}})) is True
    assert GLinetHub.supports_sim_switch.fget(hub_with({"bus": {"sim1": {}}})) is False
    assert GLinetHub.supports_sim_switch.fget(hub_with({})) is False


async def test_selecting_a_sim_slot_calls_the_hub() -> None:
    from custom_components.glinet_router.entities.select import GLinetSimSlotSelect

    hub = _dual_sim_hub()
    entity = GLinetSimSlotSelect(hub)
    entity.async_write_ha_state = lambda: None
    await entity.async_select_option("SIM 2")
    hub.async_select_sim_slot.assert_awaited_once_with(2)
