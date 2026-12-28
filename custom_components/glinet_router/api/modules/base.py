from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..const import DEFAULT_TIMEOUT
from ..exceptions import AuthenticationError

if TYPE_CHECKING:
    from ..client import GLinetApiClient


class BaseModule:
    def __init__(self, client: GLinetApiClient) -> None:
        self._client = client

    async def _call(
        self,
        module: str,
        method: str,
        params: dict[str, Any] | list[Any] | None = None,
        timeout_seconds: int = DEFAULT_TIMEOUT,
    ) -> Any:
        if params is None:
            params = {}
        if self._client.sid is None:
            raise AuthenticationError("GL.iNet API call attempted before authentication")
        payload = self._client._build_sid_payload(
            "call", [module, method, params], self._client.sid
        )
        return await self._client._send_request(payload, timeout_seconds=timeout_seconds)
