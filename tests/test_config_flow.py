from __future__ import annotations

import types
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import SOURCE_DHCP, SOURCE_IGNORE, SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType

from custom_components.glinet_router.api import APIClientError, NonZeroResponse
from custom_components.glinet_router.config_flow import (
    CONF_ENABLED_FEATURES,
    DEFAULT_ENABLED_FEATURES,
    DEFAULT_WAN_INTERFACES,
    FEATURE_OPTIONS,
    CannotConnect,
    InvalidAuth,
    SetupHub,
    _wan_monitor_options,
    process_user_input,
)
from custom_components.glinet_router.const import (
    CONF_PARALLEL_REQUESTS,
    CONF_TRACK_DEVICES,
    CONF_VERIFY_SSL,
    CONF_WAN_STATUS_MONITORS,
    DEFAULT_PARALLEL_REQUESTS,
    DEFAULT_USERNAME,
    DOMAIN,
    FEATURE_KMWAN,
    FEATURE_MWAN3,
    FEATURE_REPEATER,
    FEATURE_WG_CLIENT,
)


async def test_process_user_input_stores_enabled_features(monkeypatch) -> None:
    def fake_init(self, host: str, hass: Any, verify_ssl: bool = True) -> None:
        self.host = host
        self.username = DEFAULT_USERNAME
        self.router_mac = "00:00:00:00:00:00"
        self.router_model = "mr200"
        self.wan_interfaces = ["wan", "wwan"]

    async def fake_check_reachable(self) -> bool:
        return True

    async def fake_attempt_login(self, password: str) -> bool:
        return True

    monkeypatch.setattr(SetupHub, "__init__", fake_init)
    monkeypatch.setattr(SetupHub, "check_reachable", fake_check_reachable)
    monkeypatch.setattr(SetupHub, "attempt_login", fake_attempt_login)

    result = await process_user_input(
        {
            "host": "http://router",
            "password": "secret",
            CONF_ENABLED_FEATURES: [FEATURE_REPEATER],
        },
        types.SimpleNamespace(),
    )

    assert result["options"][CONF_ENABLED_FEATURES] == [FEATURE_REPEATER]
    assert result["options"][CONF_WAN_STATUS_MONITORS] == [
        "wan:ipv4",
        "wan:ipv6",
        "wwan:ipv4",
        "wwan:ipv6",
    ]


async def test_process_user_input_defaults_enabled_features_when_missing(monkeypatch) -> None:
    def fake_init(self, host: str, hass: Any, verify_ssl: bool = True) -> None:
        self.host = host
        self.username = DEFAULT_USERNAME
        self.router_mac = "00:00:00:00:00:00"
        self.router_model = "mr200"
        self.wan_interfaces = ["wan"]

    async def fake_check_reachable(self) -> bool:
        return True

    async def fake_attempt_login(self, password: str) -> bool:
        return True

    monkeypatch.setattr(SetupHub, "__init__", fake_init)
    monkeypatch.setattr(SetupHub, "check_reachable", fake_check_reachable)
    monkeypatch.setattr(SetupHub, "attempt_login", fake_attempt_login)

    result = await process_user_input(
        {"host": "http://router", "password": "secret"},
        types.SimpleNamespace(),
    )

    assert result["options"][CONF_ENABLED_FEATURES] == DEFAULT_ENABLED_FEATURES
    assert FEATURE_WG_CLIENT in result["options"][CONF_ENABLED_FEATURES]
    assert FEATURE_KMWAN not in result["options"][CONF_ENABLED_FEATURES]
    assert FEATURE_MWAN3 not in result["options"][CONF_ENABLED_FEATURES]
    assert result["options"][CONF_WAN_STATUS_MONITORS] == ["wan:ipv4", "wan:ipv6"]


def test_feature_options_include_kmwan_and_mwan3_labels() -> None:
    labels = {option["value"]: option["label"] for option in FEATURE_OPTIONS}

    assert labels["kmwan"] == "KMWan"
    assert labels["mwan3"] == "MWan3"


