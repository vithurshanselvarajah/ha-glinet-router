from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from custom_components.glinet_router.const import DOMAIN
from custom_components.glinet_router.entities.device_tracker import GLinetDevice

INTEGRATION = Path(__file__).resolve().parents[1] / "custom_components" / "glinet_router"
DOCS = Path(__file__).resolve().parents[1] / "docs"


def _schema_fields() -> set[str]:
    source = (INTEGRATION / "config_flow.py").read_text()
    body = source[source.index("def _config_schema") : source.index("STEP_USER_DATA_SCHEMA")]
    return set(
        re.findall(
            r"CONF_([A-Z_]+)",
            body,
        )
    )


def test_config_flow_does_not_ask_for_a_polling_interval() -> None:
    assert "SCAN_INTERVAL" not in _schema_fields()


FULL_SCHEMA_STEPS = {"user", "init"}


def test_both_flows_translate_and_describe_every_field() -> None:
    fields = {name.lower() for name in _schema_fields()}
    for file in ("strings.json", "translations/en.json"):
        data = json.loads((INTEGRATION / file).read_text())
        for scope in ("config", "options"):
            for step, value in data[scope]["step"].items():
                translated = set(value.get("data", {}))
                described = set(value.get("data_description", {}))
                if step in FULL_SCHEMA_STEPS:
                    assert fields <= translated, f"{file} {scope}.{step} missing labels"
                assert translated, f"{file} {scope}.{step} has no labels"
                assert translated == described, f"{file} {scope}.{step} description mismatch"


def test_every_entity_sets_has_entity_name() -> None:
    offenders: list[str] = []
    for path in INTEGRATION.rglob("*.py"):
        tree = ast.parse(path.read_text())
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            bases = [ast.unparse(base) for base in node.bases]
            if not any("Entity" in base for base in bases):
                continue
            segment = ast.get_source_segment(path.read_text(), node) or ""
            if "_attr_has_entity_name = False" in segment:
                offenders.append(f"{path.name}:{node.name}")
    assert offenders == []


def test_device_tracker_names_itself_after_the_device() -> None:
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch

    import homeassistant.helpers.device_registry as dr_module

    hub = SimpleNamespace(
        device_mac="AA:BB",
        router_device_id="dev-1",
        device_info={},
        async_request_refresh=None,
        hass=MagicMock(),
        _entry=SimpleNamespace(entry_id="entry"),
    )
    device = SimpleNamespace(
        mac="aa:bb:cc:dd:ee:ff",
        name="Phone",
        ip_address="10.0.0.5",
        is_connected=True,
        interface_type="wifi",
        last_activity=None,
    )
    with patch.object(
        dr_module, "async_get", lambda _hass: MagicMock(
            async_get_devices=MagicMock(return_value=[])
        )
    ):
        tracker = GLinetDevice(hub, device)

    assert tracker._attr_unique_id == "aa:bb:cc:dd:ee:ff"
    assert tracker._attr_hostname == "Phone"
    # The tracker describes the client it tracks, so its device is keyed on the
    # client MAC rather than inheriting the router from GLinetEntity. Home
    # Assistant merges this with a device that address already has.
    assert tracker._attr_device_info["connections"] == {("mac", "aa:bb:cc:dd:ee:ff")}
    assert tracker._attr_device_info.get("identifiers") is None


TIER_RULES = {
    "bronze": {
        "action-setup",
        "appropriate-polling",
        "brands",
        "common-modules",
        "config-flow",
        "config-flow-test-coverage",
        "dependency-transparency",
        "docs-actions",
        "docs-conditions",
        "docs-high-level-description",
        "docs-installation-instructions",
        "docs-removal-instructions",
        "docs-triggers",
        "entity-event-setup",
        "entity-unique-id",
        "has-entity-name",
        "runtime-data",
        "test-before-configure",
        "test-before-setup",
        "unique-config-entry",
    },
    "silver": {
        "action-exceptions",
        "config-entry-unloading",
        "docs-configuration-parameters",
        "docs-installation-parameters",
        "entity-unavailable",
        "integration-owner",
        "log-when-unavailable",
        "parallel-updates",
        "reauthentication-flow",
        "test-coverage",
    },
    "gold": {
        "devices",
        "diagnostics",
        "discovery",
        "discovery-update-info",
        "docs-data-update",
        "docs-examples",
        "docs-known-limitations",
        "docs-supported-devices",
        "docs-supported-functions",
        "docs-troubleshooting",
        "docs-use-cases",
        "dynamic-devices",
        "entity-category",
        "entity-device-class",
        "entity-disabled-by-default",
        "entity-translations",
        "exception-translations",
        "icon-translations",
        "reconfiguration-flow",
        "repair-issues",
        "stale-devices",
    },
    "platinum": {
        "async-dependency",
        "inject-websession",
        "strict-typing",
    },
}

