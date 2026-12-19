"""Verify the forecast input gates against Home Assistant Recorder."""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant", reason="requires the Home Assistant test environment")

from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant.components.recorder.common import async_recorder_block_till_done
from sqlalchemy.exc import SQLAlchemyError

from custom_components.effihavex_ai.ehx_core.engineering import Unit
from custom_components.effihavex_ai.forecast_history import _hourly_points, async_read_forecast_history


_START = datetime(2026, 12, 1, tzinfo=UTC)
_HOUR = timedelta(hours=1)


def _row(start: datetime, **overrides) -> dict:
    return {"start": start.timestamp(), "end": (start + _HOUR).timestamp(),
            "min": 0.0, "mean": 1.5, "max": 2.0, **overrides}


def test_distinct_closed_hours_and_causal_availability() -> None:
    end = _START + 14 * 24 * _HOUR
    available = end + timedelta(minutes=10)
    rows = [
        _row(end - _HOUR), _row(_START - _HOUR), _row(end), _row(_START, mean=0.0),
        _row(_START + timedelta(minutes=30)), _row(_START + _HOUR, mean=1),
        _row(_START + _HOUR, mean=2), _row(_START + _HOUR, mean=1),
        _row(_START + 2 * _HOUR, end=end.timestamp()),
        _row(_START + 3 * _HOUR, min=-0.1), _row(_START + 4 * _HOUR, mean=3),
        _row(_START + 5 * _HOUR, mean=float("nan")), _row(_START + 6 * _HOUR, min=False),
        _row(_START + 7 * _HOUR, max=float("inf")), _row(_START + 8 * _HOUR, min=None),
        _row(_START + 9 * _HOUR, mean=0.1, min=0.2),
        _row(_START + 10 * _HOUR, max=1_000_001),
    ]
    points = _hourly_points(rows, "pv", _START, end, available)
    assert [point.interval.start for point in points] == [_START, end - _HOUR]
    assert [point.quantity.value for point in points] == [0, Decimal("1.5")]
    assert all(point.available_at == available and point.signal_id == "pv" for point in points)
    early = _hourly_points(rows, "pv", _START, end, available - _HOUR)
    assert [point.interval.start for point in early] == [_START]
    assert _hourly_points([rows[0]] * 337, "pv", _START, end, available) == ()


@pytest.mark.asyncio
async def test_history_requires_explicit_sources_and_ready_recorder(hass: HomeAssistant) -> None:
    local_now = datetime(2026, 12, 15, 1, 23, tzinfo=timezone(timedelta(hours=1)))
    with patch("custom_components.effihavex_ai.forecast_history.get_instance") as get_instance:
        empty = await async_read_forecast_history(hass, {}, now=local_now)
        assert not empty.series
        for invalid in (
            {"pv": "switch.solar"}, {"grid": "sensor.grid"},
            {"pv": "sensor.one", "base_load": "sensor.one"},
        ):
            with pytest.raises(ValueError):
                await async_read_forecast_history(hass, invalid, now=local_now)
        report = await async_read_forecast_history(hass, {"pv": "sensor.pv"}, now=local_now)
        get_instance.assert_not_called()
    assert report.status == "recorder_unavailable" and not report.series
    assert report.start == _START and report.end == _START + timedelta(days=14)
    assert report.available_at is None


@pytest.mark.asyncio
async def test_real_recorder_converts_selected_means_and_excludes_invalid_hours(
    recorder_mock, hass: HomeAssistant,
) -> None:
    now = dt_util.utcnow()
    end = now.replace(minute=0, second=0, microsecond=0)
    first, last = end - 2 * _HOUR, end - _HOUR

    def seed(entity_id: str, unit: str, unit_class: str | None, rows: list[dict]) -> None:
        async_import_statistics(hass, {
            "statistic_id": entity_id, "source": "recorder", "name": None, "unit_of_measurement": unit,
            "unit_class": unit_class, "mean_type": StatisticMeanType.ARITHMETIC, "has_sum": False,
        }, rows)

    # Display units differ in both directions from the persisted statistics.
    hass.states.async_set("sensor.pv", "0.1", {"unit_of_measurement": "kW"})
    hass.states.async_set("sensor.load", "750", {"unit_of_measurement": "W"})
    seed("sensor.pv", "W", "power", [
        {"start": first, "mean": 500.0, "min": 0.0, "max": 750.0},
        {"start": last, "mean": 400.0, "min": -1.0, "max": 700.0},
        {"start": end, "mean": 400.0, "min": 0.0, "max": 700.0},
    ])
    seed("sensor.load", "kW", "power", [
        {"start": first, "mean": 0.75, "min": 0.25, "max": 1.5},
        {"start": last, "mean": 0.0, "min": 0.0, "max": 0.0},
    ])
    seed("sensor.energy", "kWh", "energy", [{"start": last, "mean": 1.0, "min": 0.0, "max": 1.0}])
    seed("sensor.legacy", "W", None, [{"start": last, "mean": 250.0, "min": 0.0, "max": 600.0}])
    await async_recorder_block_till_done(hass)
    report = await async_read_forecast_history(hass, {"pv": "sensor.pv", "base_load": "sensor.load"}, now=now)
    assert report.status == "ready" and report.available_at >= now
    assert report.end == end and report.start == end - timedelta(days=14)
    assert {role: series.count for role, series in report.series.items()} == {"pv": 1, "base_load": 2}
    assert report.series["pv"].points[0].quantity.value == Decimal("0.5")
    assert [item.quantity.value for item in report.series["base_load"].points] == [Decimal("0.75"), 0]
    for role, series in report.series.items():
        assert series.status == "ready"
        for point in series.points:
            assert point.signal_id == role and point.quantity.unit == Unit.KW
            assert point.available_at == report.available_at and point.source == "recorder_hourly_mean"
    unavailable = await async_read_forecast_history(
        hass, {"pv": "sensor.missing", "base_load": "sensor.energy"}, now=now,
    )
    assert unavailable.series["pv"].status == "missing_metadata"
    assert unavailable.series["base_load"].status == "incompatible_metadata"
    legacy = await async_read_forecast_history(hass, {"pv": "sensor.legacy"}, now=now)
    assert legacy.series["pv"].points[0].quantity.value == Decimal("0.25")
    with patch("homeassistant.components.recorder.statistics.get_metadata", side_effect=SQLAlchemyError):
        outage = await async_read_forecast_history(hass, {"pv": "sensor.pv"}, now=now)
    assert outage.status == "query_failed" and not outage.series
