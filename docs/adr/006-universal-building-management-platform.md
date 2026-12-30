# ADR-006: Universal Building Management Platform (WP10)

- **Status:** Accepted (WP10 product vision correction)
- **Date:** 2026-12-24
- **Context:** EffiHavex AI evolved heavily around electrical PV, battery storage, and tariff optimization. Owner review during real Home Assistant testing confirmed that this narrowed the original vision: EffiHavex AI must act as a modular, local-first, multi-utility **Intelligent Building Management & Optimization System (BMS)** for residential buildings, useful even without PV, battery, heat pump, EV, or an optional Tier B worker.

## Decisions

1. **Canonical Universal Building Model (`ehx_core/building_model.py`):**
   - Represents property, building, floor, room, thermal zone, installation, device, and typed relationships (14 relation types across electricity, heat, water, gas, air, comfort, and control).
   - Unknown physical parameters are first-class (`None` / `"unknown"`); users are never forced to supply thermal resistance or capacitance up front.
   - `UniversalBuildingModel.to_spatial_scene()` preserves backward compatibility with existing Digital Twin / `SpatialScene` foundations.
   - Non-destructive migration (`migrate_legacy_advisory(...)`) imports existing advisory and telemetry mappings without losing data.

2. **Multi-utility analytics (`ehx_core/multi_utility.py`):**
   - Adds Water, Gas/Fuel, Comfort, Lighting/Devices, Anomaly Detection, Unified Recommendations, Autonomy Levels (`L0–L3`, with `L3` permanently locked in dev builds), Dry-Run Control Proposal Validation (`physical_execution_allowed = False`), Dynamic Module Lifecycle Resolution, and Multi-Domain What-If simulation.
   - All modules remain Python stdlib-only inside `ehx_core`.

3. **Flexible Load is a device capability, not a global strategy:**
   - New building configuration models `flexible_load` as a per-device capability (`capabilities: ["flexible_load"]`).
   - Existing `strategy = "flexible_load"` in legacy advisory settings is preserved solely for backward compatibility with existing configurations and regression tests.

4. **Dynamic panel asset serving (`advisory_panel.py`):**
   - Replaced the hardcoded 8-file `_ASSET_FILES` allowlist with deterministic directory discovery (`_discover_asset_files()`), preventing HTTP 404 failures for lazy ESM modules and stylesheets inside real Home Assistant instances.

5. **Non-actuating safety invariant unchanged:**
   - `physical_control_supported = false` remains enforced across Tier A, Tier B, WebSocket APIs, and the UI.

## Consequences

- Buildings without PV, batteries, heat pumps, or workers obtain immediate value (room comfort, water/gas tracking, anomaly indicators, relationship mapping, and unified recommendations).
- Unconfigured domains stay hidden or marked unconfigured instead of displaying fabricated values.
- Existing S1/S2, forecasting, Polish market, battery health, meter intelligence, and thermal modules remain intact and plug into the same building graph.
