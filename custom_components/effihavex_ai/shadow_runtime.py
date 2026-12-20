"""Opt-in shadow evidence for the single-load cost comparison. No device services."""

from __future__ import annotations

from asyncio import Lock
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from homeassistant.helpers.recorder import get_instance
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import CONF_FORECASTS, DOMAIN
from .ehx_core.contracts import OperatingMode
from .ehx_core.engineering import Dimension
from .ehx_core.tariff_forecast import compile_tariff_forecast
from .ehx_core.tariff_profiles import TariffCatalog
from .ehx_core.temporal import TimeInterval, as_utc
from .forecast_history import ForecastHistory, _read_hourly_history
from .forecast_runtime import ForecastSettings, _power_sensor
from .shadow_metrics import Observation, evaluate_shadow
from .sources import sensor_dimension
from .storage import OperationalStore
from .timeline_runtime import TimelineRequest

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .runtime import EffiHavexConfigEntry

MAX_RECORDS = 12
_HOUR = timedelta(hours=1)
_PUBLIC = {
    "schema_version", "id", "status", "reason", "strategy", "reference", "confidence",
    "device_entity_id", "power_kw", "duration_hours", "horizon_hours", "profile_name", "currency",
    "recorded_at", "issued_at", "as_of", "tariff_published_at", "window_start", "window_end",
    "start", "end", "expected_cost", "expected_savings", "valid_count", "alternatives",
    "outcome", "evaluated_at", "observed_hours", "snapshot_ids", "forecast_revision", "tariff_revision",
}


@dataclass(frozen=True, slots=True)
class _ShadowContext:
    generation: int
    stop_generation: int
    forecast_revision: str
    sources: dict[str, str]


class ShadowUnavailable(RuntimeError):
    """A stable error code without private measurements."""


def _freeze(
    path: Path, report: dict, device_id: str, catalog: TariffCatalog, saved_at: datetime,
) -> dict:
    """Copy only the original decision inputs, before the observation period begins."""
    as_of = as_utc(datetime.fromisoformat(report["as_of"]))
    start = as_utc(datetime.fromisoformat(report["expires_at"]))
    horizon = TimeInterval(start, start + report["horizon_hours"] * _HOUR)
    if (catalog.revision != report["tariff_revision"] or saved_at.isoformat() != report["tariff_published_at"]
            or not saved_at <= as_of < start or not path.is_file()):
        raise ShadowUnavailable("stale_configuration")
    prices = compile_tariff_forecast(catalog, horizon, published_at=saved_at, as_of=as_of)
    store = OperationalStore(path)
    forecasts = {}
    for role in ("pv", "base_load"):
        snapshot = store.forecast_at(f"recorder:{role}", as_of=as_of)
        if (snapshot is None or snapshot.snapshot_id != report["snapshot_ids"][role]
                or snapshot.configuration_revision != report["forecast_revision"]
                or snapshot.issued_at.isoformat() != report["issued_at"]):
            raise ShadowUnavailable("stale_configuration")
        forecasts[role] = {
            point.interval.start.isoformat(): str(point.quantity.value)
            for point in snapshot.points if horizon.contains(point.interval.start)
        }
    rates = [
        [window.interval.start.isoformat(), window.interval.end.isoformat(),
         str(window.import_rate) if window.import_rate is not None else None,
         str(window.export_rate) if window.export_rate is not None else None]
        for window in prices.windows
    ]
    choice = report["candidates"][report["best_index"]]
    return {
        **{key: report[key] for key in (
            "schema_version", "power_kw", "duration_hours", "horizon_hours", "currency", "profile_name",
            "snapshot_ids", "issued_at", "as_of", "forecast_revision", "tariff_revision", "tariff_published_at",
            "valid_count",
        )},
        "id": uuid4().hex, "device_entity_id": device_id, "status": "pending", "reason": None,
        "strategy": "minimum_cost", "reference": "metered_device", "confidence": "point_only",
        "window_start": start.isoformat(), "window_end": horizon.end.isoformat(),
        "start": choice["start"], "end": choice["end"], "expected_cost": choice["cost"],
        "expected_savings": report["savings"], "outcome": None, "rates": rates, "forecasts": forecasts,
        "alternatives": [
            {"start": slot["start"], "cost": slot["cost"], "reason": slot["reason"]}
            for slot in report["candidates"] if slot is not choice
        ],
    }


def _assess(record: dict, history: ForecastHistory, now: datetime) -> dict:
    """Preserve matched hourly averages only for the explicit observation period."""
    if history.status != "ready" or history.available_at is None or history.available_at > now:
        raise ShadowUnavailable("unavailable")
    channels = {
        role: {p.interval.start: str(p.quantity.value) for p in history.series[role].points}
        for role in ("device", "pv", "base_load")
    }
    observed: list[Observation] = []
    for index in range(record["horizon_hours"]):
        start = history.start + index * _HOUR
        if all(start in series for series in channels.values()):
            observed.append({
                "start": start.isoformat(), "pv": channels["pv"][start],
                "base_load": channels["base_load"][start], "device": channels["device"][start],
            })
    return {
        **record, **evaluate_shadow(record, observed, now), "evaluated_at": now.isoformat(),
        "observations": observed, "observed_hours": len(observed),
    }


