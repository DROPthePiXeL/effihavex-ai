"""Verify read-only shadow decisions, historical publication and evaluation in HA."""

from asyncio import Event, wait_for
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant", reason="requires the Home Assistant test environment")

from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.recorder.common import async_recorder_block_till_done

from custom_components.effihavex_ai.const import (
    CONFIG_MINOR_VERSION, CONF_FORECASTS, CONF_OPERATING_MODE, CONF_RESOURCE_PROFILE,
    CONF_SIMULATION_STEP, CONF_TARIFFS, CONF_TARIFFS_SAVED_AT, DOMAIN,
)

pytestmark = pytest.mark.asyncio
_NOW = datetime(2026, 2, 10, 11, 23, tzinfo=UTC)
_HOUR = timedelta(hours=1)
_FIRST = _NOW.replace(minute=0) + _HOUR
_ARGS = {"device_entity_id": "sensor.pump", "power_kw": "1", "duration_hours": 1, "horizon_hours": 2}


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir):
    return hass_tmp_config_dir


def _catalog(rate="0.75"):
    return {"schema_version": 1, "profiles": [{
        "id": "home", "name": "Home", "currency": "PLN",
        "import_price": {"mode": "manual", "value": rate},
        "export_price": {"mode": "manual", "value": "0.20"},
    }], "active_profile_id": "home"}


async def _setup(hass, mode="monitor"):
    entry = MockConfigEntry(
        domain=DOMAIN, minor_version=CONFIG_MINOR_VERSION,
        data={CONF_OPERATING_MODE: mode, CONF_RESOURCE_PROFILE: "balanced", CONF_SIMULATION_STEP: 15},
        options={
            CONF_FORECASTS: {"schema_version": 1, "settings": {
                "pv_entity_id": "sensor.solar", "base_load_entity_id": "sensor.base",
            }},
            CONF_TARIFFS: _catalog(), CONF_TARIFFS_SAVED_AT: (_NOW - _HOUR).isoformat(),
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    for role in ("solar", "base", "pump"):
        hass.states.async_set(f"sensor.{role}", "0", {"unit_of_measurement": "W"})
    return entry


async def _call(client, command, **kwargs):
    await client.send_json_auto_id({"type": f"{DOMAIN}/shadow/{command}", **kwargs})
    return await client.receive_json()


def _seed(hass, name, values, days=(0,)):
    async_import_statistics(hass, {
        "statistic_id": f"sensor.{name}", "source": "recorder", "name": None, "has_sum": False,
        "mean_type": StatisticMeanType.ARITHMETIC, "unit_class": "power", "unit_of_measurement": "W",
    }, [{"start": _FIRST - day * 24 * _HOUR + i * _HOUR, "mean": float(w), "min": float(w), "max": float(w)}
        for day in days for i, w in enumerate(values)])


async def test_shadow_recorder_metered_outcome_and_publication(recorder_mock, hass, hass_ws_client):
    entry = await _setup(hass)
    client = await hass_ws_client()
    _seed(hass, "base", [400, 400], (3, 2, 1))
    _seed(hass, "solar", [0, 1400], (3, 2, 1))
    await async_recorder_block_till_done(hass)
    with patch.object(dt_util, "utcnow", return_value=_NOW):
        with patch.object(type(hass.services), "async_call", autospec=True) as calls:
            response = await _call(client, "record", **_ARGS)
            calls.assert_not_called()
        assert response["success"], response
        proposal = response["result"]["records"][0]
        assert proposal["status"] == "pending" and proposal["start"] == (_FIRST + _HOUR).isoformat()
        assert proposal["expected_cost"] == "0.2" and proposal["expected_savings"] == "0.55"
        assert "rates" not in proposal and "forecasts" not in proposal
        args = {"record_id": proposal["id"]}
        assert (await _call(client, "evaluate", **args))["error"]["code"] == "not_due"

    hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_TARIFFS: _catalog("5.00")})
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert (await _call(client, "dashboard"))["result"]["records"] == [proposal]
    _seed(hass, "base", [400, 400])
    _seed(hass, "solar", [0, 1200])
    await async_recorder_block_till_done(hass)
    with patch.object(dt_util, "utcnow", return_value=_FIRST + 2 * _HOUR):
        gap = (await _call(client, "evaluate", **args))["result"]["records"][0]
        assert gap["reason"] == "measurement_gap" and gap["outcome"] is None
    _seed(hass, "pump", [1000, 0])
    await async_recorder_block_till_done(hass)
    with patch.object(dt_util, "utcnow", return_value=_FIRST + 3 * _HOUR):
        with patch.object(type(hass.services), "async_call", autospec=True) as calls:
            result = await _call(client, "evaluate", **args)
            calls.assert_not_called()
        assert result["success"], result
        record = result["result"]["records"][0]
        assert record["status"] == "evaluated" and "observations" not in record
        outcome = record["outcome"].copy()
        # HA converts 1400 W through a binary float before returning the kW average.
        assert float(outcome.pop("pv_mae_kw")) == pytest.approx(0.1, abs=1e-12)
        assert outcome == {
            "actual_kwh": "1", "proposed_kwh": "1", "actual_cost": "0.75", "proposed_cost": "0.31",
            "benefit": "0.44", "actual_peak_kw": "1.4", "proposed_peak_kw": "0.4",
            "actual_pv_kwh": "0", "proposed_pv_kwh": "0.8",
            "base_mae_kw": "0", "forecast_hours": 2,
            "energy_delta_kwh": "0", "energy_rel_error": "0", "equivalence_tolerance_kwh": "0",
            "meter_accuracy_class": "exact", "benefit_reliable": True,
            "data_quality": "exact", "base_load_overlap_warning": False,
        }
        assert (await _call(client, "evaluate", **args))["result"]["records"] == [record]


