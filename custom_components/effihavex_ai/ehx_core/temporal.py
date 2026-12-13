"""UTC intervals, wall-clock settlement boundaries, and sampling grid alignment."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from decimal import Decimal

from .engineering import Quantity, Unit


def as_utc(value: datetime) -> datetime:
    """Require an aware instant and return it in UTC, including its DST fold."""
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("an aware timestamp is required")
    return value.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class TimeInterval:
    """A positive half-open UTC interval [start, end)."""

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        start, end = as_utc(self.start), as_utc(self.end)
        if start >= end:
            raise ValueError("interval end must follow start")
        object.__setattr__(self, "start", start)
        object.__setattr__(self, "end", end)

    @property
    def duration(self) -> timedelta:
        return self.end - self.start

    @property
    def duration_hours(self) -> Decimal:
        microseconds = self.duration // timedelta(microseconds=1)
        return Decimal(microseconds) / Decimal(3_600_000_000)

    def contains(self, timestamp: datetime) -> bool:
        return self.start <= as_utc(timestamp) < self.end


def local_day(day: date, zone: tzinfo) -> TimeInterval:
    """Return the interval bounded by consecutive local midnights."""
    return TimeInterval(
        datetime.combine(day, time.min, tzinfo=zone),
        datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone),
    )


def interval_energy(power: Quantity, interval: TimeInterval) -> Quantity:
    return Quantity(power.to(Unit.KW).value * interval.duration_hours, Unit.KWH)


def align_timestamp(
    observed_at: datetime,
    *,
    step: timedelta,
    tolerance: timedelta,
    origin: datetime = datetime(1970, 1, 1, tzinfo=UTC),
) -> datetime | None:
    """Return the nearest UTC grid point within tolerance; choose earlier at ties."""
    if step <= timedelta(0) or not timedelta(0) <= tolerance <= step / 2:
        raise ValueError("step must be positive and tolerance at most half the step")
    observed_at, origin = as_utc(observed_at), as_utc(origin)
    steps, remainder = divmod(observed_at - origin, step)
    if remainder * 2 > step:
        steps += 1
        remainder = step - remainder
    return origin + steps * step if remainder <= tolerance else None
