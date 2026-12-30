"""Pure stdlib unified building discovery engine (Batch B, Scenarios A-L).

Classifies HA floors, areas, devices, and entities (including standalone/virtual
entities with no Device Registry entry or no assigned room) using deterministic
metadata-first rules, explains every match, flags ambiguity, suggests typed
building relationships, and merges incrementally without overwriting user
confirmations or creating duplicates.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from hashlib import sha256
import re
from typing import Any

from .building_model import (
    BuildingDevice,
    BuildingRelationship,
    ConfigScope,
    DataState,
    EvidenceKind,
    FloorRecord,
    InstallationCategory,
    RelationType,
    RelationshipMedium,
    RoomRecord,
    UniversalBuildingModel,
)

_ID_SANITIZE = re.compile(r"[^A-Za-z0-9._-]+")
_MAX_CANDIDATES_PER_CATEGORY = 64
_OUTDOOR_HINTS = ("outdoor", "outside", "exterior", "zewn", "ogrod", "garden", "balkon", "pogoda", "weather", "ambient")
_PV_STRONG_HINTS = ("pv", "solar_production", "solar_power", "pv_power", "pv_generation", "inverter", "falownik", "microinverter", "mppt", "string_")
_LOAD_OR_GRID_EXCLUDE = ("grid", "siec", "consumption", "zuzycie", "load", "obciazenie", "house_power", "home_power", "dom_moc", "dtsu666", "chint")
_BATTERY_HINTS = ("battery", "bateria", "akumulator", "bms", "storage", "magazyn", "felicity", "pylontech", "byd", "lifepo", "lfp")
_WATER_HINTS = ("water", "woda", "wody", "wodomierz", "dhw", "cwu", "ciepla_woda", "hot_water", "boiler_temp", "zasobnik")
_GAS_HINTS = ("gas", "gaz", "gazomierz", "kociol", "boiler", "piec", "pellet", "biomass", "oil_tank", "olej")
_VENT_HINTS = ("ventilation", "rekuperator", "rekuperacja", "hrv", "erv", "wentylacja", "fan", "nawiew", "wywiew")
_EV_HINTS = ("ev_charger", "wallbox", "ladowarka", "charger_power", "vehicle_soc", "samochod", "tesla", "evcc")
_FLEX_HINTS = ("dishwasher", "zmywarka", "washing", "pralka", "dryer", "suszarka", "oven", "piekarnik", "pool", "pompa_basen")
_GRID_HINTS = ("grid", "siec", "mains", "utility", "dtsu666", "chint", "shelly", "licznik", "meter", "import", "export", "pobor", "oddawanie", "przylacze")


def _safe_id(prefix: str, raw: str) -> str:
    cleaned = _ID_SANITIZE.sub("_", raw).strip("_.-")[:48]
    if not cleaned:
        cleaned = sha256(raw.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{cleaned}"[:64]


@dataclass(frozen=True, slots=True)
class DiscoveredFloor:
    ha_floor_id: str
    name: str
    level: int = 0


@dataclass(frozen=True, slots=True)
class DiscoveredRoom:
    ha_area_id: str
    name: str
    ha_floor_id: str | None = None


@dataclass(frozen=True, slots=True)
class DiscoveredHaDevice:
    ha_device_id: str
    name: str
    manufacturer: str | None = None
    model: str | None = None
    ha_area_id: str | None = None


@dataclass(frozen=True, slots=True)
class DiscoveredEntitySnapshot:
    entity_id: str
    domain: str
    name: str
    state: str | None = None
    unit: str = ""
    device_class: str = ""
    state_class: str = ""
    entity_category: str = ""
    manufacturer: str | None = None
    model: str | None = None
    ha_device_id: str | None = None
    ha_area_id: str | None = None
    supported_features: int = 0
    attributes: dict[str, Any] = field(default_factory=dict)
    is_virtual_or_unregistered: bool = False
    freshness_seconds: float | None = None
    stale_after_seconds: float = 300.0
    disabled: bool = False


def _infer_data_state(ent: DiscoveredEntitySnapshot) -> DataState:
    raw = (ent.state or "").strip().lower()
    if raw in ("", "unknown", "unavailable", "none"):
        return DataState.UNAVAILABLE
    if ent.freshness_seconds is not None and ent.freshness_seconds > ent.stale_after_seconds:
        return DataState.STALE
    try:
        val = float(raw)
    except ValueError:
        return DataState.VALID_MEASUREMENT
    if val != val or val in (float("inf"), float("-inf")):
        return DataState.UNAVAILABLE
    return DataState.VALID_MEASURED_ZERO if val == 0.0 else DataState.VALID_MEASUREMENT


def _role_for_entity(ent: DiscoveredEntitySnapshot, category: InstallationCategory) -> str:
    dclass = ent.device_class.lower()
    unit = ent.unit.strip()
    text = f"{ent.entity_id} {ent.name}".casefold()
    if category is InstallationCategory.COMFORT_ROOM:
        if dclass == "temperature" or unit in ("°C", "C"):
            return "temperature"
        if dclass == "humidity" or unit in ("%", "%RH"):
            return "humidity"
        if dclass in ("carbon_dioxide", "co2") or unit == "ppm":
            return "co2"
        if dclass in ("pm25", "pm10", "aqi", "volatile_organic_compounds") or unit == "µg/m³":
            return "air_quality"
        if dclass in ("occupancy", "presence"):
            return "occupancy"
        if dclass == "illuminance" or unit == "lx":
            return "illuminance"
    if category is InstallationCategory.WATER_METER:
        if unit in ("L/min", "m³/h"):
            return "flow_l_per_min"
        if dclass == "temperature" or unit in ("°C", "C"):
            return "dhw_temperature"
        if unit in ("m³", "L") or dclass == "water":
            return "volume_m3"
    if category is InstallationCategory.GAS_METER:
        if unit in ("m³", "L") or dclass == "gas":
            return "volume_m3"
        if unit in ("kWh", "Wh"):
            return "energy_kwh"
    if category is InstallationCategory.BATTERY_STORAGE:
        if dclass == "battery" and unit == "%":
            return "soc_pct"
        if "soh" in text and unit == "%":
            return "bms_soh_pct"
        if dclass == "voltage" or unit == "V":
            return "voltage_v"
        if dclass == "current" or unit == "A":
            return "current_a"
        if dclass == "temperature" or unit in ("°C", "C"):
            return "temperature_c"
        if unit in ("W", "kW"):
            return "battery_power"
    if category is InstallationCategory.PV_INVERTER:
        if unit in ("W", "kW"):
            return "pv_power"
        if unit in ("kWh", "Wh"):
            return "pv_energy"
    if category is InstallationCategory.ELECTRICITY_METER:
        if unit in ("W", "kW"):
            if "import" in text or "pobor" in text:
                return "grid_import"
            if "export" in text or "oddawanie" in text:
                return "grid_export"
            return "grid_power"
        if unit in ("kWh", "Wh"):
            return "energy_kwh"
    if category is InstallationCategory.LIGHTING_ZONE:
        return "illuminance" if unit == "lx" else "light_state"
    if category is InstallationCategory.VENTILATION:
        return "co2" if unit == "ppm" else "humidity" if unit in ("%", "%RH") else "fan_state"
    if category is InstallationCategory.HEAT_PUMP_HVAC:
        if ent.domain == "climate":
            return "climate"
        if ent.domain == "water_heater":
            return "dhw_heater"
        if dclass == "temperature" or unit in ("°C", "C"):
            return "temperature"
        if unit in ("W", "kW"):
            return "power_kw"
    if category is InstallationCategory.EV_CHARGER:
        if unit in ("W", "kW"):
            return "charger_power"
        if unit == "%":
            return "vehicle_soc"
    if unit in ("W", "kW"):
        return "power_kw"
    if unit in ("kWh", "Wh"):
        return "energy_kwh"
    return ent.domain


def classify_entity(ent: DiscoveredEntitySnapshot) -> tuple[InstallationCategory | None, float, list[str], list[str]]:
    """Deterministic metadata-first classifier. Returns (category, confidence, evidence, alternatives)."""
    if ent.disabled or ent.entity_category == "diagnostic":
        # Allow diagnostic sensors only for explicit battery/meter metrics.
        if ent.device_class.lower() not in ("battery", "voltage", "current", "power", "energy", "temperature"):
            return None, 0.0, [], []
    domain = ent.domain
    dclass = ent.device_class.lower()
    unit = ent.unit.strip()
    text = f"{ent.entity_id} {ent.name} {ent.manufacturer or ''} {ent.model or ''}".casefold()
    evidence: list[str] = []
    alternatives: list[str] = []

    if dclass:
        evidence.append(f"device_class={dclass}")
    if unit:
        evidence.append(f"unit={unit}")
    if ent.manufacturer or ent.model:
        evidence.append(f"device={(ent.manufacturer or '')} {(ent.model or '')}".strip())
    if ent.is_virtual_or_unregistered:
        evidence.append("virtual_or_unregistered_state")

    if domain == "weather":
        return None, 0.0, evidence, []  # Handled separately as outdoor temperature candidate.
    if domain == "water_heater":
        return InstallationCategory.HEAT_PUMP_HVAC, 0.90, [*evidence, "domain=water_heater"], ["water_meter"]
    if domain == "climate":
        return InstallationCategory.HEAT_PUMP_HVAC, 0.92, [*evidence, "domain=climate"], []
    if domain == "light":
        return InstallationCategory.LIGHTING_ZONE, 0.90, [*evidence, "domain=light"], []

    # Ventilation / HRV
    if domain == "fan" or any(h in text for h in _VENT_HINTS):
        return InstallationCategory.VENTILATION, 0.80 if domain == "fan" else 0.72, [*evidence, "ventilation_metadata"], ["comfort_room"]

    # EV Charger (explicit metadata/keywords only)
    if any(h in text for h in _EV_HINTS) and (unit in ("W", "kW", "kWh", "A", "%") or domain in ("sensor", "switch", "number")):
        return InstallationCategory.EV_CHARGER, 0.78, [*evidence, "ev_charger_signal"], ["flexible_appliance"]

    # Water / DHW
    if dclass == "water" or unit in ("L/min", "m³/h"):
        return InstallationCategory.WATER_METER, 0.92, [*evidence, "water_device_class_or_flow_unit"], []
    if any(h in text for h in _WATER_HINTS) and (unit in ("m³", "L", "°C", "C") or dclass in ("volume", "temperature")):
        return InstallationCategory.WATER_METER, 0.75, [*evidence, "water_or_dhw_unit_match"], ["heat_pump_hvac"]

    # Gas / Fuels
    if dclass == "gas":
        return InstallationCategory.GAS_METER, 0.92, [*evidence, "device_class=gas"], []
    if any(h in text for h in _GAS_HINTS) and (unit in ("m³", "L", "kWh", "Wh") or dclass in ("energy", "volume")):
        cat = InstallationCategory.GAS_BOILER if any(b in text for b in ("boiler", "kociol", "piec")) else InstallationCategory.GAS_METER
        return cat, 0.72, [*evidence, "gas_or_fuel_match"], ["heat_pump_hvac"]

    # Battery storage (requires battery metadata or explicit storage term + compatible unit)
    if dclass == "battery" and unit == "%":
        return InstallationCategory.BATTERY_STORAGE, 0.90, [*evidence, "battery_soc_class"], []
    if any(h in text for h in _BATTERY_HINTS) and (dclass in ("battery", "power", "voltage", "current", "temperature", "energy_storage") or unit in ("%", "V", "A", "W", "kW", "kWh", "°C", "C")):
        return InstallationCategory.BATTERY_STORAGE, 0.78, [*evidence, "battery_metadata_match"], ["electricity_meter"]

    # Indoor comfort & air quality (exclude outdoor/battery/CPU temps)
    if dclass in ("humidity", "carbon_dioxide", "co2", "pm25", "pm10", "aqi", "volatile_organic_compounds") or unit in ("ppm", "µg/m³", "%RH"):
        return InstallationCategory.COMFORT_ROOM, 0.88, [*evidence, "indoor_air_quality_class"], []
    if dclass == "illuminance" or unit == "lx":
        return InstallationCategory.COMFORT_ROOM, 0.80, [*evidence, "illuminance_sensor"], ["lighting_zone"]
    if dclass in ("occupancy", "presence"):
        return InstallationCategory.COMFORT_ROOM, 0.82, [*evidence, "occupancy_sensor"], ["lighting_zone"]
    if dclass == "temperature" and unit in ("°C", "C") and not any(x in text for x in (*_OUTDOOR_HINTS, "battery", "bms", "cpu", "inverter", "falownik", "chip", "gpu")):
        return InstallationCategory.COMFORT_ROOM, 0.80, [*evidence, "indoor_temperature_sensor"], []

    # PV Inverter — STRICT: never classify a generic power sensor as an inverter!
    if unit in ("W", "kW", "Wh", "kWh") and dclass in ("power", "energy", ""):
        has_pv = any(h in text for h in _PV_STRONG_HINTS)
        has_load_or_grid = any(h in text for h in _LOAD_OR_GRID_EXCLUDE)
        if has_pv and not has_load_or_grid:
            conf = 0.86 if dclass in ("power", "energy") else 0.70
            return InstallationCategory.PV_INVERTER, conf, [*evidence, "pv_generation_metadata"], ["electricity_meter"]

    # Electricity meters (grid / circuit / generic power sensor)
    if unit in ("W", "kW", "Wh", "kWh") and dclass in ("power", "energy", ""):
        if any(h in text for h in _FLEX_HINTS):
            return InstallationCategory.FLEXIBLE_APPLIANCE, 0.74, [*evidence, "appliance_load_sensor"], ["electricity_meter"]
        if any(h in text for h in _GRID_HINTS):
            return InstallationCategory.ELECTRICITY_METER, 0.84, [*evidence, "grid_or_meter_metadata"], ["generic_device"]
        return InstallationCategory.ELECTRICITY_METER, 0.55, [*evidence, "generic_power_or_energy_sensor"], ["generic_device", "flexible_appliance"]

    # Switchable household appliances (explicit names only)
    if domain == "switch" and any(h in text for h in _FLEX_HINTS):
        return InstallationCategory.FLEXIBLE_APPLIANCE, 0.70, [*evidence, "switchable_appliance"], ["generic_device"]

    return None, 0.0, evidence, []


def _unknown_params_for(category: InstallationCategory) -> list[str]:
    return {
        InstallationCategory.PV_INVERTER: ["dc_capacity_kwp", "ac_limit_kw", "orientation_deg", "tilt_deg"],
        InstallationCategory.BATTERY_STORAGE: ["capacity_configured", "chemistry", "coupling_type"],
        InstallationCategory.HEAT_PUMP_HVAC: ["capacity_rated", "tank_volume_l"],
        InstallationCategory.GAS_BOILER: ["capacity_rated"],
        InstallationCategory.GAS_METER: ["conversion_factor_kwh_per_m3"],
        InstallationCategory.ELECTRICITY_METER: ["phase_config"],
        InstallationCategory.EV_CHARGER: ["ac_limit_kw"],
    }.get(category, [])


def _device_capabilities_for(category: InstallationCategory, entities: list[DiscoveredEntitySnapshot]) -> tuple[str, ...]:
    caps = ["measure"]
    if category is InstallationCategory.FLEXIBLE_APPLIANCE:
        caps.append("flexible_load")
    if category is InstallationCategory.BATTERY_STORAGE:
        caps.append("store")
    if category is InstallationCategory.PV_INVERTER:
        caps.append("generate")
    if category in (InstallationCategory.HEAT_PUMP_HVAC, InstallationCategory.GAS_BOILER):
        caps.append("thermal")
    if any(e.domain in ("switch", "climate", "water_heater", "light", "fan", "number") for e in entities):
        caps.append("controllable_metadata_read_only")
    return tuple(caps)


def run_building_discovery(
    floors: list[DiscoveredFloor],
    rooms: list[DiscoveredRoom],
    ha_devices: list[DiscoveredHaDevice],
    entities: list[DiscoveredEntitySnapshot],
    *,
    building_id: str = "home",
    energy_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Produce deterministic, explainable discovery candidates and suggested relationships."""
    floor_records = [
        {"floor_id": _safe_id("fl", f.ha_floor_id), "ha_floor_id": f.ha_floor_id, "name": f.name, "level": f.level}
        for f in floors
    ]
    ha_floor_to_id = {f["ha_floor_id"]: f["floor_id"] for f in floor_records}
    room_records = [
        {
            "room_id": _safe_id("rm", r.ha_area_id),
            "ha_area_id": r.ha_area_id,
            "name": r.name,
            "floor_id": ha_floor_to_id.get(r.ha_floor_id) if r.ha_floor_id else None,
        }
        for r in rooms
    ]
    ha_area_to_room = {r["ha_area_id"]: r["room_id"] for r in room_records}
    ha_dev_map = {d.ha_device_id: d for d in ha_devices}

    outdoor_candidates: list[dict[str, Any]] = []
    grouped_entities: dict[str, tuple[InstallationCategory, list[tuple[DiscoveredEntitySnapshot, float, list[str], list[str]]]]] = {}
    standalone_count = 0

    for ent in entities:
        if ent.disabled:
            continue
        haystack = f"{ent.entity_id} {ent.name}".casefold()
        if ent.domain == "weather":
            temp = ent.attributes.get("temperature")
            outdoor_candidates.append({
                "entity_id": ent.entity_id,
                "name": ent.name[:100],
                "value": temp if isinstance(temp, (int, float)) else None,
                "unit": str(ent.attributes.get("temperature_unit") or "°C"),
                "confidence": 0.92 if isinstance(temp, (int, float)) else 0.70,
                "reason": "weather_entity_temperature",
                "data_state": _infer_data_state(ent).value,
            })
            continue
        if ent.device_class.lower() == "temperature" and ent.unit.strip() in ("°C", "C") and any(h in haystack for h in _OUTDOOR_HINTS):
            outdoor_candidates.append({
                "entity_id": ent.entity_id,
                "name": ent.name[:100],
                "value": float(ent.state) if _infer_data_state(ent) in (DataState.VALID_MEASUREMENT, DataState.VALID_MEASURED_ZERO) else None,
                "unit": ent.unit,
                "confidence": 0.80,
                "reason": "outdoor_temperature_sensor",
                "data_state": _infer_data_state(ent).value,
            })
            continue

        cat, conf, ev, alts = classify_entity(ent)
        if cat is None:
            continue
        if ent.ha_device_id is None:
            standalone_count += 1
        group_key = f"dev:{ent.ha_device_id}:{cat.value}" if ent.ha_device_id else f"ent:{ent.entity_id}"
        if group_key not in grouped_entities:
            grouped_entities[group_key] = (cat, [])
        grouped_entities[group_key][1].append((ent, conf, ev, alts))

    discovered_devices: list[dict[str, Any]] = []
    installations_by_cat: dict[str, list[dict[str, Any]]] = {}

    for group_key, (cat, items) in sorted(grouped_entities.items()):
        ents = [i[0] for i in items]
        first = ents[0]
        ha_dev = ha_dev_map.get(first.ha_device_id) if first.ha_device_id else None
        area_id = first.ha_area_id or (ha_dev.ha_area_id if ha_dev else None)
        room_id = ha_area_to_room.get(area_id) if area_id else None
        dev_id = _safe_id(cat.value[:8], first.ha_device_id or first.entity_id)
        max_conf = round(max(i[1] for i in items), 2)
        all_ev = sorted({e for _, _, evs, _ in items for e in evs})
        all_alts = sorted({a for _, _, _, alts in items for a in alts})

        bindings: dict[str, str] = {}
        entity_details: list[dict[str, Any]] = []
        for ent, conf, ev, _ in items:
            role = _role_for_entity(ent, cat)
            if role not in bindings:
                bindings[role] = ent.entity_id
            entity_details.append({
                "entity_id": ent.entity_id,
                "role": role,
                "name": ent.name[:100],
                "unit": ent.unit,
                "state": ent.state,
                "data_state": _infer_data_state(ent).value,
                "confidence": conf,
                "evidence": ev,
                "freshness_seconds": ent.freshness_seconds,
            })

        avail = any(d["data_state"] in (DataState.VALID_MEASUREMENT.value, DataState.VALID_MEASURED_ZERO.value) for d in entity_details)
        record = {
            "device_id": dev_id,
            "name": (ha_dev.name if ha_dev else first.name)[:100],
            "category": cat.value,
            "room_id": room_id,
            "ha_device_id": first.ha_device_id,
            "manufacturer": ha_dev.manufacturer if ha_dev else first.manufacturer,
            "model": ha_dev.model if ha_dev else first.model,
            "entity_bindings": bindings,
            "entities": entity_details,
            "capabilities": list(_device_capabilities_for(cat, ents)),
            "confidence": max_conf,
            "confirmed": False,
            "confirmation_required": True,
            "preselected": max_conf >= 0.85,
            "scope": ConfigScope.AUTO_DISCOVERED.value,
            "evidence": all_ev,
            "alternatives": all_alts,
            "unknown_parameters": _unknown_params_for(cat),
            "data_available": avail,
            "data_state": DataState.VALID_MEASUREMENT.value if avail else DataState.UNAVAILABLE.value,
            "is_virtual_or_standalone": first.ha_device_id is None,
            "ambiguous": False,
            "verification_status": "unverified",
        }
        discovered_devices.append(record)
        installations_by_cat.setdefault(cat.value, []).append(record)

    # Mark ambiguity only where multiple devices compete for single-slot primary meters.
    ambiguous_count = 0
    installations: list[dict[str, Any]] = []
    for cat_val, devs in sorted(installations_by_cat.items()):
        trimmed = devs[:_MAX_CANDIDATES_PER_CATEGORY]
        ambiguous = cat_val in ("electricity_meter", "water_meter", "gas_meter") and len(trimmed) > 1
        if ambiguous:
            ambiguous_count += len(trimmed)
        for d in trimmed:
            d["ambiguous"] = ambiguous
            if ambiguous:
                d["preselected"] = False
        installations.append({
            "category": cat_val,
            "count": len(devs),
            "ambiguous": ambiguous,
            "candidates": [
                {
                    "entity_id": (d["entities"][0]["entity_id"] if d["entities"] else d["device_id"]),
                    "device_id": d["device_id"],
                    "domain": (d["entities"][0]["entity_id"].partition(".")[0] if d["entities"] else "sensor"),
                    "name": d["name"],
                    "unit": (d["entities"][0]["unit"] if d["entities"] else ""),
                    "data_available": d["data_available"],
                    "data_state": d["data_state"],
                    "confidence": d["confidence"],
                    "evidence": d["evidence"],
                    "alternatives": d["alternatives"],
                    "unknown_parameters": d["unknown_parameters"],
                    "ambiguous": ambiguous,
                    "ha_device_id": d["ha_device_id"],
                    "room_id": d["room_id"],
                }
                for d in trimmed
            ],
        })

    # Suggest typed semantic relationships (never marked confirmed automatically).
    suggested_rels: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()

    def _suggest_rel(src: str, dst: str, rel: RelationType, medium: RelationshipMedium, conf: float, reason: str) -> None:
        if src == dst or (src, dst, rel.value) in seen_edges:
            return
        seen_edges.add((src, dst, rel.value))
        rid = _safe_id("rel", f"{src}_{rel.value}_{dst}")
        suggested_rels.append({
            "rel_id": rid,
            "source_id": src,
            "target_id": dst,
            "relation": rel.value,
            "medium": medium.value,
            "evidence": EvidenceKind.INFERRED.value,
            "confidence": round(conf, 2),
            "confirmed": False,
            "reason": reason[:200],
        })

    pv_ids = [d["device_id"] for d in discovered_devices if d["category"] == InstallationCategory.PV_INVERTER.value]
    hp_ids = [d["device_id"] for d in discovered_devices if d["category"] == InstallationCategory.HEAT_PUMP_HVAC.value]

    for d in discovered_devices:
        did = d["device_id"]
        cat = d["category"]
        if d["room_id"]:
            _suggest_rel(did, d["room_id"], RelationType.LOCATED_IN, RelationshipMedium.DATA, 0.90, "Home Assistant area assignment")
        if cat == InstallationCategory.ELECTRICITY_METER.value:
            _suggest_rel(did, building_id, RelationType.SUPPLIES_ELECTRICITY, RelationshipMedium.ELECTRICITY, d["confidence"], "Primary electricity meter candidate")
        elif cat == InstallationCategory.PV_INVERTER.value:
            _suggest_rel(did, building_id, RelationType.SUPPLIES_ELECTRICITY, RelationshipMedium.ELECTRICITY, d["confidence"], "PV generation supplies building")
        elif cat == InstallationCategory.BATTERY_STORAGE.value:
            _suggest_rel(did, building_id, RelationType.STORES_ENERGY_FOR, RelationshipMedium.ELECTRICITY, d["confidence"], "Battery storage linked to building")
            for pvid in pv_ids[:1]:
                _suggest_rel(pvid, did, RelationType.SUPPLIES_ELECTRICITY, RelationshipMedium.ELECTRICITY, 0.65, "PV may charge battery (confirm coupling)")
        elif cat in (InstallationCategory.HEAT_PUMP_HVAC.value, InstallationCategory.GAS_BOILER.value):
            target = d["room_id"] or building_id
            _suggest_rel(did, target, RelationType.SUPPLIES_HEAT, RelationshipMedium.HEAT, d["confidence"], "Heating/cooling equipment serves zone")
        elif cat == InstallationCategory.WATER_METER.value:
            _suggest_rel(did, building_id, RelationType.SUPPLIES_WATER, RelationshipMedium.WATER, d["confidence"], "Water meter linked to building")
        elif cat == InstallationCategory.GAS_METER.value:
            _suggest_rel(did, building_id, RelationType.SUPPLIES_HEAT, RelationshipMedium.GAS, d["confidence"], "Gas supply linked to building")
        elif cat == InstallationCategory.COMFORT_ROOM.value and d["room_id"]:
            _suggest_rel(did, d["room_id"], RelationType.MEASURES, RelationshipMedium.COMFORT, d["confidence"], "Sensor measures room comfort")
            for hpid in hp_ids[:1]:
                _suggest_rel(hpid, d["room_id"], RelationType.AFFECTS_COMFORT, RelationshipMedium.COMFORT, 0.60, "HVAC may affect room comfort")
        elif cat == InstallationCategory.VENTILATION.value:
            _suggest_rel(did, d["room_id"] or building_id, RelationType.EXCHANGES_AIR_WITH, RelationshipMedium.AIR, d["confidence"], "Ventilation exchanges building air")

    if energy_config:
        # Surface notice only without assuming unverified wiring.
        pass

    topology_suggestions = suggest_installation_topology(discovered_devices)
    return {
        "schema_version": 1,
        "floors": floor_records,
        "rooms": room_records,
        "devices": discovered_devices,
        "installations": installations,
        "suggested_relationships": suggested_rels,
        "topology_suggestions": topology_suggestions,
        "outdoor_temp_candidates": sorted(outdoor_candidates, key=lambda c: (-float(c["confidence"]), c["entity_id"]))[:20],
        "total_candidates": len(discovered_devices),
        "report": {
            "floors_found": len(floor_records),
            "rooms_found": len(room_records),
            "devices_found": len(discovered_devices),
            "standalone_entities_found": standalone_count,
            "relationships_suggested": len(suggested_rels),
            "topology_patterns_found": len(topology_suggestions),
            "outdoor_temp_sources_found": len(outdoor_candidates),
            "ambiguous_devices": ambiguous_count,
            "energy_config_detected": bool(energy_config),
        },
    }