def test_wan_monitor_options_use_friendly_known_interface_names() -> None:
    assert _wan_monitor_options(["wan", "wwan", "modem_0001", "custom_wan"]) == [
        {"label": "Ethernet 1 IPv4", "value": "wan:ipv4"},
        {"label": "Ethernet 1 IPv6", "value": "wan:ipv6"},
        {"label": "Repeater IPv4", "value": "wwan:ipv4"},
        {"label": "Repeater IPv6", "value": "wwan:ipv6"},
        {"label": "Cellular IPv4", "value": "modem_0001:ipv4"},
        {"label": "Cellular IPv6", "value": "modem_0001:ipv6"},
        {"label": "custom_wan IPv4", "value": "custom_wan:ipv4"},
        {"label": "custom_wan IPv6", "value": "custom_wan:ipv6"},
    ]


async def test_process_user_input_persists_verify_ssl_choice(monkeypatch) -> None:
    def fake_init(self, host: str, hass: Any, verify_ssl: bool = True) -> None:
        self.host = host
        self.username = DEFAULT_USERNAME
        self.router_mac = "00:00:00:00:00:00"
        self.router_model = "mr200"
        self.wan_interfaces = ["wan"]

    async def fake_check_reachable(self) -> bool:
        return True

    async def fake_attempt_login(self, password: str) -> bool:
        return True

    monkeypatch.setattr(SetupHub, "__init__", fake_init)
    monkeypatch.setattr(SetupHub, "check_reachable", fake_check_reachable)
    monkeypatch.setattr(SetupHub, "attempt_login", fake_attempt_login)

    result = await process_user_input(
        {
            "host": "http://router",
            "password": "secret",
            "verify_ssl": False,
        },
        types.SimpleNamespace(),
    )

    assert result["data"]["verify_ssl"] is False


async def test_process_user_input_defaults_verify_ssl_to_false(monkeypatch) -> None:
    def fake_init(self, host: str, hass: Any, verify_ssl: bool = True) -> None:
        self.host = host
        self.username = DEFAULT_USERNAME
        self.router_mac = "00:00:00:00:00:00"
        self.router_model = "mr200"
        self.wan_interfaces = ["wan"]

    async def fake_check_reachable(self) -> bool:
        return True

    async def fake_attempt_login(self, password: str) -> bool:
        return True

    monkeypatch.setattr(SetupHub, "__init__", fake_init)
    monkeypatch.setattr(SetupHub, "check_reachable", fake_check_reachable)
    monkeypatch.setattr(SetupHub, "attempt_login", fake_attempt_login)

    result = await process_user_input(
        {"host": "http://router", "password": "secret"},
        types.SimpleNamespace(),
    )

    assert result["data"]["verify_ssl"] is False


def test_parallel_requests_default_is_false() -> None:
    assert DEFAULT_PARALLEL_REQUESTS is False


async def test_process_user_input_stores_parallel_requests(monkeypatch) -> None:

    def fake_init(self, host: str, hass: Any, verify_ssl: bool = False) -> None:
        self.host = host
        self.username = DEFAULT_USERNAME
        self.router_mac = "00:00:00:00:00:00"
        self.router_model = "mr200"
        self.wan_interfaces = ["wan"]

    async def fake_check_reachable(self) -> bool:
        return True

    async def fake_attempt_login(self, password: str) -> bool:
        return True

    monkeypatch.setattr(SetupHub, "__init__", fake_init)
    monkeypatch.setattr(SetupHub, "check_reachable", fake_check_reachable)
    monkeypatch.setattr(SetupHub, "attempt_login", fake_attempt_login)

    result = await process_user_input(
        {
            "host": "http://router",
            "password": "secret",
            CONF_PARALLEL_REQUESTS: True,
        },
        types.SimpleNamespace(),
    )

    assert result["options"][CONF_PARALLEL_REQUESTS] is True


