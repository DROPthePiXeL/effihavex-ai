"""Measured cumulative meter deltas with explicit discontinuities."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from .contracts import SCHEMA_VERSION
from .engineering import Quantity, Unit, finite_decimal
from .measurements import Measurement, MeasurementKind
from .temporal import TimeInterval, interval_energy


class CounterStatus(StrEnum):
    VALID = "valid"
    ROLLOVER = "rollover"
    RESET = "reset"
    METER_REPLACED = "meter_replaced"
    SOURCE_CHANGED = "source_changed"
    CONFIGURATION_CHANGED = "configuration_changed"
    UNUSABLE_MEASUREMENT = "unusable_measurement"
    INVALID_INTERVAL = "invalid_interval"
    OUT_OF_RANGE = "out_of_range"
    EXCESSIVE_DELTA = "excessive_delta"
    AMBIGUOUS_ROLLOVER = "ambiguous_rollover"


class MeterBoundary(StrEnum):
    RESET = "reset"
    REPLACEMENT = "replacement"


@dataclass(frozen=True, slots=True)
class CounterPolicy:
    rollover_modulus: Quantity | None = None
    rollover_edge_fraction: Decimal = Decimal("0.10")
    maximum_rate: Quantity | None = None

    def __post_init__(self) -> None:
        for field, unit in (("rollover_modulus", Unit.KWH), ("maximum_rate", Unit.KW)):
            quantity = getattr(self, field)
            if quantity is not None:
                converted = quantity.to(unit)
                if converted.value <= 0:
                    raise ValueError(f"{field} must be positive")
                object.__setattr__(self, field, converted)
        fraction = finite_decimal(self.rollover_edge_fraction)
        if not Decimal(0) < fraction <= Decimal("0.5"):
            raise ValueError("rollover_edge_fraction must be above zero and at most one half")
        object.__setattr__(self, "rollover_edge_fraction", fraction)


@dataclass(frozen=True, slots=True)
class CounterDelta:
    status: CounterStatus
    previous_id: str
    current_id: str
    interval: TimeInterval | None = None
    delta: Quantity | None = None
    schema_version: int = SCHEMA_VERSION


def analyze_counter(
    previous: Measurement,
    current: Measurement,
    *,
    policy: CounterPolicy = CounterPolicy(),
    boundary: MeterBoundary | None = None,
) -> CounterDelta:
    """Compute energy only across trustworthy samples of the same cumulative register."""
    reading_ids = (previous.measurement_id, current.measurement_id)
    before, after = previous.observed_at, current.observed_at
    if before is None or after is None or before >= after:
        return CounterDelta(CounterStatus.INVALID_INTERVAL, *reading_ids)
    interval = TimeInterval(before, after)
    boundary = MeterBoundary(boundary) if boundary is not None else None
    first, second = previous.raw, current.raw
    if (first.signal_id, first.source) != (second.signal_id, second.source):
        return CounterDelta(CounterStatus.SOURCE_CHANGED, *reading_ids, interval)
    if first.meter_id != second.meter_id or boundary is MeterBoundary.REPLACEMENT:
        return CounterDelta(CounterStatus.METER_REPLACED, *reading_ids, interval)
    if first.configuration_revision != second.configuration_revision:
        return CounterDelta(CounterStatus.CONFIGURATION_CHANGED, *reading_ids, interval)
    if boundary is MeterBoundary.RESET:
        return CounterDelta(CounterStatus.RESET, *reading_ids, interval)

    left, right = previous.quantity, current.quantity
    if (
        previous.quality.kind is not MeasurementKind.MEASURED
        or current.quality.kind is not MeasurementKind.MEASURED
        or left is None
        or right is None
        or left.unit is not Unit.KWH
        or right.unit is not Unit.KWH
    ):
        return CounterDelta(CounterStatus.UNUSABLE_MEASUREMENT, *reading_ids, interval)

    old, new = left.value, right.value
    modulus = policy.rollover_modulus.value if policy.rollover_modulus is not None else None
    if min(old, new) < 0 or (modulus is not None and max(old, new) >= modulus):
        return CounterDelta(CounterStatus.OUT_OF_RANGE, *reading_ids, interval)
    status = CounterStatus.VALID
    if new < old:
        if modulus is None:
            return CounterDelta(CounterStatus.RESET, *reading_ids, interval)
        margin = modulus * policy.rollover_edge_fraction
        if old < modulus - margin or new > margin:
            return CounterDelta(CounterStatus.RESET, *reading_ids, interval)
        status = CounterStatus.ROLLOVER
        new += modulus

    delta = Quantity(new - old, Unit.KWH)
    if policy.maximum_rate is not None:
        maximum_delta = interval_energy(policy.maximum_rate, interval).value
        if delta.value > maximum_delta:
            return CounterDelta(CounterStatus.EXCESSIVE_DELTA, *reading_ids, interval)
        if modulus is not None and delta.value + modulus <= maximum_delta:
            return CounterDelta(CounterStatus.AMBIGUOUS_ROLLOVER, *reading_ids, interval)
    return CounterDelta(status, *reading_ids, interval, delta)
