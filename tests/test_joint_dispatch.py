"""Cross-check constrained AC consumption in the worker battery and thermal formulations."""
from dataclasses import replace
from decimal import Decimal

import pytest

from custom_components.effihavex_ai.ehx_core.tariffs import (
    PriceWindow, SettlementRule, TariffSchedule, project_cost,
)
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval
from ehx_worker.joint_dispatch import solve_joint
from ehx_worker.optimization import SolveStatus, SolverOutput
from tools.benchmark_s2 import START, reference_problem


def _case():
    source = reference_problem()
    points = source.intervals[:8]
    slots = tuple(p.electrical.interval for p in points)
    span = TimeInterval(START, slots[-1].end)
    tariff = TariffSchedule("grid", "1", START, "PLN", tuple(
        PriceWindow(s, "0.5" if i < 4 else "0.1", "0") for i, s in enumerate(slots)
    ), "fixture")
    rule = SettlementRule("billing", "1", span, "PLN", demand_rate="0.05")
    problem = replace(source, intervals=points, pricing=project_cost(tariff, rule, span, slots, as_of=START))
    load = dict(id="ev", name="EV", power_kw="1", rated_kw="2", priority=8, earliest_minute=0,
                latest_minute=120, allowed=[], forbidden=[[0, 15]], duration_minutes=60, interruptible=True,
                min_run_minutes=30, min_down_minutes=30, daily_kwh="1")
    settings = dict(horizon_hours=2, step_minutes=15, objective="cost", import_limit_kw="5",
                    export_limit_kw="2", max_load_kw="6", weights=dict(cost=1, pv=0, independence=0, peak=0, comfort=0),
                    loads=[load, {**load, "id": "washer", "interruptible": False, "latest_minute": 75}])
    return problem, settings


@pytest.mark.parametrize("thermal", [True, False])
def test_ev_deadline_and_heat_with_storage(thermal):
    pytest.importorskip("scipy.optimize")
    problem, settings = _case()
    result = solve_joint(problem if thermal else problem.electrical_problem, settings)
    assert result.status == SolveStatus.OPTIMAL
    runs = dict(result.runs)
    assert runs["washer"] == (1, 2, 3, 4)
    assert len(runs["ev"]) == 4 and 0 not in runs["ev"]
    assert result.tariff_cost + result.throughput_cost == result.objective
    steps = [s.electrical if thermal else s for s in result.schedule]
    assert steps[-1].stored_kwh >= problem.initial.stored_kwh - 1e-6
    for i, step in enumerate(steps):
        hp = 0 if not thermal or result.schedule[i].mode.value == "off" else 1.25
        demand = 0.55 + hp + sum(i in v for v in runs.values())
        assert step.import_kwh - step.export_kwh + step.discharge_kwh - step.charge_kwh == pytest.approx(demand / 4)
        assert not (step.discharge_kwh > 0 and step.charge_kwh > 0)
    if thermal:
        assert all(18.5 <= row.indoor_temperature_c <= 23.5 and 39 <= row.tank_temperature_c <= 61
                   for row in result.schedule)


def test_failed_solver_never_publishes_invalid_jobs():
    problem, settings = _case()

    class Bad:
        def solve(self, program, mode, settings):
            return SolverOutput(SolveStatus.OPTIMAL, (0.0,) * len(program.cost), objective=0)

    result = solve_joint(problem, settings, solver=Bad())
    assert result.status == SolveStatus.INVALID_SOLUTION and not result.schedule and not result.runs
    with pytest.raises(ValueError):
        solve_joint(problem, {**settings, "step_minutes": 30})
    settings["loads"][0]["daily_kwh"] = "2"
    assert solve_joint(problem, settings).status == SolveStatus.INFEASIBLE
