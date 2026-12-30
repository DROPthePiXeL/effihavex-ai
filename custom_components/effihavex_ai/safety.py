"""Fail-closed safety foundation. The gateway only accepts its virtual load."""

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from math import isfinite
from types import MappingProxyType
from typing import ClassVar, Mapping

from .ehx_core import OperatingMode
from .ehx_core.contracts import required_text
from .ehx_core.temporal import as_utc


_CONTROL_MODES = {OperatingMode.ASSISTED_CONTROL, OperatingMode.AUTONOMOUS_CONTROL}


def _validate_window(issued_at: datetime, valid_until: datetime) -> None:
    if as_utc(issued_at) >= as_utc(valid_until):
        raise ValueError("expiry must follow issuance")


class ModeStateMachine:
    """Keep control modes unavailable until their qualification gate is met."""

    def __init__(self, initial: OperatingMode = OperatingMode.MONITOR) -> None:
        self._mode = OperatingMode.MONITOR
        self._generation = 0
        self.transition(initial)

    @property
    def mode(self) -> OperatingMode:
        return self._mode

    @property
    def generation(self) -> int:
        return self._generation

    def transition(self, target: OperatingMode) -> None:
        target = OperatingMode(target)
        if target in _CONTROL_MODES:
            raise ValueError("control modes require physical safety qualification")
        if self._mode is not target:
            self._mode = target
            self._generation += 1


@dataclass(frozen=True, slots=True)
class AuthorizationArtifact:
    """Versioned approval descriptor for future, qualified control modes."""

    schema_version: ClassVar[int] = 1
    authorization_id: str
    approver: str
    owner: str
    configuration_revision: str
    device_ids: frozenset[str]
    command_classes: frozenset[str]
    limits: Mapping[str, tuple[float, float]]
    issued_at: datetime
    valid_until: datetime

    def __post_init__(self) -> None:
        _validate_window(self.issued_at, self.valid_until)
        for field in ("authorization_id", "approver", "owner", "configuration_revision"):
            required_text(getattr(self, field), field)
        if isinstance(self.device_ids, str) or isinstance(self.command_classes, str):
            raise ValueError("device IDs and command classes must be supplied as collections")
        devices = frozenset(self.device_ids)
        commands = frozenset(self.command_classes)
        if not devices or not commands:
            raise ValueError("authorization requires explicit device and command scopes")
        for value in devices | commands:
            required_text(value, "scope")
        limits = {name: tuple(bounds) for name, bounds in self.limits.items()}
        for name, (lower, upper) in limits.items():
            finite_limits = all(
                type(value) in (int, float) and isfinite(value) for value in (lower, upper)
            )
            if name not in commands or not finite_limits or lower > upper:
                raise ValueError("invalid authorization limits")
        object.__setattr__(self, "device_ids", devices)
        object.__setattr__(self, "command_classes", commands)
        object.__setattr__(self, "limits", MappingProxyType(limits))
        object.__setattr__(self, "issued_at", as_utc(self.issued_at))
        object.__setattr__(self, "valid_until", as_utc(self.valid_until))


@dataclass(frozen=True, slots=True)
class CommandLease:
    schema_version: ClassVar[int] = 1
    command_id: str
    idempotency_key: str
    issued_at: datetime
    valid_until: datetime
    configuration_revision: str
    owner: str
    device_id: str
    command_class: str

    def __post_init__(self) -> None:
        _validate_window(self.issued_at, self.valid_until)
        identifiers = (
            self.command_id, self.idempotency_key, self.configuration_revision,
            self.owner, self.device_id, self.command_class,
        )
        if any(not isinstance(value, str) or not 1 <= len(value) <= 128 for value in identifiers):
            raise ValueError("lease identifiers must be between 1 and 128 characters")
        object.__setattr__(self, "issued_at", as_utc(self.issued_at))
        object.__setattr__(self, "valid_until", as_utc(self.valid_until))


@dataclass(frozen=True, slots=True)
class ControlCommand:
    schema_version: ClassVar[int] = 1
    lease: CommandLease
    enabled: bool


class Rejection(StrEnum):
    MODE = "EHX-S01"
    EMERGENCY_STOP = "EHX-S02"
    DEVICE_SCOPE = "EHX-S03"
    REVISION = "EHX-S04"
    LEASE = "EHX-S05"
    DUPLICATE = "EHX-S06"
    UNAVAILABLE = "EHX-S07"
    WRITE_BUDGET = "EHX-S08"
    INVALID_VALUE = "EHX-S09"
    STATE_VERIFICATION = "EHX-S10"
    CLOCK = "EHX-S11"


