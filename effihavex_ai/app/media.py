"""Independent utility accounts on closed Recorder intervals, with no HA writes."""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import fsum
import re
from statistics import median

from ehx_core.temporal import as_utc, local_day

from .data_quality import extract_hourly_deltas
from .supervisor_client import SupervisorApiError


_ROLES = ("water", "gas", "sewage", "other")
_HOUR, _DAY = timedelta(hours=1), timedelta(days=1)
_VOLUME = {"m³": 1, "m3": 1, "L": .001, "l": .001, "ft³": .028316846592}
_ENERGY = {"Wh": .001, "kWh": 1, "MWh": 1000, "MJ": 1 / 3.6, "GJ": 1000 / 3.6}
_SCALE = {**_VOLUME, **_ENERGY}
_READ_ERRORS = (SupervisorApiError, OSError, ValueError)


def validate_media(value, latest):
    """Only listed cumulative statistics can be assigned. Rates use canonical units."""
    if not isinstance(value, dict) or set(value) - set(_ROLES):
        raise ValueError("Invalid media")
    choices = {c["entity_id"]: c for c in (latest or {}).get("media_candidates", [])}
    out, seen = {}, set()
    for role, raw in value.items():
        if not isinstance(raw, dict) or set(raw) - {"name", "entity_id", "unit", "derived", "rate", "currency"}:
            raise ValueError("Invalid media fields")
        eid, unit = raw.get("entity_id"), raw.get("unit")
        derived = raw.get("derived", False)
        if type(derived) is not bool:
            raise ValueError("Invalid source type")
        if derived:
            if role != "sewage" or "water" not in value or eid is not None or unit != "m³":
                raise ValueError("Explicit water basis required")
        else:
            choice = choices.get(eid) if isinstance(eid, str) else None
            if (not choice or eid in seen or choice["issue"] or role not in choice["roles"]
                    or unit != choice["unit"]):
                raise ValueError("Invalid or repeated utility counter")
            seen.add(eid)
        name = raw.get("name", "")
        if not isinstance(name, str) or len(name) > 64 or (name and not name.isprintable()):
            raise ValueError("Invalid name")
        if role == "other" and not name.strip():
            raise ValueError("Name the utility")
        rate, currency = raw.get("rate"), raw.get("currency")
        if rate is not None or currency is not None:
            if (not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6})?", str(rate))
                    or not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency)):
                raise ValueError("Invalid unit price or currency")
            rate = str(rate)
        out[role] = {"name": name.strip() if role == "other" else "", "entity_id": eid,
                     "unit": unit, "derived": derived, "rate": rate, "currency": currency}
    return out


def _catalog(source, registry, config, prefs, electric_ids):
    """Use Energy roles, HA classes and actual statistic metadata, never entity-name guesses."""
    electric = set(electric_ids)
    pinned, entries = {}, {}
    for row in (prefs or {}).get("energy_sources", []) or []:
        if not isinstance(row, dict):
            continue
        role, eid = row.get("type"), row.get("stat_energy_from")
        if role in ("water", "gas") and isinstance(eid, str) and eid:
            pinned.setdefault(eid, set()).add(role)
    saved = {c["entity_id"] for c in config.values() if c.get("entity_id")}
    priority, extras = [], []
    for row in registry:
        if not isinstance(row, dict):
            continue
        eid = row.get("entity_id")
        if not isinstance(eid, str) or not eid.startswith("sensor.") or eid in electric:
            continue
        cls = row.get("device_class") or row.get("original_device_class")
        if eid in saved or eid in pinned:
            entries[eid] = (row, cls)
            continue
        if cls in ("gas", "water", "sewage", "volume") or row.get("unit_of_measurement") in _VOLUME:
            if len(priority) >= 128:
                continue
            priority.append(eid)
        elif cls in ("energy", None, "") and len(extras) < 128:
            extras.append(eid)
        else:
            continue
        entries[eid] = (row, cls)
    required = saved | pinned.keys()
    requested = sorted(required | set((priority + extras)[:max(0, 128 - len(required))]))
    metadata = {}
    if requested and hasattr(source, "get_statistics_metadata"):
        try:
            metadata = source.get_statistics_metadata(requested)
        except _READ_ERRORS:
            metadata = {}  # Preserve assigned IDs as unavailable, never invent a unit.
    result = {}
    for eid in requested:
        row, cls = entries.get(eid, ({}, None))
        meta = metadata.get(eid) or {}
        stored = meta.get("statistics_unit_of_measurement", meta.get("unit_of_measurement"))
        raw = meta.get("display_unit_of_measurement", stored)
        unit = "m³" if raw in _VOLUME else "kWh" if raw in _ENERGY else None
        reserved = eid in saved or eid in pinned or cls in ("water", "gas", "sewage") or unit == "m³"
        issue = None
        if not reserved and unit is None:
            continue
        if row.get("disabled_by") or (not row and eid not in pinned) or not meta:
            issue = "unavailable"
        elif (unit is None or stored not in _SCALE or (stored in _VOLUME) != (raw in _VOLUME)
              or meta.get("unit_class") not in (None, "volume" if unit == "m³" else "energy")):
            issue = "unit"
        elif meta.get("has_sum") is not True or meta.get("statistic_id", eid) != eid:
            issue = "counter"
        elif cls not in (None, "", "energy", "gas", "water", "sewage", "volume"):
            issue = "conflict"
        roles = {"water", "gas", "sewage", "other"} if unit == "m³" else {"other", "gas"}
        if cls in ("water", "gas", "sewage"):
            roles &= {"water", "sewage"} if cls == "water" else {cls}
        elif unit == "kWh" and eid not in pinned:
            roles.discard("gas")
        if eid in pinned:
            roles &= pinned[eid] if len(pinned[eid]) == 1 else set()
        if not roles or eid in electric:
            issue = issue or "conflict"
        result[eid] = {
            "entity_id": eid, "name": str(row.get("name") or row.get("original_name") or eid)[:100],
            "roles": sorted(roles) if not issue else [], "unit": unit, "source_unit": raw, "issue": issue,
            "reserved": reserved, "provenance": "ha_energy_panel" if eid in pinned else "ha_entity_registry",
        }
    return result


