"""The tap action, called by the display."""

from __future__ import annotations

import math
import re
from typing import Any

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TOGGLE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
)
from homeassistant.core import DOMAIN as HA_DOMAIN, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized, UnknownUser
from homeassistant.helpers import config_validation as cv
import voluptuous as vol

from .const import DOMAIN, MAX_TAPS, REV_RE
from .evaluator import to_number
from .websocket import async_get_manager

_INDEX_RE = re.compile(r"[0-9]{1,3}\Z")
# With an exponent too: the display's JSON writer sends 1e7 and 1e-5 that way.
_NUMBER_RE = re.compile(r"-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?\Z")


def _number_value(value: Any) -> float:
    """Accept a finite number, or its ASCII decimal representation (as ESPHome sends)."""
    if isinstance(value, bool):
        raise vol.Invalid("must be a finite number")
    if isinstance(value, (int, float)) or (
        isinstance(value, str) and len(value) <= 40 and _NUMBER_RE.match(value)
    ):
        num = float(value)
    else:
        raise vol.Invalid("must be a finite number")
    if not math.isfinite(num):
        raise vol.Invalid("must be a finite number")
    return num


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


SET_NUMBER_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_id,
        vol.Required("rev"): vol.All(str, vol.Match(REV_RE)),
        vol.Required("index"): vol.All(_index, vol.Range(min=0, max=MAX_TAPS - 1)),
        vol.Required("value"): _number_value,
    }
)


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register the actions."""
    hass.services.async_register(DOMAIN, "tap", _async_tap, schema=TAP_SCHEMA)
    hass.services.async_register(DOMAIN, "select", _async_select, schema=SELECT_SCHEMA)
    hass.services.async_register(
        DOMAIN, "set_number", _async_set_number, schema=SET_NUMBER_SCHEMA
    )


async def _async_tap(call: ServiceCall) -> None:
    """Toggle the entity of a published toggle area, and nothing else."""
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
    if tap.get("kind", "toggle") != "toggle":
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="unknown_tap"
        )
    entity_id = tap["entity"]
    # A display has no user. A person needs the right to control the entity.
    if (user_id := call.context.user_id) is not None:
        if (user := await hass.auth.async_get_user(user_id)) is None:
            raise UnknownUser(context=call.context)
        if not user.permissions.check_entity(entity_id, POLICY_CONTROL):
            raise Unauthorized(
                context=call.context, entity_id=entity_id, permission=POLICY_CONTROL
            )
    domain, service = HA_DOMAIN, SERVICE_TOGGLE
    # There is no water_heater.toggle: decide by the state, as the frontend does.
    if entity_id.split(".", 1)[0] == "water_heater":
        state = hass.states.get(entity_id)
        domain = "water_heater"
        service = (
            SERVICE_TURN_ON
            if state is not None and state.state == STATE_OFF
            else SERVICE_TURN_OFF
        )
    await hass.services.async_call(
        domain,
        service,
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


async def _async_set_number(call: ServiceCall) -> None:
    """Set a validated numeric value on a published number / input_number tap area."""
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
    if tap.get("kind") != "number":
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="unknown_tap"
        )
    entity_id = tap["entity"]
    st = hass.states.get(entity_id)
    if st is None or st.state in ("unavailable", "unknown"):
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="entity_unavailable"
        )
    min_v = to_number(st.attributes.get("min"))
    max_v = to_number(st.attributes.get("max"))
    lo = 0.0 if min_v is None else min_v
    hi = 100.0 if max_v is None else max_v
    value = float(call.data["value"])
    if not lo < hi or value < lo - 1e-6 or value > hi + 1e-6:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="out_of_range"
        )
    value = min(hi, max(lo, value))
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
        "set_value",
        {ATTR_ENTITY_ID: entity_id, "value": value},
        blocking=True,
        context=call.context,
    )
