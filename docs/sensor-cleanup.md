# Sensor Cleanup

The integration keeps the Home Assistant entity registry in sync with the data
the router actually exposes. A dedicated **entity cleanup subsystem** runs in
two situations:

1. **On every integration reload** — the cleanup pass runs during
   `async_initialize_hub()`, before the first coordinator refresh. This makes
   the integration "self-heal" the moment you restart Home Assistant or reload
   the config entry.
2. **Every 30 minutes** in the background — a periodic timer registered with
   `entry.async_on_unload` re-runs the same cleanup so the entity registry
   tracks the router's current state without requiring a reload. The timer is
   cancelled automatically when the config entry unloads.

The cleanup pass is **generic**. It walks a list of `EntityCleanupRule`
objects stored on the hub. Each rule is just a pair of predicates:

| Predicate | Purpose |
| --- | --- |
| `matches(entry)` | Returns `True` for registry entries this rule cares about. |
| `should_keep(entry)` | Returns `True` if the entry is still valid; `False` marks it for removal. |

When a rule matches an entry and `should_keep` returns `False`, the entry is
removed from the Home Assistant entity registry with `entity_registry.async_remove`.
A debug log line records the reason so the behaviour is auditable from
`home-assistant.log`:

```
Removing orphaned sensor sensor.cellular_sim_2_data_limit (cellular traffic limit disabled)
```

## Built-in Rules

The integration ships with two rules, both registered automatically when
cellular data is refreshed:

| Rule | What it cleans up | Source data |
| --- | --- | --- |
| `cellular traffic limit disabled` | The `data_limit` and `days_until_reset` sensors for any SIM slot whose `enable` flag (returned in the `limit` block) is `false`. | `traffic_sim_data`, populated by the `modem/get_traffic_config` call. |
| `cellular radio not in use` | The per-RAT cellular sensors (`cellular_*_lte` / `cellular_*_nr`) for a radio access technology the modem is no longer serving — e.g. the `... 5G` entities after dropping from 5G NSA to LTE. | `cellular_status`, populated by `fetch_cellular_status`. |

When the router's data is unavailable (e.g. the call failed or returned an
empty response), both cellular rules **keep** any existing sensors — they are
intentionally conservative and only act when the router's current state is
known. In particular, an empty RAT set means "no cellular data", not "no
radios", so nothing is removed.

The RAT rule additionally does not run at all while the **Cellular** feature is
disabled: the startup feature sweep already removes every `cellular_` entity in
that case, and treating the resulting empty state as "no radios" would delete
entities the user expects back when they re-enable the feature.

## Adding a New Rule

Future rules can be added in two steps:

1. **Register the rule** on the hub from the place that knows the relevant
   state (e.g. inside the per-feature fetch method, alongside the
   `_refresh_cellular_limit_cleanup_rule` call). The rule's `should_keep`
   closure should capture the relevant state in a local variable so it stays
   in sync with the latest refresh.
2. **Trigger a refresh** of the rule on every data refresh that could change
   its answer, then call `await self._async_cleanup_orphaned_sensor_entities()`.

The periodic 30-minute timer takes care of the case where state changes
between fetches (e.g. a device disappears from the router's client list).

## Adding Sensors Dynamically

The cleanup subsystem is paired with **dispatcher events** that fire as the
cellular data refreshes. The sensor platform listens for each event and
re-evaluates which entities should exist, adding any that have just become
applicable (no reload required):

| Event | Fires when | Adds |
| --- | --- | --- |
| `event_cellular_traffic_config_updated` | `modem/get_traffic_config` returns new per-SIM data. | `data_limit` / `days_until_reset` for a SIM whose limit was just enabled. |
| `event_cellular_status_updated` | `fetch_cellular_status` returns new modem/cell data. | The `... 5G` (or `... 4G`) sensors when that radio starts serving. |

Addition is always driven by the event; removal is always driven by the
matching cleanup rule. Each event callback keeps a shared `registered` set so
the same sensor is never added twice.

The same event also drives the cleanup pass — anything that should no
longer exist is removed, and anything new is added, in a single
round-trip.

## Manual Cleanup

There is no separate user-facing "clean up" action — the periodic timer
and the reload-time pass cover both the immediate and the deferred cases.
If you want to force a fresh cleanup right now, just reload the
integration from **Settings → Devices & Services → GL.iNet Router →
⋯ → Reload**.
