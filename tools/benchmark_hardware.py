"""Measure independent CPU jobs on the hardware class actually running them."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from math import ceil
import os
from pathlib import Path
from statistics import median
import subprocess
from time import perf_counter

from custom_components.effihavex_ai.ehx_core.compute_capability import (
    AcceleratorDevice, AcceleratorKind, detect_compute_capabilities,
)
from ehx_worker.optimization import SolverSettings, solve_s1
from ehx_worker.optimization_s2 import solve_s2
from tools.benchmark_optimization import reference_problem as reference_s1
from tools.benchmark_s2 import reference_problem as reference_s2


def nvidia_inventory() -> tuple[AcceleratorDevice, ...]:
    candidates = (
        Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/nvidia-smi.exe",
    ) if os.name == "nt" else (Path("/usr/bin/nvidia-smi"), Path("/usr/lib/wsl/lib/nvidia-smi"))
    executable = next((path for path in candidates if path.is_file()), None)
    if executable is None:
        return ()
    try:
        result = subprocess.run(
            [str(executable), "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, check=True, timeout=3, text=True,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except (OSError, subprocess.SubprocessError):
        return ()
    devices = []
    for row in csv.reader(result.stdout.splitlines(), skipinitialspace=True):
        if len(row) == 3 and row[2].isdecimal():
            devices.append(AcceleratorDevice(
                "NVIDIA", row[0], AcceleratorKind.DISCRETE_GPU, int(row[2]) * 1024**2,
                row[1], "nvidia-smi", verified=True,
            ))
    return tuple(devices)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=("s1", "s2"), default="s1")
    parser.add_argument("--workers", type=int, nargs="+", default=[1])
    parser.add_argument("--repeats", type=int, default=4)
    parser.add_argument("--accepted-gap", type=float)
    args = parser.parse_args()
    capabilities = detect_compute_capabilities(accelerator_probe=nvidia_inventory)
    if not 1 <= args.repeats <= 64 or any(
        not 1 <= workers <= min(args.repeats, capabilities.compute_thread_budget) for workers in args.workers
    ):
        parser.error("job count and worker count must fit the measured available compute capacity")
    if args.scenario == "s1":
        problem, solve = reference_s1(), solve_s1
    else:
        problem, solve = reference_s2(), solve_s2
    settings = SolverSettings(accepted_incumbent_gap=args.accepted_gap)

    def time_job(_):
        start = perf_counter()
        result = solve(problem, settings=settings)
        return (perf_counter() - start), result

    warm = solve(problem, settings=settings)
    runs = []
    for workers in args.workers:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            start = perf_counter()
            observations = tuple(pool.map(time_job, range(args.repeats)))
            elapsed = perf_counter() - start
        durations = sorted(duration for duration, _ in observations)
        runs.append({
            "workers": workers,
            "elapsed_seconds": elapsed,
            "completed_jobs_per_second": len(observations) / elapsed,
            "job_wall_p50_seconds": median(durations),
            "job_wall_p95_seconds": durations[ceil(0.95 * len(durations)) - 1],
            "outcomes": [{"status": result.status, "objective": result.objective, "gap": result.mip_gap}
                         for _, result in observations],
        })
    print(json.dumps({
        "scenario": args.scenario.upper(), "host": capabilities.as_dict(), "backend": "cpu",
        "threads_per_solve": 1, "warmup_status": warm.status,
        "idle_watts": None, "active_watts": None, "runs": runs,
    }, indent=2, default=str))


if __name__ == "__main__":
    main()
