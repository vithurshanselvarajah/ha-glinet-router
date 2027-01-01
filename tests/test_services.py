from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from homeassistant.exceptions import ServiceValidationError

from custom_components.glinet_router.const import (
    ATTR_ALL_BAND,
    ATTR_BLOCK,
    ATTR_BODY,
    ATTR_BSSID,
    ATTR_CONFIG,
    ATTR_DEST,
    ATTR_DEST_IP,
    ATTR_DEST_PORT,
    ATTR_DFS,
    ATTR_ENABLED,
    ATTR_GROUP_ID,
    ATTR_INTERFACE,
    ATTR_METHOD,
    ATTR_MODE,
    ATTR_NAME,
    ATTR_PASSWORD,
    ATTR_PROTO,
    ATTR_REFRESH,
    ATTR_REMEMBER,
    ATTR_REMOVE_ALL,
    ATTR_RULE_ID,
    ATTR_SENSITIVITY,
    ATTR_SRC,
    ATTR_SRC_DPORT,
    ATTR_SRC_MAC,
    ATTR_SSID,
    CONF_ENABLED_FEATURES,
    DOMAIN,
    FEATURE_FIREWALL,
    FEATURE_KMWAN,
    FEATURE_MWAN3,
    FEATURE_PARENTAL_CONTROL,
    FEATURE_PLAYGROUND,
    FEATURE_REPEATER,
    FEATURE_SMS,
    SERVICE_ACCESS_CONTROL_SET_DEVICE_BLOCK,
    SERVICE_ACCESS_CONTROL_SET_MODE,
    SERVICE_ADD_FIREWALL_RULE,
    SERVICE_ADD_PORT_FORWARD,
    SERVICE_CONNECT_WIFI,
    SERVICE_DISCONNECT_WIFI,
    SERVICE_GET_SAVED_NETWORKS,
    SERVICE_GET_SMS,
    SERVICE_KMWAN_GET_CONFIG,
    SERVICE_KMWAN_GET_STATUS,
    SERVICE_KMWAN_SET_CONFIG,
    SERVICE_KMWAN_SET_INTERFACE,
    SERVICE_KMWAN_SET_SENSITIVITY,
    SERVICE_MWAN3_GET_CONFIG,
    SERVICE_MWAN3_GET_STATUS,
    SERVICE_MWAN3_SET_CONFIG,
    SERVICE_MWAN3_SET_INTERFACE,
    SERVICE_PARENTAL_CONTROL_SET_FILTERING_MODE,
    SERVICE_PARENTAL_CONTROL_SET_GROUP_SCHEDULES,
    SERVICE_PARENTAL_CONTROL_SET_TEMPORARY_OVERRIDE,
    SERVICE_PARENTAL_CONTROL_UPDATE_SIGNATURES,
    SERVICE_PLAYGROUND,
    SERVICE_REFRESH_CLIENTS,
    SERVICE_REFRESH_SMS,
    SERVICE_REMOVE_FIREWALL_RULE,
    SERVICE_REMOVE_PORT_FORWARD,
    SERVICE_REMOVE_SAVED_NETWORK,
    SERVICE_REMOVE_SMS,
    SERVICE_SCAN_WIFI,
    SERVICE_SEND_SMS,
    SERVICE_SET_DMZ,
    SERVICE_SET_FAN_TEMPERATURE,
)
from custom_components.glinet_router.services import (
    _enabled_features_from_entry,
    async_setup_services,
)


class DummyServices:
    def __init__(self) -> None:
        self.registrations: list[tuple[str, dict[str, Any]]] = []
        self.handlers: dict[str, Any] = {}

    def async_register(self, domain: str, service: str, handler: Any, **kwargs: Any) -> None:
        self.registrations.append((service, kwargs))
        self.handlers[service] = handler

    def has_service(self, domain: str, service: str) -> bool:
        return any(s == service for s, _ in self.registrations)

    def async_remove(self, domain: str, service: str) -> None:
        self.registrations = [(s, k) for s, k in self.registrations if s != service]
        self.handlers.pop(service, None)


class DummyHass:
    def __init__(self, entries: list[Any]) -> None:
        self.config_entries = SimpleNamespace(async_entries=lambda domain: entries)
        self.services = DummyServices()


class DummyEntry:
    def __init__(
        self, data: dict[str, Any] | None = None, options: dict[str, Any] | None = None
    ) -> None:
        self.data = data or {}
        self.options = options or {}
        self.runtime_data = None


async def test_register_services_removes_services_when_feature_is_disabled() -> None:
    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_SMS]})
    hass = DummyHass([entry])
    async_setup_services(hass)
    assert hass.services.has_service(DOMAIN, SERVICE_SEND_SMS)

    entry.data[CONF_ENABLED_FEATURES] = []
    async_setup_services(hass)

    assert not hass.services.has_service(DOMAIN, SERVICE_SEND_SMS)


async def test_register_services_removes_repeater_actions_when_feature_is_disabled() -> None:
    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_REPEATER]})
    hass = DummyHass([entry])
    async_setup_services(hass)
    assert hass.services.has_service(DOMAIN, SERVICE_SCAN_WIFI)
    assert hass.services.has_service(DOMAIN, SERVICE_CONNECT_WIFI)
    assert hass.services.has_service(DOMAIN, SERVICE_DISCONNECT_WIFI)
    assert hass.services.has_service(DOMAIN, SERVICE_GET_SAVED_NETWORKS)
    assert hass.services.has_service(DOMAIN, SERVICE_REMOVE_SAVED_NETWORK)

    entry.data[CONF_ENABLED_FEATURES] = []
    async_setup_services(hass)

    assert not hass.services.has_service(DOMAIN, SERVICE_SCAN_WIFI)
    assert not hass.services.has_service(DOMAIN, SERVICE_CONNECT_WIFI)
    assert not hass.services.has_service(DOMAIN, SERVICE_DISCONNECT_WIFI)
    assert not hass.services.has_service(DOMAIN, SERVICE_GET_SAVED_NETWORKS)
    assert not hass.services.has_service(DOMAIN, SERVICE_REMOVE_SAVED_NETWORK)


