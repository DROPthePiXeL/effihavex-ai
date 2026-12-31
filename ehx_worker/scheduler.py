"""Bounded in-process scheduler for the development analytics capability."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from http import HTTPStatus
from statistics import mean
from threading import Condition, Event, Thread, current_thread
from uuid import UUID
from zoneinfo import ZoneInfo

from custom_components.effihavex_ai.ehx_core.engineering import Quantity
from custom_components.effihavex_ai.ehx_core.forecast_wire import BaselineForecastInput, encode_baseline_result
from custom_components.effihavex_ai.ehx_core.forecasts import ForecastSnapshot
from custom_components.effihavex_ai.ehx_core.import_forecast import (
    REMOTE_IMPORT_FORECAST_CAPABILITY,
    RemoteImportForecastResult,
    compute_remote_import_forecast,
)
from custom_components.effihavex_ai.ehx_core.optimization_wire import (
    JOINT_LOAD_CAPABILITY,
    MPC_BACKTEST_CAPABILITY,
    S1WireRequest,
    S1WireResult,
    S2WireRequest,
    S2WireResult,
    THERMAL_CAL_CAPABILITY,
    JointLoadWireRequest,
    JointLoadWireResult,
    MpcBacktestResult,
)
from custom_components.effihavex_ai.ehx_core.tariffs import CostProjection
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval

from .digital_twin import BatteryModel
from .forecast import ForecastRequest, HistoricalPoint, issue_forecast
from .optimization import PlanningInterval, S1Problem, SolveMode, solve_s1
from .protocol import (
    API_VERSION, SCHEMA_VERSION, JobRequest, Priority, ProtocolError, format_time, utc_now,
)


class JobState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True)
class SeriesSummary:
    count: int
    minimum: float
    maximum: float
    mean: float


def summarize(values: tuple[float, ...], cancelled: Event) -> SeriesSummary | None:
    if cancelled.is_set():
        return None
    # statistics.mean uses exact intermediate sums, including for large finite values.
    return SeriesSummary(len(values), min(values), max(values), mean(values))


def _forecast(input_data: BaselineForecastInput, revision: str, cancelled: Event) -> ForecastSnapshot | None:
    if cancelled.is_set():
        return None
    unit = input_data.target.unit
    request = ForecastRequest(
        input_data.signal_id, input_data.target, input_data.issued_at, input_data.grid.intervals(),
        revision, input_data.input_revision, Quantity(input_data.default, unit),
        UTC if input_data.zone == "UTC" else ZoneInfo(input_data.zone),
        upper_bound=Quantity(input_data.upper_bound, unit) if input_data.upper_bound is not None else None,
    )
    history = []
    step = input_data.grid.step
    for observation in input_data.observations:
        if cancelled.is_set():
            return None
        history.append(HistoricalPoint(
            observation.observation_id, input_data.signal_id, TimeInterval(observation.start, observation.start + step),
            Quantity(observation.value, unit), observation.available_at, observation.source,
        ))
    return issue_forecast(request, history, model=input_data.model)


def _run_s1(request: S1WireRequest, cancelled: Event) -> S1WireResult | None:
    if cancelled.is_set():
        return None
    from decimal import Decimal

    t0 = time.perf_counter()
    bat = request.battery
    model = BatteryModel(
        bat.capacity_kwh,
        bat.max_power_kw,
        bat.max_power_kw,
        bat.charge_efficiency,
        bat.discharge_efficiency,
        bat.min_soc_kwh,
    )
    intervals = tuple(
        PlanningInterval(row.interval, row.pv_kw, row.load_kw, row.max_import_kw, row.max_export_kw)
        for row in request.intervals
    )
    pricing = CostProjection(
        intervals=tuple(row.interval for row in request.intervals),
        energy_coefficients=tuple(
            (Decimal(str(row.import_rate)), -Decimal(str(row.export_rate)))
            for row in request.intervals
        ),
        demand_rate=Decimal(0),
        fixed_charge=Decimal(0),
    )
    problem = S1Problem(
        model,
        Decimal(str(request.initial_soc_kwh)),
        intervals,
        pricing,
        throughput_cost_per_kwh=Decimal(str(request.throughput_cost_per_kwh)),
    )
    solved = solve_s1(problem, mode=SolveMode.MILP)
    if cancelled.is_set():
        return None
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if not solved.schedule:
        zeros = tuple(0.0 for _ in request.intervals)
        return S1WireResult(
            status=str(solved.status),
            objective=None,
            relaxed_bound=float(solved.relaxed_bound) if solved.relaxed_bound is not None else None,
            mip_gap=float(solved.mip_gap) if solved.mip_gap is not None else None,
            termination_reason=str(solved.status),
            charge_kw=zeros,
            discharge_kw=zeros,
            grid_import_kw=zeros,
            grid_export_kw=zeros,
            curtailed_kw=zeros,
            soc_kwh=tuple(float(request.initial_soc_kwh) for _ in request.intervals),
            duration_ms=elapsed_ms,
        )
    steps = solved.schedule
    hours = tuple(float(s.interval.duration_hours) for s in steps)
    return S1WireResult(
        status=str(solved.status),
        objective=float(solved.objective) if solved.objective is not None else None,
        relaxed_bound=float(solved.relaxed_bound) if solved.relaxed_bound is not None else None,
        mip_gap=float(solved.mip_gap) if solved.mip_gap is not None else None,
        termination_reason=str(solved.status),
        charge_kw=tuple(float(s.charge_kwh) / h for s, h in zip(steps, hours, strict=True)),
        discharge_kw=tuple(float(s.discharge_kwh) / h for s, h in zip(steps, hours, strict=True)),
        grid_import_kw=tuple(float(s.import_kwh) / h for s, h in zip(steps, hours, strict=True)),
        grid_export_kw=tuple(float(s.export_kwh) / h for s, h in zip(steps, hours, strict=True)),
        curtailed_kw=tuple(float(s.curtailed_kwh) / h for s, h in zip(steps, hours, strict=True)),
        soc_kwh=tuple(float(s.stored_kwh) for s in steps),
        duration_ms=elapsed_ms,
    )


def _calibrate_thermal_1r1c(samples: tuple[tuple[float, float, float, float], ...], cancelled: Event) -> dict[str, float] | None:
    if cancelled.is_set() or len(samples) < 3:
        return None
    # Fit dT/dt = a * (T_out - T_in) + b * Q_heat via ordinary least squares.
    s_xx = s_xy = s_yy = s_xz = s_yz = 0.0
    for idx in range(len(samples) - 1):
        t_in, t_out, q_kw, dt_h = samples[idx]
        t_next = samples[idx + 1][0]
        x = t_out - t_in
        y = q_kw
        z = (t_next - t_in) / dt_h
        s_xx += x * x
        s_xy += x * y
        s_yy += y * y
        s_xz += x * z
        s_yz += y * z
    det = s_xx * s_yy - s_xy * s_xy
    if det <= 1e-12:
        return None
    a = (s_yy * s_xz - s_xy * s_yz) / det
    b = (s_xx * s_yz - s_xy * s_xz) / det
    if a <= 0 or b <= 0:
        return None
    c_kwh_per_c = 1.0 / b
    r_c_per_kw = b / a
    return {"resistance_c_per_kw": r_c_per_kw, "capacitance_kwh_per_c": c_kwh_per_c, "samples": float(len(samples))}


def _run_s2(request: S2WireRequest, cancelled: Event) -> S2WireResult | None:
    if cancelled.is_set():
        return None
    from datetime import timedelta
    from decimal import Decimal
    from .optimization import SolverSettings
    from .optimization_s2 import PlanningIntervalS2, S2Problem, TemperatureBand, solve_s2, solve_s2_mpc
    from .scenario_s2 import HeatPumpMode, HeatPumpModel, HotWaterTank, S2State, S2System
    from .thermal import ThermalModel

    t0 = time.perf_counter()
    bat = request.battery
    system = S2System(
        BatteryModel(
            bat.capacity_kwh, bat.max_power_kw, bat.max_power_kw,
            bat.charge_efficiency, bat.discharge_efficiency, bat.min_soc_kwh,
        ),
        ThermalModel.configured(
            resistance_k_per_kw=request.building_r_k_per_kw,
            capacitance_kwh_per_k=request.building_c_kwh_per_k,
        ),
        HotWaterTank(
            request.tank_volume_l,
            ThermalModel.configured(
                resistance_k_per_kw=request.tank_r_k_per_kw,
                capacitance_kwh_per_k=request.tank_c_kwh_per_k,
            ),
        ),
        HeatPumpModel(
            request.hp_electrical_kw, request.hp_space_cop, request.hp_water_cop,
            timedelta(minutes=request.hp_min_runtime_min),
            timedelta(minutes=request.hp_min_downtime_min),
        ),
    )
    intervals = tuple(
        PlanningIntervalS2(
            PlanningInterval(
                item.electrical.interval, item.electrical.pv_kw, item.electrical.load_kw,
                item.electrical.max_import_kw, item.electrical.max_export_kw,
            ),
            item.outdoor_c, request.tank_ambient_c, request.water_inlet_c,
            TemperatureBand(item.indoor_min_c, item.indoor_max_c),
            TemperatureBand(item.tank_min_c, item.tank_max_c),
            water_draw_l=item.water_draw_l, solar_kw=item.solar_kw, internal_kw=item.internal_kw,
            heat_pump_available=item.heat_pump_available,
        )
        for item in request.intervals
    )
    pricing = CostProjection(
        intervals=tuple(item.electrical.interval for item in request.intervals),
        energy_coefficients=tuple(
            (Decimal(str(item.electrical.import_rate)), -Decimal(str(item.electrical.export_rate)))
            for item in request.intervals
        ),
        demand_rate=Decimal(0), fixed_charge=Decimal(0),
    )
    initial = S2State(
        request.intervals[0].electrical.interval.start,
        request.initial_soc_kwh, request.initial_indoor_c, request.initial_tank_c,
        HeatPumpMode(request.initial_hp_mode),
        timedelta(minutes=max(request.hp_min_runtime_min, request.hp_min_downtime_min)),
    )
    problem = S2Problem(
        system, initial, intervals, pricing,
        throughput_cost_per_kwh=Decimal(str(request.throughput_cost_per_kwh)),
    )
    settings = SolverSettings(time_limit_seconds=8.0, target_mip_gap=0.01, accepted_incumbent_gap=0.10)
    solved = (
        solve_s2_mpc(problem, window_intervals=request.rolling_mpc_window, settings=settings)
        if request.rolling_mpc_window
        else solve_s2(problem, settings=settings)
    )
    if cancelled.is_set():
        return None
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if not solved.schedule:
        n = len(request.intervals)
        return S2WireResult(
            status=str(solved.status), objective=None, absolute_gap=None,
            mip_gap=float(solved.mip_gap) if solved.mip_gap is not None else None,
            termination_reason=str(solved.termination_reason or solved.status),
            modes=tuple("off" for _ in range(n)),
            indoor_c=tuple(float(request.initial_indoor_c) for _ in range(n)),
            tank_c=tuple(float(request.initial_tank_c) for _ in range(n)),
            soc_kwh=tuple(float(request.initial_soc_kwh) for _ in range(n)),
            duration_ms=elapsed_ms,
        )
    return S2WireResult(
        status=str(solved.status),
        objective=float(solved.objective) if solved.objective is not None else None,
        absolute_gap=float(solved.absolute_gap) if solved.absolute_gap is not None else None,
        mip_gap=float(solved.mip_gap) if solved.mip_gap is not None else None,
        termination_reason=str(solved.termination_reason or solved.status),
        modes=tuple(step.mode.value for step in solved.schedule),
        indoor_c=tuple(float(step.indoor_temperature_c) for step in solved.schedule),
        tank_c=tuple(float(step.tank_temperature_c) for step in solved.schedule),
        soc_kwh=tuple(float(step.electrical.stored_kwh) for step in solved.schedule),
        duration_ms=elapsed_ms,
    )


def _run_mpc_backtest(request: S1WireRequest, cancelled: Event) -> MpcBacktestResult | None:
    if cancelled.is_set():
        return None
    from decimal import Decimal
    from .digital_twin import ElectricalInput, advance_electrical

    t0 = time.perf_counter()
    bat = request.battery
    model = BatteryModel(
        bat.capacity_kwh, bat.max_power_kw, bat.max_power_kw,
        bat.charge_efficiency, bat.discharge_efficiency, bat.min_soc_kwh,
    )
    idle_cost = 0.0
    sc_cost = 0.0
    stored_idle = float(request.initial_soc_kwh)
    stored_sc = float(request.initial_soc_kwh)
    for row in request.intervals:
        if cancelled.is_set():
            return None
        step_idle = advance_electrical(
            model, stored_idle,
            ElectricalInput(row.interval, row.pv_kw, row.load_kw, row.max_import_kw, row.max_export_kw),
        )
        stored_idle = step_idle.stored_kwh
        idle_cost += step_idle.grid_import_kwh * row.import_rate - step_idle.grid_export_kwh * row.export_rate

        charge_req = max(0.0, row.pv_kw - row.load_kw)
        discharge_req = max(0.0, row.load_kw - row.pv_kw)
        step_sc = advance_electrical(
            model, stored_sc,
            ElectricalInput(
                row.interval, row.pv_kw, row.load_kw, row.max_import_kw, row.max_export_kw,
                battery_charge_kw=charge_req, battery_discharge_kw=discharge_req,
            ),
        )
        stored_sc = step_sc.stored_kwh
        sc_cost += (
            step_sc.grid_import_kwh * row.import_rate
            - step_sc.grid_export_kwh * row.export_rate
            + (step_sc.charge_kwh + step_sc.discharge_kwh) * request.throughput_cost_per_kwh
        )
    s1_res = _run_s1(request, cancelled)
    if s1_res is None:
        return None
    mpc_cost = s1_res.objective if s1_res.objective is not None else sc_cost
    return MpcBacktestResult(
        steps=len(request.intervals),
        idle_cost=idle_cost,
        self_consumption_cost=sc_cost,
        mpc_cost=mpc_cost,
        savings_vs_idle=idle_cost - mpc_cost,
        savings_vs_self_consumption=sc_cost - mpc_cost,
        duration_ms=(time.perf_counter() - t0) * 1000.0,
    )


def _run_joint_loads(request: JointLoadWireRequest, cancelled: Event) -> JointLoadWireResult | None:
    if cancelled.is_set():
        return None
    from decimal import Decimal
    from .joint_dispatch import solve_joint

    t0 = time.perf_counter()
    s1 = request.s1_request
    bat = s1.battery
    problem = S1Problem(
        BatteryModel(
            bat.capacity_kwh, bat.max_power_kw, bat.max_power_kw,
            bat.charge_efficiency, bat.discharge_efficiency, bat.min_soc_kwh,
        ),
        Decimal(str(s1.initial_soc_kwh)),
        tuple(
            PlanningInterval(row.interval, row.pv_kw, row.load_kw, row.max_import_kw, row.max_export_kw)
            for row in s1.intervals
        ),
        CostProjection(
            intervals=tuple(row.interval for row in s1.intervals),
            energy_coefficients=tuple(
                (Decimal(str(row.import_rate)), -Decimal(str(row.export_rate)))
                for row in s1.intervals
            ),
            demand_rate=Decimal(0), fixed_charge=Decimal(0),
        ),
        throughput_cost_per_kwh=Decimal(str(s1.throughput_cost_per_kwh)),
    )
    plan = solve_joint(problem, request.load_settings)
    if cancelled.is_set():
        return None
    return JointLoadWireResult(
        status=str(plan.status),
        objective=float(plan.objective) if plan.objective is not None else None,
        mip_gap=float(plan.mip_gap) if plan.mip_gap is not None else None,
        runs=plan.runs,
        duration_ms=(time.perf_counter() - t0) * 1000.0,
    )


@dataclass(slots=True)
class _Job:
    request: JobRequest
    deadline: float
    cancelled: Event
    state: JobState = JobState.QUEUED
    result: SeriesSummary | ForecastSnapshot | S1WireResult | S2WireResult | MpcBacktestResult | JointLoadWireResult | RemoteImportForecastResult | dict[str, float] | None = None

    def snapshot(self) -> dict[str, object]:
        response: dict[str, object] = {
            "api_version": API_VERSION,
            "schema_version": SCHEMA_VERSION,
            "request_id": str(self.request.request_id),
            "config_revision": self.request.config_revision,
            "expires_at": format_time(self.request.expires_at),
            "state": self.state.value,
        }
        snapshot_id = self.request.dataset_snapshot_id
        if snapshot_id is not None:
            response["dataset_snapshot_id"] = snapshot_id
        if isinstance(self.result, SeriesSummary):
            response["result"] = {
                "count": self.result.count,
                "minimum": self.result.minimum,
                "maximum": self.result.maximum,
                "mean": self.result.mean,
            }
        elif isinstance(self.result, ForecastSnapshot):
            response["result"] = encode_baseline_result(self.result)
        elif isinstance(self.result, S1WireResult):
            response["result"] = self.result.to_wire()
        elif isinstance(self.result, (S2WireResult, MpcBacktestResult, JointLoadWireResult, RemoteImportForecastResult)):
            response["result"] = self.result.to_wire()
        elif isinstance(self.result, dict):
            response["result"] = dict(self.result)
        if self.state is JobState.FAILED:
            response["error"] = {"code": "job_failed", "message": "Analytics could not finish."}
        return response


class Scheduler:
    """Run independent jobs in a bounded pool and retain a bounded replay window."""

    def __init__(
        self,
        *,
        queue_capacity: int = 8,
        history_capacity: int = 128,
        worker_count: int = 1,
        runner: Callable[[tuple[float, ...], Event], SeriesSummary | None] = summarize,
        clock: Callable[[], datetime] = utc_now,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if not 1 <= queue_capacity < history_capacity <= 1024:
            raise ValueError("Require 1 <= queue capacity < history capacity <= 1024.")
        if type(worker_count) is not int or not 1 <= worker_count <= history_capacity - queue_capacity:
            raise ValueError("Workers must be positive and fit beside the queue in retained history.")
        self._queue_capacity = queue_capacity
        self._history_capacity = history_capacity
        self._worker_count = worker_count
        self._runner = runner
        self._clock = clock
        self._latest_utc = clock()
        self._monotonic = monotonic
        self._jobs: dict[UUID, _Job] = {}
        self._current: deque[UUID] = deque()
        self._background: deque[UUID] = deque()
        self._running: dict[int, _Job] = {}
        self._condition = Condition()
        self._closed = False
        self._threads: list[Thread] = []
        try:
            for index in range(worker_count):
                thread = Thread(target=self._serve, args=(index,), name=f"ehx-analytics-{index + 1}", daemon=True)
                thread.start()
                self._threads.append(thread)
        except RuntimeError:
            self.close()
            raise

    def submit(self, request: JobRequest) -> dict[str, object]:
        with self._condition:
            now = self._observed_utc()
            tick = self._monotonic()
            self._prune(now, tick)
            remaining = request.remaining_seconds(now)
            if self._closed:
                raise ProtocolError(
                    HTTPStatus.SERVICE_UNAVAILABLE, "worker_closed", "The worker is shutting down."
                )
            previous = self._jobs.get(request.request_id)
            if previous is not None:
                if previous.request != request:
                    raise ProtocolError(
                        HTTPStatus.CONFLICT, "duplicate_request", "This request ID is already in use."
                    )
                if self._expired(previous, now, tick):
                    raise ProtocolError(HTTPStatus.GONE, "request_expired", "The request has expired.")
                return previous.snapshot()
            if self._queue_depth >= self._queue_capacity or len(self._jobs) >= self._history_capacity:
                raise ProtocolError(
                    HTTPStatus.SERVICE_UNAVAILABLE, "queue_full", "The worker has reached capacity."
                )
            job = _Job(request, tick + remaining, Event())
            self._jobs[request.request_id] = job
            self._queue(request.priority).append(request.request_id)
            self._condition.notify()
            return job.snapshot()

    def status(
        self, request_id: UUID, *, cancel: bool = False, dataset_scope: bool | None = None,
    ) -> dict[str, object]:
        with self._condition:
            now = self._observed_utc()
            tick = self._monotonic()
            self._prune(now, tick)
            job = self._jobs.get(request_id)
            if job is None or (
                dataset_scope is not None
                and (job.request.dataset_snapshot_id is not None) != dataset_scope
            ):
                raise ProtocolError(HTTPStatus.NOT_FOUND, "job_missing", "The job is unavailable.")
            if self._expired(job, now, tick):
                raise ProtocolError(HTTPStatus.GONE, "request_expired", "The request has expired.")
            if cancel and job.state in (JobState.QUEUED, JobState.RUNNING):
                if job.state is JobState.QUEUED:
                    self._queue(job.request.priority).remove(request_id)
                job.cancelled.set()
                job.state = JobState.CANCELLED
            return job.snapshot()

    def resources(self) -> dict[str, object]:
        with self._condition:
            self._prune(self._observed_utc(), self._monotonic())
            live = sum(thread.is_alive() for thread in self._threads)
            return {
                "queue_depth": self._queue_depth,
                "queue_capacity": self._queue_capacity,
                "running_jobs": len(self._running),
                "compute_threads": self._worker_count,
                "worker_capacity": self._worker_count,
                "live_workers": live,
                "retained_jobs": len(self._jobs),
                "history_capacity": self._history_capacity,
                "scheduler_available": not self._closed and live > 0,
            }

    def close(self) -> None:
        with self._condition:
            self._closed = True
            for job in self._jobs.values():
                if job.state in (JobState.QUEUED, JobState.RUNNING):
                    job.cancelled.set()
                    job.state = JobState.CANCELLED
            self._current.clear()
            self._background.clear()
            self._condition.notify_all()
        deadline = time.monotonic() + 2.0
        for thread in self._threads:
            if thread is not current_thread():
                thread.join(timeout=max(0.0, deadline - time.monotonic()))

    @property
    def _queue_depth(self) -> int:
        return len(self._current) + len(self._background)

    def _queue(self, priority: Priority) -> deque[UUID]:
        return self._current if priority is Priority.CURRENT else self._background

    def _observed_utc(self) -> datetime:
        # A wall clock rollback must not make an expired snapshot admissible again.
        self._latest_utc = max(self._latest_utc, self._clock())
        return self._latest_utc

    @staticmethod
    def _expired(job: _Job, now: datetime, tick: float) -> bool:
        return tick >= job.deadline or now >= job.request.expires_at

    def _prune(self, now: datetime, tick: float) -> None:
        for request_id, job in tuple(self._jobs.items()):
            if self._expired(job, now, tick):
                if job.state is JobState.QUEUED:
                    self._queue(job.request.priority).remove(request_id)
                job.cancelled.set()
                job.state = JobState.EXPIRED
                job.result = None
                # Keep the replay record until both clocks pass the deadline.
                if tick >= job.deadline and now >= job.request.expires_at:
                    del self._jobs[request_id]

    def _serve(self, worker_index: int) -> None:
        while True:
            with self._condition:
                self._condition.wait_for(lambda: self._closed or self._queue_depth > 0)
                if self._closed:
                    return
                self._prune(self._observed_utc(), self._monotonic())
                if self._queue_depth == 0:
                    continue
                request_id = (self._current or self._background).popleft()
                job = self._jobs[request_id]
                job.state = JobState.RUNNING
                self._running[worker_index] = job
            result = None
            try:
                if job.request.forecast is not None:
                    result = _forecast(job.request.forecast, job.request.config_revision, job.cancelled)
                elif job.request.capability == MPC_BACKTEST_CAPABILITY and job.request.s1_request is not None:
                    result = _run_mpc_backtest(job.request.s1_request, job.cancelled)
                elif job.request.s1_request is not None:
                    result = _run_s1(job.request.s1_request, job.cancelled)
                elif job.request.s2_request is not None:
                    result = _run_s2(job.request.s2_request, job.cancelled)
                elif job.request.capability == JOINT_LOAD_CAPABILITY and job.request.joint_request is not None:
                    result = _run_joint_loads(job.request.joint_request, job.cancelled)
                elif job.request.capability == REMOTE_IMPORT_FORECAST_CAPABILITY and job.request.remote_import_forecast is not None:
                    result = compute_remote_import_forecast(job.request.remote_import_forecast, job.cancelled)
                elif job.request.capability == THERMAL_CAL_CAPABILITY and job.request.thermal_samples is not None:
                    result = _calibrate_thermal_1r1c(job.request.thermal_samples, job.cancelled)
                else:
                    result = self._runner(job.request.values, job.cancelled)
            except Exception:
                # The protocol reports failure without exposing exception contents.
                result = None
            finally:
                with self._condition:
                    if job.state is JobState.RUNNING:
                        if self._expired(job, self._observed_utc(), self._monotonic()):
                            job.state = JobState.EXPIRED
                        elif result is None:
                            job.state = JobState.FAILED
                        else:
                            job.result = result
                            job.state = JobState.SUCCEEDED
                    del self._running[worker_index]
