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

RATES = {"flat_import_rate", "flat_export_rate", "off_peak_import_rate", "monthly_fixed_charge"}
TARIFF_KEYS = RATES | {"tariff_plan", "tariff_currency"}


def read_preference(store: MvpStore, mode: str, key: str) -> dict | None:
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
        if amount is None and (key == "flat_export_rate" or
                               key == "off_peak_import_rate" and plan in ("flat", "G11")):
            rates[key] = None
            continue
        if not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,6})?", str(amount)):
            raise ValueError("Invalid amount")
        limit = 10000 if key == "monthly_fixed_charge" else 100
        if Decimal(str(amount)) > limit:
            raise ValueError("Amount above limit")
        rates[key] = str(amount)
    return {**rates, "tariff_currency": currency, "tariff_plan": plan}


def effective_tariff(config: AddonConfig, tariff: dict | None, export_selected: bool) -> AddonConfig:
    if tariff is None:
        return config
    fields = validate_tariff(tariff)
    if fields["flat_export_rate"] is None:
        if export_selected:
            return replace(config, tariff_confirmed=False)
        # No export intervals enter settlement for an import-only boundary.
        fields["flat_export_rate"] = "0"
    return replace(config, **fields, tariff_confirmed=True)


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


def save_edit(store: MvpStore, mode: str, latest: dict | None, body: dict[str, Any]) -> None:
    if (set(body) not in ({"meters", "revision"}, {"tariff", "revision"}, {"home", "revision"})
            or type(body["revision"]) is not int or body["revision"] != store.settings_revision(mode)):
        raise ValueError("Unexpected or obsolete settings")
    key = next(k for k in body if k != "revision")
    value = body[key]
    if value is not None:
        if not isinstance(value, dict):
            raise ValueError("Expected object")
        if key == "meters":
            value = validate_meters(value, latest)
        elif key == "home":
            value = validate_home(value, latest)
        else:
            value = validate_tariff(value)
            if latest and latest["primary_sources"].get("export") and value["flat_export_rate"] is None:
                raise ValueError("Export rate required")
    store.update_settings({f"{mode}:{key}": json.dumps(value) if value is not None else None}, mode)
