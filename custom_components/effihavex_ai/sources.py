"""Read-only discovery and bounded local acquisition of opted-in HA sensors."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from datetime import datetime, timedelta
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
import sqlite3

from homeassistant.const import ATTR_DEVICE_CLASS, ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.event import async_track_time_interval

from .const import DOMAIN
from .ehx_core import (
    Dimension, EntityMetadata, MappingConflict, MappingSuggestion, Measurement, MeasurementPolicy, OperatingMode,
    RawMeasurement, Unit, normalize_measurement, suggest_entity_mapping,
)
from .runtime import EffiHavexConfigEntry
from .storage import OperationalStore

ACQUISITION_INTERVAL = timedelta(minutes=5)
RETENTION_INTERVAL = timedelta(hours=1)
STALE_AFTER = timedelta(minutes=15)
REGISTRY_SCAN_LIMIT = 2048
SUGGESTION_LIMIT = 512
_UNIT_CONFLICTS = {MappingConflict.UNIT_MISMATCH, MappingConflict.UNDECLARED_UNIT}


@callback
def allowed_sensor(hass: HomeAssistant, entity_id: str) -> bool:
    """Exclude disabled entries and the integration's own virtual sensors."""
    entity = er.async_get(hass).async_get(entity_id)
    return entity is None or (entity.platform != DOMAIN and not entity.disabled)


@callback
def sensor_dimension(hass: HomeAssistant, state: State | None) -> Dimension | None:
    if state is None or state.domain != "sensor" or state.attributes.get("restored") is True:
        return None
    if not allowed_sensor(hass, state.entity_id):
        return None
    try:
        return Unit(state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)).dimension
    except (TypeError, ValueError):
        return None


@callback
def sensor_choices(hass: HomeAssistant, active: tuple[str, ...]) -> dict[str, list[State]]:
    """Bound the discovery scan while preserving the saved selector values."""
    candidates = dict.fromkeys(state.entity_id for state in islice(
        hass.states.async_all("sensor"), REGISTRY_SCAN_LIMIT,
    ))
    candidates.update(dict.fromkeys(source for source in active if source))
    choices: dict[str, list[State]] = {"power": [], "percent": []}
    categories = {Dimension.POWER: "power", Dimension.PERCENTAGE: "percent"}
    for source in candidates:
        state = hass.states.get(source)
        if state is None:
            continue
        category = categories.get(sensor_dimension(hass, state))
        if category and (len(choices[category]) < SUGGESTION_LIMIT or source in active):
            choices[category].append(state)
    return choices


def sensor_options(states: list[State]) -> list[dict[str, str]]:
    return sorted(
        ({"entity_id": state.entity_id, "name": state.name[:256],
          "unit": state.attributes[ATTR_UNIT_OF_MEASUREMENT]} for state in states),
        key=lambda item: (item["name"].casefold(), item["entity_id"]),
    )


def _attribute(attrs: Mapping[str, object], key: str) -> str | None:
    value = attrs.get(key)
    return value if isinstance(value, str) else None


@callback
def discover_sources(hass: HomeAssistant) -> Iterator[tuple[str, MappingSuggestion]]:
    """Use live and registry metadata to suggest eligible read-only sources."""
    entities = er.async_get(hass)
    devices = dr.async_get(hass)
    count = 0
    for entity in islice(entities.entities.values(), REGISTRY_SCAN_LIMIT):
        if entity.domain != "sensor" or entity.platform == DOMAIN or entity.disabled:
            continue
        state = hass.states.get(entity.entity_id)
        attrs = state.attributes if state else {}
        device = devices.async_get(entity.device_id) if entity.device_id is not None else None
        suggestion = suggest_entity_mapping(EntityMetadata(
            entity_id=entity.entity_id,
            unit=_attribute(attrs, ATTR_UNIT_OF_MEASUREMENT) or entity.unit_of_measurement,
            device_class=_attribute(attrs, ATTR_DEVICE_CLASS) or entity.device_class or entity.original_device_class,
            state_class=_attribute(attrs, "state_class"),
            device_id=entity.device_id,
            area_id=entity.area_id or (device.area_id if device else None),
            name=entity.name or entity.original_name,
            manufacturer=device.manufacturer if device else None,
            model=device.model if device else None,
        ))
        if suggestion is None or _UNIT_CONFLICTS.intersection(suggestion.conflicts):
            continue
        yield entity.id, suggestion
        count += 1
        if count == SUGGESTION_LIMIT:
            return


