"""Exercise the component through the official Home Assistant harness."""

from asyncio import Event, wait_for
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import json
import re
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant", reason="requires the Home Assistant test environment")

from homeassistant.components import websocket_api
from homeassistant.components.frontend import (
    DATA_PANELS,
    DATA_PANELS_CONFIG,
    async_panel_exists,
    websocket_get_panels,
)
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import EVENT_COMPONENT_LOADED, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import EventComponentLoaded, async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.recorder.common import async_recorder_block_till_done

from custom_components.effihavex_ai.const import (
    CONFIG_MINOR_VERSION,
    CONF_ADVISORY,
    CONF_FORECASTS,
    CONF_OPERATING_MODE,
    CONF_RESOURCE_PROFILE,
    CONF_SIMULATION_STEP,
    CONF_SOURCES,
    CONF_TARIFFS,
    CONF_TARIFFS_SAVED_AT,
    DOMAIN,
    RESOURCE_PROFILES,
)
from custom_components.effihavex_ai.diagnostics import async_get_config_entry_diagnostics
from custom_components.effihavex_ai.advisory_panel import PANEL_ASSET_PATH, PANEL_ELEMENT, PANEL_PATH
from custom_components.effihavex_ai.ehx_core import QualityFlag, TimeInterval, Unit
from custom_components.effihavex_ai.ehx_core.compute_capability import ComputeCapabilityReport, GIB
from custom_components.effihavex_ai.sources import discover_sources
from custom_components.effihavex_ai.storage import OperationalStore
from custom_components.effihavex_ai.switch import VirtualLoadSwitch

pytestmark = pytest.mark.asyncio


async def _advisory_call(client, command, **arguments):
    await client.send_json_auto_id({"type": f"{DOMAIN}/advisory/{command}", **arguments})
    return await client.receive_json()


async def _configure_advisory(client, **settings):
    preview = await _advisory_call(client, "preview", settings=settings)
    assert preview["success"], preview
    result = await _advisory_call(client, "configure", preview_id=preview["result"]["preview_id"])
    assert result["success"], result
    return result["result"]


async def _tariff_call(client, command, **arguments):
    await client.send_json_auto_id({"type": f"{DOMAIN}/tariff/{command}", **arguments})
    return await client.receive_json()


async def _forecast_call(client, command, **arguments):
    await client.send_json_auto_id({"type": f"{DOMAIN}/forecast/{command}", **arguments})
    return await client.receive_json()


async def _timeline_call(client, **arguments):
    await client.send_json_auto_id({
        "type": f"{DOMAIN}/timeline/compare", "power_kw": "1", "duration_hours": 1, "horizon_hours": 3,
        **arguments,
    })
    return await client.receive_json()


def _tariff_settings(*profiles, active="home"):
    return {"schema_version": 1, "profiles": list(profiles), "active_profile_id": active}


def _tariff_profile(profile_id="home", *, import_value="0.75", export_entity_id="sensor.export_price"):
    return {
        "id": profile_id, "name": profile_id.capitalize(), "currency": "PLN", "max_age_seconds": 30,
        "import_price": {"mode": "manual", "value": import_value, "entity_id": None},
        "export_price": {"mode": "entity", "value": None, "entity_id": export_entity_id},
    }


async def _save_tariff(client, revision, settings):
    preview = await _tariff_call(client, "preview", configuration_revision=revision, settings=settings)
    assert preview["success"], preview
    result = await _tariff_call(client, "configure", preview_id=preview["result"]["preview_id"])
    assert result["success"], result
    return result["result"]


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir):
    return hass_tmp_config_dir


def _entity_id(hass, entry, platform, key):
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{entry.entry_id}:{key}")
    assert entity_id is not None, (platform, key)
    return entity_id


@pytest.fixture
def settings():
    return {
        CONF_OPERATING_MODE: "monitor",
        CONF_RESOURCE_PROFILE: "balanced",
        CONF_SIMULATION_STEP: 15,
    }


async def test_user_flow_defaults_validation_uniqueness_and_diagnostics(hass: HomeAssistant, settings) -> None:
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert form["type"] is FlowResultType.FORM
    defaults = form["data_schema"]({})
    assert defaults[CONF_RESOURCE_PROFILE] in [profile.value for profile in RESOURCE_PROFILES]
    assert defaults[CONF_OPERATING_MODE] == settings[CONF_OPERATING_MODE]
    assert defaults[CONF_SIMULATION_STEP] == settings[CONF_SIMULATION_STEP]

    invalid = await hass.config_entries.flow.async_configure(
        form["flow_id"], {**settings, CONF_SIMULATION_STEP: 12.5}
    )
    assert invalid["type"] is FlowResultType.FORM
    assert invalid["errors"] == {"base": "invalid_settings"}

    result = await hass.config_entries.flow.async_configure(form["flow_id"], settings)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED

    duplicate = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert duplicate["type"] is FlowResultType.ABORT
    assert duplicate["reason"] in {"already_configured", "single_instance_allowed"}

    snapshot = await async_get_config_entry_diagnostics(hass, entry)
    assert snapshot["settings"] == settings
    assert 0 < snapshot["resource_targets"]["ram_mb"] <= 768
    assert snapshot["compute_capabilities"]["schema_version"] == 1
    assert snapshot["tier_b_required_for_profile"] is True
    assert snapshot["physical_control_supported"] is False
    assert snapshot["worker_configured"] is False
    assert snapshot["virtual_load"] is None
    assert snapshot["panel"] == {"path": "/effihavex-ai", "status": "waiting_for_frontend"}


async def test_hardware_recommendation_allows_low_override_and_local_simulation(hass: HomeAssistant) -> None:
    report = ComputeCapabilityReport("amd64", 16, physical_cores=8, memory_bytes=32 * GIB)
    with (
        patch("custom_components.effihavex_ai.config_flow.detect_compute_capabilities", return_value=report),
        patch("custom_components.effihavex_ai.ehx_core.compute_capability.detect_compute_capabilities",
              return_value=report),
    ):
        form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        assert form["data_schema"]({})[CONF_RESOURCE_PROFILE] == "extended"
        result = await hass.config_entries.flow.async_configure(form["flow_id"], {
            CONF_OPERATING_MODE: "simulation", CONF_RESOURCE_PROFILE: "low", CONF_SIMULATION_STEP: 15,
        })
        await hass.async_block_till_done()
    entry = result["result"]
    snapshot = await async_get_config_entry_diagnostics(hass, entry)
    assert snapshot["recommended_resource_profile"] == "extended"
    assert snapshot["effective_resource_profile"] == "low"
    assert snapshot["tier_b_required_for_profile"] is False
    runtime = entry.runtime_data
    assert runtime.apply_virtual_surplus(1.0, 0) is None
    assert runtime.apply_virtual_surplus(2.0, 0.1).accepted
    assert runtime.simulation.load_on
    assert runtime.apply_virtual_surplus(0.5, 0.1).accepted
    assert not runtime.simulation.load_on


async def test_native_entities_execute_only_virtual_commands_and_lifecycle(hass: HomeAssistant, settings) -> None:
    # The monitor exposes diagnostic binary sensors only. Exercise the legacy virtual UI separately.
    settings = {**settings, CONF_OPERATING_MODE: "advisory"}
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    mode = _entity_id(hass, entry, "select", CONF_OPERATING_MODE)
    profile = _entity_id(hass, entry, "select", CONF_RESOURCE_PROFILE)
    step = _entity_id(hass, entry, "number", CONF_SIMULATION_STEP)
    switch = _entity_id(hass, entry, "switch", "virtual_load_switch")
    advance = _entity_id(hass, entry, "button", "advance_simulation")
    energy = _entity_id(hass, entry, "sensor", "simulated_energy")
    power = _entity_id(hass, entry, "sensor", "simulated_power")
    clock = _entity_id(hass, entry, "sensor", "simulation_time")
    physical_control_locked = _entity_id(hass, entry, "binary_sensor", "physical_control_locked")

    devices = dr.async_get(hass)
    hub = devices.async_get_device_by_identifier((DOMAIN, entry.entry_id), entry.entry_id)
    virtual = devices.async_get_device_by_identifier((DOMAIN, f"{entry.entry_id}:virtual_load"), entry.entry_id)
    assert hub is not None and virtual is not None and virtual.via_device_id == hub.id
    assert hass.states.get(physical_control_locked).state == STATE_ON
    assert hass.states.get(switch).state == STATE_UNAVAILABLE
    assert hass.states.get(energy).state == STATE_UNAVAILABLE

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "select", "select_option", {"entity_id": mode, "option": "autonomous_control"}, blocking=True
        )
    assert hass.states.get(mode).state == "advisory"
    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    with pytest.raises(HomeAssistantError) as error:
        await VirtualLoadSwitch(entry).async_turn_on()
    assert error.value.translation_key == "operation_unavailable"
    assert not entry.runtime_data.simulation.load_on

    await hass.services.async_call("select", "select_option", {"entity_id": mode, "option": "simulation"}, blocking=True)
    await hass.services.async_call("select", "select_option", {"entity_id": profile, "option": "low"}, blocking=True)
    await hass.services.async_call("number", "set_value", {"entity_id": step, "value": 30}, blocking=True)
    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    await hass.services.async_call("button", "press", {"entity_id": advance}, blocking=True)

    assert hass.states.get(switch).state == STATE_ON
    assert float(hass.states.get(energy).state) == pytest.approx(0.5)
    assert "state_class" not in hass.states.get(energy).attributes
    assert float(hass.states.get(power).state) == pytest.approx(1.0)
    assert hass.states.get(clock).state.startswith("2026-01-01T00:30:00")
    assert entry.options[CONF_SIMULATION_STEP] == 30

    await hass.services.async_call("select", "select_option", {"entity_id": mode, "option": "monitor"}, blocking=True)
    assert hass.states.get(switch).state == STATE_UNAVAILABLE
    assert not entry.runtime_data.simulation.load_on
    await hass.services.async_call("select", "select_option", {"entity_id": mode, "option": "simulation"}, blocking=True)
    assert not entry.runtime_data.simulation.load_on
    assert float(hass.states.get(energy).state) == pytest.approx(0.5)

    previous_runtime = entry.runtime_data
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert previous_runtime.closed
    assert entry.runtime_data is not previous_runtime
    assert hass.states.get(mode).state == "simulation"
    assert hass.states.get(profile).state == "low"
    assert float(hass.states.get(energy).state) == 0
    assert not entry.runtime_data.simulation.load_on

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert not hasattr(entry, "runtime_data")
    assert hass.states.get(energy).state == STATE_UNAVAILABLE


