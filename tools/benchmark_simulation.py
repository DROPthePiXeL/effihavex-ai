"""Reproduce the deterministic single-bus S1 electrical simulation workload."""

import argparse
from datetime import UTC, datetime, timedelta
import json
from math import ceil, pi, sin
from platform import platform, python_version
from random import Random
from statistics import median
from time import perf_counter, process_time
import tracemalloc

from custom_components.effihavex_ai.ehx_core import TimeInterval
from ehx_worker.digital_twin import BatteryModel, ElectricalInput, simulate_electrical


def scenario(days: int, seed: int) -> tuple[ElectricalInput, ...]:
    rng = Random(seed)
    start = datetime(2026, 12, 12, tzinfo=UTC)
    step = timedelta(minutes=15)
    inputs = []
    for slot in range(days * 96):
        begin = start + slot * step
        pv = 5 * max(0, sin((slot % 96 - 24) / 96 * 2 * pi))
        demand = 0.75 + 2 * rng.random()
        outage = days >= 3 and 270 <= slot < 289
        inputs.append(ElectricalInput(
            TimeInterval(begin, begin + step), pv, demand,
            0 if outage else 4, 0 if outage else 2,
            max(0, pv - demand), max(0, demand - pv),
        ))
    return tuple(inputs)


def benchmark(days: int, repeats: int, seed: int) -> dict:
    inputs = scenario(days, seed)
    battery = BatteryModel(10, 4, 5, 0.90, 0.80, 2)
    initial_kwh = 5
    expected = simulate_electrical(battery, initial_kwh, inputs)
    elapsed_ms = []
    cpu_ms = []
    for _ in range(repeats):
        start = perf_counter()
        cpu_start = process_time()
        result = simulate_electrical(battery, initial_kwh, inputs)
        cpu_ms.append((process_time() - cpu_start) * 1000)
        elapsed_ms.append((perf_counter() - start) * 1000)
        if result != expected:
            raise RuntimeError("seeded scenario was not deterministic")
    tracemalloc.start()
    try:
        measured_result = simulate_electrical(battery, initial_kwh, inputs)
        _, allocation_peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    if measured_result != expected:
        raise RuntimeError("allocation measurement changed the scenario outcome")
    previous_kwh = initial_kwh
    battery_residual = 0.0
    for row in expected:
        residual = row.stored_kwh - previous_kwh - row.charge_kwh + row.discharge_kwh + row.battery_loss_kwh
        battery_residual = max(battery_residual, abs(residual))
        previous_kwh = row.stored_kwh
    return {
        "platform": platform(), "python": python_version(), "seed": seed,
        "simulated_days": days, "steps": len(expected), "repeats": repeats,
        "wall_p50_ms": round(median(elapsed_ms), 6),
        "wall_p95_ms": round(sorted(elapsed_ms)[ceil(0.95 * repeats) - 1], 6),
        "process_cpu_p50_ms": round(median(cpu_ms), 6),
        "traced_python_peak_bytes": allocation_peak,
        "max_ac_residual_kwh": max(abs(row.bus_residual_kwh) for row in expected),
        "max_battery_residual_kwh": battery_residual,
        "unserved_kwh": sum(row.unserved_kwh for row in expected),
        "curtailed_kwh": sum(row.curtailed_kwh for row in expected),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, choices=range(1, 8), default=2)
    parser.add_argument("--repeats", type=int, choices=range(1, 101), default=20, metavar="1..100")
    parser.add_argument("--seed", type=int, default=4589)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.days, args.repeats, args.seed), indent=2))


if __name__ == "__main__":
    main()
