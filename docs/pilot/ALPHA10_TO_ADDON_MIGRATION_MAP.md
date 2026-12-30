# Alpha.10 → HAOS Add-on `0.2.0-mvp.1` Migration Map

This document records the forensic audit reconciling **`0.11.0-alpha.10`** (`archive/alpha10-custom-component` at commit `e190a89`, tag `v0.11.0-alpha.10-pre-addon`, source under `custom_components/effihavex_ai/`) with the standalone **`EffiHavex AI` HAOS Add-on `0.2.0-mvp.1`** (`effihavex_ai/` on branch `feat/haos-addon-mvp`).

---

## 1. Core Architectural & Product Comparison

| Dimension | `0.11.0-alpha.10` (`custom_component`) | HAOS Add-on `0.2.0-mvp.1` (`effihavex_ai/`) |
| --- | --- | --- |
| Deployment model | HA Core `custom_component` + optional Tier B worker | Standalone HAOS Add-on + Ingress (`python:3.12-slim`) |
| Coupling | Depends on HA Core / `probatio` internals | Pure Python stdlib + `tzdata`; reads HA strictly via Supervisor REST/WS |
| Autonomy lock | `physical_control_supported = false` | Locked `L0_read_only`; `ReadOnlyViolationError` fail-closed guard |
| Persistence | HA Storage / SQLite inside HA Core | Dedicated WAL SQLite `STRICT` DB (`/data/effihavex_mvp.sqlite3`, schema `v3`) |
| Domain core | `custom_components/effihavex_ai/ehx_core/` (67 modules) | Vendored `effihavex_ai/vendor/ehx_core/` (64 modules, zero HA/bloat) |
| Frontend | 34 panel views + monolithic `advisory-panel.js` + 3D/GLB/editor | 6 cohesive zero-build ESM views under `effihavex_ai/ui/` (Warm Sand & Indigo) |
| Localization | `panel/i18n.js` (PL/EN) | Full PL/EN dictionaries (`ui/locales/pl.json`, `en.json`) + persisted SQLite switcher |
| Resource budget | Shared with HA Core event loop | Dedicated container, 1 compute thread default, RSS target `< 256 MB` (peak `< 512 MB`) |

### Preserved Core Product Assumptions
1. **The 5 EffiHavex MVP questions:**
   - How much energy will the building consume tomorrow (`P50` and `P10–P90` uncertainty band)?
   - How much will the monthly electricity bill be (tariff breakdown, variable vs. fixed, export credit)?
   - How accurate is the local model vs. the week-ago baseline (`WAPE`, `MAE`, `RMSE`, `MBE`, `Bias %`, zero future leakage)?
   - What is the quality and topology of discovered sources (duplicates excluded, PV night sleep separated from real gaps)?
   - Why is automation still locked at `L0` and what are the objective readiness gates & host resource footprints?
2. **L0–L4 autonomy progression:** Strictly locked at `L0` (`control_enabled = false`, `sent_commands_count = 0`). `L1`–`L4` remain read-only roadmap stages gated by computed readiness checks.
3. **Polish tariff models:** Supports `flat`, `G11`, `G12`, and `G12w` using vendored `ehx_core.tariff_calendar`, `ehx_core.tariff_profiles`, `ehx_core.tariff_rates`, `ehx_core.polish_market.polish_public_holidays`, and 50-digit `Decimal` settlement via `ehx_core.tariffs.settle`.
4. **Source topology & data quality:** Automatic discovery via HA Energy Panel (`energy/get_prefs`, including optional `device_consumption` and `battery`) + HA labels (`EffiHavex import`, `EffiHavex eksport`, `EffiHavex PV`). Duplicate profile exclusion prevents double counting; pre-sunset PV `sum` carryover prevents false sunrise gaps (`ehx_core.solar`); unconfigured optional assets are never fabricated in live mode.
5. **Visual identity:** Warm Sand & Indigo design tokens (`effihavex_ai/ui/tokens.css`), zero raw hex colors in `style.css`, strictly relative `./` URLs for HAOS Ingress, responsive down to `360–390 px` width.

---

## 2. Complete 34-View Migration Classification

Source inventory: `custom_components/effihavex_ai/module_status.json` (`34` views).