async def test_process_user_input_defaults_parallel_requests(monkeypatch) -> None:

    def fake_init(self, host: str, hass: Any, verify_ssl: bool = False) -> None:
        self.host = host
        self.username = DEFAULT_USERNAME
        self.router_mac = "00:00:00:00:00:00"
        self.router_model = "mr200"
        self.wan_interfaces = ["wan"]

    async def fake_check_reachable(self) -> bool:
        return True

    async def fake_attempt_login(self, password: str) -> bool:
        return True

    monkeypatch.setattr(SetupHub, "__init__", fake_init)
    monkeypatch.setattr(SetupHub, "check_reachable", fake_check_reachable)
    monkeypatch.setattr(SetupHub, "attempt_login", fake_attempt_login)

    result = await process_user_input(
        {"host": "http://router", "password": "secret"},
        types.SimpleNamespace(),
    )

    assert result["options"][CONF_PARALLEL_REQUESTS] is DEFAULT_PARALLEL_REQUESTS


CONNECTION_DATA = {
    "username": DEFAULT_USERNAME,
    "host": "http://router",
    "password": "secret",
    "verify_ssl": False,
}

ENTRY_DATA = {
    "consider_home": 180,
    "enabled_features": DEFAULT_ENABLED_FEATURES,
    "wan_status_monitors": ["wan:ipv4"],
    "scan_interval": 30,
    "add_all_devices": False,
    "cleanup_devices": 0,
    "unknown_devices_filter_mode": "blacklist",
    "unknown_devices_filter_select": [],
    "unknown_devices_filter_manual": "",
    "parallel_requests": DEFAULT_PARALLEL_REQUESTS,
}

USER_INPUT = {
    "host": "http://router",
    "password": "secret",
    CONF_VERIFY_SSL: False,
    "wan_status_monitors": ["wan:ipv4"],
}


def _patch_flow(result: dict[str, Any] | Exception | None = None) -> Any:
    target = "custom_components.glinet_router.config_flow.process_user_input"
    if isinstance(result, Exception):
        return patch(target, AsyncMock(side_effect=result))
    return patch(
        target,
        AsyncMock(
            return_value=result
            or {
                "title": "GL.iNet Router MR200",
                "mac": "00:11:22:33:44:55",
                "data": CONNECTION_DATA,
                "options": ENTRY_DATA,
            }
        ),
    )


async def test_user_flow_creates_entry(hass) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    with _patch_flow():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "GL.iNet Router MR200"
    assert result["data"] == CONNECTION_DATA
    assert result["options"] == ENTRY_DATA
    assert result["result"].unique_id == "00:11:22:33:44:55"


async def test_user_flow_recovers_from_cannot_connect(hass) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})

    with _patch_flow(CannotConnect()):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    with _patch_flow():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "00:11:22:33:44:55"


async def test_user_flow_recovers_from_invalid_auth(hass) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})

    with _patch_flow(InvalidAuth()):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}

    with _patch_flow():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "00:11:22:33:44:55"


async def test_user_flow_recovers_from_unknown_error(hass) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})

    with _patch_flow(RuntimeError("boom")):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unknown"}

    with _patch_flow():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "00:11:22:33:44:55"


async def test_user_flow_aborts_on_duplicate(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data=ENTRY_DATA,
    ).add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    with _patch_flow():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_dhcp_flow_discovers_and_creates_entry(hass) -> None:
    discovery = SimpleNamespace(ip="192.168.8.1", macaddress="94:83:C4:B6:F6:B9")

    with _patch_flow():
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_DHCP}, data=discovery
        )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    with _patch_flow():
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "00:11:22:33:44:55"


async def test_dhcp_flow_aborts_when_unreachable(hass) -> None:
    discovery = SimpleNamespace(ip="192.168.8.1", macaddress="94:83:C4:B6:F6:B9")

    with _patch_flow(CannotConnect()):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_DHCP}, data=discovery
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_connect"


