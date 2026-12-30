"""Recorder integration and access boundaries for the model laboratory."""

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
    CONFIG_MINOR_VERSION, CONF_FORECASTS, CONF_OPERATING_MODE, CONF_RESOURCE_PROFILE, CONF_SIMULATION_STEP, DOMAIN,
)

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 2, 10, 11, 23, tzinfo=UTC)


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir):
    return hass_tmp_config_dir


async def _call(client, command, **kwargs):
    await client.send_json_auto_id({"type": f"{DOMAIN}/learning/{command}", **kwargs})
    return await client.receive_json()


async def _setup(hass, profile="balanced"):
    entry = MockConfigEntry(
        domain=DOMAIN, minor_version=CONFIG_MINOR_VERSION,
        data={CONF_OPERATING_MODE: "monitor", CONF_RESOURCE_PROFILE: profile, CONF_SIMULATION_STEP: 15},
        options={CONF_FORECASTS: {"schema_version": 1, "settings": {
            "pv_entity_id": "sensor.pv", "base_load_entity_id": "",
        }}},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})
    return entry


async def test_learning_authorized_benchmark_selection_and_reload(
    recorder_mock, hass, hass_ws_client, hass_read_only_access_token,
):
    entry = await _setup(hass)
    admin = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    initial = (await _call(admin, "dashboard"))["result"]
    assert initial["roles"] == ["pv"] and initial["eligible"]
    fields = {"role": "pv", "revision": initial["revision"]}
    mode = {"mode": "challenger", "challenger": "linear"}
    for cmd in ("dashboard", "select", "benchmark", "promote", "rollback"):
        args = {} if cmd == "dashboard" else {**fields, **(mode if cmd == "select" else {})}
        assert (await _call(viewer, cmd, **args))["error"]["code"] == "unauthorized"
    disabled = await _call(admin, "select", **fields, mode="disabled", challenger="profile")
    assert (await _call(admin, "benchmark", **fields))["error"]["code"] == "stale_configuration"
    fields["revision"] = disabled["result"]["revision"]
    assert (await _call(admin, "benchmark", **fields))["error"]["code"] == "training_disabled"
    saved = await _call(admin, "select", **fields, **mode)
    fields["revision"] = saved["result"]["revision"]
    async_import_statistics(hass, {
        "statistic_id": "sensor.pv", "source": "recorder", "name": None, "has_sum": False,
        "mean_type": StatisticMeanType.ARITHMETIC, "unit_class": "power", "unit_of_measurement": "W",
    }, [{"start": NOW.replace(minute=0) - timedelta(hours=120 - i), "mean": float(i),
         "min": float(i), "max": float(i)} for i in range(120)])
    await async_recorder_block_till_done(hass)
    with patch.object(dt_util, "utcnow", return_value=NOW):
        response = await _call(admin, "benchmark", **fields)
        assert response["success"], response
        data = response["result"]
        report = data["registry"]["pv"]["report"]
        assert report["training_hours"] == 96 and report["validation_hours"] == 24
        assert data["registry"]["pv"]["champion"] == "profile"
        promoted = await _call(admin, "promote", revision=data["revision"], role="pv")
        assert promoted["result"]["registry"]["pv"]["champion"] == "linear"
        restored = await _call(admin, "rollback", role="pv", revision=promoted["result"]["revision"])
        assert restored["success"], restored
        assert restored["result"]["registry"]["pv"]["champion"] == "profile"
        assert restored["result"]["registry"]["pv"]["mode"] == "pinned"
        assert restored["result"]["registry"]["pv"]["rejected_model"] == "linear"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    reloaded = (await _call(admin, "dashboard"))["result"]
    assert reloaded["registry"]["pv"]["champion"] == "profile"
    assert reloaded["registry"]["pv"]["mode"] == "pinned"
    assert reloaded["registry"]["pv"]["report"] == report


async def test_learning_unavailable_recorder_missing_inputs_and_mode(hass, hass_ws_client):
    entry = await _setup(hass)
    client = await hass_ws_client()
    data = (await _call(client, "dashboard"))["result"]
    args = {"role": "pv", "revision": data["revision"]}
    assert (await _call(client, "benchmark", **args))["error"]["code"] == "recorder_unavailable"
    assert (await _call(client, "select", mode="unknown", challenger="linear", **args))["error"]["code"] == "invalid_configuration"
    with patch.object(entry.runtime_data.resources, "budget") as budget:
        budget.ram_mb = 20
        assert (await _call(client, "benchmark", **args))["error"]["code"] == "training_disabled"
    hass.states.async_remove("sensor.pv")
    assert (await _call(client, "benchmark", **args))["error"]["code"] == "stale_configuration"
