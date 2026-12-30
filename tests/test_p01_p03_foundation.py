"""P01–P03 & P08 Foundation Tests (stdlib unittest — runs on Windows .venv & Linux WSL2)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
import sqlite3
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
    DeviceCapability,
    EntityBinding,
    EpistemicProvenance,
    ExecutionContext,
    OperationalState,
    TypedResourcePort,
    validate_port_compatibility,
)
from effihavex_ai.ehx_core.resource_governor import (  # noqa: E402
    GovernorLimits,
    JobPriority,
    PriorityJobQueue,
)
from effihavex_ai.ehx_core.safe_control import (  # noqa: E402
    ControlCapability,
    DevicePermissionPolicy,
    SafeControlGateway,
)
from effihavex_ai.ehx_core.synthetic_fixtures import FIXTURE_IDS, build_synthetic_fixture  # noqa: E402
from effihavex_ai.ehx_core.telemetry_quality import (  # noqa: E402
    build_availability_heatmap,
    detect_cross_sensor_inconsistency,
    evaluate_sensor_freshness,
    normalize_numeric_measurement,
    propagate_quality_and_uncertainty,
    synthesize_iaq_proxy,
)
from effihavex_ai.ehx_core.topology import compute_cop, multi_resource_balance, thermal_power_kw  # noqa: E402


def _now() -> datetime:
    return datetime(2026, 12, 25, 20, 0, tzinfo=UTC)


class TestP01P03Foundation(unittest.TestCase):
    def test_config_lifecycle_and_immutability(self) -> None:
        mgr = CanonicalConfigManager()
        draft = mgr.create_draft({"devices": [{"device_id": "m1", "autonomy": "l0"}], "connections": []}, now=_now())
        self.assertEqual(draft.lifecycle_state, ConfigLifecycleState.DRAFT)
        with self.assertRaises(ValueError):
            mgr.publish(draft.version_id, actor_id="admin")  # cannot skip validate & approve
        validated = mgr.validate(draft.version_id)
        self.assertEqual(validated.lifecycle_state, ConfigLifecycleState.VALIDATED)
        approved = mgr.approve(draft.version_id, actor_id="admin")
        self.assertEqual(approved.lifecycle_state, ConfigLifecycleState.APPROVED)
        published = mgr.publish(draft.version_id, actor_id="admin")
        self.assertEqual(published.lifecycle_state, ConfigLifecycleState.PUBLISHED)
        with self.assertRaises(ValueError):
            mgr.update_draft(draft.version_id, {"devices": []})  # immutable published!
        rolled = mgr.rollback(published.version_id, actor_id="admin", now=_now())
        self.assertEqual(rolled.lifecycle_state, ConfigLifecycleState.PUBLISHED)

    def test_all_12_typed_ports_and_incompatible_rejection(self) -> None:
        self.assertEqual(len(TypedResourcePort), 12)
        self.assertTrue(validate_port_compatibility(TypedResourcePort.POTABLE_WATER, TypedResourcePort.HEATING_WATER))
        self.assertTrue(validate_port_compatibility(TypedResourcePort.DC, TypedResourcePort.THREE_PHASE_AC))
        self.assertTrue(validate_port_compatibility(TypedResourcePort.GAS_FUEL, TypedResourcePort.VENTILATION_AIR))
        self.assertEqual(validate_port_compatibility(TypedResourcePort.HEATING_WATER, TypedResourcePort.HEATING_WATER), [])
        self.assertEqual(validate_port_compatibility(TypedResourcePort.SINGLE_PHASE_AC, TypedResourcePort.THREE_PHASE_AC), [])

    def test_hydraulic_thermal_power_and_conservation(self) -> None:
        # Q = m_dot * c_p * dT = 0.2 * 4.186 * 5 = 4.186 kW
        q = thermal_power_kw(0.2, 4.186, 5.0)
        self.assertEqual(q, Decimal("4.1860"))
        self.assertEqual(compute_cop(q, Decimal("1.0")), Decimal("4.19"))
        self.assertIsNone(compute_cop(q, Decimal("0")))
        bal = multi_resource_balance(domain="electrical", inputs=Decimal("10.0"), outputs=Decimal("6.0"), storage_delta=Decimal("2.0"), losses=Decimal("0.5"), exports=Decimal("1.5"))
        self.assertTrue(bal["balanced"])
        with self.assertRaises(ValueError):
            multi_resource_balance(domain="electrical", inputs=10, outputs=10, battery_counted_as_primary_generation=True)

    def test_epistemic_separation_and_event_driven_freshness(self) -> None:
        b = EntityBinding(role="door", entity_id="binary_sensor.door", sensor_kind="event_driven", provenance=EpistemicProvenance.MEASURED, operational_state=OperationalState.FRESH)
        self.assertEqual(b.sensor_kind, "event_driven")
        now = _now()
        old_change = now - timedelta(days=5)
        self.assertEqual(
            evaluate_sensor_freshness(raw_state="off", last_changed=old_change, last_updated=old_change, now=now, max_age_s=300, sensor_kind="event_driven"),
            OperationalState.FRESH,
        )
        self.assertEqual(
            evaluate_sensor_freshness(raw_state="21.0", last_changed=old_change, last_updated=old_change, now=now, max_age_s=300, sensor_kind="periodic"),
            OperationalState.STALE,
        )
        m1 = normalize_numeric_measurement("s1", "1500", "W", now=now, last_updated=now, uncertainty_rel=0.02)
        m2 = normalize_numeric_measurement("s2", "500", "W", now=now, last_updated=now, uncertainty_rel=0.03)
        self.assertEqual(m1.canonical_value, 1.5)
        self.assertEqual(m1.canonical_unit, "kW")
        prop = propagate_quality_and_uncertainty([m1, m2], required_signal_ids=["s1", "s2"])
        self.assertTrue(prop["usable"])
        self.assertAlmostEqual(prop["combined_uncertainty_rel"], 0.036056, places=4)
        iaq = synthesize_iaq_proxy(co2_ppm=520, pm25_ug_m3=None, voc_ppb=None)
        self.assertFalse(iaq["pm25_inferred_from_co2"])
        self.assertFalse(iaq["voc_inferred_from_co2"])
        self.assertEqual(iaq["pm25"]["state"], "unavailable")
        self.assertEqual(len(build_availability_heatmap({"HVAC": [1.0, 0.9, 1.0]})["rows"]), 1)
        self.assertEqual(len(detect_cross_sensor_inconsistency([{"pair_id": "t1", "primary": 20.0, "secondary": 23.0, "tolerance": 1.0}])), 1)

    def test_safety_gateway_l0_default_and_non_live_write_lock(self) -> None:
        gw = SafeControlGateway()
        gw.register_policy(DevicePermissionPolicy(
            device_id="hp_1", capability=ControlCapability.DRY_RUN_SIMULATION,
            allowed_actions=("set_temp",), autonomy_level=AutonomyLevel.L0,
        ))
        for ctx in (ExecutionContext.DEMO, ExecutionContext.SIMULATION, ExecutionContext.BACKTEST, ExecutionContext.SHADOW):
            res = gw.evaluate_live_dispatch(device_id="hp_1", action="set_temp", target_value=21.0, context=ctx, now=_now())
            self.assertFalse(res["accepted"])
            self.assertFalse(res["physical_execution_allowed"])
            self.assertIn("write_lock_non_live_context", res["rejection_reasons"])
            self.assertIn("autonomy_l0_monitor_only", res["rejection_reasons"])
            self.assertIn("physical_control_locked", res["rejection_reasons"])

    def test_priority_job_queue_and_watchdog_distinction(self) -> None:
        q = PriorityJobQueue(GovernorLimits(cpu_cap_pct=70, max_queue_size=2, max_concurrent_jobs=1))
        now = _now()
        self.assertEqual(q.enqueue("learn_1", JobPriority.LEARNING_SIMULATION_REPORTS, "train", now=now, cpu_pct=85)[1], "deferred_cpu_pressure")
        self.assertTrue(q.enqueue("ui_1", JobPriority.LIVE_UI, "chart", now=now)[0])
        self.assertTrue(q.enqueue("safe_1", JobPriority.SAFETY_TELEMETRY, "check", now=now)[0])
        # Tier 1 preempts Tier 2 on dequeue
        job = q.dequeue(now=now)
        self.assertEqual(job.job_id, "safe_1")
        q.complete("safe_1")
        st = q.status(now=now)
        self.assertTrue(st["watchdog"]["software_watchdog_ok"])
        self.assertFalse(st["watchdog"]["hardware_watchdog_verified"])

    def test_all_12_synthetic_fixtures_isolated_and_l0(self) -> None:
        self.assertEqual(len(FIXTURE_IDS), 12)
        for fid in FIXTURE_IDS:
            fx = build_synthetic_fixture(fid)
            self.assertEqual(fx["execution_context"], "demo")
            self.assertTrue(fx["is_synthetic_fixture"])
            for dev in fx["devices"]:
                self.assertEqual(dev["autonomy"], "l0")
                self.assertFalse(dev["hardware_qualified"])

    def test_sqlite_v3_to_v4_migration_backup_and_integrity(self) -> None:
        from effihavex_ai.storage import OperationalStore

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "ops.sqlite3"
            store = OperationalStore(db)
            chk = store.check_integrity()
            self.assertEqual(chk["schema_version"], 4)
            self.assertTrue(chk["integrity_ok"])
            store.save_config_version({
                "version_id": "v1", "parent_version_id": None, "lifecycle_state": "draft",
                "revision_hash": "abc", "created_at": _now().isoformat(), "actor_id": "admin",
                "snapshot": {"devices": []}, "validation_errors": [],
            })
            self.assertEqual(len(store.list_config_versions()), 1)
            bak = store.create_backup(Path(tmp) / "backup.sqlite3")
            self.assertTrue(bak.is_file())
            conn = sqlite3.connect(bak)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 4)
            conn.close()


if __name__ == "__main__":
    unittest.main()