async def test_register_services_removes_parental_services_when_feature_is_disabled() -> None:
    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_PARENTAL_CONTROL]})
    hass = DummyHass([entry])
    async_setup_services(hass)
    assert hass.services.has_service(
        DOMAIN,
        SERVICE_PARENTAL_CONTROL_SET_TEMPORARY_OVERRIDE,
    )

    entry.data[CONF_ENABLED_FEATURES] = []
    async_setup_services(hass)

    assert not hass.services.has_service(
        DOMAIN,
        SERVICE_PARENTAL_CONTROL_SET_TEMPORARY_OVERRIDE,
    )
    assert not hass.services.has_service(DOMAIN, SERVICE_ACCESS_CONTROL_SET_MODE)
    assert not hass.services.has_service(DOMAIN, SERVICE_ACCESS_CONTROL_SET_DEVICE_BLOCK)


async def test_enabled_features_from_entry_uses_default_options_when_missing() -> None:
    entry = DummyEntry()

    enabled = _enabled_features_from_entry(entry)

    assert FEATURE_SMS in enabled
    assert FEATURE_REPEATER in enabled


async def test_register_services_records_only_enabled_feature_services() -> None:
    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_SMS, FEATURE_REPEATER]})
    hass = DummyHass([entry])

    async_setup_services(hass)

    registered = {service for service, _ in hass.services.registrations}
    assert registered == {
        SERVICE_SEND_SMS,
        SERVICE_REFRESH_SMS,
        SERVICE_GET_SMS,
        SERVICE_REMOVE_SMS,
        SERVICE_SCAN_WIFI,
        SERVICE_CONNECT_WIFI,
        SERVICE_DISCONNECT_WIFI,
        SERVICE_GET_SAVED_NETWORKS,
        SERVICE_REMOVE_SAVED_NETWORK,
        SERVICE_SET_FAN_TEMPERATURE,
        SERVICE_REFRESH_CLIENTS,
    }


async def test_register_services_records_mwan3_services_when_enabled() -> None:
    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_MWAN3]})
    hass = DummyHass([entry])

    async_setup_services(hass)

    registered = {service for service, _ in hass.services.registrations}
    assert SERVICE_MWAN3_GET_CONFIG in registered
    assert SERVICE_MWAN3_GET_STATUS in registered
    assert SERVICE_MWAN3_SET_CONFIG in registered
    assert SERVICE_MWAN3_SET_INTERFACE in registered


async def test_register_services_removes_mwan3_services_when_feature_is_disabled() -> None:
    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_MWAN3]})
    hass = DummyHass([entry])
    async_setup_services(hass)
    assert hass.services.has_service(DOMAIN, SERVICE_MWAN3_GET_CONFIG)

    entry.data[CONF_ENABLED_FEATURES] = []
    async_setup_services(hass)

    assert not hass.services.has_service(DOMAIN, SERVICE_MWAN3_GET_CONFIG)
    assert not hass.services.has_service(DOMAIN, SERVICE_MWAN3_GET_STATUS)
    assert not hass.services.has_service(DOMAIN, SERVICE_MWAN3_SET_CONFIG)
    assert not hass.services.has_service(DOMAIN, SERVICE_MWAN3_SET_INTERFACE)


async def test_mwan3_service_handlers_call_hub_methods() -> None:
    calls: list[tuple[str, Any]] = []

    class Hub:
        device_mac = "00:11:22:33:44:55"

        def feature_enabled(self, feature: str) -> bool:
            return feature == FEATURE_MWAN3

        async def get_mwan3_config(self) -> dict[str, Any]:
            calls.append(("get_config", None))
            return {"mode": 1}

        async def get_mwan3_status(self) -> dict[str, Any]:
            calls.append(("get_status", None))
            return {"interfaces": []}

        async def set_mwan3_config(self, config: dict[str, Any]) -> None:
            calls.append(("set_config", config))

        async def set_mwan3_interface(self, interface: dict[str, Any]) -> None:
            calls.append(("set_interface", interface))

    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_MWAN3]})
    entry.runtime_data = Hub()
    hass = DummyHass([entry])
    async_setup_services(hass)

    assert await hass.services.handlers[SERVICE_MWAN3_GET_CONFIG](SimpleNamespace(data={})) == {
        "config": {"mode": 1}
    }
    assert await hass.services.handlers[SERVICE_MWAN3_GET_STATUS](SimpleNamespace(data={})) == {
        "status": {"interfaces": []}
    }
    await hass.services.handlers[SERVICE_MWAN3_SET_CONFIG](
        SimpleNamespace(data={ATTR_CONFIG: {"mode": 0, "interfaces": []}})
    )
    await hass.services.handlers[SERVICE_MWAN3_SET_INTERFACE](
        SimpleNamespace(data={ATTR_INTERFACE: {"interface": "wan", "enable_check": True}})
    )

    assert calls == [
        ("get_config", None),
        ("get_status", None),
        ("set_config", {"mode": 0, "interfaces": []}),
        ("set_interface", {"interface": "wan", "enable_check": True}),
    ]


