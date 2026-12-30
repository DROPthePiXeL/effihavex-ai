"""Canonical Universal Building Model shared across all EffiHavex AI domains.

Pure Python stdlib only (no Home Assistant, worker, network, or accelerator imports).
Represents buildings, floors, rooms, thermal zones, multi-utility installations,
devices, capabilities (including ``flexible_load`` as a device capability), and
typed physical/statistical/economic relationships.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from math import isfinite
import re
from typing import Any

from .spatial import SpatialFloor, SpatialObject, SpatialRoom, SpatialScene

BUILDING_MODEL_SCHEMA_VERSION = 1
_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _check_id(value: str, name: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        raise ValueError(f"{name} must match [A-Za-z0-9._-]{{1,64}}")
    return value


class BuildingType(StrEnum):
    DETACHED_HOUSE = "detached_house"
    SEMI_DETACHED = "semi_detached"
    TERRACED = "terraced"
    APARTMENT = "apartment"
    SMALL_COMMERCIAL = "small_commercial"
    UNKNOWN = "unknown"


class HeatingType(StrEnum):
    HEAT_PUMP = "heat_pump"
    GAS_BOILER = "gas_boiler"
    DISTRICT_HEAT = "district_heat"
    ELECTRIC = "electric"
    PELLET_BIOMASS = "pellet_biomass"
    OIL = "oil"
    HYBRID = "hybrid"
    NONE = "none"
    UNKNOWN = "unknown"


class UtilityKind(StrEnum):
    ELECTRICITY = "electricity"
    THERMAL = "thermal"
    WATER = "water"
    GAS = "gas"
    PELLET_FUEL = "pellet_fuel"
    SOLAR_PV = "solar_pv"
    AIR_VENTILATION = "air_ventilation"


class InstallationCategory(StrEnum):
    ELECTRICITY_METER = "electricity_meter"
    PV_INVERTER = "pv_inverter"
    BATTERY_STORAGE = "battery_storage"
    HEAT_PUMP_HVAC = "heat_pump_hvac"
    GAS_BOILER = "gas_boiler"
    WATER_METER = "water_meter"
    GAS_METER = "gas_meter"
    VENTILATION = "ventilation"
    COMFORT_ROOM = "comfort_room"
    LIGHTING_ZONE = "lighting_zone"
    EV_CHARGER = "ev_charger"
    FLEXIBLE_APPLIANCE = "flexible_appliance"
    GENERIC_DEVICE = "generic_device"


class RelationType(StrEnum):
    SUPPLIES_ELECTRICITY = "supplies_electricity"
    CONSUMES_ELECTRICITY = "consumes_electricity"
    SUPPLIES_HEAT = "supplies_heat"
    TRANSFERS_HEAT = "transfers_heat"
    SUPPLIES_WATER = "supplies_water"
    MEASURES = "measures"
    CONTROLS = "controls"
    LOCATED_IN = "located_in"
    AFFECTS_COMFORT = "affects_comfort"
    DEPENDS_ON = "depends_on"
    SHARES_CAPACITY_LIMIT = "shares_capacity_limit"
    COMPETES_FOR_ENERGY = "competes_for_energy"
    STORES_ENERGY_FOR = "stores_energy_for"
    EXCHANGES_AIR_WITH = "exchanges_air_with"


class RelationshipMedium(StrEnum):
    ELECTRICITY = "electricity"
    HEAT = "heat"
    WATER = "water"
    GAS = "gas"
    AIR = "air"
    DATA = "data"
    CONTROL = "control"
    COMFORT = "comfort"
    ECONOMIC = "economic"


class EvidenceKind(StrEnum):
    PHYSICAL_CONFIGURED = "physical_configured"
    STATISTICALLY_OBSERVED = "statistically_observed"
    MODEL_ESTIMATED = "model_estimated"
    INFERRED = "inferred"
    HYPOTHESIS = "hypothesis"


class DataState(StrEnum):
    VALID_MEASUREMENT = "valid_measurement"
    VALID_MEASURED_ZERO = "valid_measured_zero"
    NOT_INSTALLED = "not_installed"
    NOT_CONFIGURED = "not_configured"
    UNKNOWN = "unknown"
    UNAVAILABLE = "unavailable"
    STALE = "stale"
    ESTIMATED = "estimated"
    INFERRED = "inferred"
    FORECAST = "forecast"
    SIMULATED = "simulated"
    PLANNED = "planned"


class ConfigScope(StrEnum):
    ACTUAL_BUILDING = "actual_building"
    AUTO_DISCOVERED = "auto_discovered"
    USER_CONFIRMED = "user_confirmed"
    VENDOR_CAPABILITY_PROFILE = "vendor_capability_profile"
    DEV_FIXTURE = "dev_fixture"
    DEMO_DATA = "demo_data"
    LAB_REFERENCE = "lab_reference"
    USER_WHAT_IF = "user_what_if"


_FIXTURE_SCOPES = frozenset({
    ConfigScope.DEV_FIXTURE.value,
    ConfigScope.DEMO_DATA.value,
    ConfigScope.LAB_REFERENCE.value,
})
_FIXTURE_ID_PREFIXES = ("installation_a", "installation_b", "reference_", "demo_", "fixture_")


@dataclass(frozen=True, slots=True)
class ConfigurationProvenance:
    source: str = "user_configured"
    scope: ConfigScope = ConfigScope.ACTUAL_BUILDING
    discovery_method: str = "manual"
    confirmed_by_user: bool = False
    confidence: float = 0.0
    discovered_at: str | None = None
    validated_at: str | None = None
    validation_status: str = "unverified"
    last_modified_at: str | None = None
    ha_device_id: str | None = None
    entity_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "scope": self.scope.value,
            "entity_ids": list(self.entity_ids),
        }


@dataclass(frozen=True, slots=True)
class BuildingProfile:
    building_id: str = "home"
    name: str = "My Building"
    building_type: BuildingType = BuildingType.DETACHED_HOUSE
    heating_type: HeatingType = HeatingType.UNKNOWN
    utilities: tuple[UtilityKind, ...] = (UtilityKind.ELECTRICITY,)
    floor_area_m2: float | None = None
    heated_area_m2: float | None = None
    volume_m3: float | None = None
    construction_year: int | None = None
    insulation_level: str | None = None
    orientation: str | None = None
    weather_entity_id: str | None = None
    grid_limit_kw: float | None = None
    thermal_resistance_k_per_kw: float | None = None
    thermal_capacitance_kwh_per_k: float | None = None

    def __post_init__(self) -> None:
        _check_id(self.building_id, "building_id")
        object.__setattr__(self, "building_type", BuildingType(self.building_type))
        object.__setattr__(self, "heating_type", HeatingType(self.heating_type))
        object.__setattr__(self, "utilities", tuple(dict.fromkeys(UtilityKind(u) for u in self.utilities)))
        for field_name in ("floor_area_m2", "heated_area_m2", "volume_m3", "grid_limit_kw", "thermal_resistance_k_per_kw", "thermal_capacitance_kwh_per_k"):
            val = getattr(self, field_name)
            if val is not None and (type(val) not in (int, float) or not isfinite(val) or val <= 0):
                raise ValueError(f"{field_name} must be finite and positive when provided")
        if self.construction_year is not None and not 1700 <= self.construction_year <= 2100:
            raise ValueError("construction_year out of realistic bounds")

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "building_type": self.building_type.value,
            "heating_type": self.heating_type.value,
            "utilities": [u.value for u in self.utilities],
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> BuildingProfile:
        return cls(
            building_id=str(raw.get("building_id", "home")),
            name=str(raw.get("name", "My Building"))[:100],
            building_type=BuildingType(raw.get("building_type", "detached_house")),
            heating_type=HeatingType(raw.get("heating_type", "unknown")),
            utilities=tuple(UtilityKind(u) for u in raw.get("utilities", ["electricity"])),
            floor_area_m2=raw.get("floor_area_m2"),
            heated_area_m2=raw.get("heated_area_m2"),
            volume_m3=raw.get("volume_m3"),
            construction_year=raw.get("construction_year"),
            insulation_level=raw.get("insulation_level"),
            orientation=raw.get("orientation"),
            weather_entity_id=raw.get("weather_entity_id"),
            grid_limit_kw=raw.get("grid_limit_kw"),
            thermal_resistance_k_per_kw=raw.get("thermal_resistance_k_per_kw"),
            thermal_capacitance_kwh_per_k=raw.get("thermal_capacitance_kwh_per_k"),
        )


@dataclass(frozen=True, slots=True)
class FloorRecord:
    floor_id: str
    name: str
    level: int = 0
    ha_floor_id: str | None = None

    def __post_init__(self) -> None:
        _check_id(self.floor_id, "floor_id")


@dataclass(frozen=True, slots=True)
class RoomRecord:
    room_id: str
    name: str
    floor_id: str | None = None
    thermal_zone_id: str | None = None
    area_m2: float | None = None
    is_outdoor: bool = False
    is_technical: bool = False
    target_temp_c: float | None = 21.0
    min_temp_c: float | None = 18.0
    max_temp_c: float | None = 25.0
    min_humidity_pct: float | None = 35.0
    max_humidity_pct: float | None = 65.0
    max_co2_ppm: int | None = 1000
    ha_area_id: str | None = None

    def __post_init__(self) -> None:
        _check_id(self.room_id, "room_id")
        if self.area_m2 is not None and (not isfinite(self.area_m2) or self.area_m2 <= 0):
            raise ValueError("area_m2 must be positive")
        if self.min_temp_c is not None and self.max_temp_c is not None and self.min_temp_c > self.max_temp_c:
            raise ValueError("min_temp_c cannot exceed max_temp_c")


@dataclass(frozen=True, slots=True)
class ThermalZone:
    zone_id: str
    name: str
    heating_type: HeatingType = HeatingType.UNKNOWN
    room_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _check_id(self.zone_id, "zone_id")
        object.__setattr__(self, "heating_type", HeatingType(self.heating_type))


@dataclass(frozen=True, slots=True)
class BuildingDevice:
    device_id: str
    name: str
    category: InstallationCategory
    room_id: str | None = None
    zone_id: str | None = None
    installation_id: str | None = None
    ha_device_id: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    entity_bindings: dict[str, str] = field(default_factory=dict)
    capabilities: tuple[str, ...] = ()
    control_capabilities: tuple[str, ...] = ()
    nominal_specs: dict[str, float | str | bool] = field(default_factory=dict)
    provenance: str = "user_configured"
    verification_status: str = "unverified"
    enabled: bool = True
    confirmed: bool = False
    confidence: float = 0.0
    scope: str = ConfigScope.ACTUAL_BUILDING.value
    discovery_reason: str = ""
    dc_capacity_kwp: float | None = None
    ac_limit_kw: float | None = None
    orientation_deg: float | None = None
    tilt_deg: float | None = None
    coupling_type: str | None = None
    phase_config: str | None = None
    chemistry: str | None = None
    capacity_rated: float | None = None
    capacity_configured: float | None = None
    capacity_measured: float | None = None
    capacity_estimated: float | None = None
    tank_volume_l: float | None = None
    circuit_id: str | None = None
    provenance_meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _check_id(self.device_id, "device_id")
        object.__setattr__(self, "category", InstallationCategory(self.category))
        object.__setattr__(self, "capabilities", tuple(dict.fromkeys(str(c) for c in self.capabilities)))
        object.__setattr__(self, "control_capabilities", tuple(dict.fromkeys(str(c) for c in self.control_capabilities)))
        if not isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0:
            raise ValueError("device confidence must be within [0, 1]")

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "category": self.category.value,
            "capabilities": list(self.capabilities),
            "control_capabilities": list(self.control_capabilities),
            "entity_bindings": dict(self.entity_bindings),
            "nominal_specs": dict(self.nominal_specs),
            "provenance_meta": dict(self.provenance_meta),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> BuildingDevice:
        return cls(
            device_id=str(raw["device_id"]),
            name=str(raw.get("name", raw["device_id"]))[:100],
            category=InstallationCategory(raw.get("category", "generic_device")),
            room_id=raw.get("room_id"),
            zone_id=raw.get("zone_id"),
            installation_id=raw.get("installation_id"),
            ha_device_id=raw.get("ha_device_id"),
            manufacturer=raw.get("manufacturer"),
            model=raw.get("model"),
            entity_bindings={str(k): str(v) for k, v in (raw.get("entity_bindings") or {}).items() if v},
            capabilities=tuple(raw.get("capabilities") or ()),
            control_capabilities=tuple(raw.get("control_capabilities") or ()),
            nominal_specs=dict(raw.get("nominal_specs") or {}),
            provenance=str(raw.get("provenance", "user_configured")),
            verification_status=str(raw.get("verification_status", "unverified")),
            enabled=bool(raw.get("enabled", True)),
            confirmed=bool(raw.get("confirmed", False)),
            confidence=float(raw.get("confidence", 0.0) or 0.0),
            scope=str(raw.get("scope", ConfigScope.ACTUAL_BUILDING.value)),
            discovery_reason=str(raw.get("discovery_reason", ""))[:240],
            dc_capacity_kwp=raw.get("dc_capacity_kwp"),
            ac_limit_kw=raw.get("ac_limit_kw"),
            orientation_deg=raw.get("orientation_deg"),
            tilt_deg=raw.get("tilt_deg"),
            coupling_type=raw.get("coupling_type"),
            phase_config=raw.get("phase_config"),
            chemistry=raw.get("chemistry"),
            capacity_rated=raw.get("capacity_rated"),
            capacity_configured=raw.get("capacity_configured"),
            capacity_measured=raw.get("capacity_measured"),
            capacity_estimated=raw.get("capacity_estimated"),
            tank_volume_l=raw.get("tank_volume_l"),
            circuit_id=raw.get("circuit_id"),
            provenance_meta=dict(raw.get("provenance_meta") or {}),
        )


@dataclass(frozen=True, slots=True)
class BuildingRelationship:
    rel_id: str
    source_id: str
    target_id: str
    relation: RelationType
    medium: RelationshipMedium
    evidence: EvidenceKind = EvidenceKind.PHYSICAL_CONFIGURED
    note: str = ""
    confidence: float | None = None
    confirmed: bool = False
    reason: str = ""

    def __post_init__(self) -> None:
        _check_id(self.rel_id, "rel_id")
        _check_id(self.source_id, "source_id")
        _check_id(self.target_id, "target_id")
        if self.source_id == self.target_id:
            raise ValueError("self-loop relationships are not allowed")
        object.__setattr__(self, "relation", RelationType(self.relation))
        object.__setattr__(self, "medium", RelationshipMedium(self.medium))
        object.__setattr__(self, "evidence", EvidenceKind(self.evidence))
        if self.confidence is not None and (not isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0):
            raise ValueError("relationship confidence must be within [0, 1]")

    def to_dict(self) -> dict[str, Any]:
        return {
            "rel_id": self.rel_id,
            "source_id": self.source_id,
            "target_id": self.target_id,
            "relation": self.relation.value,
            "medium": self.medium.value,
            "evidence": self.evidence.value,
            "note": self.note[:200],
            "confidence": self.confidence,
            "confirmed": self.confirmed,
            "reason": self.reason[:240],
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> BuildingRelationship:
        return cls(
            rel_id=str(raw["rel_id"]),
            source_id=str(raw["source_id"]),
            target_id=str(raw["target_id"]),
            relation=RelationType(raw["relation"]),
            medium=RelationshipMedium(raw["medium"]),
            evidence=EvidenceKind(raw.get("evidence", "physical_configured")),
            note=str(raw.get("note", ""))[:200],
            confidence=raw.get("confidence"),
            confirmed=bool(raw.get("confirmed", False)),
            reason=str(raw.get("reason", ""))[:240],
        )


@dataclass(frozen=True, slots=True)
class UniversalBuildingModel:
    """Single canonical building graph shared by all EffiHavex AI modules."""

    profile: BuildingProfile = field(default_factory=BuildingProfile)
    floors: tuple[FloorRecord, ...] = ()
    rooms: tuple[RoomRecord, ...] = ()
    zones: tuple[ThermalZone, ...] = ()
    devices: tuple[BuildingDevice, ...] = ()
    relationships: tuple[BuildingRelationship, ...] = ()
    schema_version: int = BUILDING_MODEL_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != BUILDING_MODEL_SCHEMA_VERSION:
            raise ValueError(f"unsupported building model schema version: {self.schema_version}")
        if len({f.floor_id for f in self.floors}) != len(self.floors):
            raise ValueError("duplicate floor_id in building model")
        if len({r.room_id for r in self.rooms}) != len(self.rooms):
            raise ValueError("duplicate room_id in building model")
        if len({d.device_id for d in self.devices}) != len(self.devices):
            raise ValueError("duplicate device_id in building model")
        if len({rel.rel_id for rel in self.relationships}) != len(self.relationships):
            raise ValueError("duplicate rel_id in building model")
        node_ids = (
            {self.profile.building_id}
            | {f.floor_id for f in self.floors}
            | {r.room_id for r in self.rooms}
            | {z.zone_id for z in self.zones}
            | {d.device_id for d in self.devices}
        )
        for rel in self.relationships:
            if rel.source_id not in node_ids or rel.target_id not in node_ids:
                raise ValueError(f"dangling relationship {rel.rel_id}: {rel.source_id} -> {rel.target_id}")

    def has_category(self, category: InstallationCategory) -> bool:
        return any(d.enabled and d.category is category for d in self.devices)

    def has_capability(self, capability: str) -> bool:
        return any(d.enabled and capability in d.capabilities for d in self.devices)

    def to_spatial_scene(self) -> SpatialScene:
        """Project the canonical building model onto the versioned SpatialScene contract."""
        rooms_by_floor: dict[str, list[RoomRecord]] = {}
        for room in self.rooms:
            key = room.floor_id or "ground"
            rooms_by_floor.setdefault(key, []).append(room)
        floors_map = {f.floor_id: f for f in self.floors}
        if not floors_map and rooms_by_floor:
            floors_map["ground"] = FloorRecord("ground", "Ground floor", 0)
        spatial_floors: list[SpatialFloor] = []
        for fid, fl in floors_map.items():
            s_rooms: list[SpatialRoom] = []
            for room in rooms_by_floor.get(fid, []):
                objs = tuple(
                    SpatialObject(
                        object_id=d.device_id,
                        label=d.name,
                        kind=d.category.value,
                        position=(float(idx), 0.0, float(fl.level) * 3.0),
                        entity_ids=tuple(d.entity_bindings.values()),
                    )
                    for idx, d in enumerate(self.devices)
                    if d.room_id == room.room_id
                )
                s_rooms.append(SpatialRoom(
                    room_id=room.room_id,
                    name=room.name,
                    thermal_zone_id=room.thermal_zone_id,
                    area_m2=room.area_m2,
                    objects=objs,
                ))
            spatial_floors.append(SpatialFloor(
                floor_id=fl.floor_id,
                label=fl.name,
                elevation_m=float(fl.level) * 3.0,
                rooms=tuple(s_rooms),
            ))
        return SpatialScene(
            building_id=self.profile.building_id,
            name=self.profile.name,
            floors=tuple(spatial_floors),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "profile": self.profile.to_dict(),
            "floors": [asdict(f) for f in self.floors],
            "rooms": [asdict(r) for r in self.rooms],
            "zones": [{**asdict(z), "heating_type": z.heating_type.value} for z in self.zones],
            "devices": [d.to_dict() for d in self.devices],
            "relationships": [r.to_dict() for r in self.relationships],
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any], *, allow_fixtures: bool = False) -> UniversalBuildingModel:
        if not isinstance(raw, dict):
            raise ValueError("building model must be an object")
        devices: list[BuildingDevice] = []
        for raw_dev in (raw.get("devices") or ()):
            dev = BuildingDevice.from_dict(raw_dev)
            if not allow_fixtures and dev.scope in _FIXTURE_SCOPES:
                raise ValueError(f"reference fixture scope '{dev.scope}' is not allowed in actual building config: {dev.device_id}")
            devices.append(dev)
        return cls(
            schema_version=int(raw.get("schema_version", BUILDING_MODEL_SCHEMA_VERSION)),
            profile=BuildingProfile.from_dict(raw.get("profile") or {}),
            floors=tuple(FloorRecord(**f) for f in (raw.get("floors") or ())),
            rooms=tuple(RoomRecord(**r) for r in (raw.get("rooms") or ())),
            zones=tuple(
                ThermalZone(
                    zone_id=str(z["zone_id"]),
                    name=str(z["name"]),
                    heating_type=HeatingType(z.get("heating_type", "unknown")),
                    room_ids=tuple(z.get("room_ids") or ()),
                )
                for z in (raw.get("zones") or ())
            ),
            devices=tuple(devices),
            relationships=tuple(BuildingRelationship.from_dict(r) for r in (raw.get("relationships") or ())),
        )


def detect_reference_contamination(raw_model: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Identify reference/fixture/demo items that leaked into persisted building configuration."""
    if not isinstance(raw_model, dict):
        return []
    findings: list[dict[str, Any]] = []
    for raw_dev in (raw_model.get("devices") or ()):
        if not isinstance(raw_dev, dict):
            continue
        did = str(raw_dev.get("device_id", ""))
        scope = str(raw_dev.get("scope", ""))
        prov = str(raw_dev.get("provenance", ""))
        is_fixture_flag = raw_dev.get("is_reference_fixture") is True
        reasons: list[str] = []
        if scope in _FIXTURE_SCOPES:
            reasons.append(f"scope={scope}")
        if is_fixture_flag:
            reasons.append("is_reference_fixture=true")
        if any(did.lower().startswith(p) for p in _FIXTURE_ID_PREFIXES):
            reasons.append("fixture_id_prefix")
        if prov in ("dev_fixture", "reference_fixture", "demo"):
            reasons.append(f"provenance={prov}")
        if reasons:
            findings.append({
                "device_id": did,
                "name": str(raw_dev.get("name", did)),
                "category": str(raw_dev.get("category", "generic_device")),
                "confirmed": bool(raw_dev.get("confirmed", False)),
                "reasons": reasons,
            })
    return findings


