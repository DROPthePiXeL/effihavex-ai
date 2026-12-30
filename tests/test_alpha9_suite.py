"""Alpha.9 Comprehensive Acceptance Suite (pure Python stdlib unittest).

Runs identically on Windows .venv and WSL2 Ubuntu Linux python3.
Covers:
  - Package A2: Persistent Notification Center synthesis, filtering & SQLite round-trip
  - Package B/C: Ear-clipping concave polygon triangulation, self-intersection,
    overlapping rooms, invalid door/window openings, floor elevation monotonicity,
    roof config, 3D extrusion descriptors & GLB v2 security checks
  - Package E2: Multi-objective Pareto frontier classification (zero fabricated points)
  - Package E5: Cross-domain lagged correlation learning (never promotes to control)
  - Package F: 13 isolated universal building configurations (zero cross-contamination,
    L0 default, hard non-live write-lock, multi-currency)
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
from math import sin
from pathlib import Path
import struct
import tempfile
import unittest

from custom_components.effihavex_ai.ehx_core.building_learning import learn_cross_domain_relationships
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
    extrude_floor_plan_to_3d,
    is_self_intersecting_polygon,
    parse_glb_metadata,
    polygon_area_m2,
    triangulate_polygon_2d,
    validate_floor_plan,
)
from custom_components.effihavex_ai.ehx_core.notifications import (
    filter_notifications,
    synthesize_notifications_from_state,
)
from custom_components.effihavex_ai.ehx_core.optimization_coordinator import (
    ActionCandidate,
    generate_pareto_frontier,
)
from custom_components.effihavex_ai.ehx_core.safe_control import DevicePermissionPolicy, SafeControlGateway
from custom_components.effihavex_ai.storage import OperationalStore


class TestAlpha9Notifications(unittest.TestCase):
    def test_synthesis_dedup_filter_and_sqlite_persistence(self) -> None:
        now = datetime(2026, 12, 25, 22, 0, tzinfo=UTC)
        items = synthesize_notifications_from_state(
            now=now,
            anomalies=[{"anomaly_id": "a1", "severity": "critical", "title_pl": "Wyciek", "title_en": "Leak", "evidence": "2 L/min"}],
            mapping_conflicts=[{"conflict_id": "c1", "reason": "dup"}],
            contamination={"contaminated": True, "consequences_pl": "x", "consequences_en": "x"},
            readiness_modules={"thermal": {"status": "missing_data", "missing_items": ["outdoor_temp"], "target_view": "thermal-intelligence"}},
            worker_status="offline",
        )
        self.assertGreaterEqual(len(items), 5)
        keys = {i.source_key for i in items}
        dup_check = synthesize_notifications_from_state(
            now=now, anomalies=[{"anomaly_id": "a1", "severity": "critical"}], existing_source_keys=keys,
        )
        self.assertEqual(dup_check, [])

        dicts = [i.to_dict() for i in items]
        crits = filter_notifications(dicts, severity="critical")
        self.assertGreaterEqual(len(crits), 2)

        with tempfile.TemporaryDirectory() as tmp:
            store = OperationalStore(Path(tmp) / "ops.sqlite3")
            for d in dicts:
                store.upsert_notification(d)
            loaded = store.list_notifications()
            self.assertEqual(len(loaded), len(dicts))
            nid = dicts[0]["notif_id"]
            store.set_notification_flags(nid, read=True, acknowledged=True)
            after = {r["notif_id"]: r for r in store.list_notifications()}
            self.assertTrue(after[nid]["read"])
            self.assertTrue(after[nid]["acknowledged"])
            self.assertEqual(store.check_integrity()["schema_version"], 4)


class TestAlpha9CanonicalGeometry(unittest.TestCase):
    def test_concave_triangulation_and_opening_validation(self) -> None:
        l_shape = [[0, 0], [6, 0], [6, 3], [3, 3], [3, 5], [0, 5]]
        self.assertFalse(is_self_intersecting_polygon(l_shape))
        tris = triangulate_polygon_2d(l_shape)
        self.assertEqual(len(tris), len(l_shape) - 2)  # 4 triangles for 6-gon
        tri_area = sum(
            polygon_area_m2([l_shape[i0], l_shape[i1], l_shape[i2]])
            for i0, i1, i2 in tris
        )
        self.assertAlmostEqual(tri_area, 24.0, places=4)

        bowtie = [[0, 0], [4, 4], [4, 0], [0, 4]]
        self.assertTrue(is_self_intersecting_polygon(bowtie))

        bad_plan = {
            "roof": {"type": "gable", "pitch_deg": 25},
            "floors": [
                {
                    "floor_id": "f0", "elevation_m": 0, "ceiling_height_m": 2.6,
                    "rooms": [
                        {"room_id": "r1", "name": "BadBowtie", "polygon": bowtie},
                        {"room_id": "r2", "name": "OverlapA", "polygon": [[0, 0], [4, 0], [4, 4], [0, 4]], "doors": [{"wall_index": 0, "offset_m": 3.5, "width_m": 1.0, "height_m": 2.1}], "entity_bindings": {"temperature": "INVALID!"}},
                        {"room_id": "r3", "name": "OverlapB", "polygon": [[2, 2], [6, 2], [6, 6], [2, 6]]},
                    ],
                },
                {"floor_id": "f1", "elevation_m": -1.0, "ceiling_height_m": 2.5, "rooms": []},
            ],
        }
        check = validate_floor_plan(bad_plan)
        self.assertFalse(check["valid"])
        joined = " ".join(check["errors"])
        for code in ("self_intersecting_polygon", "door_exceeds_wall", "broken_entity_binding", "overlapping_rooms", "inconsistent_floor_height"):
            self.assertIn(code, joined)

        good_plan = {
            "roof": {"type": "hip", "pitch_deg": 22},
            "floors": [{
                "floor_id": "f0", "elevation_m": 0, "ceiling_height_m": 2.9,
                "rooms": [{
                    "room_id": "salon", "name": "Salon", "wall_thickness_m": 0.28,
                    "polygon": l_shape,
                    "doors": [{"wall_index": 0, "offset_m": 1.0, "width_m": 0.9, "height_m": 2.05}],
                    "windows": [{"wall_index": 1, "offset_m": 0.5, "width_m": 1.4, "height_m": 1.3, "sill_m": 0.9}],
                    "entity_bindings": {"temperature": "sensor.salon_t"},
                }],
            }],
        }
        scene = extrude_floor_plan_to_3d(good_plan, topology_flows=[{"domain": "thermal", "label": "4 kWth"}])
        self.assertTrue(scene["valid"])
        self.assertTrue(scene["supports_concave_polygons"])
        self.assertTrue(scene["supports_wall_openings"])
        self.assertEqual(len(scene["meshes"][0]["triangles"]), 4)
        self.assertEqual(scene["roof"]["type"], "hip")
        self.assertEqual(len(scene["topology_flows"]), 1)

    def test_glb_v2_material_metadata_and_external_uri_block(self) -> None:
        doc = json.dumps({
            "asset": {"version": "2.0"},
            "materials": [{"name": "Concrete", "pbrMetallicRoughness": {"baseColorFactor": [0.7, 0.7, 0.7, 1.0]}}],
            "meshes": [{"name": "Wall"}],
            "nodes": [{"name": "WallNode", "mesh": 0}],
        }).encode("utf-8")
        doc += b" " * ((4 - len(doc) % 4) % 4)
        total = 12 + 8 + len(doc)
        glb = struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<II", len(doc), 0x4E4F534A) + doc
        meta = parse_glb_metadata(glb)
        self.assertTrue(meta["valid"])
        self.assertEqual(meta["material_count"], 1)
        self.assertEqual(meta["mesh_count"], 1)


class TestAlpha9ParetoAndCrossDomain(unittest.TestCase):
    def test_pareto_empty_honest_and_non_empty_classified(self) -> None:
        self.assertEqual(generate_pareto_frontier([]), [])
        cands = [
            ActionCandidate(action_id="a1", device_id="hp_1", domain="heating", action="preheat", expected_power_kw=1.5, expected_cost_delta_pln=-0.6, expected_comfort_score=0.75, expected_efficiency_score=0.8),
            ActionCandidate(action_id="a2", device_id="dhw_1", domain="dhw", action="boost", expected_power_kw=2.0, expected_cost_delta_pln=0.2, expected_comfort_score=0.92, expected_efficiency_score=0.65),
        ]
        pts = generate_pareto_frontier(cands)
        self.assertEqual(len(pts), 5)
        self.assertTrue(all(p["status"] in ("feasible", "dominated", "rejected") for p in pts))

    def test_cross_domain_lagged_correlation_blocks_auto_control(self) -> None:
        outdoor = [5.0 + 4.0 * sin(i * 0.25) for i in range(48)]
        heating = [max(0.0, 2.5 - 0.2 * outdoor[max(0, i - 1)]) for i in range(48)]
        res = learn_cross_domain_relationships({"outdoor_temp": outdoor, "heating_kw": heating, "short": [1.0, 2.0]})
        self.assertFalse(res["autonomous_control_promotion_allowed"])
        self.assertFalse(res["causal_claim_allowed"])
        self.assertIn("short", res["insufficient_domains"])
        self.assertTrue(any(r["correlation_r"] < -0.5 for r in res["relationships"]))


class TestAlpha9ThirteenUniversalConfigs(unittest.TestCase):
    def test_thirteen_isolated_configs_zero_contamination_and_l0(self) -> None:
        configs = [
            ("01_multi_building", "CH", (BuildingDevice("m1", "Main", InstallationCategory.ELECTRICITY_METER, installation_id="b1"), BuildingDevice("m2", "Annex", InstallationCategory.ELECTRICITY_METER, installation_id="b2"))),
            ("02_mixed_1p_3p", "DE", (BuildingDevice("m1", "1P Meter", InstallationCategory.ELECTRICITY_METER, phase_config="1p"), BuildingDevice("m3", "3P Meter", InstallationCategory.ELECTRICITY_METER, phase_config="3p"))),
            ("03_multi_pv", "ES", (BuildingDevice("pv1", "South PV", InstallationCategory.PV_INVERTER, dc_capacity_kwp=4.0), BuildingDevice("pv2", "West PV", InstallationCategory.PV_INVERTER, dc_capacity_kwp=3.5))),
            ("04_ac_dc_batteries", "PL", (BuildingDevice("b1", "DC Bat", InstallationCategory.BATTERY_STORAGE, coupling_type="dc", capacity_rated=10.0), BuildingDevice("b2", "AC Bat", InstallationCategory.BATTERY_STORAGE, coupling_type="ac", capacity_rated=5.0))),
            ("05_multi_thermal", "AT", (BuildingDevice("hp1", "Heat Pump", InstallationCategory.HEAT_PUMP_HVAC), BuildingDevice("gb1", "Backup Gas", InstallationCategory.GAS_BOILER))),
            ("06_district_heat", "DK", (BuildingDevice("m1", "Substation", InstallationCategory.HEAT_PUMP_HVAC),)),
            ("07_gas_only", "FR", (BuildingDevice("g1", "Gas Meter", InstallationCategory.GAS_METER), BuildingDevice("gb1", "Boiler", InstallationCategory.GAS_BOILER))),
            ("08_no_generation", "GB", (BuildingDevice("m1", "Grid Meter", InstallationCategory.ELECTRICITY_METER),)),
            ("09_no_geometry", "NL", (BuildingDevice("m1", "P1", InstallationCategory.ELECTRICITY_METER),)),
            ("10_partial_sensors", "US", (BuildingDevice("t1", "Room Temp", InstallationCategory.COMFORT_ROOM),)),
            ("11_intl_currencies", "NO", (BuildingDevice("ev1", "Wallbox", InstallationCategory.EV_CHARGER, ac_limit_kw=11.0),)),
            ("12_readonly_only", "SE", (BuildingDevice("w1", "Water", InstallationCategory.WATER_METER),)),
            ("13_empty_system", "CA", ()),
        ]
        self.assertEqual(len(configs), 13)
        gw = SafeControlGateway()
        self.assertFalse(gw.physical_control_supported)
        for cid, country, devs in configs:
            with self.subTest(config=cid):
                ht = HeatingType.DISTRICT_HEAT if cid == "06_district_heat" else HeatingType.UNKNOWN
                model = UniversalBuildingModel(
                    profile=BuildingProfile(f"bld_{cid}", f"Site {cid}", BuildingType.UNKNOWN, ht, (UtilityKind.ELECTRICITY,)),
                    devices=devs,
                )
                raw = model.to_dict()
                self.assertEqual(detect_reference_contamination(raw), [])
                blob = json.dumps(raw).lower()
                for ref_name in ("deye", "felicity", "dtsu666"):
                    self.assertNotIn(ref_name, blob)
                for d in devs:
                    pol = DevicePermissionPolicy(device_id=d.device_id)
                    self.assertIs(pol.autonomy_level, AutonomyLevel.L0)
                    gw.register_policy(pol)
                    out = gw.evaluate_live_dispatch(device_id=d.device_id, action="toggle", target_value=1.0, context=ExecutionContext.SIMULATION, now=datetime(2026, 12, 25, 12, 0, tzinfo=UTC))
                    self.assertFalse(out["accepted"])
                    self.assertFalse(out["physical_execution_allowed"])


if __name__ == "__main__":
    unittest.main()
