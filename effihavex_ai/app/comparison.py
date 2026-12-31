"""Counterfactual plan costs for one complete local calendar month."""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from math import isfinite
from zoneinfo import ZoneInfo

from ehx_core.temporal import local_day

from .advanced_rates import simulate_rates
from .data_quality import extract_hourly_deltas
from .source_discovery import normalize_statistics
from .supervisor_client import SupervisorApiError
from .tariff_engine import _q2, build_tariff_profile, resolve_hour_tariff

_HOUR = timedelta(hours=1)
_ZERO = Decimal(0)


def month_slots(now_utc: datetime, zone: ZoneInfo) -> list[datetime]:
    end = now_utc.astimezone(zone).date().replace(day=1)
    first = (end - timedelta(days=1)).replace(day=1)
    start, stop = local_day(first, zone).start, local_day(end, zone).start
    return [start + n * _HOUR for n in range((stop - start) // _HOUR)]


def extend_grid_history(source, slots, window_start, candidates, metadata, primary, deltas):
    """Only grid meters may need up to six additional days beyond the 56-day forecast window."""
    missing = [slot for slot in slots if slot < window_start]
    ids = {primary[role] for role in ("import", "export") if role in primary}
    if not ids or not missing or "import" not in primary:
        return deltas
    try:
        extra = source.get_hourly_statistics(sorted(ids), missing[0] - _HOUR, window_start)
    except (SupervisorApiError, OSError, ValueError):
        return deltas
    rows, _, errors = normalize_statistics([c for c in candidates if c.entity_id in ids], extra, metadata)
    extended = dict(deltas)
    for eid in ids - errors.keys():
        early, _, _ = extract_hourly_deltas(rows.get(eid, []), expected_starts=missing)
        extended[eid] = {**early, **deltas.get(eid, {})}
    return extended


def compare_month(*, slots, zone, active, tariffs, resolved, primary, states, selection_issues, deltas,
                  advanced_rates=None, source=None, price_entities=()):
    """Each price is a single current quote per zone, not an hourly price history."""
    grid = primary.get("import")
    out = primary.get("export")
    amounts = []
    for slot in slots:
        ts = int(slot.timestamp())
        imp = deltas.get(grid, {}).get(ts)
        exp = deltas.get(out, {}).get(ts) if out else 0
        if all(v is not None and isfinite(v) and v >= 0 for v in (imp, exp)):
            amounts.append((slot, Decimal(str(imp)), Decimal(str(exp))))
    issue = None
    if selection_issues.get("export"):
        issue = "unresolved_export"
    elif not grid or selection_issues.get("import") or len(amounts) != len(slots) or not amounts:
        issue = "incomplete_data"
    elif states.get("import") != "fresh" or (out and states.get("export") != "fresh"):
        issue = "stale"
    rows = []
    total_in = sum((imp for _, imp, _ in amounts), _ZERO)
    total_out = sum((exp for _, _, exp in amounts), _ZERO)
    result = {
        "month": slots[0].astimezone(zone).strftime("%Y-%m"),
        "active": active, "currency": tariffs.get(active, {}).get("tariff_currency"),
        "expected_hours": len(slots), "covered_hours": len(amounts), "rows": rows,
        "import_kwh": float(total_in) if not issue else None,
        "export_kwh": float(total_out) if out and not issue else None,
        "best": None, "tied": False, "saving": None, "provenance": "estimated",
    }
    holidays = {}
    totals = {}
    for plan, (config, failure) in resolved.items():
        row = {"plan": plan, "issue": failure or issue, "total": None, "credit": None,
               "fixed": None, "import_cost": None, "peak_kwh": None, "off_peak_kwh": None,
               "has_entities": any(isinstance(v, dict) for v in tariffs[plan].values())}
        rows.append(row)
        if row["issue"]:
            continue
        profile = build_tariff_profile(config, zone.key)
        gross = credit = off_peak = _ZERO
        for slot, imp, exp in amounts:
            price = resolve_hour_tariff(slot, zone, profile, config, holiday_cache=holidays)
            if price["zone"] == "off_peak":
                off_peak += imp
            gross += imp * price["import_rate"]
            if out:
                credit += exp * price["export_rate"]
        fixed = config.monthly_fixed_charge
        total = _q2(gross - credit + fixed)
        totals[plan] = Decimal(str(total))
        row.update(total=total, credit=_q2(credit) if out else None, fixed=_q2(fixed),
                   import_cost=_q2(gross), peak_kwh=float(total_in - off_peak), off_peak_kwh=float(off_peak))
    rows.sort(key=lambda r: (r["total"] is None, r["total"] or 0, r["plan"]))
    if active in totals and len(totals) == len(tariffs) >= 2:
        lowest = min(totals.values())
        winners = [plan for plan, value in totals.items() if value == lowest]
        result.update(best=winners[0] if len(winners) == 1 else None,
                      tied=len(winners) > 1, saving=float(totals[active] - lowest))
    if advanced_rates:
        result["scenario"] = simulate_rates(
            profile=advanced_rates, source=source, slots=slots, zone=zone, amounts=amounts,
            has_export=bool(out), issue=issue, comparison=result, price_entities=price_entities,
        )
    return result
