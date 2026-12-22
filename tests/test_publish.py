"""Publishing, refusing, replacing and removing schematics."""

from __future__ import annotations

import base64
import io
import json
import struct
from unittest.mock import patch
import zlib

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util.file import WriteError
from PIL import Image, PngImagePlugin
import pytest

from custom_components.hvac_drawer import pictures as pics
from custom_components.hvac_drawer.const import MAX_LIVE_BYTES, MAX_SIZE, TAP_DOMAINS
from custom_components.hvac_drawer.packer import attribute_bytes
from custom_components.hvac_drawer.validation import (
    PublishError,
    schematic_bytes,
    validate_schematic,
)

from .helpers import (
    FAULT,
    LIGHT,
    MAIN,
    PUMP,
    SLOTS,
    TANK,
    b64,
    png,
    publish_message,
    set_states,
    tap,
    value_slot,
)

OWN = ("fmt", "rev", "n", "alt", "d", "v", "s")


def pictures(config_dir) -> list[str]:
    folder = config_dir / ".storage/hvac_drawer_pictures"
    return sorted(path.name for path in folder.iterdir()) if folder.is_dir() else []


def chunk(kind: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(kind + data)
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)


async def test_publish(
    hass: HomeAssistant, entry, publish, client, hass_client, config_dir
) -> None:
    set_states(hass)
    answer = await publish()
    assert answer["success"], answer
    result = answer["result"]
    rev = result["rev"]
    assert result["entity_id"] == MAIN
    assert result["max_bytes"] == 2400
    attributes = {key: hass.states.get(MAIN).attributes[key] for key in OWN}
    assert attributes == {
        "fmt": 1,
        "rev": rev,
        "n": 5,
        "alt": LIGHT,
        "d": ["1b48cV0a0k2i1lM1e1oP01021cF0304eA0506T01021c1c0"],
        "v": ["48,7 °C||42||0"],
        "s": ["-r-r-"],
    }
    assert attribute_bytes(attributes) <= result["bytes"]
    assert hass.states.get(MAIN).name == "Kazánház"
    assert not set(OWN) & set(hass.states.get(LIGHT).attributes)

    await client.send_json_auto_id({"type": "hvac_drawer/info"})
    assert (await client.receive_json())["result"] == {
        "version": "0.2.0",
        "fmt": 3,
        "max_slots": 120,
        "tap_kinds": ["toggle", "select", "number"],
        "schematics": [
            {
                "slug": "kazanhaz",
                "name": "Kazánház",
                "entity_id": MAIN,
                "width": 400,
                "height": 300,
                "rev": rev,
            }
        ],
    }

    http = await hass_client()
    for entity_id, color in ((MAIN, (10, 20, 30)), (LIGHT, (240, 240, 240))):
        response = await http.get(f"/api/image_proxy/{entity_id}?v={rev}")
        assert response.status == 200
        assert response.content_type == "image/png"
        with Image.open(io.BytesIO(await response.read())) as picture:
            assert picture.size == (400, 300)
            assert picture.getpixel((0, 0)) == color

    folder = config_dir / ".storage/hvac_drawer_pictures"
    assert folder.stat().st_mode & 0o077 == 0
    assert all(path.stat().st_mode & 0o077 == 0 for path in folder.iterdir())
    assert (config_dir / ".storage/hvac_drawer").stat().st_mode & 0o077 == 0


async def test_attributes_are_not_recorded(hass: HomeAssistant, publish) -> None:
    await publish()
    assert set(OWN) <= hass.states.get(MAIN).state_info["unrecorded_attributes"]


