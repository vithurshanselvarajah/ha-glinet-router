# System Sensors (Core)

The integration exposes system status sensors that are always available regardless of optional feature selection.

## Router Diagnostics

| Entity | Source | Notes |
| --- | --- | --- |
| **CPU temperature** | `system/get_status` | Diagnostic sensor, in °C. Available when supported by the router. |
| **Load avg (1m)** | `system/get_status` | Diagnostic sensor. Dimensionless, so it has no unit; reported to two decimal places. **Disabled by default.** |
| **Load avg (5m)** | `system/get_status` | Diagnostic sensor. Dimensionless. **Disabled by default.** |
| **Load avg (15m)** | `system/get_status` | Diagnostic sensor. Dimensionless. **Disabled by default.** |
| **Memory usage** | `system/get_status` | Percentage (`%`), calculated from total/free memory and rounded to two decimal places (the sensor's suggested display precision). Total and free bytes are exposed as attributes. |
| **Flash usage** | `system/get_status` | Percentage (`%`), calculated from total/free flash and rounded to two decimal places. |
| **Uptime** | `system/get_status` | Timestamp sensor. |
| **Fan speed** | `fan/get_status` | Diagnostic sensor showing current fan RPM, with `running` and `temperature_threshold` attributes. Available on routers with a fan. |
| **Fan threshold temperature** | `fan/get_config` | Diagnostic sensor showing the current fan temperature threshold. Available on routers with a fan. |

> Load averages and memory/flash usage are diagnostic sensors with a
> `measurement` state class, so Home Assistant keeps long-term statistics for
> them. The load averages are disabled by default because they change on every
> poll; enable them from the entity settings when you are investigating load.

## Internet and Traffic

| Entity | Source | Notes |
| --- | --- | --- |
| **WAN status (per interface)** | `kmwan/get_status` | One sensor per detected WAN interface (e.g., Ethernet 1, Ethernet 2, Repeater, Cellular, Tethering). Reports `Up`, `Down`, or `Unknown`. Specific interfaces and protocols (IPv4/IPv6) can be configured via the **WAN Status Monitors** option in the options flow. |
| **Connected clients** | `clients/get_list`, filtered on `online` | Count of currently online tracked clients. Unitless: Home Assistant has no unit for a count, and giving it one would break its long-term statistics. |

## Client Bandwidth

Each tracked client includes diagnostic sensors attached to the client device:

| Entity | Notes |
| --- | --- |
| **Download rate** | Current download bandwidth. **Disabled by default** — it changes on every poll and is rarely wanted. |
| **Upload rate** | Current upload bandwidth. **Disabled by default.** |
| **Total download** | Cumulative bytes downloaded by this client. `total_increasing`, so it works with the utility meter helper and long-term statistics. Enabled by default. |
| **Total upload** | Cumulative bytes uploaded by this client. Enabled by default. |
| **IP address** | Current IP address of the client. |

These sensors are created only when the router reports bandwidth fields in the
client list. Rates come straight from the router's `rx`/`tx` fields and are
`None` when the router does not report them; the integration does not derive
them from poll-to-poll deltas. Byte counters are rounded to the nearest
kilobyte so the recorder stores a row only when the value meaningfully changes.

Both sections above are derived from the client list, so **Connected clients**,
the four WAN traffic sensors, and every per-client sensor are absent while
**Track devices** is off for that router. See
[Device Trackers](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/device-trackers).

## Related Pages

- [Entity Reference parent page](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/entities)
- [Switches](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/core-switches) — WiFi and LED core switches.
- [Binary Sensors](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/core-binary-sensors) — Fan status, repeater, and parental override sensors.
