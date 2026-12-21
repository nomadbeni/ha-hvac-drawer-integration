"""The evaluation gives the same result as the card's JavaScript."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import random
import shutil
import string
import struct
import subprocess
from typing import Any

from PIL import Image
import pytest

from custom_components.hvac_drawer.evaluator import MARKS, evaluate_body, evaluate_slot
from custom_components.hvac_drawer.packer import (
    clean_text,
    pack_description,
    split_chunks,
    worst_case_bytes,
)

VECTORS = json.loads(
    (Path(__file__).parent / "fixtures/display-vectors.json").read_text("utf-8")
)
from custom_components.hvac_drawer.pictures import tint_picture  # noqa: E402

CARD = os.environ.get("HVAC_CARD_DIR", "")


@pytest.mark.parametrize("case", VECTORS["eval"], ids=lambda case: case["name"])
def test_shared_eval(case: dict[str, Any]) -> None:
    text, mark = evaluate_slot(case["slot"], case["states"], case["decimal"])
    assert (text, clean_text(text), mark) == (case["text"], case["wire"], case["state"])
    if "body" in case:
        assert evaluate_body(case["slot"], case["states"]) == case["body"]


def test_shared_tint() -> None:
    """Every case is one point; the mask carries slot 0."""
    cases = VECTORS["tint"]
    assert len(cases) > 100

    def line(points: list[tuple[int, int, int]]) -> bytes:
        picture = Image.new("RGB", (len(points), 1))
        picture.putdata(points)
        output = io.BytesIO()
        picture.save(output, "PNG")
        return output.getvalue()

    for dark, level, color, wanted in cases:
        result = tint_picture(
            line([(9, 9, 9)]),
            line([(dark, dark, dark)]),
            line([(level, 1, 0)]),
            {0: f"#{color:02x}{color:02x}{color:02x}"},
        )
        with Image.open(io.BytesIO(result)) as picture:
            assert picture.getpixel((0, 0)) == (wanted,) * 3, (dark, level, color)


def test_shared_packing() -> None:
    assert {k: v for k, v in MARKS.items() if k} == VECTORS["look_chars"]
    for case in VECTORS["pack_d"]:
        packed = pack_description(
            case["width"], case["height"], case["slots"], case["taps"]
        )
        assert split_chunks(packed) == case["d"], case["name"]
    for case in VECTORS["pack_v"]:
        text = "|".join(clean_text(item) for item in case["texts"])
        assert split_chunks(text) == case["v"], case["name"]
    for case in VECTORS["pack_s"]:
        assert split_chunks("".join(case["states"])) == case["s"], case["name"]


NUMBERS = [
    "0", "-0", "0.5", "1.5", "2.5", "-2.5", "1.005", "2.675", "1e3", "1E-7", "1e400",
    "+5", ".5", "5.", ".", "-", "+-1", "0x1F", "0X1f", "-0x1f", "0b101", "0o17", "017",
    "1_0", "Infinity", "-Infinity", "NaN", "inf", "nan", "", " ", "\ufeff7\u00a0", "\x1c7",
    "\x857", "1,5", "٣", "1e", "e5", "1.2.3", "0x", "1" * 40, "1" * 41, "21.50", "-21.5",
    "123456789012345678901234", "0.0000001", "0.00000123", "12 °C", "1e21", "1e20", "5e-324",
]  # fmt: skip
TEXTS = [
    "on", "off", "open", "opening", "closed", "closing", "unavailable", "unknown", "heat",
    "true", "false", "null", "1,2", "a|b", "űűűűűűűű", "🔥🔥🔥🔥", "x\ny\u0085z", "[object Object]",
]  # fmt: skip
ATTRIBUTES = [
    "a",
    "device_class",
    "hvac_action",
    "current_position",
    "unit_of_measurement",
]
ENTITIES = [
    f"{domain}.{name}"
    for domain in (
        "switch", "binary_sensor", "valve", "cover", "climate", "water_heater", "sensor",
        "fan", "light", "input_boolean",
    )
    for name in ("egy", "ketto")
]  # fmt: skip


def random_float(rng: random.Random) -> float:
    if rng.random() < 0.6:
        return round(rng.uniform(-200, 200), rng.randint(0, 6))
    while True:
        value = struct.unpack(">d", rng.randbytes(8))[0]
        if value == value and abs(value) != float("inf"):
            return value


def random_state(rng: random.Random) -> str:
    kind = rng.random()
    if kind < 0.35:
        return rng.choice(TEXTS)
    if kind < 0.6:
        return rng.choice(NUMBERS)
    if kind < 0.95:
        return str(random_float(rng))
    return "".join(rng.choices(string.printable + "áű°€🔥", k=rng.randint(0, 20)))


def random_value(rng: random.Random, depth: int = 0) -> Any:
    kind = rng.randrange(9 if depth < 2 else 6)
    if kind < 2:
        return random_float(rng)
    if kind == 2:
        return rng.choice([0, 1, -1, 2**53 + 1, 10**18, 42])
    if kind == 3:
        return rng.choice([True, False, None])
    if kind < 6:
        return random_state(rng)
    if kind < 8:
        return [random_value(rng, depth + 1) for _ in range(rng.randrange(4))]
    keys = rng.sample(["b", "10", "9", "a", "é", "01", '"', "-1"], rng.randrange(5))
    return {key: random_value(rng, depth + 1) for key in keys}


def random_attributes(rng: random.Random) -> dict[str, Any]:
    result = {}
    for name in ATTRIBUTES:
        if rng.random() < 0.5:
            result[name] = random_value(rng)
    if rng.random() < 0.4:
        result["device_class"] = rng.choice(["problem", "gas", "heat", "running"])
    if rng.random() < 0.4:
        result["hvac_action"] = rng.choice(
            ["heating", "cooling", "idle", "off", "defrosting", "fan"]
        )
    if rng.random() < 0.6:
        result["unit_of_measurement"] = rng.choice(["°C", "%", "", "kWh"])
    return result


def random_when(rng: random.Random) -> dict[str, Any]:
    when: dict[str, Any] = {}
    if rng.random() < 0.3:
        when["entity"] = rng.choice(ENTITIES)
    if rng.random() < 0.3:
        when["attribute"] = rng.choice(ATTRIBUTES)
    for key in ("state", "state_not"):
        if rng.random() < 0.3:
            when[key] = rng.choice(
                [random_state(rng), [random_state(rng), rng.choice(TEXTS)]]
            )
    for key in ("above", "below"):
        if rng.random() < 0.25:
            when[key] = rng.choice([0, 1, 21.5, -5, random_float(rng)])
    if rng.random() < 0.2:
        when["unavailable"] = rng.random() < 0.5
    return when


def random_slot(rng: random.Random) -> dict[str, Any]:
    entity = rng.choice(ENTITIES)
    looks = [look for look in MARKS if look]
    rules = [
        {"when": random_when(rng), "look": rng.choice(looks)}
        for _ in range(rng.randrange(4))
    ]
    alarm: dict[str, Any] = {}
    if rng.random() < 0.6:
        alarm["alarm_when"] = [
            random_when(rng) or {"state": "on"} for _ in range(rng.randrange(3))
        ]
    if rng.random() < 0.5:
        alarm["alarm_unavailable"] = rng.random() < 0.5
    slot: dict[str, Any] = {"k": rng.choice("VVVMMMPFA")}
    match slot["k"]:
        case "V":
            slot |= {"entity": entity, "rules": rules}
            if rng.random() < 0.4:
                slot["attribute"] = rng.choice(ATTRIBUTES)
            if rng.random() < 0.6:
                slot["precision"] = rng.randint(0, 6)
            if rng.random() < 0.3:
                slot["prefix"] = rng.choice(["", "T: "])
            if rng.random() < 0.3:
                slot["suffix"] = rng.choice(["", "bar"])
        case "M":
            slot["rules"] = rules
            if rng.random() < 0.9:
                slot["entity"] = entity
            if rng.random() < 0.3:
                slot["manual"] = {"entity": rng.choice(ENTITIES)}
            if rng.random() < 0.5:
                slot["alarm"] = {"entity": rng.choice(ENTITIES), **alarm}
        case "P":
            low, high = rng.choice([(0, 100), (100, 0), (0, 1), (5, 5), (-10.5, 33.3)])
            slot |= {"entity": entity, "position": {"min": low, "max": high}}
            if rng.random() < 0.5:
                slot["position"]["attribute"] = rng.choice(ATTRIBUTES)
        case "F":
            slot["entity"] = entity
        case "A":
            slot |= {"entities": rng.sample(ENTITIES, rng.randrange(6)), **alarm}
    return slot


# Only a missing HVAC_CARD_DIR skips: when it is set (as in the CI), a missing node or
# card file is a failure, so the comparison cannot silently drop out.
needs_card = pytest.mark.skipif(
    not CARD, reason="needs HVAC_CARD_DIR pointing to the card's repository"
)
CARD_FILES = ["util.js", "alarms.js", "rules.js", "format.js", "display/wire.js"]


@needs_card
def test_card_dir_is_usable() -> None:
    assert shutil.which("node"), "HVAC_CARD_DIR is set, but node is not installed"
    missing = [f for f in CARD_FILES if not (Path(CARD) / "src" / f).is_file()]
    assert not missing, f"HVAC_CARD_DIR={CARD} lacks src/{missing}"


def run_card(cases: list[dict[str, Any]]) -> list[Any]:
    """Evaluate the cases with the card's own JavaScript."""
    answer = subprocess.run(
        ["node", str(Path(__file__).parent / "js/eval.js"), CARD],
        input=json.dumps(cases),
        capture_output=True,
        check=True,
        encoding="utf-8",
    )
    return json.loads(answer.stdout)


