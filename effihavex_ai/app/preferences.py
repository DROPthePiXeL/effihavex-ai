"""Local L0 preferences. No protocol commands or HA configuration writes."""
from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
import json
import re
from typing import Any

from .config import AddonConfig, VALID_TARIFF_PLANS
from .home import eligible, validate_home
from .store import MvpStore
from .advanced_rates import validate_advanced_rates
from .learning import validate_learning
from .media import validate_media
from .resources import validate_resources
from .observations import PRICE_ID, WEATHER_ID

RATES = {"flat_import_rate", "flat_export_rate", "off_peak_import_rate", "monthly_fixed_charge"}
TARIFF_KEYS = RATES | {"tariff_plan", "tariff_currency"}


def read_preference(store: MvpStore, mode: str, key: str) -> Any:
    return json.loads(store.get_setting(f"{mode}:{key}") or "null")


def validate_tariff(value: dict) -> dict:
    if set(value) != TARIFF_KEYS:
        raise ValueError("Incomplete tariff")
    plan, currency = value["tariff_plan"], value["tariff_currency"]
    if not isinstance(plan, str) or plan not in VALID_TARIFF_PLANS:
        raise ValueError("Unsupported plan")
    if not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency):
        raise ValueError("Invalid currency")
    rates = {}
    for key in RATES:
        amount = value[key]
        if key == "off_peak_import_rate" and plan in ("flat", "G11"):
            rates[key] = None
            continue
        if isinstance(amount, dict):
            eid = amount.get("entity_id")
            if set(amount) != {"entity_id"} or not isinstance(eid, str) or not PRICE_ID.fullmatch(eid):
                raise ValueError("Invalid price reference")
            rates[key] = {"entity_id": eid}
            continue
        if amount is None and key == "flat_export_rate":
            rates[key] = None
            continue
        if not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,6})?", str(amount)):
            raise ValueError("Invalid amount")
        limit = 10000 if key == "monthly_fixed_charge" else 100
        if Decimal(str(amount)) > limit:
            raise ValueError("Amount above limit")
        rates[key] = str(amount)
    return {**rates, "tariff_currency": currency, "tariff_plan": plan}


def resolve_tariff(config: AddonConfig, tariff: dict, export_selected: bool, entities: dict) -> tuple[AddonConfig, str | None]:
    fields = validate_tariff(tariff)
    issue = None
    for key in RATES:
        ref = fields[key]
        if isinstance(ref, dict):
            if key == "flat_export_rate" and not export_selected:
                fields[key] = "0"
                continue
            entry = entities.get(ref["entity_id"], {})
            expected = "fee" if key == "monthly_fixed_charge" else "rate"
            if (entry.get("state") != "fresh" or entry.get("currency") != fields["tariff_currency"]
                    or entry.get("kind") != expected or entry.get("value") is None):
                issue = "entity_unavailable"
                fields[key] = None
            else:
                fields[key] = entry["value"]
    if fields["flat_export_rate"] is None:
        if export_selected:
            issue = issue or "missing_export_rate"
        else:
            fields["flat_export_rate"] = "0"
    return replace(config, **fields, tariff_confirmed=issue is None), issue


def validate_meters(value: dict, latest: dict | None) -> dict:
    if set(value) != {"import", "export"} or not latest or value["import"] == value["export"]:
        raise ValueError("Invalid grid boundary")
    for role, eid in value.items():
        if role == "export" and eid is None:
            continue
        if not isinstance(eid, str) or not eid:
            raise ValueError("Invalid candidate")
        if "home_candidates" in latest:
            if not any(item["entity_id"] == eid and eligible(item, role) for item in latest["home_candidates"]):
                raise ValueError("Invalid candidate")
        elif not any(
            item["entity_id"] == eid and item["role"] == role and item["unit"] in ("Wh", "kWh")
            and not item["issue"] and not item["excluded_duplicate"]
            for item in latest["sources"] if item.get("provenance") != "ha_entity_registry"
        ):
            raise ValueError("Invalid candidate")
    return value


def read_tariffs(store: MvpStore, mode: str) -> dict:
    # Preserve pre-0.4 installations without a destructive migration.
    book = read_preference(store, mode, "tariffs") or {}
    active = read_preference(store, mode, "tariff")
    if active:
        book[active["tariff_plan"]] = active
    return book