def preview_contamination_repair(raw_model: dict[str, Any] | None) -> dict[str, Any]:
    """Non-destructive repair preview explaining consequences before mutating config."""
    findings = detect_reference_contamination(raw_model)
    return {
        "schema_version": 1,
        "contaminated": len(findings) > 0,
        "affected_count": len(findings),
        "affected_items": findings,
        "proposed_action": "quarantine_and_disable_only",
        "consequences_en": (
            f"{len(findings)} reference/fixture item(s) will be disabled and moved out of active calculations. "
            "User-confirmed devices and entity bindings are preserved."
            if findings
            else "No reference installation contamination detected."
        ),
        "consequences_pl": (
            f"{len(findings)} wpis(ów) referencyjnych zostanie wyłączonych i wykluczonych z obliczeń. "
            "Urządzenia potwierdzone przez użytkownika i powiązania encji zostaną zachowane."
            if findings
            else "Nie wykryto danych referencyjnych w aktywnej konfiguracji budynku."
        ),
    }


def apply_contamination_repair(raw_model: dict[str, Any]) -> dict[str, Any]:
    """Quarantine contaminated fixture entries non-destructively while keeping user data."""
    findings = detect_reference_contamination(raw_model)
    bad_ids = {f["device_id"] for f in findings}
    repaired_devices: list[dict[str, Any]] = []
    quarantined: list[dict[str, Any]] = []
    for raw_dev in (raw_model.get("devices") or ()):
        if not isinstance(raw_dev, dict):
            continue
        did = str(raw_dev.get("device_id", ""))
        if did in bad_ids and not raw_dev.get("confirmed"):
            quarantined.append({**raw_dev, "enabled": False, "quarantined_reason": "reference_contamination_repair"})
        else:
            cleaned = dict(raw_dev)
            if did in bad_ids:
                cleaned["scope"] = ConfigScope.USER_CONFIRMED.value
                cleaned["quarantined_note"] = "Preserved because user had confirmed this device."
            repaired_devices.append(cleaned)
    kept_ids = {d["device_id"] for d in repaired_devices}
    repaired_rels = [
        r for r in (raw_model.get("relationships") or ())
        if isinstance(r, dict)
        and (r.get("source_id") in kept_ids or not str(r.get("source_id", "")).lower().startswith(_FIXTURE_ID_PREFIXES))
        and (r.get("target_id") in kept_ids or not str(r.get("target_id", "")).lower().startswith(_FIXTURE_ID_PREFIXES))
    ]
    return {
        "model": {**raw_model, "devices": repaired_devices, "relationships": repaired_rels},
        "quarantined_items": quarantined,
        "quarantined_count": len(quarantined),
    }