async def test_register_services_records_kmwan_services_when_enabled() -> None:
    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_KMWAN]})
    hass = DummyHass([entry])

    async_setup_services(hass)

    registered = {service for service, _ in hass.services.registrations}
    assert SERVICE_KMWAN_GET_CONFIG in registered
    assert SERVICE_KMWAN_GET_STATUS in registered
    assert SERVICE_KMWAN_SET_CONFIG in registered
    assert SERVICE_KMWAN_SET_INTERFACE in registered
    assert SERVICE_KMWAN_SET_SENSITIVITY in registered


async def test_register_services_removes_kmwan_services_when_feature_is_disabled() -> None:
    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_KMWAN]})
    hass = DummyHass([entry])
    async_setup_services(hass)
    assert hass.services.has_service(DOMAIN, SERVICE_KMWAN_GET_CONFIG)

    entry.data[CONF_ENABLED_FEATURES] = []
    async_setup_services(hass)

    assert not hass.services.has_service(DOMAIN, SERVICE_KMWAN_GET_CONFIG)
    assert not hass.services.has_service(DOMAIN, SERVICE_KMWAN_GET_STATUS)
    assert not hass.services.has_service(DOMAIN, SERVICE_KMWAN_SET_CONFIG)
    assert not hass.services.has_service(DOMAIN, SERVICE_KMWAN_SET_INTERFACE)
    assert not hass.services.has_service(DOMAIN, SERVICE_KMWAN_SET_SENSITIVITY)


async def test_kmwan_service_handlers_call_hub_methods() -> None:
    calls: list[tuple[str, Any]] = []

    class Hub:
        device_mac = "00:11:22:33:44:55"

        def feature_enabled(self, feature: str) -> bool:
            return feature == FEATURE_KMWAN

        async def get_kmwan_config(self) -> dict[str, Any]:
            calls.append(("get_config", None))
            return {"mode": 1}

        async def get_kmwan_status(self) -> dict[str, Any]:
            calls.append(("get_status", None))
            return {"interfaces": []}

        async def set_kmwan_config(self, config: dict[str, Any]) -> None:
            calls.append(("set_config", config))

        async def set_kmwan_interface(self, interface: dict[str, Any]) -> None:
            calls.append(("set_interface", interface))

        async def set_kmwan_sensitivity(self, sensitivity: dict[str, Any]) -> None:
            calls.append(("set_sensitivity", sensitivity))

    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_KMWAN]})
    entry.runtime_data = Hub()
    hass = DummyHass([entry])
    async_setup_services(hass)

    assert await hass.services.handlers[SERVICE_KMWAN_GET_CONFIG](SimpleNamespace(data={})) == {
        "config": {"mode": 1}
    }
    assert await hass.services.handlers[SERVICE_KMWAN_GET_STATUS](SimpleNamespace(data={})) == {
        "status": {"interfaces": []}
    }
    await hass.services.handlers[SERVICE_KMWAN_SET_CONFIG](
        SimpleNamespace(data={ATTR_CONFIG: {"mode": 0, "interfaces": []}})
    )
    await hass.services.handlers[SERVICE_KMWAN_SET_INTERFACE](
        SimpleNamespace(data={ATTR_INTERFACE: {"interface": "wan", "enable_check": True}})
    )
    await hass.services.handlers[SERVICE_KMWAN_SET_SENSITIVITY](
        SimpleNamespace(data={ATTR_SENSITIVITY: {"level": "custom", "val": 5}})
    )

    assert calls == [
        ("get_config", None),
        ("get_status", None),
        ("set_config", {"mode": 0, "interfaces": []}),
        ("set_interface", {"interface": "wan", "enable_check": True}),
        ("set_sensitivity", {"level": "custom", "val": 5}),
    ]


async def test_register_services_records_firewall_services_when_enabled() -> None:
    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_FIREWALL]})
    hass = DummyHass([entry])

    async_setup_services(hass)

    registered = {service for service, _ in hass.services.registrations}
    assert SERVICE_ADD_FIREWALL_RULE in registered
    assert SERVICE_REMOVE_FIREWALL_RULE in registered
    assert SERVICE_ADD_PORT_FORWARD in registered
    assert SERVICE_REMOVE_PORT_FORWARD in registered
    assert SERVICE_SET_DMZ in registered


async def test_register_services_records_parental_control_services_when_enabled() -> None:
    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_PARENTAL_CONTROL]})
    hass = DummyHass([entry])

    async_setup_services(hass)

    registered = {service for service, _ in hass.services.registrations}
    assert SERVICE_PARENTAL_CONTROL_SET_TEMPORARY_OVERRIDE in registered
    assert SERVICE_PARENTAL_CONTROL_SET_FILTERING_MODE in registered
    assert SERVICE_PARENTAL_CONTROL_UPDATE_SIGNATURES in registered
    assert SERVICE_ACCESS_CONTROL_SET_MODE in registered
    assert SERVICE_ACCESS_CONTROL_SET_DEVICE_BLOCK in registered
    assert SERVICE_PARENTAL_CONTROL_SET_GROUP_SCHEDULES in registered


