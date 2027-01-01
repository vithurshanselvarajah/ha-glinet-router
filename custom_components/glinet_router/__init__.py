from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import homeassistant.helpers.config_validation as cv
from homeassistant.components.device_tracker.const import CONF_CONSIDER_HOME
from homeassistant.config_entries import SIGNAL_CONFIG_ENTRY_CHANGED, ConfigEntryChange
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import (
    CONF_ADD_ALL_DEVICES,
    CONF_CLEANUP_DEVICES,
    CONF_ENABLED_FEATURES,
    CONF_PARALLEL_REQUESTS,
    CONF_TRACK_DEVICES,
    CONF_UNKNOWN_DEVICES_FILTER_MANUAL,
    CONF_UNKNOWN_DEVICES_FILTER_MODE,
    CONF_UNKNOWN_DEVICES_FILTER_SELECT,
    CONF_VERIFY_SSL,
    CONF_WAN_STATUS_MONITORS,
    DOMAIN,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

    from .types import GLinetConfigEntry

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS = [
    "binary_sensor",
    "button",
    "device_tracker",
    "select",
    "sensor",
    "switch",
    "update",
]


CONNECTION_KEYS = frozenset({CONF_HOST, CONF_USERNAME, CONF_PASSWORD, CONF_VERIFY_SSL})
SETTING_KEYS = frozenset(
    {
        CONF_CONSIDER_HOME,
        CONF_ENABLED_FEATURES,
        CONF_TRACK_DEVICES,
        CONF_ADD_ALL_DEVICES,
        CONF_CLEANUP_DEVICES,
        CONF_WAN_STATUS_MONITORS,
        CONF_UNKNOWN_DEVICES_FILTER_MODE,
        CONF_UNKNOWN_DEVICES_FILTER_SELECT,
        CONF_UNKNOWN_DEVICES_FILTER_MANUAL,
        CONF_PARALLEL_REQUESTS,
    }
)


async def async_migrate_entry(hass: HomeAssistant, entry: GLinetConfigEntry) -> bool:
    """Move a pre-1.7.0 entry to the separated data/options layout.

    Older entries copied every key into both ``data`` and ``options`` and kept a
    ``scan_interval`` that no longer has a UI. Connection details belong in
    ``data`` (they are needed to connect) and settings in ``options``.
    """
    if entry.version > 2:
        _LOGGER.error(
            "Config entry version %s is newer than this integration supports", entry.version
        )
        return False
    if entry.version == 2:
        return True

    merged = {**entry.data, **entry.options}
    connection = {key: merged[key] for key in CONNECTION_KEYS if key in merged}
    settings = {key: merged[key] for key in SETTING_KEYS if key in merged}

    hass.config_entries.async_update_entry(
        entry,
        data=connection,
        options=settings,
        version=2,
    )
    _LOGGER.info(
        "Migrated GL.iNet entry %s: %d connection keys, %d settings, scan_interval dropped",
        entry.entry_id,
        len(connection),
        len(settings),
    )
    return True


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    from .services import async_setup_services

    async_setup_services(hass)

    # async_setup only runs for the first entry. A second router can enable a
    # feature the first one did not, so re-apply the specs when entries change.
    @callback
    def _handle_entry_change(change: ConfigEntryChange, entry: ConfigEntry) -> None:
        if change in (ConfigEntryChange.ADDED, ConfigEntryChange.REMOVED):
            async_setup_services(hass)

    async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, _handle_entry_change)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GLinetConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


def _async_sync_tls_issue(hass: HomeAssistant, entry: GLinetConfigEntry) -> None:
    """Warn when TLS verification is on but the router cannot satisfy it."""
    issue_id = f"tls_verification_{entry.entry_id}"
    if entry.data.get(CONF_VERIFY_SSL, False):
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="tls_verification_enabled",
            translation_placeholders={"host": entry.data[CONF_HOST]},
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, issue_id)


async def async_setup_entry(hass: HomeAssistant, entry: GLinetConfigEntry) -> bool:
    from .coordinator import GLinetHub

    hub = GLinetHub(hass, entry)
    await hub.async_initialize_hub()
    await hub.async_config_entry_first_refresh()
    _async_sync_tls_issue(hass, entry)
    entry.runtime_data = hub
    entry.async_on_unload(entry.add_update_listener(handle_options_update))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: GLinetConfigEntry) -> None:
    """Drop the repair issue that belonged to this entry."""
    ir.async_delete_issue(hass, DOMAIN, f"tls_verification_{entry.entry_id}")


async def handle_options_update(hass: HomeAssistant, entry: GLinetConfigEntry) -> None:
    hub = entry.runtime_data
    if hub.apply_option_updates(dict(entry.options)):
        await hass.config_entries.async_reload(entry.entry_id)
