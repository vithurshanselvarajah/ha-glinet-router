from __future__ import annotations

from typing import Any

import pytest

from custom_components.glinet_router.hub_helpers import _merge_modem_lists, _modem_key


@pytest.mark.parametrize(
    ("info_modems", "status_modems"),
    [
        ([{"model": "no-bus"}], []),
        ([], [{"model": "no-bus"}]),
        ([{}, {"bus": ""}, {"bus": None}, {"bus": 0}], [{"bus": ""}]),
        (["not-a-dict", None, 7], [{"bus": "1-1"}]),
        ([{"bus": "1-1"}], [{"bus": None, "model": "x"}]),
    ],
)
def test_merge_modem_lists_drops_entries_without_a_bus(
    info_modems: list[Any], status_modems: list[Any]
) -> None:
    merged = _merge_modem_lists(info_modems, status_modems)

    # fetch_cellular_status reads modem["bus"] unconditionally on pre-4.9
    # firmware, so every merged record must carry a usable bus.
    for modem in merged:
        assert isinstance(modem, dict)
        assert modem.get("bus")


def test_merge_modem_lists_keeps_every_bus_bearing_entry() -> None:
    merged = _merge_modem_lists(
        [{"bus": "1-1", "model": "a"}, {"model": "dropped"}],
        [{"bus": "2-1", "status": 0}],
    )

    assert [modem["bus"] for modem in merged] == ["1-1", "2-1"]


def test_merge_modem_lists_combines_same_bus_and_slot() -> None:
    merged = _merge_modem_lists(
        [{"bus": "1-1", "slot": 1, "model": "a"}],
        [{"bus": "1-1", "slot": 1, "status": 0}],
    )

    assert merged == [{"bus": "1-1", "slot": 1, "model": "a", "status": 0}]


def test_merge_modem_lists_separates_same_bus_with_different_slots() -> None:
    merged = _merge_modem_lists(
        [{"bus": "1-1", "slot": 1}, {"bus": "1-1", "slot": 2}],
        [],
    )

    assert len(merged) == 2
    assert _modem_key(merged[0]) != _modem_key(merged[1])