async def test_replace_and_republish(
    hass: HomeAssistant, entry, publish, config_dir
) -> None:
    set_states(hass)
    first = (await publish())["result"]["rev"]
    stamp = hass.states.get(MAIN).state

    # The same content keeps the version and the time; a new name is taken over.
    assert (await publish(name="Új név"))["result"]["rev"] == first
    assert hass.states.get(MAIN).state == stamp
    assert hass.states.get(MAIN).name == "Új név"

    second = (await publish(slots=[value_slot()], taps=[]))["result"]["rev"]
    assert second != first
    state = hass.states.get(MAIN)
    assert state.attributes["rev"] == second
    assert state.attributes["n"] == 1
    assert state.state == hass.states.get(LIGHT).state != stamp
    assert pictures(config_dir) == [
        f"kazanhaz-{second}-dark.png",
        f"kazanhaz-{second}-light.png",
    ]
    # The old entities are not followed any more.
    hass.states.async_set(PUMP, "off")
    await hass.async_block_till_done()
    assert entry.runtime_data.schematics["kazanhaz"]._cancel_mark_timer is None


async def test_rev_appears_after_the_pictures(
    hass: HomeAssistant, publish, config_dir
) -> None:
    from homeassistant.core import callback

    seen = []

    @callback
    def check(event) -> None:
        state = event.data["new_state"]
        if state and state.entity_id == MAIN and "rev" in state.attributes:
            rev = state.attributes["rev"]
            names = pictures(config_dir)
            seen.append(
                {f"kazanhaz-{rev}-dark.png", f"kazanhaz-{rev}-light.png"} <= set(names)
                and rev in (config_dir / ".storage/hvac_drawer").read_text()
            )

    hass.bus.async_listen("state_changed", check)
    await publish()
    await publish(png_dark=b64(png(color=(1, 1, 1))))
    assert len(seen) >= 2
    assert all(seen)


async def test_failed_save_keeps_the_old_version(
    hass: HomeAssistant, publish, config_dir
) -> None:
    rev = (await publish())["result"]["rev"]
    with patch(
        "homeassistant.helpers.storage.Store._write_prepared_data",
        side_effect=WriteError("full"),
    ):
        answer = await publish(taps=[])
    assert answer["error"]["translation_key"] == "save_failed"
    assert hass.states.get(MAIN).attributes["rev"] == rev
    assert len(pictures(config_dir)) == 2
    with patch(
        "custom_components.hvac_drawer.pictures.os.replace",
        side_effect=OSError(28, "full"),
    ):
        answer = await publish(taps=[])
    assert not answer["success"]
    assert hass.states.get(MAIN).attributes["rev"] == rev
    assert pictures(config_dir) == [
        f"kazanhaz-{rev}-{v}.png" for v in ("dark", "light")
    ]


async def test_remove(hass: HomeAssistant, entry, publish, client, config_dir) -> None:
    await publish()
    await publish(slug="masik")
    await client.send_json_auto_id({"type": "hvac_drawer/remove", "slug": "kazanhaz"})
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    assert hass.states.get(MAIN) is None
    assert hass.states.get(LIGHT) is None
    registry = er.async_get(hass)
    assert registry.async_get(MAIN) is None
    assert registry.async_get("image.hvac_masik") is not None
    assert len(dr.async_get(hass).devices) == 1
    assert len(pictures(config_dir)) == 2

    for slug, code in (("kazanhaz", "not_found"), ("../x", "invalid_format")):
        await client.send_json_auto_id({"type": "hvac_drawer/remove", "slug": slug})
        assert (await client.receive_json())["error"]["code"] == code
    # It can be published again.
    assert (await publish())["success"]
    assert hass.states.get(MAIN) is not None


async def test_remove_from_the_device_page(
    hass: HomeAssistant, entry, publish, config_dir
) -> None:
    from custom_components.hvac_drawer import async_remove_config_entry_device

    await publish()
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert device.identifiers == {("hvac_drawer", "kazanhaz")}
    assert await async_remove_config_entry_device(hass, entry, device)
    await hass.async_block_till_done()
    assert hass.states.get(MAIN) is None
    assert pictures(config_dir) == []


