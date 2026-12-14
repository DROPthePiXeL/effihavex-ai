"""Read live HA sensor states and retain advisory outcomes locally."""

from __future__ import annotations

from asyncio import Lock
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from itertools import islice
from pathlib import Path
import sqlite3
from time import monotonic
from typing import TYPE_CHECKING
from uuid import uuid4

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .advisory_discovery import AdvisoryDiscovery, discover_advisory_roles
from .advisory_history import AdvisoryHistory, async_read_advisory_history
from .advisory_settings import AdvisorySettings
from .const import CONF_ADVISORY, CONF_ADVISORY_STOPPED, DOMAIN
from .ehx_core import (
    Dimension, Measurement, MeasurementPolicy, OperatingMode, Polarity, RawMeasurement, Unit,
    normalize_measurement,
)
from .ehx_core.advisory import evaluate_battery, evaluate_flexible_load
from .ehx_core.engineering import DirectedMagnitudes, split_signed_flow
from .ehx_core.readiness import GridPower, SplitGridPower, assess_advisory_readiness, assess_split_grid_power
from .storage import AdvisoryEvent, AdvisoryEventKind, OperationalStore

if TYPE_CHECKING:
    from .runtime import EffiHavexConfigEntry


_INTERVAL = timedelta(seconds=30)
_LIST_LIMIT = 512
_SCAN_LIMIT = 2_048
_PREVIEW_LIFETIME = timedelta(minutes=5)
_PREVIEW_LIMIT = 16
_HISTORY_CACHE_SECONDS = 300


class AdvisoryUnavailable(RuntimeError):
    """A local operation cannot reliably publish or record a decision."""


@dataclass(frozen=True, slots=True)
class _Preview:
    policy: AdvisorySettings
    revision: str
    mode_generation: int
    actor: str
    expires_at: datetime


_Inputs = tuple[GridPower, Measurement | None, Measurement | None]


def _read_events(path: Path) -> tuple[AdvisoryEvent, ...]:
    return OperationalStore(path).read_advisory_events(limit=50) if path.is_file() else ()


def _write_event(path: Path, event: AdvisoryEvent) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    OperationalStore(path).record_advisory_event(event)


def _record_disposition(
    path: Path, recommendation_id: str, kind: AdvisoryEventKind, actor: str, now: datetime,
) -> None:
    if not path.is_file():
        raise ValueError("no prior recommendation was found")
    OperationalStore(path).record_advisory_disposition(
        recommendation_id, kind=kind, actor_id=actor, occurred_at=now,
    )


def _as_log_item(event: AdvisoryEvent) -> dict:
    kind = event.kind
    body = {
        "id": event.event_id, "at": event.occurred_at.isoformat(),
        "recommendation_id": event.recommendation_id, "details": {},
        "configuration_revision": event.configuration_revision,
    }
    if kind in (AdvisoryEventKind.PROPOSED, AdvisoryEventKind.NO_ACTION):
        body.update(kind="evaluation", details={
            "status": event.status,
            "reason": event.reason_codes[0] if event.reason_codes else None,
            "action": event.action,
            "proposed_kw": float(event.proposed_kw) if event.proposed_kw is not None else None,
        })
    elif kind is AdvisoryEventKind.SETTINGS_UPDATED:
        body.update(kind=event.reason_codes[0] if event.reason_codes else "settings_changed",
                    details={"reported_by": event.actor_id})
    else:
        body.update(kind=kind.value, details={"reported_by": event.actor_id})
    return body


