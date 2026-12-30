"""Declarative device metadata and user-confirmed profile revisions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from .contracts import SCHEMA_VERSION, required_text, validate_schema
from .engineering import Quantity, Unit
from .temporal import as_utc


class CapabilityAccess(StrEnum):
    READ = "read"
    WRITE = "write"
    READ_WRITE = "read_write"


class SafetyClass(StrEnum):
    NATIVE_TIMEOUT = "A"
    EXTERNAL_WATCHDOG = "B"
    PERSISTENT = "C"


@dataclass(frozen=True, slots=True)
class CapabilityKey:
    device_id: str
    capability_id: str

    def __post_init__(self) -> None:
        required_text(self.device_id, "device_id")
        required_text(self.capability_id, "capability_id")


@dataclass(frozen=True, slots=True)
class DeviceCapability:
    key: CapabilityKey
    unit: Unit
    access: CapabilityAccess
    source: str
    observed_at: datetime
    configuration_revision: str
    safety_class: SafetyClass | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        required_text(self.source, "source")
        required_text(self.configuration_revision, "configuration_revision")
        object.__setattr__(self, "observed_at", as_utc(self.observed_at))
        object.__setattr__(self, "unit", Unit(self.unit))
        object.__setattr__(self, "access", CapabilityAccess(self.access))
        if self.safety_class is not None:
            object.__setattr__(self, "safety_class", SafetyClass(self.safety_class))


@dataclass(frozen=True, slots=True)
class LimitRange:
    minimum: Quantity
    maximum: Quantity

    def __post_init__(self) -> None:
        maximum = self.maximum.to(self.minimum.unit)
        if maximum.value < self.minimum.value:
            raise ValueError("maximum must equal or exceed minimum")
        object.__setattr__(self, "maximum", maximum)

    def contains(self, quantity: Quantity) -> bool:
        value = quantity.to(self.minimum.unit).value
        return self.minimum.value <= value <= self.maximum.value


class CommandPersistence(StrEnum):
    UNKNOWN = "unknown"
    MOMENTARY = "momentary"
    TIMED = "timed"
    PERSISTENT = "persistent"


class VerificationMethod(StrEnum):
    NONE = "none"
    STATE_READBACK = "state_readback"
    TELEMETRY = "telemetry"


class FallbackBehavior(StrEnum):
    UNQUALIFIED = "unqualified"
    NATIVE_TIMEOUT = "native_timeout"
    EXTERNAL_WATCHDOG = "external_watchdog"
    SIMULATED_RESET = "simulated_reset"


class RestorationBehavior(StrEnum):
    LEAVE_UNCHANGED = "leave_unchanged"
    CONDITIONAL_PREVIOUS = "conditional_previous"


@dataclass(frozen=True, slots=True)
class CapabilitySettings:
    capability_id: str
    unit: Unit
    manufacturer_limits: LimitRange | None = None
    bms_limits: LimitRange | None = None
    allowed_setpoints: LimitRange | None = None
    minimum_runtime: timedelta = timedelta(0)
    minimum_downtime: timedelta = timedelta(0)
    minimum_write_interval: timedelta = timedelta(0)
    maximum_daily_writes: int | None = None
    communication_timeout: timedelta | None = None
    persistence: CommandPersistence = CommandPersistence.UNKNOWN
    verification: VerificationMethod = VerificationMethod.NONE
    fallback: FallbackBehavior = FallbackBehavior.UNQUALIFIED
    restoration: RestorationBehavior = RestorationBehavior.LEAVE_UNCHANGED
    flash_backed: bool = False
    fallback_evidence_id: str | None = None

    def __post_init__(self) -> None:
        required_text(self.capability_id, "capability_id")
        object.__setattr__(self, "unit", Unit(self.unit))
        object.__setattr__(self, "persistence", CommandPersistence(self.persistence))
        object.__setattr__(self, "verification", VerificationMethod(self.verification))
        object.__setattr__(self, "fallback", FallbackBehavior(self.fallback))
        object.__setattr__(self, "restoration", RestorationBehavior(self.restoration))
        for limits in (self.manufacturer_limits, self.bms_limits, self.allowed_setpoints):
            if limits is not None and limits.minimum.unit.dimension is not self.unit.dimension:
                raise ValueError("capability limits must have matching engineering dimensions")
        durations = (self.minimum_runtime, self.minimum_downtime, self.minimum_write_interval)
        if any(duration < timedelta(0) for duration in durations):
            raise ValueError("minimum durations must be non-negative")
        writes = self.maximum_daily_writes
        if writes is not None and (type(writes) is not int or writes < 1):
            raise ValueError("maximum_daily_writes must be a positive integer")
        if self.communication_timeout is not None and self.communication_timeout <= timedelta(0):
            raise ValueError("communication_timeout must be positive")
        if self.fallback_evidence_id is not None:
            required_text(self.fallback_evidence_id, "fallback_evidence_id")


@dataclass(frozen=True, slots=True)
class ProfileConfirmation:
    confirmed_by: str
    confirmed_at: datetime

    def __post_init__(self) -> None:
        required_text(self.confirmed_by, "confirmed_by")
        object.__setattr__(self, "confirmed_at", as_utc(self.confirmed_at))


@dataclass(frozen=True, slots=True)
class DeviceProfile:
    profile_id: str
    version: int
    capabilities: tuple[CapabilitySettings, ...]
    source: str
    created_at: datetime
    configuration_revision: str
    confirmation: ProfileConfirmation | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        required_text(self.profile_id, "profile_id")
        required_text(self.source, "source")
        required_text(self.configuration_revision, "configuration_revision")
        if type(self.version) is not int or self.version < 1:
            raise ValueError("profile version must be a positive integer")
        settings = tuple(self.capabilities)
        capability_ids = {item.capability_id for item in settings}
        if not settings or len(capability_ids) != len(settings):
            raise ValueError("a profile must declare one or more distinct capabilities")
        object.__setattr__(self, "capabilities", settings)
        object.__setattr__(self, "created_at", as_utc(self.created_at))
        if self.confirmation is not None and self.confirmation.confirmed_at < self.created_at:
            raise ValueError("confirmation cannot predate the profile")


class DeviceCapabilityRegistry:
    def __init__(self) -> None:
        self._capabilities: dict[CapabilityKey, DeviceCapability] = {}

    def register(self, capability: DeviceCapability) -> None:
        if capability.key in self._capabilities:
            raise ValueError(f"capability already registered: {capability.key}")
        self._capabilities[capability.key] = capability

    def get(self, key: CapabilityKey) -> DeviceCapability:
        return self._capabilities[key]

    def for_device(self, device_id: str) -> tuple[DeviceCapability, ...]:
        return tuple(item for key, item in self._capabilities.items() if key.device_id == device_id)


class DeviceProfileRegistry:
    """Store confirmed, immutable revisions with explicit version selection."""

    def __init__(self) -> None:
        self._profiles: dict[tuple[str, int], DeviceProfile] = {}

    def register(self, profile: DeviceProfile) -> None:
        if profile.confirmation is None:
            raise ValueError("a device profile requires user confirmation")
        key = (profile.profile_id, profile.version)
        if key in self._profiles:
            raise ValueError(f"profile revision already registered: {key}")
        self._profiles[key] = profile

    def get(self, profile_id: str, version: int) -> DeviceProfile:
        return self._profiles[(profile_id, version)]

    def versions(self, profile_id: str) -> tuple[int, ...]:
        return tuple(sorted(version for identifier, version in self._profiles if identifier == profile_id))
