"""Offline baseline forecast, vintage provenance, and benchmark regression tests."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from custom_components.effihavex_ai.ehx_core.engineering import Quantity, Unit
from custom_components.effihavex_ai.ehx_core.forecasts import ForecastPoint
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval
from custom_components.effihavex_ai.storage import OperationalStore
from ehx_worker.forecast import (
    BaselineModel,
    BaselineOptions,
    ForecastRequest,
    ForecastTarget,
    HistoricalPoint,
    benchmark,
    decompose_base_load,
    issue_forecast,
)

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
MONDAY = datetime(2026, 2, 2, tzinfo=UTC)


def _interval(start: datetime) -> TimeInterval:
    return TimeInterval(start, start + HOUR)


def _history(
    start: datetime,
    value: int,
    *,
    available_at: datetime | None = None,
    signal_id: str = "base",
    revision: str = "original",
) -> HistoricalPoint:
    return HistoricalPoint(
        f"{signal_id}-{start.isoformat()}-{revision}",
        signal_id, _interval(start), Quantity(value, Unit.KW),
        available_at or start + HOUR, "synthetic_meter",
    )


def _request(
    issued: datetime = MONDAY, *, delay: timedelta = timedelta(), count: int = 1
) -> ForecastRequest:
    return ForecastRequest(
        "base", ForecastTarget.BASE_LOAD, issued,
        tuple(_interval(issued + delay + offset * HOUR) for offset in range(count)),
        "configuration-1", "input-1", Quantity("2.25", Unit.KW),
    )


def test_offline_cold_start_uses_configured_daily_profile_without_invented_uncertainty() -> None:
    request = replace(
        _request(delay=3 * HOUR, count=2),
        daily_profile=tuple(Quantity(hour, Unit.KW) for hour in range(24)),
    )
    snapshot = issue_forecast(request, ())
    assert snapshot == issue_forecast(request, ())
    assert snapshot.valid_from == MONDAY + 3 * HOUR
    assert snapshot.horizon == 2 * HOUR
    assert snapshot.source == "local_offline"
    assert snapshot.input_revision == "input-1"
    assert snapshot.confidence == "point_only"
    assert [point.p50.value for point in snapshot.points] == [3, 4]
    assert all(point.p10 is None and point.p90 is None for point in snapshot.points)


def test_weekly_profile_returns_ordered_quantiles_and_is_order_independent() -> None:
    request = _request(delay=2 * HOUR)
    history = [
        _history(request.intervals[0].start - timedelta(weeks=4 - index), value)
        for index, value in enumerate((1, 2, 3, 4))
    ]
    history.append(_history(MONDAY - DAY + 2 * HOUR, 999))
    snapshot = issue_forecast(request, history)
    assert issue_forecast(request, reversed(history)) == snapshot
    point = snapshot.points[0]
    assert point.method == "weekly_profile"
    assert point.sample_count == 4
    assert (point.p10.value, point.p50.value, point.p90.value) == (
        Decimal("1.3"), Decimal("2.5"), Decimal("3.7"),
    )
    assert snapshot.confidence == "empirical_uncalibrated"
    assert snapshot.provenance[0].startswith("eligible_observations_sha256:")
    with pytest.raises(ValueError, match="P10"):
        ForecastPoint(point.interval, Quantity(1, Unit.KW), Quantity(2, Unit.KW), Quantity(3, Unit.KW))


def test_forecast_does_not_observe_future_rows_or_late_revisions() -> None:
    request = _request()
    latest = _history(MONDAY - HOUR, 1)
    future = _history(MONDAY, 9999)
    late_correction = _history(MONDAY - HOUR, 999, revision="late", available_at=MONDAY + DAY)
    foreign_signal = _history(MONDAY - HOUR, 75, signal_id="controlled-ev")
    expected = issue_forecast(request, (latest,))
    assert expected.points[0].p50.value == 1
    assert issue_forecast(request, (late_correction, latest, future, foreign_signal)) == expected

    next_issue = _request(MONDAY + DAY)
    options = BaselineOptions(max_persistence_age=2 * DAY)
    revised = issue_forecast(next_issue, (latest, late_correction), options=options)
    assert revised.points[0].p50.value == 999
    assert revised.snapshot_id != expected.snapshot_id


def test_issued_quantiles_and_provenance_round_trip_as_immutable_vintage(tmp_path) -> None:
    request = _request()
    history = tuple(_history(MONDAY - index * DAY, index) for index in range(1, 5))
    snapshot = issue_forecast(request, history)
    assert snapshot.points[0].p10 is not None
    available = MONDAY + timedelta(minutes=5)
    store = OperationalStore(tmp_path / "forecasts.sqlite")
    store.record_forecast(snapshot, available_at=available)
    store.record_forecast(snapshot, available_at=available)
    assert store.forecast_at("base", as_of=MONDAY) is None
    assert store.forecast_at("base", as_of=available) == snapshot
    with pytest.raises(ValueError, match="conflicts"):
        store.record_forecast(replace(snapshot, input_revision="changed"), available_at=available)
    assert store.forecast_at("base", as_of=available) == snapshot


def test_newest_available_observation_overrides_older_conflict_in_any_order() -> None:
    start = MONDAY - 4 * HOUR
    old1 = _history(start, 1, revision="old-1")
    old2 = _history(start, 2, revision="old-2")
    new = _history(start, 3, revision="latest", available_at=MONDAY - HOUR)
    assert issue_forecast(_request(), (old1, old2, new)) == issue_forecast(_request(), (new, old2, old1))
    assert issue_forecast(_request(), (old1, old2, new)).points[0].p50.value == 3
    with pytest.raises(ValueError, match="conflicting observations"):
        issue_forecast(_request(), (old1, old2))


def test_native_forecast_pair_rolls_back_on_conflict_and_retries_atomically(tmp_path) -> None:
    store = OperationalStore(tmp_path / "forecasts.sqlite")
    forecast = issue_forecast(_request(), (_history(MONDAY - HOUR, 1),))
    load = replace(forecast, signal_id="recorder:base_load", snapshot_id="load")
    pv = replace(forecast, signal_id="recorder:pv", snapshot_id="pv")
    store.record_recorder_forecasts((load,), MONDAY)
    with pytest.raises(ValueError, match="conflicts"):
        store.record_recorder_forecasts((pv, replace(load, input_revision="changed")), MONDAY)
    assert store.forecast_at("recorder:pv", as_of=MONDAY) is None
    store.record_recorder_forecasts((pv, load), MONDAY)
    assert store.recorder_forecast_history("recorder:pv", start=MONDAY, as_of=MONDAY) == ((pv, MONDAY),)


def test_validation_gap_and_bounded_persistence_fall_back_to_default() -> None:
    last = _history(MONDAY - HOUR, 1)
    options = BaselineOptions(max_persistence_age=HOUR)
    points = issue_forecast(_request(count=3), (last,), options=options).points
    assert [point.method for point in points] == ["persistence", "persistence", "configured_default"]
    options = replace(options, validation_gap=timedelta(minutes=1))
    point = issue_forecast(_request(), (last,), options=options).points[0]
    assert point.p50.value == Decimal("2.25")


def test_adaptive_variant_uses_only_causal_residuals_and_applies_limit() -> None:
    history = tuple(
        _history(MONDAY - (5 - index) * DAY, value) for index, value in enumerate((2, 2, 2, 2, 4))
    )
    request = replace(_request(), default=Quantity(2, Unit.KW), upper_bound=Quantity("2.2", Unit.KW))
    seasonal = issue_forecast(request, history)
    adaptive = issue_forecast(request, history, model=BaselineModel.SEASONAL_EWMA)
    assert seasonal.points[0].p50.value == 2
    assert adaptive.points[0].p50.value == Decimal("2.2")
    assert adaptive.points[0].p90.value == Decimal("2.2")
    assert adaptive.model_version != seasonal.model_version


def test_local_profiles_preserve_both_fall_dst_intervals() -> None:
    warsaw = ZoneInfo("Europe/Warsaw")
    issued = datetime(2026, 10, 25, tzinfo=UTC)
    request = replace(
        _request(issued, count=3), zone=warsaw,
        daily_profile=tuple(Quantity(hour, Unit.KW) for hour in range(24)),
    )
    points = issue_forecast(request, ()).points
    assert [point.p50.value for point in points] == [2, 2, 3]
    assert [point.interval.start.astimezone(warsaw).fold for point in points] == [0, 1, 0]
    assert points[0].interval.end == points[1].interval.start


def test_measured_base_load_keeps_latest_availability_and_parent_evidence() -> None:
    start = MONDAY - 6 * HOUR
    total = _history(start, 5, signal_id="gross")
    ev = _history(start, 3, signal_id="ev", available_at=start + 2 * HOUR)
    heat = _history(start, 1, signal_id="heat")
    result = decompose_base_load(total, (heat, ev), signal_id="base")
    assert result == decompose_base_load(total, (ev, heat), signal_id="base")
    assert result.quantity == Quantity(1, Unit.KW)
    assert result.available_at == ev.available_at
    assert result.parents == (total.observation_id, ev.observation_id, heat.observation_id)
    with pytest.raises(ValueError, match="coincident"):
        decompose_base_load(total, (_history(start + HOUR, 1, signal_id="ev"),), signal_id="base")
    with pytest.raises(ValueError, match="non-negative demand"):
        decompose_base_load(total, (_history(start, 6, signal_id="ev"),), signal_id="base")


def test_comparative_benchmark_uses_same_outcomes_and_handles_zero_denominator() -> None:
    requests = (_request(), _request(MONDAY + DAY))
    history = (
        _history(MONDAY - DAY, 0), _history(MONDAY - 2 * DAY, 0), _history(MONDAY - 3 * DAY, 0),
        _history(MONDAY - HOUR, 5), _history(MONDAY + DAY - HOUR, 5),
    )
    outcomes = (_history(MONDAY, 0), _history(MONDAY + DAY, 0, signal_id="outside"))
    persistence, seasonal = benchmark(requests, history, outcomes)
    assert persistence.score.count == seasonal.score.count == 1
    assert persistence.score.mae == persistence.score.rmse == 5
    assert persistence.score.wape is seasonal.score.wape is None
    assert seasonal.score.mae == 0
    assert seasonal.score.interval_coverage == 1
    assert seasonal.score.mean_quantile_loss == 0
    assert persistence.score.interval_coverage is None
    assert len(set(seasonal.vintage_ids)) == 2
    with pytest.raises(ValueError, match="chronological"):
        benchmark(reversed(requests), history, outcomes)
