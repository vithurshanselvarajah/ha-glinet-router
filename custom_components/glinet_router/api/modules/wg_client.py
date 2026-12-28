from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..const import FIRMWARE_4_9
from ..utils import as_dict, as_dict_list
from .base import BaseModule
from .vpn_client import VpnClientModule as VpnClientModule

if TYPE_CHECKING:
    from ..client import GLinetApiClient


class WireGuardModule(BaseModule):
    async def get_all_config_list(self) -> dict[str, Any]:
        response = await self._call("wg-client", "get_all_config_list")
        return dict(response)

    async def get_status(self) -> dict[str, Any]:
        response = await self._call("wg-client", "get_status")
        return dict(response)


class WgClientModule(BaseModule):
    def __init__(self, client: GLinetApiClient) -> None:
        super().__init__(client)
        self.wireguard = WireGuardModule(client)
        self.vpn_client = VpnClientModule(client)

    async def get_wireguard_clients(self) -> list[dict[str, Any]]:
        response = await self.wireguard.get_all_config_list()
        configs: list[dict[str, Any]] = []
        for item in as_dict_list(as_dict(response).get("config_list")):
            group_id = item.get("group_id")
            group_name = item.get("group_name")
            if group_id is None or group_name is None:
                continue
            for peer in as_dict_list(item.get("peers")):
                peer_id = peer.get("peer_id")
                if peer_id is None:
                    continue
                configs.append(
                    {
                        "name": f"{group_name}/{peer.get('name', peer_id)}",
                        "group_id": group_id,
                        "peer_id": peer_id,
                        "tunnel_id": peer.get("tunnel_id"),
                    }
                )
        return configs

    async def get_wireguard_state(self) -> list[dict[str, Any]]:
        if await self._client._is_firmware_at_least(FIRMWARE_4_9):
            response = await self.vpn_client.get_status()
            return as_dict_list(as_dict(response).get("status_list"))

        payload: Any = await self.wireguard.get_status()
        if isinstance(payload, list):
            return as_dict_list(payload)
        return [as_dict(payload)]

    async def start_wireguard_client(self, group_id: int, peer_id: int) -> dict[str, Any]:
        return await self._toggle_wireguard_client(group_id, peer_id, True)

    async def stop_wireguard_client(self, group_id: int, peer_id: int) -> dict[str, Any]:
        return await self._toggle_wireguard_client(group_id, peer_id, False)

    async def _toggle_wireguard_client(
        self, group_id: int, peer_id: int, enabled: bool
    ) -> dict[str, Any]:
        if await self._client._is_firmware_at_least(FIRMWARE_4_9):
            return await self.vpn_client.set_tunnel_by_peer(
                enabled=enabled,
                tunnel_type="wireguard",
                group_id=group_id,
                peer_id=peer_id,
            )

        return await self.vpn_client.set_tunnel(peer_id, enabled)