TIER_ORDER = list(TIER_RULES)


def test_quality_scale_file_declares_every_rule() -> None:
    import yaml

    declared = yaml.safe_load((INTEGRATION / "quality_scale.yaml").read_text())["rules"]
    manifest = json.loads((INTEGRATION / "manifest.json").read_text())

    reached = TIER_ORDER.index(manifest["quality_scale"])
    required = {rule for tier in TIER_ORDER[: reached + 1] for rule in TIER_RULES[tier]}
    for rule in sorted(required):
        value = declared[rule]
        status = value if isinstance(value, str) else value["status"]
        assert status in {"done", "exempt"}, rule


def test_every_service_is_documented() -> None:
    names = re.findall(r"^([a-z_]+):$", (INTEGRATION / "services.yaml").read_text(), re.MULTILINE)
    docs = (DOCS / "services.md").read_text()
    assert [name for name in names if f"`{name}`" not in docs] == []


def test_every_service_field_is_documented() -> None:
    import yaml

    services = yaml.safe_load((INTEGRATION / "services.yaml").read_text())
    documented = "\n".join(path.read_text() for path in DOCS.glob("*.md"))
    undocumented: list[str] = []
    for name, spec in services.items():
        for field in (spec or {}).get("fields") or {}:
            if field == "mac":
                continue
            if f"{name}" not in documented or field not in documented:
                undocumented.append(f"{name}.{field}")
    assert undocumented == []


def _runtime_service_requirements() -> dict[str, tuple[set[str], set[str]]]:
    """Return {service: (required fields, optional fields)} from services.py."""
    const_source = (INTEGRATION / "const.py").read_text()
    names = dict(re.findall(r'^(SERVICE_[A-Z0-9_]+) = "([a-z_0-9]+)"', const_source, re.M))
    attrs = dict(re.findall(r'^(ATTR_[A-Z0-9_]+) = "([a-z_0-9]+)"', const_source, re.M))
    attrs["CONF_MAC"] = "mac"

    source = (INTEGRATION / "services.py").read_text()
    tree = ast.parse(source)
    requirements: dict[str, tuple[set[str], set[str]]] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Name) and func.id == "_ServiceSpec"):
            continue
        if len(node.args) < 3:
            continue
        service = node.args[0]
        schema = node.args[2]
        if not (isinstance(service, ast.Name) and service.id in names):
            continue
        required: set[str] = set()
        optional: set[str] = set()
        for call in ast.walk(schema):
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
                continue
            if call.func.attr not in {"Required", "Optional"} or not call.args:
                continue
            arg = call.args[0]
            if not isinstance(arg, ast.Name):
                continue
            field = attrs.get(arg.id)
            if field is None:
                continue
            (required if call.func.attr == "Required" else optional).add(field)
        requirements[names[service.id]] = (required, optional)
    return requirements


REPO = Path(__file__).resolve().parents[1]


def test_mypy_runs_in_strict_mode() -> None:
    config = (REPO / "mypy.ini").read_text()
    assert "strict = true" in config
    # The per-module section must name the module the way mypy resolves it,
    # otherwise a tightening rule silently applies to nothing.
    assert "[mypy-glinet_router.*]" in config
    assert "[mypy-custom_components." not in config


def test_ci_enforces_coverage_and_strict_typing() -> None:
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text()
    assert "--cov-fail-under=" in ci
    assert "mypy --config-file mypy.ini" in ci
    assert "ruff format --check" in ci


def test_security_scans_cover_the_development_branch() -> None:
    for name in ("bandit.yml", "codeql.yml"):
        workflow = (REPO / ".github" / "workflows" / name).read_text()
        # Every PR targets development, so a scan limited to main never runs.
        assert "branches: [ main ]" not in workflow, name
        assert 'branches: [ "main" ]' not in workflow, name


