"""On-demand, local power forecasts from explicitly selected Recorder signals."""

from __future__ import annotations

from asyncio import Lock
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from time import monotonic
from typing import TYPE_CHECKING, Literal, TypedDict
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from homeassistant.const import ATTR_DEVICE_CLASS, ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import HomeAssistant, State, valid_entity_id
from homeassistant.util import dt as dt_util

from .const import CONF_FORECASTS, DOMAIN
from .ehx_core.engineering import Dimension, Quantity, Unit
from .ehx_core.forecast_baseline import ForecastRequest, issue_forecast
from .ehx_core.forecast_wire import ForecastTarget
from .ehx_core.forecasts import ForecastSnapshot
from .ehx_core.temporal import TimeInterval
from .forecast_accuracy import ForecastAccuracy, forecast_accuracy
from .forecast_history import ForecastHistory, async_read_forecast_history
from .sources import sensor_choices, sensor_dimension, sensor_options
from .storage import OperationalStore

if TYPE_CHECKING:
    from .runtime import EffiHavexConfigEntry

_HOUR = timedelta(hours=1)
_HORIZON = 24
_TARGETS = {"pv": ForecastTarget.PV, "base_load": ForecastTarget.BASE_LOAD}
_CACHE_SECONDS = 300


class ForecastUnavailable(RuntimeError):
    """The operation cannot be completed for this entry."""


class StaleForecastSettings(ValueError):
    """The caller must refresh its source mapping."""


@dataclass(frozen=True, slots=True)
class ForecastSettings:
    pv_entity_id: str = ""
    base_load_entity_id: str = ""

    @classmethod
    def parse(cls, raw: object) -> ForecastSettings:
        if not isinstance(raw, dict) or set(raw) != {"pv_entity_id", "base_load_entity_id"}:
            raise ValueError("expected PV and base-load sensor selections")
        for value in raw.values():
            if not isinstance(value, str) or value and (
                len(value) > 255 or not value.startswith("sensor.") or not valid_entity_id(value)
            ):
                raise ValueError("expected a power sensor or an empty selection")
        if raw["pv_entity_id"] and raw["pv_entity_id"] == raw["base_load_entity_id"]:
            raise ValueError("PV and base load require separate measurements")
        return cls(**raw)

    def sources(self) -> dict[str, str]:
        return {key: value for key, value in (
            ("pv", self.pv_entity_id), ("base_load", self.base_load_entity_id),
        ) if value}


class HourlyPoint(TypedDict):
    start: str
    end: str
    kw: float | None
    method: str | None
    sample_count: int


class TargetReport(TypedDict):
    role: str
    status: Literal[
        "not_configured", "source_unavailable", "insufficient_history",
        "recorder_unavailable", "query_failed", "ready", "partial",
    ]
    history_hours: int
    latest_ended_at: str | None
    snapshot_id: str | None
    accuracy: ForecastAccuracy | None
    points: list[HourlyPoint]


class ForecastReport(TypedDict):
    schema_version: Literal[1]
    configuration_revision: str
    issued_at: str
    source: Literal["recorder_hourly_mean"]
    lookback_hours: int
    horizon_hours: int
    targets: list[TargetReport]


