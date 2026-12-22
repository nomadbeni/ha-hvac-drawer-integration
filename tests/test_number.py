"""Tests for number / input_number setpoint adjustment support (issue #57)."""

from __future__ import annotations

import json

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest
import voluptuous as vol

from custom_components.hvac_drawer.packer import pack_description
from custom_components.hvac_drawer.validation import PublishError, validate_schematic

from .helpers import MAIN, publish_message, set_states

NUM = "number.hmv_alapjel"
INUM = "input_number.futes_alapjel"


def test_number_pack_and_validation() -> None:
    msg = publish_message()
    msg["fmt"] = 3
    msg["taps"].append(
        {
            "x": 100,
            "y": 100,
            "w": 60,
            "h": 60,
            "entity": NUM,
            "confirm": False,
            "kind": "number",
            "name": "HMV alapjel",
        }
    )
    cfg = validate_schematic(msg)
    assert cfg["taps"][1]["kind"] == "number"
    d = pack_description(400, 300, cfg["slots"], cfg["taps"], fmt=3)
    assert d.endswith("3")

    # Wrong domain for kind="number" is rejected.
    bad = publish_message()
    bad["fmt"] = 3
    bad["taps"].append(
        {
            "x": 100,
            "y": 100,
            "w": 60,
            "h": 60,
            "entity": "switch.kazan_kor1_szivattyu",
            "confirm": False,
            "kind": "number",
        }
    )
    with pytest.raises(PublishError):
        validate_schematic(bad)


async def test_number_ws_and_service(
    hass: HomeAssistant, entry, publish, client
) -> None:
    set_states(hass)
    hass.states.async_set(
        NUM,
        "48.0",
        {
            "friendly_name": "HMV alapjel",
            "min": 30.0,
            "max": 65.0,
            "step": 0.5,
            "unit_of_measurement": "°C",
        },
    )
    hass.states.async_set(
        INUM,
        "21.5",
        {
            "friendly_name": "Fűtés alapjel",
            "min": 15.0,
            "max": 28.0,
            "step": 0.5,
            "unit_of_measurement": "°C",
        },
    )
    called_num: list[dict] = []
    called_inum: list[dict] = []

    async def fake_set_num(call) -> None:
        called_num.append(dict(call.data))

    async def fake_set_inum(call) -> None:
        called_inum.append(dict(call.data))

    hass.services.async_register("number", "set_value", fake_set_num)
    hass.services.async_register("input_number", "set_value", fake_set_inum)

    msg = publish_message()
    msg["fmt"] = 3
    msg["taps"].extend(
        [
            {
                "x": 100,
                "y": 100,
                "w": 60,
                "h": 60,
                "entity": NUM,
                "confirm": False,
                "kind": "number",
                "name": "HMV",
            },
            {
                "x": 200,
                "y": 100,
                "w": 60,
                "h": 60,
                "entity": INUM,
                "confirm": False,
                "kind": "number",
            },
        ]
    )
    res = await publish(**msg)
    assert res["success"], res
    rev = res["result"]["rev"]

    # WS returns current, min, max, step, unit without leaking entity_id.
    await client.send_json_auto_id(
        {"type": "hvac_drawer/number", "entity_id": MAIN, "rev": rev, "index": 1}
    )
    ans = await client.receive_json()
    assert ans["success"], ans
    payload = ans["result"]
    assert payload["name"] == "HMV"
    assert payload["current"] == 48.0
    assert payload["min"] == 30.0
    assert payload["max"] == 65.0
    assert payload["step"] == 0.5
    assert payload["unit"] == "°C"
    assert NUM not in json.dumps(payload)

    # Non-number tap index returns not_number error.
    await client.send_json_auto_id(
        {"type": "hvac_drawer/number", "entity_id": MAIN, "rev": rev, "index": 0}
    )
    ans_bad = await client.receive_json()
    assert not ans_bad["success"]
    assert ans_bad["error"]["code"] == "not_number"

    # Valid numeric value calls number.set_value (also accepts stringified value from ESPHome).
    await hass.services.async_call(
        "hvac_drawer",
        "set_number",
        {"entity_id": MAIN, "rev": rev, "index": 1, "value": "49.5"},
        blocking=True,
    )
    assert called_num == [{"entity_id": NUM, "value": 49.5}]

    # input_number calls input_number.set_value.
    await hass.services.async_call(
        "hvac_drawer",
        "set_number",
        {"entity_id": MAIN, "rev": rev, "index": 2, "value": 22.0},
        blocking=True,
    )
    assert called_inum == [{"entity_id": INUM, "value": 22.0}]

    # Out of range, stale rev, wrong kind, bool/non-numeric value are refused.
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "hvac_drawer",
            "set_number",
            {"entity_id": MAIN, "rev": rev, "index": 1, "value": 99.0},
            blocking=True,
        )
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "hvac_drawer",
            "set_number",
            {"entity_id": MAIN, "rev": "00000000", "index": 1, "value": 45.0},
            blocking=True,
        )
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "hvac_drawer",
            "set_number",
            {"entity_id": MAIN, "rev": rev, "index": 0, "value": 45.0},
            blocking=True,
        )
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            "hvac_drawer",
            "set_number",
            {"entity_id": MAIN, "rev": rev, "index": 1, "value": True},
            blocking=True,
        )
    assert len(called_num) == 1

    # Unavailable entity returns unavailable on WS and raises on service.
    hass.states.async_set(NUM, "unavailable", {"min": 30.0, "max": 65.0, "step": 0.5})
    await client.send_json_auto_id(
        {"type": "hvac_drawer/number", "entity_id": MAIN, "rev": rev, "index": 1}
    )
    ans_unavail = await client.receive_json()
    assert not ans_unavail["success"]
    assert ans_unavail["error"]["code"] == "unavailable"
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "hvac_drawer",
            "set_number",
            {"entity_id": MAIN, "rev": rev, "index": 1, "value": 45.0},
            blocking=True,
        )