def test_services_yaml_matches_the_runtime_schemas() -> None:
    import yaml

    declared = yaml.safe_load((INTEGRATION / "services.yaml").read_text())
    requirements = _runtime_service_requirements()

    assert set(declared) == set(requirements)

    problems: list[str] = []
    for name, (required, optional) in requirements.items():
        fields = (declared.get(name) or {}).get("fields") or {}
        for field in sorted(required):
            if field not in fields:
                problems.append(f"{name}.{field} missing from services.yaml")
            elif not fields[field].get("required"):
                problems.append(f"{name}.{field} should be required: true")
        for field in sorted(optional - required):
            if field not in fields:
                problems.append(f"{name}.{field} missing from services.yaml")
            elif fields[field].get("required"):
                problems.append(f"{name}.{field} should not be required")
    assert problems == []


def test_async_setup_services_is_a_callback_taking_only_hass() -> None:

    module = ast.parse((INTEGRATION / "services.py").read_text())
    setup = next(
        (
            node
            for node in module.body
            if isinstance(node, ast.FunctionDef) and node.name == "async_setup_services"
        ),
        None,
    )
    assert setup is not None
    assert not isinstance(setup, ast.AsyncFunctionDef)
    assert [arg.arg for arg in setup.args.args] == ["hass"]
    assert any(ast.unparse(decorator) == "callback" for decorator in setup.decorator_list)


def test_unique_ids_do_not_repeat_the_domain() -> None:
    offenders: list[str] = []
    for path in INTEGRATION.rglob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                continue
            if node.value.startswith("glinet_") and node.value != DOMAIN:
                offenders.append(f"{path.name}:{node.value}")
    assert offenders == []


def test_requirements_are_pinned_to_an_exact_version() -> None:
    manifest = json.loads((INTEGRATION / "manifest.json").read_text())
    for requirement in manifest["requirements"]:
        assert " " not in requirement, requirement
        assert "==" in requirement, f"{requirement} must be pinned with =="
        name, _, version = requirement.partition("==")
        assert name and version, requirement


def test_every_entity_resolves_a_unique_id() -> None:
    import inspect

    from custom_components.glinet_router import update
    from custom_components.glinet_router.entities import (
        binary_sensor,
        button,
        device_tracker,
        select,
        sensor,
        switch_base,
    )

    missing: list[str] = []
    for module in (sensor, switch_base, select, button, binary_sensor, device_tracker, update):
        for name, obj in vars(module).items():
            if not inspect.isclass(obj) or obj.__module__ != module.__name__:
                continue
            if not any("Entity" in str(base) for base in obj.__mro__):
                continue
            if not (
                hasattr(obj, "unique_id")
                or hasattr(obj, "_attr_unique_id")
                or any("_attr_unique_id" in vars(base) for base in obj.__mro__)
            ):
                missing.append(f"{module.__name__}.{name}")
    assert missing == []


def _all_classes() -> dict[str, tuple[str, ast.ClassDef]]:
    """Map every class name defined in the integration to its module and node."""
    table: dict[str, tuple[str, ast.ClassDef]] = {}
    for path in sorted(INTEGRATION.rglob("*.py")):
        for node in ast.parse(path.read_text()).body:
            if isinstance(node, ast.ClassDef):
                table[node.name] = (path.name, node)
    return table


def _is_entity_class(name: str, table: dict[str, tuple[str, ast.ClassDef]]) -> bool:
    """Return True when the class transitively derives from an Entity."""
    seen: set[str] = set()
    pending = [name]
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        entry = table.get(current)
        bases = [ast.unparse(base).split("[")[0] for base in entry[1].bases] if entry else [current]
        for base in bases:
            if "EntityDescription" in base:
                continue
            if "Entity" in base:
                return True
            pending.append(base)
    return False


def _entity_classes() -> list[tuple[str, ast.ClassDef]]:
    """Return every class that derives from a real Home Assistant Entity."""
    table = _all_classes()
    return [
        (filename, node)
        for name, (filename, node) in sorted(table.items())
        if _is_entity_class(name, table)
        and not any(ast.unparse(b).endswith("EntityDescription") for b in node.bases)
    ]


