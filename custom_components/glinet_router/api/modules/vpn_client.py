from __future__ import annotations

from typing import Any

from aiohttp import ClientError

from ..exceptions import APIClientError
from .base import BaseModule


class VpnClientModule(BaseModule):
    async def get_status(self) -> dict[str, Any]:
        response = await self._call("vpn-client", "get_status")
        return dict(response)

    async def get_tunnel(self) -> dict[str, Any]:
        try:
            response = await self._call("vpn-client", "get_tunnel")
        except (APIClientError, ClientError, TimeoutError, OSError):
            # Older firmware has no dashboard tunnels; treat it as "none" so the
            # caller falls back to the per-peer configuration path.
            return {"tunnels": [], "default_tunnels": []}
        return dict(response)

    async def set_tunnel(
        self, tunnel_id: int, enabled: bool, via: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"enabled": enabled, "tunnel_id": tunnel_id}
        if via:
            params["via"] = via
        response = await self._call("vpn-client", "set_tunnel", params)
        return dict(response)

    async def set_tunnel_by_peer(
        self,
        enabled: bool,
        tunnel_type: str,
        group_id: int | None = None,
        peer_id: int | None = None,
        tunnel_id: int | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"enabled": enabled, "type": tunnel_type}
        if group_id is not None:
            params["group_id"] = group_id
        if peer_id is not None:
            params["peer_id"] = peer_id
        if tunnel_id is not None:
            params["tunnel_id"] = tunnel_id
        response = await self._call("vpn-client", "set_tunnel", params)
        return dict(response)