async def test_not_admin(
    hass: HomeAssistant, entry, hass_ws_client, hass_read_only_access_token
) -> None:
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id(publish_message())
    assert (await client.receive_json())["error"]["code"] == "unauthorized"
    await client.send_json_auto_id({"type": "hvac_drawer/remove", "slug": "kazanhaz"})
    assert (await client.receive_json())["error"]["code"] == "unauthorized"
    await client.send_json_auto_id({"type": "hvac_drawer/info"})
    assert (await client.receive_json())["success"]
    assert not entry.runtime_data.schematics


async def test_at_most_twenty(hass: HomeAssistant, publish) -> None:
    for index in range(20):
        assert (await publish(slug=f"rajz_{index}"))["success"]
    answer = await publish(slug="rajz_20")
    assert answer["error"]["code"] == "too_big"
    assert "slug" in answer["error"]["message"]
    assert (await publish(slug="rajz_3", taps=[]))["success"]


async def test_renamed_entities(hass: HomeAssistant, publish) -> None:
    await publish()
    registry = er.async_get(hass)
    registry.async_update_entity(LIGHT, new_entity_id="image.vilagos")
    await hass.async_block_till_done()
    assert hass.states.get(MAIN).attributes["alt"] == "image.vilagos"
    registry.async_update_entity("image.vilagos", new_entity_id=f"image.{'x' * 43}")
    await hass.async_block_till_done()
    assert hass.states.get(MAIN).attributes["alt"] == ""
    registry.async_update_entity(MAIN, new_entity_id="image.fo")
    await hass.async_block_till_done()
    answer = await publish(taps=[])
    assert answer["result"]["entity_id"] == "image.fo"
    assert hass.states.get("image.fo").attributes["rev"] == answer["result"]["rev"]


async def test_taken_entity_id(hass: HomeAssistant, entry, publish) -> None:
    hass.states.async_set(MAIN, "foglalt")
    entity_id = (await publish())["result"]["entity_id"]
    assert entity_id != MAIN
    assert hass.states.get(entity_id).attributes["n"] == 5


