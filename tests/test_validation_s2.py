"""Exercise S2 proposal checks with no numerical solver dependency."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from custom_components.effihavex_ai.ehx_core.tariffs import CostProjection
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval
from ehx_worker.digital_twin import BatteryModel, ElectricalInput
from ehx_worker.optimization import PlanningInterval, ScheduledInterval
from ehx_worker.optimization_s2 import PlanningIntervalS2, S2Problem, ScheduledIntervalS2, TemperatureBand
from ehx_worker.scenario_s2 import (
    HeatPumpMode,
    HeatPumpModel,
    HotWaterTank,
    S2Input,
    S2State,
    S2System,
    advance_s2,
)
from ehx_worker.thermal import ThermalModel
from ehx_worker.validation_s2 import validate_s2_schedule

START = datetime(2026, 12, 12, tzinfo=UTC)
SLOT = timedelta(minutes=15)
OFF, SPACE, WATER = HeatPumpMode.OFF, HeatPumpMode.SPACE, HeatPumpMode.HOT_WATER
SYSTEM = S2System(
    BatteryModel(10, 4, 5, 0.9, 0.8, 2),
    ThermalModel.configured(resistance_k_per_kw=2.4, capacitance_kwh_per_k=6.2),
    HotWaterTank(180, ThermalModel.configured(resistance_k_per_kw=40, capacitance_kwh_per_k=0.21)),
    HeatPumpModel(1.5, 3.2, 2.4, 2 * SLOT, 2 * SLOT),
)
INITIAL = S2State(START, 5, 20, 48, OFF, 2 * SLOT)


def _point(index: int, *, pv_kw=0.0, available=True, draw=0.0) -> PlanningIntervalS2:
    start = START + index * SLOT
    electrical = PlanningInterval(TimeInterval(start, start + SLOT), pv_kw, 0.6, 5, 5)
    return PlanningIntervalS2(
        electrical, 6, 18, 12, TemperatureBand(10, 30), TemperatureBand(20, 70),
        water_draw_l=draw, heat_pump_available=available,
    )


def _problem(*points: PlanningIntervalS2, initial: S2State = INITIAL, **kwargs) -> S2Problem:
    intervals = tuple(point.electrical.interval for point in points)
    pricing = CostProjection(intervals, ((Decimal(1), Decimal(0)),) * len(points), Decimal(0), Decimal(0))
    return S2Problem(SYSTEM, initial, points, pricing, **kwargs)


def _candidate(problem, modes, *, curtailments=None, allow_unavailable=False):
    # Generate the physical temperatures for the proposed modes without applying dwell rules.
    pump = replace(problem.system.heat_pump, minimum_runtime=timedelta(), minimum_downtime=timedelta())
    system = replace(problem.system, heat_pump=pump)
    state = problem.initial
    curtailments = (0.0,) * len(modes) if curtailments is None else curtailments
    rows = []
    for point, mode, curtailed in zip(problem.intervals, modes, curtailments, strict=True):
        power = point.electrical
        hours = float(power.interval.duration_hours)
        replay = advance_s2(system, state, S2Input(
            ElectricalInput(power.interval, power.pv_kw - curtailed / hours, power.load_kw,
                            power.import_limit_kw, power.export_limit_kw),
            mode, point.outdoor_temperature_c, point.tank_ambient_temperature_c,
            point.water_inlet_temperature_c, point.water_draw_l,
            heat_pump_available=point.heat_pump_available or allow_unavailable,
        ))
        step = replay.electrical
        flows = ScheduledInterval(
            step.interval, step.grid_import_kwh, step.grid_export_kwh, step.charge_kwh,
            step.discharge_kwh, step.curtailed_kwh + curtailed, step.stored_kwh,
        )
        state = replay.end_state
        rows.append(ScheduledIntervalS2(flows, mode, state.indoor_temperature_c, state.tank_temperature_c))
    return tuple(rows)


def _codes(problem, schedule):
    return {violation.code for violation in validate_s2_schedule(problem, schedule)}


def test_accepts_both_heating_destinations_and_explicit_allowed_curtailment():
    problem = _problem(_point(0), _point(1, draw=15), _point(2, pv_kw=3), _point(3))
    schedule = _candidate(problem, (SPACE, WATER, OFF, OFF), curtailments=(0, 0, 0.2, 0))
    assert validate_s2_schedule(problem, schedule) == ()
    assert schedule[0].electrical.import_kwh == pytest.approx((0.6 + 1.5) * 0.25)
    assert schedule[2].electrical.export_kwh == pytest.approx((3 - 0.6) * 0.25 - 0.2)

    points = list(problem.intervals)
    points[2] = replace(points[2], electrical=replace(points[2].electrical, curtailment_allowed=False))
    assert "pv_curtailment" in _codes(replace(problem, intervals=tuple(points)), schedule)


@pytest.mark.parametrize(('modes', 'expected'), [
    ((SPACE, OFF, OFF), 'minimum_runtime'),
    ((SPACE, WATER, OFF, SPACE, WATER), 'minimum_downtime'),
    ((OFF, SPACE), 'terminal_minimum_runtime'),
    ((SPACE, WATER, OFF), 'terminal_minimum_downtime'),
])
def test_rejects_early_transitions_and_new_obligations_past_horizon(modes, expected):
    problem = _problem(*(_point(index) for index in range(len(modes))))
    assert expected in _codes(problem, _candidate(problem, modes))


def test_known_device_outage_can_interrupt_dwell_and_carry_downtime_forward():
    outage = _problem(_point(0), _point(1, available=False))
    assert validate_s2_schedule(outage, _candidate(outage, (SPACE, OFF))) == ()

    past = replace(INITIAL, heat_pump_mode=SPACE, compressor_state_duration=timedelta())
    inherited = _problem(_point(0), initial=past)
    assert validate_s2_schedule(inherited, _candidate(inherited, (WATER,))) == ()

    false_availability = _candidate(outage, (SPACE, SPACE), allow_unavailable=True)
    assert 'unavailable' in _codes(outage, false_availability)


def test_rejects_battery_bms_grid_and_terminal_violations_even_if_temperature_matches():
    point = _point(0)
    point = replace(point, electrical=replace(point.electrical, bms_charge_limit_kw=0.1, import_limit_kw=1))
    problem = _problem(point, terminal_min_kwh=5.2)
    (original,) = _candidate(problem, (OFF,))
    too_much_charge = replace(
        original.electrical, import_kwh=0.4, charge_kwh=0.25, stored_kwh=5.225,
    )
    forged = (replace(original, electrical=too_much_charge),)
    assert {'charge_limit', 'import_limit'} <= _codes(problem, forged)
    assert 'terminal_reserve' in _codes(problem, (original,))


def test_rejects_a_balanced_solution_that_hides_heat_pump_consumption_or_base_load_shedding():
    operating = _problem(_point(0), _point(1))
    off = _candidate(operating, (OFF, OFF))
    assert 'ac_balance' in _codes(operating, (replace(off[0], mode=SPACE), off[1]))
    first = operating.intervals[0]
    unavailable_grid = replace(first, electrical=replace(first.electrical, import_limit_kw=0))
    outage = _problem(unavailable_grid)
    candidates = (replace(off[0], electrical=replace(off[0].electrical, import_kwh=0.0)),)
    assert 'ac_balance' in _codes(outage, candidates)


def test_replay_curtailment_and_unserved_load_are_rejected_even_when_their_residuals_cancel(monkeypatch):
    problem = _problem(_point(0, pv_kw=3))
    schedule = _candidate(problem, (OFF,))

    def replay_with_unplanned_losses(system, state, inputs):
        replay = advance_s2(system, state, inputs)
        electrical = replace(replay.electrical, curtailed_kwh=0.1, unserved_kwh=0.1)
        assert electrical.bus_residual_kwh == pytest.approx(0, abs=1e-12)
        return replace(replay, electrical=electrical)

    monkeypatch.setattr('ehx_worker.validation_s2.advance_s2', replay_with_unplanned_losses)
    assert _codes(problem, schedule) == {'unplanned_pv_curtailment', 'unserved_energy'}


def test_recomputes_temperatures_and_checks_replayed_comfort_and_terminal_bands():
    problem = _problem(_point(0), terminal_tank_band=TemperatureBand(50, 70))
    (step,) = _candidate(problem, (OFF,))
    forged = (replace(step, indoor_temperature_c=31, tank_temperature_c=52),)
    assert {'indoor_transition', 'indoor_band', 'tank_transition', 'terminal_tank_band'} <= _codes(problem, forged)
    first = replace(problem.intervals[0], indoor_band=TemperatureBand(21, 30))
    assert 'indoor_band' in _codes(replace(problem, intervals=(first,)), (step,))


def test_rejects_invalid_timeline_and_untrusted_result_values():
    problem = _problem(_point(0))
    (step,) = _candidate(problem, (OFF,))
    assert _codes(problem, ()) == {'interval_count'}
    wrong = replace(step.electrical, interval=TimeInterval(START + SLOT, START + 2 * SLOT))
    assert 'interval_mismatch' in _codes(problem, (replace(step, electrical=wrong),))
    for value in (float('nan'), float('inf'), True, '48'):
        assert _codes(problem, (replace(step, tank_temperature_c=value),)) == {'nonfinite'}
