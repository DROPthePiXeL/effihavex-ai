"""Multi-Utility Intelligence: hierarchy, double-count prevention, unit conversion & costs.

Pure Python stdlib only. Supports electricity, gas, water, DHW, thermal energy,
and custom resources using Decimal financial settlement. Never invents tariffs
or physical conversion factors.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
import statistics
from typing import Any, Sequence

from .temporal import as_utc


class MeterKind(StrEnum):
    CUMULATIVE = "cumulative"
    INSTANTANEOUS = "instantaneous"


@dataclass(frozen=True, slots=True)
class UtilityMeterRecord:
    """One utility meter or submeter definition with readings."""

    meter_id: str
    utility: str  # electricity, gas, water, dhw, thermal, custom
    unit: str  # kWh, Wh, m3, L, GJ, etc.
    readings: tuple[tuple[datetime, float], ...] = ()
    kind: MeterKind = MeterKind.CUMULATIVE
    parent_meter_id: str | None = None
    confirmed_tariff_per_unit: Decimal | None = None
    conversion_factor_kwh_per_m3: Decimal | None = None
    name: str = ""


_UNIT_TO_CANONICAL: dict[tuple[str, str], tuple[Decimal, str]] = {
    ("electricity", "Wh"): (Decimal("0.001"), "kWh"),
    ("electricity", "kWh"): (Decimal("1"), "kWh"),
    ("electricity", "MWh"): (Decimal("1000"), "kWh"),
    ("water", "L"): (Decimal("0.001"), "m3"),
    ("water", "m3"): (Decimal("1"), "m3"),
    ("water", "m³"): (Decimal("1"), "m3"),
    ("dhw", "L"): (Decimal("0.001"), "m3"),
    ("dhw", "m3"): (Decimal("1"), "m3"),
    ("dhw", "m³"): (Decimal("1"), "m3"),
    ("gas", "m3"): (Decimal("1"), "m3"),
    ("gas", "m³"): (Decimal("1"), "m3"),
    ("gas", "kWh"): (Decimal("1"), "kWh"),
    ("thermal", "GJ"): (Decimal("277.7778"), "kWh"),
    ("thermal", "kWh"): (Decimal("1"), "kWh"),
    ("thermal", "MWh"): (Decimal("1000"), "kWh"),
}


def convert_to_canonical(utility: str, value: float | Decimal, unit: str) -> tuple[Decimal, str]:
    key = (utility, unit)
    factor, canon_unit = _UNIT_TO_CANONICAL.get(key, (Decimal("1"), unit))
    return Decimal(str(value)) * factor, canon_unit


def _compute_meter_usage(meter: UtilityMeterRecord) -> tuple[Decimal, str, int, list[tuple[datetime, Decimal]]]:
    """Compute canonical usage handling counter resets and missing gaps."""
    pts = sorted(meter.readings, key=lambda pair: as_utc(pair[0]))
    _, canon_unit = convert_to_canonical(meter.utility, Decimal("0"), meter.unit)
    if len(pts) < 2 and meter.kind is MeterKind.CUMULATIVE:
        if len(pts) == 1:
            return Decimal("0"), canon_unit, 0, []
        return Decimal("0"), canon_unit, 0, []

    total = Decimal("0")
    resets = 0
    deltas: list[tuple[datetime, Decimal]] = []

    if meter.kind is MeterKind.CUMULATIVE:
        for i in range(1, len(pts)):
            t_prev, v_prev = pts[i - 1]
            t_cur, v_cur = pts[i]
            if v_cur < v_prev:
                # Counter reset detected: treat v_cur as post-reset increment if non-negative
                resets += 1
                raw_delta = Decimal(str(max(0.0, v_cur)))
            else:
                raw_delta = Decimal(str(v_cur - v_prev))
            canon_delta, canon_unit = convert_to_canonical(meter.utility, raw_delta, meter.unit)
            total += canon_delta
            deltas.append((as_utc(t_cur), canon_delta))
    else:
        for i in range(1, len(pts)):
            t_prev, v_prev = pts[i - 1]
            t_cur, v_cur = pts[i]
            dt_h = Decimal(str(max(0.0, (as_utc(t_cur) - as_utc(t_prev)).total_seconds() / 3600.0)))
            avg = Decimal(str(max(0.0, (v_prev + v_cur) * 0.5)))
            raw_delta = avg * dt_h
            canon_delta, canon_unit = convert_to_canonical(meter.utility, raw_delta, meter.unit)
            total += canon_delta
            deltas.append((as_utc(t_cur), canon_delta))

    return total, canon_unit, resets, deltas


def _period_buckets(deltas: Sequence[tuple[datetime, Decimal]]) -> dict[str, dict[str, str]]:
    daily: dict[str, Decimal] = {}
    weekly: dict[str, Decimal] = {}
    monthly: dict[str, Decimal] = {}
    yearly: dict[str, Decimal] = {}

    for ts, val in deltas:
        d_key = ts.strftime("%Y-%m-%d")
        iso = ts.isocalendar()
        w_key = f"{iso.year}-W{iso.week:02d}"
        m_key = ts.strftime("%Y-%m")
        y_key = ts.strftime("%Y")
        daily[d_key] = daily.get(d_key, Decimal("0")) + val
        weekly[w_key] = weekly.get(w_key, Decimal("0")) + val
        monthly[m_key] = monthly.get(m_key, Decimal("0")) + val
        yearly[y_key] = yearly.get(y_key, Decimal("0")) + val

    def _fmt(b: dict[str, Decimal]) -> dict[str, str]:
        return {k: str(v.quantize(Decimal("0.0001"))) for k, v in sorted(b.items())}

    return {
        "daily": _fmt(daily),
        "weekly": _fmt(weekly),
        "monthly": _fmt(monthly),
        "yearly": _fmt(yearly),
    }


def aggregate_utility_hierarchy(
    meters: Sequence[UtilityMeterRecord],
    *,
    configured_utilities: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Aggregate multi-utility meters without double-counting main and submeters."""
    by_utility: dict[str, list[UtilityMeterRecord]] = {}
    for m in meters:
        by_utility.setdefault(m.utility, []).append(m)

    meter_ids = {m.meter_id for m in meters}
    utility_reports: dict[str, dict[str, Any]] = {}
    grand_total_cost = Decimal("0")
    any_missing_tariff = False
    double_count_prevented = 0
    total_resets = 0

    for utility, u_meters in sorted(by_utility.items()):
        root_usage = Decimal("0")
        submeter_usage = Decimal("0")
        unassigned_cost = Decimal("0")
        cost_complete = True
        canon_unit = ""
        all_deltas: list[tuple[datetime, Decimal]] = []
        meter_details: list[dict[str, Any]] = []
        resets_here = 0

        for m in u_meters:
            usage, unit, resets, deltas = _compute_meter_usage(m)
            canon_unit = canon_unit or unit
            resets_here += resets
            total_resets += resets
            is_submeter = bool(m.parent_meter_id and m.parent_meter_id in meter_ids)
            if is_submeter:
                submeter_usage += usage
                double_count_prevented += 1
            else:
                root_usage += usage
                all_deltas.extend(deltas)

            meter_cost: Decimal | None = None
            cost_status = "missing_tariff"
            energy_kwh: Decimal | None = None
            if m.utility == "gas" and unit == "m3":
                if m.conversion_factor_kwh_per_m3 is not None:
                    energy_kwh = usage * m.conversion_factor_kwh_per_m3
            if m.confirmed_tariff_per_unit is not None:
                meter_cost = usage * m.confirmed_tariff_per_unit
                cost_status = "confirmed_tariff"
                if not is_submeter:
                    unassigned_cost += meter_cost
            elif not is_submeter:
                cost_complete = False
                any_missing_tariff = True

            meter_details.append({
                "meter_id": m.meter_id,
                "name": m.name or m.meter_id,
                "parent_meter_id": m.parent_meter_id,
                "is_submeter": is_submeter,
                "usage": str(usage.quantize(Decimal("0.0001"))),
                "unit": unit,
                "energy_kwh": str(energy_kwh.quantize(Decimal("0.001"))) if energy_kwh is not None else None,
                "resets_detected": resets,
                "cost_status": cost_status,
                "cost_pln": str(meter_cost.quantize(Decimal("0.01"))) if meter_cost is not None else None,
            })

        if cost_complete:
            grand_total_cost += unassigned_cost

        # Baseline & abnormal daily consumption check
        periods = _period_buckets(all_deltas)
        daily_vals = [float(Decimal(v)) for v in periods["daily"].values()]
        baseline = statistics.median(daily_vals) if daily_vals else None
        abnormal_days: list[dict[str, Any]] = []
        avoidable = Decimal("0")
        if baseline is not None and baseline > 0:
            for day_key, val_s in sorted(periods["daily"].items()):
                val = float(Decimal(val_s))
                if val > baseline * 1.6 and (val - baseline) >= 0.5:
                    abnormal_days.append({"day": day_key, "usage": val_s, "baseline": round(baseline, 3)})
                    avoidable += Decimal(str(val - baseline))

        utility_reports[utility] = {
            "utility": utility,
            "unit": canon_unit,
            "root_total_usage": str(root_usage.quantize(Decimal("0.0001"))),
            "submeter_total_usage": str(submeter_usage.quantize(Decimal("0.0001"))),
            "double_count_excluded_usage": str(submeter_usage.quantize(Decimal("0.0001"))),
            "cost_status": "confirmed_tariff" if cost_complete else "missing_tariff",
            "total_cost_pln": str(unassigned_cost.quantize(Decimal("0.01"))) if cost_complete else None,
            "resets_detected": resets_here,
            "baseline_daily": round(baseline, 3) if baseline is not None else None,
            "abnormal_days": abnormal_days,
            "estimated_avoidable_usage": str(avoidable.quantize(Decimal("0.001"))),
            "periods": periods,
            "meters": meter_details,
        }

    # Missing-meter hints
    present = set(by_utility)
    expected = set(configured_utilities or ("electricity", "water", "gas", "thermal"))
    missing_hints = [
        f"missing_{u}_meter" for u in sorted(expected - present)
    ]

    return {
        "utilities": utility_reports,
        "grand_total_confirmed_cost_pln": (
            str(grand_total_cost.quantize(Decimal("0.01")))
            if (by_utility and not any_missing_tariff)
            else None
        ),
        "cost_status": "partial_missing_tariff" if any_missing_tariff else ("confirmed_tariff" if by_utility else "no_meters"),
        "double_count_prevented_meters": double_count_prevented,
        "total_resets_detected": total_resets,
        "missing_meter_recommendations": missing_hints,
        "cross_domain_note": "Main and submeter totals are separated strictly to prevent double counting.",
    }