async def test_options_reload_and_migration_preserves_data(hass: HomeAssistant, settings) -> None:
    older_settings = {key: value for key, value in settings.items() if key != CONF_SIMULATION_STEP}
    entry = MockConfigEntry(domain=DOMAIN, data={**older_settings, "unknown": "keep"}, minor_version=1)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.minor_version == CONFIG_MINOR_VERSION
    assert entry.data == {**settings, "unknown": "keep"}

    previous_runtime = entry.runtime_data
    form = await hass.config_entries.options.async_init(entry.entry_id)
    assert form["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {**settings, CONF_OPERATING_MODE: "simulation", CONF_RESOURCE_PROFILE: "ultra_low"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert previous_runtime.closed
    assert entry.runtime_data.simulation_active
    assert entry.runtime_data.resources.budget.ram_mb == 256


async def test_invalid_stored_mode_fails_closed(hass: HomeAssistant, settings) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**settings, CONF_OPERATING_MODE: "unsupported_future_mode"},
        minor_version=CONFIG_MINOR_VERSION,
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert not hasattr(entry, "runtime_data")


async def test_live_advisory_uses_current_state_and_keeps_user_report_local(
    hass: HomeAssistant, settings, hass_ws_client,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("sensor.test_grid", "-2600", {"unit_of_measurement": "W"})
    client = await hass_ws_client()
    response = await _advisory_call(client, "dashboard")
    assert response["success"]
    assert response["result"]["mode"] == "monitor"
    assert response["result"]["readiness"]["status"] == "blocked"
    assert any(sensor["entity_id"] == "sensor.test_grid" for sensor in response["result"]["sources"]["power"])
    assert response["result"]["monitoring"] == {
        "schema_version": 1, "status": "unavailable", "grid_source_type": "signed", "grid": None,
        "roles": {"grid_power": {"status": "not_configured", "value": None, "unit": "kW",
                                  "observed_at": None, "valid_until": None}},
        "issues": [{"code": "configuration_required", "signal": "grid_power"}],
        "data_quality": {"score": 75, "reasons": ["missing_samples"]},
    }

    with patch.object(type(hass.services), "async_call", autospec=True, wraps=type(hass.services).async_call) as call:
        dashboard = await _configure_advisory(
            client, enabled=True, grid_entity_id="sensor.test_grid", flexible_load_kw=1.5, margin_kw=0.2,
        )
        call.assert_not_called()
    assert entry.options[CONF_ADVISORY]["grid_entity_id"] == "sensor.test_grid"
    assert entry.options[CONF_ADVISORY]["schema_version"] == 2
    assert dashboard["mode"] == "advisory" and dashboard["readiness"]["status"] == "ready"
    proposal = dashboard["recommendation"]
    assert proposal["action"] == "enable_flexible_load"
    assert proposal["proposed_kw"] == 1.5 and proposal["readings"] == {"grid_kw": -2.6}

    for _ in range(2):
        response = await _advisory_call(client, "record", recommendation_id=proposal["id"],
                                        disposition="manual_applied")
        assert response["success"], response
        assert response["result"]["recommendation"]["disposition"] == "manual_applied"
    hass.states.async_set("sensor.test_grid", "800", {"unit_of_measurement": "W"})
    assert (await _advisory_call(client, "dashboard"))["result"]["recommendation"] is None
    hass.states.async_set("sensor.test_grid", "unavailable", {"unit_of_measurement": "W"})
    result = await _advisory_call(client, "evaluate")
    assert result["success"]
    assert result["result"]["readiness"]["status"] == "blocked"
    assert result["result"]["recommendation"]["status"] == "unavailable"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    response = await _advisory_call(client, "dashboard")
    reports = [item for item in response["result"]["history"] if item["kind"] == "manual_applied"]
    assert len(reports) == 1 and reports[0]["recommendation_id"] == proposal["id"]


async def test_advisory_permissions_preview_staleness_and_persisted_stop(
    hass: HomeAssistant, settings, hass_ws_client, hass_read_only_access_token,
) -> None:
    settings = {**settings, CONF_OPERATING_MODE: "advisory"}
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("sensor.test_grid", "-2.6", {"unit_of_measurement": "kW"})
    admin = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    proposed = {"enabled": True, "grid_entity_id": "sensor.test_grid", "flexible_load_kw": 1.5}
    for command, args in (
        ("dashboard", {}), ("history", {}), ("preview", {"settings": proposed}),
        ("configure", {"preview_id": "0" * 32}), ("evaluate", {}),
        ("record", {"recommendation_id": "0" * 32, "disposition": "dismissed"}),
        ("stop", {}), ("resume", {}),
    ):
        denied = await _advisory_call(viewer, command, **args)
        assert not denied["success"] and denied["error"]["code"] == "unauthorized"
    result = await _advisory_call(admin, "configure", settings=proposed)
    assert not result["success"]
    preview = await _advisory_call(admin, "preview", settings=proposed)
    hass.states.async_set("sensor.test_grid", "2.6", {"unit_of_measurement": "kWh"})
    changed_source = await _advisory_call(admin, "configure", preview_id=preview["result"]["preview_id"])
    assert not changed_source["success"]
    assert CONF_ADVISORY not in entry.options
    hass.states.async_set("sensor.test_grid", "-2.6", {"unit_of_measurement": "kW"})
    preview = await _advisory_call(admin, "preview", settings=proposed)
    selector = _entity_id(hass, entry, "select", CONF_OPERATING_MODE)
    await hass.services.async_call("select", "select_option", {"entity_id": selector, "option": "simulation"},
                                   blocking=True)
    changed_mode = await _advisory_call(admin, "configure", preview_id=preview["result"]["preview_id"])
    assert not changed_mode["success"]
    preview = await _advisory_call(admin, "preview", settings=proposed)
    assert preview["result"]["changes"]
    preview_id = preview["result"]["preview_id"]
    blocked = await _advisory_call(admin, "stop")
    assert blocked["success"] and blocked["result"]["stopped"]
    expired = await _advisory_call(admin, "configure", preview_id=preview_id)
    assert not expired["success"]

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    dashboard = await _configure_advisory(admin, **proposed)
    assert dashboard["stopped"] and dashboard["recommendation"] is None
    assert dashboard["monitoring"]["status"] == "ready"
    assert dashboard["monitoring"]["grid"]["export_kw"] == 2.6
    result = await _advisory_call(admin, "resume")
    assert result["success"] and not result["result"]["stopped"]
    assert result["result"]["recommendation"]["status"] == "proposed"
    assert any(item["kind"] == "advisory_stopped" for item in result["result"]["history"])
    assert any(item["kind"] == "advisory_resumed" for item in result["result"]["history"])


async def test_advisory_discovery_role_hints_and_mapping_conflicts(
    hass: HomeAssistant, settings, hass_ws_client, hass_read_only_access_token,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    fixtures = {
        "pcc": ("W", "power", "Grid power"),
        "grid_import": ("W", None, "Pobór z sieci"),
        "grid_export": ("kW", "power", "Oddawanie do sieci"),
        "battery_power": ("W", "power", "Battery power"),
        "bms_soc": ("%", "battery", "State of charge"),
        "manual_input": ("W", None, "Meter A"),
        "phone_battery": ("%", "battery", "Phone battery"),
        "grid_import_export": ("W", "power", "Combined directions"),
        "grid_import_energy": ("kWh", "energy", "Cumulative grid import"),
        "grid_import_voltage": ("W", "voltage", "Wrong class for W"),
    }
    fixtures.update({
        f"grid_import_{index}": ("W", "power", f"Grid import {index}")
        for index in reversed(range(6))
    })
    for name, (unit, device_class, label) in fixtures.items():
        attributes = {"unit_of_measurement": unit, "friendly_name": label}
        if device_class:
            attributes["device_class"] = device_class
        hass.states.async_set(f"sensor.{name}", "1", attributes)
    hass.states.async_set("sensor.grid_power_restored", "1", {"unit_of_measurement": "W", "restored": True})

    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    assert (await _advisory_call(viewer, "discovery"))["error"]["code"] == "unauthorized"
    admin = await hass_ws_client()
    before = dict(entry.options)
    report = await _advisory_call(admin, "discovery")
    assert report["success"] and report["result"]["schema_version"] == 1
    roles = report["result"]["roles"]
    assert set(roles) == {"grid_power", "grid_import", "grid_export", "battery_power", "battery_soc"}
    assert roles["grid_power"] == [{
        "entity_id": "sensor.pcc", "name": "Grid power", "unit": "W",
        "confidence": "medium", "reason": "signed_power_candidate",
    }]
    assert [item["entity_id"] for item in roles["grid_import"]] == [
        f"sensor.grid_import_{index}" for index in range(5)
    ]
    assert roles["grid_export"][0]["entity_id"] == "sensor.grid_export"
    assert roles["battery_power"][0]["reason"] == "battery_power_candidate"
    assert [item["entity_id"] for item in roles["battery_soc"]] == ["sensor.bms_soc"]
    assert before == entry.options
    hass.states.async_set("sensor.grid_power_second", "1", {"unit_of_measurement": "W"})
    refreshed = (await _advisory_call(admin, "discovery"))["result"]["roles"]
    assert refreshed["grid_power"][1]["confidence"] == "low"
    dashboard = (await _advisory_call(admin, "dashboard"))["result"]
    assert "discovery" not in dashboard
    assert "sensor.manual_input" in {item["entity_id"] for item in dashboard["sources"]["power"]}

    split = {"grid_source_type": "split", "grid_import_entity_id": "sensor.grid_import",
             "grid_export_entity_id": "sensor.grid_import"}
    conflict = await _advisory_call(admin, "preview", settings=split)
    assert conflict["error"]["code"] == "invalid_configuration"
    assert "distinct sensor" in conflict["error"]["message"]
    assert before == entry.options
    applied = await _configure_advisory(
        admin, **{**split, "grid_export_entity_id": "sensor.manual_input"},
    )
    assert applied["settings"]["grid_export_entity_id"] == "sensor.manual_input"
    assert applied["settings"]["enabled"] is False


async def test_live_battery_setpoint_uses_power_direction_and_measured_soc(
    hass: HomeAssistant, settings, hass_ws_client,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("sensor.grid", "-1100", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.battery", "-0.5", {"unit_of_measurement": "kW"})
    hass.states.async_set("sensor.soc", "60", {"unit_of_measurement": "%"})
    client = await hass_ws_client()
    result = await _configure_advisory(
        client, enabled=True, strategy="battery", grid_entity_id="sensor.grid", grid_positive_import=False,
        battery_power_entity_id="sensor.battery", battery_positive_discharge=False,
        battery_soc_entity_id="sensor.soc", battery_capacity_kwh=10, max_charge_kw=2, max_discharge_kw=2,
    )
    assert result["readiness"]["status"] == "ready"
    proposal = result["recommendation"]
    assert proposal["action"] == "discharge_battery"
    assert proposal["proposed_kw"] == pytest.approx(1.4)
    assert proposal["readings"] == {"grid_kw": 1.1, "battery_kw": 0.5, "battery_soc_percent": 60}


async def test_existing_signed_advisory_settings_keep_their_polarity(
    hass: HomeAssistant, settings, hass_ws_client,
) -> None:
    legacy = {"schema_version": 1, "enabled": True, "grid_entity_id": "sensor.grid",
              "grid_positive_import": False, "flexible_load_kw": 1.2}
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION,
                            options={CONF_OPERATING_MODE: "advisory", CONF_ADVISORY: legacy})
    entry.add_to_hass(hass)
    hass.states.async_set("sensor.grid", "1800", {"unit_of_measurement": "W"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client()
    dashboard = (await _advisory_call(client, "evaluate"))["result"]
    assert dashboard["settings"]["grid_source_type"] == "signed"
    assert dashboard["recommendation"]["proposed_kw"] == 1.2
    assert dashboard["recommendation"]["readings"] == {"grid_kw": -1.8}
    monitor = dashboard["monitoring"]
    assert monitor["roles"]["grid_power"]["value"] == -1.8
    assert {key: monitor["grid"][key] for key in ("import_kw", "export_kw", "net_kw")} == {
        "import_kw": 0, "export_kw": 1.8, "net_kw": -1.8,
    }
    assert entry.options[CONF_ADVISORY] == legacy
    history = await _advisory_call(client, "history")
    assert history["result"]["status"] == "recorder_unavailable"
    assert dashboard["readiness"]["status"] == "ready"


async def test_split_grid_readings_and_fail_closed_when_channels_disagree(
    hass: HomeAssistant, settings, hass_ws_client,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client()
    now = datetime.now(UTC)
    hass.states.async_set("sensor.import_power", "350", {"unit_of_measurement": "W"}, timestamp=now.timestamp())
    hass.states.async_set("sensor.export_power", "2.15", {"unit_of_measurement": "kW"}, timestamp=now.timestamp())
    policy = {"enabled": True, "grid_source_type": "split", "grid_import_entity_id": "sensor.import_power",
              "grid_export_entity_id": "sensor.export_power", "grid_positive_import": False,
              "flexible_load_kw": 1.5, "margin_kw": 0.2}
    duplicate = await _advisory_call(client, "preview",
                                     settings={**policy, "grid_export_entity_id": "sensor.import_power"})
    assert not duplicate["success"]
    dashboard = await _configure_advisory(client, **policy)
    assert dashboard["readiness"]["status"] == "ready"
    assert dashboard["recommendation"]["action"] == "enable_flexible_load"
    assert dashboard["recommendation"]["readings"] == {
        "grid_import_kw": 0.35, "grid_export_kw": 2.15, "grid_kw": -1.8,
    }

    hass.states.async_set("sensor.import_power", "-100", {"unit_of_measurement": "W"})
    unavailable = (await _advisory_call(client, "evaluate"))["result"]
    assert unavailable["recommendation"]["status"] == "unavailable"
    assert unavailable["readiness"]["issues"][0]["signal"] == "grid_import"
    monitor = unavailable["monitoring"]
    assert monitor["status"] == "partial" and monitor["grid"] is None
    assert monitor["roles"]["grid_import"]["status"] == "invalid"
    assert monitor["roles"]["grid_import"]["value"] is None
    assert monitor["roles"]["grid_export"]["value"] == 2.15
    hass.states.async_set("sensor.import_power", "350", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.export_power", "2.15", {"unit_of_measurement": "kW"},
                         timestamp=(now - timedelta(seconds=20)).timestamp())
    unavailable = (await _advisory_call(client, "evaluate"))["result"]
    assert unavailable["recommendation"]["status"] == "unavailable"
    assert unavailable["recommendation"]["reason"] == "incoherent_measurements"
    monitor = unavailable["monitoring"]
    assert monitor["status"] == "partial" and monitor["grid"] is None
    assert all(role["status"] == "ready" for role in monitor["roles"].values())
    assert monitor["issues"] == [{"code": "incoherent_measurements", "signal": None}]


async def test_live_monitoring_is_bounded_and_independent_of_advisory_or_recorder(
    hass: HomeAssistant, settings, hass_ws_client,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client()
    observed = datetime.now(UTC).replace(microsecond=0)
    for entity_id, value, unit in (
        ("sensor.private_import", "0", "W"), ("sensor.private_export", "500", "W"),
        ("sensor.private_battery", "900", "W"), ("sensor.private_soc", "60", "%"),
        ("sensor.unrelated", "7", "kW"),
    ):
        hass.states.async_set(entity_id, value, {"unit_of_measurement": unit}, timestamp=observed.timestamp())
    policy = {
        "enabled": False, "strategy": "battery", "grid_source_type": "split",
        "grid_import_entity_id": "sensor.private_import", "grid_export_entity_id": "sensor.private_export",
        "battery_power_entity_id": "sensor.private_battery", "battery_positive_discharge": False,
        "battery_soc_entity_id": "sensor.private_soc", "max_age_seconds": 60,
    }
    await _configure_advisory(client, **policy)
    saved = dict(entry.options)
    with (
        patch("custom_components.effihavex_ai.advisory_runtime.async_read_advisory_history") as read_recorder,
        patch("custom_components.effihavex_ai.advisory_runtime._write_event") as write_event,
        patch.object(type(hass.services), "async_call", autospec=True, wraps=type(hass.services).async_call) as call,
    ):
        dashboard = (await _advisory_call(client, "dashboard"))["result"]
        read_recorder.assert_not_called()
        write_event.assert_not_called()
        call.assert_not_called()
    assert entry.options == saved
    assert not dashboard["settings"]["enabled"] and dashboard["recommendation"] is None
    assert dashboard["readiness"]["status"] == "blocked"
    monitor = dashboard["monitoring"]
    assert monitor.keys() == {"schema_version", "status", "grid_source_type", "roles", "grid", "issues", "data_quality"}
    assert monitor["schema_version"] == 1 and monitor["status"] == "ready" and monitor["issues"] == []
    assert monitor["grid_source_type"] == "split"
    assert monitor["roles"].keys() == {"grid_import", "grid_export", "battery_power", "soc"}
    timestamps = {"observed_at": observed.isoformat(), "valid_until": (observed + timedelta(minutes=1)).isoformat()}
    assert monitor["grid"] == {"import_kw": 0, "export_kw": 0.5, "net_kw": -0.5, **timestamps}
    assert monitor["roles"] == {
        "grid_import": {"status": "ready", "value": 0, "unit": "kW", **timestamps},
        "grid_export": {"status": "ready", "value": 0.5, "unit": "kW", **timestamps},
        "battery_power": {"status": "ready", "value": -0.9, "unit": "kW", **timestamps},
        "soc": {"status": "ready", "value": 60, "unit": "%", **timestamps},
    }

    stale = observed - timedelta(seconds=61)
    hass.states.async_set("sensor.private_export", "900", {"unit_of_measurement": "W"}, timestamp=stale.timestamp())
    hass.states.async_set("sensor.private_battery", "unavailable", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.private_soc", "101", {"unit_of_measurement": "%"})
    monitor = (await _advisory_call(client, "dashboard"))["result"]["monitoring"]
    assert monitor["status"] == "partial" and monitor["grid"] is None
    assert monitor["roles"]["grid_import"]["value"] == 0
    assert monitor["roles"]["grid_export"] == {
        "status": "stale", "value": None, "unit": "kW", "observed_at": stale.isoformat(),
        "valid_until": (stale + timedelta(minutes=1)).isoformat(),
    }
    assert monitor["roles"]["battery_power"]["status"] == "unavailable"
    assert monitor["roles"]["soc"]["status"] == "invalid"
    hass.states.async_remove("sensor.private_import")
    monitor = (await _advisory_call(client, "dashboard"))["result"]["monitoring"]
    assert monitor["status"] == "unavailable" and monitor["grid"] is None
    assert monitor["roles"]["grid_import"]["status"] == "missing"
    assert all(item["value"] is None for item in monitor["roles"].values())

    hass.states.async_set("sensor.private_import", "0", {"unit_of_measurement": "W"})
    # Current previews reject this conflict. Exercise a stored configuration from an older build.
    hass.config_entries.async_update_entry(entry, options={
        **saved, CONF_ADVISORY: {**saved[CONF_ADVISORY], "grid_export_entity_id": "sensor.private_import"},
    })
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    dashboard = (await _advisory_call(client, "dashboard"))["result"]
    monitor = dashboard["monitoring"]
    assert monitor["grid"] is None
    assert monitor["issues"][:2] == [
        {"code": "duplicate_source", "signal": "grid_import"},
        {"code": "duplicate_source", "signal": "grid_export"},
    ]


async def test_history_command_counts_only_configured_recorder_statistics(
    recorder_mock, hass: HomeAssistant, settings, hass_ws_client,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client()
    assert (await _advisory_call(client, "history"))["result"]["status"] == "not_configured"
    for entity_id, value in (("sensor.import_power", "315"), ("sensor.export_power", "520")):
        hass.states.async_set(entity_id, value, {"unit_of_measurement": "W"})
    dashboard = await _configure_advisory(
        client, enabled=False, grid_source_type="split", grid_import_entity_id="sensor.import_power",
        grid_export_entity_id="sensor.export_power",
    )
    hour = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=5)
    for entity_id in ("sensor.import_power", "sensor.unselected"):
        async_import_statistics(
            hass, {"statistic_id": entity_id, "source": "recorder", "name": None, "has_sum": False,
                   "mean_type": StatisticMeanType.ARITHMETIC, "unit_class": "power", "unit_of_measurement": "W"},
            [{"start": hour, "mean": 315.0, "min": 300.0, "max": 320.0}],
        )
    await async_recorder_block_till_done(hass)
    hass.states.async_remove("sensor.import_power")
    result = await _advisory_call(client, "history")
    assert result["success"], result
    report = result["result"]
    assert report["status"] == "checked" and report["expected_buckets"] == 168
    assert report["configuration_revision"] == dashboard["configuration_revision"]
    assert report["signals"] == [
        {"role": "grid_import", "buckets": 1, "first_bucket": hour.isoformat(), "last_bucket": hour.isoformat()},
        {"role": "grid_export", "buckets": 0, "first_bucket": None, "last_bucket": None},
    ]
    with patch("custom_components.effihavex_ai.advisory_runtime.async_read_advisory_history") as read_history:
        assert (await _advisory_call(client, "history"))["result"] == report
        read_history.assert_not_called()
    updated = await _configure_advisory(client)
    history = (await _advisory_call(client, "history"))["result"]
    assert history["status"] == "not_configured"
    assert history["configuration_revision"] == updated["configuration_revision"]


async def test_power_forecast_access_revision_and_recorder_fallback(
    hass: HomeAssistant, settings, hass_ws_client, hass_read_only_access_token,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    admin = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    for entity_id, unit in (("sensor.pv", "W"), ("sensor.load", "kW"), ("sensor.energy", "kWh"),
                            ("sensor.utility", "MW")):
        hass.states.async_set(entity_id, "0", {"unit_of_measurement": unit})
    hass.states.async_set("sensor.old", "1", {"unit_of_measurement": "W", "restored": True})
    dashboard = (await _forecast_call(admin, "dashboard"))["result"]
    assert dashboard["settings"] == {"pv_entity_id": "", "base_load_entity_id": "",
                                     "weather_entity_id": "", "irradiance_entity_id": ""}
    ids = {option["entity_id"] for option in dashboard["sources"]}
    assert {"sensor.pv", "sensor.load"} <= ids
    assert not ids.intersection({"sensor.energy", "sensor.utility", "sensor.old"})
    assert CONF_FORECASTS not in entry.options
    revision = dashboard["configuration_revision"]
    mapping = {"pv_entity_id": "sensor.pv", "base_load_entity_id": ""}
    for command, args in (
        ("dashboard", {}), ("generate", {"configuration_revision": revision}),
        ("configure", {"configuration_revision": revision, "settings": mapping}),
    ):
        denied = await _forecast_call(viewer, command, **args)
        assert denied["error"]["code"] == "unauthorized"
    for invalid in (
        {**mapping, "base_load_entity_id": "sensor.pv"}, {**mapping, "pv_entity_id": "sensor.energy"},
        {**mapping, "pv_entity_id": "sensor.unknown"}, {**mapping, "pv_entity_id": "sensor.old"},
        {**mapping, "pv_entity_id": "switch.relay"}, {**mapping, "extra": True},
    ):
        rejected = await _forecast_call(admin, "configure", configuration_revision=revision, settings=invalid)
        assert rejected["error"]["code"] == "invalid_configuration"
    assert CONF_FORECASTS not in entry.options
    saved = await _forecast_call(admin, "configure", configuration_revision=revision, settings=mapping)
    assert saved["success"], saved
    current = saved["result"]["configuration_revision"]
    assert current != revision and entry.options[CONF_FORECASTS]["settings"] == {**dashboard["settings"], **mapping}
    for command, args in (("generate", {}), ("configure", {"settings": mapping})):
        stale = await _forecast_call(admin, command, configuration_revision=revision, **args)
        assert stale["error"]["code"] == "stale_configuration"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    reloaded = (await _forecast_call(admin, "dashboard"))["result"]
    assert reloaded["settings"] == {**dashboard["settings"], **mapping} and reloaded["configuration_revision"] == current
    result = await _forecast_call(admin, "generate", configuration_revision=current)
    assert result["success"], result
    assert [item["status"] for item in result["result"]["targets"]] == ["recorder_unavailable", "not_configured"]
    hass.states.async_remove("sensor.pv")
    missing = (await _forecast_call(admin, "generate", configuration_revision=current))["result"]
    assert missing["targets"][0]["status"] == "source_unavailable"
    assert not missing["targets"][0]["points"]
    cleared = await _forecast_call(admin, "configure", configuration_revision=current, settings=dashboard["settings"])
    assert cleared["success"] and cleared["result"]["settings"] == dashboard["settings"]


async def test_power_forecast_rejects_overlapping_requests_and_changed_sensor(
    hass: HomeAssistant, settings, hass_ws_client,
) -> None:
    from custom_components.effihavex_ai.forecast_history import async_read_forecast_history

    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client, other = await hass_ws_client(), await hass_ws_client()
    hass.states.async_set("sensor.pv", "0", {"unit_of_measurement": "W"})
    dashboard = (await _forecast_call(client, "dashboard"))["result"]
    mapping = {"pv_entity_id": "sensor.pv", "base_load_entity_id": ""}
    saved = await _forecast_call(
        client, "configure", settings=mapping, configuration_revision=dashboard["configuration_revision"],
    )
    revision = saved["result"]["configuration_revision"]
    started, resume = Event(), Event()

    async def delayed_read(*args, **kwargs):
        started.set()
        await resume.wait()
        return await async_read_forecast_history(*args, **kwargs)

    with patch("custom_components.effihavex_ai.forecast_runtime.async_read_forecast_history", delayed_read):
        pending = hass.async_create_task(_forecast_call(client, "generate", configuration_revision=revision))
        try:
            await wait_for(started.wait(), 5)
            for command, args in (("generate", {}), ("configure", {"settings": dashboard["settings"]})):
                reply = await _forecast_call(other, command, configuration_revision=revision, **args)
                assert reply["error"]["code"] == "unavailable"
            hass.states.async_remove("sensor.pv")
        finally:
            resume.set()
        assert (await pending)["error"]["code"] == "stale_configuration"
    assert entry.options[CONF_FORECASTS]["settings"] == {**dashboard["settings"], **mapping}
    assert (await _forecast_call(client, "generate", configuration_revision=revision))["success"]


async def test_power_forecast_hourly_medians_gaps_and_published_vintages(
    recorder_mock, hass: HomeAssistant, settings, hass_ws_client,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client()
    issued = datetime(2026, 2, 10, 11, 23, tzinfo=UTC)
    first = issued.replace(minute=0) + timedelta(hours=1)
    start = first - timedelta(hours=2)
    solar_samples = [(first - timedelta(days=day), watts) for day, watts in enumerate((300, 700, 500), 1)]
    solar_samples.extend((first - timedelta(days=day) + timedelta(hours=1), 0) for day in (1, 2, 3))
    # This isolated observation must never be projected across future PV gaps.
    solar_samples.append((start, 900))
    for entity_id, samples in (("sensor.array", solar_samples), ("sensor.demand", [(start, 420)])):
        hass.states.async_set(entity_id, "10", {"unit_of_measurement": "W"})
        async_import_statistics(
            hass, {"statistic_id": entity_id, "source": "recorder", "name": None, "has_sum": False,
                   "mean_type": StatisticMeanType.ARITHMETIC, "unit_class": "power", "unit_of_measurement": "W"},
            [{"start": stamp, "mean": float(value), "min": float(value), "max": float(value)}
             for stamp, value in sorted(samples)],
        )
    await async_recorder_block_till_done(hass)
    dashboard = (await _forecast_call(client, "dashboard"))["result"]
    mapping = {"pv_entity_id": "sensor.array", "base_load_entity_id": "sensor.demand"}
    configured = await _forecast_call(
        client, "configure", settings=mapping, configuration_revision=dashboard["configuration_revision"],
    )
    revision = configured["result"]["configuration_revision"]
    with patch.object(dt_util, "utcnow", return_value=issued):
        response = await _forecast_call(client, "generate", configuration_revision=revision)
        assert response["success"], response
        report = response["result"]
        with patch("custom_components.effihavex_ai.forecast_runtime.async_read_forecast_history") as read_history:
            assert (await _forecast_call(client, "generate", configuration_revision=revision))["result"] == report
            read_history.assert_not_called()
    assert report["lookback_hours"] == 336 and report["horizon_hours"] == 24
    assert report["source"] == "recorder_hourly_mean" and report["issued_at"] == issued.isoformat()
    pv, load = report["targets"]
    assert pv["status"] == load["status"] == "partial"
    assert pv["history_hours"] == 7 and load["history_hours"] == 1
    assert len(pv["points"]) == len(load["points"]) == 24
    assert pv["points"][0] == {
        "start": first.isoformat(), "end": (first + timedelta(hours=1)).isoformat(),
        "kw": 0.5, "sample_count": 3, "method": "daily_profile", "p10": 0.34, "p90": 0.66,
    }
    assert pv["points"][1]["kw"] == 0
    assert all(point["kw"] is None and point["method"] is None for point in pv["points"][2:])
    assert [point["kw"] for point in load["points"]] == [0.42] * 6 + [None] * 18
    assert all(point["method"] == "persistence" for point in load["points"][:6])
    assert "sensor." not in json.dumps(report)

    def archived():
        store = OperationalStore(entry.runtime_data.acquisition.path)
        return [store.forecast_at(f"recorder:{role}", as_of=issued) for role in ("pv", "base_load")]

    solar, demand = await hass.async_add_executor_job(archived)
    assert solar.snapshot_id == pv["snapshot_id"] and demand.snapshot_id == load["snapshot_id"]
    assert len(solar.points) == 2 and len(demand.points) == 6
    assert solar.configuration_revision == revision and solar.confidence == "point_only"
    assert all(point.p10 is None and point.p90 is None for point in solar.points)
    assert "sensor." not in str(solar.provenance)
    assert pv["accuracy"] is None and load["accuracy"] is None

    # A later, independently reported observation settles a previously forecast hour.
    async_import_statistics(
        hass, {"statistic_id": "sensor.array", "source": "recorder", "name": None, "has_sum": False,
               "mean_type": StatisticMeanType.ARITHMETIC, "unit_class": "power", "unit_of_measurement": "W"},
        [{"start": first, "mean": 800.0, "min": 750.0, "max": 850.0}],
    )
    await async_recorder_block_till_done(hass)
    with patch.object(dt_util, "utcnow", return_value=issued + timedelta(hours=2)):
        next_report = (await _forecast_call(client, "generate", configuration_revision=revision))["result"]
    assert next_report["targets"][0]["accuracy"] == {"hours": 1, "mae_kw": 0.3}
    assert next_report["targets"][1]["accuracy"] is None

    # The original profile can expire before its matching observation leaves the lookback.
    with (
        patch.object(dt_util, "utcnow", return_value=issued + timedelta(days=13, hours=3)),
        patch.object(OperationalStore, "record_recorder_forecasts") as publish,
    ):
        sparse = (await _forecast_call(client, "generate", configuration_revision=revision))["result"]
        publish.assert_not_called()
    assert all(target["status"] == "insufficient_history" for target in sparse["targets"])
    assert sparse["targets"][0]["accuracy"] == {"hours": 1, "mae_kw": 0.3}


async def test_flexible_timeline_authorization_validation_and_opt_in(
    hass: HomeAssistant, settings, hass_ws_client, hass_read_only_access_token,
) -> None:
    from custom_components.effihavex_ai.forecast_history import async_read_forecast_history

    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    admin = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    denied = await _timeline_call(viewer)
    assert not denied["success"] and denied["error"]["code"] == "unauthorized"
    await viewer.send_json_auto_id({"type": f"{DOMAIN}/timeline/plan", "settings": {}})
    assert (await viewer.receive_json())["error"]["code"] == "unauthorized"
    await admin.send_json_auto_id({"type": f"{DOMAIN}/timeline/plan", "settings": {"entity_id": "switch.load"}})
    assert (await admin.receive_json())["error"]["code"] == "invalid_configuration"
    for invalid in (
        {"power_kw": "0"}, {"power_kw": "-1"}, {"power_kw": "0.0001"}, {"power_kw": "10000.001"},
        {"power_kw": "1,5"}, {"power_kw": "1e2"}, {"power_kw": "NaN"}, {"power_kw": 1.5},
        {"duration_hours": 0}, {"duration_hours": 13, "horizon_hours": 24}, {"duration_hours": 4},
        {"horizon_hours": 0}, {"horizon_hours": 25}, {"horizon_hours": True}, {"duration_hours": True},
        {"entity_id": "switch.relay"},
    ):
        rejected = await _timeline_call(admin, **invalid)
        assert not rejected["success"], invalid
        assert rejected["error"]["code"] in ("invalid_configuration", "invalid_format")

    tariff = (await _tariff_call(admin, "dashboard"))["result"]
    await _save_tariff(admin, tariff["configuration_revision"], _tariff_settings(_tariff_profile()))
    for entity_id in ("sensor.array", "sensor.demand"):
        hass.states.async_set(entity_id, "0", {"unit_of_measurement": "W"})
    dashboard = (await _forecast_call(admin, "dashboard"))["result"]
    revision = dashboard["configuration_revision"]
    mapping = {"pv_entity_id": "sensor.array", "base_load_entity_id": ""}
    with patch("custom_components.effihavex_ai.forecast_runtime.async_read_forecast_history") as read_history:
        for selected in (mapping, {**mapping, "base_load_entity_id": "sensor.demand"}):
            missing = (await _timeline_call(admin))["result"]
            assert missing["status"] == "unavailable" and missing["reason"] == "forecast_sources"
            assert missing["best_index"] is None and not missing["candidates"]
            saved = await _forecast_call(admin, "configure", settings=selected, configuration_revision=revision)
            revision = saved["result"]["configuration_revision"]
        read_history.assert_not_called()
    no_history = (await _timeline_call(admin, power_kw="0.001", duration_hours=12, horizon_hours=24))["result"]
    assert no_history["status"] == "unavailable" and no_history["reason"] == "forecast_history"
    assert no_history["best_index"] is None and no_history["savings"] is None

    # A stop received from another session while Recorder is busy invalidates this comparison.
    other = await hass_ws_client()
    started, resume = Event(), Event()

    async def delayed_read(*args, **kwargs):
        started.set()
        await resume.wait()
        return await async_read_forecast_history(*args, **kwargs)

    with patch("custom_components.effihavex_ai.forecast_runtime.async_read_forecast_history", delayed_read):
        pending = hass.async_create_task(_timeline_call(admin))
        try:
            await wait_for(started.wait(), 5)
            overlap = await _timeline_call(other)
            assert overlap["error"]["code"] == "unavailable"
            assert (await _advisory_call(other, "stop"))["result"]["stopped"]
        finally:
            resume.set()
        assert (await pending)["error"]["code"] == "stale_configuration"
    with patch("custom_components.effihavex_ai.forecast_runtime.async_read_forecast_history") as read_history:
        blocked = (await _timeline_call(admin, power_kw="10000"))["result"]
        assert blocked["status"] == "unavailable" and blocked["reason"] == "stopped"
        assert blocked["best_index"] is None and not blocked["candidates"]
        read_history.assert_not_called()


async def test_flexible_timeline_isolated_from_simulation(hass: HomeAssistant, settings, hass_ws_client) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, data={**settings, CONF_OPERATING_MODE: "simulation"}, minor_version=CONFIG_MINOR_VERSION,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client()
    result = (await _timeline_call(client))["result"]
    assert result["status"] == "unavailable" and result["reason"] == "mode_unavailable"
    assert result["best_index"] is None and not result["candidates"]


async def test_flexible_timeline_recorder_shift_and_unpublished_export_price(
    recorder_mock, hass: HomeAssistant, settings, hass_ws_client,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client()
    now = datetime(2026, 2, 10, 11, 23, tzinfo=UTC)
    hour = timedelta(hours=1)
    first = now.replace(minute=0) + hour
    for entity_id, watts in (("sensor.array", (0, 1200, 1400)), ("sensor.demand", (400, 400, 400))):
        hass.states.async_set(entity_id, "0", {"unit_of_measurement": "W"})
        async_import_statistics(
            hass, {"statistic_id": entity_id, "source": "recorder", "name": None, "has_sum": False,
                   "mean_type": StatisticMeanType.ARITHMETIC, "unit_class": "power", "unit_of_measurement": "W"},
            [{"start": first - timedelta(days=day) + i * hour, "mean": float(w), "min": float(w), "max": float(w)}
             for day in (3, 2, 1) for i, w in enumerate(watts)],
        )
    await async_recorder_block_till_done(hass)
    dashboard = (await _forecast_call(client, "dashboard"))["result"]
    mapping = {"pv_entity_id": "sensor.array", "base_load_entity_id": "sensor.demand"}
    configured = await _forecast_call(
        client, "configure", settings=mapping, configuration_revision=dashboard["configuration_revision"],
    )
    assert configured["success"], configured
    tariff = (await _tariff_call(client, "dashboard"))["result"]
    profile = {**_tariff_profile(), "export_price": {"mode": "manual", "value": "0.20", "entity_id": None}}
    with patch.object(dt_util, "utcnow", return_value=now) as clock:
        missing = (await _timeline_call(client))["result"]
        assert missing["status"] == "unavailable" and missing["reason"] == "tariff_profile"
        saved = await _save_tariff(client, tariff["configuration_revision"], _tariff_settings(profile))
        options = dict(entry.options)
        with patch.object(type(hass.services), "async_call", autospec=True) as call:
            response = await _timeline_call(client, duration_hours=2, horizon_hours=4)
            call.assert_not_called()
        assert response["success"], response
        result = response["result"]
        assert entry.options == options
        assert result["schema_version"] == 1 and result["status"] == "partial" and result["reason"] is None
        assert result["profile_name"] == "Home" and result["currency"] == "PLN"
        assert result["as_of"] == result["issued_at"] == now.isoformat()
        assert result["expires_at"] == first.isoformat()
        assert result["tariff_revision"] == saved["configuration_revision"]
        assert result["forecast_revision"] == configured["result"]["configuration_revision"]
        assert result["tariff_published_at"] == entry.options[CONF_TARIFFS_SAVED_AT]
        assert all(result["snapshot_ids"][role] for role in ("pv", "base_load"))
        assert result["best_index"] == 1 and result["valid_count"] == 2
        first_run, shifted, gap = result["candidates"]
        assert first_run["start"] == first.isoformat() and shifted["start"] == (first + hour).isoformat()
        assert shifted["end"] == (first + 3 * hour).isoformat()
        # A two-hour 1 kW load replaces exports worth 0.20 PLN/kWh and buys the rest at 0.75.
        assert Decimal(first_run["cost"]) == Decimal("1.06")
        assert Decimal(shifted["grid_kwh"]) == Decimal("0.2") and Decimal(shifted["pv_kwh"]) == Decimal("1.8")
        assert Decimal(shifted["cost"]) == Decimal("0.51") and Decimal(result["savings"]) == Decimal("0.55")
        appliance = {
            "id": "washer", "name": "Washer", "rated_kw": "1", "power_kw": "1", "priority": 5,
            "duration_minutes": 60, "earliest_minute": 0, "latest_minute": 180, "min_run_minutes": 60,
            "min_down_minutes": 0, "allowed": [], "forbidden": [], "interruptible": False, "daily_kwh": "1",
        }
        inputs = {
            "horizon_hours": 3, "step_minutes": 60, "objective": "cost",
            "weights": {"cost": 1, "pv": 1, "independence": 1, "peak": 1, "comfort": 1},
            "max_load_kw": "1.5", "import_limit_kw": "2", "export_limit_kw": "2",
            "loads": [appliance, {**appliance, "id": "dryer", "forbidden": [[60, 120]]}],
        }
        with patch.object(type(hass.services), "async_call", autospec=True) as call:
            await client.send_json_auto_id({"type": f"{DOMAIN}/timeline/plan", "settings": inputs})
            planned = await client.receive_json()
            call.assert_not_called()
        assert planned["success"], planned
        plan = planned["result"]["plan"]
        assert plan["validated"] and plan["optimal"] and Decimal(plan["cost"]) == Decimal("0.51")
        assert {run["id"]: run["start"] for run in plan["runs"]} == {
            "washer": (first + hour).isoformat(), "dryer": (first + 2 * hour).isoformat(),
        }
        assert gap["reason"] == "forecast_gap" and gap["cost"] is None
        assert "sensor." not in json.dumps(result)
        with patch.object(OperationalStore, "forecast_at", return_value=None):
            stale = await _timeline_call(client)
            assert stale["error"]["code"] == "stale_configuration"

        # A calculation spanning its first proposed start must never reach the user.
        original_generate = entry.runtime_data.forecasts.async_generate

        async def late_report(revision):
            report = await original_generate(revision)
            clock.return_value = first
            return report

        with patch.object(entry.runtime_data.forecasts, "async_generate", late_report):
            expired = await _timeline_call(client)
            assert expired["error"]["code"] == "stale_configuration"
        clock.return_value = now

        # A valid current export price cannot stand in for a published future rate.
        hass.states.async_set("sensor.export_price", "0.5", {"unit_of_measurement": "PLN/kWh"},
                              timestamp=now.timestamp())
        # Editing the saved catalog while the forecast job is pending invalidates its result.
        other = await hass_ws_client()
        started, resume = Event(), Event()

        async def delayed_report(revision):
            report = await original_generate(revision)
            started.set()
            await resume.wait()
            return report

        with patch.object(entry.runtime_data.forecasts, "async_generate", delayed_report):
            pending = hass.async_create_task(_timeline_call(client))
            try:
                await wait_for(started.wait(), 5)
                mixed = await _save_tariff(other, saved["configuration_revision"], _tariff_settings(_tariff_profile()))
            finally:
                resume.set()
            assert (await pending)["error"]["code"] == "stale_configuration"
        assert mixed["quote"]["export_price"]["status"] == "ready"
        revised = (await _timeline_call(client))["result"]
        assert revised["status"] == "partial" and revised["valid_count"] == 1 and revised["best_index"] == 0
        assert [row["reason"] for row in revised["candidates"]] == [None, "export_price_gap", "export_price_gap"]
        assert Decimal(revised["candidates"][0]["cost"]) == Decimal("0.75")
        unavailable = (await _timeline_call(client, duration_hours=2))["result"]
        assert unavailable["status"] == "unavailable" and unavailable["reason"] == "no_valid_start"
        assert unavailable["best_index"] is None and unavailable["savings"] is None


async def test_tariff_profile_uses_live_entity_price_and_separate_flow_estimate(
    hass: HomeAssistant, settings, hass_ws_client,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    hass.states.async_set("sensor.utility_import", "2500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.utility_export", "0.5", {"unit_of_measurement": "kW"})
    hass.states.async_set("sensor.export_price", "-200", {"unit_of_measurement": "PLN/MWh"})
    hass.states.async_set("input_number.fixed_price", "0.8", {"unit_of_measurement": "zł/kWh"})
    hass.states.async_set("sensor.total_cost", "1.0", {"unit_of_measurement": "PLN"})
    await hass.async_block_till_done()
    client = await hass_ws_client()
    advisory = await _configure_advisory(
        client, enabled=False, grid_source_type="split", grid_import_entity_id="sensor.utility_import",
        grid_export_entity_id="sensor.utility_export",
    )
    initial = (await _tariff_call(client, "dashboard"))["result"]
    assert initial["settings"] == _tariff_settings(active=None)
    assert initial["quote"] is None and initial["estimate"] is None
    assert {source["entity_id"] for source in initial["sources"]} == {
        "sensor.export_price", "input_number.fixed_price",
    }
    configured = await _save_tariff(
        client, initial["configuration_revision"],
        _tariff_settings(_tariff_profile(), _tariff_profile("second", import_value="-0.15")),
    )
    assert configured["quote"]["import_price"]["mode"] == "manual"
    assert configured["quote"]["import_price"]["value"] == "0.75"
    assert Decimal(configured["quote"]["export_price"]["value"]) == Decimal("-0.2")
    assert configured["quote"]["export_price"]["observed_at"] is not None
    estimate = configured["estimate"]
    assert estimate["duration_minutes"] == 60
    expected_expiry = min(hass.states.get(entity).last_reported for entity in (
        "sensor.utility_import", "sensor.utility_export",
    )) + timedelta(seconds=90)
    assert estimate["valid_until"] == expected_expiry.isoformat()
    assert {key: Decimal(estimate[key]) for key in ("import_kwh", "export_kwh", "import_cost", "export_value", "net_cost")} == {
        "import_kwh": Decimal("2.5"), "export_kwh": Decimal("0.5"), "import_cost": Decimal("1.875"),
        "export_value": Decimal("-0.1"), "net_cost": Decimal("1.975"),
    }
    assert entry.options[CONF_TARIFFS]["active_profile_id"] == "home"
    assert (await _advisory_call(client, "dashboard"))["result"]["configuration_revision"] == advisory["configuration_revision"]

    hass.states.async_set("sensor.export_price", "350", {"unit_of_measurement": "PLN/MWh"})
    updated = (await _tariff_call(client, "dashboard"))["result"]
    assert Decimal(updated["quote"]["export_price"]["value"]) == Decimal("0.35")
    assert Decimal(updated["estimate"]["net_cost"]) == Decimal("1.70")
    assert updated["configuration_revision"] == configured["configuration_revision"]

    hass.states.async_set("sensor.export_price", "0.35", {"unit_of_measurement": "EUR/kWh"})
    mismatch = (await _tariff_call(client, "dashboard"))["result"]
    assert mismatch["quote"]["export_price"]["status"] == "currency_mismatch"
    assert mismatch["estimate"]["export_value"] is None and mismatch["estimate"]["net_cost"] is None
    assert Decimal(mismatch["estimate"]["import_cost"]) == Decimal("1.875")
    hass.states.async_set("sensor.utility_export", STATE_UNAVAILABLE, {"unit_of_measurement": "kW"})
    no_power = (await _tariff_call(client, "dashboard"))["result"]
    assert no_power["estimate"] is None and no_power["quote"]["import_price"]["status"] == "ready"

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    reloaded = (await _tariff_call(client, "dashboard"))["result"]
    assert reloaded["configuration_revision"] == configured["configuration_revision"]
    switched = await _save_tariff(
        client, reloaded["configuration_revision"], {**reloaded["settings"], "active_profile_id": "second"},
    )
    assert switched["quote"]["import_price"]["value"] == "-0.15"


async def test_tariff_api_requires_admin_revision_and_fresh_prices(
    hass: HomeAssistant, settings, hass_ws_client, hass_read_only_access_token,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    admin = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    initial = (await _tariff_call(admin, "dashboard"))["result"]
    revision = initial["configuration_revision"]
    catalog = _tariff_settings(_tariff_profile())
    for command, args in (
        ("dashboard", {}), ("forecast", {}), ("preview", {"settings": catalog, "configuration_revision": revision}),
        ("configure", {"preview_id": "0" * 32}),
    ):
        denied = await _tariff_call(viewer, command, **args)
        assert not denied["success"] and denied["error"]["code"] == "unauthorized"
    first = await _tariff_call(admin, "preview", settings=catalog, configuration_revision=revision)
    assert first["result"]["quote"]["export_price"]["status"] == "missing"
    current = await _save_tariff(admin, revision, catalog)
    stale = await _tariff_call(admin, "configure", preview_id=first["result"]["preview_id"])
    assert not stale["success"] and stale["error"]["code"] == "stale_configuration"
    obsolete = await _tariff_call(admin, "preview", settings=catalog, configuration_revision=revision)
    assert not obsolete["success"] and obsolete["error"]["code"] == "stale_configuration"

    now = datetime.now(UTC)
    for state, unit, timestamp, expected in (
        ("0.10", "PLN/kWh", now - timedelta(seconds=31), "stale"),
        ("0.10", "PLN/kWh", now + timedelta(minutes=5), "future"),
        ("unavailable", "PLN/kWh", now, "unavailable"),
        ("0.10", "PLN", now, "invalid_unit"),
        ("not-a-number", "PLN/kWh", now, "invalid_value"),
    ):
        hass.states.async_set("sensor.export_price", state, {"unit_of_measurement": unit}, timestamp=timestamp.timestamp())
        quote = (await _tariff_call(admin, "dashboard"))["result"]["quote"]["export_price"]
        assert quote["status"] == expected and quote["value"] is None
    assert current["settings"]["active_profile_id"] == "home"


async def test_tariff_forecast_keeps_live_entity_price_out_of_future_windows(
    hass: HomeAssistant, settings, hass_ws_client,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("sensor.export_price", "0.5", {"unit_of_measurement": "PLN/kWh"})
    client = await hass_ws_client()
    no_profile = (await _tariff_call(client, "forecast", hours=2))["result"]
    assert no_profile["status"] == "unavailable" and no_profile["reason"] == "no_active_profile"
    initial = (await _tariff_call(client, "dashboard"))["result"]
    saved = await _save_tariff(client, initial["configuration_revision"], _tariff_settings(_tariff_profile()))
    assert saved["quote"]["export_price"]["status"] == "ready"
    forecast = (await _tariff_call(client, "forecast", hours=2))["result"]
    assert forecast["status"] == "partial"
    assert forecast["published_at"] == entry.options[CONF_TARIFFS_SAVED_AT]
    assert forecast["revision"] == saved["configuration_revision"]
    assert datetime.fromisoformat(forecast["end"]) - datetime.fromisoformat(forecast["start"]) == timedelta(hours=2)
    assert len(forecast["windows"]) == 1
    row = forecast["windows"][0]
    assert row["import_rate"] == "0.75" and row["export_rate"] is None
    assert row["export_reason"] == "entity_validity_unverified"


async def test_development_diagnostics_has_all_engine_records_and_no_sensor_data(
    hass: HomeAssistant, settings, hass_ws_client, hass_read_only_access_token,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("sensor.private_fixture", "fixture-sensitive-value")
    admin = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    command = {"type": f"{DOMAIN}/development/diagnostics"}
    await viewer.send_json_auto_id(command)
    assert (await viewer.receive_json())["error"]["code"] == "unauthorized"
    await admin.send_json_auto_id(command)
    reply = await admin.receive_json()
    assert reply["success"], reply
    result = reply["result"]
    assert result["non_actuating"] is True
    assert result["build"]["integration"] == result["build"]["product"]
    assert result["build"] == (await async_get_config_entry_diagnostics(hass, entry))["build"]
    assert {module["id"] for module in result["modules"] if module["id"].startswith("EHX-")} == {
        f"EHX-{number}" for number in range(201, 217)
    }
    views = {view["id"]: view for view in result["views"]}
    assert views["diagnostics"]["available"] and views["update-manager"]["available"]
    assert result["worker"]["status"] == "not_configured"
    encoded = json.dumps(result)
    assert "private_fixture" not in encoded and "fixture-sensitive-value" not in encoded


async def test_tariff_calendar_tracks_both_dst_occurrences_and_caps_cost_estimate(
    hass: HomeAssistant, settings, hass_ws_client,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client()
    start = datetime(2026, 10, 25, 0, 25, tzinfo=UTC)
    for entity, state, unit in (
        ("sensor.utility_import", "1200", "W"), ("sensor.utility_export", "0.6", "kW"),
        ("sensor.export_price", "400", "PLN/MWh"),
    ):
        hass.states.async_set(entity, state, {"unit_of_measurement": unit}, timestamp=start.timestamp())
    await _configure_advisory(
        client, enabled=False, grid_source_type="split", grid_import_entity_id="sensor.utility_import",
        grid_export_entity_id="sensor.utility_export",
    )
    initial = (await _tariff_call(client, "dashboard"))["result"]
    profile = _tariff_profile()
    rule = {"id": "night", "name": "Night", "weekdays": [6], "start": "02:15", "end": "02:45",
            "effective_from": "2026-10-25", "effective_until": "2026-10-26",
            "import_price": {"mode": "manual", "value": "1.5", "entity_id": None}, "export_price": None}
    calendar = {"time_zone": "Europe/Warsaw", "rules": [rule]}
    with patch("custom_components.effihavex_ai.tariff_runtime.dt_util", wraps=dt_util) as clock:
        clock.utcnow.return_value = start
        base = await _save_tariff(client, initial["configuration_revision"], _tariff_settings(profile))
        assert "calendar" not in base["quote"]
        revision = base["configuration_revision"]
        overlapping = await _tariff_call(client, "preview", configuration_revision=revision, settings=_tariff_settings({
            **profile, "calendar": {**calendar, "rules": [rule, {**rule, "id": "duplicate", "name": "Duplicate"}]},
        }))
        assert not overlapping["success"] and overlapping["error"]["code"] == "invalid_configuration"

        proposed = await _tariff_call(client, "preview", configuration_revision=revision,
                                      settings=_tariff_settings({**profile, "calendar": calendar}))
        assert proposed["success"], proposed
        assert proposed["result"]["changes"] == [
            {"field": "profiles.home.calendar", "previous": None, "value": calendar},
        ]
        assert proposed["result"]["quote"]["calendar"]["saved_at"] is None
        applied = await _tariff_call(client, "configure", preview_id=proposed["result"]["preview_id"])
        assert applied["success"], applied
        first = applied["result"]
        first_boundary = "2026-10-25T00:45:00+00:00"
        assert first["quote"]["calendar"] == {
            "time_zone": "Europe/Warsaw", "active_rule_id": "night", "active_rule_name": "Night",
            "next_change_at": first_boundary, "saved_at": start.isoformat(),
        }
        assert first["quote"]["import_price"]["valid_until"] == first_boundary
        assert entry.options[CONF_TARIFFS_SAVED_AT] == start.isoformat()
        assert first["estimate"]["duration_minutes"] == 20
        assert Decimal(first["estimate"]["net_cost"]) == Decimal("0.52")

        for at, active_rule, price, next_boundary in (
            (datetime(2026, 10, 25, 0, 50, tzinfo=UTC), None, "0.75", "2026-10-25T01:15:00+00:00"),
            (datetime(2026, 10, 25, 1, 25, tzinfo=UTC), "night", "1.5", "2026-10-25T01:45:00+00:00"),
            (datetime(2026, 10, 26, 1, 25, tzinfo=UTC), None, "0.75", None),
        ):
            clock.utcnow.return_value = at
            result = (await _tariff_call(client, "dashboard"))["result"]
            assert result["quote"]["calendar"]["active_rule_id"] == active_rule
            assert result["quote"]["calendar"]["next_change_at"] == next_boundary
            assert result["quote"]["import_price"]["value"] == price
            assert result["configuration_revision"] == first["configuration_revision"]
            assert result["estimate"] is None

        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        reloaded = (await _tariff_call(client, "dashboard"))["result"]
        assert reloaded["quote"]["calendar"]["saved_at"] == start.isoformat()
        assert reloaded["settings"]["profiles"][0]["calendar"] == calendar


async def test_native_panel_serves_bundled_assets_and_reregisters(
    hass: HomeAssistant, settings, hass_client_no_auth, hass_ws_client, hass_read_only_access_token,
) -> None:
    assert await async_setup_component(hass, "http", {})
    # Exercise HA's panel registry, get_panels command and HTTP routes without the Lovelace bundle.
    hass.config.components.add("frontend")
    hass.data[DATA_PANELS_CONFIG] = {}
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    panel = hass.data[DATA_PANELS][PANEL_PATH].to_response()
    assert panel["require_admin"]
    snapshot = await async_get_config_entry_diagnostics(hass, entry)
    assert snapshot["panel"] == {"path": "/effihavex-ai", "status": "registered"}
    websocket_api.async_register_command(hass, websocket_get_panels)
    admin = await hass_ws_client()
    reader = await hass_ws_client(access_token=hass_read_only_access_token)
    for socket, visible in ((admin, True), (reader, False)):
        await socket.send_json_auto_id({"type": "get_panels"})
        response = await socket.receive_json()
        assert response["success"]
        assert (PANEL_PATH in response["result"]) is visible
    assert panel["show_in_sidebar"] and panel["default_visible"]
    custom_panel = panel["config"]["_panel_custom"]
    version = snapshot["build"]["frontend"]
    assert re.fullmatch(r"[a-f0-9]{12}", version)
    assert custom_panel["name"] == f"{PANEL_ELEMENT}-{version}"
    module = custom_panel["module_url"]
    assert module == f"{PANEL_ASSET_PATH}?v={version}"
    client = await hass_client_no_auth()
    for path in (module, PANEL_ASSET_PATH.replace("advisory-panel.js", "tokens.css"),
                 PANEL_ASSET_PATH.replace("advisory-panel.js", "panel.css")):
        response = await client.get(path)
        assert response.status == 200 and await response.read()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not async_panel_exists(hass, PANEL_PATH)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert async_panel_exists(hass, PANEL_PATH)
    assert hass.data[DATA_PANELS][PANEL_PATH].to_response()["config"]["_panel_custom"] == custom_panel


@pytest.mark.parametrize("unload_before_frontend", [False, True])
async def test_panel_recovers_when_frontend_loads_after_config_entry(
    hass: HomeAssistant, settings, unload_before_frontend: bool,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert not async_panel_exists(hass, PANEL_PATH)
    if unload_before_frontend:
        assert await hass.config_entries.async_unload(entry.entry_id)

    hass.config.components.add("frontend")
    hass.bus.async_fire_internal(EVENT_COMPONENT_LOADED, EventComponentLoaded(component="frontend"))
    await hass.async_block_till_done(wait_background_tasks=True)
    if unload_before_frontend:
        assert not async_panel_exists(hass, PANEL_PATH)
        assert await hass.config_entries.async_setup(entry.entry_id)
    assert async_panel_exists(hass, PANEL_PATH)
    snapshot = await async_get_config_entry_diagnostics(hass, entry)
    assert snapshot["panel"] == {"path": "/effihavex-ai", "status": "registered"}


async def test_panel_asset_error_leaves_integration_available(
    hass: HomeAssistant, settings, caplog: pytest.LogCaptureFixture,
) -> None:
    assert await async_setup_component(hass, "http", {})
    hass.config.components.add("frontend")
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    with patch("custom_components.effihavex_ai.advisory_panel._asset_version", side_effect=FileNotFoundError):
        assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.LOADED
    assert not async_panel_exists(hass, PANEL_PATH)
    snapshot = await async_get_config_entry_diagnostics(hass, entry)
    assert snapshot["panel"] == {"path": "/effihavex-ai", "status": "registration_failed"}
    assert "EffiHavex sidebar assets are missing or unreadable" in caplog.text


async def test_opt_in_discovery_and_local_monitor_acquisition(hass: HomeAssistant, settings) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=settings, minor_version=CONFIG_MINOR_VERSION)
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    source = registry.async_get_or_create(
        "sensor", "test_platform", "site_power",
        suggested_object_id="site_power", original_device_class="power", unit_of_measurement="W",
    )
    hass.states.async_set(source.entity_id, "750", {"device_class": "power", "unit_of_measurement": "W"})

    assert await hass.config_entries.async_setup(entry.entry_id)
    inactive = entry.runtime_data.acquisition
    inactive.schedule(datetime.now(UTC))
    await hass.async_block_till_done()
    assert inactive.status == "disabled"
    assert not await hass.async_add_executor_job(inactive.path.exists)

    form = await hass.config_entries.options.async_init(entry.entry_id)
    assert form["type"] is FlowResultType.FORM
    assert form["data_schema"]({})[CONF_SOURCES] == []
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {**settings, CONF_SOURCES: [source.id]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options[CONF_SOURCES] == {source.id: "kW"}

    acquisition = entry.runtime_data.acquisition
    assert not acquisition.path.exists()
    now = datetime.now(UTC)
    executor = hass.async_add_executor_job
    release_write = Event()

    async def delayed_executor(function, *args):
        await release_write.wait()
        return await executor(function, *args)

    with patch.object(hass, "async_add_executor_job", delayed_executor):
        acquisition.schedule(now)
        acquisition.schedule(now + timedelta(microseconds=1))
        release_write.set()
        await hass.async_block_till_done()
    store = await hass.async_add_executor_job(OperationalStore, acquisition.path)
    interval = TimeInterval(now - timedelta(minutes=1), now + timedelta(minutes=1))
    measurements = await hass.async_add_executor_job(store.read_measurements, source.id, interval)
    assert len(measurements) == 1
    assert measurements[0].quantity.value == Decimal("0.750")
    assert measurements[0].quantity.unit is Unit.KW

    hass.states.async_set(source.entity_id, "unavailable", {"device_class": "power", "unit_of_measurement": "W"})
    acquisition.schedule(datetime.now(UTC))
    await hass.async_block_till_done()
    measurements = await hass.async_add_executor_job(store.read_measurements, source.id, interval)
    assert len(measurements) == 2
    assert QualityFlag.UNAVAILABLE in measurements[1].quality.flags
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["acquisition"] == {
        "configured_sources": 1, "status": "sampled", "samples": 1, "usable_samples": 0, "retention_error": False,
    }
    assert source.entity_id not in str(diagnostics) and source.id not in str(diagnostics)

    assert er.async_get(hass).async_get_entity_id("select", DOMAIN, f"{entry.entry_id}:{CONF_OPERATING_MODE}") is None
    entry.runtime_data.observer.paused = True
    acquisition.schedule(datetime.now(UTC))
    await hass.async_block_till_done()
    assert await hass.async_add_executor_job(store.read_measurements, source.id, interval) == measurements
    assert (await async_get_config_entry_diagnostics(hass, entry))["acquisition"]["status"] == "paused"

    form = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {**settings, CONF_OPERATING_MODE: "simulation", CONF_SOURCES: []}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    maintenance = entry.runtime_data.acquisition
    maintenance.schedule(now + timedelta(days=8))
    await hass.async_block_till_done()
    assert await hass.async_add_executor_job(store.read_measurements, source.id, interval) == ()
    assert maintenance.status == "disabled"
    assert maintenance.retention_error is False


async def test_discovery_limits_inspected_entries_as_well_as_results(hass: HomeAssistant) -> None:
    registry = er.async_get(hass)
    registry.async_get_or_create("light", "test_platform", "irrelevant")
    first = registry.async_get_or_create("sensor", "test_platform", "first", unit_of_measurement="W")
    second = registry.async_get_or_create("sensor", "test_platform", "second", unit_of_measurement="W")
    module = "custom_components.effihavex_ai.sources"

    with patch(f"{module}.REGISTRY_SCAN_LIMIT", 1):
        assert list(discover_sources(hass)) == []
    with patch(f"{module}.SUGGESTION_LIMIT", 1):
        assert [key for key, _ in discover_sources(hass)] == [first.id]
    assert [key for key, _ in discover_sources(hass)] == [first.id, second.id]
