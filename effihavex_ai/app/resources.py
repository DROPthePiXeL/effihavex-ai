"""Bound the standalone Linux analysis process while keeping Ingress available."""
from __future__ import annotations

from dataclasses import asdict
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from ehx_core.compute_capability import detect_compute_capabilities


DEFAULTS = {"cpu_pct": 75, "ram_mib": 256, "gpu_pct": 0}
RANGES = {"cpu_pct": (5, 100), "ram_mib": (96, 4096), "gpu_pct": (0, 100)}
_MIB = 1024 ** 2


class BudgetError(RuntimeError):
    """A controlled worker exit. Do not retry without limits."""


def validate_resources(value: dict) -> dict:
    if not isinstance(value, dict) or set(value) != set(RANGES):
        raise ValueError("Invalid resource limits")
    if any(type(value[k]) is not int or not low <= value[k] <= high
           for k, (low, high) in RANGES.items()):
        raise ValueError("Resource value out of range")
    return dict(value)


def describe_capacity(path: Path) -> dict:
    capacity = {"linux": sys.platform.startswith("linux"), "gpu_backend": False,
                "gpu_effective_pct": 0, "defaults": DEFAULTS, "ranges": RANGES}
    try:
        # The shipped models are CPU-only. No GPU runtime or external probe is started.
        report = detect_compute_capabilities(path.parent, accelerator_probe=lambda: ())
        memory = [v for v in (report.memory_bytes, report.memory_limit_bytes) if v]
        capacity.update(logical_cpus=report.available_logical_threads,
                        quota_cores=report.cpu_quota_cores,
                        memory_mib=min(memory) // _MIB if memory else None)
    except (OSError, ValueError):
        pass
    return capacity


class CpuPacer:
    """Short CPU-time quanta with compensating waits, without banking idle time."""

    def __init__(self, percent: int):
        self.target = percent / 100
        self.cpu_start = self.cpu_mark = time.process_time()
        self.wall_start = self.wall_mark = time.monotonic()
        self.slept = 0.0

    def pace(self, *_):
        cpu = time.process_time()
        elapsed = time.monotonic() - self.wall_mark
        wait = (cpu - self.cpu_mark) / self.target - elapsed
        if wait > 0:
            time.sleep(wait)
            self.slept += wait
        self.wall_mark = time.monotonic()
        self.cpu_mark = time.process_time()

    def start(self):
        if self.target < 1:
            signal.signal(signal.SIGPROF, self.pace)
            signal.setitimer(signal.ITIMER_PROF, 0.02, 0.02)

    def finish(self):
        if self.target < 1:
            signal.setitimer(signal.ITIMER_PROF, 0)
            self.pace()
        duration = time.monotonic() - self.wall_start
        cpu = time.process_time() - self.cpu_start
        return {"elapsed_ms": round(duration * 1000), "wait_ms": round(self.slept * 1000),
                "cpu_ms": round(cpu * 1000), "cpu_avg_pct": round(100 * cpu / duration, 1) if duration else None}


def worker_main(build_source):
    """Executed only in the short-lived child. No resource changes to the HTTP server."""
    import resource
    from .config import AddonConfig
    from .mvp_pipeline import run_mvp_cycle
    from .store import MvpStore

    message = json.load(sys.stdin)
    limits = validate_resources(message["limits"])
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    ceiling = min([limits["ram_mib"] * _MIB] +
                  [v for v in (soft, hard) if v != resource.RLIM_INFINITY])
    if ceiling < RANGES["ram_mib"][0] * _MIB:
        return 73
    try:
        resource.setrlimit(resource.RLIMIT_AS, (ceiling, hard))
        pacer = CpuPacer(limits["cpu_pct"])
        pacer.start()
    except (OSError, ValueError):
        return 74
    try:
        mode = message["mode"]
        store = MvpStore(message["db"])
        config = AddonConfig(**message["config"])
        source = build_source(mode, config, store)
        result = run_mvp_cycle(source, config, store, mode=mode)
        usage = pacer.finish()
        usage.update(limits=limits, ram_limit_mib=ceiling // _MIB,
                     peak_rss_mib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
                     gpu_effective_pct=0, isolated=True)
        result["worker"] = usage
        sys.stdout.write(json.dumps(result, allow_nan=False, separators=(",", ":")))
    except MemoryError:
        return 73
    except Exception:
        return 75
    return 0


def bounded_cycle(config, store, mode, limits):
    payload = {"config": asdict(config), "db": str(store.path.resolve()),
               "mode": mode, "limits": validate_resources(limits)}
    # Keep HA credentials in the existing environment, never in arguments or output.
    entry = Path(__file__).resolve().parents[1] / "run.py"
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": "", "ROCR_VISIBLE_DEVICES": "",
           "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"}
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(entry), "--analysis-worker"],
            input=json.dumps(payload, default=str).encode(), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=env, timeout=300, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise BudgetError("worker_timeout") from exc
    if proc.returncode:
        raise BudgetError({73: "memory_limit", 74: "limits_unavailable", 75: "refresh_failed"}
                          .get(proc.returncode, "worker_stopped"))
    return json.loads(proc.stdout)
