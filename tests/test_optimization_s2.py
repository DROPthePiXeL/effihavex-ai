from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest

from custom_components.effihavex_ai.ehx_core import TimeInterval
from custom_components.effihavex_ai.ehx_core.tariffs import (
    GridEnergy, PriceWindow, SettlementRule, TariffSchedule, project_cost, settle,
)
from ehx_worker.digital_twin import ElectricalInput
from ehx_worker.optimization import PlanningInterval, SolveStatus, SolverOutput
from ehx_worker.optimization_s2 import PlanningIntervalS2, TemperatureBand, solve_s2
from ehx_worker.scenario_s2 import HeatPumpMode, S2Input, simulate_s2
from ehx_worker.validation_s2 import validate_s2_schedule
from tools.benchmark_s2 import START, reference_problem


def _forced_schedule_problem():
    reference = reference_problem()
    modes = (
        HeatPumpMode.SPACE, HeatPumpMode.OFF, HeatPumpMode.OFF, HeatPumpMode.HOT_WATER,
        HeatPumpMode.SPACE, HeatPumpMode.HOT_WATER, HeatPumpMode.OFF, HeatPumpMode.OFF,
    )
    forward = START
    inputs = []
    for index, (length, mode) in enumerate(zip((15, 10, 20, 20, 15, 20, 15, 15), modes, strict=True)):
        epoch = TimeInterval(forward, forward + timedelta(minutes=length))
        forward = epoch.end
        inputs.append(S2Input(
            ElectricalInput(epoch, 0, 0.75, 4, 0), mode, 7, 18, 12,
            water_draw_l=24 if index == 4 else 0, solar_kw=0.1, internal_kw=0.2,
            heat_pump_available=index != 1,
        ))
    expected = simulate_s2(reference.system, reference.initial, tuple(inputs))
    assert tuple(step.end_state.heat_pump_mode for step in expected) == modes

    def narrow(temperature):
        return TemperatureBand(temperature - 1e-4, temperature + 1e-4)

    intervals = tuple(PlanningIntervalS2(
        PlanningInterval(row.electrical.interval, 0, 0.75, 4, 0, bms_discharge_limit_kw=0),
        row.outdoor_temperature_c, row.tank_ambient_temperature_c, row.water_inlet_temperature_c,
        narrow(step.end_state.indoor_temperature_c), narrow(step.end_state.tank_temperature_c),
        row.water_draw_l, row.solar_kw, row.internal_kw, row.heat_pump_available,
    ) for row, step in zip(inputs, expected, strict=True))
    timeline = tuple(row.electrical.interval for row in inputs)
    billing = TimeInterval(START, forward)
    tariff = TariffSchedule(
        "test", "1", START, "PLN", tuple(PriceWindow(slot, "0.20", "0") for slot in timeline), "synthetic",
    )
    rule = SettlementRule("billing", "1", billing, "PLN", fixed_charge="1.25", demand_rate="0.15")
    pricing = project_cost(tariff, rule, billing, timeline, as_of=START)
    return replace(
        reference, intervals=intervals, pricing=pricing,
        terminal_indoor_band=narrow(expected[-1].end_state.indoor_temperature_c),
        terminal_tank_band=narrow(expected[-1].end_state.tank_temperature_c),
    ), expected, tariff, rule


def test_s2_milp_handles_dwell_outage_branch_switch_draw_and_tariff():
    pytest.importorskip("scipy.optimize")
    problem, expected, tariff, rule = _forced_schedule_problem()
    result = solve_s2(problem)
    assert result.status is SolveStatus.OPTIMAL
    assert validate_s2_schedule(problem, result.schedule) == ()
    for proposed, expected_step in zip(result.schedule, expected, strict=True):
        assert proposed.mode is expected_step.end_state.heat_pump_mode
        assert proposed.indoor_temperature_c == pytest.approx(expected_step.end_state.indoor_temperature_c)
        assert proposed.tank_temperature_c == pytest.approx(expected_step.end_state.tank_temperature_c)
        assert proposed.electrical.import_kwh == pytest.approx(expected_step.electrical.grid_import_kwh)
    bill = settle(
        tariff, rule, rule.effective, tuple(GridEnergy(
            row.electrical.interval, Decimal(str(row.electrical.import_kwh)), Decimal(0)
        ) for row in result.schedule), as_of=START,
    )
    assert result.tariff_cost == pytest.approx(bill.unrounded_total)
    assert result.throughput_cost == 0


def test_s2_conflicting_terminal_comfort_is_infeasible_without_a_proposal():
    pytest.importorskip("scipy.optimize")
    problem, _, _, _ = _forced_schedule_problem()
    impossible = replace(problem, terminal_tank_band=TemperatureBand(100, 101))
    result = solve_s2(impossible)
    assert result.status is SolveStatus.INFEASIBLE
    assert result.schedule == ()


def test_s2_solver_limit_cannot_publish_an_unchecked_incumbent():
    problem, _, _, _ = _forced_schedule_problem()

    class TimedOut:
        def solve(self, program, mode, settings):
            return SolverOutput(SolveStatus.LIMIT_REACHED, (0.0,) * len(program.cost), 0.0, 0.01)

    result = solve_s2(problem, solver=TimedOut())
    assert result.status is SolveStatus.LIMIT_REACHED
    assert result.schedule == ()
