"""Read-only, local day-ahead meter profiles and independent HA weather context."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from math import fsum, isfinite
import re
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

from ehx_core.solar import SolarSite, interval_has_daylight
from ehx_core.temporal import TimeInterval, as_utc, local_day

_HOUR = timedelta(hours=1)
_DAY = timedelta(days=1)
_WEATHER_AGE = 3 * _HOUR
_MIN_DAYS = 3
_LOOKBACK = 28


def _instant(value: Any) -> datetime | None:
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value)
            return dt.astimezone(UTC) if dt.tzinfo else None
        except (ValueError, OverflowError):
            pass
    return None


def _number(value: Any, minimum: float = 0, maximum: float = float("inf")) -> bool:
    return type(value) in (float, int) and minimum <= value <= maximum and (
        type(value) is int or isfinite(value)
    )


def _conditions(row: Mapping, unit: str | None) -> dict:
    """Keep only displayable fields, preserving zero and the provider's temperature unit."""
    data = {}
    condition = row.get("condition")
    if isinstance(condition, str) and re.fullmatch(r"[a-z-]{1,32}", condition) and condition not in (
        "unknown", "unavailable",
    ):
        data["condition"] = condition
    if unit in ("°C", "°F") and _number(row.get("temperature"), -150, 200):
        data.update(temperature=row["temperature"], unit=unit)
    if _number(row.get("cloud_coverage"), 0, 100):
        data["cloud_coverage"] = row["cloud_coverage"]
    return data


def _weather(states, selected, now, zone, slots):
    """Do not treat the current condition as a forecast or extrapolate missing hours."""
    options, candidates = {}, []
    for row in states or ():
        if not isinstance(row, Mapping):
            continue
        eid = row.get("entity_id")
        if not isinstance(eid, str) or not re.fullmatch(r"weather\.[a-z0-9_]+", eid):
            continue
        attrs = row.get("attributes")
        name = attrs.get("friendly_name") if isinstance(attrs, Mapping) else None
        options[eid] = {"entity_id": eid, "name": name[:96] if isinstance(name, str) and name else eid}
        if selected == eid:
            candidates.append(row)
    report = {"options": list(options.values()), "entity_id": selected, "state": "unavailable",
              "observed_at": None, "current": None, "tomorrow": None}
    if len(candidates) != 1:
        return report, {}
    row = candidates[0]
    attrs = row.get("attributes")
    if not isinstance(attrs, Mapping):
        return report, {}
    unit = attrs.get("temperature_unit")
    observed = _instant(row.get("last_reported")) or _instant(row.get("last_updated"))
    if observed and observed <= now:
        report["observed_at"] = observed.isoformat()
        if now - observed > _WEATHER_AGE:
            report["state"] = "stale"
        elif row.get("state") not in (None, "unknown", "unavailable"):
            current = _conditions({**attrs, "condition": row["state"]}, unit)
            if current:
                report.update(state="fresh", current={**current, "provenance": "measured"})

    issued = (_instant(attrs["forecast_received_at"]) if "forecast_received_at" in attrs
              else _instant(row.get("last_updated")))
    rows = attrs.get("forecast")
    if not issued or not timedelta(0) <= now - issued <= _WEATHER_AGE or not isinstance(rows, list):
        return report, {}
    day = slots[0].astimezone(zone).date()
    records = [(_instant(r.get("datetime")), r) for r in rows if isinstance(r, Mapping)]
    kind = attrs.get("forecast_type")
    if kind is None:
        dates = [dt.astimezone(zone).date() for dt, _ in records if dt]
        if len(dates) > len(set(dates)):
            kind = "hourly"
        elif len(dates) > 1:
            kind = "daily"
    matched = [(dt, r) for dt, r in records if dt and dt.astimezone(zone).date() == day]
    if kind == "daily":
        # A provider's explicit date is a calendar label, never an hourly instant.
        matched.extend((slots[0], row) for _, row in records if row.get("datetime") == day.isoformat())
    info = {"provenance": "predicted", "received_at": issued.isoformat(), "kind": kind}
    hourly = {}
    if kind == "daily" and len(matched) == 1:
        row = matched[0][1]
        data = _conditions(row, unit)
        if data:
            if "temperature" in data and _number(row.get("templow"), -150, data["temperature"]):
                data["low"] = row["templow"]
            report["tomorrow"] = {**info, **data}
    elif kind == "hourly":
        duplicates = set()
        for dt, row in matched:
            if dt in hourly:
                duplicates.add(dt)
            elif dt in slots and (data := _conditions(row, unit)):
                hourly[dt] = data
        for dt in duplicates:
            del hourly[dt]
        if hourly:
            info.update(hours=len(hourly), expected_hours=len(slots))
            temps = [r["temperature"] for r in hourly.values() if "temperature" in r]
            if temps:
                info.update(low=min(temps), temperature=max(temps), unit=unit, temperature_hours=len(temps))
            clouds = [r["cloud_coverage"] for r in hourly.values() if "cloud_coverage" in r]
            if clouds:
                info.update(cloud_min=min(clouds), cloud_max=max(clouds), cloud_hours=len(clouds))
            report["tomorrow"] = info
    return report, hourly


