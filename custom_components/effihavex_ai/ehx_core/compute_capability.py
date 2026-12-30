"""Versioned compute inventory using operating-system metadata and optional probes."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass
from enum import StrEnum
from math import floor, isfinite
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil

from .contracts import required_text, validate_schema

MIB = 1024**2
GIB = 1024**3


class HardwareClass(StrEnum):
    HC0 = "HC0"
    HC1 = "HC1"
    HC2 = "HC2"
    HC3 = "HC3"


class AcceleratorKind(StrEnum):
    INTEGRATED_GPU = "integrated_gpu"
    DISCRETE_GPU = "discrete_gpu"
    REMOTE_GPU = "remote_gpu"
    UNKNOWN_GPU = "unknown_gpu"


@dataclass(frozen=True, slots=True)
class AcceleratorDevice:
    vendor: str
    model: str
    kind: AcceleratorKind = AcceleratorKind.UNKNOWN_GPU
    memory_bytes: int | None = None
    driver_version: str | None = None
    source: str = "inventory"
    verified: bool = False

    def __post_init__(self) -> None:
        for field in ("vendor", "model", "source"):
            required_text(getattr(self, field), field)
        if self.driver_version is not None:
            required_text(self.driver_version, "driver_version")
        _positive(self.memory_bytes, "accelerator memory")
        if type(self.verified) is not bool:
            raise ValueError("accelerator verification must be boolean")
        object.__setattr__(self, "kind", AcceleratorKind(self.kind))


def _positive(value: int | None, field: str, *, allow_zero: bool = False) -> None:
    if value is not None and (type(value) is not int or value < int(not allow_zero)):
        raise ValueError(f"invalid capacity for {field}")


def _minimum(*values: int | None) -> int | None:
    return min((value for value in values if value is not None), default=None)


@dataclass(frozen=True, slots=True)
class ComputeCapabilityReport:
    """Hardware and scoped capacity observed when a process starts.

    Verified accelerator inventory records a detected device. Backend support,
    accessible drivers and useful performance require independent evidence.
    """

    architecture: str
    logical_threads: int
    physical_cores: int | None = None
    memory_bytes: int | None = None
    available_memory_bytes: int | None = None
    storage_total_bytes: int | None = None
    storage_free_bytes: int | None = None
    cpu_model: str | None = None
    cpu_quota_cores: float | None = None
    available_logical_threads: int | None = None
    memory_limit_bytes: int | None = None
    accelerators: tuple[AcceleratorDevice, ...] = ()
    operating_system: str = "unknown"
    schema_version: int = 1

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        required_text(self.architecture, "architecture")
        required_text(self.operating_system, "operating_system")
        if self.cpu_model is not None:
            required_text(self.cpu_model, "cpu_model")
        for field in ("logical_threads", "physical_cores", "memory_bytes", "storage_total_bytes",
                      "available_logical_threads"):
            _positive(getattr(self, field), field)
        if self.logical_threads is None:
            raise ValueError("logical_threads is required")
        for field in ("available_memory_bytes", "storage_free_bytes", "memory_limit_bytes"):
            _positive(getattr(self, field), field, allow_zero=True)
        for reported, maximum in (
            (self.physical_cores, self.logical_threads),
            (self.available_logical_threads, self.logical_threads),
            (self.available_memory_bytes, self.effective_memory_bytes),
            (self.storage_free_bytes, self.storage_total_bytes),
        ):
            if reported is not None and maximum is not None and reported > maximum:
                raise ValueError("available capacity exceeds its detected maximum")
        quota = self.cpu_quota_cores
        if quota is not None and (type(quota) not in (int, float) or not isfinite(quota) or quota <= 0):
            raise ValueError("CPU quota must be a finite positive core-equivalent value")
        devices = tuple(self.accelerators)
        if not all(isinstance(item, AcceleratorDevice) for item in devices):
            raise ValueError("accelerator inventory must contain AcceleratorDevice records")
        object.__setattr__(self, "accelerators", devices)

    @property
    def effective_cpu_cores(self) -> float:
        available = self.available_logical_threads or self.logical_threads
        return min(float(available), self.cpu_quota_cores or float(available))

    @property
    def effective_memory_bytes(self) -> int | None:
        return _minimum(self.memory_bytes, self.memory_limit_bytes)

    @property
    def compute_thread_budget(self) -> int:
        """Leave 25 percent CPU headroom, with one thread for a single process."""
        return max(1, floor(self.effective_cpu_cores * 0.75))

    @property
    def n100_reference(self) -> bool:
        """Identify the reference CPU model separately from performance qualification."""
        return bool(self.cpu_model and re.search(r"\bn100\b", self.cpu_model, re.IGNORECASE))

    @property
    def hardware_classes(self) -> tuple[HardwareClass, ...]:
        memory = self.effective_memory_bytes
        if self.effective_cpu_cores < 4 or memory is None or memory <= 4 * GIB:
            base = HardwareClass.HC0
        elif self.effective_cpu_cores >= 8 and memory >= 16_000_000_000:
            base = HardwareClass.HC2
        else:
            base = HardwareClass.HC1
        accelerated = any(
            item.verified and (
                item.kind is AcceleratorKind.REMOTE_GPU
                or base is HardwareClass.HC1 and item.kind is AcceleratorKind.INTEGRATED_GPU
                or base is HardwareClass.HC2 and item.kind is AcceleratorKind.DISCRETE_GPU
                or base is not HardwareClass.HC0 and item.kind is AcceleratorKind.UNKNOWN_GPU
            ) for item in self.accelerators
        )
        return (base, HardwareClass.HC3) if accelerated else (base,)

    @property
    def hardware_class(self) -> HardwareClass:
        return self.hardware_classes[-1]

    def as_dict(self) -> dict[str, object]:
        report = asdict(self)
        report["accelerators"] = list(report["accelerators"])
        report.update(
            hardware_class=self.hardware_class.value,
            hardware_classes=[item.value for item in self.hardware_classes],
            n100_reference=self.n100_reference,
            effective_cpu_cores=self.effective_cpu_cores,
            effective_memory_bytes=self.effective_memory_bytes,
            compute_thread_budget=self.compute_thread_budget,
        )
        return report


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _integer(value: str, *, minimum: int = 0) -> int | None:
    try:
        parsed = int(value)
    except ValueError:
        return None
    return parsed if parsed >= minimum else None


def _mount_path(value: str) -> str:
    return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match.group(1), 8)), value)


def _cgroup_paths(proc_root: Path) -> Iterator[tuple[str, Path]]:
    groups: dict[str, str] = {}
    for line in _read(proc_root / "self/cgroup").splitlines():
        tokens = line.split(":", 2)
        if len(tokens) == 3:
            for controller in tokens[1].split(","):
                groups[controller] = tokens[2]
    for line in _read(proc_root / "self/mountinfo").splitlines():
        before, separator, after = line.partition(" - ")
        mount, details = before.split(), after.split()
        if not separator or len(mount) < 6 or len(details) < 3:
            continue
        filesystem, super_options = details[0], details[2]
        if filesystem == "cgroup2":
            controllers = ("",)
        elif filesystem == "cgroup":
            controllers = tuple(item for item in super_options.split(",") if item in {"cpu", "memory"})
        else:
            continue
        root = PurePosixPath(_mount_path(mount[3]))
        mount_point = Path(_mount_path(mount[4]))
        for controller in controllers:
            member = PurePosixPath(groups[controller]) if controller in groups else None
            if member is None:
                continue
            # A private cgroup namespace can expose the mount root as '/'.
            if member == PurePosixPath("/"):
                relative = PurePosixPath(".")
            elif member.is_relative_to(root):
                relative = member.relative_to(root)
            else:
                continue
            if ".." in relative.parts:
                continue
            current = mount_point.joinpath(*relative.parts)
            for entry in (current, *current.parents):
                yield controller, entry
                if entry == mount_point:
                    break


def _cgroup_capacity(proc_root: Path = Path("/proc")) -> tuple[float | None, int | None, int | None]:
    quotas: list[float] = []
    memory_limit = remaining_memory = None
    for controller, directory in _cgroup_paths(proc_root):
        if controller == "":
            cpu = _read(directory / "cpu.max").split()
            quota, period = (_integer(part, minimum=1) for part in cpu) if len(cpu) == 2 else (None, None)
        elif controller == "cpu":
            quota = _integer(_read(directory / "cpu.cfs_quota_us"), minimum=1)
            period = _integer(_read(directory / "cpu.cfs_period_us"), minimum=1)
        else:
            quota = period = None
        if quota is not None and period is not None:
            quotas.append(quota / period)
        if controller in {"", "memory"}:
            limit_file, current_file = ("memory.max", "memory.current") if controller == "" else (
                "memory.limit_in_bytes", "memory.usage_in_bytes",
            )
            limit = _integer(_read(directory / limit_file))
            # Legacy controllers report an enormous page-aligned value for no limit.
            if limit is not None and limit < 2**60:
                memory_limit = _minimum(limit, memory_limit)
                current = _integer(_read(directory / current_file))
                if current is not None:
                    remaining_memory = _minimum(max(0, limit - current), remaining_memory)
    return min(quotas, default=None), memory_limit, remaining_memory


def _linux_host() -> tuple[str | None, int | None, int | None, int | None]:
    cpu = [_proc_fields(section) for section in _read(Path("/proc/cpuinfo")).split("\n\n")]
    model = next((value for row in cpu for key in ("model name", "Hardware") if (value := row.get(key))), None)
    topology = {(row["physical id"], row["core id"]) for row in cpu if "physical id" in row and "core id" in row}
    if not topology:
        for path in Path("/sys/devices/system/cpu").glob("cpu[0-9]*/topology"):
            package, core = _read(path / "physical_package_id"), _read(path / "core_id")
            if package and core:
                topology.add((package, core))
    meminfo = _proc_fields(_read(Path("/proc/meminfo")))
    memory = _integer(meminfo.get("MemTotal", "0").removesuffix(" kB").strip(), minimum=1)
    available = _integer(meminfo.get("MemAvailable", "").removesuffix(" kB").strip())
    return model, len(topology) or None, memory * 1024 if memory else None, available * 1024 if available is not None else None


def _proc_fields(blob: str) -> dict[str, str]:
    fields = {}
    for line in blob.splitlines():
        key, separator, value = line.partition(":")
        if separator:
            fields[key.strip()] = value.strip()
    return fields


def _classify_gpu_kind(vendor: str, model: str, memory_bytes: int | None = None) -> AcceleratorKind:
    """Classify detected GPUs using vendor/model strings without blocking driver probes."""
    v = vendor.lower()
    m = model.lower()
    if "intel" in v:
        if any(token in m for token in ("arc", "dg1", "dg2", "flex", "max ")):
            return AcceleratorKind.DISCRETE_GPU
        if any(token in m for token in ("uhd", "iris", "hd graphics", "graphics", "xe", "alder lake", "n100", "n200", "n95")):
            return AcceleratorKind.INTEGRATED_GPU
    if "amd" in v:
        if any(token in m for token in ("radeon graphics", "vega", "cezanne", "renoir", "phoenix", "raphael", "apu")):
            return AcceleratorKind.INTEGRATED_GPU
        if any(token in m for token in ("rx ", "radeon pro", "instinct", "firepro")):
            return AcceleratorKind.DISCRETE_GPU
    if "nvidia" in v:
        if any(token in m for token in ("geforce", "rtx", "gtx", "quadro", "tesla", "a100", "h100", "l4", "l40")):
            return AcceleratorKind.DISCRETE_GPU
    if memory_bytes is not None and memory_bytes >= 2 * GIB:
        return AcceleratorKind.DISCRETE_GPU
    return AcceleratorKind.UNKNOWN_GPU


def _linux_accelerators() -> Iterator[AcceleratorDevice]:
    vendors = {"0x8086": "Intel", "0x10de": "NVIDIA", "0x1002": "AMD"}
    drm = Path("/sys/class/drm")
    for card in sorted(drm.glob("card[0-9]*")):
        if re.fullmatch(r"card\d+", card.name) is None:
            continue
        device = card / "device"
        vendor, model = _read(device / "vendor"), _read(device / "device")
        if not vendor or not model:
            continue
        try:
            driver = (device / "driver").readlink().name
        except OSError:
            driver = ""
        vendor_name = vendors.get(vendor, vendor)
        vram = _integer(_read(device / "mem_info_vram_total"), minimum=1)
        yield AcceleratorDevice(
            vendor_name, model,
            kind=_classify_gpu_kind(vendor_name, f"{model} {driver}", vram),
            memory_bytes=vram,
            driver_version=_read(Path("/sys/module") / driver / "version") or None if driver else None,
            source="linux_drm", verified=True,
        )


def _windows_host() -> tuple[str | None, int | None, int | None, int | None]:
    import ctypes
    import winreg

    class MemoryStatus(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
            (field, ctypes.c_uint64) for field in ("total", "available", "page", "freepage",
                                                  "virtual", "freevirtual", "extended")
        ]

    info = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    detected_memory = bool(kernel.GlobalMemoryStatusEx(ctypes.byref(info)))
    query = kernel.GetLogicalProcessorInformationEx
    size = ctypes.c_uint32()
    query(0, None, ctypes.byref(size))  # RelationProcessorCore
    cores = 0
    if size.value:
        buffer = ctypes.create_string_buffer(size.value)
        if query(0, buffer, ctypes.byref(size)):
            records = buffer.raw[:size.value]
            offset = 0
            while offset + 8 <= len(records):
                length = int.from_bytes(records[offset + 4:offset + 8], "little")
                if length < 8 or offset + length > len(records):
                    cores = 0
                    break
                offset += length
                cores += 1
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            model, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            model = model.strip() if isinstance(model, str) else None
    except OSError:
        model = None
    return model, cores or None, info.total or None if detected_memory else None, info.available if detected_memory else None


def _windows_accelerators() -> Iterator[AcceleratorDevice]:
    import ctypes
    from itertools import count

    class DisplayDevice(ctypes.Structure):
        _fields_ = [
            ("size", ctypes.c_uint32), ("system_name", ctypes.c_wchar * 32), ("model", ctypes.c_wchar * 128),
            ("state", ctypes.c_uint32), ("hardware_id", ctypes.c_wchar * 128), ("key", ctypes.c_wchar * 128),
        ]

    vendors = {"8086": "Intel", "10DE": "NVIDIA", "1002": "AMD"}
    query = ctypes.WinDLL("user32", use_last_error=True).EnumDisplayDevicesW
    query.argtypes = (ctypes.c_wchar_p, ctypes.c_uint32, ctypes.POINTER(DisplayDevice), ctypes.c_uint32)
    seen = set()
    for index in count():
        adapter = DisplayDevice(size=ctypes.sizeof(DisplayDevice))
        if not query(None, index, ctypes.byref(adapter), 0):
            return
        pci_vendor = re.match(r"PCI\\VEN_([0-9A-F]{4})", adapter.hardware_id, re.IGNORECASE)
        identity = (adapter.hardware_id, adapter.model)
        if pci_vendor is None or not adapter.model or identity in seen:
            continue
        seen.add(identity)
        identifier = pci_vendor.group(1).upper()
        vendor_name = vendors.get(identifier, identifier)
        yield AcceleratorDevice(
            vendor_name, adapter.model,
            kind=_classify_gpu_kind(vendor_name, adapter.model),
            source="windows_display_inventory", verified=True,
        )


def _available_threads(system: str) -> int | None:
    process_cpu_count = getattr(os, "process_cpu_count", None)
    process_count = process_cpu_count() if process_cpu_count is not None else None
    if system == "Linux":
        try:
            return _minimum(len(os.sched_getaffinity(0)) or None, process_count)
        except (AttributeError, OSError):
            return process_count
    if process_count is not None:
        return process_count
    if system == "Windows":
        import ctypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        affinity, system_mask = ctypes.c_size_t(), ctypes.c_size_t()
        query = kernel.GetProcessAffinityMask
        query.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
        if query(kernel.GetCurrentProcess(), ctypes.byref(affinity), ctypes.byref(system_mask)):
            return affinity.value.bit_count() or None
    return None


def detect_compute_capabilities(
    storage_path: str | os.PathLike[str] = ".", *,
    accelerator_probe: Callable[[], Iterable[AcceleratorDevice]] | None = None,
) -> ComputeCapabilityReport:
    """Collect a host snapshot without initializing an accelerator runtime."""
    system = platform.system()
    model = cores = memory = available = cpu_quota = memory_limit = scoped_available = None
    if system == "Linux":
        model, cores, memory, available = _linux_host()
        cpu_quota, memory_limit, scoped_available = _cgroup_capacity()
    elif system == "Windows":
        model, cores, memory, available = _windows_host()
    try:
        usage = shutil.disk_usage(storage_path)
        storage_total, storage_free = usage.total or None, usage.free
    except OSError:
        storage_total = storage_free = None
    if accelerator_probe is None and system == "Linux":
        accelerator_probe = _linux_accelerators
    elif accelerator_probe is None and system == "Windows":
        accelerator_probe = _windows_accelerators
    try:
        devices = tuple(accelerator_probe()) if accelerator_probe is not None else ()
    except (OSError, RuntimeError):
        devices = ()
    count = os.cpu_count() or 1
    return ComputeCapabilityReport(
        architecture=platform.machine().lower() or "unknown", operating_system=system or "unknown",
        logical_threads=count, physical_cores=_minimum(cores, count) if cores else None,
        available_logical_threads=_minimum(_available_threads(system), count),
        cpu_model=model or platform.processor().strip() or None, cpu_quota_cores=cpu_quota,
        memory_bytes=memory, memory_limit_bytes=memory_limit,
        available_memory_bytes=_minimum(available, scoped_available, _minimum(memory, memory_limit))
        if available is not None or scoped_available is not None else None,
        storage_total_bytes=storage_total, storage_free_bytes=storage_free, accelerators=devices,
    )


def sample_host_pressure() -> dict[str, float | None]:
    """Sample non-blocking OS CPU/memory pressure estimates (0-100%) using stdlib only."""
    cpu_pct: float | None = None
    mem_pct: float | None = None
    system = platform.system()
    try:
        if system == "Linux":
            load_tokens = _read(Path("/proc/loadavg")).split()
            cores = max(1, os.cpu_count() or 1)
            if load_tokens:
                load1 = float(load_tokens[0])
                if isfinite(load1) and load1 >= 0:
                    cpu_pct = min(100.0, (load1 / cores) * 100.0)
            meminfo = _proc_fields(_read(Path("/proc/meminfo")))
            total = _integer(meminfo.get("MemTotal", "0").removesuffix(" kB").strip(), minimum=1)
            available = _integer(meminfo.get("MemAvailable", "").removesuffix(" kB").strip())
            if total and available is not None:
                mem_pct = max(0.0, min(100.0, (1.0 - available / total) * 100.0))
        elif system == "Windows":
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
                    (field, ctypes.c_uint64) for field in ("total", "available", "page", "freepage",
                                                          "virtual", "freevirtual", "extended")
                ]

            info = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
            if ctypes.WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx(ctypes.byref(info)):
                if info.total > 0:
                    mem_pct = max(0.0, min(100.0, float(info.load)))
    except (OSError, ValueError):
        pass
    return {"cpu_percent": cpu_pct, "memory_percent": mem_pct}