- **Tier A — Integrated in `0.2.0-mvp.1` (L0 Live Data):** `13` views consolidated into `6` cohesive Add-on views.
- **Tier B — Deferred to L1–L4:** `19` views (active control, scheduling, ML promotion, multi-utility/maintenance modules).
- **Tier C — Permanently Archived:** `2` views (plus HA Core/`probatio` coupling and monolithic `advisory-panel.js`).

| # | Alpha.10 View ID | Module ID | Tier | Destination in `0.2.0-mvp.1` / Rationale |
| --- | --- | --- | --- | --- |
| 1 | `overview` | `TIER-A` | **Tier A** | **View 1 (`#overview`)**: Tomorrow P50/P10–P90, projected bill + drift warning, WAPE 1h/24h/Bias%, yesterday check, 24h chart, compact source health. |
| 2 | `forecasts` | `EHX-202` | **Tier A** | **Views 1 & 3 (`#overview`, `#forecasts`)**: 24h hourly P10/P50/P90 load forecast with causal bias correction and `i-168` lag fallback. |
| 3 | `tariffs` | `EHX-204` | **Tier A** | **View 2 (`#costs`)**: `flat`/`G11`/`G12`/`G12w` schedules, Polish holidays (`G12w`), Decimal settlement, peak/off-peak breakdown, cheapest/most expensive tomorrow hours. |
| 4 | `model-benchmark` | `EHX-214` | **Tier A** | **View 3 (`#forecasts`)**: Walk-forward `1h`/`4h`/`24h` WAPE, MAE, RMSE, MBE/Bias (kWh), Bias (%) vs. week-ago baseline. |
| 5 | `backtesting` | `EHX-211` | **Tier A** | **View 3 (`#forecasts`)**: Chronological zero-leakage evaluation diagnostics and SQLite historical accuracy trend (`GET ./api/history`). |
| 6 | `energy-flow` | `EHX-207` | **Tier A** | **View 4 (`#sources`)**: Lightweight inline 2D SVG flow diagram (Grid Import/Export, PV, Home, optional Battery & Devices). |
| 7 | `topology-studio` | `WP2` | **Tier A** | **View 4 (`#sources`)**: Non-3D schematic node/edge topology built directly from `energy/get_prefs` + HA labels (honest `unconfigured` states). |
| 8 | `data-quality` | `EHX-215` | **Tier A** | **View 4 (`#sources`)**: Raw vs. effective completeness, natural PV night sleep classification, real daytime gaps, localized `note_code` explanations. |
| 9 | `meter-intelligence` | `EHX-207` | **Tier A** | **View 4 (`#sources`)**: Cumulative counter-drop detection, duplicate profile detection and exclusion banner. |
| 10 | `safety-shadow` | `SAFETY` | **Tier A** | **View 5 (`#autonomy`)**: L0–L4 autonomy roadmap locked at `L0` (`sent_commands_count = 0`), computed readiness gates via `safe_control.py`. |
| 11 | `resources-compute` | `WP8` | **Tier A** | **View 5 (`#autonomy`)**: Live RSS RAM vs. `256 MB` budget (`512 MB` peak), compute threads, SQLite size KB, cycle ms via `resource_governor.py`. |
| 12 | `diagnostics` | `WP1` | **Tier A** | **View 5 (`#autonomy`)**: System version, SQLite schema/integrity check, localized generation timestamp, read-only health diagnostics. |
| 13 | `system` | `CONFIGURATION` | **Tier A** | **View 6 (`#settings`)**: Interactive PL/EN language switcher (`POST ./api/settings` → SQLite `app_settings`) + read-only `/data/options.json` view. |
| 14 | `optimize` | `EHX-213` | Tier B | Deferred to L1–L4: Active optimization recommendations require scheduling/control objectives beyond L0 telemetry. |
| 15 | `strategy-studio` | `WP6` | Tier B | Deferred to L1–L4: Multi-load dispatch studio and comfort-economy slider belong to L1+ advisory/control. |
| 16 | `decision-history` | `EHX-213` | Tier B | Deferred to L1–L4: Control/advisory decision audit log is empty while actuation is locked at L0. |
| 17 | `battery-health` | `EHX-205` | Tier B | Deferred to L1–L4: Requires BMS SOH/cycle/temperature entity mapping beyond core meter/PV L0 scope. |
| 18 | `thermal-intelligence` | `EHX-206` | Tier B | Deferred to L1–L4: 1R1C/2R2C thermal modeling and heat-pump scheduling require thermal sensor onboarding. |
| 19 | `ai-learning` | `EHX-209` | Tier B | Deferred to L1–L4: Offline ML training lab and heavier dependencies exceed minimal N100 MVP footprint. |
| 20 | `model-selection` | `EHX-209` | Tier B | Deferred to L1–L4: Champion/challenger promotion and rollback apply once multiple trained models exist. |
| 21 | `device-signatures` | `EHX-208` | Tier B | Deferred to L1–L4: Step-event NILM detection requires high-resolution power sensors not assumed in MVP. |
| 22 | `predictive-maintenance` | `WP5` | Tier B | Deferred to L1–L4: Equipment anomaly rules depend on learned device baselines. |
| 23 | `what-if` | `EHX-210` | Tier B | Deferred to L1–L4: Hypothetical tariff/battery/PV scenario simulation is post-MVP advisory scope. |
| 24 | `simulation-lab` | `EHX-212` | Tier B | Deferred to L1–L4: Virtual closed-loop equipment sandbox belongs to L2+ qualification. |
| 25 | `energy-savings-verification` | `WP4` | Tier B | Deferred to L1–L4: HDD-normalized M&V savings require active interventions to measure against. |
| 26 | `device-management` | `WP2` | Tier B | Deferred to L1–L4: Full editable building/room inventory; MVP relies on zero-config Energy Panel + HA labels. |
| 27 | `setup-wizard` | `WP2` | Tier B | Deferred to L1–L4: Interactive onboarding wizard superseded in MVP by automatic discovery + HA options schema. |
| 28 | `device-compatibility` | `DEVICE-PROFILES` | Tier B | Deferred to L1–L4: Vendor capability library (Deye/Felicity/DTSU666) is unnecessary for generic Energy Panel reading. |
| 29 | `health-center` | `WP3` | Tier B | Deferred to L1–L4: Multi-utility (water/gas/comfort/lighting) dashboard deferred beyond electrical L0 MVP. |
| 30 | `notification-center` | `WP3` | Tier B | Deferred to L1–L4: Persistent alert center with read/ack state; MVP surfaces active drift/gap banners inline. |
| 31 | `update-manager` | `WP8` | Tier B | Deferred to L1–L4: Add-on updates are managed natively by HAOS Supervisor + GHCR image tags. |
| 32 | `export-center` | `WP3` | Tier B | Deferred to L1–L4: User diagnostic export bundles; MVP exposes JSON APIs (`./api/mvp/summary`, `./api/history`). |
| 33 | `digital-twin` | `EHX-203` | **Tier C** | **Permanently Archived:** 3D WebGL2/GLB engine (`twin-3d-engine.js`, `twin-glb-loader.js`), Floor Plan Studio, and Room Intelligence excluded from Add-on bloat budget. |
| 34 | `block-studio` | `WP7` | **Tier C** | **Permanently Archived:** Visual automation block editor (`block_studio.py`, `blocks.js`) excluded; redundant with native HA automations. |

