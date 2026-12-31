"""The shared contract of the second round: options, decimal sign, alarm lists."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
import pytest

from custom_components.hvac_drawer.packer import (
    build_attributes,
    pack_description,
    worst_case_bytes,
)

from .helpers import MAIN, TANK, set_states, tap, value_slot
from .test_parity import VECTORS

SELECT = "input_select.uzemmod"
NUMBER = "number.alapjel"


@pytest.mark.parametrize("case", VECTORS["alarm_lists"], ids=lambda case: case["name"])
def test_shared_alarm_lists(case: dict[str, Any]) -> None:
    slots = case["slots"]
    attributes = build_attributes(
        "0" * 8,
        "",
        "",
        [""] * len(slots),
        ["-"] * len(slots),
        fmt=3,
        alarm_names=[slot.get("names", []) for slot in slots],
        active_alarms=case["active"],
    )
    assert (attributes.get("an", []), attributes.get("a", [])) == (
        case["an"],
        case["a"],
    )
    description = pack_description(case["width"], case["height"], slots, [], fmt=3)
    assert worst_case_bytes(description, slots, fmt=3) == case["bytes"]


async def ask(client, kind: str, rev: str, **data: Any) -> dict[str, Any]:
    await client.send_json_auto_id(
        {"type": f"hvac_drawer/{kind}", "entity_id": MAIN, "rev": rev, **data}
    )
    answer = await client.receive_json()
    assert answer["success"], answer
    return answer["result"]


async def publish_taps(publish, **changes: Any) -> str:
    res = await publish(
        fmt=3,
        taps=[
            tap(entity=SELECT, kind="select"),
            tap(entity=NUMBER, kind="number", x=100),
        ],
        **changes,
    )
    assert res["success"], res
    return res["result"]["rev"]


async def test_options_longer_than_48_bytes_are_left_out(
    hass: HomeAssistant, publish, client
) -> None:
    fits = "x" * 46 + "é"  # 48 bytes
    over = "x" * 49
    across = "x" * 47 + "é"  # the accented letter crosses the 48th byte
    short = [str(number) for number in range(13)]
    options = [over, fits, across, *short]
    hass.states.async_set(SELECT, fits, {"options": options})
    rev = await publish_taps(publish)
    result = await ask(client, "options", rev, index=0)
    # Twelve of those that fit, in the original order.
    assert result["options"] == [fits, *short[:11]]
    assert result["current"] == fits
    hass.states.async_set(SELECT, over, {"options": options})
    assert (await ask(client, "options", rev, index=0))["current"] == ""


@pytest.mark.parametrize("decimal", [",", "."])
async def test_decimal_sign_is_in_the_answers(
    hass: HomeAssistant, publish, client, decimal: str
) -> None:
    set_states(hass)
    hass.states.async_set(NUMBER, "20.5")
    rev = await publish_taps(publish, decimal=decimal, slots=[value_slot(trend=True)])
    assert (await ask(client, "number", rev, index=1))["decimal"] == decimal
    history = await ask(client, "history", rev, slot=0, hours=1)
    assert history["decimal"] == decimal


@pytest.mark.parametrize(
    ("values", "precision", "wanted"),
    [
        ((42.1, 68.4), None, (42.1, 68.4)),
        ((0.042, 0.049), None, (0.042, 0.049)),
        ((1.512, 1.514), None, (1.512, 1.514)),
        ((0.0000001, 0.0000001), None, (0.0, 0.0)),
        ((0.0, 0.0), None, (0.0, 0.0)),
        ((1234.56, 1234.56), None, (1234.6, 1234.6)),
        ((0.042, 0.049), 1, (0.0, 0.0)),
    ],
)
async def test_history_rounding_follows_the_values(
    hass: HomeAssistant,
    entry,
    publish,
    client,
    values: tuple[float, float],
    precision: int | None,
    wanted: tuple[float, float],
) -> None:
    set_states(hass)
    slot = value_slot(trend=True, precision=precision)
    if precision is None:
        del slot["precision"]
    rev = await publish_taps(publish, slots=[slot])
    now = hass.loop.time()
    schematic = entry.runtime_data.schematics["kazanhaz"]
    schematic._trend_samples[0] = [(now - 3000, values[0]), (now - 1, values[1])]
    result = await ask(client, "history", rev, slot=0, hours=1)
    assert (result["min"], result["max"]) == wanted
    points = [point for point in result["p"] if point is not None]
    assert (points[0], points[-1]) == wanted
    assert TANK not in str(result)