def merge_discovery_into_model(
    existing: UniversalBuildingModel,
    discovery: dict[str, Any],
    *,
    selected_device_ids: set[str] | None = None,
    confirm_device_ids: set[str] | None = None,
    include_suggested_relationships: bool = True,
) -> tuple[UniversalBuildingModel, dict[str, int]]:
    """Incrementally merge discovery results preserving confirmed devices, overrides, and zero duplicates."""
    floors_by_id = {f.floor_id: f for f in existing.floors}
    for raw_f in discovery.get("floors") or ():
        fid = str(raw_f["floor_id"])
        if fid not in floors_by_id:
            floors_by_id[fid] = FloorRecord(
                floor_id=fid,
                name=str(raw_f.get("name", fid))[:100],
                level=int(raw_f.get("level", 0)),
                ha_floor_id=raw_f.get("ha_floor_id"),
            )

    rooms_by_id = {r.room_id: r for r in existing.rooms}
    for raw_r in discovery.get("rooms") or ():
        rid = str(raw_r["room_id"])
        if rid not in rooms_by_id:
            rooms_by_id[rid] = RoomRecord(
                room_id=rid,
                name=str(raw_r.get("name", rid))[:100],
                floor_id=raw_r.get("floor_id") if raw_r.get("floor_id") in floors_by_id else None,
                ha_area_id=raw_r.get("ha_area_id"),
            )

    devices_by_id = {d.device_id: d for d in existing.devices}
    known_ha_devs = {d.ha_device_id: d.device_id for d in existing.devices if d.ha_device_id}
    added = 0
    preserved = 0
    updated = 0

    for raw_d in discovery.get("devices") or ():
        did = str(raw_d["device_id"])
        if selected_device_ids is not None and did not in selected_device_ids:
            continue
        ha_did = raw_d.get("ha_device_id")
        match_id = did if did in devices_by_id else known_ha_devs.get(ha_did) if ha_did else None
        if match_id is not None:
            cur = devices_by_id[match_id]
            if cur.confirmed:
                # Never overwrite a user-confirmed mapping.
                preserved += 1
                continue
            merged_bindings = {**raw_d.get("entity_bindings", {}), **cur.entity_bindings}
            confirm_now = bool(confirm_device_ids and (did in confirm_device_ids or match_id in confirm_device_ids))
            devices_by_id[match_id] = BuildingDevice(
                **{
                    **cur.to_dict(),
                    "category": cur.category,
                    "capabilities": cur.capabilities,
                    "control_capabilities": cur.control_capabilities,
                    "entity_bindings": merged_bindings,
                    "confidence": float(raw_d.get("confidence", cur.confidence)),
                    "confirmed": confirm_now or cur.confirmed,
                    "verification_status": "user_confirmed" if confirm_now else cur.verification_status,
                }
            )
            updated += 1
            continue

        confirm_now = bool(confirm_device_ids and did in confirm_device_ids)
        room_ref = raw_d.get("room_id")
        if room_ref not in rooms_by_id:
            room_ref = None
        devices_by_id[did] = BuildingDevice(
            device_id=did,
            name=str(raw_d.get("name", did))[:100],
            category=InstallationCategory(raw_d["category"]),
            room_id=room_ref,
            ha_device_id=ha_did,
            manufacturer=raw_d.get("manufacturer"),
            model=raw_d.get("model"),
            entity_bindings=dict(raw_d.get("entity_bindings") or {}),
            capabilities=tuple(raw_d.get("capabilities") or ("measure",)),
            provenance="ha_auto_discovery",
            scope=ConfigScope.USER_CONFIRMED.value if confirm_now else ConfigScope.AUTO_DISCOVERED.value,
            verification_status="user_confirmed" if confirm_now else "unverified",
            confirmed=confirm_now,
            confidence=float(raw_d.get("confidence", 0.0)),
            discovery_reason="; ".join(raw_d.get("evidence") or ())[:240],
        )
        added += 1

    valid_nodes = {existing.profile.building_id, *rooms_by_id.keys(), *devices_by_id.keys()}
    rels_by_key = {(r.source_id, r.target_id, r.relation.value): r for r in existing.relationships}
    rels_added = 0
    if include_suggested_relationships:
        for raw_rel in discovery.get("suggested_relationships") or ():
            src = str(raw_rel["source_id"])
            dst = str(raw_rel["target_id"])
            rval = str(raw_rel["relation"])
            if src not in valid_nodes or dst not in valid_nodes or src == dst:
                continue
            if (src, dst, rval) in rels_by_key:
                continue
            rels_by_key[(src, dst, rval)] = BuildingRelationship(
                rel_id=str(raw_rel["rel_id"]),
                source_id=src,
                target_id=dst,
                relation=RelationType(rval),
                medium=RelationshipMedium(raw_rel["medium"]),
                evidence=EvidenceKind(raw_rel.get("evidence", EvidenceKind.INFERRED.value)),
                confidence=raw_rel.get("confidence"),
                confirmed=False,
                reason=str(raw_rel.get("reason", ""))[:240],
            )
            rels_added += 1

    # Ensure unique rel_ids across merged set.
    seen_rel_ids: set[str] = set()
    final_rels: list[BuildingRelationship] = []
    for idx, rel in enumerate(rels_by_key.values()):
        rid = rel.rel_id
        if rid in seen_rel_ids:
            rid = f"{rid[:58]}_{idx}"
            rel = BuildingRelationship(**{**rel.to_dict(), "rel_id": rid})
        seen_rel_ids.add(rid)
        final_rels.append(rel)

    merged = UniversalBuildingModel(
        profile=existing.profile,
        floors=tuple(floors_by_id.values()),
        rooms=tuple(rooms_by_id.values()),
        zones=existing.zones,
        devices=tuple(devices_by_id.values()),
        relationships=tuple(final_rels),
    )
    return merged, {
        "devices_added": added,
        "devices_updated": updated,
        "devices_preserved_confirmed": preserved,
        "relationships_added": rels_added,
    }


