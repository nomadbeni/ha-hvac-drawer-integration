"""The tap action, called by the display."""

from __future__ import annotations

import re
from typing import Any

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TOGGLE
from homeassistant.core import DOMAIN as HA_DOMAIN, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized, UnknownUser
from homeassistant.helpers import config_validation as cv
import voluptuous as vol

from .const import DOMAIN, MAX_TAPS, REV_RE
from .websocket import async_get_manager

_INDEX_RE = re.compile(r"[0-9]{1,3}\Z")


def _index(value: Any) -> int:
    """Accept a whole number, or its ASCII digits as text.

    ESPHome sends every value as text. True, 1.9 or " 1" are refused rather than
    turned into a valid index: a wrong tap must not toggle another entity.
    """
    if type(value) is int:
        return value
    if isinstance(value, str) and _INDEX_RE.match(value):
        return int(value)
    raise vol.Invalid("must be a whole number")


TAP_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_id,
        vol.Required("rev"): vol.All(str, vol.Match(REV_RE)),
        vol.Required("index"): vol.All(_index, vol.Range(min=0, max=MAX_TAPS - 1)),
    }
)


SELECT_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_id,
        vol.Required("rev"): vol.All(str, vol.Match(REV_RE)),
        vol.Required("index"): vol.All(_index, vol.Range(min=0, max=MAX_TAPS - 1)),
        vol.Required("option"): vol.All(str, vol.Length(min=1, max=120)),
    }
)


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register the actions."""
    hass.services.async_register(DOMAIN, "tap", _async_tap, schema=TAP_SCHEMA)
    hass.services.async_register(DOMAIN, "select", _async_select, schema=SELECT_SCHEMA)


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


async def _async_select(call: ServiceCall) -> None:
    """Select a valid option on a published select / input_select tap area."""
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
    tap = taps[call.data["index"]]
    if tap.get("kind") != "select":
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="unknown_tap"
        )
    entity_id = tap["entity"]
    option = call.data["option"]
    st = hass.states.get(entity_id)
    options = st.attributes.get("options") if st is not None else None
    if not isinstance(options, list) or option not in options:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="invalid_option"
        )
    if (user_id := call.context.user_id) is not None:
        if (user := await hass.auth.async_get_user(user_id)) is None:
            raise UnknownUser(context=call.context)
        if not user.permissions.check_entity(entity_id, POLICY_CONTROL):
            raise Unauthorized(
                context=call.context, entity_id=entity_id, permission=POLICY_CONTROL
            )
    domain = entity_id.split(".", 1)[0]
    await hass.services.async_call(
        domain,
        "select_option",
        {ATTR_ENTITY_ID: entity_id, "option": option},
        blocking=True,
        context=call.context,
    )
