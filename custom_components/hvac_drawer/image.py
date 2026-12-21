"""Image entities: the dark picture with the live attributes, and the light one."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any

from aiohttp import web
from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .manager import (
    HvacDrawerConfigEntry,
    Schematic,
    SchematicManager,
    device_info,
    suggested_entity_id,
    unique_id,
)
from .pictures import VARIANTS, read_tinted

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HvacDrawerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the stored schematics and accept new ones at run time."""
    manager = entry.runtime_data

    @callback
    def add(schematics: Iterable[Schematic]) -> None:
        async_add_entities(
            SchematicImage(hass, manager, schematic, variant)
            for schematic in schematics
            for variant in VARIANTS
        )

    manager.add_entities = add
    add(manager.schematics.values())


class SchematicImage(ImageEntity):
    """One picture of a schematic."""

    _attr_content_type = "image/png"
    _attr_has_entity_name = True
    _unrecorded_attributes = frozenset(
        {"fmt", "rev", "p", "n", "alt", "d", "v", "s", "t", "tn", "an", "a"}
    )

    def __init__(
        self,
        hass: HomeAssistant,
        manager: SchematicManager,
        schematic: Schematic,
        variant: str,
    ) -> None:
        """Initialize the entity."""
        super().__init__(hass)
        self._manager = manager
        self._schematic = schematic
        self._variant = variant
        self._attr_unique_id = unique_id(schematic.slug, variant)
        self._attr_device_info = device_info(schematic.config)
        self._attr_image_last_updated = schematic.updated
        if variant == "dark":
            # The main entity is named after the schematic.
            self._attr_name = None
        else:
            self._attr_translation_key = "light"
        self.entity_id = suggested_entity_id(schematic.slug, variant)
        # The last picture with its state colours, for a second display.
        self._tinted: tuple[str, str | None, bytes] | None = None

    async def async_added_to_hass(self) -> None:
        """Tell the main entity about the id of the light one."""
        self._schematic.entities[self._variant] = self
        self._schematic.async_write()

    async def async_will_remove_from_hass(self) -> None:
        """Leave the schematic, also before a rename."""
        self._schematic.entities.pop(self._variant, None)
        if self._variant == "light":
            self._schematic.async_write()

    @callback
    def async_version_changed(self, config: dict[str, Any], updated: datetime) -> None:
        """Take the time and the name of a new version; the schematic writes."""
        # Home Assistant registers the device again when an entity is renamed.
        self._attr_device_info = device_info(config)
        self._attr_image_last_updated = updated

    @callback
    def async_picture_changed(self, updated: datetime) -> None:
        """Take the time of newly coloured symbols; the schematic writes."""
        self._attr_image_last_updated = updated

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the packed schematic, on the main entity only."""
        return self._schematic.attributes if self._variant == "dark" else None

    async def async_image(self) -> bytes:
        """Return the stored picture, or answer 404 if its file is gone."""
        while True:
            rev, picture = self._schematic.rev, self._schematic.picture
            if picture and self._tinted and self._tinted[:2] == (rev, picture):
                return self._tinted[2]
            data = await self.hass.async_add_executor_job(
                read_tinted,
                self._manager.directory,
                self._schematic.slug,
                rev,
                self._variant,
                self._schematic.picture_colors(self._variant),
            )
            # A publish may have replaced the file while it was read.
            if data is not None:
                # A slower answer must not push out a newer picture.
                if picture and picture == self._schematic.picture:
                    self._tinted = (rev, picture, data)
                return data
            if rev == self._schematic.rev:
                raise web.HTTPNotFound
