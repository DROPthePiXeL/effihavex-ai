"""Inspect rejected S2 incumbents offline. Leaves both policy and benchmark intact."""

from datetime import UTC, datetime
import json
from time import perf_counter
from unittest.mock import patch

import scipy
from scipy.optimize import milp
from scipy.optimize._highspy import _core

from ehx_worker.optimization import ScipyHighsSolver, SolveMode, SolverSettings, _decode_electrical
from ehx_worker.optimization_s2 import ScheduledIntervalS2, _chosen_mode, _formulate_s2
from ehx_worker.validation_s2 import validate_s2_schedule
from tools.benchmark_s2 import reference_problem


def diagnose() -> dict:
    """Capture native HiGHS evidence before the worker discards an excessive gap."""
    problem = reference_problem()
    settings = SolverSettings(time_limit_seconds=10, target_mip_gap=0.01, accepted_incumbent_gap=0.01)
    program, electrical, thermal = _formulate_s2(problem, eliminate_dominated_battery_pairs=False)
    data = {"start_utc": datetime.now(UTC).isoformat(), "slots": len(problem.intervals),
            "fixed_charge_pln_excluded_from_solver_objective": float(problem.pricing.fixed_charge)}

    def trace(*args, **kwargs):
        start = perf_counter()
        result = milp(*args, **kwargs)
        data.update(
            seconds=perf_counter() - start, scipy_status=result.status,
            limit_hit="time limit" in result.message.lower(), solver_message=result.message,
            incumbent_pln=result.fun, lower_bound_pln=result.mip_dual_bound, mip_gap=result.mip_gap,
            nodes=result.mip_node_count,
        )
        return result

    with patch("scipy.optimize.milp", side_effect=trace):
        result = ScipyHighsSolver(single_thread=True).solve(program, SolveMode.MILP, settings)
    values = result.values
    data.update(violations=None, checked_slots=0)
    if values:
        plan = _decode_electrical(problem.electrical_problem, electrical, values)
        schedule = tuple(
            ScheduledIntervalS2(step, _chosen_mode(values, cols), values[cols.indoor], values[cols.tank])
            for step, cols in zip(plan, thermal, strict=True)
        )
        data.update(violations=len(validate_s2_schedule(problem, schedule)), checked_slots=len(schedule))
    return data


if __name__ == "__main__":
    print(json.dumps({
        "scipy": scipy.__version__,
        "highs": ".".join(str(getattr(_core, f"HIGHS_VERSION_{part}")) for part in ("MAJOR", "MINOR", "PATCH")),
        "runs": [diagnose() for _ in range(3)],
    }, allow_nan=False))
