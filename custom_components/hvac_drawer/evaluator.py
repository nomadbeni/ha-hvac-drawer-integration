"""State evaluation for the display: pure functions, no Home Assistant imports.

This is a port of the card's src/rules.js, src/alarms.js, src/format.js and the
toNumber() of src/util.js, so a schematic looks the same on the display as in the
dashboard. Where JavaScript and Python differ (numbers, String(value), rounding),
the JavaScript behaviour is reproduced on purpose.

States are plain dicts, as the card gets them in JSON:
{"entity_id": ..., "state": ..., "attributes": {...}}.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import ROUND_HALF_UP, Decimal, localcontext
import json
import math
import re
from typing import Any

type StateMap = Mapping[str, Mapping[str, Any]]

LOOKS = (
    "running",
    "stopped",
    "fault",
    "warning",
    "manual",
    "unavailable",
    "open",
    "closed",
    "heating",
    "cooling",
    "defrost",
    "idle",
    "off",
)
MARKS = {
    None: "-",
    "running": "r",
    "stopped": "x",
    "fault": "f",
    "warning": "w",
    "manual": "m",
    "unavailable": "u",
    "heating": "h",
    "cooling": "c",
    "defrost": "d",
    "idle": "i",
    "off": "0",
    "open": "o",
    "closed": "z",
}
PROBLEM_CLASSES = ("problem", "safety", "smoke", "gas", "moisture", "heat")
FLOW_STATES = ("on", "open", "opening")

# What JavaScript's trim() removes (differs from str.strip()).
_JS_SPACE = (
    "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007"
    "\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)
_DECIMAL_RE = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z")
_RADIX_RE = re.compile(r"0(?:[xX][0-9a-fA-F]+|[oO][0-7]+|[bB][01]+)\Z")
# The card gives only plain decimals the chosen decimal sign.
_PLAIN_DECIMAL_RE = re.compile(r"-?[0-9]+\.[0-9]+\Z")
_INDEX_KEY_RE = re.compile(r"(?:0|[1-9][0-9]{0,9})\Z")


def to_number(value: Any) -> float | None:
    """Return a finite number or None, like the card's toNumber()."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        try:
            number = float(value)
        except OverflowError:
            return None
        return number if math.isfinite(number) else None
    if isinstance(value, str):
        text = value.strip(_JS_SPACE)
        if not text or len(text) > 40:
            return None
        if _DECIMAL_RE.match(text):
            number = float(text)
        elif _RADIX_RE.match(text):
            number = float(int(text, 0))
        else:
            return None
        return number if math.isfinite(number) else None
    return None


def _number_string(value: float) -> str:
    """Return String(number) as JavaScript writes it."""
    try:
        number = float(value)
    except OverflowError:
        return "Infinity" if value > 0 else "-Infinity"
    if math.isnan(number):
        return "NaN"
    if math.isinf(number):
        return "Infinity" if number > 0 else "-Infinity"
    if number == 0:
        return "0"
    # repr() gives the same shortest digits as JavaScript, only the layout differs.
    sign, digit_tuple, exponent = Decimal(repr(number)).as_tuple()
    digits = "".join(map(str, digit_tuple))
    stripped = digits.rstrip("0")
    point = len(digits) + int(exponent)
    digits = stripped
    count = len(digits)
    if count <= point <= 21:
        text = digits + "0" * (point - count)
    elif 0 < point <= 21:
        text = f"{digits[:point]}.{digits[point:]}"
    elif -6 < point <= 0:
        text = f"0.{'0' * -point}{digits}"
    else:
        power = point - 1
        mantissa = digits if count == 1 else f"{digits[0]}.{digits[1:]}"
        text = f"{mantissa}e{'+' if power > 0 else '-'}{abs(power)}"
    return f"-{text}" if sign else text


def js_string(value: Any) -> str:
    """Return String(value) as JavaScript would for JSON-like data."""
    if isinstance(value, str):
        return value
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return _number_string(value)
    if isinstance(value, list | tuple):
        return ",".join("" if item is None else js_string(item) for item in value)
    return "[object Object]"


