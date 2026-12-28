# Buttons

The integration always registers two buttons (Reboot and Fan test). Enabling the Repeater feature adds two more (Disconnect repeater and Scan WiFi networks).

| Entity | Source | Notes |
| --- | --- | --- |
| **Reboot** | `system/reboot` | Reboots the router immediately. |
| **Fan test** | `fan/set_test` | Diagnostic button to run the fan at full speed for 10 seconds. Available on routers with an active fan. |

## Related Pages

- [Entity Reference parent page](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/entities)
- [Update](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/update-entity) — Firmware update entity.
- [Device Trackers](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/device-trackers) — Per-client device tracking.