async def test_firewall_service_handlers_call_hub_methods() -> None:
    calls: list[tuple[str, Any]] = []

    class Hub:
        device_mac = "00:11:22:33:44:55"

        def feature_enabled(self, feature: str) -> bool:
            return feature == FEATURE_FIREWALL

        async def add_firewall_rule(self, params: dict[str, Any]) -> None:
            calls.append(("add_firewall_rule", params))

        async def remove_firewall_rule(
            self,
            rule_id: str | None = None,
            remove_all: bool = False,
        ) -> None:
            calls.append(("remove_firewall_rule", (rule_id, remove_all)))

        async def add_port_forward(self, params: dict[str, Any]) -> None:
            calls.append(("add_port_forward", params))

        async def remove_port_forward(
            self,
            rule_id: str | None = None,
            remove_all: bool = False,
        ) -> None:
            calls.append(("remove_port_forward", (rule_id, remove_all)))

        async def set_dmz_config(
            self,
            enabled: bool,
            dest_ip: str | None = None,
        ) -> None:
            calls.append(("set_dmz_config", (enabled, dest_ip)))

    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_FIREWALL]})
    entry.runtime_data = Hub()
    hass = DummyHass([entry])
    async_setup_services(hass)

    await hass.services.handlers[SERVICE_ADD_FIREWALL_RULE](
        SimpleNamespace(
            data={
                ATTR_NAME: "Allow SSH",
                ATTR_SRC: "wan",
                ATTR_PROTO: "tcp",
                ATTR_DEST: "lan",
                ATTR_DEST_PORT: "22",
                ATTR_ENABLED: True,
            }
        )
    )
    await hass.services.handlers[SERVICE_REMOVE_FIREWALL_RULE](
        SimpleNamespace(data={ATTR_RULE_ID: "rule-1"})
    )
    await hass.services.handlers[SERVICE_ADD_PORT_FORWARD](
        SimpleNamespace(
            data={
                ATTR_NAME: "Web",
                ATTR_SRC: "wan",
                ATTR_SRC_DPORT: "8443",
                ATTR_PROTO: "tcp",
                ATTR_DEST: "lan",
                ATTR_DEST_IP: "192.168.8.50",
                ATTR_DEST_PORT: "443",
            }
        )
    )
    await hass.services.handlers[SERVICE_REMOVE_PORT_FORWARD](
        SimpleNamespace(data={ATTR_REMOVE_ALL: True})
    )
    await hass.services.handlers[SERVICE_SET_DMZ](
        SimpleNamespace(data={ATTR_ENABLED: True, ATTR_DEST_IP: "192.168.8.50"})
    )

    assert calls == [
        (
            "add_firewall_rule",
            {
                ATTR_NAME: "Allow SSH",
                ATTR_SRC: "wan",
                ATTR_PROTO: "tcp",
                ATTR_DEST: "lan",
                ATTR_DEST_PORT: "22",
                ATTR_ENABLED: True,
            },
        ),
        ("remove_firewall_rule", ("rule-1", False)),
        (
            "add_port_forward",
            {
                ATTR_NAME: "Web",
                ATTR_SRC: "wan",
                ATTR_SRC_DPORT: "8443",
                ATTR_PROTO: "tcp",
                ATTR_DEST: "lan",
                ATTR_DEST_IP: "192.168.8.50",
                ATTR_DEST_PORT: "443",
            },
        ),
        ("remove_port_forward", (None, True)),
        ("set_dmz_config", (True, "192.168.8.50")),
    ]


async def test_parental_control_service_handlers_call_hub_methods() -> None:
    calls: list[tuple[str, Any]] = []

    class Hub:
        device_mac = "00:11:22:33:44:55"

        def feature_enabled(self, feature: str) -> bool:
            return feature == FEATURE_PARENTAL_CONTROL

        async def set_temporary_override(
            self,
            group_id: str,
            enable: bool,
            duration: str,
            rule_id: str,
        ) -> None:
            calls.append(("temporary_override", group_id, enable, duration, rule_id))

        async def set_parental_mode(self, mode: int) -> None:
            calls.append(("parental_mode", mode))

        async def update_parental_signatures(self) -> None:
            calls.append(("update_signatures", None))

        async def set_access_control_mode(self, mode: str) -> None:
            calls.append(("access_mode", mode))

        async def set_single_device_block(self, mac: str, block: bool) -> None:
            calls.append(("device_block", mac, block))

        async def set_group_schedules_enabled(
            self,
            group_id: str,
            enabled: bool,
        ) -> None:
            calls.append(("group_schedules", group_id, enabled))

    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_PARENTAL_CONTROL]})
    entry.runtime_data = Hub()
    hass = DummyHass([entry])
    async_setup_services(hass)

    await hass.services.handlers[SERVICE_PARENTAL_CONTROL_SET_TEMPORARY_OVERRIDE](
        SimpleNamespace(
            data={
                ATTR_GROUP_ID: "group1",
                ATTR_ENABLED: True,
                ATTR_RULE_ID: "drop",
            }
        )
    )
    await hass.services.handlers[SERVICE_PARENTAL_CONTROL_SET_FILTERING_MODE](
        SimpleNamespace(data={ATTR_MODE: 1})
    )
    await hass.services.handlers[SERVICE_PARENTAL_CONTROL_UPDATE_SIGNATURES](
        SimpleNamespace(data={})
    )
    await hass.services.handlers[SERVICE_ACCESS_CONTROL_SET_MODE](
        SimpleNamespace(data={ATTR_MODE: "black"})
    )
    await hass.services.handlers[SERVICE_ACCESS_CONTROL_SET_DEVICE_BLOCK](
        SimpleNamespace(data={ATTR_SRC_MAC: "aa:bb", ATTR_BLOCK: True})
    )
    await hass.services.handlers[SERVICE_PARENTAL_CONTROL_SET_GROUP_SCHEDULES](
        SimpleNamespace(data={ATTR_GROUP_ID: "group1", ATTR_ENABLED: False})
    )

    assert calls == [
        ("temporary_override", "group1", True, "", "drop"),
        ("parental_mode", 1),
        ("update_signatures", None),
        ("access_mode", "black"),
        ("device_block", "aa:bb", True),
        ("group_schedules", "group1", False),
    ]


async def test_register_services_skips_disabled_features() -> None:
    entry = DummyEntry(data={CONF_ENABLED_FEATURES: []})
    hass = DummyHass([entry])

    async_setup_services(hass)

    assert hass.services.has_service(DOMAIN, SERVICE_SET_FAN_TEMPERATURE)
    assert hass.services.has_service(DOMAIN, SERVICE_REFRESH_CLIENTS)
    core_services = {SERVICE_SET_FAN_TEMPERATURE, SERVICE_REFRESH_CLIENTS}
    assert [s for s, _ in hass.services.registrations if s not in core_services] == []


