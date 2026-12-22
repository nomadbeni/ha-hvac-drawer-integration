"""Strict validation of a published schematic: pure functions, no HA imports.

Only known fields are copied into the result. Unknown fields are dropped, so a
newer card can send more without breaking, and nothing unchecked is stored.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
import re
from typing import Any

from .const import (
    COLOR_RE,
    ERR_INVALID_FORMAT,
    ERR_TOO_BIG,
    FMT,
    FMT_PLAIN,
    FMT_TINTED,
    MAX_ALARM_CONDITIONS,
    MAX_ALARM_ENTITIES,
    MAX_ALARM_NAMES,
    MAX_BYTES,
    MAX_LABEL_NAME_BYTES,
    MAX_NAME,
    MAX_PREFIX,
    MAX_RULES,
    MAX_SIZE,
    MAX_SLOTS,
    MAX_STATE_LENGTH,
    MAX_STATE_LIST,
    MAX_SUFFIX,
    MAX_TAPS,
    MIN_SIZE,
    MIN_TAP_SIZE,
    NUMBER_DOMAINS,
    SELECT_DOMAINS,
    SLUG_RE,
    TAP_DOMAINS,
)
from .evaluator import LOOKS, MARKS
from .packer import clean_name, pack_description, worst_case_bytes

_ENTITY_RE = re.compile(r"[a-z_]+\.[a-z0-9_]+\Z")
_ATTRIBUTE_RE = re.compile(r"[A-Za-z0-9_]{1,64}\Z")
_MAX_NUMBER = 1e300


class PublishError(Exception):
    """A publish request that is refused, with the contract's error code."""

    def __init__(self, code: str, message: str) -> None:
        """Initialize the error."""
        super().__init__(message)
        self.code = code
        self.message = message


def _bad(path: str, problem: str) -> PublishError:
    return PublishError(ERR_INVALID_FORMAT, f"{path}: {problem}")


def _object(value: Any, path: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise _bad(path, "must be an object")
    return value


def _list(value: Any, path: str, limit: int, code: str = ERR_INVALID_FORMAT) -> list:
    if not isinstance(value, list):
        raise _bad(path, "must be a list")
    if len(value) > limit:
        raise PublishError(code, f"{path}: {len(value)} items, at most {limit}")
    return value


def _integer(value: Any, path: str, low: int, high: int) -> int:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int):
        raise _bad(path, "must be a whole number")
    if not low <= value <= high:
        raise _bad(path, f"must be between {low} and {high}")
    return value


def _number(value: Any, path: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not -_MAX_NUMBER <= value <= _MAX_NUMBER
    ):
        raise _bad(path, "must be a number")
    return float(value)


def _boolean(value: Any, path: str) -> bool:
    if not isinstance(value, bool):
        raise _bad(path, "must be true or false")
    return value


_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def _text(value: Any, path: str, low: int, high: int) -> str:
    if not isinstance(value, str) or not low <= len(value) <= high:
        raise _bad(path, f"must be a text of {low}-{high} characters")
    try:
        value.encode()
    except UnicodeEncodeError:
        raise _bad(path, "is not valid Unicode text") from None
    return value


def _choice(value: Any, path: str, choices: tuple[Any, ...]) -> Any:
    # The type check keeps true from passing as 1.
    if not any(type(value) is type(item) and value == item for item in choices):
        raise _bad(path, f"must be one of {', '.join(map(str, choices))}")
    return value


def _entity(value: Any, path: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) > MAX_STATE_LENGTH
        or not _ENTITY_RE.match(value)
    ):
        raise _bad(path, "must be an entity id")
    return value


def _attribute(value: Any, path: str) -> str:
    if not isinstance(value, str) or not _ATTRIBUTE_RE.match(value):
        raise _bad(path, "must be an attribute name")
    return value


def _state(value: Any, path: str) -> str:
    return _text(value, path, 0, MAX_STATE_LENGTH)


def _states(value: Any, path: str) -> str | list[str]:
    if isinstance(value, list):
        if not value:
            raise _bad(path, "must not be empty")
        return [
            _state(item, f"{path}[{index}]")
            for index, item in enumerate(_list(value, path, MAX_STATE_LIST))
        ]
    return _state(value, path)


_WHEN_FIELDS: dict[str, Callable[[Any, str], Any]] = {
    "entity": _entity,
    "attribute": _attribute,
    "state": _states,
    "state_not": _states,
    "above": _number,
    "below": _number,
    "unavailable": _boolean,
}


def _when(value: Any, path: str) -> dict[str, Any]:
    data = _object(value, path)
    return {
        key: check(data[key], f"{path}.{key}")
        for key, check in _WHEN_FIELDS.items()
        if data.get(key) is not None
    }


