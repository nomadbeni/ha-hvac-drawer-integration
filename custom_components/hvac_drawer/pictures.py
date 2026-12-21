"""Checking, re-encoding and storing the pictures. Blocking: run in the executor."""

from __future__ import annotations

import base64
import binascii
from collections.abc import Iterable, Mapping
from contextlib import suppress
import hashlib
import io
import json
import os
from pathlib import Path
import re
import struct
import tempfile
from typing import Any
import zlib

from PIL import Image, ImageChops

from .const import (
    ERR_BAD_PICTURE,
    ERR_TOO_BIG,
    MAX_PICTURE_BYTES,
    MAX_SIZE,
    MAX_TINT_BYTES,
    REV_RE,
    SLUG_RE,
)
from .validation import PublishError

VARIANTS = ("dark", "light")
# The state colours (docs/DISPLAY.md): the pictures with a black state colour, and
# where and how strongly the state colour shows.
TINTS = ("tint_dark", "tint_light", "tint_mask")
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_PNG_MODES = ("1", "L", "LA", "P", "RGB", "RGBA")
# Our own limit before Pillow decodes anything, whatever size the caller expects.
# Image.MAX_IMAGE_PIXELS is global for all of Home Assistant, so it stays as it is.
MAX_PIXELS = MAX_SIZE * MAX_SIZE
# A fixed level without optimize: the work per picture stays predictable.
_COMPRESS_LEVEL = 6
_FILE_RE = re.compile(
    r"([a-z0-9_]{1,24})-[0-9a-f]{8}-(?:dark|light|tint_dark|tint_light|tint_mask)\.png\Z"
)


def _check_chunks(data: bytes, field: str) -> None:
    """Walk the chunk headers: a complete PNG with a single frame."""
    position = len(_PNG_MAGIC)
    while position + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, position)
        if kind == b"acTL":
            raise PublishError(ERR_BAD_PICTURE, f"{field}: animated PNG")
        position += 12 + length
        if kind == b"IEND":
            if position == len(data):
                return
            break
    raise PublishError(ERR_BAD_PICTURE, f"{field}: damaged PNG")


def _reencode(
    encoded: Any, field: str, size: tuple[int, int], limit: int = MAX_PICTURE_BYTES
) -> bytes:
    if not isinstance(encoded, str):
        raise PublishError(ERR_BAD_PICTURE, f"{field}: must be a base64 text")
    # Checked on the text first, so an oversized picture is never decoded.
    if len(encoded) > (limit + 2) // 3 * 4:
        raise PublishError(ERR_TOO_BIG, f"{field}: over {limit} bytes")
    try:
        data = base64.b64decode(encoded, validate=True)
    except binascii.Error, ValueError:
        raise PublishError(ERR_BAD_PICTURE, f"{field}: invalid base64") from None
    if len(data) > limit:
        raise PublishError(ERR_TOO_BIG, f"{field}: over {limit} bytes")
    if len(data) < 33 or data[:16] != _PNG_MAGIC + b"\x00\x00\x00\rIHDR":
        raise PublishError(ERR_BAD_PICTURE, f"{field}: not a PNG")
    # The size comes from the header before anything is decompressed.
    actual = struct.unpack_from(">II", data, 16)
    if actual[0] * actual[1] > MAX_PIXELS:
        raise PublishError(ERR_BAD_PICTURE, f"{field}: too many pixels")
    if actual != size:
        raise PublishError(
            ERR_BAD_PICTURE,
            f"{field}: {actual[0]}x{actual[1]} pixels instead of {size[0]}x{size[1]}",
        )
    _check_chunks(data, field)
    try:
        with Image.open(io.BytesIO(data), formats=("PNG",)) as picture:
            if picture.size != size or picture.mode not in _PNG_MODES:
                raise PublishError(ERR_BAD_PICTURE, f"{field}: unsupported PNG type")
            picture.load()
            clean = picture.convert("RGBA")
    except (
        OSError,
        SyntaxError,
        ValueError,
        EOFError,
        struct.error,
        zlib.error,
        Image.DecompressionBombError,
    ):
        raise PublishError(ERR_BAD_PICTURE, f"{field}: unreadable PNG") from None
    if clean.getextrema()[3][0] == 255:
        clean = clean.convert("RGB")
    # A fresh picture with pixels only: no metadata of the original survives.
    clean.info = {}
    output = io.BytesIO()
    clean.save(output, "PNG", optimize=False, compress_level=_COMPRESS_LEVEL)
    return output.getvalue()


def prepare_pictures(
    dark: Any,
    light: Any,
    size: tuple[int, int],
    tints: Mapping[str, Any] | None = None,
) -> dict[str, bytes]:
    """Check and re-encode every picture; tints: the ones of the state colours."""
    result = {
        "dark": _reencode(dark, "png_dark", size),
        "light": _reencode(light, "png_light", size),
    }
    for name in TINTS if tints is not None else ():
        result[name] = _reencode(tints.get(name), name, size, MAX_TINT_BYTES)
    return result