async def test_repeater_scan_action_passes_refresh_flags() -> None:
    calls: list[tuple[str, Any]] = []

    class Hub:
        device_mac = "00:11:22:33:44:55"

        def feature_enabled(self, feature: str) -> bool:
            return feature == FEATURE_REPEATER

        async def scan_wifi_networks(
            self,
            all_band: bool = False,
            dfs: bool = False,
            refresh: bool = False,
        ) -> list[Any]:
            calls.append(("scan", {"all_band": all_band, "dfs": dfs, "refresh": refresh}))
            return []

    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_REPEATER]})
    entry.runtime_data = Hub()
    hass = DummyHass([entry])
    async_setup_services(hass)

    response = await hass.services.handlers[SERVICE_SCAN_WIFI](
        SimpleNamespace(data={ATTR_ALL_BAND: True, ATTR_DFS: True, ATTR_REFRESH: True})
    )

    assert calls == [("scan", {"all_band": True, "dfs": True, "refresh": True})]
    assert response == {"networks": []}


async def test_repeater_connect_action_passes_secured_network_password() -> None:
    calls: list[tuple[str, Any]] = []

    class Hub:
        device_mac = "00:11:22:33:44:55"

        def feature_enabled(self, feature: str) -> bool:
            return feature == FEATURE_REPEATER

        async def connect_to_wifi(
            self,
            ssid: str,
            password: str | None = None,
            remember: bool = True,
            bssid: str | None = None,
        ) -> None:
            calls.append(
                (
                    "connect",
                    {
                        "ssid": ssid,
                        "password": password,
                        "remember": remember,
                        "bssid": bssid,
                    },
                )
            )

    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_REPEATER]})
    entry.runtime_data = Hub()
    hass = DummyHass([entry])
    async_setup_services(hass)

    await hass.services.handlers[SERVICE_CONNECT_WIFI](
        SimpleNamespace(
            data={
                ATTR_SSID: "SecuredNet",
                ATTR_PASSWORD: "secret-pass",
                ATTR_REMEMBER: False,
                ATTR_BSSID: "00:11:22:33:44:55",
            }
        )
    )

    assert calls == [
        (
            "connect",
            {
                "ssid": "SecuredNet",
                "password": "secret-pass",
                "remember": False,
                "bssid": "00:11:22:33:44:55",
            },
        )
    ]


async def test_register_services_does_not_register_repeater_when_not_enabled() -> None:
    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_SMS]})
    hass = DummyHass([entry])

    async_setup_services(hass)

    registered = {service for service, _ in hass.services.registrations}
    assert SERVICE_SCAN_WIFI not in registered
    assert SERVICE_CONNECT_WIFI not in registered
    assert SERVICE_DISCONNECT_WIFI not in registered
    assert SERVICE_GET_SAVED_NETWORKS not in registered
    assert SERVICE_REMOVE_SAVED_NETWORK not in registered


async def test_register_services_records_playground_service_when_enabled() -> None:
    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_PLAYGROUND]})
    hass = DummyHass([entry])

    async_setup_services(hass)

    registered = {service for service, _ in hass.services.registrations}
    assert SERVICE_PLAYGROUND in registered


async def test_register_services_removes_playground_service_when_disabled() -> None:
    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_PLAYGROUND]})
    hass = DummyHass([entry])
    async_setup_services(hass)
    assert hass.services.has_service(DOMAIN, SERVICE_PLAYGROUND)

    entry.data[CONF_ENABLED_FEATURES] = []
    async_setup_services(hass)

    assert not hass.services.has_service(DOMAIN, SERVICE_PLAYGROUND)


async def test_playground_service_handler_calls_hub_method() -> None:
    calls = []

    class Hub:
        device_mac = "00:11:22:33:44:55"

        def feature_enabled(self, feature: str) -> bool:
            return feature == FEATURE_PLAYGROUND

        async def custom_request(
            self,
            method: str,
            body: dict[str, Any] | list[Any] | None = None,
        ) -> dict[str, Any] | list[Any] | None:
            calls.append((method, body))
            return {"status": "ok"}

    entry = DummyEntry(data={CONF_ENABLED_FEATURES: [FEATURE_PLAYGROUND]})
    entry.runtime_data = Hub()
    hass = DummyHass([entry])
    async_setup_services(hass)

    response = await hass.services.handlers[SERVICE_PLAYGROUND](
        SimpleNamespace(data={ATTR_METHOD: "system/get_info", ATTR_BODY: {"test": 1}})
    )

    assert calls == [("system/get_info", {"test": 1})]
    assert response == {"status": "ok"}


async def test_refresh_clients_service_handler_calls_hub_methods() -> None:
    calls: list[tuple[str, Any]] = []

    class Hub:
        device_mac = "00:11:22:33:44:55"
        track_devices = True

        async def fetch_connected_devices(self) -> None:
            calls.append(("fetch_connected_devices", None))

        async def async_request_refresh(self) -> None:
            calls.append(("async_request_refresh", None))

    entry = DummyEntry()
    entry.runtime_data = Hub()
    hass = DummyHass([entry])
    async_setup_services(hass)

    await hass.services.handlers[SERVICE_REFRESH_CLIENTS](SimpleNamespace(data={}))

    assert calls == [
        ("fetch_connected_devices", None),
        ("async_request_refresh", None),
    ]


