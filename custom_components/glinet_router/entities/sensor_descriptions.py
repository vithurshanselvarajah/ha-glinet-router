from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from operator import attrgetter
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature
from homeassistant.util.dt import utcnow

from ..api.models import RouterStatus
from ..const import (
    CELLULAR_RAT_LTE,
    CELLULAR_RAT_NR,
    CELLULAR_RAT_SENSOR_KEYS,
    FEATURE_CELLULAR,
    FEATURE_FIREWALL,
    FEATURE_MCU_BATTERY,
    FEATURE_OVPN_SERVER,
    FEATURE_REPEATER,
    FEATURE_SMS,
    FEATURE_WG_SERVER,
    LEGACY_CELLULAR_SENSOR_KEYS,
    WAN_INTERFACE_NAMES,
)
from ..coordinator import GLinetHub
from ..models import ClientDeviceInfo, RepeaterState
from ..utils import get_first_int, get_first_value

if TYPE_CHECKING:
    from collections.abc import Callable


def _get_cellular_ip(hub: GLinetHub, version: str) -> str | None:
    status = hub.cellular_status
    if not isinstance(status, dict):
        return None
    modems = status.get("modems")
    if not isinstance(modems, list):
        return None
    for modem in modems:
        if not isinstance(modem, dict):
            continue
        network = modem.get("network")
        network_ip = network.get(version) if isinstance(network, dict) else None
        for ip_info in (network_ip, modem.get(version)):
            if not isinstance(ip_info, dict):
                continue
            ip = ip_info.get("ip")
            if ip not in (None, ""):
                return str(ip)
    return None


def _modem_cell_info(modem: Any) -> dict[str, Any]:
    cell = modem.get("cell_info") if isinstance(modem, dict) else None
    return cell if isinstance(cell, dict) else {}


def _get_cellular_cell_value(hub: GLinetHub, field: str) -> str | None:
    for modem in hub.cellular_status.get("modems", []):
        cell = _modem_cell_info(modem)
        value = cell.get(field)
        if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value).strip():
            return str(value)
    return None


def _cellular_rat_cell(hub: GLinetHub, rat: str) -> dict[str, Any]:
    """Return the serving cell for one radio access technology."""
    key = "cell_info_lte" if rat == CELLULAR_RAT_LTE else "cell_info_nr"
    for modem in hub.cellular_status.get("modems", []):
        if not isinstance(modem, dict):
            continue
        stored = modem.get(key)
        if isinstance(stored, dict) and stored:
            return stored
        cell = _modem_cell_info(modem)
        if not cell or not _cell_rat_matches(cell, rat):
            continue
        return cell
    return {}


def _cell_rat_matches(cell: dict[str, Any], rat: str) -> bool:
    if not cell:
        return False
    mode = str(cell.get("mode") or "").upper()
    if not mode:
        return True
    return ("NR" in mode) == (rat == CELLULAR_RAT_NR)


def _cellular_rat_value(hub: GLinetHub, rat: str, field: str) -> str | None:
    value = _cellular_rat_cell(hub, rat).get(field)
    if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value).strip():
        return str(value)
    return None


def _cellular_rat_int(hub: GLinetHub, rat: str, field: str) -> int | None:
    return get_first_int(_cellular_rat_cell(hub, rat), (field,))


def _is_nr_standalone(mode: str) -> bool:
    upper = mode.upper()
    return "SA" in upper and "NSA" not in upper


def _cellular_mode(hub: GLinetHub) -> str | None:
    """Summarise the serving mode: the 4G air interface, 5G NSA or 5G SA."""
    lte = _cellular_rat_cell(hub, CELLULAR_RAT_LTE)
    nr = _cellular_rat_cell(hub, CELLULAR_RAT_NR)
    if nr:
        nr_mode = str(nr.get("mode") or "").strip() or "NR5G"
        if lte:
            return nr_mode if _is_nr_standalone(nr_mode) else "5G NSA"
        return "5G SA" if _is_nr_standalone(nr_mode) else "5G NSA"
    if lte:
        return str(lte.get("mode") or "").strip() or None
    return get_first_value(hub.cellular_status, ("network_type", "service_type"))


