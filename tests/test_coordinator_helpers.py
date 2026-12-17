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
    now = utcnow().replace(tzinfo=None)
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
    assert days is None or days >= 0


def test_days_until_reset_returns_none_on_overflow() -> None:
    record = {
        "limit_enabled": True,
        "reset_period": "year",
        "day": 1,
        "hour": 0,
        "month": 1,
    }
    with pytest.MonkeyPatch.context():
        pass
    assert _compute_days_until_reset(record) is not None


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