def _account(item, source_role, meter, rows, slots, days, today, cutoff, zone):
    derived = item.get("derived", False)
    issue = meter.get("issue")
    if not issue and (item["unit"] != meter["unit"] or source_role not in meter["roles"]):
        issue = "conflict"
    account = {
        **item, "entity_id": meter["entity_id"], "source_unit": meter.get("source_unit"),
        "source_role": source_role, "provenance": "estimated" if derived else "measured",
        "issue": issue, "state": "unavailable" if issue == "unavailable" else "invalid",
        "periods": {}, "daily": [], "profile": [], "last_measurement": None,
    }
    if issue:
        return account
    if slots[0].minute:
        return {**account, "issue": "unaligned"}
    deltas, readings, drops = extract_hourly_deltas(rows, expected_starts=slots)
    last = max((ts for ts, val in readings.items() if val is not None), default=None)
    factor = _SCALE[meter["source_unit"]]
    valid = {ts: val * factor for ts, val in deltas.items() if val is not None}
    state = "unavailable" if not valid else (
        "stale" if cutoff.timestamp() - (max(valid) + 3600) >= 86400 else "fresh")
    if last is not None:
        account["last_measurement"] = (datetime.fromtimestamp(last, cutoff.tzinfo) + _HOUR).isoformat()
    account.update(state=state, counter_drops=drops)

    def period(hours):
        values = [valid[ts] for ts in hours if ts in valid]
        amount = round(fsum(values), 9) if hours and len(values) == len(hours) else None
        cost = None
        if amount is not None and item.get("rate") is not None:
            cost = float((Decimal(str(amount)) * Decimal(item["rate"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        return {"hours": len(hours), "valid_hours": len(values), "value": amount, "cost": cost}

    account["daily"] = [{"date": date.isoformat(), **period(hours)} for date, hours in days.items() if date < today]
    account["periods"] = {
        "today": period(days[today]), "yesterday": period(days[today - _DAY]),
        "week": period([ts for date, times in days.items() if today - 7 * _DAY <= date < today for ts in times]),
        "month": period([ts for date, times in days.items() if date >= today.replace(day=1) for ts in times]),
    }
    # Typical hour of day, learned only from earlier closed local days.
    by_hour = [[] for _ in range(24)]
    for slot in slots:
        local = slot.astimezone(zone)
        ts = int(slot.timestamp())
        if local.date() < today and ts in valid:
            by_hour[local.hour].append(valid[ts])
    account["profile"] = [{"hour": h, "count": len(v), "value": round(median(v), 9) if len(v) >= 7 else None}
                          for h, v in enumerate(by_hour)]
    return account


def build_media(source, entity_registry, config, now_utc, zone, energy_prefs=None, electric_ids=()):
    """Return mode-local results and an ephemeral candidate list. No implicit subscriptions."""
    config = config or {}
    cutoff = as_utc(now_utc).replace(minute=0, second=0, microsecond=0)
    today = cutoff.astimezone(zone).date()
    catalog = _catalog(source, entity_registry, config, energy_prefs, electric_ids)
    utilities = {}
    summary = {"cutoff": cutoff.isoformat(), "utilities": utilities}
    candidates = list(catalog.values())
    if not config:
        return summary, candidates
    start = local_day(today - 35 * _DAY, zone).start
    days = {today - n * _DAY: [] for n in range(35, -1, -1)}
    slots = [start + n * _HOUR for n in range((cutoff - start) // _HOUR)]
    for slot in slots:
        days[slot.astimezone(zone).date()].append(int(slot.timestamp()))
    ids = []
    for role, item in config.items():
        if item.get("derived"):
            continue
        meter = catalog[item["entity_id"]]
        if item["unit"] == meter["unit"] and role in meter["roles"]:
            ids.append(meter["entity_id"])
    rows = {}
    if ids:
        try:
            rows = source.get_hourly_statistics(ids, start - _HOUR, cutoff)
        except _READ_ERRORS:
            rows = {}  # A missed read must not disable unrelated electrical analysis.
    for role, item in config.items():
        source_role = "water" if item.get("derived") else role
        eid = config[source_role]["entity_id"]
        utilities[role] = _account(item, source_role, catalog[eid], rows.get(eid, ()),
                                   slots, days, today, cutoff, zone)
    return summary, candidates
