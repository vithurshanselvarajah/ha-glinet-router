# Quality Scale Work List

Assessment of `glinet_router` against the [HA Integration Quality Scale](https://contributors.home-assistant.io/core/quality-scale/)
(54 rules: 20 Bronze, 10 Silver, 21 Gold, 3 Platinum).

## Current standing

- **Tier: 📦 Custom (unscored).** `manifest.json` has no `quality_scale` key and there is no
  `quality_scale.yaml`. The tier of an integration is defined by that manifest key, so HA treats
  this as an ungraded community integration.
- **Highest tier that would actually pass today: none.** Bronze has 3 hard blockers below, and a
  tier requires every rule of that tier and every tier beneath it.
- **Total test coverage: 68%** (5736 statements, 1826 missed).

---

## Bronze — 17 of 20 met

### Blockers

| Rule | Status | Detail |
| --- | --- | --- |
| `config-flow-test-coverage` | **FAIL — 41%** | Needs 100% of `config_flow.py`, every error path *plus recovery*, happy-path unique-ID assertion, and a `already_configured` abort test. Current tests only call `process_user_input()`; none drive `hass.config_entries.flow.async_init` / `async_configure`. Untested: lines 246-305, 357-378 (user flow), 388-410 (DHCP), 420-461 (options flow). |
| `common-modules` | **FAIL** | Coordinator lives in `hub.py`, not `coordinator.py`. Base entity is in `entities/switch_base.py`, not a shared `entity.py`. |
| `action-setup` | **PARTIAL** | Services are registered inside `async_setup_entry`, gated on `async_entries(DOMAIN)`. Rule asks for module-level `async_setup`, so actions exist regardless of entry count. |

### Passing

- [x] `appropriate-polling` — `scan_interval` option, `DataUpdateCoordinator`
- [x] `brands` — assets exist in `brand/` (see Notes for the official-repo caveat)
- [x] `config-flow` — UI setup, `data_description` on fields, `data` vs `options` split correctly
- [x] `dependency-transparency` — only `passlib`, on PyPI
- [x] `docs-actions` — `services/` pages, 32 services in `services.yaml`
- [x] `docs-conditions` — no conditions implemented, so exempt
- [x] `docs-high-level-description` — `README.md`, `docs/Home.md`
- [x] `docs-installation-instructions` — `docs/Home.md`
- [x] `docs-removal-instructions` — **gap:** no explicit "remove the integration" section
- [x] `docs-triggers` — no triggers implemented, so exempt
- [x] `entity-event-setup` — no per-entity event subscriptions (dispatcher used at platform level)
- [x] `entity-unique-id` — every entity sets `unique_id`
- [x] `has-entity-name` — `has_entity_name=True` throughout
- [x] `runtime-data` — `entry.runtime_data = hub`
- [x] `test-before-configure` — connection tested in `async_step_user` (`cannot_connect`, `invalid_auth`)
- [x] `test-before-setup` — `ConfigEntryNotReady` / `ConfigEntryAuthFailed` in `_async_load_router_info`
- [x] `unique-config-entry` — `async_set_unique_id` + `_abort_if_unique_id_configured`

### Tasks

1. **Rewrite the test harness.** `tests/conftest.py` hand-stubs `homeassistant.*` (fake
   `DataUpdateCoordinator`, fake entity registry). `pytest-homeassistant-custom-component` is
   declared in `pyproject.toml` but never imported. Delete the stubs and use the real fixtures.
2. **Write `test_config_flow.py` against the flow manager** — full user flow, all three error
   branches with recovery, unique-ID assertion, duplicate-entry abort, DHCP flow, options flow.
3. **Move `hub.py` → `coordinator.py`** and extract a shared `entity.py` base.
4. **Add a module-level `async_setup`** that registers services once, independent of entries.
5. **Add a "Removal" section** to `docs/Home.md`.

---

## Silver — 6 of 10 met

### Blockers

| Rule | Status | Detail |
| --- | --- | --- |
| `test-coverage` | **FAIL — 68%** | Needs >95% *per module*. See the per-module table below. |
| `reauthentication-flow` | **FAIL** | `ConfigEntryAuthFailed` is raised but there is no `async_step_reauth`. HA starts a reauth flow that does not exist, so a changed router password cannot be recovered without deleting the entry. |
| `parallel-updates` | **FAIL** | `PARALLEL_UPDATES` is not set on any platform. |
| `action-exceptions` | **FAIL** | Services raise bare `ValueError` (lines 144, 933, 942). Rule requires `ServiceValidationError` or `HomeAssistantError`. |

### Passing

- [x] `config-entry-unloading` — `async_unload_entry` forwards to `async_unload_platforms`
- [x] `docs-configuration-parameters` — options documented
- [x] `docs-installation-parameters` — setup fields documented
- [x] `entity-unavailable` — coordinator `UpdateFailed` marks entities unavailable
- [x] `integration-owner` — `@vithurshanselvarajah`
- [x] `log-when-unavailable` — `_connect_error` flag logs once on loss, once on recovery

### Modules below the 95% bar

| Module | Coverage |
| --- | --- |
| `entities/button.py` | 0% |
| `entities/device_tracker.py` | 0% |
| `binary_sensor.py` (platform shim) | 0% |
| `button.py` (platform shim) | 0% |
| `device_tracker.py` (platform shim) | 0% |
| `select.py` (platform shim) | 0% |
| `sensor.py` (platform shim) | 0% |
| `switch.py` (platform shim) | 0% |
| `entities/switch.py` | 18% |
| `api/modules/tailscale.py` | 18% |
| `__init__.py` | 36% |
| `config_flow.py` | 41% |
| `entities/select.py` | 42% |
| `api/modules/fan.py` | 50% |
| `entities/switch_vpn.py` | 51% |
| `api/modules/wg_server.py` | 54% |
| `entities/binary_sensor.py` | 56% |
| `api/modules/ovpn_server.py` | 58% |
| `api/modules/vpn_client.py` | 58% |
| `entities/sensor.py` | 61% |
| `entities/switch_core.py` | 61% |
| `api/modules/adguard.py` | 62% |
| `api/modules/diag.py` | 62% |
| `entities/switch_features.py` | 63% |
| `hub.py` | 67% |
| `entities/switch_base.py` | 68% |
| `entities/switch_parental.py` | 71% |
| `hub_helpers.py` | 71% |
| `api/modules/ovpn_client.py` | 71% |
| `api/modules/macclone.py` | 71% |
| `api/modules/repeater.py` | 72% |
| `api/client.py` | 74% |
| `diagnostics.py` | 75% |
| `entities/sensor_descriptions.py` | 76% |
| `api/modules/system.py` | 76% |
| `api/modules/wifi.py` | 77% |
| `services.py` | 78% |
| `models.py` | 82% |
| `api/modules/wg_client.py` | 83% |
| `update.py` | 84% |
| `api/modules/clients.py` | 85% |
| `api/modules/modem.py` | 85% |
| `utils.py` | 94% |

Modules already at 100%: `api/__init__.py`, `api/const.py`, `api/exceptions.py`,
`api/models.py`, `api/modules/__init__.py`, `api/modules/base.py`,
`api/modules/black_white_list.py`, `api/modules/firewall.py`, `api/modules/kmwan.py`,
`api/modules/led.py`, `api/modules/mcu.py`, `api/modules/mwan3.py`,
`api/modules/parental_control.py`, `api/modules/upgrade.py`, `api/modules/zerotier.py`,
`api/utils.py`, `const.py`, `entities/__init__.py`, `entities/switch_firewall.py` (98%).

### Tasks

1. Add `async_step_reauth` / `async_step_reauth_confirm` to `config_flow.py`, with reauth strings.
2. Set `PARALLEL_UPDATES = 0` (coordinator handles serialisation) on every platform.
3. Replace `ValueError` with `ServiceValidationError` for user-facing service failures.
4. Raise per-module coverage above 95%, starting with the 0% and sub-50% modules.

---

## Gold — roughly 8 of 21 met

### Passing

- [x] `devices` — device registry via MAC connection, `via_device_id` for clients
- [x] `diagnostics` — `diagnostics.py` with `TO_REDACT`
- [x] `discovery` — DHCP matcher in `manifest.json`, `async_step_dhcp`
- [x] `docs-data-update` — `docs/hub-data-fetching.md`, `docs/architecture.md`
- [x] `docs-supported-functions` — `docs/entities.md`
- [x] `dynamic-devices` — dispatcher adds client sensors at runtime
- [x] `entity-category` — `EntityCategory.DIAGNOSTIC` / `CONFIG` used
- [x] `entity-device-class` — 15 device classes applied
- [x] `stale-devices` — `_async_cleanup_stale_devices` runs on each refresh and on init

### Blockers

| Rule | Status | Detail |
| --- | --- | --- |
| `entity-translations` | **FAIL** | 99 hardcoded `name=` versus 2 `translation_key=` in `sensor_descriptions.py`. Entity names cannot be translated. |
| `icon-translations` | **FAIL** | No `icons.json`. All 58 icons are inline `icon=` strings. |
| `exception-translations` | **FAIL** | Error strings are hardcoded. |
| `reconfiguration-flow` | **FAIL** | No `async_step_reconfigure`; options flow exists but cannot change host/credentials. |
| `repair-issues` | **FAIL** | No `async_create_issue` anywhere. |
| `discovery-update-info` | **FAIL** | DHCP discovery aborts on existing entries rather than updating the address. |
| `entity-disabled-by-default` | **PARTIAL** | Used only for the Tailscale switch (`entity_registry_enabled_default` returns `hub.has_tailscale`). Noisy diagnostic entities are still enabled by default. |
| `docs-troubleshooting` | **FAIL** | No troubleshooting page. |
| `docs-use-cases` | **FAIL** | No use-case page. |
| `docs-examples` | **FAIL** | No automation examples or blueprints. |
| `docs-supported-devices` | **FAIL** | No supported/unsupported device list. |
| `docs-known-limitations` | **FAIL** | No limitations section. |

### Tasks

1. **Translation migration (largest job).** Replace every `name=` with `translation_key=` and add
   the matching entries to `strings.json` + `translations/en.json`.
2. **Create `icons.json`** and move all inline icons into it, keyed by platform and translation key.
3. Add exception translation keys for user-facing errors.
4. Add `async_step_reconfigure` for host, credentials and SSL verification.
5. Raise repair issues for actionable problems (persistent auth failure, unsupported firmware,
   router unreachable for N refreshes).
6. Update the host on DHCP discovery instead of aborting.
7. Mark rarely used entities `entity_registry_enabled_default=False`.
8. Write the five missing documentation pages.

---

## Platinum — 2 of 3 met

| Rule | Status | Detail |
| --- | --- | --- |
| `async-dependency` | [x] | No external library; `aiohttp` is async. |
| `inject-websession` | [x] | `async_get_clientsession(hass)` is passed to `GLinetApiClient`. |
| `strict-typing` | **FAIL** | No mypy configuration in `pyproject.toml` or CI. |

### Tasks

1. Add strict mypy to `pyproject.toml` and a CI step, then fix the resulting errors.

---

## Cross-cutting issues found during the audit

These are not quality-scale rules but affect several of them.

- **`strings.json` and `translations/en.json` are out of sync** — 55 keys only in `strings.json`,
  7 only in `en.json` (`parallel_requests`, `internet`, `total_download`, `total_upload`). This
  breaks translation consistency and will surface during the Gold migration.
- **Test harness is fake.** The stubbed `homeassistant` modules in `conftest.py` mean no test
  exercises real HA behaviour — coordinator lifecycle, entity registry, config entry setup. This is
  the single biggest obstacle to Bronze and Silver.
- **`brands` only satisfied locally.** Assets are in `custom_components/glinet_router/brand/`, not in
  the official [home-assistant/brands](https://github.com/home-assistant/brands) repository, which
  is what the rule actually asks for.
- **`docs-removal-instructions` is marked passing above but has no dedicated section** — worth
  adding regardless of tier.

---

## Suggested order

1. **Fix the test harness** (`conftest.py`) — unblocks every coverage rule.
2. **Reauth flow + `PARALLEL_UPDATES` + `ServiceValidationError`** — small, high user value,
   completes Silver's non-coverage rules.
3. **Config flow tests to 100%** — completes Bronze.
4. **`coordinator.py` / `entity.py` move + module-level `async_setup`** — completes Bronze.
5. **Coverage to 95% per module** — completes Silver.
6. **Translation + icon migration** — the big Gold items.
7. **Docs pages + reconfigure + repairs** — completes Gold.
8. **Strict mypy** — Platinum.