async def test_refresh_clients_service_reports_disabled_tracking() -> None:
    calls: list[str] = []

    class Hub:
        device_mac = "00:11:22:33:44:55"
        track_devices = False

        async def fetch_connected_devices(self) -> None:
            calls.append("fetch_connected_devices")

        async def async_request_refresh(self) -> None:
            calls.append("async_request_refresh")

    entry = DummyEntry()
    entry.runtime_data = Hub()
    hass = DummyHass([entry])
    async_setup_services(hass)

    with pytest.raises(ServiceValidationError) as err:
        await hass.services.handlers[SERVICE_REFRESH_CLIENTS](SimpleNamespace(data={}))

    assert err.value.translation_key == "device_tracking_disabled"
    assert calls == []


def _invoke_hass(features, hub=None):
    entry = DummyEntry(data={CONF_ENABLED_FEATURES: list(features)})
    entry.runtime_data = hub if hub is not None else _fake_hub()
    hass = DummyHass([entry])
    async_setup_services(hass)
    return hass, entry


def _fake_hub():
    from unittest.mock import AsyncMock, MagicMock

    hub = MagicMock()
    hub.device_mac = "00:11:22:33:44:55"
    hub.feature_enabled.return_value = True
    hub.router_api = SimpleNamespace()
    for name in (
        "fetch_connected_devices",
        "async_request_refresh",
        "get_mwan3_config",
        "get_mwan3_status",
        "set_mwan3_config",
        "set_mwan3_interface",
        "get_kmwan_config",
        "get_kmwan_status",
        "set_kmwan_config",
        "set_kmwan_interface",
        "set_kmwan_sensitivity",
        "custom_request",
        "send_sms",
        "fetch_sms_messages",
        "remove_sms",
        "scan_wifi_networks",
        "connect_to_wifi",
        "disconnect_wifi",
        "get_saved_networks",
        "get_saved_wifi_networks",
        "remove_saved_network",
        "remove_saved_wifi_network",
        "add_firewall_rule",
        "remove_firewall_rule",
        "get_firewall_rule_summaries",
        "add_port_forward",
        "remove_port_forward",
        "set_dmz_config",
        "get_mcu_battery_config",
        "set_mcu_battery_config",
        "get_mcu_oled_config",
        "set_mcu_oled_config",
        "set_temporary_override",
        "set_parental_control_filtering_mode",
        "set_parental_mode",
        "update_parental_signatures",
        "set_group_schedules_enabled",
        "set_access_control_mode",
        "set_single_device_block",
        "set_fan_temperature",
    ):
        setattr(hub, name, AsyncMock())
    hub.sms_messages = {}
    hub.saved_networks = []
    hub._firewall_rules = []
    hub._port_forwards = []
    return hub


async def test_mwan3_handlers_call_hub() -> None:
    hub = _fake_hub()
    hub.get_mwan3_config.return_value = {"a": 1}
    hub.get_mwan3_status.return_value = {"b": 2}
    hass, _ = _invoke_hass([FEATURE_MWAN3], hub)

    assert await hass.services.handlers[SERVICE_MWAN3_GET_CONFIG](SimpleNamespace(data={})) == {
        "config": {"a": 1}
    }
    assert await hass.services.handlers[SERVICE_MWAN3_GET_STATUS](SimpleNamespace(data={})) == {
        "status": {"b": 2}
    }

    await hass.services.handlers[SERVICE_MWAN3_SET_CONFIG](
        SimpleNamespace(data={ATTR_CONFIG: {"x": 1}})
    )
    hub.set_mwan3_config.assert_awaited_once_with({"x": 1})

    await hass.services.handlers[SERVICE_MWAN3_SET_INTERFACE](
        SimpleNamespace(data={ATTR_INTERFACE: {"name": "wan"}})
    )
    hub.set_mwan3_interface.assert_awaited_once_with({"name": "wan"})


async def test_kmwan_handlers_call_hub() -> None:
    hub = _fake_hub()
    hub.get_kmwan_config.return_value = {"a": 1}
    hub.get_kmwan_status.return_value = {"b": 2}
    hass, _ = _invoke_hass([FEATURE_KMWAN], hub)

    assert await hass.services.handlers[SERVICE_KMWAN_GET_CONFIG](SimpleNamespace(data={})) == {
        "config": {"a": 1}
    }
    assert await hass.services.handlers[SERVICE_KMWAN_GET_STATUS](SimpleNamespace(data={})) == {
        "status": {"b": 2}
    }

    await hass.services.handlers[SERVICE_KMWAN_SET_CONFIG](
        SimpleNamespace(data={ATTR_CONFIG: {"x": 1}})
    )
    hub.set_kmwan_config.assert_awaited_once_with({"x": 1})

    await hass.services.handlers[SERVICE_KMWAN_SET_INTERFACE](
        SimpleNamespace(data={ATTR_INTERFACE: {"name": "wan"}})
    )
    hub.set_kmwan_interface.assert_awaited_once_with({"name": "wan"})

    await hass.services.handlers[SERVICE_KMWAN_SET_SENSITIVITY](
        SimpleNamespace(data={ATTR_SENSITIVITY: {"mode": "high"}})
    )
    hub.set_kmwan_sensitivity.assert_awaited_once_with({"mode": "high"})


async def test_playground_returns_raw_response() -> None:
    hub = _fake_hub()
    hub.custom_request.return_value = {"result": 1}
    hass, _ = _invoke_hass([FEATURE_PLAYGROUND], hub)

    result = await hass.services.handlers[SERVICE_PLAYGROUND](
        SimpleNamespace(data={ATTR_METHOD: "system/get_info", ATTR_BODY: {}})
    )
    assert result == {"result": 1}


