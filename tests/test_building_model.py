"""WP10 regression tests for Universal Building Model, multi-utility analytics, dynamic panel assets, and discovery."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
import inspect
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "custom_components" / "effihavex_ai"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from custom_components.effihavex_ai.ehx_core.building_model import (
    BuildingDevice,
    BuildingProfile,
    BuildingRelationship,
    BuildingType,
    EvidenceKind,
    FloorRecord,
    HeatingType,
    InstallationCategory,
    RelationType,
    RelationshipMedium,
    RoomRecord,
    UniversalBuildingModel,
    UtilityKind,
    migrate_legacy_advisory,
)
from custom_components.effihavex_ai.ehx_core.engineering import Dimension, Unit
from custom_components.effihavex_ai.ehx_core.multi_utility import (
    AutonomyLevel,
    BuildingWhatIfRequest,
    ControlProposal,
    DeviceControlPolicy,
    FindingCertainty,
    ModuleLifecycleState,
    RoomComfortInput,
    analyze_building_comfort,
    analyze_gas_fuel,
    analyze_lighting_and_devices,
    analyze_water_usage,
    detect_building_anomalies,
    evaluate_control_proposal_dry_run,
    resolve_building_modules,
    run_building_what_if,
)


class TestWP10EngineeringAndBuildingModel(unittest.TestCase):
    def test_extended_building_units_exist(self) -> None:
        self.assertEqual(Dimension.VOLUME.value, "volume")
        self.assertEqual(Unit.M3.value, "m³")
        self.assertEqual(Unit.LITER.value, "L")
        self.assertEqual(Unit.L_PER_MIN.value, "L/min")
        self.assertEqual(Unit.M3_PER_HOUR.value, "m³/h")
        self.assertEqual(Unit.PPM.value, "ppm")
        self.assertEqual(Unit.UG_M3.value, "µg/m³")
        self.assertEqual(Unit.LUX.value, "lx")
        self.assertEqual(Unit.RELATIVE_HUMIDITY.value, "%RH")

    def test_universal_building_model_round_trip_and_spatial_scene(self) -> None:
        profile = BuildingProfile(
            building_id="home_1",
            name="Dom Testowy",
            building_type=BuildingType.DETACHED_HOUSE,
            heating_type=HeatingType.GAS_BOILER,
            utilities=(UtilityKind.ELECTRICITY, UtilityKind.GAS, UtilityKind.WATER),
            floor_area_m2=139.0,
        )
        floor = FloorRecord(floor_id="f0", name="Parter", level=0)
        room = RoomRecord(room_id="r_salon", name="Salon", floor_id="f0")
        meter = BuildingDevice(
            device_id="water_1",
            name="Wodomierz",
            category=InstallationCategory.WATER_METER,
            room_id="r_salon",
            capabilities=("measure",),
            entity_bindings={"volume_m3": "sensor.water_total"},
        )
        rel = BuildingRelationship(
            rel_id="rel_water_1",
            source_id="water_1",
            target_id="home_1",
            relation=RelationType.SUPPLIES_WATER,
            medium=RelationshipMedium.WATER,
            evidence=EvidenceKind.PHYSICAL_CONFIGURED,
        )
        model = UniversalBuildingModel(
            profile=profile,
            floors=(floor,),
            rooms=(room,),
            devices=(meter,),
            relationships=(rel,),
        )
        raw = model.to_dict()
        restored = UniversalBuildingModel.from_dict(raw)
        self.assertEqual(restored.profile.name, "Dom Testowy")
        self.assertEqual(len(restored.devices), 1)
        self.assertEqual(len(restored.relationships), 1)
        scene = restored.to_spatial_scene()
        self.assertEqual(len(scene.floors), 1)
        self.assertEqual(len(scene.floors[0].rooms), 1)

    def test_non_pv_gas_and_water_building_resolves_modules_without_worker(self) -> None:
        model = UniversalBuildingModel(
            profile=BuildingProfile(
                building_id="apt_1",
                name="Mieszkanie",
                building_type=BuildingType.APARTMENT,
                heating_type=HeatingType.GAS_BOILER,
                utilities=(UtilityKind.ELECTRICITY, UtilityKind.GAS, UtilityKind.WATER),
            ),
            devices=(
                BuildingDevice(
                    device_id="wm1",
                    name="Wodomierz",
                    category=InstallationCategory.WATER_METER,
                    entity_bindings={"volume_m3": "sensor.water"},
                ),
                BuildingDevice(
                    device_id="gm1",
                    name="Gazomierz",
                    category=InstallationCategory.GAS_METER,
                    entity_bindings={"volume_m3": "sensor.gas"},
                ),
            ),
        )
        modules = resolve_building_modules(model, worker_connected=False, history_hours=0)
        by_id = {m["id"]: m for m in modules}
        self.assertEqual(by_id["battery"]["state"], ModuleLifecycleState.NOT_APPLICABLE.value)
        self.assertEqual(by_id["water"]["state"], ModuleLifecycleState.CONFIGURED.value)
        self.assertEqual(by_id["gas_fuel"]["state"], ModuleLifecycleState.CONFIGURED.value)

    def test_legacy_migration_is_non_destructive_and_sets_flexible_load_capability(self) -> None:
        model = migrate_legacy_advisory(
            {"strategy": "flexible_load", "grid_entity_id": "sensor.grid_power", "enabled": True},
            {"bms_soc": "sensor.bat_soc"},
            pv_entity_id="sensor.pv_power",
            base_load_entity_id="sensor.base_load",
        )
        ids = {d.device_id for d in model.devices}
        self.assertIn("grid_meter_1", ids)
        self.assertTrue(any("pv" in d.device_id for d in model.devices))
        # Flexible load represented as device capability.
        self.assertTrue(any("flexible_load" in d.capabilities for d in model.devices))

    def test_multi_utility_water_gas_comfort_lighting_anomalies_what_if(self) -> None:
        water = analyze_water_usage(
            total_volume_m3=Decimal("10.0"),
            days=10,
            water_price_per_m3=Decimal("5.50"),
            wastewater_price_per_m3=Decimal("7.50"),
            nighttime_flow_l_per_min=0.45,
        )
        self.assertEqual(water.total_cost, Decimal("130.00"))
        self.assertEqual(water.leak_status, "suspected_leak_indicator")
        self.assertEqual(water.certainty, FindingCertainty.HYPOTHESIS)

        # Gas never invents a missing conversion factor.
        gas_no_factor = analyze_gas_fuel(volume_m3=12.5, conversion_factor_kwh_per_m3=None)
        self.assertIsNone(gas_no_factor.energy_kwh)
        gas_with_factor = analyze_gas_fuel(volume_m3=10.0, conversion_factor_kwh_per_m3=11.0, price_per_kwh=Decimal("0.35"))
        self.assertEqual(gas_with_factor.energy_kwh, Decimal("110.00"))
        self.assertEqual(gas_with_factor.total_cost, Decimal("38.50"))

        comfort = analyze_building_comfort([
            RoomComfortInput(room_id="r1", name="Sypialnia", temp_c=21.0, humidity_pct=50.0, co2_ppm=650.0),
            RoomComfortInput(room_id="r2", name="Biuro", temp_c=26.5, humidity_pct=45.0, co2_ppm=1300.0),
        ])
        self.assertEqual(comfort.rooms_evaluated, 2)
        self.assertIn("r2", comfort.rooms_with_issues)

        lighting = analyze_lighting_and_devices(
            [{"device_id": "l1", "name": "Korytarz", "is_on": True}],
            [{"device_id": "f1", "name": "Zmywarka"}],
        )
        self.assertEqual(lighting["flexible_devices_count"], 1)

        anomalies = detect_building_anomalies(water=water)
        self.assertTrue(len(anomalies) >= 1)
        self.assertEqual(anomalies[0].certainty, FindingCertainty.HYPOTHESIS)

        wf = run_building_what_if(BuildingWhatIfRequest(heating_setpoint_delta_c=-1.0, water_saving_pct=10.0))
        self.assertIn("estimated_annual_delta_pln", wf)
        self.assertLess(wf["estimated_annual_delta_pln"], 0)

    def test_dry_run_never_allows_physical_execution_and_blocks_l3(self) -> None:
        policy = DeviceControlPolicy(
            device_id="hp_1",
            allowed_actions=("set_temp",),
            min_value=18.0,
            max_value=24.0,
            max_data_age_s=60,
        )
        ok = evaluate_control_proposal_dry_run(
            policy,
            ControlProposal(device_id="hp_1", action="set_temp", target_value=21.0, previous_value=20.5, data_age_s=10.0),
        )
        self.assertTrue(ok.accepted_for_simulation)
        self.assertFalse(ok.physical_execution_allowed)

        blocked = evaluate_control_proposal_dry_run(
            policy,
            ControlProposal(
                device_id="hp_1",
                action="set_temp",
                target_value=21.0,
                previous_value=20.5,
                data_age_s=10.0,
                autonomy_requested=AutonomyLevel.L3_AUTOMATIC_LOCKED,
            ),
        )
        self.assertFalse(blocked.accepted_for_simulation)
        self.assertFalse(blocked.physical_execution_allowed)

    def test_advisory_panel_discovers_every_panel_asset_without_missing_files(self) -> None:
        # Read advisory_panel.py directly without importing HA runtime.
        panel_py = (PKG / "advisory_panel.py").read_text(encoding="utf-8")
        self.assertIn("def _discover_asset_files", panel_py)
        self.assertNotIn('_ASSET_FILES = ("advisory-panel.js"', panel_py)
        panel_dir = PKG / "panel"
        disk_assets = {p.name for p in panel_dir.iterdir() if p.is_file() and p.suffix in {".js", ".css"}}
        self.assertGreaterEqual(len(disk_assets), 18)
        for expected in (
            "advisory-panel.js", "wizard.js", "charts.js", "building-overview.js",
            "relationships.js", "resources.js", "health-center.js",
        ):
            self.assertIn(expected, disk_assets)

    def test_broadened_advisory_discovery_matches_common_real_world_names(self) -> None:
        adv_disc_src = (PKG / "advisory_discovery.py").read_text(encoding="utf-8")
        for term in ("dtsu666", "shelly", "dom", "zuzycie", "felicity", "deye"):
            self.assertIn(f'"{term}"', adv_disc_src)
        self.assertIn('device_class == "battery" and unit == "%"', adv_disc_src)

    def test_module_status_json_in_sync_with_runtime_copy(self) -> None:
        a = (ROOT / "docs" / "MODULE_STATUS.json").read_bytes()
        b = (PKG / "module_status.json").read_bytes()
        self.assertEqual(a, b, "docs/MODULE_STATUS.json and runtime module_status.json must be byte-for-byte identical")


if __name__ == "__main__":
    unittest.main()
