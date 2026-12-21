"""Shutdown, reload, removal and damaged files while schematics are handled."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from fnmatch import fnmatch
import json
from pathlib import Path
import threading
from typing import Any
from unittest.mock import patch

from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.setup import async_setup_component
import pytest

from custom_components.hvac_drawer import pictures as pics
from custom_components.hvac_drawer.validation import validate_schematic

from .helpers import LIGHT, MAIN, b64, png, publish_message, set_states

PICTURES = "custom_components.hvac_drawer.pictures."
BEFORE_SAVE = [PICTURES + "prepare_pictures", PICTURES + "write_pictures"]
INDEX_WRITE = "homeassistant.helpers.storage.Store._write_prepared_data"


def files(config_dir: Path) -> list[str]:
    folder = config_dir / ".storage/hvac_drawer_pictures"
    return sorted(path.name for path in folder.iterdir()) if folder.is_dir() else []


def index(config_dir: Path) -> dict[str, str]:
    """Return slug -> rev as stored on the disk."""
    data = json.loads((config_dir / ".storage/hvac_drawer").read_text("utf-8"))
    return {item["config"]["slug"]: item["rev"] for item in data["data"]["schematics"]}


def names(stored: dict[str, str]) -> list[str]:
    return sorted(
        f"{s}-{r}-{v}.png" for s, r in stored.items() for v in ("dark", "light")
    )


def publishing(manager: Any, **changes: Any) -> Any:
    message = publish_message(**changes)
    return manager.async_publish(
        validate_schematic(message), message["png_dark"], message["png_light"]
    )


@asynccontextmanager
async def held(
    hass: HomeAssistant, target: str, action: Any
) -> AsyncGenerator[tuple[asyncio.Task, Callable[[], None]]]:
    """Start an action and stop it inside the given blocking function."""
    started, gate = threading.Event(), threading.Event()
    name = target.rpartition(".")[2]
    owner: Any = Store if name == "_write_prepared_data" else pics
    real = getattr(owner, name)

    def slow(*args: Any) -> Any:
        started.set()
        assert gate.wait(10)
        return real(*args)

    with patch.object(owner, name, slow):
        task = hass.async_create_task(action)
        try:
            while not started.is_set():
                assert not task.done()
                await asyncio.sleep(0.005)
            yield task, gate.set
        finally:
            gate.set()


async def finish_stop(hass: HomeAssistant) -> None:
    hass.bus.async_fire_internal(EVENT_HOMEASSISTANT_FINAL_WRITE)
    await hass.async_block_till_done()
    hass.set_state(CoreState.running)


@pytest.mark.parametrize("target", BEFORE_SAVE)
async def test_shutdown_before_the_save(
    hass: HomeAssistant, entry, publish, config_dir, target
) -> None:
    await publish()
    old = index(config_dir)
    async with held(hass, target, publishing(entry.runtime_data, taps=[])) as (
        task,
        release,
    ):
        hass.set_state(CoreState.stopping)
        release()
        with pytest.raises(HomeAssistantError):
            await task
    await finish_stop(hass)
    assert index(config_dir) == old
    assert files(config_dir) == names(old)


async def test_shutdown_during_the_save(
    hass: HomeAssistant, entry, publish, config_dir
) -> None:
    await publish()
    old = index(config_dir)
    async with held(hass, INDEX_WRITE, publishing(entry.runtime_data, taps=[])) as (
        task,
        release,
    ):
        hass.set_state(CoreState.stopping)
        release()
        result = await task
    await finish_stop(hass)
    assert index(config_dir) == {"kazanhaz": result["rev"]} != old
    assert files(config_dir) == names(index(config_dir))


async def test_shutdown_during_remove(
    hass: HomeAssistant, entry, publish, config_dir
) -> None:
    await publish()
    old = index(config_dir)
    hass.set_state(CoreState.stopping)
    with pytest.raises(HomeAssistantError):
        await entry.runtime_data.async_remove("kazanhaz")
    await finish_stop(hass)
    assert index(config_dir) == old
    assert files(config_dir) == names(old)


@pytest.mark.parametrize("target", BEFORE_SAVE)
@pytest.mark.parametrize("slug", ["kazanhaz", "uj"])
async def test_reload_before_the_save(
    hass: HomeAssistant, entry, publish, config_dir, target, slug
) -> None:
    await publish()
    stored = index(config_dir)
    old = entry.runtime_data
    async with held(hass, target, publishing(old, slug=slug, taps=[])) as (
        task,
        release,
    ):
        waiting = hass.async_create_task(publishing(old, slug="var"))
        reload = hass.async_create_task(
            hass.config_entries.async_reload(entry.entry_id)
        )
        await asyncio.sleep(0.05)
        # The unload waits for the publish.
        assert not reload.done()
        release()
        for action in (task, waiting):
            with pytest.raises(HomeAssistantError):
                await action
        assert await reload
    await hass.async_block_till_done()
    new = entry.runtime_data
    assert new is not old
    assert list(new.schematics) == ["kazanhaz"]
    assert all(item._cancel_listener is None for item in old.schematics.values())
    assert index(config_dir) == stored
    assert files(config_dir) == names(stored)
    assert hass.states.get(MAIN).attributes["rev"] == stored["kazanhaz"]
    assert len(er.async_get(hass).entities) == 2


async def test_reload_during_the_save(
    hass: HomeAssistant, entry, publish, config_dir
) -> None:
    """The publish is complete, so it succeeds and survives the reload."""
    await publish()
    old = entry.runtime_data
    async with held(hass, INDEX_WRITE, publishing(old, slug="uj")) as (task, release):
        reload = hass.async_create_task(
            hass.config_entries.async_reload(entry.entry_id)
        )
        await asyncio.sleep(0.05)
        assert not reload.done()
        release()
        result = await task
        assert await reload
    await hass.async_block_till_done()
    assert sorted(entry.runtime_data.schematics) == ["kazanhaz", "uj"]
    assert all(item._cancel_listener is None for item in old.schematics.values())
    assert hass.states.get("image.hvac_uj").attributes["rev"] == result["rev"]
    await publish(slug="harmadik")
    assert sorted(index(config_dir)) == ["harmadik", "kazanhaz", "uj"]
    assert files(config_dir) == names(index(config_dir))


@pytest.mark.parametrize("target", [*BEFORE_SAVE, INDEX_WRITE])
async def test_integration_removed_during_publish(
    hass: HomeAssistant, entry, config_dir, target
) -> None:
    manager = entry.runtime_data
    async with held(hass, target, publishing(manager)) as (task, release):
        removal = hass.async_create_task(
            hass.config_entries.async_remove(entry.entry_id)
        )
        await asyncio.sleep(0.05)
        assert not removal.done()
        release()
        result = (await asyncio.gather(task, return_exceptions=True))[0]
        await removal
    await hass.async_block_till_done()
    # Before the save it fails; a saved one was published, then removed.
    assert isinstance(result, dict) is (target == INDEX_WRITE)
    if isinstance(result, BaseException):
        assert isinstance(result, HomeAssistantError)
    assert not (config_dir / ".storage/hvac_drawer").exists()
    assert not (config_dir / ".storage/hvac_drawer_pictures").exists()
    assert all(item._cancel_listener is None for item in manager.schematics.values())
    assert not er.async_get(hass).entities
    assert hass.states.get(MAIN) is None


async def test_failed_unload_keeps_working(hass: HomeAssistant, entry) -> None:
    from custom_components.hvac_drawer import async_unload_entry

    with patch.object(
        hass.config_entries, "async_unload_platforms", return_value=False
    ):
        assert not await async_unload_entry(hass, entry)
    assert (await publishing(entry.runtime_data))["rev"]


async def test_many_reloads_leave_no_listener(
    hass: HomeAssistant, entry, publish
) -> None:
    set_states(hass)
    await publish()
    before = dict(hass.bus.async_listeners())
    for _ in range(10):
        assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert dict(hass.bus.async_listeners()) == before


async def restart_with(hass: HomeAssistant, entry, change: Callable[[], None]) -> None:
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    change()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_unreadable_index_keeps_the_pictures(
    hass: HomeAssistant, entry, publish, config_dir
) -> None:
    await publish()
    pictures = files(config_dir)
    path = config_dir / ".storage/hvac_drawer"
    content = path.read_text("utf-8")
    await restart_with(hass, entry, lambda: path.write_text('{"version": 1, "da'))
    assert files(config_dir) == pictures
    # Also after a publish and one more restart.
    await publish(slug="masik")
    await restart_with(hass, entry, lambda: None)
    assert set(pictures) < set(files(config_dir))
    # The restored index works again.
    await restart_with(hass, entry, lambda: path.write_text(content, "utf-8"))
    assert list(entry.runtime_data.schematics) == ["kazanhaz"]
    assert set(pictures) <= set(files(config_dir))


async def test_damaged_schematic_is_not_lost(
    hass: HomeAssistant, entry, publish, client, config_dir
) -> None:
    await publish()
    await publish(slug="masik")
    path = config_dir / ".storage/hvac_drawer"
    pictures = files(config_dir)

    def damage() -> None:
        data = json.loads(path.read_text("utf-8"))
        data["data"]["schematics"][0]["config"]["slots"][0]["k"] = "Z"
        data["data"]["schematics"].append("szemet")
        path.write_text(json.dumps(data), "utf-8")

    await restart_with(hass, entry, damage)
    assert list(entry.runtime_data.schematics) == ["masik"]
    await publish(slug="harmadik")
    stored = json.loads(path.read_text("utf-8"))["data"]["schematics"]
    assert stored[-1] == "szemet"
    assert stored[-2]["config"]["slots"][0]["k"] == "Z"
    assert set(pictures) < set(files(config_dir))

    # A refused publish does not touch it either, a good one replaces it.
    with patch(PICTURES + "write_pictures", side_effect=OSError(28, "full")):
        assert not (await publish())["success"]
    assert set(pictures) < set(files(config_dir))
    assert (await publish(taps=[]))["success"]
    stored = json.loads(path.read_text("utf-8"))["data"]["schematics"]
    slugs = [item["config"]["slug"] for item in stored if item != "szemet"]
    assert sorted(slugs) == ["harmadik", "kazanhaz", "masik"]
    assert len(files(config_dir)) == 6

    # A damaged one can be removed.
    await restart_with(hass, entry, damage)
    (broken,) = {"harmadik", "kazanhaz", "masik"} - set(entry.runtime_data.schematics)
    await client.send_json_auto_id({"type": "hvac_drawer/remove", "slug": broken})
    assert (await client.receive_json())["success"]
    assert len(files(config_dir)) == 4


async def test_device_page(hass: HomeAssistant, entry, hass_ws_client) -> None:
    assert await async_setup_component(hass, "config", {})
    client = await hass_ws_client(hass)
    await publishing(entry.runtime_data)
    await hass.async_block_till_done()
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    request = {
        "type": "config/device_registry/remove_config_entry",
        "device_id": device.id,
        "config_entry_id": entry.entry_id,
    }
    assert await hass.config_entries.async_unload(entry.entry_id)
    await client.send_json_auto_id(request)
    error = (await client.receive_json())["error"]
    assert error["translation_key"] == "not_loaded"
    assert await hass.config_entries.async_setup(entry.entry_id)
    await client.send_json_auto_id(request)
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    assert hass.states.get(MAIN) is None


async def test_device_name_after_entity_rename(
    hass: HomeAssistant, entry, publish
) -> None:
    await publish()
    await publish(name="Új név")
    er.async_get(hass).async_update_entity(LIGHT, new_entity_id="image.vilagos")
    await hass.async_block_till_done()
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert device.name == "Új név"


async def test_missing_picture_is_not_found(
    hass: HomeAssistant, entry, publish, hass_client
) -> None:
    await publish()
    for path in entry.runtime_data.directory.iterdir():
        path.unlink()
    http = await hass_client()
    assert (await http.get(f"/api/image_proxy/{MAIN}")).status == 404


async def test_picture_replaced_while_it_is_read(
    hass: HomeAssistant, entry, publish, hass_client
) -> None:
    """The reader finds the old file gone and takes the new one."""
    await publish()
    http = await hass_client()
    real = pics.read_tinted
    started, gate = threading.Event(), threading.Event()

    def slow(*args: Any) -> bytes | None:
        started.set()
        assert gate.wait(10)
        return real(*args)

    with patch("custom_components.hvac_drawer.image.read_tinted", slow):
        request = hass.async_create_task(http.get(f"/api/image_proxy/{MAIN}"))
        while not started.is_set():  # noqa: ASYNC110
            await asyncio.sleep(0.005)
        await publishing(entry.runtime_data, png_dark=b64(png(color=(9, 9, 9))))
        gate.set()
        response = await request
    assert response.status == 200
    rev = hass.states.get(MAIN).attributes["rev"]
    stored = entry.runtime_data.directory / f"kazanhaz-{rev}-dark.png"
    assert await response.read() == stored.read_bytes()


def test_recorder_example_matches_the_entities() -> None:
    readme = (Path(__file__).parent.parent / "README.md").read_text("utf-8")
    assert readme.count("- image.hvac_*") == 2
    assert fnmatch(MAIN, "image.hvac_*")
    assert fnmatch(LIGHT, "image.hvac_*")


def known_entities(hass: HomeAssistant) -> set[str]:
    """Return the unique ids of the integration's entities."""
    return {
        item.unique_id
        for item in er.async_get(hass).entities.values()
        if item.platform == "hvac_drawer"
    }


