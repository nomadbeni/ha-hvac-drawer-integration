"""Shared fixtures. Every entity is invented."""

from __future__ import annotations

from collections.abc import Callable, Generator
from typing import Any
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, mock_storage

from custom_components.hvac_drawer.const import DOMAIN

from .helpers import publish_message


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load integrations from custom_components."""


@pytest.fixture
def hass_storage() -> Generator[dict[str, Any]]:
    """Mock the storage of Home Assistant, but keep the integration's own real."""
    names = ("_async_load", "_async_write_data", "async_remove")
    real = {name: getattr(Store, name) for name in names}

    def route(name: str, mocked: Any) -> Any:
        async def call(store: Store, *args: Any) -> Any:
            method = real[name] if store.key == DOMAIN else mocked
            return await method(store, *args)

        return call

    with mock_storage() as data:
        patches = [
            patch.object(Store, name, route(name, getattr(Store, name)))
            for name in names
        ]
        for item in patches:
            item.start()
        yield data
        for item in patches:
            item.stop()


@pytest.fixture
def config_dir(hass: HomeAssistant, tmp_path) -> str:
    """Use a private configuration directory, the tests write real files."""
    (tmp_path / ".storage").mkdir()
    hass.config.config_dir = str(tmp_path)
    return tmp_path


@pytest.fixture
async def entry(hass: HomeAssistant, config_dir) -> MockConfigEntry:
    """Set up the integration with its real storage."""
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, title="HVAC Drawer")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
async def client(hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client) -> Any:
    """Return an administrator's websocket client."""
    return await hass_ws_client(hass)


@pytest.fixture
def publish(hass: HomeAssistant, client: Any) -> Callable[..., Any]:
    """Return a function that publishes and returns the answer."""

    async def run(**changes: Any) -> dict[str, Any]:
        await client.send_json_auto_id(publish_message(**changes))
        answer = await client.receive_json()
        await hass.async_block_till_done()
        return answer

    return run
