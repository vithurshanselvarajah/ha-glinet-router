# Quality Scale Status

How `glinet_router` stands against the
[HA Integration Quality Scale](https://developers.home-assistant.io/docs/core/integration-quality-scale/).

## Current standing

- **Tier: 🏆 Platinum**, declared by `"quality_scale": "platinum"` in
  `custom_components/glinet_router/manifest.json`.
- **Rule status:** tracked in `custom_components/glinet_router/quality_scale.yaml`.
  All 54 rules are either `done` or explicitly `exempt`.
- **Coverage:** enforced in CI with `--cov-fail-under=95`; the suite currently
  sits a little above that (see the `Run tests` step in `.github/workflows/ci.yml`).
- **Typing:** `mypy` runs in `--strict` mode in CI (see `mypy.ini`).

## Exempt rules

| Rule | Reason |
| --- | --- |
| `docs-conditions` | The integration provides no conditions. |
| `docs-triggers` | The integration provides no triggers. |

## What CI enforces

The quality-scale rules are only meaningful if CI keeps them true. These checks
run on every pull request:

| Check | Where |
| --- | --- |
| Tests with a coverage floor | `ci.yml` → `Run tests` (`--cov-fail-under=95`) |
| Linting | `ci.yml` → `Run Ruff` |
| Strict typing | `ci.yml` → `Run mypy`, `mypy.ini` (`strict = true`) |
| Manifest/pyproject parity | `ci.yml` → `Validate manifest version` |
| Manifest, translations, icons, unique IDs, service schema parity | `tests/test_quality_rules.py` |
| Manifest schema and HACS metadata | `hassfest.yaml`, `validate.yml` |
| Security scan of the code | `bandit.yml`, `codeql.yml` |

## Known soft spots

These rules are marked `done` but have narrower coverage than the rest:

- `entity-translations` — the dynamic entities that derive a name from state
  (per-interface WAN status, uptime) do not use a `translation_key`.
- `icon-translations` — `icons.json` covers the `sensor` and `select`
  platforms; `binary_sensor`, `button`, and `switch` set their icons in code.

Tracked follow-up work, if you want to tighten these, lives in the same
`quality_scale.yaml` entries as free-form comments.
