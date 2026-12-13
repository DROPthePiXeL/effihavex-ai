"""Immutable forecast points, uncertainty, and vintage metadata."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from .contracts import SCHEMA_VERSION, required_text, validate_schema
from .engineering import Quantity
from .temporal import TimeInterval, as_utc

MAX_FORECAST_POINTS = 2016


@dataclass(frozen=True, slots=True)
class ForecastPoint:
    interval: TimeInterval
    quantity: Quantity
    p10: Quantity | None = None
    p90: Quantity | None = None
    method: str | None = None
    sample_count: int | None = None

    def __post_init__(self) -> None:
        quantity = self.quantity.canonical()
        object.__setattr__(self, "quantity", quantity)
        if (self.p10 is None) != (self.p90 is None):
            raise ValueError("a prediction interval requires both bounds")
        if self.p10 is not None and self.p90 is not None:
            p10, p90 = self.p10.to(quantity.unit), self.p90.to(quantity.unit)
            if not p10.value <= quantity.value <= p90.value:
                raise ValueError("forecast quantiles must satisfy P10 <= P50 <= P90")
            object.__setattr__(self, "p10", p10)
            object.__setattr__(self, "p90", p90)
        if self.method is not None:
            required_text(self.method, "method")
        if self.sample_count is not None and (
            type(self.sample_count) is not int or self.sample_count < 0
        ):
            raise ValueError("sample_count must be a non-negative integer")

    @property
    def p50(self) -> Quantity:
        return self.quantity


@dataclass(frozen=True, slots=True)
class ForecastSnapshot:
    snapshot_id: str
    signal_id: str
    issued_at: datetime
    configuration_revision: str
    source: str
    points: tuple[ForecastPoint, ...]
    schema_version: int = SCHEMA_VERSION
    model_version: str | None = None
    input_revision: str | None = None
    confidence: str | None = None
    provenance: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        for field in ("snapshot_id", "signal_id", "configuration_revision", "source"):
            required_text(getattr(self, field), field)
        for field in ("model_version", "input_revision", "confidence"):
            if (value := getattr(self, field)) is not None:
                required_text(value, field)
        provenance = tuple(self.provenance)
        for value in provenance:
            required_text(value, "provenance")
        object.__setattr__(self, "provenance", provenance)
        issued_at = as_utc(self.issued_at)
        object.__setattr__(self, "issued_at", issued_at)
        points = tuple(self.points)
        if not 1 <= len(points) <= MAX_FORECAST_POINTS:
            raise ValueError(f"a forecast requires between 1 and {MAX_FORECAST_POINTS} points")
        previous_end = issued_at
        unit = points[0].quantity.unit
        for point in points:
            if point.quantity.unit is not unit or point.interval.start < previous_end:
                raise ValueError("forecast points must have one unit and ordered, non-overlapping intervals")
            previous_end = point.interval.end
        object.__setattr__(self, "points", points)

    @property
    def valid_from(self) -> datetime:
        return self.points[0].interval.start

    @property
    def horizon(self) -> timedelta:
        return self.points[-1].interval.end - self.valid_from