def device_slugs(hass: HomeAssistant, entry) -> set[str]:
    return {
        slug
        for device in dr.async_entries_for_config_entry(
            dr.async_get(hass), entry.entry_id
        )
        for domain, slug in device.identifiers
        if domain == "hvac_drawer"
    }


def without(path: Path, slug: str, extra: Any = None) -> Callable[[], None]:
    """Return a change that drops a schematic from the index, as a remove would."""

    def change() -> None:
        data = json.loads(path.read_text("utf-8"))
        data["data"]["schematics"] = [
            item
            for item in data["data"]["schematics"]
            if item["config"]["slug"] != slug
        ] + ([extra] if extra is not None else [])
        path.write_text(json.dumps(data), "utf-8")

    return change


async def test_interrupted_remove_is_finished_at_the_start(
    hass: HomeAssistant, entry, publish, config_dir
) -> None:
    await publish()
    await publish(slug="masik")
    folder = config_dir / ".storage/hvac_drawer_pictures"
    # Not ours: they stay.
    (folder / "jegyzet.txt").write_text("x")
    (folder / "Masik-0123abcd-dark.png").write_bytes(b"x")
    path = config_dir / ".storage/hvac_drawer"
    # The index was written without masik, then the process stopped.
    await restart_with(hass, entry, without(path, "masik"))
    assert list(entry.runtime_data.schematics) == ["kazanhaz"]
    assert files(config_dir) == sorted(
        [*names(index(config_dir)), "Masik-0123abcd-dark.png", "jegyzet.txt"]
    )
    assert known_entities(hass) == {"kazanhaz:dark", "kazanhaz:light"}
    assert device_slugs(hass, entry) == {"kazanhaz"}
    assert hass.states.get(MAIN) is not None


