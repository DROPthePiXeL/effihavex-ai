"""Score published native forecasts against completed hourly Recorder observations."""

from collections.abc import Iterable
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from typing import TypedDict

from .ehx_core.engineering import Quantity, Unit
from .ehx_core.forecast_baseline import HistoricalPoint
from .ehx_core.forecasts import ForecastSnapshot
from .ehx_core.temporal import TimeInterval, as_utc

_HOUR = timedelta(hours=1)
_METHODS = {
    "recorder:pv": {"daily_profile", "weekly_profile"},
    "recorder:base_load": {"daily_profile", "weekly_profile", "persistence"},
}


class ForecastAccuracy(TypedDict):
    hours: int
    mae_kw: float


def _usable_power(quantity: Quantity) -> bool:
    return quantity.unit is Unit.KW and 0 <= quantity.value <= 1_000_000


def forecast_accuracy(
    vintages: Iterable[tuple[ForecastSnapshot, datetime]],
    actuals: tuple[HistoricalPoint, ...],
    *,
    revision: str,
) -> ForecastAccuracy | None:
    """Score each eligible role-hour once, using the first timely issue in newest-first order."""
    remaining: dict[tuple[str, TimeInterval], Decimal] = {}
    conflicts: set[tuple[str, TimeInterval]] = set()
    for measurement in actuals:
        signal = f"recorder:{measurement.signal_id}"
        interval = measurement.interval
        start = interval.start
        if (signal not in _METHODS or measurement.source != "recorder_hourly_mean"
                or interval.duration != _HOUR or start.minute or start.second or start.microsecond
                or not _usable_power(measurement.quantity)):
            continue
        key = (signal, interval)
        value = measurement.quantity.value
        if remaining.setdefault(key, value) != value:
            conflicts.add(key)
    for key in conflicts:
        del remaining[key]
    if not remaining:
        return None

    hours = 0
    with localcontext(prec=34):
        error = Decimal(0)
        for snapshot, available_at in vintages:
            if (snapshot.signal_id not in _METHODS or snapshot.source != "recorder_hourly_mean"
                    or snapshot.configuration_revision != revision):
                continue
            published = as_utc(available_at)
            if published < snapshot.issued_at:
                continue
            for point in snapshot.points:
                key = (snapshot.signal_id, point.interval)
                if (key not in remaining or published > point.interval.start
                        or point.method not in _METHODS[snapshot.signal_id]
                        or point.sample_count == 0 or not _usable_power(point.quantity)):
                    continue
                error += abs(point.quantity.value - remaining.pop(key))
                hours += 1
            if not remaining:
                break
        return {"hours": hours, "mae_kw": float(error / hours)} if hours else None
