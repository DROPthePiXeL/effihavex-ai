"""Independent hourly forecast error fixtures for the native Recorder workflow."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from custom_components.effihavex_ai.ehx_core.engineering import Quantity, Unit
from custom_components.effihavex_ai.ehx_core.forecast_baseline import HistoricalPoint
from custom_components.effihavex_ai.ehx_core.forecasts import ForecastPoint, ForecastSnapshot
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval
from custom_components.effihavex_ai.forecast_accuracy import forecast_accuracy


_START = datetime(2026, 12, 12, 9, tzinfo=UTC)
_HOUR = timedelta(hours=1)
_SOURCE = "recorder_hourly_mean"


def _interval(hour: int) -> TimeInterval:
    return TimeInterval(_START + hour * _HOUR, _START + (hour + 1) * _HOUR)


def _actual(hour: int, value: float, role: str = "pv") -> HistoricalPoint:
    interval = _interval(hour)
    return HistoricalPoint(f"actual-{hour}", role, interval, Quantity(value, Unit.KW), interval.end, _SOURCE)


def _issue(name: str, issued: datetime, *values: float) -> ForecastSnapshot:
    return ForecastSnapshot(
        name, "recorder:pv", issued, "rev", _SOURCE,
        tuple(ForecastPoint(_interval(hour), Quantity(value, Unit.KW), method="daily_profile", sample_count=4)
              for hour, value in enumerate(values)),
    )


def test_latest_timely_issue_per_hour_without_duplicate_weight_or_missing_data() -> None:
    older = _issue("old", _START - 2 * _HOUR, 0.5, 1, 100, 8)
    newer = _issue("new", _START - _HOUR, 9, 3.25, 100)
    wrong_revision = replace(newer, snapshot_id="wrong", configuration_revision="revised")
    vintages = [
        (wrong_revision, _START),
        (newer, _START + timedelta(seconds=1)),
        (older, _START),
        (older, _START),
    ]
    actuals = (_actual(0, 0), _actual(1, 4), _actual(1, 4), _actual(3, 10))
    # Newer issue missed hour zero and has no hour three. Hour two has no observation.
    expected = (0.5 + 0.75 + 2.0) / 3
    assert forecast_accuracy(vintages, actuals, revision="rev") == {"hours": 3, "mae_kw": expected}
    assert forecast_accuracy(vintages, actuals, revision="other") is None


def test_matching_roles_and_real_zeros_are_scored_without_fallback_defaults() -> None:
    pv = _issue("pv", _START - _HOUR, 0)
    persistence = replace(pv.points[0], method="persistence", sample_count=1)
    load = replace(pv, signal_id="recorder:base_load", points=(persistence,))
    actuals = (_actual(0, 0, "base_load"),)
    assert forecast_accuracy([(pv, _START)], actuals, revision="rev") is None
    assert forecast_accuracy([(load, _START)], actuals, revision="rev") == {"hours": 1, "mae_kw": 0.0}
    invalid = (
        replace(persistence, method="configured_default", sample_count=0),
        replace(persistence, method=None),
        replace(persistence, quantity=Quantity(-1, Unit.KW)),
        replace(persistence, quantity=Quantity(1, Unit.KWH)),
    )
    for point in invalid:
        forecast = replace(load, points=(point,))
        assert forecast_accuracy([(forecast, _START)], actuals, revision="rev") is None
    assert forecast_accuracy([(replace(pv, points=(persistence,)), _START)], (_actual(0, 0),), revision="rev") is None


def test_unqualified_evidence_does_not_contribute_to_accuracy() -> None:
    actual = _actual(0, 1)
    forecast = _issue("issued", _START - _HOUR, 1)
    for observations in (
        (), (actual, _actual(0, 2)), (_actual(0, -1),),
        (replace(actual, quantity=Quantity(1, Unit.KWH)),),
        (replace(actual, source="synthetic"),),
    ):
        assert forecast_accuracy([(forecast, _START)], observations, revision="rev") is None
    for snapshot, available in (
        (forecast, _START - 2 * _HOUR),
        (forecast, _START + timedelta(microseconds=1)),
        (replace(forecast, source="offline"), _START),
    ):
        assert forecast_accuracy([(snapshot, available)], (actual,), revision="rev") is None
    for interval in (
        TimeInterval(_START, _START + timedelta(minutes=30)),
        TimeInterval(_START + timedelta(minutes=10), _START + timedelta(minutes=70)),
    ):
        shifted = replace(forecast, points=(replace(forecast.points[0], interval=interval),))
        observed = replace(actual, interval=interval, available_at=interval.end)
        assert forecast_accuracy([(shifted, _START)], (observed,), revision="rev") is None
