"""Storage, live evaluation and entity life cycle of the published schematics."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import math
from pathlib import Path
import time
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.json import json_bytes
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.json import json_loads

from . import pictures as pics
from .const import (
    DOMAIN,
    ERR_TOO_BIG,
    FMT,
    HISTORY_MAX_BYTES,
    HISTORY_MAX_POINTS,
    HISTORY_RATE_S,
    LOGGER,
    MARK_DELAY,
    MAX_ALARM_NAMES,
    MAX_OPTION_BYTES,
    MAX_SCHEMATICS,
    MAX_SELECT_OPTIONS,
    PICTURE_DIR,
    PICTURE_INTERVAL,
    REV_RE,
    STORAGE_VERSION,
    TEXT_INTERVAL,
    TREND_WINDOW_S,
)
from .evaluator import (
    compute_trend,
    downsample_history,
    evaluate_alarm_indices,
    evaluate_body,
    evaluate_slot,
    prune_samples,
    slot_entities,
    to_number,
)
from .packer import build_attributes, clean_name, clean_text
from .validation import (
    PublishError,
    schematic_bytes,
    schematic_description,
    validate_schematic,
)

if TYPE_CHECKING:
    from .image import SchematicImage

type HvacDrawerConfigEntry = ConfigEntry[SchematicManager]


def _json_state(state: State) -> dict[str, Any]:
    """Return a state as the card gets it.

    Attributes may hold dates, enums, sets or NaN. The round trip gives exactly
    what the frontend would see.
    """
    attributes: Any
    try:
        attributes = json_loads(json_bytes(state.attributes))
    except TypeError, ValueError:
        attributes = {
            key: value
            for key, value in state.attributes.items()
            if value is None or type(value) in (str, int, float, bool)
        }
    return {
        "entity_id": state.entity_id,
        "state": state.state,
        "attributes": attributes,
    }


def _history_digits(low: float, high: float) -> int:
    """Return the decimals of a history without a precision (docs/DISPLAY.md).

    Three significant digits of the larger end and the difference of the two
    stay visible, with 1 to 6 decimals.
    """
    digits = 1
    if largest := max(abs(low), abs(high)):
        digits = max(digits, 2 - math.floor(math.log10(largest)))
    if span := high - low:
        digits = max(digits, -math.floor(math.log10(span)))
    return min(6, digits)


def _summarize(
    points: list[tuple[float, float | None]],
    start_ts: float,
    end_ts: float,
    precision: int | None,
) -> tuple[float, float, list[float | None]] | None:
    """Return min, max and the downsampled points; None without any number."""
    values = [value for _, value in points if value is not None]
    if not values:
        return None
    digits = precision
    if digits is None:
        digits = _history_digits(min(values), max(values))
    return (
        round(min(values), digits),
        round(max(values), digits),
        downsample_history(
            points, HISTORY_MAX_POINTS, digits, start_ts=start_ts, end_ts=end_ts
        ),
    )


def _recorder_history(
    hass: HomeAssistant,
    start: datetime,
    end: datetime,
    entity_id: str,
    attribute: str | None,
    precision: int | None,
) -> tuple[bool, tuple[float, float, list[float | None]] | None]:
    """Read and summarize the recorded states, in the recorder's executor.

    The first item tells whether the recorder had anything at all.
    """
    from homeassistant.components.recorder import history

    if attribute:
        # A change of only an attribute is not a change of the state.
        rows = history.get_significant_states(
            hass, start, end, [entity_id], significant_changes_only=False
        )
    else:
        rows = history.state_changes_during_period(
            hass, start, end, entity_id, no_attributes=True
        )
    points: list[tuple[float, float | None]] = []
    for state in rows.get(entity_id, []):
        value = state.attributes.get(attribute) if attribute else state.state
        number = None if state.state in ("unavailable", "unknown") else to_number(value)
        points.append((state.last_updated.timestamp(), number))
    return bool(points), _summarize(
        points, start.timestamp(), end.timestamp(), precision
    )


class Schematic:
    """One published schematic with its live values."""

    def __init__(
        self, hass: HomeAssistant, config: dict[str, Any], rev: str, updated: datetime
    ) -> None:
        """Initialize the schematic."""
        self.hass = hass
        self.entities: dict[str, SchematicImage] = {}
        self.attributes: dict[str, Any] = {}
        self._cancel_listener: CALLBACK_TYPE | None = None
        self._cancel_mark_timer: CALLBACK_TYPE | None = None
        self._cancel_text_timer: CALLBACK_TYPE | None = None
        self._cancel_picture_timer: CALLBACK_TYPE | None = None
        self._cancel_trend_timer: CALLBACK_TYPE | None = None
        self._picture = 0
        self.replace(config, rev, updated)

    @property
    def slug(self) -> str:
        """Return the slug."""
        return self.config["slug"]

    @callback
    def replace(self, config: dict[str, Any], rev: str, updated: datetime) -> None:
        """Take over a new version and show it."""
        running = self._cancel_listener is not None
        self.stop()
        self.config = config
        self.rev = rev
        self.updated = updated
        self._description = schematic_description(config)
        self._slots_of: dict[str, set[int]] = {}
        for index, slot in enumerate(config["slots"]):
            for entity_id in slot_entities(slot):
                self._slots_of.setdefault(entity_id, set()).add(index)
        # What is on the display, and what was evaluated last.
        self._texts: list[str] = [""] * len(config["slots"])
        self._marks: list[str] = ["-"] * len(config["slots"])
        self._trends: list[str] = ["."] * len(config["slots"])
        self._trend_samples: dict[int, list[tuple[float, float | None]]] = {}
        self._active_alarms: list[str] = [
            "" for slot in config["slots"] if slot["k"] == "A"
        ]
        self._shown_texts: list[str] = []
        self._shown_marks: list[str] = []
        self._shown_trends: list[str] = []
        self._shown_active_alarms: list[str] = []
        self._shown_at = float("-inf")
        # Slot index -> state character of the symbols that take a state colour.
        self._bodies: dict[int, str] = {}
        self._shown_bodies: dict[int, str] | None = None
        self._tinted_at = float("-inf")
        self._dirty: set[int] = set()
        if running:
            self.start()

    @property
    def tinted(self) -> bool:
        """Return whether the symbols of this schematic take state colours."""
        return "colors" in self.config

    @property
    def picture(self) -> str | None:
        """Return the version of the tinted picture."""
        return f"{self._picture % 2**32:08x}" if self.tinted else None

    @callback
    def picture_colors(self, variant: str) -> dict[int, str]:
        """Return the state colour of every slot on the shown picture."""
        if not self.tinted:
            return {}
        colors = self.config["colors"][variant]
        return {
            index: colors[mark]
            for index, mark in (self._shown_bodies or {}).items()
            if mark in colors
        }

    @callback
    def start(self) -> None:
        """Start to follow the entities, with fresh values."""
        self.stop()
        if self._slots_of:
            self._cancel_listener = async_track_state_change_event(
                self.hass, list(self._slots_of), self._async_state_changed
            )
        else:
            self._cancel_listener = lambda: None
        self._dirty = set(range(len(self._texts)))
        self._evaluate()
        self._show()

    @callback
    def stop(self) -> None:
        """Stop following; cancel every timer."""
        for name in (
            "_cancel_listener",
            "_cancel_mark_timer",
            "_cancel_text_timer",
            "_cancel_picture_timer",
            "_cancel_trend_timer",
        ):
            if (cancel := getattr(self, name)) is not None:
                cancel()
                setattr(self, name, None)

    @callback
    def _async_state_changed(self, event: Event[EventStateChangedData]) -> None:
        self._dirty |= self._slots_of.get(event.data["entity_id"], set())
        # The first change starts the timer and later ones do not move it, so the
        # delay has an upper limit however often the entities change.
        if self._dirty and self._cancel_mark_timer is None:
            self._cancel_mark_timer = async_call_later(
                self.hass, MARK_DELAY, self._async_mark_timer
            )

    @callback
    def _async_mark_timer(self, _now: datetime) -> None:
        self._cancel_mark_timer = None
        self._evaluate()
        self._show_changes()

    @callback
    def _show_changes(self) -> None:
        """Show what was evaluated: marks at once, numbers and trends slower."""
        if (
            self._marks != self._shown_marks
            or self._active_alarms != self._shown_active_alarms
            or self._picture_due()
        ):
            self._show()
        elif (
            self._texts != self._shown_texts or self._trends != self._shown_trends
        ) and self._cancel_text_timer is None:
            wait = self._shown_at + TEXT_INTERVAL - self.hass.loop.time()
            if wait <= 0:
                self._show()
            else:
                self._cancel_text_timer = async_call_later(
                    self.hass, wait, self._async_text_timer
                )

    @callback
    def _async_text_timer(self, _now: datetime) -> None:
        self._cancel_text_timer = None
        # A change after the last evaluation has its own mark timer.
        if self._texts != self._shown_texts or self._trends != self._shown_trends:
            self._show()

    @callback
    def _async_trend_timer(self, _now: datetime) -> None:
        self._cancel_trend_timer = None
        now_ts = self.hass.loop.time()
        for index, samples in self._trend_samples.items():
            self._update_trend(index, samples, now_ts)
        self._plan_trend_timer(now_ts)
        self._show_changes()

    @callback
    def _update_trend(
        self, index: int, samples: list[tuple[float, float | None]], now_ts: float
    ) -> None:
        samples = prune_samples(samples, now_ts - TREND_WINDOW_S)
        self._trend_samples[index] = samples
        self._trends[index] = compute_trend(
            samples, now_ts, self.config["slots"][index], TREND_WINDOW_S
        )

    @callback
    def _plan_trend_timer(self, now_ts: float) -> None:
        """Look again when the next sample becomes the start of the window.

        A trend can change then, without any state change.
        """
        if self._cancel_trend_timer is not None:
            self._cancel_trend_timer()
            self._cancel_trend_timer = None
        cutoff = now_ts - TREND_WINDOW_S
        later = [
            when
            for samples in self._trend_samples.values()
            for when, _ in samples
            if when > cutoff
        ]
        if later:
            # A little later, so that an early timer does not miss the sample.
            self._cancel_trend_timer = async_call_later(
                self.hass, min(later) - cutoff + 0.1, self._async_trend_timer
            )

    @callback
    def _async_picture_timer(self, _now: datetime) -> None:
        self._cancel_picture_timer = None
        if self._bodies != self._shown_bodies:
            self._show()

    @callback
    def _picture_due(self) -> bool:
        """Return whether a new tinted picture may appear now; plan it if not yet."""
        if not self.tinted or self._bodies == self._shown_bodies:
            return False
        wait = self._tinted_at + PICTURE_INTERVAL - self.hass.loop.time()
        if wait <= 0:
            return True
        if self._cancel_picture_timer is None:
            self._cancel_picture_timer = async_call_later(
                self.hass, wait, self._async_picture_timer
            )
        return False

    @callback
    def _next_picture(self) -> None:
        """Show the current state colours under a new picture version.

        The display keeps pictures by their address, so a version must not come back:
        it follows the time (also after a restart), and still grows when the clock is
        set back while running.
        """
        if self._cancel_picture_timer is not None:
            self._cancel_picture_timer()
            self._cancel_picture_timer = None
        self._shown_bodies = dict(self._bodies)
        self._tinted_at = self.hass.loop.time()
        self._picture = max(self._picture + 1, int(time.time() * 10))
        now = dt_util.utcnow()
        for entity in self.entities.values():
            entity.async_picture_changed(now)
        if light := self.entities.get("light"):
            light.async_write_ha_state()

    @callback
    def _evaluate(self) -> None:
        """Evaluate the slots whose entities changed."""
        slots = [(index, self.config["slots"][index]) for index in self._dirty]
        self._dirty = set()
        needed = set().union(*(slot_entities(slot) for _, slot in slots))
        states = {
            entity_id: _json_state(state)
            for entity_id in needed
            if (state := self.hass.states.get(entity_id)) is not None
        }
        now_ts = self.hass.loop.time()
        bell_pos = {
            slot_idx: pos
            for pos, slot_idx in enumerate(
                i for i, s in enumerate(self.config["slots"]) if s["k"] == "A"
            )
        }
        for index, slot in slots:
            text, mark = evaluate_slot(slot, states, self.config["decimal"])
            self._texts[index] = clean_text(text)
            self._marks[index] = mark
            if slot["k"] == "V" and slot.get("trend"):
                st = states.get(slot["entity"])
                attr = slot.get("attribute")
                raw = (
                    st.get("attributes", {}).get(attr)
                    if st and attr
                    else (st.get("state") if st else None)
                )
                num = (
                    to_number(raw)
                    if st and st.get("state") not in ("unavailable", "unknown")
                    else None
                )
                samples = self._trend_samples.get(index, [])
                # Only changes: a repeated report adds nothing.
                if not samples or samples[-1][1] != num:
                    samples = [*samples, (now_ts, num)]
                self._update_trend(index, samples, now_ts)
            if slot["k"] == "A":
                self._active_alarms[bell_pos[index]] = evaluate_alarm_indices(
                    slot, states, MAX_ALARM_NAMES
                )
            if self.tinted and slot["k"] == "M":
                self._bodies[index] = evaluate_body(slot, states)
        self._plan_trend_timer(now_ts)

    @callback
    def _show(self) -> None:
        """Hand the evaluated values to the display."""
        if self._cancel_text_timer is not None:
            self._cancel_text_timer()
            self._cancel_text_timer = None
        if self._picture_due():
            self._next_picture()
        self._shown_texts = list(self._texts)
        self._shown_marks = list(self._marks)
        self._shown_trends = list(self._trends)
        self._shown_active_alarms = list(self._active_alarms)
        self._shown_at = self.hass.loop.time()
        self.async_write()

    @callback
    def async_write(self) -> None:
        """Rebuild the attributes and write the main entity."""
        light = self.entities.get("light")
        fmt = self.config.get("fmt", FMT if self.tinted else 1)
        bells = [s for s in self.config["slots"] if s["k"] == "A"]
        has_alarm_names = any(b.get("names") for b in bells)
        has_tap_names = any(t.get("name") for t in self.config.get("taps", ()))
        has_trends = any(s["k"] == "V" and s.get("trend") for s in self.config["slots"])
        self.attributes = build_attributes(
            self.rev,
            light.entity_id if light else "",
            self._description,
            self._shown_texts,
            self._shown_marks,
            self.picture,
            fmt=fmt,
            trends=self._shown_trends if (fmt >= FMT and has_trends) else None,
            tap_names=[t.get("name", "") for t in self.config["taps"]]
            if (fmt >= FMT and has_tap_names)
            else None,
            alarm_names=[b.get("names", []) for b in bells]
            if (fmt >= FMT and has_alarm_names)
            else None,
            active_alarms=self._shown_active_alarms
            if (fmt >= FMT and has_alarm_names)
            else None,
        )
        if main := self.entities.get("dark"):
            main.async_write_ha_state()


@dataclass
class SchematicManager:
    """Owns every schematic of the integration."""

    hass: HomeAssistant
    entry: HvacDrawerConfigEntry
    schematics: dict[str, Schematic] = field(default_factory=dict)
    add_entities: Callable[[Iterable[Schematic]], None] | None = None

    def __post_init__(self) -> None:
        """Prepare the private storage."""
        self._store = self._new_store()
        self.directory = Path(self.hass.config.path(".storage", PICTURE_DIR))
        self._lock = asyncio.Lock()
        self._closed = False
        # Stored schematics that could not be read, kept as they are.
        self._damaged: list[Any] = []
        self._history_last: dict[tuple[str, int], float] = {}

    def _new_store(self) -> Store[dict[str, Any]]:
        return Store(
            self.hass, STORAGE_VERSION, DOMAIN, private=True, atomic_writes=True
        )

    async def async_load(self) -> None:
        """Restore the schematics after a start."""
        data = await self._store.async_load()
        # None: no index, or Home Assistant set an unreadable one aside.
        intact = isinstance(data, dict) and isinstance(data.get("schematics"), list)
        data = data or {}
        for item in data.get("schematics", []):
            try:
                raw_cfg = item["config"]
                default_fmt = (
                    2 if isinstance(raw_cfg, dict) and "colors" in raw_cfg else 1
                )
                config = validate_schematic({"fmt": default_fmt, **raw_cfg})
                rev = item["rev"]
                updated = dt_util.parse_datetime(item["updated"], raise_on_error=True)
                if not REV_RE.match(rev):
                    raise ValueError("bad rev")
            except (PublishError, KeyError, TypeError, ValueError) as err:
                LOGGER.warning("A stored schematic is damaged and is skipped: %s", err)
                self._damaged.append(item)
                continue
            self.schematics[config["slug"]] = Schematic(self.hass, config, rev, updated)
        missing = await self.hass.async_add_executor_job(
            pics.missing_pictures, self.directory, self._picture_names()
        )
        if missing:
            LOGGER.warning(
                "Missing pictures, send the schematic again from the card: %s",
                ", ".join(missing),
            )
        # Leftovers of an interrupted publish.
        await self._async_clean_pictures()
        if intact and None not in self._damaged_slugs:
            await self._async_clean_unknown()

    async def _async_clean_unknown(self) -> None:
        """Delete what an interrupted publish or remove left of unknown schematics.

        Runs while loading, before the entry is loaded: no publish or remove of this
        manager can run yet, and async_close() of the previous one has waited for
        its own. Pictures of unknown schematics stay while Home Assistant keeps an
        unreadable index aside, because it may still be restored.
        """
        known = set(self.schematics) | self._damaged_slugs
        try:
            removed = await self.hass.async_add_executor_job(
                self._clean_unknown_pictures, known
            )
        except OSError as err:
            LOGGER.warning("Old pictures could not be deleted: %s", err.strerror)
            return
        if removed is None:
            return
        if removed:
            LOGGER.info(
                "Pictures of unknown schematics deleted: %s", ", ".join(removed)
            )
        registry = er.async_get(self.hass)
        for item in er.async_entries_for_config_entry(registry, self.entry.entry_id):
            slug, _, variant = item.unique_id.partition(":")
            if (
                item.platform == DOMAIN
                and variant in pics.VARIANTS
                and slug not in known
            ):
                LOGGER.info(
                    "Entity of an unknown schematic deleted: %s", item.entity_id
                )
                registry.async_remove(item.entity_id)
        devices = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(devices, self.entry.entry_id):
            slugs = {item for domain, item in device.identifiers if domain == DOMAIN}
            if slugs and not slugs & known:
                devices.async_remove_device(device.id)

    def _clean_unknown_pictures(self, known: set[str]) -> list[str] | None:
        """Return the deleted pictures; None if an unreadable index was set aside."""
        storage = self.directory.parent
        if any(storage.glob(f"{DOMAIN}.corrupt.*")):
            return None
        return pics.clean_unknown_pictures(self.directory, known)

    @callback
    def async_start(self) -> None:
        """Start the live evaluation."""
        for schematic in self.schematics.values():
            schematic.start()

    @callback
    def async_stop(self) -> None:
        """Stop the live evaluation."""
        for schematic in self.schematics.values():
            schematic.stop()

    async def async_close(self) -> None:
        """Refuse new changes and wait for the one that is being saved."""
        self._closed = True
        async with self._lock:
            pass

    @callback
    def async_reopen(self) -> None:
        """Accept changes again, when the integration could not be unloaded."""
        self._closed = False

    def _picture_names(self) -> list[str]:
        return [
            pics.picture_name(schematic.slug, schematic.rev, variant)
            for schematic in self.schematics.values()
            for variant in pics.picture_variants(schematic.config)
        ]

    @property
    def _damaged_slugs(self) -> set[Any]:
        return {_damaged_slug(item) for item in self._damaged}

    async def _async_clean_pictures(self, slug: str | None = None) -> None:
        """Delete old pictures of the known schematics, and of one more."""
        try:
            await self.hass.async_add_executor_job(
                pics.clean_pictures,
                self.directory,
                self._picture_names(),
                {slug, *self.schematics} - self._damaged_slugs,
            )
        except OSError as err:
            LOGGER.warning("Old pictures could not be deleted: %s", err.strerror)

    async def _async_save(
        self, records: dict[str, dict[str, Any]], damaged: list[Any]
    ) -> bool:
        """Write the index and return whether it is on the disk.

        Call _check_running() right before, without an await in between: while Home
        Assistant stops, Store would only plan the write and do it later.
        """
        content = {"schematics": [*records.values(), *damaged]}
        await self._store.async_save(content)
        # Store logs a failed write instead of raising it.
        return await self._new_store().async_load() == content

    def _records(self) -> dict[str, dict[str, Any]]:
        return {
            slug: self._record(item.config, item.rev, item.updated)
            for slug, item in self.schematics.items()
        }

    @staticmethod
    def _record(config: dict[str, Any], rev: str, updated: datetime) -> dict[str, Any]:
        return {"config": config, "rev": rev, "updated": updated.isoformat()}

    @callback
    def _check_running(self) -> None:
        if self.hass.is_stopping:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="stopping"
            )
        if self._closed:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_loaded"
            )

    async def async_publish(
        self,
        config: dict[str, Any],
        png_dark: Any,
        png_light: Any,
        tints: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Store a checked schematic and show it."""
        slug = config["slug"]
        async with self._lock:
            self._check_running()
            if slug not in self.schematics and len(self.schematics) >= MAX_SCHEMATICS:
                raise PublishError(
                    ERR_TOO_BIG,
                    f"slug: there are already {MAX_SCHEMATICS} schematics, remove one",
                )
            files = await self.hass.async_add_executor_job(
                pics.prepare_pictures,
                png_dark,
                png_light,
                (config["width"], config["height"]),
                tints if "colors" in config else None,
            )
            self._check_running()
            rev = pics.compute_rev(config, files)
            current = self.schematics.get(slug)
            unchanged = current is not None and current.rev == rev
            updated = current.updated if current and unchanged else dt_util.utcnow()
            try:
                await self.hass.async_add_executor_job(
                    pics.write_pictures, self.directory, slug, rev, files
                )
                self._check_running()
            except HomeAssistantError:
                await self._async_clean_pictures(slug)
                raise
            except OSError as err:
                await self._async_clean_pictures(slug)
                LOGGER.error("The pictures could not be stored: %s", err.strerror)
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="save_failed"
                ) from err
            records = self._records()
            records[slug] = self._record(config, rev, updated)
            damaged = [item for item in self._damaged if _damaged_slug(item) != slug]
            if not await self._async_save(records, damaged):
                await self._async_clean_pictures(slug)
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="save_failed"
                )
            # Both pictures and the index are on the disk: the new rev may appear.
            # From here on the change is finished even if the integration is about
            # to be unloaded; async_close() waits for it.
            self._damaged = damaged
            if current is None:
                current = Schematic(self.hass, config, rev, updated)
                self.schematics[slug] = current
                current.start()
                self._async_register_entities(slug)
                if self.add_entities:
                    self.add_entities([current])
            else:
                for entity in current.entities.values():
                    entity.async_version_changed(config, updated)
                if unchanged:
                    current.config = config
                else:
                    current.replace(config, rev, updated)
                    if light := current.entities.get("light"):
                        light.async_write_ha_state()
            self._async_register_device(config)
            await self._async_clean_pictures()
        return {
            "entity_id": self.entity_id(slug),
            "rev": rev,
            "bytes": schematic_bytes(config),
        }

    async def async_remove(self, slug: str) -> bool:
        """Delete a schematic with its pictures and entities."""
        async with self._lock:
            self._check_running()
            if slug not in self.schematics and slug not in self._damaged_slugs:
                return False
            records = self._records()
            records.pop(slug, None)
            damaged = [item for item in self._damaged if _damaged_slug(item) != slug]
            if not await self._async_save(records, damaged):
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="save_failed"
                )
            self._damaged = damaged
            if schematic := self.schematics.pop(slug, None):
                schematic.stop()
            registry = er.async_get(self.hass)
            for variant in pics.VARIANTS:
                if entity_id := registry.async_get_entity_id(
                    "image", DOMAIN, unique_id(slug, variant)
                ):
                    registry.async_remove(entity_id)
            devices = dr.async_get(self.hass)
            for device in dr.async_entries_for_config_entry(
                devices, self.entry.entry_id
            ):
                if (DOMAIN, slug) in device.identifiers:
                    devices.async_remove_device(device.id)
            await self._async_clean_pictures(slug)
        return True

    async def async_delete_storage(self) -> None:
        """Delete everything, when the integration is removed."""
        await self._store.async_remove()
        await self.hass.async_add_executor_job(pics.remove_pictures, self.directory)

    @callback
    def _async_register_device(self, config: dict[str, Any]) -> None:
        """Keep the device name equal to the schematic's name."""
        dr.async_get(self.hass).async_get_or_create(
            config_entry_id=self.entry.entry_id, **device_info(config)
        )

    @callback
    def _async_register_entities(self, slug: str) -> None:
        """Reserve the entity ids now, the platform adds the entities later."""
        for variant in pics.VARIANTS:
            er.async_get(self.hass).async_get_or_create(
                "image",
                DOMAIN,
                unique_id(slug, variant),
                config_entry=self.entry,
                suggested_object_id=suggested_entity_id(slug, variant).split(".")[1],
            )

    @callback
    def entity_id(self, slug: str) -> str:
        """Return the current id of the main entity."""
        entity_id = er.async_get(self.hass).async_get_entity_id(
            "image", DOMAIN, unique_id(slug, "dark")
        )
        return entity_id or suggested_entity_id(slug, "dark")

    @callback
    def async_info(self) -> list[dict[str, Any]]:
        """Return the list of schematics for the card."""
        return [
            {
                "slug": slug,
                "name": item.config["name"],
                "entity_id": self.entity_id(slug),
                "width": item.config["width"],
                "height": item.config["height"],
                "rev": item.rev,
            }
            for slug, item in sorted(self.schematics.items())
        ]

    @callback
    def async_find(self, entity_id: str) -> Schematic | None:
        """Return the schematic of a main entity."""
        for slug, schematic in self.schematics.items():
            if self.entity_id(slug) == entity_id:
                return schematic
        return None

    async def async_history(
        self, entity_id: str, rev: str, slot_index: int, hours: int
    ) -> dict[str, Any]:
        """Return downsampled history for one published V slot (no entity_id leaked)."""
        schematic = self.async_find(entity_id)
        if schematic is None:
            raise PublishError("not_found", f"entity_id: no schematic for {entity_id}")
        if schematic.rev != rev:
            raise PublishError("stale_rev", "rev: schematic has changed")
        slots = schematic.config["slots"]
        if not 0 <= slot_index < len(slots) or slots[slot_index]["k"] != "V":
            raise PublishError("not_trend", "slot: not a value slot")
        slot = slots[slot_index]
        target = slot.get("entity")
        if not target:
            raise PublishError("not_trend", "slot: no entity bound")
        now = self.hass.loop.time()
        key = (schematic.slug, slot_index)
        if now - self._history_last.get(key, float("-inf")) < HISTORY_RATE_S:
            raise PublishError("too_often", "history: wait 2 seconds between requests")
        self._history_last[key] = now

        end_dt = dt_util.utcnow()
        start_dt = end_dt - timedelta(hours=hours)
        prec = slot.get("precision")
        precision = prec if isinstance(prec, int) and 0 <= prec <= 6 else None
        recorded = False
        summary = None
        if "recorder" in self.hass.config.components:
            from homeassistant.components.recorder import get_instance

            try:
                recorded, summary = await get_instance(
                    self.hass
                ).async_add_executor_job(
                    _recorder_history,
                    self.hass,
                    start_dt,
                    end_dt,
                    target,
                    slot.get("attribute"),
                    precision,
                )
            except Exception:  # whatever the database raises, memory may answer
                LOGGER.warning("The history could not be read", exc_info=True)

        if not recorded:
            # Fallback to the samples in memory. Their times are loop times.
            offset = end_dt.timestamp() - self.hass.loop.time()
            summary = _summarize(
                [
                    (when + offset, value)
                    for when, value in schematic._trend_samples.get(slot_index, [])
                ],
                start_dt.timestamp(),
                end_dt.timestamp(),
                precision,
            )

        if summary is None:
            raise PublishError("no_history", "history: no numeric history available")
        low, high, pts = summary
        st_now = self.hass.states.get(target)
        unit = slot.get("suffix")
        if unit is None and not slot.get("attribute") and st_now is not None:
            unit = st_now.attributes.get("unit_of_measurement")
        name = ""
        if st_now is not None:
            fn = st_now.attributes.get("friendly_name")
            if isinstance(fn, str):
                name = clean_name(fn)
        result: dict[str, Any] = {
            "ok": True,
            "hours": hours,
            "min": low,
            "max": high,
            "unit": str(unit or "")[:12],
            "decimal": schematic.config["decimal"],
            "name": name,
            "p": pts,
        }
        while len(json_bytes(result)) > HISTORY_MAX_BYTES and len(result["p"]) > 8:
            result["p"] = result["p"][::2]
        if len(json_bytes(result)) > HISTORY_MAX_BYTES:
            result["name"] = ""
            result["unit"] = ""
            result["p"] = result["p"][:8]
        return result

    @callback
    def async_options(self, entity_id: str, rev: str, index: int) -> dict[str, Any]:
        """Return live options for one published select tap area (no entity_id leaked)."""
        schematic = self.async_find(entity_id)
        if schematic is None:
            raise PublishError("not_found", f"entity_id: no schematic for {entity_id}")
        if schematic.rev != rev:
            raise PublishError("stale_rev", "rev: schematic has changed")
        taps = schematic.config["taps"]
        if not 0 <= index < len(taps) or taps[index].get("kind") != "select":
            raise PublishError("not_select", "index: not a select tap area")
        tap = taps[index]
        target = tap["entity"]
        st = self.hass.states.get(target)
        raw_opts = st.attributes.get("options") if st is not None else None
        opts: list[str] = []
        if isinstance(raw_opts, list):
            for raw in raw_opts:
                if not isinstance(raw, str):
                    continue
                if len(raw.encode("utf-8")) > MAX_OPTION_BYTES:
                    continue
                opts.append(raw)
                if len(opts) >= MAX_SELECT_OPTIONS:
                    break
        name = tap.get("name") or ""
        if not name and st is not None:
            fn = st.attributes.get("friendly_name")
            if isinstance(fn, str):
                name = clean_name(fn)
        current = st.state if st is not None else ""
        if len(current.encode("utf-8")) > MAX_OPTION_BYTES:
            current = ""
        result: dict[str, Any] = {
            "ok": True,
            "name": name,
            "current": current,
            "options": opts,
        }
        while len(json_bytes(result)) > HISTORY_MAX_BYTES and result["options"]:
            result["options"].pop()
        return result

    @callback
    def async_number(self, entity_id: str, rev: str, index: int) -> dict[str, Any]:
        """Return live value and bounds for one published number tap area (no entity_id leaked)."""
        schematic = self.async_find(entity_id)
        if schematic is None:
            raise PublishError("not_found", f"entity_id: no schematic for {entity_id}")
        if schematic.rev != rev:
            raise PublishError("stale_rev", "rev: schematic has changed")
        taps = schematic.config["taps"]
        if not 0 <= index < len(taps) or taps[index].get("kind") != "number":
            raise PublishError("not_number", "index: not a number tap area")
        tap = taps[index]
        target = tap["entity"]
        st = self.hass.states.get(target)
        if st is None or st.state in ("unavailable", "unknown"):
            raise PublishError("unavailable", "entity is unavailable")
        current = to_number(st.state)
        if current is None:
            raise PublishError("unavailable", "entity state is not numeric")
        attrs = st.attributes
        min_v = to_number(attrs.get("min"))
        max_v = to_number(attrs.get("max"))
        step_v = to_number(attrs.get("step"))
        lo = 0.0 if min_v is None else min_v
        hi = 100.0 if max_v is None else max_v
        if not lo < hi:
            raise PublishError("unavailable", "invalid entity min/max range")
        step = 1.0 if step_v is None or step_v <= 0 else step_v
        raw_unit = attrs.get("unit_of_measurement")
        unit = clean_text(raw_unit) if isinstance(raw_unit, str) else ""
        name = tap.get("name") or ""
        if not name:
            fn = attrs.get("friendly_name")
            if isinstance(fn, str):
                name = clean_name(fn)
        return {
            "ok": True,
            "name": name,
            "current": current,
            "min": lo,
            "max": hi,
            "step": step,
            "unit": unit,
            "decimal": schematic.config["decimal"],
        }


def _damaged_slug(item: Any) -> str | None:
    """Return the slug of a damaged record, if it can still be read."""
    try:
        slug = item["config"]["slug"]
    except KeyError, TypeError, IndexError:
        return None
    return slug if isinstance(slug, str) else None


def unique_id(slug: str, variant: str) -> str:
    """Return the stable unique id of an entity."""
    return f"{slug}:{variant}"


def suggested_entity_id(slug: str, variant: str) -> str:
    """Return the entity id a new schematic asks for (fits into "alt")."""
    return f"image.hvac_{slug}{'_light' if variant == 'light' else ''}"


def device_info(config: dict[str, Any]) -> dr.DeviceInfo:
    """Return the device of a schematic; it groups the two entities."""
    return dr.DeviceInfo(
        identifiers={(DOMAIN, config["slug"])},
        name=config["name"],
        entry_type=dr.DeviceEntryType.SERVICE,
    )