async def test_dhcp_flow_aborts_on_duplicate(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data={**ENTRY_DATA, "host": "http://192.168.8.1"},
    ).add_to_hass(hass)

    discovery = SimpleNamespace(ip="192.168.8.1", macaddress="94:83:C4:B6:F6:B9")
    with _patch_flow():
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_DHCP}, data=discovery
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_flow_updates_entry(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data=ENTRY_DATA,
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    updated = {
        "title": "",
        "mac": "00:11:22:33:44:55",
        "data": CONNECTION_DATA,
        "options": {**ENTRY_DATA, "cleanup_devices": 42},
    }
    with _patch_flow(updated):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {**USER_INPUT, "cleanup_devices": 42}
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["cleanup_devices"] == 42


async def test_options_flow_recovers_from_cannot_connect(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain=DOMAIN, unique_id="00:11:22:33:44:55", data=ENTRY_DATA)
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    with _patch_flow(CannotConnect()):
        result = await hass.config_entries.options.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_options_flow_recovers_from_invalid_auth(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain=DOMAIN, unique_id="00:11:22:33:44:55", data=ENTRY_DATA)
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    with _patch_flow(InvalidAuth()):
        result = await hass.config_entries.options.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_options_flow_recovers_from_unknown_error(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain=DOMAIN, unique_id="00:11:22:33:44:55", data=ENTRY_DATA)
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    with _patch_flow(RuntimeError("boom")):
        result = await hass.config_entries.options.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unknown"}


async def test_options_flow_merges_runtime_devices(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data={**ENTRY_DATA, "unknown_devices_filter_select": ["aa:bb:cc:dd:ee:ff"]},
    )
    entry.add_to_hass(hass)
    entry.runtime_data = SimpleNamespace(
        kmwan_status={"interfaces": [{"interface": "wan"}, {"interface": "wwan"}]},
        _devices={
            "11:22:33:44:55:66": SimpleNamespace(is_known=False, name="Phone"),
            "77:88:99:aa:bb:cc": SimpleNamespace(is_known=True, name="Laptop"),
        },
    )

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"


async def test_setup_hub_check_reachable_handles_errors(hass) -> None:
    hub = SetupHub("http://router", hass)
    hub.router = SimpleNamespace(is_router_reachable=AsyncMock(side_effect=TimeoutError))
    assert await hub.check_reachable() is False


async def test_setup_hub_attempt_login_maps_connection_errors(hass) -> None:
    hub = SetupHub("http://router", hass)
    hub.router = SimpleNamespace(
        authenticate=AsyncMock(side_effect=OSError),
    )
    with pytest.raises(ConnectionError):
        await hub.attempt_login("secret")


async def test_setup_hub_attempt_login_returns_false_on_bad_password(hass) -> None:
    hub = SetupHub("http://router", hass)
    hub.router = SimpleNamespace(
        authenticate=AsyncMock(side_effect=NonZeroResponse("bad")),
        logged_in=False,
    )
    assert await hub.attempt_login("secret") is False


async def test_setup_hub_attempt_login_keeps_default_interfaces(hass) -> None:
    hub = SetupHub("http://router", hass)
    hub.router = SimpleNamespace(
        authenticate=AsyncMock(),
        logged_in=True,
        system=SimpleNamespace(
            get_info=AsyncMock(return_value=SimpleNamespace(mac="AA:BB", model="mr200")),
            get_kmwan_status=AsyncMock(side_effect=APIClientError("nope")),
        ),
    )
    assert await hub.attempt_login("secret") is True
    assert hub.router_mac == "AA:BB"
    assert hub.router_model == "mr200"
    assert hub.wan_interfaces == DEFAULT_WAN_INTERFACES


async def test_setup_hub_attempt_login_captures_wan_interfaces(hass) -> None:
    hub = SetupHub("http://router", hass)
    hub.router = SimpleNamespace(
        authenticate=AsyncMock(),
        logged_in=True,
        system=SimpleNamespace(
            get_info=AsyncMock(return_value=SimpleNamespace(mac="AA:BB", model="mr200")),
            get_kmwan_status=AsyncMock(
                return_value={"interfaces": [{"interface": "wan"}, {"interface": "wwan"}]}
            ),
        ),
    )
    assert await hub.attempt_login("secret") is True
    assert hub.wan_interfaces == ["wan", "wwan"]


async def test_user_flow_reports_cannot_connect_when_login_drops(hass) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})

    with patch(
        "custom_components.glinet_router.config_flow.process_user_input",
        AsyncMock(side_effect=CannotConnect()),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["errors"] == {"base": "cannot_connect"}


async def test_dhcp_flow_aborts_when_mac_already_ignored(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    MockConfigEntry(
        domain=DOMAIN,
        unique_id="94:83:c4:b6:f6:b8",
        data={**ENTRY_DATA, "host": "http://192.168.8.2"},
        source=SOURCE_IGNORE,
    ).add_to_hass(hass)

    discovery = SimpleNamespace(ip="192.168.8.1", macaddress="94:83:C4:B6:F6:B9")
    with _patch_flow():
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_DHCP}, data=discovery
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_process_user_input_raises_when_unreachable(hass) -> None:
    with patch.object(SetupHub, "check_reachable", AsyncMock(return_value=False)):
        with pytest.raises(CannotConnect):
            await process_user_input({"host": "http://router", "password": "secret"}, hass)


async def test_process_user_input_raises_when_login_connection_drops(hass) -> None:
    with (
        patch.object(SetupHub, "check_reachable", AsyncMock(return_value=True)),
        patch.object(SetupHub, "attempt_login", AsyncMock(side_effect=ConnectionError)),
        pytest.raises(CannotConnect),
    ):
        await process_user_input({"host": "http://router", "password": "secret"}, hass)


async def test_process_user_input_raises_on_invalid_auth(hass) -> None:
    with (
        patch.object(SetupHub, "check_reachable", AsyncMock(return_value=True)),
        patch.object(SetupHub, "attempt_login", AsyncMock(return_value=False)),
        pytest.raises(InvalidAuth),
    ):
        await process_user_input({"host": "http://router", "password": "secret"}, hass)


async def test_process_user_input_allows_invalid_auth_when_not_raising(hass) -> None:
    with (
        patch.object(SetupHub, "check_reachable", AsyncMock(return_value=True)),
        patch.object(SetupHub, "attempt_login", AsyncMock(return_value=False)),
    ):
        result = await process_user_input(
            {"host": "http://router", "password": "secret"}, hass, raise_on_invalid_auth=False
        )

    assert result["data"]["password"] == ""


async def test_dhcp_flow_aborts_on_ignored_entry(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    MockConfigEntry(
        domain=DOMAIN,
        unique_id="94:83:c4:b6:f6:b8",
        data={**ENTRY_DATA, "host": "http://192.168.8.5"},
        source=SOURCE_IGNORE,
    ).add_to_hass(hass)

    discovery = SimpleNamespace(ip="192.168.8.1", macaddress="94:83:C4:B6:F6:B9")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_DHCP}, data=discovery
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_dhcp_flow_aborts_when_unique_id_registered_as_ignored(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    MockConfigEntry(
        domain=DOMAIN,
        unique_id="94:83:c4:b6:f6:b9",
        data={**ENTRY_DATA, "host": "http://192.168.8.9"},
        source=SOURCE_IGNORE,
    ).add_to_hass(hass)

    discovery = SimpleNamespace(ip="192.168.8.1", macaddress="94:83:C4:B6:F6:B9")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_DHCP}, data=discovery
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_flow_persists_changed_connection_data(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data=CONNECTION_DATA,
        options=ENTRY_DATA,
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    new_host = "http://10.0.0.2"

    updated = {
        "title": "",
        "mac": "00:11:22:33:44:55",
        "data": {**CONNECTION_DATA, "host": new_host},
        "options": ENTRY_DATA,
    }
    with (
        _patch_flow(updated),
        patch.object(hass.config_entries, "async_schedule_reload", MagicMock()) as schedule_reload,
    ):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {**USER_INPUT, "host": new_host}
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    schedule_reload.assert_called_once_with(entry.entry_id)
    assert entry.data["host"] == new_host


async def test_reauth_flow_updates_password(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data=CONNECTION_DATA,
        options=ENTRY_DATA,
    )
    entry.add_to_hass(hass)

    result = await entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"

    with _patch_flow(
        {"title": "", "mac": "00:11:22:33:44:55", "data": CONNECTION_DATA, "options": ENTRY_DATA}
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"password": "new-secret"}
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["password"] == "new-secret"


async def test_reauth_flow_rejects_a_different_router(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data=CONNECTION_DATA,
        options=ENTRY_DATA,
    )
    entry.add_to_hass(hass)

    result = await entry.start_reauth_flow(hass)
    with _patch_flow(
        {"title": "", "mac": "aa:bb:cc:dd:ee:ff", "data": CONNECTION_DATA, "options": ENTRY_DATA}
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"password": "new-secret"}
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_device"


async def test_reauth_flow_recovers_from_cannot_connect(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data=CONNECTION_DATA,
        options=ENTRY_DATA,
    )
    entry.add_to_hass(hass)

    result = await entry.start_reauth_flow(hass)
    with _patch_flow(CannotConnect()):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"password": "new-secret"}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_reauth_flow_recovers_from_invalid_auth(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data=CONNECTION_DATA,
        options=ENTRY_DATA,
    )
    entry.add_to_hass(hass)

    result = await entry.start_reauth_flow(hass)
    with _patch_flow(InvalidAuth()):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"password": "bad"}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_reauth_flow_recovers_from_unknown_error(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data=CONNECTION_DATA,
        options=ENTRY_DATA,
    )
    entry.add_to_hass(hass)

    result = await entry.start_reauth_flow(hass)
    with _patch_flow(RuntimeError("boom")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"password": "new"}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unknown"}


