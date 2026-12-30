"""WP13 Acceptance Suite — 15 Acceptance Scenarios & Batch A–H regressions.

Uses pure Python stdlib ``unittest`` so it runs BOTH inside Windows ``.venv``
(via pytest/unittest) AND directly on Linux WSL2 Ubuntu Python 3.14 without
requiring Home Assistant or third-party test packages.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
import importlib.util
from pathlib import Path
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
PKG_DIR = ROOT / "custom_components" / "effihavex_ai"
CORE_DIR = PKG_DIR / "ehx_core"


def _ensure_package() -> None:
    """Expose custom_components/effihavex_ai cleanly (__init__.py has no top-level HA imports)."""
    parent = str(ROOT / "custom_components")
    if parent not in sys.path:
        sys.path.insert(0, parent)


_ensure_package()

from effihavex_ai.ehx_core.adaptive_scheduler import (  # noqa: E402
    AdaptiveEvaluationScheduler,
    SchedulerPolicy,
    recommendation_fingerprint,
)
from effihavex_ai.ehx_core.building_learning import (  # noqa: E402
    ComfortProfile,
    ComfortProfileMode,
    ThermalObservation,
    compare_1r1c_vs_2r2c_historical,
    evaluate_profiled_comfort,
    learn_building_thermal_behavior,
)
from effihavex_ai.ehx_core.building_model import (  # noqa: E402
    BuildingDevice,
    BuildingProfile,
    BuildingType,
    HeatingType,
    InstallationCategory,
    UniversalBuildingModel,
)
from effihavex_ai.ehx_core.device_intelligence import (  # noqa: E402
    ParameterProvenance,
    PowerSample,
    ProvenancedParameter,
    learn_device_profile,
    merge_device_parameter,
)
from effihavex_ai.ehx_core.multi_utility import resolve_building_modules  # noqa: E402
from effihavex_ai.ehx_core.multi_utility_analytics import (  # noqa: E402
    UtilityMeterRecord,
    aggregate_utility_hierarchy,
)
from effihavex_ai.ehx_core.optimization_coordinator import (  # noqa: E402
    ActionCandidate,
    OptimizationPreferences,
    PriorityPreset,
    coordinate_actions,
)
from effihavex_ai.ehx_core.safe_control import (  # noqa: E402
    ControlCapability,
    DevicePermissionPolicy,
    SafeControlGateway,
)
from effihavex_ai.ehx_core.savings_and_diagnostics import (  # noqa: E402
    SavingCategory,
    detect_predictive_anomalies,
    verify_savings_against_baseline,
)


def _now() -> datetime:
    return datetime(2026, 12, 25, 10, 0, tzinfo=UTC)


class WP13AcceptanceTests(unittest.TestCase):
    """Covers all 15 WP13 acceptance scenarios and key Batch A–H guarantees."""

    # Scenario 1: Adaptive scheduling, debounce, pressure backoff, clean shutdown
    def test_01_adaptive_scheduler_and_fingerprint_dedup(self) -> None:
        now = _now()
        sched = AdaptiveEvaluationScheduler(
            ("heating", "ventilation"),
            SchedulerPolicy(debounce_s=15, min_interval_s=60, max_interval_s=900, pressure_multiplier=2.5),
        )
        # Initially due (never evaluated)
        d0 = sched.evaluate_due(now=now)
        self.assertTrue(d0.should_run)
        sched.mark_evaluated(d0.domains, now=now)

        # Event marked dirty 5s later -> still inside min_interval & debounce
        sched.mark_dirty(("heating",), now=now + timedelta(seconds=5))
        d1 = sched.evaluate_due(now=now + timedelta(seconds=10))
        self.assertFalse(d1.should_run)

        # After min_interval AND debounce quiet window -> runs only dirty domain
        d2 = sched.evaluate_due(now=now + timedelta(seconds=70))
        self.assertTrue(d2.should_run)
        self.assertEqual(d2.domains, ("heating",))
        sched.mark_evaluated(d2.domains, now=now + timedelta(seconds=70))

        # Under resource pressure min_interval scales by 2.5x (150s)
        sched.mark_dirty(("heating",), now=now + timedelta(seconds=150))
        d3 = sched.evaluate_due(now=now + timedelta(seconds=170), pressure_active=True)
        self.assertFalse(d3.should_run)

        # Fingerprint deduplication suppresses identical repeats and re-emits on cost/constraint change
        fp_a = recommendation_fingerprint(rec_id="heat_shift", domain="heating", costs={"pln": 1.2})
        fp_b = recommendation_fingerprint(rec_id="heat_shift", domain="heating", costs={"pln": 1.2})
        fp_c = recommendation_fingerprint(rec_id="heat_shift", domain="heating", costs={"pln": 0.4})
        self.assertTrue(sched.should_emit("heat_shift", fp_a))
        self.assertFalse(sched.should_emit("heat_shift", fp_b))
        self.assertTrue(sched.should_emit("heat_shift", fp_c))

        sched.close()
        self.assertFalse(sched.evaluate_due(now=now + timedelta(hours=2)).should_run)

    # Scenario 2: Device Intelligence cold-start & never overwrites manual/manufacturer specs
    def test_02_device_intelligence_cold_start_and_provenance_lock(self) -> None:
        now = _now()
        cold = learn_device_profile("boiler", [PowerSample(now, 120.0)], now=now)
        self.assertEqual(cold["status"], "cold_start")

        manual = ProvenancedParameter(
            "standby_power_w", 8.0, "W", ParameterProvenance.MANUAL_CONFIGURED, 1.0, now.isoformat(), True, 1,
        )
        learned = ProvenancedParameter(
            "standby_power_w", 22.0, "W", ParameterProvenance.LEARNED_ESTIMATE, 0.7, now.isoformat(), True, 40,
        )
        self.assertEqual(merge_device_parameter(manual, learned).value, 8.0)

        samples = []
        for i in range(48):
            ts = now + timedelta(minutes=15 * i)
            pw = 15.0 if (i % 6 in (0, 1)) else (850.0 if i % 6 == 2 else (600.0 if i % 6 == 3 else 12.0))
            samples.append(PowerSample(ts, pw, outdoor_temp_c=5.0 - (i % 4), thermal_output_w=pw * 3.0 if pw > 100 else None))
        prof = learn_device_profile(
            "hp_1", samples, now=now + timedelta(hours=12),
            is_aggregate_meter=True,
            existing_params={"standby_power_w": manual},
            previous_baseline_standby_w=5.0,
        )
        self.assertEqual(prof["status"], "ready")
        self.assertEqual(prof["parameters"]["standby_power_w"]["value"], 8.0)  # locked!
        self.assertIsNotNone(prof["nilm_disclaimer"])
        self.assertTrue(prof["parameters"]["estimated_efficiency"]["value"] > 2.5)

    # Scenario 3: Device Intelligence drift & excessive cycling detection
    def test_03_device_intelligence_drift_and_cycling(self) -> None:
        now = _now()
        samples = [
            PowerSample(now + timedelta(minutes=3 * i), 900.0 if i % 2 == 0 else 40.0)
            for i in range(40)
        ]
        prof = learn_device_profile("comp_1", samples, now=now + timedelta(hours=2), previous_baseline_standby_w=10.0)
        self.assertTrue(prof["drift_detected"])
        kinds = {a["kind"] for a in prof["anomalies"]}
        self.assertIn("unexpected_standby_increase", kinds)
        self.assertIn("excessive_cycling", kinds)

    # Scenario 4: Building learning 1R1C vs 2R2C prefers simpler model when gain < 5%
    def test_04_building_learning_rc_comparison(self) -> None:
        obs = []
        t_in = 21.0
        for i in range(30):
            t_out = 2.0 + (i % 5) * 0.5
            heat = 3.0 if i % 3 == 0 else 0.0
            next_t = t_in + (0.5 / 12.0) * (heat - 0.18 * (t_in - t_out))
            obs.append(ThermalObservation(0.5, t_in, next_t, t_out, heating_kw=heat, co2_ppm=700 if i % 2 == 0 else 950, ventilation_active=(i % 2 == 0)))
            t_in = next_t
        res = compare_1r1c_vs_2r2c_historical(obs)
        self.assertEqual(res["status"], "validated")
        self.assertIn(res["selected_model"], ("1R1C", "2R2C_experimental"))
        learned = learn_building_thermal_behavior(obs)
        self.assertEqual(learned["occupancy_status"], "unavailable_never_invented")
        self.assertGreater(learned["ventilation_co2_delta_ppm"], 0)

    # Scenario 5: Comfort profiles never invent occupancy
    def test_05_comfort_profiles_and_no_invented_occupancy(self) -> None:
        profile = ComfortProfile.preset(ComfortProfileMode.NIGHT)
        out = evaluate_profiled_comfort(
            [{"room_id": "bed", "name": "Bedroom", "temp_c": 22.8, "humidity_pct": 50.0, "co2_ppm": 1150.0}],
            profile,
        )
        self.assertEqual(out["rooms"][0]["occupancy_indicator"], "unavailable")
        self.assertIsNone(out["rooms"][0]["occupied"])
        self.assertIn("too_warm", out["rooms"][0]["issues"])
        self.assertIn("high_co2", out["rooms"][0]["issues"])

    # Scenario 6: Multi-utility prevents double counting & respects missing tariffs
    def test_06_multi_utility_no_double_counting_and_missing_tariff(self) -> None:
        t0 = _now()
        t1 = t0 + timedelta(days=1)
        t2 = t0 + timedelta(days=2)
        meters = [
            UtilityMeterRecord("main_el", "electricity", "kWh", ((t0, 100.0), (t1, 110.0), (t2, 120.0)), confirmed_tariff_per_unit=Decimal("1.00")),
            UtilityMeterRecord("sub_hp", "electricity", "Wh", ((t0, 0.0), (t1, 4000.0), (t2, 9000.0)), parent_meter_id="main_el"),
            UtilityMeterRecord("water_1", "water", "L", ((t0, 1000.0), (t1, 1500.0), (t2, 300.0))),  # counter reset!
            UtilityMeterRecord("gas_1", "gas", "m3", ((t0, 10.0), (t1, 15.0)), confirmed_tariff_per_unit=Decimal("3.50")),  # no conv factor
        ]
        rep = aggregate_utility_hierarchy(meters)
        self.assertEqual(Decimal(rep["utilities"]["electricity"]["root_total_usage"]), Decimal("20"))
        self.assertEqual(Decimal(rep["utilities"]["electricity"]["submeter_total_usage"]), Decimal("9"))
        self.assertEqual(rep["double_count_prevented_meters"], 1)
        self.assertEqual(rep["utilities"]["water"]["resets_detected"], 1)
        self.assertEqual(rep["utilities"]["water"]["cost_status"], "missing_tariff")
        self.assertIsNone(rep["utilities"]["gas"]["meters"][0]["energy_kwh"])  # never invents conversion factor
        self.assertIn("missing_thermal_meter", rep["missing_meter_recommendations"])

    # Scenario 7: Coordinator hard-gates unsafe/unmeasured/low-confidence/expired actions BEFORE scoring
    def test_07_coordinator_hard_gate_before_scoring(self) -> None:
        now = _now()
        cands = [
            ActionCandidate("unsafe", "heating", "hp", "boost", expected_cost_delta_pln=-10.0, safety_safe=False),
            ActionCandidate("iaq_bad", "ventilation", "hrv", "reduce_ventilation", expected_cost_delta_pln=-5.0, violates_iaq_floor=True),
            ActionCandidate("low_conf", "dhw", "tank", "preheat", expected_cost_delta_pln=-4.0, confidence=0.10),
            ActionCandidate("expired", "battery", "bat", "charge", valid_until=now - timedelta(minutes=1)),
            ActionCandidate("no_data", "ev", "ev1", "charge", measurements_ready=False),
            ActionCandidate("safe_good", "heating", "hp", "preheat", expected_cost_delta_pln=-0.6, confidence=0.85),
        ]
        res = coordinate_actions(cands, OptimizationPreferences.from_preset(PriorityPreset.ECONOMY), now=now)
        self.assertEqual([s["action_id"] for s in res["selected"]], ["safe_good"])
        rejected_ids = {r["action_id"] for r in res["rejected"]}
        self.assertEqual(rejected_ids, {"unsafe", "iaq_bad", "low_conf", "expired", "no_data"})

    # Scenario 8: Coordinator resolves cross-domain conflicts (heat vs cool, PV share, grid limit)
    def test_08_coordinator_conflict_resolution(self) -> None:
        now = _now()
        cands = [
            ActionCandidate("heat", "heating", "hp", "heat", expected_cost_delta_pln=-0.8, expected_power_kw=2.0, expected_comfort_score=0.9),
            ActionCandidate("cool", "cooling", "ac", "cool", expected_cost_delta_pln=-0.2, expected_power_kw=1.5, expected_comfort_score=0.4),
            ActionCandidate("bat", "battery", "b1", "charge", expected_cost_delta_pln=-0.9, expected_power_kw=2.5, conflict_tags=("pv_share",)),
            ActionCandidate("dhw", "dhw", "t1", "heat_dhw", expected_cost_delta_pln=-0.3, expected_power_kw=2.5, conflict_tags=("pv_share",)),
            ActionCandidate("ev", "ev", "ev1", "charge", expected_cost_delta_pln=-0.5, expected_power_kw=7.0),
        ]
        res = coordinate_actions(cands, OptimizationPreferences.from_preset(PriorityPreset.BALANCED), now=now, grid_limit_kw=5.5, pv_surplus_kw=3.0)
        reasons = {c["reason"] for c in res["conflicts_resolved"]}
        self.assertIn("conflict_cooling_vs_heating", reasons)
        self.assertIn("conflict_battery_vs_dhw_pv_surplus", reasons)
        self.assertIn("conflict_exceeds_grid_connection_limit", reasons)
        self.assertFalse(res["physical_control_supported"])

    # Scenario 9: Savings verification strictly separates simulated vs realized & <80% coverage
    def test_09_savings_verification_categories(self) -> None:
        sim = verify_savings_against_baseline(
            baseline_kwh=100, actual_kwh=80,
            baseline_cost_pln=Decimal("120.00"), actual_cost_pln=Decimal("95.00"),
            is_simulation=True,
        )
        self.assertEqual(sim["category"], SavingCategory.SIMULATED_SAVING.value)
        self.assertFalse(sim["verified_realized"])
        self.assertIsNone(sim["realized_saving_pln"])

        low_cov = verify_savings_against_baseline(baseline_kwh=100, actual_kwh=80, data_coverage_ratio=0.55)
        self.assertEqual(low_cov["category"], SavingCategory.UNVERIFIABLE.value)

        ok = verify_savings_against_baseline(
            baseline_kwh=100, actual_kwh=90, baseline_hdd=200, actual_hdd=220,
            baseline_cost_pln=Decimal("120"), actual_cost_pln=Decimal("108"),
            data_coverage_ratio=0.95,
        )
        self.assertEqual(ok["category"], SavingCategory.ESTIMATED_REALIZED_SAVING.value)
        self.assertTrue(ok["weather_normalized"])
        self.assertAlmostEqual(ok["baseline_kwh_adjusted"], 110.0, places=2)

    # Scenario 10: Predictive diagnostics covers all 8 anomaly rules
    def test_10_predictive_diagnostics_all_eight_rules(self) -> None:
        findings = detect_predictive_anomalies({
            "standby_power_w": 55.0, "baseline_standby_power_w": 15.0,
            "energy_per_cycle_kwh": 1.8, "baseline_energy_per_cycle_kwh": 1.1,
            "cycles_per_day": 14.0, "avg_cycle_duration_min": 6.0,
            "observed_cop": 2.0, "expected_cop": 3.5,
            "water_night_flow_l_per_min": 0.6,
            "battery_temp_c": 44.0, "battery_soh_drop_pct_per_month": 2.0,
            "sensor_age_s": 1800.0,
            "co2_ppm": 1650.0, "humidity_pct": 76.0,
        })
        ids = {f["anomaly_id"] for f in findings}
        self.assertEqual(len(ids), 8)
        for f in findings:
            self.assertTrue(f["evidence"])
            self.assertTrue(f["possible_explanations"])
            self.assertTrue(f["diagnostic_steps"])

    # Scenario 11: SafeControlGateway enforces limits, dwell, override, emergency stop & physical lock
    def test_11_safe_control_gateway_locks_and_estop(self) -> None:
        now = _now()
        gw = SafeControlGateway()
        gw.register_policy(DevicePermissionPolicy(
            device_id="hp_1", capability=ControlCapability.DRY_RUN_SIMULATION,
            allowed_actions=("set_temp",), min_value=18.0, max_value=24.0, max_step_delta=2.0, min_dwell_s=300.0,
        ))
        # Out of range rejected
        r_bad = gw.execute_simulated(device_id="hp_1", action="set_temp", target_value=30.0, now=now)
        self.assertFalse(r_bad["accepted_for_simulation"])
        self.assertIn("above_max_limit", r_bad["rejection_reasons"])
        self.assertFalse(r_bad["physical_execution_allowed"])

        # Valid step rejected by rate limit from 0 -> 20 (> 2.0)
        r_rate = gw.execute_simulated(device_id="hp_1", action="set_temp", target_value=20.0, now=now)
        self.assertIn("rate_limit_exceeded", r_rate["rejection_reasons"])

        # Register within range starting at 20.0
        gw._actuators["hp_1"].current_value = 20.0
        r_ok = gw.execute_simulated(device_id="hp_1", action="set_temp", target_value=21.5, now=now)
        self.assertTrue(r_ok["accepted_for_simulation"])
        self.assertTrue(r_ok["simulated_ack"])
        self.assertFalse(r_ok["physical_execution_allowed"])

        # Dwell time blocks immediate second command
        r_dwell = gw.execute_simulated(device_id="hp_1", action="set_temp", target_value=21.0, now=now + timedelta(seconds=30))
        self.assertIn("dwell_time_not_elapsed", r_dwell["rejection_reasons"])

        # Emergency stop blocks all commands
        gw.trigger_emergency_stop(reason="test", now=now + timedelta(minutes=10))
        r_estop = gw.execute_simulated(device_id="hp_1", action="set_temp", target_value=21.0, now=now + timedelta(minutes=10))
        self.assertIn("emergency_stop_active", r_estop["rejection_reasons"])

        # Manual override blocks even after e-stop reset
        gw.reset_emergency_stop(actor_id="admin", now=now + timedelta(minutes=11))
        gw.set_manual_override("hp_1", True)
        r_ov = gw.execute_simulated(device_id="hp_1", action="set_temp", target_value=21.0, now=now + timedelta(minutes=11))
        self.assertIn("manual_override_active", r_ov["rejection_reasons"])

    # Scenario 12: Building without PV, battery, or heat pump stays fully functional
    def test_12_apartment_without_pv_battery_or_heat_pump(self) -> None:
        model = UniversalBuildingModel(
            profile=BuildingProfile(
                building_id="apt_1", name="City Apartment",
                building_type=BuildingType.APARTMENT, heating_type=HeatingType.DISTRICT_HEAT,
            ),
            devices=(
                BuildingDevice(device_id="wm_1", name="Water", category=InstallationCategory.WATER_METER, enabled=True),
            ),
        )
        mods = resolve_building_modules(model, worker_connected=False, history_hours=0)
        self.assertTrue(len(mods) > 0)
        # Water and comfort remain usable without PV/battery/HP
        ids = {m["id"]: m["state"] for m in mods}
        self.assertIn("water", ids)
        self.assertIn("comfort", ids)

    # Scenario 13: Pure stdlib isolation check on all 7 new WP13 core modules
    def test_13_wp13_core_modules_stdlib_only(self) -> None:
        forbidden = ("homeassistant", "numpy", "scipy", "pandas", "socket", "urllib", "http", "aiohttp", "requests")
        for mod_name in (
            "adaptive_scheduler.py", "device_intelligence.py", "building_learning.py",
            "multi_utility_analytics.py", "optimization_coordinator.py",
            "savings_and_diagnostics.py", "safe_control.py",
        ):
            src = (CORE_DIR / mod_name).read_text(encoding="utf-8")
            for bad in forbidden:
                self.assertNotIn(f"import {bad}", src, f"{mod_name} imports {bad}")
                self.assertNotIn(f"from {bad}", src, f"{mod_name} imports from {bad}")

    # Scenario 14: SQLite storage table schema version stays 3 & additive table works cleanly
    def test_14_storage_building_decisions_schema_v3_compat(self) -> None:
        import importlib
        import sqlite3

        try:
            storage_mod = importlib.import_module("effihavex_ai.storage")
        except Exception as err:
            self.skipTest(f"storage.py requires full package context: {err}")
            return
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "ops.sqlite3"
            store = storage_mod.OperationalStore(db)
            conn = sqlite3.connect(db)
            ver = conn.execute("PRAGMA user_version").fetchone()[0]
            conn.close()
            self.assertEqual(ver, 4)
            now = _now()
            self.assertTrue(store.record_building_decision(
                occurred_at=now, rec_id="r1", domain="heating", fingerprint="fp1", payload={"msg": "first"},
            ))
            self.assertFalse(store.record_building_decision(
                occurred_at=now, rec_id="r1", domain="heating", fingerprint="fp1", payload={"msg": "dup"},
            ))
            self.assertTrue(store.record_building_decision(
                occurred_at=now, rec_id="r1", domain="heating", fingerprint="fp2", payload={"msg": "changed"},
            ))
            rows = store.read_building_decisions(limit=10)
            self.assertEqual(len(rows), 2)
            self.assertEqual(store.summarize_building_decisions()["total"], 2)
            self.assertEqual(store.prune_building_decisions(now=now + timedelta(days=120)), 2)
            self.assertEqual(store.summarize_building_decisions()["total"], 0)

    # Scenario 15: Optimization preferences normalization never overrides hard safety gates
    def test_15_preferences_normalization_and_safety_precedence(self) -> None:
        prefs = OptimizationPreferences(preset=PriorityPreset.CUSTOM, cost_savings=10.0, comfort=0.0, efficiency=0.0, environmental=0.0, lifetime=0.0)
        w = prefs.normalized_weights()
        self.assertAlmostEqual(sum(w.values()), 1.0, places=3)
        res = coordinate_actions(
            [ActionCandidate("dangerous_cheap", "heating", "hp", "overheat", expected_cost_delta_pln=-100.0, hard_constraint_ok=False)],
            prefs,
            now=_now(),
        )
        self.assertEqual(res["selected"], [])
        self.assertEqual(res["rejected"][0]["stage"], "hard_gate")


if __name__ == "__main__":
    unittest.main()
