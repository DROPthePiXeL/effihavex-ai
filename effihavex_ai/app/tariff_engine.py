"""Multi-zone tariff engine wiring vendored ``ehx_core`` tariff & holiday modules.

Supports ``flat``, ``G11``, ``G12``, and ``G12w`` (with statutory Polish public
holidays via ``ehx_core.polish_market.polish_public_holidays``) and performs
exact 50-digit Decimal settlement through ``ehx_core.tariffs.settle``.
Purely informational / L0 read-only (zero device control).
"""

from __future__ import annotations

import calendar
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite
from typing import Any
from zoneinfo import ZoneInfo

from ehx_core.polish_market import polish_public_holidays
from ehx_core.tariff_calendar import TariffCalendar, TariffCalendarRule
from ehx_core.tariff_profiles import TariffProfile
from ehx_core.tariff_rates import PriceSource, PriceSourceMode
from ehx_core.tariffs import GridEnergy, PriceWindow, SettlementRule, TariffSchedule, settle
from ehx_core.temporal import TimeInterval, as_utc, local_day

from .config import AddonConfig

_HOUR = timedelta(hours=1)
_TWO_PLACES = Decimal("0.01")
_FOUR_PLACES = Decimal("0.0001")
_ZERO = Decimal(0)
_ALL_DAYS = (0, 1, 2, 3, 4, 5, 6)
_WEEKDAYS = (0, 1, 2, 3, 4)
_WEEKEND = (5, 6)


def _q2(val: Decimal) -> float:
    return float(val.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP))


def _q4(val: Decimal) -> float:
    return float(val.quantize(_FOUR_PLACES, rounding=ROUND_HALF_UP))


def _build_contiguous_hours(start: datetime, end: datetime) -> list[TimeInterval]:
    """Return contiguous UTC half-open hourly intervals covering ``[start, end)``."""
    cur = as_utc(start)
    limit = as_utc(end)
    out: list[TimeInterval] = []
    while cur < limit:
        nxt = min(cur + _HOUR, limit)
        out.append(TimeInterval(cur, nxt))
        cur = nxt
    return out


def build_tariff_profile(config: AddonConfig, tz_name: str) -> TariffProfile:
    """Build an ``ehx_core.tariff_profiles.TariffProfile`` for the configured plan."""
    peak_src = PriceSource(PriceSourceMode.MANUAL, config.flat_import_rate)
    off_peak_src = PriceSource(PriceSourceMode.MANUAL, config.off_peak_import_rate)
    export_src = PriceSource(PriceSourceMode.MANUAL, config.flat_export_rate)
    safe_tz = tz_name or "UTC"
    # Verify ZoneInfo compatibility for TariffCalendar fallback.
    try:
        ZoneInfo(safe_tz)
    except Exception:
        safe_tz = "UTC"

    plan = config.tariff_plan
    cal: TariffCalendar | None = None
    if plan == "G12":
        cal = TariffCalendar(
            time_zone=safe_tz,
            rules=(
                TariffCalendarRule(
                    id="off_peak_night_early",
                    name="G12 Night Off-Peak (00-06)",
                    weekdays=_ALL_DAYS,
                    start="00:00",
                    end="06:00",
                    import_price=off_peak_src,
                ),
                TariffCalendarRule(
                    id="off_peak_midday",
                    name="G12 Midday Off-Peak (13-15)",
                    weekdays=_ALL_DAYS,
                    start="13:00",
                    end="15:00",
                    import_price=off_peak_src,
                ),
                TariffCalendarRule(
                    id="off_peak_night_late",
                    name="G12 Night Off-Peak (22-24)",
                    weekdays=_ALL_DAYS,
                    start="22:00",
                    end="24:00",
                    import_price=off_peak_src,
                ),
            ),
        )
    elif plan == "G12w":
        cal = TariffCalendar(
            time_zone=safe_tz,
            rules=(
                TariffCalendarRule(
                    id="off_peak_night_early",
                    name="G12w Weekday Night (00-06)",
                    weekdays=_WEEKDAYS,
                    start="00:00",
                    end="06:00",
                    import_price=off_peak_src,
                ),
                TariffCalendarRule(
                    id="off_peak_midday",
                    name="G12w Weekday Midday (13-15)",
                    weekdays=_WEEKDAYS,
                    start="13:00",
                    end="15:00",
                    import_price=off_peak_src,
                ),
                TariffCalendarRule(
                    id="off_peak_night_late",
                    name="G12w Weekday Night (22-24)",
                    weekdays=_WEEKDAYS,
                    start="22:00",
                    end="24:00",
                    import_price=off_peak_src,
                ),
                TariffCalendarRule(
                    id="off_peak_weekend",
                    name="G12w Weekend All-Day",
                    weekdays=_WEEKEND,
                    start="00:00",
                    end="24:00",
                    import_price=off_peak_src,
                ),
            ),
        )

    return TariffProfile(
        id=f"addon_{plan.lower()}",
        name=f"Addon {plan}",
        currency=config.tariff_currency,
        import_price=peak_src,
        export_price=export_src,
        calendar=cal,
    )


