"""WP11 Mandatory Scenarios (A-L), Reference Isolation, Cross-Domain & Missing-Data Tests."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from custom_components.effihavex_ai.ehx_core.building_discovery_core import (
    DiscoveredEntitySnapshot,
    DiscoveredFloor,
    DiscoveredHaDevice,
    DiscoveredRoom,
    merge_discovery_into_model,
    run_building_discovery,
)
from custom_components.effihavex_ai.ehx_core.building_model import (
    BuildingDevice,
    BuildingProfile,
    BuildingType,
    ConfigScope,
    DataState,
    HeatingType,
    InstallationCategory,
    UniversalBuildingModel,
    UtilityKind,
    apply_contamination_repair,
    detect_reference_contamination,
    preview_contamination_repair,
)
from custom_components.effihavex_ai.ehx_core.cross_domain import (
    CandidateObjectiveMetrics,
    evaluate_equipment_lifetime_guard,
    evaluate_heating_electricity_shift,
    evaluate_heating_ventilation_balance,
    evaluate_occupancy_lighting,
    evaluate_pv_dhw_coupling,
    evaluate_water_dhw_energy,
    normalize_and_score_objectives,
)
from custom_components.effihavex_ai.ehx_core.device_profiles import (
    GENERIC_HA_INVERTER,
    GENERIC_POWER_SENSOR,
    REFERENCE_INSTALLATION_A,
    REFERENCE_INSTALLATION_B,
)
from custom_components.effihavex_ai.ehx_core.multi_utility import (
    BuildingObjectivePreset,
    BuildingObjectives,
    HardBuildingConstraints,
    assess_building_module_readiness,
)
from custom_components.effihavex_ai.intelligence_runtime import build_device_profiles_report


class TestWP11ReferenceIsolationAndScenarios(unittest.TestCase):
    def test_reference_installations_never_leak_and_have_no_undefined_fields(self) -> None:
        # Live compatibility catalog defaults exclude lab fixtures when requested with False.
        live = build_device_profiles_report(include_lab_fixtures=False)
        self.assertEqual(live["scope"], "compatibility_catalog_only")
        self.assertFalse(live["installed_in_building_confirmed"])
        self.assertEqual(live["reference_installations"], [])
        self.assertEqual(live["lab_reference_fixtures_count"], 2)

        # Fixture dicts explicitly carry name + both battery keys (never missing/undefined).
        for ref in (REFERENCE_INSTALLATION_A, REFERENCE_INSTALLATION_B):
            d = ref.as_fixture_dict()
            self.assertTrue(d["name"])
            self.assertIn("battery_kwh", d)
            self.assertIn("battery_capacity_kwh", d)
            self.assertTrue(d["is_reference_fixture"])
            self.assertFalse(d["installed_in_building"])

        # Generic power meter is distinct from PV inverter.
        self.assertNotEqual(GENERIC_HA_INVERTER.category, GENERIC_POWER_SENSOR.category)
        self.assertNotEqual(GENERIC_HA_INVERTER.model, "Home Assistant Power Sensor")

    def test_scenario_a_apartment_no_pv_no_battery_no_hp(self) -> None:
        disc = run_building_discovery(
            [DiscoveredFloor("f0", "Pietro 2", 2)],
            [DiscoveredRoom("salon", "Salon", "f0"), DiscoveredRoom("syp", "Sypialnia", "f0")],
            [DiscoveredHaDevice("d_aq", "Czujnik Salon", "Aqara", "WSDCGQ11LM", "salon")],
            [
                DiscoveredEntitySnapshot("sensor.salon_temp", "sensor", "Salon Temp", "21.4", "°C", "temperature", ha_device_id="d_aq", ha_area_id="salon"),
                DiscoveredEntitySnapshot("sensor.salon_hum", "sensor", "Salon RH", "48", "%", "humidity", ha_device_id="d_aq", ha_area_id="salon"),
                DiscoveredEntitySnapshot("sensor.house_power", "sensor", "Moc gniazdek", "320", "W", "power"),
            ],
        )
        cats = {d["category"] for d in disc["devices"]}
        self.assertIn("comfort_room", cats)
        self.assertIn("electricity_meter", cats)
        # Generic power sensor MUST NOT be misclassified as PV inverter!
        self.assertNotIn("pv_inverter", cats)
        self.assertNotIn("battery_storage", cats)
        self.assertNotIn("heat_pump_hvac", cats)
        self.assertGreaterEqual(disc["report"]["relationships_suggested"], 2)

        model, _ = merge_discovery_into_model(
            UniversalBuildingModel(BuildingProfile(building_type=BuildingType.APARTMENT, utilities=(UtilityKind.ELECTRICITY,))),
            disc,
            confirm_device_ids={d["device_id"] for d in disc["devices"]},
        )
        readiness = assess_building_module_readiness(model, has_live_measurements=True)
        self.assertEqual(readiness["modules"]["pv_forecasting"]["status"], "not_applicable")
        self.assertEqual(readiness["modules"]["battery_optimization"]["status"], "not_applicable")
        self.assertEqual(readiness["modules"]["comfort_analysis"]["status"], "ready")

    def test_scenario_b_house_pv_no_battery(self) -> None:
        disc = run_building_discovery(
            [], [DiscoveredRoom("tech", "Kotlownia")], [],
            [
                DiscoveredEntitySnapshot("sensor.pv_power", "sensor", "Produkcja PV", "3200", "W", "power"),
                DiscoveredEntitySnapshot("sensor.grid_import", "sensor", "Pobór z sieci", "500", "W", "power"),
            ],
        )
        cats = {d["category"] for d in disc["devices"]}
        self.assertIn("pv_inverter", cats)
        self.assertIn("electricity_meter", cats)
        self.assertNotIn("battery_storage", cats)
        model, _ = merge_discovery_into_model(UniversalBuildingModel(), disc, confirm_device_ids={d["device_id"] for d in disc["devices"]})
        r = assess_building_module_readiness(model, has_pv_history=False, has_live_measurements=True)
        self.assertEqual(r["modules"]["pv_forecasting"]["status"], "missing_data")
        self.assertEqual(r["modules"]["battery_optimization"]["status"], "not_applicable")

    def test_scenario_c_house_pv_and_battery(self) -> None:
        disc = run_building_discovery(
            [], [], [DiscoveredHaDevice("inv1", "Hybrid Inverter", "Deye", "SUN-8K-SG04LP3-EU")],
            [
                DiscoveredEntitySnapshot("sensor.deye_pv_power", "sensor", "PV Power", "4000", "W", "power", ha_device_id="inv1"),
                DiscoveredEntitySnapshot("sensor.deye_battery_soc", "sensor", "Battery SOC", "64", "%", "battery", ha_device_id="inv1"),
            ],
        )
        cats = {d["category"] for d in disc["devices"]}
        self.assertIn("pv_inverter", cats)
        self.assertIn("battery_storage", cats)
        # Should infer PV -> battery edge (unconfirmed).
        self.assertTrue(any(r["relation"] == "supplies_electricity" and not r["confirmed"] for r in disc["suggested_relationships"]))

    def test_scenario_d_gas_heating_and_electricity(self) -> None:
        disc = run_building_discovery(
            [], [], [],
            [
                DiscoveredEntitySnapshot("sensor.gas_meter_m3", "sensor", "Gazomierz", "124.5", "m³", "gas"),
                DiscoveredEntitySnapshot("sensor.grid_power", "sensor", "Licznik prądu", "700", "W", "power"),
            ],
        )
        model, _ = merge_discovery_into_model(
            UniversalBuildingModel(BuildingProfile(heating_type=HeatingType.GAS_BOILER, utilities=(UtilityKind.ELECTRICITY, UtilityKind.GAS))),
            disc, confirm_device_ids={d["device_id"] for d in disc["devices"]},
        )
        r = assess_building_module_readiness(model, has_live_measurements=True)
        self.assertEqual(r["modules"]["gas_fuel_monitoring"]["status"], "ready")

    def test_scenario_e_heat_pump_multiple_zones(self) -> None:
        disc = run_building_discovery(
            [], [DiscoveredRoom("z1", "Parter"), DiscoveredRoom("z2", "Pietro")], [],
            [
                DiscoveredEntitySnapshot("climate.hp_parter", "climate", "Ogrzewanie Parter", "heat", ha_area_id="z1"),
                DiscoveredEntitySnapshot("climate.hp_pietro", "climate", "Ogrzewanie Piętro", "heat", ha_area_id="z2"),
                DiscoveredEntitySnapshot("weather.home", "weather", "Pogoda", "cloudy", attributes={"temperature": 2.5}),
            ],
        )
        self.assertEqual(sum(1 for d in disc["devices"] if d["category"] == "heat_pump_hvac"), 2)
        self.assertEqual(len(disc["outdoor_temp_candidates"]), 1)

    def test_scenario_f_multiple_inverters_and_meters(self) -> None:
        disc = run_building_discovery(
            [], [], [],
            [
                DiscoveredEntitySnapshot("sensor.pv_east_power", "sensor", "PV East", "1500", "W", "power"),
                DiscoveredEntitySnapshot("sensor.pv_west_power", "sensor", "PV West", "1200", "W", "power"),
                DiscoveredEntitySnapshot("sensor.grid_main_meter", "sensor", "Main Grid Meter", "400", "W", "power"),
                DiscoveredEntitySnapshot("sensor.grid_garage_meter", "sensor", "Garage Meter", "100", "W", "power"),
            ],
        )
        self.assertEqual(sum(1 for d in disc["devices"] if d["category"] == "pv_inverter"), 2)
        meters = [d for d in disc["devices"] if d["category"] == "electricity_meter"]
        self.assertEqual(len(meters), 2)
        self.assertTrue(all(m["ambiguous"] for m in meters))

    def test_scenario_g_virtual_entities_without_device_registry(self) -> None:
        disc = run_building_discovery(
            [], [], [],
            [
                DiscoveredEntitySnapshot(
                    "sensor.virtual_home_load", "sensor", "Wirtualny licznik domu", "850", "W", "power",
                    ha_device_id=None, ha_area_id=None, is_virtual_or_unregistered=True,
                ),
            ],
        )
        self.assertEqual(disc["report"]["standalone_entities_found"], 1)
        self.assertEqual(len(disc["devices"]), 1)
        self.assertTrue(disc["devices"][0]["is_virtual_or_standalone"])

    def test_scenario_h_missing_stale_unavailable_never_become_zero(self) -> None:
        disc = run_building_discovery(
            [], [], [],
            [
                DiscoveredEntitySnapshot("sensor.grid_unavail", "sensor", "Grid", "unavailable", "W", "power"),
                DiscoveredEntitySnapshot("sensor.pv_stale", "sensor", "PV Power", "1200", "W", "power", freshness_seconds=900, stale_after_seconds=300),
                DiscoveredEntitySnapshot("sensor.pv_zero_ok", "sensor", "PV Inverter 2", "0", "W", "power", freshness_seconds=10),
            ],
        )
        by_eid = {d["entities"][0]["entity_id"]: d["entities"][0]["data_state"] for d in disc["devices"]}
        self.assertEqual(by_eid["sensor.grid_unavail"], DataState.UNAVAILABLE.value)
        self.assertEqual(by_eid["sensor.pv_stale"], DataState.STALE.value)
        self.assertEqual(by_eid["sensor.pv_zero_ok"], DataState.VALID_MEASURED_ZERO.value)

    def test_scenario_i_reference_contamination_detection_and_repair(self) -> None:
        dirty_raw = {
            "schema_version": 1,
            "profile": {"building_id": "home", "name": "Dom"},
            "devices": [
                {"device_id": "installation_b_deye", "name": "Fake Deye", "category": "pv_inverter", "scope": ConfigScope.LAB_REFERENCE.value, "confirmed": False},
                {"device_id": "real_meter_1", "name": "My Real Meter", "category": "electricity_meter", "scope": ConfigScope.USER_CONFIRMED.value, "confirmed": True},
            ],
            "relationships": [],
        }
        with self.assertRaises(ValueError):
            UniversalBuildingModel.from_dict(dirty_raw, allow_fixtures=False)
        findings = detect_reference_contamination(dirty_raw)
        self.assertEqual(len(findings), 1)
        prev = preview_contamination_repair(dirty_raw)
        self.assertTrue(prev["contaminated"])
        repaired = apply_contamination_repair(dirty_raw)
        self.assertEqual(repaired["quarantined_count"], 1)
        # Clean user device preserved!
        clean_model = UniversalBuildingModel.from_dict(repaired["model"], allow_fixtures=False)
        self.assertEqual([d.device_id for d in clean_model.devices], ["real_meter_1"])

    def test_scenario_j_manual_confirmed_preserved_on_rediscovery_no_duplicates(self) -> None:
        existing = UniversalBuildingModel(
            devices=(
                BuildingDevice(
                    device_id="electr_dev1",
                    name="My Renamed Meter",
                    category=InstallationCategory.ELECTRICITY_METER,
                    ha_device_id="dev1",
                    entity_bindings={"grid_power": "sensor.my_override"},
                    confirmed=True,
                    scope=ConfigScope.USER_CONFIRMED.value,
                ),
            ),
        )
        disc = run_building_discovery(
            [], [], [DiscoveredHaDevice("dev1", "Original Name")],
            [DiscoveredEntitySnapshot("sensor.grid_power", "sensor", "Grid", "500", "W", "power", ha_device_id="dev1")],
        )
        merged, stats = merge_discovery_into_model(existing, disc)
        self.assertEqual(len(merged.devices), 1)
        self.assertEqual(stats["devices_preserved_confirmed"], 1)
        self.assertEqual(merged.devices[0].entity_bindings["grid_power"], "sensor.my_override")
        self.assertEqual(merged.devices[0].name, "My Renamed Meter")

    def test_scenario_k_ventilation_air_quality_without_electrical_opt(self) -> None:
        disc = run_building_discovery(
            [], [DiscoveredRoom("salon", "Salon")], [],
            [
                DiscoveredEntitySnapshot("sensor.salon_co2", "sensor", "CO2", "1250", "ppm", "carbon_dioxide", ha_area_id="salon"),
                DiscoveredEntitySnapshot("fan.rekuperator", "fan", "Rekuperator", "on"),
            ],
        )
        cats = {d["category"] for d in disc["devices"]}
        self.assertIn("ventilation", cats)
        self.assertIn("comfort_room", cats)
        model, _ = merge_discovery_into_model(UniversalBuildingModel(), disc, confirm_device_ids={d["device_id"] for d in disc["devices"]})
        r = assess_building_module_readiness(model, has_live_measurements=True)
        self.assertEqual(r["modules"]["air_quality_ventilation"]["status"], "ready")
        self.assertEqual(r["modules"]["electricity_monitoring"]["status"], "unconfigured")

    def test_scenario_l_water_and_dhw_plus_cross_domain_slices(self) -> None:
        now = datetime.now(UTC)
        disc = run_building_discovery(
            [], [], [],
            [
                DiscoveredEntitySnapshot("sensor.water_main", "sensor", "Wodomierz", "12.3", "m³", "water"),
                DiscoveredEntitySnapshot("water_heater.dhw_tank", "water_heater", "Zasobnik CWU", "52"),
            ],
        )
        cats = {d["category"] for d in disc["devices"]}
        self.assertIn("water_meter", cats)
        self.assertIn("heat_pump_hvac", cats)

        # Cross-domain vertical slices
        self.assertIsNotNone(evaluate_heating_electricity_shift(now=now, current_price_pln=1.2, upcoming_low_price_pln=0.6, indoor_temp_c=21.0))
        vent = evaluate_heating_ventilation_balance(now=now, co2_ppm=1350.0, humidity_pct=50.0, outdoor_temp_c=-2.0)
        self.assertIsNotNone(vent)
        self.assertIn("hard_air_quality_floor", vent["constraints_applied"])
        self.assertIsNotNone(evaluate_pv_dhw_coupling(now=now, pv_surplus_kw=2.5, dhw_temp_c=45.0))
        self.assertIsNotNone(evaluate_occupancy_lighting(now=now, unnecessary_lights=[{"device_id": "l1", "name": "Hall"}]))
        wd = evaluate_water_dhw_energy(dhw_volume_m3=0.15)
        self.assertGreater(wd["thermal_kwh"], 0)
        self.assertFalse(evaluate_equipment_lifetime_guard(expected_saving_pln=0.10, wear_cost_pln=0.25)["allowed"])

        # Hard constraints beat cost optimization!
        obj = BuildingObjectives(preset=BuildingObjectivePreset.ECONOMY, hard_constraints=HardBuildingConstraints(min_indoor_temp_c=19.0))
        bad = normalize_and_score_objectives(CandidateObjectiveMetrics(cost_pln=1.0, indoor_temp_c=16.0), obj)
        self.assertFalse(bad["feasible"])
        self.assertEqual(bad["composite_score"], 0.0)


if __name__ == "__main__":
    unittest.main()
