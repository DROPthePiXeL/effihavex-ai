"""Home Assistant runtime state for a local EffiHavex configuration."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback

from .const import (
    CONF_OPERATING_MODE,
    CONF_RESOURCE_PROFILE,
    CONF_SIMULATION_STEP,
    CONF_SOURCES,
    MAX_MONITOR_SOURCES,
    OPERATING_MODES,
    RESOURCE_PROFILES,
    SIMULATION_STEP_DEFAULT,
    SIMULATION_STEP_MAX,
    SIMULATION_STEP_MIN,
)
from .ehx_core import OperatingMode, Unit
from .ehx_core.compute_capability import ComputeCapabilityReport, sample_host_pressure
from .ehx_core.n100_diagnostics import RuntimeTelemetryCounters
from .resource import ResourceBudget, ResourceManager, ResourceProfile, requires_worker, resolve_profile, suggest_profile
from .safety import CommandDecision, ModeStateMachine
from .simulation import SimulationClock, SimulationRuntime

if TYPE_CHECKING:
    from .advisory_runtime import AdvisoryController
    from .building_runtime import BuildingController
    from .forecast_runtime import ForecastController
    from .import_forecast_runtime import ImportForecastController
    from .proposals_runtime import ProposalsController
    from .sources import Acquisition
    from .shadow_runtime import ShadowController
    from .signatures import SignatureController
    from .tariff_runtime import TariffController
    from .timeline_runtime import TimelineController
    from .intelligence_runtime import IntelligenceController
    from .worker_bridge import WorkerBridge
    from .worker_client import WorkerClient

SIMULATION_START = datetime(2026, 1, 1, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class EntrySettings:
    """Validate settings from every Home Assistant configuration entry point."""

    mode: OperatingMode = OperatingMode.MONITOR
    profile: ResourceProfile = ResourceProfile.BALANCED
    step_minutes: int = SIMULATION_STEP_DEFAULT
    sources: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.mode, OperatingMode) or self.mode not in OPERATING_MODES:
            raise ValueError("unsupported operating mode")
        if not isinstance(self.profile, ResourceProfile) or self.profile not in RESOURCE_PROFILES:
            raise ValueError("unsupported resource profile")
        if type(self.step_minutes) is not int or not (
            SIMULATION_STEP_MIN <= self.step_minutes <= SIMULATION_STEP_MAX
        ):
            raise ValueError("invalid simulation step")

    @classmethod
    def from_mapping(cls, config: Mapping[str, Any]) -> EntrySettings:
        """Validate configuration stored in Home Assistant."""
        sources = config.get(CONF_SOURCES, {})
        if not isinstance(sources, dict) or len(sources) > MAX_MONITOR_SOURCES:
            raise ValueError("invalid monitor sources")
        if any(not isinstance(key, str) or UUID(key).hex != key for key in sources):
            raise ValueError("monitor sources require registry UUIDs")
        return cls(
            mode=OperatingMode(config.get(CONF_OPERATING_MODE, OperatingMode.MONITOR)),
            profile=ResourceProfile(config.get(CONF_RESOURCE_PROFILE, ResourceProfile.BALANCED)),
            step_minutes=config.get(CONF_SIMULATION_STEP, SIMULATION_STEP_DEFAULT),
            sources=tuple(sorted((key, Unit(unit).value) for key, unit in sources.items())),
        )

    @classmethod
    def from_entry(cls, entry: EffiHavexConfigEntry) -> EntrySettings:
        """Resolve user options over defaults established during setup."""
        stored = {**entry.data, **entry.options}
        if stored.get(CONF_OPERATING_MODE) in (
            OperatingMode.ASSISTED_CONTROL, OperatingMode.AUTONOMOUS_CONTROL,
        ):
            # Cap historical requests without rewriting the owner's retained policy.
            stored[CONF_OPERATING_MODE] = OperatingMode.MONITOR
        return cls.from_mapping(stored)

    def as_dict(self) -> dict[str, str | int]:
        """Return JSON-ready settings without runtime state or credentials."""
        return {
            CONF_OPERATING_MODE: self.mode.value,
            CONF_RESOURCE_PROFILE: self.profile.value,
            CONF_SIMULATION_STEP: self.step_minutes,
        }


class Runtime:
    """Share local simulation state across Home Assistant entities."""

    def __init__(
        self, settings: EntrySettings, *, hub_device_id: str, capabilities: ComputeCapabilityReport,
    ) -> None:
        self.settings = settings
        self.hub_device_id = hub_device_id
        self.modes = ModeStateMachine(settings.mode)
        self.capabilities = capabilities
        self.recommended_profile = suggest_profile(capabilities)
        self._configure_resources(settings.profile)
        self.clock = SimulationClock(SIMULATION_START)
        self.simulation = SimulationRuntime(clock=self.clock, modes=self.modes)
        self.acquisition: Acquisition | None = None
        self.advisory: AdvisoryController | None = None
        self.forecasts: ForecastController | None = None
        self.import_forecasts: ImportForecastController | None = None
        self.proposals: ProposalsController | None = None
        self.tariffs: TariffController | None = None
        self.timeline: TimelineController | None = None
        self.shadow: ShadowController | None = None
        self.signatures: SignatureController | None = None
        self.worker_bridge: WorkerBridge | None = None
        self.trial_client: WorkerClient | None = None
        self.trial_remote = False
        self.trial_events: deque[dict[str, str]] = deque(maxlen=10)
        self.trial_meta: dict[str, Any] = {}
        self.intelligence: IntelligenceController | None = None
        self.building: BuildingController | None = None
        self.telemetry = RuntimeTelemetryCounters()
        self._listeners: set[Callable[[], None]] = set()
        self.closed = False

    @property
    def simulation_active(self) -> bool:
        """Return whether the safety state allows simulated execution."""
        return not self.closed and self.modes.mode is OperatingMode.SIMULATION

    @callback
    def subscribe(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Register an entity update callback until unload."""
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    @callback
    def notify(self) -> None:
        """Publish the latest current state to subscribed entities."""
        for listener in tuple(self._listeners):
            listener()

    @callback
    def configure(self, settings: EntrySettings) -> None:
        """Apply a safe configuration without resetting the simulation clock."""
        self.modes.transition(settings.mode)
        if self.settings.profile is not settings.profile:
            self._configure_resources(settings.profile)
        self.settings = settings

    def _configure_resources(self, profile: ResourceProfile) -> None:
        try:
            budget = resolve_profile(profile, capabilities=self.capabilities)
        except ValueError:
            profile = self.recommended_profile
            budget = resolve_profile(profile, capabilities=self.capabilities)
        self.effective_profile = profile
        self.resources = ResourceManager(budget, adaptive=profile is ResourceProfile.ADAPTIVE)
        self.effective_budget: ResourceBudget = budget
        self.last_pressure: dict[str, float | None] = {"cpu_percent": None, "memory_percent": None}

    @callback
    def observe_host_pressure(
        self, *, cpu_percent: float | None = None, memory_percent: float | None = None,
    ) -> ResourceBudget:
        """Apply non-blocking pressure telemetry to defer optional workloads when stressed."""
        if cpu_percent is None and memory_percent is None:
            sample = sample_host_pressure()
            cpu_percent = sample["cpu_percent"]
            memory_percent = sample["memory_percent"]
        self.last_pressure = {"cpu_percent": cpu_percent, "memory_percent": memory_percent}
        if cpu_percent is not None or memory_percent is not None:
            previous = self.effective_budget
            self.effective_budget = self.resources.observe_pressure(
                cpu_percent=cpu_percent if cpu_percent is not None else 0.0,
                memory_percent=memory_percent if memory_percent is not None else 0.0,
            )
            if self.effective_budget != previous and self.effective_budget != self.resources.budget:
                self.telemetry.pressure_events += 1
        return self.effective_budget

    @callback
    def advance(self) -> None:
        """Advance the scenario by the selected deterministic duration."""
        self.simulation.advance(timedelta(minutes=self.settings.step_minutes))
        self.notify()

    @callback
    def apply_virtual_surplus(self, pv_kw: float, base_load_kw: float) -> CommandDecision | None:
        """Use the lightweight Tier A rule for Low or Ultra Low simulation."""
        if requires_worker(self.effective_profile):
            raise ValueError("the local surplus rule is reserved for lightweight profiles")
        decision = self.simulation.apply_surplus_rule(pv_kw, base_load_kw)
        if decision is not None and decision.accepted:
            self.notify()
        return decision

    @callback
    def close(self) -> None:
        """Stop publishing updates and disable the outgoing simulation runtime."""
        self.closed = True
        self.modes.transition(OperatingMode.DISABLED)
        self._listeners.clear()


EffiHavexConfigEntry = ConfigEntry[Runtime]
