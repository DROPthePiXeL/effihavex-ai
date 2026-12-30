"""Independent Acceptance Audit Tests for EffiHavex AI 0.11.0-alpha.8 (pure stdlib unittest).

Covers:
  1. 10 isolated universal building configurations (zero cross-contamination, L0 default,
     Polish PLN settlement isolation, adaptive readiness per configuration).
  2. Floor Plan Studio & 3D extrusion geometry acceptance (brand-new 2-floor building with
     irregular L-shape & trapezoidal rooms, external/internal wall thickness, doors/windows,
     thermal zones, equipment, independent mathematical area/volume verification, GLB v2
     validation & security rejection, documented bbox extrusion limitation).
  3. AI / backtesting / optimization honesty (zero future-data leakage, never claims proven
     optimality for limit-reached/feasible-only operational strategy selections).
"""

from __future__ import annotations

from datetime import UTC, datetime, date
from decimal import Decimal
import json
import struct
import unittest

from custom_components.effihavex_ai.ehx_core.backtest_faults import run_rolling_origin_backtest
from custom_components.effihavex_ai.ehx_core.building_model import (
    BuildingDevice,
    BuildingProfile,
    BuildingType,
    HeatingType,
    InstallationCategory,
    UniversalBuildingModel,
    UtilityKind,
    detect_reference_contamination,
)
from custom_components.effihavex_ai.ehx_core.canonical_model import AutonomyLevel, ExecutionContext
from custom_components.effihavex_ai.ehx_core.digital_twin_geometry import (
    MAX_GEOMETRY_BYTES,
    extrude_floor_plan_to_3d,
    parse_glb_metadata,
    polygon_area_m2,
    room_volume_m3,
    validate_floor_plan,
    validate_gltf_glb_asset,
)
from custom_components.effihavex_ai.ehx_core.multi_utility import assess_building_module_readiness
from custom_components.effihavex_ai.ehx_core.polish_market import NetBillingPolicy
from custom_components.effihavex_ai.ehx_core.safe_control import DevicePermissionPolicy, SafeControlGateway
from custom_components.effihavex_ai.ehx_core.strategy_selector import (
    OptimizationStrategy,
    StrategyInputs,
    select_optimization_strategy,
)

FORBIDDEN_REF_MODELS = ("deye", "felicity", "dtsu666", "sun-8k-sg04lp3", "fla48314")


def _make_glb_v2(doc: dict, bin_payload: bytes = b"\x00" * 16) -> bytes:
    """Build a valid binary GLB v2 payload (12B header + JSON chunk + BIN chunk)."""
    json_bytes = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    pad_j = (4 - (len(json_bytes) % 4)) % 4
    json_bytes += b" " * pad_j
    pad_b = (4 - (len(bin_payload) % 4)) % 4
    bin_bytes = bin_payload + b"\x00" * pad_b
    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_bytes)
    header = struct.pack("<4sII", b"glTF", 2, total_len)
    j_hdr = struct.pack("<II", len(json_bytes), 0x4E4F534A)
    b_hdr = struct.pack("<II", len(bin_bytes), 0x004E4942)
    return header + j_hdr + json_bytes + b_hdr + bin_bytes


