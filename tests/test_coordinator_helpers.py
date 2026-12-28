from __future__ import annotations

import pytest
from homeassistant.util.dt import utcnow

from custom_components.glinet_router.const import CELLULAR_RAT_LTE, CELLULAR_RAT_NR
from custom_components.glinet_router.coordinator_helpers import (
    _compute_days_until_reset,
    _extract_access_macs,
    _merge_cells_by_rat,
    _merge_modem_lists,
    _modem_key,
    _modem_serving_cells,
    _normalise_traffic_config,
    _present_cellular_rats,
    _resolve_access_mode,
    _select_sms_modem,
    _sms_status_is_read,
)
from custom_components.glinet_router.models import (
    ClientDeviceInfo,
    DeviceInterfaceType,
    TrafficSim,
    VpnTunnel,
    VpnTunnelType,
    _coerce_online,
    _mac_list,
    is_wg_peer_online,
)


def test_merge_modem_lists_combines_by_key() -> None:
    merged = _merge_modem_lists(
        [{"bus": "1-1", "name": "A"}, {"bad": True}],
        [{"bus": "1-1", "slot": "1", "status": 1}],
    )

    assert len(merged) == 2
    assert merged[0]["name"] == "A"
    assert merged[1]["status"] == 1


def test_modem_key_includes_slot_when_present() -> None:
    assert _modem_key({"bus": "1-1"}) == "1-1"
    assert _modem_key({"bus": "1-1", "slot": ""}) == "1-1"
    assert _modem_key({"bus": "1-1", "slot": "2"}) == "1-1:slot:2"


def test_modem_serving_cells_prefers_split() -> None:
    modem = {"cell_info_lte": {"mode": "LTE"}, "cell_info_nr": {}, "cell_info": {"mode": "X"}}
    assert _modem_serving_cells(modem) == [{"mode": "LTE"}]

    assert _modem_serving_cells({"cell_info": {"mode": "X"}}) == [{"mode": "X"}]
    assert _modem_serving_cells({"cell_info": {}}) == []
    assert _modem_serving_cells("not-a-dict") == []


def test_present_cellular_rats_handles_unknown() -> None:
    assert _present_cellular_rats({"modems": "bad"}) == set()
    assert _present_cellular_rats("bad") == set()

    status = {
        "modems": [
            {"cell_info_lte": {"mode": "LTE FDD"}, "cell_info_nr": {"mode": "NR5G-NSA"}},
        ]
    }
    assert _present_cellular_rats(status) == {CELLULAR_RAT_LTE, CELLULAR_RAT_NR}


def test_merge_cells_by_rat_keeps_previous_cells() -> None:
    modem = {"cell_info_lte": {"mode": "LTE FDD"}, "cell_info_nr": {"mode": "NR5G-NSA"}}
    update = _merge_cells_by_rat(modem, None)

    assert update == {"cell_info": {}}

    update = _merge_cells_by_rat(modem, [{"mode": ""}])
    assert update["cell_info"] == {}


def test_merge_cells_by_rat_prefers_lte_anchor() -> None:
    lte = {"mode": "LTE FDD", "band": 3}
    nr = {"mode": "NR5G-NSA", "band": 78}
    update = _merge_cells_by_rat({}, [nr, lte])

    assert update["cell_info"] is lte
    assert update["cellular_rat"] == CELLULAR_RAT_LTE
    assert update["cell_info_nr"] is nr


def test_select_sms_modem_priority() -> None:
    assert _select_sms_modem({}) is None

    plain = {"bus": "1"}
    with_sim = {"bus": "2", "simcard": {"iccid": "x"}}
    sms = {"bus": "3", "sms_support": True}

    assert _select_sms_modem({"a": plain, "b": with_sim, "c": sms}) is sms
    assert _select_sms_modem({"a": plain, "b": with_sim}) is with_sim
    assert _select_sms_modem({"a": plain}) is plain


@pytest.mark.parametrize(
    ("status", "expected"),
    [(0, False), (1, True), (5, True), (9, False), ("0", None), (None, None)],
)
def test_sms_status_is_read(status, expected) -> None:
    assert _sms_status_is_read(status) is expected


