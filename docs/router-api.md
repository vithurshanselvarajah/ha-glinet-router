# Router API Notes

The bundled API client follows the GL.iNet firmware JSON-RPC API. This page and [Modem API](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/modem-api) record the endpoints the integration relies on.

## Endpoint

All requests are posted to:

```text
http://<router-address>/rpc
```

## Authentication

The router uses JSON-RPC challenge-response authentication.

1. Call `challenge` with username `root`.
2. Read `alg`, `salt`, and `nonce`.
3. Generate a Unix-style password hash using the algorithm requested by `alg`.
4. Hash `username:cipherPassword:nonce`.
5. Call `login` with the generated hash.
6. Store the returned `sid`.

Authenticated calls use JSON-RPC method `call` and pass:

```text
sid, module-name, function-name, optional parameters
```

## Implemented Modules

- `system`: router info, status, reboot.
- `kmwan`: GL.iNet KMWAN config, interface status, and sensitivity settings. Its `get_status` also provides per-interface WAN status, surfaced as `system.get_kmwan_status` for the WAN status sensors.
- `clients`: client list (`get_list`, filtered locally on `online`).
- `wifi`: interface config and enable/disable.
- `mwan3`: GL.iNet MWAN3 config, interface status, and per-interface detection settings.
- `upgrade`: Firmware update check, online status, and online firmware upgrade calls. The integration uses the firmware release note from `check_firmware_online` to populate Home Assistant's native update entity when available.
- `wg-client` / `vpn-client`: Optional WireGuard client support across older and newer firmware.
- `ovpn-client` / `vpn-client`: Hybrid OpenVPN client support. Discovers profiles via `ovpn-client` and manages state via the unified `vpn-client` tunnel API.
- `wg-server`: Optional WireGuard server status and control.
- `ovpn-server`: Optional OpenVPN server status and control.
- `tailscale`: Tailscale config and state.
- `modem`: optional cellular status.
- `repeater`: optional repeater mode status, configuration, WiFi scan, connect/disconnect, and saved AP management.
- `modem` (SMS): optional text message list, send, and delete are part of the `modem` module (`get_sms_list`, `send_sms`, `remove_sms`).
- `zerotier`: ZeroTier config and state.
- `adguardhome`: AdGuard Home config and state.
- `firewall`: firewall rules, port forwarding, and DMZ management.
- `parental-control`, `black_white_list`, `fan`, `led`, `macclone`, `diag`: parental/access control, smart fan, system LED, MAC clone, and diagnostics helpers.
- `mcu`: Optional battery warning config and OLED screen display config. Battery live status is reported by `system/get_status` under `mcu`.

## Related Pages

- [KMWAN](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/kmwan) — KMWAN multi-WAN services.
- [MWAN3](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/mwan3) — MWAN3 multi-WAN services.
- [Modem API Coverage](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/modem-api) — Cellular modem API.