def _get_traffic_sim(hub: GLinetHub, slot: int) -> dict[str, Any] | None:
    sim_data = getattr(hub, "traffic_sim_data", None)
    if not isinstance(sim_data, dict):
        return None
    record = sim_data.get(slot)
    return record if isinstance(record, dict) else None


def _traffic_sim_present(hub: GLinetHub, slot: int) -> bool:
    record = _get_traffic_sim(hub, slot)
    if record is None:
        return False
    if "present" in record:
        return bool(record.get("present"))
    return int(record.get("traffic_total") or 0) > 0


def _traffic_sim_limit_enabled(hub: GLinetHub, slot: int) -> bool:
    record = _get_traffic_sim(hub, slot)
    if record is None:
        return False
    return bool(record.get("limit_enabled"))


def _traffic_sim_label(slot: int) -> str:
    return f"SIM {slot}"


CELLULAR_TRAFFIC_SIM_PREFIX = "cellular_traffic_sim"


@dataclass(frozen=True, kw_only=True)
class CellularTrafficSensorDescription(SensorEntityDescription):
    slot: int = 1
    sim_type: int = 0
    value_fn: Callable[[GLinetHub, int, int], int | float | None] = lambda hub, slot, sim_type: None
    extra_attributes_fn: Callable[[GLinetHub, int, int], dict[str, Any] | None] | None = None
    requires_limit: bool = False


def _build_cellular_traffic_descriptions(
    slot: int, sim_type: int
) -> tuple[CellularTrafficSensorDescription, ...]:
    return (
        CellularTrafficSensorDescription(
            key="traffic_total",
            name="Traffic total",
            has_entity_name=True,
            icon="mdi:database-arrow-up",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=SensorDeviceClass.DATA_SIZE,
            native_unit_of_measurement="B",
            state_class=SensorStateClass.TOTAL_INCREASING,
            slot=slot,
            sim_type=sim_type,
            value_fn=lambda hub, current_slot, current_sim_type: (
                int(record.get("traffic_total") or 0)
                if (record := _get_traffic_sim(hub, current_slot)) is not None
                and _traffic_sim_present(hub, current_slot)
                else None
            ),
        ),
        CellularTrafficSensorDescription(
            key="days_until_reset",
            name="Days until reset",
            has_entity_name=True,
            icon="mdi:calendar-clock",
            entity_category=EntityCategory.DIAGNOSTIC,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement="d",
            slot=slot,
            sim_type=sim_type,
            requires_limit=True,
            value_fn=lambda hub, current_slot, current_sim_type: (
                record.get("days_until_reset")
                if (record := _get_traffic_sim(hub, current_slot)) is not None
                and _traffic_sim_limit_enabled(hub, current_slot)
                else None
            ),
        ),
        CellularTrafficSensorDescription(
            key="data_limit",
            name="Data limit",
            has_entity_name=True,
            icon="mdi:database-cog",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=SensorDeviceClass.DATA_SIZE,
            native_unit_of_measurement="B",
            state_class=SensorStateClass.MEASUREMENT,
            slot=slot,
            sim_type=sim_type,
            requires_limit=True,
            value_fn=lambda hub, current_slot, current_sim_type: (
                _threshold_bytes(record)
                if (record := _get_traffic_sim(hub, current_slot)) is not None
                and _traffic_sim_limit_enabled(hub, current_slot)
                else None
            ),
            extra_attributes_fn=lambda hub, current_slot, current_sim_type: (
                _cellular_traffic_attributes(hub, current_slot)
                if _traffic_sim_limit_enabled(hub, current_slot)
                else None
            ),
        ),
    )


_UNIT_MULTIPLIERS = {"KB": 1024, "MB": 1024**2, "GB": 1024**3, "TB": 1024**4}


def _threshold_bytes(record: dict[str, Any]) -> int | None:
    threshold = record.get("threshold")
    multiplier = _UNIT_MULTIPLIERS.get(str(record.get("unit") or "").upper())
    if threshold is None or multiplier is None:
        return None
    try:
        return int(threshold) * multiplier
    except (TypeError, ValueError):
        return None


