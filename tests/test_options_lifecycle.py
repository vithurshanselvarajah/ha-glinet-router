from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.config_entries import ConfigEntryState
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.glinet_router.const import DOMAIN

CONNECTION = {"username": "root", "host": "http://router", "password": "x", "verify_ssl": False}
OPTIONS = {"scan_interval": 30, "enabled_features": ["cellular"]}


def _hub() -> MagicMock:
    hub = MagicMock()
    hub.async_initialize_hub = AsyncMock()
    hub.async_config_entry_first_refresh = AsyncMock()
    hub.apply_option_updates = MagicMock(return_value=True)
    hub.device_info = {"identifiers": {(DOMAIN, "aa")}}
    return hub


async def test_saving_options_reloads_the_entry(hass) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="aa", data=CONNECTION, options=OPTIONS)
    entry.add_to_hass(hass)
    hub = _hub()

    with (
        patch("custom_components.glinet_router.coordinator.GLinetHub", return_value=hub),
        patch(
            "homeassistant.config_entries.ConfigEntries.async_forward_entry_setups",
            AsyncMock(return_value=True),
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED

    with patch(
        "homeassistant.config_entries.ConfigEntries.async_reload", AsyncMock()
    ) as reload_mock:
        entry.runtime_data = hub
        from custom_components.glinet_router import handle_options_update

        await handle_options_update(hass, entry)

    reload_mock.assert_awaited_once_with(entry.entry_id)


async def test_unchanged_options_do_not_reload(hass) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="aa", data=CONNECTION, options=OPTIONS)
    entry.add_to_hass(hass)
    hub = _hub()
    hub.apply_option_updates = MagicMock(return_value=False)

    with patch(
        "homeassistant.config_entries.ConfigEntries.async_reload", AsyncMock()
    ) as reload_mock:
        entry.runtime_data = hub
        from custom_components.glinet_router import handle_options_update

        await handle_options_update(hass, entry)

    reload_mock.assert_not_awaited()


async def test_migration_separates_connection_from_settings(hass) -> None:
    """A pre-1.7.0 entry kept every key in both data and options."""
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.glinet_router import async_migrate_entry

    duplicated = {
        "host": "http://192.168.8.1",
        "password": "pw",
        "username": "root",
        "verify_ssl": False,
        "scan_interval": 30,
        "consider_home": 180,
        "enabled_features": ["sms"],
        "add_all_devices": False,
        "cleanup_devices": 0,
        "wan_status_monitors": [],
        "unknown_devices_filter_mode": "blacklist",
        "unknown_devices_filter_select": [],
        "unknown_devices_filter_manual": "",
        "parallel_requests": False,
    }
    entry = MockConfigEntry(
        domain="glinet_router",
        unique_id="aa:bb",
        data=dict(duplicated),
        options=dict(duplicated),
        version=1,
    )
    entry.add_to_hass(hass)

    assert await async_migrate_entry(hass, entry) is True

    assert entry.version == 2
    assert set(entry.data) == {"host", "password", "username", "verify_ssl"}
    assert "scan_interval" not in entry.options
    assert "host" not in entry.options
    assert entry.options["consider_home"] == 180


async def test_migration_is_a_no_op_for_a_current_entry(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.glinet_router import async_migrate_entry

    entry = MockConfigEntry(
        domain="glinet_router",
        unique_id="aa:bb",
        data={"host": "http://router"},
        options={},
        version=2,
    )
    entry.add_to_hass(hass)

    assert await async_migrate_entry(hass, entry) is True
    assert entry.data == {"host": "http://router"}


async def test_migration_refuses_a_newer_entry(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.glinet_router import async_migrate_entry

    entry = MockConfigEntry(
        domain="glinet_router", unique_id="aa:bb", data={}, options={}, version=99
    )
    entry.add_to_hass(hass)

    assert await async_migrate_entry(hass, entry) is False
