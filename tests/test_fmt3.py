"""Tests for hvac-display 3: tap names, trend marks, alarm lists, and history WS."""

from __future__ import annotations

import json

from homeassistant.core import HomeAssistant

from custom_components.hvac_drawer.evaluator import (
    compute_trend,
    downsample_history,
    evaluate_alarm_indices,
)
from custom_components.hvac_drawer.packer import (
    build_attributes,
    clean_name,
    pack_description,
    worst_case_bytes,
)
from custom_components.hvac_drawer.validation import (
    schematic_bytes,
    validate_schematic,
)

from .helpers import MAIN, TANK, publish_message, set_states


def test_fmt3_pack_description_and_clean_name() -> None:
    slots = [
        {"k": "V", "x": 10, "y": 20, "w": 60, "size": 1, "align": "l", "trend": True},
        {"k": "V", "x": 10, "y": 50, "w": 60, "size": 0, "align": "r", "trend": False},
    ]
    taps = [{"x": 10, "y": 10, "w": 60, "h": 60, "confirm": True}]
    d2 = pack_description(400, 300, slots, taps, fmt=2)
    d3 = pack_description(400, 300, slots, taps, fmt=3)
    assert d2.startswith("1")
    assert d3.startswith("2")
    assert "V0a0k1o1l1" in d3
    assert "V0a1e1o0r0" in d3
    # Name cleaning: strips | and control chars, trims safely on UTF-8 boundary.
    assert clean_name("Kazán|sziv\n1") == "Kazán sziv 1"
    long_utf8 = "ÁÉÍÓÖŐÚÜŰ" * 5
    trimmed = clean_name(long_utf8, 24)
    assert len(trimmed.encode()) <= 24
    trimmed.encode("utf-8")  # valid UTF-8
    # Exact UTF-8 boundary: 13x 'á' (26 B) must trim to 12x 'á' (24 B), matching JS.
    assert len(clean_name("á" * 13, 24).encode()) == 24


def test_fmt3_trend_and_alarm_indices() -> None:
    slot = {"k": "V", "precision": 1}
    assert compute_trend([], 1000.0, slot) == "."
    assert compute_trend([(900.0, 50.0)], 1000.0, slot) == "."
    assert compute_trend([(500.0, 50.0), (1000.0, 50.2)], 1000.0, slot) == "+"
    assert compute_trend([(500.0, 50.0), (1000.0, 49.8)], 1000.0, slot) == "-"
    assert compute_trend([(500.0, 50.0), (1000.0, 50.05)], 1000.0, slot) == "="
    # The last sample before the 10-minute window is the value at its start.
    assert compute_trend([(100.0, 10.0), (1000.0, 50.0)], 1000.0, slot) == "+"
    assert compute_trend([(100.0, 50.0)], 1000.0, slot) == "="
    assert compute_trend([(50.0, 10.0), (100.0, 50.0)], 1000.0, slot) == "="
    # No value now, or none at the start of the window.
    assert compute_trend([(100.0, 50.0), (900.0, None)], 1000.0, slot) == "."
    assert compute_trend([(100.0, None), (900.0, 50.0)], 1000.0, slot) == "."

    bell = {
        "k": "A",
        "entities": ["binary_sensor.a", "binary_sensor.b", "binary_sensor.c"],
    }
    states = {
        "binary_sensor.a": {
            "entity_id": "binary_sensor.a",
            "state": "on",
            "attributes": {"device_class": "problem"},
        },
        "binary_sensor.b": {
            "entity_id": "binary_sensor.b",
            "state": "off",
            "attributes": {"device_class": "problem"},
        },
        "binary_sensor.c": {
            "entity_id": "binary_sensor.c",
            "state": "on",
            "attributes": {"device_class": "safety"},
        },
    }
    assert evaluate_alarm_indices(bell, states) == "02"

    # Downsampling buckets evenly across [start_ts, end_ts] and forward-fills empty buckets.
    pts = [(float(i), float(i % 10)) for i in range(200)]
    ds = downsample_history(pts, 60, 1)
    assert len(ds) == 60
    sparse = sorted(
        [(0.0, 40.0), (5.0, 42.0), (995.0, 50.0), (1000.0, 52.0)]
        + [(float(i), 45.0) for i in range(100, 160)],
        key=lambda p: p[0],
    )
    ds_sparse = downsample_history(sparse, 60, 1, start_ts=0.0, end_ts=1000.0)
    assert len(ds_sparse) == 60
    assert all(v is not None for v in ds_sparse), (
        "empty buckets should hold previous value"
    )
    # Even with <= 60 raw points, values map to the requested time window and hold to end_ts.
    few = [(0.0, 20.0), (500.0, 30.0)]
    ds_few = downsample_history(few, 60, 1, start_ts=0.0, end_ts=1000.0)
    assert len(ds_few) == 60
    assert ds_few[0] == 20.0
    assert ds_few[29] == 20.0
    assert ds_few[30] == 30.0
    assert ds_few[-1] == 30.0