def _unique_id_is_guaranteed(node: ast.ClassDef) -> bool:
    """Mirror the accepted patterns of the entity-unique-id pylint rule."""
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if item.name == "unique_id":
                return True
            for inner in ast.walk(item):
                if isinstance(inner, ast.Assign) and any(
                    ast.unparse(t) == "self._attr_unique_id" for t in inner.targets
                ):
                    return True
        elif isinstance(item, ast.Assign) and any(
            ast.unparse(t) == "_attr_unique_id" for t in item.targets
        ):
            return True
        elif isinstance(item, ast.AnnAssign) and ast.unparse(item.target) == "_attr_unique_id":
            return True
    return False


def test_every_entity_class_statically_guarantees_a_unique_id() -> None:
    """Pylint's unique-id checker only reads root platform modules.

    Our entity classes live in the ``entities`` package, so that checker never
    sees them. Enforce the same guarantee here instead.
    """
    classes = _entity_classes()
    names = {node.name for _, node in classes}
    # A base extended anywhere in the integration is never instantiated itself,
    # so the concrete subclass carries the unique ID. Pylint only looks within
    # the module, but our bases and their subclasses live in separate modules.
    subclassed = {
        ast.unparse(base).split("[")[0]
        for _, node in classes
        for base in node.bases
        if ast.unparse(base).split("[")[0] in names
    }

    table = _all_classes()

    def _covers(node: ast.ClassDef, depth: int = 0) -> bool:
        """Check the class and, like pylint, every ancestor it inherits from."""
        if _unique_id_is_guaranteed(node):
            return True
        if depth > 6:
            return False
        for base in node.bases:
            name = ast.unparse(base).split("[")[0]
            if (entry := table.get(name)) is not None and _covers(entry[1], depth + 1):
                return True
        return False

    offenders: list[str] = []
    for filename, node in classes:
        if node.name in subclassed:
            continue
        if not _covers(node):
            offenders.append(f"{filename}:{node.name}")
    assert offenders == []


def test_services_are_registered_only_from_async_setup() -> None:
    tree = ast.parse((INTEGRATION / "__init__.py").read_text())
    setup_entry = next(
        node
        for node in tree.body
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "async_setup_entry"
    )
    called = {
        ast.unparse(node.func) for node in ast.walk(setup_entry) if isinstance(node, ast.Call)
    }
    assert not any("async_setup_services" in name for name in called)

    setup = next(
        node
        for node in tree.body
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "async_setup"
    )
    assert "async_setup_services(hass)" in ast.unparse(setup)


def test_client_unique_ids_share_one_segment() -> None:
    offenders: list[str] = []
    for path in (INTEGRATION / "entities").rglob("*.py"):
        for line in path.read_text().splitlines():
            if "uid/" not in line:
                continue
            for platform in ("sensor/", "switch/", "button/", "select/", "binary_sensor/"):
                if f"uid/{platform}" in line:
                    offenders.append(f"{path.name}: {line.strip()}")
    assert offenders == []


def test_extract_mac_from_entry_handles_malformed_ids() -> None:
    from types import SimpleNamespace

    from custom_components.glinet_router.coordinator import GLinetHub

    entry = lambda uid, domain="sensor": SimpleNamespace(unique_id=uid, domain=domain)  # noqa: E731
    mac = "aa:bb:cc:dd:ee:ff"

    assert GLinetHub._extract_mac_from_entry(entry(mac, "device_tracker")) == mac
    assert GLinetHub._extract_mac_from_entry(entry(f"uid/client/{mac}/rx_rate")) == mac
    assert GLinetHub._extract_mac_from_entry(entry(f"uid/client/{mac}/internet_access")) == mac
    assert GLinetHub._extract_mac_from_entry(entry("uid/client/short")) is None
    assert GLinetHub._extract_mac_from_entry(entry("uid/00:11:22:33:44:55/uptime")) is None


def test_identical_options_do_not_trigger_a_reload() -> None:
    from types import SimpleNamespace

    from custom_components.glinet_router.coordinator import GLinetHub

    hub = GLinetHub.__new__(GLinetHub)
    hub._options = {"scan_interval": 30}
    hub._settings = {"scan_interval": 30}
    hub._entry = SimpleNamespace(data={})
    hub.update_interval = None

    assert hub.apply_option_updates({"scan_interval": 30}) is False
    assert hub.apply_option_updates({"scan_interval": 60}) is True


