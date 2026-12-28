from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.glinet_router.api.modules.clients import ClientsModule, _is_online
from custom_components.glinet_router.api.modules.system import SystemModule


def _module(cls, response):
    module = cls(SimpleNamespace(_firmware_version=None))
    module._call = AsyncMock(return_value=response)
    return module


async def test_get_info_decodes_firmware(monkeypatch) -> None:
    import custom_components.glinet_router.api.modules.system as system_module

    calls = []
    monkeypatch.setattr(
        system_module, "decode_firmware_version", lambda v: calls.append(v) or (4, 8, 0, 0)
    )
    client = SimpleNamespace(_firmware_version=None)
    module = SystemModule(client)
    module._call = AsyncMock(
        return_value={
            "model": "MR200",
            "firmware_version": "4.8.0",
            "mac": "AA:BB",
            "sn": "123",
            "device_id": "dev",
        }
    )

    info = await module.get_info()

    assert calls == ["4.8.0"]
    assert client._firmware_version == (4, 8, 0, 0)
    assert info.model == "MR200"
    assert info.mac == "AA:BB"


async def test_get_info_skips_empty_firmware() -> None:
    client = SimpleNamespace(_firmware_version=None)
    module = SystemModule(client)
    module._call = AsyncMock(return_value={"model": "X"})

    info = await module.get_info()

    assert client._firmware_version is None
    assert info.firmware_version == ""


async def test_get_status_reads_nested_system_block() -> None:
    module = _module(
        SystemModule,
        {
            "system": {
                "uptime": 10,
                "loadavg": [1, 2, 3],
                "memory_total": 100,
                "memory_free": 40,
                "memory_buff_cache": 5,
                "flash_total": 200,
                "flash_free": 100,
                "temp": 42,
                "mcu": {"abnormal": 1},
            }
        },
    )

    status = await module.get_status()

    assert status.uptime == 10
    assert status.load_average == [1, 2, 3]
    assert status.memory_total == 100
    assert status.memory_buffered == 5
    assert status.temperature == 42
    assert status.flash_total == 200
    assert status.mcu == {"abnormal": 1}


async def test_get_status_prefers_top_level_and_cpu_temperature() -> None:
    module = _module(
        SystemModule,
        {
            "uptime": 99,
            "load_average": [4, 5, 6],
            "cpu": {"temperature": 55},
            "network": [{"interface": "wan"}],
        },
    )

    status = await module.get_status()

    assert status.uptime == 99
    assert status.load_average == [4, 5, 6]
    assert status.temperature == 55
    assert status.network == [{"interface": "wan"}]


async def test_get_status_falls_back_to_top_level_temperature() -> None:
    module = _module(SystemModule, {"temperature": 60})

    status = await module.get_status()

    assert status.temperature == 60


async def test_system_helpers() -> None:
    module = _module(SystemModule, {"ok": 1})

    assert await module.get_load() == {"ok": 1}
    assert await module.get_kmwan_status() == {"ok": 1}
    assert await module.reboot(5) == {"ok": 1}
    module._call.assert_awaited_with("system", "reboot", {"delay": 5})


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, False),
        (True, True),
        (False, False),
        (1, True),
        (0, False),
        ("1", True),
        ("true", True),
        ("yes", True),
        ("on", True),
        ("off", False),
        ([], False),
    ],
)
def test_is_online_coercion(value, expected) -> None:
    assert _is_online(value) is expected


async def test_clients_get_list_and_online() -> None:
    module = _module(
        ClientsModule,
        {
            "clients": [
                {"mac": "aa", "online": True},
                {"mac": "bb", "online": False},
                {"mac": "cc", "online": "1"},
            ]
        },
    )

    assert await module.get_list() == {
        "clients": [
            {"mac": "aa", "online": True},
            {"mac": "bb", "online": False},
            {"mac": "cc", "online": "1"},
        ]
    }

    online = await module.get_online()
    assert set(online) == {"aa", "cc"}


async def test_clients_clear_cache() -> None:
    module = _module(ClientsModule, {"ok": 1})
    assert await module.clear_cache() == {"ok": 1}
