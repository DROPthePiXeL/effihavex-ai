from decimal import Decimal

import pytest

from custom_components.effihavex_ai.ehx_core import (
    EntityMetadata,
    MappingConflict,
    SuggestedCapability,
    Unit,
    suggest_entity_mapping,
)
from custom_components.effihavex_ai.ehx_core.devices import CapabilityAccess


def test_suggests_read_only_canonical_energy_with_direction_left_for_confirmation():
    entity = EntityMetadata("sensor.grid_meter", "Wh", "energy", "total_increasing", "meter-id", "garage")
    result = suggest_entity_mapping(entity)
    assert result is not None
    assert result.entity is entity
    assert result.capability is SuggestedCapability.CUMULATIVE_ENERGY
    assert result.unit is Unit.KWH
    assert result.access is CapabilityAccess.READ
    assert result.confidence == Decimal("0.95")
    assert result.conflicts == (MappingConflict.ELECTRICAL_DIRECTION_UNCONFIRMED,)
    assert result.rationale


def test_generic_energy_total_is_not_assumed_to_be_an_increasing_meter():
    result = suggest_entity_mapping(EntityMetadata("sensor.solar_energy", "kWh", "energy", "total"))
    assert result is not None
    assert result.capability is SuggestedCapability.ENERGY_READING
    assert MappingConflict.ENERGY_SEMANTICS_UNCONFIRMED in result.conflicts


def test_conflicting_unit_reduces_confidence_and_emits_specific_flag():
    result = suggest_entity_mapping(EntityMetadata("sensor.thermal", "V", "temperature"))
    assert result is not None
    assert result.capability is SuggestedCapability.TEMPERATURE
    assert result.unit is Unit.CELSIUS
    assert result.confidence == Decimal("0.20")
    assert result.conflicts == (MappingConflict.UNIT_MISMATCH,)


def test_suggestion_from_a_supported_unit_remains_provisional():
    result = suggest_entity_mapping(EntityMetadata("sensor.unknown_load", "W", "unexpected_class"))
    assert result is not None
    assert result.capability is SuggestedCapability.POWER
    assert result.confidence == Decimal("0.45")
    assert MappingConflict.UNKNOWN_DEVICE_CLASS in result.conflicts


@pytest.mark.parametrize("entity_id,unit", [("switch.load", "kW"), ("sensor.battery_percent", "%"), ("sensor.unknown", None)])
def test_ambiguous_units_and_control_domains_have_no_suggestion(entity_id, unit):
    assert suggest_entity_mapping(EntityMetadata(entity_id, unit)) is None
