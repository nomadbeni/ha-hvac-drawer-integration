"""Symbols that take the colour of their state (docs/DISPLAY.md, fmt 2)."""

from __future__ import annotations

from datetime import timedelta
import io
from itertools import pairwise
import json
from typing import Any
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from PIL import Image
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.hvac_drawer import pictures as pics
from custom_components.hvac_drawer.evaluator import MARKS
from custom_components.hvac_drawer.packer import attribute_bytes

from .helpers import FAULT, LIGHT, MAIN, PUMP, b64, png, publish_message, set_states

MANUAL = "input_boolean.kazan_kezi"
RUNNING, STOPPED = (0, 200, 0), (100, 100, 100)
SLOTS = [
    {"k": "F", "x": 3, "y": 4, "dir": "e", "entity": PUMP},
    {"k": "M", "x": 50, "y": 60, "entity": PUMP, "manual": {"entity": MANUAL}},
    {"k": "M", "x": 90, "y": 60, "entity": FAULT},
]


def colors(**changes: str) -> dict[str, str]:
    result = {mark: "#010203" for look, mark in MARKS.items() if look}
    return {**result, "r": "#00c800", "x": "#646464", "f": "#ff0000", **changes}


def mask(size: tuple[int, int] = (400, 300)) -> bytes:
    """Point 0: the pump, point 1: the fault, half; the rest: no symbol."""
    picture = Image.new("RGB", size)
    picture.putpixel((0, 0), (255, 2, 0))
    picture.putpixel((1, 0), (128, 3, 0))
    output = io.BytesIO()
    picture.save(output, "PNG")
    return output.getvalue()


def tinted(**changes: Any) -> dict[str, Any]:
    return {
        "fmt": 2,
        "slots": SLOTS,
        "taps": [],
        "colors": {"dark": colors(), "light": colors(r="#0000c8")},
        "tint_dark": b64(png(color=(0, 0, 0))),
        "tint_light": b64(png(color=(10, 10, 10))),
        "tint_mask": b64(mask()),
        **changes,
    }


async def advance(hass: HomeAssistant, freezer, seconds: float) -> None:
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def points(http: Any, entity_id: str) -> list[tuple[int, int, int]]:
    response = await http.get(f"/api/image_proxy/{entity_id}")
    assert response.status == 200
    with Image.open(io.BytesIO(await response.read())) as picture:
        return [picture.convert("RGB").getpixel((x, 0)) for x in range(3)]


async def test_picture_follows_the_state(
    hass: HomeAssistant, publish, hass_client, freezer
) -> None:
    set_states(hass)
    answer = await publish(**tinted())
    assert answer["success"], answer
    http = await hass_client()
    first = hass.states.get(MAIN)
    assert first.attributes["fmt"] == 2
    assert len(first.attributes["p"]) == 8
    assert first.attributes["d"][0].startswith("1")
    assert "p" in first.state_info["unrecorded_attributes"]
    assert (
        attribute_bytes(
            {
                k: first.attributes[k]
                for k in ("fmt", "rev", "p", "n", "alt", "d", "v", "s")
            }
        )
        <= answer["result"]["bytes"]
    )
    # The fault sensor is off: no state, so the symbol keeps its own colours.
    own = (10, 20, 30)
    assert await points(http, MAIN) == [RUNNING, own, own]
    assert await points(http, LIGHT) == [(10, 10, 210), (240,) * 3, (240,) * 3]

    await advance(hass, freezer, 10)
    hass.states.async_set(PUMP, "off")
    hass.states.async_set(FAULT, "on", {"device_class": "problem"})
    await advance(hass, freezer, 0.5)
    second = hass.states.get(MAIN)
    assert second.attributes["rev"] == first.attributes["rev"]
    assert second.attributes["p"] > first.attributes["p"]
    assert second.state != first.state
    assert second.attributes["s"] == ["xxf"]
    assert await points(http, MAIN) == [STOPPED, (128, 0, 0), own]


async def test_manual_is_only_a_sign(hass: HomeAssistant, publish, freezer) -> None:
    set_states(hass)
    await publish(**tinted())
    await advance(hass, freezer, 10)
    picture = hass.states.get(MAIN).attributes["p"]
    hass.states.async_set(MANUAL, "on")
    await advance(hass, freezer, 0.5)
    state = hass.states.get(MAIN)
    assert state.attributes["s"] == ["rm-"]
    assert state.attributes["p"] == picture


async def test_pictures_are_not_hurried(
    hass: HomeAssistant, publish, hass_client, freezer
) -> None:
    """The mark is quick, the next picture waits, and the last state wins."""
    set_states(hass)
    await publish(**tinted())
    await advance(hass, freezer, 10)
    seen = [hass.states.get(MAIN).attributes["p"]]
    for state in ("off", "on", "off"):
        hass.states.async_set(PUMP, state)
        await advance(hass, freezer, 0.5)
        attributes = hass.states.get(MAIN).attributes
        assert attributes["s"][0][1] == ("r" if state == "on" else "x")
        seen.append(attributes["p"])
    assert seen[0] < seen[1] == seen[2] == seen[3]
    hass.states.async_set(PUMP, "on")
    await advance(hass, freezer, 0.5)
    assert hass.states.get(MAIN).attributes["p"] == seen[1]
    await advance(hass, freezer, 3)
    assert hass.states.get(MAIN).attributes["p"] > seen[1]
    assert (await points(await hass_client(), MAIN))[0] == RUNNING