def resolve_hour_tariff(
    slot_start_utc: datetime,
    zone: ZoneInfo,
    profile: TariffProfile,
    config: AddonConfig,
    *,
    holiday_cache: dict[int, frozenset[Any]] | None = None,
) -> dict[str, Any]:
    """Resolve tariff zone and Decimal rates for one UTC hour start."""
    utc_dt = as_utc(slot_start_utc)
    local_dt = utc_dt.astimezone(zone)
    is_holiday = False

    if config.tariff_plan in ("flat", "G11"):
        return {
            "zone": "flat",
            "import_rate": config.flat_import_rate,
            "export_rate": config.flat_export_rate,
            "is_holiday": False,
        }

    if config.tariff_plan == "G12w":
        yr = local_dt.year
        if holiday_cache is not None:
            holidays = holiday_cache.get(yr)
            if holidays is None:
                holidays = polish_public_holidays(yr)
                holiday_cache[yr] = holidays
        else:
            holidays = polish_public_holidays(yr)
        if local_dt.date() in holidays:
            is_holiday = True
            return {
                "zone": "off_peak",
                "import_rate": config.off_peak_import_rate,
                "export_rate": config.flat_export_rate,
                "is_holiday": True,
            }

    resolved = profile.resolve_prices(utc_dt)
    imp_rate = resolved.import_price.value if resolved.import_price.value is not None else config.flat_import_rate
    exp_rate = resolved.export_price.value if resolved.export_price.value is not None else config.flat_export_rate
    zone_code = "off_peak" if resolved.rule_id is not None else "peak"
    return {
        "zone": zone_code,
        "import_rate": imp_rate,
        "export_rate": exp_rate,
        "is_holiday": is_holiday,
    }