def test_setup_does_not_fetch_twice() -> None:
    tree = ast.parse((INTEGRATION / "coordinator.py").read_text())
    init_hub = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "async_initialize_hub"
    )
    fetches = [
        node
        for node in ast.walk(init_hub)
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "self.fetch_all_data"
    ]
    assert fetches == [], "async_initialize_hub should not fetch; the first refresh does"


def test_exception_handlers_check_token_errors_before_router_errors() -> None:
    """TokenError and AuthenticationError subclass NonZeroResponse.

    A ``except NonZeroResponse`` clause placed before the token clause
    swallows reauthentication failures, so the order matters.
    """
    tree = ast.parse((INTEGRATION / "coordinator.py").read_text())
    offenders: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        names: list[str] = []
        for handler in node.handlers:
            if isinstance(handler.type, ast.Name):
                names.append(handler.type.id)
            elif isinstance(handler.type, ast.Tuple):
                names.extend(e.id for e in handler.type.elts if isinstance(e, ast.Name))
        token = {"TokenError", "AuthenticationError"}
        if "NonZeroResponse" in names and token & set(names):
            first_token = min(names.index(n) for n in token if n in names)
            if names.index("NonZeroResponse") < first_token:
                offenders.append(node.lineno)
    assert offenders == []


PLATFORM_MODULES = (
    "sensor",
    "binary_sensor",
    "button",
    "switch",
    "select",
    "device_tracker",
    "update",
)


def test_every_platform_defines_parallel_updates() -> None:
    missing = [
        name
        for name in PLATFORM_MODULES
        if "PARALLEL_UPDATES" not in (INTEGRATION / f"{name}.py").read_text()
    ]
    assert missing == []


def test_parallel_updates_values_match_platform_kind() -> None:
    read_only = {"sensor", "binary_sensor", "device_tracker"}
    for name in PLATFORM_MODULES:
        value = None
        for line in (INTEGRATION / f"{name}.py").read_text().splitlines():
            if line.startswith("PARALLEL_UPDATES"):
                value = int(line.split("=", 1)[1].strip())
        assert value is not None, name
        expected = 0 if name in read_only else 1
        assert value == expected, f"{name} should be {expected}, got {value}"


def _translated_labels(scope: str, step: str) -> set[str]:
    data = json.loads((INTEGRATION / "strings.json").read_text())
    return set(data[scope]["step"][step]["data"].values())


def test_setup_parameters_are_documented_by_label() -> None:
    documented = (DOCS / "Home.md").read_text()
    missing = [label for label in _translated_labels("config", "user") if label not in documented]
    assert missing == []


def test_options_parameters_are_documented_by_label() -> None:
    documented = (DOCS / "Home.md").read_text()
    missing = [label for label in _translated_labels("options", "init") if label not in documented]
    assert missing == []


def test_options_docs_point_at_the_shared_parameter_table() -> None:
    documented = (DOCS / "Home.md").read_text()
    assert "## Options" in documented
    assert "configure" in documented.lower()


def test_manifest_keys_are_sorted_the_way_hassfest_expects() -> None:
    """Hassfest fails when domain and name are not followed by sorted keys."""
    manifest = json.loads((INTEGRATION / "manifest.json").read_text())
    keys = list(manifest)
    expected = ["domain", "name", *sorted(k for k in keys if k not in ("domain", "name"))]
    assert keys == expected


def test_brand_images_have_the_required_dimensions() -> None:
    """Hassfest enforces icon and logo sizes, and rejects redundant copies."""
    import struct

    brand = INTEGRATION / "brand"
    sizes = {}
    for path in brand.glob("*.png"):
        data = path.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path.name} is not a PNG"
        width, height = struct.unpack(">II", data[16:24])
        sizes[path.name] = (width, height)

    for name, (width, height) in sizes.items():
        base = name.removeprefix("dark_")
        if base == "icon.png":
            assert (width, height) == (256, 256), f"{name} is {width}x{height}"
        elif base == "icon@2x.png":
            assert (width, height) == (512, 512), f"{name} is {width}x{height}"
        elif base == "logo.png":
            assert 128 <= min(width, height) <= 256, f"{name} is {width}x{height}"
        elif base == "logo@2x.png":
            assert 256 <= min(width, height) <= 512, f"{name} is {width}x{height}"

    # A dark asset identical to its light counterpart is redundant.
    for name in sizes:
        if name.startswith("dark_"):
            light = name.removeprefix("dark_")
            assert (brand / name).read_bytes() != (brand / light).read_bytes(), (
                f"{name} duplicates {light}"
            )