@dataclass(frozen=True, slots=True)
class CommandDecision:
    schema_version: ClassVar[int] = 1
    command_id: str
    device_id: str
    configuration_revision: str
    decided_at: datetime
    reasons: tuple[Rejection, ...]
    applied: bool = False

    @property
    def accepted(self) -> bool:
        return self.applied and not self.reasons


@dataclass(slots=True)
class SimulatedActuator:
    """In-memory load state with no connection to external APIs."""

    enabled: bool = False
    available: bool = True
    readback_fault: bool = False


@dataclass(frozen=True, slots=True)
class EmergencyStopEvent:
    schema_version: ClassVar[int] = 1
    stopped_at: datetime
    configuration_revision: str
    load_was_on: bool


class SafetyManager:
    """Validate virtual commands without worker or Home Assistant dependencies."""

    def __init__(self, modes: ModeStateMachine, configuration_revision: str) -> None:
        self.modes = modes
        if not configuration_revision:
            raise ValueError("configuration revision is required")
        self._configuration_revision = configuration_revision
        self.stopped = False

    @property
    def configuration_revision(self) -> str:
        return self._configuration_revision

    def reconfigure(self, revision: str) -> None:
        if not revision:
            raise ValueError("configuration revision is required")
        self._configuration_revision = revision

    def validate(
        self, command: ControlCommand, *, now: datetime, available: bool
    ) -> tuple[Rejection, ...]:
        now = as_utc(now)
        lease = command.lease
        issued_at = lease.issued_at
        expires_at = lease.valid_until
        checks = (
            (self.modes.mode is OperatingMode.SIMULATION, Rejection.MODE),
            (not self.stopped, Rejection.EMERGENCY_STOP),
            ((lease.device_id, lease.owner, lease.command_class)
             == ("virtual_load", "simulation", "load_enable"), Rejection.DEVICE_SCOPE),
            (lease.configuration_revision == self.configuration_revision, Rejection.REVISION),
            (issued_at <= now < expires_at
             and expires_at - issued_at <= timedelta(minutes=5), Rejection.LEASE),
            (available, Rejection.UNAVAILABLE),
            (type(command.enabled) is bool, Rejection.INVALID_VALUE),
        )
        return tuple(reason for passed, reason in checks if not passed)


class ExecutionGateway:
    """One synchronous dispatch path, called by the owning event loop."""

    def __init__(
        self, safety: SafetyManager, actuator: SimulatedActuator, *, max_writes: int = 1024
    ) -> None:
        if type(actuator) is not SimulatedActuator:
            raise TypeError("only the built-in simulated actuator is supported")
        if type(max_writes) is not int or not 1 <= max_writes <= 4096:
            raise ValueError("virtual write budget must be between 1 and 4096")
        self._safety = safety
        self._actuator = actuator
        self._max_writes = max_writes
        self._writes: deque[tuple[datetime, str, str]] = deque()
        self._audit: deque[CommandDecision] = deque(maxlen=256)
        self._stop_events: deque[EmergencyStopEvent] = deque(maxlen=32)
        self._last_submitted_at: datetime | None = None

    @property
    def audit(self) -> tuple[CommandDecision, ...]:
        return tuple(self._audit)

    @property
    def stop_events(self) -> tuple[EmergencyStopEvent, ...]:
        return tuple(self._stop_events)

    def emergency_stop(self, *, now: datetime) -> EmergencyStopEvent:
        """Latch the simulation stop and release the in-memory load."""
        event = EmergencyStopEvent(as_utc(now), self._safety.configuration_revision, self._actuator.enabled)
        self._safety.stopped = True
        self._actuator.enabled = False
        self._stop_events.append(event)
        return event

    def submit(self, command: ControlCommand, *, now: datetime) -> CommandDecision:
        now = as_utc(now)
        lease = command.lease
        reasons = self._safety.validate(command, now=now, available=self._actuator.available)
        if self._last_submitted_at is not None and now < self._last_submitted_at:
            reasons += (Rejection.CLOCK,)
        else:
            self._last_submitted_at = now
            while self._writes and self._writes[0][0] <= now - timedelta(days=1):
                self._writes.popleft()
        if any(
            command_id == lease.command_id or key == lease.idempotency_key
            for _, command_id, key in self._writes
        ):
            reasons += (Rejection.DUPLICATE,)
        if len(self._writes) >= self._max_writes:
            reasons += (Rejection.WRITE_BUDGET,)
        if not reasons:
            self._writes.append((now, lease.command_id, lease.idempotency_key))
            if not self._actuator.readback_fault:
                self._actuator.enabled = command.enabled
            if self._actuator.enabled is not command.enabled:
                reasons = (Rejection.STATE_VERIFICATION,)
        decision = CommandDecision(
            lease.command_id, lease.device_id, lease.configuration_revision, now, reasons, not reasons
        )
        self._audit.append(decision)
        return decision
