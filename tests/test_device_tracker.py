from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.glinet_router.const import DOMAIN
from custom_components.glinet_router.entities.device_tracker import GLinetDevice, async_setup_entry
from custom_components.glinet_router.models import ClientDeviceInfo


def _hub(**overrides) -> MagicMock:
    hub = MagicMock()
    hub.device_mac = "00:11:22:33:44:55"
    hub.router_device_id = "dev"
    hub.device_info = {"identifiers": {("glinet_router", "aa")}}
    hub.tracked_devices = {}
    hub.hass = MagicMock()
    hub.event_device_added = "event"
    for key, value in overrides.items():
        setattr(hub, key, value)
    return hub


def _device(**overrides) -> ClientDeviceInfo:
    device = ClientDeviceInfo("aa:bb:cc:dd:ee:ff", "Phone")
    device.apply_update({"online": True, "ip": "10.0.0.5"})
    for key, value in overrides.items():
        setattr(device, f"_{key}", value)
    return device


async def test_tracker_reports_connection_state() -> None:
    device = _device()
    tracker = GLinetDevice(_hub(), device)

    assert tracker.is_connected is True
    assert tracker.unique_id == "aa:bb:cc:dd:ee:ff"


async def test_tracker_attributes_include_interface_and_last_seen() -> None:
    device = _device()
    device._last_activity = utcnow() - timedelta(minutes=1)
    tracker = GLinetDevice(_hub(), device)

    attrs = tracker.extra_state_attributes

    assert "interface_type" in attrs
    assert "last_time_reachable" in attrs


async def test_tracker_attributes_omit_missing_last_activity() -> None:
    device = _device()
    device._last_activity = None
    tracker = GLinetDevice(_hub(), device)

    assert "last_time_reachable" not in tracker.extra_state_attributes


async def test_tracker_refreshes_details_on_coordinator_update() -> None:
    hub = _hub()
    device = _device()
    tracker = GLinetDevice(hub, device)
    tracker.async_write_ha_state = MagicMock()

    updated = ClientDeviceInfo("aa:bb:cc:dd:ee:ff")
    updated.apply_update({"online": True, "ip": "10.0.0.9", "alias": "Renamed"})
    hub.tracked_devices = {"aa:bb:cc:dd:ee:ff": updated}
    tracker._handle_coordinator_update = lambda: None
    GLinetDevice._handle_coordinator_update(tracker)

    assert tracker._attr_hostname == "Renamed"
    assert tracker._attr_ip_address == "10.0.0.9"


async def test_tracker_falls_back_to_default_name() -> None:
    hub = _hub()
    device = _device(name="")
    tracker = GLinetDevice(hub, device)
    tracker.async_write_ha_state = MagicMock()

    hub.tracked_devices = {"aa:bb:cc:dd:ee:ff": device}
    tracker._handle_coordinator_update()

    assert tracker._attr_hostname


async def test_tracker_platform_registers_tracked_devices(hass: HomeAssistant) -> None:
    device = _device()
    hub = _hub(tracked_devices={"aa:bb:cc:dd:ee:ff": device})
    entry = MockConfigEntry(domain=DOMAIN, unique_id="aa", data={})
    entry.add_to_hass(hass)
    entry.runtime_data = hub
    add = MagicMock()

    await async_setup_entry(hass, entry, add)

    created = [entity for call in add.call_args_list for entity in call.args]
    assert created