class ShadowController:
    """Keep up to twelve local decisions and outcomes in a private, versioned HA store."""

    def __init__(self, hass: HomeAssistant, entry: EffiHavexConfigEntry) -> None:
        self._hass = hass
        self._entry = entry
        self._runtime = entry.runtime_data
        self._path = Path(hass.config.path(".storage", f"{DOMAIN}-{entry.entry_id}.sqlite3"))
        self._store = Store(hass, 1, f"{DOMAIN}.shadow.{entry.entry_id}", private=True, atomic_writes=True)
        self._lock = Lock()

    def _active(self) -> None:
        runtime = self._runtime
        if (runtime.closed or runtime.advisory is None or runtime.forecasts is None
                or runtime.timeline is None or runtime.tariffs is None):
            raise ShadowUnavailable("unavailable")

    def _sources(self, device: str) -> dict[str, str]:
        if not self._runtime.forecasts.planning_sources_ready:
            raise ShadowUnavailable("forecast_sources")
        settings = ForecastSettings.parse(self._entry.options[CONF_FORECASTS]["settings"])
        state = self._hass.states.get(device)
        sources = settings.sources()
        if (device in sources.values() or state is None or not _power_sensor(state)
                or sensor_dimension(self._hass, state) is not Dimension.POWER):
            raise ValueError("use a distinct load meter")
        return {**sources, "device": device}

    def _token(self, device: str) -> _ShadowContext:
        self._active()
        runtime = self._runtime
        if runtime.advisory.stopped:
            raise ShadowUnavailable("stopped")
        if runtime.modes.mode not in (OperatingMode.MONITOR, OperatingMode.ADVISORY):
            raise ShadowUnavailable("mode_unavailable")
        return _ShadowContext(runtime.modes.generation, runtime.advisory.stop_generation,
                              runtime.forecasts.revision, self._sources(device))

    def _dashboard(self, records: list[dict]) -> dict:
        self._active()
        dashboard = self._runtime.forecasts.dashboard()
        mapped = set(dashboard["settings"].values())
        return {
            "schema_version": 1, "stopped": self._runtime.advisory.stopped,
            "sources": [s for s in dashboard["sources"] if s["entity_id"] not in mapped],
            "records": [{k: v for k, v in record.items() if k in _PUBLIC} for record in records],
        }

    async def async_request(self, command: str, message: dict) -> dict:
        """Serialize reads and writes, rejecting overlapping requests rather than queueing."""
        self._active()
        if self._lock.locked():
            raise ShadowUnavailable("unavailable")
        async with self._lock:
            generation = self._runtime.modes.generation
            stop_generation = self._runtime.advisory.stop_generation
            records = await self._store.async_load()
            if records is None:
                records = []
            if (not isinstance(records, list) or len(records) > MAX_RECORDS
                    or any(not isinstance(r, dict) or r.get("schema_version") != 1 for r in records)):
                raise ShadowUnavailable("unavailable")
            if command == "dashboard":
                return self._dashboard(records)
            self._active()
            if (self._runtime.modes.generation != generation
                    or self._runtime.advisory.stop_generation != stop_generation):
                raise ShadowUnavailable("stale_configuration")
            if command == "record":
                request = TimelineRequest(message["power_kw"], message["duration_hours"], message["horizon_hours"])
                device = message["device_entity_id"]
                token = self._token(device)
                report = await self._runtime.timeline.async_compare(request)
                if report["reason"]:
                    raise ShadowUnavailable(report["reason"])
                catalog, saved_at = self._runtime.tariffs.planning_inputs
                if saved_at is None:
                    raise ShadowUnavailable("tariff_profile")
                record = await self._hass.async_add_executor_job(
                    _freeze, self._path, report, device, catalog, saved_at,
                )
                record["recorded_at"] = dt_util.utcnow().isoformat()
                updated = [record, *records[:MAX_RECORDS - 1]]
            elif command == "evaluate":
                record = next((r for r in records if r["id"] == message["record_id"]), None)
                if record is None:
                    raise ValueError("unknown shadow record")
                device = record["device_entity_id"]
                token = self._token(device)
                if record["status"] in ("evaluated", "unequal_energy"):
                    return self._dashboard(records)
                outcome = await self._evaluate(record, token.sources)
                updated = [outcome if r is record else r for r in records]
            else:
                raise ValueError("invalid shadow command")

            def recheck() -> None:
                if self._token(device) != token or record["forecast_revision"] != self._runtime.forecasts.revision:
                    raise ShadowUnavailable("stale_configuration")
                if command == "record":
                    as_of = datetime.fromisoformat(record["as_of"])
                    start = datetime.fromisoformat(record["window_start"])
                    if (self._runtime.tariffs.planning_inputs != (catalog, saved_at)
                            or not as_of <= dt_util.utcnow() < start):
                        raise ShadowUnavailable("stale_configuration")

            recheck()
            await self._store.async_save(updated)
            try:
                recheck()
            except (ShadowUnavailable, ValueError):
                await self._store.async_save(records)
                raise
            return self._dashboard(updated)

    async def _evaluate(self, record: dict, sources: dict[str, str]) -> dict:
        if record["forecast_revision"] != self._runtime.forecasts.revision:
            raise ShadowUnavailable("stale_configuration")
        start = as_utc(datetime.fromisoformat(record["window_start"]))
        end = as_utc(datetime.fromisoformat(record["window_end"]))
        if not 1 <= record["horizon_hours"] <= 24 or end - start != record["horizon_hours"] * _HOUR:
            raise ShadowUnavailable("unavailable")
        if end > dt_util.utcnow():
            raise ShadowUnavailable("not_due")
        if "recorder" not in self._hass.config.components:
            raise ShadowUnavailable("unavailable")
        recorder = get_instance(self._hass)
        ready = recorder.async_db_connected
        if not ready.done() or ready.cancelled() or ready.exception() or not ready.result():
            raise ShadowUnavailable("unavailable")
        history = await recorder.async_add_executor_job(_read_hourly_history, self._hass, sources, start, end)
        return await self._hass.async_add_executor_job(_assess, record, history, dt_util.utcnow())
