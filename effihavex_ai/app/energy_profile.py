"""Observed flows at fixed meter boundaries. All input deltas are already in kWh."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from itertools import groupby
from math import fsum, isfinite
from typing import Any
from zoneinfo import ZoneInfo

from ehx_core.temporal import as_utc, local_day

from .config import AddonConfig
from .tariff_engine import _q2, _q4, build_tariff_profile, resolve_hour_tariff

_HOUR = timedelta(hours=1)
_ROLES = ("import", "export", "pv", "battery_charge", "battery_discharge", "home")


def _readings(
    values: Mapping[int, float | None], stamps: Sequence[int],
) -> tuple[float | None, float]:
    """Partial coverage is information, never a zero or an extrapolated total."""
    valid = [v for ts in stamps if (v := values.get(ts)) is not None and isfinite(v) and v >= 0]
    total = round(fsum(valid), 6) if stamps and len(valid) == len(stamps) else None
    return total, len(valid) / len(stamps) if stamps else 0.0


def build_energy_profile(
    *,
    now_utc: datetime,
    zone: ZoneInfo,
    deltas_by_eid: Mapping[str, Mapping[int, float | None]],
    primary_sources: Mapping[str, str],
    home: Mapping[str, Any],
    config: AddonConfig,
    sources: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Build hourly and daily views of the same closed UTC intervals.

    The grid selection is authoritative. A household load requires its own
    meter. Neither storage nor submeters are additional sources of production.
    """
    selected: dict[str, str | None] = {}
    states: dict[str, str] = {}
    bindings = home.get("bindings", [])
    entries = {(row["role"], row["entity_id"]): row for row in sources}
    for key in _ROLES:
        role = "home_load" if key == "home" else key
        eid = primary_sources.get(role)
        # When HA lists multiple counters, one explicit local choice can identify
        # the displayed flow. Never add several PV or storage feeds together.
        if key in ("pv", "battery_charge", "battery_discharge"):
            requested = [b for b in bindings if b["role"] == role]
            if requested:
                eid = requested[0]["entity_id"] if len(requested) == 1 and not requested[0].get("issue") else None
        entry = entries.get((role, eid))
        selected[key] = None
        states[key] = "unavailable"
        if not entry or not eid:
            continue
        if entry.get("issue") or entry.get("excluded_duplicate") or eid in selected.values():
            states[key] = "invalid"
            continue
        states[key] = entry["state"]
        if key == "home" and not any(
            b["role"] == role and b["entity_id"] == eid and not b.get("issue") and b["state"] == "fresh"
            for b in bindings
        ):
            continue
        if states[key] in ("fresh", "stale"):
            selected[key] = eid

    devices = {}
    for b in bindings:
        eid = b["entity_id"]
        if b["role"] != "device" or eid in selected.values() or b.get("issue") or b["state"] != "fresh":
            continue
        entry = entries.get(("device", eid))
        if entry and entry["state"] == "fresh" and not entry.get("excluded_duplicate") and not entry.get("issue"):
            devices[eid] = {field: b.get(field) for field in ("entity_id", "name", "room", "kind")}

    # Surface existing HA Energy device meters before the resident assigns rooms.
    # A local binding always takes precedence, including an invalid one.
    bound = {b["entity_id"] for b in bindings}
    for (role, eid), entry in entries.items():
        if (role == "device" and entry.get("provenance") == "ha_energy_panel" and
                eid not in bound and eid not in selected.values() and entry["state"] == "fresh" and
                not entry.get("excluded_duplicate") and not entry.get("issue")):
            devices[eid] = {"entity_id": eid, "name": entry.get("device_name") or eid,
                            "kind": None, "room": None}

    cutoff = as_utc(now_utc).replace(minute=0, second=0, microsecond=0)
    today = cutoff.astimezone(zone).date()
    midnight = local_day(today, zone).start
    windows = {
        "hour": (cutoff - _HOUR, cutoff),
        "today": (midnight, cutoff),
        "yesterday": (local_day(today - timedelta(days=1), zone).start, midnight),
        "week": (local_day(today - timedelta(days=7), zone).start, midnight),
        "month": (local_day(today.replace(day=1), zone).start, cutoff),
    }
    # Keep each window's own boundary. A UTC hour cannot be prorated across
    # a half-hour local midnight without an additional estimation model.
    by_period = {
        key: [start + n * _HOUR for n in range((end - start) // _HOUR)]
        for key, (start, end) in windows.items()
    }
    data = {role: deltas_by_eid.get(eid, {}) if eid else {} for role, eid in selected.items()}
    # No fixed monthly charge is attributed to individual hours. A missing
    # selected export interval makes the corresponding net cost unknown.
    prices = {}
    scope = None
    if config.tariff_confirmed and selected["import"] and (not primary_sources.get("export") or selected["export"]):
        scope = "net" if selected["export"] else "import"
        tariff = build_tariff_profile(config, zone.key)
        holiday_cache = {}
        for slot in {slot for hours in by_period.values() for slot in hours}:
            ts = int(slot.timestamp())
            info = resolve_hour_tariff(slot, zone, tariff, config, holiday_cache=holiday_cache)
            rate, credit = info["import_rate"], info["export_rate"]
            imp, _ = _readings(data["import"], [ts])
            exp, _ = _readings(data["export"], [ts]) if scope == "net" else (0, 1)
            cost = None
            if imp is not None and exp is not None:
                cost = Decimal(str(imp)) * rate - Decimal(str(exp)) * credit
            prices[ts] = rate, credit, cost

    def amount(stamps: list[int]) -> Decimal | None:
        if not prices or not stamps:
            return None
        costs = [prices[ts][2] for ts in stamps]
        return sum(costs, Decimal(0)) if None not in costs else None

    def series_row(hours: list[datetime]) -> dict[str, Any]:
        stamps = [int(dt.timestamp()) for dt in hours]
        cost = amount(stamps)
        rates = {prices[ts][0] for ts in stamps} if prices else set()
        return {
            "start": hours[0].isoformat(), "end": (hours[-1] + _HOUR).isoformat(),
            **{role: _readings(values, stamps)[0] for role, values in data.items()},
            "import_rate": float(rates.pop()) if len(rates) == 1 else None,
            "export_rate": float(prices[stamps[0]][1]) if scope == "net" else None,
            "cost": _q4(cost) if cost is not None else None,
        }

    periods = {}
    for name, (start, end) in windows.items():
        hours = by_period[name]
        stamps = [int(dt.timestamp()) for dt in hours]
        readings = {role: _readings(values, stamps) for role, values in data.items()}
        totals = {role: pair[0] for role, pair in readings.items()}
        if name in ("week", "month"):
            series = [series_row(list(day)) for _, day in groupby(hours, lambda dt: dt.astimezone(zone).date())]
        else:
            series = [series_row([slot]) for slot in hours]
        device_rows = []
        for eid, binding in devices.items():
            value, coverage = _readings(deltas_by_eid.get(eid, {}), stamps)
            device_rows.append({**binding, "kwh": value, "coverage": coverage})
        cost = amount(stamps)
        periods[name] = {
            "start": start.isoformat(), "end": end.isoformat(), "hours": len(hours),
            "totals": totals, "coverage": {role: pair[1] for role, pair in readings.items()},
            "cost": _q2(cost) if cost is not None else None,
            "home_provenance": "measured" if totals["home"] is not None else None,
            "series": series, "devices": device_rows,
        }
    return {
        "periods": periods, "sources": selected, "states": states, "unit": "kWh",
        "cost_scope": scope, "currency": config.tariff_currency if scope else None,
    }