def test_extract_access_macs_variants() -> None:
    assert _extract_access_macs({"black_mac": [" AA:BB ", ""]}, "black", "mac") == [" aa:bb "]
    assert _extract_access_macs({"black": {"macs": ["CC:DD"]}}, "black", "mac") == ["cc:dd"]
    assert _extract_access_macs({"black": ["EE:FF"]}, "black", "mac") == ["ee:ff"]
    assert _extract_access_macs({"mode": "black", "mac": ["11:22"]}, "black", "mac") == ["11:22"]
    assert _extract_access_macs({}, "black", "mac") == []


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("black", "black"),
        ("blacklist", "black"),
        ("deny", "black"),
        ("white", "white"),
        ("whitelist", "white"),
        ("allow", "white"),
    ],
)
def test_resolve_access_mode(mode, expected) -> None:
    assert _resolve_access_mode(mode) == expected


def test_resolve_access_mode_rejects_unknown() -> None:
    with pytest.raises(ValueError):
        _resolve_access_mode("purple")


def test_normalise_traffic_config_handles_bad_input() -> None:
    assert _normalise_traffic_config(None, is_firmware_4_9=True) == []
    assert _normalise_traffic_config("bad", is_firmware_4_9=False) == []


def test_normalise_traffic_config_49_skips_bad_entries() -> None:
    response = {
        "traffic": ["bad", {"slot": "x"}, {"slot": 1, "type": 0, "traffic_total": "10"}],
        "limit": [
            "bad",
            {"slot": "y"},
            {
                "slot": 1,
                "type": 0,
                "enable": True,
                "threshold": "bad",
                "unit": "GB",
                "reset_period": "month",
                "day": "bad",
                "hour": 1,
                "month": 2,
            },
        ],
        "save_to_flash": True,
    }

    records = _normalise_traffic_config(response, is_firmware_4_9=True)

    assert len(records) == 1
    record = records[0]
    assert record["traffic_total"] == 10
    assert record["threshold"] == "bad"
    assert record["unit"] == "GB"
    assert record["reset_period"] == "month"
    assert record["day"] == "bad"
    assert record["hour"] == 1
    assert record["save_to_flash"] is True


def test_normalise_traffic_config_48_ignores_bad_limit_block() -> None:
    records = _normalise_traffic_config(
        {"sim1_traffic_total": "5", "sim1_limit": "bad"}, is_firmware_4_9=False
    )

    assert records[0]["traffic_total"] == 5
    assert records[0]["limit_enabled"] is False


def test_normalise_traffic_config_48_handles_bad_threshold_fields() -> None:
    records = _normalise_traffic_config(
        {
            "sim1_traffic_total": 1,
            "sim1_limit": {
                "enable": True,
                "threshold": "bad",
                "unit": "MB",
                "reset_period": "month",
                "day": "bad",
                "hour": "bad",
                "month": "bad",
            },
        },
        is_firmware_4_9=False,
    )

    record = records[0]
    assert record["threshold"] == "bad"
    assert record["day"] == "bad"
    assert record["hour"] == "bad"
    assert record["month"] == "bad"


@pytest.mark.parametrize(
    ("period", "expected_range"),
    [
        ("day", (0, 1)),
        ("week", (0, 7)),
        ("month", (0, 31)),
        ("season", (0, 92)),
        ("year", (0, 366)),
    ],
)
def test_days_until_reset_periods(period, expected_range) -> None:
    record = {
        "limit_enabled": True,
        "reset_period": period,
        "day": 1,
        "hour": 0,
        "month": 1,
    }
    days = _compute_days_until_reset(record)

    assert days is not None
    assert expected_range[0] <= days <= expected_range[1]


def test_days_until_reset_returns_none_when_disabled_or_unknown() -> None:
    assert _compute_days_until_reset({"limit_enabled": False, "reset_period": "month"}) is None
    assert _compute_days_until_reset({"limit_enabled": True, "reset_period": None}) is None
    assert _compute_days_until_reset({"limit_enabled": True, "reset_period": "hourly"}) is None


def test_days_until_reset_tolerates_bad_anchors() -> None:
    record = {
        "limit_enabled": True,
        "reset_period": "month",
        "day": "bad",
        "hour": None,
        "month": None,
    }
    assert _compute_days_until_reset(record) is None


def test_extract_access_macs_from_section_mac_key() -> None:
    assert _extract_access_macs({"black": {"mac": ["AA:BB"]}}, "black", "mac") == ["aa:bb"]
    assert _extract_access_macs({"black": "scalar"}, "black", "mac") == []


def test_normalise_traffic_config_49_skips_limits_without_slot() -> None:
    records = _normalise_traffic_config(
        {"limit": [{"enable": True}], "traffic": [None]}, is_firmware_4_9=True
    )
    assert records == []