@needs_card
def test_byte_budget_matches_the_card() -> None:
    full = {"width": 1280, "height": 800, "taps": VECTORS["pack_d"][1]["taps"]}
    slots = VECTORS["pack_d"][-1]["slots"] * 3
    packs = [*VECTORS["pack_d"], *({**full, "slots": slots[:n]} for n in range(121))]
    ours = [
        worst_case_bytes(
            pack_description(p["width"], p["height"], p["slots"], p["taps"]),
            p["slots"],
        )
        for p in packs
    ]
    assert run_card([{"pack": pack} for pack in packs]) == ours
    tinted = [
        worst_case_bytes(
            pack_description(p["width"], p["height"], p["slots"], p["taps"]),
            p["slots"],
            True,
        )
        for p in packs
    ]
    assert run_card([{"pack": pack, "tinted": True} for pack in packs]) == tinted


@needs_card
def test_generated_cases_match_the_card() -> None:
    rng = random.Random(20261220)  # noqa: S311
    cases = []
    for _ in range(60000):
        states = {
            entity: {
                "entity_id": entity,
                "state": random_state(rng),
                "attributes": random_attributes(rng),
            }
            for entity in rng.sample(ENTITIES, 8)
        }
        cases.append(
            {"slot": random_slot(rng), "states": states, "decimal": rng.choice(",.")}
        )
    expected = run_card(cases)
    assert len(expected) == len(cases)
    for case, wanted in zip(cases, expected, strict=True):
        text, mark = evaluate_slot(case["slot"], case["states"], case["decimal"])
        is_mark = case["slot"]["k"] == "M"
        body = evaluate_body(case["slot"], case["states"]) if is_mark else None
        assert [text, clean_text(text), mark, body] == wanted, json.dumps(case)