async def test_playground_wraps_non_dict_response() -> None:
    hub = _fake_hub()
    hub.custom_request.return_value = [1, 2]
    hass, _ = _invoke_hass([FEATURE_PLAYGROUND], hub)

    assert await hass.services.handlers[SERVICE_PLAYGROUND](
        SimpleNamespace(data={ATTR_METHOD: "x/y", ATTR_BODY: {}})
    ) == {"result": [1, 2]}


async def test_playground_reports_failure() -> None:
    hub = _fake_hub()
    hub.custom_request.return_value = None
    hass, _ = _invoke_hass([FEATURE_PLAYGROUND], hub)

    assert await hass.services.handlers[SERVICE_PLAYGROUND](
        SimpleNamespace(data={ATTR_METHOD: "x/y", ATTR_BODY: {}})
    ) == {"error": "API invocation failed"}


async def test_send_sms_accepts_the_documented_mac_field() -> None:
    hub = _fake_hub()
    hass, _ = _invoke_hass([FEATURE_SMS], hub)

    await hass.services.handlers[SERVICE_SEND_SMS](
        SimpleNamespace(data={"mac": "00:11:22:33:44:55", "recipient": "123", "text": "hi"})
    )
    hub.send_sms.assert_awaited_once_with("123", "hi")


def test_send_sms_registration_schema_accepts_mac() -> None:
    hass, _ = _invoke_hass([FEATURE_SMS])
    kwargs = next(k for s, k in hass.services.registrations if s == SERVICE_SEND_SMS)
    schema = kwargs["schema"]

    validated = schema({"mac": "00:11:22:33:44:55", "recipient": "1", "text": "t"})
    assert validated["mac"] == "00:11:22:33:44:55"


async def test_sms_handlers_call_hub() -> None:

    hub = _fake_hub()
    hub.sms_messages = {}
    hass, _ = _invoke_hass([FEATURE_SMS], hub)

    await hass.services.handlers[SERVICE_SEND_SMS](
        SimpleNamespace(data={"recipient": "123", "text": "hi"})
    )
    hub.send_sms.assert_awaited_once_with("123", "hi")

    await hass.services.handlers[SERVICE_REFRESH_SMS](SimpleNamespace(data={}))
    hub.fetch_sms_messages.assert_awaited_once()

    assert await hass.services.handlers[SERVICE_GET_SMS](SimpleNamespace(data={})) == {
        "messages": []
    }

    await hass.services.handlers[SERVICE_REMOVE_SMS](
        SimpleNamespace(data={"scope": 10, "message_id": "m1"})
    )
    hub.remove_sms.assert_awaited_once_with(scope=10, message_id="m1")


async def test_repeater_handlers_call_hub() -> None:
    hub = _fake_hub()
    hub.get_saved_wifi_networks.return_value = [{"ssid": "a"}]
    hass, _ = _invoke_hass([FEATURE_REPEATER], hub)

    await hass.services.handlers[SERVICE_SCAN_WIFI](SimpleNamespace(data={ATTR_REFRESH: True}))
    hub.scan_wifi_networks.assert_awaited_once_with(all_band=False, dfs=False, refresh=True)

    await hass.services.handlers[SERVICE_CONNECT_WIFI](
        SimpleNamespace(data={ATTR_SSID: "a", ATTR_PASSWORD: "p", ATTR_REMEMBER: True})
    )
    hub.connect_to_wifi.assert_awaited_once()

    await hass.services.handlers[SERVICE_DISCONNECT_WIFI](SimpleNamespace(data={}))
    hub.disconnect_wifi.assert_awaited_once()

    saved = await hass.services.handlers[SERVICE_GET_SAVED_NETWORKS](SimpleNamespace(data={}))
    assert saved["networks"][0]["ssid"] == "a"
    assert "bssid" in saved["networks"][0]

    await hass.services.handlers[SERVICE_REMOVE_SAVED_NETWORK](
        SimpleNamespace(data={ATTR_SSID: "a"})
    )
    hub.remove_saved_wifi_network.assert_awaited_once_with("a")


async def test_fan_and_refresh_handlers() -> None:
    hub = _fake_hub()
    hass, _ = _invoke_hass([], hub)

    await hass.services.handlers[SERVICE_SET_FAN_TEMPERATURE](
        SimpleNamespace(data={"temperature": 80})
    )
    hub.set_fan_temperature.assert_awaited_once_with(80)

    await hass.services.handlers[SERVICE_REFRESH_CLIENTS](SimpleNamespace(data={}))
    hub.fetch_connected_devices.assert_awaited_once()


async def test_service_rejects_unknown_router_mac() -> None:
    import pytest
    from homeassistant.exceptions import ServiceValidationError

    hub = _fake_hub()
    hass, _ = _invoke_hass([], hub)

    with pytest.raises(ServiceValidationError):
        await hass.services.handlers[SERVICE_REFRESH_CLIENTS](
            SimpleNamespace(data={"mac": "aa:bb:cc:dd:ee:ff"})
        )


async def test_mcu_battery_handlers() -> None:
    from custom_components.glinet_router.const import (
        ATTR_CAPACITY,
        ATTR_CAPACITY_ENABLED,
        ATTR_TEMP_HIGH,
        ATTR_TEMP_HIGH_ENABLED,
        ATTR_TEMP_LOW,
        ATTR_TEMP_LOW_ENABLED,
        FEATURE_MCU_BATTERY,
        SERVICE_GET_MCU_BATTERY_CONFIG,
        SERVICE_SET_MCU_BATTERY_CONFIG,
    )

    hub = _fake_hub()
    hub.get_mcu_battery_config.return_value = {"capacity": 1}
    hass, _ = _invoke_hass([FEATURE_MCU_BATTERY], hub)

    assert await hass.services.handlers[SERVICE_GET_MCU_BATTERY_CONFIG](
        SimpleNamespace(data={})
    ) == {"config": {"capacity": 1}}

    await hass.services.handlers[SERVICE_SET_MCU_BATTERY_CONFIG](
        SimpleNamespace(
            data={
                ATTR_CAPACITY_ENABLED: True,
                ATTR_CAPACITY: 90,
                ATTR_TEMP_HIGH_ENABLED: True,
                ATTR_TEMP_HIGH: 45,
                ATTR_TEMP_LOW_ENABLED: False,
                ATTR_TEMP_LOW: -10,
            }
        )
    )
    config = hub.set_mcu_battery_config.await_args.args[0]
    assert config["capacity"] == {"enable": True, "value": 90}
    assert config["temp_low"] == {"enable": False, "value": -10}


