"""Offline chronological evaluation using the shared baseline forecast model."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, localcontext
from itertools import islice

from custom_components.effihavex_ai.ehx_core.engineering import Unit
from custom_components.effihavex_ai.ehx_core.forecast_baseline import (
    BaselineOptions,
    ForecastRequest,
    HistoricalPoint,
    bounded_history,
    decompose_base_load,
    issue_forecast,
    latest_points,
)
from custom_components.effihavex_ai.ehx_core.forecast_wire import BaselineModel, ForecastTarget
from custom_components.effihavex_ai.ehx_core.forecasts import ForecastSnapshot
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval

__all__ = [
    "BaselineModel", "BaselineOptions", "BenchmarkResult", "ForecastRequest", "ForecastScore",
    "ForecastTarget", "HistoricalPoint", "benchmark", "decompose_base_load", "issue_forecast",
]

_MAX_ORIGINS = 128
_P10, _P50, _P90 = Decimal("0.1"), Decimal("0.5"), Decimal("0.9")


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
    observations = bounded_history(history)
    target_unit = requests[0].target.unit
    outcomes = latest_points(
        item for item in bounded_history(actuals)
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