class TestUniversalTenConfigurations(unittest.TestCase):
    """Section 6: 10 isolated universal building configurations with zero contamination."""

    def _build_ten_configs(self) -> list[dict]:
        return [
            {
                "id": "01_temp_only",
                "country": "DE",
                "currency": "EUR",
                "model": UniversalBuildingModel(
                    profile=BuildingProfile("b01", "Temp Only Home", BuildingType.APARTMENT, HeatingType.UNKNOWN, (UtilityKind.ELECTRICITY,)),
                    devices=(BuildingDevice("t1", "Living Temp", InstallationCategory.COMFORT_ROOM, entity_bindings={"temperature": "sensor.de_living_temp"}, confirmed=True),),
                ),
                "has_tariff": False, "has_pv_history": False, "has_outdoor_temp": False, "has_live": True,
                "expect_not_applicable": ("pv_forecasting", "battery_intelligence", "water_intelligence", "gas_intelligence"),
            },
            {
                "id": "02_no_pv",
                "country": "GB",
                "currency": "GBP",
                "model": UniversalBuildingModel(
                    profile=BuildingProfile("b02", "UK No-PV Flat", BuildingType.APARTMENT, HeatingType.DISTRICT_HEAT, (UtilityKind.ELECTRICITY, UtilityKind.THERMAL)),
                    devices=(BuildingDevice("m1", "Smart Meter", InstallationCategory.ELECTRICITY_METER, entity_bindings={"power_w": "sensor.uk_grid_w"}, confirmed=True),),
                ),
                "has_tariff": True, "has_pv_history": False, "has_outdoor_temp": True, "has_live": True,
                "expect_not_applicable": ("pv_forecasting", "battery_intelligence"),
            },
            {
                "id": "03_pv_no_battery",
                "country": "NL",
                "currency": "EUR",
                "model": UniversalBuildingModel(
                    profile=BuildingProfile("b03", "NL PV Only", BuildingType.DETACHED_HOUSE, HeatingType.UNKNOWN, (UtilityKind.ELECTRICITY,)),
                    devices=(
                        BuildingDevice("m1", "P1 Meter", InstallationCategory.ELECTRICITY_METER, entity_bindings={"power_w": "sensor.nl_p1_w"}, confirmed=True),
                        BuildingDevice("pv1", "Roof PV", InstallationCategory.PV_INVERTER, dc_capacity_kwp=4.4, ac_limit_kw=4.0, entity_bindings={"pv_power": "sensor.nl_pv_w"}, confirmed=True),
                    ),
                ),
                "has_tariff": True, "has_pv_history": True, "has_outdoor_temp": False, "has_live": True,
                "expect_not_applicable": ("battery_intelligence",),
            },
            {
                "id": "04_pl_hybrid_multi_bat",
                "country": "PL",
                "currency": "PLN",
                "model": UniversalBuildingModel(
                    profile=BuildingProfile("b04", "PL Hybrid Test Fixture", BuildingType.DETACHED_HOUSE, HeatingType.HEAT_PUMP, (UtilityKind.ELECTRICITY,)),
                    devices=(
                        BuildingDevice("m1", "Grid Meter", InstallationCategory.ELECTRICITY_METER, entity_bindings={"power_w": "sensor.pl_grid_w"}, confirmed=True),
                        BuildingDevice("inv1", "Inverter A", InstallationCategory.PV_INVERTER, dc_capacity_kwp=6.0, ac_limit_kw=5.0, confirmed=True),
                        BuildingDevice("inv2", "Inverter B", InstallationCategory.PV_INVERTER, dc_capacity_kwp=5.5, ac_limit_kw=5.0, confirmed=True),
                        BuildingDevice("bat1", "Storage A", InstallationCategory.BATTERY_STORAGE, capacity_rated=10.2, confirmed=True),
                        BuildingDevice("bat2", "Storage B", InstallationCategory.BATTERY_STORAGE, capacity_rated=10.2, confirmed=True),
                    ),
                ),
                "has_tariff": True, "has_pv_history": True, "has_outdoor_temp": True, "has_live": True,
                "expect_not_applicable": ("water_intelligence", "gas_intelligence"),
            },
            {
                "id": "05_gas_heated",
                "country": "FR",
                "currency": "EUR",
                "model": UniversalBuildingModel(
                    profile=BuildingProfile("b05", "FR Gas Home", BuildingType.TERRACED, HeatingType.GAS_BOILER, (UtilityKind.ELECTRICITY, UtilityKind.GAS)),
                    devices=(
                        BuildingDevice("gm1", "Gazpar", InstallationCategory.GAS_METER, entity_bindings={"volume_m3": "sensor.fr_gas_m3"}, confirmed=True),
                        BuildingDevice("gb1", "Condensing Boiler", InstallationCategory.GAS_BOILER, confirmed=True),
                    ),
                ),
                "has_tariff": True, "has_pv_history": False, "has_outdoor_temp": True, "has_live": True,
                "expect_not_applicable": ("pv_forecasting", "battery_intelligence", "water_intelligence"),
            },
            {
                "id": "06_hp_multi_zone",
                "country": "AT",
                "currency": "EUR",
                "model": UniversalBuildingModel(
                    profile=BuildingProfile("b06", "AT Multi-Zone HP", BuildingType.DETACHED_HOUSE, HeatingType.HEAT_PUMP, (UtilityKind.ELECTRICITY,)),
                    devices=(
                        BuildingDevice("hp1", "Primary HP", InstallationCategory.HEAT_PUMP_HVAC, confirmed=True),
                        BuildingDevice("z1", "Living Zone", InstallationCategory.COMFORT_ROOM, zone_id="zone_ground", entity_bindings={"temperature": "sensor.at_z1_t"}, confirmed=True),
                        BuildingDevice("z2", "Bedroom Zone", InstallationCategory.COMFORT_ROOM, zone_id="zone_upper", entity_bindings={"temperature": "sensor.at_z2_t"}, confirmed=True),
                    ),
                ),
                "has_tariff": True, "has_pv_history": False, "has_outdoor_temp": True, "has_live": True,
                "expect_not_applicable": ("pv_forecasting", "battery_intelligence", "gas_intelligence"),
            },
            {
                "id": "07_water_rainwater",
                "country": "US",
                "currency": "USD",
                "model": UniversalBuildingModel(
                    profile=BuildingProfile("b07", "US Water & Rainwater", BuildingType.DETACHED_HOUSE, HeatingType.UNKNOWN, (UtilityKind.ELECTRICITY, UtilityKind.WATER)),
                    devices=(
                        BuildingDevice("w1", "Potable Meter", InstallationCategory.WATER_METER, entity_bindings={"volume_m3": "sensor.us_potable_m3"}, confirmed=True),
                        BuildingDevice("w2", "Rainwater Cistern", InstallationCategory.WATER_METER, tank_volume_l=5000.0, entity_bindings={"volume_m3": "sensor.us_rain_m3"}, confirmed=True),
                    ),
                ),
                "has_tariff": False, "has_pv_history": False, "has_outdoor_temp": False, "has_live": True,
                "expect_not_applicable": ("pv_forecasting", "battery_intelligence", "gas_intelligence"),
            },
            {
                "id": "08_multi_ev",
                "country": "NO",
                "currency": "EUR",
                "model": UniversalBuildingModel(
                    profile=BuildingProfile("b08", "NO Dual EV", BuildingType.DETACHED_HOUSE, HeatingType.ELECTRIC, (UtilityKind.ELECTRICITY,)),
                    devices=(
                        BuildingDevice("m1", "Main Meter", InstallationCategory.ELECTRICITY_METER, entity_bindings={"power_w": "sensor.no_grid_w"}, confirmed=True),
                        BuildingDevice("ev1", "Charger Left", InstallationCategory.EV_CHARGER, ac_limit_kw=11.0, confirmed=True),
                        BuildingDevice("ev2", "Charger Right", InstallationCategory.EV_CHARGER, ac_limit_kw=7.4, confirmed=True),
                    ),
                ),
                "has_tariff": True, "has_pv_history": False, "has_outdoor_temp": False, "has_live": True,
                "expect_not_applicable": ("pv_forecasting", "battery_intelligence", "gas_intelligence"),
            },
            {
                "id": "09_multi_building",
                "country": "CH",
                "currency": "EUR",
                "model": UniversalBuildingModel(
                    profile=BuildingProfile("b09_main", "CH Main + Annex", BuildingType.UNKNOWN, HeatingType.HYBRID, (UtilityKind.ELECTRICITY, UtilityKind.WATER)),
                    devices=(
                        BuildingDevice("m_main", "Main House Meter", InstallationCategory.ELECTRICITY_METER, installation_id="bld_main", confirmed=True),
                        BuildingDevice("m_annex", "Guest Annex Meter", InstallationCategory.ELECTRICITY_METER, installation_id="bld_annex", confirmed=True),
                        BuildingDevice("w_main", "Main Water", InstallationCategory.WATER_METER, installation_id="bld_main", confirmed=True),
                    ),
                ),
                "has_tariff": True, "has_pv_history": False, "has_outdoor_temp": False, "has_live": True,
                "expect_not_applicable": ("pv_forecasting", "battery_intelligence", "gas_intelligence"),
            },
            {
                "id": "10_partial_missing_sensors",
                "country": "CA",
                "currency": "USD",
                "model": UniversalBuildingModel(
                    profile=BuildingProfile("b10", "CA Partial Unconfigured", BuildingType.UNKNOWN, HeatingType.UNKNOWN, (UtilityKind.ELECTRICITY,)),
                    devices=(
                        BuildingDevice("pv_u", "Unconfirmed PV", InstallationCategory.PV_INVERTER, confirmed=False),
                        BuildingDevice("t_u", "Unavailable Temp", InstallationCategory.COMFORT_ROOM, entity_bindings={}, confirmed=False),
                    ),
                ),
                "has_tariff": False, "has_pv_history": False, "has_outdoor_temp": False, "has_live": False,
                "expect_not_applicable": ("battery_intelligence", "water_intelligence", "gas_intelligence"),
            },
        ]

    def test_ten_isolated_installations_adapt_without_contamination(self) -> None:
        configs = self._build_ten_configs()
        self.assertEqual(len(configs), 10)
        seen_entity_ids: dict[str, str] = {}
        gateway = SafeControlGateway()
        self.assertFalse(gateway.physical_control_supported)

        for cfg in configs:
            with self.subTest(config=cfg["id"]):
                model: UniversalBuildingModel = cfg["model"]
                raw = model.to_dict()
                self.assertEqual(detect_reference_contamination(raw), [])

                blob = json.dumps(raw).lower()
                for forbidden in FORBIDDEN_REF_MODELS:
                    self.assertNotIn(forbidden, blob)
                if cfg["currency"] != "PLN":
                    self.assertNotIn("pln", blob)

                for d in model.devices:
                    for eid in d.entity_bindings.values():
                        self.assertNotIn(eid, seen_entity_ids, f"Entity leaked across {cfg['id']} and {seen_entity_ids.get(eid)}")
                        seen_entity_ids[eid] = cfg["id"]
                    pol = DevicePermissionPolicy(device_id=d.device_id)
                    self.assertIs(pol.autonomy_level, AutonomyLevel.L0)
                    self.assertFalse(pol.hardware_qualified)
                    gateway.register_policy(pol)
                    res = gateway.evaluate_live_dispatch(
                        device_id=d.device_id,
                        action="set_power",
                        target_value=1.0,
                        now=datetime(2026, 12, 25, 12, 0, tzinfo=UTC),
                        data_age_s=5.0,
                        context=ExecutionContext.SIMULATION,
                    )
                    self.assertFalse(res.get("physical_execution_allowed", False))
                    self.assertFalse(res.get("accepted", True))
                    self.assertIn("write_lock_non_live_context", res.get("rejection_reasons", []))
                    self.assertIn("autonomy_l0_monitor_only", res.get("rejection_reasons", []))
                    self.assertIn("physical_control_locked", res.get("rejection_reasons", []))

                readiness = assess_building_module_readiness(
                    model,
                    has_tariff=cfg["has_tariff"],
                    has_pv_history=cfg["has_pv_history"],
                    has_outdoor_temp=cfg["has_outdoor_temp"],
                    worker_connected=False,
                    has_live_measurements=cfg["has_live"],
                )
                mods = readiness["modules"]
                for cap in cfg["expect_not_applicable"]:
                    if cap in mods:
                        self.assertEqual(mods[cap]["status"], "not_applicable")
                if cfg["id"] == "10_partial_missing_sensors":
                    self.assertNotEqual(readiness["overall_status"], "ready")

        # Polish PLN settlement policy works in fixture #4 context only (explicitly versioned).
        pl_policy = NetBillingPolicy.poland_rce_2025(resolution_minutes=15)
        self.assertEqual(pl_policy.effective_from, date(2025, 2, 1))
        self.assertEqual(pl_policy.deposit_multiplier, Decimal("1.23"))
        self.assertEqual(pl_policy.resolution_minutes, 15)