def annotate_tomorrow_tariffs(
    tomorrow_hourly: Sequence[Mapping[str, Any]],
    zone: ZoneInfo,
    config: AddonConfig,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Enrich tomorrow's 24h forecast with tariff zones, rates, costs and highlights."""
    profile = build_tariff_profile(config, getattr(zone, "key", None) or "UTC")
    holiday_cache: dict[int, frozenset[Any]] = {}
    enriched: list[dict[str, Any]] = []
    tot_cost = _ZERO
    peak_kwh = _ZERO
    off_peak_kwh = _ZERO
    flat_kwh = _ZERO
    rates_seen: set[Decimal] = set()

    for item in tomorrow_hourly:
        row = dict(item)
        start_raw = row.get("start")
        if isinstance(start_raw, str):
            slot_dt = datetime.fromisoformat(start_raw.replace("Z", "+00:00"))
        else:
            slot_dt = datetime.now(UTC)
        info = resolve_hour_tariff(slot_dt, zone, profile, config, holiday_cache=holiday_cache)
        p50 = Decimal(str(row.get("p50_kwh") or 0.0))
        if not p50.is_finite() or p50 < _ZERO:
            p50 = _ZERO
        imp_rate: Decimal = info["import_rate"]
        exp_rate: Decimal = info["export_rate"]
        est_cost = p50 * imp_rate
        rates_seen.add(imp_rate)
        tot_cost += est_cost
        z_code: str = info["zone"]
        if z_code == "peak":
            peak_kwh += p50
        elif z_code == "off_peak":
            off_peak_kwh += p50
        else:
            flat_kwh += p50
        row["tariff_zone"] = z_code
        row["import_rate"] = float(imp_rate)
        row["export_rate"] = float(exp_rate)
        row["estimated_cost"] = _q4(est_cost)
        row["is_holiday"] = bool(info["is_holiday"])
        enriched.append(row)

    all_equal = len(rates_seen) <= 1
    if enriched:
        if all_equal:
            cheapest_sorted = sorted(enriched, key=lambda r: (float(r.get("p50_kwh") or 0.0), r.get("local_hour", "")))
            expensive_sorted = sorted(enriched, key=lambda r: (-float(r.get("p50_kwh") or 0.0), r.get("local_hour", "")))
        else:
            cheapest_sorted = sorted(enriched, key=lambda r: (float(r["import_rate"]), float(r.get("p50_kwh") or 0.0), r.get("local_hour", "")))
            expensive_sorted = sorted(enriched, key=lambda r: (-float(r["import_rate"]), -float(r.get("p50_kwh") or 0.0), r.get("local_hour", "")))
        cheapest_hours = [
            {"local_hour": r.get("local_hour"), "import_rate": r["import_rate"], "tariff_zone": r["tariff_zone"], "p50_kwh": r.get("p50_kwh")}
            for r in cheapest_sorted[:3]
        ]
        expensive_hours = [
            {"local_hour": r.get("local_hour"), "import_rate": r["import_rate"], "tariff_zone": r["tariff_zone"], "p50_kwh": r.get("p50_kwh")}
            for r in expensive_sorted[:3]
        ]
    else:
        cheapest_hours = []
        expensive_hours = []

    meta = {
        "tomorrow_estimated_cost": _q2(tot_cost),
        "tomorrow_peak_kwh": _q2(peak_kwh),
        "tomorrow_off_peak_kwh": _q2(off_peak_kwh),
        "tomorrow_flat_kwh": _q2(flat_kwh),
        "tomorrow_all_rates_equal": all_equal,
        "tomorrow_cheapest_hours": cheapest_hours,
        "tomorrow_expensive_hours": expensive_hours,
    }
    return enriched, meta


def estimate_monthly_bill_tariffs(
    *,
    now_utc: datetime,
    zone: ZoneInfo,
    config: AddonConfig,
    import_deltas: Mapping[int, float | None],
    export_deltas: Mapping[int, float | None] | None,
    tomorrow_hourly: Sequence[Mapping[str, Any]],
    tomorrow_kwh_p50: float | None,
) -> dict[str, Any]:
    """Settle MTD measured + remaining forecasted hours via ``ehx_core.tariffs.settle``."""
    today = as_utc(now_utc).astimezone(zone).date()
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    month_start_date = today.replace(day=1)
    month_end_date = today.replace(day=days_in_month)
    month_start = local_day(month_start_date, zone).start
    month_end = local_day(month_end_date, zone).end
    today_start = local_day(today, zone).start

    tz_name = getattr(zone, "key", None) or "UTC"
    profile = build_tariff_profile(config, tz_name)
    holiday_cache: dict[int, frozenset[Any]] = {}

    # Track measured days before today.
    measured_days: list[float] = []
    cur_date = month_start_date
    while cur_date < today:
        win = local_day(cur_date, zone)
        day_imp = 0.0
        day_valid = 0
        for iv in _build_contiguous_hours(win.start, win.end):
            v = import_deltas.get(int(iv.start.timestamp()))
            if v is not None and isfinite(v) and v >= 0:
                day_imp += float(v)
                day_valid += 1
        if day_valid > 0:
            measured_days.append(day_imp)
        cur_date += timedelta(days=1)

    daily_fallback = (
        Decimal(str(round(tomorrow_kwh_p50, 4)))
        if (tomorrow_kwh_p50 is not None and tomorrow_kwh_p50 > 0)
        else (Decimal(str(round(sum(measured_days) / len(measured_days), 4))) if measured_days else _ZERO)
    )
    # Build hourly shape from tomorrow's forecast (keyed by local hour 0..23).
    hourly_shape: dict[int, Decimal] = {}
    for row in tomorrow_hourly:
        lh = str(row.get("local_hour", ""))
        if ":" in lh:
            try:
                hr = int(lh.split(":", 1)[0])
                p50 = Decimal(str(row.get("p50_kwh") or 0.0))
                if 0 <= hr <= 23 and p50.is_finite() and p50 >= _ZERO:
                    hourly_shape[hr] = p50
            except (ValueError, ArithmeticError):
                pass
    uniform_hour = (daily_fallback / Decimal(24)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

    intervals = _build_contiguous_hours(month_start, month_end)
    price_windows: list[PriceWindow] = []
    energy_rows: list[GridEnergy] = []

    mtd_import_kwh = _ZERO
    mtd_export_kwh = _ZERO
    mtd_import_cost = _ZERO
    mtd_export_credit = _ZERO
    rem_import_kwh = _ZERO
    rem_import_cost = _ZERO

    zone_kwh: dict[str, Decimal] = {"flat": _ZERO, "peak": _ZERO, "off_peak": _ZERO}
    zone_cost: dict[str, Decimal] = {"flat": _ZERO, "peak": _ZERO, "off_peak": _ZERO}
    holidays_in_month: set[str] = set()

    for iv in intervals:
        ts = int(iv.start.timestamp())
        local_dt = iv.start.astimezone(zone)
        info = resolve_hour_tariff(iv.start, zone, profile, config, holiday_cache=holiday_cache)
        imp_rate: Decimal = info["import_rate"]
        exp_rate: Decimal = info["export_rate"]
        z_code: str = info["zone"]
        if info["is_holiday"]:
            holidays_in_month.add(local_dt.date().isoformat())

        price_windows.append(PriceWindow(iv, imp_rate, exp_rate))

        if iv.start < today_start:
            raw_imp = import_deltas.get(ts)
            imp_val = Decimal(str(round(float(raw_imp), 6))) if (raw_imp is not None and isfinite(raw_imp) and raw_imp >= 0) else _ZERO
            raw_exp = export_deltas.get(ts) if export_deltas is not None else None
            exp_val = Decimal(str(round(float(raw_exp), 6))) if (raw_exp is not None and isfinite(raw_exp) and raw_exp >= 0) else _ZERO
            mtd_import_kwh += imp_val
            mtd_export_kwh += exp_val
            mtd_import_cost += imp_val * imp_rate
            mtd_export_credit += exp_val * exp_rate
        else:
            imp_val = hourly_shape.get(local_dt.hour, uniform_hour)
            exp_val = _ZERO
            rem_import_kwh += imp_val
            rem_import_cost += imp_val * imp_rate

        energy_rows.append(GridEnergy(iv, imp_val, exp_val))
        zone_kwh[z_code] += imp_val
        zone_cost[z_code] += imp_val * imp_rate

    billing = TimeInterval(month_start, month_end)
    schedule = TariffSchedule(
        tariff_id=f"addon_{config.tariff_plan.lower()}_tariff",
        revision="mvp-2",
        published_at=month_start,
        currency=config.tariff_currency,
        windows=tuple(price_windows),
        source=f"addon_config:{config.tariff_plan}",
    )
    rule = SettlementRule(
        rule_id=f"addon_{config.tariff_plan.lower()}_rule",
        revision="mvp-2",
        effective=billing,
        currency=config.tariff_currency,
        fixed_charge=config.monthly_fixed_charge,
    )
    settlement = settle(
        schedule,
        rule,
        billing,
        tuple(energy_rows),
        as_of=max(month_start, as_utc(now_utc)),
    )

    projected_kwh = mtd_import_kwh + rem_import_kwh
    variable_cost = settlement.import_cost - settlement.export_credit
    mtd_net_cost = mtd_import_cost - mtd_export_credit
    zones_payload: dict[str, dict[str, float]] = {}
    for z_key in ("flat", "peak", "off_peak"):
        zk = zone_kwh[z_key]
        zc = zone_cost[z_key]
        share = float((zk / projected_kwh * Decimal(100)).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)) if projected_kwh > _ZERO else 0.0
        zones_payload[z_key] = {
            "kwh": _q2(zk),
            "cost": _q2(zc),
            "share_pct": share,
        }

    _, tomorrow_meta = annotate_tomorrow_tariffs(tomorrow_hourly, zone, config)
    remaining_days = max(0, (month_end_date - today).days + 1)

    return {
        "month": today.strftime("%Y-%m"),
        "currency": config.tariff_currency,
        "tariff_plan": config.tariff_plan,
        "days_elapsed": len(measured_days),
        "days_remaining": remaining_days,
        "month_to_date_kwh": _q2(mtd_import_kwh),
        "month_to_date_export_kwh": _q2(mtd_export_kwh),
        "month_to_date_cost": _q2(mtd_net_cost),
        "remaining_predicted_kwh": _q2(rem_import_kwh),
        "remaining_predicted_cost": _q2(rem_import_cost),
        "projected_month_kwh": _q2(projected_kwh),
        "import_rate": float(config.flat_import_rate),
        "off_peak_import_rate": float(config.off_peak_import_rate) if config.tariff_plan in ("G12", "G12w") else None,
        "export_rate": float(config.flat_export_rate),
        "variable_cost": _q2(variable_cost),
        "fixed_charge": _q2(config.monthly_fixed_charge),
        "export_credit": _q2(settlement.export_credit),
        "projected_month_bill": float(settlement.amount_due),
        "zones": zones_payload,
        "holidays_in_month": sorted(holidays_in_month),
        "calculation_engine": "ehx_core.tariffs.settle (Decimal)",
        **tomorrow_meta,
    }
