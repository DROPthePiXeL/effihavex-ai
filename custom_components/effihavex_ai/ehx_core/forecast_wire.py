"""Bounded baseline forecast wire types shared by the client and worker."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from itertools import islice
import re

from .engineering import Quantity, Unit, finite_decimal
from .forecasts import ForecastPoint, ForecastSnapshot
from .temporal import TimeInterval, as_utc

FORECAST_CAPABILITY = "baseline_forecast"
FORECAST_MAX_OBSERVATIONS = 768
FORECAST_MAX_STEPS = 288
FORECAST_MAX_RESPONSE_BYTES = 64 * 1024
_MAX_INPUT = Decimal("1000000")
_MAX_OUTPUT = _MAX_INPUT * 3
_MAX_HORIZON = timedelta(days=7)
# Reserve the baseline's 28-day history and civil time offset at calendar boundaries.
_MIN_ISSUE = datetime.min.replace(tzinfo=UTC) + timedelta(days=29)
_MAX_GRID_END = datetime.max.replace(tzinfo=UTC) - timedelta(days=1)
_IDENTIFIER = re.compile(r"[A-Za-z0-9._-]{1,128}")
_ZONE = re.compile(r"[A-Za-z0-9_+-]{1,64}(?:/[A-Za-z0-9_+-]{1,64}){0,3}")
_TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z")
_DIGEST = re.compile(r"[a-f0-9]{64}")
_INPUT_FIELDS = {
    "signal_id", "target", "model", "issued_at", "forecast_start", "step_minutes", "steps",
    "input_revision", "default", "upper_bound", "zone", "observations",
}
_RESULT_FIELDS = {
    "snapshot_id", "signal_id", "issued_at", "configuration_revision", "source", "model_version",
    "input_revision", "confidence", "provenance", "forecast_start", "step_minutes", "points",
}


class ForecastTarget(StrEnum):
    BASE_LOAD = "base_load_power"
    PV = "pv_power"
    WIND = "wind_power"
    HEATING_DEMAND = "heating_demand_power"
    COOLING_DEMAND = "cooling_demand_power"
    HOT_WATER_DEMAND = "hot_water_demand_power"
    OUTDOOR_TEMPERATURE = "outdoor_temperature"

    @property
    def unit(self) -> Unit:
        return Unit.CELSIUS if self is ForecastTarget.OUTDOOR_TEMPERATURE else Unit.KW


class BaselineModel(StrEnum):
    PERSISTENCE = "persistence"
    SEASONAL = "seasonal"
    SEASONAL_EWMA = "seasonal_ewma"


def _wire_time(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _read_time(value: object) -> datetime:
    if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
        raise ValueError("a UTC baseline forecast timestamp is required")
    return datetime.fromisoformat(value)


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError("invalid baseline forecast identifier")
    return value


def _number(value: object, *, limit: Decimal = _MAX_INPUT, scale: int = 12) -> Decimal:
    if not isinstance(value, (str, Decimal, int, float)) or isinstance(value, bool):
        raise ValueError("invalid baseline forecast number")
    text = str(value)
    if len(text) > 48:
        raise ValueError("baseline forecast number has too many digits")
    number = finite_decimal(text)
    if number.copy_abs() > limit or not -scale <= number.as_tuple().exponent <= 6:
        raise ValueError("baseline forecast number is outside the supported magnitude or scale")
    return number


def _read_number(value: object, *, limit: Decimal = _MAX_INPUT, scale: int = 12) -> Decimal:
    if not isinstance(value, str):
        raise ValueError("baseline forecast wire numbers must use decimal text")
    return _number(value, limit=limit, scale=scale)


@dataclass(frozen=True, slots=True)
class BaselineObservation:
    """One fixed-width interval average, with availability at or after its end."""

    observation_id: str
    start: datetime
    available_at: datetime
    value: Decimal
    source: str = "telemetry"

    def __post_init__(self) -> None:
        _identifier(self.observation_id)
        _identifier(self.source)
        object.__setattr__(self, "start", as_utc(self.start))
        object.__setattr__(self, "available_at", as_utc(self.available_at))
        object.__setattr__(self, "value", _number(self.value))

    def to_wire(self) -> list[str]:
        return [self.observation_id, _wire_time(self.start), _wire_time(self.available_at), str(self.value), self.source]

    @classmethod
    def from_wire(cls, value: object) -> BaselineObservation:
        if not isinstance(value, list) or len(value) != 5:
            raise ValueError("invalid baseline observation shape")
        return cls(
            _identifier(value[0]), _read_time(value[1]), _read_time(value[2]),
            _read_number(value[3]), _identifier(value[4]),
        )


@dataclass(frozen=True, slots=True)
class ForecastGrid:
    """Reconstruct ordered UTC forecast intervals from a compact grid."""

    start: datetime
    step_minutes: int
    steps: int

    def __post_init__(self) -> None:
        if (
            type(self.step_minutes) is not int or not 1 <= self.step_minutes <= 60 or 1440 % self.step_minutes
            or type(self.steps) is not int or not 1 <= self.steps <= FORECAST_MAX_STEPS
            or self.step * self.steps > _MAX_HORIZON
        ):
            raise ValueError("invalid baseline forecast grid")
        object.__setattr__(self, "start", as_utc(self.start))
        if self.start > _MAX_GRID_END - self.step * self.steps:
            raise ValueError("the forecast grid exceeds the supported calendar")

    @property
    def step(self) -> timedelta:
        return timedelta(minutes=self.step_minutes)

    def intervals(self) -> tuple[TimeInterval, ...]:
        return tuple(
            TimeInterval(self.start + self.step * index, self.start + self.step * (index + 1))
            for index in range(self.steps)
        )


@dataclass(frozen=True, slots=True)
class BaselineForecastInput:
    """An immutable worker snapshot of one signal and its forecast context."""

    signal_id: str
    target: ForecastTarget
    model: BaselineModel
    issued_at: datetime
    grid: ForecastGrid
    input_revision: str
    default: Decimal
    observations: tuple[BaselineObservation, ...] = ()
    upper_bound: Decimal | None = None
    zone: str = "UTC"

    def __post_init__(self) -> None:
        _identifier(self.signal_id)
        _identifier(self.input_revision)
        object.__setattr__(self, "target", ForecastTarget(self.target))
        object.__setattr__(self, "model", BaselineModel(self.model))
        issued = as_utc(self.issued_at)
        maximum = _number(self.upper_bound) if self.upper_bound is not None else None
        default = _number(self.default)
        observations = tuple(islice(self.observations, FORECAST_MAX_OBSERVATIONS + 1))
        if (
            not isinstance(self.grid, ForecastGrid) or not isinstance(self.zone, str) or not _ZONE.fullmatch(self.zone)
            or not _MIN_ISSUE <= issued <= self.grid.start
            or self.grid.start - issued + self.grid.step * self.grid.steps > _MAX_HORIZON
            or len(observations) > FORECAST_MAX_OBSERVATIONS
            or (maximum is not None and default > maximum)
            or (self.target.unit is Unit.KW and default < 0)
        ):
            raise ValueError("invalid baseline forecast input")
        duration = self.grid.step
        if any(
            not isinstance(item, BaselineObservation) or item.available_at < item.start + duration
            or (self.grid.start - item.start) % duration != timedelta()
            or (self.target.unit is Unit.KW and item.value < 0)
            for item in observations
        ):
            raise ValueError("invalid baseline forecast observation")
        object.__setattr__(self, "issued_at", issued)
        object.__setattr__(self, "default", default)
        object.__setattr__(self, "upper_bound", maximum)
        object.__setattr__(self, "observations", observations)

    def to_wire(self) -> dict[str, object]:
        return {
            "signal_id": self.signal_id, "target": self.target.value, "model": self.model.value,
            "issued_at": _wire_time(self.issued_at), "forecast_start": _wire_time(self.grid.start),
            "step_minutes": self.grid.step_minutes, "steps": self.grid.steps, "input_revision": self.input_revision,
            "default": str(self.default), "upper_bound": str(self.upper_bound) if self.upper_bound is not None else None,
            "zone": self.zone, "observations": [item.to_wire() for item in self.observations],
        }

    @classmethod
    def from_wire(cls, value: object) -> BaselineForecastInput:
        if not isinstance(value, dict) or set(value) != _INPUT_FIELDS:
            raise ValueError("a baseline forecast requires exactly its defined fields")
        observations = value["observations"]
        if not isinstance(observations, list) or len(observations) > FORECAST_MAX_OBSERVATIONS:
            raise ValueError("invalid baseline forecast observation count")
        return cls(
            _identifier(value["signal_id"]), ForecastTarget(value["target"]), BaselineModel(value["model"]),
            _read_time(value["issued_at"]),
            ForecastGrid(_read_time(value["forecast_start"]), value["step_minutes"], value["steps"]),
            _identifier(value["input_revision"]), _read_number(value["default"]),
            tuple(BaselineObservation.from_wire(row) for row in observations),
            _read_number(value["upper_bound"]) if value["upper_bound"] is not None else None, value["zone"],
        )


class ForecastContextMismatch(ValueError):
    """The response belongs to a different or obsolete forecast request."""


@dataclass(frozen=True, slots=True)
class ForecastExpectation:
    """Keep the intended snapshot context without retaining the source observations."""

    signal_id: str
    target: ForecastTarget
    model: BaselineModel
    issued_at: datetime
    grid: ForecastGrid
    input_revision: str
    default: Decimal
    upper_bound: Decimal | None
    observation_count: int

    @classmethod
    def for_input(cls, forecast: BaselineForecastInput) -> ForecastExpectation:
        return cls(
            forecast.signal_id, forecast.target, forecast.model, forecast.issued_at, forecast.grid,
            forecast.input_revision, forecast.default, forecast.upper_bound, len(forecast.observations),
        )


def encode_baseline_result(snapshot: ForecastSnapshot) -> dict[str, object]:
    """Encode midpoint and quantiles using an implicit UTC interval grid."""
    points = snapshot.points
    return {
        "snapshot_id": snapshot.snapshot_id, "signal_id": snapshot.signal_id, "issued_at": _wire_time(snapshot.issued_at),
        "configuration_revision": snapshot.configuration_revision, "source": snapshot.source,
        "model_version": snapshot.model_version, "input_revision": snapshot.input_revision,
        "confidence": snapshot.confidence, "provenance": list(snapshot.provenance),
        "forecast_start": _wire_time(points[0].interval.start),
        "step_minutes": points[0].interval.duration // timedelta(minutes=1),
        "points": [
            [str(point.p50.value), str(point.p10.value) if point.p10 is not None else None,
             str(point.p90.value) if point.p90 is not None else None, point.method, point.sample_count]
            for point in points
        ],
    }


def decode_baseline_result(
    value: object, expected: ForecastExpectation, revision: str,
) -> ForecastSnapshot:
    """Validate an untrusted worker result against the request's exact context."""
    if not isinstance(value, dict) or set(value) != _RESULT_FIELDS:
        raise ValueError("invalid baseline forecast response shape")
    rows = value["points"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= FORECAST_MAX_STEPS:
        raise ValueError("invalid baseline forecast response length")
    grid = ForecastGrid(_read_time(value["forecast_start"]), value["step_minutes"], len(rows))
    if (
        value["signal_id"] != expected.signal_id or value["configuration_revision"] != revision
        or value["input_revision"] != expected.input_revision or _read_time(value["issued_at"]) != expected.issued_at
        or value["model_version"] != f"offline-{expected.model}/1" or grid != expected.grid
    ):
        raise ForecastContextMismatch("baseline forecast context changed")
    snapshot_id, provenance = value["snapshot_id"], value["provenance"]
    if (
        not isinstance(snapshot_id, str) or not _DIGEST.fullmatch(snapshot_id)
        or value["source"] != "local_offline" or not isinstance(provenance, list) or len(provenance) != 1
        or not isinstance(provenance[0], str) or not provenance[0].startswith("eligible_observations_sha256:")
        or not _DIGEST.fullmatch(provenance[0].removeprefix("eligible_observations_sha256:"))
    ):
        raise ValueError("invalid baseline forecast provenance")
    points = tuple(_decode_point(row, interval, expected) for row, interval in zip(rows, grid.intervals(), strict=True))
    intervals = sum(point.p10 is not None for point in points)
    confidence = "point_only"
    if intervals:
        confidence = "empirical_uncalibrated" if intervals == len(points) else "partial_empirical_uncalibrated"
    if value["confidence"] != confidence:
        raise ValueError("inconsistent baseline forecast confidence")
    return ForecastSnapshot(
        snapshot_id, expected.signal_id, expected.issued_at, revision, "local_offline", points,
        model_version=value["model_version"], input_revision=expected.input_revision, confidence=confidence,
        provenance=tuple(provenance),
    )


def _decode_point(row: object, interval: TimeInterval, expected: ForecastExpectation) -> ForecastPoint:
    if not isinstance(row, list) or len(row) != 5:
        raise ValueError("invalid baseline forecast point shape")
    midpoint, lower, upper, method, count = row
    empirical = method in ("weekly_profile", "daily_profile")
    if (
        type(count) is not int or not 0 <= count <= expected.observation_count
        or method not in ("weekly_profile", "daily_profile", "persistence", "configured_default")
        or (empirical and (count < 3 or expected.model is BaselineModel.PERSISTENCE))
        or (method == "persistence" and count != 1) or (method == "configured_default" and count != 0)
        or empirical != (lower is not None and upper is not None)
        or (lower is None) != (upper is None)
    ):
        raise ValueError("invalid baseline forecast point evidence")
    unit = expected.target.unit
    values = tuple(
        _read_number(item, limit=_MAX_OUTPUT, scale=48) if item is not None else None
        for item in (midpoint, lower, upper)
    )
    if values[0] is None or any(
        item is not None and (
            (unit is Unit.KW and item < 0) or (expected.upper_bound is not None and item > expected.upper_bound)
        )
        for item in values
    ) or (method == "configured_default" and values[0] != expected.default):
        raise ValueError("invalid baseline forecast bounds")
    return ForecastPoint(
        interval, Quantity(values[0], unit), Quantity(values[1], unit) if values[1] is not None else None,
        Quantity(values[2], unit) if values[2] is not None else None, method, count,
    )
