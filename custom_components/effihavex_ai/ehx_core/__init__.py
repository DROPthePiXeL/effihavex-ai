"""Pure Python engineering and integration contracts shared within EffiHavex."""

from .contracts import OperatingMode
from .counters import CounterDelta, CounterPolicy, CounterStatus, MeterBoundary, analyze_counter
from .devices import DeviceCapability, DeviceCapabilityRegistry, DeviceProfile, DeviceProfileRegistry
from .discovery import EntityMetadata, MappingConflict, MappingSuggestion, SuggestedCapability, suggest_entity_mapping
from .engineering import Dimension, Polarity, Quantity, Unit, split_signed_flow
from .events import Event, EventBus, EventType, PublishStatus
from .measurements import (
    DeviceState,
    Measurement,
    MeasurementKind,
    MeasurementPolicy,
    MeasurementQuality,
    QualityFlag,
    RawMeasurement,
    normalize_measurement,
)
from .quality_series import CoverageReport, HampelAssessment, assess_hampel, historical_coverage
from .temporal import TimeInterval, align_timestamp, as_utc, interval_energy, local_day
from .topology import EnergyBalance, EnergyTopology, FlowReading, node_balance

__all__ = [
    "CounterDelta",
    "CounterPolicy",
    "CounterStatus",
    "CoverageReport",
    "DeviceCapability",
    "DeviceCapabilityRegistry",
    "DeviceProfile",
    "DeviceProfileRegistry",
    "DeviceState",
    "Dimension",
    "EnergyBalance",
    "EnergyTopology",
    "EntityMetadata",
    "Event",
    "EventBus",
    "EventType",
    "FlowReading",
    "HampelAssessment",
    "MappingConflict",
    "MappingSuggestion",
    "Measurement",
    "MeasurementKind",
    "MeasurementPolicy",
    "MeasurementQuality",
    "MeterBoundary",
    "OperatingMode",
    "Polarity",
    "PublishStatus",
    "QualityFlag",
    "Quantity",
    "RawMeasurement",
    "SuggestedCapability",
    "TimeInterval",
    "Unit",
    "align_timestamp",
    "analyze_counter",
    "as_utc",
    "assess_hampel",
    "historical_coverage",
    "interval_energy",
    "local_day",
    "node_balance",
    "normalize_measurement",
    "split_signed_flow",
    "suggest_entity_mapping",
]
