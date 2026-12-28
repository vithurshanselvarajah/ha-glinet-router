# Cellular (Optional Feature)

The **Cellular** feature enables useful signal and network monitoring for GL.iNet routers equipped with internal or USB cellular modems.

## Setup Configuration

To enable this feature, check the **Cellular** option under **Enabled Features** in the integration configuration or options flow.

- **Option key**: `cellular`
- **Firmware support**:
  - **Firmware 4.7.x / 4.8.x** uses the aggregate modem API (`modem/get_status` and
    `modem/get_info`). The APN, signal metrics, and the cellular WAN IP
    all come from that single response. The legacy **RSSI** and
    **network** sensors are still registered on 4.8 because the firmware
    still reports the underlying values.
  - **Firmware 4.9+** uses the newer per-slot modem API. Several changes:
    - The 4.9 firmware dropped the legacy **RSSI** reading — the
      `Cellular RSSI` sensor is no longer registered, and the
      **Cellular network** sensor (which duplicated the band) is removed
      entirely. Existing installs have these entities cleaned up
      automatically on the next reload.
    - The cellular WAN IP is sourced from the bodyless
      `modem/get_network_info` call, which returns the IPv4/IPv6 lease
      per active SIM slot under `networks[].ipv4` / `networks[].ipv6`.
    - The APN is no longer carried on the modem status payload. The
      integration now issues a per-bus `modem/get_sim_config` call
      (keyed by ICCID) and merges the APN onto each modem's `simcard`
      so the `Cellular APN` sensor keeps working unchanged.
    - The `kmwan/get_status` response keeps `modem_0001` as a logical
      aggregate that the firmware always reports as Down
      (`status_v4: 1`). The real link state is published under the
      per-slot interfaces `modem_0001_s1` / `modem_0001_s2`. The
      integration transparently resolves the cellular `WanStatusSensor`
      to the active per-slot interface on 4.9+ so the `Cellular status`
      sensor shows Up when the cellular link is actually up.

---

## Exposed Entities

### Sensors

| Entity | Description | 4.8 source | 4.9+ source |
| --- | --- | --- | --- |
| **Cellular WAN IPv4** | The IP address assigned to the cellular internet interface. Hidden when cellular internet is unavailable. | `modem.get_status` → `modems[].network.ipv4.ip` | Bodyless `modem/get_network_info` → `networks[].ipv4.ip` (per active SIM slot). |
| **Cellular WAN IPv6** | The IPv6 address assigned to the cellular internet interface. Hidden when cellular internet is unavailable. | `modem.get_status` → `modems[].network.ipv6.ip` | Bodyless `modem/get_network_info` → `networks[].ipv6.ip`. |
| **Cellular APN** | Access Point Name used for the cellular connection. | `modem.get_status` → `modems[].simcard.apn` | Per-bus `modem/get_sim_config` → ICCID-keyed record → `apn`. |
| **Cellular mode** | Serving air interface: the 4G mode (e.g. `LTE FDD`), `5G NSA` when both radios are serving, or `5G SA` when only NR is serving. | Derived from `modem/get_cells_info` serving cells | Derived from `modem.get_status` → `modems[].cell_info`. |
| **Cellular band 4G** | Serving 4G band number, e.g. `3`. | `modem/get_cells_info` → `servingcell` (non-NR) `band` | Normalized `cell_info.band`, when the mode is not NR. |
| **Cellular band 5G** | Serving 5G band number, e.g. `78`. | `modem/get_cells_info` → `servingcell` (NR) `band` | Normalized `cell_info.band`, when the mode is NR. |
| **Serving cell ID** | Cell identifier as reported by the router (including hexadecimal strings). Not a physical mast identifier. A modem only ever reports one serving cell identity, so this is a single entity: it follows whichever radio is serving, preferring the NR cell when both are present. | `modem/get_cells_info` → matching `servingcell` `id` | Normalized `cell_info.id`, when available. |
| **Cellular RSRP / RSRQ / SINR 4G / 5G** | Per-radio reference signal metrics, in dBm or dB. | `modem/get_cells_info` → matching `servingcell` | Normalized `cell_info` for the radio in use. |
| **Cellular RSSI** | Received Signal Strength Indicator in dBm. **Firmware 4.8 only.** | `modem.get_status` → `modems[].simcard.signal.rssi` | Not registered — the 4.9 firmware no longer reports it. |
| **Cellular network** | Network operator / service type. **Firmware 4.8 only.** | `modem.get_status` → `modems[].simcard.carrier` | Not registered — it duplicated `Cellular band`. |