def _cellular_traffic_attributes(hub: GLinetHub, slot: int) -> dict[str, Any] | None:
    record = _get_traffic_sim(hub, slot)
    if record is None:
        return None
    attrs: dict[str, Any] = {
        "slot": slot,
        "sim_type": record.get("sim_type"),
        "limit_enabled": bool(record.get("limit_enabled")),
        "unit": record.get("unit"),
        "reset_period": record.get("reset_period"),
        "day": record.get("day"),
        "hour": record.get("hour"),
        "month": record.get("month"),
        "save_to_flash": bool(record.get("save_to_flash")),
    }
    cleaned = {key: value for key, value in attrs.items() if value is not None}
    return cleaned or None


@dataclass(frozen=True, kw_only=True)
class SystemStatusEntityDescription(SensorEntityDescription):
    value_fn: Callable[[RouterStatus | None], int | float | None]
    extra_attributes_fn: Callable[[RouterStatus | None], dict[str, Any]] | None = None


SYSTEM_SENSORS: tuple[SystemStatusEntityDescription, ...] = (
    SystemStatusEntityDescription(
        key="cpu_temp",
        name="CPU temperature",
        has_entity_name=True,
        icon="mdi:thermometer",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda s: s.temperature if s else None,
    ),
    SystemStatusEntityDescription(
        key="load_avg1",
        name="Load avg (1m)",
        has_entity_name=True,
        icon="mdi:cpu-64-bit",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda s: (s.load_average or [None])[0] if s else None,  # type: ignore[arg-type,list-item,return-value]
    ),
    SystemStatusEntityDescription(
        key="load_avg5",
        name="Load avg (5m)",
        has_entity_name=True,
        icon="mdi:cpu-64-bit",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda s: (s.load_average or [None, None])[1] if s else None,  # type: ignore[arg-type,list-item,return-value]
    ),
    SystemStatusEntityDescription(
        key="load_avg15",
        name="Load avg (15m)",
        has_entity_name=True,
        icon="mdi:cpu-64-bit",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda s: (s.load_average or [None, None, None])[2] if s else None,  # type: ignore[arg-type,list-item,return-value]
    ),
    SystemStatusEntityDescription(
        key="memory_use",
        name="Memory usage",
        has_entity_name=True,
        icon="mdi:memory",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda s: _calc_usage_percent(s.memory_total, s.memory_free) if s else None,
        extra_attributes_fn=lambda s: {
            "memory_total": s.memory_total if s else None,
            "memory_free": s.memory_free if s else None,
        },
    ),
    SystemStatusEntityDescription(
        key="flash_use",
        name="Flash usage",
        has_entity_name=True,
        icon="mdi:harddisk",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda s: _calc_usage_percent(s.flash_total, s.flash_free) if s else None,
        extra_attributes_fn=lambda s: {
            "flash_total": s.flash_total if s else None,
            "flash_free": s.flash_free if s else None,
        },
    ),
)


@dataclass(frozen=True, kw_only=True)
class HubSensorEntityDescription(SensorEntityDescription):
    value_fn: Callable[[GLinetHub], int | float | str | None]
    extra_attributes_fn: Callable[[GLinetHub], dict[str, Any] | None] | None = None


