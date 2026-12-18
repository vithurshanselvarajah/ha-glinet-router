"""End-to-end discovery test using Home Assistant's real DHCP component."""

from __future__ import annotations

from homeassistant.components.dhcp import DATA_DHCP, DHCPWatcher
from homeassistant.config_entries import SOURCE_DHCP
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

DOMAIN = "glinet_router"


def _flows(hass):
    return [f for f in hass.config_entries.flow.async_progress() if f["handler"] == DOMAIN]


async def _capture_discovery(hass: HomeAssistant, ip, hostname, mac):
    """Inject a DHCP packet and report which domains it started a flow for.

    DHCP creates flows through a background task, so the flow is started twice:
    once by the watcher (whose result is discarded by the component) and once
    here with the same arguments, so the caller can rely on the outcome.
    """
    fm = hass.config_entries.flow
    captured: list[tuple[str, dict, object]] = []
    original = fm.async_create_flow

    async def spy(handler, *, context=None, data=None, **kwargs):
        captured.append((handler, dict(context or {}), data))
        return await original(handler, context=context, data=data, **kwargs)

    fm.async_create_flow = spy
    try:
        watcher = DHCPWatcher(hass, hass.data[DATA_DHCP])
        watcher.async_process_client(ip, hostname, mac, force=True)
        await hass.async_block_till_done()
    finally:
        fm.async_create_flow = original

    # Replay the captured discovery so the flow actually runs to completion.
    for handler, context, data in captured:
        await fm.async_init(handler, context=context, data=data)
    await hass.async_block_till_done()

    return [(handler, context.get("source")) for handler, context, _ in captured]


async def _inject(hass: HomeAssistant, ip, hostname, mac):
    watcher = DHCPWatcher(hass, hass.data[DATA_DHCP])
    watcher.async_process_client(ip, hostname, mac, force=True)
    await hass.async_block_till_done()


async def test_router_is_discovered_over_dhcp(
    hass: HomeAssistant, enable_custom_integrations, monkeypatch
) -> None:
    await async_setup_component(hass, "dhcp", {})
    await hass.async_block_till_done()

    # The flow probes the router; there is none in a test, so let it fail.
    async def _cannot_connect(self):
        return False

    monkeypatch.setattr(
        "custom_components.glinet_router.config_flow.SetupHub.check_reachable",
        _cannot_connect,
    )

    created = await _capture_discovery(hass, "10.99.0.5", "gl-x3000", "94:83:C4:B6:F6:B9")
    assert (DOMAIN, SOURCE_DHCP) in created, (
        f"a GL.iNet router must start a dhcp discovery flow, got {created}"
    )


async def test_unrelated_devices_are_rejected_by_the_matchers(
    hass: HomeAssistant, enable_custom_integrations
) -> None:
    """Only GL.iNet routers may reach the integration.

    This asserts on the indexed matchers rather than on started flows: a flow
    that aborts early leaves no trace, so a flow-based assertion would pass
    even when every device on the network is being probed.
    """
    from homeassistant.components.dhcp import DATA_DHCP

    await async_setup_component(hass, "dhcp", {})
    await hass.async_block_till_done()
    matchers = hass.data[DATA_DHCP].integration_matchers

    # Another vendor's device: no OUI matcher and no hostname matcher applies.
    assert not [m for m in matchers.oui_matchers.get("001122", []) if m["domain"] == DOMAIN], (
        "a non-GL.iNet OUI must not be indexed for this integration"
    )
    assert not [
        m
        for m in matchers.no_oui_matchers.get("l", [])
        if m["domain"] == DOMAIN and "hostname" in m
    ], "an unrelated hostname must not be indexed for this integration"

    # The GL.iNet OUI must be indexed, or real routers would never be found.
    assert [m for m in matchers.oui_matchers.get("9483C4", []) if m["domain"] == DOMAIN], (
        "the GL.iNet OUI must be indexed"
    )

    # And the domain must still listen for already-registered GL.iNet devices.
    assert DOMAIN in matchers.registered_devices_domains


async def test_gl_inet_oui_without_gl_hostname_is_ignored(
    hass: HomeAssistant, enable_custom_integrations
) -> None:
    """The matcher requires both the OUI and the hostname pattern.

    That is deliberate: another vendor can reuse the 94:83:C4 prefix, and a
    false discovery would offer the user a router that is not theirs.
    """
    await async_setup_component(hass, "dhcp", {})
    await hass.async_block_till_done()

    created = await _capture_discovery(hass, "10.99.0.7", "openwrt", "94:83:C4:00:00:01")
    assert created == [], f"a gl- hostname is required too, got {created}"


async def test_known_router_rediscovery_updates_the_address(
    hass: HomeAssistant, enable_custom_integrations, monkeypatch
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="94:83:c4:b6:f6:b8",
        data={"host": "http://192.168.8.1", "password": "x", "verify_ssl": False},
        options={},
    )
    entry.add_to_hass(hass)
    await async_setup_component(hass, "dhcp", {})
    await hass.async_block_till_done()

    # The entry's unique_id is the router MAC offset by -1, so rediscovery
    # announces the +1 sibling.
    await _capture_discovery(hass, "10.99.0.5", "gl-x3000", "94:83:C4:B6:F6:B9")
    await hass.async_block_till_done()

    assert entry.data["host"] == "http://10.99.0.5", (
        "rediscovery must re-point the entry at the new address"
    )


async def test_a_known_router_is_never_probed_again(
    hass: HomeAssistant, enable_custom_integrations, monkeypatch
) -> None:
    """Rediscovery of a known router must update data without contacting it.

    Probing every matched device is what filled the log with connection errors.
    """
    probes: list[str] = []

    async def _record(self):
        probes.append(self.host)
        return False

    monkeypatch.setattr(
        "custom_components.glinet_router.config_flow.SetupHub.check_reachable", _record
    )

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="94:83:c4:b6:f6:b8",
        data={"host": "http://192.168.8.1", "password": "x", "verify_ssl": False},
        options={},
        version=2,
    )
    entry.add_to_hass(hass)
    await async_setup_component(hass, "dhcp", {})
    await hass.async_block_till_done()

    await _capture_discovery(hass, "10.99.0.5", "gl-x3000", "94:83:C4:B6:F6:B9")

    assert probes == [], f"a known router must not be probed, got {probes}"
    assert entry.data["host"] == "http://10.99.0.5"
