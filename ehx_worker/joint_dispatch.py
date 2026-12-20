"""Joint battery, optional heating and time-constrained appliance MILP for Tier B."""
from dataclasses import dataclass, replace
from datetime import timedelta
from decimal import Decimal
from math import isclose, isfinite

from custom_components.effihavex_ai.ehx_core.load_schedule import parse_load_settings, validate_assignment
from .optimization import (
    LinearProgram, S1Problem, ScheduledInterval, SolveMode, Solver, SolverSettings, SolveStatus,
    _decode_electrical, _formulate, _reported_objective, _solve_columns, _verified_objective, validate_schedule,
)
from .optimization_s2 import S2Problem, ScheduledIntervalS2, _chosen_mode, _formulate_s2
from .validation_s2 import validate_s2_schedule


@dataclass(frozen=True, slots=True)
class JointPlan:
    status: SolveStatus
    runs: tuple[tuple[str, tuple[int, ...]], ...] = ()
    schedule: tuple[ScheduledInterval | ScheduledIntervalS2, ...] = ()
    tariff_cost: Decimal | None = None
    throughput_cost: Decimal | None = None
    objective: Decimal | None = None
    mip_gap: float | None = None


def _device_columns(program, device, slots):
    """Binary on-states. Each start forces future on slots and each stop forces downtime."""
    def enabled(i):
        return (device.earliest <= i < device.latest
                and (not device.allowed or any(a <= i < b for a, b in device.allowed))
                and not any(a <= i < b for a, b in device.forbidden))

    on = [program.column(upper=int(enabled(i)), integer=True) for i in range(slots)]
    program.row(dict.fromkeys(on, 1), lower=device.duration, upper=device.duration)
    minimum = device.min_run if device.interruptible else device.duration
    for i, current in enumerate(on):
        run = on[i:i + minimum]
        terms = {j: 1 for j in run}
        terms[current] -= minimum
        if i:
            terms[on[i - 1]] = minimum
        program.row(terms, lower=0)
        if i and device.min_down:
            rest = on[i:i + device.min_down]
            bounds = {j: 1 for j in rest}
            bounds[on[i - 1]] = len(rest)
            bounds[current] -= len(rest)
            program.row(bounds, upper=len(rest))
    return on


def solve_joint(
    problem: S1Problem | S2Problem, loads: dict, *, settings: SolverSettings = SolverSettings(),
    solver: Solver | None = None,
) -> JointPlan:
    """Minimize the existing tariff plus throughput objective with mandatory, metered AC demand.

    The first slot assumes the devices are ready to start. An EV job declares
    its required AC energy, charging power and departure deadline as a load.
    """
    request = parse_load_settings(loads)
    if request.objective != "cost":
        raise ValueError("the joint solver supports the energy-cost objective")
    slots = request.horizon * 60 // request.minutes
    thermal = isinstance(problem, S2Problem)
    base = problem.electrical_problem if thermal else problem
    if len(base.intervals) != slots or any(
        item.interval.duration != timedelta(minutes=request.minutes) for item in base.intervals
    ):
        raise ValueError("the load grid must match the priced planning grid")
    if any(d.power * d.duration * request.minutes < d.energy * 60 or d.min_run > d.duration
           for d in request.devices):
        return JointPlan(SolveStatus.INFEASIBLE)
    points = tuple(replace(p, import_limit_kw=min(p.import_limit_kw, float(request.import_limit)),
                           export_limit_kw=min(p.export_limit_kw, float(request.export_limit))) for p in base.intervals)
    base = replace(base, intervals=points)
    program = LinearProgram()
    devices = tuple(_device_columns(program, d, slots) for d in request.devices)
    hours = request.minutes / 60
    demand = tuple({
        cols[i]: float(d.power) * hours for cols, d in zip(devices, request.devices, strict=True)
    } for i in range(slots))
    if thermal:
        problem = replace(problem, intervals=tuple(replace(p, electrical=e)
                          for p, e in zip(problem.intervals, points, strict=True)))
        _, electrical, heat = _formulate_s2(problem, program=program, flexible_demand=demand)
        hp_kw = float(problem.system.heat_pump.electrical_power_kw)
    else:
        _, electrical = _formulate(base, SolveMode.MILP, program=program, flexible_demand=demand)
    for i, row in enumerate(demand):
        terms = {**row, electrical[i][2]: 1}  # battery charge in kWh
        if thermal:
            terms[heat[i].on] = hp_kw * hours
        program.row(terms, upper=(float(request.load_limit) - points[i].load_kw) * hours)
    output = _solve_columns(program, SolveMode.MILP, settings, solver)
    values = output.values
    if values is None:
        return JointPlan(output.status, mip_gap=output.mip_gap)
    invalid = JointPlan(SolveStatus.INVALID_SOLUTION)
    if any(not isfinite(v) for v in values) or any(
        not (isclose(values[c], 0, abs_tol=1e-6) or isclose(values[c], 1, abs_tol=1e-6))
        for cols in devices for c in cols
    ):
        return invalid
    runs = tuple(tuple(i for i, c in enumerate(cols) if values[c] > 0.5) for cols in devices)
    # Check job constraints independently. Actual grid flows include storage and
    # heating, so S1/S2 validators check import and export after applying the jobs.
    other = tuple(Decimal(str(p.load_kw)) for p in points)
    full = tuple(other[i] + sum(d.power for d, run in zip(request.devices, runs, strict=True) if i in run)
                 for i in range(slots))
    if not validate_assignment(request, runs, full, other):
        return invalid
    adjusted = tuple(replace(p, load_kw=float(total)) for p, total in zip(points, full, strict=True))
    physical = replace(base, intervals=adjusted)
    steps = _decode_electrical(physical, electrical, values)
    for i, step in enumerate(steps):
        draw = float(full[i]) + step.charge_kwh / hours + (round(values[heat[i].on]) * hp_kw if thermal else 0)
        if draw > float(request.load_limit) + 1e-6:
            return invalid
    if thermal:
        combined = replace(problem, intervals=tuple(replace(p, electrical=e)
                           for p, e in zip(problem.intervals, adjusted, strict=True)))
        rows = []
        for step, cols in zip(steps, heat, strict=True):
            mode = _chosen_mode(values, cols)
            if mode is None:
                return invalid
            rows.append(ScheduledIntervalS2(step, mode, values[cols.indoor], values[cols.tank]))
        schedule = tuple(rows)
        if validate_s2_schedule(combined, schedule):
            return invalid
    else:
        schedule = steps
        if validate_schedule(physical, steps):
            return invalid
    reported = _reported_objective(output)
    if reported is None or (costs := _verified_objective(physical, steps, reported)) is None:
        return invalid
    return JointPlan(output.status, tuple((d.id, run) for d, run in zip(request.devices, runs, strict=True)),
                     schedule, *costs, output.mip_gap)
