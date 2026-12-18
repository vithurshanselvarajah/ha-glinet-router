from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from homeassistant.components.update import UpdateEntityFeature
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.glinet_router.const import DOMAIN
from custom_components.glinet_router.update import (
    GLinetFirmwareUpdateEntity,
    _short_release_summary,
    async_setup_entry,
)


def _hub(**overrides) -> MagicMock:
    hub = MagicMock()
    hub.device_mac = "00:11:22:33:44:55"
    hub.device_info = {"identifiers": {("glinet_router", "aa")}}
    hub.firmware_version = "4.8.0"
    hub._model = "mr200"
    hub.upgrade_info = {"version_new": "4.9.0"}
    hub.upgrade_config = {"upgrade_enable": True}
    hub.upgrade_status = {"status": 0, "percent": "42.5"}
    hub.upgrade_firmware = AsyncMock()
    for key, value in overrides.items():
        setattr(hub, key, value)
    return hub


async def test_entity_identity() -> None:
    entity = GLinetFirmwareUpdateEntity(_hub())

    assert entity.unique_id == "uid/00:11:22:33:44:55/firmware"
    assert entity.title == "Firmware"
    assert entity.installed_version == "4.8.0"
    assert entity.latest_version == "4.9.0"


async def test_latest_version_falls_back_to_installed() -> None:
    entity = GLinetFirmwareUpdateEntity(_hub(upgrade_info={}))
    assert entity.latest_version == "4.8.0"


async def test_latest_version_accepts_legacy_key() -> None:
    entity = GLinetFirmwareUpdateEntity(_hub(upgrade_info={"new_version": "5.0.0"}))
    assert entity.latest_version == "5.0.0"


async def test_installed_version_none_without_firmware() -> None:
    assert GLinetFirmwareUpdateEntity(_hub(firmware_version="")).installed_version is None


async def test_release_notes_url() -> None:
    entity = GLinetFirmwareUpdateEntity(_hub())
    assert await entity.async_release_notes() == "https://dl.gl-inet.com/router/mr200/stable"


async def test_release_notes_none_without_model() -> None:
    entity = GLinetFirmwareUpdateEntity(_hub(_model=""))
    assert await entity.async_release_notes() is None


async def test_release_summary_is_none() -> None:
    assert GLinetFirmwareUpdateEntity(_hub()).release_summary is None


async def test_auto_update_reflects_config() -> None:
    assert GLinetFirmwareUpdateEntity(_hub()).auto_update is True
    assert GLinetFirmwareUpdateEntity(_hub(upgrade_config={})).auto_update is False


async def test_supported_features_include_install_with_payload() -> None:
    hub = _hub(upgrade_info={"url": "http://fw", "id": "abc", "size": 1, "sha256": "x"})
    features = GLinetFirmwareUpdateEntity(hub).supported_features

    assert features & UpdateEntityFeature.INSTALL
    assert features & UpdateEntityFeature.RELEASE_NOTES


async def test_supported_features_exclude_install_without_payload() -> None:
    features = GLinetFirmwareUpdateEntity(_hub(upgrade_info={})).supported_features
    assert not features & UpdateEntityFeature.INSTALL


async def test_in_progress_for_active_statuses() -> None:
    assert GLinetFirmwareUpdateEntity(_hub(upgrade_status={"status": 1})).in_progress is True
    assert GLinetFirmwareUpdateEntity(_hub(upgrade_status={"status": 6})).in_progress is True
    assert GLinetFirmwareUpdateEntity(_hub(upgrade_status={"status": 0})).in_progress is False


async def test_update_percentage_parsing() -> None:
    assert GLinetFirmwareUpdateEntity(_hub()).update_percentage == 42
    assert GLinetFirmwareUpdateEntity(_hub(upgrade_status={})).update_percentage is None
    assert (
        GLinetFirmwareUpdateEntity(_hub(upgrade_status={"percent": "bad"})).update_percentage
        is None
    )


async def test_install_passes_keep_package() -> None:
    hub = _hub(upgrade_info={"url": "http://fw", "id": "abc"})
    entity = GLinetFirmwareUpdateEntity(hub)

    await entity.async_install(None, True, keep_package=False)

    hub.upgrade_firmware.assert_awaited_once_with(True, False)


async def test_release_summary_helper() -> None:
    assert _short_release_summary(None) is None
    assert _short_release_summary("  \n\n ") is None
    assert _short_release_summary("\nFirst line\nSecond") == "First line"
    assert len(_short_release_summary("x" * 400)) == 255


async def test_update_platform_setup(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="aa", data={})
    entry.add_to_hass(hass)
    entry.runtime_data = _hub()
    add = MagicMock()

    await async_setup_entry(hass, entry, add)

    created = [type(e).__name__ for c in add.call_args_list for e in c.args[0]]
    assert created == ["GLinetFirmwareUpdateEntity"]
