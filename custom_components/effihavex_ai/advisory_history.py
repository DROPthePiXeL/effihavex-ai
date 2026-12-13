"""Report aggregate coverage of configured advisory sources using Recorder."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from math import isfinite
from typing import TYPE_CHECKING, Literal, TypedDict, TypeGuard

from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.recorder import get_instance

from .ehx_core.engineering import Dimension, Unit
from .ehx_core.temporal import as_utc

if TYPE_CHECKING:
    from homeassistant.components.recorder.statistics import StatisticsRow


_HOUR = timedelta(hours=1)
_WINDOW = timedelta(days=7)
_EXPECTED_BUCKETS = _WINDOW // _HOUR
_SECONDS_PER_BUCKET = int(_HOUR.total_seconds())
_MAX_SOURCES = 4
_ROLES = {
    "grid_power": Dimension.POWER,
    "grid_import": Dimension.POWER,
    "grid_export": Dimension.POWER,
    "battery_power": Dimension.POWER,
    "soc": Dimension.PERCENTAGE,
}
_DIRECTIONAL_ROLES = frozenset({"grid_import", "grid_export"})
_HistoryStatus = Literal["checked", "not_configured", "recorder_unavailable", "query_failed"]


class HistorySignal(TypedDict):
    """Coverage of a single role without the entity identifier or its values."""

    role: str
    buckets: int
    first_bucket: str | None
    last_bucket: str | None


class AdvisoryHistory(TypedDict):
    """Local availability check over a fixed UTC window."""

    schema_version: int
    status: _HistoryStatus
    start: str
    end: str
    bucket_minutes: int
    expected_buckets: int
    configuration_revision: str
    signals: list[HistorySignal]


def _finite(value: object) -> TypeGuard[float | int]:
    return type(value) in (float, int) and isfinite(value)


def _hour_starts(
    rows: Sequence[StatisticsRow], role: str, start: datetime, end: datetime,
) -> set[float]:
    """Count complete UTC rows with suitable numeric aggregates once per slot."""
    first = start.timestamp()
    last = end.timestamp()
    starts = set()
    for row in rows:
        timestamp = row.get("start")
        mean = row.get("mean")
        if (not _finite(timestamp) or not first <= timestamp < last
                or (timestamp - first) % _SECONDS_PER_BUCKET
                or row.get("end") != timestamp + _SECONDS_PER_BUCKET or not _finite(mean)):
            continue
        if role in _DIRECTIONAL_ROLES or role == "soc":
            minimum = row.get("min")
            if not _finite(minimum) or not 0 <= minimum <= mean:
                continue
        if role == "soc":
            maximum = row.get("max")
            if not _finite(maximum) or not mean <= maximum <= 100:
                continue
        starts.add(timestamp)
    return starts


def _read_hourly_coverage(
    hass: HomeAssistant, sources: dict[str, str], start: datetime, end: datetime,
) -> list[HistorySignal] | None:
    """Read only matching hourly statistics on the Recorder executor."""
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import get_metadata, statistics_during_period
    from sqlalchemy.exc import SQLAlchemyError

    try:
        metadata = get_metadata(hass, statistic_ids=set(sources.values()))
        compatible = set()
        for role, entity_id in sources.items():
            if entity_id not in metadata:
                continue
            _, description = metadata[entity_id]
            try:
                unit = Unit(description["unit_of_measurement"])
            except (TypeError, ValueError):
                continue
            if (description["source"] == "recorder" and description["mean_type"] == StatisticMeanType.ARITHMETIC
                    and unit.dimension is _ROLES[role]):
                compatible.add(entity_id)
        history = (
            statistics_during_period(hass, start, end, compatible, "hour", None, {"mean", "min", "max"})
            if compatible else {}
        )
    except SQLAlchemyError:
        return None

    signals: list[HistorySignal] = []
    for role, entity_id in sources.items():
        starts = _hour_starts(history.get(entity_id, ()), role, start, end)
        signals.append({
            "role": role,
            "buckets": len(starts),
            "first_bucket": datetime.fromtimestamp(min(starts), UTC).isoformat() if starts else None,
            "last_bucket": datetime.fromtimestamp(max(starts), UTC).isoformat() if starts else None,
        })
    return signals


async def async_read_advisory_history(
    hass: HomeAssistant, sources: Mapping[str, str], *, configuration_revision: str, now: datetime,
) -> AdvisoryHistory:
    """Read configured sources only. Callers authorize access and bound request frequency."""
    end = as_utc(now).replace(minute=0, second=0, microsecond=0)
    start = end - _WINDOW
    report: AdvisoryHistory = {
        "schema_version": 1,
        "status": "not_configured",
        "start": start.isoformat(),
        "end": end.isoformat(),
        "bucket_minutes": _SECONDS_PER_BUCKET // 60,
        "expected_buckets": _EXPECTED_BUCKETS,
        "configuration_revision": configuration_revision,
        "signals": [],
    }
    if not sources:
        return report
    if (len(sources) > _MAX_SOURCES or any(
        role not in _ROLES or not isinstance(entity_id, str)
        or not entity_id.startswith("sensor.") or not valid_entity_id(entity_id)
        for role, entity_id in sources.items()
    ) or len(set(sources.values())) != len(sources)):
        raise ValueError("history requires up to four distinct configured advisory sensors")
    report["status"] = "recorder_unavailable"
    if "recorder" not in hass.config.components:
        return report
    try:
        instance = get_instance(hass)
    except KeyError:
        return report
    connection = instance.async_db_connected
    if not connection.done() or connection.cancelled() or not connection.result():
        return report
    try:
        signals = await instance.async_add_executor_job(_read_hourly_coverage, hass, dict(sources), start, end)
    except (HomeAssistantError, OSError, RuntimeError):
        signals = None
    if signals is None:
        report["status"] = "query_failed"
    else:
        report["status"] = "checked"
        report["signals"] = signals
    return report
