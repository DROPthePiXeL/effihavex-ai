"""Read bounded hourly PV and base-load history from Home Assistant Recorder."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import isfinite
from typing import TYPE_CHECKING, Literal, TypeGuard

from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.recorder import get_instance
from homeassistant.util import dt as dt_util

from .ehx_core.engineering import Quantity, Unit
from .ehx_core.forecast_baseline import HistoricalPoint
from .ehx_core.temporal import TimeInterval, as_utc

if TYPE_CHECKING:
    from homeassistant.components.recorder.statistics import StatisticsRow


_HOUR = timedelta(hours=1)
_WINDOW = timedelta(days=14)
LOOKBACK_HOURS = _WINDOW // _HOUR
_ROLES = {"pv", "base_load"}
_SECONDS_PER_HOUR = int(_HOUR.total_seconds())
_MAX_POWER_KW = 1_000_000  # Match the worker's input magnitude bound.


@dataclass(frozen=True, slots=True)
class ForecastSeries:
    """Eligible observations for one explicitly selected power sensor."""

    status: Literal["ready", "missing_metadata", "incompatible_metadata", "no_usable_buckets"]
    points: tuple[HistoricalPoint, ...] = ()

    @property
    def count(self) -> int:
        return len(self.points)


@dataclass(frozen=True, slots=True)
class ForecastHistory:
    """History as it was available at query time, with per-role data quality."""

    status: Literal["ready", "recorder_unavailable", "query_failed"]
    start: datetime
    end: datetime
    available_at: datetime | None
    series: dict[str, ForecastSeries]


def _finite(value: object) -> TypeGuard[float | int]:
    return type(value) is int or (type(value) is float and isfinite(value))


def _hourly_points(
    rows: Sequence[StatisticsRow], role: str, start: datetime, end: datetime, available_at: datetime,
) -> tuple[HistoricalPoint, ...]:
    """Keep distinct, complete nonnegative arithmetic power buckets already in kW."""
    if len(rows) > LOOKBACK_HOURS:
        return ()
    first, last = start.timestamp(), min(available_at, end).timestamp()
    means: dict[float, float | int] = {}
    seen: set[float] = set()
    for row in rows:
        stamp = row.get("start")
        if (not _finite(stamp) or not first <= stamp < last or (stamp - first) % _SECONDS_PER_HOUR
                or stamp + _SECONDS_PER_HOUR > last):
            continue
        if stamp in seen:
            means.pop(stamp, None)
            continue
        seen.add(stamp)
        minimum, mean, maximum = row.get("min"), row.get("mean"), row.get("max")
        if (row.get("end") == stamp + _SECONDS_PER_HOUR
                and _finite(minimum) and _finite(mean) and _finite(maximum)
                and 0 <= minimum <= mean <= maximum <= _MAX_POWER_KW):
            means[stamp] = mean

    points: list[HistoricalPoint] = []
    for stamp, value in sorted(means.items()):
        beginning = datetime.fromtimestamp(stamp, UTC)
        points.append(HistoricalPoint(
            f"{role}-{int(stamp)}", role, TimeInterval(beginning, beginning + _HOUR),
            Quantity(value, Unit.KW), available_at, "recorder_hourly_mean",
        ))
    return tuple(points)


def _read_hourly_history(
    hass: HomeAssistant, sources: dict[str, str], start: datetime, end: datetime,
) -> ForecastHistory:
    """Query and normalize on the Recorder executor, including unit conversion."""
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import get_metadata, statistics_during_period
    from sqlalchemy.exc import SQLAlchemyError

    series: dict[str, ForecastSeries] = {}
    eligible: dict[str, str] = {}
    try:
        metadata = get_metadata(hass, statistic_ids=set(sources.values()))
        for role, entity_id in sources.items():
            if entity_id not in metadata:
                series[role] = ForecastSeries("missing_metadata")
                continue
            _, description = metadata[entity_id]
            if (description.get("source") != "recorder"
                    or description.get("mean_type") != StatisticMeanType.ARITHMETIC
                    or description.get("unit_of_measurement") not in (Unit.W, Unit.KW)
                    or description.get("unit_class") not in ("power", None)):
                series[role] = ForecastSeries("incompatible_metadata")
                continue
            eligible[role] = entity_id
        # A default query can use a live entity's display unit instead of the stored unit.
        history = statistics_during_period(
            hass, start, end, set(eligible.values()), "hour", {"power": "kW"}, {"mean", "min", "max"},
        ) if eligible else {}
    except SQLAlchemyError:
        return ForecastHistory("query_failed", start, end, None, {})

    # Recorder can revise a completed bucket. Its observed availability is the read time.
    available_at = dt_util.utcnow()
    for role, entity_id in eligible.items():
        points = _hourly_points(history.get(entity_id, ()), role, start, end, available_at)
        series[role] = ForecastSeries("ready" if points else "no_usable_buckets", points)
    return ForecastHistory("ready", start, end, available_at, series)


async def async_read_forecast_history(
    hass: HomeAssistant, sources: Mapping[str, str], *, now: datetime,
) -> ForecastHistory:
    """Read up to 336 complete UTC hours per saved PV or base-load mapping."""
    end = as_utc(now).replace(minute=0, second=0, microsecond=0)
    start = end - _WINDOW
    if not sources:
        return ForecastHistory("ready", start, end, None, {})
    if (len(sources) > len(_ROLES) or any(
        role not in _ROLES or not isinstance(entity_id, str)
        or not entity_id.startswith("sensor.") or not valid_entity_id(entity_id)
        for role, entity_id in sources.items()
    ) or len(set(sources.values())) != len(sources)):
        raise ValueError("forecast history requires distinct PV and base-load sensors")

    unavailable = ForecastHistory("recorder_unavailable", start, end, None, {})
    if "recorder" not in hass.config.components:
        return unavailable
    try:
        instance = get_instance(hass)
    except KeyError:
        return unavailable
    connection = instance.async_db_connected
    if not connection.done() or connection.cancelled() or connection.exception() or not connection.result():
        return unavailable
    try:
        return await instance.async_add_executor_job(_read_hourly_history, hass, dict(sources), start, end)
    except (HomeAssistantError, OSError, RuntimeError):
        return ForecastHistory("query_failed", start, end, None, {})
