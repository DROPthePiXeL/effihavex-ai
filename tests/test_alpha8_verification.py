"""Alpha.8 Comprehensive Physical, Financial, Geometry, Fixture & Safety Suite.

Pure Python stdlib unittest — runs on both Windows .venv and Linux WSL2 Python 3.14.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "custom_components") not in sys.path:
    sys.path.insert(0, str(ROOT / "custom_components"))

from effihavex_ai.ehx_core.canonical_model import (  # noqa: E402
    AutonomyLevel,
    CanonicalConfigManager,
    ConfigLifecycleState,
    ExecutionContext,
)
from effihavex_ai.ehx_core.cashflow import (  # noqa: E402
    CashFlowSpec,
    evaluate_cashflow,
    guard_annualization,
)
from effihavex_ai.ehx_core.digital_twin_geometry import (  # noqa: E402
    build_room_intelligence,
    extrude_floor_plan_to_3d,
    parse_glb_metadata,
    polygon_area_m2,
    room_volume_m3,
    validate_floor_plan,
    validate_geometry_filename,
    validate_gltf_glb_asset,
)
from effihavex_ai.ehx_core.multi_resource_engines import (  # noqa: E402
    analyze_building_envelope,
    analyze_fuel_system,
    analyze_hvac_thermal,
    analyze_water_network,
    compare_tariff_contracts,
)
from effihavex_ai.ehx_core.safe_control import DevicePermissionPolicy, SafeControlGateway  # noqa: E402
from effihavex_ai.ehx_core.synthetic_fixtures import FIXTURE_IDS, build_synthetic_fixture  # noqa: E402
from effihavex_ai.ehx_core.topology import compute_cop, multi_resource_balance, thermal_power_kw  # noqa: E402


def _make_glb(doc: dict) -> bytes:
    raw = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    pad = (4 - (len(raw) % 4)) % 4
    raw += b" " * pad
    total = 12 + 8 + len(raw)
    return struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<II", len(raw), 0x4E4F534A) + raw


class TestAlpha8Verification(unittest.TestCase):
    def test_floor_plan_area_volume_and_3d_extrusion(self) -> None:
        # Rectangle 4m x 5m = 20 m², height 2.7m -> 54 m³
        self.assertEqual(polygon_area_m2([[0, 0], [4, 0], [4, 5], [0, 5]]), 20.0)
        self.assertEqual(room_volume_m3(20.0, 2.7), 54.0)
        # L-shape: 6x6 - 2x2 = 32 m²
        l_poly = [[0, 0], [6, 0], [6, 4], [4, 4], [4, 6], [0, 6]]
        self.assertEqual(polygon_area_m2(l_poly), 32.0)

        plan = {
            "scale_m_per_px": 0.02,
            "orientation_deg": 180.0,
            "floors": [{
                "floor_id": "f0", "elevation_m": 0.0, "ceiling_height_m": 2.7,
                "rooms": [
                    {"room_id": "r1", "name": "Living", "polygon": [[0, 0], [5, 0], [5, 4], [0, 4]], "adjacent_room_ids": ["r2"]},
                    {"room_id": "r2", "name": "Kitchen", "polygon": [[5, 0], [9, 0], [9, 4], [5, 4]]},
                ],
                "equipment": [{"id": "hp1", "name": "Heat Pump", "category": "heat_pump_hvac", "x": 1.0, "y": 5.0}],
            }],
        }
        val = validate_floor_plan(plan)
        self.assertTrue(val["valid"])
        self.assertEqual(val["total_area_m2"], 36.0)
        self.assertEqual(val["total_volume_m3"], 97.2)

        scene = extrude_floor_plan_to_3d(plan)
        self.assertTrue(scene["valid"])
        self.assertEqual(len(scene["meshes"]), 3)
        self.assertIn("r1", scene["object_bindings"])
        self.assertIn("hp1", scene["object_bindings"])

    def test_glb_security_validation_and_extensions(self) -> None:
        self.assertTrue(validate_geometry_filename("house.glb")["valid"])
        self.assertFalse(validate_geometry_filename("malware.exe")["valid"])
        valid = _make_glb({"asset": {"version": "2.0"}, "nodes": [{"name": "HP_01", "mesh": 0}], "meshes": [{}]})
        parsed = parse_glb_metadata(valid)
        self.assertTrue(parsed["valid"])
        self.assertEqual(parsed["mesh_count"], 1)
        self.assertEqual(parsed["nodes"][0]["name"], "HP_01")

        # Reject external URI inside GLB JSON chunk
        evil = _make_glb({"asset": {"version": "2.0"}, "buffers": [{"uri": "https://evil.invalid/mesh.bin"}]})
        self.assertFalse(parse_glb_metadata(evil)["valid"])
        # Reject oversized file (>16 MiB)
        self.assertFalse(validate_gltf_glb_asset(b"\x00" * (16 * 1024 * 1024 + 1), fmt="glb")["valid"])
        # Reject malformed truncated file
        self.assertFalse(validate_gltf_glb_asset(b"glTF", fmt="glb")["valid"])

    def test_room_intelligence_honest_missing_sensors_and_schematic(self) -> None:
        ri_no_geom = build_room_intelligence("r_x", None, {"r_x": {"temp_c": 21.5}}, outdoor_temp_c=5.0)
        self.assertTrue(ri_no_geom["schematic_fallback"])
        self.assertEqual(ri_no_geom["outdoor_delta_t_k"], 16.5)
        self.assertIn("co2_ppm", ri_no_geom["missing_sensors"])
        self.assertIsNone(ri_no_geom["metrics"]["co2_ppm"])
        self.assertEqual(ri_no_geom["autonomy_level"], "l0")
        self.assertFalse(ri_no_geom["physical_control_supported"])

    def test_independent_physical_and_financial_fixtures(self) -> None:
        # Fixture 1: EUR 14,500 / 2,180 / 15 yr / 5%
        r1 = evaluate_cashflow(CashFlowSpec(14500.0, 15, 2180.0, 0.05, currency="EUR"))
        self.assertAlmostEqual(r1["simple_payback_years"], 6.65, delta=0.02)
        self.assertAlmostEqual(r1["discounted_payback_years"], 8.29, delta=0.05)
        self.assertAlmostEqual(r1["npv"], 8127.65, delta=1.5)
        self.assertEqual(r1["irr_pct"], 12.45)

        # Fixture 2: USD 10,000 / 2,500 / 5 yr / 8%
        r2 = evaluate_cashflow(CashFlowSpec(10000.0, 5, 2500.0, 0.08, currency="USD"))
        self.assertAlmostEqual(r2["simple_payback_years"], 4.00, delta=0.01)
        self.assertAlmostEqual(r2["npv"], -18.22, delta=1.5)
        self.assertAlmostEqual(r2["irr_pct"], 7.93, delta=0.05)
        self.assertFalse(guard_annualization(45, has_seasonal_model=False)["annualization_allowed"])

        # Hydraulic & thermal separation
        q = thermal_power_kw(0.25, 4.186, 4.0)
        self.assertEqual(q, Decimal("4.1860"))
        self.assertEqual(compute_cop(q, Decimal("1.0")), Decimal("4.19"))
        self.assertIsNone(compute_cop(q, None))
        hvac = analyze_hvac_thermal(mass_flow_kg_s=0.25, supply_temp_c=40, return_temp_c=36, electrical_input_kw=1.0, outdoor_temp_c=0)
        self.assertEqual(hvac["thermal_output_kw"], "4.1860")

        # Conservation: electrical, water, fuel, envelope
        el = multi_resource_balance(domain="electrical", inputs="12.0", outputs="7.5", storage_delta="1.5", losses="0.5", exports="2.5")
        self.assertTrue(el["balanced"])
        w = analyze_water_network(mains_in_l=120, hot_water_l=50, cold_water_l=70)
        self.assertTrue(w["balance"]["balanced"])
        f = analyze_fuel_system(fuel_type="gas", consumed_units=10, unit="m3", calorific_kwh_per_unit=10.5, price_per_kwh=0.09, currency="EUR")
        self.assertEqual(f["energy_kwh"], 105.0)
        env = analyze_building_envelope([{"name": "Wall", "u_value_w_m2k": 0.25, "area_m2": 100}], volume_m3=250, infiltration_ach=0.3, delta_t_k=15)
        self.assertGreater(env["gross_loss_kw"], 0)
        ranked = compare_tariff_contracts(hourly_import_kwh=[10, 5], hourly_export_kwh=[2, 0], contracts=[
            {"contract_id": "eur_a", "currency": "EUR", "import_rate": 0.25, "export_rate": 0.08, "tax_rate": 0.19},
            {"contract_id": "eur_b", "currency": "EUR", "import_rate": 0.20, "export_rate": 0.05, "tax_rate": 0.19},
        ])
        self.assertEqual(ranked[0]["contract_id"], "eur_b")

    def test_universal_fixtures_and_gateway_invariants(self) -> None:
        self.assertEqual(len(FIXTURE_IDS), 12)
        gw = SafeControlGateway()
        now = datetime(2026, 12, 25, 21, 0, tzinfo=UTC)
        for fid in FIXTURE_IDS:
            fx = build_synthetic_fixture(fid)
            self.assertEqual(fx["execution_context"], "demo")
            self.assertTrue(fx["is_synthetic_fixture"])
            for dev in fx["devices"]:
                self.assertEqual(dev["autonomy"], "l0")
                self.assertFalse(dev["hardware_qualified"])
                gw.register_policy(DevicePermissionPolicy(device_id=dev["device_id"], autonomy_level=AutonomyLevel.L0))
                out = gw.evaluate_live_dispatch(device_id=dev["device_id"], action="toggle", target_value=1, context=ExecutionContext.DEMO, now=now)
                self.assertFalse(out["accepted"])
                self.assertFalse(out["physical_execution_allowed"])

    def test_config_revision_persistence_and_sqlite_v4(self) -> None:
        from effihavex_ai.storage import OperationalStore

        mgr = CanonicalConfigManager()
        d1 = mgr.create_draft({"devices": [{"device_id": "m1", "autonomy": "l0"}]})
        d1 = mgr.validate(d1.version_id)
        d1 = mgr.approve(d1.version_id, actor_id="admin")
        d1 = mgr.publish(d1.version_id, actor_id="admin")
        with tempfile.TemporaryDirectory() as tmp:
            store = OperationalStore(Path(tmp) / "ops.sqlite3")
            store.save_config_version(d1.to_dict())
            rows = store.list_config_versions()
            self.assertEqual(rows[0]["lifecycle_state"], ConfigLifecycleState.PUBLISHED.value)
            self.assertTrue(store.check_integrity()["integrity_ok"])


if __name__ == "__main__":
    unittest.main()