def test_fmt3_attributes_and_worst_case_budget() -> None:
    msg = publish_message()
    msg["fmt"] = 3
    msg["slots"][0]["trend"] = True
    msg["slots"][4]["names"] = ["Kazán hiba"]
    msg["taps"][0]["name"] = "Kazán szivattyú"
    cfg = validate_schematic(msg)
    assert cfg["fmt"] == 3
    assert cfg["slots"][0]["trend"] is True
    assert cfg["slots"][4]["names"] == ["Kazán hiba"]
    assert cfg["taps"][0]["name"] == "Kazán szivattyú"
    size_v3 = schematic_bytes(cfg)
    assert size_v3 < 2400

    attrs = build_attributes(
        "01234567",
        "image.hvac_kazanhaz_light",
        "2b48cV0a0k1o1l1",
        ["50 °C"],
        ["-"],
        fmt=3,
        trends=["+"],
        tap_names=["Kazán szivattyú"],
        alarm_names=[["Kazán hiba"]],
        active_alarms=["0"],
    )
    assert attrs["fmt"] == 3
    assert attrs["t"] == ["+"]
    assert attrs["tn"] == ["Kazán szivattyú"]
    assert attrs["an"] == ["Kazán hiba"]
    assert attrs["a"] == ["0"]
    assert worst_case_bytes("2b48c", cfg["slots"], False, fmt=3, taps=cfg["taps"]) > 0


async def test_fmt3_history_ws_and_validation(
    hass: HomeAssistant, entry, publish, client
) -> None:
    set_states(hass)
    msg = publish_message()
    msg["fmt"] = 3
    msg["slots"][0]["trend"] = True
    msg["slots"][4]["names"] = ["Kazán hiba"]
    msg["taps"][0]["name"] = "Kazán szivattyú"
    res = await publish(**msg)
    assert res["success"], res
    rev = res["result"]["rev"]

    # Seed an extra in-memory sample inside the 24h window so fallback history has data even without recorder.
    import time

    now_ts = time.time()
    schematic = entry.runtime_data.schematics["kazanhaz"]
    schematic._trend_samples[0] = [
        (now_ts - 24 * 3600 + 60.0, 48.0),
        (now_ts - 3600.0, 50.5),
    ]

    # Valid history call returns compact points and never leaks sensor entity_id.
    await client.send_json_auto_id(
        {
            "type": "hvac_drawer/history",
            "entity_id": MAIN,
            "rev": rev,
            "slot": 0,
            "hours": 24,
        }
    )
    ans = await client.receive_json()
    assert ans["success"], ans
    payload = ans["result"]
    assert payload["ok"] is True
    assert payload["hours"] == 24
    assert len(payload["p"]) == 60
    assert payload["p"][0] == 48.0
    assert payload["p"][-1] == 50.5
    assert len(json.dumps(payload).encode()) <= 2800
    assert TANK not in json.dumps(payload)

    # Rate limit on immediate repeat.
    await client.send_json_auto_id(
        {
            "type": "hvac_drawer/history",
            "entity_id": MAIN,
            "rev": rev,
            "slot": 0,
            "hours": 24,
        }
    )
    err = await client.receive_json()
    assert not err["success"]
    assert err["error"]["code"] == "too_often"

    # Stale rev rejected.
    await client.send_json_auto_id(
        {
            "type": "hvac_drawer/history",
            "entity_id": MAIN,
            "rev": "00000000",
            "slot": 0,
            "hours": 1,
        }
    )
    err = await client.receive_json()
    assert not err["success"]
    assert err["error"]["code"] == "stale_rev"

    # Non-V slot rejected.
    await client.send_json_auto_id(
        {
            "type": "hvac_drawer/history",
            "entity_id": MAIN,
            "rev": rev,
            "slot": 1,
            "hours": 1,
        }
    )
    err = await client.receive_json()
    assert not err["success"]
    assert err["error"]["code"] == "not_trend"

    # Unknown entity rejected.
    await client.send_json_auto_id(
        {
            "type": "hvac_drawer/history",
            "entity_id": "image.missing",
            "rev": rev,
            "slot": 0,
            "hours": 1,
        }
    )
    err = await client.receive_json()
    assert not err["success"]
    assert err["error"]["code"] == "not_found"
