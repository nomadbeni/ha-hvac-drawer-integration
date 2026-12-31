"""What the display gets and calls: fmt 2 without colours, taps, numbers (#13 #15 #17)."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
import pytest
from pytest_homeassistant_custom_component.common import async_mock_service
import voluptuous as vol

from custom_components.hvac_drawer.packer import build_attributes

from .helpers import MAIN, set_states, tap

HEATER = "water_heater.hmv"
NUMBER = "number.alapjel"


async def test_fmt2_without_colors_is_sent_as_fmt1(
    hass: HomeAssistant, publish
) -> None:
    set_states(hass)
    res = await publish(fmt=2)
    assert res["success"], res
    attributes = hass.states.get(MAIN).attributes
    # A plugin refuses fmt 2 without the version of a tinted picture.
    assert attributes["fmt"] == 1
    assert "p" not in attributes
    assert attributes["d"][0].startswith("1")


def test_fmt2_with_colors_stays_fmt2() -> None:
    attributes = build_attributes("0" * 8, "", "1", [""], ["-"], "0" * 8, fmt=2)
    assert attributes["fmt"] == 2


@pytest.mark.parametrize(
    ("state", "service"),
    [("off", "turn_on"), ("eco", "turn_off"), ("electric", "turn_off")],
)
async def test_tap_switches_a_water_heater_by_its_state(
    hass: HomeAssistant, publish, state: str, service: str
) -> None:
    set_states(hass)
    hass.states.async_set(HEATER, state)
    calls = {
        name: async_mock_service(hass, "water_heater", name)
        for name in ("turn_on", "turn_off")
    }
    rev = (await publish(taps=[tap(entity=HEATER)]))["result"]["rev"]
    await hass.services.async_call(
        "hvac_drawer",
        "tap",
        {"entity_id": MAIN, "rev": rev, "index": 0},
        blocking=True,
    )
    assert [call.data["entity_id"] for call in calls.pop(service)] == [HEATER]
    assert [len(other) for other in calls.values()] == [0]


@pytest.mark.parametrize(
    ("kind", "entity"), [("number", NUMBER), ("select", "select.uzemmod")]
)
async def test_tap_refuses_other_kinds_of_area(
    hass: HomeAssistant, publish, kind: str, entity: str
) -> None:
    set_states(hass)
    calls = async_mock_service(hass, "homeassistant", "toggle")
    res = await publish(fmt=3, taps=[tap(entity=entity, kind=kind)])
    with pytest.raises(ServiceValidationError) as error:
        await hass.services.async_call(
            "hvac_drawer",
            "tap",
            {"entity_id": MAIN, "rev": res["result"]["rev"], "index": 0},
            blocking=True,
        )
    assert error.value.translation_key == "unknown_tap"
    assert calls == []


async def set_number(hass: HomeAssistant, rev: str, value: str) -> None:
    await hass.services.async_call(
        "hvac_drawer",
        "set_number",
        {"entity_id": MAIN, "rev": rev, "index": 0, "value": value},
        blocking=True,
    )


async def test_numbers_in_exponent_form(hass: HomeAssistant, publish) -> None:
    set_states(hass)
    hass.states.async_set(NUMBER, "1", {"min": -1e8, "max": 1e8})
    calls = async_mock_service(hass, "number", "set_value")
    res = await publish(fmt=3, taps=[tap(entity=NUMBER, kind="number")])
    rev = res["result"]["rev"]
    # The plugin's JSON writer uses this form for large and very small numbers.
    sent = ["1e7", "2.0001e7", "-1e7", "1e-5", "1E+7"]
    for value in sent:
        await set_number(hass, rev, value)
    assert [call.data["value"] for call in calls] == [float(v) for v in sent]
    for value in ("1e999", "1e", "e5", "1e1.5", "nan", "inf", "1e" + "0" * 39):
        with pytest.raises(vol.Invalid):
            await set_number(hass, rev, value)
    assert len(calls) == len(sent)
