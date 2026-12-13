"""Reproduce the 48-hour S2 optimization and check every proposed interval."""

import argparse
from datetime import UTC, datetime, timedelta
import json
from math import ceil, pi, sin
from statistics import median
from time import perf_counter

from custom_components.effihavex_ai.ehx_core import TimeInterval
from custom_components.effihavex_ai.ehx_core.tariffs import (
    PriceWindow, SettlementRule, TariffSchedule, project_cost,
)
from ehx_worker.digital_twin import BatteryModel
from ehx_worker.optimization import PlanningInterval, SolveStatus, SolverSettings
from ehx_worker.optimization_s2 import PlanningIntervalS2, S2Problem, TemperatureBand, solve_s2
from ehx_worker.scenario_s2 import HeatPumpMode, HeatPumpModel, HotWaterTank, S2State, S2System
from ehx_worker.thermal import ThermalModel
from ehx_worker.validation_s2 import validate_s2_schedule


START = datetime(2026, 12, 12, tzinfo=UTC)
STEP = timedelta(minutes=15)


def reference_problem() -> S2Problem:
    """Provide constant-COP, mixed-tank and bounded synthetic inputs."""
    indoor = TemperatureBand(18.5, 23.5)
    hot_water = TemperatureBand(39, 61)
    slots, prices = [], []
    for index in range(192):
        begin = START + index * STEP
        interval = TimeInterval(begin, begin + STEP)
        hour = index % 96 / 4
        daylight = max(0.0, sin(pi * (hour - 6) / 12))
        evening = 17 <= hour < 22
        slots.append(PlanningIntervalS2(
            PlanningInterval(interval, 3.2 * daylight, 0.55 + 0.45 * evening, 5, 2),
            7.5 + 4 * daylight, 18, 12, indoor, hot_water,
            water_draw_l=24 if hour in (7, 18.5) else 0,
            solar_kw=0.55 * daylight, internal_kw=0.3,
            heat_pump_available=not 101 <= index < 103,
        ))
        prices.append(PriceWindow(interval, "0.29" if evening else "0.14", "0.05"))
    billing = TimeInterval(START, slots[-1].electrical.interval.end)
    schedule = TariffSchedule("synthetic", "S2-1", START, "PLN", tuple(prices), "reference benchmark")
    rules = SettlementRule("billing", "1", billing, "PLN", fixed_charge="1.25", demand_rate="0.20")
    pricing = project_cost(schedule, rules, billing, tuple(item.interval for item in prices), as_of=START)
    system = S2System(
        BatteryModel(7, 3, 3, 0.90, 0.92, 1),
        ThermalModel.configured(resistance_k_per_kw=5, capacitance_kwh_per_k=4),
        HotWaterTank(220, ThermalModel.configured(resistance_k_per_kw=70, capacitance_kwh_per_k=0.30)),
        HeatPumpModel(1.25, 3.6, 3.0, 3 * STEP, 2 * STEP),
    )
    initial = S2State(START, 3, 20.25, 50, HeatPumpMode.OFF, 2 * STEP)
    return S2Problem(
        system, initial, tuple(slots), pricing,
        throughput_cost_per_kwh="0.02", terminal_indoor_band=TemperatureBand(19.25, 22.0),
        terminal_tank_band=TemperatureBand(45, 59),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, choices=range(1, 21), default=3, metavar="1..20")
    parser.add_argument("--accepted-gap", type=float, default=None)
    parser.add_argument("--deadline", type=float, default=10)
    args = parser.parse_args()
    problem = reference_problem()
    settings = SolverSettings(time_limit_seconds=args.deadline, accepted_incumbent_gap=args.accepted_gap)
    warm = solve_s2(problem, settings=settings)
    allowed = (SolveStatus.OPTIMAL, SolveStatus.FEASIBLE_LIMIT)
    if warm.status not in allowed:
        raise SystemExit(f"S2 returned {warm.status}, MIP gap {warm.mip_gap}, violations {warm.violations}")
    durations = []
    reports = []
    for _ in range(args.repeats):
        start = perf_counter()
        solution = solve_s2(problem, settings=settings)
        durations.append((perf_counter() - start) * 1000)
        if solution.status not in allowed or validate_s2_schedule(problem, solution.schedule):
            raise SystemExit(f"S2 benchmark returned an invalid or unavailable plan: {solution.status}")
        reports.append({
            "status": solution.status, "objective": solution.objective, "mip_gap": solution.mip_gap,
            "active_space_slots": sum(item.mode is HeatPumpMode.SPACE for item in solution.schedule),
            "active_dhw_slots": sum(item.mode is HeatPumpMode.HOT_WATER for item in solution.schedule),
            "terminal_indoor_c": solution.schedule[-1].indoor_temperature_c,
            "terminal_tank_c": solution.schedule[-1].tank_temperature_c,
        })
    print(json.dumps({
        "intervals": len(problem.intervals), "repeats": args.repeats,
        "wall_p50_ms": median(durations), "wall_p95_ms": sorted(durations)[ceil(0.95 * len(durations)) - 1],
        "results": reports,
    }, indent=2, default=str))


if __name__ == "__main__":
    main()
