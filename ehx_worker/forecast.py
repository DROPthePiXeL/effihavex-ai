"""Offline baseline and chronological evaluation for uncontrollable signals."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from decimal import Decimal, localcontext
from hashlib import sha256
from itertools import islice
import json

from custom_components.effihavex_ai.ehx_core.contracts import required_text
from custom_components.effihavex_ai.ehx_core.engineering import Quantity, Unit, finite_decimal
from custom_components.effihavex_ai.ehx_core.forecast_wire import BaselineModel, ForecastTarget
from custom_components.effihavex_ai.ehx_core.forecasts import (
    MAX_FORECAST_POINTS,
    ForecastPoint,
    ForecastSnapshot,
)
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval, as_utc

_DAY = timedelta(days=1)
_MAX_OBSERVATIONS = 65_536
_MAX_ORIGINS = 128
_P10, _P50, _P90 = Decimal("0.1"), Decimal("0.5"), Decimal("0.9")
Slot = tuple[int, int, int, int]


@dataclass(frozen=True, slots=True)
class HistoricalPoint:
    observation_id: str
    signal_id: str
    interval: TimeInterval
    quantity: Quantity
    available_at: datetime
    source: str
    parents: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for field in ("observation_id", "signal_id", "source"):
            required_text(getattr(self, field), field)
        available_at = as_utc(self.available_at)
        if available_at < self.interval.end:
            raise ValueError("the interval average cannot be available before its end")
        object.__setattr__(self, "available_at", available_at)
        object.__setattr__(self, "quantity", self.quantity.canonical())
        parents = tuple(self.parents)
        for parent in parents:
            required_text(parent, "parent observation")
        object.__setattr__(self, "parents", parents)


@dataclass(frozen=True, slots=True)
class ForecastRequest:
    signal_id: str
    target: ForecastTarget
    issued_at: datetime
    intervals: tuple[TimeInterval, ...]
    configuration_revision: str
    input_revision: str
    default: Quantity
    zone: tzinfo = UTC
    daily_profile: tuple[Quantity, ...] = ()
    upper_bound: Quantity | None = None

    def __post_init__(self) -> None:
        for field in ("signal_id", "configuration_revision", "input_revision"):
            required_text(getattr(self, field), field)
        issued = as_utc(self.issued_at)
        target = ForecastTarget(self.target)
        intervals = tuple(self.intervals)
        if not 1 <= len(intervals) <= MAX_FORECAST_POINTS:
            raise ValueError("invalid number of forecast intervals")
        step = intervals[0].duration
        if (
            step < timedelta(minutes=1) or _DAY % step or intervals[0].start < issued
            or any(item.duration != step for item in intervals)
            or any(a.end != b.start for a, b in zip(intervals, intervals[1:]))
        ):
            raise ValueError("forecast intervals must be consecutive positive steps dividing a day")
        if not isinstance(self.zone, tzinfo):
            raise ValueError("a timezone is required for daily and weekly profiles")
        limit = self.upper_bound.to(target.unit) if self.upper_bound is not None else None
        default = self.default.to(target.unit)
        profile = tuple(item.to(target.unit) for item in self.daily_profile)
        if profile and len(profile) != _DAY // step:
            raise ValueError("the configured daily profile must cover each interval of a day")
        for quantity in (default, *profile):
            if target.unit is Unit.KW and quantity.value < 0:
                raise ValueError("an uncontrollable power magnitude cannot be negative")
            if limit is not None and quantity.value > limit.value:
                raise ValueError("the default profile exceeds its output limit")
        object.__setattr__(self, "target", target)
        object.__setattr__(self, "issued_at", issued)
        object.__setattr__(self, "intervals", intervals)
        object.__setattr__(self, "default", default)
        object.__setattr__(self, "daily_profile", profile)
        object.__setattr__(self, "upper_bound", limit)


@dataclass(frozen=True, slots=True)
class BaselineOptions:
    history_window: timedelta = timedelta(days=28)
    max_persistence_age: timedelta = timedelta(hours=6)
    validation_gap: timedelta = timedelta()
    minimum_profile_samples: int = 3
    ewma_alpha: Decimal = Decimal("0.25")

    def __post_init__(self) -> None:
        alpha = finite_decimal(self.ewma_alpha)
        if (
            self.history_window <= timedelta() or self.max_persistence_age < timedelta()
            or not timedelta() <= self.validation_gap < self.history_window
            or type(self.minimum_profile_samples) is not int
            or not 2 <= self.minimum_profile_samples <= _MAX_OBSERVATIONS or not 0 < alpha <= 1
        ):
            raise ValueError("invalid offline baseline settings")
        object.__setattr__(self, "ewma_alpha", alpha)


def _digest(values: object) -> str:
    return sha256(json.dumps(values, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def _bounded_history(history: Iterable[HistoricalPoint]) -> tuple[HistoricalPoint, ...]:
    result = tuple(islice(history, _MAX_OBSERVATIONS + 1))
    if len(result) > _MAX_OBSERVATIONS:
        raise ValueError("the supplied history exceeds the offline forecast limit")
    return result


def decompose_base_load(
    total: HistoricalPoint, controlled: Iterable[HistoricalPoint], *, signal_id: str
) -> HistoricalPoint:
    """Subtract measured controllable demand from a matching gross load interval."""
    devices = tuple(sorted(_bounded_history(controlled), key=lambda item: item.signal_id))
    signals = {item.signal_id for item in devices}
    if len(signals) != len(devices) or total.signal_id in signals or signal_id in signals:
        raise ValueError("controlled inputs must identify separate loads")
    if any(item.interval != total.interval for item in devices):
        raise ValueError("base-load decomposition requires coincident averaged measurements")
    values = tuple(item.quantity.to(Unit.KW).value for item in (total, *devices))
    with localcontext(prec=34):
        result = values[0] - sum(values[1:], Decimal(0))
    if any(value < 0 for value in values) or result < 0:
        raise ValueError("base-load decomposition is inconsistent with non-negative demand")
    available = max(item.available_at for item in (total, *devices))
    parents = tuple(item.observation_id for item in (total, *devices))
    return HistoricalPoint(
        _digest([signal_id, total.interval.start.isoformat(), available.isoformat(), str(result), parents]),
        signal_id, total.interval, Quantity(result, Unit.KW), available, "measured_subtraction", parents,
    )


def _latest_points(points: Iterable[HistoricalPoint]) -> dict[TimeInterval, HistoricalPoint]:
    latest: dict[TimeInterval, HistoricalPoint] = {}
    conflicts: set[TimeInterval] = set()
    for point in points:
        previous = latest.get(point.interval)
        if previous is None or point.available_at > previous.available_at:
            latest[point.interval] = point
            conflicts.discard(point.interval)
        elif point.available_at == previous.available_at:
            if point.quantity != previous.quantity:
                conflicts.add(point.interval)
            if (point.observation_id, point.source, point.parents) < (
                previous.observation_id, previous.source, previous.parents
            ):
                latest[point.interval] = point
    if conflicts:
        raise ValueError("conflicting observations share an interval and availability time")
    return latest


def _chronological_history(
    request: ForecastRequest, history: Iterable[HistoricalPoint], options: BaselineOptions
) -> tuple[HistoricalPoint, ...]:
    cutoff = request.issued_at - options.validation_gap
    earliest = request.issued_at - options.history_window
    usable = (
        point for point in history
        if point.signal_id == request.signal_id and point.available_at <= cutoff
        and earliest <= point.interval.start and point.interval.duration == request.intervals[0].duration
        and point.quantity.unit is request.target.unit
        and (request.target.unit is not Unit.KW or point.quantity.value >= 0)
    )
    return tuple(sorted(_latest_points(usable).values(), key=lambda item: item.interval.start))


def _local_slot(instant: datetime, zone: tzinfo) -> tuple[int, Slot]:
    local = instant.astimezone(zone)
    return local.weekday(), (local.hour, local.minute, local.second, local.microsecond)


def _quantile(sorted_values: list[Decimal], probability: Decimal) -> Decimal:
    rank = (len(sorted_values) - 1) * probability
    lower = int(rank)
    if lower == len(sorted_values) - 1:
        return sorted_values[lower]
    return sorted_values[lower] + (rank - lower) * (sorted_values[lower + 1] - sorted_values[lower])


def _recent_bias(
    history: tuple[HistoricalPoint, ...],
    profiles: dict[Slot, list[HistoricalPoint]],
    request: ForecastRequest,
    options: BaselineOptions,
) -> Decimal:
    bias = Decimal(0)
    for observation in history[-16:]:
        _, slot = _local_slot(observation.interval.start, request.zone)
        earlier = sorted(
            item.quantity.value for item in profiles[slot]
            if item.available_at <= observation.interval.start
        )
        if len(earlier) >= options.minimum_profile_samples:
            residual = observation.quantity.value - _quantile(earlier, _P50)
            bias += options.ewma_alpha * (residual - bias)
    return bias


def _cold_start(request: ForecastRequest, slot: Slot) -> Decimal:
    if not request.daily_profile:
        return request.default.value
    hour, minute, second, microsecond = slot
    elapsed = timedelta(hours=hour, minutes=minute, seconds=second, microseconds=microsecond)
    return request.daily_profile[elapsed // request.intervals[0].duration].value


def _limit(value: Decimal, request: ForecastRequest) -> Quantity:
    if request.target.unit is Unit.KW:
        value = max(value, Decimal(0))
    if request.upper_bound is not None:
        value = min(value, request.upper_bound.value)
    return Quantity(value, request.target.unit)


def issue_forecast(
    request: ForecastRequest,
    history: Iterable[HistoricalPoint],
    *,
    model: BaselineModel = BaselineModel.SEASONAL,
    options: BaselineOptions = BaselineOptions(),
) -> ForecastSnapshot:
    """Issue a vintage using only completed observations available at its cutoff."""
    model = BaselineModel(model)
    usable = _chronological_history(request, _bounded_history(history), options)
    daily: dict[Slot, list[HistoricalPoint]] = defaultdict(list)
    weekly: dict[tuple[int, Slot], list[HistoricalPoint]] = defaultdict(list)
    for item in usable:
        weekday, slot = _local_slot(item.interval.start, request.zone)
        daily[slot].append(item)
        weekly[weekday, slot].append(item)
    latest = usable[-1] if usable else None
    points: list[ForecastPoint] = []
    with localcontext(prec=34):
        bias = Decimal(0)
        if model is BaselineModel.SEASONAL_EWMA:
            bias = _recent_bias(usable, daily, request, options)
        cached_profiles: dict[tuple[str, int, Slot], tuple[Quantity, Quantity, Quantity, int]] = {}
        for interval in request.intervals:
            weekday, slot = _local_slot(interval.start, request.zone)
            profile = weekly.get((weekday, slot), ())
            method = "weekly_profile"
            if len(profile) < options.minimum_profile_samples:
                profile, method = daily.get(slot, ()), "daily_profile"
            if model is not BaselineModel.PERSISTENCE and len(profile) >= options.minimum_profile_samples:
                key = (method, weekday if method == "weekly_profile" else -1, slot)
                if key not in cached_profiles:
                    values = sorted(item.quantity.value for item in profile)
                    p10, p50, p90 = (
                        _limit(_quantile(values, probability) + bias, request)
                        for probability in (_P10, _P50, _P90)
                    )
                    cached_profiles[key] = (p10, p50, p90, len(values))
                p10, p50, p90, count = cached_profiles[key]
                points.append(ForecastPoint(interval, p50, p10, p90, method, count))
            elif latest is not None and interval.start - latest.interval.end <= options.max_persistence_age:
                points.append(ForecastPoint(
                    interval, _limit(latest.quantity.value, request), method="persistence", sample_count=1,
                ))
            else:
                points.append(ForecastPoint(
                    interval, _limit(_cold_start(request, slot), request),
                    method="configured_default", sample_count=0,
                ))
    model_version = f"offline-{model}/1"
    confidence = "point_only"
    if all(point.p10 is not None for point in points):
        confidence = "empirical_uncalibrated"
    elif any(point.p10 is not None for point in points):
        confidence = "partial_empirical_uncalibrated"
    data_digest = _digest([
        [item.observation_id, item.interval.start.isoformat(), item.available_at.isoformat(),
         str(item.quantity.value), item.source, item.parents] for item in usable
    ])
    point_signature = [
        [point.interval.start.isoformat(), point.interval.end.isoformat(), str(point.p50.value),
         str(point.p10.value) if point.p10 is not None else None,
         str(point.p90.value) if point.p90 is not None else None, point.method, point.sample_count]
        for point in points
    ]
    identity = _digest([
        request.signal_id, request.target, request.issued_at.isoformat(), request.configuration_revision,
        request.input_revision, model_version, data_digest, point_signature,
    ])
    return ForecastSnapshot(
        identity, request.signal_id, request.issued_at, request.configuration_revision, "local_offline",
        tuple(points), model_version=model_version, input_revision=request.input_revision,
        confidence=confidence, provenance=(f"eligible_observations_sha256:{data_digest}",),
    )


@dataclass(frozen=True, slots=True)
class ForecastScore:
    count: int
    mae: Decimal | None
    rmse: Decimal | None
    wape: Decimal | None
    interval_count: int
    interval_coverage: Decimal | None
    mean_quantile_loss: Decimal | None


@dataclass(frozen=True, slots=True)
class BenchmarkResult:
    model: BaselineModel
    vintage_ids: tuple[str, ...]
    score: ForecastScore


def _pinball(prediction: Decimal, observation: Decimal, probability: Decimal) -> Decimal:
    error = observation - prediction
    return max(probability * error, (probability - 1) * error)


def _score(
    forecasts: Iterable[ForecastSnapshot], actuals: dict[TimeInterval, HistoricalPoint]
) -> ForecastScore:
    count = interval_count = covered = 0
    absolute = squares = demand = quantile_loss = Decimal(0)
    with localcontext(prec=34):
        for snapshot in forecasts:
            for point in snapshot.points:
                actual = actuals.get(point.interval)
                if actual is None or actual.quantity.unit is not point.p50.unit:
                    continue
                observation = actual.quantity.value
                error = observation - point.p50.value
                count += 1
                absolute += abs(error)
                squares += error * error
                demand += abs(observation)
                if point.p10 is not None and point.p90 is not None:
                    interval_count += 1
                    covered += int(point.p10.value <= observation <= point.p90.value)
                    quantile_loss += (
                        _pinball(point.p10.value, observation, _P10)
                        + _pinball(point.p50.value, observation, _P50)
                        + _pinball(point.p90.value, observation, _P90)
                    )
        return ForecastScore(
            count, absolute / count if count else None, (squares / count).sqrt() if count else None,
            absolute / demand if demand else None, interval_count,
            Decimal(covered) / interval_count if interval_count else None,
            quantile_loss / (interval_count * 3) if interval_count else None,
        )


def benchmark(
    origins: Iterable[ForecastRequest],
    history: Iterable[HistoricalPoint],
    actuals: Iterable[HistoricalPoint],
    *,
    models: tuple[BaselineModel, ...] = (BaselineModel.PERSISTENCE, BaselineModel.SEASONAL),
    options: BaselineOptions = BaselineOptions(),
) -> tuple[BenchmarkResult, ...]:
    """Compare forecasts against one set of outcomes over common chronological origins."""
    requests = tuple(islice(origins, _MAX_ORIGINS + 1))
    if not 1 <= len(requests) <= _MAX_ORIGINS:
        raise ValueError("the number of forecast origins is out of bounds")
    signal = requests[0].signal_id
    if (
        any(item.signal_id != signal or item.target is not requests[0].target for item in requests)
        or any(a.issued_at >= b.issued_at for a, b in zip(requests, requests[1:]))
    ):
        raise ValueError("benchmark origins must be chronological and share the same target")
    models = tuple(BaselineModel(model) for model in models)
    if not models or len(set(models)) != len(models):
        raise ValueError("benchmark models must be present and distinct")
    observations = _bounded_history(history)
    target_unit = requests[0].target.unit
    outcomes = _latest_points(
        item for item in _bounded_history(actuals)
        if item.signal_id == signal and item.quantity.unit is target_unit
        and (target_unit is not Unit.KW or item.quantity.value >= 0)
    )
    results = []
    for model in models:
        forecasts = tuple(
            issue_forecast(request, observations, model=model, options=options) for request in requests
        )
        results.append(BenchmarkResult(
            model, tuple(snapshot.snapshot_id for snapshot in forecasts), _score(forecasts, outcomes),
        ))
    return tuple(results)
