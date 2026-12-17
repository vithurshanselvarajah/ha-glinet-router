from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.config_entries import ConfigEntryState
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.glinet_router.const import DOMAIN

ENTRY_DATA = {
    "username": "root",
    "host": "http://router",
    "password": "secret",
    "verify_ssl": False,
    "consider_home": 180,
    "enabled_features": [],
    "wan_status_monitors": ["wan:ipv4"],
    "scan_interval": 30,
    "add_all_devices": False,
    "cleanup_devices": 0,
    "unknown_devices_filter_mode": "blacklist",
    "unknown_devices_filter_select": [],
    "unknown_devices_filter_manual": "",
    "parallel_requests": False,
}


def _fake_hub() -> MagicMock:
    hub = MagicMock()
    hub.async_initialize_hub = AsyncMock()
    hub.async_config_entry_first_refresh = AsyncMock()
    hub.device_info = {"identifiers": {(DOMAIN, "00:11:22:33:44:55")}}
    return hub


async def test_setup_entry_stores_runtime_data_and_unloads(hass) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="00:11:22:33:44:55", data=ENTRY_DATA)
    entry.add_to_hass(hass)
    hub = _fake_hub()

    with (
        patch("custom_components.glinet_router.coordinator.GLinetHub", return_value=hub),
        patch(
            "custom_components.glinet_router.services.async_register_services",
            AsyncMock(),
        ),
        patch(
            "homeassistant.config_entries.ConfigEntries.async_forward_entry_setups",
            AsyncMock(return_value=True),
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is hub
    hub.async_initialize_hub.assert_awaited_once()
    hub.async_config_entry_first_refresh.assert_awaited_once()

    with patch(
        "homeassistant.config_entries.ConfigEntries.async_unload_platforms",
        AsyncMock(return_value=True),
    ):
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_setup_entry_fails_when_router_unreachable(hass) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="00:11:22:33:44:55", data=ENTRY_DATA)
    entry.add_to_hass(hass)
    hub = _fake_hub()
    hub.async_initialize_hub = AsyncMock(side_effect=OSError("offline"))

    with patch("custom_components.glinet_router.coordinator.GLinetHub", return_value=hub):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_ERROR


async def test_options_update_reloads_entry_when_settings_change(hass) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="00:11:22:33:44:55", data=ENTRY_DATA)
    entry.add_to_hass(hass)
    hub = _fake_hub()
    hub.apply_option_updates = MagicMock(return_value=True)

    with patch(
        "homeassistant.config_entries.ConfigEntries.async_reload", AsyncMock()
    ) as reload_mock:
        from custom_components.glinet_router import handle_options_update

        entry.runtime_data = hub
        await handle_options_update(hass, entry)

    hub.apply_option_updates.assert_called_once_with(dict(entry.options))
    reload_mock.assert_awaited_once_with(entry.entry_id)


async def test_options_update_keeps_entry_when_nothing_changed(hass) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="00:11:22:33:44:55", data=ENTRY_DATA)
    entry.add_to_hass(hass)
    hub = _fake_hub()
    hub.apply_option_updates = MagicMock(return_value=False)

    with patch(
        "homeassistant.config_entries.ConfigEntries.async_reload", AsyncMock()
    ) as reload_mock:
        from custom_components.glinet_router import handle_options_update

        entry.runtime_data = hub
        await handle_options_update(hass, entry)

    reload_mock.assert_not_awaited()


async def test_async_setup_registers_services(hass) -> None:
    from custom_components.glinet_router import async_setup

    with patch(
        "custom_components.glinet_router.services.async_register_services", AsyncMock()
    ) as register:
        assert await async_setup(hass, {"glinet_router": {}})

    register.assert_awaited_once_with(hass)
