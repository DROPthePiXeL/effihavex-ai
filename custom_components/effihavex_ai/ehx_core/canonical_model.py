"""Canonical Home Model (P01) — pure Python stdlib only.

Defines strict epistemic separation across provenance, operational state,
capability, hardware qualification, mapping confidence, execution context,
and autonomy (L0–L4, default L0). Provides all 12 typed resource ports,
compatibility validation (potable vs. heating isolation, converter boundaries),
and immutable versioned lifecycle management:
    draft -> validated -> approved -> published -> rolled_back
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from hashlib import sha256
import json
from math import isfinite
import re
from typing import Any

from .temporal import as_utc

CANONICAL_MODEL_SCHEMA_VERSION = 2
_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _check_id(value: str, label: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        raise ValueError(f"{label} must match [A-Za-z0-9._-]{{1,64}}")
    return value


class EpistemicProvenance(StrEnum):
    MEASURED = "measured"
    CONFIGURED = "configured"
    CALCULATED = "calculated"
    INFERRED = "inferred"
    ESTIMATED = "estimated"
    PREDICTED = "predicted"


class OperationalState(StrEnum):
    FRESH = "fresh"
    STALE = "stale"
    UNAVAILABLE = "unavailable"
    INVALID = "invalid"


class AutonomyLevel(StrEnum):
    L0 = "l0"
    L1 = "l1"
    L2 = "l2"
    L3 = "l3"
    L4 = "l4"


class ExecutionContext(StrEnum):
    LIVE = "live"
    SIMULATION = "simulation"
    BACKTEST = "backtest"
    SHADOW = "shadow"
    DEMO = "demo"


NON_LIVE_CONTEXTS: frozenset[ExecutionContext] = frozenset({
    ExecutionContext.SIMULATION,
    ExecutionContext.BACKTEST,
    ExecutionContext.SHADOW,
    ExecutionContext.DEMO,
})


class TypedResourcePort(StrEnum):
    SINGLE_PHASE_AC = "single_phase_ac"
    THREE_PHASE_AC = "three_phase_ac"
    DC = "dc"
    HEATING_WATER = "heating_water"
    POTABLE_WATER = "potable_water"
    WASTEWATER = "wastewater"
    REFRIGERANT = "refrigerant"
    VENTILATION_AIR = "ventilation_air"
    GAS_FUEL = "gas_fuel"
    LIQUID_FUEL = "liquid_fuel"
    COMMUNICATION = "communication"
    LOGICAL_CONTROL = "logical_control"


_FORBIDDEN_DIRECT_PAIRS: frozenset[frozenset[TypedResourcePort]] = frozenset({
    frozenset({TypedResourcePort.POTABLE_WATER, TypedResourcePort.HEATING_WATER}),
    frozenset({TypedResourcePort.POTABLE_WATER, TypedResourcePort.WASTEWATER}),
    frozenset({TypedResourcePort.HEATING_WATER, TypedResourcePort.WASTEWATER}),
    frozenset({TypedResourcePort.DC, TypedResourcePort.SINGLE_PHASE_AC}),
    frozenset({TypedResourcePort.DC, TypedResourcePort.THREE_PHASE_AC}),
    frozenset({TypedResourcePort.GAS_FUEL, TypedResourcePort.VENTILATION_AIR}),
    frozenset({TypedResourcePort.LIQUID_FUEL, TypedResourcePort.POTABLE_WATER}),
    frozenset({TypedResourcePort.REFRIGERANT, TypedResourcePort.POTABLE_WATER}),
    frozenset({TypedResourcePort.REFRIGERANT, TypedResourcePort.VENTILATION_AIR}),
})


class ConfigLifecycleState(StrEnum):
    DRAFT = "draft"
    VALIDATED = "validated"
    APPROVED = "approved"
    PUBLISHED = "published"
    ROLLED_BACK = "rolled_back"


_ALLOWED_TRANSITIONS: dict[ConfigLifecycleState, frozenset[ConfigLifecycleState]] = {
    ConfigLifecycleState.DRAFT: frozenset({ConfigLifecycleState.VALIDATED, ConfigLifecycleState.DRAFT}),
    ConfigLifecycleState.VALIDATED: frozenset({ConfigLifecycleState.APPROVED, ConfigLifecycleState.DRAFT}),
    ConfigLifecycleState.APPROVED: frozenset({ConfigLifecycleState.PUBLISHED, ConfigLifecycleState.DRAFT}),
    ConfigLifecycleState.PUBLISHED: frozenset({ConfigLifecycleState.ROLLED_BACK}),
    ConfigLifecycleState.ROLLED_BACK: frozenset(),
}


@dataclass(frozen=True, slots=True)
class DeviceCapability:
    read: bool = True
    write: bool = False
    supported_commands: tuple[str, ...] = ()
    hardware_qualified: bool = False
    manufacturer_limits: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "read": self.read,
            "write": self.write,
            "supported_commands": list(self.supported_commands),
            "hardware_qualified": self.hardware_qualified,
            "manufacturer_limits": dict(self.manufacturer_limits),
        }


@dataclass(frozen=True, slots=True)
class EntityBinding:
    role: str
    entity_id: str
    unit: str = ""
    sign_convention: str = "positive_in"
    mapping_confidence: float = 0.0
    provenance: EpistemicProvenance = EpistemicProvenance.CONFIGURED
    operational_state: OperationalState = OperationalState.UNAVAILABLE
    uncertainty_pct: float | None = None
    sensor_kind: str = "periodic"  # "periodic" | "event_driven"
    confirmed_by_user: bool = False

    def __post_init__(self) -> None:
        if not 0.0 <= self.mapping_confidence <= 1.0 or not isfinite(self.mapping_confidence):
            raise ValueError("mapping_confidence must be in [0, 1]")
        if self.sensor_kind not in ("periodic", "event_driven"):
            raise ValueError("sensor_kind must be 'periodic' or 'event_driven'")
        object.__setattr__(self, "provenance", EpistemicProvenance(self.provenance))
        object.__setattr__(self, "operational_state", OperationalState(self.operational_state))

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "provenance": self.provenance.value,
            "operational_state": self.operational_state.value,
        }


@dataclass(frozen=True, slots=True)
class PortSpec:
    port_id: str
    port_type: TypedResourcePort
    direction: str = "bidirectional"  # "in" | "out" | "bidirectional"
    max_rating: float | None = None
    unit: str = ""

    def __post_init__(self) -> None:
        _check_id(self.port_id, "port_id")
        object.__setattr__(self, "port_type", TypedResourcePort(self.port_type))
        if self.direction not in ("in", "out", "bidirectional"):
            raise ValueError("port direction must be in, out, or bidirectional")


@dataclass(frozen=True, slots=True)
class TypedConnection:
    connection_id: str
    source_node: str
    source_port: str
    target_node: str
    target_port: str
    source_port_type: TypedResourcePort
    target_port_type: TypedResourcePort
    relation_kind: str = "physical"  # "physical" | "logical"
    converter_efficiency: float | None = None
    loss_factor: float = 0.0

    def __post_init__(self) -> None:
        _check_id(self.connection_id, "connection_id")
        if self.source_node == self.target_node:
            raise ValueError("self-loop typed connections are not allowed")
        object.__setattr__(self, "source_port_type", TypedResourcePort(self.source_port_type))
        object.__setattr__(self, "target_port_type", TypedResourcePort(self.target_port_type))
        if self.relation_kind not in ("physical", "logical"):
            raise ValueError("relation_kind must be 'physical' or 'logical'")
        if self.converter_efficiency is not None and not 0.0 < self.converter_efficiency <= 1.0:
            raise ValueError("converter_efficiency must be in (0, 1]")
        if not 0.0 <= self.loss_factor < 1.0:
            raise ValueError("loss_factor must be in [0, 1)")


def validate_port_compatibility(
    source_type: TypedResourcePort,
    target_type: TypedResourcePort,
    *,
    relation_kind: str = "physical",
) -> list[str]:
    """Return explicit validation errors for incompatible typed resource ports."""
    s = TypedResourcePort(source_type)
    t = TypedResourcePort(target_type)
    errors: list[str] = []
    if relation_kind == "physical":
        if frozenset({s, t}) in _FORBIDDEN_DIRECT_PAIRS:
            errors.append(f"incompatible_physical_ports:{s.value}->{t.value}")
        elif s is not t:
            # Allow AC single-phase <-> three-phase distribution only; reject other direct mismatches.
            ac_pair = {TypedResourcePort.SINGLE_PHASE_AC, TypedResourcePort.THREE_PHASE_AC}
            if not ({s, t} <= ac_pair):
                errors.append(f"mismatched_physical_port_type:{s.value}->{t.value}")
    return errors


@dataclass(frozen=True, slots=True)
class InstallationProfile:
    installation_id: str
    name: str
    country: str = ""
    currency: str = "EUR"
    timezone: str = "UTC"
    execution_context: ExecutionContext = ExecutionContext.LIVE


@dataclass(frozen=True, slots=True)
class GeometryAsset:
    asset_id: str
    format: str  # "glb" | "gltf" | "floorplan_2d"
    sha256: str
    scale_m_per_unit: float = 1.0
    floors: tuple[str, ...] = ()
    validated: bool = False


@dataclass(frozen=True, slots=True)
class BuildingEnvelopeMaterial:
    element_id: str
    name: str
    u_value_w_m2k: float
    area_m2: float
    provenance: EpistemicProvenance = EpistemicProvenance.ESTIMATED


@dataclass(frozen=True, slots=True)
class ResourceMeter:
    meter_id: str
    resource: str
    unit: str
    entity_id: str
    boundary_id: str
    parent_meter_id: str | None = None
    uncertainty_pct: float | None = None


@dataclass(frozen=True, slots=True)
class MeasurementBoundary:
    boundary_id: str
    name: str
    building_id: str
    included_devices: tuple[str, ...] = ()
    resource_types: tuple[TypedResourcePort, ...] = ()


@dataclass(frozen=True, slots=True)
class ControlRelationship:
    rel_id: str
    controller_id: str
    target_id: str
    command_class: str
    autonomy_required: AutonomyLevel = AutonomyLevel.L2


@dataclass(frozen=True, slots=True)
class LearnedRelationship:
    rel_id: str
    source_id: str
    target_id: str
    correlation_r: float
    lag_minutes: float = 0.0
    sample_count: int = 0
    note: str = "Correlation does not imply causation."


@dataclass(frozen=True, slots=True)
class ValidatedCausalRelationship:
    rel_id: str
    source_id: str
    target_id: str
    mechanism: str
    confidence: float
    validated_at: str
    evidence_ref: str = ""


@dataclass(frozen=True, slots=True)
class TariffContract:
    contract_id: str
    name: str
    currency: str
    timezone: str
    country: str = ""
    resource: str = "electricity"
    pricing_mode: str = "fixed"  # "fixed" | "tou" | "dynamic"
    import_rate: float | None = None
    export_rate: float | None = None
    demand_charge_per_kw: float = 0.0
    tax_rate: float = 0.0
    fixed_monthly_fee: float = 0.0
    formula: str | None = None
    regional_adapter: str | None = None


@dataclass(frozen=True, slots=True)
class AutonomyACL:
    device_id: str
    level: AutonomyLevel = AutonomyLevel.L0
    excluded: bool = False
    allowed_commands: tuple[str, ...] = ()
    manufacturer_limits: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _check_id(self.device_id, "device_id")
        object.__setattr__(self, "level", AutonomyLevel(self.level))


@dataclass(frozen=True, slots=True)
class CalibrationVersion:
    calibration_id: str
    target_id: str
    created_at: str
    parameters: dict[str, float] = field(default_factory=dict)
    residual_rmse: float | None = None


@dataclass(frozen=True, slots=True)
class ModelVersion:
    model_id: str
    version: str
    algorithm: str
    trained_at: str
    metrics: dict[str, float] = field(default_factory=dict)
    is_champion: bool = False


@dataclass(frozen=True, slots=True)
class ConfigVersion:
    version_id: str
    parent_version_id: str | None
    lifecycle_state: ConfigLifecycleState
    revision_hash: str
    created_at: str
    actor_id: str | None
    snapshot: dict[str, Any]
    validation_errors: tuple[str, ...] = ()
    schema_version: int = CANONICAL_MODEL_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "version_id": self.version_id,
            "parent_version_id": self.parent_version_id,
            "lifecycle_state": self.lifecycle_state.value,
            "revision_hash": self.revision_hash,
            "created_at": self.created_at,
            "actor_id": self.actor_id,
            "snapshot": self.snapshot,
            "validation_errors": list(self.validation_errors),
            "schema_version": self.schema_version,
        }


def compute_revision_hash(snapshot: dict[str, Any]) -> str:
    encoded = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return sha256(encoded.encode("utf-8")).hexdigest()


def validate_home_model_snapshot(snapshot: dict[str, Any]) -> list[str]:
    """Validate canonical home snapshot for structural integrity and port safety."""
    errors: list[str] = []
    if not isinstance(snapshot, dict):
        return ["snapshot_must_be_object"]
    if snapshot.get("is_synthetic_fixture") is True and snapshot.get("execution_context") == ExecutionContext.LIVE.value:
        errors.append("synthetic_fixture_forbidden_in_live_context")
    devices = snapshot.get("devices") or []
    seen_devs: set[str] = set()
    for dev in devices:
        if not isinstance(dev, dict):
            errors.append("invalid_device_record")
            continue
        did = str(dev.get("device_id", ""))
        if not did:
            errors.append("missing_device_id")
        elif did in seen_devs:
            errors.append(f"duplicate_device_id:{did}")
        seen_devs.add(did)
        aut = dev.get("autonomy")
        if aut is not None and aut not in {a.value for a in AutonomyLevel}:
            errors.append(f"invalid_autonomy_level:{did}:{aut}")

    connections = snapshot.get("connections") or []
    seen_conns: set[str] = set()
    for conn in connections:
        if not isinstance(conn, dict):
            errors.append("invalid_connection_record")
            continue
        cid = str(conn.get("connection_id", ""))
        if cid in seen_conns:
            errors.append(f"duplicate_connection_id:{cid}")
        seen_conns.add(cid)
        if conn.get("source_node") == conn.get("target_node"):
            errors.append(f"self_loop_connection:{cid}")
        sp = conn.get("source_port_type")
        tp = conn.get("target_port_type")
        if sp and tp:
            try:
                errors.extend(
                    validate_port_compatibility(
                        TypedResourcePort(sp),
                        TypedResourcePort(tp),
                        relation_kind=str(conn.get("relation_kind", "physical")),
                    )
                )
            except ValueError as err:
                errors.append(f"invalid_port_type:{cid}:{err}")
    return errors


class CanonicalConfigManager:
    """Immutable revision lifecycle: draft -> validated -> approved -> published -> rolled_back."""

    def __init__(self, versions: list[ConfigVersion] | None = None) -> None:
        self._versions: dict[str, ConfigVersion] = {}
        self._order: list[str] = []
        for v in versions or []:
            self._versions[v.version_id] = v
            self._order.append(v.version_id)

    def create_draft(
        self,
        snapshot: dict[str, Any],
        *,
        version_id: str | None = None,
        parent_version_id: str | None = None,
        actor_id: str | None = None,
        now: datetime | None = None,
    ) -> ConfigVersion:
        stamp = as_utc(now or datetime.now(UTC)).isoformat()
        rev_hash = compute_revision_hash(snapshot)
        vid = version_id or f"cfg-{rev_hash[:12]}-{len(self._order) + 1}"
        _check_id(vid, "version_id")
        if vid in self._versions:
            raise ValueError(f"version_id already exists: {vid}")
        ver = ConfigVersion(
            version_id=vid,
            parent_version_id=parent_version_id or self.published_version_id,
            lifecycle_state=ConfigLifecycleState.DRAFT,
            revision_hash=rev_hash,
            created_at=stamp,
            actor_id=actor_id,
            snapshot=json.loads(json.dumps(snapshot)),
        )
        self._versions[vid] = ver
        self._order.append(vid)
        return ver

    def update_draft(self, version_id: str, snapshot: dict[str, Any]) -> ConfigVersion:
        current = self._require(version_id)
        if current.lifecycle_state is not ConfigLifecycleState.DRAFT:
            raise ValueError(f"cannot mutate {current.lifecycle_state.value} revision {version_id}; create a new draft")
        rev_hash = compute_revision_hash(snapshot)
        updated = ConfigVersion(
            version_id=current.version_id,
            parent_version_id=current.parent_version_id,
            lifecycle_state=ConfigLifecycleState.DRAFT,
            revision_hash=rev_hash,
            created_at=current.created_at,
            actor_id=current.actor_id,
            snapshot=json.loads(json.dumps(snapshot)),
            validation_errors=(),
        )
        self._versions[version_id] = updated
        return updated

    def validate(self, version_id: str) -> ConfigVersion:
        current = self._require(version_id)
        self._assert_transition(current.lifecycle_state, ConfigLifecycleState.VALIDATED)
        errors = tuple(validate_home_model_snapshot(current.snapshot))
        new_state = ConfigLifecycleState.DRAFT if errors else ConfigLifecycleState.VALIDATED
        updated = ConfigVersion(
            version_id=current.version_id,
            parent_version_id=current.parent_version_id,
            lifecycle_state=new_state,
            revision_hash=current.revision_hash,
            created_at=current.created_at,
            actor_id=current.actor_id,
            snapshot=current.snapshot,
            validation_errors=errors,
        )
        self._versions[version_id] = updated
        return updated

    def approve(self, version_id: str, *, actor_id: str) -> ConfigVersion:
        current = self._require(version_id)
        self._assert_transition(current.lifecycle_state, ConfigLifecycleState.APPROVED)
        if current.validation_errors:
            raise ValueError("cannot approve revision with validation errors")
        updated = ConfigVersion(
            version_id=current.version_id,
            parent_version_id=current.parent_version_id,
            lifecycle_state=ConfigLifecycleState.APPROVED,
            revision_hash=current.revision_hash,
            created_at=current.created_at,
            actor_id=actor_id,
            snapshot=current.snapshot,
        )
        self._versions[version_id] = updated
        return updated

    def publish(self, version_id: str, *, actor_id: str) -> ConfigVersion:
        current = self._require(version_id)
        self._assert_transition(current.lifecycle_state, ConfigLifecycleState.PUBLISHED)
        if current.validation_errors:
            raise ValueError("cannot publish revision with validation errors")
        # Mark previously published version as rolled_back only on explicit rollback,
        # keep historical published records immutable by cloning status only on rollback.
        updated = ConfigVersion(
            version_id=current.version_id,
            parent_version_id=current.parent_version_id,
            lifecycle_state=ConfigLifecycleState.PUBLISHED,
            revision_hash=current.revision_hash,
            created_at=current.created_at,
            actor_id=actor_id,
            snapshot=current.snapshot,
        )
        self._versions[version_id] = updated
        return updated

    def rollback(self, target_version_id: str, *, actor_id: str, now: datetime | None = None) -> ConfigVersion:
        target = self._require(target_version_id)
        if target.lifecycle_state not in (ConfigLifecycleState.PUBLISHED, ConfigLifecycleState.APPROVED, ConfigLifecycleState.ROLLED_BACK):
            raise ValueError("rollback target must be a previously approved or published revision")
        active = self.published_version
        if active is not None and active.version_id != target_version_id:
            self._versions[active.version_id] = ConfigVersion(
                version_id=active.version_id,
                parent_version_id=active.parent_version_id,
                lifecycle_state=ConfigLifecycleState.ROLLED_BACK,
                revision_hash=active.revision_hash,
                created_at=active.created_at,
                actor_id=actor_id,
                snapshot=active.snapshot,
            )
        new_id = f"rb-{target.revision_hash[:8]}-{len(self._order) + 1}"
        restored = ConfigVersion(
            version_id=new_id,
            parent_version_id=active.version_id if active else target.version_id,
            lifecycle_state=ConfigLifecycleState.PUBLISHED,
            revision_hash=target.revision_hash,
            created_at=as_utc(now or datetime.now(UTC)).isoformat(),
            actor_id=actor_id,
            snapshot=json.loads(json.dumps(target.snapshot)),
        )
        self._versions[new_id] = restored
        self._order.append(new_id)
        return restored

    @property
    def published_version(self) -> ConfigVersion | None:
        for vid in reversed(self._order):
            v = self._versions[vid]
            if v.lifecycle_state is ConfigLifecycleState.PUBLISHED:
                return v
        return None

    @property
    def published_version_id(self) -> str | None:
        pub = self.published_version
        return pub.version_id if pub else None

    def list_versions(self) -> list[ConfigVersion]:
        return [self._versions[vid] for vid in reversed(self._order)]

    def _require(self, version_id: str) -> ConfigVersion:
        if version_id not in self._versions:
            raise ValueError(f"unknown config version_id: {version_id}")
        return self._versions[version_id]

    @staticmethod
    def _assert_transition(current: ConfigLifecycleState, target: ConfigLifecycleState) -> None:
        if target not in _ALLOWED_TRANSITIONS[current]:
            raise ValueError(f"invalid lifecycle transition {current.value} -> {target.value}")
