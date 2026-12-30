"""Standalone import shim exposing stdlib-only ``ehx_core`` without HA Core/probatio.

Redirects ``__path__`` to ``custom_components/effihavex_ai/ehx_core`` so the
HAOS Add-on MVP and offline tooling share the exact single source of truth
without importing ``custom_components``, ``homeassistant``, or ``probatio``.

Inside Docker images built from ``effihavex_ai/Dockerfile``, the canonical
directory is copied directly to ``/app/ehx_core/``.
"""

from __future__ import annotations

from pathlib import Path

_CANONICAL_CORE = Path(__file__).resolve().parents[1] / "custom_components" / "effihavex_ai" / "ehx_core"
if not _CANONICAL_CORE.is_dir():
    raise ImportError(f"Canonical ehx_core directory not found: {_CANONICAL_CORE}")

__path__ = [str(_CANONICAL_CORE)]

from .contracts import OperatingMode  # noqa: E402
from .counters import CounterDelta, CounterPolicy, CounterStatus, MeterBoundary, analyze_counter  # noqa: E402
from .devices import DeviceCapability, DeviceCapabilityRegistry, DeviceProfile, DeviceProfileRegistry  # noqa: E402
from .discovery import EntityMetadata, MappingConflict, MappingSuggestion, SuggestedCapability, suggest_entity_mapping  # noqa: E402
from .engineering import Dimension, Polarity, Quantity, Unit, finite_decimal, split_signed_flow  # noqa: E402
from .events import Event, EventBus, EventType, PublishStatus  # noqa: E402
from .measurements import (  # noqa: E402
    DeviceState,
    Measurement,
    MeasurementKind,
    MeasurementPolicy,
    MeasurementQuality,
    QualityFlag,
    RawMeasurement,
    normalize_measurement,
)
from .quality_series import CoverageReport, HampelAssessment, assess_hampel, historical_coverage  # noqa: E402
from .temporal import TimeInterval, align_timestamp, as_utc, interval_energy, local_day  # noqa: E402
from .topology import EnergyBalance, EnergyTopology, FlowReading, node_balance  # noqa: E402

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
    "finite_decimal",
    "historical_coverage",
    "interval_energy",
    "local_day",
    "node_balance",
    "normalize_measurement",
    "split_signed_flow",
    "suggest_entity_mapping",
]
