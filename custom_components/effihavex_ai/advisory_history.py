"""Report aggregate coverage of configured advisory sources using Recorder."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from math import isfinite
from typing import TYPE_CHECKING, Literal, TypedDict, TypeGuard

from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.recorder import get_instance
from homeassistant.util import dt as dt_util

from .ehx_core.engineering import Dimension, Unit
from .ehx_core.observer_series import COUNTERS, Sample, aggregate_day, empty_day, summarize_period, supported
from .ehx_core.temporal import TimeInterval, as_utc, local_day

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
    if not connection.done() or connection.cancelled() or connection.exception() or not connection.result():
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


_MAX_RAW_DAY = 100_000
_MAX_RAW_QUERY = 250_000
_EPSILON = timedelta(microseconds=1)


def _read_observer_samples(
    hass: HomeAssistant, entity_id: str, metric: str, unit: str, window: TimeInterval, limit: int,
) -> list[Sample] | None:
    """Keep metadata changes and the exact boundary, never synthesize a leading state."""
    from homeassistant.components.recorder.history import get_significant_states

    dimension = "energy" if metric in COUNTERS else metric
    classes = {
        "energy": {"total", "total_increasing"} if metric != "net" else {"total"},
        "power": {"measurement", None}, "temperature": {"measurement", None},
    }
    samples = []
    start = window.start
    while start < window.end:
        # Core 2026.12.2 filters both bounds strictly. Re-check instants in the domain.
        end = min(start + 6 * _HOUR, window.end)
        states = get_significant_states(
            hass, start - _EPSILON, end + _EPSILON if end == window.end else end,
            entity_ids=[entity_id], include_start_time_state=False, significant_changes_only=False,
        ).get(entity_id, ())
        if len(states) + len(samples) > limit:
            return None
        for state in states:
            attrs = state.attributes
            stamp = state.last_updated
            if state.state in ("unknown", "unavailable"):
                samples.append(Sample(stamp, None, unit))
                continue
            event = None
            if (attrs.get("state_class") not in classes[dimension]
                    or attrs.get("device_class") not in (dimension, None)):
                event = "incompatible_metadata"
            elif metric in COUNTERS and isinstance(attrs.get("last_reset"), str):
                # Only a recorded reset at the same instant with a zero start can
                # identify a new epoch. An unexplained decrease remains ambiguous.
                reset = dt_util.parse_datetime(attrs["last_reset"])
                if reset and reset.tzinfo and reset == stamp:
                    event = "confirmed_reset" if state.state in ("0", "0.0") else "ambiguous_reset"
            samples.append(Sample(stamp, state.state, attrs.get("unit_of_measurement"), event))
        start = end
    return samples


def _read_observer_statistics(
    hass: HomeAssistant, entity_id: str, metric: str, window: TimeInterval,
) -> list[StatisticsRow]:
    """Whole UTC hours only, with one counter predecessor and explicit display units."""
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import get_metadata, statistics_during_period

    info = get_metadata(hass, statistic_ids={entity_id}).get(entity_id)
    if not info:
        return []
    _, meta = info
    dimension = "energy" if metric in COUNTERS else metric
    if (meta["source"] != "recorder" or not supported(metric, meta["unit_of_measurement"])
            or meta.get("unit_class") not in (dimension, None)):
        return []
    if metric in COUNTERS:
        if not meta["has_sum"]:
            return []
    elif meta["mean_type"] != StatisticMeanType.ARITHMETIC:
        return []
    canonical = {"power": "kW", "energy": "kWh", "temperature": "°C"}
    return statistics_during_period(
        hass, window.start - _HOUR, window.end, {entity_id}, "hour", {dimension: canonical[dimension]},
        {"sum", "state"} if metric in COUNTERS else {"mean", "min", "max"},
    ).get(entity_id, [])


def _read_observer_day(
    hass: HomeAssistant, entity_id: str, metric: str, unit: str, window: TimeInterval,
    day: str, limit: int,
) -> tuple[dict, int]:
    """Materialize one day in the Recorder executor, then release all source states."""
    from sqlalchemy.exc import SQLAlchemyError

    try:
        samples = _read_observer_samples(hass, entity_id, metric, unit, window, limit)
        if samples is None:
            return empty_day(window, day, metric, "too_many_samples"), limit
        result = aggregate_day(window, day, metric, samples)
        if result["reason"] == "no_history":
            rows = _read_observer_statistics(hass, entity_id, metric, window)
            result = aggregate_day(window, day, metric, (), rows)
        return result, len(samples)
    except (SQLAlchemyError, ValueError, TypeError, ArithmeticError):
        return empty_day(window, day, metric, "query_failed"), 0


async def async_read_observer_history(
    hass: HomeAssistant, *, entity_id: str, source_id: str, metric: str, unit: str,
    now: datetime, days: int = 1,
) -> dict:
    """Read only one authorized binding, newest day first with cancellation between days."""
    if (not entity_id.startswith("sensor.") or not valid_entity_id(entity_id)
            or not source_id or not supported(metric, unit) or type(days) is not int or not 1 <= days <= 30):
        raise ValueError("invalid observer history request")
    zone = await dt_util.async_get_time_zone(hass.config.time_zone)
    if zone is None:
        raise ValueError("unrecognized installation time zone")
    today = as_utc(now).astimezone(zone).date()
    reason = "recorder_unavailable"
    instance = None
    if "recorder" in hass.config.components:
        try:
            recorder = get_instance(hass)
            connection = recorder.async_db_connected
            if (connection.done() and not connection.cancelled() and not connection.exception()
                    and connection.result()):
                if recorder.entity_filter is not None and not recorder.entity_filter(entity_id):
                    reason = "recorder_excluded"
                else:
                    instance = recorder
        except KeyError:
            pass

    daily = []
    remaining = _MAX_RAW_QUERY
    for offset in range(1, days + 1):
        date = today - timedelta(days=offset)
        window = local_day(date, zone)
        if instance is not None and remaining > 0:
            try:
                report, count = await instance.async_add_executor_job(
                    _read_observer_day, hass, entity_id, metric, unit, window, date.isoformat(),
                    min(remaining, _MAX_RAW_DAY),
                )
                remaining -= count
                daily.append(report)
                if report["reason"] == "query_failed":
                    instance, reason = None, "query_failed"
                continue
            except (HomeAssistantError, OSError, RuntimeError):
                instance, reason = None, "query_failed"
        daily.append(empty_day(window, date.isoformat(), metric, reason if remaining else "too_many_samples"))
    reason = next((day["reason"] for day in daily if day["reason"]), None)
    status = "checked" if not reason else (
        "partial" if any(day["value"] is not None for day in daily) else "unavailable"
    )
    daily.reverse()
    unit_out = daily[0]["unit"]
    return {
        "schema_version": 1, "status": status, "reason": reason, "source_id": source_id,
        "metric": metric, "boundary": "sensor" if metric == "temperature" else "site",
        "unit": unit_out, "source_unit": unit, "timezone": hass.config.time_zone,
        "start": daily[0]["start"], "end": daily[-1]["end"], "days": daily,
        "period_summary": summarize_period(daily, metric, unit_out),
        "interval": "[start,end)", "closing_sample": metric in COUNTERS,
        "coverage_basis": "sample_hours" if metric == "temperature" else "interval_duration",
        "input_provenance": "measured" if any(day["sample_count"] for day in daily) else None,
        "resolution_policy": "prefer_raw_day",
    }
