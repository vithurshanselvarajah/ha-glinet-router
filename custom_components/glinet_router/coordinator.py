from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, TypeVar, cast, override

from aiohttp import ClientError
from homeassistant.components.device_tracker.const import (
    CONF_CONSIDER_HOME,
    DEFAULT_CONSIDER_HOME,
)
from homeassistant.components.device_tracker.const import DOMAIN as TRACKER_DOMAIN
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_USERNAME,
)
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    HomeAssistantError,
)
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo, format_mac
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util.dt import utcnow

from .api import (
    APIClientError,
    GLinetApiClient,
    NonZeroResponse,
    TailscaleConnection,
    TokenError,
)
from .api.const import FIRMWARE_4_9
from .api.exceptions import AuthenticationError
from .api.models import RouterStatus
from .api.utils import decode_firmware_version
from .const import (
    API_PATH,
    CELLULAR_RAT_SENSOR_KEYS,
    CONF_ADD_ALL_DEVICES,
    CONF_CLEANUP_DEVICES,
    CONF_ENABLED_FEATURES,
    CONF_PARALLEL_REQUESTS,
    CONF_SCAN_INTERVAL,
    CONF_TRACK_DEVICES,
    CONF_UNKNOWN_DEVICES_FILTER_MANUAL,
    CONF_UNKNOWN_DEVICES_FILTER_MODE,
    CONF_UNKNOWN_DEVICES_FILTER_SELECT,
    CONF_VERIFY_SSL,
    CONF_WAN_STATUS_MONITORS,
    DEFAULT_PARALLEL_REQUESTS,
    DEFAULT_TRACK_DEVICES,
    DEFAULT_USERNAME,
    DOMAIN,
    FEATURE_ADGUARD,
    FEATURE_CELLULAR,
    FEATURE_FIREWALL,
    FEATURE_MCU_BATTERY,
    FEATURE_MCU_OLED,
    FEATURE_OPTIONS,
    FEATURE_OVPN_CLIENT,
    FEATURE_OVPN_SERVER,
    FEATURE_PARENTAL_CONTROL,
    FEATURE_REPEATER,
    FEATURE_SMS,
    FEATURE_TAILSCALE,
    FEATURE_WG_CLIENT,
    FEATURE_WG_SERVER,
    FEATURE_ZEROTIER,
    LEGACY_CELLULAR_SENSOR_KEYS,
    SUPERSEDED_CELLULAR_SENSOR_KEYS,
)
from .coordinator_helpers import (
    _FIRMWARE_INFO_ALIASES,
    EntityCleanupRule,
    _extract_access_macs,
    _merge_cells_by_rat,
    _merge_modem_lists,
    _modem_key,
    _normalise_traffic_config,
    _present_cellular_rats,
    _resolve_access_mode,
    _select_sms_modem,
    _sms_status_is_read,
)
from .models import (
    AdGuardStatus,
    ClientDeviceInfo,
    FanStatus,
    OpenVpnClient,
    OpenVpnServerStatus,
    ParentalGroup,
    ParentalStatus,
    RepeaterState,
    RepeaterStatus,
    ScannedNetwork,
    SmsMessage,
    VpnTunnel,
    WifiInterface,
    WireGuardClient,
    WireGuardServerStatus,
    ZeroTierStatus,
    _coerce_online,
    is_wg_peer_online,
)
from .utils import compute_mac_offset, get_first_int, pick_first

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_registry import RegistryEntry

    from .types import GLinetConfigEntry

_LOGGER = logging.getLogger(__name__)
DEFAULT_SCAN_INTERVAL = 30
T = TypeVar("T")


