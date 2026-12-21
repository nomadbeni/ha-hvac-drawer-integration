"""Live updates, restart and the tap action."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    async_fire_time_changed,
    async_mock_service,
)
import voluptuous as vol

from .helpers import (
    FAULT,
    MAIN,
    PUMP,
    TANK,
    b64,
    png,
    set_states,
    tap,
    value_slot,
)


@pytest.fixture
def writes(hass: HomeAssistant) -> list[tuple[list[str], list[str]]]:
    """Collect (v, s) at every write of the main entity."""
    seen: list[tuple[list[str], list[str]]] = []

    @callback
    def collect(event: Any) -> None:
        state = event.data["new_state"]
        if event.data["entity_id"] == MAIN and state and "v" in state.attributes:
            seen.append((state.attributes["v"], state.attributes["s"]))

    hass.bus.async_listen("state_changed", collect)
    return seen


async def advance(hass: HomeAssistant, freezer, seconds: float) -> None:
    # Let the state changes arrive first, then move the clock.
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def test_marks_are_quick_and_numbers_slow(
    hass: HomeAssistant, publish, writes, freezer
) -> None:
    set_states(hass)
    await publish(slots=[value_slot(), {"k": "M", "x": 1, "y": 1, "entity": PUMP}])
    writes.clear()

    # Many changes within the window give one write.
    for pump in ("off", "on", "off"):
        hass.states.async_set(PUMP, pump)
        await hass.async_block_till_done()
    assert writes == []
    await advance(hass, freezer, 0.5)
    assert writes == [(["48,7 °C|"], ["-x"])]

    # Numbers wait, only the last one is written.
    for value in ("50", "51", "52"):
        hass.states.async_set(TANK, value, {"unit_of_measurement": "°C"})
        await advance(hass, freezer, 0.5)
    assert len(writes) == 1
    await advance(hass, freezer, 5)
    assert writes[1:] == [(["52,0 °C|"], ["-x"])]

    # A mark takes the pending number with it and the timer does not repeat it.
    hass.states.async_set(TANK, "53", {"unit_of_measurement": "°C"})
    await advance(hass, freezer, 0.5)
    hass.states.async_set(PUMP, "on")
    await advance(hass, freezer, 0.5)
    assert writes[2:] == [(["53,0 °C|"], ["-r"])]
    await advance(hass, freezer, 10)
    assert len(writes) == 3


async def test_steady_changes_do_not_postpone_the_write(
    hass: HomeAssistant, entry, publish, freezer
) -> None:
    set_states(hass)
    await publish(slots=[value_slot()])
    schematic = entry.runtime_data.schematics["kazanhaz"]
    hass.states.async_set(TANK, "1")
    await hass.async_block_till_done()
    timer = schematic._cancel_mark_timer
    hass.states.async_set(TANK, "2")
    await hass.async_block_till_done()
    assert timer is not None
    assert schematic._cancel_mark_timer is timer


async def test_nothing_changed_nothing_written(
    hass: HomeAssistant, publish, writes, freezer
) -> None:
    set_states(hass)
    await publish(slots=[value_slot()])
    writes.clear()
    hass.states.async_set(TANK, "48.66", {"unit_of_measurement": "°C", "x": 1})
    await advance(hass, freezer, 0.5)
    hass.states.async_set(PUMP, "off")
    await advance(hass, freezer, 10)
    assert writes == []


async def test_number_after_a_pause_is_quick(
    hass: HomeAssistant, entry, publish, writes, freezer
) -> None:
    set_states(hass)
    await publish(slots=[value_slot()])
    writes.clear()
    entry.runtime_data.schematics["kazanhaz"]._shown_at -= 5
    hass.states.async_set(TANK, "60", {"unit_of_measurement": "°C"})
    await advance(hass, freezer, 0.5)
    assert writes == [(["60,0 °C"], ["-"])]


async def test_entities_appear_and_disappear(
    hass: HomeAssistant, publish, writes, freezer
) -> None:
    await publish()
    attributes = hass.states.get(MAIN).attributes
    assert (attributes["v"], attributes["s"]) == (["?||||0"], ["uuuu-"])
    set_states(hass)
    await advance(hass, freezer, 0.5)
    assert writes[-1] == (["48,7 °C||42||0"], ["-r-r-"])
    hass.states.async_set(FAULT, "on", {"device_class": "problem"})
    hass.states.async_remove(PUMP)
    await advance(hass, freezer, 0.5)
    assert writes[-1] == (["48,7 °C||42||1"], ["-u-uf"])


async def test_special_attributes(hass: HomeAssistant, publish) -> None:
    """Attributes are read as the frontend gets them."""
    hass.states.async_set(
        TANK, "1", {"nan": float("nan"), "time": dt_util.utc_from_timestamp(0)}
    )
    slots = [value_slot(attribute="nan"), value_slot(attribute="time")]
    await publish(slots=slots)
    assert hass.states.get(MAIN).attributes["v"] == ["?|1970-01-0…"]


async def test_restart(
    hass: HomeAssistant, entry, publish, client, config_dir, freezer, caplog
) -> None:
    set_states(hass)
    rev = (await publish())["result"]["rev"]
    await publish(slug="masik")
    before = hass.states.get(MAIN)
    folder = config_dir / ".storage/hvac_drawer_pictures"
    (folder / "kazanhaz-00000000-dark.png").write_bytes(b"old")
    (folder / "sajat.txt").write_text("not ours")
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    for entity_id in (TANK, PUMP, FAULT):
        hass.states.async_remove(entity_id)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    after = hass.states.get(MAIN)
    assert after.state == before.state
    assert after.attributes["rev"] == rev
    assert after.attributes["d"] == before.attributes["d"]
    assert after.attributes["s"] == ["uu-u-"]
    assert not (folder / "kazanhaz-00000000-dark.png").exists()
    assert (folder / "sajat.txt").exists()
    # Entities of a slow integration appear later.
    set_states(hass)
    await advance(hass, freezer, 0.5)
    assert hass.states.get(MAIN).attributes["s"] == ["-r-r-"]
    # Publishing still works after the restart.
    assert (await publish(slug="harmadik"))["success"]
    assert hass.states.get("image.hvac_harmadik") is not None
    assert "Missing pictures" not in caplog.text


async def test_damaged_storage(
    hass: HomeAssistant, entry, publish, config_dir, caplog
) -> None:
    await publish()
    await publish(slug="masik")
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    path = config_dir / ".storage/hvac_drawer"
    path.write_text(path.read_text().replace('"slug": "kazanhaz"', '"slug": "../x"'))
    folder = config_dir / ".storage/hvac_drawer_pictures"
    next(folder.glob("masik-*-dark.png")).unlink()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert list(entry.runtime_data.schematics) == ["masik"]
    assert "damaged" in caplog.text
    assert "Missing pictures" in caplog.text


async def call_tap(hass: HomeAssistant, context: Context | None = None, **data) -> None:
    await hass.services.async_call(
        "hvac_drawer",
        "tap",
        {"entity_id": MAIN, "index": 0, **data},
        blocking=True,
        context=context,
    )


async def test_tap(hass: HomeAssistant, publish) -> None:
    set_states(hass)
    calls = async_mock_service(hass, "switch", "toggle")
    old = (await publish())["result"]["rev"]
    taps = [tap(), tap(entity="switch.kor2", confirm=True)]
    rev = (await publish(taps=taps))["result"]["rev"]

    await call_tap(hass, rev=rev)
    assert [call.data["entity_id"] for call in calls] == [[PUMP]]
    # A display sends text and has no user.
    await call_tap(hass, rev=rev, index="1")
    assert calls[-1].data["entity_id"] == ["switch.kor2"]
    await call_tap(hass, rev=rev, index="00")
    assert calls[-1].data["entity_id"] == [PUMP]
    calls.clear()

    for wrong in (
        {"rev": old},
        {"rev": rev, "index": 2},
        {"rev": rev, "entity_id": PUMP},
        {"rev": rev, "entity_id": "image.hvac_kazanhaz_light"},
    ):
        with pytest.raises(ServiceValidationError):
            await call_tap(hass, **wrong)
    for wrong in (
        {"rev": "x"},
        {"rev": rev, "index": -1},
        {"rev": rev, "index": 40},
        {"rev": rev, "entity": PUMP},
        {},
        # Nothing is rounded or guessed into a valid index.
        *(
            {"rev": rev, "index": index}
            for index in (
                True,
                False,
                1.0,
                1.9,
                0.0,
                "1.0",
                "1.9",
                " 1",
                "1 ",
                "1\n",
                "+1",
                "-0",
                "",
                "0x1",
                "1e0",
                "\uff11",
                "\u0661",
                "1_0",
                "0001",
                None,
                [1],
            )
        ),
    ):
        with pytest.raises(vol.Invalid):
            await call_tap(hass, **wrong)
    assert calls == []


async def test_tap_rights_of_users(
    hass: HomeAssistant, publish, hass_read_only_user, hass_admin_user
) -> None:
    set_states(hass)
    calls = async_mock_service(hass, "switch", "toggle")
    rev = (await publish())["result"]["rev"]
    with pytest.raises(Unauthorized):
        await call_tap(hass, Context(user_id=hass_read_only_user.id), rev=rev)
    assert calls == []
    context = Context(user_id=hass_admin_user.id)
    await call_tap(hass, context, rev=rev)
    assert calls[0].context is context


async def test_tap_when_unloaded(hass: HomeAssistant, entry, publish) -> None:
    rev = (await publish())["result"]["rev"]
    assert await hass.config_entries.async_unload(entry.entry_id)
    with pytest.raises(ServiceValidationError):
        await call_tap(hass, rev=rev)


async def test_parallel_publishes(hass: HomeAssistant, client, entry) -> None:
    from .helpers import publish_message

    for color in range(5):
        picture = b64(png(color=(color, 0, 0)))
        await client.send_json_auto_id(publish_message(png_dark=picture))
    revs = [(await client.receive_json())["result"]["rev"] for _ in range(5)]
    await hass.async_block_till_done()
    assert len(set(revs)) == 5
    assert hass.states.get(MAIN).attributes["rev"] == revs[-1]