def _stringify(value: Any) -> str:
    """Return JSON.stringify(value) for JSON-like data."""
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list | tuple):
        return f"[{','.join(_stringify(item) for item in value)}]"
    if isinstance(value, Mapping):
        # JavaScript objects list array-index keys first, in numeric order.
        keys = sorted(
            value,
            key=lambda k: (
                (0, int(k)) if _INDEX_KEY_RE.match(k) and int(k) < 2**32 - 1 else (1, 0)
            ),
        )
        items = (
            f"{json.dumps(k, ensure_ascii=False)}:{_stringify(value[k])}" for k in keys
        )
        return f"{{{','.join(items)}}}"
    if isinstance(value, float) and not math.isfinite(value):
        return "null"
    return js_string(value)


def _attributes(state: Mapping[str, Any]) -> Mapping[str, Any]:
    attributes = state.get("attributes")
    return attributes if isinstance(attributes, Mapping) else {}


def _domain(entity_id: str | None) -> str:
    return entity_id.split(".", 1)[0] if entity_id else ""


def is_unavailable(state: Mapping[str, Any] | None) -> bool:
    """Return whether there is no usable state."""
    return state is None or state.get("state") in ("unavailable", "unknown")


def _matches_any(expected: Any, text: str) -> bool:
    items = expected if isinstance(expected, list) else [expected]
    return any(js_string(item) == text for item in items)


def match_when(
    when: Mapping[str, Any] | None, entity_id: str | None, states: StateMap
) -> bool:
    """Evaluate one condition (matchWhen in src/rules.js)."""
    if not when:
        return True
    state = states.get(when.get("entity") or entity_id or "")
    if "unavailable" in when and is_unavailable(state) is not when["unavailable"]:
        return False
    if not any(key in when for key in ("state", "state_not", "above", "below")):
        return True
    if state is None:
        return False
    if attribute := when.get("attribute"):
        value = _attributes(state).get(attribute)
    else:
        value = state.get("state")
    if value is None:
        return False
    # A real boolean matches its word and the state Home Assistant would show.
    if isinstance(value, bool):
        texts = ("true", "on") if value else ("false", "off")
    else:
        texts = (js_string(value),)
    if "state" in when and not any(_matches_any(when["state"], t) for t in texts):
        return False
    if "state_not" in when and any(_matches_any(when["state_not"], t) for t in texts):
        return False
    if "above" in when or "below" in when:
        number = to_number(value)
        if number is None:
            return False
        if "above" in when and not number > when["above"]:
            return False
        if "below" in when and not number < when["below"]:
            return False
    return True


def resolve_look(
    rules: Iterable[Mapping[str, Any]] | None, entity_id: str | None, states: StateMap
) -> str | None:
    """Return the look of the first matching rule."""
    for rule in rules or ():
        if match_when(rule.get("when"), entity_id, states):
            return rule["look"]
    return None


def default_look(state: Mapping[str, Any] | None, entity_id: str | None) -> str | None:
    """Return the look an entity has without rules (defaultLook in src/rules.js)."""
    if state is None or is_unavailable(state):
        return "unavailable"
    domain = _domain(state.get("entity_id") or entity_id)
    attributes = _attributes(state)
    value = state.get("state")
    on_off = {"on": "running", "off": "stopped"}.get(value)
    match domain:
        case "switch" | "input_boolean" | "fan" | "light":
            return on_off
        case "binary_sensor":
            if attributes.get("device_class") in PROBLEM_CLASSES:
                return "fault" if value == "on" else None
            return on_off
        case "valve" | "cover":
            if value in ("open", "opening"):
                return "open"
            return "closed" if value in ("closed", "closing") else None
        case "climate":
            action = attributes.get("hvac_action")
            if action in ("heating", "cooling", "idle", "off"):
                return action
            if action == "defrosting":
                return "defrost"
            return "off" if value == "off" else None
        case "water_heater":
            return "off" if value == "off" else "idle"
    return None


def alarm_active(
    entity_id: str | None, states: StateMap, condition: Mapping[str, Any]
) -> bool:
    """Return whether an entity is in alarm (alarmActive in src/alarms.js)."""
    if not entity_id:
        return False
    state = states.get(entity_id)
    conditions = condition.get("alarm_when") or []
    if state is None or is_unavailable(state):
        if condition.get("alarm_unavailable"):
            return True
        # Only conditions that ask for unavailability apply to an outage.
        return any(
            when.get("unavailable") is True and match_when(when, entity_id, states)
            for when in conditions
        )
    if conditions:
        return any(match_when(when, entity_id, states) for when in conditions)
    return (
        _domain(state.get("entity_id") or entity_id) == "binary_sensor"
        and _attributes(state).get("device_class") in PROBLEM_CLASSES
        and state.get("state") == "on"
    )


