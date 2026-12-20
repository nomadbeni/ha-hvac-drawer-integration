"""Config flow and life cycle of the config entry."""

from __future__ import annotations

import json
from pathlib import Path

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.hvac_drawer.const import DOMAIN, VERSION

from .helpers import MAIN, TANK, set_states

ROOT = Path(__file__).parent.parent / "custom_components/hvac_drawer"


async def test_single_instance(hass: HomeAssistant, config_dir) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert result["result"].state is ConfigEntryState.LOADED

    again = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert again["type"] is FlowResultType.ABORT
    assert again["reason"] == "single_instance_allowed"


async def test_unload_stops_everything(
    hass: HomeAssistant, entry, publish, client
) -> None:
    set_states(hass)
    await publish()
    schematic = entry.runtime_data.schematics["kazanhaz"]
    hass.states.async_set(TANK, "70")
    await hass.async_block_till_done()
    assert schematic._cancel_mark_timer is not None

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert schematic._cancel_mark_timer is None
    assert schematic._cancel_text_timer is None
    assert schematic._cancel_listener is None
    hass.states.async_set(TANK, "71")
    await hass.async_block_till_done()
    assert schematic._cancel_mark_timer is None

    # The card understands this as "not installed".
    await client.send_json_auto_id({"type": "hvac_drawer/info"})
    assert (await client.receive_json())["error"]["code"] == "unknown_command"


async def test_removing_the_integration_deletes_the_files(
    hass: HomeAssistant, entry, publish, config_dir
) -> None:
    await publish()
    storage = config_dir / ".storage"
    assert len(list((storage / "hvac_drawer_pictures").iterdir())) == 2
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(MAIN) is None
    assert not (storage / "hvac_drawer_pictures").exists()
    assert not (storage / "hvac_drawer").exists()


def test_metadata() -> None:
    manifest = json.loads((ROOT / "manifest.json").read_text("utf-8"))
    assert manifest["version"] == VERSION

    def keys(value, path=""):
        if isinstance(value, dict):
            return {k for key in value for k in keys(value[key], f"{path}/{key}")}
        return {path}

    english, hungarian = (
        json.loads((ROOT / f"translations/{lang}.json").read_text("utf-8"))
        for lang in ("en", "hu")
    )
    assert keys(english) == keys(hungarian)