def _update_store(
    path: Path, readings: tuple[Measurement, ...] | None, prune_at: datetime | None,
) -> None:
    if readings is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
    elif not path.is_file():
        return
    store = OperationalStore(path)
    if readings is not None:
        store.record_measurements(readings)
    if prune_at is not None:
        store.prune(now=prune_at)


class Acquisition:
    """Capture at most one snapshot at a time without Recorder database access."""

    def __init__(self, hass: HomeAssistant, entry: EffiHavexConfigEntry) -> None:
        self._hass = hass
        self._entry = entry
        self._runtime = entry.runtime_data
        self.path = Path(hass.config.path(".storage", f"{DOMAIN}-{entry.entry_id}.sqlite3"))
        self._running = False
        self._next_prune: datetime | None = None
        self._status = "waiting"
        self.retention_error = False
        self.count = 0
        self.valid = 0

    @property
    def monitoring(self) -> bool:
        """Report whether the active mode permits configured telemetry capture."""
        return (bool(self._runtime.settings.sources) and self._runtime.modes.mode is OperatingMode.MONITOR
                and not self._runtime.observer.paused)

    @property
    def status(self) -> str:
        """Distinguish paused sampling from its last available result."""
        if not self._runtime.settings.sources:
            return "disabled"
        return self._status if self.monitoring else "paused"

    @callback
    def start(self) -> None:
        """Schedule telemetry for selected sources and expiry for existing data."""
        if self._runtime.modes.mode is OperatingMode.MONITOR and not self._runtime.settings.sources:
            return
        interval = ACQUISITION_INTERVAL if self._runtime.settings.sources else RETENTION_INTERVAL
        self._entry.async_on_unload(async_track_time_interval(
            self._hass, self.schedule, interval, cancel_on_shutdown=True,
        ))

    @callback
    def schedule(self, now: datetime) -> None:
        """Start no more than one bounded storage job at a time."""
        if self._running or self._runtime.closed or self._runtime.observer.paused:
            return
        if self._runtime.modes.mode is OperatingMode.MONITOR and not self._runtime.settings.sources:
            return
        prune = self._next_prune is None or now >= self._next_prune
        if not self.monitoring and not prune:
            return
        self._running = True
        self._entry.async_create_task(self._hass, self._cycle(now, prune), "effihavex storage")

    async def _cycle(self, now: datetime, prune: bool) -> None:
        try:
            if self._runtime.closed or self._runtime.observer.paused:
                return
            capture = self.monitoring
            samples = self._read_snapshot(now) if capture else None
            await self._hass.async_add_executor_job(_update_store, self.path, samples, now if prune else None)
        except (OSError, sqlite3.Error, ValueError):
            if capture:
                self._status = "storage_or_sample_error"
            if prune:
                self.retention_error = True
        else:
            if samples is not None:
                self.count = len(samples)
                self.valid = sum(sample.quality.usable for sample in samples)
                self._status = "sampled"
            if prune:
                self.retention_error = False
                self._next_prune = now + RETENTION_INTERVAL
        finally:
            self._running = False

    @callback
    def _read_snapshot(self, now: datetime) -> tuple[Measurement, ...]:
        registry = er.async_get(self._hass)
        sources = self._runtime.settings.sources
        revision = sha256(json.dumps(sources, separators=(",", ":")).encode()).hexdigest()
        readings: list[Measurement] = []
        for source_id, unit in sources:
            entity = registry.async_get(source_id)
            state = None
            if entity is not None and not entity.disabled and entity.domain == "sensor" and entity.platform != DOMAIN:
                state = self._hass.states.get(entity.entity_id)
            readings.append(normalize_measurement(
                RawMeasurement(
                    source_id, "home_assistant", state.state if state else None,
                    _attribute(state.attributes, ATTR_UNIT_OF_MEASUREMENT) if state else None,
                    state.last_reported if state else None, now, revision,
                ),
                MeasurementPolicy(Unit(unit), STALE_AFTER), evaluated_at=now,
            ))
        return tuple(readings)