_POWER_ROLES = frozenset({"grid_power", "grid_import", "grid_export", "pv_power", "battery_power", "power_kw", "charger_power"})
_ENERGY_ROLES = frozenset({"energy_kwh", "pv_energy", "imported_kwh", "exported_kwh"})
_TEMP_ROLES = frozenset({"temperature", "temperature_c", "dhw_temperature"})
_HUM_ROLES = frozenset({"humidity"})
_CO2_ROLES = frozenset({"co2"})
_VOL_ROLES = frozenset({"volume_m3"})


def _unit_compatible(role: str, unit: str) -> bool:
    u = unit.strip()
    if not u:
        return True
    if role in _POWER_ROLES:
        return u in ("W", "kW", "MW")
    if role in _ENERGY_ROLES:
        return u in ("Wh", "kWh", "MWh")
    if role in _TEMP_ROLES:
        return u in ("°C", "C", "K")
    if role in _HUM_ROLES:
        return u in ("%", "%RH")
    if role in _CO2_ROLES:
        return u == "ppm"
    if role in _VOL_ROLES:
        return u in ("m³", "L", "l")
    return True


def detect_mapping_conflicts(model: UniversalBuildingModel, discovery: dict[str, Any]) -> list[dict[str, Any]]:
    """Detect duplicate entity bindings, unit mismatches, and missing bound entities."""
    conflicts: list[dict[str, Any]] = []
    entity_meta: dict[str, dict[str, Any]] = {}
    for dev in discovery.get("devices") or ():
        for ent in dev.get("entities") or ():
            eid = str(ent.get("entity_id", ""))
            if eid:
                entity_meta[eid] = ent

    owners: dict[str, list[tuple[str, str]]] = {}
    for dev in model.devices:
        if not dev.enabled:
            continue
        for role, eid in dev.entity_bindings.items():
            if not eid:
                continue
            owners.setdefault(eid, []).append((dev.device_id, role))
            meta = entity_meta.get(eid)
            if meta is None and entity_meta:
                conflicts.append({
                    "kind": "missing_entity",
                    "device_id": dev.device_id,
                    "role": role,
                    "entity_id": eid,
                    "reason": "Bound entity was not found in the latest discovery scan.",
                })
            elif meta is not None:
                unit = str(meta.get("unit") or "")
                if not _unit_compatible(role, unit):
                    conflicts.append({
                        "kind": "unit_mismatch",
                        "device_id": dev.device_id,
                        "role": role,
                        "entity_id": eid,
                        "unit": unit,
                        "reason": f"Unit '{unit}' is incompatible with role '{role}'.",
                    })
    for eid, refs in owners.items():
        if len(refs) > 1:
            conflicts.append({
                "kind": "duplicate_binding",
                "entity_id": eid,
                "bindings": [{"device_id": d, "role": r} for d, r in refs],
                "reason": "Same entity is mapped to multiple devices or roles.",
            })
    return conflicts


