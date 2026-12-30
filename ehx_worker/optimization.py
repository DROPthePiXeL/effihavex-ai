"""Single-AC-bus S1 planning with optional SciPy HiGHS and independent validation."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal, localcontext
from enum import StrEnum
import importlib.util
import json
from math import isclose, isfinite
import os
from pathlib import Path
import subprocess
import sys
from typing import Protocol
import warnings

from custom_components.effihavex_ai.ehx_core.engineering import finite_decimal
from custom_components.effihavex_ai.ehx_core.tariffs import CostProjection, GridEnergy
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval

from .digital_twin import BatteryModel

MAX_INTERVALS = 2016
ENERGY_ABS_TOL = 1e-7
ENERGY_REL_TOL = 1e-9
ElectricalColumns = tuple[int, int, int, int, int, int]
_MAX_SOLVER_INPUT_BYTES = 8 * 1024 * 1024
_MAX_SOLVER_OUTPUT_BYTES = 1024 * 1024
_SOLVER_BOOTSTRAP = (
    "import sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "from ehx_worker.optimization import _isolated_main\n"
    "_isolated_main()\n"
)


def _number(value: float | Decimal, name: str, *, nonnegative: bool = True) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number")
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"{name} must be a finite number") from error
    if not isfinite(numeric) or (nonnegative and numeric < 0):
        raise ValueError(f"{name} is outside its numeric bounds")
    return numeric


@dataclass(frozen=True, slots=True)
class PlanningInterval:
    interval: TimeInterval
    pv_kw: float
    load_kw: float
    import_limit_kw: float
    export_limit_kw: float
    bms_charge_limit_kw: float | None = None
    bms_discharge_limit_kw: float | None = None
    curtailment_allowed: bool = True

    def __post_init__(self) -> None:
        for name in ("pv_kw", "load_kw", "import_limit_kw", "export_limit_kw"):
            object.__setattr__(self, name, _number(getattr(self, name), name))
        for name in ("bms_charge_limit_kw", "bms_discharge_limit_kw"):
            if (value := getattr(self, name)) is not None:
                object.__setattr__(self, name, _number(value, name))
        if type(self.curtailment_allowed) is not bool:
            raise ValueError("curtailment_allowed must be a boolean")


@dataclass(frozen=True, slots=True)
class S1Problem:
    battery: BatteryModel
    initial_kwh: float
    intervals: tuple[PlanningInterval, ...]
    pricing: CostProjection
    terminal_min_kwh: float | None = None
    throughput_cost_per_kwh: Decimal = Decimal(0)

    def __post_init__(self) -> None:
        intervals = tuple(self.intervals)
        if not 1 <= len(intervals) <= MAX_INTERVALS:
            raise ValueError("invalid number of planning intervals")
        timeline = tuple(point.interval for point in intervals)
        if timeline != self.pricing.intervals or len(self.pricing.energy_coefficients) != len(intervals):
            raise ValueError("cost projection must price every planning interval")
        if any(a.end != b.start for a, b in zip(timeline, timeline[1:])):
            raise ValueError("planning intervals must be consecutive")
        initial = _number(self.initial_kwh, "initial_kwh")
        terminal = (
            initial if self.terminal_min_kwh is None
            else _number(self.terminal_min_kwh, "terminal_min_kwh")
        )
        for state in (initial, terminal):
            if not self.battery.reserve_kwh <= state <= self.battery.capacity_kwh:
                raise ValueError("initial and terminal energy must be within battery limits")
        throughput = finite_decimal(self.throughput_cost_per_kwh)
        _number(throughput, "throughput_cost_per_kwh")
        _number(self.pricing.demand_rate, "demand_rate")
        _number(self.pricing.fixed_charge, "fixed_charge")
        _number(self.pricing.peak_floor_kw, "peak_floor_kw")
        for import_rate, export_coefficient in self.pricing.energy_coefficients:
            _number(import_rate, "import rate", nonnegative=False)
            _number(export_coefficient, "export coefficient", nonnegative=False)
        object.__setattr__(self, "intervals", intervals)
        object.__setattr__(self, "initial_kwh", initial)
        object.__setattr__(self, "terminal_min_kwh", terminal)
        object.__setattr__(self, "throughput_cost_per_kwh", throughput)


class SolveMode(StrEnum):
    MILP = "milp"
    LP_RELAXATION = "lp_relaxation"


class SolveStatus(StrEnum):
    OPTIMAL = "optimal"
    FEASIBLE_LIMIT = "feasible_limit"
    RELAXATION_ONLY = "relaxation_only"
    INFEASIBLE = "infeasible"
    UNBOUNDED = "unbounded"
    LIMIT_REACHED = "limit_reached"
    INVALID_SOLUTION = "invalid_solution"
    SOLVER_UNAVAILABLE = "solver_unavailable"
    SOLVER_ERROR = "solver_error"


@dataclass(frozen=True, slots=True)
class SolverSettings:
    time_limit_seconds: float = 10.0
    target_mip_gap: float = 0.01
    accepted_incumbent_gap: float | None = None

    def __post_init__(self) -> None:
        limit = _number(self.time_limit_seconds, "time_limit_seconds")
        target = _number(self.target_mip_gap, "target_mip_gap")
        if limit <= 0 or target > 1:
            raise ValueError("time limit must be positive and MIP gap in [0, 1]")
        object.__setattr__(self, "time_limit_seconds", limit)
        object.__setattr__(self, "target_mip_gap", target)
        if self.accepted_incumbent_gap is not None:
            gap = _number(self.accepted_incumbent_gap, "accepted_incumbent_gap")
            if gap > 1:
                raise ValueError("accepted_incumbent_gap must be in [0, 1]")
            object.__setattr__(self, "accepted_incumbent_gap", gap)


@dataclass(frozen=True, slots=True)
class ScheduledInterval:
    interval: TimeInterval
    import_kwh: float
    export_kwh: float
    charge_kwh: float
    discharge_kwh: float
    curtailed_kwh: float
    stored_kwh: float


@dataclass(frozen=True, slots=True)
class ScheduleViolation:
    interval_index: int | None
    code: str


@dataclass(frozen=True, slots=True)
class OptimizationResult:
    status: SolveStatus
    schedule: tuple[ScheduledInterval, ...] = ()
    tariff_cost: Decimal | None = None
    throughput_cost: Decimal | None = None
    objective: Decimal | None = None
    relaxed_bound: Decimal | None = None
    mip_gap: float | None = None
    violations: tuple[ScheduleViolation, ...] = ()


def _battery_limits(point: PlanningInterval, battery: BatteryModel) -> tuple[float, float]:
    charge, discharge = float(battery.charge_limit_kw), float(battery.discharge_limit_kw)
    if point.bms_charge_limit_kw is not None:
        charge = min(charge, point.bms_charge_limit_kw)
    if point.bms_discharge_limit_kw is not None:
        discharge = min(discharge, point.bms_discharge_limit_kw)
    return charge, discharge


def _close(left: float, right: float, *, abs_tol: float = ENERGY_ABS_TOL) -> bool:
    return isfinite(left) and isfinite(right) and isclose(
        left, right, rel_tol=ENERGY_REL_TOL, abs_tol=abs_tol,
    )


def _flow_tolerance(hours: float) -> float:
    # Keep a nearly zero energy tolerance from admitting large power on a short interval.
    return ENERGY_ABS_TOL * min(1.0, hours)


def validate_schedule(
    problem: S1Problem, schedule: tuple[ScheduledInterval, ...]
) -> tuple[ScheduleViolation, ...]:
    """Recompute conservation and physical constraints outside the solver formulation."""
    return _validate_schedule(problem, schedule, exclusive=True)


def _validate_schedule(
    problem: S1Problem, schedule: tuple[ScheduledInterval, ...], *, exclusive: bool
) -> tuple[ScheduleViolation, ...]:
    if len(schedule) != len(problem.intervals):
        return (ScheduleViolation(None, "interval_count"),)
    battery = problem.battery
    previous_kwh = problem.initial_kwh
    violations: list[ScheduleViolation] = []
    for index, (point, step) in enumerate(zip(problem.intervals, schedule, strict=True)):
        if step.interval != point.interval:
            violations.append(ScheduleViolation(index, "interval_mismatch"))
        values = (
            step.import_kwh, step.export_kwh, step.charge_kwh, step.discharge_kwh,
            step.curtailed_kwh, step.stored_kwh,
        )
        if any(isinstance(value, bool) or not isfinite(value) for value in values):
            violations.append(ScheduleViolation(index, "nonfinite"))
            return tuple(violations)
        hours = float(point.interval.duration_hours)
        flow_tolerance = _flow_tolerance(hours)
        charge, discharge = _battery_limits(point, battery)
        bounds = (
            ("import_limit", step.import_kwh, point.import_limit_kw * hours),
            ("export_limit", step.export_kwh, point.export_limit_kw * hours),
            ("charge_limit", step.charge_kwh, charge * hours),
            ("discharge_limit", step.discharge_kwh, discharge * hours),
            ("pv_curtailment", step.curtailed_kwh, point.pv_kw * hours if point.curtailment_allowed else 0.0),
        )
        for code, value, upper in bounds:
            if value < -flow_tolerance or (value > upper and not _close(value, upper, abs_tol=flow_tolerance)):
                violations.append(ScheduleViolation(index, code))
        if (
            step.stored_kwh < battery.reserve_kwh and not _close(step.stored_kwh, battery.reserve_kwh)
            or step.stored_kwh > battery.capacity_kwh and not _close(step.stored_kwh, battery.capacity_kwh)
        ):
            violations.append(ScheduleViolation(index, "battery_bounds"))
        if exclusive and min(step.import_kwh, step.export_kwh) > flow_tolerance:
            violations.append(ScheduleViolation(index, "grid_directions"))
        if exclusive and min(step.charge_kwh, step.discharge_kwh) > flow_tolerance:
            violations.append(ScheduleViolation(index, "battery_directions"))
        supplied = point.pv_kw * hours + step.import_kwh + step.discharge_kwh
        consumed = point.load_kw * hours + step.export_kwh + step.charge_kwh + step.curtailed_kwh
        if not _close(supplied, consumed, abs_tol=flow_tolerance):
            violations.append(ScheduleViolation(index, "ac_balance"))
        calculated_kwh = previous_kwh + step.charge_kwh * float(battery.charge_efficiency)
        calculated_kwh -= step.discharge_kwh / float(battery.discharge_efficiency)
        if not _close(calculated_kwh, step.stored_kwh):
            violations.append(ScheduleViolation(index, "battery_transition"))
        if (
            calculated_kwh < battery.reserve_kwh and not _close(calculated_kwh, battery.reserve_kwh)
            or calculated_kwh > battery.capacity_kwh and not _close(calculated_kwh, battery.capacity_kwh)
        ):
            violations.append(ScheduleViolation(index, "recomputed_battery_bounds"))
        # Chain the independent trajectory instead of trusting reported state each interval.
        previous_kwh = calculated_kwh
    terminal = problem.terminal_min_kwh
    assert terminal is not None
    if previous_kwh < terminal and not _close(previous_kwh, terminal):
        violations.append(ScheduleViolation(len(schedule) - 1, "terminal_reserve"))
    return tuple(violations)


@dataclass(frozen=True, slots=True)
class LinearConstraintRow:
    terms: tuple[tuple[int, float], ...]
    lower: float | None
    upper: float | None


@dataclass(slots=True)
class LinearProgram:
    """Finite column bounds, sparse rows, and integrality for a solver adapter."""

    cost: list[float] = field(default_factory=list)
    lower: list[float] = field(default_factory=list)
    upper: list[float] = field(default_factory=list)
    integrality: list[int] = field(default_factory=list)
    constraints: list[LinearConstraintRow] = field(default_factory=list)

    def column(
        self, *, upper: float, lower: float = 0, cost: float = 0, integer: bool = False
    ) -> int:
        lower = _number(lower, "variable lower bound", nonnegative=False)
        upper = _number(upper, "variable upper bound", nonnegative=False)
        if lower > upper:
            raise ValueError("variable lower bound must not exceed its upper bound")
        index = len(self.cost)
        self.cost.append(_number(cost, "objective coefficient", nonnegative=False))
        self.lower.append(lower)
        self.upper.append(upper)
        self.integrality.append(int(integer))
        return index

    def row(
        self, terms: dict[int, float], *, lower: float | None = None, upper: float | None = None
    ) -> None:
        coefficients = tuple(
            (index, _number(value, "constraint coefficient", nonnegative=False))
            for index, value in terms.items()
        )
        self.constraints.append(LinearConstraintRow(coefficients, lower, upper))


@dataclass(frozen=True, slots=True)
class SolverOutput:
    status: SolveStatus
    values: tuple[float, ...] | None = None
    objective: float | None = None
    mip_gap: float | None = None


class Solver(Protocol):
    def solve(self, program: LinearProgram, mode: SolveMode, settings: SolverSettings) -> SolverOutput: ...


def _formulate(
    problem: S1Problem,
    mode: SolveMode,
    *,
    program: LinearProgram | None = None,
    additional_demand: tuple[tuple[int, float], ...] | None = None,
    flexible_demand: tuple[dict[int, float], ...] | None = None,
    eliminate_dominated_grid_pairs: bool = False,
    eliminate_dominated_battery_pairs: bool = False,
) -> tuple[LinearProgram, tuple[ElectricalColumns, ...]]:
    if program is None:
        program = LinearProgram()
    if additional_demand is not None and len(additional_demand) != len(problem.intervals):
        raise ValueError("additional electrical demand must match the planning horizon")
    if flexible_demand is not None and len(flexible_demand) != len(problem.intervals):
        raise ValueError("flexible demand must match the planning horizon")
    peak_floor = float(problem.pricing.peak_floor_kw)
    peak = program.column(
        lower=peak_floor,
        upper=max(peak_floor, max(point.import_limit_kw for point in problem.intervals)),
        cost=float(problem.pricing.demand_rate),
    )
    battery = problem.battery
    throughput = float(problem.throughput_cost_per_kwh)
    previous: int | None = None
    columns = []
    for index, (point, (import_rate, export_coefficient)) in enumerate(
        zip(problem.intervals, problem.pricing.energy_coefficients, strict=True)
    ):
        hours = float(point.interval.duration_hours)
        import_limit, export_limit = point.import_limit_kw * hours, point.export_limit_kw * hours
        bms_charge, bms_discharge = _battery_limits(point, battery)
        charge_limit, discharge_limit = bms_charge * hours, bms_discharge * hours
        imp = program.column(upper=import_limit, cost=float(import_rate))
        exp = program.column(upper=export_limit, cost=float(export_coefficient))
        charge = program.column(upper=charge_limit, cost=throughput)
        discharge = program.column(upper=discharge_limit, cost=throughput)
        curtailed = program.column(upper=point.pv_kw * hours if point.curtailment_allowed else 0)
        reserve = problem.terminal_min_kwh if index == len(problem.intervals) - 1 else battery.reserve_kwh
        assert reserve is not None
        state = program.column(lower=reserve, upper=battery.capacity_kwh)
        columns.append((imp, exp, charge, discharge, curtailed, state))
        required = _number((point.load_kw - point.pv_kw) * hours, "net demand", nonnegative=False)
        bus_balance = {imp: 1, exp: -1, charge: -1, discharge: 1, curtailed: -1}
        if additional_demand is not None:
            column, coefficient = additional_demand[index]
            bus_balance[column] = -coefficient
        if flexible_demand is not None:
            for column, energy in flexible_demand[index].items():
                bus_balance[column] = -energy
        program.row(bus_balance, lower=required, upper=required)
        transition = {
            state: 1, charge: -float(battery.charge_efficiency), discharge: 1 / float(battery.discharge_efficiency),
        }
        prior = problem.initial_kwh
        if previous is not None:
            transition[previous] = -1
            prior = 0.0
        program.row(transition, lower=prior, upper=prior)
        program.row({imp: 1, peak: -hours}, upper=0)
        if mode is SolveMode.MILP:
            # A strictly positive rate spread makes simultaneous grid flows dominated.
            # Netting both directions retains balance and can only reduce the demand peak.
            if not eliminate_dominated_grid_pairs or import_rate + export_coefficient <= 0:
                grid_direction = program.column(upper=1, integer=True)
                program.row({imp: 1, grid_direction: -import_limit}, upper=0)
                program.row({exp: 1, grid_direction: export_limit}, upper=export_limit)
            round_trip_lossy = float(battery.charge_efficiency) * float(battery.discharge_efficiency) < 1.0
            battery_dominated = (
                eliminate_dominated_battery_pairs
                and point.curtailment_allowed
                and import_rate >= 0
                and export_coefficient <= 0
                and (throughput > 0 or (import_rate > 0 and round_trip_lossy))
            )
            if not battery_dominated:
                battery_direction = program.column(upper=1, integer=True)
                program.row({charge: 1, battery_direction: -charge_limit}, upper=0)
                program.row({discharge: 1, battery_direction: discharge_limit}, upper=discharge_limit)
            charge_headroom = {charge: float(battery.charge_efficiency)}
            discharge_headroom = {discharge: 1 / float(battery.discharge_efficiency)}
            if previous is None:
                program.row(charge_headroom, upper=battery.capacity_kwh - problem.initial_kwh)
                program.row(discharge_headroom, upper=problem.initial_kwh - battery.reserve_kwh)
            else:
                charge_headroom[previous] = 1.0
                discharge_headroom[previous] = -1.0
                program.row(charge_headroom, upper=battery.capacity_kwh)
                program.row(discharge_headroom, upper=-float(battery.reserve_kwh))
        previous = state
    return program, tuple(columns)


class ScipyHighsSolver:
    """Lazy SciPy adapter. The time limit is enforced by HiGHS."""

    def __init__(self, *, single_thread: bool = False) -> None:
        self._single_thread = single_thread

    def solve(self, program: LinearProgram, mode: SolveMode, settings: SolverSettings) -> SolverOutput:
        try:
            import numpy as np
            from scipy.optimize import Bounds, LinearConstraint, linprog, milp
            from scipy.sparse import csc_matrix, vstack
        except ImportError:
            return SolverOutput(SolveStatus.SOLVER_UNAVAILABLE)
        row_indices, column_indices, entries = [], [], []
        lowers, uppers = [], []
        for index, row in enumerate(program.constraints):
            lowers.append(-np.inf if row.lower is None else row.lower)
            uppers.append(np.inf if row.upper is None else row.upper)
            for column, coefficient in row.terms:
                row_indices.append(index)
                column_indices.append(column)
                entries.append(coefficient)
        matrix = csc_matrix(
            (entries, (row_indices, column_indices)),
            shape=(len(program.constraints), len(program.cost)),
        )
        lower = np.asarray(lowers)
        upper = np.asarray(uppers)
        options = {"time_limit": settings.time_limit_seconds}
        if self._single_thread:
            options.update(threads=1, random_seed=0)
        if mode is SolveMode.MILP:
            result = milp(
                program.cost, integrality=program.integrality, bounds=Bounds(program.lower, program.upper),
                constraints=LinearConstraint(matrix, lower, upper),
                options={**options, "mip_rel_gap": settings.target_mip_gap},
            )
        else:
            equal = lower == upper
            le_mask = ~equal & np.isfinite(upper)
            ge_mask = ~equal & np.isfinite(lower)
            result = linprog(
                program.cost, A_eq=matrix[equal, :], b_eq=upper[equal],
                A_ub=vstack((matrix[le_mask, :], -matrix[ge_mask, :]), format="csc"),
                b_ub=np.concatenate((upper[le_mask], -lower[ge_mask])),
                bounds=list(zip(program.lower, program.upper, strict=True)),
                method="highs", options=options,
            )
        status = {
            0: SolveStatus.OPTIMAL, 1: SolveStatus.LIMIT_REACHED, 2: SolveStatus.INFEASIBLE,
            3: SolveStatus.UNBOUNDED,
        }.get(result.status, SolveStatus.SOLVER_ERROR)
        vector = tuple(float(value) for value in result.x) if result.x is not None else None
        gap = getattr(result, "mip_gap", None)
        objective = result.fun
        return SolverOutput(
            status, vector if vector is not None and all(isfinite(value) for value in vector) else None,
            float(objective) if objective is not None and isfinite(objective) else None,
            float(gap) if gap is not None and isfinite(gap) else None,
        )


class IsolatedHighsSolver:
    """Run each model in a single-threaded, killable child with a wall-clock budget."""

    def __init__(self, *, startup_grace_seconds: float = 5.0) -> None:
        self._grace = _number(startup_grace_seconds, "startup_grace_seconds")

    def solve(self, program: LinearProgram, mode: SolveMode, settings: SolverSettings) -> SolverOutput:
        if importlib.util.find_spec("scipy") is None:
            return SolverOutput(SolveStatus.SOLVER_UNAVAILABLE)
        body = json.dumps(
            {"program": asdict(program), "mode": mode, "settings": asdict(settings)}, allow_nan=False,
        ).encode("utf-8")
        if len(body) > _MAX_SOLVER_INPUT_BYTES:
            return SolverOutput(SolveStatus.SOLVER_ERROR)
        environment = {
            key: value for key, value in os.environ.items()
            if key.upper() in {"SYSTEMROOT", "WINDIR", "TMP", "TEMP", "TMPDIR"}
        }
        environment.update(
            OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1",
            BLIS_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="1",
        )
        try:
            child = subprocess.run(
                [
                    sys.executable, "-I", "-B", "-c", _SOLVER_BOOTSTRAP,
                    str(Path(__file__).resolve().parents[1]),
                ],
                input=body, capture_output=True, env=environment,
                timeout=settings.time_limit_seconds + self._grace,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except subprocess.TimeoutExpired:
            # subprocess.run kills the child and waits for it before raising.
            return SolverOutput(SolveStatus.LIMIT_REACHED)
        except OSError:
            return SolverOutput(SolveStatus.SOLVER_ERROR)
        if child.returncode != 0 or len(child.stdout) > _MAX_SOLVER_OUTPUT_BYTES:
            return SolverOutput(SolveStatus.SOLVER_ERROR)
        try:
            answer = json.loads(child.stdout)
            vector = answer["values"]
            return SolverOutput(
                SolveStatus(answer["status"]), tuple(vector) if vector is not None else None,
                answer["objective"], answer["mip_gap"],
            )
        except (KeyError, TypeError, ValueError):
            return SolverOutput(SolveStatus.SOLVER_ERROR)


def _isolated_main() -> None:
    raw = sys.stdin.buffer.read(_MAX_SOLVER_INPUT_BYTES + 1)
    if len(raw) > _MAX_SOLVER_INPUT_BYTES:
        raise ValueError("solver input exceeds the local process limit")
    request = json.loads(raw)
    model = request["program"]
    model["constraints"] = [
        LinearConstraintRow(tuple(map(tuple, row["terms"])), row["lower"], row["upper"])
        for row in model["constraints"]
    ]
    with warnings.catch_warnings():
        # SciPy 1.18 reports these HiGHS-specific settings before passing them through.
        warnings.filterwarnings("ignore", message=r"Unrecognized options detected:.*HiGHS verbatim\.")
        output = ScipyHighsSolver(single_thread=True).solve(
            LinearProgram(**model), SolveMode(request["mode"]), SolverSettings(**request["settings"]),
        )
    sys.stdout.write(json.dumps(asdict(output), allow_nan=False))


def _normalize_step(
    interval: TimeInterval, values: tuple[float, ...]
) -> ScheduledInterval:
    tolerance = _flow_tolerance(float(interval.duration_hours))
    flows = tuple(0.0 if abs(value) <= tolerance else value for value in values[:-1])
    return ScheduledInterval(interval, *flows, values[-1])


def _reported_objective(output: SolverOutput) -> Decimal | None:
    if output.objective is None or isinstance(output.objective, bool) or not isfinite(output.objective):
        return None
    return Decimal(str(output.objective))


def _evaluated_objective(
    problem: S1Problem, schedule: tuple[ScheduledInterval, ...]
) -> tuple[Decimal, Decimal, Decimal]:
    with localcontext(prec=50):
        energy = tuple(
            GridEnergy(step.interval, Decimal(str(step.import_kwh)), Decimal(str(step.export_kwh)))
            for step in schedule
        )
        tariff_cost = problem.pricing.evaluate(energy)
        throughput = sum(
            (Decimal(str(step.charge_kwh)) + Decimal(str(step.discharge_kwh)) for step in schedule),
            start=Decimal(0),
        )
        throughput_cost = throughput * problem.throughput_cost_per_kwh
        return tariff_cost, throughput_cost, tariff_cost + throughput_cost


def _solve_columns(
    program: LinearProgram, mode: SolveMode, settings: SolverSettings, solver: Solver | None
) -> SolverOutput:
    adapter = IsolatedHighsSolver() if solver is None else solver
    try:
        output = adapter.solve(program, mode, settings)
        status = SolveStatus(output.status)
    except (ArithmeticError, RuntimeError, TypeError, ValueError):
        return SolverOutput(SolveStatus.SOLVER_ERROR)
    if status not in (SolveStatus.OPTIMAL, SolveStatus.LIMIT_REACHED):
        return SolverOutput(status)
    if mode is SolveMode.LP_RELAXATION and status is SolveStatus.LIMIT_REACHED:
        return SolverOutput(SolveStatus.LIMIT_REACHED)
    reported = _reported_objective(output)
    gap = output.mip_gap
    valid_gap = gap is not None and not isinstance(gap, bool) and isfinite(gap) and gap >= 0
    if status is SolveStatus.LIMIT_REACHED and (
        settings.accepted_incumbent_gap is None or not valid_gap or gap > settings.accepted_incumbent_gap
        or output.values is None or reported is None
    ):
        return SolverOutput(SolveStatus.LIMIT_REACHED, mip_gap=gap if valid_gap else None)
    if output.values is None or len(output.values) != len(program.cost) or reported is None:
        return SolverOutput(SolveStatus.INVALID_SOLUTION)
    if status is SolveStatus.LIMIT_REACHED:
        status = SolveStatus.FEASIBLE_LIMIT
    return SolverOutput(status, output.values, output.objective, gap if valid_gap else None)


def _decode_electrical(
    problem: S1Problem, columns: tuple[ElectricalColumns, ...], values: tuple[float, ...]
) -> tuple[ScheduledInterval, ...]:
    return tuple(
        _normalize_step(point.interval, tuple(values[index] for index in indices))
        for point, indices in zip(problem.intervals, columns, strict=True)
    )


def _verified_objective(
    problem: S1Problem, schedule: tuple[ScheduledInterval, ...], reported: Decimal
) -> tuple[Decimal, Decimal, Decimal] | None:
    tariff, throughput, objective = _evaluated_objective(problem, schedule)
    with localcontext(prec=50):
        variable = objective - problem.pricing.fixed_charge
        tolerance = max(Decimal("1e-6"), max(abs(variable), abs(reported)) * Decimal("1e-7"))
        if abs(variable - reported) > tolerance:
            return None
    return tariff, throughput, objective


def solve_s1(
    problem: S1Problem,
    *,
    mode: SolveMode = SolveMode.MILP,
    settings: SolverSettings = SolverSettings(),
    solver: Solver | None = None,
) -> OptimizationResult:
    """Return a validated planning proposal, an LP lower bound, or an explicit failure."""
    mode = SolveMode(mode)
    program, columns = _formulate(problem, mode)
    output = _solve_columns(program, mode, settings, solver)
    if output.values is None:
        return OptimizationResult(output.status, mip_gap=output.mip_gap)
    schedule = _decode_electrical(problem, columns, output.values)
    violations = _validate_schedule(problem, schedule, exclusive=mode is SolveMode.MILP)
    if violations:
        return OptimizationResult(SolveStatus.INVALID_SOLUTION, violations=violations)
    reported = _reported_objective(output)
    assert reported is not None
    verified = _verified_objective(problem, schedule, reported)
    if verified is None:
        return OptimizationResult(
            SolveStatus.INVALID_SOLUTION, violations=(ScheduleViolation(None, "objective_mismatch"),)
        )
    if mode is SolveMode.LP_RELAXATION:
        with localcontext(prec=50):
            return OptimizationResult(
                SolveStatus.RELAXATION_ONLY, relaxed_bound=reported + problem.pricing.fixed_charge,
            )
    return OptimizationResult(output.status, schedule, *verified, mip_gap=output.mip_gap)