HUB_SENSORS: tuple[HubSensorEntityDescription, ...] = (
    HubSensorEntityDescription(
        key="connected_clients",
        name="Connected clients",
        has_entity_name=True,
        icon="mdi:devices",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=attrgetter("online_client_count"),
    ),
    HubSensorEntityDescription(
        key="wan_download_rate",
        name="WAN download rate",
        has_entity_name=True,
        icon="mdi:download-network",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement="B/s",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=attrgetter("current_traffic_download"),
    ),
    HubSensorEntityDescription(
        key="wan_upload_rate",
        name="WAN upload rate",
        has_entity_name=True,
        icon="mdi:upload-network",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement="B/s",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=attrgetter("current_traffic_upload"),
    ),
    HubSensorEntityDescription(
        key="wan_download_total",
        name="WAN total download",
        has_entity_name=True,
        icon="mdi:database-arrow-down",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement="B",
        state_class=SensorStateClass.TOTAL,
        value_fn=attrgetter("total_traffic_download"),
    ),
    HubSensorEntityDescription(
        key="wan_upload_total",
        name="WAN total upload",
        has_entity_name=True,
        icon="mdi:database-arrow-up",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement="B",
        state_class=SensorStateClass.TOTAL,
        value_fn=attrgetter("total_traffic_upload"),
    ),
    HubSensorEntityDescription(
        key="cellular_ipv4",
        name="Cellular WAN IPv4",
        has_entity_name=True,
        icon="mdi:ip-network",
        value_fn=lambda hub: _get_cellular_ip(hub, "ipv4"),
    ),
    HubSensorEntityDescription(
        key="cellular_ipv6",
        name="Cellular WAN IPv6",
        has_entity_name=True,
        icon="mdi:ip-network",
        value_fn=lambda hub: _get_cellular_ip(hub, "ipv6"),
    ),
    HubSensorEntityDescription(
        key="firewall_rules",
        name="Firewall rules",
        has_entity_name=True,
        icon="mdi:shield-lock-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda hub: len(hub._firewall_rules),
    ),
    HubSensorEntityDescription(
        key="port_forwards",
        name="Port forwards",
        has_entity_name=True,
        icon="mdi:call-split",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda hub: len(hub._port_forwards),
    ),
    HubSensorEntityDescription(
        key="battery_temperature",
        name="Battery temperature",
        has_entity_name=True,
        icon="mdi:thermometer",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda hub: _mcu_value(hub, "temperature"),
    ),
    HubSensorEntityDescription(
        key="battery_charge",
        name="Battery charge",
        has_entity_name=True,
        icon="mdi:battery",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda hub: _mcu_value(hub, "charge_percent"),
        extra_attributes_fn=lambda hub: {
            "charge_count": _mcu_value(hub, "charge_cnt"),
            "fast_charge": _mcu_value(hub, "fastcharge"),
            "abnormal_type": _mcu_value(hub, "abnormal_type"),
        },
    ),
    HubSensorEntityDescription(
        key="battery_charging_status",
        name="Battery charging status",
        has_entity_name=True,
        icon="mdi:battery-charging",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.ENUM,
        options=["not_charging", "charging"],
        value_fn=lambda hub: _battery_charging_status(hub),
    ),
    HubSensorEntityDescription(
        key="cellular_apn",
        name="Cellular APN",
        has_entity_name=True,
        icon="mdi:sim",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda hub: get_first_value(
            hub.cellular_status,
            ("apn",),
            nested=("modem", "cellular", "sim", "simcard"),
        ),
    ),
    HubSensorEntityDescription(
        key="cellular_rssi",
        name="Cellular RSSI",
        has_entity_name=True,
        icon="mdi:signal",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement="dBm",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda hub: get_first_int(
            hub.cellular_status,
            ("rssi",),
            nested=("modem", "cellular", "sim", "signal"),
        ),
    ),
    HubSensorEntityDescription(
        key="cellular_network",
        name="Cellular network",
        has_entity_name=True,
        icon="mdi:wan",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda hub: get_first_value(
            hub.cellular_status,
            ("network", "operator", "operator_name", "carrier", "mode", "service_type"),
            nested=("modem", "cellular", "sim"),
        ),
    ),
    HubSensorEntityDescription(
        key="cellular_mode",
        name="Cellular mode",
        has_entity_name=True,
        icon="mdi:cellphone-marker",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_cellular_mode,
    ),
    HubSensorEntityDescription(
        key="cellular_band_lte",
        name="Cellular band 4G",
        has_entity_name=True,
        icon="mdi:signal-4g",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda hub: _cellular_rat_value(hub, CELLULAR_RAT_LTE, "band"),
    ),
    HubSensorEntityDescription(
        key="cellular_cell_id_lte",
        name="Serving cell ID 4G",
        has_entity_name=True,
        icon="mdi:radio-tower",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda hub: _cellular_rat_value(hub, CELLULAR_RAT_LTE, "id"),
    ),
    HubSensorEntityDescription(
        key="cellular_rsrp_lte",
        name="Cellular RSRP 4G",
        has_entity_name=True,
        icon="mdi:signal-variant",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement="dBm",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda hub: _cellular_rat_int(hub, CELLULAR_RAT_LTE, "rsrp"),
    ),
    HubSensorEntityDescription(
        key="cellular_rsrq_lte",
        name="Cellular RSRQ 4G",
        has_entity_name=True,
        icon="mdi:quality-high",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement="dB",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda hub: _cellular_rat_int(hub, CELLULAR_RAT_LTE, "rsrq"),
    ),
    HubSensorEntityDescription(
        key="cellular_sinr_lte",
        name="Cellular SINR 4G",
        has_entity_name=True,
        icon="mdi:sine-wave",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement="dB",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda hub: _cellular_rat_int(hub, CELLULAR_RAT_LTE, "sinr"),
    ),
    HubSensorEntityDescription(
        key="cellular_band_nr",
        name="Cellular band 5G",
        has_entity_name=True,
        icon="mdi:signal-5g",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda hub: _cellular_rat_value(hub, CELLULAR_RAT_NR, "band"),
    ),
    HubSensorEntityDescription(
        key="cellular_cell_id_nr",
        name="Serving cell ID 5G",
        has_entity_name=True,
        icon="mdi:radio-tower",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda hub: _cellular_rat_value(hub, CELLULAR_RAT_NR, "id"),
    ),
    HubSensorEntityDescription(
        key="cellular_rsrp_nr",
        name="Cellular RSRP 5G",
        has_entity_name=True,
        icon="mdi:signal-variant",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement="dBm",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda hub: _cellular_rat_int(hub, CELLULAR_RAT_NR, "rsrp"),
    ),
    HubSensorEntityDescription(
        key="cellular_rsrq_nr",
        name="Cellular RSRQ 5G",
        has_entity_name=True,
        icon="mdi:quality-high",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement="dB",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda hub: _cellular_rat_int(hub, CELLULAR_RAT_NR, "rsrq"),
    ),
    HubSensorEntityDescription(
        key="cellular_sinr_nr",
        name="Cellular SINR 5G",
        has_entity_name=True,
        icon="mdi:sine-wave",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement="dB",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda hub: _cellular_rat_int(hub, CELLULAR_RAT_NR, "sinr"),
    ),
    HubSensorEntityDescription(
        key="sms_messages",
        name="Unread messages",
        has_entity_name=True,
        icon="mdi:email-alert",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda hub: sum(1 for m in hub.sms_messages.values() if m.status == 0),
        extra_attributes_fn=lambda hub: {
            "unread_count": sum(1 for m in hub.sms_messages.values() if m.status == 0),
            "message_count": len(hub.sms_messages),
            "incoming_count": sum(
                1 for m in hub.sms_messages.values() if m.direction == "incoming"
            ),
            "outgoing_count": sum(
                1 for m in hub.sms_messages.values() if m.direction == "outgoing"
            ),
            "messages": [
                {
                    "id": message_id,
                    "phone_number": message.phone_number,
                    "direction": message.direction,
                    "status": message.status_label,
                    "timestamp": message.timestamp,
                    "text": message.text,
                }
                for message_id, message in hub.sms_messages.items()
            ],
        },
    ),
    HubSensorEntityDescription(
        key="repeater_state",
        name="Repeater state",
        has_entity_name=True,
        icon="mdi:wifi-sync",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "initializing",
            "not_used",
            "connecting",
            "connected",
            "failed",
            "wan_available",
        ],
        value_fn=lambda hub: _repeater_state_value(hub),
        extra_attributes_fn=lambda hub: _repeater_state_attributes(hub),
    ),
    HubSensorEntityDescription(
        key="repeater_ssid",
        name="Repeater SSID",
        has_entity_name=True,
        icon="mdi:wifi",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda hub: hub.repeater_status.ssid if hub.repeater_status else None,
    ),
    HubSensorEntityDescription(
        key="repeater_signal",
        name="Repeater signal",
        has_entity_name=True,
        icon="mdi:wifi-strength-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement="dBm",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda hub: hub.repeater_status.signal if hub.repeater_status else None,
    ),
    HubSensorEntityDescription(
        key="repeater_ip",
        name="Repeater IP address",
        has_entity_name=True,
        icon="mdi:lan-connect",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda hub: hub.repeater_status.ipv4_address if hub.repeater_status else None,
    ),
    HubSensorEntityDescription(
        key="repeater_gateway",
        name="Repeater gateway",
        has_entity_name=True,
        icon="mdi:web",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda hub: hub.repeater_status.ipv4_gateway if hub.repeater_status else None,
    ),
    HubSensorEntityDescription(
        key="repeater_dns",
        name="Repeater DNS",
        has_entity_name=True,
        icon="mdi:dns",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda hub: (
            hub.repeater_status.ipv4_dns[0]
            if hub.repeater_status and hub.repeater_status.ipv4_dns
            else None
        ),
        extra_attributes_fn=lambda hub: (
            {"dns_servers": hub.repeater_status.ipv4_dns}
            if hub.repeater_status and hub.repeater_status.ipv4_dns
            else None
        ),
    ),
    HubSensorEntityDescription(
        key="repeater_bssid",
        name="Repeater BSSID",
        has_entity_name=True,
        icon="mdi:access-point-network",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda hub: hub.repeater_status.bssid if hub.repeater_status else None,
    ),
    HubSensorEntityDescription(
        key="fan_speed",
        name="Fan speed",
        translation_key="fan_speed",
        has_entity_name=True,
        icon="mdi:fan",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="RPM",
        value_fn=attrgetter("fan_speed"),
        extra_attributes_fn=lambda hub: {
            "running": hub.fan_running,
            "temperature_threshold": hub.fan_temperature_threshold,
        },
    ),
    HubSensorEntityDescription(
        key="fan_temperature",
        name="Fan threshold temperature",
        translation_key="fan_temperature",
        has_entity_name=True,
        icon="mdi:thermometer-auto",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=attrgetter("fan_temperature_threshold"),
    ),
    HubSensorEntityDescription(
        key="wg_server_users",
        name="WireGuard server users",
        has_entity_name=True,
        icon="mdi:account-group",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=attrgetter("wg_server_connected_users"),
    ),
    HubSensorEntityDescription(
        key="ovpn_server_users",
        name="OpenVPN server users",
        has_entity_name=True,
        icon="mdi:account-group",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=attrgetter("ovpn_server_connected_users"),
    ),
)


