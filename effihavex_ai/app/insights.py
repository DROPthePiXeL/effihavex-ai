"""L0 diagnostics on closed, normalized kWh intervals. No actuation or savings ledger."""
from __future__ import annotations

from datetime import timedelta
from math import fsum, isfinite
from statistics import median

from ehx_core.temporal import as_utc, local_day


_HOUR = timedelta(hours=1)
_DAY = timedelta(days=1)
_AC = ("import", "export", "pv", "home", "battery_charge", "battery_discharge")


def _valid(value):
    return type(value) in (float, int) and isfinite(value) and value >= 0


def _day_hours(day, zone):
    window = local_day(day, zone)
    if window.start.minute or window.end.minute:
        return []  # Whole UTC readings cannot be apportioned across a partial hour.
    return [window.start + i * _HOUR for i in range(window.duration // _HOUR)]


def _balance(summary, data, day, zone):
    """Reconcile the AC bus independently each hour; never use a submeter as a supply."""
    hours = _day_hours(day, zone)
    timestamps = [int(h.timestamp()) for h in hours]
    home = summary.get("home", {})
    energy = summary["energy"]
    declared = {s["role"] for s in summary.get("sources", []) + home.get("bindings", [])}
    roles = ["import", "export", "home"]
    solar = "pv" in declared or energy["sources"].get("pv")
    if solar:
        roles.append("pv")
    battery = any(k in declared or energy["sources"].get(k) for k in _AC[-2:])
    if battery:
        roles.extend(_AC[-2:])
    totals = {}
    for role in _AC:
        vals = [data[role].get(t) for t in timestamps]
        totals[role] = round(fsum(vals), 6) if vals and all(map(_valid, vals)) else None
    missing = [k for k in roles if not energy["sources"].get(k)]
    gaps = [t for t in timestamps if not all(_valid(data[k].get(t)) for k in roles)]
    b = {
        "date": day.isoformat(), "hours": len(hours), "paired_hours": len(hours) - len(gaps),
        "totals": totals, "required": roles, "missing": missing, "status": "incomplete",
        "residual_kwh": None, "abs_residual_kwh": None, "bad_hours": 0, "first_issue": None,
        "pv_direct_kwh": None, "pv_direct_pct": None, "pv_direct_range_kwh": None,
        "storage_net_kwh": None, "provenance": "calculated",
        "pv_night_estimated": any(
            s["entity_id"] == energy["sources"].get("pv")
            and s.get("quality", {}).get("natural_night_sleep_hours", 0) > 0
            for s in summary.get("sources", [])
        ),
    }
    if not hours:
        return {**b, "status": "unaligned"}
    if battery and any(k in missing for k in _AC[-2:]):
        return {**b, "status": "storage_incomplete"}
    if missing:
        return b
    if gaps:
        b["first_issue"] = hours[timestamps.index(gaps[0])].isoformat()
        return {**b, "status": "gaps"}
    if battery:
        b["storage_net_kwh"] = round(totals["battery_charge"] - totals["battery_discharge"], 6)
    if home.get("ac_boundary_confirmed") is not True:
        return {**b, "status": "unconfirmed"}

    residuals, lower, upper = [], [], []
    for hour, ts in zip(hours, timestamps):
        imp, exp, demand = (data[key][ts] for key in ("import", "export", "home"))
        pv = data["pv"][ts] if solar else 0
        charge = data["battery_charge"][ts] if battery else 0
        discharge = data["battery_discharge"][ts] if battery else 0
        incoming, outgoing = imp + pv + discharge, demand + exp + charge
        delta = incoming - outgoing
        residuals.append(delta)
        # A screening tolerance, not a meter accuracy claim. Export cannot
        # originate from a simultaneous import across the same AC boundary.
        if abs(delta) > max(0.01, 0.01 * max(incoming, outgoing)) or exp > pv + discharge + 1e-6:
            b["bad_hours"] += 1
            b["first_issue"] = b["first_issue"] or hour.isoformat()
        # Direct PV → demand only. Charge isn't household demand and discharge
        # carries no known generation provenance. Charge/discharge can both
        # occur within one hour. Bounds make no guess at the storage dispatch.
        lower.append(max(0, pv - exp - charge))
        upper.append(min(pv - max(0, exp - discharge), demand))
    b["residual_kwh"] = round(fsum(residuals), 6)
    b["abs_residual_kwh"] = round(fsum(map(abs, residuals)), 6)
    if b["bad_hours"]:
        return {**b, "status": "imbalance"}
    b["status"] = "balanced"
    if not totals["pv"] or any(lo > hi + 1e-6 for lo, hi in zip(lower, upper)):
        return b
    lo, hi = round(fsum(lower), 6), round(fsum(upper), 6)
    if hi - lo > 1e-6:
        b["pv_direct_range_kwh"] = [lo, hi]
    else:
        b["pv_direct_kwh"] = lo
        b["pv_direct_pct"] = round(100 * lo / totals["pv"], 2)
    return b


def _comparison(imports, cutoff, zone):
    """Last 24 hours vs median of the previous seven matching local weekday slots."""
    slots, comparisons = [], []
    for i in range(24, 0, -1):
        dt = cutoff - i * _HOUR
        here = dt.astimezone(zone)
        actual = imports.get(int(dt.timestamp()))
        history = []
        for n in range(1, 8):
            previous = here - timedelta(weeks=n)
            # A nonexistent spring hour must not alias the following slot.
            if previous.astimezone(cutoff.tzinfo).astimezone(zone).hour != here.hour:
                continue
            value = imports.get(int(previous.timestamp()))
            if _valid(value):
                history.append(value)
        reference = median(history) if len(history) >= 3 else None
        slots.append([actual if _valid(actual) else None, reference])
        if reference is None or not _valid(actual):
            continue
        delta = actual - reference
        mad = median(abs(y - reference) for y in history)
        threshold = max(0.25, 0.5 * reference, 3 * 1.4826 * mad)
        signal = "high" if delta > threshold else "low" if -delta > threshold else "typical"
        comparisons.append({
            "start": dt.isoformat(), "samples": len(history), "actual_kwh": actual,
            "baseline_kwh": reference, "delta_kwh": round(delta, 6), "signal": signal,
            "threshold_kwh": round(threshold, 6),
        })
    anomalies = [p for p in comparisons if p["signal"] != "typical"]
    focus = max(anomalies, key=lambda p: abs(p["delta_kwh"])) if anomalies else (
        comparisons[-1] if comparisons else None)
    return {
        "start": (cutoff - _DAY).isoformat(), "slots": slots, "focus": focus,
        "hours": len(comparisons), "flagged": len(anomalies),
    }


def _shift(summary, tomorrow, zone):
    """One conditional price comparison; never infer that a load can be shifted."""
    bill = summary.get("monthly_bill", {})
    if bill.get("confirmed") is not True:
        return {"status": "unconfirmed"}
    fc = summary.get("tomorrow_forecast", {})
    rows = fc.get("hourly", [])
    slots = _day_hours(tomorrow, zone)
    if (fc.get("status") != "ready" or not slots or len(rows) != len(slots)
            or any(row.get("start") != dt.isoformat() or not _valid(row.get("import_rate"))
                   or not _valid(row.get("p50_kwh")) for dt, row in zip(slots, rows))):
        return {"status": "no_forecast"}
    rates = [row["import_rate"] for row in rows]
    low = min(rates)
    base = {"currency": bill.get("currency"), "low_rate": low, "date": tomorrow.isoformat()}
    if max(rates) == low:
        return {**base, "status": "flat"}
    higher = [r for r in rows if r["import_rate"] > low and r["p50_kwh"] > 0]
    if not higher:
        return {**base, "status": "no_higher_import"}
    peak = max(higher, key=lambda r: r["p50_kwh"])
    # Prefer the nearest block of minimum prices to the higher-load hour.
    best = min((i for i, rate in enumerate(rates) if rate == low),
               key=lambda i: abs(i - rows.index(peak)))
    left = right = best
    while left and rates[left - 1] == low:
        left -= 1
    while right + 1 < len(rates) and rates[right + 1] == low:
        right += 1
    return {
        **base, "status": "window", "from_start": peak["start"], "from_kwh": peak["p50_kwh"],
        "from_rate": peak["import_rate"], "rate_difference": round(peak["import_rate"] - low, 6),
        "start": slots[left].isoformat(), "end": (slots[right] + _HOUR).isoformat(),
        "reduced_confidence": bool(fc.get("i168_fallback_hours")),
    }


def build_insights(*, summary, deltas_by_eid, now_utc, zone):
    """Consume only the selected boundary and the existing, locally priced forecast."""
    cutoff = as_utc(now_utc).replace(minute=0, second=0, microsecond=0)
    today = cutoff.astimezone(zone).date()
    energy = summary["energy"]
    selected = energy["sources"]
    ids = list(selected.values())
    fresh = summary.get("availability", {}).get("state") == "fresh"
    data = {}
    for key in _AC:
        eid = selected.get(key)
        valid = eid and ids.count(eid) == 1 and energy["states"].get(key) == "fresh"
        data[key] = deltas_by_eid.get(eid, {}) if valid and fresh else {}
    return {
        "balance": _balance(summary, data, today - _DAY, zone),
        "comparison": _comparison(data["import"], cutoff, zone),
        "shift": _shift(summary, today + _DAY, zone) if data["import"] else {"status": "unavailable"},
    }