WHEN = {"when": {"state": "on"}, "look": "running"}
INVALID = [
    ({"fmt": 4}, "invalid_format", "fmt"),
    ({"fmt": True}, "invalid_format", "fmt"),
    ({"fmt": None}, "invalid_format", "fmt"),
    ({"slug": ""}, "invalid_format", "slug"),
    ({"slug": "Nagy"}, "invalid_format", "slug"),
    ({"slug": "../etc"}, "invalid_format", "slug"),
    ({"slug": "a\n"}, "invalid_format", "slug"),
    ({"slug": "a" * 25}, "invalid_format", "slug"),
    ({"slug": 5}, "invalid_format", "slug"),
    ({"name": ""}, "invalid_format", "name"),
    ({"name": "   "}, "invalid_format", "name"),
    ({"name": "x" * 61}, "invalid_format", "name"),
    ({"width": 199}, "invalid_format", "width"),
    ({"height": 1281}, "invalid_format", "height"),
    ({"width": "400"}, "invalid_format", "width"),
    ({"width": 400.5}, "invalid_format", "width"),
    ({"decimal": ";"}, "invalid_format", "decimal"),
    ({"decimal": []}, "invalid_format", "decimal"),
    ({"other": 1}, "invalid_format", "other"),
    ({"slots": {}}, "invalid_format", "slots"),
    ({"slots": None}, "invalid_format", "slots"),
    ({"slots": [5]}, "invalid_format", "slots[0]"),
    ({"slots": [{**SLOTS[1], "k": "Q"}]}, "invalid_format", "slots[0].k"),
    ({"slots": [{**SLOTS[1], "k": []}]}, "invalid_format", "slots[0].k"),
    ({"slots": [SLOTS[1], value_slot(x=-1)]}, "invalid_format", "slots[1].x"),
    ({"slots": [value_slot(y=1281)]}, "invalid_format", "slots[0].y"),
    ({"slots": [value_slot(w=None)]}, "invalid_format", "slots[0].w"),
    ({"slots": [value_slot(size=3)]}, "invalid_format", "slots[0].size"),
    ({"slots": [value_slot(size=True)]}, "invalid_format", "slots[0].size"),
    ({"slots": [value_slot(align="x")]}, "invalid_format", "slots[0].align"),
    ({"slots": [value_slot(entity="nincs")]}, "invalid_format", "slots[0].entity"),
    ({"slots": [value_slot(entity="a.b\n")]}, "invalid_format", "slots[0].entity"),
    ({"slots": [value_slot(attribute="a b")]}, "invalid_format", "slots[0].attribute"),
    ({"slots": [value_slot(precision=7)]}, "invalid_format", "slots[0].precision"),
    ({"slots": [value_slot(prefix="x" * 51)]}, "invalid_format", "slots[0].prefix"),
    ({"slots": [value_slot(suffix=5)]}, "invalid_format", "slots[0].suffix"),
    ({"slots": [value_slot(rules=[WHEN] * 51)]}, "invalid_format", "slots[0].rules"),
    (
        {"slots": [value_slot(rules=[{"when": {}, "look": "nincs"}])]},
        "invalid_format",
        "slots[0].rules[0].look",
    ),
    (
        {"slots": [value_slot(rules=[{"when": {"above": "5"}, "look": "off"}])]},
        "invalid_format",
        "slots[0].rules[0].when.above",
    ),
    (
        {"slots": [value_slot(rules=[{"when": {"state": [[]]}, "look": "off"}])]},
        "invalid_format",
        "slots[0].rules[0].when.state[0]",
    ),
    (
        {"slots": [{**SLOTS[1], "alarm": {"entity": FAULT, "alarm_when": [{}]}}]},
        "invalid_format",
        "slots[0].alarm.alarm_when[0]",
    ),
    (
        {"slots": [{**SLOTS[1], "manual": {"entity": 5}}]},
        "invalid_format",
        "slots[0].manual.entity",
    ),
    (
        {"slots": [{**SLOTS[2], "position": {"min": 0}}]},
        "invalid_format",
        "slots[0].position.max",
    ),
    ({"slots": [{**SLOTS[3], "dir": "x"}]}, "invalid_format", "slots[0].dir"),
    (
        {"slots": [{**SLOTS[4], "entities": [FAULT] * 101}]},
        "invalid_format",
        "slots[0].entities",
    ),
    ({"slots": [SLOTS[1]] * 121}, "too_big", "slots"),
    ({"slots": [value_slot()] * 120}, "too_big", "slots"),
    ({"taps": [tap()] * 41}, "too_big", "taps"),
    ({"taps": [tap(w=47)]}, "invalid_format", "taps[0].w"),
    ({"taps": [tap(confirm=1)]}, "invalid_format", "taps[0].confirm"),
    ({"taps": [tap(entity=None)]}, "invalid_format", "taps[0].entity"),
    *(
        ({"taps": [tap(), tap(entity=entity)]}, "invalid_format", "taps[1].entity")
        for entity in (
            "lock.bejarat",
            "alarm_control_panel.haz",
            "script.leallitas",
            "automation.ejszaka",
            "group.szivattyuk",
            "sensor.hofok",
        )
    ),
]


@pytest.mark.parametrize(("change", "code", "field"), INVALID)
async def test_invalid_description(
    hass: HomeAssistant, entry, client, change, code, field
) -> None:
    message = {**publish_message(), **change}
    message = {key: value for key, value in message.items() if value is not None}
    with patch("custom_components.hvac_drawer.pictures.prepare_pictures") as expensive:
        await client.send_json_auto_id(message)
        answer = await client.receive_json()
    assert answer["error"]["code"] == code
    assert field in answer["error"]["message"]
    expensive.assert_not_called()
    assert not entry.runtime_data.schematics


def animated() -> bytes:
    output = io.BytesIO()
    frames = [Image.new("RGB", (400, 300), (i, 0, 0)) for i in (0, 200)]
    frames[0].save(output, "PNG", save_all=True, append_images=frames[1:])
    return output.getvalue()