async def test_reauth_flow_keeps_verify_ssl_choice(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data={**CONNECTION_DATA, "verify_ssl": True},
        options=ENTRY_DATA,
    )
    entry.add_to_hass(hass)

    result = await entry.start_reauth_flow(hass)
    with _patch_flow(
        {"title": "", "mac": "00:11:22:33:44:55", "data": CONNECTION_DATA, "options": ENTRY_DATA}
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"password": "new"}
        )
        await hass.async_block_till_done()

    assert entry.data["host"] == CONNECTION_DATA["host"]
    assert entry.data["password"] == "new"


async def test_reconfigure_flow_updates_host(hass, mock_setup_entry) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data=CONNECTION_DATA,
        options=ENTRY_DATA,
        version=2,
    )
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    with _patch_flow():
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                "host": "http://10.0.0.9",
                "password": "goodpass",
                "verify_ssl": False,
            },
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["host"] == "http://10.0.0.9"


async def test_reconfigure_flow_recovers_from_cannot_connect(hass, mock_setup_entry) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data=CONNECTION_DATA,
        options=ENTRY_DATA,
        version=2,
    )
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)

    with _patch_flow(CannotConnect()):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"host": "http://10.0.0.9", "password": "goodpass", "verify_ssl": False},
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    with _patch_flow():
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"host": "http://10.0.0.9", "password": "goodpass", "verify_ssl": False},
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"


