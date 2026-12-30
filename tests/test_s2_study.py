"""Tests for WP8.2 S2 tightened formulation, rolling MPC, and 1R1C vs 2R2C comparison."""

from __future__ import annotations

from ehx_worker.optimization import SolverSettings, SolveStatus
from ehx_worker.optimization_s2 import solve_s2, solve_s2_mpc
from ehx_worker.validation_s2 import validate_s2_schedule
from tools.benchmark_s2 import reference_problem
from tools.benchmark_s2_study import _compare_1r1c_vs_2r2c, _simulate_rule_based


def test_s2_tightened_on_integer_is_feasible_with_zero_violations():
    problem = reference_problem()
    res = solve_s2(
        problem,
        settings=SolverSettings(time_limit_seconds=8.0, target_mip_gap=0.01, accepted_incumbent_gap=0.10),
    )
    assert res.status in (SolveStatus.OPTIMAL, SolveStatus.FEASIBLE_LIMIT)
    assert res.schedule
    assert validate_s2_schedule(problem, res.schedule) == ()
    assert res.objective is not None
    # Strictly beats simple causal thermostat baseline while obeying all comfort bounds.
    baseline = _simulate_rule_based(problem)
    assert float(res.objective) < float(baseline["objective_pln"])  # type: ignore[arg-type]


def test_s2_rolling_mpc_produces_valid_48h_schedule():
    problem = reference_problem()
    res = solve_s2_mpc(
        problem,
        window_intervals=96,
        settings=SolverSettings(time_limit_seconds=5.0, target_mip_gap=0.01, accepted_incumbent_gap=0.15),
    )
    assert res.status in (SolveStatus.OPTIMAL, SolveStatus.FEASIBLE_LIMIT)
    assert len(res.schedule) == len(problem.intervals)
    assert validate_s2_schedule(problem, res.schedule) == ()


def test_1r1c_vs_2r2c_comparison_is_physically_consistent():
    problem = reference_problem()
    cmp = _compare_1r1c_vs_2r2c(problem)
    assert cmp["intervals"] == 192
    assert cmp["max_1r1c_energy_residual_kwh"] < 1e-9  # type: ignore[operator]
    assert abs(cmp["end_2r2c_slab_c"] - cmp["end_2r2c_air_c"]) < 10.0  # type: ignore[operator]