def jpeg() -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (400, 300)).save(output, "JPEG")
    return output.getvalue()


def text_bomb() -> bytes:
    good = png()
    bomb = chunk(b"zTXt", b"x\0\0" + zlib.compress(bytes(50_000_000)))
    return good[:33] + bomb + good[33:]


def lying_header() -> bytes:
    """Return a header with the right size and pixels for a tiny picture."""
    return png(1, 1).replace(
        chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)),
        chunk(b"IHDR", struct.pack(">IIBBBBB", 400, 300, 8, 2, 0, 0, 0)),
    )


SVG = b"<svg xmlns='http://www.w3.org/2000/svg' width='400' height='300'/>"
BAD_PICTURES = [
    (5, "bad_picture"),
    ("", "bad_picture"),
    ("%%%%", "bad_picture"),
    ("data:image/png;base64," + b64(png()), "bad_picture"),
    (b64(SVG), "bad_picture"),
    (b64(jpeg()), "bad_picture"),
    (b64(png(401, 300)), "bad_picture"),
    (b64(png(20000, 10000, 0, "1")), "bad_picture"),
    (b64(png()[:-12]), "bad_picture"),
    (b64(png()[:60]), "bad_picture"),
    (b64(png() + b"tail"), "bad_picture"),
    (b64(lying_header()), "bad_picture"),
    (b64(animated()), "bad_picture"),
    (b64(text_bomb()), "bad_picture"),
    (b64(png(color=5, mode="I;16")), "bad_picture"),
    (b64(png() + bytes(1024 * 1024)), "too_big"),
    ("A" * 2_000_000, "too_big"),
]


@pytest.mark.parametrize("field", ["png_dark", "png_light"])
@pytest.mark.parametrize(
    ("picture", "code"), BAD_PICTURES, ids=range(len(BAD_PICTURES))
)
async def test_bad_picture(
    hass: HomeAssistant, entry, publish, config_dir, field, picture, code
) -> None:
    answer = await publish(**{field: picture})
    assert answer["error"]["code"] == code
    assert field in answer["error"]["message"]
    assert len(answer["error"]["message"]) < 100
    assert not entry.runtime_data.schematics
    assert pictures(config_dir) == []


async def test_metadata_is_stripped(hass: HomeAssistant, publish, config_dir) -> None:
    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", "titok")
    output = io.BytesIO()
    Image.new("RGBA", (400, 300), (1, 2, 3, 255)).save(output, "PNG", pnginfo=info)
    assert b"titok" in output.getvalue()
    assert (await publish(png_dark=b64(output.getvalue())))["success"]
    folder = config_dir / ".storage/hvac_drawer_pictures"
    dark = next(folder.glob("*-dark.png")).read_bytes()
    assert b"titok" not in dark
    assert b"tEXt" not in dark


@pytest.mark.parametrize(
    "size", [(MAX_SIZE + 1, MAX_SIZE), (MAX_SIZE, MAX_SIZE + 1), (20000, 10000)]
)
def test_pixel_limit_does_not_trust_the_caller(size) -> None:
    """The limit holds even if the expected size were not checked before."""
    with (
        patch.object(Image, "open", side_effect=AssertionError("decoded")),
        pytest.raises(PublishError) as error,
    ):
        pics.prepare_pictures(b64(png(*size, 0, "1")), b64(png()), size)
    assert error.value.code == "bad_picture"
    assert "too many pixels" in error.value.message


async def test_reencoding_is_predictable(
    hass: HomeAssistant, publish, config_dir
) -> None:
    """A fixed compression level without optimize, for every picture."""
    pixels = Image.effect_noise((400, 300), 64).convert("RGB")
    output = io.BytesIO()
    pixels.save(output, "PNG", optimize=True)
    with patch.object(
        Image.Image, "save", autospec=True, wraps=Image.Image.save
    ) as save:
        assert (await publish(png_dark=b64(output.getvalue())))["success"]
    # The first calls make the request's own light picture.
    assert [call.kwargs for call in save.call_args_list[-2:]] == [
        {"optimize": False, "compress_level": 6}
    ] * 2
    expected = io.BytesIO()
    pixels.save(expected, "PNG", compress_level=6)
    folder = config_dir / ".storage/hvac_drawer_pictures"
    assert next(folder.glob("*-dark.png")).read_bytes() == expected.getvalue()