FEATURE_SENSOR_MAP: dict[str, str] = {
    "cellular_rssi": FEATURE_CELLULAR,
    "cellular_network": FEATURE_CELLULAR,
    "cellular_mode": FEATURE_CELLULAR,
    "cellular_band_lte": FEATURE_CELLULAR,
    "cellular_cell_id_lte": FEATURE_CELLULAR,
    "cellular_rsrp_lte": FEATURE_CELLULAR,
    "cellular_rsrq_lte": FEATURE_CELLULAR,
    "cellular_sinr_lte": FEATURE_CELLULAR,
    "cellular_band_nr": FEATURE_CELLULAR,
    "cellular_cell_id_nr": FEATURE_CELLULAR,
    "cellular_rsrp_nr": FEATURE_CELLULAR,
    "cellular_rsrq_nr": FEATURE_CELLULAR,
    "cellular_sinr_nr": FEATURE_CELLULAR,
    "cellular_apn": FEATURE_CELLULAR,
    "sms_messages": FEATURE_SMS,
    "repeater_state": FEATURE_REPEATER,
    "repeater_ssid": FEATURE_REPEATER,
    "repeater_signal": FEATURE_REPEATER,
    "repeater_ip": FEATURE_REPEATER,
    "repeater_gateway": FEATURE_REPEATER,
    "repeater_dns": FEATURE_REPEATER,
    "repeater_bssid": FEATURE_REPEATER,
    "wg_server_users": FEATURE_WG_SERVER,
    "ovpn_server_users": FEATURE_OVPN_SERVER,
    "firewall_rules": FEATURE_FIREWALL,
    "port_forwards": FEATURE_FIREWALL,
    "battery_temperature": FEATURE_MCU_BATTERY,
    "battery_charge": FEATURE_MCU_BATTERY,
    "battery_charging_status": FEATURE_MCU_BATTERY,
}


