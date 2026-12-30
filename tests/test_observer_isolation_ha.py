"""HA harness checks at the last service boundary, never on a household system."""

from copy import deepcopy
from datetime import timedelta
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("pytest_homeassistant", reason="requires the Home Assistant test environment")

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.recorder.common import async_recorder_block_till_done

from custom_components.effihavex_ai.const import CONF_BUILDING_MODEL, CONF_OPERATING_MODE, DOMAIN
from custom_components.effihavex_ai.diagnostics import async_get_config_entry_diagnostics
from custom_components.effihavex_ai.ehx_core.building_model import (
    BuildingDevice, BuildingProfile, InstallationCategory, UniversalBuildingModel,
)
from custom_components.effihavex_ai.ehx_core.canonical_model import ExecutionContext
from custom_components.effihavex_ai.switch import VirtualLoadSwitch
from custom_components.effihavex_ai.worker_bridge import WorkerBridge

pytestmark = pytest.mark.asyncio


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir):
    return hass_tmp_config_dir


async def _call(client, command, **fields):
    await client.send_json_auto_id({"type": f"{DOMAIN}/{command}", **fields})
    return await client.receive_json()


def _legacy_entry():
    model = UniversalBuildingModel(
        profile=BuildingProfile(building_id="private_canary", name="Canary Room"),
        devices=(BuildingDevice(
            device_id="legacy", name="Canary Device", category=InstallationCategory.ELECTRICITY_METER,
            entity_bindings={"import_kwh": "sensor.canary_import"}, enabled=True,
        ),),
    )
    return MockConfigEntry(
        domain=DOMAIN, data={CONF_OPERATING_MODE: "monitor"},
        options={CONF_BUILDING_MODEL: {
            "schema_version": 1, "model": model.to_dict(), "autonomy": "l3_automatic_locked",
            "policies": {"legacy": {
                "autonomy_level": "l4", "hardware_qualified": True, "allowed_actions": ["turn_on"],
                "require_approval": False,
            }},
            "prefs_3d": {"label": "Canary Bedroom"},
            "floor_plan": {"floors": [], "name": "/private/canary/plan.glb"},
            "decision_history": [{"rec_id": "canary", "domain": "canary_occupancy",
                                  "proposed_change_en": "https://canary.invalid/token"}],
        }},
    )


async def test_service_spy_positive_control(hass):
    # The fake is installed in place of HA's service boundary, before any lookup.
    with patch.object(type(hass.services), "async_call", new_callable=AsyncMock) as transport:
        await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.fixture"})
        transport.assert_awaited_once_with("switch", "turn_on", {"entity_id": "switch.fixture"})


