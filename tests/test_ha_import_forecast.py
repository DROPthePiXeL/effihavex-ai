"""Native Home Assistant tests for single-meter grid import forecasting & archival."""

from __future__ import annotations

from datetime import timedelta

import pytest

pytest.importorskip("pytest_homeassistant", reason="requires the Home Assistant test environment")

from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.recorder.common import async_recorder_block_till_done

from custom_components.effihavex_ai.const import CONF_OPERATING_MODE, DOMAIN

pytestmark = pytest.mark.asyncio


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir):
    return hass_tmp_config_dir


async def _call(client, endpoint, **fields):
    await client.send_json_auto_id({"type": f"{DOMAIN}/{endpoint}", **fields})
    return await client.receive_json()


async def test_import_forecast_persists_immutably_across_restart_and_respects_pause(
    recorder_mock, hass, hass_ws_client, hass_read_only_access_token,
):
    await hass.config.async_set_time_zone("UTC")
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_OPERATING_MODE: "monitor"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    admin = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    assert (await _call(viewer, "observer/forecast_dashboard"))["error"]["code"] == "unauthorized"
    assert (await _call(viewer, "observer/forecast_generate"))["error"]["code"] == "unauthorized"

    entity = er.async_get(hass).async_get_or_create("sensor", "test_platform", "single_import_meter")
    end = dt_util.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    attrs = {"device_class": "energy", "state_class": "total_increasing", "unit_of_measurement": "kWh"}
    # Provide 5 complete days (6 midnight readings) -> 10, 12, 14, 10, 12 kWh.
    readings = [100, 110, 122, 136, 146, 158]
    for offset, val in zip(range(5, -1, -1), readings):
        hass.states.async_set(entity.entity_id, str(val), attrs, timestamp=(end - timedelta(days=offset)).timestamp())
    await async_recorder_block_till_done(hass)

    dash = (await _call(admin, "observer/dashboard"))["result"]
    assert (await _call(admin, "observer/save", revision=dash["revision"],
                        entity_id=entity.entity_id, metric="import", unit="kWh"))["success"]

    before = (await _call(admin, "observer/forecast_dashboard"))["result"]
    assert before["status"] == "not_generated" and before["scope_note"] == "grid_import_only"

    generated = await _call(admin, "observer/forecast_generate")
    assert generated["success"], generated
    fc = generated["result"]["latest"]
    assert fc["status"] == "ready" and fc["origin"] == "local"
    assert fc["target"] == "grid_import" and fc["unit"] == "kWh"
    assert fc["input_days_used"] == 5 and fc["predicted_kwh"] is not None
    assert fc["hourly_profile_kwh"] is None  # daily boundary deltas only -> no fabricated hourly shape!
    fid = fc["forecast_id"]
    pred = fc["predicted_kwh"]

    # Reload integration and prove archived forecast survived in SQLite unchanged.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    after = (await _call(admin, "observer/forecast_dashboard"))["result"]
    assert after["latest"]["forecast_id"] == fid
    assert after["latest"]["predicted_kwh"] == pred
    assert after["physical_control_supported"] is False

    # Pausing observer blocks forecast generation cleanly.
    assert (await _call(admin, "observer/pause", paused=True))["success"]
    paused_res = (await _call(admin, "observer/forecast_generate"))["result"]
    assert paused_res["status"] == "unavailable" and paused_res["reason"] == "paused"
