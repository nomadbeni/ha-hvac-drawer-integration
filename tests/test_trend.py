"""Trend marks follow the passing of time, not only the state changes (#11)."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
import pytest

from .helpers import MAIN, TANK, set_states, value_slot
from .test_live import advance


@pytest.fixture
async def trend(hass: HomeAssistant, publish, freezer):
    """Publish one value with a trend mark; return (set value, read mark)."""
    set_states(hass, tank="40")
    res = await publish(fmt=3, slots=[value_slot(trend=True)], taps=[])
    assert res["success"], res

    async def change(value: str) -> None:
        hass.states.async_set(TANK, value, {"unit_of_measurement": "°C"})
        # Evaluated half a second later.
        await advance(hass, freezer, 0.5)

    def mark() -> str:
        return "".join(hass.states.get(MAIN).attributes.get("t", ["."]))

    return change, mark


async def test_rise_fades_to_steady(hass: HomeAssistant, trend, freezer) -> None:
    change, mark = trend
    await advance(hass, freezer, 60)
    await change("45")
    await advance(hass, freezer, 6)
    assert mark() == "+"
    # Still inside the window of the old value.
    await advance(hass, freezer, 500)
    assert mark() == "+"
    # The old value left the window, without any state change.
    await advance(hass, freezer, 100)
    await advance(hass, freezer, 6)
    assert mark() == "="
    await advance(hass, freezer, 6 * 3600)
    assert mark() == "="


async def test_jump_after_a_long_steady_time(
    hass: HomeAssistant, trend, freezer
) -> None:
    change, mark = trend
    await advance(hass, freezer, 660)
    await change("45")
    await advance(hass, freezer, 6)
    assert mark() == "+"


async def test_unavailable_has_no_trend(hass: HomeAssistant, trend, freezer) -> None:
    change, mark = trend
    await advance(hass, freezer, 60)
    await change("45")
    await advance(hass, freezer, 6)
    await change("unavailable")
    await advance(hass, freezer, 6)
    assert mark() == "."
    await advance(hass, freezer, 3600)
    assert mark() == "."
    # The value before a long outage is not the start of the window.
    await change("50")
    await advance(hass, freezer, 6)
    assert mark() == "."
    await advance(hass, freezer, 60)
    await change("52")
    await advance(hass, freezer, 6)
    assert mark() == "+"


async def test_sign_turns_when_the_window_moves(
    hass: HomeAssistant, trend, freezer
) -> None:
    change, mark = trend
    await advance(hass, freezer, 100)
    await change("45")
    await advance(hass, freezer, 100)
    await change("40")
    await advance(hass, freezer, 6)
    assert mark() == "="
    # The first 40 left the window: the start is 45 now.
    await advance(hass, freezer, 500)
    await advance(hass, freezer, 6)
    assert mark() == "-"
    await advance(hass, freezer, 100)
    await advance(hass, freezer, 6)
    assert mark() == "="