async def test_reconfigure_flow_recovers_from_invalid_auth(hass, mock_setup_entry) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data=CONNECTION_DATA,
        options=ENTRY_DATA,
        version=2,
    )
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    with _patch_flow(InvalidAuth()):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"host": "http://10.0.0.9", "password": "bad", "verify_ssl": False},
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_reconfigure_flow_recovers_from_an_unexpected_error(hass, mock_setup_entry) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data=CONNECTION_DATA,
        options=ENTRY_DATA,
        version=2,
    )
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    with _patch_flow(RuntimeError("boom")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"host": "http://10.0.0.9", "password": "x", "verify_ssl": False},
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unknown"}


async def test_reconfigure_flow_rejects_a_different_router(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data=CONNECTION_DATA,
        options=ENTRY_DATA,
        version=2,
    )
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)

    other_router = {
        "title": "x",
        "mac": "AA:BB:CC:DD:EE:FF",
        "data": CONNECTION_DATA,
        "options": ENTRY_DATA,
    }
    with _patch_flow(other_router):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"host": "http://10.0.0.9", "password": "goodpass", "verify_ssl": False},
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_device"


async def test_dhcp_rediscovers_a_known_router_at_a_new_address(hass) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="94:83:c4:b6:f6:b8",
        data=CONNECTION_DATA,
        options=ENTRY_DATA,
    )
    entry.add_to_hass(hass)

    discovery = SimpleNamespace(ip="10.0.0.55", macaddress="94:83:C4:B6:F6:B9")
    with _patch_flow():
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_DHCP}, data=discovery
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data["host"] == "http://10.0.0.55"