def _forecast_target(
    role: str, history: ForecastHistory, intervals: tuple[TimeInterval, ...],
    issued_at: datetime, revision: str, zone: ZoneInfo, report: TargetReport,
) -> ForecastSnapshot | None:
    """Keep unknown slots out of the archived point forecast and preserve measured zeros."""
    series = history.series[role]
    report["history_hours"] = series.count
    if not series.points:
        report["status"] = ("insufficient_history" if series.status == "no_usable_buckets"
                            else "source_unavailable")
        return None
    report["latest_ended_at"] = max(point.interval.end for point in series.points).isoformat()
    fingerprint = sha256()
    for point in series.points:
        fingerprint.update(f"{point.observation_id}:{point.quantity.value}".encode())
        fingerprint.update(b"\n")
    request = ForecastRequest(
        role, _TARGETS[role], issued_at, intervals, revision, fingerprint.hexdigest(),
        default=Quantity(0, Unit.KW), zone=zone,
    )
    baseline = issue_forecast(request, series.points)
    supported = {"daily_profile", "weekly_profile"}
    if role == "base_load":
        supported.add("persistence")
    accepted = []
    for point in baseline.points:
        known = point.method in supported
        if known:
            accepted.append(replace(point, p10=None, p90=None))
        report["points"].append({
            "start": point.interval.start.isoformat(), "end": point.interval.end.isoformat(),
            "kw": float(point.quantity.value) if known else None,
            "method": point.method if known else None,
            "sample_count": point.sample_count if known and point.sample_count else 0,
        })
    if not accepted:
        report["status"] = "insufficient_history"
        report["points"] = []
        return None
    report["status"] = "ready" if len(accepted) == len(intervals) else "partial"
    snapshot_id = sha256(f"recorder-point-v1:{baseline.snapshot_id}".encode()).hexdigest()
    report["snapshot_id"] = snapshot_id
    return replace(
        baseline, snapshot_id=snapshot_id, signal_id=f"recorder:{role}", points=tuple(accepted),
        confidence="point_only", source="recorder_hourly_mean",
        provenance=(*baseline.provenance, f"zone:{zone.key}", "policy:recorder-point-v1"),
    )


def _build_forecast(
    settings: ForecastSettings, eligible: dict[str, str], history: ForecastHistory,
    revision: str, time_zone: str, issued_at: datetime,
) -> tuple[ForecastReport, tuple[ForecastSnapshot, ...]]:
    """Run the limited shared baseline in the executor, including time-zone lookup."""
    zone = ZoneInfo(time_zone)
    first = issued_at.replace(minute=0, second=0, microsecond=0) + _HOUR
    intervals = tuple(TimeInterval(first + i * _HOUR, first + (i + 1) * _HOUR) for i in range(_HORIZON))
    snapshots = []
    targets: list[TargetReport] = []
    configured = settings.sources()
    for role in _TARGETS:
        target: TargetReport = {
            "role": role, "status": "not_configured", "history_hours": 0,
            "latest_ended_at": None, "snapshot_id": None, "accuracy": None, "points": [],
        }
        targets.append(target)
        if role not in configured:
            continue
        if role not in eligible:
            target["status"] = "source_unavailable"
        elif history.status != "ready":
            target["status"] = history.status
        else:
            vintage = _forecast_target(role, history, intervals, issued_at, revision, zone, target)
            if vintage:
                snapshots.append(vintage)
    return {
        "schema_version": 1, "configuration_revision": revision, "issued_at": issued_at.isoformat(),
        "source": "recorder_hourly_mean", "lookback_hours": (history.end - history.start) // _HOUR,
        "horizon_hours": _HORIZON, "targets": targets,
    }, tuple(snapshots)


def _publish(
    path: Path, snapshots: tuple[ForecastSnapshot, ...], report: ForecastReport, history: ForecastHistory,
) -> None:
    """Score only previously published predictions before recording the new issue."""
    if not snapshots and not path.is_file():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    store = OperationalStore(path)
    for target in report["targets"]:
        role = target["role"]
        if not target["history_hours"]:
            continue
        vintages = store.recorder_forecast_history(
            f"recorder:{role}", start=history.start, as_of=datetime.fromisoformat(report["issued_at"]),
        )
        target["accuracy"] = forecast_accuracy(
            vintages, history.series[role].points, revision=report["configuration_revision"],
        )
    if snapshots:
        store.record_recorder_forecasts(snapshots, dt_util.utcnow())


def _power_sensor(state: State) -> bool:
    return (state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) in (Unit.W, Unit.KW)
            and state.attributes.get(ATTR_DEVICE_CLASS) in (None, "power"))


