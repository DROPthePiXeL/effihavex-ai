"""Single-AC-bus LP and MILP qualification on synthetic inputs."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from custom_components.effihavex_ai.ehx_core.tariffs import (
    GridEnergy,
    PriceWindow,
    SettlementRule,
    TariffSchedule,
    project_cost,
    settle,
)
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval
from ehx_worker.digital_twin import BatteryModel, ElectricalInput, simulate_electrical
from ehx_worker.optimization import (
    IsolatedHighsSolver,
    OptimizationResult,
    PlanningInterval,
    S1Problem,
    ScheduledInterval,
    SolveMode,
    SolveStatus,
    SolverOutput,
    SolverSettings,
    solve_s1,
    validate_schedule,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
HOUR = timedelta(hours=1)


def _priced(
    points: tuple[PlanningInterval, ...],
    rates: tuple[tuple[str, str], ...],
    *,
    fixed: str = "0",
    demand: str = "0",
):
    intervals = tuple(item.interval for item in points)
    window = TimeInterval(intervals[0].start, intervals[-1].end)
    rules = SettlementRule(
        "example", "rule-1", window, "PLN", fixed_charge=Decimal(fixed), demand_rate=Decimal(demand),
    )
    tariff = TariffSchedule(
        "synthetic", "tariff-1", NOW, "PLN",
        tuple(PriceWindow(interval, Decimal(imp), Decimal(exp)) for interval, (imp, exp) in zip(intervals, rates)),
        "test",
    )
    return project_cost(tariff, rules, window, intervals, as_of=NOW), tariff, rules, window


def _basic_problem(*, fixed: str = "0") -> S1Problem:
    point = PlanningInterval(TimeInterval(NOW, NOW + HOUR), 0.0, 1.0, 3.0, 3.0)
    return S1Problem(
        BatteryModel(4.0, 2.0, 2.0, 1.0, 1.0, reserve_kwh=0.1),
        1.0, (point,), _priced((point,), (("1", "0"),), fixed=fixed)[0],
    )


class FixtureSolver:
    def __init__(self, output: SolverOutput) -> None:
        self.output = output

    def solve(self, _program, _mode, _settings) -> SolverOutput:
        return self.output


def _incumbent(*, status: SolveStatus = SolveStatus.LIMIT_REACHED, gap: float = 0.005) -> SolverOutput:
    # Peak, directional grid and battery energy, curtailment, state, and binary directions.
    return SolverOutput(status, (1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0), 1.0, gap)


def test_time_limit_requires_explicit_feasible_incumbent_policy() -> None:
    problem = _basic_problem()
    paused = FixtureSolver(_incumbent())
    assert solve_s1(problem, solver=paused).status is SolveStatus.LIMIT_REACHED
    settings = SolverSettings(accepted_incumbent_gap=0.01)
    qualified = solve_s1(problem, solver=paused, settings=settings)
    assert qualified.status is SolveStatus.FEASIBLE_LIMIT
    assert qualified.objective == Decimal("1.0")
    assert validate_schedule(problem, qualified.schedule) == ()

    outside_gap = FixtureSolver(_incumbent(gap=0.03))
    invalid_gap = FixtureSolver(_incumbent(gap=float("nan")))
    for solver in (outside_gap, invalid_gap, FixtureSolver(SolverOutput(SolveStatus.LIMIT_REACHED))):
        response = solve_s1(problem, solver=solver, settings=settings)
        assert response.status is SolveStatus.LIMIT_REACHED and response.schedule == ()


def test_reported_objective_does_not_hide_behind_fixed_charge() -> None:
    problem = _basic_problem(fixed="10000000000")
    liar = FixtureSolver(replace(_incumbent(status=SolveStatus.OPTIMAL), objective=0.75))
    outcome = solve_s1(problem, solver=liar)
    assert outcome.status is SolveStatus.INVALID_SOLUTION
    assert outcome.violations[0].code == "objective_mismatch"


def test_independent_validator_rejects_simultaneity_even_when_balance_is_exact() -> None:
    problem = _basic_problem()
    # Equal opposing flows meet both net AC balance and an ideal battery transition.
    values = (2.0, 2.0, 1.0, 1.0, 1.0, 0.0, 1.0, 1.0, 1.0)
    bad = FixtureSolver(SolverOutput(SolveStatus.OPTIMAL, values, 2.0))
    result = solve_s1(problem, solver=bad)
    assert result.status is SolveStatus.INVALID_SOLUTION
    assert result.schedule == ()
    assert {issue.code for issue in result.violations} == {"grid_directions", "battery_directions"}


def test_independent_validator_checks_bms_curtailment_temporal_and_terminal_bounds() -> None:
    base = _basic_problem()
    point = replace(base.intervals[0], bms_charge_limit_kw=0.5, curtailment_allowed=False)
    problem = replace(base, intervals=(point,))
    bad = ScheduledInterval(
        TimeInterval(point.interval.end, point.interval.end + HOUR), 0.0, 999.0, 1.0,
        2.0, 2.0, 0.0,
    )
    assert {
        "interval_mismatch", "ac_balance", "export_limit", "charge_limit", "pv_curtailment",
        "battery_bounds", "battery_directions", "terminal_reserve",
    } <= {issue.code for issue in validate_schedule(problem, (bad,))}


def test_milp_arbitrage_matches_analytical_cost_and_twin_energy() -> None:
    pytest.importorskip("scipy.optimize")
    points = (
        PlanningInterval(TimeInterval(NOW, NOW + HOUR), 0, 0, 3, 0),
        PlanningInterval(TimeInterval(NOW + HOUR, NOW + 2 * HOUR), 0, 2, 3, 0),
    )
    pricing, tariff, rule, period = _priced(points, (("0.1", "0"), ("1", "0")), fixed="0.5")
    battery = BatteryModel(3, 3, 3, 0.8, 0.8)
    problem = S1Problem(battery, 0, points, pricing, throughput_cost_per_kwh=Decimal("0.05"))
    result = solve_s1(problem)
    assert result.status is SolveStatus.OPTIMAL
    assert validate_schedule(problem, result.schedule) == ()
    assert result.schedule[0].import_kwh == pytest.approx(3.0)
    assert result.schedule[1].discharge_kwh == pytest.approx(1.92)
    assert result.schedule[-1].stored_kwh == pytest.approx(0.0)
    assert result.tariff_cost == pytest.approx(Decimal("0.88"))
    assert result.throughput_cost == pytest.approx(Decimal("0.246"))
    assert result.objective == pytest.approx(Decimal("1.126"))
    simulated = simulate_electrical(
        battery, problem.initial_kwh,
        tuple(ElectricalInput(
            item.interval, item.pv_kw, item.load_kw, item.import_limit_kw, item.export_limit_kw,
            row.charge_kwh, row.discharge_kwh,
        ) for item, row in zip(points, result.schedule, strict=True)),
    )
    for planned, observed in zip(result.schedule, simulated, strict=True):
        assert planned.stored_kwh == pytest.approx(observed.stored_kwh)
        assert planned.import_kwh == pytest.approx(observed.grid_import_kwh)
    utility = settle(
        tariff, rule, period, tuple(
            GridEnergy(item.interval, Decimal(str(item.import_kwh)), Decimal(str(item.export_kwh)))
            for item in result.schedule
        ), as_of=NOW,
    )
    assert utility.unrounded_total == result.tariff_cost
    assert utility.amount_due == Decimal("0.88")


def test_milp_blocks_negative_price_loss_loop_and_lp_only_returns_bound() -> None:
    pytest.importorskip("scipy.optimize")
    point = PlanningInterval(TimeInterval(NOW, NOW + HOUR), 0, 0, 5, 0)
    problem = S1Problem(
        BatteryModel(1, 1, 1, 0.8, 0.8), 1, (point,), _priced((point,), (("-1", "0"),))[0],
    )
    milp = solve_s1(problem)
    lp = solve_s1(problem, mode=SolveMode.LP_RELAXATION)
    assert milp.status is SolveStatus.OPTIMAL and milp.objective == 0
    assert milp.schedule[0].charge_kwh == milp.schedule[0].discharge_kwh == 0
    assert lp.status is SolveStatus.RELAXATION_ONLY and lp.relaxed_bound < 0
    assert lp.schedule == ()


def test_grid_exclusivity_infeasibility_and_zero_export() -> None:
    pytest.importorskip("scipy.optimize")
    source = PlanningInterval(TimeInterval(NOW, NOW + HOUR), 0, 0, 2, 2)
    battery = BatteryModel(1, 0, 0, 1, 1)
    price = _priced((source,), (("0.1", "1.0"),))[0]
    problem = S1Problem(battery, 1, (source,), price)
    result = solve_s1(problem)
    assert result.status is SolveStatus.OPTIMAL
    assert result.schedule[0].import_kwh == result.schedule[0].export_kwh == 0

    sunny = replace(source, pv_kw=3, export_limit_kw=0)
    curtailed = solve_s1(replace(problem, intervals=(sunny,)))
    assert curtailed.status is SolveStatus.OPTIMAL and curtailed.schedule[0].curtailed_kwh == 3
    infeasible = solve_s1(replace(problem, intervals=(replace(sunny, curtailment_allowed=False),)))
    assert infeasible == OptimizationResult(SolveStatus.INFEASIBLE)


def reference_problem() -> S1Problem:
    step = timedelta(minutes=15)
    points, rates = [], []
    for index in range(192):
        slot = index % 96
        pv = max(0, 1 - abs(slot - 50) / 23) * 3
        load = 0.4 + (0.6 if 68 <= slot < 88 else 0)
        interval = TimeInterval(NOW + index * step, NOW + (index + 1) * step)
        points.append(PlanningInterval(interval, pv, load, 5.0, 2.0))
        rates.append(("0.32" if 68 <= slot < 88 else "0.12", "0.07"))
    battery = BatteryModel(5, 2.5, 2.0, 0.9, 0.95, reserve_kwh=1.0)
    return S1Problem(
        battery, 2.0, tuple(points), _priced(tuple(points), tuple(rates), demand="0.25")[0],
        throughput_cost_per_kwh=Decimal("0.02"),
    )


def test_48_hour_15_minute_reference_model() -> None:
    pytest.importorskip("scipy.optimize")
    problem = reference_problem()
    milp = solve_s1(problem)
    lp = solve_s1(problem, mode=SolveMode.LP_RELAXATION)
    assert milp.status is SolveStatus.OPTIMAL
    assert len(milp.schedule) == 192
    assert milp.schedule[-1].stored_kwh >= problem.terminal_min_kwh - 1e-7
    assert lp.status is SolveStatus.RELAXATION_ONLY
    assert lp.relaxed_bound <= milp.objective + Decimal("0.000001")
    assert validate_schedule(problem, milp.schedule) == ()


def test_wall_limit_kills_solver_startup_and_returns_no_schedule() -> None:
    pytest.importorskip("scipy.optimize")
    response = solve_s1(
        reference_problem(), settings=SolverSettings(time_limit_seconds=0.000001),
        solver=IsolatedHighsSolver(startup_grace_seconds=0),
    )
    assert response == OptimizationResult(SolveStatus.LIMIT_REACHED)