@dataclass(frozen=True, kw_only=True)
class ClientSensorEntityDescription(SensorEntityDescription):
    entity_category: EntityCategory | None = EntityCategory.DIAGNOSTIC
    value_fn: Callable[[ClientDeviceInfo], int | str | None]


CLIENT_BANDWIDTH_SENSORS: tuple[ClientSensorEntityDescription, ...] = (
    ClientSensorEntityDescription(
        key="rx_rate",
        name="Download rate",
        icon="mdi:download-network",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement="B/s",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda device: device.rx_rate,
    ),
    ClientSensorEntityDescription(
        key="tx_rate",
        name="Upload rate",
        icon="mdi:upload-network",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement="B/s",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda device: device.tx_rate,
    ),
    ClientSensorEntityDescription(
        key="total_rx",
        name="Total download",
        icon="mdi:database-arrow-down",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement="B",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda device: device.total_rx,
    ),
    ClientSensorEntityDescription(
        key="total_tx",
        name="Total upload",
        icon="mdi:database-arrow-up",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement="B",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda device: device.total_tx,
    ),
)


CLIENT_DIAGNOSTIC_SENSORS: tuple[ClientSensorEntityDescription, ...] = (
    ClientSensorEntityDescription(
        key="ip_address",
        name="IP address",
        icon="mdi:ip-network-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda device: device.ip_address,
    ),
)


