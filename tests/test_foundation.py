from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from random import Random
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from custom_components.effihavex_ai.ehx_core import (
    MeasurementPolicy, OperatingMode, Quantity, RawMeasurement, TimeInterval, Unit,
    normalize_measurement,
)
from custom_components.effihavex_ai.ehx_core.blocks import (
    BlockConnection, BlockDefinition, BlockInstance, BlockRegistry, Port, compile_graph,
)
from custom_components.effihavex_ai.resource import ResourceManager, ResourceProfile, resolve_profile
from custom_components.effihavex_ai.safety import (
    AuthorizationArtifact, CommandLease, ControlCommand, ExecutionGateway, ModeStateMachine,
    Rejection, SafetyManager, SimulatedActuator,
)
from custom_components.effihavex_ai.simulation import (
    BufferedDecisionStore, SimulationClock, SimulationRuntime,
)
from custom_components.effihavex_ai.storage import ForecastPoint, ForecastSnapshot, OperationalStore


NOW = datetime(2026, 12, 12, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
LEASE = CommandLease("command", "key", NOW, NOW + MINUTE, "revision", "simulation",
                     "virtual_load", "load_enable")


class SafetyTests(unittest.TestCase):
    def test_only_simulation_can_dispatch_and_leave_safe(self):
        modes = ModeStateMachine()
        runtime = SimulationRuntime(clock=SimulationClock(NOW), modes=modes)
        for mode in (OperatingMode.DISABLED, OperatingMode.MONITOR, OperatingMode.SHADOW,
                     OperatingMode.ADVISORY):
            modes.transition(mode)
            self.assertIn(Rejection.MODE, runtime.set_load(True).reasons)
            self.assertFalse(runtime.load_on)
        for mode in (OperatingMode.ASSISTED_CONTROL, OperatingMode.AUTONOMOUS_CONTROL):
            with self.assertRaises(ValueError):
                modes.transition(mode)
        modes.transition(OperatingMode.SIMULATION)
        self.assertTrue(runtime.set_load(True).accepted)
        self.assertEqual(NOW + MINUTE, runtime.advance(MINUTE))
        self.assertAlmostEqual(1 / 60, runtime.energy_kwh)
        modes.transition(OperatingMode.MONITOR)
        with self.assertRaises(ValueError):
            runtime.advance(MINUTE)
        modes.transition(OperatingMode.SIMULATION)
        self.assertFalse(runtime.load_on)
        self.assertTrue(runtime.set_load(True).accepted)
        stopped = runtime.emergency_stop()
        self.assertTrue(stopped.load_was_on)
        self.assertEqual(NOW + MINUTE, stopped.stopped_at)
        self.assertFalse(runtime.load_on)
        self.assertIn(Rejection.EMERGENCY_STOP, runtime.set_load(True).reasons)

    def test_replay_budget_and_expiry(self):
        actuator = SimulatedActuator()
        safety = SafetyManager(ModeStateMachine(OperatingMode.SIMULATION), "revision")
        gateway = ExecutionGateway(safety, actuator, max_writes=1)
        with self.assertRaises(TypeError):
            ExecutionGateway(safety, object())
        self.assertTrue(gateway.submit(ControlCommand(LEASE, True), now=NOW).accepted)
        duplicate = gateway.submit(ControlCommand(LEASE, False), now=NOW + MINUTE)
        self.assertEqual(
            (Rejection.LEASE, Rejection.DUPLICATE, Rejection.WRITE_BUDGET), duplicate.reasons
        )
        self.assertTrue(actuator.enabled)
        self.assertEqual(len(gateway.audit), 2)
        safety.reconfigure("new")
        late = NOW + timedelta(days=1, minutes=2)
        lease = replace(LEASE, issued_at=late, valid_until=late + MINUTE)
        self.assertIn(Rejection.REVISION, gateway.submit(ControlCommand(lease, False), now=late).reasons)
        lease = replace(lease, configuration_revision="new")
        self.assertTrue(gateway.submit(ControlCommand(lease, False), now=late).accepted)
        self.assertIn(Rejection.CLOCK, gateway.submit(ControlCommand(lease, True), now=NOW).reasons)
        self.assertFalse(actuator.enabled)

    def test_authorization_artifact_is_immutable_and_grants_no_device_access(self):
        limits = {"load_enable": (0, 1)}
        artifact = AuthorizationArtifact(
            "id", "approver", "owner", "revision", frozenset({"device"}),
            frozenset(limits), limits, NOW, NOW + MINUTE,
        )
        limits["load_enable"] = (2, 3)
        self.assertEqual((0, 1), artifact.limits["load_enable"])
        with self.assertRaises(ValueError):
            ModeStateMachine(OperatingMode.AUTONOMOUS_CONTROL)

    def test_generated_scope_revision_availability_lease_and_value_cases(self):
        rng = Random(11201)
        accepted = 0
        for _ in range(10_000):
            scope_ok, revision_ok, available, mode_ok, time_ok, value_ok = (
                rng.random() < 0.6 for _ in range(6)
            )
            actuator = SimulatedActuator(available=available)
            mode = OperatingMode.SIMULATION if mode_ok else OperatingMode.SHADOW
            gateway = ExecutionGateway(SafetyManager(ModeStateMachine(mode), "revision"), actuator)
            lease = replace(
                LEASE, device_id="virtual_load" if scope_ok else "physical",
                configuration_revision="revision" if revision_ok else "old",
            )
            decision = gateway.submit(
                ControlCommand(lease, True if value_ok else 1),
                now=NOW if time_ok else NOW + MINUTE,
            )
            expected = all((scope_ok, revision_ok, available, mode_ok, time_ok, value_ok))
            self.assertEqual(expected, decision.accepted)
            self.assertEqual(expected, actuator.enabled)
            accepted += decision.accepted
        self.assertGreater(accepted, 0)

    def test_safety_negative_cases_s03_s05_s06_s10(self):
        # EHX-S03: owner and command_class mismatches independently of device_id
        safety = SafetyManager(ModeStateMachine(OperatingMode.SIMULATION), "revision")
        gw = ExecutionGateway(safety, SimulatedActuator())
        wrong_owner = replace(LEASE, owner="external")
        wrong_cmd = replace(LEASE, command_class="inverter_write")
        self.assertEqual((Rejection.DEVICE_SCOPE,), gw.submit(ControlCommand(wrong_owner, True), now=NOW).reasons)
        self.assertEqual((Rejection.DEVICE_SCOPE,), gw.submit(ControlCommand(wrong_cmd, True), now=NOW).reasons)

        # EHX-S05: future issuance and lease duration > 5 minutes
        future_lease = replace(LEASE, issued_at=NOW + MINUTE, valid_until=NOW + 2 * MINUTE)
        long_lease = replace(LEASE, valid_until=NOW + timedelta(minutes=6))
        self.assertEqual((Rejection.LEASE,), gw.submit(ControlCommand(future_lease, True), now=NOW).reasons)
        self.assertEqual((Rejection.LEASE,), gw.submit(ControlCommand(long_lease, True), now=NOW).reasons)

        # EHX-S06: duplicate command_id alone and duplicate idempotency_key alone
        first = replace(LEASE, command_id="cmd-1", idempotency_key="idem-1")
        self.assertTrue(gw.submit(ControlCommand(first, True), now=NOW).accepted)
        dup_id = replace(first, idempotency_key="idem-2")
        dup_key = replace(first, command_id="cmd-2")
        self.assertIn(Rejection.DUPLICATE, gw.submit(ControlCommand(dup_id, False), now=NOW).reasons)
        self.assertIn(Rejection.DUPLICATE, gw.submit(ControlCommand(dup_key, False), now=NOW).reasons)

        # EHX-S10: state verification readback mismatch
        faulty = SimulatedActuator(enabled=False, available=True, readback_fault=True)
        gw_fault = ExecutionGateway(SafetyManager(ModeStateMachine(OperatingMode.SIMULATION), "revision"), faulty)
        decision = gw_fault.submit(ControlCommand(LEASE, True), now=NOW)
        self.assertFalse(decision.accepted)
        self.assertEqual((Rejection.STATE_VERIFICATION,), decision.reasons)
        self.assertFalse(faulty.enabled)

    def test_buffered_decision_store_is_bounded_and_flushes(self):
        with TemporaryDirectory() as temp:
            store = OperationalStore(Path(temp, "sim.db"))
            buf = BufferedDecisionStore(maxlen=2)
            modes = ModeStateMachine(OperatingMode.SIMULATION)
            sim = SimulationRuntime(clock=SimulationClock(NOW), modes=modes, store=buf)
            sim.set_load(True)
            sim.set_load(False)
            sim.set_load(True)
            self.assertEqual(2, buf.pending_count)
            self.assertEqual(1, buf.dropped_count)
            self.assertEqual(2, buf.flush(store))
            self.assertEqual(0, buf.pending_count)


class ResourceTests(unittest.TestCase):
    def test_balanced_and_hysteresis(self):
        budget = resolve_profile(ResourceProfile.BALANCED)
        self.assertEqual((768, 2, 192), (
            budget.ram_mb, budget.compute_threads, budget.horizon_hours * 60 // budget.step_minutes
        ))
        manager = ResourceManager(budget, adaptive=True)
        for _ in range(2):
            self.assertEqual(budget, manager.observe_pressure(cpu_percent=85, memory_percent=30))
        low = resolve_profile(ResourceProfile.LOW)
        self.assertEqual(low, manager.observe_pressure(cpu_percent=85, memory_percent=30))
        for _ in range(9):
            self.assertEqual(low, manager.observe_pressure(cpu_percent=60, memory_percent=30))
        self.assertEqual(budget, manager.observe_pressure(cpu_percent=60, memory_percent=30))
        with self.assertRaises(ValueError):
            manager.observe_pressure(cpu_percent=float("nan"), memory_percent=30)
        with self.assertRaises(ValueError):
            resolve_profile(ResourceProfile.CUSTOM)


class BlockGraphTests(unittest.TestCase):
    def setUp(self):
        self.registry = BlockRegistry()
        self.registry.register(BlockDefinition("source", 1, "Synthetic signal", outputs=(Port("p", Unit.W),)))
        self.registry.register(BlockDefinition(
            "sample", 1, "Sample a signal", (Port("in", Unit.KW),), (Port("out", Unit.KW),)
        ))

    def test_compile_compatible_units_and_order(self):
        graph = compile_graph(
            self.registry, (BlockInstance("target", "sample", 1), BlockInstance("src", "source", 1)),
            (BlockConnection("src", "p", "target", "in"),),
        )
        self.assertEqual(("src", "target"), graph.order)

    def test_cycle_missing_wrong_units_and_proposal_boundary(self):
        blocks = (BlockInstance("first", "sample", 1), BlockInstance("second", "sample", 1))
        with self.assertRaisesRegex(ValueError, "cycle"):
            compile_graph(self.registry, blocks, (
                BlockConnection("first", "out", "second", "in"),
                BlockConnection("second", "out", "first", "in"),
            ))
        with self.assertRaisesRegex(ValueError, "unconnected"):
            compile_graph(self.registry, blocks, ())
        self.registry.register(BlockDefinition("cost", 1, "Example energy", outputs=(Port("e", Unit.KWH),)))
        with self.assertRaisesRegex(ValueError, "incompatible"):
            compile_graph(self.registry, (blocks[0], BlockInstance("e", "cost", 1)),
                          (BlockConnection("e", "e", "first", "in"),))
        with self.assertRaisesRegex(ValueError, "proposal-only"):
            BlockDefinition("action", 1, "Proposal", outputs=(Port("p", Unit.W),), proposal_only=True)


class StorageTests(unittest.TestCase):
    def test_roundtrip_collision_retention_and_vintage(self):
        with TemporaryDirectory() as temp:
            path = Path(temp, "operational.db")
            store = OperationalStore(path)
            raw = RawMeasurement("load", "virtual", Decimal("2350.1250"), "W", NOW, NOW, "r1")
            measurement = normalize_measurement(raw, MeasurementPolicy(Unit.KW, MINUTE), evaluated_at=NOW)
            store.record_measurement(measurement)
            store.record_measurement(measurement)
            invalid_raw = replace(raw, observed_at="invalid", value=float("nan"))
            invalid = normalize_measurement(invalid_raw, MeasurementPolicy(Unit.KW, MINUTE), evaluated_at=NOW)
            store.record_measurement(invalid)
            store = OperationalStore(path)
            read = store.read_measurements("load", TimeInterval(NOW, NOW + MINUTE))
            self.assertIn(measurement, read)
            self.assertEqual(2, len(read))
            with self.assertRaisesRegex(ValueError, "conflicts"):
                store.record_measurement(replace(measurement, source="conflict"))
            with self.assertRaisesRegex(ValueError, "conflicts"):
                store.record_measurements((
                    replace(measurement, measurement_id="new"),
                    replace(measurement, source="conflict"),
                ))
            self.assertEqual(2, len(store.read_measurements("load", TimeInterval(NOW, NOW + MINUTE))))
            point = ForecastPoint(TimeInterval(NOW + MINUTE, NOW + 2 * MINUTE), Quantity("2.30", Unit.KW))
            vintage = ForecastSnapshot("v1", "load", NOW, "r1", "baseline", (point,))
            quantified = replace(
                point, p10=Quantity("1.8", Unit.KW), p90=Quantity("2.7", Unit.KW),
                method="seasonal", sample_count=10,
            )
            latest = replace(
                vintage, snapshot_id="v2", issued_at=NOW + MINUTE, points=(quantified,),
                model_version="v1", confidence="empirical", provenance=("observation-a",),
            )
            store.record_forecast(vintage)
            store.record_forecast(latest, available_at=NOW + 2 * MINUTE)
            self.assertIsNone(store.forecast_at("load", as_of=NOW - MINUTE))
            self.assertEqual(vintage, store.forecast_at("load", as_of=NOW))
            self.assertEqual(vintage, store.forecast_at("load", as_of=NOW + MINUTE))
            self.assertEqual(latest, store.forecast_at("load", as_of=NOW + 2 * MINUTE))
            counts = store.prune(now=NOW + timedelta(days=8))
            self.assertEqual({"measurements": 2, "forecast_snapshots": 0, "command_decisions": 0}, counts)

    def test_failed_migration_rolls_back(self):
        with TemporaryDirectory() as temp:
            path = Path(temp, "operational.db")
            connection = sqlite3.connect(path)
            try:
                connection.execute("CREATE TABLE forecast_snapshots (old TEXT)")
                with self.assertRaises(sqlite3.OperationalError):
                    OperationalStore(path)
                self.assertEqual((0,), connection.execute("PRAGMA user_version").fetchone())
                names = connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                self.assertEqual([("forecast_snapshots",)], names)
            finally:
                connection.close()

    def test_v1_vintage_migrates_with_unverified_availability_excluded(self):
        with TemporaryDirectory() as temp:
            path = Path(temp, "operational.db")
            store = OperationalStore(path)
            point = ForecastPoint(TimeInterval(NOW, NOW + MINUTE), Quantity("2.1", Unit.KW))
            snapshot = ForecastSnapshot("v1", "load", NOW, "r1", "local", (point,))
            store.record_forecast(snapshot)
            connection = sqlite3.connect(path)
            try:
                connection.execute("DROP TABLE advisory_events")
                connection.execute("DROP INDEX forecast_vintages")
                connection.execute("ALTER TABLE forecast_snapshots DROP COLUMN available")
                connection.execute("PRAGMA user_version=1")
                connection.commit()
            finally:
                connection.close()
            store = OperationalStore(path)
            self.assertIsNone(store.forecast_at("load", as_of=NOW))
            store.record_forecast(snapshot, available_at=NOW + MINUTE)
            self.assertEqual(snapshot, store.forecast_at("load", as_of=NOW + MINUTE))

    def test_corrupt_database_is_quarantined_never_deleted(self):
        with TemporaryDirectory() as temp:
            path = Path(temp, "operational.db")
            path.write_bytes(b"not a valid sqlite database header")
            store, quarantined = OperationalStore.open_with_recovery(path)
            self.assertIsNotNone(quarantined)
            self.assertTrue(quarantined.is_file())
            self.assertEqual(b"not a valid sqlite database header", quarantined.read_bytes())
            # Recovered store is healthy and supports writes.
            raw = RawMeasurement("load", "virtual", Decimal("1.5"), "kW", NOW, NOW, "r1")
            m = normalize_measurement(raw, MeasurementPolicy(Unit.KW, MINUTE), evaluated_at=NOW)
            store.record_measurement(m)
            self.assertEqual(1, len(store.read_measurements("load", TimeInterval(NOW, NOW + MINUTE))))
