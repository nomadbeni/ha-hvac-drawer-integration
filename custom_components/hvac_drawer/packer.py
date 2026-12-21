"""Packing of a schematic into entity attributes: pure functions, no HA imports.

The grammar is in docs/DISPLAY.md, section 5.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import json
import re
from typing import Any

from .const import CHUNK_BYTES, FMT, FMT_PLAIN, MAX_LIVE_BYTES, MAX_TEXT_BYTES

_BASE36 = "0123456789abcdefghijklmnopqrstuvwxyz"
# Control characters, lone surrogates (they cannot be encoded as UTF-8) and the
# separator itself.
_UNSAFE_RE = re.compile("[\\x00-\\x1f\\x7f-\\x9f\\ud800-\\udfff|]")
_ELLIPSIS = "…"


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
) -> str:
    """Return the description string "d"."""
    parts = ["1", base36(width), base36(height)]
    for slot in slots:
        kind = slot["k"]
        parts += [kind, base36(slot["x"]), base36(slot["y"])]
        if kind == "V":
            parts += [base36(slot["w"]), str(slot["size"]), slot["align"]]
        elif kind == "P":
            parts.append(base36(slot["w"]))
        elif kind == "F":
            parts.append(slot["dir"])
    for tap in taps:
        parts.append("T")
        parts += [base36(tap[key]) for key in ("x", "y", "w", "h")]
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
) -> dict[str, Any]:
    """Return the attributes of the main entity.

    picture is the version of the tinted picture, None without state colours.

    Quotes and backslashes take two bytes in JSON, which the byte budget does not
    count. If they make the attributes too large, the texts are shortened by their
    size in JSON, so that Tessera never has to cut a list.
    """
    attributes = {
        "fmt": FMT_PLAIN if picture is None else FMT,
        "rev": rev,
        **({} if picture is None else {"p": picture}),
        "n": len(marks),
        "alt": alt if len(alt.encode()) <= CHUNK_BYTES else "",
        "d": split_chunks(description),
        "v": split_chunks("|".join(texts)),
        "s": split_chunks("".join(marks)),
    }
    if attribute_bytes(attributes) > MAX_LIVE_BYTES:
        attributes["v"] = split_chunks("|".join(map(shorten_for_json, texts)))
    return attributes


def attribute_bytes(attributes: Mapping[str, Any]) -> int:
    """Return the size of the attributes as compact UTF-8 JSON."""
    return len(
        json.dumps(attributes, ensure_ascii=False, separators=(",", ":")).encode()
    )


def worst_case_bytes(
    description: str, slots: Sequence[Mapping[str, Any]], tinted: bool = False
) -> int:
    """Return the size of the attributes when every value has the longest text.

    The card uses the same formula, so it never sends what would be refused here.
    Multi-byte characters can leave a chunk up to 3 bytes short and so add a chunk
    or two; MAX_LIVE_BYTES leaves room for that.
    """
    longest = {"V": "x" * MAX_TEXT_BYTES, "P": "100", "A": "100"}
    texts = [longest.get(slot["k"], "") for slot in slots]
    return attribute_bytes(
        build_attributes(
            "0" * 8,
            "x" * CHUNK_BYTES,
            description,
            texts,
            ["-"] * len(slots),
            "0" * 8 if tinted else None,
        )
    )
