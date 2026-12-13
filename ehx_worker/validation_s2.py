"""Independent engineering and simulator checks for proposed S2 schedules."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from math import isfinite
from typing import TYPE_CHECKING

from .digital_twin import ElectricalInput
from .optimization import (
    ScheduledInterval,
    ScheduleViolation,
    _battery_limits,
    _close,
    _flow_tolerance,
    validate_schedule,
)
from .scenario_s2 import HeatPumpConstraint, HeatPumpMode, S2Input, S2System, advance_s2

if TYPE_CHECKING:
    from .optimization_s2 import PlanningIntervalS2, S2Problem, ScheduledIntervalS2, TemperatureBand


_TEMPERATURE_TOL_C = 1e-6


def _finite(value: object) -> bool:
    if not isinstance(value, (float, int)) or isinstance(value, bool):
        return False
    try:
        return isfinite(value)
    except OverflowError:
        return False


def _in_band(temperature_c: float, band: TemperatureBand) -> bool:
    return band.minimum_c - _TEMPERATURE_TOL_C <= temperature_c <= band.maximum_c + _TEMPERATURE_TOL_C


def _replay_configuration(
    system: S2System, point: PlanningIntervalS2, step: ScheduledIntervalS2,
) -> tuple[S2System, S2Input]:
    row = point.electrical
    scheduled = step.electrical
    hours = float(row.interval.duration_hours)
    tolerance = _flow_tolerance(hours)
    charge_limit, discharge_limit = _battery_limits(row, system.battery)
    charge_kw = scheduled.charge_kwh / hours if scheduled.charge_kwh > tolerance else 0.0
    discharge_kw = scheduled.discharge_kwh / hours if scheduled.discharge_kwh > tolerance else 0.0
    pv_kw = max(0.0, row.pv_kw - max(0.0, scheduled.curtailed_kwh) / hours)
    battery = replace(system.battery, charge_limit_kw=charge_limit, discharge_limit_kw=discharge_limit)
    replay_input = S2Input(
        ElectricalInput(row.interval, pv_kw, row.load_kw, row.import_limit_kw, row.export_limit_kw,
                        charge_kw, discharge_kw),
        step.mode, point.outdoor_temperature_c, point.tank_ambient_temperature_c,
        point.water_inlet_temperature_c, point.water_draw_l, point.solar_kw,
        point.internal_kw, point.heat_pump_available,
    )
    return replace(system, battery=battery), replay_input


def validate_s2_schedule(
    problem: S2Problem, schedule: Sequence[ScheduledIntervalS2],
) -> tuple[ScheduleViolation, ...]:
    """Apply the S1 flow checks and replay every proposed S2 transition.

    Temperature bands apply at interval endpoints. Only an explicit unavailable
    interval can interrupt a new minimum runtime obligation. Voluntary starts
    and stops must complete their dwell within the modeled horizon.
    """
    if len(schedule) != len(problem.intervals):
        return (ScheduleViolation(None, "interval_count"),)

    for index, step in enumerate(schedule):
        electrical = getattr(step, "electrical", None)
        if not isinstance(electrical, ScheduledInterval):
            return (ScheduleViolation(index, "schedule_type"),)
        if not isinstance(getattr(step, "mode", None), HeatPumpMode):
            return (ScheduleViolation(index, "heat_pump_mode"),)
        values = (
            electrical.import_kwh, electrical.export_kwh, electrical.charge_kwh,
            electrical.discharge_kwh, electrical.curtailed_kwh, electrical.stored_kwh,
            getattr(step, "indoor_temperature_c", None), getattr(step, "tank_temperature_c", None),
        )
        if not all(map(_finite, values)):
            return (ScheduleViolation(index, "nonfinite"),)

    heat_pump = problem.system.heat_pump
    electrical_problem = problem.electrical_problem
    loads = tuple(
        replace(point, load_kw=point.load_kw + heat_pump.electrical_power_kw)
        if step.mode is not HeatPumpMode.OFF else point
        for point, step in zip(electrical_problem.intervals, schedule, strict=True)
    )
    electrical_violations = validate_schedule(
        replace(electrical_problem, intervals=loads), tuple(step.electrical for step in schedule),
    )
    if electrical_violations:
        return electrical_violations

    state = problem.initial
    last_voluntary_transition: int | None = None
    violations: list[ScheduleViolation] = []
    for index, (point, step) in enumerate(zip(problem.intervals, schedule, strict=True)):
        try:
            system, replay_input = _replay_configuration(problem.system, point, step)
            replayed = advance_s2(system, state, replay_input)
        except (ArithmeticError, ValueError):
            return (*violations, ScheduleViolation(index, "replay_error"))
        actual = replayed.end_state
        reason = replayed.constraint
        if reason is HeatPumpConstraint.INSUFFICIENT_ELECTRICITY:
            violations.append(ScheduleViolation(index, "unplanned_compressor_shedding"))
        if actual.heat_pump_mode is not step.mode:
            violations.append(ScheduleViolation(index, reason.value if reason is not HeatPumpConstraint.NONE
                                                else "heat_pump_transition"))

        tolerance = _flow_tolerance(float(step.electrical.interval.duration_hours))
        replayed_electrical = replayed.electrical
        if replayed_electrical.curtailed_kwh > tolerance:
            violations.append(ScheduleViolation(index, "unplanned_pv_curtailment"))
        if replayed_electrical.unserved_kwh > tolerance:
            violations.append(ScheduleViolation(index, "unserved_energy"))
        expected = step.electrical
        flows = (
            (expected.import_kwh, replayed_electrical.grid_import_kwh),
            (expected.export_kwh, replayed_electrical.grid_export_kwh),
            (expected.charge_kwh, replayed_electrical.charge_kwh),
            (expected.discharge_kwh, replayed_electrical.discharge_kwh),
        )
        if any(not _close(reported, computed, abs_tol=tolerance) for reported, computed in flows):
            violations.append(ScheduleViolation(index, "electrical_replay"))
        if not _close(expected.stored_kwh, actual.stored_kwh):
            violations.append(ScheduleViolation(index, "battery_replay"))
        residuals = (
            replayed_electrical.bus_residual_kwh, replayed.building.energy_residual_kwh,
            replayed.tank_residual_kwh, replayed.heat_pump_residual_kwh,
        )
        if any(not _close(residual, 0, abs_tol=tolerance) for residual in residuals):
            violations.append(ScheduleViolation(index, "replay_energy_balance"))

        temperatures = (
            ("indoor", step.indoor_temperature_c, actual.indoor_temperature_c, point.indoor_band),
            ("tank", step.tank_temperature_c, actual.tank_temperature_c, point.tank_band),
        )
        for name, reported, computed, band in temperatures:
            if not _close(reported, computed, abs_tol=_TEMPERATURE_TOL_C):
                violations.append(ScheduleViolation(index, f"{name}_transition"))
            if not _in_band(computed, band) or not _in_band(reported, band):
                violations.append(ScheduleViolation(index, f"{name}_band"))

        was_on = state.heat_pump_mode is not HeatPumpMode.OFF
        is_on = actual.heat_pump_mode is not HeatPumpMode.OFF
        if was_on != is_on:
            last_voluntary_transition = index if point.heat_pump_available else None
        state = actual

    for name, temperature, terminal in (
        ("indoor", state.indoor_temperature_c, problem.terminal_indoor_band),
        ("tank", state.tank_temperature_c, problem.terminal_tank_band),
    ):
        if terminal is not None and not _in_band(temperature, terminal):
            violations.append(ScheduleViolation(len(schedule) - 1, f"terminal_{name}_band"))
    is_on = state.heat_pump_mode is not HeatPumpMode.OFF
    dwell = heat_pump.minimum_runtime if is_on else heat_pump.minimum_downtime
    if last_voluntary_transition is not None and state.compressor_state_duration < dwell:
        code = "terminal_minimum_runtime" if is_on else "terminal_minimum_downtime"
        violations.append(ScheduleViolation(last_voluntary_transition, code))
    return tuple(violations)