class AdvisoryController:
    """Serialize live decisions and bound optional history reads separately."""

    def __init__(
        self, hass: HomeAssistant, entry: EffiHavexConfigEntry, *, integration_version: str,
    ) -> None:
        self._hass = hass
        self._entry = entry
        self._runtime = entry.runtime_data
        self._integration_version = integration_version
        self._path = Path(hass.config.path(".storage", f"{DOMAIN}-{entry.entry_id}.sqlite3"))
        self._lock = Lock()
        self._history_lock = Lock()
        self._history_cache: tuple[str, float, AdvisoryHistory] | None = None
        self._stop_generation = 0
        self._latest: dict | None = None
        self._storage_error = False
        self._previews: dict[str, _Preview] = {}
        self._stopped = entry.options.get(CONF_ADVISORY_STOPPED, False) is not False
        try:
            self._policy = AdvisorySettings.from_dict(entry.options.get(CONF_ADVISORY, {}))
        except ValueError:
            self._policy = AdvisorySettings()
            self._configuration_error = True
        else:
            self._configuration_error = False

    @property
    def enabled(self) -> bool:
        return (not self._runtime.closed and self._policy.enabled
                and self._runtime.modes.mode is OperatingMode.ADVISORY)

    @property
    def stopped(self) -> bool:
        return self._stopped

    @callback
    def start(self) -> None:
        if self._stopped:
            self._runtime.simulation.emergency_stop()
        self._entry.async_on_unload(async_track_time_interval(
            self._hass, self._schedule, _INTERVAL, cancel_on_shutdown=True,
        ))
        self._schedule(dt_util.utcnow())

    @callback
    def _schedule(self, now: datetime) -> None:
        if self.enabled and not self._stopped and not self._lock.locked():
            self._entry.async_create_task(
                self._hass, self.async_evaluate(), "EffiHavex live advisory evaluation",
            )

    def _require_active(self) -> None:
        if self._runtime.closed:
            raise AdvisoryUnavailable("the EffiHavex entry is no longer loaded")

    def _allowed_source(self, entity_id: str) -> bool:
        entity = er.async_get(self._hass).async_get(entity_id)
        return entity is None or (entity.platform != DOMAIN and not entity.disabled)

    def _eligible(self, state: State | None, dimension: Dimension) -> bool:
        if state is None or state.domain != "sensor" or state.attributes.get("restored") is True:
            return False
        if not self._allowed_source(state.entity_id):
            return False
        try:
            return Unit(state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)).dimension is dimension
        except (TypeError, ValueError):
            return False

    def _source_choices(self) -> dict[str, list[State]]:
        active = (self._policy.grid_entity_id, self._policy.grid_import_entity_id,
                  self._policy.grid_export_entity_id, self._policy.battery_power_entity_id,
                  self._policy.battery_soc_entity_id)
        states = dict.fromkeys(state.entity_id for state in islice(
            self._hass.states.async_all("sensor"), _SCAN_LIMIT,
        ))
        states.update(dict.fromkeys(source for source in active if source))
        choices: dict[str, list[State]] = {"power": [], "percent": []}
        for source in states:
            state = self._hass.states.get(source)
            if state is None:
                continue
            if self._eligible(state, Dimension.POWER):
                category = "power"
            elif self._eligible(state, Dimension.PERCENTAGE):
                category = "percent"
            else:
                continue
            if len(choices[category]) < _LIST_LIMIT or source in active:
                choices[category].append(state)
        return choices

    def _sources(self) -> dict[str, list]:
        choices = {
            key: [{
                "entity_id": state.entity_id, "name": state.name[:256],
                "unit": state.attributes[ATTR_UNIT_OF_MEASUREMENT],
            } for state in states]
            for key, states in self._source_choices().items()
        }
        return {key: sorted(items, key=lambda item: (item["name"].casefold(), item["entity_id"]))
                for key, items in choices.items()}

    def discovery(self) -> AdvisoryDiscovery:
        """Return bounded role hints on demand without mutating configuration."""
        self._require_active()
        choices = self._source_choices()
        return discover_advisory_roles(choices["power"], choices["percent"])

    def _validate_sources(self, policy: AdvisorySettings) -> None:
        policy.validate_enabled()
        for role, source in policy.configured_sources().items():
            dimension = Dimension.PERCENTAGE if role == "soc" else Dimension.POWER
            if not self._eligible(self._hass.states.get(source), dimension):
                raise ValueError("a selected sensor is missing or its unit is incompatible")

    def _measurement(
        self, entity_id: str, unit: Unit, now: datetime, policy: AdvisorySettings,
    ) -> Measurement | None:
        if not entity_id:
            return None
        state = self._hass.states.get(entity_id)
        if state is None or state.attributes.get("restored") is True:
            return None
        if not self._allowed_source(entity_id):
            return None
        return normalize_measurement(
            RawMeasurement(
                entity_id, "home_assistant", state.state,
                state.attributes.get(ATTR_UNIT_OF_MEASUREMENT), state.last_reported, now,
                policy.revision,
            ),
            MeasurementPolicy(unit, timedelta(seconds=policy.max_age_seconds)),
            evaluated_at=now,
        )

    def _readiness(self, policy: AdvisorySettings, now: datetime, inputs: _Inputs) -> dict:
        try:
            policy.validate_enabled()
        except ValueError:
            configured = False
        else:
            configured = True
        return assess_advisory_readiness(
            *inputs, strategy=policy.strategy, configuration_revision=policy.revision,
            now=now, max_age=timedelta(seconds=policy.max_age_seconds), configuration_valid=configured,
        ).as_dict()

    def _grid_input(self, policy: AdvisorySettings, now: datetime) -> GridPower:
        if policy.grid_source_type == "split":
            return SplitGridPower(
                self._measurement(policy.grid_import_entity_id, Unit.KW, now, policy),
                self._measurement(policy.grid_export_entity_id, Unit.KW, now, policy),
            )
        return self._measurement(policy.grid_entity_id, Unit.KW, now, policy)

    def _inputs(self, policy: AdvisorySettings, now: datetime) -> _Inputs:
        grid = self._grid_input(policy, now)
        if policy.strategy == "battery":
            return (grid, self._measurement(policy.battery_power_entity_id, Unit.KW, now, policy),
                    self._measurement(policy.battery_soc_entity_id, Unit.PERCENT, now, policy))
        return grid, None, None

    def current_grid_power(self, now: datetime) -> tuple[DirectedMagnitudes, datetime] | None:
        """Return validated directional power and the measurement expiry."""
        self._require_active()
        policy = self._policy
        grid = self._grid_input(policy, now)
        freshness = timedelta(seconds=policy.max_age_seconds)
        if isinstance(grid, SplitGridPower):
            balance = assess_split_grid_power(
                grid, configuration_revision=policy.revision, now=now, max_age=freshness,
            )
            if balance.issues:
                return None
            assert balance.observed_at is not None
            assert grid.import_power is not None and grid.import_power.quantity is not None
            assert grid.export_power is not None and grid.export_power.quantity is not None
            return (DirectedMagnitudes(grid.import_power.quantity, grid.export_power.quantity),
                    balance.observed_at + freshness)
        readiness = assess_advisory_readiness(
            grid, strategy="flexible_load", configuration_revision=policy.revision, now=now, max_age=freshness,
        )
        if readiness.issues:
            return None
        assert grid is not None and grid.quantity is not None and grid.observed_at is not None
        polarity = Polarity.POSITIVE_INBOUND if policy.grid_positive_import else Polarity.POSITIVE_OUTBOUND
        return split_signed_flow(grid.quantity, polarity), grid.observed_at + freshness

    @classmethod
    def _measured_values(cls, policy: AdvisorySettings, inputs: _Inputs, now: datetime) -> dict[str, float]:
        values: dict[str, float] = {}
        grid, battery, soc = inputs
        if isinstance(grid, SplitGridPower):
            balance = assess_split_grid_power(
                grid, configuration_revision=policy.revision, now=now,
                max_age=timedelta(seconds=policy.max_age_seconds),
            )
            if balance.net is not None:
                cls._show_reading(values, "grid_import_kw", grid.import_power)
                cls._show_reading(values, "grid_export_kw", grid.export_power)
                net_kw = float(balance.net.value)
                if abs(net_kw) <= 1e9:
                    values["grid_kw"] = net_kw
        else:
            cls._show_reading(values, "grid_kw", grid, flipped=not policy.grid_positive_import)
        cls._show_reading(values, "battery_kw", battery, flipped=not policy.battery_positive_discharge)
        cls._show_reading(values, "battery_soc_percent", soc)
        return values

    async def async_dashboard(self) -> dict:
        self._require_active()
        try:
            events = await self._hass.async_add_executor_job(_read_events, self._path)
        except (OSError, sqlite3.Error, ValueError):
            events = ()
            self._storage_error = True
        self._require_active()
        history = [_as_log_item(event) for event in events]
        now = dt_util.utcnow()
        inputs = self._inputs(self._policy, now)
        readiness = self._readiness(self._policy, now, inputs)
        current = self._latest if self.enabled and not (self._storage_error or self._stopped) else None
        if current is not None:
            end = current["expires_at"]
            if current["mode_generation"] != self._runtime.modes.generation or (
                end and (datetime.fromisoformat(end) <= now or readiness["status"] != "ready"
                         or current["readings"] != self._measured_values(self._policy, inputs, now))
            ):
                current = None
        if current is not None:
            current = {key: value for key, value in current.items() if key != "mode_generation"}
            for item in history:
                if item["recommendation_id"] == current["id"] and item["kind"] in ("manual_applied", "dismissed"):
                    current = {**current, "disposition": item["kind"]}
                    break
        health = "storage_error" if self._storage_error else "invalid_settings" if self._configuration_error else None
        return {
            "mode": self._runtime.modes.mode.value,
            "settings": {**asdict(self._policy), "enabled": self.enabled},
            "sources": self._sources(), "recommendation": current, "history": history,
            "health": {"available": health is None, "message": health},
            "readiness": readiness, "schema_version": AdvisorySettings.schema_version,
            "settings_schema": AdvisorySettings.schema(),
            "configuration_revision": self._policy.revision, "stopped": self._stopped,
            "integration_version": self._integration_version, "worker": {"status": "not_configured"},
        }

    async def async_history(self) -> AdvisoryHistory:
        """Check saved source coverage on demand without blocking live decisions."""
        self._require_active()
        policy = self._policy
        revision = policy.revision
        cached = self._history_cache
        if cached is not None and cached[0] == revision and monotonic() < cached[1]:
            return cached[2]
        if self._history_lock.locked():
            raise AdvisoryUnavailable("a history check is already running")
        async with self._history_lock:
            try:
                sources = policy.configured_sources()
            except ValueError:
                sources = {}
            if any(not self._allowed_source(source) for source in sources.values()):
                sources = {}
            report = await async_read_advisory_history(
                self._hass, sources, configuration_revision=revision, now=dt_util.utcnow(),
            )
            self._require_active()
            if self._policy.revision != revision:
                raise AdvisoryUnavailable("the selected sources changed during the history check")
            if report["status"] in ("checked", "query_failed"):
                self._history_cache = (revision, monotonic() + _HISTORY_CACHE_SECONDS, report)
            return report

    def preview(self, source: dict, actor: str) -> dict:
        self._require_active()
        policy = AdvisorySettings.from_dict(source)
        if policy.enabled:
            self._validate_sources(policy)
        else:
            policy.configured_sources(require_complete=False)
        previous = asdict(replace(self._policy, enabled=self.enabled))
        changes = [{"field": key, "previous": previous[key], "value": value}
                   for key, value in asdict(policy).items() if previous[key] != value]
        now = dt_util.utcnow()
        expires_at = now + _PREVIEW_LIFETIME
        preview_id = uuid4().hex
        self._previews = {key: item for key, item in self._previews.items()
                          if item.expires_at > now and item.actor != actor}
        if len(self._previews) >= _PREVIEW_LIMIT:
            self._previews.pop(next(iter(self._previews)))
        self._previews[preview_id] = _Preview(
            policy, self._policy.revision, self._runtime.modes.generation, actor, expires_at,
        )
        return {"preview_id": preview_id, "expires_at": expires_at.isoformat(),
                "changes": changes, "readiness": self._readiness(policy, now, self._inputs(policy, now)),
                "safety_impact": "recommendations_only"}

    async def async_configure(self, preview_id: str, actor: str) -> None:
        async with self._lock:
            self._require_active()
            preview = self._previews.get(preview_id)
            if preview is None or preview.actor != actor:
                raise ValueError("preview is missing or expired")
            if (preview.expires_at <= dt_util.utcnow() or preview.revision != self._policy.revision
                    or preview.mode_generation != self._runtime.modes.generation):
                raise ValueError("preview is no longer current")
            policy = preview.policy
            if policy.enabled:
                self._validate_sources(policy)
            else:
                policy.configured_sources(require_complete=False)
            previous = asdict(replace(self._policy, enabled=self.enabled))
            if previous == asdict(policy) and not self._configuration_error:
                self._previews.pop(preview_id)
                return
            event = AdvisoryEvent(
                uuid4().hex, AdvisoryEventKind.SETTINGS_UPDATED, dt_util.utcnow(), policy.revision,
                actor_id=actor, reason_codes=("settings_changed",),
            )
            self._previews.clear()
            self._policy, self._latest = policy, None
            self._history_cache = None
            self._configuration_error = False
            old_mode = self._runtime.modes.mode
            if policy.enabled or old_mode is OperatingMode.ADVISORY:
                mode = OperatingMode.ADVISORY if policy.enabled else OperatingMode.MONITOR
                self._runtime.configure(replace(self._runtime.settings, mode=mode))
            self._hass.config_entries.async_update_entry(self._entry, options={
                **self._entry.options, **self._runtime.settings.as_dict(),
                CONF_ADVISORY: {"schema_version": policy.schema_version, **asdict(policy)},
            })
            self._runtime.notify()
            if await self._append(event) and self.enabled and not self._stopped:
                await self._evaluate_locked(force=True)

    async def async_stop(self, actor: str) -> None:
        self._require_active()
        self._stop_generation += 1
        if self._stopped:
            return
        self._stopped = True
        self._previews.clear()
        self._latest = None
        self._runtime.simulation.emergency_stop()
        self._persist_stop_state()
        async with self._lock:
            if not await self._append(self._stop_event(actor, "advisory_stopped")):
                raise AdvisoryUnavailable("stop is active but could not be written to the advisory log")

    async def async_resume(self, actor: str) -> None:
        async with self._lock:
            self._require_active()
            if not self._stopped:
                return
            stop_generation = self._stop_generation
            if not await self._append(self._stop_event(actor, "advisory_resume_requested")):
                raise AdvisoryUnavailable("could not write resume to the advisory log")
            self._require_active()
            if self._stop_generation != stop_generation:
                raise AdvisoryUnavailable("a newer stop request is active")
            self._stopped = False
            self._previews.clear()
            self._persist_stop_state()
            if not await self._append(self._stop_event(actor, "advisory_resumed")):
                self._stopped = True
                self._persist_stop_state()
                raise AdvisoryUnavailable("resume could not be recorded and stop remains active")
            if self.enabled:
                await self._evaluate_locked(force=True)

    def _stop_event(self, actor: str, reason: str) -> AdvisoryEvent:
        return AdvisoryEvent(
            uuid4().hex, AdvisoryEventKind.SETTINGS_UPDATED, dt_util.utcnow(), self._policy.revision,
            actor_id=actor, reason_codes=(reason,),
        )

    def _persist_stop_state(self) -> None:
        self._hass.config_entries.async_update_entry(self._entry, options={
            **self._entry.options, CONF_ADVISORY_STOPPED: self._stopped,
        })
        self._runtime.notify()

    async def async_evaluate(self, *, force: bool = False) -> None:
        if not self.enabled or self._stopped or self._lock.locked():
            return
        async with self._lock:
            await self._evaluate_locked(force=force)

    async def _append(self, event: AdvisoryEvent) -> bool:
        try:
            await self._hass.async_add_executor_job(_write_event, self._path, event)
        except (OSError, sqlite3.Error, ValueError):
            self._storage_error = True
            return False
        self._storage_error = False
        return True

    async def _evaluate_locked(self, *, force: bool) -> None:
        if not self.enabled or self._stopped:
            return
        policy = self._policy
        try:
            policy.validate_enabled()
        except ValueError:
            return
        now = dt_util.utcnow()
        mode_generation = self._runtime.modes.generation
        measured = self._inputs(policy, now)
        grid, battery, soc = measured
        grid_polarity = Polarity.POSITIVE_INBOUND
        if policy.grid_source_type == "signed" and not policy.grid_positive_import:
            grid_polarity = Polarity.POSITIVE_OUTBOUND
        common = {
            "configuration_revision": policy.revision, "now": now,
            "max_age": timedelta(seconds=policy.max_age_seconds), "grid_polarity": grid_polarity,
            "guard_margin_kw": policy.margin_kw,
        }
        inputs = self._measured_values(policy, measured, now)
        if policy.strategy == "battery":
            decision = evaluate_battery(
                grid, battery, soc, capacity_kwh=policy.battery_capacity_kwh,
                minimum_soc_percent=policy.min_soc, maximum_soc_percent=policy.max_soc,
                maximum_charge_kw=policy.max_charge_kw, maximum_discharge_kw=policy.max_discharge_kw,
                discharge_efficiency=policy.discharge_efficiency,
                battery_polarity=Polarity.POSITIVE_OUTBOUND if policy.battery_positive_discharge
                else Polarity.POSITIVE_INBOUND, **common,
            )
        else:
            decision = evaluate_flexible_load(grid, flexible_load_kw=policy.flexible_load_kw, **common)
        expires = decision.valid_until
        power = float(decision.proposed_kw) if decision.proposed_kw is not None else None
        status, action, reason = decision.status.value, decision.action.value if decision.action else None, decision.reason.value
        fingerprint = (status, action, reason, power)
        previous = self._latest
        if (previous is not None and not force and not self._storage_error
                and previous["mode_generation"] == mode_generation):
            current_fingerprint = (previous["status"], previous["action"], previous["reason"], previous["proposed_kw"])
            prior_end = previous["expires_at"]
            if current_fingerprint == fingerprint and (
                not prior_end or (previous["readings"] == inputs and datetime.fromisoformat(prior_end) > now)
            ):
                return
        event_id = uuid4().hex
        proposed = status == "proposed"
        event = AdvisoryEvent(
            event_id, AdvisoryEventKind.PROPOSED if proposed else AdvisoryEventKind.NO_ACTION,
            now, policy.revision, recommendation_id=event_id if proposed else None,
            reason_codes=(reason,), status=status, action=action, proposed_kw=decision.proposed_kw, expires_at=expires,
        )
        if (await self._append(event) and self.enabled and not self._stopped
                and mode_generation == self._runtime.modes.generation):
            self._latest = {
                "id": event_id, "created_at": now.isoformat(),
                "expires_at": expires.isoformat() if expires else None,
                "status": status, "reason": reason, "action": action,
                "proposed_kw": power, "readings": inputs, "mode_generation": mode_generation,
            }

    @staticmethod
    def _show_reading(inputs: dict[str, float], key: str, measurement: Measurement | None,
                      *, flipped: bool = False) -> None:
        if measurement is not None and measurement.quantity is not None:
            value = float(measurement.quantity.value)
            if abs(value) <= 1e9:
                inputs[key] = -value if flipped else value

    async def async_record(self, recommendation_id: str, disposition: str, actor: str) -> None:
        async with self._lock:
            self._require_active()
            try:
                await self._hass.async_add_executor_job(
                    _record_disposition, self._path, recommendation_id,
                    AdvisoryEventKind(disposition), actor, dt_util.utcnow(),
                )
            except (OSError, sqlite3.Error) as error:
                self._storage_error = True
                raise AdvisoryUnavailable("could not write the manual advisory outcome") from error
            self._storage_error = False
