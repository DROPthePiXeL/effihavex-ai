"""Conservative, read-only mapping suggestions from entity registry snapshots."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from .contracts import SCHEMA_VERSION, required_text, validate_schema
from .devices import CapabilityAccess
from .engineering import Dimension, Unit, finite_decimal


class SuggestedCapability(StrEnum):
    POWER = "power"
    CUMULATIVE_ENERGY = "cumulative_energy"
    ENERGY_READING = "energy_reading"
    TEMPERATURE = "temperature"
    CURRENT = "current"
    VOLTAGE = "voltage"
    BATTERY_LEVEL = "battery_level"


class MappingConflict(StrEnum):
    UNKNOWN_DEVICE_CLASS = "unknown_device_class"
    UNIT_MISMATCH = "unit_mismatch"
    UNDECLARED_UNIT = "undeclared_unit"
    ENERGY_SEMANTICS_UNCONFIRMED = "energy_semantics_unconfirmed"
    ELECTRICAL_DIRECTION_UNCONFIRMED = "electrical_direction_unconfirmed"


@dataclass(frozen=True, slots=True)
class EntityMetadata:
    entity_id: str
    unit: str | None = None
    device_class: str | None = None
    state_class: str | None = None
    device_id: str | None = None
    area_id: str | None = None
    name: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        required_text(self.entity_id, "entity_id")
        domain, _, object_id = self.entity_id.partition(".")
        if not domain or not object_id:
            raise ValueError("entity_id must declare a domain and object ID")


@dataclass(frozen=True, slots=True)
class MappingSuggestion:
    entity: EntityMetadata
    capability: SuggestedCapability
    unit: Unit
    confidence: Decimal
    rationale: tuple[str, ...]
    conflicts: tuple[MappingConflict, ...]
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        confidence = finite_decimal(self.confidence)
        if not 0 <= confidence <= 1:
            raise ValueError("mapping confidence must be between zero and one")
        rationale = tuple(self.rationale)
        for reason in rationale:
            required_text(reason, "rationale")
        object.__setattr__(self, "capability", SuggestedCapability(self.capability))
        object.__setattr__(self, "unit", Unit(self.unit))
        object.__setattr__(self, "confidence", confidence)
        object.__setattr__(self, "rationale", rationale)
        object.__setattr__(self, "conflicts", tuple(MappingConflict(item) for item in self.conflicts))

    @property
    def access(self) -> CapabilityAccess:
        return CapabilityAccess.READ


_DEVICE_CLASSES = {
    "power": Dimension.POWER,
    "energy": Dimension.ENERGY,
    "temperature": Dimension.TEMPERATURE,
    "current": Dimension.CURRENT,
    "voltage": Dimension.VOLTAGE,
    "battery": Dimension.PERCENTAGE,
}
_DIMENSIONS = {
    Dimension.POWER: (SuggestedCapability.POWER, Unit.KW),
    Dimension.ENERGY: (SuggestedCapability.ENERGY_READING, Unit.KWH),
    Dimension.TEMPERATURE: (SuggestedCapability.TEMPERATURE, Unit.CELSIUS),
    Dimension.CURRENT: (SuggestedCapability.CURRENT, Unit.AMPERE),
    Dimension.VOLTAGE: (SuggestedCapability.VOLTAGE, Unit.VOLT),
    Dimension.PERCENTAGE: (SuggestedCapability.BATTERY_LEVEL, Unit.PERCENT),
}


def suggest_entity_mapping(entity: EntityMetadata) -> MappingSuggestion | None:
    """Use explicit metadata to classify only sensor domains and common units."""
    if entity.entity_id.partition(".")[0] != "sensor":
        return None
    try:
        observed_unit = Unit(entity.unit)
    except ValueError:
        observed_unit = None
    declared = _DEVICE_CLASSES.get(entity.device_class) if entity.device_class else None
    if declared is None:
        if observed_unit is None or observed_unit is Unit.PERCENT:
            return None
        dimension = observed_unit.dimension
    else:
        dimension = declared
    capability, unit = _DIMENSIONS[dimension]
    conflicts: list[MappingConflict] = []
    rationale: list[str] = []
    if declared is not None:
        rationale.append("The registry declares a supported device class.")
    if observed_unit is None:
        conflicts.append(MappingConflict.UNDECLARED_UNIT)
        confidence = Decimal("0.40")
    elif observed_unit.dimension is not dimension:
        conflicts.append(MappingConflict.UNIT_MISMATCH)
        confidence = Decimal("0.20")
    else:
        rationale.append("The reported unit matches the engineering dimension.")
        confidence = Decimal("0.95" if declared else "0.60")
    if declared is None and entity.device_class is not None:
        conflicts.append(MappingConflict.UNKNOWN_DEVICE_CLASS)
        confidence = min(confidence, Decimal("0.45"))

    if dimension is Dimension.ENERGY:
        if entity.state_class == "total_increasing":
            capability = SuggestedCapability.CUMULATIVE_ENERGY
            rationale.append("The state class identifies an increasing energy total.")
        else:
            conflicts.append(MappingConflict.ENERGY_SEMANTICS_UNCONFIRMED)
            confidence = min(confidence, Decimal("0.70"))
    if dimension in (Dimension.POWER, Dimension.ENERGY):
        conflicts.append(MappingConflict.ELECTRICAL_DIRECTION_UNCONFIRMED)

    return MappingSuggestion(entity, capability, unit, confidence, tuple(rationale), tuple(conflicts))
