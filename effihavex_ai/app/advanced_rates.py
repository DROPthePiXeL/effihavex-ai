"""Local what-if pricing on a completed grid month. Never an active tariff.

Calendars use local wall time. Dynamic import and export use signed hourly
prices keyed by absolute instants. No fallback to a current HA state.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
import re

from ehx_core.temporal import as_utc
from .observations import PRICE_ID
from .supervisor_client import SupervisorApiError
from .tariff_engine import _q2

_ZERO = Decimal(0)
_HOUR = timedelta(hours=1)
_NUMBER = re.compile(r"[0-9]{1,9}(?:\.[0-9]{1,9})?")


def _amount(raw, limit=10000):
    if not isinstance(raw, str) or not _NUMBER.fullmatch(raw) or Decimal(raw) > limit:
        raise ValueError("Invalid scenario amount")
    return raw


def _series(text: str, unit: str) -> dict[int, Decimal]:
    """Local CSV: start (ISO 8601 with offset), price. Reject duplicate UTC slots."""
    if not isinstance(text, str) or not 1 <= len(text) <= 52000 or unit not in ("kWh", "MWh"):
        raise ValueError("Invalid hourly file")
    values = {}
    divisor = 1000 if unit == "MWh" else 1
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        stamp, _, raw = line.partition(";" if ";" in line else ",")
        if not values and stamp.strip().lower() in ("start", "timestamp") and raw.strip().lower() == "price":
            continue
        instant = as_utc(datetime.fromisoformat(stamp.strip()))
        ts = int(instant.timestamp())
        raw = raw.strip().replace(",", ".")
        if (instant.minute or instant.second or instant.microsecond or ts in values or len(values) >= 746
                or not _NUMBER.fullmatch(raw[1:] if raw.startswith("-") else raw)):
            raise ValueError("Duplicate or invalid price slot")
        values[ts] = Decimal(raw) / divisor
    if not values:
        raise ValueError("No price records")
    return values


def _price_source(value):
    if isinstance(value, dict):
        if value.get("type") == "ha" and set(value) == {"type", "entity_id"}:
            eid = value["entity_id"]
            if isinstance(eid, str) and eid.startswith("sensor.") and PRICE_ID.fullmatch(eid):
                return value
        if value.get("type") == "csv" and set(value) == {"type", "unit", "text"}:
            _series(value["text"], value["unit"])
            return value
    raise ValueError("Choose a historical price source")


def _zone_map(zones, key):
    table = {}
    for number, zone in enumerate(zones):
        ranges = zone.get(key)
        if not isinstance(ranges, str) or len(ranges) > 160:
            raise ValueError("Invalid hour ranges")
        if not ranges.strip():
            continue
        for segment in ranges.split(","):
            bounds = re.fullmatch(r"([0-9]{1,2})\s*[-–]\s*([0-9]{1,2})", segment.strip())
            if not bounds:
                raise ValueError("Expected start-end hour range")
            start, end = map(int, bounds.groups())
            if not 0 <= start < end <= 24:
                raise ValueError("Invalid hour boundary")
            for h in range(start, end):
                if h in table:
                    raise ValueError("Overlapping zones")
                table[h] = number
    if len(table) != 24:
        raise ValueError("Missing calendar hours")
    return table


def validate_advanced_rates(value: dict) -> dict:
    """Validate all active fields. Remove inapplicable fields before storage."""
    if not isinstance(value, dict) or set(value) - {
        "plan", "currency", "fixed_charge", "zones", "special_dates", "import_prices", "import_addon",
        "export_mode", "export_rate", "export_prices", "deposit",
    }:
        raise ValueError("Invalid scenario")
    plan, currency, export = value.get("plan"), value.get("currency"), value.get("export_mode")
    if (plan not in ("G13", "custom", "dynamic") or export not in ("none", "fixed", "rce")
            or not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency)):
        raise ValueError("Invalid profile or currency")
    result = {"plan": plan, "currency": currency, "fixed_charge": _amount(value.get("fixed_charge")),
              "export_mode": export}
    if plan == "dynamic":
        result.update(import_prices=_price_source(value.get("import_prices")),
                      import_addon=_amount(value.get("import_addon"), 100))
    else:
        zones = value.get("zones")
        if not isinstance(zones, list) or not 1 <= len(zones) <= 8 or (plan == "G13" and len(zones) != 3):
            raise ValueError("Invalid number of zones")
        names = set()
        for z in zones:
            if not isinstance(z, dict) or set(z) != {"name", "rate", "weekdays", "weekends"}:
                raise ValueError("Invalid zone")
            name = z["name"]
            if (not isinstance(name, str) or not name.strip() or len(name) > 48 or not name.isprintable()
                    or name.strip().casefold() in names):
                raise ValueError("Invalid zone name")
            names.add(name.strip().casefold())
            rate = z["rate"]
            if isinstance(rate, dict):
                if (set(rate) != {"entity_id"} or not isinstance(rate["entity_id"], str)
                        or not PRICE_ID.fullmatch(rate["entity_id"])):
                    raise ValueError("Invalid zone price reference")
            else:
                _amount(rate, 100)
        used = set(_zone_map(zones, "weekdays").values()) | set(_zone_map(zones, "weekends").values())
        if len(used) != len(zones):
            raise ValueError("Unused zone")
        special = value.get("special_dates", [])
        if not isinstance(special, list) or len(special) > 366:
            raise ValueError("Invalid special dates")
        for day in special:
            if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
                raise ValueError("Expected ISO calendar date")
        result.update(zones=zones, special_dates=sorted(set(special)))
    if export == "fixed":
        result["export_rate"] = _amount(value.get("export_rate"), 100)
    if export == "rce":
        result["export_prices"] = _price_source(value.get("export_prices"))
    deposit = value.get("deposit")
    if deposit is not None:
        if (export == "none" or not isinstance(deposit, dict)
                or set(deposit) != {"opening_credit", "coefficient"}):
            raise ValueError("Invalid deposit terms")
        result["deposit"] = {"opening_credit": _amount(deposit["opening_credit"], 100000000),
                             "coefficient": _amount(deposit["coefficient"], 10)}
    return result


def _factor(metadata, currency):
    if not isinstance(metadata, dict) or metadata.get("has_mean") is False:
        return None
    raw = (metadata.get("display_unit_of_measurement") or metadata.get("statistics_unit_of_measurement")
           or metadata.get("unit_of_measurement"))
    symbol, _, energy = "".join(str(raw).upper().split()).partition("/")
    if ({"GR": "PLN", "ZŁ": "PLN", "€": "EUR"}.get(symbol, symbol) != currency
            or energy not in ("KWH", "MWH")):
        return None
    return (100 if symbol == "GR" else 1) * (1000 if energy == "MWH" else 1)


def _read_means(rows, divisor):
    values = {}
    if not isinstance(rows, (list, tuple)):
        return values
    for row in rows:
        if not isinstance(row, dict):
            continue
        stamp, end, raw = row.get("start"), row.get("end"), row.get("mean")
        if not isinstance(stamp, (int, float)):
            continue
        if (stamp in values or end != stamp + 3600 or type(raw) not in (int, float)
                or not -1e9 <= raw <= 1e9):
            values[stamp] = None
        else:
            values[stamp] = Decimal(str(raw)) / divisor
    return values


def _hourly_prices(profile, source, slots, report):
    streams = {key: profile[key] for key in ("import_prices", "export_prices") if key in profile}
    ids = sorted({s["entity_id"] for s in streams.values() if s["type"] == "ha"})
    metadata, rows = {}, {}
    if ids and source and hasattr(source, "get_hourly_prices") and hasattr(source, "get_statistics_metadata"):
        try:
            metadata = source.get_statistics_metadata(ids)
            rows = source.get_hourly_prices(ids, slots[0], slots[-1] + _HOUR)
        except (SupervisorApiError, OSError, ValueError, RuntimeError):
            pass
    prices = {}
    for key, spec in streams.items():
        issue = None
        if spec["type"] == "ha":
            eid = spec["entity_id"]
            meta = metadata.get(eid) if isinstance(metadata, dict) else None
            factor = _factor(meta, profile["currency"])
            if not factor:
                issue = "price_unit" if meta else "price_unavailable"
                values = {}
            else:
                values = _read_means(rows.get(eid) if isinstance(rows, dict) else None, factor)
        else:
            values = _series(spec["text"], spec["unit"])
        missing = [s for s in slots if values.get(int(s.timestamp())) is None]
        report["coverage"][key] = {
            "type": spec["type"], "hours": len(slots) - len(missing),
            "first_missing": missing[0].isoformat() if missing else None,
        }
        if missing and not report["issue"]:
            report["issue"] = issue or "price_gap"
        prices[key] = values
    return prices


def simulate_rates(*, profile, source, slots, zone, amounts, has_export, issue, comparison, price_entities=()):
    """Separate what-if result. Fixed fees and dynamic add-ons cannot consume credit."""
    export = profile["export_mode"]
    result = {"plan": profile["plan"], "currency": profile["currency"], "simulation": True,
              "provenance": "calculated", "issue": issue, "coverage": {}, "zones": [],
              "total": None, "credit": None, "difference_vs_active": None}
    if issue:
        return result
    if has_export != (export != "none"):
        result["issue"] = "missing_export_meter" if not has_export else "missing_export_rate"
        return result
    zones = profile.get("zones", [])
    if zones:
        # A current quote applies to this named zone only. It never substitutes
        # for a missing hourly import price or a missing RCE export observation.
        result["has_current_prices"] = any(isinstance(z["rate"], dict) for z in zones)
        quotes = {p["entity_id"]: p for p in price_entities}
        rates = []
        for z in zones:
            rate = z["rate"]
            if isinstance(rate, dict):
                quote = quotes.get(rate["entity_id"], {})
                value = quote.get("value")
                if (quote.get("state") != "fresh" or quote.get("currency") != profile["currency"]
                        or quote.get("kind") != "rate"
                        or quote.get("unit", profile["currency"] + "/kWh") != profile["currency"] + "/kWh"
                        or type(value) not in (float, int) or not 0 <= value <= 100):
                    result.update(issue="entity_unavailable", unavailable_zone=z["name"])
                    return result
                rate = str(value)
            rates.append(Decimal(rate))
        weekdays = _zone_map(zones, "weekdays")
        weekends = _zone_map(zones, "weekends")
        special = set(profile["special_dates"])
        kwh = [_ZERO] * len(zones)
    prices = _hourly_prices(profile, source, slots, result)
    if result["issue"]:
        return result
    energy_cost = addon = market = positive_credit = _ZERO
    for slot, imp, exp in amounts:
        ts = int(slot.timestamp())
        if zones:
            wall = slot.astimezone(zone)
            schedule = weekends if wall.weekday() >= 5 or wall.date().isoformat() in special else weekdays
            index = schedule[wall.hour]
            kwh[index] += imp
            energy_cost += imp * rates[index]
        else:
            energy_cost += imp * prices["import_prices"][ts]
            addon += imp * Decimal(profile["import_addon"])
        if has_export:
            rate = prices["export_prices"][ts] if export == "rce" else Decimal(profile["export_rate"])
            market += exp * rate
            positive_credit += exp * max(rate, _ZERO)
    for i, z in enumerate(zones):
        result["zones"].append({"name": z["name"], "kwh": float(kwh[i]), "rate": float(rates[i]),
                                "cost": _q2(kwh[i] * rates[i])})
    credit = market
    if terms := profile.get("deposit"):
        # Explicit monthly pool scenario. Negative RCE hours earn no credit,
        # and the closing balance is not credited against this bill a second time.
        earned = positive_credit * Decimal(terms["coefficient"])
        available = Decimal(terms["opening_credit"]) + earned
        credit = min(max(energy_cost, _ZERO), available)
        result.update(credited_to_deposit=_q2(earned), closing_credit=_q2(available - credit))
    fixed = Decimal(profile["fixed_charge"])
    total = _q2(energy_cost + addon + fixed - credit)
    result.update(import_cost=_q2(energy_cost), addon_cost=_q2(addon), fixed=_q2(fixed),
                  export_value=_q2(market) if has_export else None,
                  credit=_q2(credit) if has_export else None, total=total)
    if profile["currency"] == comparison["currency"]:
        active = next((r for r in comparison["rows"] if r["plan"] == comparison["active"]), None)
        if active and active["total"] is not None:
            result["difference_vs_active"] = _q2(Decimal(str(total)) - Decimal(str(active["total"])))
    return result