async def test_legacy_observer_ws_worker_restart_no_dispatch(hass, hass_ws_client, hass_read_only_access_token):
    entry = _legacy_entry()
    saved = deepcopy(entry.options[CONF_BUILDING_MODEL])
    entry.add_to_hass(hass)
    hass.states.async_set("sensor.canary_import", "101", {"unit_of_measurement": "kWh"})
    admin = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    with patch.object(type(hass.services), "async_call", new_callable=AsyncMock) as transport:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        model = (await _call(admin, "building/get_model"))["result"]
        assert model["autonomy"] == "l0_monitoring" and model["effective_autonomy"] == "l0"
        assert not model["physical_control_supported"] and not model["hardware_qualified"]
        assert model["model"]["devices"][0]["entity_bindings"] == {"import_kwh": "sensor.canary_import"}
        # Access remains denied even after an admin has populated the entry's state.
        for command, args in (
            ("building/get_model", {}), ("building/floor_plan", {}), ("advisory/history", {}),
            ("building/export_report", {}), ("building/save_model", {"model": model["model"]}),
            ("building/control_policy", {"autonomy": "l0_monitoring"}),
            ("development/diagnostics", {}), ("building/simulate_control", {}),
        ):
            denied = await _call(viewer, command, **args)
            assert denied["error"]["code"] == "unauthorized" and "canary" not in str(denied).lower()
        assert not (await _call(admin, "building/control_policy", autonomy="l2_approval_required"))["success"]
        assert not (await _call(admin, "building/control_policy", policy=saved["policies"]["legacy"]))["success"]
        assert not (await _call(admin, "building/simulate_control", payload={"op": "dispatch"}))["success"]
        assert not (await _call(admin, "building/simulate_control", payload="bad"))["success"]
        assert not (await _call(admin, "building/dispatch", service="switch.turn_on"))["success"]
        with pytest.raises(HomeAssistantError):
            await VirtualLoadSwitch(entry).async_turn_on()
        command = {"device_id": "legacy", "action": "turn_on", "data_age_s": 1000, "approval_granted": True}
        simulated = (await _call(admin, "building/simulate_control", payload=command))["result"]["outcome"]
        assert not simulated["accepted_for_simulation"] and not simulated["physical_execution_allowed"]
        assert "stale_telemetry" in simulated["rejection_reasons"]
        dry = (await _call(admin, "building/dry_run", proposal=command))["result"]
        assert not dry["physical_execution_allowed"] and not dry["accepted_for_simulation"]
        for context in ExecutionContext:
            result = await _call(admin, "building/automation_simulate", payload={
                "context": context.value,
                "flow": {"nodes": [{"kind": "action", "id": "request", **command}]},
            })
            assert result["success"], result
            decision = result["result"]["trace"][0]["gateway_result"]
            assert not decision["physical_execution_allowed"] and not decision["accepted"]
        fake = SimpleNamespace(
            health=AsyncMock(return_value=SimpleNamespace(capabilities=("canary",), engine_version="canary")),
            submit_thermal_calibration=AsyncMock(return_value="ticket"),
            poll=AsyncMock(return_value=SimpleNamespace(
                state="succeeded", result={"service": "switch.turn_on", "entity_id": "switch.fixture"},
            )),
        )
        entry.runtime_data.worker_bridge = WorkerBridge(fake)
        reply = await entry.runtime_data.worker_bridge.async_calibrate_thermal([], current_revision=lambda: "entry")
        assert reply.source == "fallback" and reply.reason == "unexpected_result" and reply.result is None
        fake.poll.assert_awaited_once()
        report = (await _call(admin, "building/export_report"))["result"]
        diagnostics = await async_get_config_entry_diagnostics(hass, entry)
        for data in (report, diagnostics):
            assert data["physical_dispatches"] == 0 and data["blocked_dispatches"] == len(ExecutionContext)
            assert "canary" not in json.dumps(data).lower()
        assert (await _call(admin, "building/save_model", model=model["model"]))["success"]
        for key in ("policies", "autonomy", "floor_plan", "prefs_3d"):
            assert entry.options[CONF_BUILDING_MODEL][key] == saved[key]
        for _ in range(3):
            previous = entry.runtime_data
            assert await hass.config_entries.async_reload(entry.entry_id)
            await hass.async_block_till_done()
            assert previous.closed
            recovered = (await _call(admin, "building/get_model"))["result"]
            assert recovered["effective_autonomy"] == "l0"
            assert recovered["physical_dispatches"] == recovered["blocked_dispatches"] == 0
            assert recovered["model"]["devices"] == model["model"]["devices"]
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        assert (await _call(admin, "building/get_model"))["error"]["code"] == "unavailable"
        assert hass.states.get("sensor.canary_import").state == "101"
        transport.assert_not_called()