def _rules(value: Any, path: str) -> list[dict[str, Any]]:
    result = []
    for index, item in enumerate(_list(value, path, MAX_RULES)):
        where = f"{path}[{index}]"
        rule = _object(item, where)
        when = rule.get("when")
        result.append(
            {
                "when": _when({} if when is None else when, f"{where}.when"),
                "look": _choice(rule.get("look"), f"{where}.look", LOOKS),
            }
        )
    return result


def _alarm_fields(data: Mapping[str, Any], path: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if data.get("alarm_when") is not None:
        conditions = []
        items = _list(data["alarm_when"], f"{path}.alarm_when", MAX_ALARM_CONDITIONS)
        for index, item in enumerate(items):
            where = f"{path}.alarm_when[{index}]"
            if not (when := _when(item, where)):
                # It would be a permanent alarm; the card refuses it too.
                raise _bad(where, "must not be empty")
            conditions.append(when)
        result["alarm_when"] = conditions
    if data.get("alarm_unavailable") is not None:
        result["alarm_unavailable"] = _boolean(
            data["alarm_unavailable"], f"{path}.alarm_unavailable"
        )
    return result


def _slot(value: Any, path: str) -> dict[str, Any]:
    data = _object(value, path)
    kind = _choice(data.get("k"), f"{path}.k", ("V", "M", "P", "F", "A"))
    slot: dict[str, Any] = {
        "k": kind,
        "x": _integer(data.get("x"), f"{path}.x", 0, MAX_SIZE),
        "y": _integer(data.get("y"), f"{path}.y", 0, MAX_SIZE),
    }

    def optional(key: str, check: Callable[..., Any], *args: Any) -> None:
        if data.get(key) is not None:
            slot[key] = check(data[key], f"{path}.{key}", *args)

    if kind in "VP":
        slot["w"] = _integer(data.get("w"), f"{path}.w", 1, MAX_SIZE)
    if kind in "VPF":
        slot["entity"] = _entity(data.get("entity"), f"{path}.entity")
    match kind:
        case "V":
            slot["size"] = _choice(data.get("size"), f"{path}.size", (0, 1, 2))
            slot["align"] = _choice(data.get("align"), f"{path}.align", ("l", "c", "r"))
            optional("attribute", _attribute)
            optional("precision", _integer, 0, 6)
            optional("prefix", _text, 0, MAX_PREFIX)
            optional("suffix", _text, 0, MAX_SUFFIX)
            optional("rules", _rules)
            optional("trend", _boolean)
        case "M":
            optional("entity", _entity)
            optional("rules", _rules)
            if data.get("manual") is not None:
                where = f"{path}.manual"
                manual = _object(data["manual"], where)
                # The card's normalized form may be an object without an entity.
                if manual.get("entity") is not None:
                    slot["manual"] = {
                        "entity": _entity(manual["entity"], f"{where}.entity")
                    }
            if data.get("alarm") is not None:
                where = f"{path}.alarm"
                alarm = _object(data["alarm"], where)
                slot["alarm"] = {
                    "entity": _entity(alarm.get("entity"), f"{where}.entity"),
                    **_alarm_fields(alarm, where),
                }
        case "P":
            where = f"{path}.position"
            position = _object(data.get("position"), where)
            slot["position"] = {
                "min": _number(position.get("min"), f"{where}.min"),
                "max": _number(position.get("max"), f"{where}.max"),
            }
            if position.get("attribute") is not None:
                slot["position"]["attribute"] = _attribute(
                    position["attribute"], f"{where}.attribute"
                )
        case "F":
            slot["dir"] = _choice(data.get("dir"), f"{path}.dir", ("n", "e", "s", "w"))
        case "A":
            where = f"{path}.entities"
            slot["entities"] = [
                _entity(item, f"{where}[{index}]")
                for index, item in enumerate(
                    _list(data.get("entities"), where, MAX_ALARM_ENTITIES)
                )
            ]
            slot.update(_alarm_fields(data, path))
            if data.get("names") is not None:
                where = f"{path}.names"
                raw_names = _list(data["names"], where, MAX_ALARM_NAMES)
                slot["names"] = [
                    clean_name(
                        _text(item, f"{where}[{idx}]", 0, 120),
                        MAX_LABEL_NAME_BYTES,
                        alarm=True,
                    )
                    for idx, item in enumerate(raw_names)
                ]
    return slot


def _tap(value: Any, path: str) -> dict[str, Any]:
    data = _object(value, path)
    entity = _entity(data.get("entity"), f"{path}.entity")
    kind = "toggle"
    if data.get("kind") is not None:
        kind = _choice(data.get("kind"), f"{path}.kind", ("toggle", "select", "number"))
    if kind == "select":
        allowed = SELECT_DOMAINS
    elif kind == "number":
        allowed = NUMBER_DOMAINS
    else:
        allowed = TAP_DOMAINS
    if entity.split(".", 1)[0] not in allowed:
        raise _bad(f"{path}.entity", f"must be one of {', '.join(allowed)}")
    tap: dict[str, Any] = {
        "x": _integer(data.get("x"), f"{path}.x", 0, MAX_SIZE),
        "y": _integer(data.get("y"), f"{path}.y", 0, MAX_SIZE),
        "w": _integer(data.get("w"), f"{path}.w", MIN_TAP_SIZE, MAX_SIZE),
        "h": _integer(data.get("h"), f"{path}.h", MIN_TAP_SIZE, MAX_SIZE),
        "entity": entity,
        "confirm": _boolean(data.get("confirm"), f"{path}.confirm"),
    }
    if kind in ("select", "number"):
        tap["kind"] = kind
    if data.get("name") is not None:
        tap["name"] = clean_name(
            _text(data["name"], f"{path}.name", 0, 120), MAX_LABEL_NAME_BYTES
        )
    return tap


def _colors(value: Any) -> dict[str, dict[str, str]]:
    data = _object(value, "colors")
    result: dict[str, dict[str, str]] = {}
    for look in ("dark", "light"):
        given = _object(data.get(look), f"colors.{look}")
        result[look] = {}
        for look_name, mark in MARKS.items():
            if not look_name:
                continue
            color = given.get(mark)
            if not isinstance(color, str) or not COLOR_RE.match(color):
                raise _bad(f"colors.{look}.{mark}", "must be a color like #rrggbb")
            result[look][mark] = color
    return result


def validate_slug(value: Any) -> str:
    """Return a valid slug."""
    if not isinstance(value, str) or not SLUG_RE.match(value):
        raise _bad("slug", "must be 1-24 characters of a-z, 0-9 and _")
    return value


def validate_schematic(data: Mapping[str, Any]) -> dict[str, Any]:
    """Return the checked description of a schematic, without the pictures."""
    fmt = _choice(data.get("fmt"), "fmt", (FMT_PLAIN, FMT_TINTED, FMT))
    result: dict[str, Any] = {
        "fmt": fmt,
        "slug": validate_slug(data.get("slug")),
        # Control characters take six bytes each in the display's data. They are
        # replaced, not refused: a stored schematic may have them.
        "name": _CONTROL_RE.sub(" ", _text(data.get("name"), "name", 1, MAX_NAME)),
        "width": _integer(data.get("width"), "width", MIN_SIZE, MAX_SIZE),
        "height": _integer(data.get("height"), "height", MIN_SIZE, MAX_SIZE),
        "decimal": _choice(data.get("decimal"), "decimal", (",", ".")),
    }
    if not result["name"].strip():
        raise _bad("name", "must not be blank")
    slots = _list(data.get("slots"), "slots", MAX_SLOTS, ERR_TOO_BIG)
    taps = _list(data.get("taps"), "taps", MAX_TAPS, ERR_TOO_BIG)
    result["slots"] = [_slot(item, f"slots[{i}]") for i, item in enumerate(slots)]
    result["taps"] = [_tap(item, f"taps[{i}]") for i, item in enumerate(taps)]
    # Present only in a schematic with state colours; then its pictures must come too.
    if fmt >= FMT_TINTED and data.get("colors") is not None:
        result["colors"] = _colors(data["colors"])
    if (size := schematic_bytes(result)) > MAX_BYTES:
        raise PublishError(
            ERR_TOO_BIG,
            f"slots, taps: the schematic can need {size} bytes on the display, "
            f"at most {MAX_BYTES}; use fewer live elements",
        )
    return result


def schematic_description(schematic: Mapping[str, Any]) -> str:
    """Return the packed description of a checked schematic."""
    return pack_description(
        schematic["width"],
        schematic["height"],
        schematic["slots"],
        schematic["taps"],
        fmt=schematic.get("fmt", FMT_PLAIN),
    )


def schematic_bytes(schematic: Mapping[str, Any]) -> int:
    """Return the worst-case attribute size of a checked schematic."""
    return worst_case_bytes(
        schematic_description(schematic),
        schematic["slots"],
        "colors" in schematic,
        fmt=schematic.get("fmt", FMT_PLAIN),
        taps=schematic["taps"],
    )