def test_schemas_use_probatio_not_voluptuous() -> None:
    """Probatio is Home Assistant's validation engine.

    Home Assistant aliases voluptuous to probatio at import time, so the old
    name still works. Using probatio directly keeps the type hints honest and
    avoids depending on that compatibility shim.
    """
    offenders: list[str] = []
    for path in INTEGRATION.rglob("*.py"):
        source = path.read_text()
        for lineno, line in enumerate(source.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith(("import voluptuous", "from voluptuous")):
                offenders.append(f"{path.name}:{lineno} {stripped}")
            elif "voluptuous as vol" in stripped:
                offenders.append(f"{path.name}:{lineno} {stripped}")
    assert offenders == []


def test_flow_and_service_schemas_are_probatio_schemas() -> None:
    import probatio

    from custom_components.glinet_router.config_flow import (
        STEP_USER_DATA_SCHEMA,
        _config_schema,
    )

    assert isinstance(STEP_USER_DATA_SCHEMA, probatio.Schema)
    assert isinstance(_config_schema(), probatio.Schema)


def test_runtime_translations_match_strings_json() -> None:
    """translations/en.json is what Home Assistant loads at runtime.

    strings.json is the source; en.json is the built copy. When they drift,
    entity names silently fall back to the device class (so upload and download
    both show "Data rate") or disappear entirely.
    """
    source = json.loads((INTEGRATION / "strings.json").read_text())
    runtime = json.loads((INTEGRATION / "translations" / "en.json").read_text())
    assert runtime == source, (
        "translations/en.json is out of sync with strings.json; "
        "regenerate it (see CONTRIBUTING) before releasing"
    )


def test_no_translation_key_is_defined_twice_with_the_same_name() -> None:
    """Two keys sharing a name collide once they reach the entity registry."""
    source = json.loads((INTEGRATION / "strings.json").read_text())
    clashes: list[str] = []
    for platform, keys in source.get("entity", {}).items():
        by_name: dict[str, list[str]] = {}
        for key, value in keys.items():
            name = value.get("name")
            if name:
                by_name.setdefault(name, []).append(key)
        for name, duplicates in by_name.items():
            if len(duplicates) > 1:
                clashes.append(f"{platform}: {name} <- {duplicates}")
    assert clashes == []


def test_every_entity_has_a_runtime_name_translation() -> None:
    """Every translation key used in code must resolve at runtime."""
    runtime = json.loads((INTEGRATION / "translations" / "en.json").read_text())
    source = json.loads((INTEGRATION / "strings.json").read_text())
    for platform, keys in source.get("entity", {}).items():
        for key in keys:
            assert key in runtime["entity"].get(platform, {}), f"{platform}.{key}"


def test_dhcp_matchers_keep_the_oui_filter() -> None:
    """``registered_devices`` disables hostname/OUI filtering in the same matcher.

    Home Assistant's DHCP component does:

        if REGISTERED_DEVICES in matcher:
            registered_devices_domains.add(domain)
            continue          # <- skips macaddress/hostname matching entirely

    So mixing the two in one matcher makes every DHCP packet on the network
    start a flow. They have to live in separate matchers.
    """
    manifest = json.loads((INTEGRATION / "manifest.json").read_text())
    for matcher in manifest["dhcp"]:
        if matcher.get("registered_devices"):
            assert "macaddress" not in matcher, (
                "registered_devices replaces OUI matching in the same matcher; "
                "use a separate matcher"
            )
            assert "hostname" not in matcher, (
                "registered_devices replaces hostname matching in the same matcher; "
                "use a separate matcher"
            )
    oui = [m for m in manifest["dhcp"] if "macaddress" in m]
    assert oui, "the OUI matcher must exist to filter non-GL.iNet devices"


def test_discovery_probe_failures_are_not_logged_as_exceptions() -> None:
    """An unreachable host during DHCP discovery is expected, not a fault."""
    source = (INTEGRATION / "config_flow.py").read_text()
    start = source.index("async def check_reachable")
    end = source.index("async def attempt_login")
    block = source[start:end]
    assert "_LOGGER.exception" not in block, (
        "check_reachable runs for every discovered device; log at debug instead "
        "of dumping a traceback per unreachable host"
    )
