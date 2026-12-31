"""Short-lived, read-only price and weather observations from HA."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
import re

from .supervisor_client import SupervisorApiError

PRICE_ID = re.compile(r"(?:sensor|input_number|number)\.[a-z0-9_]{1,240}")
WEATHER_ID = re.compile(r"weather\.[a-z0-9_]{1,240}")
# A rate must have an explicit energy denominator. Helpers can also supply monthly fees.
_UNITS = re.compile(r"([A-Z]{3}|ZŁ|€|\$|GR)(?:/(KWH|MWH|MONTH|MO|MIES\.?|MIESIĄC))?")
_ERRORS = (SupervisorApiError, OSError, ValueError)


def price_reading(row: dict, now: datetime) -> dict | None:
    eid = row.get("entity_id")
    attrs = row.get("attributes")
    if not isinstance(eid, str) or not PRICE_ID.fullmatch(eid) or not isinstance(attrs, dict):
        return None
    unit = str(attrs.get("unit_of_measurement") or "").strip()
    match = _UNITS.fullmatch("".join(unit.upper().split()))
    if not match:
        return None
    code, denominator = match.groups()
    if code in ("$", "KWH", "MWH", "KVA", "VAR", "PPM", "LUX", "KWP"):
        return None
    currency = {"ZŁ": "PLN", "GR": "PLN", "€": "EUR"}.get(code, code)
    kind = "rate" if denominator in ("KWH", "MWH") else "fee"
    if not denominator and not (unit.isupper() or code in ("ZŁ", "€")):
        return None
    if not denominator and eid.startswith("sensor.") and attrs.get("device_class") != "monetary":
        return None
    raw = str(row.get("state", "")).strip()
    timestamp = row.get("last_reported") or row.get("last_updated") or row.get("last_changed")
    helper = eid.startswith(("input_number.", "number."))
    value, state, observed_at = None, "invalid", None
    try:
        if timestamp:
            stamp = datetime.fromisoformat(str(timestamp))
            if stamp.tzinfo is None:
                raise ValueError("Missing timezone")
            observed_at = stamp.astimezone(UTC).isoformat()
        if raw in ("unknown", "unavailable", ""):
            state = "unavailable"
        elif not re.fullmatch(r"[+]?\d{1,12}(?:[.,]\d{1,12})?", raw):
            state = "invalid"
        else:
            amount = Decimal(raw.replace(",", "."))
            if denominator == "MWH":
                amount /= 1000
            if code == "GR":
                amount /= 100
            if amount > (100 if kind == "rate" else 10000):
                raise ValueError("Out of range")
            if timestamp and stamp > now + timedelta(minutes=5):
                raise ValueError("Future price")
            if not helper and (not timestamp or now - stamp >= timedelta(hours=24)):
                state = "stale"
            else:
                value, state = float(amount), "fresh"
    except (ValueError, InvalidOperation, OverflowError):
        state = "invalid"
    return {"entity_id": eid, "name": str(attrs.get("friendly_name") or eid)[:100],
            "kind": kind, "currency": currency, "unit": currency + ("/kWh" if kind == "rate" else "/month"),
            "source_unit": unit, "state": state, "observed_at": observed_at,
            "value": value, "provenance": "configured" if helper else "measured"}


def read_context(source, now: datetime, weather_entity: str | None) -> tuple[list[dict], list[dict]]:
    """Discard unrelated states immediately. Optional reads cannot block the meter pipeline."""
    if not hasattr(source, "get_context_states"):
        return [], []
    try:
        rows = source.get_context_states()
    except _ERRORS:
        return [], []
    prices, weather = [], []
    for row in rows:
        if not isinstance(row, dict):
            continue
        eid = row.get("entity_id")
        if isinstance(eid, str) and WEATHER_ID.fullmatch(eid) and isinstance(row.get("attributes"), dict):
            weather.append({**row, "attributes": dict(row["attributes"])})
        elif price := price_reading(row, now):
            prices.append(price)
    del rows
    if weather_entity and hasattr(source, "get_weather_forecast"):
        selected = next((w for w in weather if w["entity_id"] == weather_entity), None)
        if selected:
            attrs = selected["attributes"]
            features = attrs.get("supported_features")
            for kind, flag in (("hourly", 2), ("daily", 1)):
                if isinstance(features, int) and not features & flag:
                    continue
                try:
                    forecast = source.get_weather_forecast(weather_entity, kind)
                except _ERRORS:
                    continue
                if forecast:
                    attrs.update(forecast=forecast, forecast_type=kind, forecast_received_at=now.isoformat())
                    break
    return sorted(prices, key=lambda x: (x["currency"], x["entity_id"])), weather