def format_number(value: float, precision: float, decimal: str) -> str:
    """Return a number with fixed decimals, without thousands separators.

    Intl.NumberFormat rounds the shortest decimal form of the number half away
    from zero; Python's own formatting rounds the binary value half to even.
    """
    digits = min(6, max(0, math.floor(precision + 0.5)))
    with localcontext() as context:
        context.prec = 400
        rounded = Decimal(repr(float(value))).quantize(
            Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP
        )
        return f"{rounded:f}".replace(".", decimal)


def format_value(
    slot: Mapping[str, Any], state: Mapping[str, Any] | None, decimal: str
) -> str:
    """Return the text of a value slot (formatLabel in src/format.js)."""
    if state is None:
        return "?"
    if is_unavailable(state):
        return "—"
    attributes = _attributes(state)
    attribute = slot.get("attribute")
    raw = attributes.get(attribute) if attribute else state.get("state")
    precision = slot.get("precision")
    suffix = slot.get("suffix")
    unit = attributes.get("unit_of_measurement")
    if suffix is not None or attribute:
        unit = suffix
    if precision is not None and (number := to_number(raw)) is not None:
        text = format_number(number, precision, decimal)
    elif raw is None:
        text = "?"
    else:
        text = _stringify(raw) if isinstance(raw, list | Mapping) else js_string(raw)
        if _PLAIN_DECIMAL_RE.match(text):
            text = text.replace(".", decimal)
    # In JavaScript an empty list or object is true.
    if unit or isinstance(unit, list | Mapping):
        text = f"{text} {js_string(unit)}"
    return f"{slot.get('prefix') or ''}{text}"


def valve_position(slot: Mapping[str, Any], states: StateMap) -> float | None:
    """Return a valve position as 0..1 (computeSymbolView in src/rules.js)."""
    entity = slot["entity"]
    state = states.get(entity)
    if state is None or is_unavailable(state):
        return None
    position = slot["position"]
    attribute = position.get("attribute")
    if not attribute and _domain(entity) in ("valve", "cover"):
        attribute = "current_position"
    number = to_number(
        _attributes(state).get(attribute) if attribute else state.get("state")
    )
    low, high = position["min"], position["max"]
    if number is None or high == low:
        return None
    return min(1.0, max(0.0, (number - low) / (high - low)))


def evaluate_slot(
    slot: Mapping[str, Any], states: StateMap, decimal: str
) -> tuple[str, str]:
    """Return (text, mark) of one slot."""
    entity = slot.get("entity")
    state = states.get(entity) if entity else None
    unavailable = entity is not None and is_unavailable(state)
    look: str | None
    match slot["k"]:
        case "V":
            if unavailable:
                look = "unavailable"
            else:
                look = resolve_look(slot.get("rules"), entity, states)
            return format_value(slot, state, decimal), MARKS[look]
        case "M":
            alarm = slot.get("alarm")
            manual = states.get((slot.get("manual") or {}).get("entity") or "")
            if alarm and alarm_active(alarm["entity"], states, alarm):
                look = "fault"
            elif unavailable:
                look = "unavailable"
            elif manual is not None and manual.get("state") == "on":
                look = "manual"
            else:
                look = resolve_look(slot.get("rules"), entity, states)
                if look is None and state is not None:
                    look = default_look(state, entity)
            return "", MARKS[look]
        case "P":
            share = valve_position(slot, states)
            text = "" if share is None else str(math.floor(share * 100 + 0.5))
            return text, "u" if unavailable else "-"
        case "F":
            if unavailable or state is None:
                return "", "u"
            number = to_number(state.get("state"))
            flowing = state.get("state") in FLOW_STATES or (
                number is not None and number > 0
            )
            return "", "r" if flowing else "x"
        case "A":
            count = sum(alarm_active(item, states, slot) for item in slot["entities"])
            return str(count), "f" if count else "-"
    raise ValueError(f"unknown slot kind {slot['k']!r}")


