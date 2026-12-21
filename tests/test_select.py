"""Tests for select / input_select option picker support (issue #52)."""

from __future__ import annotations

import json

from homeassistant.core import HomeAssistant

from custom_components.hvac_drawer.packer import pack_description
from custom_components.hvac_drawer.validation import validate_schematic

from .helpers import MAIN, publish_message, set_states

SEL = "select.keringteto_uzemmod"


def test_select_pack_and_validation() -> None:
    msg = publish_message()
    msg["fmt"] = 3
    msg["taps"].append(
        {
            "x": 100,
            "y": 100,
            "w": 60,
            "h": 60,
            "entity": SEL,
            "confirm": False,
            "kind": "select",
            "name": "Üzemmód",
        }
    )
    cfg = validate_schematic(msg)
    assert cfg["taps"][1]["kind"] == "select"
    d = pack_description(400, 300, cfg["slots"], cfg["taps"], fmt=3)
    assert d.endswith("2")


async def test_select_options_ws_and_service(
    hass: HomeAssistant, entry, publish, client
) -> None:
    set_states(hass)
    hass.states.async_set(
        SEL,
        "Auto",
        {"friendly_name": "Keringtető üzemmód", "options": ["Ki", "Kézi", "Auto"]},
    )
    called: list[dict] = []

    async def fake_select(call) -> None:
        called.append(dict(call.data))

    hass.services.async_register("select", "select_option", fake_select)

    msg = publish_message()
    msg["fmt"] = 3
    msg["taps"].append(
        {
            "x": 100,
            "y": 100,
            "w": 60,
            "h": 60,
            "entity": SEL,
            "confirm": False,
            "kind": "select",
            "name": "Üzemmód",
        }
    )
    res = await publish(**msg)
    assert res["success"], res
    rev = res["result"]["rev"]

    # Options WS returns options without leaking entity_id.
    await client.send_json_auto_id(
        {"type": "hvac_drawer/options", "entity_id": MAIN, "rev": rev, "index": 1}
    )
    ans = await client.receive_json()
    assert ans["success"], ans
    payload = ans["result"]
    assert payload["current"] == "Auto"
    assert payload["options"] == ["Ki", "Kézi", "Auto"]
    assert SEL not in json.dumps(payload)

    # Valid option calls select.select_option.
    await hass.services.async_call(
        "hvac_drawer",
        "select",
        {"entity_id": MAIN, "rev": rev, "index": 1, "option": "Kézi"},
        blocking=True,
    )
    assert called == [{"entity_id": SEL, "option": "Kézi"}]

    # Negative tests: invalid option, stale rev, non-select index.
    from homeassistant.exceptions import HomeAssistantError
    import pytest

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "hvac_drawer",
            "select",
            {"entity_id": MAIN, "rev": rev, "index": 1, "option": "NincsIlyen"},
            blocking=True,
        )
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "hvac_drawer",
            "select",
            {"entity_id": MAIN, "rev": "00000000", "index": 1, "option": "Kézi"},
            blocking=True,
        )
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "hvac_drawer",
            "select",
            {"entity_id": MAIN, "rev": rev, "index": 0, "option": "Kézi"},
            blocking=True,
        )
    assert len(called) == 1

    # >12 options capped at 12 and options >63 UTF-8 bytes skipped.
    many_opts = ["x" * 64] + [f"Opt {i}" for i in range(15)]
    hass.states.async_set(
        SEL, "Opt 0", {"friendly_name": "Keringtető üzemmód", "options": many_opts}
    )
    await client.send_json_auto_id(
        {"type": "hvac_drawer/options", "entity_id": MAIN, "rev": rev, "index": 1}
    )
    ans2 = await client.receive_json()
    assert ans2["success"], ans2
    assert len(ans2["result"]["options"]) == 12
    assert ans2["result"]["options"][0] == "Opt 0"