def detect_configuration_changes(existing: UniversalBuildingModel, discovery: dict[str, Any]) -> dict[str, Any]:
    """Detect newly discovered devices, missing bound entities, and renamed/moved HA devices."""
    known_ids = {d.device_id for d in existing.devices}
    known_ha = {d.ha_device_id: d for d in existing.devices if d.ha_device_id}
    new_devices: list[dict[str, str]] = []
    renamed_or_moved: list[dict[str, Any]] = []
    seen_entities: set[str] = set()

    for raw_d in discovery.get("devices") or ():
        did = str(raw_d.get("device_id", ""))
        ha_did = raw_d.get("ha_device_id")
        for ent in raw_d.get("entities") or ():
            if ent.get("entity_id"):
                seen_entities.add(str(ent["entity_id"]))
        if did not in known_ids and (not ha_did or ha_did not in known_ha):
            new_devices.append({"device_id": did, "name": str(raw_d.get("name", did)), "category": str(raw_d.get("category", ""))})
        elif ha_did and ha_did in known_ha:
            cur = known_ha[ha_did]
            changes: list[str] = []
            if raw_d.get("room_id") and raw_d.get("room_id") != cur.room_id:
                changes.append("room_changed")
            if raw_d.get("name") and str(raw_d["name"]) != cur.name and not cur.confirmed:
                changes.append("name_changed")
            if changes:
                renamed_or_moved.append({"device_id": cur.device_id, "changes": changes})

    missing_bindings: list[dict[str, str]] = []
    if seen_entities:
        for dev in existing.devices:
            if not dev.enabled:
                continue
            for role, eid in dev.entity_bindings.items():
                if eid and eid not in seen_entities:
                    missing_bindings.append({"device_id": dev.device_id, "role": role, "entity_id": eid})
    return {
        "has_changes": bool(new_devices or renamed_or_moved or missing_bindings),
        "new_devices": new_devices,
        "renamed_or_moved": renamed_or_moved,
        "missing_bindings": missing_bindings,
    }


