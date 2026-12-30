"""End-to-end Tier A -> Tier B S1 optimization bridge, validation, and fallback tests."""

from __future__ import annotations

import asyncio
import secrets
from datetime import UTC, datetime, timedelta
from threading import Thread

import pytest

from custom_components.effihavex_ai.ehx_core.optimization_wire import (
    JointLoadWireRequest,
    S1BatteryWire,
    S1IntervalWire,
    S1WireRequest,
    S2WireInterval,
    S2WireRequest,
    verify_s1_wire_result,
)
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval
from custom_components.effihavex_ai.worker_bridge import WorkerBridge
from custom_components.effihavex_ai.worker_client import WorkerClient
from ehx_worker.http import WorkerServer
from ehx_worker.scheduler import Scheduler

START = datetime(2026, 6, 15, 0, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)


def _s1_request() -> S1WireRequest:
    battery = S1BatteryWire(
        capacity_kwh=10.0,
        min_soc_kwh=2.0,
        max_soc_kwh=10.0,
        charge_efficiency=0.9,
        discharge_efficiency=0.9,
        max_power_kw=4.0,
    )
    intervals = (
        S1IntervalWire(TimeInterval(START, START + HOUR), pv_kw=3.0, load_kw=1.0, max_import_kw=5.0, max_export_kw=5.0, import_rate=0.2, export_rate=0.05),
        S1IntervalWire(TimeInterval(START + HOUR, START + 2 * HOUR), pv_kw=0.0, load_kw=2.0, max_import_kw=5.0, max_export_kw=5.0, import_rate=0.9, export_rate=0.1),
        S1IntervalWire(TimeInterval(START + 2 * HOUR, START + 3 * HOUR), pv_kw=0.0, load_kw=1.5, max_import_kw=5.0, max_export_kw=5.0, import_rate=0.8, export_rate=0.1),
    )
    return S1WireRequest(battery, initial_soc_kwh=4.0, throughput_cost_per_kwh=0.02, intervals=intervals)


def test_verify_s1_wire_result_rejects_tampered_balance_and_simultaneity():
    req = _s1_request()
    bad = {
        "status": "optimal",
        "objective": 0.0,
        "relaxed_bound": 0.0,
        "mip_gap": 0.0,
        "termination_reason": "optimal",
        "charge_kw": [1.0, 0.0, 0.0],
        "discharge_kw": [1.0, 0.0, 0.0],  # illegal simultaneous charge + discharge
        "grid_import_kw": [0.0, 2.0, 1.5],
        "grid_export_kw": [2.0, 0.0, 0.0],
        "curtailed_kw": [0.0, 0.0, 0.0],
        "soc_kwh": [4.0, 4.0, 4.0],
        "duration_ms": 1.0,
    }
    with pytest.raises(ValueError, match="simultaneous"):
        verify_s1_wire_result(bad, req)


def test_worker_bridge_s1_roundtrip_and_circuit_breaker_fallback():
    async def _run() -> None:
        scheduler = Scheduler()
        token = secrets.token_urlsafe(32)
        server = WorkerServer(scheduler, token, port=0)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            client = WorkerClient(f"http://127.0.0.1:{server.server_port}", token)
            bridge = WorkerBridge(client, failure_threshold=2, base_backoff_s=10.0)
            outcome = await bridge.async_solve_s1(_s1_request(), current_revision=lambda: "rev-1", deadline_s=10.0)
            assert outcome.source == "tier_b", outcome.reason
            assert outcome.result is not None
            assert outcome.result.status in {"optimal", "feasible", "feasible_limit"}
            assert outcome.result.objective is not None
            assert len(outcome.result.soc_kwh) == 3
            assert len(outcome.result.curtailed_kw) == 3
            assert bridge.status()["status"] == "connected"
            assert bridge.status()["requests_ok"] == 1
        finally:
            server.shutdown()
            thread.join(timeout=2.0)
            server.server_close()
            scheduler.close()

        # Worker is now offline: failures should fall back cleanly and open the circuit breaker.
        dead_client = WorkerClient("http://127.0.0.1:1", token, timeout=0.2)
        dead_bridge = WorkerBridge(dead_client, failure_threshold=2, base_backoff_s=30.0)
        r1 = await dead_bridge.async_solve_s1(_s1_request(), current_revision=lambda: "rev-1", deadline_s=1.0)
        r2 = await dead_bridge.async_solve_s1(_s1_request(), current_revision=lambda: "rev-1", deadline_s=1.0)
        r3 = await dead_bridge.async_solve_s1(_s1_request(), current_revision=lambda: "rev-1", deadline_s=1.0)
        assert r1.source == r2.source == r3.source == "fallback"
        assert dead_bridge.circuit_open
        assert r3.reason == "circuit_open"

    asyncio.run(_run())


