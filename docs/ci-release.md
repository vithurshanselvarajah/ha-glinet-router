# CI and Release Workflows (`.github/workflows/`)

The repository has several GitHub Actions workflows.

## Branching model

| Branch        | Role                                                  | Direct pushes | PRs accepted from                  | Ruleset |
| ------------- | ----------------------------------------------------- | ------------- | ---------------------------------- | ------- |
| `main`        | Release branch — always points at the latest release  | ❌ No          | `development` only (release PRs)   | ✅ yes   |
| `development` | Integration branch — where day-to-day work lands      | ✅ Yes (maintainers only) | forks, same-repo feature branches  | ❌ no    |

All day-to-day pull requests target `development`. The only PRs that
ever open against `main` are **release PRs** opened by a maintainer
from `development` into `main`. A bot
([`pr-target-check.yml`](../.github/workflows/pr-target-check.yml))
will comment and apply the `wrong-target` label on any other PR
opened against `main`.

`development` intentionally has no branch ruleset so that
Dependabot updates, the wiki-sync bot, and maintainer direct pushes
can all proceed without friction. See
[`.github/BRANCH_PROTECTION.md`](../.github/BRANCH_PROTECTION.md) for
the rationale and an archived template if you ever want to add one.

See [`CONTRIBUTING.md`](../CONTRIBUTING.md#branching--prs) for the
full contribution flow.

## CI

`.github/workflows/ci.yml` runs on pull requests and as a reusable workflow call.

It performs:

- JSON validation for `manifest.json` and `hacs.json`.
- Python compilation for `custom_components` and `tests`.
- Pytest with a 95% coverage floor (`--cov-fail-under=95`).
- Ruff linting.
- `mypy` in strict mode (`mypy.ini`).
- Version consistency check between `custom_components/glinet_router/manifest.json` and `pyproject.toml`.

## Other workflows

| Workflow | Purpose |
| --- | --- |
| `bandit.yml` | Bandit static security scan and `pip-audit` dependency check on every PR. |
| `codeql.yml` | CodeQL analysis on PRs and pushes to `main`/`development`. |
| `hassfest.yaml` | Home Assistant's manifest/integration validator. |
| `validate.yml` | HACS repository validation. |
| `pr-target-check.yml` | Flags pull requests opened against `main` that are not release PRs. |
| `wiki-sync.yml` | Mirrors `docs/` to the wiki and opens a PR for wiki edits coming back. |
| `stale.yml` | Marks and closes stale issues. |
| `issue-checker.yml` | Closes issues that did not use the bug/feature template. |
| `qualor.yml` | Uploads coverage to Qualor. |

## Release

`.github/workflows/release.yml` runs only on `main` and publishes releases when a stable release is requested.

Release triggers:

- Stable release: push to `main` whose head commit message starts with `release:` followed by a version (for example `release: 1.7.0`).
- Manual run: trigger workflow dispatch on `main`.

The workflow reads the version from `custom_components/glinet_router/manifest.json`.

Stable releases create:

```text
v<manifest-version>
```

The release job runs CI first, builds a HACS-friendly zip containing `custom_components/glinet_router`, asks GitHub Models to generate release notes via `actions/ai-inference`, then publishes a GitHub release. If GitHub Models is not available, the workflow falls back to commit-based release notes.

## PR target check

`.github/workflows/pr-target-check.yml` is a soft-enforcement bot
that runs on every pull request whose base branch is `main`. It
posts a warning comment and applies the `wrong-target` and
`needs-triage` labels to any PR that is **not** a `development`
→ `main` release. It does **not** auto-close the PR — the
maintainer decides what to do with it.

## Qualor

`.github/workflows/qualor.yml` runs on pull requests and on pushes
to `main`/tags. Fork pull requests are skipped because they do not
receive repository secrets. See
[`qualor.yml`](../qualor.yml) for the analysis configuration.

The workflow runs the test suite with coverage before scanning:

```bash
python -m pytest -q \
  --cov=custom_components/glinet_router \
  --cov-report=xml:.qualor/coverage.xml
```

`qualor.yml` imports that Cobertura report. Coverage is scoped to
`custom_components/glinet_router` so test and tooling files do not
dilute the numbers. Reports are written under `.qualor/`, which
Qualor excludes from its own scan.

Qualor's default gate requires **80% coverage on new code** once a
change touches at least 20 lines. Keep `pytest-cov` results
trustworthy: coverage is collected by `pytest-asyncio` (configured
with `asyncio_mode = "auto"` in `pyproject.toml`). Do **not**
reintroduce a `pytest_pyfunc_call` hook that runs coroutine tests
with `asyncio.run` — as a first-result hook it also short-circuits
the default test runner, and every test silently reports as
passing without ever executing.

## Dependency updates

Dependabot opens pip and GitHub Actions PRs against `development`
(see [`.github/dependabot.yml`](../.github/dependabot.yml)).

`pytest-homeassistant-custom-component` pins **exact** versions of
`homeassistant`, `pytest` and `pytest-asyncio`:

| Package | Pinned to |
| --- | --- |
| `homeassistant` | `==2026.10.4` |
| `pytest` | `==9.0.3` |
| `pytest-asyncio` | `==1.4.0` |

None of the three is declared directly in `pyproject.toml`; they all
arrive transitively through `pytest-homeassistant-custom-component`.
Declaring any of them again with a looser range only produces a
version Dependabot wants to bump that the resolver then rejects, so
install fails with `ResolutionImpossible` before the test step runs.
Because both the `qualor` and `Test and lint` jobs start with
`pip install -e ".[test]"`, such a bump fails **both** checks.

For the same reason there is no separate `pytest` declaration — the
`test` extra lists only `pytest-cov` and
`pytest-homeassistant-custom-component`. `aioresponses` was removed:
nothing imported it.

To move to a newer Home Assistant (or `pytest-asyncio`), wait for a
`pytest-homeassistant-custom-component` release that pins the target
versions, then bump that single package.

## Related Pages

- [Developer Reference](https://github.com/vithurshanselvarajah/ha-glinet-router/wiki/developer-reference) — Contributing, tooling, and project structure.
- [`CONTRIBUTING.md`](https://github.com/vithurshanselvarajah/ha-glinet-router/blob/main/CONTRIBUTING.md) — Full contributor guide.
- [`BRANCH_PROTECTION.md`](https://github.com/vithurshanselvarajah/ha-glinet-router/blob/main/.github/BRANCH_PROTECTION.md) — Intended branch-protection ruleset.