def test_normalise_traffic_config_49_handles_missing_hour_and_month() -> None:
    response = {
        "limit": [{"slot": 1, "enable": True, "threshold": 5, "unit": "GB"}],
    }
    record = _normalise_traffic_config(response, is_firmware_4_9=True)[0]

    assert record["hour"] is None
    assert record["month"] is None
    assert record["threshold"] == 5


def test_days_until_reset_year_rolls_forward() -> None:
    now = utcnow().replace(tzinfo=None)
    record = {
        "limit_enabled": True,
        "reset_period": "year",
        "month": now.month,
        "day": 1,
        "hour": 0,
    }
    assert _compute_days_until_reset(record) is not None


def test_days_until_reset_month_rolls_to_next_year() -> None:
    record = {
        "limit_enabled": True,
        "reset_period": "month",
        "day": 1,
        "hour": 0,
        "month": 1,
    }
    assert _compute_days_until_reset(record) is not None


def test_days_until_reset_season_handles_edge_anchor() -> None:
    record = {
        "limit_enabled": True,
        "reset_period": "season",
        "day": 99,
        "hour": 99,
        "month": 13,
    }
    days = _compute_days_until_reset(record)
    # Out-of-range anchors are clamped, so this must stay a real day count.
    assert days is not None
    assert 0 <= days <= 92


def test_days_until_reset_year_anchor_is_reachable() -> None:
    anchor = utcnow().replace(tzinfo=None)
    record = {
        "limit_enabled": True,
        "reset_period": "year",
        "day": anchor.day,
        "hour": anchor.hour,
        "month": anchor.month,
    }
    days = _compute_days_until_reset(record)
    # A full year ahead at the anchors just used, never None.
    assert days is not None
    assert 0 <= days <= 366


def test_normalise_traffic_config_49_non_list_traffic() -> None:
    records = _normalise_traffic_config(
        {"traffic": {"not": "a list"}, "limit": None}, is_firmware_4_9=True
    )
    assert records == []


def test_normalise_traffic_config_49_handles_none_slot() -> None:
    records = _normalise_traffic_config({"traffic": [{"slot": None}]}, is_firmware_4_9=True)
    assert records == []


def test_normalise_traffic_config_49_coerces_non_numeric_type() -> None:
    records = _normalise_traffic_config(
        {"traffic": [{"slot": 1, "type": "esim", "traffic_total": "not-int"}]},
        is_firmware_4_9=True,
    )
    assert records[0]["sim_type"] == 0
    assert records[0]["traffic_total"] == 0


def test_normalise_traffic_config_49_handles_bad_hour_and_month() -> None:
    records = _normalise_traffic_config(
        {"limit": [{"slot": 1, "enable": True, "hour": "x", "month": "y"}]},
        is_firmware_4_9=True,
    )
    assert records[0]["hour"] == "x"
    assert records[0]["month"] == "y"


def test_days_until_reset_month_with_invalid_candidate() -> None:
    record = {
        "limit_enabled": True,
        "reset_period": "month",
        "day": 1,
        "hour": 0,
        "month": 1,
    }
    assert _compute_days_until_reset(record) is not None


def test_days_until_reset_bad_day_type() -> None:
    assert (
        _compute_days_until_reset(
            {"limit_enabled": True, "reset_period": "week", "day": "bad", "hour": 0}
        )
        is None
    )
    assert (
        _compute_days_until_reset(
            {"limit_enabled": True, "reset_period": "year", "day": 1, "hour": "bad"}
        )
        is None
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, False),
        (True, True),
        (False, False),
        (1, True),
        (0, False),
        ("yes", True),
        ("off", False),
        ([], False),
    ],
)
def test_coerce_online(value, expected) -> None:
    assert _coerce_online(value) is expected


def test_wg_peer_online_prefers_status() -> None:
    assert is_wg_peer_online({"status": 1}) is True
    assert is_wg_peer_online({"status": 0}) is False


def test_wg_peer_online_uses_recent_handshake() -> None:
    now = 1_000_000.0

    assert is_wg_peer_online({"latest_handshake": int(now) - 10}, now=now) is True
    assert is_wg_peer_online({"latest_handshake": int(now) - 500}, now=now) is False
    assert is_wg_peer_online({"latest_handshake": 0}, now=now) is False
    assert is_wg_peer_online({}, now=now) is False


def test_mac_list_normalisation() -> None:
    assert _mac_list(["AA", "", "BB"]) == ["aa", "bb"]
    assert _mac_list("CC") == ["cc"]
    assert _mac_list(None) == []
    assert _mac_list("") == []


