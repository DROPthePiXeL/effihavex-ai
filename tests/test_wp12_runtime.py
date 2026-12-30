"""WP12 runtime integration tests for BuildingController, 6 cross-domain slices, staleness, persistence, and discovery helpers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from custom_components.effihavex_ai.building_runtime import BuildingController
from custom_components.effihavex_ai.const import CONF_BUILDING_MODEL, CONF_TELEMETRY_MAP
from custom_components.effihavex_ai.ehx_core.building_discovery_core import (
    DiscoveredEntitySnapshot,
    DiscoveredHaDevice,
    analyze_historical_series,
    detect_configuration_changes,
    detect_mapping_conflicts,
    run_building_discovery,
    suggest_installation_topology,
)
from custom_components.effihavex_ai.ehx_core.building_model import (
    BuildingDevice,
    BuildingProfile,
    ConfigScope,
    InstallationCategory,
    RoomRecord,
    UniversalBuildingModel,
    UtilityKind,
)
from custom_components.effihavex_ai.ehx_core.multi_utility import assess_building_module_readiness
from custom_components.effihavex_ai.intelligence_runtime import build_device_profiles_report


class _FakeStates:
    def __init__(self, states: dict[str, SimpleNamespace]) -> None:
        self._states = states

    def get(self, entity_id: str) -> SimpleNamespace | None:
        return self._states.get(entity_id)

    def async_all(self) -> list[SimpleNamespace]:
        return list(self._states.values())


class _FakeConfigEntries:
    def __init__(self, entry: SimpleNamespace) -> None:
        self._entry = entry

    def async_update_entry(self, entry: SimpleNamespace, *, options: dict) -> None:
        entry.options = options


def _mk_state(eid: str, val: str, *, unit: str = "", dclass: str = "", ts: datetime | None = None, attrs: dict | None = None) -> SimpleNamespace:
    a = dict(attrs or {})
    if unit:
        a["unit_of_measurement"] = unit
    if dclass:
        a["device_class"] = dclass
    return SimpleNamespace(
        entity_id=eid,
        state=val,
        name=eid,
        attributes=a,
        last_updated=ts or datetime.now(UTC),
        last_changed=ts or datetime.now(UTC),
    )


def _mk_controller(states: dict[str, SimpleNamespace], model: UniversalBuildingModel, *, tariff_dash: dict | None = None, options: dict | None = None) -> tuple[BuildingController, SimpleNamespace]:
    opts = {CONF_BUILDING_MODEL: {"schema_version": 1, "model": model.to_dict(), "wizard": {"step": 0, "completed": True}}}
    if options:
        opts.update(options)
    entry = SimpleNamespace(entry_id="test_entry", options=opts, data={})
    tariffs = SimpleNamespace(active_profile_id="pln_1", dashboard=lambda: tariff_dash or {}) if tariff_dash else None
    intel = SimpleNamespace(_telemetry_map=lambda: opts.get(CONF_TELEMETRY_MAP, {}))
    runtime = SimpleNamespace(
        closed=False,
        worker_bridge=None,
        tariffs=tariffs,
        forecasts=None,
        intelligence=intel,
    )
    entry.runtime_data = runtime
    hass = SimpleNamespace(
        states=_FakeStates(states),
        config_entries=_FakeConfigEntries(entry),
    )
    return BuildingController(hass, entry), entry


class TestWP12RuntimeIntegration(unittest.TestCase):
    def test_default_profiles_report_excludes_reference_fixtures(self) -> None:
        default_report = build_device_profiles_report()
        self.assertEqual(default_report["reference_installations"], [])
        self.assertEqual(default_report["lab_reference_fixtures_count"], 2)
        lab_report = build_device_profiles_report(include_lab_fixtures=True)
        self.assertEqual(len(lab_report["reference_installations"]), 2)

    def test_all_six_cross_domain_slices_and_persisted_decision_history(self) -> None:
        now = datetime.now(UTC)
        model = UniversalBuildingModel(
            profile=BuildingProfile(
                building_id="home",
                name="Test House",
                utilities=(UtilityKind.ELECTRICITY, UtilityKind.SOLAR_PV, UtilityKind.WATER, UtilityKind.THERMAL),
            ),
            rooms=(RoomRecord(room_id="rm_salon", name="Salon"),),
            devices=(
                BuildingDevice(device_id="pv1", name="PV", category=InstallationCategory.PV_INVERTER, confirmed=True, scope=ConfigScope.USER_CONFIRMED.value, entity_bindings={"pv_power": "sensor.pv"}),
                BuildingDevice(device_id="gm1", name="Grid", category=InstallationCategory.ELECTRICITY_METER, confirmed=True, scope=ConfigScope.USER_CONFIRMED.value, entity_bindings={"grid_power": "sensor.grid"}),
                BuildingDevice(device_id="wm1", name="Water", category=InstallationCategory.WATER_METER, confirmed=True, scope=ConfigScope.USER_CONFIRMED.value, entity_bindings={"volume_m3": "sensor.water", "dhw_temperature": "sensor.dhw_t"}),
                BuildingDevice(device_id="cm1", name="Salon Sensors", category=InstallationCategory.COMFORT_ROOM, room_id="rm_salon", confirmed=True, scope=ConfigScope.USER_CONFIRMED.value, entity_bindings={"temperature": "sensor.t_in", "humidity": "sensor.rh", "co2": "sensor.co2", "occupancy": "binary_sensor.occ"}),
                BuildingDevice(device_id="lt1", name="Hall Light", category=InstallationCategory.LIGHTING_ZONE, room_id="rm_salon", confirmed=True, scope=ConfigScope.USER_CONFIRMED.value, entity_bindings={"light_state": "light.hall"}),
            ),
        )
        states = {
            "sensor.pv": _mk_state("sensor.pv", "4.0", unit="kW", dclass="power", ts=now),
            "sensor.grid": _mk_state("sensor.grid", "1.0", unit="kW", dclass="power", ts=now),
            "sensor.water": _mk_state("sensor.water", "0.25", unit="m³", dclass="water", ts=now),
            "sensor.dhw_t": _mk_state("sensor.dhw_t", "42.0", unit="°C", dclass="temperature", ts=now),
            "sensor.t_in": _mk_state("sensor.t_in", "21.0", unit="°C", dclass="temperature", ts=now),
            "sensor.rh": _mk_state("sensor.rh", "52.0", unit="%", dclass="humidity", ts=now),
            "sensor.co2": _mk_state("sensor.co2", "1300.0", unit="ppm", dclass="carbon_dioxide", ts=now),
            "binary_sensor.occ": _mk_state("binary_sensor.occ", "off", ts=now),
            "light.hall": _mk_state("light.hall", "on", ts=now),
            "weather.home": _mk_state("weather.home", "cloudy", attrs={"temperature": 2.0}, ts=now),
        }
        tariff_dash = {"quote": {"import_price": {"status": "ready", "value": "1.30"}}, "min_upcoming_import_price": "0.60"}
        ctrl, entry = _mk_controller(states, model, tariff_dash=tariff_dash, options={CONF_TELEMETRY_MAP: {"outdoor_temp_entity_id": "weather.home"}})
        out = ctrl.evaluate_cross_domain(now=now, persist=True)
        for slice_name in (
            "heating_electricity_shift",
            "heating_ventilation_balance",
            "pv_dhw_coupling",
            "occupancy_lighting",
            "water_dhw_energy",
            "equipment_lifetime_guard",
        ):
            self.assertEqual(out["slice_status"][slice_name], "evaluated", slice_name)
        self.assertGreaterEqual(len(out["recommendations"]), 4)
        self.assertGreater(out["water_dhw_energy"]["thermal_kwh"], 0)

        # Persisted decision_history survives reloading controller!
        ctrl_reloaded = BuildingController(SimpleNamespace(states=_FakeStates(states), config_entries=_FakeConfigEntries(entry)), entry)
        self.assertGreaterEqual(len(ctrl_reloaded.decision_history()["entries"]), 4)

    def test_stale_sensors_do_not_trigger_false_recommendations(self) -> None:
        now = datetime.now(UTC)
        stale_ts = now - timedelta(hours=2)
        model = UniversalBuildingModel(
            rooms=(RoomRecord(room_id="rm1", name="Office"),),
            devices=(
                BuildingDevice(device_id="cm1", name="Office", category=InstallationCategory.COMFORT_ROOM, room_id="rm1", confirmed=True, entity_bindings={"co2": "sensor.co2"}),
            ),
        )
        ctrl, _ = _mk_controller({"sensor.co2": _mk_state("sensor.co2", "2000", unit="ppm", ts=stale_ts)}, model)
        out = ctrl.evaluate_cross_domain(now=now)
        self.assertEqual(out["slice_status"]["heating_ventilation_balance"], "missing_sensor")
        self.assertEqual(out["recommendations"], [])

    def test_conflicts_changes_topology_and_historical_analysis(self) -> None:
        model = UniversalBuildingModel(
            devices=(
                BuildingDevice(device_id="m1", name="Meter 1", category=InstallationCategory.ELECTRICITY_METER, ha_device_id="ha1", entity_bindings={"grid_power": "sensor.kwh_wrong"}, confirmed=True),
                BuildingDevice(device_id="m2", name="Meter 2", category=InstallationCategory.ELECTRICITY_METER, entity_bindings={"grid_power": "sensor.kwh_wrong"}, confirmed=True),
            ),
        )
        disc = run_building_discovery(
            [], [], [DiscoveredHaDevice("ha1", "New Name"), DiscoveredHaDevice("ha2", "Extra")],
            [
                DiscoveredEntitySnapshot("sensor.kwh_wrong", "sensor", "Energy", "10", "kWh", "energy", ha_device_id="ha1"),
                DiscoveredEntitySnapshot("sensor.pv_power", "sensor", "PV Power", "2000", "W", "power", ha_device_id="ha2"),
                DiscoveredEntitySnapshot("sensor.bat_soc", "sensor", "Battery SOC", "55", "%", "battery"),
            ],
        )
        conflicts = detect_mapping_conflicts(model, disc)
        kinds = {c["kind"] for c in conflicts}
        self.assertIn("duplicate_binding", kinds)
        self.assertIn("unit_mismatch", kinds)

        changes = detect_configuration_changes(model, disc)
        self.assertTrue(changes["has_changes"])
        self.assertGreaterEqual(len(changes["new_devices"]), 1)

        topo = suggest_installation_topology(disc["devices"])
        self.assertTrue(len(topo) >= 1)

        hist = analyze_historical_series("sensor.pv", [0.0, 0.0, 2.5, 3.0, 0.0, 0.0], daytime_flags=[False, False, True, True, False, False])
        self.assertTrue(hist["solar_profile_like"])
        self.assertFalse(hist["is_stuck_constant"])

        readiness = assess_building_module_readiness(model)
        self.assertIn("runtime_integrated", readiness["modules"]["basic_monitoring"])
        self.assertIn("implementation_level", readiness["modules"]["basic_monitoring"])


if __name__ == "__main__":
    unittest.main()
