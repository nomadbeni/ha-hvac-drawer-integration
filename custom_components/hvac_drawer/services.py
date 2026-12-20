"""The tap action, called by the display."""

from __future__ import annotations

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TOGGLE
from homeassistant.core import DOMAIN as HA_DOMAIN, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized, UnknownUser
from homeassistant.helpers import config_validation as cv
import voluptuous as vol

from .const import DOMAIN, MAX_TAPS, REV_RE
from .websocket import async_get_manager

TAP_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_id,
        vol.Required("rev"): vol.All(str, vol.Match(REV_RE)),
        # ESPHome sends every value as text.
        vol.Required("index"): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=MAX_TAPS - 1)
        ),
    }
)


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register the action."""
    hass.services.async_register(DOMAIN, "tap", _async_tap, schema=TAP_SCHEMA)


async def _async_tap(call: ServiceCall) -> None:
    """Toggle the entity of a published tap area, and nothing else."""
    hass = call.hass
    if (manager := async_get_manager(hass)) is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="not_loaded"
        )
    if (schematic := manager.async_find(call.data[ATTR_ENTITY_ID])) is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="unknown_schematic"
        )
    if call.data["rev"] != schematic.rev:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="old_version"
        )
    taps = schematic.config["taps"]
    if call.data["index"] >= len(taps):
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="unknown_tap"
        )
    entity_id = taps[call.data["index"]]["entity"]
    # A display has no user. A person needs the right to control the entity.
    if (user_id := call.context.user_id) is not None:
        if (user := await hass.auth.async_get_user(user_id)) is None:
            raise UnknownUser(context=call.context)
        if not user.permissions.check_entity(entity_id, POLICY_CONTROL):
            raise Unauthorized(
                context=call.context, entity_id=entity_id, permission=POLICY_CONTROL
            )
    await hass.services.async_call(
        HA_DOMAIN,
        SERVICE_TOGGLE,
        {ATTR_ENTITY_ID: entity_id},
        blocking=True,
        context=call.context,
    )
