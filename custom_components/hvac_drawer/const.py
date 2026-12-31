"""Constants for the HVAC Drawer integration."""

from __future__ import annotations

import logging
import re
from typing import Final

DOMAIN: Final = "hvac_drawer"
# Must equal the "version" in manifest.json (checked by a test).
VERSION: Final = "0.4.0"
LOGGER: Final = logging.getLogger(__package__)

# Shared contract: docs/DISPLAY.md.
# 1: no state colours (older cards), 2: with state colours, 3: names, trend, history, alarm list.
FMT: Final = 3
FMT_TINTED: Final = 2
FMT_PLAIN: Final = 1
MAX_LABEL_NAME_BYTES: Final = 24
MAX_ALARM_NAMES: Final = 12
TREND_WINDOW_S: Final = 600.0
HISTORY_HOURS: Final = (1, 24, 168)
HISTORY_MAX_POINTS: Final = 60
HISTORY_MAX_BYTES: Final = 2800
HISTORY_RATE_S: Final = 2.0
MAX_SCHEMATICS: Final = 20
MAX_SLOTS: Final = 120
MAX_TAPS: Final = 40
MAX_NAME: Final = 60
MIN_SIZE: Final = 200
MAX_SIZE: Final = 1280
MIN_TAP_SIZE: Final = 48
MAX_PICTURE_BYTES: Final = 1024 * 1024
MAX_TINT_BYTES: Final = 256 * 1024
MAX_BYTES: Final = 2400
MAX_TEXT_BYTES: Final = 12
# Tessera cuts the texts of an answer here, and a cut option cannot be selected.
MAX_OPTION_BYTES: Final = 48
# What the attributes may really need at run time. Tessera cuts lists when a tile's
# data exceeds 2583 bytes; the state, the name and the keys around the attributes
# take up to 163 of them.
MAX_LIVE_BYTES: Final = 2410
CHUNK_BYTES: Final = 48

# homeassistant.toggle on anything else (a lock, a script) is refused.
TAP_DOMAINS: Final = (
    "switch",
    "input_boolean",
    "light",
    "fan",
    "valve",
    "cover",
    "climate",
    "water_heater",
    "humidifier",
)
# Select / input_select entities open an option picker popup (docs/DISPLAY.md, #52).
SELECT_DOMAINS: Final = ("select", "input_select")
MAX_SELECT_OPTIONS: Final = 12
# Number / input_number entities open a setpoint adjuster popup (docs/DISPLAY.md, #57).
NUMBER_DOMAINS: Final = ("number", "input_number")
# Tap area kinds this integration accepts, announced in hvac_drawer/info (docs/DISPLAY.md).
# The card leaves out the kinds a (newer) drawing uses but an older integration lacks.
TAP_KINDS: Final = ("toggle", "select", "number")

# The card's own limits (src/config.js, src/alarms.js).
MAX_RULES: Final = 50
MAX_STATE_LIST: Final = 50
MAX_STATE_LENGTH: Final = 255
MAX_ALARM_CONDITIONS: Final = 20
MAX_ALARM_ENTITIES: Final = 100
MAX_PREFIX: Final = 50
MAX_SUFFIX: Final = 30

# \Z, not $: "$" also matches before a trailing newline.
SLUG_RE: Final = re.compile(r"[a-z0-9_]{1,24}\Z")
COLOR_RE: Final = re.compile(r"#[0-9a-f]{6}\Z")
REV_RE: Final = re.compile(r"[0-9a-f]{8}\Z")

# Update pacing, in seconds (the contract allows 0.5 s for marks).
MARK_DELAY: Final = 0.3
TEXT_INTERVAL: Final = 5.0
# Between two tinted pictures: the display fetches every one of them.
PICTURE_INTERVAL: Final = 3.0

STORAGE_VERSION: Final = 1
PICTURE_DIR: Final = f"{DOMAIN}_pictures"

ERR_INVALID_FORMAT: Final = "invalid_format"
ERR_TOO_BIG: Final = "too_big"
ERR_BAD_PICTURE: Final = "bad_picture"