class TestFloorPlanAnd3DAcceptance(unittest.TestCase):
    """Sections 3 & 4: Brand-new 2-floor irregular-polygon building & GLB v2 validation."""

    def test_custom_two_floor_irregular_building_geometry_and_extrusion(self) -> None:
        # Completely new building — zero reference building preloaded.
        # Floor 0:
        #   - L-shaped Living Room: (0,0)-(6,0)-(6,3)-(3,3)-(3,5)-(0,5)
        #     Independent area = 6*3 + 3*2 = 18 + 6 = 24.0 m², height 2.8 m => 67.2 m³
        #   - Trapezoid Hallway: (6,0)-(10,0)-(9,3)-(6,3)
        #     Independent area = ((4 + 3) / 2) * 3 = 10.5 m², height 2.8 m => 29.4 m³
        # Floor 1:
        #   - Studio: (0,0)-(5,0)-(5,4)-(0,4)
        #     Independent area = 20.0 m², height 2.6 m => 52.0 m³
        # Total expected area = 54.5 m², total expected volume = 148.6 m³
        custom_plan = {
            "schema_version": 1,
            "optional": True,
            "scale_m_per_px": 0.025,
            "orientation_deg": 135.0,
            "floors": [
                {
                    "floor_id": "ground",
                    "name": "Ground",
                    "elevation_m": 0.0,
                    "ceiling_height_m": 2.8,
                    "rooms": [
                        {
                            "room_id": "living_l",
                            "name": "Living L",
                            "wall_thickness_m": 0.30,
                            "ceiling_height_m": 2.8,
                            "thermal_zone": "tz_day",
                            "polygon": [[0, 0], [6, 0], [6, 3], [3, 3], [3, 5], [0, 5]],
                            "doors": [{"id": "d1", "width_m": 0.9}],
                            "windows": [{"id": "w1", "width_m": 2.2, "height_m": 1.5}],
                            "entity_bindings": {"temperature": "sensor.custom_living_t"},
                        },
                        {
                            "room_id": "hall_trap",
                            "name": "Hallway",
                            "wall_thickness_m": 0.12,
                            "ceiling_height_m": 2.8,
                            "thermal_zone": "tz_day",
                            "polygon": [[6, 0], [10, 0], [9, 3], [6, 3]],
                            "entity_bindings": {"humidity": "sensor.custom_hall_h"},
                        },
                    ],
                    "equipment": [
                        {"id": "hp_ext", "name": "Air-Water HP", "category": "heat_pump_hvac", "x": -1.2, "y": 2.0, "entity_bindings": {"power_w": "sensor.custom_hp_w"}},
                    ],
                },
                {
                    "floor_id": "upper",
                    "name": "Upper",
                    "elevation_m": 3.1,
                    "ceiling_height_m": 2.6,
                    "rooms": [
                        {
                            "room_id": "studio_u",
                            "name": "Studio",
                            "wall_thickness_m": 0.30,
                            "ceiling_height_m": 2.6,
                            "thermal_zone": "tz_night",
                            "polygon": [[0, 0], [5, 0], [5, 4], [0, 4]],
                            "entity_bindings": {"co2": "sensor.custom_studio_co2"},
                        },
                    ],
                    "equipment": [],
                },
            ],
        }
        check = validate_floor_plan(custom_plan)
        self.assertTrue(check["valid"], check["errors"])
        self.assertAlmostEqual(polygon_area_m2(custom_plan["floors"][0]["rooms"][0]["polygon"]), 24.0, places=4)
        self.assertAlmostEqual(polygon_area_m2(custom_plan["floors"][0]["rooms"][1]["polygon"]), 10.5, places=4)
        self.assertAlmostEqual(polygon_area_m2(custom_plan["floors"][1]["rooms"][0]["polygon"]), 20.0, places=4)
        self.assertAlmostEqual(room_volume_m3(24.0, 2.8), 67.2, places=4)
        self.assertAlmostEqual(check["total_area_m2"], 54.5, places=4)
        self.assertAlmostEqual(check["total_volume_m3"], 148.6, places=4)

        scene = extrude_floor_plan_to_3d(custom_plan)
        self.assertEqual(len(scene["meshes"]), 4)  # 3 rooms + 1 equipment
        living_mesh = next(m for m in scene["meshes"] if m["object_id"] == "living_l")
        # Exact area preserved on descriptor, while 3D box is axis-aligned bounding box (6x5 m).
        self.assertAlmostEqual(living_mesh["area_m2"], 24.0, places=4)
        self.assertAlmostEqual(living_mesh["box"]["w"], 6.0, places=4)
        self.assertAlmostEqual(living_mesh["box"]["d"], 5.0, places=4)
        self.assertEqual(scene["object_bindings"]["living_l"]["entity_bindings"]["temperature"], "sensor.custom_living_t")

    def test_valid_glb_v2_and_security_rejections(self) -> None:
        valid_glb = _make_glb_v2({
            "asset": {"version": "2.0"},
            "nodes": [{"name": "Floor0", "mesh": 0, "translation": [0, 0, 0]}, {"name": "HeatPump", "mesh": 1, "translation": [4, 0, 1]}],
            "meshes": [{"name": "BoxA"}, {"name": "BoxB"}],
        })
        parsed = parse_glb_metadata(valid_glb)
        self.assertTrue(parsed["valid"])
        self.assertEqual(parsed["mesh_count"], 2)
        self.assertEqual(len(parsed["nodes"]), 2)
        self.assertFalse(parsed["photogrammetry_supported"])

        evil_glb = _make_glb_v2({
            "asset": {"version": "2.0"},
            "images": [{"uri": "https://evil.example/tex.png"}],
            "nodes": [],
        })
        bad_uri = parse_glb_metadata(evil_glb)
        self.assertFalse(bad_uri["valid"])
        self.assertIn("forbidden_external_uri", bad_uri["error"])

        oversized = validate_gltf_glb_asset(b"x" * (MAX_GEOMETRY_BYTES + 1), fmt="glb")
        self.assertFalse(oversized["valid"])
        self.assertEqual(oversized["error"], "invalid_file_size")


