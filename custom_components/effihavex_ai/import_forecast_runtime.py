"""Single-meter next-day grid import forecast controller (immutable as-issued SQLite)."""

from __future__ import annotations

from asyncio import Lock
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .ehx_core.import_forecast import (
    IMPORT_FORECAST_TARGET,
    MIN_COMPLETE_DAYS,
    build_import_forecast,
    evaluate_as_issued,
    evaluate_retrospective,
)
from .ehx_core.temporal import as_utc
from .storage import OperationalStore

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .runtime import EffiHavexConfigEntry


def _read_and_score(
    path: Path, source_id: str, actual_days: list[dict[str, Any]], cutoff,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """Read archived forecasts and compute both as-issued and retrospective accuracy off-loop."""
    archived: list[dict[str, Any]] = []
    if path.is_file():
        store = OperationalStore(path)
        archived = store.list_import_forecasts(source_id, limit=60)
    as_issued = evaluate_as_issued(archived, actual_days)
    retrospective = evaluate_retrospective(actual_days, data_cutoff=cutoff) if actual_days else evaluate_retrospective([], data_cutoff=cutoff)
    return archived, as_issued, retrospective


def _persist_forecast(
    path: Path, source_id: str, record: dict[str, Any],
) -> tuple[bool, list[dict[str, Any]]]:
    path.parent.mkdir(parents=True, exist_ok=True)
    store = OperationalStore(path)
    inserted = store.record_import_forecast(source_id, record)
    archived = store.list_import_forecasts(source_id, limit=60)
    return inserted, archived


class ImportForecastController:
    """Manages local next-day ``grid_import`` forecasts separate from PV/base_load."""

    def __init__(self, hass: HomeAssistant, entry: EffiHavexConfigEntry) -> None:
        self._hass = hass
        self._entry = entry
        self._runtime = entry.runtime_data
        self._path = Path(hass.config.path(".storage", f"{DOMAIN}-{entry.entry_id}.sqlite3"))
        self._lock = Lock()

    def _source_context(self) -> tuple[dict[str, Any] | None, str | None]:
        observer = self._runtime.observer
        if observer is None or not observer.enabled:
            return None, "observer_disabled"
        if observer.paused:
            return None, "paused"
        preview = observer._preview()
        if not preview:
            return None, "meter_required"
        if preview["metric"] != "import":
            return None, "import_meter_required"
        if preview["issue"]:
            return preview, preview["issue"]
        return preview, None

    async def async_dashboard(self, user_id: str) -> dict[str, Any]:
        """Read stored forecasts and cached observer days without dispatching to PC or scanning Recorder."""
        preview, blocker = self._source_context()
        base: dict[str, Any] = {
            "schema_version": 1,
            "target": IMPORT_FORECAST_TARGET,
            "unit": "kWh",
            "required_days": MIN_COMPLETE_DAYS,
            "physical_control_supported": False,
            "effective_autonomy": "l0",
            "scope_note": "grid_import_only",
        }
        if blocker or not preview:
            return {
                **base,
                "status": "unavailable",
                "reason": blocker or "meter_required",
                "latest": None,
                "history": [],
                "as_issued_accuracy": evaluate_as_issued([], []),
                "retrospective_accuracy": evaluate_retrospective([], data_cutoff=dt_util.utcnow()),
            }
        source_id = str(preview["source_id"])
        observer = self._runtime.observer
        cached = observer._report(user_id)
        actual_days = list(cached["days"]) if cached and cached.get("metric") == "import" else []
        cutoff = as_utc(dt_util.utcnow())
        archived, as_issued, retrospective = await self._hass.async_add_executor_job(
            _read_and_score, self._path, source_id, actual_days, cutoff,
        )
        latest = archived[0] if archived else None
        return {
            **base,
            "status": "ready" if latest else ("insufficient_history" if cached and len(actual_days) < MIN_COMPLETE_DAYS else "not_generated"),
            "reason": None if latest else ("no_archived_forecast" if cached else "load_history_first"),
            "latest": latest,
            "history": archived[:14],
            "as_issued_accuracy": as_issued,
            "retrospective_accuracy": retrospective,
            "cached_days_count": len(actual_days),
            "observer_revision": observer.revision,
            "timezone": self._hass.config.time_zone,
        }

    async def async_generate(self, user_id: str, *, revision: str | None = None) -> dict[str, Any]:
        """Compute and immutably archive a local next-day ``grid_import`` forecast."""
        if self._lock.locked():
            raise RuntimeError("forecast generation already running")
        async with self._lock:
            preview, blocker = self._source_context()
            if blocker or not preview:
                return {
                    "schema_version": 1,
                    "target": IMPORT_FORECAST_TARGET,
                    "unit": "kWh",
                    "status": "unavailable",
                    "reason": blocker or "meter_required",
                    "latest": None,
                    "physical_control_supported": False,
                }
            observer = self._runtime.observer
            if revision is not None and revision != observer.revision:
                raise ValueError("stale observer revision")
            start_revision = observer.revision
            report = await observer.history(user_id, 30)
            if observer.revision != start_revision or observer.paused or not observer.enabled:
                raise RuntimeError("observer changed during forecast calculation")
            now = dt_util.utcnow()
            zone = await dt_util.async_get_time_zone(self._hass.config.time_zone)
            local_now = as_utc(now).astimezone(zone)
            target_date = (local_now.date() + timedelta(days=1)).isoformat()
            # Data cutoff is the end of the last completed local day strictly before now.
            data_cutoff = as_utc(now)
            days = list(report.get("days", ()))
            source_id = str(preview["source_id"])
            settings_rev = f"{observer.revision[:16]}:{self._hass.config.time_zone}"
            forecast = build_import_forecast(
                days,
                target_date=target_date,
                issued_at=now,
                data_cutoff=data_cutoff,
                timezone_name=self._hass.config.time_zone,
                source_id=source_id,
                source_revision=observer.revision,
                settings_revision=settings_rev,
                origin="local",
            )
            if forecast["status"] == "ready":
                await self._hass.async_add_executor_job(_persist_forecast, self._path, source_id, forecast)
            archived, as_issued, retrospective = await self._hass.async_add_executor_job(
                _read_and_score, self._path, source_id, days, data_cutoff,
            )
            return {
                "schema_version": 1,
                "target": IMPORT_FORECAST_TARGET,
                "unit": "kWh",
                "required_days": MIN_COMPLETE_DAYS,
                "status": forecast["status"],
                "reason": forecast.get("reason"),
                "latest": forecast,
                "history": archived[:14],
                "as_issued_accuracy": as_issued,
                "retrospective_accuracy": retrospective,
                "cached_days_count": len(days),
                "observer_revision": observer.revision,
                "timezone": self._hass.config.time_zone,
                "scope_note": "grid_import_only",
                "physical_control_supported": False,
                "effective_autonomy": "l0",
            }