_REPEATER_STATE_LABELS: dict[RepeaterState, str] = {
    RepeaterState.INITIALIZING: "initializing",
    RepeaterState.NOT_USED: "not_used",
    RepeaterState.CONNECTING: "connecting",
    RepeaterState.CONNECTED: "connected",
    RepeaterState.FAILED: "failed",
    RepeaterState.WAN_AVAILABLE: "wan_available",
}


def _repeater_state_value(hub: GLinetHub) -> str | None:
    if hub.repeater_status is None:
        return None
    return _REPEATER_STATE_LABELS.get(hub.repeater_status.state)


def _repeater_state_attributes(hub: GLinetHub) -> dict[str, Any] | None:
    if hub.repeater_status is None:
        return None
    attrs: dict[str, Any] = {}
    if hub.repeater_status.bssid:
        attrs["bssid"] = hub.repeater_status.bssid
    if hub.repeater_status.fail_type:
        attrs["fail_type"] = hub.repeater_status.fail_type
    if hub.repeater_status.device:
        attrs["device"] = hub.repeater_status.device
    if hub.repeater_status.wifi_generation:
        attrs["wifi_generation"] = hub.repeater_status.wifi_generation
    if hub.repeater_status.eap is not None:
        attrs["eap"] = hub.repeater_status.eap
    if hub.repeater_status.bare_mode is not None:
        attrs["bare_mode"] = hub.repeater_status.bare_mode
    return attrs if attrs else None


def _repeater_state_is(hub: GLinetHub, states: set) -> bool:

    status = hub.repeater_status
    return status is not None and status.state in states


def _repeater_link_sensor_available(hub: GLinetHub) -> bool:
    return _repeater_state_is(
        hub,
        {
            RepeaterState.CONNECTING,
            RepeaterState.CONNECTED,
            RepeaterState.WAN_AVAILABLE,
        },
    )


def _repeater_network_sensor_available(hub: GLinetHub) -> bool:
    return _repeater_state_is(
        hub,
        {
            RepeaterState.CONNECTED,
            RepeaterState.WAN_AVAILABLE,
        },
    )


def _wan_interfaces(hub: GLinetHub) -> list[dict[str, Any]]:
    interfaces = hub.kmwan_status.get("interfaces", [])
    if not isinstance(interfaces, list):
        return []
    return [iface for iface in interfaces if isinstance(iface, dict)]


def _wan_interface_label(interface_name: str) -> str:
    return WAN_INTERFACE_NAMES.get(interface_name, interface_name)


def _wan_interface_by_name(hub: GLinetHub, interface_name: str) -> dict[str, Any] | None:
    if interface_name == "modem_0001" and getattr(hub, "is_firmware_4_9_or_above", False):
        for candidate in ("modem_0001_s1", "modem_0001_s2"):
            entry = _wan_lookup_exact(hub, candidate)
            if entry is not None and entry.get("status_v4") == 0:
                return entry
        for candidate in ("modem_0001_s1", "modem_0001_s2"):
            entry = _wan_lookup_exact(hub, candidate)
            if entry is not None:
                return entry
        return None
    return _wan_lookup_exact(hub, interface_name)