class TestAIAndOptimizationHonesty(unittest.TestCase):
    """Section 7: Zero future leakage & honest optimality reporting."""

    def test_backtest_blocks_future_data_leakage(self) -> None:
        with self.assertRaises(ValueError):
            run_rolling_origin_backtest([1.0, 2.0, 3.0], [1.1, 2.1, 2.9], train_end_index=2, test_start_index=1)
        ok = run_rolling_origin_backtest([1.0, 2.0, 3.0, 4.0], [1.0, 2.0, 3.2, 3.9], train_end_index=2, test_start_index=2)
        self.assertTrue(ok["no_future_leakage"])
        self.assertEqual(ok["sample_count"], 2)

    def test_strategy_selector_never_claims_proven_optimal(self) -> None:
        for inputs in (
            StrategyInputs(compute_budget_s=10.0, interval_count=192, device_count=4, data_quality_score=95, worker_available=True, expected_savings_pln=4.5, solver_last_status="limit_reached"),
            StrategyInputs(compute_budget_s=1.0, interval_count=96, device_count=2, data_quality_score=90, worker_available=True, has_fresh_validated_plan=True),
            StrategyInputs(compute_budget_s=5.0, interval_count=96, device_count=2, data_quality_score=30, worker_available=True),
        ):
            sel = select_optimization_strategy(inputs)
            self.assertFalse(sel.proven_optimal_claimed)
            self.assertIsInstance(sel.strategy, OptimizationStrategy)


if __name__ == "__main__":
    unittest.main()