> **Firmware 4.9+ only**: `Cellular RSSI` and `Cellular network` are no longer registered. The 4.9 firmware no longer surfaces the RSSI value, and `Cellular network` duplicated the band. The per-RAT band sensors above are the canonical replacement. On firmware 4.8 these two sensors remain available, because that firmware still reports the values they read.
>
> The former `Cellular signal` sensor was removed entirely: it resolved through the same `rssi` field as `Cellular RSSI`, so the two entities always reported identical values.

> **Upgrading from 1.6.x**: the aggregate `Cellular band`, `Cellular RSRP`, `Cellular RSRQ` and `Cellular SINR` entities are replaced by the per-RAT sensors, and the aggregate `Cellular cell ID` is replaced by a single `Serving cell ID`. The old entities are removed from the entity registry on the first reload; re-create any dashboard cards or automations that referenced them.

### Dual-SIM switching

Routers with two physical SIM slots expose an **Active SIM** select entity
(`select.<router>_active_sim`) offering `SIM 1` and `SIM 2`.

- It appears only when the modem reports more than one slot, and only while the
  **Cellular** feature is enabled. A single-SIM router never sees it.
- Detection reads `modem/get_slot_config`, whose response contains `sim1`/`sim2`
  objects for the slots that physically exist.
- Changing the option sends `modem/set_slot_config` with `current_sim` and
  `enable_switch: false`. Only those two fields are sent, so the router's
  failover settings (`main_sim`, `failover_interval`, scheduled switching) are
  left untouched.

> Older notes referred to a `modem/set_sim_switch` method. It does not exist on
> firmware 4.8 and answers `-32601 Method not found`; `slot_config` is the
> supported name.

### Per-RAT sensor split

A modem reports one serving cell per radio access technology. The sensors above
are split per RAT so each entity describes a single radio:

| Link state | `Cellular mode` | Entities created |
| --- | --- | --- |
| 4G only | e.g. `LTE FDD` | `... 4G` only |
| 5G NSA | `5G NSA` | both `... 4G` and `... 5G` |
| 5G SA | `5G SA` | `... 5G` only |

Under 5G NSA the firmware 4.7/4.8 `get_cells_info` response reports the LTE
anchor and the NR cell as two `type: servingcell` entries. Both are kept (as
`cell_info_lte` / `cell_info_nr`) instead of discarding whichever the router
listed second.

`Serving cell ID` is the exception to the split: a modem reports only one
serving cell identity, so exposing it per radio produced a 4G entity that was
always populated and a 5G entity that never was. It reads the NR cell first and
falls back to the LTE cell.

Firmware 4.9+ publishes a single normalised `cell_info` per slot, so only the
radio that entry describes is split out — it inherits the mode the firmware
reports (`LTE…` → 4G sensors, `NR…` → 5G sensors). On a 4.9+ router in 5G NSA
that means the `... 5G` entities are populated and the `... 4G` ones are absent,
even though the LTE anchor also exists. `Cellular mode` still reports `5G NSA`,
because it is derived from the NR entry's mode.

Sensors for a radio that is not serving are removed automatically by an
`EntityCleanupRule` ("cellular radio not in use") that runs after every cellular
refresh and on the existing 30-minute cleanup timer. Conversely, sensors for a
radio that starts serving are added at runtime through the
`event_cellular_status_updated` dispatcher event, so switching between 4G, NSA
and SA needs no reload. Unknown cell state — a failed fetch, no modem data, or
the cellular feature switched off — keeps the existing entities rather than
removing them; the rule does not run at all while the feature is disabled.

Firmware before 4.9 requires one extra read-only `get_cells_info` call per modem
bus per update; 4.9+ reuses its existing `cell_info`. Only `type: servingcell` is
selected, never a neighbour. No AT commands or modem settings are used. Cell IDs
are redacted from downloaded diagnostics.

### Per-SIM Traffic & Data Limit Sensors

A `CellularTrafficSensor` triplet is created for **every SIM slot the router actually reports** (i.e. slots whose `traffic_total` is non-zero). Each triplet is a `(slot, sim_type)` keyed bundle of three diagnostics:

