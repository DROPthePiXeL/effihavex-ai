"""Verify advisory Recorder coverage against the pinned Home Assistant harness."""

from datetime import UTC, datetime, timedelta, timezone
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant", reason="requires the Home Assistant test environment")

from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant.components.recorder.common import async_recorder_block_till_done

from custom_components.effihavex_ai.advisory_history import _hour_starts, async_read_advisory_history


_START = datetime(2026, 12, 6, 12, tzinfo=UTC)
_HOUR = timedelta(hours=1)


def _row(start: datetime, **overrides) -> dict:
    return {"start": start.timestamp(), "end": (start + _HOUR).timestamp(),
            "mean": 30.0, "min": 10.0, "max": 80.0, **overrides}


def test_complete_valid_buckets_and_nonphysical_values() -> None:
    end = _START + 3 * _HOUR
    valid = _row(_START)
    duplicates = [valid, valid]
    invalid = [
        _row(_START - _HOUR), _row(end), _row(_START + timedelta(minutes=5)),
        _row(_START + _HOUR, mean=float("nan")), _row(_START + _HOUR, mean=True),
        _row(_START + _HOUR, end=end.timestamp()),
    ]
    negative = _row(_START + _HOUR, mean=-10.0, min=-40.0)
    high_soc = _row(_START + 2 * _HOUR, max=102.0)

    assert _hour_starts(duplicates + invalid, "grid_power", _START, end) == {_START.timestamp()}
    assert _hour_starts([negative], "grid_power", _START, end) == {(_START + _HOUR).timestamp()}
    assert _hour_starts([negative], "grid_import", _START, end) == set()
    assert _hour_starts([high_soc], "soc", _START, end) == set()


@pytest.mark.asyncio
async def test_missing_optional_recorder_and_empty_configuration(hass: HomeAssistant) -> None:
    local_now = datetime(2026, 12, 13, 13, 59, tzinfo=timezone(timedelta(hours=1)))
    with patch("custom_components.effihavex_ai.advisory_history.get_instance") as get_instance:
        report = await async_read_advisory_history(hass, {}, configuration_revision="r1", now=local_now)
        assert report["status"] == "not_configured"
        report = await async_read_advisory_history(
            hass, {"grid_power": "sensor.grid"}, configuration_revision="r2", now=local_now,
        )
        get_instance.assert_not_called()
    assert report == {
        "schema_version": 1,
        "status": "recorder_unavailable",
        "start": _START.isoformat(),
        "end": (_START + timedelta(days=7)).isoformat(),
        "bucket_minutes": 60,
        "expected_buckets": 168,
        "configuration_revision": "r2",
        "signals": [],
    }


@pytest.mark.asyncio
async def test_recorder_statistics_are_scoped_by_selected_source_role_and_unit(
    recorder_mock, hass: HomeAssistant,
) -> None:
    now = dt_util.utcnow()
    end = now.replace(minute=0, second=0, microsecond=0)
    first = end - 2 * _HOUR
    last = end - _HOUR

    def seed(entity_id: str, unit: str, unit_class: str, rows: list[dict]) -> None:
        async_import_statistics(hass, {
            "statistic_id": entity_id, "source": "recorder", "name": None, "unit_of_measurement": unit,
            "unit_class": unit_class, "mean_type": StatisticMeanType.ARITHMETIC, "has_sum": False,
        }, rows)

    seed("sensor.import", "W", "power", [
        {"start": first, "mean": 500.0, "min": 0.0, "max": 800.0},
        {"start": last, "mean": 400.0, "min": -1.0, "max": 700.0},
        {"start": end, "mean": 400.0, "min": 0.0, "max": 700.0},
    ])
    seed("sensor.export", "kWh", "energy", [{"start": last, "mean": 0.5, "min": 0.0, "max": 0.8}])
    seed("sensor.unselected", "kW", "power", [{"start": last, "mean": 0.5, "min": 0.0, "max": 0.8}])
    await async_recorder_block_till_done(hass)
    report = await async_read_advisory_history(
        hass, {"grid_import": "sensor.import", "grid_export": "sensor.export"},
        configuration_revision="r3", now=now,
    )
    assert report["status"] == "checked"
    assert report["signals"] == [
        {"role": "grid_import", "buckets": 1, "first_bucket": first.isoformat(), "last_bucket": first.isoformat()},
        {"role": "grid_export", "buckets": 0, "first_bucket": None, "last_bucket": None},
    ]