def _edit_tariffs(store: MvpStore, mode: str, latest: dict | None, edit: dict | None) -> dict:
    active = read_preference(store, mode, "tariff")
    book = read_tariffs(store, mode)
    if edit is None:
        return {"tariff": None, "tariffs": None}
    if set(edit) == {"remove"}:
        key = edit["remove"]
        if not isinstance(key, str) or key not in book:
            raise ValueError("Missing tariff")
        if active and active["tariff_plan"] == key:
            if len(book) > 1:
                raise ValueError("Select another active tariff first")
            active = None
        del book[key]
    else:
        activate = edit.get("make_active", True)
        if type(activate) is not bool:
            raise ValueError("Invalid activation")
        tariff = validate_tariff({k: v for k, v in edit.items() if k != "make_active"})
        key = tariff["tariff_plan"]
        if latest and latest["primary_sources"].get("export") and tariff["flat_export_rate"] is None:
            raise ValueError("Export rate required")
        currency = tariff["tariff_currency"]
        if any(other["tariff_currency"] != currency for plan, other in book.items() if plan != key):
            raise ValueError("Plans must use one currency")
        catalog = {r["entity_id"]: r for r in (latest or {}).get("price_entities", [])}
        for field in RATES:
            ref = tariff[field]
            if not isinstance(ref, dict):
                continue
            existing = book.get(key, {})
            if existing.get(field) == ref and existing.get("tariff_currency") == currency:
                continue
            kind = "fee" if field == "monthly_fixed_charge" else "rate"
            entry = catalog.get(ref["entity_id"])
            if not entry or (entry["kind"], entry["currency"], entry["state"]) != (kind, currency, "fresh"):
                raise ValueError("Price entity missing or incompatible")
        book[key] = tariff
        if activate or active is None or active["tariff_plan"] == key:
            active = tariff
    return {"tariff": active, "tariffs": book or None}


def save_edit(store: MvpStore, mode: str, latest: dict | None, body: dict[str, Any]) -> None:
    if (len(body) != 2 or type(body.get("revision")) is not int or
            body["revision"] != store.settings_revision(mode)):
        raise ValueError("Unexpected or obsolete settings")
    key = next(k for k in body if k != "revision")
    value = body[key]
    updates = {key: value}
    if key in ("resources", "learning", "media", "advanced_rates"):
        if value is not None:
            if key == "media":
                updates[key] = validate_media(value, latest)
            else:
                validator = {"resources": validate_resources, "learning": validate_learning,
                             "advanced_rates": validate_advanced_rates}[key]
                updates[key] = validator(value)
    elif key == "weather_entity":
        if value is not None and (not isinstance(value, str) or not WEATHER_ID.fullmatch(value) or
                value not in {r["entity_id"] for r in ((latest or {}).get("outlook") or {}).get("weather", {}).get("options", [])}):
            raise ValueError("Unknown weather entity")
    elif key not in ("tariff", "home", "meters") or (value is not None and not isinstance(value, dict)):
        raise ValueError("Invalid preference")
    elif key == "tariff":
        updates = _edit_tariffs(store, mode, latest, value)
    elif key == "home":
        model = validate_home(value, latest) if value is not None else None
        updates["home"] = model
        updates["ac_sources"] = ac_sources(latest) if model and model.get("ac_boundary_confirmed") else None
    else:
        updates["meters"] = validate_meters(value, latest) if value is not None else None
        model = read_preference(store, mode, "home")
        if model and model.get("ac_boundary_confirmed"):
            updates.update(home={**model, "ac_boundary_confirmed": False}, ac_sources=None)
    store.update_settings({f"{mode}:{k}": json.dumps(v) if v is not None else None
                           for k, v in updates.items()}, mode)


def ac_sources(snapshot: dict | None) -> dict:
    """Bind the user's confirmation to grid selection and the independently detected AC meters."""
    snapshot = snapshot or {}
    primary = snapshot.get("primary_sources", {})
    return {"grid": [primary.get("import"), primary.get("export")],
            "discovered": sorted([s["role"], s["entity_id"]] for s in snapshot.get("sources", [])
                                 if s["role"] != "device" and s["provenance"] != "ha_entity_registry")}
