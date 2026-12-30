"""Synthetic S2 battery, space-heating, and hot-water MILP planning."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from math import expm1, isclose

from custom_components.effihavex_ai.ehx_core.tariffs import CostProjection

from .optimization import (
    MAX_INTERVALS,
    ElectricalColumns,
    LinearProgram,
    PlanningInterval,
    S1Problem,
    ScheduledInterval,
    ScheduleViolation,
    SolveMode,
    SolveStatus,
    Solver,
    SolverSettings,
    _decode_electrical,
    _formulate,
    _number,
    _reported_objective,
    _solve_columns,
    _verified_objective,
)
from .scenario_s2 import HeatPumpMode, S2State, S2System


def _temperature(value: float, name: str) -> float:
    value = _number(value, name, nonnegative=False)
    if value < -273.15:
        raise ValueError(f"{name} cannot be below absolute zero")
    return value


@dataclass(frozen=True, slots=True)
class TemperatureBand:
    """Bounds at an interval boundary for one modeled temperature."""

    minimum_c: float
    maximum_c: float

    def __post_init__(self) -> None:
        minimum = _temperature(self.minimum_c, "minimum temperature")
        maximum = _temperature(self.maximum_c, "maximum temperature")
        if minimum > maximum:
            raise ValueError("the minimum temperature cannot exceed the maximum")
        object.__setattr__(self, "minimum_c", minimum)
        object.__setattr__(self, "maximum_c", maximum)


@dataclass(frozen=True, slots=True)
class PlanningIntervalS2:
    electrical: PlanningInterval
    outdoor_temperature_c: float
    tank_ambient_temperature_c: float
    water_inlet_temperature_c: float
    indoor_band: TemperatureBand
    tank_band: TemperatureBand
    water_draw_l: float = 0.0
    solar_kw: float = 0.0
    internal_kw: float = 0.0
    heat_pump_available: bool = True

    def __post_init__(self) -> None:
        for name in ("outdoor_temperature_c", "tank_ambient_temperature_c", "water_inlet_temperature_c"):
            object.__setattr__(self, name, _temperature(getattr(self, name), name))
        for name in ("water_draw_l", "solar_kw", "internal_kw"):
            object.__setattr__(self, name, _number(getattr(self, name), name))
        if type(self.heat_pump_available) is not bool:
            raise ValueError("heat pump availability must be a boolean")


@dataclass(frozen=True, slots=True)
class S2Problem:
    system: S2System
    initial: S2State
    intervals: tuple[PlanningIntervalS2, ...]
    pricing: CostProjection
    terminal_min_kwh: float | None = None
    throughput_cost_per_kwh: Decimal = Decimal(0)
    terminal_indoor_band: TemperatureBand | None = None
    terminal_tank_band: TemperatureBand | None = None
    electrical_problem: S1Problem = field(init=False, repr=False)

    def __post_init__(self) -> None:
        intervals = tuple(self.intervals)
        if not 1 <= len(intervals) <= MAX_INTERVALS:
            raise ValueError("invalid number of planning intervals")
        if self.initial.at != intervals[0].electrical.interval.start:
            raise ValueError("initial state timestamp must match the planning horizon")
        _temperature(self.initial.indoor_temperature_c, "initial indoor temperature")
        _temperature(self.initial.tank_temperature_c, "initial tank temperature")
        if any(point.water_draw_l > self.system.tank.volume_l for point in intervals):
            raise ValueError("an interval draw cannot replace more than one tank volume")
        electrical = S1Problem(
            self.system.battery, self.initial.stored_kwh,
            tuple(item.electrical for item in intervals), self.pricing,
            self.terminal_min_kwh, self.throughput_cost_per_kwh,
        )
        object.__setattr__(self, "intervals", intervals)
        object.__setattr__(self, "terminal_min_kwh", electrical.terminal_min_kwh)
        object.__setattr__(self, "throughput_cost_per_kwh", electrical.throughput_cost_per_kwh)
        object.__setattr__(self, "electrical_problem", electrical)


@dataclass(frozen=True, slots=True)
class ScheduledIntervalS2:
    electrical: ScheduledInterval
    mode: HeatPumpMode
    indoor_temperature_c: float
    tank_temperature_c: float


@dataclass(frozen=True, slots=True)
class OptimizationResultS2:
    status: SolveStatus
    schedule: tuple[ScheduledIntervalS2, ...] = ()
    tariff_cost: Decimal | None = None
    throughput_cost: Decimal | None = None
    objective: Decimal | None = None
    mip_gap: float | None = None
    violations: tuple[ScheduleViolation, ...] = ()
    termination_reason: str | None = None
    absolute_gap: Decimal | None = None


@dataclass(frozen=True, slots=True)
class _HeatPumpColumns:
    on: int
    space: int
    hot_water: int
    starts: int
    stops: int
    indoor: int
    tank: int


_DIRECT_DWELL_TERMS_PER_INTERVAL = 8


def _next_outage_exists(points: tuple[PlanningIntervalS2, ...]) -> tuple[bool, ...]:
    outage = False
    result = []
    for point in reversed(points):
        outage = outage or not point.heat_pump_available
        result.append(outage)
    result.reverse()
    return tuple(result)


def _heat_pump_columns(
    program: LinearProgram, problem: S2Problem, offsets: tuple[timedelta, ...], duration: timedelta,
) -> tuple[_HeatPumpColumns, ...]:
    model = problem.system.heat_pump
    future_outage = _next_outage_exists(problem.intervals)
    columns = []
    for point, begin, known_outage in zip(problem.intervals, offsets, future_outage, strict=True):
        available = int(point.heat_pump_available)
        remaining = duration - begin
        may_start = available and (remaining >= model.minimum_runtime or known_outage)
        may_stop = not available or remaining >= model.minimum_downtime
        columns.append(_HeatPumpColumns(
            on=program.column(upper=available, integer=True),
            space=program.column(upper=available, integer=True),
            hot_water=program.column(upper=available, integer=True),
            starts=program.column(upper=int(may_start)),
            stops=program.column(upper=int(may_stop)),
            indoor=program.column(lower=point.indoor_band.minimum_c, upper=point.indoor_band.maximum_c),
            tank=program.column(lower=point.tank_band.minimum_c, upper=point.tank_band.maximum_c),
        ))
    return tuple(columns)


def _thermal_recurrence(
    program: LinearProgram, problem: S2Problem, columns: tuple[_HeatPumpColumns, ...]
) -> None:
    system = problem.system
    space_power = system.heat_pump.delivered_power_kw(HeatPumpMode.SPACE)
    water_power = system.heat_pump.delivered_power_kw(HeatPumpMode.HOT_WATER)
    indoor_r = system.building.resistance_k_per_kw.value
    tank_r = system.tank.thermal_model.resistance_k_per_kw.value
    initial_indoor, initial_tank = problem.initial.indoor_temperature_c, problem.initial.tank_temperature_c
    previous: _HeatPumpColumns | None = None
    for point, current in zip(problem.intervals, columns, strict=True):
        hours = float(point.electrical.interval.duration_hours)
        indoor_response = -expm1(-hours / system.building.time_constant_hours)
        tank_response = -expm1(-hours / system.tank.thermal_model.time_constant_hours)
        replaced_fraction = point.water_draw_l / system.tank.volume_l
        indoor_carry = 1 - indoor_response
        tank_carry = (1 - tank_response) * (1 - replaced_fraction)
        indoor_rhs = indoor_response * (
            point.outdoor_temperature_c + indoor_r * (point.solar_kw + point.internal_kw)
        )
        tank_rhs = (
            (1 - tank_response) * replaced_fraction * point.water_inlet_temperature_c
            + tank_response * point.tank_ambient_temperature_c
        )
        indoor_gain, tank_gain = indoor_response * indoor_r * space_power, tank_response * tank_r * water_power
        indoor = {current.indoor: 1.0, current.space: -indoor_gain}
        tank = {current.tank: 1.0, current.hot_water: -tank_gain}
        if previous is None:
            indoor_rhs += indoor_carry * initial_indoor
            tank_rhs += tank_carry * initial_tank
        else:
            indoor[previous.indoor] = -indoor_carry
            tank[previous.tank] = -tank_carry
        program.row(indoor, lower=indoor_rhs, upper=indoor_rhs)
        program.row(tank, lower=tank_rhs, upper=tank_rhs)
        previous = current
    for column, band in (
        (columns[-1].indoor, problem.terminal_indoor_band),
        (columns[-1].tank, problem.terminal_tank_band),
    ):
        if band is not None:
            program.row({column: 1.0}, lower=band.minimum_c, upper=band.maximum_c)


def _rolling_dwell(
    program: LinearProgram,
    columns: tuple[_HeatPumpColumns, ...],
    offsets: tuple[timedelta, ...],
    minimum: timedelta,
    *,
    outages_reset_runtime: tuple[bool, ...] | None = None,
) -> None:
    """Constrain recent transitions, using prefix variables for long windows."""
    if minimum == timedelta():
        return
    runtime = outages_reset_runtime is not None
    events = tuple(column.starts if runtime else column.stops for column in columns)
    since_outage = 0
    windows = []
    for index, offset in enumerate(offsets):
        if outages_reset_runtime is not None and outages_reset_runtime[index]:
            since_outage = index + 1
            continue
        # A transition at exactly the minimum time in the past has completed its dwell.
        first = max(since_outage, bisect_right(offsets, offset - minimum, hi=index + 1))
        windows.append((first, index))
    direct_terms = sum(last - first + 1 for first, last in windows)
    prefixes: list[int] = []
    if direct_terms > _DIRECT_DWELL_TERMS_PER_INTERVAL * len(columns):
        for index, transition in enumerate(events):
            running_total = program.column(upper=index + 1)
            add_transition = {running_total: 1.0, transition: -1.0}
            if prefixes:
                add_transition[prefixes[-1]] = -1.0
            program.row(add_transition, lower=0, upper=0)
            prefixes.append(running_total)
    for first, last in windows:
        recent_transitions = {columns[last].on: -1.0 if runtime else 1.0}
        if prefixes:
            recent_transitions[prefixes[last]] = 1.0
            if first:
                recent_transitions[prefixes[first - 1]] = -1.0
        else:
            recent_transitions.update((event, 1.0) for event in events[first:last + 1])
        program.row(recent_transitions, upper=0 if runtime else 1)


def _compressor_constraints(
    program: LinearProgram, problem: S2Problem, columns: tuple[_HeatPumpColumns, ...],
    offsets: tuple[timedelta, ...],
) -> None:
    initial_on = problem.initial.heat_pump_mode is not HeatPumpMode.OFF
    previous_on: int | None = None
    for point in columns:
        program.row({point.on: 1, point.space: -1, point.hot_water: -1}, lower=0, upper=0)
        transition = {point.on: 1, point.starts: -1, point.stops: 1}
        prior = int(initial_on)
        if previous_on is not None:
            transition[previous_on] = -1
            prior = 0
        program.row(transition, lower=prior, upper=prior)
        # Together with the on-state difference, these are exact at binary mode choices.
        program.row({point.starts: 1, point.on: -1}, upper=0)
        program.row({point.stops: 1, point.on: 1}, upper=1)
        previous_on = point.on

    model = problem.system.heat_pump
    outages = tuple(not point.heat_pump_available for point in problem.intervals)
    _rolling_dwell(
        program, columns, offsets, model.minimum_runtime, outages_reset_runtime=outages,
    )
    _rolling_dwell(program, columns, offsets, model.minimum_downtime)
    minimum = model.minimum_runtime if initial_on else model.minimum_downtime
    remaining = minimum - problem.initial.compressor_state_duration
    for point, offset, outage in zip(columns, offsets, outages, strict=True):
        if offset >= remaining or (initial_on and outage):
            break
        program.row({point.on: 1}, lower=int(initial_on), upper=int(initial_on))


def _formulate_s2(
    problem: S2Problem,
    *,
    program: LinearProgram | None = None,
    flexible_demand: tuple[dict[int, float], ...] | None = None,
    eliminate_dominated_battery_pairs: bool = False,
) -> tuple[LinearProgram, tuple[ElectricalColumns, ...], tuple[_HeatPumpColumns, ...]]:
    if program is None:
        program = LinearProgram()
    start = problem.initial.at
    offsets = tuple(point.electrical.interval.start - start for point in problem.intervals)
    duration = problem.intervals[-1].electrical.interval.end - start
    thermal = _heat_pump_columns(program, problem, offsets, duration)
    _thermal_recurrence(program, problem, thermal)
    _compressor_constraints(program, problem, thermal, offsets)
    hp_power = float(problem.system.heat_pump.electrical_power_kw)
    load = tuple(
        (column.on, hp_power * float(point.electrical.interval.duration_hours))
        for column, point in zip(thermal, problem.intervals, strict=True)
    )
    program, electrical = _formulate(
        problem.electrical_problem, SolveMode.MILP, program=program, additional_demand=load,
        flexible_demand=flexible_demand,
        eliminate_dominated_grid_pairs=True,
        eliminate_dominated_battery_pairs=eliminate_dominated_battery_pairs,
    )
    return program, electrical, thermal


def _chosen_mode(values: tuple[float, ...], columns: _HeatPumpColumns) -> HeatPumpMode | None:
    bits = tuple(
        next((bit for bit in (0, 1) if isclose(value, bit, abs_tol=1e-6)), None)
        for value in (values[columns.on], values[columns.space], values[columns.hot_water])
    )
    if bits == (0, 0, 0):
        return HeatPumpMode.OFF
    if bits == (1, 1, 0):
        return HeatPumpMode.SPACE
    if bits == (1, 0, 1):
        return HeatPumpMode.HOT_WATER
    return None


def solve_s2(
    problem: S2Problem, *, settings: SolverSettings = SolverSettings(), solver: Solver | None = None,
) -> OptimizationResultS2:
    """Solve S2 and return a proposal only if independent electrical and thermal checks pass."""
    from .validation_s2 import validate_s2_schedule

    program, electrical, thermal = _formulate_s2(
        problem, eliminate_dominated_battery_pairs=False,
    )
    output = _solve_columns(program, SolveMode.MILP, settings, solver)
    if output.values is None:
        return OptimizationResultS2(
            output.status, mip_gap=output.mip_gap, termination_reason=output.status.value,
        )
    electrical_plan = _decode_electrical(problem.electrical_problem, electrical, output.values)
    schedule = []
    for index, (step, columns) in enumerate(zip(electrical_plan, thermal, strict=True)):
        mode = _chosen_mode(output.values, columns)
        if mode is None:
            return OptimizationResultS2(
                SolveStatus.INVALID_SOLUTION,
                violations=(ScheduleViolation(index, "heat_pump_mode_columns"),),
                termination_reason="invalid_mode_columns",
            )
        schedule.append(ScheduledIntervalS2(
            step, mode, output.values[columns.indoor], output.values[columns.tank],
        ))
    proposal = tuple(schedule)
    violations = validate_s2_schedule(problem, proposal)
    if violations:
        return OptimizationResultS2(
            SolveStatus.INVALID_SOLUTION, violations=violations, termination_reason="validation_failed",
        )
    reported = _reported_objective(output)
    assert reported is not None
    verified = _verified_objective(problem.electrical_problem, electrical_plan, reported)
    if verified is None:
        return OptimizationResultS2(
            SolveStatus.INVALID_SOLUTION,
            violations=(ScheduleViolation(None, "objective_mismatch"),),
            termination_reason="objective_mismatch",
        )
    objective = verified[2]
    abs_gap = (objective * Decimal(str(output.mip_gap))) if (objective is not None and output.mip_gap is not None) else None
    return OptimizationResultS2(
        output.status, proposal, *verified,
        mip_gap=output.mip_gap,
        termination_reason=output.status.value,
        absolute_gap=abs_gap,
    )


def solve_s2_mpc(
    problem: S2Problem,
    *,
    window_intervals: int = 96,
    settings: SolverSettings = SolverSettings(),
    solver: Solver | None = None,
) -> OptimizationResultS2:
    """Solve long S2 horizons using a rolling MPC window (default 24 h at 15-min steps)."""
    if type(window_intervals) is not int or window_intervals < 1:
        raise ValueError("window_intervals must be a positive integer")
    if len(problem.intervals) <= window_intervals:
        return solve_s2(problem, settings=settings, solver=solver)

    executed: list[ScheduledIntervalS2] = []
    state = problem.initial
    cursor = 0
    max_gap: float | None = None
    last_status = SolveStatus.OPTIMAL
    while cursor < len(problem.intervals):
        end = min(len(problem.intervals), cursor + window_intervals)
        sub_intervals = problem.intervals[cursor:end]
        sub_timeline = tuple(item.electrical.interval for item in sub_intervals)
        sub_pricing = CostProjection(
            intervals=sub_timeline,
            energy_coefficients=problem.pricing.energy_coefficients[cursor:end],
            demand_rate=problem.pricing.demand_rate,
            fixed_charge=Decimal(0),
            peak_floor_kw=problem.pricing.peak_floor_kw,
        )
        is_final = end == len(problem.intervals)
        sub_problem = S2Problem(
            system=problem.system,
            initial=state,
            intervals=sub_intervals,
            pricing=sub_pricing,
            terminal_min_kwh=problem.terminal_min_kwh if is_final else problem.system.battery.reserve_kwh,
            throughput_cost_per_kwh=problem.throughput_cost_per_kwh,
            terminal_indoor_band=problem.terminal_indoor_band if is_final else None,
            terminal_tank_band=problem.terminal_tank_band if is_final else None,
        )
        sub_result = solve_s2(sub_problem, settings=settings, solver=solver)
        if not sub_result.schedule or sub_result.status not in (SolveStatus.OPTIMAL, SolveStatus.FEASIBLE_LIMIT):
            return sub_result
        commit_count = len(sub_result.schedule) if is_final else max(1, window_intervals // 2)
        for step in sub_result.schedule[:commit_count]:
            executed.append(step)
            same_state = (step.mode is HeatPumpMode.OFF) == (state.heat_pump_mode is HeatPumpMode.OFF)
            duration = step.electrical.interval.duration + (state.compressor_state_duration if same_state else timedelta())
            state = S2State(
                at=step.electrical.interval.end,
                stored_kwh=step.electrical.stored_kwh,
                indoor_temperature_c=step.indoor_temperature_c,
                tank_temperature_c=step.tank_temperature_c,
                heat_pump_mode=step.mode,
                compressor_state_duration=duration,
            )
        if sub_result.mip_gap is not None:
            max_gap = sub_result.mip_gap if max_gap is None else max(max_gap, sub_result.mip_gap)
        if sub_result.status is SolveStatus.FEASIBLE_LIMIT:
            last_status = SolveStatus.FEASIBLE_LIMIT
        cursor += commit_count

    proposal = tuple(executed)
    from .validation_s2 import validate_s2_schedule

    violations = validate_s2_schedule(problem, proposal)
    if violations:
        return OptimizationResultS2(SolveStatus.INVALID_SOLUTION, violations=violations)
    total_tariff = sum(
        (
            Decimal(str(step.electrical.import_kwh)) * imp_r
            + Decimal(str(step.electrical.export_kwh)) * exp_c
            for step, (imp_r, exp_c) in zip(proposal, problem.pricing.energy_coefficients, strict=True)
        ),
        Decimal(0),
    ) + problem.pricing.fixed_charge
    total_throughput = sum(
        (
            (Decimal(str(step.electrical.charge_kwh)) + Decimal(str(step.electrical.discharge_kwh)))
            * problem.throughput_cost_per_kwh
            for step in proposal
        ),
        Decimal(0),
    )
    peak_kw = max(
        [problem.pricing.peak_floor_kw]
        + [Decimal(str(step.electrical.import_kwh)) / step.electrical.interval.duration_hours for step in proposal]
    )
    total_tariff += peak_kw * problem.pricing.demand_rate
    return OptimizationResultS2(
        last_status, proposal, total_tariff, total_throughput, total_tariff + total_throughput, mip_gap=max_gap,
    )