class GLinetHub(DataUpdateCoordinator[None]):
    config_entry: GLinetConfigEntry

    def __init__(self, hass: HomeAssistant, entry: GLinetConfigEntry) -> None:
        settings = dict(entry.data) | dict(entry.options)
        scan_seconds = int(settings.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=scan_seconds),
        )
        self._entry = entry
        self._options = dict(entry.options)
        self._settings = dict(entry.data) | dict(entry.options)
        self._host: str = self._settings[CONF_HOST]
        self._api: GLinetApiClient | None = None

        self._factory_mac = "UNKNOWN"
        self._model = "UNKNOWN"
        self._sw_version = "UNKNOWN"
        self._serial_number = "UNKNOWN"

        self._devices: dict[str, ClientDeviceInfo] = {}
        self._all_connected_clients: dict[str, dict[str, Any]] = {}
        self._all_clients_raw: list[dict[str, Any]] = []
        self._wifi_ifaces: dict[str, WifiInterface] = {}
        self._wifi_supported: bool = True
        self._system_status: RouterStatus | None = None
        self._kmwan_status: dict[str, Any] = {}
        self._cellular_status: Any = {}
        self._modems: dict[str, dict[str, Any]] = {}
        self._cached_modem_info: dict[str, Any] | None = None
        self._default_modem_bus: str | None = None
        self._default_modem_slot: int | str | None = None
        self._slot_configs: dict[str, dict[str, Any]] = {}
        self._traffic_sim_data: dict[int, dict[str, Any]] = {}
        self._traffic_config_save_to_flash: bool | None = None
        self._entity_cleanup_rules: list[EntityCleanupRule] = []
        self._cellular_rats_seen: set[str] = set()
        self._cellular_rats_missing: dict[str, int] = {}
        self._removed_cellular_rat_keys: set[str] = set()
        self._wireguard_clients: dict[int, WireGuardClient] = {}
        self._wireguard_connections: list[WireGuardClient] | None = None
        self._vpn_tunnels: dict[int, VpnTunnel] = {}
        self._vpn_tunnel_connections: list[VpnTunnel] | None = None
        self._tailscale_config: dict[str, Any] = {}
        self._tailscale_connection: bool | None = None
        self._sms_messages: dict[str, SmsMessage] = {}
        self._repeater_status: RepeaterStatus | None = None
        self._repeater_config: dict[str, Any] = {}
        self._scanned_networks: list[ScannedNetwork] = []
        self._last_wifi_scan: datetime | None = None
        self._saved_networks: list[dict[str, Any]] = []
        self._fan_status: FanStatus | None = None
        self._wg_server_status: dict[str, Any] = {}
        self._wg_server_peers: list[dict[str, Any]] = []
        self._ovpn_clients: dict[str, OpenVpnClient] = {}
        self._ovpn_connections: list[OpenVpnClient] | None = None
        self._ovpn_server_status: dict[str, Any] = {}
        self._ovpn_server_users: list[dict[str, Any]] = []
        self._ovpn_raw_clients: dict[str, dict[str, Any]] = {}
        self._ovpn_client_status: dict[str, Any] = {}
        self._upgrade_info: dict[str, Any] = {}
        self._upgrade_config: dict[str, Any] = {}
        self._upgrade_status: dict[str, Any] = {}
        self._last_upgrade_check: datetime | None = None
        self._zerotier_status: ZeroTierStatus | None = None
        self._led_enabled: bool | None = None
        self._adguard_status: AdGuardStatus | None = None
        self._firewall_rules: list[dict[str, Any]] = []
        self._mcu_battery_config: dict[str, Any] = {}
        self._mcu_oled_config: dict[str, Any] = {}
        self._dmz_config: dict[str, Any] = {}
        self._port_forwards: list[dict[str, Any]] = []
        self._wan_access: dict[str, Any] = {}
        self._zone_list: dict[str, Any] = {}
        self._access_control_config: dict[str, Any] = {}
        self._access_control_mode: str = "black"
        self._black_mac: list[str] = []
        self._white_mac: list[str] = []
        self._parental_status: ParentalStatus = ParentalStatus()

        self._late_init_complete = False
        self._connect_error = False
        self._token_error = False
        self._unreachable = False

    @override
    async def _async_update_data(self) -> None:
        self._unreachable = False
        try:
            await self.fetch_all_data()
            await self._async_cleanup_stale_devices()
        except ConfigEntryAuthFailed:
            raise
        except Exception as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="api_communication_error",
                translation_placeholders={"error": str(err)},
            ) from err
        if self._unreachable:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="router_unreachable",
                translation_placeholders={"host": self._host},
            )

    @property
    def enabled_features(self) -> set[str]:
        return set(self._settings.get(CONF_ENABLED_FEATURES, FEATURE_OPTIONS))

    def feature_enabled(self, feature: str) -> bool:
        return feature in self.enabled_features

    @property
    def track_devices(self) -> bool:
        return bool(self._settings.get(CONF_TRACK_DEVICES, DEFAULT_TRACK_DEVICES))

    @property
    def parallel_requests(self) -> bool:
        return bool(self._settings.get(CONF_PARALLEL_REQUESTS, DEFAULT_PARALLEL_REQUESTS))

    @staticmethod
    def _extract_mac_from_entry(entry: RegistryEntry) -> str | None:
        if entry.domain == TRACKER_DOMAIN:
            return entry.unique_id
        if entry.unique_id.startswith("uid/client/"):
            parts = entry.unique_id.split("/")
            if len(parts) >= 4 and parts[2]:
                return parts[2]
        return None

    @staticmethod
    def _is_client_entity(entry: RegistryEntry) -> bool:
        """True for the per-client entities this entry created for a tracker.

        Trackers are always ours, but a tracked client often belongs to another
        integration (the phone app, ESPHome). Only the entities this entry owns
        may be removed when tracking is turned off; the client device itself is
        left to the integration that brought it in.
        """
        if entry.domain == TRACKER_DOMAIN:
            return True
        return GLinetHub._extract_mac_from_entry(entry) is not None

    def _async_purge_client_entities(self) -> None:
        """Remove every per-client entity this entry created.

        Used when device tracking is switched off. The clients stay in the
        device registry when another integration owns them, so re-enabling
        tracking recreates the entities against the same devices.
        """
        entity_registry = er.async_get(self.hass)
        device_registry = dr.async_get(self.hass)
        entries = er.async_entries_for_config_entry(entity_registry, self._entry.entry_id)
        seen_devices: set[str] = set()
        for entry in entries:
            if not self._is_client_entity(entry):
                continue
            mac = self._extract_mac_from_entry(entry)
            _LOGGER.debug(
                "Removing entity %s (device tracking disabled)",
                entry.entity_id,
            )
            entity_registry.async_remove(entry.entity_id)
            if mac is None:
                continue
            device = device_registry.async_get_device_by_connection(
                (CONNECTION_NETWORK_MAC, format_mac(mac)),
                self._entry.entry_id,
            )
            if device is None or device.id in seen_devices or len(device.config_entries) > 1:
                continue
            seen_devices.add(device.id)
            _LOGGER.debug(
                "Removing tracked client %s (device tracking disabled)",
                device.name or mac,
            )
            device_registry.async_remove_device(device.id)
        self._devices = {}
        self._all_connected_clients = {}
        self._all_clients_raw = []

    def _wan_status_entity_selected(self, unique_id: str) -> bool:
        prefix = f"uid/{self.device_mac}/"

        cellular_ip_map = {
            f"{prefix}cellular_ipv4": "modem_0001:ipv4",
            f"{prefix}cellular_ipv6": "modem_0001:ipv6",
        }
        if unique_id in cellular_ip_map:
            monitors = self.wan_status_monitors
            if monitors is None:
                return True
            return cellular_ip_map[unique_id] in monitors

        wan_prefix = f"{prefix}wan_status_"
        if not unique_id.startswith(wan_prefix):
            return True

        monitors = self.wan_status_monitors
        if monitors is None:
            return True

        selected_parts = []
        for monitor in monitors:
            interface, separator, protocol = monitor.partition(":")
            if separator and protocol in {"ipv4", "ipv6"} and interface:
                selected_parts.append((interface, protocol))

        suffix = unique_id.removeprefix(wan_prefix)
        return any(
            suffix == interface or suffix == f"{interface}_{protocol}"
            for interface, protocol in selected_parts
        )

    def _is_legacy_cellular_signal_sensor(self, unique_id: str) -> bool:
        prefix = f"uid/{self.device_mac}/"
        if not unique_id.startswith(prefix):
            return False
        suffix = unique_id.removeprefix(prefix)
        return suffix in LEGACY_CELLULAR_SENSOR_KEYS

    def _is_superseded_cellular_sensor(self, unique_id: str) -> bool:
        prefix = f"uid/{self.device_mac}/"
        if not unique_id.startswith(prefix):
            return False
        return unique_id.removeprefix(prefix) in SUPERSEDED_CELLULAR_SENSOR_KEYS

    @staticmethod
    def _restored_tracker_name(
        entry: RegistryEntry,
        device_registry: dr.DeviceRegistry,
    ) -> str | None:
        """Return the name to seed a tracker restored from the registry.

        Trackers no longer carry their own name: it lives on the device the
        tracker is attached to, so ``original_name`` is empty for entries
        created since. Entries created before that still have one.
        """
        if entry.original_name:
            return entry.original_name
        if not entry.device_id:
            return None
        device = device_registry.async_get(entry.device_id)
        if device is None:
            return None
        return device.name_by_user or device.name

    async def async_initialize_hub(self) -> None:
        if not self._late_init_complete:
            await self._async_load_router_info()

        entity_registry = er.async_get(self.hass)
        track_entries: list[RegistryEntry] = er.async_entries_for_config_entry(
            entity_registry, self._entry.entry_id
        )

        feature_map = {
            FEATURE_CELLULAR: ["cellular_"],
            FEATURE_SMS: ["sms_messages", "unread_messages"],
            FEATURE_REPEATER: [
                "repeater_",
                "wifi_network",
                "scan_wifi",
                "disconnect_repeater",
            ],
            FEATURE_TAILSCALE: ["tailscale"],
            FEATURE_WG_CLIENT: [
                "wireguard_client",
                "vpn_client",
                "wg_client",
                "vpn_tunnel/wg",
                "vpn_tunnel/unknown",
            ],
            FEATURE_WG_SERVER: [
                "wg_server",
            ],
            FEATURE_OVPN_CLIENT: [
                "ovpn_client",
                "vpn_tunnel/ovpn",
                "vpn_tunnel/unknown",
            ],
            FEATURE_OVPN_SERVER: [
                "ovpn_server",
            ],
            FEATURE_ADGUARD: [
                "adguard",
            ],
            FEATURE_ZEROTIER: [
                "zerotier",
            ],
            FEATURE_FIREWALL: [
                "firewall",
                "dmz",
                "port_forwards",
                "wan_access",
            ],
            FEATURE_MCU_BATTERY: [
                "battery",
                "mcu_battery",
            ],
            FEATURE_MCU_OLED: [
                "oled",
                "mcu_oled",
            ],
            FEATURE_PARENTAL_CONTROL: [
                "parental_control",
                "access_control",
                "black_white_list",
                "black_white",
                "internet_access",
            ],
        }

        if not self.track_devices:
            self._async_purge_client_entities()
            track_entries = [entry for entry in track_entries if not self._is_client_entity(entry)]

        for entry in track_entries:
            removed = False
            for feature, keywords in feature_map.items():
                if not self.feature_enabled(feature):
                    if any(k in entry.unique_id for k in keywords):
                        _LOGGER.debug(
                            "Removing orphan entity %s (feature %s disabled)",
                            entry.entity_id,
                            feature,
                        )
                        entity_registry.async_remove(entry.entity_id)
                        removed = True
                        break

            if not removed and not self._wan_status_entity_selected(entry.unique_id):
                _LOGGER.debug(
                    "Removing unselected WAN status entity %s",
                    entry.entity_id,
                )
                entity_registry.async_remove(entry.entity_id)
                removed = True

            if not removed and self._is_superseded_cellular_sensor(entry.unique_id):
                _LOGGER.debug(
                    "Removing superseded cellular sensor %s (split per radio access technology)",
                    entry.unique_id,
                )
                entity_registry.async_remove(entry.entity_id)
                removed = True

            if (
                not removed
                and self.is_firmware_4_9_or_above
                and self._is_legacy_cellular_signal_sensor(entry.unique_id)
            ):
                _LOGGER.debug(
                    "Removing legacy cellular signal sensor %s (firmware 4.9+)",
                    entry.unique_id,
                )
                entity_registry.async_remove(entry.entity_id)
                removed = True

            if not removed:
                mac = self._extract_mac_from_entry(entry)

                if mac:
                    dev_reg = dr.async_get(self.hass)
                    devices = dev_reg.async_get_devices(
                        connections={(CONNECTION_NETWORK_MAC, format_mac(mac))}
                    )
                    device = next(
                        (d for d in devices if d.config_entry_id == self._entry.entry_id),
                        None,
                    )
                    if not device or not any(
                        d.config_entry_id != self._entry.entry_id for d in devices
                    ):
                        if not self._unknown_device_allowed(mac):
                            _LOGGER.debug(
                                "Removing unknown device entity %s (discovery disabled)",
                                entry.entity_id,
                            )
                            entity_registry.async_remove(entry.entity_id)
                            if device:
                                _LOGGER.debug(
                                    "Removing unknown device %s (discovery disabled)",
                                    device.name or mac,
                                )
                                dev_reg.async_remove_device(device.id)
                            removed = True

            if removed:
                continue

            if entry.domain == TRACKER_DOMAIN:
                self._devices[entry.unique_id] = ClientDeviceInfo(
                    entry.unique_id,
                    self._restored_tracker_name(entry, dr.async_get(self.hass)),
                )
        self._register_periodic_cleanup()
        await self._async_cleanup_orphaned_sensor_entities()

    def _register_periodic_cleanup(self) -> None:
        on_unload = getattr(self._entry, "async_on_unload", None)
        if on_unload is None:
            return
        on_unload(
            async_track_time_interval(
                self.hass,
                self._periodic_cleanup_callback,
                timedelta(minutes=30),
            )
        )

    async def _periodic_cleanup_callback(self, _now: datetime) -> None:
        try:
            await self._async_cleanup_orphaned_sensor_entities()
        except APIClientError, ClientError, TimeoutError, OSError:
            _LOGGER.debug(
                "Periodic entity cleanup deferred: hub state unavailable",
                exc_info=True,
            )

    def _create_api_client(self) -> GLinetApiClient:
        session = async_get_clientsession(self.hass)
        verify_ssl = self._settings.get(CONF_VERIFY_SSL, False)
        return GLinetApiClient(
            base_url=f"{self._host}{API_PATH}", session=session, verify_ssl=verify_ssl
        )

    async def _async_load_router_info(self) -> None:
        try:
            self._api = self._create_api_client()
            await self._api.authenticate(
                self._settings.get(CONF_USERNAME, DEFAULT_USERNAME),
                self._settings[CONF_PASSWORD],
            )
            router_info = await self._invoke_api(self._api.system.get_info)
        except (ClientError, TimeoutError, OSError) as exc:
            raise ConfigEntryNotReady from exc
        except AuthenticationError as exc:
            raise ConfigEntryAuthFailed from exc

        if not router_info:
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN,
                translation_key="router_info_unavailable",
            )

        self._model = str(router_info.model or "UNKNOWN")
        self._sw_version = str(router_info.firmware_version or "UNKNOWN")
        self._factory_mac = str(router_info.mac or "UNKNOWN")
        self._serial_number = str(router_info.sn or "UNKNOWN")
        self._late_init_complete = True

    async def refresh_session_token(self) -> None:
        api = self.router_api
        attempts = 3
        for attempt in range(attempts):
            try:
                await api.authenticate(
                    self._settings.get(CONF_USERNAME, DEFAULT_USERNAME),
                    self._settings[CONF_PASSWORD],
                )
                _LOGGER.debug("GL.iNet router %s token was renewed", self._host)
                return
            except (AuthenticationError, TokenError, NonZeroResponse) as exc:
                if attempt < attempts - 1:
                    _LOGGER.debug(
                        "Attempt %d/%d: GL.iNet router %s failed to renew token: %s. Retrying...",
                        attempt + 1,
                        attempts,
                        self._host,
                        exc,
                    )
                    continue
                raise ConfigEntryAuthFailed from exc

    async def fetch_all_data(self) -> None:
        if not self.router_api.logged_in:
            try:
                await self.refresh_session_token()
            except ConfigEntryAuthFailed:
                raise
            except APIClientError, ClientError, TimeoutError, OSError:
                _LOGGER.debug(
                    "Proactive token refresh failed for %s; will retry during API calls",
                    self._host,
                )

        tasks: list[Awaitable[Any]] = [
            self.fetch_system_status(),
            self.fetch_kmwan_status(),
        ]
        if self.track_devices:
            tasks.append(self.fetch_connected_devices())
        else:
            self._devices = {}
            self._all_connected_clients = {}
            self._all_clients_raw = []
        tasks.extend([self.fetch_fan_status(), self.fetch_led_status()])
        if self._wifi_supported:
            tasks.append(self.fetch_wifi_interfaces())
        now = utcnow()
        run_upgrade_check = False
        last_upgrade_check = getattr(self, "_last_upgrade_check", None)
        if last_upgrade_check is None:
            run_upgrade_check = True
        else:
            try:
                if (now - last_upgrade_check).total_seconds() >= 86400:
                    run_upgrade_check = True
            except TypeError, AttributeError:
                run_upgrade_check = True
        if run_upgrade_check:
            tasks.append(self.fetch_upgrade_info())

        if self.feature_enabled(FEATURE_WG_CLIENT):
            tasks.append(self.fetch_wireguard_clients())
        else:
            self._wireguard_clients = {}
            self._wireguard_connections = None

        if self.feature_enabled(FEATURE_WG_SERVER):
            tasks.append(self.fetch_wg_server_status())
        else:
            self._wg_server_status = {}
            self._wg_server_peers = []

        if self.feature_enabled(FEATURE_OVPN_CLIENT):
            tasks.append(self.fetch_ovpn_clients())
        else:
            self._ovpn_clients = {}
            self._ovpn_connections = None

        if self.feature_enabled(FEATURE_WG_CLIENT) or self.feature_enabled(FEATURE_OVPN_CLIENT):
            tasks.append(self.fetch_vpn_tunnels())
        else:
            self._vpn_tunnels = {}
            self._vpn_tunnel_connections = None

        if self.feature_enabled(FEATURE_OVPN_SERVER):
            tasks.append(self.fetch_ovpn_server_status())
        else:
            self._ovpn_server_status = {}
            self._ovpn_server_users = []

        if self.feature_enabled(FEATURE_TAILSCALE):
            tasks.append(self.fetch_tailscale_state())
        else:
            self._tailscale_config = {}
            self._tailscale_connection = None

        if self.feature_enabled(FEATURE_ZEROTIER):
            tasks.append(self.fetch_zerotier_status())
        else:
            self._zerotier_status = None

        if self.feature_enabled(FEATURE_CELLULAR):
            tasks.append(self.fetch_cellular_status())
        else:
            self._cellular_status = {}
            self._modems = {}
            self._cached_modem_info = None
            self._default_modem_bus = None
            self._default_modem_slot = None
            self._traffic_sim_data = {}
            self._traffic_config_save_to_flash = None
            self._entity_cleanup_rules = []

        if self.feature_enabled(FEATURE_REPEATER):
            tasks.extend(
                [
                    self.fetch_repeater_status(),
                    self.fetch_repeater_config(),
                    self.fetch_saved_networks(),
                ]
            )
        else:
            self._repeater_status = None
            self._repeater_config = {}
            self._scanned_networks = []
            self._saved_networks = []
            self._last_wifi_scan = None

        if self.feature_enabled(FEATURE_ADGUARD):
            tasks.append(self.fetch_adguard_status())
        else:
            self._adguard_status = None

        if self.feature_enabled(FEATURE_FIREWALL):
            tasks.extend(
                [
                    self.fetch_firewall_rules(),
                    self.fetch_dmz_config(),
                    self.fetch_port_forwards(),
                    self.fetch_wan_access(),
                    self.fetch_zone_list(),
                ]
            )
        else:
            self._firewall_rules = []
            self._dmz_config = {}
            self._port_forwards = []
            self._wan_access = {}
            self._zone_list = {}

        if self.feature_enabled(FEATURE_PARENTAL_CONTROL):
            tasks.extend(
                [
                    self.fetch_parental_control_status(),
                    self.fetch_access_control_config(),
                ]
            )
        else:
            self._parental_status = ParentalStatus()
            self._access_control_config = {}
            self._access_control_mode = "black"
            self._black_mac = []
            self._white_mac = []

        if self.parallel_requests:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for result in results:
                if isinstance(result, ConfigEntryAuthFailed):
                    raise result
                if isinstance(result, Exception):
                    _LOGGER.debug(
                        "Parallel fetch raised: %s",
                        result,
                        exc_info=result,
                    )
        else:
            for task in tasks:
                await task

        if run_upgrade_check:
            self._last_upgrade_check = utcnow()

        if self.feature_enabled(FEATURE_SMS):
            await self.fetch_sms_messages()
        else:
            self._sms_messages = {}

    async def _invoke_api(
        self, api_callable: Callable[[], Awaitable[T]], *, action: str | None = None
    ) -> T | None:
        """Run a router call, recording connection problems.

        Pass ``action`` for anything the user triggered. A failed action is
        raised so Home Assistant reports it, while polling reads keep returning
        ``None`` and let the coordinator mark the entities unavailable.
        """
        try:
            if self._token_error or self._connect_error:
                await self.refresh_session_token()
            response = await api_callable()
        except (TimeoutError, ClientError, OSError) as err:
            if not self._connect_error:
                _LOGGER.info("GL.iNet router %s did not respond in time", self._host, exc_info=True)
            self._connect_error = True
            self._unreachable = True
            if action:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="action_no_response",
                    translation_placeholders={"host": self._host, "action": action},
                ) from err
            return None
        except (TokenError, AuthenticationError) as err:
            if not self._connect_error:
                _LOGGER.info(
                    "GL.iNet router %s rejected the token or access was denied; "
                    "a reauthentication will be attempted",
                    self._host,
                    exc_info=True,
                )
            self._connect_error = True
            self._token_error = True
            if action:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="action_credentials_rejected",
                    translation_placeholders={"host": self._host, "action": action},
                ) from err
            return None
        except NonZeroResponse as err:
            if not self._connect_error:
                _LOGGER.info(
                    "GL.iNet router %s returned a router error response",
                    self._host,
                    exc_info=True,
                )
            self._connect_error = True
            if action:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="action_router_error",
                    translation_placeholders={
                        "host": self._host,
                        "action": action,
                        "error": str(err),
                    },
                ) from err
            return None
        except ConfigEntryAuthFailed:
            raise
        except Exception as err:
            if not self._connect_error:
                _LOGGER.info(
                    "GL.iNet router %s returned an unexpected error",
                    self._host,
                    exc_info=True,
                )
            self._connect_error = True
            if action:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="action_failed",
                    translation_placeholders={
                        "host": self._host,
                        "action": action,
                        "error": str(err),
                    },
                ) from err
            return None

        if self._token_error:
            self._token_error = False
            _LOGGER.info("GL.iNet router %s token is valid again", self._host)
        if self._connect_error:
            self._connect_error = False
            _LOGGER.info("Reconnected to GL.iNet router %s", self._host)
        self._unreachable = False
        return response

    async def _invoke_optional_api(self, api_callable: Callable[[], Awaitable[T]]) -> T | None:
        try:
            return await api_callable()
        except TokenError, AuthenticationError:
            self._token_error = True
            return None
        except APIClientError, OSError, TimeoutError, ValueError, NonZeroResponse:
            _LOGGER.debug("Optional GL.iNet router API is unavailable", exc_info=True)
            return None

    async def reboot(self, delay: int = 0) -> None:
        await self._invoke_api(lambda: self.router_api.system.reboot(delay), action="reboot")

    async def fetch_system_status(self) -> None:
        response = await self._invoke_api(self.router_api.system.get_status)
        if response is not None:
            self._system_status = response

    async def fetch_kmwan_status(self) -> None:
        response = await self._invoke_optional_api(self.router_api.system.get_kmwan_status)
        self._kmwan_status = response or {}

    async def get_mwan3_config(self) -> dict[str, Any]:
        response = await self._invoke_optional_api(self.router_api.mwan3.get_config)
        return response or {}

    async def get_mwan3_status(self) -> dict[str, Any]:
        response = await self._invoke_optional_api(self.router_api.mwan3.get_status)
        return response or {}

    async def set_mwan3_config(self, config: dict[str, Any]) -> None:
        await self._invoke_api(
            lambda: self.router_api.mwan3.set_config(config), action="set mwan3 config"
        )
        await self.fetch_kmwan_status()

    async def set_mwan3_interface(self, interface: dict[str, Any]) -> None:
        await self._invoke_api(
            lambda: self.router_api.mwan3.set_interface(interface), action="set mwan3 interface"
        )
        await self.fetch_kmwan_status()

    async def get_kmwan_config(self) -> dict[str, Any]:
        response = await self._invoke_optional_api(self.router_api.kmwan.get_config)
        return response or {}

    async def get_kmwan_status(self) -> dict[str, Any]:
        response = await self._invoke_optional_api(self.router_api.kmwan.get_status)
        return response or {}

    async def set_kmwan_config(self, config: dict[str, Any]) -> None:
        await self._invoke_api(
            lambda: self.router_api.kmwan.set_config(config), action="set kmwan config"
        )
        await self.fetch_kmwan_status()

    async def set_kmwan_interface(self, interface: dict[str, Any]) -> None:
        await self._invoke_api(
            lambda: self.router_api.kmwan.set_interface(interface), action="set kmwan interface"
        )
        await self.fetch_kmwan_status()

    async def set_kmwan_sensitivity(self, sensitivity: dict[str, Any]) -> None:
        await self._invoke_api(
            lambda: self.router_api.kmwan.set_sensitivity(sensitivity),
            action="set kmwan sensitivity",
        )
        await self.fetch_kmwan_status()

    async def fetch_upgrade_info(self) -> None:
        if getattr(self, "_api", None) is None:
            self._upgrade_info = {}
            self._upgrade_config = {}
            self._upgrade_status = {}
            return
        info = await self._invoke_optional_api(self.router_api.upgrade.check_firmware_online)
        config = await self._invoke_optional_api(self.router_api.upgrade.get_config)
        status = await self._invoke_optional_api(self.router_api.upgrade.get_online_upgrade_status)
        self._upgrade_info = info or {}
        self._upgrade_config = config or {}
        self._upgrade_status = status or {}

    async def upgrade_firmware(self, keep_config: bool, keep_package: bool) -> None:
        params: dict[str, Any] = {
            "keep_config": keep_config,
            "keep_package": keep_package,
        }
        for key, aliases in _FIRMWARE_INFO_ALIASES.items():
            value = pick_first(self._upgrade_info, aliases)
            if value is not None:
                params[key] = value
        if "url" not in params or "id" not in params:
            raise ValueError("Firmware download URL is unavailable")
        await self._invoke_api(
            lambda: self.router_api.upgrade.upgrade_online(params), action="upgrade firmware"
        )
        await self.fetch_upgrade_info()

    async def fetch_firewall_rules(self) -> None:
        response = await self._invoke_optional_api(self.router_api.firewall.get_rule_list)
        self._firewall_rules = (response or {}).get("res") or []

    async def fetch_dmz_config(self) -> None:
        response = await self._invoke_optional_api(self.router_api.firewall.get_dmz)
        self._dmz_config = response or {}

    async def fetch_port_forwards(self) -> None:
        response = await self._invoke_optional_api(self.router_api.firewall.get_port_forward_list)
        self._port_forwards = (response or {}).get("res") or []

    async def fetch_wan_access(self) -> None:
        response = await self._invoke_optional_api(self.router_api.firewall.get_wan_access)
        self._wan_access = response or {}

    async def fetch_zone_list(self) -> None:
        response = await self._invoke_optional_api(self.router_api.firewall.get_zone_list)
        self._zone_list = response or {}

    async def add_firewall_rule(self, params: dict[str, Any]) -> None:
        await self._invoke_api(
            lambda: self.router_api.firewall.add_rule(params), action="add firewall rule"
        )
        await self.fetch_firewall_rules()

    async def remove_firewall_rule(self, rule_id: str) -> None:
        params = {"id": rule_id}
        await self._invoke_api(
            lambda: self.router_api.firewall.remove_rule(params), action="remove firewall rule"
        )
        await self.fetch_firewall_rules()

    async def get_firewall_rule_summaries(self) -> list[dict[str, str | None]]:
        await self.fetch_firewall_rules()
        return [
            {
                "id": str(rule.get("id")) if rule.get("id") is not None else None,
                "name": str(rule.get("name")) if rule.get("name") is not None else None,
            }
            for rule in self._firewall_rules
        ]

    async def add_port_forward(self, params: dict[str, Any]) -> None:
        await self._invoke_api(
            lambda: self.router_api.firewall.add_port_forward(params), action="add port forward"
        )
        await self.fetch_port_forwards()

    async def remove_port_forward(
        self,
        rule_id: str | None = None,
        remove_all: bool = False,
    ) -> None:
        params: dict[str, Any] = {}
        if remove_all:
            params["all"] = True
        elif rule_id:
            params["id"] = rule_id
        await self._invoke_api(
            lambda: self.router_api.firewall.remove_port_forward(params),
            action="remove port forward",
        )
        await self.fetch_port_forwards()

    async def set_dmz_config(self, enabled: bool, dest_ip: str | None = None) -> None:
        await self._invoke_api(
            lambda: self.router_api.firewall.set_dmz(enabled, dest_ip), action="set dmz config"
        )
        await self.fetch_dmz_config()

    async def set_wan_access(self, config: dict[str, Any]) -> None:
        await self._invoke_api(
            lambda: self.router_api.firewall.set_wan_access(config), action="set wan access"
        )
        await self.fetch_wan_access()

    async def get_mcu_battery_config(self) -> dict[str, Any]:
        response = await self._invoke_optional_api(self.router_api.mcu.get_battery_config)
        self._mcu_battery_config = response or {}
        return self._mcu_battery_config

    async def set_mcu_battery_config(self, config: dict[str, Any]) -> None:
        await self._invoke_api(
            lambda: self.router_api.mcu.set_battery_config(config), action="set mcu battery config"
        )
        await self.get_mcu_battery_config()

    async def get_mcu_oled_config(self) -> dict[str, Any]:
        response = await self._invoke_optional_api(self.router_api.mcu.get_oled_config)
        self._mcu_oled_config = response or {}
        return self._mcu_oled_config

    async def set_mcu_oled_config(self, screen_display: dict[str, Any]) -> None:
        current = await self.get_mcu_oled_config()
        current_display = current.get("screen_display")
        if not isinstance(current_display, dict):
            current_display = {}
        config = {"screen_display": current_display | screen_display}
        await self._invoke_api(
            lambda: self.router_api.mcu.set_oled_config(config), action="set mcu oled config"
        )
        await self.get_mcu_oled_config()

    async def fetch_access_control_config(self) -> None:
        response = await self._invoke_optional_api(self.router_api.black_white_list.get_config)
        self._access_control_config = response or {}
        self._access_control_mode = str(
            self._access_control_config.get("mode")
            or self._access_control_config.get("type")
            or "black"
        )
        self._black_mac = _extract_access_macs(
            self._access_control_config,
            "black",
            "black_mac",
        )
        self._white_mac = _extract_access_macs(
            self._access_control_config,
            "white",
            "white_mac",
        )

    async def fetch_parental_control_status(self) -> None:
        config = await self._invoke_optional_api(self.router_api.parental_control.get_config)
        status = await self._invoke_optional_api(self.router_api.parental_control.get_status)
        mode = await self._invoke_optional_api(self.router_api.parental_control.get_mode)
        self._parental_status = ParentalStatus.from_api_response(config, status, mode)

    async def set_parental_control_enabled(self, enabled: bool) -> None:
        await self._invoke_api(
            lambda: self.router_api.parental_control.set_config(enabled),
            action="set parental control enabled",
        )
        await self.fetch_parental_control_status()

    async def set_group_enabled(self, group_id: str, enabled: bool) -> None:
        group = self._parental_status.groups.get(group_id)
        params = group.with_updates(enable=enabled, enabled=enabled) if group else {}
        params.pop("id", None)
        await self._invoke_api(
            lambda: self.router_api.parental_control.set_group(group_id, **params),
            action="set group enabled",
        )
        await self.fetch_parental_control_status()

    async def set_temporary_override(
        self,
        group_id: str,
        enable: bool,
        duration: str,
        rule_id: str,
    ) -> None:
        await self._invoke_api(
            lambda: self.router_api.parental_control.set_brief(
                enable=enable,
                time=duration,
                rule_id=rule_id,
                group_id=group_id,
                manual_stop=False,
            ),
            action="set temporary override",
        )
        await self.fetch_parental_control_status()

    async def set_parental_mode(self, mode: int) -> None:
        await self._invoke_api(
            lambda: self.router_api.parental_control.set_mode(mode), action="set parental mode"
        )
        await self.fetch_parental_control_status()

    async def update_parental_signatures(self) -> None:
        await self._invoke_api(
            self.router_api.parental_control.update,
            action="update parental control signatures",
        )

    async def set_access_control_mode(self, mode: str) -> None:
        macs = self._white_mac if mode == "white" else self._black_mac
        await self._invoke_api(
            lambda: self.router_api.black_white_list.set_config(mode, macs),
            action="set access control mode",
        )
        await self.fetch_access_control_config()

    async def set_single_device_block(self, mac: str, block: bool) -> None:
        mode = self._access_control_mode
        is_black = _resolve_access_mode(mode) == "black"
        operate = "add" if (block if is_black else not block) else "del"
        await self._invoke_api(
            lambda: self.router_api.black_white_list.set_single_mac(
                mode,
                operate,
                mac.lower(),
            ),
            action="set single device block",
        )
        await self.fetch_access_control_config()

    async def set_group_schedules_enabled(self, group_id: str, enabled: bool) -> None:
        group = self._parental_status.groups.get(group_id)
        params = (
            group.with_updates(schedule_enable=enabled, schedules_enabled=enabled) if group else {}
        )
        params.pop("id", None)
        await self._invoke_api(
            lambda: self.router_api.parental_control.set_group(group_id, **params),
            action="set group schedules enabled",
        )
        await self.fetch_parental_control_status()

    async def assign_device_to_parental_group(
        self,
        mac: str,
        group_name_or_id: str | None,
    ) -> None:
        normalized_mac = mac.lower()
        target = self.parental_group_by_name_or_id(group_name_or_id)
        for group in self.parental_groups.values():
            group_macs = [item.lower() for item in group.macs]
            should_include = target is not None and group.id == target.id
            if should_include and normalized_mac not in group_macs:
                group_macs.append(normalized_mac)
            if not should_include and normalized_mac in group_macs:
                group_macs = [item for item in group_macs if item != normalized_mac]
            if group_macs != group.macs:
                params: dict[str, Any] = group.with_updates(mac=group_macs, macs=group_macs)
                params.pop("id", None)
                await self._invoke_api(
                    lambda group=group, params=params: self.router_api.parental_control.set_group(  # type: ignore[misc]
                        group.id,
                        **params,
                    ),
                    action="assign device to parental group",
                )
        await self.fetch_parental_control_status()

    async def fetch_connected_devices(self) -> None:
        new_device = False
        connected_devices = await self._invoke_api(self.router_api.clients.get_online)
        if connected_devices is None:
            return

        all_clients_raw = await self._invoke_api(self.router_api.clients.get_list)
        if isinstance(all_clients_raw, dict):
            self._all_clients_raw = list(all_clients_raw.get("clients", []))
        else:
            self._all_clients_raw = []

        self._all_connected_clients = connected_devices

        consider_home = int(
            self._settings.get(CONF_CONSIDER_HOME, DEFAULT_CONSIDER_HOME.total_seconds())
        )
        for device_mac, device in self._devices.items():
            device.apply_update(connected_devices.get(device_mac), consider_home)

        dev_reg = dr.async_get(self.hass)
        for device_mac, dev_info in connected_devices.items():
            if device_mac in self._devices:
                continue

            # Look the device up across every integration, not just this entry.
            # A device Home Assistant already knows (a smart plug, a camera hub)
            # should get router entities even when "Discover unknown devices" is
            # off; that option is about strangers, not about known hardware.
            existing_devices = dev_reg.async_get_devices(
                connections={(CONNECTION_NETWORK_MAC, format_mac(device_mac))}
            )
            existing_device = existing_devices[0] if existing_devices else None

            if not existing_device:
                if not self._unknown_device_allowed(device_mac):
                    continue
                device_is_known = False
            else:
                device_is_known = True

            new_device = True
            device = ClientDeviceInfo(device_mac)
            device.is_known = device_is_known
            device.apply_update(dev_info)
            self._devices[device_mac] = device

        async_dispatcher_send(self.hass, self.event_device_updated)
        if new_device:
            async_dispatcher_send(self.hass, self.event_device_added)

        await self._async_cleanup_stale_devices()

    async def _async_cleanup_stale_devices(self) -> None:
        cleanup_minutes = self._settings.get(CONF_CLEANUP_DEVICES, 0)
        if cleanup_minutes <= 0:
            return

        now = utcnow()
        stale_limit = timedelta(minutes=cleanup_minutes)
        to_remove = []

        for mac, device in self._devices.items():
            if not device.is_connected and (now - device.last_activity) > stale_limit:
                to_remove.append(mac)

        if not to_remove:
            return

        entity_registry = er.async_get(self.hass)
        device_registry = dr.async_get(self.hass)

        for mac in to_remove:
            _LOGGER.debug("Cleaning up stale discovered device %s", mac)
            device = self._devices.pop(mac)
            entities = er.async_entries_for_config_entry(entity_registry, self._entry.entry_id)
            for entry in entities:
                if entry.unique_id == mac or entry.unique_id.startswith(f"uid/client/{mac}/"):
                    entity_registry.async_remove(entry.entity_id)
            ha_device = device_registry.async_get_device_by_connection(
                (CONNECTION_NETWORK_MAC, format_mac(mac)),
                self._entry.entry_id,
            )
            if ha_device:
                device_registry.async_remove_device(ha_device.id)

    async def fetch_wifi_interfaces(self) -> None:
        try:
            if self._token_error or self._connect_error:
                await self.refresh_session_token()
            response = await self.router_api.wifi.get_interfaces()
        except ConfigEntryAuthFailed:
            raise
        except TokenError, AuthenticationError:
            if not self._connect_error:
                _LOGGER.info(
                    "GL.iNet router %s rejected the token or access was denied; "
                    "a reauthentication will be attempted",
                    self._host,
                    exc_info=True,
                )
            self._connect_error = True
            self._token_error = True
            return
        except NonZeroResponse as err:
            message = str(err)
            if "-32601" in message and "Method not found" in message:
                if self._wifi_supported:
                    _LOGGER.debug(
                        "GL.iNet router %s does not expose the wifi API; "
                        "skipping WiFi interface polls",
                        self._host,
                    )
                self._wifi_supported = False
                self._wifi_ifaces = {}
                return
            if not self._connect_error:
                _LOGGER.info(
                    "GL.iNet router %s returned a router error response",
                    self._host,
                    exc_info=True,
                )
            self._connect_error = True
            return
        except TimeoutError, ClientError, OSError:
            if not self._connect_error:
                _LOGGER.info("GL.iNet router %s did not respond in time", self._host, exc_info=True)
            self._connect_error = True
            self._unreachable = True
            return
        except Exception:
            if not self._connect_error:
                _LOGGER.info(
                    "GL.iNet router %s returned an unexpected error",
                    self._host,
                    exc_info=True,
                )
            self._connect_error = True
            return

        if self._token_error:
            self._token_error = False
            _LOGGER.info("GL.iNet router %s token is valid again", self._host)
        if self._connect_error:
            self._connect_error = False
            _LOGGER.info("Reconnected to GL.iNet router %s", self._host)
        self._unreachable = False

        if not response:
            return
        self._wifi_supported = True
        self._wifi_ifaces = {
            name: WifiInterface(
                name=name,
                enabled=iface.enabled,
                ssid=iface.ssid,
                guest=iface.guest,
                hidden=iface.hidden,
                encryption=iface.encryption or "UNKNOWN",
            )
            for name, iface in response.items()
        }

    async def set_wifi_interface_enabled(self, iface_name: str, enabled: bool) -> None:
        await self._invoke_api(
            lambda: self.router_api.wifi.set_interface_enabled(iface_name, enabled),
            action="set wifi interface enabled",
        )
        await self.fetch_wifi_interfaces()

    async def fetch_wireguard_clients(self) -> None:
        response = await self._invoke_api(self.router_api.wg_client.get_wireguard_clients)
        if response is None:
            return

        self._wireguard_clients = {
            int(config["peer_id"]): WireGuardClient(
                name=str(config["name"]),
                connected=False,
                group_id=int(config["group_id"]),
                peer_id=int(config["peer_id"]),
                tunnel_id=(
                    int(config["tunnel_id"]) if config.get("tunnel_id") is not None else None
                ),
            )
            for config in response
        }
        if not self._wireguard_clients:
            self._wireguard_connections = []
            return

        state_response = await self._invoke_api(self.router_api.wg_client.get_wireguard_state)
        if state_response is None:
            return

        self._wireguard_connections = []
        for config in state_response:
            if config.get("type") not in {None, "wireguard"}:
                continue
            peer_id = config.get("peer_id")
            if peer_id not in self._wireguard_clients:
                continue
            client = self._wireguard_clients[peer_id]
            client.tunnel_id = config.get("tunnel_id", client.tunnel_id)
            client.connected = config.get("status", 0) != 0 or bool(config.get("enabled", False))
            if client.connected:
                self._wireguard_connections.append(client)

    async def start_vpn_client(self, group_id: int, peer_id: int) -> None:
        await self._invoke_api(
            lambda: self.router_api.wg_client.start_wireguard_client(group_id, peer_id),
            action="start vpn client",
        )
        await self.fetch_wireguard_clients()

    async def stop_vpn_client(self, group_id: int, peer_id: int) -> None:
        await self._invoke_api(
            lambda: self.router_api.wg_client.stop_wireguard_client(group_id, peer_id),
            action="stop vpn client",
        )
        await self.fetch_wireguard_clients()

    def _dashboard_vpn_client(self) -> Any | None:
        api = getattr(self, "_api", None)
        if api is None:
            return None
        wg_client = getattr(api, "wg_client", None)
        if wg_client is None:
            return None
        return getattr(wg_client, "vpn_client", None)

    async def _is_dashboard_supported(self) -> bool:
        api = getattr(self, "_api", None)
        if api is None or self._dashboard_vpn_client() is None:
            return False
        try:
            return cast("bool", await api._is_firmware_at_least((4, 9, 0, 0)))
        except APIClientError, OSError, ValueError:
            return False

    async def fetch_vpn_tunnels(self) -> None:
        vpn_client = self._dashboard_vpn_client()
        if not await self._is_dashboard_supported() or vpn_client is None:
            self._vpn_tunnels = {}
            self._vpn_tunnel_connections = []
            return

        tunnel_response = await self._invoke_optional_api(vpn_client.get_tunnel)
        if not tunnel_response:
            self._vpn_tunnels = {}
            self._vpn_tunnel_connections = []
            return

        tunnels: dict[int, VpnTunnel] = {}
        defaults = tunnel_response.get("default_tunnels") or []
        user_tunnels = tunnel_response.get("tunnels") or []

        for raw in defaults:
            if not isinstance(raw, dict):
                continue
            try:
                tunnel = VpnTunnel.from_api_response(raw, is_default=True)
            except TypeError, ValueError:
                continue
            if tunnel.tunnel_id:
                tunnels[tunnel.tunnel_id] = tunnel

        for raw in user_tunnels:
            if not isinstance(raw, dict):
                continue
            try:
                tunnel = VpnTunnel.from_api_response(raw, is_default=False)
            except TypeError, ValueError:
                continue
            if tunnel.tunnel_id:
                tunnels[tunnel.tunnel_id] = tunnel

        self._vpn_tunnels = tunnels

        status_response = await self._invoke_optional_api(vpn_client.get_status)
        active_ids: set[int] = set()
        if isinstance(status_response, dict):
            for item in status_response.get("status_list") or []:
                if not isinstance(item, dict):
                    continue
                tid = item.get("tunnel_id")
                if tid is None:
                    continue
                if int(item.get("status", 0)) == 1 or bool(item.get("enabled", False)):
                    active_ids.add(int(tid))
        elif isinstance(status_response, list):
            for item in status_response:
                if not isinstance(item, dict):
                    continue
                tid = item.get("tunnel_id")
                if tid is None:
                    continue
                if int(item.get("status", 0)) == 1 or bool(item.get("enabled", False)):
                    active_ids.add(int(tid))

        connections: list[VpnTunnel] = []
        for tunnel_id, tunnel in tunnels.items():
            tunnel.connected = tunnel_id in active_ids
            if tunnel.connected:
                connections.append(tunnel)

        self._vpn_tunnel_connections = connections

        try:
            async_dispatcher_send(self.hass, self.event_vpn_tunnels_updated, set(tunnels.keys()))
        except RuntimeError, ValueError, TypeError, AttributeError, KeyError:
            _LOGGER.debug("Failed to dispatch vpn tunnels updated event", exc_info=True)

    async def set_vpn_tunnel(self, tunnel_id: int, enabled: bool) -> None:
        vpn_client = self._dashboard_vpn_client()
        if vpn_client is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="vpn_dashboard_unavailable",
            )
        await self._invoke_api(
            lambda: vpn_client.set_tunnel(
                tunnel_id=int(tunnel_id),
                enabled=bool(enabled),
            ),
            action="set vpn tunnel",
        )
        await self.fetch_vpn_tunnels()
        if self.feature_enabled(FEATURE_WG_CLIENT):
            await self.fetch_wireguard_clients()
        if self.feature_enabled(FEATURE_OVPN_CLIENT):
            await self.fetch_ovpn_clients()

    async def fetch_wg_server_status(self) -> None:
        response = await self._invoke_api(self.router_api.wg_server.get_status)
        if response is None:
            self._wg_server_status = {}
            return
        self._wg_server_status = response
        self._wg_server_peers = response.get("peers") or []

    async def start_wg_server(self) -> None:
        await self._invoke_api(self.router_api.wg_server.start, action="start wg server")
        await self.fetch_wg_server_status()

    async def stop_wg_server(self) -> None:
        await self._invoke_api(self.router_api.wg_server.stop, action="stop wg server")
        await self.fetch_wg_server_status()

    async def fetch_ovpn_clients(self) -> None:
        response = await self._invoke_api(self.router_api.ovpn_client.get_ovpn_clients)
        if response is None:
            return

        self._ovpn_clients = {}
        self._ovpn_raw_clients = {}
        for config in response:
            key = f"{config['group_id']}_{config['client_id']}"
            locations = []
            if config.get("location"):
                locations = [loc.strip() for loc in config["location"].split(";")]

            remotes = []
            remote_val = config.get("remote")
            if isinstance(remote_val, list):
                remotes = remote_val
            elif isinstance(remote_val, str):
                remotes = [remote_val]

            self._ovpn_clients[key] = OpenVpnClient(
                name=str(config["name"]),
                connected=False,
                group_id=int(config["group_id"]),
                client_id=int(config["client_id"]),
                group_name=config.get("group_name"),
                location=config.get("location"),
                locations=locations,
                remotes=remotes,
                tunnel_id=config.get("tunnel_id"),
            )
            self._ovpn_raw_clients[key] = config["raw_data"]

        if not self._ovpn_clients:
            self._ovpn_connections = []
            return

        state_response = await self._invoke_api(self.router_api.ovpn_client.get_status)
        if state_response is None:
            self._ovpn_client_status = {}
            return

        self._ovpn_client_status = state_response  # type: ignore[assignment]
        self._ovpn_connections = []
        for state in state_response:
            if state.get("type") not in {None, "openvpn"}:
                continue
            status = state.get("status", 0)
            if status == 1:
                gid = state.get("group_id")
                cid = state.get("client_id")
                key = f"{gid}_{cid}"
                if key in self._ovpn_clients:
                    client = self._ovpn_clients[key]
                    client.connected = True
                    client.tunnel_id = state.get("tunnel_id", client.tunnel_id)
                    self._ovpn_connections.append(client)

    @property
    def ovpn_client_status(self) -> dict[str, Any]:
        return self._ovpn_client_status

    async def start_ovpn_client(self, group_id: int, client_id: int) -> None:
        await self.stop_all_ovpns()

        key = f"{group_id}_{client_id}"
        client = self._ovpn_clients.get(key)
        tunnel_id = client.tunnel_id if client else None

        await self._invoke_api(
            lambda: self.router_api.ovpn_client.start(group_id, client_id, tunnel_id),
            action="start ovpn client",
        )
        await self.fetch_ovpn_clients()

    async def stop_ovpn_client(
        self, group_id: int, client_id: int, tunnel_id: int | None = None
    ) -> None:
        await self._invoke_api(
            lambda: self.router_api.ovpn_client.stop(group_id, client_id, tunnel_id),
            action="stop ovpn client",
        )
        await self.fetch_ovpn_clients()

    async def stop_all_ovpns(self) -> None:
        if not self._ovpn_connections:
            return
        for conn in self._ovpn_connections:
            await self._invoke_api(
                lambda conn=conn: self.router_api.ovpn_client.stop(  # type: ignore[misc]
                    conn.group_id, conn.client_id, conn.tunnel_id
                ),
                action="stop all ovpns",
            )
        await self.fetch_ovpn_clients()

    async def fetch_ovpn_server_status(self) -> None:
        status_response = await self._invoke_api(self.router_api.ovpn_server.get_status)
        if status_response is None:
            self._ovpn_server_status = {}
            return
        self._ovpn_server_status = status_response

        users_response = await self._invoke_api(self.router_api.ovpn_server.get_user_list)
        self._ovpn_server_users = users_response or []

    async def start_ovpn_server(self) -> None:
        await self._invoke_api(self.router_api.ovpn_server.start, action="start ovpn server")
        await self.fetch_ovpn_server_status()

    async def stop_ovpn_server(self) -> None:
        await self._invoke_api(self.router_api.ovpn_server.stop, action="stop ovpn server")
        await self.fetch_ovpn_server_status()

    async def fetch_tailscale_state(self) -> None:
        details = await self._invoke_optional_api(self.router_api.tailscale.get_details)
        if not details:
            self._tailscale_config = {}
            self._tailscale_connection = None
            return

        self._tailscale_config = details["config"]
        self._tailscale_connection = details["connection"] == TailscaleConnection.CONNECTED

    async def connect_tailscale(self) -> None:
        await self._invoke_api(self.router_api.tailscale.connect, action="connect tailscale")
        await self.fetch_tailscale_state()

    async def disconnect_tailscale(self) -> None:
        await self._invoke_api(self.router_api.tailscale.disconnect, action="disconnect tailscale")
        await self.fetch_tailscale_state()

    @property
    def zerotier_status(self) -> ZeroTierStatus | None:
        return self._zerotier_status

    async def fetch_zerotier_status(self) -> None:
        config = await self._invoke_optional_api(self.router_api.zerotier.get_config)
        status = await self._invoke_optional_api(self.router_api.zerotier.get_status)
        if config is None or status is None:
            self._zerotier_status = None
            return
        self._zerotier_status = ZeroTierStatus.from_api_response(config, status)

    async def start_zerotier(self) -> None:
        status = self._zerotier_status
        if status and status.network_id:
            await self._invoke_api(
                lambda: self.router_api.zerotier.set_config(
                    {"enabled": True, "id": status.network_id}
                ),
                action="start zerotier",
            )
            await self.fetch_zerotier_status()

    async def stop_zerotier(self) -> None:
        status = self._zerotier_status
        if status and status.network_id:
            await self._invoke_api(
                lambda: self.router_api.zerotier.set_config(
                    {"enabled": False, "id": status.network_id}
                ),
                action="stop zerotier",
            )
            await self.fetch_zerotier_status()

    @property
    def led_enabled(self) -> bool | None:
        return self._led_enabled

    async def fetch_led_status(self) -> None:
        response = await self._invoke_optional_api(self.router_api.led.get_config)
        if response is not None:
            self._led_enabled = response.get("led_enable")

    async def set_led_enabled(self, enabled: bool) -> None:
        await self._invoke_api(
            lambda: self.router_api.led.set_config({"led_enable": enabled}),
            action="set led enabled",
        )
        await self.fetch_led_status()

    async def fetch_adguard_status(self) -> None:
        data = await self._invoke_optional_api(self.router_api.adguard.get_config)
        if data is not None:
            self._adguard_status = AdGuardStatus.from_api_response(data)

    @property
    def adguard_status(self) -> AdGuardStatus | None:
        return self._adguard_status

    async def set_adguard_enabled(self, enabled: bool) -> None:
        current = self._adguard_status
        dns_enabled = current.dns_enabled if current else False
        await self._invoke_api(
            lambda: self.router_api.adguard.set_config(enabled, dns_enabled),
            action="set adguard enabled",
        )
        await self.fetch_adguard_status()

    async def set_adguard_dns_enabled(self, dns_enabled: bool) -> None:
        current = self._adguard_status
        enabled = current.enabled if current else False
        await self._invoke_api(
            lambda: self.router_api.adguard.set_config(enabled, dns_enabled),
            action="set adguard dns enabled",
        )
        await self.fetch_adguard_status()

    async def fetch_cellular_status(self) -> None:
        if self._cached_modem_info is None:
            info_response = await self._invoke_optional_api(self.router_api.modem.get_info)
            self._cached_modem_info = dict(info_response or {})
        else:
            info_response = self._cached_modem_info

        status_response = await self._invoke_optional_api(self.router_api.modem.get_status)

        modems = _merge_modem_lists(
            dict(info_response or {}).get("modems", []),
            dict(status_response or {}).get("modems", []),
        )
        if not self.is_firmware_4_9_or_above:
            for modem in modems:
                bus_id: str = modem["bus"]

                async def _fetch_cells(bus: str = bus_id) -> Any:
                    return await self.router_api.modem.get_serving_cells(bus)

                cells = await self._invoke_optional_api(_fetch_cells)
                modem.update(_merge_cells_by_rat(modem, cells))
        self._modems = {_modem_key(modem): modem for modem in modems if modem.get("bus")}

        if self.is_firmware_4_9_or_above and self._modems:
            await self._apply_49_sim_config_to_modems(self._modems)

        await self._async_fetch_slot_configs()

        default_modem = _select_sms_modem(self._modems)
        self._default_modem_bus = str(default_modem.get("bus")) if default_modem else None
        self._default_modem_slot = default_modem.get("slot") if default_modem else None
        self._cellular_status = {
            "modems": modems,
            "default_bus": self._default_modem_bus,
            "default_slot": self._default_modem_slot,
        }
        await self._async_refresh_cellular_rat_sensors()

        await self.fetch_traffic_config()

    async def _async_fetch_slot_configs(self) -> None:
        """Read the dual-SIM slot configuration for every modem bus.

        ``slot_config`` reports ``sim1``/``sim2`` objects only for the slots the
        modem actually has, so it is the reliable way to tell a dual-SIM router
        from a single-SIM one.
        """
        configs: dict[str, dict[str, Any]] = {}
        for modem in self._modems.values():
            bus = modem.get("bus")
            if not bus:
                continue
            bus_id = str(bus)

            async def _fetch(target_bus: str = bus_id) -> Any:
                return await self.router_api.modem.get_slot_config(target_bus)

            response = await self._invoke_optional_api(_fetch)
            if isinstance(response, dict) and response:
                configs[bus_id] = response

        # Cache only when the capability is actually known; a firmware that does
        # not implement slot_config returns None and must not clear the state.
        if configs:
            self._slot_configs = configs

    @property
    def cellular_rats_seen(self) -> set[str]:
        """Radios the modem has served since the integration loaded."""
        return self._cellular_rats_seen

    def consume_removed_cellular_rat_keys(self) -> set[str]:
        """Return and clear the per-RAT sensors the cleanup rules removed."""
        removed: set[str] = getattr(self, "_removed_cellular_rat_keys", None) or set()
        self._removed_cellular_rat_keys = set()
        return removed

    @property
    def installed_sim_slots(self) -> list[int]:
        """Return the SIM slot numbers the modem physically has."""
        for config in self._slot_configs.values():
            slots = []
            if isinstance(config.get("sim1"), dict):
                slots.append(1)
            if isinstance(config.get("sim2"), dict):
                slots.append(2)
            if slots:
                return slots
        return []

    @property
    def supports_sim_switch(self) -> bool:
        """True only when more than one SIM slot is present."""
        return len(self.installed_sim_slots) > 1

    @property
    def current_sim_slot(self) -> int | None:
        """Return the active SIM slot, if the firmware reports one."""
        for config in self._slot_configs.values():
            value = str(config.get("current_sim") or "").strip()
            if value.isdigit():
                return int(value)
        return None

    async def async_select_sim_slot(self, slot: int) -> None:
        """Switch the active SIM slot."""
        if slot not in self.installed_sim_slots:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="sim_slot_unavailable",
                translation_placeholders={"slot": str(slot)},
            )
        bus = self._default_modem_bus or next(iter(self._slot_configs), None)
        if bus is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="sms_modem_missing",
            )
        await self._invoke_api(
            lambda: self.router_api.modem.set_current_sim(bus, str(slot)),
            action="switch SIM slot",
        )
        await self._async_fetch_slot_configs()

    async def fetch_traffic_config(self) -> None:
        bus = self._traffic_config_bus()
        if not bus:
            self._traffic_sim_data = {}
            self._traffic_config_save_to_flash = None
            return

        response = await self._invoke_optional_api(
            lambda b=bus: self.router_api.modem.get_traffic_config(b)  # type: ignore[misc]
        )
        if not response:
            self._traffic_sim_data = {}
            self._traffic_config_save_to_flash = None
            return

        save_to_flash = bool(response.get("save_to_flash"))
        sims = _normalise_traffic_config(
            response,
            is_firmware_4_9=self.is_firmware_4_9_or_above,
        )
        self._traffic_sim_data = {sim["slot"]: sim for sim in sims}
        self._traffic_config_save_to_flash = save_to_flash
        self._refresh_cellular_limit_cleanup_rule()
        await self._async_cleanup_orphaned_sensor_entities()
        self._dispatch(self.event_cellular_traffic_config_updated)

    def _dispatch(self, signal: str, *args: Any) -> None:
        """Send a platform signal, skipping entries that no platform is watching.

        ``hass`` is supplied by Home Assistant to ``DataUpdateCoordinator``; the
        guard only matters for code paths that run before the platforms attach.
        """
        hass = getattr(self, "hass", None)
        if hass is None:
            return
        async_dispatcher_send(hass, signal, *args)

    async def _async_cleanup_orphaned_sensor_entities(self) -> None:
        rules = getattr(self, "_entity_cleanup_rules", None) or []
        if not rules:
            return
        entity_registry = er.async_get(self.hass)
        entries = er.async_entries_for_config_entry(entity_registry, self._entry.entry_id)
        for rule in rules:
            for entry in entries:
                if not rule.matches(entry):
                    continue
                if rule.should_keep(entry):
                    continue
                _LOGGER.debug(
                    "Removing orphaned sensor %s (%s)",
                    entry.entity_id,
                    rule.description,
                )
                prefix = f"uid/{getattr(self, '_factory_mac', '')}/"
                if entry.unique_id.startswith(prefix):
                    removed_key = entry.unique_id[len(prefix) :]
                    if removed_key in CELLULAR_RAT_SENSOR_KEYS:
                        removed_keys = getattr(self, "_removed_cellular_rat_keys", None)
                        if removed_keys is None:
                            removed_keys = self._removed_cellular_rat_keys = set()
                        removed_keys.add(removed_key)
                entity_registry.async_remove(entry.entity_id)

    async def _async_refresh_cellular_rat_sensors(self) -> None:
        """Re-evaluate per-RAT sensor applicability after a cellular refresh."""
        self._refresh_cellular_rat_cleanup_rule()
        await self._async_cleanup_orphaned_sensor_entities()
        self._dispatch(self.event_cellular_status_updated)

    def _refresh_cellular_rat_cleanup_rule(self) -> None:
        """Remove per-RAT sensors for radios the modem is not using."""
        rules = getattr(self, "_entity_cleanup_rules", None)
        if rules is None or not self.feature_enabled(FEATURE_CELLULAR):
            return
        prefix = f"uid/{getattr(self, '_factory_mac', '')}/"
        rat_keys = CELLULAR_RAT_SENSOR_KEYS
        present = _present_cellular_rats(self._cellular_status)
        seen = getattr(self, "_cellular_rats_seen", None)
        missing: dict[str, int] = getattr(self, "_cellular_rats_missing", {})
        self._cellular_rats_seen = seen = set() if seen is None else seen
        self._cellular_rats_missing = missing
        if present:
            seen |= present
        # A serving radio can vanish for a single poll while the modem
        # re-registers on the network. Removing its entities on that first miss
        # used to be permanent, so wait for a sustained absence instead.
        for rat in set(rat_keys.values()):
            if not present or rat in present:
                missing.pop(rat, None)
            else:
                missing[rat] = missing.get(rat, 0) + 1
        vanished = {rat for rat, misses in missing.items() if misses >= 3}

        def _matches(entry: RegistryEntry) -> bool:
            if not entry.unique_id.startswith(prefix):
                return False
            return entry.unique_id[len(prefix) :] in rat_keys

        def _should_keep(entry: RegistryEntry) -> bool:
            rat = rat_keys[entry.unique_id[len(prefix) :]]
            if not present:
                return True
            return rat not in vanished

        self._entity_cleanup_rules = [
            rule for rule in rules if rule.description != "cellular radio not in use"
        ]
        self._entity_cleanup_rules.append(
            EntityCleanupRule(
                description="cellular radio not in use",
                matches=_matches,
                should_keep=_should_keep,
            )
        )

    def _refresh_cellular_limit_cleanup_rule(self) -> None:
        prefix = f"uid/{self._factory_mac}/cellular_traffic_sim_"
        limit_keys = {"data_limit", "days_until_reset"}
        sim_data = self._traffic_sim_data

        def _matches(entry: RegistryEntry) -> bool:
            if not entry.unique_id.startswith(prefix):
                return False
            suffix = entry.unique_id[len(prefix) :]
            parts = suffix.split("_")
            if len(parts) < 4:
                return False
            return "_".join(parts[2:]) in limit_keys

        def _should_keep(entry: RegistryEntry) -> bool:
            suffix = entry.unique_id[len(prefix) :]
            parts = suffix.split("_")
            if len(parts) < 4:
                return True
            try:
                slot = int(parts[0])
            except TypeError, ValueError:
                return True
            sim_type = parts[1]
            record = sim_data.get(slot)
            if not isinstance(record, dict):
                return True
            sim_type_record = record.get("sim_type")
            if sim_type_record is None or str(sim_type_record) != sim_type:
                return True
            return bool(record.get("limit_enabled"))

        self._entity_cleanup_rules = [
            rule
            for rule in self._entity_cleanup_rules
            if rule.description != "cellular traffic limit disabled"
        ]
        self._entity_cleanup_rules.append(
            EntityCleanupRule(
                description="cellular traffic limit disabled",
                matches=_matches,
                should_keep=_should_keep,
            )
        )

    def _traffic_config_bus(self) -> str | None:
        for modem in self._modems.values():
            bus = modem.get("bus")
            if bus:
                return str(bus)
        return self._default_modem_bus

    async def _apply_49_sim_config_to_modems(
        self,
        modems: dict[str, dict[str, Any]],
    ) -> None:
        if not modems:
            return
        seen_buses: set[str] = set()
        for modem in modems.values():
            bus = modem.get("bus")
            if not bus or bus in seen_buses:
                continue
            seen_buses.add(bus)
            sim_response = await self._invoke_optional_api(
                lambda b=bus: self.router_api.modem.get_sim_config(b)  # type: ignore[misc]
            )
            if not sim_response:
                continue
            self._merge_sim_config(modem, sim_response)

    def _merge_sim_config(
        self,
        modem: dict[str, Any],
        sim_response: dict[str, Any],
    ) -> None:
        # The router can answer with a non-dict payload despite the annotation.
        if not isinstance(sim_response, dict):
            return  # type: ignore[unreachable]
        modem_iccid = str(modem.get("iccid") or "")
        chosen: dict[str, Any] | None = None
        if modem_iccid and modem_iccid in sim_response:
            chosen = sim_response[modem_iccid]
        else:
            for value in sim_response.values():
                if isinstance(value, dict):
                    chosen = value
                    break
        if not isinstance(chosen, dict):
            return
        apn = chosen.get("apn")
        if not apn:
            return
        simcard = modem.get("simcard")
        if not isinstance(simcard, dict):
            simcard = {}
        simcard["apn"] = apn
        sim_fields = (
            "iccid",
            "username",
            "password",
            "pincode",
            "auth",
            "ip_type",
            "roaming",
            "cid",
        )
        for key in sim_fields:
            value = chosen.get(key)
            if value is not None:
                simcard[key] = value
        modem["simcard"] = simcard

    async def fetch_repeater_status(self) -> None:
        response = await self._invoke_optional_api(self.router_api.repeater.get_status)
        if response is None:
            self._repeater_status = None
            return
        self._repeater_status = RepeaterStatus.from_api_response(response)

    async def fetch_repeater_config(self) -> None:
        response = await self._invoke_optional_api(self.router_api.repeater.get_config)
        if response is not None:
            self._repeater_config = response

    async def set_repeater_auto_switch(self, enabled: bool) -> None:
        await self._invoke_api(
            lambda: self.router_api.repeater.set_config({"auto": enabled}),
            action="set repeater auto switch",
        )
        await self.fetch_repeater_config()

    async def set_repeater_smart_reconnect(self, enabled: bool) -> None:
        await self._invoke_api(
            lambda: self.router_api.repeater.set_config({"smart_reconnect": enabled}),
            action="set repeater smart reconnect",
        )
        await self.fetch_repeater_config()

    async def set_repeater_bare_mode(self, enabled: bool) -> None:
        if enabled:
            await self._invoke_api(
                self.router_api.repeater.enter_bare_mode, action="set repeater bare mode"
            )
        else:
            await self._invoke_api(
                self.router_api.repeater.exit_bare_mode, action="set repeater bare mode"
            )
        await self.fetch_repeater_status()

    async def set_repeater_band(self, band: str | None) -> None:
        await self._invoke_api(
            lambda: self.router_api.repeater.set_config({"lock_band": band}),
            action="set repeater band",
        )
        await self.fetch_repeater_config()

    async def fetch_fan_status(self) -> None:
        status = await self._invoke_optional_api(self.router_api.fan.get_status)
        if status is None:
            self._fan_status = None
            return
        config = await self._invoke_optional_api(self.router_api.fan.get_config)
        self._fan_status = FanStatus.from_api_response(status, config or {})

    async def set_fan_temperature(self, temperature: int) -> None:
        await self._invoke_api(
            lambda: self.router_api.fan.set_config(temperature), action="set fan temperature"
        )
        await self.fetch_fan_status()

    async def test_fan(self, duration: int = 10) -> None:
        await self._invoke_api(
            lambda: self.router_api.fan.set_test(test=True, time=duration), action="test fan"
        )

    async def scan_wifi_networks(
        self,
        all_band: bool = False,
        dfs: bool = False,
        refresh: bool = False,
        store_results: bool = True,
    ) -> list[ScannedNetwork]:
        _LOGGER.info(
            "Starting WiFi network scan (all_band=%s, dfs=%s, refresh=%s)",
            all_band,
            dfs,
            refresh,
        )
        params: dict[str, Any] = {}
        if refresh or all_band or dfs:
            params["refresh"] = True
        response: list[dict[str, Any]] | None = await self._invoke_api(
            lambda: self.router_api.repeater.scan(params)
        )
        if response is None:
            _LOGGER.warning(
                "WiFi scan returned None, keeping %d cached networks",
                len(self._scanned_networks),
            )
            return self._scanned_networks
        networks = [ScannedNetwork.from_api_response(network) for network in response]
        _LOGGER.info("WiFi scan found %d networks", len(networks))
        if store_results:
            self._scanned_networks = networks
            self._last_wifi_scan = datetime.now()
            async_dispatcher_send(self.hass, self.event_networks_updated)
        return networks

    async def connect_to_wifi(
        self,
        ssid: str,
        password: str | None = None,
        remember: bool = True,
        bssid: str | None = None,
    ) -> None:
        params: dict[str, Any] = {
            "ssid": ssid,
            "remember": remember,
            "manual": False,
            "protocol": "dhcp",
            "disguise": False,
            "auto_portal": False,
        }
        if password:
            params["key"] = password
        if bssid:
            params["bssid"] = bssid
        await self._invoke_api(
            lambda: self.router_api.repeater.connect(params), action="connect to wifi"
        )
        await self.fetch_repeater_status()

    async def disconnect_wifi(self) -> None:
        await self._invoke_api(self.router_api.repeater.disconnect, action="disconnect wifi")
        await self.fetch_repeater_status()

    async def fetch_saved_networks(self) -> None:
        response = await self._invoke_optional_api(self.router_api.repeater.get_saved_ap_list)
        if response is not None:
            self._saved_networks = response

    async def get_saved_wifi_networks(self) -> list[dict[str, Any]]:
        response = await self._invoke_api(self.router_api.repeater.get_saved_ap_list)
        return response or []

    async def remove_saved_wifi_network(self, ssid: str) -> None:
        await self._invoke_api(
            lambda: self.router_api.repeater.remove_saved_ap(ssid),
            action="remove saved wifi network",
        )
        await self.fetch_saved_networks()

    async def fetch_sms_messages(self) -> None:
        response = await self._invoke_optional_api(self.router_api.modem.get_sms_list)
        if response is None:
            return
        messages: dict[str, SmsMessage] = {}
        for index, item in enumerate(response):
            message_id = str(
                item.get("name")
                or item.get("id")
                or item.get("index")
                or item.get("message_id")
                or item.get("sn")
                or index
            )
            messages[message_id] = SmsMessage(
                message_id=message_id,
                phone_number=str(item.get("phone_number") or item.get("sender") or ""),
                text=str(item.get("body") or ""),
                bus=item.get("bus"),
                slot=item.get("slot"),
                status=get_first_int(item, ("status",)),
                timestamp=item.get("date") or item.get("time") or item.get("timestamp"),
                read=_sms_status_is_read(item.get("status")),
            )
        self._sms_messages = messages

    async def send_sms(self, recipient: str, text: str) -> None:
        bus = self._default_modem_bus
        slot = getattr(self, "_default_modem_slot", None)
        if bus is None:
            await self.fetch_cellular_status()
            bus = self._default_modem_bus
            slot = self._default_modem_slot
        if bus is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="sms_modem_missing",
            )

        chunks = [text[i : i + 160] for i in range(0, len(text), 160)]
        for chunk in chunks:
            if slot is None:

                async def api_call(c: str = chunk) -> Any:
                    return await self.router_api.modem.send_sms(bus, recipient, c)

            else:

                async def api_call(c: str = chunk) -> Any:
                    return await self.router_api.modem.send_sms(bus, recipient, c, slot=slot)

            response = await self._invoke_optional_api(api_call)
            if response is None:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="sms_send_rejected",
                )

        await self.fetch_sms_messages()

    async def remove_sms(self, scope: int, message_id: str | None = None) -> None:
        message = self._sms_messages.get(message_id) if message_id else None
        bus = message.bus if message else self._default_modem_bus

        if bus is None:
            await self.fetch_cellular_status()
            bus = self._default_modem_bus
        if bus is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="sms_modem_bus_missing",
            )

        async def api_call() -> Any:
            return await self.router_api.modem.remove_sms(bus, scope, message_id)

        response = await self._invoke_optional_api(api_call)
        if response is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="sms_remove_rejected",
            )
        if scope == 10 and message_id:
            self._sms_messages.pop(message_id, None)
        else:
            await self.fetch_sms_messages()

    def _get_unknown_devices_filter(self) -> set[str]:
        selected = self._settings.get(CONF_UNKNOWN_DEVICES_FILTER_SELECT, [])
        manual_raw = self._settings.get(CONF_UNKNOWN_DEVICES_FILTER_MANUAL, "")
        filter_set = set(selected)
        if manual_raw:
            for line in manual_raw.splitlines():
                mac = line.strip().lower()
                if mac:
                    filter_set.add(mac)
        return {mac.lower() for mac in filter_set}

    def _unknown_device_allowed(self, mac: str) -> bool:
        if not self._settings.get(CONF_ADD_ALL_DEVICES):
            return False
        filter_mode = self._settings.get(CONF_UNKNOWN_DEVICES_FILTER_MODE, "blacklist")
        filter_set = self._get_unknown_devices_filter()
        mac_lower = mac.lower()
        if filter_mode == "whitelist":
            return mac_lower in filter_set
        return mac_lower not in filter_set

    def apply_option_updates(self, new_options: dict[str, Any]) -> bool:
        if dict(new_options) == self._options:
            return False
        self._options = dict(new_options)
        self._settings = dict(self._entry.data) | new_options
        scan_seconds = int(self._settings.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        self.update_interval = timedelta(seconds=scan_seconds)
        return True

    @property
    def device_info(self) -> DeviceInfo:
        connections = {(CONNECTION_NETWORK_MAC, format_mac(self.device_mac))}
        try:
            connections.add((CONNECTION_NETWORK_MAC, compute_mac_offset(self.device_mac, 1)))
        except ValueError:
            # The late-init MAC lookup has not completed (or failed); skip the
            # derived address rather than raising from a plain property.
            pass
        return DeviceInfo(
            identifiers={(DOMAIN, self.router_id)},
            connections=connections,
            name=self.hub_name,
            model=self.router_model or "GL.iNet Router",
            model_id=self._model if self._model != "UNKNOWN" else None,
            serial_number=self._serial_number if self._serial_number != "UNKNOWN" else None,
            manufacturer="GL.iNet",
            configuration_url=self._host,
            sw_version=self._sw_version,
        )

    @property
    def router_api(self) -> GLinetApiClient:
        if self._api is None:
            raise RuntimeError("GL.iNet API client has not been initialized")
        return self._api

    async def custom_request(
        self, method: str, body: dict[str, Any] | list[Any] | None = None
    ) -> dict[str, Any] | list[Any] | None:
        return await self._invoke_api(lambda: self.router_api.custom_call(method, body))

    @property
    def router_host(self) -> str:
        return self._host

    @property
    def router_id(self) -> str:
        return self._entry.unique_id or self._entry.entry_id

    @property
    def router_device_id(self) -> str | None:
        dev_reg = dr.async_get(self.hass)
        device = dev_reg.async_get_device_by_identifier(
            (DOMAIN, self.router_id),
            self._entry.entry_id,
        )
        return device.id if device is not None else None

    @property
    def device_mac(self) -> str:
        return self._factory_mac

    @property
    def router_model(self) -> str:
        return self._model.upper()

    @property
    def hub_name(self) -> str:
        return f"GL.iNet {self._model.upper()}"

    @property
    def firmware_version(self) -> str:
        return self._sw_version

    @property
    def firmware_version_tuple(self) -> tuple[int, int, int, int] | None:
        version = (self._sw_version or "").strip()
        if not version or version == "UNKNOWN":
            return None
        try:
            return decode_firmware_version(version)
        except TypeError, ValueError:
            return None

    @property
    def is_firmware_4_9_or_above(self) -> bool:
        version_tuple = self.firmware_version_tuple
        if version_tuple is not None:
            return version_tuple >= FIRMWARE_4_9
        api = getattr(self, "_api", None)
        cached = getattr(api, "_firmware_version", None) if api is not None else None
        return cached is not None and cached >= FIRMWARE_4_9

    @property
    def upgrade_info(self) -> dict[str, Any]:
        return self._upgrade_info

    @property
    def upgrade_config(self) -> dict[str, Any]:
        return self._upgrade_config

    @property
    def upgrade_status(self) -> dict[str, Any]:
        return self._upgrade_status

    @property
    def tracked_devices(self) -> dict[str, ClientDeviceInfo]:
        return self._devices

    @property
    def wifi_interfaces(self) -> dict[str, WifiInterface]:
        return self._wifi_ifaces

    @property
    def vpn_clients(self) -> dict[int, WireGuardClient]:
        return self._wireguard_clients

    @property
    def connected_vpn_clients(self) -> list[WireGuardClient] | None:
        return self._wireguard_connections

    @property
    def vpn_tunnels(self) -> dict[int, VpnTunnel]:
        return self._vpn_tunnels

    @property
    def connected_vpn_tunnels(self) -> list[VpnTunnel] | None:
        return self._vpn_tunnel_connections

    @property
    def wg_server_status(self) -> WireGuardServerStatus | None:
        if not self._wg_server_status:
            return None
        return WireGuardServerStatus.from_api_response(self._wg_server_status)

    @property
    def wg_server_connected_users(self) -> int:
        if not self._wg_server_peers:
            return 0
        return sum(is_wg_peer_online(p) for p in self._wg_server_peers)

    @property
    def ovpn_clients(self) -> dict[str, OpenVpnClient]:
        return self._ovpn_clients

    @property
    def connected_ovpn_clients(self) -> list[OpenVpnClient] | None:
        return self._ovpn_connections

    @property
    def ovpn_server_status(self) -> OpenVpnServerStatus | None:
        if not self._ovpn_server_status:
            return None
        return OpenVpnServerStatus.from_api_response(
            self._ovpn_server_status, self._ovpn_server_users
        )

    @property
    def ovpn_server_connected_users(self) -> int:
        return len(self._ovpn_server_users)

    @property
    def active_vpn_connections(self) -> list[VpnTunnel | WireGuardClient | OpenVpnClient]:
        connections: list[VpnTunnel | WireGuardClient | OpenVpnClient] = []
        if self._vpn_tunnel_connections:
            connections.extend(self._vpn_tunnel_connections)
        if self._wireguard_connections:
            connections.extend(self._wireguard_connections)
        if self._ovpn_connections:
            connections.extend(self._ovpn_connections)
        return connections

    @property
    def router_status(self) -> RouterStatus | None:
        return self._system_status

    @property
    def kmwan_status(self) -> dict[str, Any]:
        return self._kmwan_status

    @property
    def wan_status_monitors(self) -> set[str] | None:
        monitors = self._settings.get(CONF_WAN_STATUS_MONITORS)
        if monitors is None:
            return None
        return set(monitors)

    @property
    def cellular_status(self) -> Any:
        return self._cellular_status

    @property
    def traffic_sim_data(self) -> dict[int, dict[str, Any]]:
        return self._traffic_sim_data

    @property
    def traffic_config_save_to_flash(self) -> bool | None:
        return self._traffic_config_save_to_flash

    @property
    def online_client_count(self) -> int:
        return sum(1 for client in self._all_clients_raw if _coerce_online(client.get("online")))

    @property
    def current_traffic_download(self) -> int:
        return sum(get_first_int(d, ("rx",)) or 0 for d in self._all_connected_clients.values())

    @property
    def current_traffic_upload(self) -> int:
        return sum(get_first_int(d, ("tx",)) or 0 for d in self._all_connected_clients.values())

    @property
    def total_traffic_download(self) -> int:
        return sum(
            get_first_int(d, ("total_rx",)) or 0 for d in self._all_connected_clients.values()
        )

    @property
    def total_traffic_upload(self) -> int:
        return sum(
            get_first_int(d, ("total_tx",)) or 0 for d in self._all_connected_clients.values()
        )

    @property
    def has_tailscale(self) -> bool:
        return bool(self._tailscale_config)

    @property
    def tailscale_settings(self) -> dict[str, Any]:
        return self._tailscale_config

    @property
    def tailscale_connected(self) -> bool | None:
        return self._tailscale_connection

    @property
    def has_zerotier(self) -> bool:
        return self._zerotier_status is not None

    @property
    def zerotier_connected(self) -> bool | None:
        if self._zerotier_status is None:
            return None
        return self._zerotier_status.connected

    @property
    def sms_messages(self) -> dict[str, SmsMessage]:
        return self._sms_messages

    @property
    def default_modem_bus(self) -> str | None:
        return self._default_modem_bus

    @property
    def access_control_mode(self) -> str:
        return self._access_control_mode

    @property
    def black_mac(self) -> list[str]:
        return self._black_mac

    @property
    def white_mac(self) -> list[str]:
        return self._white_mac

    @property
    def parental_status(self) -> ParentalStatus:
        return self._parental_status

    @property
    def parental_control_enabled(self) -> bool | None:
        return self._parental_status.enabled

    @property
    def parental_groups(self) -> dict[str, ParentalGroup]:
        return self._parental_status.groups

    def device_internet_access_enabled(self, mac: str) -> bool:
        normalized_mac = mac.lower()
        if _resolve_access_mode(self._access_control_mode) == "white":
            return normalized_mac in self._white_mac
        return normalized_mac not in self._black_mac

    def parental_group_for_device(self, mac: str) -> ParentalGroup | None:
        normalized_mac = mac.lower()
        for group in self._parental_status.groups.values():
            if normalized_mac in group.macs:
                return group
        return None

    def parental_group_by_name_or_id(self, value: str | None) -> ParentalGroup | None:
        if value is None:
            return None
        normalized_value = value.lower()
        for group in self._parental_status.groups.values():
            if group.id.lower() == normalized_value or group.name.lower() == normalized_value:
                return group
        return None

    @property
    def repeater_status(self) -> RepeaterStatus | None:
        return self._repeater_status

    @property
    def repeater_connected(self) -> bool | None:
        if self._repeater_status is None:
            return None
        return self._repeater_status.state in {
            RepeaterState.CONNECTED,
            RepeaterState.WAN_AVAILABLE,
        }

    @property
    def repeater_config(self) -> dict[str, Any]:
        return self._repeater_config

    @property
    def repeater_auto_switch(self) -> bool | None:
        return self._repeater_config.get("auto")

    @property
    def repeater_smart_reconnect(self) -> bool | None:
        return self._repeater_config.get("smart_reconnect")

    @property
    def repeater_bare_mode(self) -> bool | None:
        if self._repeater_status is None:
            return None
        return self._repeater_status.bare_mode

    @property
    def repeater_band(self) -> str | None:
        return self._repeater_config.get("lock_band")

    @property
    def scanned_networks(self) -> list[ScannedNetwork]:
        return self._scanned_networks

    @property
    def saved_networks(self) -> list[dict[str, Any]]:
        return self._saved_networks

    @property
    def last_wifi_scan(self) -> datetime | None:
        return self._last_wifi_scan

    @property
    def fan_status(self) -> FanStatus | None:
        return self._fan_status

    @property
    def fan_running(self) -> bool | None:
        if self._fan_status is None:
            return None
        return self._fan_status.running

    @property
    def fan_speed(self) -> int | None:
        if self._fan_status is None:
            return None
        if not self._fan_status.running:
            return 0
        return self._fan_status.speed

    @property
    def fan_temperature_threshold(self) -> int | None:
        if self._fan_status is None:
            return None
        return self._fan_status.temperature_threshold

    @property
    def event_device_added(self) -> str:
        return f"{DOMAIN}-device-new-{self._factory_mac}"

    @property
    def event_device_updated(self) -> str:
        return f"{DOMAIN}-device-update-{self._factory_mac}"

    @property
    def event_networks_updated(self) -> str:
        return f"{DOMAIN}-networks-update-{self._factory_mac}"

    @property
    def event_vpn_tunnels_updated(self) -> str:
        return f"{DOMAIN}-vpn-tunnels-updated-{self._factory_mac}"

    @property
    def event_cellular_traffic_config_updated(self) -> str:
        return f"{DOMAIN}-cellular-traffic-config-updated-{self._factory_mac}"

    @property
    def event_cellular_status_updated(self) -> str:
        return f"{DOMAIN}-cellular-status-updated-{self._factory_mac}"