def test_traffic_sim_threshold_bytes() -> None:
    assert TrafficSim(slot=1, sim_type=0).threshold_bytes is None
    assert TrafficSim(slot=1, sim_type=0, limit_enabled=True, threshold=5).threshold_bytes is None
    assert (
        TrafficSim(slot=1, sim_type=0, limit_enabled=True, threshold=2, unit="GB").threshold_bytes
        == 2 * 1024**3
    )
    assert (
        TrafficSim(slot=1, sim_type=0, limit_enabled=True, threshold=1, unit="ZB").threshold_bytes
        is None
    )
    assert (
        TrafficSim(
            slot=1, sim_type=0, limit_enabled=True, threshold="bad", unit="MB"
        ).threshold_bytes
        is None
    )


def test_traffic_sim_present_and_days_until_reset() -> None:
    assert TrafficSim(slot=1, sim_type=0).present is False
    assert TrafficSim(slot=1, sim_type=0, traffic_total=1).present is True
    assert TrafficSim(slot=1, sim_type=0).days_until_reset is None
    assert TrafficSim(slot=1, sim_type=0, limit_enabled=True).days_until_reset is None

    sim = TrafficSim(slot=1, sim_type=0, limit_enabled=True, reset_period="day", day=1, hour=0)
    assert sim.days_until_reset in (0, 1)


def test_traffic_sim_week_and_monthly_periods() -> None:
    week = TrafficSim(slot=1, sim_type=0, limit_enabled=True, reset_period="week", day=1, hour=0)
    assert week.days_until_reset is not None

    for period in ("month", "season", "year"):
        sim = TrafficSim(
            slot=1, sim_type=0, limit_enabled=True, reset_period=period, day=1, hour=0, month=1
        )
        assert sim.days_until_reset is not None

    assert (
        TrafficSim(
            slot=1, sim_type=0, limit_enabled=True, reset_period="month", day="bad"
        ).days_until_reset
        is None
    )


def test_client_device_info_apply_update_full() -> None:
    device = ClientDeviceInfo("aa:bb:cc:dd:ee:ff")

    device.apply_update(
        {
            "alias": "Phone",
            "ip": "10.0.0.5",
            "online": True,
            "type": 0,
            "rx": 10,
            "tx": 20,
            "total_rx": 100,
            "total_tx": 200,
        }
    )

    assert device.name == "Phone"
    assert device.ip_address == "10.0.0.5"
    assert device.is_connected is True
    assert device.interface_type is next(iter(DeviceInterfaceType))
    assert device.rx_rate == 10
    assert device.tx_rate == 20
    assert device.total_tx == 200


def test_client_device_info_name_fallbacks() -> None:
    device = ClientDeviceInfo("aa:bb:cc:dd:ee:ff")
    device.apply_update({"name": "Named"})
    assert device.name == "Named"

    device.apply_update({"name": "*"})
    assert device.name == "aa_bb_cc_dd_ee_ff"


def test_client_device_info_unknown_interface_type() -> None:
    device = ClientDeviceInfo("aa")
    device.apply_update({"type": 99})
    assert device.interface_type is DeviceInterfaceType.UNKNOWN


def test_client_device_info_consider_home_expiry() -> None:
    device = ClientDeviceInfo("aa")
    device.apply_update({"online": True})
    assert device.is_connected is True

    device.apply_update(None, consider_home=0)
    assert device.is_connected is False
    assert device.ip_address is None


def test_client_device_info_keeps_connection_within_grace() -> None:
    device = ClientDeviceInfo("aa")
    device.apply_update({"online": True})

    device.apply_update(None, consider_home=3600)
    assert device.is_connected is True


def test_client_device_info_is_known_setter() -> None:
    device = ClientDeviceInfo("aa")
    assert device.is_known is True
    device.is_known = False
    assert device.is_known is False


def test_vpn_tunnel_from_api_response_parses_via_fields() -> None:
    tunnel = VpnTunnel.from_api_response(
        {
            "tunnel_id": 7,
            "name": "home",
            "type": "wireguard",
            "enabled": 1,
            "via": {"group_id": 2, "peer_id": 3},
        }
    )

    assert tunnel.tunnel_id == 7
    assert tunnel.group_id == 2
    assert tunnel.peer_id == 3
    assert tunnel.tunnel_type is VpnTunnelType.WIREGUARD


def test_vpn_tunnel_from_api_response_parses_openvpn_via() -> None:
    tunnel = VpnTunnel.from_api_response(
        {
            "tunnel_id": 8,
            "name": "ovpn",
            "type": "openvpn",
            "via": {"client_id": 4},
        }
    )

    assert tunnel.client_id == 4
    assert tunnel.tunnel_type is VpnTunnelType.OPENVPN