async def test_restart_gives_a_new_version(
    hass: HomeAssistant, entry, publish, hass_client, freezer, config_dir
) -> None:
    set_states(hass)
    await publish(**tinted())
    before = hass.states.get(MAIN).attributes
    freezer.tick(timedelta(seconds=5))
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    after = hass.states.get(MAIN).attributes
    assert after["rev"] == before["rev"]
    assert after["p"] > before["p"]
    assert (await points(await hass_client(), MAIN))[0] == RUNNING
    folder = config_dir / ".storage/hvac_drawer_pictures"
    assert len(list(folder.iterdir())) == 5
    # Sending it again without colours leaves nothing of them behind.
    await publish()
    assert len(list(folder.iterdir())) == 2
    assert hass.states.get(MAIN).attributes["fmt"] == 1
    assert "p" not in hass.states.get(MAIN).attributes


async def test_missing_tint_is_not_found(
    hass: HomeAssistant, entry, publish, hass_client
) -> None:
    set_states(hass)
    await publish(**tinted())
    next(entry.runtime_data.directory.glob("*-tint_mask.png")).unlink()
    http = await hass_client()
    assert (await http.get(f"/api/image_proxy/{MAIN}")).status == 404


@pytest.mark.parametrize(
    ("changes", "code", "word"),
    [
        ({"tint_mask": None}, "bad_picture", "tint_mask"),
        ({"tint_dark": b64(png(width=399))}, "bad_picture", "tint_dark"),
        ({"tint_light": "A" * 400000}, "too_big", "tint_light"),
        ({"colors": {"dark": colors()}}, "invalid_format", "colors.light"),
        (
            {"colors": {"dark": colors(r="red"), "light": colors()}},
            "invalid_format",
            "colors.dark.r",
        ),
        ({"colors": []}, "invalid_format", "colors"),
        ({"fmt": 4}, "invalid_format", "fmt"),
    ],
)
async def test_refused(
    hass: HomeAssistant, entry, publish, changes, code, word
) -> None:
    answer = await publish(**tinted(**changes))
    assert answer["error"]["code"] == code
    assert word in answer["error"]["message"]
    assert not entry.runtime_data.schematics


async def test_mask_with_unknown_slots_is_harmless(
    hass: HomeAssistant, publish, hass_client
) -> None:
    """A label without an M slot leaves the picture as it is."""
    set_states(hass)
    wrong = b64(png(color=(255, 255, 0)))
    assert (await publish(**tinted(tint_mask=wrong)))["success"]
    assert await points(await hass_client(), MAIN) == [(10, 20, 30)] * 3


def test_old_message_is_still_valid() -> None:
    assert publish_message()["fmt"] == 1


async def test_version_grows_when_the_clock_is_set_back(
    hass: HomeAssistant, entry, publish
) -> None:
    set_states(hass)
    await publish(**tinted())
    schematic = entry.runtime_data.schematics["kazanhaz"]
    seen = [schematic.picture]
    clock = "custom_components.hvac_drawer.manager.time.time"
    for now in (1_800_000_000.0, 1_799_999_000.0, 1_799_999_000.0):
        with patch(clock, return_value=now):
            schematic._next_picture()
        seen.append(schematic.picture)
    assert len(set(seen)) == len(seen)
    assert all(len(version) == 8 for version in seen)
    assert [int(b, 16) - int(a, 16) for a, b in pairwise(seen[1:])] == [1, 1]


async def test_slow_answer_does_not_replace_a_newer_picture(
    hass: HomeAssistant, entry, publish, hass_client
) -> None:
    set_states(hass)
    await publish(**tinted())
    http = await hass_client()
    schematic = entry.runtime_data.schematics["kazanhaz"]
    entity = schematic.entities["dark"]
    real = pics.read_tinted

    def slow(*args: Any) -> bytes | None:
        hass.loop.call_soon_threadsafe(schematic._next_picture)
        return real(*args)

    with patch("custom_components.hvac_drawer.image.read_tinted", slow):
        assert (await points(http, MAIN))[0] == RUNNING
    assert entity._tinted is None
    await points(http, MAIN)
    assert entity._tinted[:2] == (schematic.rev, schematic.picture)


async def test_control_characters_in_the_name(hass: HomeAssistant, publish) -> None:
    assert (await publish(name="Kazán\x07ház\x85"))["success"]
    assert hass.states.get(MAIN).name.startswith("Kazán ház")
    assert (await publish(name="\x01\x02"))["error"]["code"] == "invalid_format"


async def test_control_characters_do_not_grow_the_name(
    hass: HomeAssistant, entry, publish, config_dir
) -> None:
    """Every control character is one byte in JSON, also in a stored old name."""
    controls = "".join(map(chr, [*range(32), 0x7F, *range(0x80, 0xA0)]))
    name = ("K" + controls)[:60]
    assert (await publish(name=name))["success"]
    shown = hass.states.get(MAIN).attributes["friendly_name"]
    assert shown.isprintable()
    assert len(json.dumps(shown, ensure_ascii=False).encode()) <= len(name) + 2

    path = config_dir / ".storage/hvac_drawer"
    data = json.loads(path.read_text("utf-8"))
    data["data"]["schematics"][0]["config"]["name"] = name
    assert await hass.config_entries.async_unload(entry.entry_id)
    path.write_text(json.dumps(data), "utf-8")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert list(entry.runtime_data.schematics) == ["kazanhaz"]
    assert entry.runtime_data.schematics["kazanhaz"].config["name"].isprintable()
    assert hass.states.get(MAIN).attributes["friendly_name"].isprintable()
