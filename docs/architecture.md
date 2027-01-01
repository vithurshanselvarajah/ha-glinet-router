# Architecture

`glinet-router` is a Home Assistant custom integration for GL.iNet routers. It uses local polling against the router JSON-RPC endpoint and does not depend on a cloud service.

## Main Modules

- `custom_components/glinet_router/api`: bundled async API client for `/rpc`.
- `custom_components/glinet_router/api/models.py`: strongly-typed dataclasses for API responses.
- `custom_components/glinet_router/config_flow.py`: Home Assistant setup and options flow.
- `custom_components/glinet_router/coordinator.py`: runtime state holder and poller (`GLinetHub`), with helpers in `coordinator_helpers.py`.
- `custom_components/glinet_router/entities`: entity implementations.
- `custom_components/glinet_router/models.py`: local data models shared by the hub and entities.
- `custom_components/glinet_router/services.py`: Service registration and handlers.
- `custom_components/glinet_router/diagnostics.py`: handles generation of sanitized diagnostic snapshot data.

## Runtime Flow

1. The config flow validates the router URL and password.
2. `GLinetHub` authenticates and stores router metadata.
3. The hub fetches system status, per-interface WAN status, firmware update metadata, client list, WiFi, fan, LED, WireGuard, OpenVPN, Tailscale, ZeroTier, AdGuard Home, cellular, firewall, parental control, SMS, and repeater state. By default it awaits each JSON-RPC call in turn, which acts as a native rate-limiter and keeps the router's lighttpd/nginx server from being overwhelmed. The **Faster updates (parallel fetching)** option switches the same calls to `asyncio.gather` for routers that handle concurrent requests. The client list is only fetched when **Track devices** is on for that entry.
4. Home Assistant entities read their values from the strongly-typed dataclasses in the hub.
5. Mutating entities and services call the bundled API client, then refresh affected hub state.

## Polling

The integration polls every 30 seconds by default, managed by a `DataUpdateCoordinator`. The interval is not exposed in the options form, because the value that suits most users is a decision for the integration rather than a per-user setting. An existing `scan_interval` value in the entry options is still honoured, and users who need a different cadence can override it per integration with Home Assistant's custom polling interval support. Automatic entity updates are driven from that single coordinator cycle so the router sees a predictable request rate.

Optional modules (Cellular, SMS, VPNs, WAN policy, AdGuard Home) are handled defensively. If a router does not support an optional API (e.g., no modem present) or if it is disabled in the options flow, the coordinator logs a debug message and skips that data point, ensuring the core integration remains functional.

## Config Flow & Setup

- The config flow (`config_flow.py`) is the only supported setup path — `config_flow: true` is set in `manifest.json`.
- During the user step, the flow calls `process_user_input` which:
  1. Sends a reachability check (`is_router_reachable`) to the router.
  2. Performs a full login (`authenticate` + `system.get_info`) to validate the password.
  3. Discovers available WAN interfaces and rebuilds the WAN monitor selector.
- On success, the unique ID is set to the lowercase, colon-separated MAC address via `format_mac` and the entry is rejected with `already_configured` if that MAC is already present. This guarantees a single config entry per physical router.
- DHCP discovery (`async_step_dhcp`) is configured for hostnames starting with `gl-*` and the GL.iNet OUI `94:83:C4*`. Discovery pre-fills the host field and reuses the validation path with `raise_on_invalid_auth=False` so the user is not blocked by a temporary bad password during discovery.

## Runtime Data

Per the `runtime-data` quality scale rule, the hub instance is stored on `ConfigEntry.runtime_data` (not on `hass.data[DOMAIN]`). All entity platforms read it through `entry.runtime_data`, and platform/entity cleanup uses the standard Home Assistant lifecycle (`async_on_unload`, `entry.async_on_unload`).

## Service Registration

Services are registered once in `async_setup` via `services.async_setup_services`, which reads every `glinet_router` config entry and registers or removes each service according to whether any entry has the relevant feature enabled. Adding or removing an entry re-runs that pass, so a second router can enable services the first one did not. The same pass runs on option changes, adding and removing services as features are enabled or disabled.

## Related Pages

- [Developer Reference](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/developer-reference) — Contributing, tooling, and project structure.
- [Runtime State & Poller (Hub)](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/hub) — Details on the `GLinetHub` and `DataUpdateCoordinator`.
- [Router API Notes](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/router-api) — Endpoints, authentication, and module inventory.
- [Sensor Cleanup](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/sensor-cleanup) — How the integration keeps the entity registry in sync with the router.