def migrate_legacy_advisory(
    advisory_dict: dict[str, Any] | None,
    telemetry_map: dict[str, str] | None = None,
    *,
    pv_entity_id: str = "",
    base_load_entity_id: str = "",
    weather_entity_id: str = "",
) -> UniversalBuildingModel:
    """Non-destructively migrate legacy AdvisorySettings + telemetry_map into a building model."""
    adv = advisory_dict or {}
    tmap = telemetry_map or {}
    devices: list[BuildingDevice] = []
    rels: list[BuildingRelationship] = []
    utilities: list[UtilityKind] = [UtilityKind.ELECTRICITY]

    grid_bindings: dict[str, str] = {}
    if adv.get("grid_entity_id"):
        grid_bindings["grid_power"] = str(adv["grid_entity_id"])
    if adv.get("grid_import_entity_id"):
        grid_bindings["grid_import"] = str(adv["grid_import_entity_id"])
    if adv.get("grid_export_entity_id"):
        grid_bindings["grid_export"] = str(adv["grid_export_entity_id"])
    for key in ("l1_kw", "l2_kw", "l3_kw", "l1_v", "l2_v", "l3_v", "l1_a", "l2_a", "l3_a", "total_active_kw", "imported_kwh", "exported_kwh"):
        if tmap.get(key):
            grid_bindings[key] = str(tmap[key])
    if grid_bindings:
        devices.append(BuildingDevice(
            device_id="grid_meter_1",
            name="Main Electricity Meter",
            category=InstallationCategory.ELECTRICITY_METER,
            entity_bindings=grid_bindings,
            capabilities=("power_read", "energy_read") + (("three_phase_read",) if any(k.startswith("l1_") for k in grid_bindings) else ()),
            provenance="migrated_legacy_advisory",
        ))

    if pv_entity_id:
        utilities.append(UtilityKind.SOLAR_PV)
        devices.append(BuildingDevice(
            device_id="pv_inverter_1",
            name="Photovoltaic Inverter",
            category=InstallationCategory.PV_INVERTER,
            entity_bindings={"pv_power": pv_entity_id},
            capabilities=("pv_power_read",),
            provenance="migrated_legacy_forecasts",
        ))
        if grid_bindings:
            rels.append(BuildingRelationship(
                "rel_pv_to_grid", "pv_inverter_1", "grid_meter_1",
                RelationType.SUPPLIES_ELECTRICITY, RelationshipMedium.ELECTRICITY,
                EvidenceKind.PHYSICAL_CONFIGURED, "PV feeds building bus / grid meter",
            ))

    bat_cap = adv.get("battery_capacity_kwh") or 0
    if adv.get("battery_power_entity_id") or adv.get("battery_soc_entity_id") or bat_cap:
        bat_bindings: dict[str, str] = {}
        if adv.get("battery_power_entity_id"):
            bat_bindings["power_kw"] = str(adv["battery_power_entity_id"])
        if adv.get("battery_soc_entity_id"):
            bat_bindings["soc_pct"] = str(adv["battery_soc_entity_id"])
        for key in ("bms_soh_pct", "voltage_v", "current_a", "temperature_c", "cycle_count", "available_capacity_kwh", "charge_limit_kw", "discharge_limit_kw"):
            if tmap.get(key):
                bat_bindings[key] = str(tmap[key])
        devices.append(BuildingDevice(
            device_id="battery_1",
            name="Battery Storage",
            category=InstallationCategory.BATTERY_STORAGE,
            entity_bindings=bat_bindings,
            capabilities=("soc_read", "battery_power_read", "storage"),
            nominal_specs={"capacity_kwh": float(bat_cap)} if bat_cap else {},
            provenance="migrated_legacy_advisory",
        ))
        if pv_entity_id:
            rels.append(BuildingRelationship(
                "rel_pv_to_bat", "pv_inverter_1", "battery_1",
                RelationType.STORES_ENERGY_FOR, RelationshipMedium.ELECTRICITY,
                EvidenceKind.PHYSICAL_CONFIGURED, "Surplus PV charges battery",
            ))

    flex_kw = adv.get("flexible_load_kw") or 0
    if base_load_entity_id or flex_kw:
        bindings = {"base_load": base_load_entity_id} if base_load_entity_id else {}
        devices.append(BuildingDevice(
            device_id="flex_load_1",
            name="Flexible Appliance",
            category=InstallationCategory.FLEXIBLE_APPLIANCE,
            entity_bindings=bindings,
            capabilities=("flexible_load", "power_read") if bindings else ("flexible_load",),
            nominal_specs={"power_kw": float(flex_kw)} if flex_kw else {},
            provenance="migrated_legacy_advisory",
        ))
        if grid_bindings:
            rels.append(BuildingRelationship(
                "rel_grid_to_flex", "grid_meter_1", "flex_load_1",
                RelationType.CONSUMES_ELECTRICITY, RelationshipMedium.ELECTRICITY,
                EvidenceKind.PHYSICAL_CONFIGURED, "Flexible load draws from building electricity bus",
            ))

    return UniversalBuildingModel(
        profile=BuildingProfile(
            utilities=tuple(utilities),
            weather_entity_id=weather_entity_id or None,
        ),
        devices=tuple(devices),
        relationships=tuple(rels),
    )
