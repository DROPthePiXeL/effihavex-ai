"""Historical coverage and opt-in statistical assessment of raw signal quality."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from statistics import median

from .engineering import Quantity, finite_decimal
from .measurements import Measurement, MeasurementKind
from .temporal import TimeInterval, align_timestamp, as_utc


def _scope(reading: Measurement) -> tuple[str, str, str | None, str]:
    raw = reading.raw
    return raw.signal_id, raw.source, raw.meter_id, raw.configuration_revision


@dataclass(frozen=True, slots=True)
class CoverageReport:
    expected_slots: int
    measured_slots: int
    derived_only_slots: int
    invalid_only_slots: int
    unaligned_readings: int

    @property
    def measured_fraction(self) -> Decimal:
        return Decimal(self.measured_slots) / self.expected_slots

    @property
    def missing_slots(self) -> int:
        return self.expected_slots - self.measured_slots - self.derived_only_slots - self.invalid_only_slots


def historical_coverage(
    measurements: Iterable[Measurement],
    interval: TimeInterval,
    *,
    cadence: timedelta,
    tolerance: timedelta = timedelta(0),
    as_of: datetime | None = None,
) -> CoverageReport:
    """Count distinct UTC slots for a single signal, meter and configuration revision."""
    if cadence <= timedelta(0) or not timedelta(0) <= tolerance <= cadence / 2:
        raise ValueError("cadence must be positive and tolerance at most half the cadence")
    as_of = as_utc(as_of) if as_of is not None else None
    complete_intervals, remainder = divmod(interval.duration, cadence)
    expected_slots = complete_intervals + bool(remainder)
    slots: dict[datetime, MeasurementKind] = {}
    scope = None
    unaligned_readings = 0
    for reading in measurements:
        if as_of is not None and reading.evaluated_at > as_of:
            continue
        timestamp = reading.observed_at or reading.raw.received_at
        if not interval.contains(timestamp):
            continue
        current_scope = _scope(reading)
        if scope is not None and current_scope != scope:
            raise ValueError("a coverage report cannot mix signal scopes")
        scope = current_scope
        if reading.observed_at is None:
            unaligned_readings += 1
            continue
        slot = align_timestamp(timestamp, step=cadence, tolerance=tolerance, origin=interval.start)
        if slot is None or not interval.contains(slot):
            unaligned_readings += 1
            continue
        present = slots.get(slot)
        kind = reading.quality.kind
        if present is None or present is MeasurementKind.INVALID or kind is MeasurementKind.MEASURED:
            slots[slot] = kind

    counts = Counter(slots.values())
    measured = counts[MeasurementKind.MEASURED]
    invalid = counts[MeasurementKind.INVALID]
    return CoverageReport(
        expected_slots, measured, len(slots) - measured - invalid, invalid, unaligned_readings,
    )


@dataclass(frozen=True, slots=True)
class HampelAssessment:
    reference_count: int
    center: Quantity
    median_absolute_deviation: Quantity
    suspected_outlier: bool | None


def assess_hampel(
    sample: Measurement,
    history: Iterable[Measurement],
    *,
    minimum_samples: int = 5,
    threshold: Decimal = Decimal(3),
    noise_floor: Quantity | None = None,
) -> HampelAssessment | None:
    """Flag surprising values on an opted-in signal while preserving the original data.

    A reference comes from earlier observations known when the sample was evaluated.
    A zero-variation reference needs a configured noise floor for a verdict.
    """
    threshold = finite_decimal(threshold)
    if threshold <= 0 or type(minimum_samples) is not int or minimum_samples < 1:
        raise ValueError("threshold and minimum_samples must be positive")
    if sample.quality.kind is not MeasurementKind.MEASURED:
        return None
    sample_value, observed_at = sample.quantity, sample.observed_at
    assert sample_value is not None and observed_at is not None
    floor = noise_floor.to(sample_value.unit).value if noise_floor is not None else Decimal(0)
    if floor < 0:
        raise ValueError("noise_floor must be non-negative")

    observations: dict[datetime, Decimal] = {}
    scope = _scope(sample)
    for reading in history:
        if (
            reading.quality.kind is not MeasurementKind.MEASURED
            or reading.observed_at is None
            or reading.observed_at >= observed_at
            or reading.evaluated_at > sample.evaluated_at
            or _scope(reading) != scope
        ):
            continue
        assert reading.quantity is not None
        value = reading.quantity.to(sample_value.unit).value
        reference = observations.setdefault(reading.observed_at, value)
        if value != reference:
            return None
    if len(observations) < minimum_samples:
        return None

    center = median(observations.values())
    deviation = median(abs(value - center) for value in observations.values())
    sigma = max(Decimal("1.4826") * deviation, floor)
    suspected = abs(sample_value.value - center) > threshold * sigma if sigma else None
    return HampelAssessment(
        len(observations), Quantity(center, sample_value.unit), Quantity(deviation, sample_value.unit), suspected,
    )
