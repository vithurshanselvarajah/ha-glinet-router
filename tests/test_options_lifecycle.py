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