| Entity | Description | 4.8 source | 4.9+ source |
| --- | --- | --- | --- |
| **`Cellular SIM {slot} traffic total`** | Cumulative bytes consumed by this SIM since the last reset, reported as bytes (`B`). `TOTAL_INCREASING` state class so Home Assistant can compute deltas / dashboard statistics. | `modem/get_traffic_config` → `sim{slot}_traffic_total` | `modem/get_traffic_config` → `traffic[]`, entry with matching `slot` → `traffic_total` |
| **`Cellular SIM {slot} days until reset`** | Whole-day countdown to the data limit's next reset. `None` when the limit is disabled or the period is unsupported. | `modem/get_traffic_config` → `sim{slot}_limit.{reset_period,day,hour,month}` | `modem/get_traffic_config` → `limit[]`, entry with matching `slot` → `{reset_period,day,hour,month}` |
| **`Cellular SIM {slot} data limit`** | Configured data limit for this SIM, in **bytes**. The router reports the threshold in its own `unit` (`KB`/`MB`/`GB`/`TB`); the integration multiplies by 1024/1024²/1024³/1024⁴ so the value matches the sensor's declared `B` unit and `data_size` device class. `None` when the limit is disabled or the unit is unrecognised. | `modem/get_traffic_config` → `sim{slot}_limit.{threshold,unit,enable}` | `modem/get_traffic_config` → `limit[]`, entry with matching `slot` → `{threshold,unit,enable}` |

The `data limit` sensor carries the following diagnostic attributes for automation / template use:

- `slot` — the SIM slot index (1 or 2).
- `sim_type` — `0` for a physical SIM, `1` for an eSIM (4.9+ only).
- `limit_enabled` — mirrors the `enable` flag returned by the router.
- `unit` — the unit string the router returned (`KB`, `MB`, `GB`, `TB`).
- `reset_period` — `day`, `week`, `month`, `season`, or `year`.
- `day` / `hour` / `month` — the anchor fields used to compute the next reset.
- `save_to_flash` — whether the router persists the counter across reboots.

> **Units**: both data-size sensors declare `B`. Home Assistant's own unit
> conversion may then display them in `GB`/`MB` etc., and an entity-level
> override (Settings → Entities → unit) can pin a specific unit. The stored
> state is always bytes.

> **Conditional visibility**: the `traffic total` sensor is only registered for SIMs whose `traffic_total` is non-zero. The `days until reset` and `data limit` sensors additionally require the SIM's `enable` flag (returned in the `limit` block) to be `true` — if the data limit is disabled on a SIM those two sensors are skipped even when the SIM has traffic. When you toggle a SIM's data limit off (or back on) in the router, the affected sensors are removed from — or re-added to — the entity registry on the next refresh; no reload required. Disabling the **Cellular** feature clears the registered entities during the next reload (the standard orphan-cleanup pass in `async_initialize_hub` removes anything matching the `cellular_` prefix when the feature is off).

### WAN Status Sensors

A `WanStatusSensor` is created for every interface in the `kmwan/get_status` response that you monitor (see the **Wan Status Monitors** option in the integration configuration).

On firmware 4.8 there is a single `Cellular status` sensor backed by the `modem_0001` interface.

On firmware 4.9 there are additional per-slot sensors:
- `Cellular status` — backed by `modem_0001` (the aggregate). The integration resolves this to the active per-slot interface (`modem_0001_s1` or `modem_0001_s2`) so the sensor correctly shows Up when the cellular link is up.
- `Cellular SIM 1 status` — backed by `modem_0001_s1`.
- `Cellular SIM 2 status` — backed by `modem_0001_s2`.

The `Cellular status` sensor's `extra_state_attributes` include:
- `interface` — the actual interface name the sensor read from (e.g. `modem_0001_s1` on 4.9+, `modem_0001` on 4.8).
- `interface_name` — the display label (e.g. `Cellular SIM 1`).
- `requested_interface` — the original interface name the sensor was registered with (always `modem_0001` for the cellular status sensor).
- `ipv4_status` / `ipv6_status` — the human-readable Up/Down/Unknown per protocol.
- `status_v4` / `status_v6` — the raw firmware values (`0` = Up, `1` = Down).

---

## 4.7.x / 4.8.x Modem Data Flow

