from __future__ import annotations

from pathlib import Path

import pytest

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def _serve_this_repo_as_custom_components(monkeypatch):
    """Point Home Assistant's custom_components namespace at this repository.

    pytest_homeassistant_custom_component redirects ``custom_components`` to its
    own empty testing_config directory, so integrations that rely on loader
    metadata (dhcp, zeroconf, ssdp, bluetooth matchers) see no manifest.
    """
    import custom_components

    repo = str(Path(__file__).resolve().parents[1] / "custom_components")
    monkeypatch.setattr(custom_components, "__path__", [repo], raising=False)


@pytest.fixture
def mock_setup_entry():
    """Stop the integration from contacting the router during flow tests."""
    from unittest.mock import AsyncMock, patch

    with patch(
        "custom_components.glinet_router.async_setup_entry",
        new=AsyncMock(return_value=True),
    ):
        yield
