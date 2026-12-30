"""Tier A to Tier B runtime bridge with circuit breaker, backoff, validation, and local fallback."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic

from .ehx_core.optimization_wire import (
    JointLoadWireRequest,
    JointLoadWireResult,
    MpcBacktestResult,
    S1WireRequest,
    S1WireResult,
    S2WireRequest,
    S2WireResult,
    ThermalCalibrationResult,
)
from .worker_client import (
    WorkerBusy,
    WorkerClient,
    WorkerError,
    WorkerHealth,
    WorkerIncompatible,
    WorkerStale,
    WorkerUnavailable,
)


@dataclass(frozen=True, slots=True)
class WorkerBridgeResult:
    source: str  # "tier_b" | "fallback"
    result: S1WireResult | S2WireResult | ThermalCalibrationResult | MpcBacktestResult | JointLoadWireResult | None
    reason: str | None = None
    elapsed_ms: float = 0.0


class WorkerBridge:
    """Bounded, advisory-only runtime coordinator over WorkerClient.

    Never issues physical commands. On worker outage, timeout, incompatibility,
    or validation failure it opens a circuit breaker and returns a safe fallback
    marker so Tier A continues operating uninterrupted.
    """

    def __init__(
        self,
        client: WorkerClient | None = None,
        *,
        failure_threshold: int = 3,
        base_backoff_s: float = 5.0,
        max_backoff_s: float = 60.0,
        max_concurrency: int = 2,
        poll_interval_s: float = 0.05,
    ) -> None:
        if failure_threshold < 1 or base_backoff_s <= 0 or max_backoff_s < base_backoff_s:
            raise ValueError("invalid circuit breaker configuration")
        self._client = client
        self._failure_threshold = failure_threshold
        self._base_backoff_s = base_backoff_s
        self._max_backoff_s = max_backoff_s
        self._poll_interval_s = poll_interval_s
        self._semaphore = asyncio.BoundedSemaphore(max(1, max_concurrency))
        self._failures = 0
        self._open_until = 0.0
        self._last_error: str | None = None
        self._last_health: WorkerHealth | None = None
        self._requests_ok = 0
        self._requests_failed = 0

    @property
    def configured(self) -> bool:
        return self._client is not None

    @property
    def circuit_open(self) -> bool:
        return monotonic() < self._open_until

    def status(self) -> dict[str, object]:
        if self._client is None:
            return {"status": "not_configured", "circuit_open": False, "capabilities": []}
        if self.circuit_open:
            state = "degraded"
        elif self._last_health is not None:
            state = "connected"
        else:
            state = "unknown"
        return {
            "status": state,
            "circuit_open": self.circuit_open,
            "consecutive_failures": self._failures,
            "last_error": self._last_error,
            "requests_ok": self._requests_ok,
            "requests_failed": self._requests_failed,
            "capabilities": list(self._last_health.capabilities) if self._last_health else [],
            "engine_version": self._last_health.engine_version if self._last_health else None,
        }

    def _record_success(self, health: WorkerHealth | None = None) -> None:
        self._failures = 0
        self._open_until = 0.0
        self._last_error = None
        self._requests_ok += 1
        if health is not None:
            self._last_health = health

    def _record_failure(self, reason: str) -> None:
        self._failures += 1
        self._last_error = reason
        self._requests_failed += 1
        if self._failures >= self._failure_threshold:
            exponent = min(self._failures - self._failure_threshold, 6)
            delay = min(self._max_backoff_s, self._base_backoff_s * (2 ** exponent))
            self._open_until = monotonic() + delay

    async def async_health(self) -> WorkerHealth | None:
        if self._client is None or self.circuit_open:
            return None
        try:
            health = await self._client.health()
        except WorkerError as exc:
            self._record_failure(type(exc).__name__)
            return None
        self._record_success(health)
        return health

    async def _run_job(
        self,
        submitter: Callable[[WorkerClient], object],
        expected_type: type,
        *,
        current_revision: Callable[[], str],
        deadline_s: float,
    ) -> WorkerBridgeResult:
        if self._client is None:
            return WorkerBridgeResult("fallback", None, "worker_not_configured")
        if self.circuit_open:
            return WorkerBridgeResult("fallback", None, "circuit_open")
        started = monotonic()
        async with self._semaphore:
            ticket = None
            try:
                async with asyncio.timeout(deadline_s):
                    health = await self._client.health()
                    self._last_health = health
                    ticket = await submitter(self._client)  # type: ignore[misc]
                    while True:
                        report = await self._client.poll(ticket, current_revision=current_revision)
                        if report.state == "succeeded":
                            # A command-shaped result is a protocol failure. Do
                            # not retry the job, cache the payload or expose it.
                            if type(report.result) is not expected_type:
                                self._record_failure("unexpected_result")
                                return WorkerBridgeResult(
                                    "fallback", None, "unexpected_result", (monotonic() - started) * 1000.0,
                                )
                            self._record_success(health)
                            return WorkerBridgeResult(
                                "tier_b", report.result, None, (monotonic() - started) * 1000.0,
                            )
                        if report.state in ("failed", "cancelled", "expired"):
                            self._record_failure(f"worker_job_{report.state}")
                            return WorkerBridgeResult(
                                "fallback", None, f"worker_job_{report.state}", (monotonic() - started) * 1000.0,
                            )
                        await asyncio.sleep(self._poll_interval_s)
            except (asyncio.CancelledError, asyncio.TimeoutError) as error:
                if ticket is not None:
                    try:
                        async with asyncio.timeout(1.0):
                            await self._client.cancel(ticket, current_revision=current_revision)
                    except (TimeoutError, WorkerError):
                        pass
                if isinstance(error, asyncio.CancelledError):
                    raise
                self._record_failure("timeout")
                return WorkerBridgeResult("fallback", None, "timeout", (monotonic() - started) * 1000.0)
            except (WorkerUnavailable, WorkerIncompatible, WorkerBusy, WorkerStale, ValueError) as exc:
                self._record_failure(type(exc).__name__)
                return WorkerBridgeResult(
                    "fallback", None, type(exc).__name__, (monotonic() - started) * 1000.0,
                )

    async def async_solve_s1(
        self, request: S1WireRequest, *, current_revision: Callable[[], str], deadline_s: float = 10.0,
    ) -> WorkerBridgeResult:
        return await self._run_job(
            lambda c: c.submit_s1_optimization(request, current_revision=current_revision, lifetime=max(1.0, deadline_s)),
            S1WireResult, current_revision=current_revision, deadline_s=deadline_s,
        )

    async def async_solve_s2(
        self, request: S2WireRequest, *, current_revision: Callable[[], str], deadline_s: float = 15.0,
    ) -> WorkerBridgeResult:
        return await self._run_job(
            lambda c: c.submit_s2_optimization(request, current_revision=current_revision, lifetime=max(1.0, deadline_s)),
            S2WireResult, current_revision=current_revision, deadline_s=deadline_s,
        )

    async def async_calibrate_thermal(
        self, samples: list[tuple[float, float, float, float]], *,
        current_revision: Callable[[], str], deadline_s: float = 10.0,
    ) -> WorkerBridgeResult:
        return await self._run_job(
            lambda c: c.submit_thermal_calibration(samples, current_revision=current_revision, lifetime=max(1.0, deadline_s)),
            ThermalCalibrationResult, current_revision=current_revision, deadline_s=deadline_s,
        )

    async def async_run_mpc_backtest(
        self, request: S1WireRequest, *, current_revision: Callable[[], str], deadline_s: float = 15.0,
    ) -> WorkerBridgeResult:
        return await self._run_job(
            lambda c: c.submit_mpc_backtest(request, current_revision=current_revision, lifetime=max(1.0, deadline_s)),
            MpcBacktestResult, current_revision=current_revision, deadline_s=deadline_s,
        )

    async def async_solve_joint_loads(
        self, request: JointLoadWireRequest, *, current_revision: Callable[[], str], deadline_s: float = 15.0,
    ) -> WorkerBridgeResult:
        return await self._run_job(
            lambda c: c.submit_joint_load_schedule(request, current_revision=current_revision, lifetime=max(1.0, deadline_s)),
            JointLoadWireResult, current_revision=current_revision, deadline_s=deadline_s,
        )