def test_worker_bridge_wp8_s2_thermal_mpc_and_joint_roundtrips():
    async def _run() -> None:
        scheduler = Scheduler()
        token = secrets.token_urlsafe(32)
        server = WorkerServer(scheduler, token, port=0)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            client = WorkerClient(f"http://127.0.0.1:{server.server_port}", token, timeout=10.0)
            bridge = WorkerBridge(client, failure_threshold=2, base_backoff_s=10.0)

            # 1. Thermal 1R1C calibration (true R=5, C=4 -> dT/dt = 0.05*(Tout-Tin) + 0.25*Q)
            samples = [
                (20.0, 5.0, 3.0, 1.0),
                (20.0, 5.0, 0.0, 1.0),
                (19.25, 10.0, 4.0, 1.0),
                (19.7875, 0.0, 1.0, 1.0),
            ]
            cal = await bridge.async_calibrate_thermal(
                samples, current_revision=lambda: "rev-1", deadline_s=10.0,
            )
            assert cal.source == "tier_b", cal.reason
            assert cal.result is not None
            assert cal.result.samples == 4
            assert cal.result.resistance_c_per_kw > 0
            assert cal.result.capacitance_kwh_per_c > 0

            # 2. MPC backtest
            bt = await bridge.async_run_mpc_backtest(
                _s1_request(), current_revision=lambda: "rev-1", deadline_s=10.0,
            )
            assert bt.source == "tier_b", bt.reason
            assert bt.result is not None
            assert bt.result.steps == 3
            assert bt.result.savings_vs_idle >= -1e-6

            # 3. S2 thermal + battery optimization
            s1_req = _s1_request()
            s2_req = S2WireRequest(
                battery=s1_req.battery,
                building_r_k_per_kw=5.0,
                building_c_kwh_per_k=4.0,
                tank_volume_l=200.0,
                tank_r_k_per_kw=70.0,
                tank_c_kwh_per_k=0.3,
                tank_ambient_c=18.0,
                water_inlet_c=12.0,
                hp_electrical_kw=1.25,
                hp_space_cop=3.5,
                hp_water_cop=3.0,
                hp_min_runtime_min=60,
                hp_min_downtime_min=60,
                initial_soc_kwh=4.0,
                initial_indoor_c=20.5,
                initial_tank_c=50.0,
                initial_hp_mode="off",
                throughput_cost_per_kwh=0.02,
                intervals=tuple(
                    S2WireInterval(
                        electrical=row,
                        outdoor_c=5.0,
                        indoor_min_c=18.5,
                        indoor_max_c=24.0,
                        tank_min_c=38.0,
                        tank_max_c=62.0,
                    )
                    for row in s1_req.intervals
                ),
            )
            s2 = await bridge.async_solve_s2(s2_req, current_revision=lambda: "rev-1", deadline_s=10.0)
            assert s2.source == "tier_b", s2.reason
            assert s2.result is not None
            assert len(s2.result.modes) == 3

            # 4. Joint flexible load schedule
            load_settings = {
                "horizon_hours": 3,
                "step_minutes": 60,
                "objective": "cost",
                "weights": {"cost": 1, "pv": 1, "independence": 1, "peak": 1, "comfort": 1},
                "max_load_kw": "10",
                "import_limit_kw": "5",
                "export_limit_kw": "5",
                "loads": [{
                    "id": "ev_1",
                    "name": "EV Charger",
                    "rated_kw": "2.0",
                    "power_kw": "1.0",
                    "duration_minutes": 60,
                    "earliest_minute": 0,
                    "latest_minute": 180,
                    "allowed": [],
                    "forbidden": [],
                    "priority": 5,
                    "interruptible": False,
                    "min_run_minutes": 60,
                    "min_down_minutes": 0,
                    "daily_kwh": "1.0",
                }],
            }
            jl = await bridge.async_solve_joint_loads(
                JointLoadWireRequest(s1_req, load_settings),
                current_revision=lambda: "rev-1",
                deadline_s=10.0,
            )
            assert jl.source == "tier_b", jl.reason
            assert jl.result is not None
            assert jl.result.status in {"optimal", "feasible", "feasible_limit"}
            assert jl.result.runs == (("ev_1", (0,)),)
        finally:
            server.shutdown()
            thread.join(timeout=2.0)
            server.server_close()
            scheduler.close()

    asyncio.run(_run())
