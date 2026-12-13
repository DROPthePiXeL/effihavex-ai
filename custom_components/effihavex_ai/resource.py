"""Resource targets, host headroom and adaptive workload settings for Tier A."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from math import floor, isfinite

from .ehx_core.compute_capability import GIB, MIB, ComputeCapabilityReport, HardwareClass
from .ehx_core.temporal import TimeInterval


class ResourceProfile(StrEnum):
    ULTRA_LOW = "ultra_low"
    LOW = "low"
    BALANCED = "balanced"
    PERFORMANCE = "performance"
    EXTENDED = "extended"
    CUSTOM = "custom"
    ADAPTIVE = "adaptive"


class GpuPriority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


@dataclass(frozen=True, slots=True)
class GpuResourceBudget:
    enabled: bool = False
    vram_mb: int = 0
    utilization_percent: int = 50
    max_jobs: int = 1
    priority: GpuPriority = GpuPriority.LOW
    power_limit_w: float | None = None
    temperature_limit_c: float | None = None
    schedule_windows: tuple[TimeInterval, ...] = ()

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("GPU enablement must be boolean")
        if type(self.vram_mb) is not int or self.vram_mb < int(self.enabled):
            raise ValueError("an enabled GPU budget requires positive VRAM")
        if type(self.utilization_percent) is not int or not 1 <= self.utilization_percent <= 100:
            raise ValueError("GPU utilization target must be an integer percentage")
        if type(self.max_jobs) is not int or self.max_jobs < 1:
            raise ValueError("GPU concurrent job count must be positive")
        for value in (self.power_limit_w, self.temperature_limit_c):
            if value is not None and (type(value) not in (int, float) or not isfinite(value) or value <= 0):
                raise ValueError("configured GPU limits must be finite and positive")
        windows = tuple(self.schedule_windows)
        if not all(isinstance(item, TimeInterval) for item in windows):
            raise ValueError("GPU schedule windows must be UTC TimeInterval values")
        object.__setattr__(self, "schedule_windows", windows)
        object.__setattr__(self, "priority", GpuPriority(self.priority))


@dataclass(frozen=True, slots=True)
class ResourceBudget:
    ram_mb: int
    cpu_percent: int
    compute_threads: int
    horizon_hours: int
    step_minutes: int
    solver_seconds: int
    schema_version: int = 1
    worker_count: int = 1
    scenario_count: int = 1
    simulation_parallelism: int = 1
    model_memory_mb: int = 0
    storage_mb: int = 0
    gpu: GpuResourceBudget = GpuResourceBudget()

    def __post_init__(self) -> None:
        minimums = {
            "ram_mb": 0, "compute_threads": 1, "horizon_hours": 1, "step_minutes": 1,
            "solver_seconds": 1, "worker_count": 1, "scenario_count": 1,
            "simulation_parallelism": 1, "model_memory_mb": 0, "storage_mb": 0,
        }
        for field, least in minimums.items():
            value = getattr(self, field)
            if type(value) is not int or value < least:
                raise ValueError(f"{field} must be an integer of at least {least}")
        if type(self.cpu_percent) is not int or not 1 <= self.cpu_percent <= 100:
            raise ValueError("cpu_percent must be an integer percentage")
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("unsupported resource budget schema version")
        if not isinstance(self.gpu, GpuResourceBudget):
            raise ValueError("gpu must be a validated GPU resource budget")
        if self.horizon_hours * 60 % self.step_minutes:
            raise ValueError("the planning step must divide the horizon")
        if max(self.worker_count, self.simulation_parallelism) > self.compute_threads:
            raise ValueError("worker and simulation concurrency must fit the total compute threads")
        if self.model_memory_mb > self.ram_mb:
            raise ValueError("model memory must fit the compute memory budget")

    @property
    def planning_slots(self) -> int:
        return self.horizon_hours * 60 // self.step_minutes


@dataclass(frozen=True, slots=True)
class ResourceCapacity:
    """Headroom-preserving configuration limits derived from a startup snapshot."""

    ram_mb: int
    compute_threads: int
    storage_mb: int
    planning_slots: int
    scenario_count: int
    gpu_vram_mb: int
    cpu_percent: int = 75


_PRESETS = {
    ResourceProfile.ULTRA_LOW: ResourceBudget(256, 10, 1, 24, 60, 2),
    ResourceProfile.LOW: ResourceBudget(512, 20, 1, 24, 30, 5),
    ResourceProfile.BALANCED: ResourceBudget(768, 35, 2, 48, 15, 10),
    ResourceProfile.PERFORMANCE: ResourceBudget(2048, 70, 4, 72, 15, 30),
}


def requires_worker(profile: ResourceProfile) -> bool:
    """Return whether the selected profile targets Tier B workloads."""
    return ResourceProfile(profile) not in {ResourceProfile.ULTRA_LOW, ResourceProfile.LOW}


def suggest_profile(capabilities: ComputeCapabilityReport) -> ResourceProfile:
    """Recommend a CPU profile using process-visible capacity and RAM headroom."""
    base = capabilities.hardware_classes[0]
    memory = capabilities.effective_memory_bytes or 0
    capacity = capacity_limits(capabilities)
    if memory <= 2 * GIB or capabilities.effective_cpu_cores <= 2 or capacity.ram_mb < 512:
        return ResourceProfile.ULTRA_LOW
    if base is HardwareClass.HC0 or memory < 10 * GIB or capacity.ram_mb < 768:
        return ResourceProfile.LOW
    if base is HardwareClass.HC2:
        return ResourceProfile.EXTENDED
    return ResourceProfile.BALANCED


def capacity_limits(capabilities: ComputeCapabilityReport) -> ResourceCapacity:
    """Estimate resource ceilings with spare capacity for shared workloads.

    Memory, cores and free storage refer to the current process scope. The 25%
    compute and RAM headroom and 50% storage headroom are configuration policy.
    Planning and scenario capacities are provisional sizing targets.
    """
    total_ram = capabilities.effective_memory_bytes
    available_ram = capabilities.available_memory_bytes
    detected_ram = min(value for value in (total_ram, available_ram, 256 * MIB if total_ram is None else None)
                       if value is not None)
    ram_mb = detected_ram * 3 // (4 * MIB)
    storage = (capabilities.storage_free_bytes or 0) // (2 * MIB)
    vram = max((device.memory_bytes or 0 for device in capabilities.accelerators if device.verified), default=0)
    return ResourceCapacity(
        ram_mb=ram_mb,
        compute_threads=capabilities.compute_thread_budget,
        storage_mb=storage,
        planning_slots=max(24, ram_mb * 2),
        scenario_count=max(1, ram_mb // 64),
        gpu_vram_mb=vram * 3 // (4 * MIB),
    )


def _fit_profile(budget: ResourceBudget, limits: ResourceCapacity) -> ResourceBudget:
    threads = min(budget.compute_threads, limits.compute_threads)
    ram = min(budget.ram_mb, limits.ram_mb)
    horizon, step = budget.horizon_hours, budget.step_minutes
    if budget.planning_slots > limits.planning_slots:
        horizon = max(1, limits.planning_slots * step // 60)
    return replace(
        budget, ram_mb=ram, cpu_percent=min(budget.cpu_percent, limits.cpu_percent),
        compute_threads=threads, worker_count=min(budget.worker_count, threads),
        scenario_count=min(budget.scenario_count, limits.scenario_count),
        simulation_parallelism=min(budget.simulation_parallelism, threads),
        model_memory_mb=min(budget.model_memory_mb, ram), storage_mb=min(budget.storage_mb, limits.storage_mb),
        horizon_hours=horizon,
    )


def _check_custom(
    custom: ResourceBudget, capabilities: ComputeCapabilityReport, limits: ResourceCapacity,
) -> ResourceBudget:
    constraints = (
        ("RAM", custom.ram_mb, limits.ram_mb if capabilities.effective_memory_bytes is not None else 0),
        ("CPU", custom.cpu_percent, limits.cpu_percent),
        ("threads", custom.compute_threads, limits.compute_threads),
        ("storage", custom.storage_mb, limits.storage_mb),
        ("planning slots", custom.planning_slots, limits.planning_slots),
        ("scenarios", custom.scenario_count, limits.scenario_count),
    )
    for label, amount, available in constraints:
        if amount > available:
            raise ValueError(f"custom {label} exceeds available capacity")
    if custom.gpu.enabled and (
        custom.gpu.vram_mb > limits.gpu_vram_mb or custom.gpu.max_jobs > custom.worker_count
    ):
        raise ValueError("custom GPU budget requires verified inventory and spare GPU and worker capacity")
    return custom


def resolve_profile(
    profile: ResourceProfile, custom: ResourceBudget | None = None, *,
    capabilities: ComputeCapabilityReport | None = None,
) -> ResourceBudget:
    """Resolve configured budgets plus the process-specific capacity ceiling."""
    profile = ResourceProfile(profile)
    limits = capacity_limits(capabilities) if capabilities is not None else None
    if profile is ResourceProfile.CUSTOM:
        if not isinstance(custom, ResourceBudget) or capabilities is None or limits is None:
            raise ValueError("custom profile requires a validated resource budget and detected capacity")
        return _check_custom(custom, capabilities, limits)
    if profile is ResourceProfile.EXTENDED:
        if capabilities is None or limits is None or not ({HardwareClass.HC2, HardwareClass.HC3} & set(capabilities.hardware_classes)):
            raise ValueError("extended profile requires a workstation or accelerated capability report")
        ram = min(limits.ram_mb, max(2048, limits.ram_mb // 2))
        jobs = max(1, floor(capabilities.effective_cpu_cores * 0.5))
        extended = ResourceBudget(
            ram, 60, max(1, limits.compute_threads), 96, 15, 60,
            worker_count=min(jobs, limits.compute_threads), scenario_count=max(1, min(ram // 128, jobs * 4)),
            simulation_parallelism=min(jobs, limits.compute_threads), model_memory_mb=ram // 2,
            storage_mb=limits.storage_mb // 4,
        )
        return _fit_profile(extended, limits)
    if profile is ResourceProfile.ADAPTIVE:
        profile = ResourceProfile.BALANCED if capabilities is None else suggest_profile(capabilities)
        if profile is ResourceProfile.EXTENDED:
            return resolve_profile(profile, capabilities=capabilities)
    budget = _PRESETS[profile]
    return _fit_profile(budget, limits) if limits is not None else budget


class ResourceManager:
    """Change adaptive targets after consecutive pressure or recovery readings."""

    def __init__(self, budget: ResourceBudget, *, adaptive: bool = False) -> None:
        self.budget = budget
        self.adaptive = adaptive
        self._pressure = 0
        self._recovery = 0
        self._reduced = False

    def observe_pressure(self, *, cpu_percent: float, memory_percent: float) -> ResourceBudget:
        """Return effective targets using a slower recovery threshold."""
        for value in (cpu_percent, memory_percent):
            if isinstance(value, bool) or not 0 <= value <= 100:
                raise ValueError("resource pressure must be a percentage")
        if self.adaptive:
            pressure = max(cpu_percent, memory_percent)
            self._pressure = min(self._pressure + 1, 3) if pressure >= 85 else 0
            self._recovery = min(self._recovery + 1, 10) if pressure <= 60 else 0
            if self._pressure >= 3:
                self._reduced = True
            elif self._recovery >= 10:
                self._reduced = False
        if not self._reduced:
            return self.budget
        low = replace(_PRESETS[ResourceProfile.LOW], horizon_hours=min(self.budget.horizon_hours, 24))
        return _fit_profile(low, ResourceCapacity(
            ram_mb=self.budget.ram_mb, compute_threads=self.budget.compute_threads,
            storage_mb=self.budget.storage_mb, planning_slots=self.budget.planning_slots,
            scenario_count=self.budget.scenario_count, gpu_vram_mb=0, cpu_percent=self.budget.cpu_percent,
        ))
