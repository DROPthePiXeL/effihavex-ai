"""Compare contiguous hourly start times for a single, constant-power load."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from typing import Literal, TypedDict

from .contracts import required_text, validate_schema
from .engineering import Unit
from .forecasts import ForecastSnapshot
from .tariff_forecast import ForecastBlocker, ForecastPriceWindow, TariffForecast
from .tariff_rates import PriceSource, PriceSourceMode
from .tariffs import TARIFF_DECIMAL_PRECISION, validate_currency_code
from .temporal import TimeInterval, as_utc

_HOUR = timedelta(hours=1)
_MICROSECOND = timedelta(microseconds=1)
_PER_HOUR = _HOUR // _MICROSECOND
_ZERO = Decimal(0)
# The smallest admitted power digit is at 10^-373 and the smallest rate
# digit at 10^-67. Keep sums of products and microseconds exact until division.
_NUMERATOR_PRECISION = 512
GapReason = Literal["forecast_gap", "import_price_gap", "export_price_gap", "tariff_gap"]


class StartCandidate(TypedDict):
    start: str
    end: str
    cost: str | None
    grid_kwh: str | None
    pv_kwh: str | None
    reason: GapReason | None


class StartComparison(TypedDict):
    status: Literal["ready", "partial", "unavailable"]
    candidates: list[StartCandidate]
    best_index: int | None
    valid_count: int
    savings: str | None


@dataclass(frozen=True, slots=True)
class _Hour:
    # Keep one common denominator until the final division, including at ties.
    cost_numerator: Decimal
    pv_kwh: Decimal


def _power(value: Decimal, maximum: int) -> bool:
    """Bound arithmetic and serialized precision, allowing the full HA float range."""
    return (
        isinstance(value, Decimal) and value.is_finite() and 0 <= value <= maximum
        and (value.is_zero() or value.adjusted() >= -324)
        and len(value.as_tuple().digits) <= TARIFF_DECIMAL_PRECISION
    )


def _series(
    snapshot: ForecastSnapshot, signal: str, revision: str, first: datetime, now: datetime,
) -> dict[datetime, Decimal]:
    validate_schema(snapshot.schema_version)
    if (snapshot.signal_id != signal or snapshot.source != "recorder_hourly_mean"
            or snapshot.configuration_revision != revision or len(snapshot.points) > 24
            or not first - _HOUR <= snapshot.issued_at <= now):
        raise ValueError("a current matching Recorder forecast is required")
    # ForecastSnapshot already guarantees ordering and non-overlap.
    values = {}
    for point in snapshot.points:
        start = point.interval.start
        count = point.sample_count
        profile = point.method in ("daily_profile", "weekly_profile") and count is not None and 3 <= count <= 336
        recent = (signal == "recorder:base_load" and point.method == "persistence"
                  and count == 1 and start - first < 6 * _HOUR)
        night = (signal == "recorder:pv" and point.method == "solar_night_mask"
                 and count == 0 and point.quantity.value == 0)
        if (not (profile or recent or night) or point.quantity.unit is not Unit.KW
                or not _power(point.quantity.value, 1_000_000) or point.interval.duration != _HOUR
                or (start - first) % _HOUR or not timedelta() <= start - first < 24 * _HOUR):
            raise ValueError("expected supported hourly Recorder power points")
        values[start] = point.quantity.value
    return values


def _check_prices(prices: TariffForecast, now: datetime) -> None:
    compiled = as_utc(prices.as_of)
    if (compiled > now or (prices.published_at is not None and as_utc(prices.published_at) > compiled)
            or len(prices.windows) > 256):
        raise ValueError("invalid or future tariff vintage")
    if not prices.windows:
        return
    if prices.published_at is None or prices.blocker not in (None, ForecastBlocker.NO_MANUAL_RATES):
        raise ValueError("prices require a published tariff")
    required_text(prices.revision, "tariff revision")
    required_text(prices.profile_id, "tariff profile")
    validate_currency_code(prices.currency)
    previous_end = prices.interval.start
    for window in prices.windows:
        if window.interval.start < previous_end or window.interval.end > prices.interval.end:
            raise ValueError("tariff windows must be ordered within the requested interval")
        previous_end = window.interval.end
        for rate, reason in ((window.import_rate, window.import_reason), (window.export_rate, window.export_reason)):
            if rate is not None:
                if reason is not None or prices.blocker is not None or not isinstance(rate, Decimal):
                    raise ValueError("invalid manual tariff rate or provenance")
                PriceSource(PriceSourceMode.MANUAL, rate)


def _price_hour(
    start: datetime, solar: Decimal | None, base: Decimal | None, power: Decimal,
    windows: tuple[ForecastPriceWindow, ...], *, interval_duration: timedelta = _HOUR,
) -> _Hour | GapReason:
    """Value a constant power during a whole hour or an aligned part of it."""
    if interval_duration not in (_HOUR, _HOUR / 2, _HOUR / 4):
        raise ValueError("the comparison step must be 15, 30 or 60 minutes")
    if solar is None or base is None:
        return "forecast_gap"
    # Only surplus PV can displace an export. The rest increases grid imports.
    pv = min(max(_ZERO, solar - base), power)
    grid = power - pv
    end = start + interval_duration
    cursor = start
    numerator = _ZERO
    for window in windows:
        if window.interval.end <= cursor:
            continue
        if window.interval.start > cursor:
            break
        stop = min(end, window.interval.end)
        microseconds = (stop - cursor) // _MICROSECOND
        if grid:
            if window.import_rate is None:
                return "import_price_gap"
            numerator += grid * window.import_rate * microseconds
        if pv:
            if window.export_rate is None:
                return "export_price_gap"
            numerator += pv * window.export_rate * microseconds
        cursor = stop
        if cursor == end:
            return _Hour(numerator, pv * (interval_duration // _MICROSECOND) / _PER_HOUR)
    return "tariff_gap"


def _text(value: Decimal) -> str:
    return "0" if value.is_zero() else format(value.normalize(), "f")


def _cost_text(numerator: Decimal) -> str:
    with localcontext(prec=TARIFF_DECIMAL_PRECISION):
        return _text(numerator / _PER_HOUR)


def compare_starts(
    *, pv: ForecastSnapshot, base_load: ForecastSnapshot, prices: TariffForecast, as_of: datetime,
    forecast_revision: str, power_kw: Decimal, duration_hours: int,
) -> StartComparison:
    """Rank complete windows by incremental energy cost, excluding fixed and peak charges.

    The caller must check local publication times and the saved tariff revision.
    The hourly PV and base-load means are assumed constant within each hour.
    Savings compare with starting at the first offered hour, solely when feasible.
    """
    now = as_utc(as_of)
    if (not isinstance(pv, ForecastSnapshot) or not isinstance(base_load, ForecastSnapshot)
            or pv.issued_at != base_load.issued_at or not isinstance(prices, TariffForecast)):
        raise ValueError("expected a paired forecast issue and a tariff forecast")
    first = prices.interval.start
    horizon, remainder = divmod(prices.interval.duration, _HOUR)
    if (first - _HOUR != now.replace(minute=0, second=0, microsecond=0)
            or remainder or not 1 <= horizon <= 24 or type(duration_hours) is not int
            or not 1 <= duration_hours <= min(12, horizon) or not _power(power_kw, 10_000) or power_kw.is_zero()):
        raise ValueError("invalid planning horizon, duration or power")
    _check_prices(prices, now)
    solar = _series(pv, "recorder:pv", forecast_revision, first, now)
    base = _series(base_load, "recorder:base_load", forecast_revision, first, now)
    candidates: list[StartCandidate] = []
    costs: dict[int, Decimal] = {}
    with localcontext(prec=_NUMERATOR_PRECISION):
        hours = [
            _price_hour(start, solar.get(start), base.get(start), power_kw, prices.windows)
            for start in (first + i * _HOUR for i in range(horizon))
        ]
        for index in range(horizon - duration_hours + 1):
            start = first + index * _HOUR
            item: StartCandidate = {
                "start": start.isoformat(), "end": (start + duration_hours * _HOUR).isoformat(),
                "cost": None, "grid_kwh": None, "pv_kwh": None, "reason": None,
            }
            numerator = used = _ZERO
            for hour in hours[index:index + duration_hours]:
                if isinstance(hour, str):
                    item["reason"] = hour
                    break
                numerator += hour.cost_numerator
                used += hour.pv_kwh
            else:
                costs[index] = numerator
                item["cost"] = _cost_text(numerator)
                item["grid_kwh"] = _text(power_kw * duration_hours - used)
                item["pv_kwh"] = _text(used)
            candidates.append(item)
        best = min(costs, key=costs.__getitem__, default=None)
        savings = _cost_text(costs[0] - costs[best]) if best is not None and 0 in costs else None
    return {
        "status": "ready" if len(costs) == len(candidates) else "partial" if costs else "unavailable",
        "candidates": candidates, "best_index": best, "valid_count": len(costs), "savings": savings,
    }


def _tariff_only_hour(
    start: datetime,
    kwh: Decimal,
    windows: tuple[ForecastPriceWindow, ...],
) -> tuple[Decimal, list[dict[str, str]]] | str:
    """Price one whole hour of grid import energy across matching tariff windows."""
    if kwh.is_zero():
        return _ZERO, [{"start": start.isoformat(), "end": (start + _HOUR).isoformat(),
                        "kwh": "0", "rate": "0", "cost": "0"}]
    end = start + _HOUR
    cursor = start
    numerator = _ZERO
    breakdown: list[dict[str, str]] = []
    for window in windows:
        if window.interval.end <= cursor:
            continue
        if window.interval.start > cursor:
            break
        stop = min(end, window.interval.end)
        if window.import_rate is None:
            return window.import_reason.value if window.import_reason is not None else "import_price_gap"
        microseconds = (stop - cursor) // _MICROSECOND
        slice_kwh = kwh * microseconds / _PER_HOUR
        slice_num = kwh * window.import_rate * microseconds
        numerator += slice_num
        breakdown.append({
            "start": cursor.isoformat(),
            "end": stop.isoformat(),
            "kwh": _text(slice_kwh),
            "rate": _text(window.import_rate),
            "cost": _cost_text(slice_num),
        })
        cursor = stop
        if cursor == end:
            return numerator, breakdown
    return "tariff_gap"


def compare_tariff_only_starts(
    *,
    prices: TariffForecast,
    as_of: datetime,
    cycle_name: str,
    hourly_kwh: tuple[Decimal, ...],
    earliest_offset_hours: int = 0,
    latest_end_offset_hours: int | None = None,
    reference_start_offset: int | None = None,
    power_limit_kw: Decimal | None = None,
    timezone_name: str = "UTC",
) -> dict[str, object]:
    """Compare feasible cycle start windows on tariff cost alone (grid import only).

    Does NOT require PV or base-load power forecasts. Preserves strict
    ``tariff_forecast`` future-delivery validation: windows touching missing or
    unverified entity rates are excluded rather than filled with stale values.
    Fixed/subscription monthly fees are never charged per cycle.
    """
    from zoneinfo import ZoneInfo

    now = as_utc(as_of)
    if not isinstance(prices, TariffForecast):
        raise ValueError("expected a TariffForecast")
    name = cycle_name.strip()
    if not 1 <= len(name) <= 80:
        raise ValueError("cycle name must contain 1 to 80 characters")
    if not 1 <= len(hourly_kwh) <= 12:
        raise ValueError("cycle must span 1 to 12 hourly steps")
    energy_profile: list[Decimal] = []
    for item in hourly_kwh:
        if not isinstance(item, Decimal) or not item.is_finite() or item < 0 or item > Decimal(10_000):
            raise ValueError("hourly cycle energy must be finite and between 0 and 10000 kWh")
        energy_profile.append(item)
    total_kwh = sum(energy_profile, _ZERO)
    if total_kwh.is_zero():
        raise ValueError("total cycle energy must be positive")
    if power_limit_kw is not None and (not _power(power_limit_kw, 10_000) or power_limit_kw.is_zero()):
        raise ValueError("power limit must be positive up to 10000 kW")

    first = prices.interval.start
    horizon, remainder = divmod(prices.interval.duration, _HOUR)
    if remainder or not 1 <= horizon <= 48:
        raise ValueError("tariff-only horizon must be 1 to 48 whole hours")
    duration = len(energy_profile)
    latest_end = horizon if latest_end_offset_hours is None else latest_end_offset_hours
    if (type(earliest_offset_hours) is not int or type(latest_end) is not int
            or not 0 <= earliest_offset_hours < latest_end <= horizon
            or latest_end - earliest_offset_hours < duration):
        raise ValueError("cycle window does not fit within earliest start and deadline")
    ref_offset = earliest_offset_hours if reference_start_offset is None else reference_start_offset
    if type(ref_offset) is not int or not earliest_offset_hours <= ref_offset <= latest_end - duration:
        raise ValueError("reference start offset must be a feasible window start")
    _check_prices(prices, now)
    try:
        zone = ZoneInfo(timezone_name)
    except Exception:
        zone = ZoneInfo("UTC")

    peak_cycle_kw = max(energy_profile)
    exceeds_limit = power_limit_kw is not None and peak_cycle_kw > power_limit_kw
    candidates: list[dict[str, object]] = []
    costs: dict[int, Decimal] = {}
    excluded_reasons: dict[str, int] = {}
    with localcontext(prec=_NUMERATOR_PRECISION):
        for start_offset in range(earliest_offset_hours, latest_end - duration + 1):
            w_start = first + start_offset * _HOUR
            w_end = w_start + duration * _HOUR
            crosses_midnight = w_start.astimezone(zone).date() != (w_end - _MICROSECOND).astimezone(zone).date()
            item: dict[str, object] = {
                "start": w_start.isoformat(),
                "end": w_end.isoformat(),
                "start_offset_hours": start_offset,
                "crosses_midnight": crosses_midnight,
                "total_kwh": _text(total_kwh),
                "cost": None,
                "reason": None,
                "breakdown": [],
            }
            if exceeds_limit:
                item["reason"] = "power_limit_exceeded"
                excluded_reasons["power_limit_exceeded"] = excluded_reasons.get("power_limit_exceeded", 0) + 1
                candidates.append(item)
                continue
            numerator = _ZERO
            breakdown: list[dict[str, str]] = []
            for h_idx, h_kwh in enumerate(energy_profile):
                priced = _tariff_only_hour(w_start + h_idx * _HOUR, h_kwh, prices.windows)
                if isinstance(priced, str):
                    item["reason"] = priced
                    excluded_reasons[priced] = excluded_reasons.get(priced, 0) + 1
                    break
                h_num, h_breakdown = priced
                numerator += h_num
                breakdown.extend(h_breakdown)
            else:
                idx = len(candidates)
                costs[idx] = numerator
                item["cost"] = _cost_text(numerator)
                item["breakdown"] = breakdown
            candidates.append(item)

        best_index = min(costs, key=costs.__getitem__, default=None)
        ref_index = ref_offset - earliest_offset_hours
        if best_index is not None and ref_index in costs:
            cost_delta: str | None = _cost_text(costs[ref_index] - costs[best_index])
        else:
            cost_delta = None
        if len(costs) >= 2 and len(set(costs.values())) == 1:
            flat_tie = True
            benefit_status = "no_tariff_benefit"
        elif best_index is not None and ref_index in costs and costs[ref_index] > costs[best_index]:
            flat_tie = False
            benefit_status = "savings_available"
        elif best_index is not None and ref_index in costs:
            flat_tie = False
            benefit_status = "reference_is_best"
        elif best_index is not None:
            flat_tie = False
            benefit_status = "reference_unavailable"
        else:
            flat_tie = False
            benefit_status = "unavailable"

    return {
        "cycle_name": name,
        "duration_hours": duration,
        "total_kwh": _text(total_kwh),
        "horizon_hours": horizon,
        "assumption": "grid_import_only",
        "fixed_fee_excluded": True,
        "status": "ready" if len(costs) == len(candidates) else "partial" if costs else "unavailable",
        "candidates": candidates,
        "best_index": best_index,
        "reference_index": ref_index,
        "valid_count": len(costs),
        "cost_delta": cost_delta,
        "flat_tariff_tie": flat_tie,
        "benefit_status": benefit_status,
        "excluded_reasons": excluded_reasons,
        "timezone": timezone_name,
    }