async def test_observer_forecast_and_replay_through_recorder(
    recorder_mock, hass, hass_ws_client, hass_read_only_access_token,
):
    await hass.config.async_set_time_zone("UTC")
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_OPERATING_MODE: "monitor"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    admin = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    command = "building/backtest_faults"
    empty = await _call(admin, command)
    assert empty["result"]["status"] == "unavailable"
    assert not (await _call(admin, command, payload={"actuals": [0, 0, 1]}))["success"]
    entity = er.async_get(hass).async_get_or_create("sensor", "test_platform", "private_canary")
    end = dt_util.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    for offset, reading in enumerate((100, 101, 103, 106, 110, 115, 121, 128, 136)):
        hass.states.async_set(
            entity.entity_id, str(reading),
            {"device_class": "energy", "state_class": "total_increasing", "unit_of_measurement": "kWh"},
            timestamp=(end - timedelta(days=8 - offset)).timestamp(),
        )
    await async_recorder_block_till_done(hass)
    state = (await _call(admin, "observer/dashboard"))["result"]
    saved = await _call(
        admin, "observer/save", revision=state["revision"], entity_id=entity.entity_id,
        metric="import", unit="kWh",
    )
    assert saved["success"], saved
    result = await _call(admin, command, payload={"period_days": 30})
    assert result["success"], result
    measured = result["result"]
    assert measured["sample_count"] == 4 and measured["complete_raw_days"] == 8
    assert measured["series"]["actuals"] == [5, 6, 7, 8]
    assert measured["series"]["predictions"] == [2, 3, 4, 5]
    assert measured["series"]["baseline"] == [3, 4, 5, 6]
    assert [row["mae"] for row in measured["benchmark_comparison"]] == [3, 2]
    assert measured["forecast"]["value"] == 7 and measured["forecast"]["baseline"] == 8
    assert measured["forecast"]["target_date"] == (end.date() + timedelta(days=1)).isoformat()
    assert "canary" not in str(measured)
    assert (await _call(viewer, command))["error"]["code"] == "unauthorized"
    assert entry.runtime_data.observer.queries == 1
    assert (await _call(admin, "observer/pause", paused=True))["success"]
    assert (await _call(admin, command))["result"]["status"] == "unavailable"


async def test_paused_monitor_cannot_start_background_or_legacy_jobs(hass, hass_ws_client):
    source = "sensor.local_power"
    hass.states.async_set(source, "1.5", {"device_class": "power", "unit_of_measurement": "kW"})
    entry = MockConfigEntry(
        domain=DOMAIN, data={CONF_OPERATING_MODE: "monitor"},
        options={
            "meter_signatures": {"schema_version": 1, "source": source, "labels": {}},
            "forecast_sources": {"schema_version": 1, "settings": {"pv_entity_id": source}},
            "worker_token": "private_canary", "worker_url": "https://fixture.invalid",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    runtime = entry.runtime_data
    assert not runtime.worker_bridge.configured
    assert not runtime.building._unsub_timer and runtime.building._store is None
    assert runtime.signatures.unsubscribe
    admin = await hass_ws_client()
    preview = await _call(admin, "advisory/preview", settings={
        "enabled": True, "grid_entity_id": source, "flexible_load_kw": 1.5,
    })
    assert preview["success"], preview
    with patch.object(type(entry), "async_create_task", autospec=True) as scheduled:
        for paused in (False, True):
            assert (await _call(admin, "observer/pause", paused=paused))["success"]
            runtime.acquisition.schedule(dt_util.utcnow())
            runtime.advisory._schedule(dt_util.utcnow())
            runtime.forecasts._scheduled_refresh(dt_util.utcnow())
            assert bool(runtime.signatures.unsubscribe) is not paused
        scheduled.assert_not_called()
    assert not (await _call(admin, "advisory/configure", preview_id=preview["result"]["preview_id"]))["success"]
    assert not (await _call(admin, "advisory/history"))["success"]
    assert not (await _call(admin, "forecast/generate",
                            configuration_revision=runtime.forecasts.revision))["success"]
    assert not (await _call(admin, "signatures/dashboard"))["success"]
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert entry.runtime_data.observer.paused and not entry.runtime_data.signatures.unsubscribe
    assert (await _call(admin, "observer/pause", paused=False))["success"]
    assert entry.runtime_data.signatures.unsubscribe