def _wan_lookup_exact(hub: GLinetHub, interface_name: str) -> dict[str, Any] | None:
    for interface in _wan_interfaces(hub):
        if interface.get("interface") == interface_name:
            return interface
    return None


def _wan_protocol_field(protocol: str) -> str:
    return "status_v6" if protocol == "ipv6" else "status_v4"


_WAN_PROTOCOL_LABELS: dict[int, str] = {
    0: "Up",
    1: "Down",
}


def _wan_protocol_status(interface: dict[str, Any] | None, protocol: str) -> str:
    if interface is None:
        return "Unknown"
    value = interface.get(_wan_protocol_field(protocol))
    if not isinstance(value, int):
        return "Unknown"
    return _WAN_PROTOCOL_LABELS.get(value, "Unknown")


def _wan_monitor_parts(monitor: str) -> tuple[str, str] | None:
    interface, separator, protocol = monitor.partition(":")
    if not separator or protocol not in {"ipv4", "ipv6"} or not interface:
        return None
    return interface, protocol


def _calc_usage_percent(total: Any, free: Any) -> float | None:
    if not isinstance(total, (int, float)) or total <= 0:
        return None
    if not isinstance(free, (int, float)) or free < 0:
        return None
    value = 100 * (1 - free / total)
    return value if 0 <= value <= 100 else None


def _mcu_value(hub: GLinetHub, key: str) -> Any:
    status = hub.router_status
    if status is None:
        return None
    return status.mcu.get(key)


_BATTERY_CHARGING_LABELS: dict[int, str] = {
    1: "charging",
    0: "not_charging",
}


def _battery_charging_status(hub: GLinetHub) -> str | None:
    value = _mcu_value(hub, "charging_status")
    if isinstance(value, int):
        return _BATTERY_CHARGING_LABELS.get(value)
    if value == 0:
        return "not_charging"
    return None


def _serving_rat_present(hub: GLinetHub, rat: str) -> bool:
    """True when the router reports a serving cell for this RAT."""
    status = getattr(hub, "cellular_status", None)
    modems = status.get("modems", []) if isinstance(status, dict) else []
    if not any(_modem_cell_info(modem) for modem in modems):
        return True
    return bool(_cellular_rat_cell(hub, rat))


def _sensor_is_enabled(hub: GLinetHub, description: HubSensorEntityDescription) -> bool:
    if description.key in {"cellular_ipv4", "cellular_ipv6"}:
        monitors = hub.wan_status_monitors
        protocol = "ipv4" if description.key == "cellular_ipv4" else "ipv6"
        if monitors is None:
            return any(iface.get("interface") == "modem_0001" for iface in _wan_interfaces(hub))
        return f"modem_0001:{protocol}" in monitors

    rat = CELLULAR_RAT_SENSOR_KEYS.get(description.key)
    if rat is not None:
        return hub.feature_enabled(FEATURE_CELLULAR) and _serving_rat_present(hub, rat)

    if description.key in LEGACY_CELLULAR_SENSOR_KEYS:
        # The legacy overall-signal sensors were dropped in v1.6.1 because
        # firmware 4.9 no longer reports the underlying values. Firmware 4.8
        # still does, so keep exposing them there. Without this gate the
        # sensors would be registered on every firmware version while the
        # registry cleanup (firmware 4.9+ only) would leave stale entries
        # behind on 4.8, showing them as "unavailable" in Home Assistant.
        if not hub.feature_enabled(FEATURE_CELLULAR):
            return False
        return not getattr(hub, "is_firmware_4_9_or_above", False)

    feature = FEATURE_SENSOR_MAP.get(description.key)
    return feature is None or hub.feature_enabled(feature)


def _resolve_uptime(seconds_uptime: float, last_value: datetime | None) -> datetime:
    delta_uptime = utcnow() - timedelta(seconds=seconds_uptime)
    if not last_value or abs((delta_uptime - last_value).total_seconds()) > 15:
        return delta_uptime
    return last_value
