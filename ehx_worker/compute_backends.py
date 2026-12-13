"""CPU-first compute selection, benchmark hysteresis, and guarded fallback."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from math import isclose, isfinite
from threading import Lock
from time import monotonic
from typing import TYPE_CHECKING

from custom_components.effihavex_ai.ehx_core.compute import (
    BackendError, BackendErrorCode, ComputeBackend, ComputeJob, ComputeResult, Workload,
)
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval, as_utc

if TYPE_CHECKING:
    from custom_components.effihavex_ai.resource import GpuResourceBudget

_EVIDENCE_CAPACITY = 128
_EvidenceKey = tuple[str, Workload, "AcceleratorIdentity"]


def _label(value: str, field: str) -> None:
    if not isinstance(value, str) or not 1 <= len(value) <= 128 or not value.strip() or not value.isprintable():
        raise ValueError(f"{field} must be a bounded printable label")


def _metric(value: float, field: str, *, minimum: float = 0, maximum: float | None = None) -> None:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise ValueError(f"{field} is outside its numeric bounds")
    try:
        valid = isfinite(value) and value >= minimum and (maximum is None or value <= maximum)
    except OverflowError:
        valid = False
    if not valid:
        raise ValueError(f"{field} is outside its numeric bounds")


@dataclass(frozen=True, slots=True)
class AcceleratorIdentity:
    """Scope evidence to a hardware class, device, and installed driver."""

    hardware_class: str
    device_id: str
    driver_version: str

    def __post_init__(self) -> None:
        if self.hardware_class not in {"HC0", "HC1", "HC2", "HC3"}:
            raise ValueError("the hardware class must identify a supported report class")
        for field in ("device_id", "driver_version"):
            _label(getattr(self, field), field)


@dataclass(frozen=True, slots=True)
class BenchmarkEvidence:
    """One completed comparison; accelerated wall time includes its validation path."""

    benchmark_id: str
    observed_at: datetime
    backend: str
    workload: Workload
    identity: AcceleratorIdentity
    cpu_wall_seconds: float
    accelerated_wall_seconds: float
    reference_passed: bool
    accelerator_watts: float | None = None
    idle_watts: float | None = None

    def __post_init__(self) -> None:
        _label(self.benchmark_id, "benchmark_id")
        _label(self.backend, "backend")
        object.__setattr__(self, "workload", Workload(self.workload))
        object.__setattr__(self, "observed_at", as_utc(self.observed_at))
        for field in ("cpu_wall_seconds", "accelerated_wall_seconds"):
            value = getattr(self, field)
            _metric(value, field)
            if value == 0:
                raise ValueError("benchmark durations must be positive")
        if not isfinite(self.speedup):
            raise ValueError("benchmark speedup must be finite")
        for field in ("accelerator_watts", "idle_watts"):
            if (value := getattr(self, field)) is not None:
                _metric(value, field)
        if type(self.reference_passed) is not bool:
            raise ValueError("reference_passed must be a boolean")

    @property
    def speedup(self) -> float:
        return self.cpu_wall_seconds / self.accelerated_wall_seconds


@dataclass(frozen=True, slots=True)
class AccelerationPolicy:
    enabled: bool = False
    speedup_to_enable: float = 1.20
    speedup_to_disable: float = 1.05
    evidence_windows: int = 2
    maximum_concurrent_jobs: int = 1
    minimum_start_seconds: float = 1.0
    retry_cooldown_seconds: float = 60.0
    relative_tolerance: float = 1e-5
    absolute_tolerance: float = 1e-7
    vram_budget_mib: float | None = None
    maximum_utilization_percent: float | None = None
    maximum_temperature_c: float | None = None
    maximum_power_watts: float | None = None
    schedule_windows: tuple[TimeInterval, ...] = ()

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("enabled must be a boolean")
        for field in ("evidence_windows", "maximum_concurrent_jobs"):
            value = getattr(self, field)
            if type(value) is not int or value < 1:
                raise ValueError(f"{field} must be a positive integer")
        for field in ("speedup_to_enable", "speedup_to_disable"):
            _metric(getattr(self, field), field, minimum=1)
        if self.speedup_to_disable >= self.speedup_to_enable:
            raise ValueError("enable threshold must exceed the disable threshold")
        for field in (
            "minimum_start_seconds", "retry_cooldown_seconds", "relative_tolerance", "absolute_tolerance",
        ):
            _metric(getattr(self, field), field)
        if self.retry_cooldown_seconds == 0:
            raise ValueError("the retry cooldown must be positive")
        for field, minimum, maximum in (
            ("vram_budget_mib", 0, None), ("maximum_utilization_percent", 0, 100),
            ("maximum_temperature_c", -273.15, None), ("maximum_power_watts", 0, None),
        ):
            if (value := getattr(self, field)) is not None:
                _metric(value, field, minimum=minimum, maximum=maximum)
        windows = tuple(self.schedule_windows)
        if not all(isinstance(window, TimeInterval) for window in windows):
            raise ValueError("acceleration windows must be UTC TimeInterval values")
        object.__setattr__(self, "schedule_windows", windows)

    @classmethod
    def from_budget(cls, budget: GpuResourceBudget) -> AccelerationPolicy:
        """Map shared GPU settings to admission policy.

        The registry enforces concurrent reservations and admits new jobs only
        inside configured schedule windows.
        VRAM, utilization, temperature and power checks use supplied telemetry.
        Backend process limits and device isolation are separate.
        """
        return cls(
            enabled=budget.enabled,
            maximum_concurrent_jobs=budget.max_jobs,
            vram_budget_mib=budget.vram_mb,
            maximum_utilization_percent=budget.utilization_percent,
            maximum_temperature_c=budget.temperature_limit_c,
            maximum_power_watts=budget.power_limit_w,
            schedule_windows=budget.schedule_windows,
        )


@dataclass(frozen=True, slots=True)
class AcceleratorConditions:
    """Best-effort device health and pressure observations from the execution host."""

    identity: AcceleratorIdentity | None = None
    available: bool = True
    contended: bool = False
    schedule_open: bool = True
    estimated_vram_mib: float | None = None
    free_vram_mib: float | None = None
    utilization_percent: float | None = None
    temperature_c: float | None = None
    power_watts: float | None = None

    def __post_init__(self) -> None:
        for field in ("available", "contended", "schedule_open"):
            if type(getattr(self, field)) is not bool:
                raise ValueError(f"{field} must be a boolean")
        for field, minimum, maximum in (
            ("estimated_vram_mib", 0, None), ("free_vram_mib", 0, None),
            ("utilization_percent", 0, 100), ("temperature_c", -273.15, None),
            ("power_watts", 0, None),
        ):
            if (value := getattr(self, field)) is not None:
                _metric(value, field, minimum=minimum, maximum=maximum)


@dataclass(frozen=True, slots=True)
class BackendExecution:
    backend: str
    result: ComputeResult
    fallback_reason: BackendErrorCode | None = None


@dataclass(slots=True)
class _Qualification:
    latest: BenchmarkEvidence
    selected: bool = False
    good_windows: int = 0
    weak_windows: int = 0
    retry_after: float = 0.0


def _checked_result(backend: ComputeBackend, job: ComputeJob) -> ComputeResult:
    try:
        result = backend.run(job)
    except BackendError:
        raise
    except MemoryError as error:
        raise BackendError(BackendErrorCode.OUT_OF_MEMORY) from error
    except TimeoutError as error:
        raise BackendError(BackendErrorCode.TIMEOUT) from error
    except Exception as error:
        raise BackendError(BackendErrorCode.UNAVAILABLE) from error
    if (
        not isinstance(result, ComputeResult) or result.job_id != job.job_id
        or (job.workload is Workload.PORTABLE_INFERENCE and len(result.outputs) != len(job.dataset.rows))
    ):
        raise BackendError(BackendErrorCode.TOLERANCE, "Backend returned an incompatible result.")
    return result


def _utc_now() -> datetime:
    return datetime.now(UTC)


class BackendRegistry:
    """Select an explicitly requested backend only after local evidence qualifies it."""

    def __init__(
        self,
        cpu: ComputeBackend,
        accelerators: Iterable[ComputeBackend] = (),
        *,
        policy: AccelerationPolicy = AccelerationPolicy(),
        clock: Callable[[], float] = monotonic,
        utc_clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        if cpu.name != "cpu":
            raise ValueError("the CPU reference must be registered as cpu")
        self._cpu = cpu
        self._accelerators: dict[str, ComputeBackend] = {}
        for backend in accelerators:
            _label(backend.name, "backend")
            if backend.name == cpu.name or backend.name in self._accelerators:
                raise ValueError("backend names must be distinct")
            self._accelerators[backend.name] = backend
        self._policy = policy
        self._clock = clock
        self._utc_clock = utc_clock
        self._lock = Lock()
        self._qualification: OrderedDict[_EvidenceKey, _Qualification] = OrderedDict()
        self._active_jobs = 0
        self._reserved_vram_mib = 0.0
        self._last_started: float | None = None

    def observe_benchmark(self, evidence: BenchmarkEvidence) -> bool:
        """Record distinct, chronological runs. Return whether the backend is qualified."""
        backend = self._accelerators.get(evidence.backend)
        if backend is None or not backend.supports(evidence.workload) or not self._cpu.supports(evidence.workload):
            raise ValueError("benchmark backend and CPU reference must support the measured workload")
        key = (evidence.backend, evidence.workload, evidence.identity)
        with self._lock:
            qualification = self._qualification.get(key)
            if qualification is None:
                qualification = self._qualification[key] = _Qualification(evidence)
                if len(self._qualification) > _EVIDENCE_CAPACITY:
                    self._qualification.popitem(last=False)
            elif (
                evidence.observed_at <= qualification.latest.observed_at
                or evidence.benchmark_id == qualification.latest.benchmark_id
            ):
                return qualification.selected
            qualification.latest = evidence
            self._qualification.move_to_end(key)
            if not evidence.reference_passed:
                qualification.selected = False
                qualification.good_windows = qualification.weak_windows = 0
            elif evidence.speedup >= self._policy.speedup_to_enable:
                qualification.good_windows += 1
                qualification.weak_windows = 0
                if qualification.good_windows >= self._policy.evidence_windows:
                    qualification.selected = True
            elif evidence.speedup <= self._policy.speedup_to_disable:
                qualification.good_windows = 0
                qualification.weak_windows += 1
                if qualification.weak_windows >= self._policy.evidence_windows:
                    qualification.selected = False
            else:
                qualification.good_windows = qualification.weak_windows = 0
            return qualification.selected

    def latest_evidence(
        self, backend: str, workload: Workload, identity: AcceleratorIdentity,
    ) -> BenchmarkEvidence | None:
        with self._lock:
            state = self._qualification.get((backend, workload, identity))
            return state.latest if state is not None else None

    def execute(
        self, job: ComputeJob, *, accelerator: str | None = None,
        conditions: AcceleratorConditions | None = None,
    ) -> BackendExecution:
        if not self._cpu.supports(job.workload):
            raise BackendError(BackendErrorCode.UNAVAILABLE, "No CPU implementation supports this workload.")
        reference = _checked_result(self._cpu, job)
        if accelerator is None:
            return BackendExecution(self._cpu.name, reference)
        backend = self._accelerators.get(accelerator)
        if not self._policy.enabled or backend is None or not backend.supports(job.workload):
            return BackendExecution(self._cpu.name, reference, BackendErrorCode.UNAVAILABLE)
        blocked = self._conditions_failure(conditions)
        if blocked is not None:
            return BackendExecution(self._cpu.name, reference, blocked)
        assert conditions is not None and conditions.identity is not None
        key = (accelerator, job.workload, conditions.identity)
        estimated_vram_mib = conditions.estimated_vram_mib or 0.0
        blocked = self._reserve(key, estimated_vram_mib)
        if blocked is not None:
            return BackendExecution(self._cpu.name, reference, blocked)
        return self._run_accelerated(backend, job, reference, key, estimated_vram_mib)

    def _conditions_failure(self, conditions: AcceleratorConditions | None) -> BackendErrorCode | None:
        if conditions is None or not conditions.available:
            return BackendErrorCode.UNAVAILABLE
        if conditions.identity is None:
            return BackendErrorCode.DRIVER
        if conditions.contended or not conditions.schedule_open:
            return BackendErrorCode.CONTENDED
        desired = conditions.estimated_vram_mib
        budget = self._policy.vram_budget_mib
        free = conditions.free_vram_mib
        if budget is not None and (free is None or desired is None or desired > budget):
            return BackendErrorCode.OUT_OF_MEMORY
        if free is not None and (desired is None or desired > free):
            return BackendErrorCode.OUT_OF_MEMORY
        for maximum, observed in (
            (self._policy.maximum_utilization_percent, conditions.utilization_percent),
            (self._policy.maximum_temperature_c, conditions.temperature_c),
            (self._policy.maximum_power_watts, conditions.power_watts),
        ):
            if maximum is not None and (observed is None or observed > maximum):
                return BackendErrorCode.CONTENDED
        return None

    def _reserve(self, key: _EvidenceKey, estimated_vram_mib: float) -> BackendErrorCode | None:
        with self._lock:
            state = self._qualification.get(key)
            tick = self._clock()
            if state is None or not state.selected or tick < state.retry_after:
                return BackendErrorCode.UNAVAILABLE
            windows = self._policy.schedule_windows
            if windows:
                now = self._utc_clock()
                if not any(window.contains(now) for window in windows):
                    return BackendErrorCode.CONTENDED
            if self._active_jobs >= self._policy.maximum_concurrent_jobs or (
                self._last_started is not None and tick - self._last_started < self._policy.minimum_start_seconds
            ):
                return BackendErrorCode.CONTENDED
            budget = self._policy.vram_budget_mib
            if budget is not None and self._reserved_vram_mib + estimated_vram_mib > budget:
                return BackendErrorCode.OUT_OF_MEMORY
            self._active_jobs += 1
            self._reserved_vram_mib += estimated_vram_mib
            self._last_started = tick
        return None

    def _run_accelerated(
        self, backend: ComputeBackend, job: ComputeJob, reference: ComputeResult, key: _EvidenceKey,
        estimated_vram_mib: float,
    ) -> BackendExecution:
        failure: BackendErrorCode | None = None
        try:
            candidate = _checked_result(backend, job)
            if not self._matches_reference(candidate, reference):
                raise BackendError(BackendErrorCode.TOLERANCE)
            return BackendExecution(backend.name, candidate)
        except BackendError as error:
            failure = error.code
        finally:
            with self._lock:
                self._active_jobs -= 1
                self._reserved_vram_mib = (
                    max(0.0, self._reserved_vram_mib - estimated_vram_mib) if self._active_jobs else 0.0
                )
                if failure is not None and (state := self._qualification.get(key)) is not None:
                    state.retry_after = self._clock() + self._policy.retry_cooldown_seconds
                    if failure is BackendErrorCode.TOLERANCE:
                        state.selected = False
                        state.good_windows = state.weak_windows = 0
        return BackendExecution(self._cpu.name, reference, failure)

    def _matches_reference(self, candidate: ComputeResult, reference: ComputeResult) -> bool:
        return len(candidate.outputs) == len(reference.outputs) and all(
            isclose(
                value, expected, rel_tol=self._policy.relative_tolerance, abs_tol=self._policy.absolute_tolerance,
            )
            for value, expected in zip(candidate.outputs, reference.outputs, strict=True)
        )
