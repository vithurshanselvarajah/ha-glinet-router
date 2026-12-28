import asyncio
from typing import Any

from ..exceptions import APIClientError
from ..models import TailscaleConnection
from .base import BaseModule


def _status_value(state: Any) -> int | None:
    """Return the numeric status from a ``get_status`` payload, if it has one."""
    if isinstance(state, list):
        state = state[0] if state else None
    if not isinstance(state, dict):
        return None
    raw = state.get("status", TailscaleConnection.DISCONNECTED.value)
    if isinstance(raw, bool):
        return int(raw)
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str):
        try:
            return int(raw.strip())
        except ValueError:
            return None
    return None


class TailscaleModule(BaseModule):
    async def get_config(self) -> dict[str, Any]:
        response = await self._call("tailscale", "get_config")
        return dict(response)

    async def set_config(self, config: dict[str, Any]) -> dict[str, Any]:
        response = await self._call("tailscale", "set_config", config)
        return dict(response)

    async def get_status(self) -> dict[str, Any] | list[Any]:
        response = await self._call("tailscale", "get_status")
        if isinstance(response, list):
            return response
        return dict(response)

    async def get_connection(self) -> TailscaleConnection:
        state = await self.get_status()
        try:
            return TailscaleConnection(_status_value(state))
        except ValueError:
            return TailscaleConnection.DISCONNECTED

    async def is_configured(self) -> bool:
        try:
            status = await self.get_status()
        except APIClientError:
            return False
        if status:
            return True
        try:
            config = await self.get_config()
            return bool(config)
        except APIClientError:
            return False

    async def get_details(self) -> dict[str, Any] | None:
        if not await self.is_configured():
            return None
        config = await self.get_config()
        return {
            "config": dict(config) if isinstance(config, dict) else {},
            "connection": await self.get_connection(),
        }

    async def connect(self, depth: int = 0) -> bool:
        if depth > 10:
            raise ConnectionError("Tailscale attempted to connect 10 times with no success")
        response = await self.get_status()
        status = _status_value(response)
        if status in (None, TailscaleConnection.DISCONNECTED.value):
            # Nothing enabled yet (or an empty status payload): turn the service on.
            await self.set_config({"enabled": True})
            if depth > 0:
                await asyncio.sleep(0.3)
            return await self.connect(depth + 1)
        if status == TailscaleConnection.CONNECTED.value:
            return True
        if status == TailscaleConnection.CONNECTING.value:
            await asyncio.sleep(3)
            latest = await self.get_status()
            if _status_value(latest) != TailscaleConnection.CONNECTED.value:
                raise ConnectionError(
                    "Tailscale did not become connected after reporting connecting"
                )
            return True
        if status in {
            TailscaleConnection.LOGIN_REQUIRED.value,
            TailscaleConnection.AUTHORIZATION_REQUIRED.value,
        }:
            raise ConnectionAbortedError("Tailscale authorization is incomplete")
        raise ConnectionError(f"Unknown tailscale status: {status}")

    async def disconnect(self, depth: int = 0) -> bool:
        if depth > 10:
            raise ConnectionError("Tailscale attempted to disconnect 10 times with no success")
        response = await self.get_status()
        status = _status_value(response)
        if status in (
            None,
            TailscaleConnection.DISCONNECTED.value,
        ):
            return True
        if status in {
            TailscaleConnection.CONNECTED.value,
            TailscaleConnection.CONNECTING.value,
        }:
            await self.set_config({"enabled": False})
            if depth > 0:
                await asyncio.sleep(0.3)
            return await self.disconnect(depth + 1)
        if status in {
            TailscaleConnection.LOGIN_REQUIRED.value,
            TailscaleConnection.AUTHORIZATION_REQUIRED.value,
        }:
            raise ConnectionAbortedError("Tailscale authorization is incomplete")
        return True
