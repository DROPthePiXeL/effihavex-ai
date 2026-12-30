"""Capability-specific data readiness assessments for EHX-215."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from math import isfinite

from .contracts import SCHEMA_VERSION, required_text, validate_schema
from .engineering import Quantity, Unit
from .measurements import Measurement, MeasurementKind, QualityFlag
from .temporal import as_utc

DEFAULT_MAX_INPUT_SKEW = timedelta(seconds=10)


class ReadinessCapability(StrEnum):
    FLEXIBLE_LOAD_ADVISORY = "flexible_load_advisory"
    BATTERY_ADVISORY = "battery_advisory"
    PV_FORECASTING = "pv_forecasting"
    CONSUMPTION_FORECASTING = "consumption_forecasting"
    PRICE_OPTIMIZATION = "price_optimization"
    BATTERY_OPTIMIZATION = "battery_optimization"
    THERMAL_OPTIMIZATION = "thermal_optimization"
    BUILDING_DIGITAL_TWIN = "building_digital_twin"
    HEAT_PUMP_COP = "heat_pump_cop"
    BATTERY_SOH = "battery_soh"
    NILM = "nilm"
    ADAPTIVE_LEARNING = "adaptive_learning"
    INVESTMENT_ANALYSIS = "investment_analysis"
    SHADOW_MODE = "shadow_mode"
    ASSISTED_CONTROL = "assisted_control"
    AUTONOMOUS_CONTROL = "autonomous_control"


class ReadinessDimension(StrEnum):
    CONFIGURATION = "configuration"
    SENSOR_AVAILABILITY = "sensor_availability"
    FRESHNESS = "freshness"
    HISTORICAL_COVERAGE = "historical_coverage"
    SAMPLING_RESOLUTION = "sampling_resolution"
    MEASUREMENT_VALIDITY = "measurement_validity"
    UNITS = "units"
    SYNCHRONIZATION = "synchronization"
    ENERGY_TOPOLOGY = "energy_topology"
    MODEL_IDENTIFICATION = "model_identification"
    FORECAST_ACCURACY = "forecast_accuracy"
    DEVICE_PROFILE = "device_profile"
    SAFETY = "safety"
    COMPUTE = "compute"
    TARIFF = "tariff"
    OWNER_AUTHORIZATION = "owner_authorization"


class ReadinessCode(StrEnum):
    CONFIGURATION_REQUIRED = "configuration_required"
    MISSING_MEASUREMENT = "missing_measurement"
    INVALID_MEASUREMENT = "invalid_measurement"
    STALE_MEASUREMENT = "stale_measurement"
    FUTURE_MEASUREMENT = "future_measurement"
    CONFIGURATION_REVISION_MISMATCH = "configuration_revision_mismatch"
    INCOHERENT_MEASUREMENTS = "incoherent_measurements"
    EVIDENCE_MISSING = "evidence_missing"
    EVIDENCE_INSUFFICIENT = "evidence_insufficient"
    EVIDENCE_SCOPE_MISMATCH = "evidence_scope_mismatch"
    EVIDENCE_FUTURE = "evidence_future"
    EVIDENCE_EXPIRED = "evidence_expired"
    CONTROL_UNAVAILABLE = "control_unavailable"


class SignalRole(StrEnum):
    GRID_POWER = "grid_power"
    GRID_IMPORT = "grid_import"
    GRID_EXPORT = "grid_export"
    BATTERY_POWER = "battery_power"
    SOC = "soc"


@dataclass(frozen=True, slots=True)
class ReadinessIssue:
    dimension: ReadinessDimension
    code: ReadinessCode
    signal: SignalRole | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "dimension", ReadinessDimension(self.dimension))
        object.__setattr__(self, "code", ReadinessCode(self.code))
        if self.signal is not None:
            object.__setattr__(self, "signal", SignalRole(self.signal))

    def as_dict(self) -> dict[str, str | None]:
        return {"dimension": self.dimension.value, "code": self.code.value,
                "signal": self.signal.value if self.signal is not None else None}


@dataclass(frozen=True, slots=True)
class ReadinessReport:
    capability: ReadinessCapability
    evaluated_at: datetime
    configuration_revision: str
    issues: tuple[ReadinessIssue, ...]
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        required_text(self.configuration_revision, "configuration_revision")
        object.__setattr__(self, "capability", ReadinessCapability(self.capability))
        object.__setattr__(self, "evaluated_at", as_utc(self.evaluated_at))
        object.__setattr__(self, "issues", tuple(self.issues))

    @property
    def ready(self) -> bool:
        return not self.issues

    def as_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "capability": self.capability.value,
            "status": "ready" if self.ready else "blocked",
            "evaluated_at": self.evaluated_at.isoformat(),
            "configuration_revision": self.configuration_revision,
            "issues": [issue.as_dict() for issue in self.issues],
        }


@dataclass(frozen=True, slots=True)
class SplitGridPower:
    """Normalized import and export readings at the same grid connection."""

    import_power: Measurement | None
    export_power: Measurement | None


@dataclass(frozen=True, slots=True)
class SplitGridAssessment:
    """Net grid power with source provenance, or the issues that block it."""

    issues: tuple[ReadinessIssue, ...]
    net: Quantity | None = None
    observed_at: datetime | None = None
    derived_from: tuple[str, ...] = ()


GridPower = Measurement | SplitGridPower | None
_Inputs = tuple[tuple[Measurement | None, Unit, SignalRole], ...]
_DIRECTED_GRID_ROLES = {SignalRole.GRID_IMPORT, SignalRole.GRID_EXPORT}


_ROLES = {
    "flexible_load": ReadinessCapability.FLEXIBLE_LOAD_ADVISORY,
    "battery": ReadinessCapability.BATTERY_ADVISORY,
}


def _reading_issue(
    reading: Measurement | None, unit: Unit, role: SignalRole, revision: str,
    now: datetime, max_age: timedelta,
) -> ReadinessIssue | None:
    if reading is None:
        return ReadinessIssue(ReadinessDimension.SENSOR_AVAILABILITY, ReadinessCode.MISSING_MEASUREMENT, role)
    if reading.raw.configuration_revision != revision:
        return ReadinessIssue(ReadinessDimension.CONFIGURATION, ReadinessCode.CONFIGURATION_REVISION_MISMATCH, role)
    observed_at = reading.observed_at
    flags = reading.quality.flags
    if (QualityFlag.FUTURE in flags or reading.evaluated_at > now
            or observed_at is not None and observed_at > now):
        return ReadinessIssue(ReadinessDimension.FRESHNESS, ReadinessCode.FUTURE_MEASUREMENT, role)
    if QualityFlag.STALE in flags or observed_at is not None and now - observed_at >= max_age:
        return ReadinessIssue(ReadinessDimension.FRESHNESS, ReadinessCode.STALE_MEASUREMENT, role)
    if QualityFlag.INCORRECT_UNIT in flags or reading.quantity is not None and reading.quantity.unit is not unit:
        return ReadinessIssue(ReadinessDimension.UNITS, ReadinessCode.INVALID_MEASUREMENT, role)
    if flags & {QualityFlag.MISSING, QualityFlag.UNKNOWN, QualityFlag.UNAVAILABLE}:
        return ReadinessIssue(ReadinessDimension.SENSOR_AVAILABILITY, ReadinessCode.INVALID_MEASUREMENT, role)
    if (reading.quality.kind is not MeasurementKind.MEASURED or reading.quantity is None
            or observed_at is None or not isfinite(reading.quantity.value)
            or role is SignalRole.SOC and not 0 <= reading.quantity.value <= 100
            or role in _DIRECTED_GRID_ROLES and reading.quantity.value < 0):
        return ReadinessIssue(ReadinessDimension.MEASUREMENT_VALIDITY, ReadinessCode.INVALID_MEASUREMENT, role)
    return None


def _grid_inputs(grid: GridPower) -> _Inputs:
    if isinstance(grid, SplitGridPower):
        return (
            (grid.import_power, Unit.KW, SignalRole.GRID_IMPORT),
            (grid.export_power, Unit.KW, SignalRole.GRID_EXPORT),
        )
    return ((grid, Unit.KW, SignalRole.GRID_POWER),)


def _assess_live_inputs(
    inputs: _Inputs, revision: str, now: datetime, max_age: timedelta,
    max_input_skew: timedelta, *, configuration_valid: bool = True,
) -> tuple[ReadinessIssue, ...]:
    issues: list[ReadinessIssue] = []
    if not configuration_valid:
        issues.append(ReadinessIssue(ReadinessDimension.CONFIGURATION, ReadinessCode.CONFIGURATION_REQUIRED))

    for reading, unit, role in inputs:
        issue = _reading_issue(reading, unit, role, revision, now, max_age)
        if issue is not None:
            issues.append(issue)

    if not issues and len(inputs) > 1:
        stamps: list[datetime] = []
        signal_ids: set[str] = set()
        measurement_ids: set[str] = set()
        for reading, _, _ in inputs:
            assert reading is not None and reading.observed_at is not None
            stamps.append(reading.observed_at)
            signal_ids.add(reading.raw.signal_id)
            measurement_ids.add(reading.measurement_id)
        is_split = inputs[0][2] is SignalRole.GRID_IMPORT
        if (len(signal_ids) != len(inputs) or max(stamps) - min(stamps) > max_input_skew
                or is_split and len(measurement_ids) != len(inputs)):
            issues.append(ReadinessIssue(ReadinessDimension.SYNCHRONIZATION, ReadinessCode.INCOHERENT_MEASUREMENTS))

    return tuple(issues)


def assess_split_grid_power(
    grid: SplitGridPower, *, configuration_revision: str, now: datetime, max_age: timedelta,
    max_input_skew: timedelta = DEFAULT_MAX_INPUT_SKEW,
) -> SplitGridAssessment:
    """Compose the valid directed kW magnitudes as positive-import net grid power."""
    required_text(configuration_revision, "configuration_revision")
    if max_age <= timedelta() or max_input_skew < timedelta():
        raise ValueError("invalid advisory readiness policy")
    issues = _assess_live_inputs(
        _grid_inputs(grid), configuration_revision, as_utc(now), max_age, max_input_skew,
    )
    if issues:
        return SplitGridAssessment(issues)

    inbound, outbound = grid.import_power, grid.export_power
    assert inbound is not None and inbound.quantity is not None and inbound.observed_at is not None
    assert outbound is not None and outbound.quantity is not None and outbound.observed_at is not None
    return SplitGridAssessment(
        (), Quantity(inbound.quantity.value - outbound.quantity.value, Unit.KW),
        min(inbound.observed_at, outbound.observed_at), (inbound.measurement_id, outbound.measurement_id),
    )


def assess_advisory_readiness(
    grid: GridPower, battery_power: Measurement | None = None, soc: Measurement | None = None,
    *, strategy: str, configuration_revision: str, now: datetime, max_age: timedelta,
    max_input_skew: timedelta = DEFAULT_MAX_INPUT_SKEW, configuration_valid: bool = True,
) -> ReadinessReport:
    """Use EHX-215 normalized observations to gate one live read-only strategy."""
    if strategy not in _ROLES:
        raise ValueError("unsupported advisory strategy")
    if type(configuration_valid) is not bool or max_age <= timedelta() or max_input_skew < timedelta():
        raise ValueError("invalid advisory readiness policy")
    now = as_utc(now)
    capability = _ROLES[strategy]
    inputs = _grid_inputs(grid)
    if capability is ReadinessCapability.BATTERY_ADVISORY:
        inputs += ((battery_power, Unit.KW, SignalRole.BATTERY_POWER), (soc, Unit.PERCENT, SignalRole.SOC))
    issues = _assess_live_inputs(
        inputs, configuration_revision, now, max_age, max_input_skew, configuration_valid=configuration_valid,
    )
    return ReadinessReport(capability, now, configuration_revision, issues)


@dataclass(frozen=True, slots=True)
class CapabilityEvidence:
    """A prerequisite result from its owning engine, tied to a revision and time."""

    capability: ReadinessCapability
    dimension: ReadinessDimension
    reference: str
    configuration_revision: str
    evaluated_at: datetime
    sufficient: bool
    valid_until: datetime | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        object.__setattr__(self, "capability", ReadinessCapability(self.capability))
        object.__setattr__(self, "dimension", ReadinessDimension(self.dimension))
        required_text(self.reference, "reference")
        required_text(self.configuration_revision, "configuration_revision")
        if type(self.sufficient) is not bool:
            raise ValueError("evidence sufficiency must be boolean")
        evaluated_at = as_utc(self.evaluated_at)
        object.__setattr__(self, "evaluated_at", evaluated_at)
        if self.valid_until is not None:
            valid_until = as_utc(self.valid_until)
            if valid_until <= evaluated_at:
                raise ValueError("evidence validity must extend past evaluation")
            object.__setattr__(self, "valid_until", valid_until)


_SIGNALS = (
    ReadinessDimension.SENSOR_AVAILABILITY, ReadinessDimension.MEASUREMENT_VALIDITY, ReadinessDimension.UNITS,
)
_RECORDED = (*_SIGNALS, ReadinessDimension.HISTORICAL_COVERAGE, ReadinessDimension.SAMPLING_RESOLUTION)
_MODEL = (*_RECORDED, ReadinessDimension.MODEL_IDENTIFICATION, ReadinessDimension.COMPUTE)
_FORECAST = (*_MODEL, ReadinessDimension.FORECAST_ACCURACY)
_OPTIMIZE = (
    *_SIGNALS, ReadinessDimension.FRESHNESS, ReadinessDimension.ENERGY_TOPOLOGY,
    ReadinessDimension.SAFETY, ReadinessDimension.COMPUTE,
)
_CONTROL = (*_OPTIMIZE, ReadinessDimension.DEVICE_PROFILE, ReadinessDimension.OWNER_AUTHORIZATION)
_PREREQUISITES = {
    ReadinessCapability.PV_FORECASTING: _FORECAST,
    ReadinessCapability.CONSUMPTION_FORECASTING: _FORECAST,
    ReadinessCapability.PRICE_OPTIMIZATION: (*_OPTIMIZE, ReadinessDimension.TARIFF),
    ReadinessCapability.BATTERY_OPTIMIZATION: (*_OPTIMIZE, ReadinessDimension.DEVICE_PROFILE),
    ReadinessCapability.THERMAL_OPTIMIZATION: (*_OPTIMIZE, ReadinessDimension.MODEL_IDENTIFICATION),
    ReadinessCapability.BUILDING_DIGITAL_TWIN: (*_MODEL, ReadinessDimension.ENERGY_TOPOLOGY),
    ReadinessCapability.HEAT_PUMP_COP: (*_RECORDED, ReadinessDimension.ENERGY_TOPOLOGY),
    ReadinessCapability.BATTERY_SOH: (*_MODEL, ReadinessDimension.DEVICE_PROFILE),
    ReadinessCapability.NILM: (*_MODEL, ReadinessDimension.ENERGY_TOPOLOGY),
    ReadinessCapability.ADAPTIVE_LEARNING: (*_FORECAST, ReadinessDimension.SAFETY),
    ReadinessCapability.INVESTMENT_ANALYSIS: (*_RECORDED, ReadinessDimension.TARIFF, ReadinessDimension.ENERGY_TOPOLOGY),
    ReadinessCapability.SHADOW_MODE: _OPTIMIZE,
    ReadinessCapability.ASSISTED_CONTROL: _CONTROL,
    ReadinessCapability.AUTONOMOUS_CONTROL: (*_CONTROL, ReadinessDimension.MODEL_IDENTIFICATION),
}


def assess_capability_readiness(
    capability: ReadinessCapability, evidence: Mapping[ReadinessDimension, CapabilityEvidence],
    *, configuration_revision: str, now: datetime,
) -> ReadinessReport:
    """Gate each prerequisite with owner-engine evidence. This grants no control authority."""
    capability = ReadinessCapability(capability)
    if capability not in _PREREQUISITES:
        raise ValueError("live advisory readiness requires normalized observations")
    now = as_utc(now)
    issues: list[ReadinessIssue] = []
    for dimension in _PREREQUISITES[capability]:
        assessment = evidence.get(dimension)
        if assessment is None:
            code = ReadinessCode.EVIDENCE_MISSING
        elif assessment.capability is not capability or assessment.dimension is not dimension:
            code = ReadinessCode.EVIDENCE_SCOPE_MISMATCH
        elif assessment.configuration_revision != configuration_revision:
            code = ReadinessCode.CONFIGURATION_REVISION_MISMATCH
        elif assessment.evaluated_at > now:
            code = ReadinessCode.EVIDENCE_FUTURE
        elif assessment.valid_until is not None and assessment.valid_until <= now:
            code = ReadinessCode.EVIDENCE_EXPIRED
        elif not assessment.sufficient:
            code = ReadinessCode.EVIDENCE_INSUFFICIENT
        else:
            continue
        issues.append(ReadinessIssue(dimension, code))
    if capability in (ReadinessCapability.ASSISTED_CONTROL, ReadinessCapability.AUTONOMOUS_CONTROL):
        issues.append(ReadinessIssue(ReadinessDimension.SAFETY, ReadinessCode.CONTROL_UNAVAILABLE))
    return ReadinessReport(capability, now, configuration_revision, tuple(issues))
