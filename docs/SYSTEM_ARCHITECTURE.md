# System Architecture

## 1. High-Level Layers
1. **Home Assistant Integration Layer:** Native auth first (external token mode optional), entity/device/area/floor discovery, service schema inspection.
2. **Canonical Home Model & Versioned Store:** Single source of truth for topology, capabilities, bindings, tariffs, policies, and provenance (`draft -> validate -> approve -> publish -> rollback`).
3. **Telemetry & Data Quality Engine:** Periodic + event-driven ingestion, unit normalization, sign conventions, virtual sensors with uncertainty propagation, calibration versioning.
4. **Intelligence & Compute Tier (Off HA Event Loop):** Forecasting API, adaptive learning (physical RC, statistical, rule-based, ML), hierarchical optimizer, simulation/backtesting sandbox. Evaluate optional local companion add-on for heavy MILP/simulation workloads on Intel N100 hosts.
5. **Safety & Control Gateway:** Mandatory arbitration layer for all actuator commands (manual, automation, AI) enforcing `L0`–`L4` permissions, hard constraints, rate limits, stale-data rejection, and emergency pause.
6. **Frontend (Warm Sand & Indigo):** Reusable SVG, Canvas, WebGL (client-side with 2D fallback), charting, and node-editor components.