async def test_interrupted_first_publish_is_cleaned_at_the_start(
    hass: HomeAssistant, entry, publish, config_dir
) -> None:
    await publish()
    # The pictures of a new schematic were written, the index was not.
    folder = config_dir / ".storage/hvac_drawer_pictures"
    for variant in ("dark", "light", "tint_mask"):
        (folder / f"uj-0123abcd-{variant}.png").write_bytes(png())
    (folder / ".tmp-felbehagyott").write_bytes(b"x")
    await restart_with(hass, entry, lambda: None)
    assert files(config_dir) == names(index(config_dir))


async def test_unknown_files_stay_while_the_index_may_come_back(
    hass: HomeAssistant, entry, publish, config_dir
) -> None:
    """Without an index, or with an unreadable one set aside, nothing is deleted."""
    await publish()
    path = config_dir / ".storage/hvac_drawer"
    pictures = files(config_dir)
    entities = known_entities(hass)

    await restart_with(hass, entry, path.unlink)
    assert not entry.runtime_data.schematics
    assert files(config_dir) == pictures
    assert known_entities(hass) == entities
    assert device_slugs(hass, entry) == {"kazanhaz"}

    await restart_with(hass, entry, lambda: path.write_text('{"version": 1, "da'))
    await publish(slug="masik")
    await restart_with(hass, entry, lambda: None)
    assert set(pictures) < set(files(config_dir))
    assert entities < known_entities(hass)
    assert device_slugs(hass, entry) == {"kazanhaz", "masik"}

    # Once the set-aside index is gone, the leftovers go too.
    for corrupt in path.parent.glob("hvac_drawer.corrupt.*"):
        corrupt.unlink()
    await restart_with(hass, entry, lambda: None)
    assert list(index(config_dir)) == ["masik"]
    assert files(config_dir) == names(index(config_dir))
    assert known_entities(hass) == {"masik:dark", "masik:light"}
    assert device_slugs(hass, entry) == {"masik"}


@pytest.mark.parametrize(
    ("extra", "kept"),
    [
        # The slug of a damaged record can be read: only its files stay.
        ({"config": {"slug": "masik"}, "rev": "x"}, {"masik"}),
        # It cannot: nothing is deleted, any file may be its.
        ("szemet", {"masik", "harmadik"}),
    ],
)
async def test_damaged_record_protects_its_files(
    hass: HomeAssistant, entry, publish, config_dir, extra, kept
) -> None:
    await publish()
    await publish(slug="masik")
    await publish(slug="harmadik")
    path = config_dir / ".storage/hvac_drawer"

    def change() -> None:
        without(path, "masik")()
        without(path, "harmadik", extra)()

    await restart_with(hass, entry, change)
    assert list(entry.runtime_data.schematics) == ["kazanhaz"]
    left = {name.split("-")[0] for name in files(config_dir)}
    assert left == {"kazanhaz", *kept}
    assert {item.split(":")[0] for item in known_entities(hass)} == left
    assert device_slugs(hass, entry) == left
