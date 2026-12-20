"""HVAC Drawer: live data of the card's schematics for a Tessera display."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.helpers.typing import ConfigType

from . import services, websocket
from .const import DOMAIN
from .manager import HvacDrawerConfigEntry, SchematicManager

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.IMAGE]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the websocket commands and the action."""
    websocket.async_register(hass)
    services.async_register(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: HvacDrawerConfigEntry) -> bool:
    """Set up the stored schematics."""
    manager = SchematicManager(hass, entry)
    await manager.async_load()
    entry.runtime_data = manager
    manager.async_start()
    entry.async_on_unload(manager.async_stop)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HvacDrawerConfigEntry) -> bool:
    """Unload the integration."""
    manager = entry.runtime_data
    await manager.async_close()
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        manager.async_reopen()
        return False
    return True


async def async_remove_entry(hass: HomeAssistant, entry: HvacDrawerConfigEntry) -> None:
    """Delete the stored schematics and pictures."""
    await SchematicManager(hass, entry).async_delete_storage()


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: HvacDrawerConfigEntry, device: DeviceEntry
) -> bool:
    """Delete a schematic from the device page."""
    if entry.state is not ConfigEntryState.LOADED:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="not_loaded"
        )
    for domain, slug in device.identifiers:
        if domain == DOMAIN:
            await entry.runtime_data.async_remove(slug)
    return True
