"""Packing of a schematic into entity attributes: pure functions, no HA imports.

The grammar is in docs/DISPLAY.md, section 5.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import json
import re
from typing import Any

from .const import (
    CHUNK_BYTES,
    FMT,
    FMT_PLAIN,
    FMT_TINTED,
    MAX_ALARM_NAMES,
    MAX_LABEL_NAME_BYTES,
    MAX_LIVE_BYTES,
    MAX_TEXT_BYTES,
)

_BASE36 = "0123456789abcdefghijklmnopqrstuvwxyz"
# Control characters, lone surrogates (they cannot be encoded as UTF-8) and the
# separator itself.
_UNSAFE_RE = re.compile("[\\x00-\\x1f\\x7f-\\x9f\\ud800-\\udfff|]")
_UNSAFE_ALARM_NAME_RE = re.compile("[\\x00-\\x1f\\x7f-\\x9f\\ud800-\\udfff|;]")
_ELLIPSIS = "…"


def clean_name(
    text: str, max_bytes: int = MAX_LABEL_NAME_BYTES, alarm: bool = False
) -> str:
    """Clean a short UTF-8 name for tn/an and trim on character boundaries to max_bytes."""
    pat = _UNSAFE_ALARM_NAME_RE if alarm else _UNSAFE_RE
    cleaned = pat.sub(" ", text).strip()
    if len(cleaned.encode()) <= max_bytes:
        return cleaned
    out: list[str] = []
    size = 0
    for ch in cleaned:
        ch_len = len(ch.encode())
        if size + ch_len > max_bytes:
            break
        out.append(ch)
        size += ch_len
    return "".join(out).rstrip()


def base36(value: int) -> str:
    """Return a two-digit base36 number."""
    if not 0 <= value < 1296:
        raise ValueError(f"{value} does not fit in two base36 digits")
    return _BASE36[value // 36] + _BASE36[value % 36]


def pack_description(
    width: int,
    height: int,
    slots: Iterable[Mapping[str, Any]],
    taps: Iterable[Mapping[str, Any]],
    fmt: int = FMT_PLAIN,
) -> str:
    """Return the description string "d"."""
    is_v3 = fmt >= FMT
    parts = ["2" if is_v3 else "1", base36(width), base36(height)]
    for slot in slots:
        kind = slot["k"]
        parts += [kind, base36(slot["x"]), base36(slot["y"])]
        if kind == "V":
            parts += [base36(slot["w"]), str(slot["size"]), slot["align"]]
            if is_v3:
                parts.append("1" if slot.get("trend") else "0")
        elif kind == "P":
            parts.append(base36(slot["w"]))
        elif kind == "F":
            parts.append(slot["dir"])
    for tap in taps:
        parts.append("T")
        parts += [base36(tap[key]) for key in ("x", "y", "w", "h")]
        if tap.get("kind") == "number":
            parts.append("3")
        elif tap.get("kind") == "select":
            parts.append("2")
        else:
            parts.append("1" if tap["confirm"] else "0")
    return "".join(parts)


def clean_text(text: str) -> str:
    """Make a text safe for "v" and shorten it to the byte limit."""
    text = _UNSAFE_RE.sub(" ", text)
    data = text.encode()
    if len(data) <= MAX_TEXT_BYTES:
        return text
    room = MAX_TEXT_BYTES - len(_ELLIPSIS.encode())
    return data[:room].decode(errors="ignore") + _ELLIPSIS


def _json_length(text: str) -> int:
    """Return the bytes of a cleaned text in JSON, without the quotes around it."""
    return len(text.encode()) + text.count('"') + text.count("\\")


def shorten_for_json(text: str) -> str:
    """Shorten a cleaned text to the byte limit, counted as JSON."""
    if _json_length(text) <= MAX_TEXT_BYTES:
        return text
    while _json_length(text) > MAX_TEXT_BYTES - len(_ELLIPSIS.encode()):
        text = text[:-1]
    return text + _ELLIPSIS


def split_chunks(text: str, limit: int = CHUNK_BYTES) -> list[str]:
    """Split a text into chunks of at most limit bytes, never inside a character."""
    chunks: list[str] = []
    data = text.encode()
    start = 0
    while start < len(data):
        end = min(start + limit, len(data))
        # 0b10xxxxxx is the inside of a character.
        while end < len(data) and data[end] & 0xC0 == 0x80:
            end -= 1
        chunks.append(data[start:end].decode())
        start = end
    return chunks


def build_attributes(
    rev: str,
    alt: str,
    description: str,
    texts: Sequence[str],
    marks: Sequence[str],
    picture: str | None = None,
    *,
    fmt: int | None = None,
    trends: Sequence[str] | None = None,
    tap_names: Sequence[str] | None = None,
    alarm_names: Sequence[Sequence[str]] | None = None,
    active_alarms: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Return the attributes of the main entity.

    picture is the version of the tinted picture, None without state colours.

    Quotes and backslashes take two bytes in JSON, which the byte budget does not
    count. If they make the attributes too large, the texts are shortened by their
    size in JSON, so that Tessera never has to cut a list.
    """
    eff_fmt = (FMT_PLAIN if picture is None else FMT_TINTED) if fmt is None else fmt
    # fmt 2 promises the version of a tinted picture; without colours it is fmt 1.
    if eff_fmt == FMT_TINTED and picture is None:
        eff_fmt = FMT_PLAIN
    attributes: dict[str, Any] = {
        "fmt": eff_fmt,
        "rev": rev,
        **({} if picture is None else {"p": picture}),
        "n": len(marks),
        "alt": alt if len(alt.encode()) <= CHUNK_BYTES else "",
        "d": split_chunks(description),
        "v": split_chunks("|".join(texts)),
        "s": split_chunks("".join(marks)),
    }
    if eff_fmt >= FMT:
        if trends is not None and any(ch != "." for ch in trends):
            attributes["t"] = split_chunks("".join(trends))
        if tap_names is not None and any(tap_names):
            attributes["tn"] = split_chunks("|".join(clean_name(n) for n in tap_names))
        if alarm_names is not None and any(group for group in alarm_names):
            packed_an = ";".join(
                "|".join(clean_name(n, alarm=True) for n in group[:MAX_ALARM_NAMES])
                for group in alarm_names
            )
            attributes["an"] = split_chunks(packed_an)
            if active_alarms is not None:
                attributes["a"] = split_chunks("|".join(active_alarms))
    if attribute_bytes(attributes) > MAX_LIVE_BYTES:
        attributes["v"] = split_chunks("|".join(map(shorten_for_json, texts)))
    return attributes