*Additional Tier C archived legacy artifacts:* `custom_components/effihavex_ai/panel/advisory-panel.js` (monolithic SPA shell), `custom_components/effihavex_ai/panel/twin-geometry-mesh.js`, `custom_components/effihavex_ai/panel/digital-twin-hub.js`, `custom_components/effihavex_ai/panel/floor-plan-studio.js`, `homeassistant` Core integration runtime, and `probatio` coupling.

---

## 3. Vendored `ehx_core` Module Inventory (64 Modules)

Synced via `python -B tools/sync_addon_core.py` into `effihavex_ai/vendor/ehx_core/`.

### 3.1 Actively Wired in `0.2.0-mvp.1` (`17` modules)

| Module | Wired By | Role in `0.2.0-mvp.1` |
| --- | --- | --- |
| `__init__.py` | package root | Standalone stdlib-only package marker (zero HA/`probatio` imports) |
| `contracts.py` | `tariffs.py`, `tariff_profiles.py` | Schema version & string contract validation |
| `engineering.py` | `mvp_pipeline.py`, `tariffs.py`, `tariff_rates.py`, `polish_market.py` | Canonical `Quantity`, `Unit`, `finite_decimal` |
| `temporal.py` | `mvp_pipeline.py`, `data_quality.py`, `supervisor_client.py`, `tariffs.py`, `tariff_calendar.py`, `safe_control.py`, `resource_governor.py` | UTC half-open `TimeInterval`, `as_utc`, DST-safe `local_day` |
| `solar.py` | `data_quality.py`, `mvp_pipeline.py`, `supervisor_client.py` | `SolarSite`, `interval_has_daylight` for PV night-sleep classification |
| `observer_series.py` | `mvp_pipeline.py` | `aggregate_day` cross-check for yesterday's total |
| `forecast_baseline.py` | `mvp_pipeline.py` | `issue_forecast` canonical baseline provenance & cold-start fallback |
| `forecast_wire.py` | `mvp_pipeline.py` | `BaselineModel`, `ForecastTarget` enums |
| `forecast_weather.py` | `mvp_pipeline.py` | `score_forecast` (WAPE, MAE, RMSE, Bias) |
| `tariffs.py` | `tariff_engine.py` | `TariffSchedule`, `PriceWindow`, `SettlementRule`, `GridEnergy`, `settle` (50-digit `Decimal`) |
| `tariff_calendar.py` | `tariff_engine.py` | `TariffCalendar`, `TariffCalendarRule` for `G12`/`G12w` local clock windows |
| `tariff_profiles.py` | `tariff_engine.py` | `TariffProfile` unified base/calendar price resolution |
| `tariff_rates.py` | `tariff_engine.py` | `PriceSource`, `PriceSourceMode` manual rate wrappers |
| `polish_market.py` | `tariff_engine.py` | `polish_public_holidays` statutory holiday calendar for `G12w` |
| `safe_control.py` | `mvp_pipeline.py` | `SafeControlGateway.observer_status()` enforcing permanent `L0` lock |
| `resource_governor.py` | `mvp_pipeline.py` | `GovernorLimits`, `JobPriority`, `PriorityJobQueue` budget enforcement |
| `canonical_model.py` | `safe_control.py` (transitive) | `AutonomyLevel`, `ExecutionContext`, `NON_LIVE_CONTEXTS` |

