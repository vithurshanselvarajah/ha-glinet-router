# Firmware Update

The integration exposes a native Home Assistant update entity that surfaces the router's current firmware version and online upgrade metadata.

| Entity | Source | Notes |
| --- | --- | --- |
| **Firmware** | `upgrade/check_firmware_online`, `upgrade/get_config`, `upgrade/upgrade_online` | Native Home Assistant firmware update entity. Links to the GL.iNet firmware download page for the model (`release_url`) and only exposes install when the router provides the required download metadata. |

## Notes

- Release notes are pulled from the router's online firmware metadata when available.
- Install is only exposed when the router provides the required download metadata.

## Related Pages

- [Entity Reference parent page](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/entities)
- [Buttons](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/buttons) — Reboot and fan test buttons.