def attribute_bytes(attributes: Mapping[str, Any]) -> int:
    """Return the size of the attributes as compact UTF-8 JSON."""
    return len(
        json.dumps(attributes, ensure_ascii=False, separators=(",", ":")).encode()
    )


def worst_case_bytes(
    description: str,
    slots: Sequence[Mapping[str, Any]],
    tinted: bool = False,
    *,
    fmt: int = FMT_PLAIN,
    taps: Sequence[Mapping[str, Any]] = (),
) -> int:
    """Return the size of the attributes when every value has the longest text.

    The card uses the same formula, so it never sends what would be refused here.
    Multi-byte characters can leave a chunk up to 3 bytes short and so add a chunk
    or two; MAX_LIVE_BYTES leaves room for that.
    """
    longest = {"V": "x" * MAX_TEXT_BYTES, "P": "100", "A": "100"}
    texts = [longest.get(slot["k"], "") for slot in slots]
    trends: list[str] | None = None
    tap_names: list[str] | None = None
    alarm_names: list[list[str]] | None = None
    active_alarms: list[str] | None = None
    if fmt >= FMT:
        if any(slot["k"] == "V" and slot.get("trend") for slot in slots):
            trends = [
                "+" if slot["k"] == "V" and slot.get("trend") else "." for slot in slots
            ]
        if any(tap.get("name") for tap in taps):
            tap_names = [clean_name(str(tap.get("name") or "")) for tap in taps]
        bells = [slot for slot in slots if slot["k"] == "A"]
        if any(b.get("names") for b in bells):
            alarm_names = [
                [
                    clean_name(str(n), alarm=True)
                    for n in (b.get("names") or [])[:MAX_ALARM_NAMES]
                ]
                for b in bells
            ]
            active_alarms = [
                "".join(_BASE36[i] for i in range(len(group))) for group in alarm_names
            ]
    return attribute_bytes(
        build_attributes(
            "0" * 8,
            "x" * CHUNK_BYTES,
            description,
            texts,
            ["-"] * len(slots),
            "0" * 8 if tinted else None,
            fmt=fmt if fmt >= FMT else (FMT_TINTED if tinted else FMT_PLAIN),
            trends=trends,
            tap_names=tap_names,
            alarm_names=alarm_names,
            active_alarms=active_alarms,
        )
    )
