"""The history of the trend window and the names in the popups (#12 #14 #16 #18 #19)."""

from __future__ import annotations

from datetime import timedelta
import threading
from unittest.mock import patch

from homeassistant.components.recorder import history as rec_history
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.hvac_drawer import manager
from custom_components.hvac_drawer.const import DOMAIN
from custom_components.hvac_drawer.evaluator import downsample_history

from .helpers import MAIN, TANK, set_states, tap, value_slot
from .test_live import advance

CLIMATE = "climate.nappali"


@pytest.fixture
def recorder(request: pytest.FixtureRequest) -> bool:
    """Whether the test runs with a recorder."""
    return getattr(request, "param", True)


@pytest.fixture(autouse=True)
def _enable_custom_integrations(request: pytest.FixtureRequest, recorder: bool) -> None:
    """Load the integrations; the recorder has to be set up before hass."""
    if recorder:
        request.getfixturevalue("recorder_mock")
    request.getfixturevalue("enable_custom_integrations")


async def history(hass: HomeAssistant, rev: str) -> dict:
    """Ask the manager: a websocket does not survive the jumps of the clock."""
    await async_record(hass)
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    return await entry.runtime_data.async_history(MAIN, rev, 0, 1)


async def async_record(hass: HomeAssistant) -> None:
    await hass.async_block_till_done()
    if "recorder" in hass.config.components:
        await async_wait_recording_done(hass)


async def publish_trend(publish, **slot) -> str:
    res = await publish(fmt=3, slots=[value_slot(trend=True, **slot)], taps=[])
    assert res["success"], res
    return res["result"]["rev"]


def set_climate(hass: HomeAssistant, temperature: float) -> None:
    hass.states.async_set(CLIMATE, "heat", {"current_temperature": temperature})


async def test_attribute_changes_are_in_the_history(
    hass: HomeAssistant, publish, freezer
) -> None:
    set_climate(hass, 18)
    rev = await publish_trend(publish, entity=CLIMATE, attribute="current_temperature")
    for temperature in (20, 24, 28):
        await advance(hass, freezer, 600)
        set_climate(hass, temperature)
        await async_record(hass)
    await advance(hass, freezer, 600)
    result = await history(hass, rev)
    assert (result["min"], result["max"]) == (18, 28)
    assert result["p"][-1] == 28


async def test_outage_is_a_gap(hass: HomeAssistant, publish, freezer) -> None:
    set_states(hass, tank="42")
    rev = await publish_trend(publish)
    for seconds, value in ((1500, "unavailable"), (1200, "47")):
        await advance(hass, freezer, seconds)
        hass.states.async_set(TANK, value)
        await async_record(hass)
    await advance(hass, freezer, 1200)
    points = (await history(hass, rev))["p"]
    assert points[10] == 42
    assert points[30] is None
    assert points[50] == 47


def test_downsample_gaps() -> None:
    points = [(0.0, 1.0), (20.0, 3.0), (30.0, None), (70.0, 5.0)]
    assert downsample_history(points, 10, 1, 0.0, 100.0) == [
        1.0,
        1.0,
        3.0,
        None,
        None,
        None,
        None,
        5.0,
        5.0,
        5.0,
    ]
    # A gap that started before the window lasts into it.
    assert downsample_history([(0.0, 1.0), (1.0, None)], 2, 1, 10.0, 20.0) == [
        None,
        None,
    ]


async def test_history_is_read_by_the_database_executor(
    hass: HomeAssistant, publish, freezer
) -> None:
    set_states(hass)
    rev = await publish_trend(publish)
    threads: list[str] = []

    def spy(*args, **kwargs):
        threads.append(threading.current_thread().name)
        return downsample_history(*args, **kwargs)

    # The query leaves out a state of this very moment.
    await advance(hass, freezer, 1)
    with patch.object(manager, "downsample_history", spy):
        await history(hass, rev)
    assert [name.startswith("DbWorker") for name in threads] == [True]


async def test_database_error_is_logged(
    hass: HomeAssistant, publish, freezer, caplog
) -> None:
    set_states(hass)
    rev = await publish_trend(publish)
    with patch.object(
        rec_history, "state_changes_during_period", side_effect=OSError("disk gone")
    ):
        # The samples in memory still answer.
        assert (await history(hass, rev))["max"] == 48.6
    assert "disk gone" in caplog.text


@pytest.mark.parametrize("recorder", [False], indirect=True)
async def test_history_without_recorder(hass: HomeAssistant, publish) -> None:
    # The real clock: the loop time and the calendar time differ.
    set_states(hass, tank="40")
    rev = await publish_trend(publish)
    for value in ("50", "60", "45"):
        hass.states.async_set(TANK, value)
        await hass.async_block_till_done()
        # Run the delayed evaluation now.
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
        await hass.async_block_till_done()
    result = await history(hass, rev)
    assert (result["min"], result["max"]) == (40, 60)
    # Just sampled: nothing before, the average of the four in the last bucket.
    assert result["p"] == [None] * 59 + [48.8]


LONG = "Puffer felső hőmérséklet"
SHORT = "Puffer felső hőmérsé"


@pytest.mark.parametrize("recorder", [False], indirect=True)
async def test_names_keep_24_bytes(
    hass: HomeAssistant, publish, client, hass_ws_client
) -> None:
    assert len(SHORT.encode()) <= 24
    number = "input_number.alapjel"
    select = "input_select.uzemmod"
    hass.states.async_set(TANK, "40", {"friendly_name": LONG})
    hass.states.async_set(number, "20", {"friendly_name": LONG, "min": 0, "max": 50})
    hass.states.async_set(select, "a", {"friendly_name": LONG, "options": ["a", "b"]})
    res = await publish(
        fmt=3,
        slots=[value_slot(trend=True)],
        taps=[
            tap(entity=select, kind="select"),
            tap(entity=number, kind="number", x=100),
        ],
    )
    assert res["success"], res
    rev = res["result"]["rev"]
    names = [(await history(hass, rev))["name"]]
    for kind, index in (("options", 0), ("number", 1)):
        await client.send_json_auto_id(
            {
                "type": f"hvac_drawer/{kind}",
                "entity_id": MAIN,
                "rev": rev,
                "index": index,
            }
        )
        names.append((await client.receive_json())["result"]["name"])
    assert names == [SHORT] * 3