def evaluate_body(slot: Mapping[str, Any], states: StateMap) -> str:
    """Return the state character that colours the symbol of an "M" slot.

    As on the card, manual operation is only a sign and does not colour it.
    """
    return evaluate_slot({**slot, "manual": None}, states, ".")[1]


def slot_entities(slot: Mapping[str, Any]) -> set[str]:
    """Return every entity a slot depends on."""
    found: set[str | None] = {slot.get("entity"), *slot.get("entities", ())}
    conditions = [rule.get("when") for rule in slot.get("rules") or ()]
    conditions.extend(slot.get("alarm_when") or ())
    if manual := slot.get("manual"):
        found.add(manual["entity"])
    if alarm := slot.get("alarm"):
        found.add(alarm["entity"])
        conditions.extend(alarm.get("alarm_when") or ())
    found.update(when.get("entity") for when in conditions if when)
    return {entity for entity in found if entity}


def trend_threshold(slot: Mapping[str, Any]) -> float:
    """Return the minimum change needed to show a rising/falling trend mark."""
    precision = slot.get("precision")
    if (
        isinstance(precision, int)
        and not isinstance(precision, bool)
        and 0 <= precision <= 6
    ):
        return float(10 ** (-precision))
    return 0.1


def prune_samples(
    samples: Iterable[tuple[float, float | None]], cutoff: float
) -> list[tuple[float, float | None]]:
    """Drop what no longer matters for a window that starts at cutoff.

    The samples are changes in time order, None means not available. The last one
    at or before cutoff stays: it is the value at the start of the window.
    """
    kept = list(samples)
    first = 0
    while first + 1 < len(kept) and kept[first + 1][0] <= cutoff:
        first += 1
    return kept[first:]


def compute_trend(
    samples: Iterable[tuple[float, float | None]],
    now_ts: float,
    slot: Mapping[str, Any],
    window_s: float = 600.0,
) -> str:
    """Return '+', '-', '=' or '.' for the change within the last window_s.

    '.' while there is no value now, or only one value that does not reach back to
    the start of the window.
    """
    cutoff = now_ts - window_s
    kept = prune_samples(samples, cutoff)
    if not kept or kept[-1][1] is None:
        return "."
    values = [value for _, value in kept if value is not None]
    held_at_start = kept[0][0] <= cutoff and kept[0][1] is not None
    if not held_at_start and len(values) < 2:
        return "."
    delta = values[-1] - values[0]
    thresh = trend_threshold(slot)
    if delta >= thresh - 1e-12:
        return "+"
    if delta <= -thresh + 1e-12:
        return "-"
    return "="


def evaluate_alarm_indices(
    slot: Mapping[str, Any], states: StateMap, max_names: int = 12
) -> str:
    """Return base36 indices (0..b) of active entities in the first max_names entries."""
    base36 = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = []
    for idx, item in enumerate(slot.get("entities", ())[:max_names]):
        if alarm_active(item, states, slot):
            out.append(base36[idx])
    return "".join(out)


def downsample_history(
    points: list[tuple[float, float | None]],
    max_points: int = 60,
    precision: int | None = None,
    start_ts: float | None = None,
    end_ts: float | None = None,
) -> list[float | None]:
    """Bucket (timestamp, value) points evenly across [start_ts, end_ts].

    An empty bucket holds the last value; after a None point (not available) it is
    None until the next value.
    """
    if not points:
        return []
    digits = precision if isinstance(precision, int) and 0 <= precision <= 6 else 1
    ordered = sorted(points, key=lambda p: p[0])
    start = ordered[0][0] if start_ts is None else start_ts
    end = ordered[-1][0] if end_ts is None else end_ts
    span = max(1e-6, end - start)
    buckets: list[list[float]] = [[] for _ in range(max_points)]
    # Bucket index -> what is in force after its last point.
    closing: dict[int, float | None] = {}
    last: float | None = None
    for t, v in ordered:
        if t < start:
            last = v
            continue
        if t > end:
            continue
        idx = min(max_points - 1, max(0, int(((t - start) / span) * max_points)))
        closing[idx] = v
        if v is not None:
            buckets[idx].append(v)
    out: list[float | None] = []
    for idx, b in enumerate(buckets):
        last = closing.get(idx, last)
        value = sum(b) / len(b) if b else last
        out.append(None if value is None else round(value, digits))
    return out