class ForecastController:
    """Keep one active calculation and at most one short-lived dashboard result."""

    def __init__(self, hass: HomeAssistant, entry: EffiHavexConfigEntry) -> None:
        self._hass = hass
        self._entry = entry
        self._runtime = entry.runtime_data
        self._path = Path(hass.config.path(".storage", f"{DOMAIN}-{entry.entry_id}.sqlite3"))
        self._lock = Lock()
        self._cache: tuple[float, ForecastReport] | None = None
        self._settings = ForecastSettings()
        stored = entry.options.get(CONF_FORECASTS)
        if (isinstance(stored, dict) and type(stored.get("schema_version")) is int
                and stored["schema_version"] == 1 and set(stored) == {"schema_version", "settings"}):
            try:
                self._settings = ForecastSettings.parse(stored.get("settings"))
            except ValueError:
                # Invalid saved mappings must never authorize history access.
                self._settings = ForecastSettings()

    @property
    def revision(self) -> str:
        payload = [1, self._hass.config.time_zone, self._settings.pv_entity_id, self._settings.base_load_entity_id]
        return sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()

    def _check(self, revision: str) -> None:
        if self._runtime.closed:
            raise ForecastUnavailable("forecast entry unloaded")
        if revision != self.revision:
            raise StaleForecastSettings("forecast mapping changed")

    def _eligible(self, settings: ForecastSettings) -> dict[str, str]:
        result = {}
        for role, entity_id in settings.sources().items():
            state = self._hass.states.get(entity_id)
            if state is not None and _power_sensor(state) and sensor_dimension(self._hass, state) is Dimension.POWER:
                result[role] = entity_id
        return result

    @property
    def planning_sources_ready(self) -> bool:
        """A cost comparison needs two eligible, explicitly mapped measurements."""
        return len(self._eligible(self._settings)) == len(_TARGETS)

    def dashboard(self) -> dict:
        active = tuple(self._settings.sources().values())
        choices = sensor_choices(self._hass, active)["power"]
        return {
            "schema_version": 1, "configuration_revision": self.revision,
            "settings": asdict(self._settings), "sources": sensor_options([s for s in choices if _power_sensor(s)]),
        }

    def configure(self, raw: dict, revision: str) -> dict:
        self._check(revision)
        settings = ForecastSettings.parse(raw)
        if self._lock.locked():
            raise ForecastUnavailable("forecast calculation in progress")
        if settings == self._settings:
            return self.dashboard()
        if self._eligible(settings) != settings.sources():
            raise ValueError("select compatible W or kW sensors")
        saved = {"schema_version": 1, "settings": asdict(settings)}
        self._hass.config_entries.async_update_entry(
            self._entry, options={**self._entry.options, CONF_FORECASTS: saved},
        )
        self._settings = settings
        self._cache = None
        return self.dashboard()

    async def async_generate(self, revision: str) -> ForecastReport:
        self._check(revision)
        if self._lock.locked():
            raise ForecastUnavailable("forecast calculation in progress")
        async with self._lock:
            settings = self._settings
            now = dt_util.utcnow()
            eligible = self._eligible(settings)
            if self._cache is not None and eligible == settings.sources():
                deadline, cached = self._cache
                issued = datetime.fromisoformat(cached["issued_at"])
                if (cached["configuration_revision"] == revision and monotonic() < deadline
                        and issued <= now < issued.replace(minute=0, second=0, microsecond=0) + _HOUR):
                    return cached
            history = await async_read_forecast_history(self._hass, eligible, now=now)
            self._check(revision)
            issued_at = dt_util.utcnow()
            if history.available_at and history.available_at > issued_at:
                raise ForecastUnavailable("forecast history is ahead of the current clock")
            try:
                report, snapshots = await self._hass.async_add_executor_job(
                    _build_forecast, settings, eligible, history, revision, self._hass.config.time_zone, issued_at,
                )
            except ZoneInfoNotFoundError as error:
                raise ForecastUnavailable("forecast time zone is unavailable") from error
            self._check(revision)
            if self._eligible(settings) != eligible:
                raise StaleForecastSettings("forecast sources changed")
            if any(target["history_hours"] for target in report["targets"]):
                try:
                    await self._hass.async_add_executor_job(_publish, self._path, snapshots, report, history)
                except (OSError, sqlite3.Error, ValueError) as error:
                    raise ForecastUnavailable("forecast storage is unavailable") from error
                self._check(revision)
                if snapshots and len(snapshots) == len(settings.sources()):
                    self._cache = (monotonic() + _CACHE_SECONDS, report)
            return report
