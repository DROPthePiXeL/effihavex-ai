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
    off_peak_src = PriceSource(PriceSourceMode.MANUAL, config.off_peak_import_rate) if config.tariff_plan in ("G12", "G12w") else None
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
    if not config.tariff_confirmed or not tomorrow_hourly or any(
        item.get("p50_kwh") is None or not isfinite(item["p50_kwh"]) or item["p50_kwh"] < 0
        for item in tomorrow_hourly
    ):
        return [dict(row) for row in tomorrow_hourly], {
            "tomorrow_estimated_cost": None, "tomorrow_all_rates_equal": False,
            "tomorrow_cheapest_hours": [], "tomorrow_expensive_hours": [],
        }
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
        slot_dt = datetime.fromisoformat(row["start"])
        info = resolve_hour_tariff(slot_dt, zone, profile, config, holiday_cache=holiday_cache)
        p50 = Decimal(str(row["p50_kwh"]))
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
    if enriched and not all_equal:
        cheapest_sorted = sorted(enriched, key=lambda r: (r["import_rate"], r["local_hour"]))
        expensive_sorted = sorted(enriched, key=lambda r: (-r["import_rate"], r["local_hour"]))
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
    """Closed UTC intervals up to cutoff, then repeat tomorrow's local-hour profile.

    A gap leaves the observed subtotal available, but disqualifies settlement.
    No export is projected. A repeated autumn hour uses the mean for that
    clock hour. A missing spring hour cannot silently become zero.
    """
    cutoff = as_utc(now_utc).replace(minute=0, second=0, microsecond=0)
    today = cutoff.astimezone(zone).date()
    first = today.replace(day=1)
    last = today.replace(day=calendar.monthrange(today.year, today.month)[1])
    start, end = local_day(first, zone).start, local_day(last, zone).end
    billing = TimeInterval(start, end)
    profile = build_tariff_profile(config, zone.key) if config.tariff_confirmed else None
    hourly, meta = annotate_tomorrow_tariffs(tomorrow_hourly, zone, config)
    shape: dict[int, list[Decimal]] = {}
    if tomorrow_kwh_p50 is not None:
        for row in hourly:
            value = row.get("p50_kwh")
            if value is not None and isfinite(value) and value >= 0:
                hour = datetime.fromisoformat(row["start"]).astimezone(zone).hour
                shape.setdefault(hour, []).append(Decimal(str(value)))

    def amount(value: float | None) -> Decimal | None:
        if value is None or not isfinite(value) or value < 0:
            return None
        return Decimal(str(round(value, 6)))

    observed = exported = projected = _ZERO
    gross_past = credit = future_cost = _ZERO
    missing_in = missing_out = missing_future = past_hours = 0
    holiday_cache = {}
    holidays = set()
    windows, rows = [], []
    zone_kwh = dict.fromkeys(("flat", "peak", "off_peak"), _ZERO)
    zone_cost = zone_kwh.copy()
    for iv in _build_contiguous_hours(start, end):
        ts = int(iv.start.timestamp())
        local = iv.start.astimezone(zone)
        past = iv.end <= cutoff
        if past:
            past_hours += 1
            imp = amount(import_deltas.get(ts))
            exp = amount(export_deltas.get(ts)) if export_deltas is not None else _ZERO
            if imp is None:
                missing_in += 1
            else:
                observed += imp
            if exp is None:
                missing_out += 1
            else:
                exported += exp
        else:
            samples = shape.get(local.hour)
            imp = sum(samples, _ZERO) / len(samples) if samples else None
            exp = _ZERO
            if imp is None:
                missing_future += 1
            else:
                projected += imp
        if profile is None:
            continue
        info = resolve_hour_tariff(iv.start, zone, profile, config, holiday_cache=holiday_cache)
        if info["is_holiday"]:
            holidays.add(local.date().isoformat())
        rate, export_rate = info["import_rate"], info["export_rate"]
        if imp is not None:
            if past:
                gross_past += imp * rate
            else:
                future_cost += imp * rate
            zone_kwh[info["zone"]] += imp
            zone_cost[info["zone"]] += imp * rate
        if exp is not None:
            credit += exp * export_rate
        if imp is not None and exp is not None:
            windows.append(PriceWindow(iv, rate, export_rate))
            rows.append(GridEnergy(iv, imp, exp))

    valid_past = missing_in == missing_out == 0
    total = observed + projected
    result = {
        "month": today.strftime("%Y-%m"), "currency": config.tariff_currency,
        "tariff_plan": config.tariff_plan, "confirmed": config.tariff_confirmed,
        "days_elapsed": today.day - 1, "days_remaining": (last - today).days + 1,
        "closed_hours": past_hours, "past_gap_hours": missing_in, "export_gap_hours": missing_out,
        "projection_gap_hours": missing_future, "through": cutoff.isoformat(),
        "month_to_date_kwh": _q2(observed) if past_hours > missing_in else None,
        "month_to_date_export_kwh": _q2(exported) if export_deltas is not None and past_hours > missing_out else None,
        "month_to_date_cost": _q2(gross_past - credit) if profile and valid_past and past_hours else None,
        "remaining_predicted_kwh": None if missing_future else _q2(projected),
        "remaining_predicted_cost": _q2(future_cost) if profile and not missing_future else None,
        "projected_month_kwh": None if missing_future or missing_in else _q2(total),
        "import_rate": float(config.flat_import_rate) if profile else None,
        "off_peak_import_rate": float(config.off_peak_import_rate) if profile and config.tariff_plan in ("G12", "G12w") else None,
        "export_rate": float(config.flat_export_rate) if profile else None,
        "fixed_charge": _q2(config.monthly_fixed_charge) if profile else None,
        "export_credit": _q2(credit) if profile and not missing_out and export_deltas is not None and past_hours else None,
        "export_assumption": "past_only" if export_deltas is not None else "import_only",
        "variable_cost": None, "projected_month_bill": None, "zones": {},
        "holidays_in_month": sorted(holidays), **meta,
    }
    if not profile:
        return {**result, "status": "tariff_unconfirmed"}
    if not valid_past or missing_future:
        return {**result, "status": "past_gaps" if not valid_past else "no_forecast"}
    schedule = TariffSchedule(
        tariff_id=f"addon_{config.tariff_plan.lower()}_tariff", revision="mvp-3",
        published_at=start, currency=config.tariff_currency, windows=tuple(windows),
        source="local_confirmed",
    )
    rule = SettlementRule(
        rule_id="addon_month", revision="mvp-3", effective=billing,
        currency=config.tariff_currency, fixed_charge=config.monthly_fixed_charge,
    )
    settlement = settle(schedule, rule, billing, tuple(rows), as_of=cutoff)
    # The engine rounds the final invoice only once. Show any cent difference
    # from independently rounded components rather than changing the credit.
    shown = (Decimal(str(_q2(settlement.import_cost))) - Decimal(str(_q2(settlement.export_credit)))
             + Decimal(str(result["fixed_charge"])))
    return {
        "rounding_adjustment": _q2(settlement.amount_due - shown),
        **result, "status": "estimated", "calculation_engine": "ehx_core.tariffs.settle (Decimal)",
        "gross_import_cost": _q2(settlement.import_cost),
        "variable_cost": _q2(settlement.import_cost - settlement.export_credit),
        "projected_month_bill": float(settlement.amount_due),
        "zones": {code: {"kwh": _q2(kwh), "cost": _q2(zone_cost[code]),
                         "share_pct": _q2(kwh * 100 / total) if total else None}
                  for code, kwh in zone_kwh.items()},
    }