def _profile(key, values, flags, slots, cutoff, zone, site):
    """Each distinct matching local day gets one vote, including on a clock change."""
    history = {}
    sleeping = {}
    latest = None
    first = slots[0].astimezone(zone).date() - _LOOKBACK * _DAY
    for ts, val in values.items():
        if ts + 3600 > cutoff.timestamp() or not _number(val):
            continue
        local = datetime.fromtimestamp(ts, zone)
        if local.date() < first or local.minute or local.second:
            continue
        kind = flags.get(ts, "measured")
        if kind == "measured":
            latest = max(latest, ts) if latest is not None else ts
            history.setdefault(local.hour, {}).setdefault(local.date(), []).append(val)
        elif key == "pv" and kind == "natural_pv_night_sleep":
            sleeping.setdefault(local.hour, set()).add(local.date())
    if latest is None:
        return [], "unavailable"
    if cutoff.timestamp() - (latest + 3600) >= 86400:
        return [], "stale"
    rows = []
    for slot in slots:
        hour = slot.astimezone(zone).hour
        samples = [median(day) for day in history.get(hour, {}).values()]
        value = None
        origin = None
        if len(samples) >= _MIN_DAYS:
            value, origin = round(median(samples), 6), "predicted"
        elif (site and len(sleeping.get(hour, ())) >= _MIN_DAYS
              and not interval_has_daylight(site, TimeInterval(slot, slot + _HOUR))):
            value, origin = 0.0, "inferred"
        rows.append({"start": slot.isoformat(), "kwh": value, "samples": len(samples), "provenance": origin})
    return rows, "fresh"


def build_outlook(
    *,
    now_utc: datetime,
    zone: ZoneInfo,
    weather_states: Sequence[Mapping[str, Any]],
    weather_entity: str | None,
    energy: Mapping[str, Any],
    deltas_by_eid: Mapping[str, Mapping[int, float | None]],
    grid_forecast: Mapping[str, Any],
    classifications_by_eid: Mapping[str, Mapping[int, str]] | None = None,
    solar_site: SolarSite | None = None,
) -> dict[str, Any]:
    """Compare separate meter forecasts. No grid-to-load conversion or weather uplift."""
    now = as_utc(now_utc)
    target = now.astimezone(zone).date() + _DAY
    window = local_day(target, zone)
    slots = [window.start + i * _HOUR for i in range(window.duration // _HOUR)]
    weather, conditions = _weather(weather_states, weather_entity, now, zone, slots)
    result = {"target_date": target.isoformat(), "weather": weather, "lookback_days": _LOOKBACK,
              "min_samples": _MIN_DAYS, "hours": len(slots)}
    for key in ("pv", "home", "grid"):
        role = "import" if key == "grid" else key
        eid = energy.get("sources", {}).get(role)
        state = energy.get("states", {}).get(role, "unavailable")
        rows = []
        if key == "grid":
            # Display the issued grid model unchanged. Do not fit a second grid model.
            raw = grid_forecast.get("hourly", [])
            if (eid and state == "fresh" and grid_forecast.get("target_date") == target.isoformat()
                    and isinstance(raw, list) and len(raw) == len(slots)
                    and grid_forecast.get("status") == "ready" and _number(grid_forecast.get("total_p50_kwh"))
                    and all(isinstance(r, Mapping) and _instant(r.get("start")) == s and _number(r.get("p50_kwh"))
                            for r, s in zip(raw, slots, strict=True))):
                rows = [{"start": r["start"], "kwh": r["p50_kwh"], "provenance": "predicted"} for r in raw]
        elif eid and state == "fresh":
            rows, state = _profile(key, deltas_by_eid.get(eid, {}), (classifications_by_eid or {}).get(eid, {}),
                                   slots, now, zone, solar_site)
        covered = sum(r["kwh"] is not None for r in rows)
        total = peak = None
        if len(slots) == covered:
            total = (grid_forecast["total_p50_kwh"] if key == "grid"
                     else round(fsum(r["kwh"] for r in rows), 2))
            largest = max(rows, key=lambda r: r["kwh"])
            if any(r["kwh"] < largest["kwh"] for r in rows):
                peak = {**largest, "weather": conditions.get(_instant(largest["start"]))}
        reason = None
        if total is None:
            reason = state if state in ("stale", "invalid") else ("history" if eid else "meter")
            if state == "fresh":
                state = "unavailable"
        result[key] = {"entity_id": eid, "state": state, "reason": reason, "total_kwh": total,
                       "peak": peak, "hourly": rows, "covered_hours": covered,
                       "night_hours": sum(r["provenance"] == "inferred" for r in rows)}
    return result