### 3.2 Vendored & Reserved for L1–L4 Milestones (`47` modules)

- **Forecasting & Learning (`9`):** `adaptive_scheduler.py`, `backtest_faults.py`, `building_learning.py`, `device_intelligence.py`, `forecasts.py`, `learning.py`, `savings_and_diagnostics.py`, `signatures.py`, `tariff_forecast.py`
- **Optimization & Control (`11`):** `advisory.py`, `blocks.py`, `cross_domain.py`, `explain.py`, `flexible_plan.py`, `load_schedule.py`, `multi_resource_engines.py`, `optimization_coordinator.py`, `optimization_wire.py`, `strategy_selector.py`, `what_if.py`
- **Building, Topology & Discovery (`10`):** `building_discovery_core.py`, `building_model.py`, `device_profiles.py`, `devices.py`, `discovery.py`, `multi_utility.py`, `multi_utility_analytics.py`, `relationship_graph.py`, `spatial.py`, `topology.py`
- **Meters, Battery & Quality (`7`):** `battery_health.py`, `counters.py`, `electrical.py`, `measurements.py`, `meter_intelligence.py`, `quality_series.py`, `telemetry_quality.py`
- **Markets, Finance & Pricing (`2`):** `cashflow.py`, `dynamic_prices.py`
- **Platform, Compute & Diagnostics (`8`):** `compute.py`, `compute_capability.py`, `events.py`, `n100_diagnostics.py`, `notifications.py`, `readiness.py`, `synthetic_fixtures.py`, `worker_wire.py`

### 3.3 Permanently Excluded from `effihavex_ai/vendor/ehx_core/` (`3` source modules)

- `block_studio.py` — Visual automation graph compiler (Tier C).
- `digital_twin_geometry.py` — 3D building extrusion/mesh geometry (Tier C).
- `visual_automation.py` — Visual automation runtime (Tier C).
