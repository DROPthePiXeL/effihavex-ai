"""One real Recorder source at a time in the isolated Home Assistant harness."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant", reason="requires the Home Assistant test environment")

from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.helpers.recorder import get_instance
from homeassistant.util import dt as dt_util
from pytest_homeassistant.components.recorder.common import async_recorder_block_till_done

from custom_components.effihavex_ai.advisory_history import async_read_observer_history

pytestmark = pytest.mark.asyncio
HOUR = timedelta(hours=1)
ENTITY = "sensor.test_import"


async def _read(hass, end, metric="import", unit="kWh", days=1):
    return await async_read_observer_history(
        hass, entity_id=ENTITY, metric=metric, unit=unit,
        source_id="opaque", now=end, days=days,
    )


async def test_history_without_recorder_is_explicit(hass):
    result = await _read(hass, dt_util.utcnow(), days=30)
    assert result["status"] == "unavailable" and result["reason"] == "recorder_unavailable"
    assert len(result["days"]) == 30 and all(row["value"] is None for row in result["days"])
    with pytest.raises(ValueError):
        await _read(hass, dt_util.utcnow(), days=31)


async def test_recorded_counter_midnights_and_exclusion(recorder_mock, hass):
    await hass.config.async_set_time_zone("UTC")
    end = dt_util.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    for hours, value, unit in ((-24, "1000000", "Wh"), (-12, "1004.25", "kWh"), (0, "1009", "kWh")):
        hass.states.async_set(ENTITY, value, {"unit_of_measurement": unit, "state_class": "total_increasing",
                                              "device_class": "energy"},
                              timestamp=(end + hours * HOUR).timestamp())
    hass.states.async_set("sensor.other_meter", "9000", {"unit_of_measurement": "kWh"},
                          timestamp=(end - HOUR).timestamp())
    await async_recorder_block_till_done(hass)
    result = await _read(hass, end)
    assert result["status"] == "checked", result
    assert "sensor." not in str(result) and result["timezone"] == "UTC"
    day = result["days"][0]
    assert day["value"] == 9 and [point["value"] for point in day["points"]] == [4.25, 4.75]
    with patch.object(get_instance(hass), "entity_filter", lambda entity_id: entity_id != ENTITY):
        unavailable = await _read(hass, end)
        assert unavailable["reason"] == "recorder_excluded"
        assert unavailable["days"][0]["value"] is None
    assert (await _read(hass, end))["days"][0]["value"] == 9


async def test_recorded_temperature_one_month_preserves_unknown_days(recorder_mock, hass):
    await hass.config.async_set_time_zone("UTC")
    end = dt_util.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    for days in range(8, 0, -1):
        hass.states.async_set(ENTITY, str(20 + days), {
            "unit_of_measurement": "°C", "state_class": "measurement", "device_class": "temperature",
        }, timestamp=(end - timedelta(days=days) + HOUR).timestamp())
    await async_recorder_block_till_done(hass)
    result = await _read(hass, end, "temperature", "°C", days=30)
    assert result["status"] == "partial", result
    assert [row["value"] for row in result["days"]] == [None] * 22 + list(range(28, 20, -1))
    assert all(not day["points"] for day in result["days"][:22])


async def test_statistical_energy_without_raw_samples(recorder_mock, hass):
    await hass.config.async_set_time_zone("UTC")
    end = dt_util.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    async_import_statistics(hass, {
        "statistic_id": ENTITY, "source": "recorder", "name": None, "unit_of_measurement": "Wh",
        "unit_class": "energy", "mean_type": StatisticMeanType.NONE, "has_sum": True,
    }, [{"start": end + i * HOUR, "sum": (100 + i) * 1000, "state": (1000 + i) * 1000}
        for i in range(-25, 0)])
    await async_recorder_block_till_done(hass)
    day = (await _read(hass, end))["days"][0]
    assert day["source_type"] == "statistics", day
    assert day["raw_coverage"] is None and day["coverage"] == 1
    assert day["value"] == 24 and day["unit"] == "kWh"


async def test_seven_day_and_partial_thirty_day_period_summary(recorder_mock, hass):
    await hass.config.async_set_time_zone("UTC")
    end = dt_util.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    attrs = {"unit_of_measurement": "kWh", "state_class": "total_increasing", "device_class": "energy"}
    for offset in range(8, -1, -1):
        hass.states.async_set(ENTITY, str(100 + (8 - offset) * 9), attrs,
                              timestamp=(end - timedelta(days=offset)).timestamp())
    await async_recorder_block_till_done(hass)
    week = await _read(hass, end, days=7)
    assert len(week["days"]) == 7 and week["status"] == "checked"
    assert week["period_summary"]["label_kind"] == "complete"
    assert week["period_summary"]["value"] == 63.0 and week["period_summary"]["partial"] is False
    month = await _read(hass, end, days=30)
    assert len(month["days"]) == 30 and month["status"] == "partial"
    ps = month["period_summary"]
    assert ps["measured_days"] == 8 and ps["missing_days"] == 22
    assert ps["partial"] is True and ps["value"] == 72.0 and ps["label_kind"] == "partial"
