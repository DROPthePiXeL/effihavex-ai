"""Synthetic hardware classes and process-local capability metadata."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
import json

import pytest

from custom_components.effihavex_ai.ehx_core.compute_capability import (
    GIB,
    MIB,
    AcceleratorDevice,
    AcceleratorKind,
    ComputeCapabilityReport,
    HardwareClass,
    _cgroup_capacity,
    _classify_gpu_kind,
    detect_compute_capabilities,
)
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval
from custom_components.effihavex_ai.resource import (
    GpuResourceBudget,
    ResourceBudget,
    ResourceManager,
    ResourceProfile,
    capacity_limits,
    requires_worker,
    resolve_profile,
    suggest_profile,
)


HC0 = ComputeCapabilityReport("arm64", 4, physical_cores=4, memory_bytes=4 * GIB, storage_free_bytes=12 * GIB)
HC1 = ComputeCapabilityReport("amd64", 4, physical_cores=4, memory_bytes=12 * GIB, cpu_model="Intel N100")
HC2 = ComputeCapabilityReport(
    "amd64", 32, physical_cores=16, memory_bytes=128 * GIB, available_memory_bytes=48 * GIB,
    storage_total_bytes=1024 * GIB, storage_free_bytes=128 * GIB,
)
GPU = AcceleratorDevice("NVIDIA", "Synthetic GPU", AcceleratorKind.DISCRETE_GPU, 16 * GIB, "test", verified=True)
HC3 = replace(HC2, accelerators=(GPU,))


@pytest.mark.parametrize(("report", "classification", "expected"), [
    (HC0, HardwareClass.HC0, ResourceProfile.LOW),
    (HC1, HardwareClass.HC1, ResourceProfile.BALANCED),
    (HC2, HardwareClass.HC2, ResourceProfile.EXTENDED),
    (HC3, HardwareClass.HC3, ResourceProfile.EXTENDED),
])
def test_synthetic_classes_recommend_safe_cpu_profiles(report, classification, expected):
    assert report.hardware_class is classification
    assert suggest_profile(report) is expected
    budget = resolve_profile(expected, capabilities=report)
    limits = capacity_limits(report)
    assert budget.ram_mb < report.effective_memory_bytes // MIB
    assert budget.compute_threads <= limits.compute_threads
    assert budget.compute_threads < report.logical_threads
    assert budget.cpu_percent <= limits.cpu_percent
    assert budget.worker_count <= budget.compute_threads
    assert not budget.gpu.enabled


def test_n100_gpu_inventory_keeps_reference_class_and_cpu_default():
    gpu = AcceleratorDevice("Intel", "Synthetic iGPU", AcceleratorKind.INTEGRATED_GPU, verified=True)
    report = replace(HC1, accelerators=[gpu])
    assert report.n100_reference
    assert report.hardware_classes == (HardwareClass.HC1, HardwareClass.HC3)
    assert suggest_profile(report) is ResourceProfile.BALANCED
    wire = json.loads(json.dumps(report.as_dict(), allow_nan=False))
    assert wire["hardware_classes"] == ["HC1", "HC3"]
    assert wire["n100_reference"] is True
    assert wire["accelerators"][0]["kind"] == "integrated_gpu"
    assert replace(HC1, cpu_model=None).n100_reference is False


def test_unverified_inventory_and_remote_capacity_use_distinct_evidence():
    unverified = replace(HC2, accelerators=(replace(GPU, verified=False),))
    assert unverified.hardware_class is HardwareClass.HC2
    assert capacity_limits(unverified).gpu_vram_mb == 0
    remote = replace(GPU, kind=AcceleratorKind.REMOTE_GPU)
    power_limited = replace(HC0, accelerators=(remote,), cpu_quota_cores=1.5)
    assert power_limited.hardware_classes == (HardwareClass.HC0, HardwareClass.HC3)
    assert suggest_profile(power_limited) is ResourceProfile.ULTRA_LOW
    assert power_limited.effective_cpu_cores == 1.5


def test_capped_container_falls_back_while_preserving_physical_inventory():
    report = replace(
        HC2, available_memory_bytes=512 * MIB, memory_limit_bytes=3 * GIB,
        available_logical_threads=8, cpu_quota_cores=1.75, storage_free_bytes=2 * GIB,
    )
    assert (report.physical_cores, report.logical_threads) == (16, 32)
    assert report.effective_cpu_cores == 1.75
    assert report.effective_memory_bytes == 3 * GIB
    assert report.hardware_class is HardwareClass.HC0
    limits = capacity_limits(report)
    assert (limits.ram_mb, limits.compute_threads, limits.storage_mb) == (384, 1, 1024)
    budget = resolve_profile(ResourceProfile.PERFORMANCE, capabilities=report)
    assert (budget.ram_mb, budget.compute_threads) == (384, 1)
    assert suggest_profile(report) is ResourceProfile.ULTRA_LOW
    assert not requires_worker(ResourceProfile.ULTRA_LOW)
    assert not requires_worker(ResourceProfile.LOW)
    assert requires_worker(ResourceProfile.BALANCED)
    with pytest.raises(ValueError, match="requires a workstation"):
        resolve_profile(ResourceProfile.EXTENDED, capabilities=report)


def test_custom_overrides_can_exceed_reference_caps_within_observed_capacity():
    start = datetime(2026, 12, 13, tzinfo=UTC)
    gpu = GpuResourceBudget(
        enabled=True, vram_mb=8192, utilization_percent=50, max_jobs=2, power_limit_w=90,
        temperature_limit_c=75, schedule_windows=(TimeInterval(start, start + timedelta(hours=2)),),
    )
    budget = ResourceBudget(
        16384, 55, 20, 336, 1, 600, worker_count=12, scenario_count=64, simulation_parallelism=14,
        model_memory_mb=10000, storage_mb=8192, gpu=gpu,
    )
    assert resolve_profile(ResourceProfile.CUSTOM, budget, capabilities=HC3) is budget
    with pytest.raises(ValueError, match="detected capacity"):
        resolve_profile(ResourceProfile.CUSTOM, budget)
    with pytest.raises(ValueError, match="RAM"):
        resolve_profile(ResourceProfile.CUSTOM, budget, capabilities=HC1)
    with pytest.raises(ValueError, match="verified inventory"):
        resolve_profile(ResourceProfile.CUSTOM, budget, capabilities=HC2)
    with pytest.raises(ValueError, match="threads"):
        resolve_profile(ResourceProfile.CUSTOM, replace(budget, compute_threads=32), capabilities=HC3)
    with pytest.raises(ValueError, match="storage"):
        resolve_profile(ResourceProfile.CUSTOM, replace(budget, storage_mb=256_000), capabilities=HC3)
    with pytest.raises(ValueError, match="planning slots"):
        resolve_profile(ResourceProfile.CUSTOM, replace(budget, horizon_hours=48_000), capabilities=HC3)


def test_extended_and_adaptive_use_detected_headroom_without_old_resource_ceiling():
    high = resolve_profile(ResourceProfile.EXTENDED, capabilities=HC2)
    assert high.compute_threads > 4 and high.worker_count > 4 and high.ram_mb > 8192
    assert resolve_profile(ResourceProfile.ADAPTIVE, capabilities=HC2) == high
    constrained = resolve_profile(ResourceProfile.ULTRA_LOW, capabilities=HC0)
    manager = ResourceManager(constrained, adaptive=True)
    for _ in range(3):
        limited = manager.observe_pressure(cpu_percent=99, memory_percent=70)
    assert limited.ram_mb <= constrained.ram_mb
    assert limited.cpu_percent <= constrained.cpu_percent
    assert limited.planning_slots <= constrained.planning_slots
    assert limited.compute_threads <= constrained.compute_threads
    assert not limited.gpu.enabled


def test_unknown_and_exhausted_capacity_avoid_claiming_available_resources():
    unknown = ComputeCapabilityReport("unknown", 1)
    assert unknown.effective_memory_bytes is None
    assert unknown.hardware_class is HardwareClass.HC0
    assert suggest_profile(unknown) is ResourceProfile.ULTRA_LOW
    with pytest.raises(ValueError, match="RAM"):
        resolve_profile(ResourceProfile.CUSTOM, ResourceBudget(128, 10, 1, 24, 60, 2), capabilities=unknown)
    exhausted = replace(HC1, available_memory_bytes=0, storage_free_bytes=0)
    zero = resolve_profile(ResourceProfile.BALANCED, capabilities=exhausted)
    assert zero.ram_mb == zero.storage_mb == 0
    assert suggest_profile(exhausted) is ResourceProfile.ULTRA_LOW
    cgroup_exhausted = replace(HC1, memory_limit_bytes=0)
    assert capacity_limits(cgroup_exhausted).ram_mb == 0


@pytest.mark.parametrize("changes", [
    {"logical_threads": 0}, {"physical_cores": 5}, {"memory_bytes": True}, {"cpu_quota_cores": float("nan")},
    {"available_memory_bytes": 13 * GIB}, {"storage_total_bytes": 5, "storage_free_bytes": 6},
    {"schema_version": 9}, {"accelerators": ({"vendor": "example"},)},
])
def test_report_rejects_malformed_capacities(changes):
    with pytest.raises(ValueError):
        replace(HC1, **changes)


def _mount_name(path):
    return str(path).replace("\\", "\\134").replace(" ", "\\040")


def test_cgroup_v2_composes_parent_quota_and_memory_pressure(tmp_path):
    proc = tmp_path / "proc"
    (proc / "self").mkdir(parents=True)
    mount = tmp_path / "group filesystem"
    parent, leaf = mount / "outer", mount / "outer" / "leaf"
    leaf.mkdir(parents=True)
    (proc / "self/cgroup").write_text("0::/slice/outer/leaf\n", encoding="utf-8")
    (proc / "self/mountinfo").write_text(
        f"1 0 0:1 /slice {_mount_name(mount)} rw - cgroup2 cgroup rw\n", encoding="utf-8",
    )
    (mount / "cpu.max").write_text("max 100000", encoding="utf-8")
    (parent / "cpu.max").write_text("150000 100000", encoding="utf-8")
    (leaf / "cpu.max").write_text("200000 100000", encoding="utf-8")
    (parent / "memory.max").write_text(str(8 * GIB), encoding="utf-8")
    (parent / "memory.current").write_text(str(7 * GIB), encoding="utf-8")
    (leaf / "memory.max").write_text(str(4 * GIB), encoding="utf-8")
    (leaf / "memory.current").write_text(str(GIB), encoding="utf-8")
    assert _cgroup_capacity(proc) == (1.5, 4 * GIB, GIB)
    (leaf / "memory.max").write_text("0", encoding="utf-8")
    assert _cgroup_capacity(proc) == (1.5, 0, 0)


def test_cgroup_v1_handles_namespaced_mount_and_unlimited_memory(tmp_path):
    proc = tmp_path / "proc"
    (proc / "self").mkdir(parents=True)
    cpu, memory = tmp_path / "cpu", tmp_path / "memory"
    cpu.mkdir()
    memory.mkdir()
    (proc / "self/cgroup").write_text("1:cpu,cpuacct:/\n2:memory:/\n", encoding="utf-8")
    (proc / "self/mountinfo").write_text(
        f"1 0 0:1 /container {_mount_name(cpu)} rw - cgroup none rw,cpu,cpuacct\n"
        f"2 0 0:2 /container {_mount_name(memory)} rw - cgroup none rw,memory\n", encoding="utf-8",
    )
    (cpu / "cpu.cfs_quota_us").write_text("50000", encoding="utf-8")
    (cpu / "cpu.cfs_period_us").write_text("100000", encoding="utf-8")
    (memory / "memory.limit_in_bytes").write_text(str(2**63 - 4096), encoding="utf-8")
    assert _cgroup_capacity(proc) == (0.5, None, None)


def test_host_snapshot_and_failed_optional_probe(tmp_path):
    live = detect_compute_capabilities(tmp_path, accelerator_probe=lambda: (GPU,))
    assert live.architecture and live.logical_threads >= 1
    assert 0 < live.effective_cpu_cores <= live.logical_threads
    assert live.storage_total_bytes and live.storage_free_bytes is not None
    assert live.accelerators == (GPU,)

    def failed_probe():
        raise OSError("metadata unavailable")

    recovered = detect_compute_capabilities(tmp_path / "unavailable", accelerator_probe=failed_probe)
    assert recovered.storage_total_bytes is None
    assert recovered.accelerators == ()


def test_gpu_kind_classification():
    assert _classify_gpu_kind("Intel", "Intel(R) UHD Graphics") is AcceleratorKind.INTEGRATED_GPU
    assert _classify_gpu_kind("Intel", "Intel Arc A380") is AcceleratorKind.DISCRETE_GPU
    assert _classify_gpu_kind("NVIDIA", "GeForce RTX 4070") is AcceleratorKind.DISCRETE_GPU
    assert _classify_gpu_kind("AMD", "Radeon Graphics") is AcceleratorKind.INTEGRATED_GPU
    assert _classify_gpu_kind("Other", "Unknown Accelerator") is AcceleratorKind.UNKNOWN_GPU