def suggest_installation_topology(devices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Suggest coherent installation groupings without inventing missing physical parameters."""
    cats = {str(d.get("category", "")) for d in devices}
    suggestions: list[dict[str, Any]] = []
    if "pv_inverter" in cats and "battery_storage" in cats and "electricity_meter" in cats:
        suggestions.append({
            "pattern_id": "hybrid_pv_battery_grid",
            "title_en": "Hybrid PV + Battery + Grid installation",
            "title_pl": "Instalacja hybrydowa PV + magazyn + sieć",
            "missing_params": ["pv_dc_capacity_kwp", "inverter_ac_limit_kw", "battery_usable_kwh", "coupling_type"],
            "why_required_en": "AC/DC limits and usable capacity are required for safe clipping and wear economics.",
            "why_required_pl": "Limity AC/DC i pojemność użytkowa są potrzebne do realistycznego bilansu i kosztu zużycia.",
        })
    elif "pv_inverter" in cats and "electricity_meter" in cats:
        suggestions.append({
            "pattern_id": "pv_grid_only",
            "title_en": "Grid-tied PV installation (no battery)",
            "title_pl": "Instalacja PV bez magazynu energii",
            "missing_params": ["pv_dc_capacity_kwp", "inverter_ac_limit_kw"],
            "why_required_en": "Installed kWp and inverter AC rating bound PV forecasting and surplus estimation.",
            "why_required_pl": "Moc kWp i limit AC falownika ograniczają prognozę PV oraz szacunek nadwyżek.",
        })
    if "heat_pump_hvac" in cats or "gas_boiler" in cats:
        suggestions.append({
            "pattern_id": "thermal_heating_system",
            "title_en": "Building heating / HVAC system",
            "title_pl": "Instalacja grzewcza / HVAC budynku",
            "missing_params": ["outdoor_temperature_sensor", "rated_thermal_capacity_kw"],
            "why_required_en": "Outdoor temperature is required to estimate heat loss and heating shift potential.",
            "why_required_pl": "Temperatura zewnętrzna jest niezbędna do wyznaczenia strat ciepła i potencjału przesunięcia pracy.",
        })
    if "water_meter" in cats:
        suggestions.append({
            "pattern_id": "water_dhw_system",
            "title_en": "Water & DHW monitoring",
            "title_pl": "Monitoring wody i CWU",
            "missing_params": ["dhw_tank_volume_l", "water_price_per_m3"],
            "why_required_en": "Prices and tank volume turn volume counters into operating cost and thermal energy estimates.",
            "why_required_pl": "Stawki i pojemność zasobnika pozwalają wyliczać koszt oraz energię cieplną CWU.",
        })
    return suggestions


def analyze_historical_series(
    entity_id: str,
    values: list[float],
    *,
    daytime_flags: list[bool] | None = None,
) -> dict[str, Any]:
    """Pure stdlib historical signal analyzer to strengthen discovery confidence."""
    finite = [float(v) for v in values if isinstance(v, (int, float)) and v == v]
    if len(finite) < 4:
        return {"entity_id": entity_id, "status": "insufficient_history", "sample_count": len(finite)}
    v_min = min(finite)
    v_max = max(finite)
    is_stuck = (v_max - v_min) < 1e-6
    bidirectional = v_min < -1e-3 and v_max > 1e-3
    solar_like: bool | None = None
    if daytime_flags is not None and len(daytime_flags) == len(values):
        day_vals = [v for v, d in zip(values, daytime_flags) if d and isinstance(v, (int, float)) and v == v]
        night_vals = [v for v, d in zip(values, daytime_flags) if not d and isinstance(v, (int, float)) and v == v]
        if day_vals and night_vals:
            day_mean = sum(day_vals) / len(day_vals)
            night_abs = sum(abs(v) for v in night_vals) / len(night_vals)
            solar_like = day_mean > 0.1 and night_abs <= 0.05 and v_min >= -0.05
    return {
        "entity_id": entity_id,
        "status": "analyzed",
        "sample_count": len(finite),
        "min_value": round(v_min, 4),
        "max_value": round(v_max, 4),
        "is_stuck_constant": is_stuck,
        "is_bidirectional_signed": bidirectional,
        "solar_profile_like": solar_like,
    }
