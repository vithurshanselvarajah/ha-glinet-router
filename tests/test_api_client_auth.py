from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from passlib.hash import md5_crypt, sha256_crypt, sha512_crypt

from custom_components.glinet_router.api.client import GLinetApiClient
from custom_components.glinet_router.api.exceptions import (
    AuthenticationError,
    TokenError,
    UnsuccessfulRequest,
)


class _Response:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status = status

    async def json(self, content_type=None):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload

    async def text(self):
        return "text"


def _client() -> GLinetApiClient:
    client = GLinetApiClient.__new__(GLinetApiClient)
    client.sid = "sid"
    client._logged_in = False
    client._firmware_version = None
    client.system = AsyncMock()
    return client


def test_error_payloads_map_to_exceptions() -> None:
    import asyncio

    from custom_components.glinet_router.api.client import _extract_response_data

    with pytest.raises(TokenError):
        asyncio.run(_extract_response_data(_Response({"error": {"code": -1, "message": "x"}})))

    with pytest.raises(AuthenticationError):
        asyncio.run(_extract_response_data(_Response({"error": {"code": -32000, "message": "x"}})))

    from custom_components.glinet_router.api.exceptions import NonZeroResponse

    with pytest.raises(NonZeroResponse):
        asyncio.run(_extract_response_data(_Response({"error": {"code": -5, "message": "x"}})))


def test_unexpected_payload_raises() -> None:
    import asyncio

    from custom_components.glinet_router.api.client import _extract_response_data
    from custom_components.glinet_router.api.exceptions import APIClientError

    with pytest.raises(APIClientError):
        asyncio.run(_extract_response_data(_Response({"unexpected": True})))


def test_http_error_status_raises() -> None:
    import asyncio

    from custom_components.glinet_router.api.client import _extract_response_data

    with pytest.raises(UnsuccessfulRequest):
        asyncio.run(_extract_response_data(_Response({"a": 1}, status=500)))


def test_invalid_json_raises() -> None:
    import asyncio

    from custom_components.glinet_router.api.client import _extract_response_data

    with pytest.raises(UnsuccessfulRequest):
        asyncio.run(_extract_response_data(_Response(ValueError("bad"))))


async def test_ensure_firmware_version_fetches_once() -> None:
    client = _client()
    client._firmware_version = None

    async def get_info():
        client._firmware_version = (4, 8, 0, 0)

    client.system.get_info = get_info

    await client._ensure_firmware_version()
    await client._ensure_firmware_version()

    assert client._firmware_version == (4, 8, 0, 0)


@pytest.mark.parametrize(
    ("fw", "target", "expected"),
    [((4, 8, 0, 0), (4, 9, 0, 0), False), ((4, 9, 1, 0), (4, 9, 0, 0), True)],
)
async def test_is_firmware_at_least(fw, target, expected) -> None:
    client = _client()
    client._firmware_version = fw
    assert await client._is_firmware_at_least(target) is expected


async def test_is_router_reachable_handles_errors() -> None:
    client = _client()
    client._request_challenge = AsyncMock(side_effect=TokenError("x"))
    assert await client.is_router_reachable() is False

    client._request_challenge = AsyncMock(return_value={"alg": 6})
    assert await client.is_router_reachable() is True


@pytest.mark.parametrize(
    ("alg", "hasher"),
    [(1, md5_crypt), (5, sha256_crypt), (6, sha512_crypt)],
)
async def test_authenticate_supports_each_cipher(alg, hasher) -> None:
    client = _client()
    client._request_challenge = AsyncMock(
        return_value={"alg": alg, "salt": "abcd1234", "nonce": "n", "hash-method": "sha256"}
    )
    client._fetch_session_id = AsyncMock(return_value={"sid": "new-sid"})

    await client.authenticate("root", "secret")

    assert client.sid == "new-sid"
    assert client.logged_in is True
    login_hash = client._fetch_session_id.await_args.args[1]
    assert len(login_hash) == 64


async def test_authenticate_rejects_unknown_cipher() -> None:
    client = _client()
    client._request_challenge = AsyncMock(
        return_value={"alg": 9, "salt": "s", "nonce": "n", "hash-method": "md5"}
    )

    with pytest.raises(ValueError):
        await client.authenticate("root", "secret")


async def test_authenticate_rejects_unknown_hash_method() -> None:
    client = _client()
    client._request_challenge = AsyncMock(
        return_value={"alg": 1, "salt": "s", "nonce": "n", "hash-method": "sha1"}
    )

    with pytest.raises(ValueError):
        await client.authenticate("root", "secret")


async def test_authenticate_requires_session_id() -> None:
    client = _client()
    client._request_challenge = AsyncMock(
        return_value={"alg": 1, "salt": "s", "nonce": "n", "hash-method": "md5"}
    )
    client._fetch_session_id = AsyncMock(return_value={})

    with pytest.raises(AuthenticationError):
        await client.authenticate("root", "secret")


@pytest.mark.parametrize("hash_method", ["md5", "sha512"])
async def test_authenticate_supports_each_outer_hash(hash_method) -> None:
    client = _client()
    client._request_challenge = AsyncMock(
        return_value={"alg": 6, "salt": "s", "nonce": "n", "hash-method": hash_method}
    )
    client._fetch_session_id = AsyncMock(return_value={"sid": "s"})

    await client.authenticate("root", "secret")

    length = 32 if hash_method == "md5" else 128
    assert len(client._fetch_session_id.await_args.args[1]) == length


async def test_authenticate_defaults_to_md5_outer_hash() -> None:
    client = _client()
    client._request_challenge = AsyncMock(return_value={"alg": 1, "salt": "s", "nonce": "n"})
    client._fetch_session_id = AsyncMock(return_value={"sid": "s"})

    await client.authenticate("root", "secret")

    assert len(client._fetch_session_id.await_args.args[1]) == 32


@pytest.mark.parametrize(
    ("method", "params", "expected"),
    [
        ("system/get_info", None, ["sid", "system", "get_info", {}]),
        ("call", [1, 2], ["sid", 1, 2]),
        ("call", {"a": 1}, ["sid", {"a": 1}]),
        ("custom", {"a": 1}, ["sid", {"a": 1}]),
        ("custom", [1], ["sid", 1]),
    ],
)
async def test_custom_call_shapes(method, params, expected) -> None:
    client = _client()
    client._send_request = AsyncMock(return_value={"ok": 1})

    assert await client.custom_call(method, params) == {"ok": 1}
    assert client._send_request.await_args.args[0]["params"] == expected


async def test_custom_call_top_level_methods() -> None:
    client = _client()
    client._send_request = AsyncMock(return_value={"ok": 1})

    await client.custom_call("challenge", {"username": "root"})
    payload = client._send_request.await_args.args[0]
    assert payload["method"] == "challenge"
    assert "sid" not in payload["params"]

    with pytest.raises(ValueError):
        await client.custom_call("challenge", [1])


async def test_a_module_call_requires_authentication() -> None:
    from types import SimpleNamespace

    from custom_components.glinet_router.api.exceptions import AuthenticationError
    from custom_components.glinet_router.api.modules.base import BaseModule

    module = BaseModule(SimpleNamespace(sid=None, _build_sid_payload=lambda *a: {}))
    with pytest.raises(AuthenticationError):
        await module._call("system", "get_info")
