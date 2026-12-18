from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import homeassistant.helpers.config_validation as cv
from homeassistant.const import CONF_HOST
from homeassistant.helpers import issue_registry as ir

from .const import CONF_VERIFY_SSL, DOMAIN

if TYPE_CHECKING:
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


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    from .services import async_setup_services

    async_setup_services(hass)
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
            config_entry_id=entry.entry_id,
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


async def handle_options_update(hass: HomeAssistant, entry: GLinetConfigEntry) -> None:
    hub = entry.runtime_data
    if hub.apply_option_updates(dict(entry.options)):
        await hass.config_entries.async_reload(entry.entry_id)