| # | Method | Body | Purpose |
| --- | --- | --- | --- |
| 1 | `modem/get_info` | `{}` | Modem hardware, bus identifiers, SIM/IMEI info. Cached after the first read for the life of the config entry. |
| 2 | `modem/get_status` | `{}` | Aggregate per-modem status: signal, network type, IP lease, SIM records. |
| 3 | `modem/get_cells_info` (per bus) | `{"bus": "0001:01:00.0"}` | Serving cells. One call per merged modem bus, every refresh. Only `type: servingcell` entries are kept; neighbour cells are ignored. |
| 4 | `modem/get_traffic_config` (per bus) | `{"bus": "<discovered>"}` | Per-SIM traffic totals and data-limit configuration. |

Steps 1 and 2 are `_invoke_optional_api` reads: a failure leaves the previously
observed values in place rather than failing the whole coordinator update.

---

## 4.9+ Modem Data Flow

Each `fetch_cellular_status` refresh issues the following JSON-RPC calls (4.9 firmware only):

| # | Method | Body | Purpose |
| --- | --- | --- | --- |
| 1 | `modem/get_modem_current_interface` | `{}` | Discovers the active SIM targets (`modem_0001_s1`, `modem_0001_s2`). |
| 2 | `modem/get_signals` | `{"time": 10}` | Rolling signal-strength history per slot. Feeds the per-slot `simcard.signal` block and `network_type`. |
| 3 | `modem/get_network_status` | `{}` (bodyless) | Aggregated dial / status info for every active network. |
| 4 | `modem/get_network_info` | `{}` (bodyless) | Per-slot IPv4/IPv6 lease plus a single normalised `cell_info` per slot (mode, band, and — depending on firmware — RSRP/RSRQ/SINR). This is what feeds the per-RAT band, cell-ID and metric sensors on 4.9+. |
| 5 | `modem/get_sim_config` (per bus) | `{"bus": "0001:01:00.0"}` | ICCID-keyed SIM records carrying the APN. One call per distinct modem bus. |
| 6 | `modem/get_traffic_config` (per bus) | `{"bus": "<discovered>"}` | Per-SIM cumulative traffic and (optional) data-limit configuration. Drives the per-SIM traffic / days-until-reset / data-limit sensors. The bus is read off the discovered modem record: the full PCI bus (e.g. `0001:01:00.0`) on 4.8, or the short bus extracted from the per-slot interface name (e.g. `0001` for `modem_0001_s1` / `modem_0001_s2`) on 4.9+. |

Steps 3 and 4 use the bodyless form on 4.9 — the response carries a `networks` array with one entry per active slot, indexed by `(bus, slot)`. The integration tries every bus alias for each target so the short logical bus (`0001`) and the full PCI bus (`0001:01:00.0`) both resolve to the same modem record.

If the bodyless call returns no entries for a target, the integration falls back to the per-target request shape (`{"bus": ..., "slot": ...}`) so older 4.9 builds that haven't flipped the endpoint still work.

---

## Migration Notes (4.8 → 4.9+)

When upgrading from firmware 4.8 to 4.9, the following entity-registry changes happen automatically on the next Home Assistant reload:

- **`Cellular signal`** — removed on every firmware. It resolved through the same `rssi` field as `Cellular RSSI`, so the two were always identical. The entity is cleaned up by the hub's `async_initialize_hub` pass; use `Cellular RSSI` instead.
- **`Cellular RSSI`**, **`Cellular network`** — removed from the entity registry on firmware 4.9+. These sensors are no longer registered there, and any existing entities from a prior 4.8 install are cleaned up by the hub's `async_initialize_hub` pass. On firmware 4.8 they stay registered and keep working, because that firmware still reports the underlying values.
- **`Cellular status`** — the unique_id is unchanged (`uid/<device_mac>/wan_status_modem_0001`), so the existing entity keeps its history. On 4.9+ the sensor now resolves to the active per-slot interface and reports the real Up/Down state.
- **`Cellular WAN IPv4` / `Cellular WAN IPv6`** — the unique_ids are unchanged, and the IP values are now sourced from the bodyless `modem/get_network_info` call.
- **`Cellular APN`** — the unique_id is unchanged, and the APN is now sourced from `modem/get_sim_config` on 4.9+.

---

## Developer Reference

For details on how the modem APIs are queried and parsed, see the [Modem API Coverage](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/modem-api) documentation.

## Related Pages

- [Modem API Coverage](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/modem-api) — Details on how the modem APIs are queried and parsed.
- [Services & Actions](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/services) — How to use Home Assistant services with this integration.
- [Entity Reference](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/entities) — All core and optional entities.
- [Sensor Cleanup](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/sensor-cleanup) — How the integration keeps the entity registry in sync with the router.