def picture_variants(schematic: Mapping[str, Any]) -> tuple[str, ...]:
    """Return which pictures a schematic has."""
    return VARIANTS + TINTS if "colors" in schematic else VARIANTS


def tint_picture(
    base: bytes, tint: bytes, mask: bytes, colors: Mapping[int, str]
) -> bytes:
    """Return the picture with the state colours; colors: slot index -> #rrggbb.

    A slot that is not in colors keeps the symbol's own colours, as in base.
    """
    if not colors:
        return base
    with (
        Image.open(io.BytesIO(base), formats=("PNG",)) as own,
        Image.open(io.BytesIO(tint), formats=("PNG",)) as dark,
        Image.open(io.BytesIO(mask), formats=("PNG",)) as where,
    ):
        level, label, _ = where.convert("RGB").split()
        bands = []
        for band, part in enumerate(dark.convert("RGB").split()):
            table = [0] * 256
            for index, color in colors.items():
                table[index + 1] = int(color[1 + 2 * band : 3 + 2 * band], 16)
            bands.append(
                ImageChops.add(part, ImageChops.multiply(level, label.point(table)))
            )
        chosen = label.point([255 * (value - 1 in colors) for value in range(256)])
        result = Image.composite(Image.merge("RGB", bands), own.convert("RGB"), chosen)
    output = io.BytesIO()
    result.save(output, "PNG", compress_level=_COMPRESS_LEVEL)
    return output.getvalue()


def compute_rev(schematic: dict[str, Any], pictures: dict[str, bytes]) -> str:
    """Return the fingerprint of the pictures and the description."""
    digest = hashlib.sha256()
    content = {key: value for key, value in schematic.items() if key != "name"}
    digest.update(json.dumps(content, sort_keys=True).encode())
    for variant in picture_variants(schematic):
        digest.update(hashlib.sha256(pictures[variant]).digest())
    return digest.hexdigest()[:8]


def picture_name(slug: str, rev: str, variant: str) -> str:
    """Return the file name of a picture."""
    if (
        not SLUG_RE.match(slug)
        or not REV_RE.match(rev)
        or variant not in VARIANTS + TINTS
    ):
        raise ValueError("unsafe picture name")
    return f"{slug}-{rev}-{variant}.png"


def _write_atomic(path: Path, data: bytes) -> None:
    # mkstemp creates the file readable by the owner only.
    descriptor, temporary = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def write_pictures(
    directory: Path, slug: str, rev: str, pictures: dict[str, bytes]
) -> None:
    """Store the pictures of a version."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    for variant, data in pictures.items():
        _write_atomic(directory / picture_name(slug, rev, variant), data)


def read_picture(directory: Path, slug: str, rev: str, variant: str) -> bytes | None:
    """Return a stored picture."""
    try:
        return (directory / picture_name(slug, rev, variant)).read_bytes()
    except OSError:
        return None


def read_tinted(
    directory: Path, slug: str, rev: str, variant: str, colors: Mapping[int, str]
) -> bytes | None:
    """Return a stored picture with the state colours."""
    base = read_picture(directory, slug, rev, variant)
    if base is None or not colors:
        return base
    tint = read_picture(directory, slug, rev, f"tint_{variant}")
    mask = read_picture(directory, slug, rev, "tint_mask")
    if tint is None or mask is None:
        return None
    return tint_picture(base, tint, mask, colors)


def missing_pictures(directory: Path, keep: Iterable[str]) -> list[str]:
    """Return which of the given files do not exist."""
    return [name for name in keep if not (directory / name).is_file()]


def clean_pictures(directory: Path, keep: Iterable[str], slugs: Iterable[str]) -> None:
    """Delete the pictures of the given schematics that are not in keep.

    Pictures of unknown schematics stay: the index may have been unreadable.
    """
    keep, slugs = set(keep), set(slugs)
    if not directory.is_dir():
        return
    for path in directory.iterdir():
        match = _FILE_RE.match(path.name)
        if path.name.startswith(".tmp-") or (
            match and match[1] in slugs and path.name not in keep
        ):
            path.unlink(missing_ok=True)


def clean_unknown_pictures(directory: Path, known: Iterable[str]) -> list[str]:
    """Delete the pictures of every schematic that is not known; return their names.

    Only call it when the index was read intact: they are the leftovers of an
    interrupted publish or remove.
    """
    known = set(known)
    removed = []
    if not directory.is_dir():
        return removed
    for path in directory.iterdir():
        if (match := _FILE_RE.match(path.name)) and match[1] not in known:
            path.unlink(missing_ok=True)
            removed.append(path.name)
    return sorted(removed)


def remove_pictures(directory: Path) -> None:
    """Delete every picture and the directory itself."""
    if not directory.is_dir():
        return
    for path in directory.iterdir():
        if path.name.startswith(".tmp-") or _FILE_RE.match(path.name):
            path.unlink(missing_ok=True)
    # The directory stays if it holds files that are not ours.
    with suppress(OSError):
        directory.rmdir()
