"""CPU execution, measured backend selection, and accelerator fallback paths."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from queue import Queue
from threading import Event

import pytest

from custom_components.effihavex_ai.ehx_core.compute import (
    BackendError, BackendErrorCode, ComputeJob, ComputeResult, DatasetFeature,
    DatasetPurpose, DatasetSnapshot, TrainingJob, Workload,
)
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval
from custom_components.effihavex_ai.resource import GpuResourceBudget
from ehx_worker.compute_backends import (
    AccelerationPolicy, AcceleratorConditions, AcceleratorIdentity, BackendRegistry, BenchmarkEvidence,
)
from ehx_worker.portable_inference import CPUBackend, train_linear


_START = datetime(2026, 12, 12, tzinfo=UTC)
_IDENTITY = AcceleratorIdentity("HC3", "test-device", "test-driver")
_CONDITIONS = AcceleratorConditions(_IDENTITY)


def _dataset(purpose, features, rows):
    return DatasetSnapshot.from_rows(
        purpose=purpose, features=features, rows=rows,
        source_id="test-series", pseudonym_key=bytes(32),
    )


def _job() -> ComputeJob:
    dataset = _dataset(
        DatasetPurpose.PORTABLE_INFERENCE, (DatasetFeature.PV_POWER_KW,), ((1.0,), (2.0,)),
    )
    return ComputeJob("test-job", Workload.PORTABLE_INFERENCE, dataset)


def _benchmark(index, speedup=2.0, *, correct=True, identity=_IDENTITY) -> BenchmarkEvidence:
    return BenchmarkEvidence(
        f"run-{index}", _START + timedelta(seconds=index), "cuda", Workload.PORTABLE_INFERENCE,
        identity, speedup, 1.0, correct, accelerator_watts=31.0, idle_watts=10.0,
    )


class FixtureBackend:
    def __init__(self, name, *, error=None, outputs=(1.0, 2.0), run_hook=None):
        self.name = name
        self.error = error
        self.outputs = outputs
        self.run_hook = run_hook
        self.calls = 0

    def supports(self, workload):
        return workload is Workload.PORTABLE_INFERENCE

    def run(self, job):
        self.calls += 1
        if self.run_hook is not None:
            self.run_hook()
        if self.error is not None:
            raise self.error
        return ComputeResult(job.job_id, self.outputs)


def _qualified(gpu, **policy_kwargs):
    registry = BackendRegistry(
        FixtureBackend("cpu"), (gpu,), policy=AccelerationPolicy(enabled=True, **policy_kwargs),
    )
    assert not registry.observe_benchmark(_benchmark(1))
    assert registry.observe_benchmark(_benchmark(2))
    return registry


def test_real_cpu_backend_runs_portable_model_without_an_accelerator() -> None:
    data = _dataset(
        DatasetPurpose.FORECAST_TRAINING, (DatasetFeature.PV_POWER_KW, DatasetFeature.LOAD_POWER_KW),
        ((0.0, 2.0), (1.0, 5.0), (2.0, 8.0)),
    )
    model = train_linear(TrainingJob("training", data, DatasetFeature.LOAD_POWER_KW))
    job = replace(_job(), model=model)
    registry = BackendRegistry(CPUBackend())
    report = registry.execute(job)
    assert report.backend == "cpu" and report.fallback_reason is None
    assert report.result.outputs == (5.0, 8.0)
    assert registry.execute(job) == report


def test_disabled_acceleration_hysteresis_and_evidence_identity() -> None:
    gpu = FixtureBackend("cuda")
    default = BackendRegistry(FixtureBackend("cpu"), (gpu,))
    default.observe_benchmark(_benchmark(1))
    default.observe_benchmark(_benchmark(2))
    assert default.execute(_job(), accelerator="cuda", conditions=_CONDITIONS).backend == "cpu"
    assert gpu.calls == 0

    registry = BackendRegistry(
        FixtureBackend("cpu"), (gpu,),
        policy=AccelerationPolicy(enabled=True, minimum_start_seconds=0),
    )
    assert registry.execute(_job(), accelerator="cuda", conditions=_CONDITIONS).backend == "cpu"
    assert not registry.observe_benchmark(_benchmark(1))
    assert not registry.observe_benchmark(_benchmark(1))
    assert registry.observe_benchmark(_benchmark(2))
    assert registry.execute(_job(), accelerator="cuda", conditions=_CONDITIONS).backend == "cuda"
    other_device = replace(_IDENTITY, device_id="second-device")
    upgraded_driver = replace(_IDENTITY, driver_version="new-driver")
    for changed in (other_device, upgraded_driver, replace(_IDENTITY, hardware_class="HC2")):
        result = registry.execute(_job(), accelerator="cuda", conditions=AcceleratorConditions(changed))
        assert result.fallback_reason is BackendErrorCode.UNAVAILABLE
    assert registry.observe_benchmark(_benchmark(3, speedup=1.10))
    assert registry.observe_benchmark(_benchmark(4, speedup=1.02))
    assert not registry.observe_benchmark(_benchmark(5, speedup=1.02))
    assert registry.latest_evidence("cuda", Workload.PORTABLE_INFERENCE, _IDENTITY) == _benchmark(5, speedup=1.02)
    assert registry.execute(_job(), accelerator="cuda", conditions=_CONDITIONS).backend == "cpu"
    assert not registry.observe_benchmark(_benchmark(6))
    assert registry.observe_benchmark(_benchmark(7))
    assert not registry.observe_benchmark(_benchmark(8, correct=False))


@pytest.mark.parametrize(("error", "reason"), [
    (BackendError(BackendErrorCode.UNAVAILABLE), BackendErrorCode.UNAVAILABLE),
    (BackendError(BackendErrorCode.DRIVER), BackendErrorCode.DRIVER),
    (MemoryError(), BackendErrorCode.OUT_OF_MEMORY),
    (TimeoutError(), BackendErrorCode.TIMEOUT),
])
def test_backend_failures_fall_back_and_do_not_restart_in_a_loop(error, reason) -> None:
    gpu = FixtureBackend("cuda", error=error)
    now = [100.0]
    registry = BackendRegistry(
        FixtureBackend("cpu"), (gpu,), clock=lambda: now[0],
        policy=AccelerationPolicy(enabled=True, minimum_start_seconds=0, retry_cooldown_seconds=30),
    )
    registry.observe_benchmark(_benchmark(1))
    registry.observe_benchmark(_benchmark(2))
    failed = registry.execute(_job(), accelerator="cuda", conditions=_CONDITIONS)
    assert failed.backend == "cpu" and failed.fallback_reason is reason
    assert failed.result.outputs == (1.0, 2.0)
    assert registry.execute(_job(), accelerator="cuda", conditions=_CONDITIONS).backend == "cpu"
    assert gpu.calls == 1
    now[0] += 30.0
    gpu.error = None
    assert registry.execute(_job(), accelerator="cuda", conditions=_CONDITIONS).backend == "cuda"


def test_accelerated_output_uses_tolerance_and_disqualifies_divergence() -> None:
    gpu = FixtureBackend("cuda", outputs=(1.000002, 2.0))
    registry = _qualified(gpu, minimum_start_seconds=0)
    near = registry.execute(_job(), accelerator="cuda", conditions=_CONDITIONS)
    assert near.backend == "cuda" and near.result.outputs == (1.000002, 2.0)
    gpu.outputs = (1.01, 2.0)
    far = registry.execute(_job(), accelerator="cuda", conditions=_CONDITIONS)
    assert far.backend == "cpu" and far.fallback_reason is BackendErrorCode.TOLERANCE
    assert far.result.outputs == (1.0, 2.0)
    assert registry.execute(_job(), accelerator="cuda", conditions=_CONDITIONS).backend == "cpu"
    assert gpu.calls == 2
    with pytest.raises(BackendError) as missing:
        registry.execute(replace(_job(), workload=Workload.MONTE_CARLO), accelerator="cuda")
    assert missing.value.code is BackendErrorCode.UNAVAILABLE


def test_missing_device_and_driver_and_shared_gpu_pressure_skip_acceleration() -> None:
    gpu = FixtureBackend("cuda")
    registry = _qualified(
        gpu, vram_budget_mib=256, maximum_utilization_percent=50,
        maximum_temperature_c=75, maximum_power_watts=40,
    )
    healthy = AcceleratorConditions(
        _IDENTITY, estimated_vram_mib=32, free_vram_mib=512,
        utilization_percent=30, temperature_c=50, power_watts=25,
    )
    failures = (
        (replace(healthy, available=False), BackendErrorCode.UNAVAILABLE),
        (replace(healthy, identity=None), BackendErrorCode.DRIVER),
        (replace(healthy, contended=True), BackendErrorCode.CONTENDED),
        (replace(healthy, schedule_open=False), BackendErrorCode.CONTENDED),
        (replace(healthy, free_vram_mib=10), BackendErrorCode.OUT_OF_MEMORY),
        (replace(healthy, estimated_vram_mib=300), BackendErrorCode.OUT_OF_MEMORY),
        (replace(healthy, utilization_percent=80), BackendErrorCode.CONTENDED),
        (replace(healthy, temperature_c=None), BackendErrorCode.CONTENDED),
        (replace(healthy, power_watts=45), BackendErrorCode.CONTENDED),
    )
    for conditions, reason in failures:
        result = registry.execute(_job(), accelerator="cuda", conditions=conditions)
        assert result.backend == "cpu" and result.fallback_reason is reason
    assert gpu.calls == 0
    assert registry.execute(_job(), accelerator="cuda", conditions=healthy).backend == "cuda"
    limited = registry.execute(_job(), accelerator="cuda", conditions=healthy)
    assert limited.fallback_reason is BackendErrorCode.CONTENDED


def test_accelerator_admission_yields_concurrent_jobs_to_cpu() -> None:
    started, release = Event(), Event()

    def block():
        started.set()
        if not release.wait(5):
            raise TimeoutError

    gpu = FixtureBackend("cuda", run_hook=block)
    registry = _qualified(gpu, minimum_start_seconds=0, maximum_concurrent_jobs=1)
    with ThreadPoolExecutor(max_workers=1) as pool:
        active = pool.submit(registry.execute, _job(), accelerator="cuda", conditions=_CONDITIONS)
        try:
            assert started.wait(5)
            queued = registry.execute(_job(), accelerator="cuda", conditions=_CONDITIONS)
            assert queued.backend == "cpu" and queued.fallback_reason is BackendErrorCode.CONTENDED
            assert gpu.calls == 1
        finally:
            release.set()
        assert active.result(timeout=5).backend == "cuda"


def test_resource_budget_applies_windows_and_requires_configured_telemetry() -> None:
    window = TimeInterval(_START, _START + timedelta(minutes=15))
    budget = GpuResourceBudget(
        enabled=True, vram_mb=128, utilization_percent=50, max_jobs=2,
        power_limit_w=40, temperature_limit_c=75, schedule_windows=(window,),
    )
    policy = replace(AccelerationPolicy.from_budget(budget), minimum_start_seconds=0)
    assert policy.enabled and policy.maximum_concurrent_jobs == 2
    gpu = FixtureBackend("cuda")
    now = [window.start - timedelta(microseconds=1)]
    registry = BackendRegistry(FixtureBackend("cpu"), (gpu,), policy=policy, utc_clock=lambda: now[0])
    registry.observe_benchmark(_benchmark(1))
    registry.observe_benchmark(_benchmark(2))
    at_limits = AcceleratorConditions(
        _IDENTITY, estimated_vram_mib=128, free_vram_mib=128,
        utilization_percent=50, temperature_c=75, power_watts=40,
    )
    closed = registry.execute(_job(), accelerator="cuda", conditions=at_limits)
    assert closed.fallback_reason is BackendErrorCode.CONTENDED and gpu.calls == 0
    now[0] = window.start
    for changed, reason in (
        (replace(at_limits, free_vram_mib=None), BackendErrorCode.OUT_OF_MEMORY),
        (replace(at_limits, estimated_vram_mib=None), BackendErrorCode.OUT_OF_MEMORY),
        (replace(at_limits, utilization_percent=None), BackendErrorCode.CONTENDED),
        (replace(at_limits, temperature_c=None), BackendErrorCode.CONTENDED),
        (replace(at_limits, power_watts=None), BackendErrorCode.CONTENDED),
    ):
        result = registry.execute(_job(), accelerator="cuda", conditions=changed)
        assert result.fallback_reason is reason and result.backend == "cpu"
    assert gpu.calls == 0
    assert registry.execute(_job(), accelerator="cuda", conditions=at_limits).backend == "cuda"
    now[0] = window.end
    result = registry.execute(_job(), accelerator="cuda", conditions=at_limits)
    assert result.fallback_reason is BackendErrorCode.CONTENDED and gpu.calls == 1


def test_resource_budget_concurrency_is_a_hard_registry_admission_limit() -> None:
    started: Queue[None] = Queue()
    release = Event()

    def block():
        started.put(None)
        if not release.wait(5):
            raise TimeoutError

    budget = GpuResourceBudget(enabled=True, vram_mb=128, max_jobs=2)
    policy = replace(AccelerationPolicy.from_budget(budget), minimum_start_seconds=0)
    gpu = FixtureBackend("cuda", run_hook=block)
    registry = BackendRegistry(FixtureBackend("cpu"), (gpu,), policy=policy)
    registry.observe_benchmark(_benchmark(1))
    registry.observe_benchmark(_benchmark(2))
    conditions = AcceleratorConditions(
        _IDENTITY, estimated_vram_mib=64, free_vram_mib=128, utilization_percent=15,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(registry.execute, _job(), accelerator="cuda", conditions=conditions)
        try:
            started.get(timeout=5)
            crowded = registry.execute(
                _job(), accelerator="cuda", conditions=replace(conditions, estimated_vram_mib=65),
            )
            assert crowded.backend == "cpu" and crowded.fallback_reason is BackendErrorCode.OUT_OF_MEMORY
            second = pool.submit(registry.execute, _job(), accelerator="cuda", conditions=conditions)
            started.get(timeout=5)
            waiting = registry.execute(_job(), accelerator="cuda", conditions=conditions)
            assert waiting.backend == "cpu" and waiting.fallback_reason is BackendErrorCode.CONTENDED
        finally:
            release.set()
        assert all(job.result(timeout=5).backend == "cuda" for job in (first, second))
