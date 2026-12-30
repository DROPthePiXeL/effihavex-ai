"""Deterministic clock and one virtual electrical load for development."""

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import isfinite
from threading import Lock
from typing import Protocol

from .ehx_core import OperatingMode
from .ehx_core.temporal import as_utc
from .safety import (
    CommandDecision,
    CommandLease,
    ControlCommand,
    EmergencyStopEvent,
    ExecutionGateway,
    ModeStateMachine,
    SafetyManager,
    SimulatedActuator,
)


class SimulationClock:
    def __init__(self, start: datetime) -> None:
        self._current = as_utc(start)

    def now(self) -> datetime:
        return self._current

    def advance(self, delta: timedelta) -> datetime:
        if delta <= timedelta(0):
            raise ValueError("simulation time must advance by a positive interval")
        self._current += delta
        return self._current


@dataclass(frozen=True, slots=True)
class VirtualLoad:
    """Constant-power load, measured in kW."""

    power_kw: float = 1.0

    def __post_init__(self) -> None:
        if isinstance(self.power_kw, bool) or not isfinite(self.power_kw) or not 0 <= self.power_kw <= 100:
            raise ValueError("virtual load power must be between 0 and 100 kW")


class DecisionStore(Protocol):
    def record_decision(self, decision: CommandDecision) -> None: ...


class BufferedDecisionStore:
    """Bounded non-blocking decision queue flushed outside the HA event loop."""

    def __init__(self, target: DecisionStore | None = None, *, maxlen: int = 256) -> None:
        if type(maxlen) is not int or not 1 <= maxlen <= 4096:
            raise ValueError("decision buffer size must be between 1 and 4096")
        self._target = target
        self._queue: deque[CommandDecision] = deque(maxlen=maxlen)
        self._dropped = 0
        self._lock = Lock()

    @property
    def dropped_count(self) -> int:
        with self._lock:
            return self._dropped

    @property
    def pending_count(self) -> int:
        with self._lock:
            return len(self._queue)

    def record_decision(self, decision: CommandDecision) -> None:
        with self._lock:
            if len(self._queue) == self._queue.maxlen:
                self._dropped += 1
            self._queue.append(decision)

    def flush(self, target: DecisionStore | None = None) -> int:
        sink = target or self._target
        if sink is None:
            return 0
        flushed = 0
        while True:
            with self._lock:
                if not self._queue:
                    return flushed
                item = self._queue.popleft()
            sink.record_decision(item)
            flushed += 1


class SimulationRuntime:
    def __init__(
        self, *, clock: SimulationClock, modes: ModeStateMachine,
        store: DecisionStore | None = None, load: VirtualLoad = VirtualLoad(),
    ) -> None:
        self.clock = clock
        self.modes = modes
        self._store = store
        self._load = load
        self._energy_kwh = 0.0
        self._sequence = 0
        self._load_generation: int | None = None
        self._actuator = SimulatedActuator()
        self._safety = SafetyManager(modes, "simulation-v1")
        self._gateway = ExecutionGateway(self._safety, self._actuator)

    @property
    def load_on(self) -> bool:
        return (
            self.modes.mode is OperatingMode.SIMULATION
            and self._load_generation == self.modes.generation
            and self._actuator.enabled
        )

    @property
    def power_kw(self) -> float:
        return self._load.power_kw if self.load_on else 0.0

    @property
    def energy_kwh(self) -> float:
        return self._energy_kwh

    def set_load(self, enabled: bool) -> CommandDecision:
        self._sequence += 1
        command_id = f"simulation-{self._sequence}"
        now = self.clock.now()
        lease = CommandLease(
            command_id, command_id, now, now + timedelta(seconds=30),
            self._safety.configuration_revision, "simulation", "virtual_load", "load_enable",
        )
        decision = self._gateway.submit(ControlCommand(lease, enabled), now=now)
        if decision.accepted:
            self._load_generation = self.modes.generation
        if self._store is not None:
            self._store.record_decision(decision)
        return decision

    def apply_surplus_rule(self, pv_kw: float, base_load_kw: float) -> CommandDecision | None:
        """Use synthetic PV data to manage the virtual load through the existing gateway."""
        if self.modes.mode is not OperatingMode.SIMULATION:
            raise ValueError("the surplus rule requires Simulation mode")
        if any(type(value) not in (int, float) or not isfinite(value) or value < 0
               for value in (pv_kw, base_load_kw)):
            raise ValueError("synthetic PV and demand must be finite non-negative kW")
        surplus = pv_kw - base_load_kw
        # Require headroom before starting and stop if generation cannot supply the load.
        threshold = self._load.power_kw * (1 if self.load_on else 1.10)
        desired = surplus >= threshold
        return self.set_load(desired) if desired != self.load_on else None

    def advance(self, delta: timedelta) -> datetime:
        if self.modes.mode is not OperatingMode.SIMULATION:
            raise ValueError("advancing time requires Simulation mode")
        at = self.clock.advance(delta)
        self._energy_kwh += self.power_kw * delta.total_seconds() / 3600
        return at

    def emergency_stop(self) -> EmergencyStopEvent:
        return self._gateway.emergency_stop(now=self.clock.now())
