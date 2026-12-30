"""Normalize telemetry to canonical units and preserve raw observation evidence."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import DecimalException
from enum import StrEnum
from hashlib import sha256
import json

from .contracts import SCHEMA_VERSION, required_text, validate_schema
from .devices import LimitRange
from .engineering import Number, Quantity, Unit
from .temporal import as_utc


class MeasurementKind(StrEnum):
    MEASURED = "measured"
    CORRECTED = "corrected"
    INTERPOLATED = "interpolated"
    ESTIMATED = "estimated"
    INVALID = "invalid"


class QualityFlag(StrEnum):
    MISSING = "missing"
    UNKNOWN = "unknown"
    UNAVAILABLE = "unavailable"
    INVALID_VALUE = "invalid_value"
    INCORRECT_UNIT = "incorrect_unit"
    OUT_OF_RANGE = "out_of_range"
    INVALID_TIMESTAMP = "invalid_timestamp"
    FUTURE = "future_timestamp"
    STALE = "stale"
    MISALIGNED = "misaligned"


@dataclass(frozen=True, slots=True)
class MeasurementQuality:
    kind: MeasurementKind
    flags: frozenset[QualityFlag] = frozenset()
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        kind = MeasurementKind(self.kind)
        flags = frozenset(QualityFlag(flag) for flag in self.flags)
        if (kind is MeasurementKind.INVALID) != bool(flags):
            raise ValueError("an invalid observation must contain quality flags")
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "flags", flags)

    @property
    def usable(self) -> bool:
        return self.kind is not MeasurementKind.INVALID


@dataclass(frozen=True, slots=True)
class RawMeasurement:
    signal_id: str
    source: str
    value: Number | None
    unit: str | None
    observed_at: datetime | str | None
    received_at: datetime
    configuration_revision: str
    meter_id: str | None = None
    measurement_id: str | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        for field in ("signal_id", "source", "configuration_revision"):
            required_text(getattr(self, field), field)
        if self.meter_id is not None:
            required_text(self.meter_id, "meter_id")
        if self.measurement_id is not None:
            required_text(self.measurement_id, "measurement_id")
        object.__setattr__(self, "received_at", as_utc(self.received_at))


@dataclass(frozen=True, slots=True)
class Measurement:
    measurement_id: str
    raw: RawMeasurement
    observed_at: datetime | None
    evaluated_at: datetime
    quantity: Quantity | None
    quality: MeasurementQuality
    source: str
    derived_from: tuple[str, ...] = ()
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        required_text(self.measurement_id, "measurement_id")
        required_text(self.source, "source")
        if self.observed_at is not None:
            object.__setattr__(self, "observed_at", as_utc(self.observed_at))
        evaluated_at = as_utc(self.evaluated_at)
        if evaluated_at < self.raw.received_at:
            raise ValueError("evaluation must occur at or after receipt")
        object.__setattr__(self, "evaluated_at", evaluated_at)
        ancestry = tuple(self.derived_from)
        for ancestor in ancestry:
            required_text(ancestor, "derived_from")
        object.__setattr__(self, "derived_from", ancestry)
        if self.quality.usable:
            if self.quantity is None or self.observed_at is None:
                raise ValueError("a usable measurement requires quantity and observation time")
            if self.observed_at > self.raw.received_at or self.observed_at > evaluated_at:
                raise ValueError("a usable measurement cannot precede its observation")
            if self.quality.kind is not MeasurementKind.MEASURED and not ancestry:
                raise ValueError("a derived measurement requires provenance IDs")
            object.__setattr__(self, "quantity", self.quantity.canonical())
        elif self.quantity is not None:
            raise ValueError("invalid measurements expose only the raw value")


@dataclass(frozen=True, slots=True)
class DeviceState:
    device_id: str
    observed_at: datetime
    source: str
    configuration_revision: str
    available: bool
    measurements: tuple[Measurement, ...] = ()
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        for field in ("device_id", "source", "configuration_revision"):
            required_text(getattr(self, field), field)
        if type(self.available) is not bool:
            raise ValueError("availability must be boolean")
        object.__setattr__(self, "observed_at", as_utc(self.observed_at))
        measurements = tuple(self.measurements)
        keys = {(item.raw.signal_id, item.raw.source) for item in measurements}
        if len(keys) != len(measurements):
            raise ValueError("a device snapshot must have distinct measurement signals and sources")
        for item in measurements:
            if item.raw.configuration_revision != self.configuration_revision:
                raise ValueError("a device snapshot cannot mix configuration revisions")
            if self.observed_at < item.evaluated_at:
                raise ValueError("a device snapshot cannot include future evaluations")
        object.__setattr__(self, "measurements", measurements)


@dataclass(frozen=True, slots=True)
class MeasurementPolicy:
    unit: Unit
    max_age: timedelta
    physical_limits: LimitRange | None = None
    alignment_tolerance: timedelta = timedelta(0)

    def __post_init__(self) -> None:
        canonical_unit = Quantity(0, self.unit).canonical().unit
        object.__setattr__(self, "unit", canonical_unit)
        if self.max_age <= timedelta(0) or self.alignment_tolerance < timedelta(0):
            raise ValueError("max_age must be positive and tolerance must be non-negative")
        if self.physical_limits is not None:
            if self.physical_limits.minimum.unit.dimension is not canonical_unit.dimension:
                raise ValueError("physical limits must have matching engineering dimensions")


def _raw_value_flag(value: Number | None) -> QualityFlag | None:
    if value is None:
        return QualityFlag.MISSING
    if isinstance(value, str):
        return {
            "": QualityFlag.MISSING,
            "unknown": QualityFlag.UNKNOWN,
            "unavailable": QualityFlag.UNAVAILABLE,
        }.get(value.strip().casefold())
    return None


def _timestamp(value: datetime | str | None) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value is None:
        raise ValueError("an observation timestamp is required")
    return as_utc(value)


def _signal_reading_id(raw: RawMeasurement, observed_at: datetime | None) -> str:
    if raw.measurement_id is not None:
        return raw.measurement_id
    identity = json.dumps(
        [
            raw.signal_id,
            raw.source,
            raw.configuration_revision,
            raw.meter_id,
            raw.received_at.isoformat(),
            observed_at.isoformat() if observed_at else str(raw.observed_at),
            str(raw.value),
            raw.unit,
        ],
        separators=(",", ":"),
    )
    return sha256(identity.encode()).hexdigest()


def normalize_measurement(
    raw: RawMeasurement,
    policy: MeasurementPolicy,
    *,
    evaluated_at: datetime,
    expected_at: datetime | None = None,
) -> Measurement:
    """Evaluate one input using declared freshness, dimensions, and physical bounds."""
    evaluated_at = as_utc(evaluated_at)
    expected_at = as_utc(expected_at) if expected_at is not None else None
    flags: set[QualityFlag] = set()
    try:
        observed_at = _timestamp(raw.observed_at)
    except (ValueError, OverflowError):
        flags.add(QualityFlag.INVALID_TIMESTAMP)
        observed_at = None
    if observed_at is not None:
        if observed_at > raw.received_at:
            flags.add(QualityFlag.FUTURE)
        if evaluated_at - observed_at > policy.max_age:
            flags.add(QualityFlag.STALE)
        if expected_at is not None and abs(expected_at - observed_at) > policy.alignment_tolerance:
            flags.add(QualityFlag.MISALIGNED)

    try:
        unit = Unit(raw.unit)
        if unit.dimension is not policy.unit.dimension:
            raise ValueError("incompatible unit")
    except ValueError:
        flags.add(QualityFlag.INCORRECT_UNIT)
        unit = None

    raw_flag = _raw_value_flag(raw.value)
    quantity = None
    if raw_flag is not None:
        flags.add(raw_flag)
    else:
        assert raw.value is not None
        try:
            value = Quantity(raw.value, unit or policy.unit)
            if unit is not None:
                quantity = value.to(policy.unit)
                if policy.physical_limits is not None and not policy.physical_limits.contains(quantity):
                    flags.add(QualityFlag.OUT_OF_RANGE)
        except (ValueError, DecimalException):
            flags.add(QualityFlag.INVALID_VALUE)

    quality = MeasurementQuality(
        MeasurementKind.INVALID if flags else MeasurementKind.MEASURED,
        frozenset(flags),
    )
    return Measurement(
        measurement_id=_signal_reading_id(raw, observed_at),
        raw=raw,
        observed_at=observed_at,
        evaluated_at=evaluated_at,
        quantity=quantity if quality.usable else None,
        quality=quality,
        source=raw.source,
    )
