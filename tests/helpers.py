"""Builders for test data. Every entity is invented."""

from __future__ import annotations

import base64
import io
from typing import Any

from PIL import Image

PUMP = "switch.kazan_kor1_szivattyu"
TANK = "sensor.puffer_felso_homerseklet"
FAULT = "binary_sensor.kazan_hiba"
VALVE = "valve.kevero"
MAIN = "image.hvac_kazanhaz"
LIGHT = "image.hvac_kazanhaz_light"


def png(
    width: int = 400, height: int = 300, color: Any = (10, 20, 30), mode: str = "RGB"
) -> bytes:
    output = io.BytesIO()
    Image.new(mode, (width, height), color).save(output, "PNG")
    return output.getvalue()


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def value_slot(**changes: Any) -> dict[str, Any]:
    return {
        "k": "V",
        "x": 10,
        "y": 20,
        "w": 90,
        "size": 1,
        "align": "l",
        "entity": TANK,
        "precision": 1,
        **changes,
    }


def tap(**changes: Any) -> dict[str, Any]:
    return {
        "x": 1,
        "y": 2,
        "w": 48,
        "h": 48,
        "entity": PUMP,
        "confirm": False,
        **changes,
    }


SLOTS = [
    value_slot(),
    {"k": "M", "x": 50, "y": 60, "entity": PUMP},
    {
        "k": "P",
        "x": 1,
        "y": 2,
        "w": 48,
        "entity": VALVE,
        "position": {"min": 0, "max": 100},
    },
    {"k": "F", "x": 3, "y": 4, "dir": "e", "entity": PUMP},
    {"k": "A", "x": 5, "y": 6, "entities": [FAULT]},
]


def publish_message(**changes: Any) -> dict[str, Any]:
    """Return a valid publish request; None removes a field."""
    message = {
        "type": "hvac_drawer/publish",
        "fmt": 1,
        "slug": "kazanhaz",
        "name": "Kazánház",
        "width": 400,
        "height": 300,
        "decimal": ",",
        "png_dark": b64(png()),
        "png_light": b64(png(color=(240, 240, 240))),
        "slots": SLOTS,
        "taps": [tap()],
        **changes,
    }
    return {key: value for key, value in message.items() if value is not None}


def set_states(hass: Any, tank: str = "48.65", pump: str = "on") -> None:
    hass.states.async_set(TANK, tank, {"unit_of_measurement": "°C"})
    hass.states.async_set(PUMP, pump)
    hass.states.async_set(VALVE, "open", {"current_position": 42})
    hass.states.async_set(FAULT, "off", {"device_class": "problem"})