async def test_unknown_fields_are_dropped(hass: HomeAssistant, entry, publish) -> None:
    slot = {**SLOTS[1], "id": "s1", "__proto__": {}, "alarm": None, "rules": None}
    assert (await publish(slots=[slot]))["success"]
    stored = entry.runtime_data.schematics["kazanhaz"].config["slots"][0]
    assert stored == {"k": "M", "x": 50, "y": 60, "entity": PUMP}


def test_byte_budget_is_an_upper_bound() -> None:
    """Fill the budget and compare with the largest real texts."""
    from custom_components.hvac_drawer.packer import (
        build_attributes,
        clean_text,
        split_chunks,
    )
    from custom_components.hvac_drawer.validation import (
        PublishError,
        schematic_description,
    )

    count = 120
    while True:
        try:
            config = validate_schematic(publish_message(slots=[value_slot()] * count))
            break
        except PublishError as err:
            assert err.code == "too_big"  # noqa: PT017
            count -= 1
    assert 80 < count < 120
    special = ('"' * 50, "\\" * 50, '["a","b","c"]', '€€€"""', "12345,67 °C")
    for text in ("x" * 50, "ű" * 50, "€" * 50, "🔥" * 50, "a🔥" * 50, *special):
        attributes = build_attributes(
            "0" * 8,
            "x" * 48,
            schematic_description(config),
            [clean_text(text)] * count,
            ["-"] * count,
        )
        assert schematic_bytes(config) <= 2400
        assert attribute_bytes(attributes) <= schematic_bytes(config) + 20
        assert attribute_bytes(attributes) <= MAX_LIVE_BYTES
        for key in "dvs":
            assert all(len(part.encode()) <= 48 for part in attributes[key])
        assert "".join(attributes["v"]).count("|") == count - 1
    assert split_chunks("x" * 47 + "°C") == ["x" * 47, "°C"]


def test_base64_limit_is_exact() -> None:
    from custom_components.hvac_drawer.pictures import _reencode
    from custom_components.hvac_drawer.validation import PublishError

    good = png()
    padding = 1024 * 1024 - len(good) - 12
    full = good[:33] + chunk(b"prVt", bytes(padding)) + good[33:]
    assert len(full) == 1024 * 1024
    _reencode(base64.b64encode(full).decode(), "png_dark", (400, 300))
    over = good[:33] + chunk(b"prVt", bytes(padding + 1)) + good[33:]
    with pytest.raises(PublishError) as err:
        _reencode(base64.b64encode(over).decode(), "png_dark", (400, 300))
    assert err.value.code == "too_big"


def test_stored_description_is_json() -> None:
    config = validate_schematic(publish_message())
    assert validate_schematic({**json.loads(json.dumps(config)), "fmt": 1}) == config
    assert config["slots"][0]["entity"] == TANK


def test_every_allowed_tap_domain() -> None:
    taps = [tap(entity=f"{domain}.valami") for domain in TAP_DOMAINS]
    assert len(validate_schematic(publish_message(taps=taps))["taps"]) == 9


def test_quotes_are_shortened_only_when_needed() -> None:
    from custom_components.hvac_drawer.packer import build_attributes

    few = build_attributes("0" * 8, "", "", ['["a","b"]'] * 3, ["-"] * 3)
    assert few["v"] == ['["a","b"]|["a","b"]|["a","b"]']
    many = build_attributes("0" * 8, "", "", ['["a","b"]', "48,6 °C"] * 90, "-" * 180)
    texts = "".join(many["v"]).split("|")
    assert texts == ['["a","…', "48,6 °C"] * 90