async def test_shadow_authorization_distinct_sensor_and_stop(hass, hass_ws_client, hass_read_only_access_token):
    entry = await _setup(hass)
    client = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    for command, args in (("dashboard", {}), ("record", _ARGS), ("evaluate", {"record_id": "a" * 32})):
        assert (await _call(viewer, command, **args))["error"]["code"] == "unauthorized"
    dashboard = (await _call(client, "dashboard"))["result"]
    sources = {choice["entity_id"] for choice in dashboard["sources"]}
    assert "sensor.pump" in sources and not sources.intersection({"sensor.base", "sensor.solar"})
    for entity in ("sensor.base", "sensor.solar", "sensor.unknown", "switch.relay"):
        assert not (await _call(client, "record", **{**_ARGS, "device_entity_id": entity}))["success"]
    original = entry.runtime_data.timeline.async_compare
    started, resume = Event(), Event()

    async def delayed(request):
        started.set()
        await resume.wait()
        return await original(request)

    with patch.object(entry.runtime_data.timeline, "async_compare", delayed):
        pending = hass.async_create_task(_call(client, "record", **_ARGS))
        try:
            await wait_for(started.wait(), 5)
            await entry.runtime_data.advisory.async_stop("admin")
        finally:
            resume.set()
        assert (await pending)["error"]["code"] == "stopped"
    assert (await _call(client, "record", **_ARGS))["error"]["code"] == "stopped"
    assert (await _call(client, "dashboard"))["result"]["records"] == []


async def test_shadow_never_accepts_simulation_meters(hass, hass_ws_client):
    await _setup(hass, "simulation")
    client = await hass_ws_client()
    assert (await _call(client, "record", **_ARGS))["error"]["code"] == "mode_unavailable"


async def test_shadow_stale_record_cannot_read_new_mapping(recorder_mock, hass, hass_ws_client):
    entry = await _setup(hass)
    client = await hass_ws_client()
    _seed(hass, "base", [400, 400], (3, 2, 1))
    _seed(hass, "solar", [0, 1400], (3, 2, 1))
    await async_recorder_block_till_done(hass)
    with patch.object(dt_util, "utcnow", return_value=_NOW):
        response = await _call(client, "record", **_ARGS)
        proposal = response["result"]["records"][0]
    hass.states.async_set("sensor.other", "25", {"unit_of_measurement": "W"})
    controller = entry.runtime_data.forecasts
    controller.configure({"pv_entity_id": "sensor.other", "base_load_entity_id": "sensor.base"}, controller.revision)
    with (
        patch.object(dt_util, "utcnow", return_value=_FIRST + 3 * _HOUR),
        patch("custom_components.effihavex_ai.shadow_runtime._read_hourly_history") as read,
    ):
        response = await _call(client, "evaluate", record_id=proposal["id"])
        assert response["error"]["code"] == "stale_configuration"
        read.assert_not_called()


async def test_shadow_stop_during_store_rolls_back(recorder_mock, hass, hass_ws_client):
    entry = await _setup(hass)
    client = await hass_ws_client()
    _seed(hass, "base", [400, 400], (3, 2, 1))
    _seed(hass, "solar", [0, 1400], (3, 2, 1))
    await async_recorder_block_till_done(hass)
    store = entry.runtime_data.shadow._store
    save = type(store).async_save

    async def save_and_stop(self, data, *args, **kwargs):
        await save(self, data, *args, **kwargs)
        if self is store and data:
            await entry.runtime_data.advisory.async_stop("admin")

    with (
        patch.object(dt_util, "utcnow", return_value=_NOW),
        patch.object(type(store), "async_save", save_and_stop),
    ):
        response = await _call(client, "record", **_ARGS)
        assert response["error"]["code"] == "stopped"
    assert (await _call(client, "dashboard"))["result"]["records"] == []
