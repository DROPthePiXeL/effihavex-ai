"""Reproduce the 48-hour S1 optimization test on the development machine."""

import json
from decimal import Decimal
from math import ceil
from statistics import median
from time import perf_counter

from custom_components.effihavex_ai.ehx_core import TimeInterval
from custom_components.effihavex_ai.ehx_core.tariffs import (
    PriceWindow, SettlementRule, TariffSchedule, project_cost,
)
from ehx_worker.digital_twin import BatteryModel
from ehx_worker.optimization import PlanningInterval, S1Problem, SolveMode, SolveStatus, solve_s1
from tools.benchmark_simulation import scenario


def reference_problem() -> S1Problem:
    source = scenario(days=2, seed=4589)
    intervals = tuple(row.interval for row in source)
    timeline = TimeInterval(intervals[0].start, intervals[-1].end)
    windows = tuple(
        PriceWindow(row.interval, "0.32" if 68 <= index % 96 < 88 else "0.12", "0.07")
        for index, row in enumerate(source)
    )
    schedule = TariffSchedule("synthetic", "s1", timeline.start, "PLN", windows, "benchmark")
    rules = SettlementRule("billing", "1", timeline, "PLN", fixed_charge="1.25", demand_rate="0.25")
    pricing = project_cost(schedule, rules, timeline, intervals, as_of=timeline.start)
    return S1Problem(
        BatteryModel(10, 4, 5, 0.9, 0.8, 2), 5,
        tuple(PlanningInterval(row.interval, row.pv_kw, row.load_kw, 4, 2) for row in source),
        pricing, throughput_cost_per_kwh="0.02",
    )


def main() -> None:
    model = reference_problem()
    reports = {}
    for mode, expected in ((SolveMode.LP_RELAXATION, SolveStatus.RELAXATION_ONLY),
                           (SolveMode.MILP, SolveStatus.OPTIMAL)):
        warm = solve_s1(model, mode=mode)
        if warm.status != expected:
            raise SystemExit(f"{mode} benchmark unavailable: {warm.status}")
        durations = []
        expected_cost = warm.objective if mode is SolveMode.MILP else warm.relaxed_bound
        for _ in range(20):
            start = perf_counter()
            result = solve_s1(model, mode=mode)
            durations.append((perf_counter() - start) * 1000)
            cost = result.objective if mode is SolveMode.MILP else result.relaxed_bound
            if (result.status is not warm.status or cost is None or expected_cost is None
                    or abs(cost - expected_cost) > Decimal("0.000001")):
                raise RuntimeError(f"{mode} returned inconsistent objectives")
        reports[mode] = {
            "status": warm.status, "wall_p50_ms": median(durations),
            "wall_p95_ms": sorted(durations)[ceil(0.95 * len(durations)) - 1],
            "objective": warm.objective, "relaxed_bound": warm.relaxed_bound, "mip_gap": warm.mip_gap,
        }
    print(json.dumps({"intervals": len(model.intervals), "repeats_per_method": 20, "results": reports},
                     indent=2, default=str))


if __name__ == "__main__":
    main()
