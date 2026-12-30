"""Rank read-only advisory candidates using Home Assistant sensor metadata."""

from decimal import Decimal
from itertools import chain
import re
from typing import Literal, TypedDict
from unicodedata import combining, normalize

from homeassistant.const import ATTR_DEVICE_CLASS, ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import State

from .ehx_core.device_profiles import BUILT_IN_PROFILES, suggest_telemetry_mappings
from .ehx_core.discovery import EntityMetadata, MappingConflict, SuggestedCapability, suggest_entity_mapping

_LIMIT_PER_ROLE = 5
_GRID_TERMS = {
    "grid", "siec", "sieci", "sieciowa", "sieciowy", "mains", "utility",
    "przylacze", "przylacza", "pcc",
}
_IMPORT_TERMS = {"import", "imported", "pobor", "pobierana", "pobrana"}
_METER_HINTS = {"meter", "licznik", "dtsu666", "chint", "shelly", "dom", "zuzycie", "deye"}
_EXPORT_TERMS = {"export", "exported", "oddawanie", "oddawana", "oddana"}
_BATTERY_TERMS = {
    "battery", "bateria", "baterii", "akumulator", "akumulatora",
    "storage", "magazyn", "magazynu", "bms", "felicity", "pylontech", "byd",
    "pack", "bat",
}
_SOC_TERMS = {"soc", "poziom", "naladowania", "charge"}
_REASONS = {
    "grid_power": "signed_power_candidate",
    "grid_import": "import_power_candidate",
    "grid_export": "export_power_candidate",
    "battery_power": "battery_power_candidate",
    "battery_soc": "battery_soc_candidate",
}


class AdvisoryCandidate(TypedDict):
    entity_id: str
    name: str
    unit: str
    reason: str
    confidence: Literal["low", "medium"]


class ProfileHint(TypedDict):
    profile_id: str
    vendor: str
    model: str
    category: str
    compatibility: str
    entity_ids: list[str]
    installed_confirmed: bool


class AdvisoryDiscovery(TypedDict):
    schema_version: Literal[1]
    roles: dict[str, list[AdvisoryCandidate]]
    profile_hints: list[ProfileHint]


def _role(state: State, capability: SuggestedCapability) -> str | None:
    # Labels provide hints about scope, but do not prove wiring, polarity or topology.
    label = normalize("NFKD", f"{state.entity_id.partition('.')[2]} {state.name[:256]}".casefold())
    label = "".join(character for character in label if not combining(character))
    tokens = re.findall(r"[a-z0-9]+", label.replace("ł", "l"))
    terms = set(tokens)
    phrase = f" {' '.join(tokens)} "
    grid = bool(terms & _GRID_TERMS)
    battery = bool(terms & _BATTERY_TERMS)
    incoming = bool(terms & _IMPORT_TERMS)
    outgoing = bool(terms & _EXPORT_TERMS) or " feed in " in phrase
    # A vendor or generic meter label alone says nothing about the measurement boundary.
    grid = grid or bool(terms & _METER_HINTS and (incoming or outgoing))
    device_class = state.attributes.get(ATTR_DEVICE_CLASS)
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    soc = (
        "soc" in terms
        or " state of charge " in phrase
        or (device_class == "battery" and unit == "%" and bool(terms & {"bms", "storage", "magazyn"}))
        or (battery and bool(terms & _SOC_TERMS) and unit == "%")
    )
    if capability is SuggestedCapability.BATTERY_LEVEL and soc and not grid:
        return "battery_soc"
    if capability is not SuggestedCapability.POWER or soc or (grid and battery) or (incoming and outgoing):
        return None
    if grid:
        return "grid_import" if incoming else "grid_export" if outgoing else "grid_power"
    if battery and not (incoming or outgoing):
        return "battery_power"
    return None


def discover_advisory_roles(power: list[State], percent: list[State]) -> AdvisoryDiscovery:
    """Suggest roles only from the bounded, unit-compatible manual candidates."""
    roles: dict[str, list[AdvisoryCandidate]] = {role: [] for role in _REASONS}
    for state in chain(power, percent):
        unit = state.attributes[ATTR_UNIT_OF_MEASUREMENT]
        device_class = state.attributes.get(ATTR_DEVICE_CLASS)
        candidate = suggest_entity_mapping(EntityMetadata(
            state.entity_id, unit=unit, device_class=device_class if isinstance(device_class, str) else None,
        ))
        if candidate is None:
            if unit != "%" or device_class is not None:
                continue
            capability = SuggestedCapability.BATTERY_LEVEL
        elif {MappingConflict.UNIT_MISMATCH, MappingConflict.UNKNOWN_DEVICE_CLASS}.intersection(candidate.conflicts):
            continue
        else:
            capability = candidate.capability
        role = _role(state, capability)
        if role is not None:
            roles[role].append({
                "entity_id": state.entity_id, "name": state.name[:256], "unit": unit,
                "reason": _REASONS[role],
                "confidence": "medium" if candidate and candidate.confidence >= Decimal("0.90") else "low",
            })
    for role, candidates in roles.items():
        candidates.sort(key=lambda item: (item["confidence"] != "medium", item["entity_id"]))
        roles[role] = candidates[:_LIMIT_PER_ROLE]
    vendor_matches: dict[str, list[str]] = {
        "deye_sun_8k_sg04lp3_eu": [],
        "felicity_fla48314_eu": [],
        "chint_dtsu666": [],
        "generic_ha_inverter": [],
    }
    for state in chain(power, percent):
        haystack = f"{state.entity_id} {state.name[:256]}".casefold()
        if "deye" in haystack or "sun-8k" in haystack or "sg04lp3" in haystack:
            vendor_matches["deye_sun_8k_sg04lp3_eu"].append(state.entity_id)
        elif "felicity" in haystack or "fla48314" in haystack:
            vendor_matches["felicity_fla48314_eu"].append(state.entity_id)
        elif "dtsu666" in haystack or "chint" in haystack:
            vendor_matches["chint_dtsu666"].append(state.entity_id)
        elif (
            any(tok in haystack for tok in ("solar_production", "pv_power", "pv_generation", "inverter", "falownik", "solar"))
            and str(state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) or "") in ("W", "kW")
            and not any(bad in haystack for bad in ("grid", "siec", "load", "consumption", "zuzycie", "dom", "house", "battery", "bms"))
        ):
            vendor_matches["generic_ha_inverter"].append(state.entity_id)
    hints: list[ProfileHint] = []
    for pid, matched_ids in vendor_matches.items():
        if not matched_ids:
            continue
        prof = BUILT_IN_PROFILES[pid]
        hints.append({
            "profile_id": prof.profile_id,
            "vendor": prof.vendor,
            "model": prof.model,
            "category": prof.category.value,
            "compatibility": prof.compatibility.value,
            "entity_ids": sorted(set(matched_ids))[:12],
            "installed_confirmed": False,
        })
    candidates_meta = [
        {
            "entity_id": state.entity_id,
            "name": state.name[:128],
            "unit": str(state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) or ""),
            "device_class": str(state.attributes.get(ATTR_DEVICE_CLASS) or ""),
        }
        for state in chain(power, percent)
    ]
    telemetry_suggestions = suggest_telemetry_mappings(candidates_meta)
    return {
        "schema_version": 1,
        "roles": roles,
        "profile_hints": hints,
        "telemetry_suggestions": telemetry_suggestions,
    }