async def test_process_user_input_defaults_track_devices_to_true(monkeypatch) -> None:
    def fake_init(self, host: str, hass: Any, verify_ssl: bool = False) -> None:
        self.host = host
        self.username = DEFAULT_USERNAME
        self.router_mac = "00:00:00:00:00:00"
        self.router_model = "mr200"
        self.wan_interfaces = ["wan"]

    async def fake_check_reachable(self) -> bool:
        return True

    async def fake_attempt_login(self, password: str) -> bool:
        return True

    monkeypatch.setattr(SetupHub, "__init__", fake_init)
    monkeypatch.setattr(SetupHub, "check_reachable", fake_check_reachable)
    monkeypatch.setattr(SetupHub, "attempt_login", fake_attempt_login)

    result = await process_user_input(
        {"host": "http://router", "password": "secret"},
        types.SimpleNamespace(),
    )

    assert result["options"][CONF_TRACK_DEVICES] is True


async def test_process_user_input_stores_track_devices_choice(monkeypatch) -> None:
    def fake_init(self, host: str, hass: Any, verify_ssl: bool = False) -> None:
        self.host = host
        self.username = DEFAULT_USERNAME
        self.router_mac = "00:00:00:00:00:00"
        self.router_model = "mr200"
        self.wan_interfaces = ["wan"]

    async def fake_check_reachable(self) -> bool:
        return True

    async def fake_attempt_login(self, password: str) -> bool:
        return True

    monkeypatch.setattr(SetupHub, "__init__", fake_init)
    monkeypatch.setattr(SetupHub, "check_reachable", fake_check_reachable)
    monkeypatch.setattr(SetupHub, "attempt_login", fake_attempt_login)

    result = await process_user_input(
        {"host": "http://router", "password": "secret", CONF_TRACK_DEVICES: False},
        types.SimpleNamespace(),
    )

    assert result["options"][CONF_TRACK_DEVICES] is False


async def test_reconfigure_flow_updates_track_devices(hass, mock_setup_entry) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="00:11:22:33:44:55",
        data=CONNECTION_DATA,
        options={**ENTRY_DATA, "enabled_features": ["cellular"], CONF_TRACK_DEVICES: True},
        version=2,
    )
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    assert "track_devices" in result["data_schema"].schema

    with _patch_flow():
        await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                "host": CONNECTION_DATA["host"],
                "password": CONNECTION_DATA["password"],
                "verify_ssl": False,
                CONF_TRACK_DEVICES: False,
            },
        )

    assert entry.options[CONF_TRACK_DEVICES] is False
    assert entry.options["enabled_features"] == ["cellular"]
