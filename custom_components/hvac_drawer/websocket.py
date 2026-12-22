"""Websocket commands used by the card (docs/DISPLAY.md, section 2)."""

from __future__ import annotations

from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
import voluptuous as vol

from .const import (
    DOMAIN,
    FMT,
    HISTORY_HOURS,
    MAX_BYTES,
    MAX_SLOTS,
    TAP_KINDS,
    VERSION,
)
from .manager import SchematicManager
from .pictures import TINTS
from .validation import PublishError, validate_schematic, validate_slug


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register the commands."""
    websocket_api.async_register_command(hass, ws_info)
    websocket_api.async_register_command(hass, ws_publish)
    websocket_api.async_register_command(hass, ws_remove)
    websocket_api.async_register_command(hass, ws_history)
    websocket_api.async_register_command(hass, ws_options)
    websocket_api.async_register_command(hass, ws_number)


@callback
def async_get_manager(hass: HomeAssistant) -> SchematicManager | None:
    """Return the manager while the integration is loaded."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    return entries[0].runtime_data if entries else None


@callback
def _get_manager(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> SchematicManager | None:
    """Return the manager, or answer like a missing integration."""
    if (manager := async_get_manager(hass)) is None:
        connection.send_error(
            msg["id"],
            websocket_api.ERR_UNKNOWN_COMMAND,
            "The HVAC Drawer integration is not loaded",
        )
    return manager


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/info"})
@callback
def ws_info(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return the version and the published schematics."""
    if manager := _get_manager(hass, connection, msg):
        connection.send_result(
            msg["id"],
            {
                "version": VERSION,
                "fmt": FMT,
                "max_slots": MAX_SLOTS,
                "tap_kinds": list(TAP_KINDS),
                "schematics": manager.async_info(),
            },
        )


# The fields are checked by validate_schematic(), which names the wrong field and
# never copies the request into the error message (the pictures are large).
@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/publish",
        **{
            vol.Optional(key): object
            for key in (
                "fmt",
                "slug",
                "name",
                "width",
                "height",
                "decimal",
                "png_dark",
                "png_light",
                "colors",
                *TINTS,
                "slots",
                "taps",
            )
        },
    }
)
@websocket_api.async_response
async def ws_publish(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Store a schematic."""
    if (manager := _get_manager(hass, connection, msg)) is None:
        return
    try:
        result = await manager.async_publish(
            validate_schematic(msg),
            msg.get("png_dark"),
            msg.get("png_light"),
            {name: msg.get(name) for name in TINTS},
        )
    except PublishError as err:
        connection.send_error(msg["id"], err.code, err.message)
        return
    connection.send_result(msg["id"], {**result, "max_bytes": MAX_BYTES})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/remove", vol.Optional("slug"): object}
)
@websocket_api.async_response
async def ws_remove(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Delete a schematic."""
    if (manager := _get_manager(hass, connection, msg)) is None:
        return
    try:
        slug = validate_slug(msg.get("slug"))
    except PublishError as err:
        connection.send_error(msg["id"], err.code, err.message)
        return
    if not await manager.async_remove(slug):
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, f"slug: no schematic named {slug}"
        )
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/history",
        vol.Required("entity_id"): str,
        vol.Required("rev"): str,
        vol.Required("slot"): int,
        vol.Required("hours"): vol.In(HISTORY_HOURS),
    }
)
@websocket_api.async_response
async def ws_history(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return downsampled history for one published V slot."""
    if (manager := _get_manager(hass, connection, msg)) is None:
        return
    try:
        result = await manager.async_history(
            msg["entity_id"], msg["rev"], msg["slot"], msg["hours"]
        )
    except PublishError as err:
        connection.send_error(msg["id"], err.code, err.message)
        return
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/options",
        vol.Required("entity_id"): str,
        vol.Required("rev"): str,
        vol.Required("index"): int,
    }
)
@callback
def ws_options(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return live options for one published select tap area."""
    if (manager := _get_manager(hass, connection, msg)) is None:
        return
    try:
        result = manager.async_options(msg["entity_id"], msg["rev"], msg["index"])
    except PublishError as err:
        connection.send_error(msg["id"], err.code, err.message)
        return
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/number",
        vol.Required("entity_id"): str,
        vol.Required("rev"): str,
        vol.Required("index"): int,
    }
)
@callback
def ws_number(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return live value and range for one published number tap area."""
    if (manager := _get_manager(hass, connection, msg)) is None:
        return
    try:
        result = manager.async_number(msg["entity_id"], msg["rev"], msg["index"])
    except PublishError as err:
        connection.send_error(msg["id"], err.code, err.message)
        return
    connection.send_result(msg["id"], result)