async def test_mcu_oled_handlers() -> None:
    from custom_components.glinet_router.const import (
        ATTR_MAIN,
        ATTR_WIFI_2G,
        FEATURE_MCU_OLED,
        SERVICE_GET_MCU_OLED_CONFIG,
        SERVICE_SET_MCU_OLED_CONFIG,
    )

    hub = _fake_hub()
    hub.get_mcu_oled_config.return_value = {"main": "wifi"}
    hass, _ = _invoke_hass([FEATURE_MCU_OLED], hub)

    assert await hass.services.handlers[SERVICE_GET_MCU_OLED_CONFIG](SimpleNamespace(data={})) == {
        "config": {"main": "wifi"}
    }

    await hass.services.handlers[SERVICE_SET_MCU_OLED_CONFIG](
        SimpleNamespace(data={ATTR_MAIN: "wifi", ATTR_WIFI_2G: True})
    )
    hub.set_mcu_oled_config.assert_awaited_once_with({ATTR_MAIN: "wifi", ATTR_WIFI_2G: True})


async def test_firewall_and_port_forward_handlers() -> None:
    hub = _fake_hub()
    hub.get_firewall_rule_summaries.return_value = [{"id": 1}]
    hass, _ = _invoke_hass([FEATURE_FIREWALL], hub)

    await hass.services.handlers[SERVICE_ADD_FIREWALL_RULE](
        SimpleNamespace(data={ATTR_NAME: "rule", ATTR_SRC: "x"})
    )
    hub.add_firewall_rule.assert_awaited_once()

    await hass.services.handlers[SERVICE_REMOVE_FIREWALL_RULE](
        SimpleNamespace(data={ATTR_RULE_ID: "1"})
    )
    hub.remove_firewall_rule.assert_awaited_once_with(rule_id="1")

    await hass.services.handlers[SERVICE_ADD_PORT_FORWARD](
        SimpleNamespace(
            data={
                ATTR_NAME: "pf",
                ATTR_DEST: "1.2.3.4",
                ATTR_DEST_PORT: 80,
                ATTR_PROTO: "tcp",
                ATTR_SRC_DPORT: 8080,
            }
        )
    )
    hub.add_port_forward.assert_awaited_once()

    await hass.services.handlers[SERVICE_REMOVE_PORT_FORWARD](
        SimpleNamespace(data={ATTR_RULE_ID: "2"})
    )
    hub.remove_port_forward.assert_awaited_once_with(rule_id="2", remove_all=False)

    await hass.services.handlers[SERVICE_SET_DMZ](
        SimpleNamespace(data={ATTR_ENABLED: True, ATTR_DEST_IP: "1.2.3.4"})
    )
    hub.set_dmz_config.assert_awaited_once_with(enabled=True, dest_ip="1.2.3.4")


async def test_parental_handlers() -> None:
    from custom_components.glinet_router.const import (
        ATTR_GROUP_ID,
        SERVICE_PARENTAL_CONTROL_SET_FILTERING_MODE,
    )

    hub = _fake_hub()
    hass, _ = _invoke_hass([FEATURE_PARENTAL_CONTROL], hub)

    await hass.services.handlers[SERVICE_PARENTAL_CONTROL_SET_FILTERING_MODE](
        SimpleNamespace(data={ATTR_MODE: "black"})
    )
    hub.set_parental_mode.assert_awaited_once_with("black")

    await hass.services.handlers[SERVICE_PARENTAL_CONTROL_UPDATE_SIGNATURES](
        SimpleNamespace(data={})
    )
    hub.update_parental_signatures.assert_awaited_once()

    await hass.services.handlers[SERVICE_PARENTAL_CONTROL_SET_TEMPORARY_OVERRIDE](
        SimpleNamespace(data={ATTR_GROUP_ID: "g1", ATTR_ENABLED: False, "rule_id": "r1"})
    )
    hub.set_temporary_override.assert_awaited_once()

    await hass.services.handlers[SERVICE_PARENTAL_CONTROL_SET_GROUP_SCHEDULES](
        SimpleNamespace(data={ATTR_GROUP_ID: "g1", ATTR_ENABLED: True})
    )
    hub.set_group_schedules_enabled.assert_awaited_once_with("g1", True)


async def test_access_control_handlers() -> None:
    from custom_components.glinet_router.const import ATTR_SRC_MAC

    hub = _fake_hub()
    hass, _ = _invoke_hass([FEATURE_PARENTAL_CONTROL], hub)

    await hass.services.handlers[SERVICE_ACCESS_CONTROL_SET_MODE](
        SimpleNamespace(data={ATTR_MODE: "white"})
    )
    hub.set_access_control_mode.assert_awaited_once_with("white")

    await hass.services.handlers[SERVICE_ACCESS_CONTROL_SET_DEVICE_BLOCK](
        SimpleNamespace(data={ATTR_SRC_MAC: "aa:bb", ATTR_BLOCK: True})
    )
    hub.set_single_device_block.assert_awaited_once_with("aa:bb", True)
