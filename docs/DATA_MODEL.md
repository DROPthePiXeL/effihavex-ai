# Canonical Home Model (Data Model)

## 1. Core Entities
- `InstallationProfile`, `Building`, `Floor`, `Room`, `ThermalZone`, `GeometryAsset`
- `BuildingEnvelopeMaterial`, `Device`, `EntityBinding`, `DeviceCapability`
- `TypedResourcePort`, `Connection`, `ResourceMeter`, `MeasurementBoundary`
- `ControlRelationship`, `LearnedRelationship`, `ValidatedCausalRelationship`
- `TariffContract`, `UserPreference`, `SafetyConstraint`, `AutonomyACL`
- `ProvenanceRecord`, `CalibrationVersion`, `ConfigVersion`, `ModelVersion`

## 2. Typed Resource Ports
- `single_phase_ac`, `three_phase_ac`, `dc`
- `heating_water` (closed-loop), `potable_water` (domestic), `wastewater`
- `refrigerant`, `ventilation_air`, `gas_fuel`, `liquid_fuel`
- `communication`, `logical_control`

## 3. Epistemic Attributes
- `provenance`: `measured | configured | calculated | inferred | estimated | predicted`
- `state`: `fresh | stale | unavailable | invalid`
- `capability`: `read | write | supported_commands | hardware_qualified`
- `autonomy`: `L0 | L1 | L2 | L3 | L4`
