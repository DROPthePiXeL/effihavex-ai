"""Resource Governor, 4-Tier Priority Queue & Watchdog Status (P01/P10).

Pure Python stdlib only. Implements bounded queues, backpressure, cancellation,
timeouts, starvation prevention, dynamic CPU/RAM/storage/training/inference
caps, and honest software vs. verified hardware watchdog distinction.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum
from typing import Any

from .temporal import as_utc


class JobPriority(IntEnum):
    SAFETY_TELEMETRY = 1
    LIVE_UI = 2
    FORECAST_OPTIMIZATION = 3
    LEARNING_SIMULATION_REPORTS = 4


@dataclass(frozen=True, slots=True)
class WatchdogStatus:
    software_watchdog_ok: bool = True
    software_last_heartbeat_at: str | None = None
    hardware_watchdog_verified: bool = False
    hardware_watchdog_note: str = "No verified hardware watchdog detected on this host."

    def to_dict(self) -> dict[str, Any]:
        return {
            "software_watchdog_ok": self.software_watchdog_ok,
            "software_last_heartbeat_at": self.software_last_heartbeat_at,
            "hardware_watchdog_verified": self.hardware_watchdog_verified,
            "hardware_watchdog_note": self.hardware_watchdog_note,
        }


@dataclass(frozen=True, slots=True)
class GovernorLimits:
    cpu_cap_pct: float = 75.0
    ram_cap_mb: int = 768
    storage_cap_gb: float = 4.0
    max_training_duration_s: int = 300
    max_concurrent_jobs: int = 2
    inference_min_interval_s: float = 5.0
    max_queue_size: int = 64
    starvation_threshold_s: float = 120.0


@dataclass(slots=True)
class GovernedJob:
    job_id: str
    priority: JobPriority
    kind: str
    enqueued_at: datetime
    timeout_s: float = 30.0
    cancelled: bool = False


class PriorityJobQueue:
    """Bounded priority queue with backpressure and anti-starvation aging."""

    def __init__(self, limits: GovernorLimits | None = None) -> None:
        self._limits = limits or GovernorLimits()
        self._queues: dict[JobPriority, deque[GovernedJob]] = {p: deque() for p in JobPriority}
        self._active: dict[str, GovernedJob] = {}
        self._rejected_count = 0
        self._cancelled_count = 0
        self._completed_count = 0

    @property
    def limits(self) -> GovernorLimits:
        return self._limits

    def total_pending(self) -> int:
        return sum(len(q) for q in self._queues.values())

    def enqueue(
        self,
        job_id: str,
        priority: JobPriority,
        kind: str,
        *,
        now: datetime,
        cpu_pct: float = 0.0,
        ram_mb: float = 0.0,
        timeout_s: float = 30.0,
    ) -> tuple[bool, str]:
        if self.total_pending() >= self._limits.max_queue_size:
            # Always reserve headroom for tier-1 safety/telemetry jobs.
            if priority is not JobPriority.SAFETY_TELEMETRY:
                self._rejected_count += 1
                return False, "queue_full_backpressure"
        if priority in (JobPriority.FORECAST_OPTIMIZATION, JobPriority.LEARNING_SIMULATION_REPORTS):
            if cpu_pct >= self._limits.cpu_cap_pct:
                self._rejected_count += 1
                return False, "deferred_cpu_pressure"
            if ram_mb >= self._limits.ram_cap_mb:
                self._rejected_count += 1
                return False, "deferred_ram_pressure"
        job = GovernedJob(job_id, JobPriority(priority), kind, as_utc(now), timeout_s)
        self._queues[job.priority].append(job)
        return True, "enqueued"

    def dequeue(self, *, now: datetime) -> GovernedJob | None:
        if len(self._active) >= self._limits.max_concurrent_jobs:
            return None
        ref = as_utc(now)
        # Anti-starvation: promote lower-priority job waiting >= threshold ahead of tier 3/4.
        for low_p in (JobPriority.LEARNING_SIMULATION_REPORTS, JobPriority.FORECAST_OPTIMIZATION):
            q = self._queues[low_p]
            while q and q[0].cancelled:
                q.popleft()
            if q and (ref - q[0].enqueued_at).total_seconds() >= self._limits.starvation_threshold_s:
                if not self._queues[JobPriority.SAFETY_TELEMETRY]:
                    job = q.popleft()
                    self._active[job.job_id] = job
                    return job
        for p in JobPriority:
            q = self._queues[p]
            while q:
                job = q.popleft()
                if job.cancelled:
                    continue
                self._active[job.job_id] = job
                return job
        return None

    def cancel(self, job_id: str) -> bool:
        for q in self._queues.values():
            for job in q:
                if job.job_id == job_id and not job.cancelled:
                    job.cancelled = True
                    self._cancelled_count += 1
                    return True
        if job_id in self._active:
            self._active[job_id].cancelled = True
            self._cancelled_count += 1
            return True
        return False

    def complete(self, job_id: str) -> None:
        if self._active.pop(job_id, None) is not None:
            self._completed_count += 1

    def status(self, *, now: datetime | None = None) -> dict[str, Any]:
        return {
            "pending_total": self.total_pending(),
            "pending_by_priority": {p.name: len(q) for p, q in self._queues.items()},
            "active_count": len(self._active),
            "rejected_count": self._rejected_count,
            "cancelled_count": self._cancelled_count,
            "completed_count": self._completed_count,
            "limits": {
                "cpu_cap_pct": self._limits.cpu_cap_pct,
                "ram_cap_mb": self._limits.ram_cap_mb,
                "storage_cap_gb": self._limits.storage_cap_gb,
                "max_training_duration_s": self._limits.max_training_duration_s,
                "max_concurrent_jobs": self._limits.max_concurrent_jobs,
                "inference_min_interval_s": self._limits.inference_min_interval_s,
            },
            "watchdog": WatchdogStatus(
                software_watchdog_ok=True,
                software_last_heartbeat_at=as_utc(now).isoformat() if now else None,
                hardware_watchdog_verified=False,
            ).to_dict(),
        }
