# Repository Audit — P00 Reconciliation (`EffiHavex AI`)

**Date:** 2026-12-25  
**Git HEAD:** `85ab7716c78c1c71fe04860900ba7dc16e7b9b28` (uncommitted working tree preserved; no destructive edits applied)  
**Product Version:** `0.11.0` | **Engine/Worker Version:** `0.4.6` | **API / Wire Schema:** `1 / 1` | **Latest Staging Bundle:** `dist/staging/0.11.0-alpha.6/`  
**Physical Control Status:** `physical_control_supported = false` (`L3` locked; zero live HA actuator service calls)

> [!IMPORTANT]
> **Reconciliation Notice:** Root `CONTEXT.md` and the previous `docs/REPOSITORY_AUDIT.md` assumed an unmounted repository (`"Implementation has not started"`). The actual workspace contains a substantial E00–E07 + WP8–WP13 (`0.11.0-alpha.6`) codebase with pure-stdlib core modules, a native Home Assistant integration, an optional Tier B compute worker, a zero-build native ESM frontend, and 64 Python + 2 frontend test suites.

---

## 1. Verified Repository Inventory

### 1.1 Home Assistant Integration (`custom_components/effihavex_ai/`)
- **Manifest (`custom_components/effihavex_ai/manifest.json`):** `domain: effihavex_ai`, `version: 0.11.0`, `config_flow: true`, `dependencies: ["websocket_api"]`, `after_dependencies: ["frontend"]`, `integration_type: "hub"`, `iot_class: "calculated"`, `requirements: []`, `single_config_entry: true`.
- **Integration Python modules (`50` files):**
  - Core lifecycle & config: `__init__.py`, `config_flow.py`, `const.py`, `runtime.py`, `storage.py`, `safety.py`, `resource.py`, `simulation.py`, `sources.py`, `development.py`, `diagnostics.py`, `repairs.py`.
  - Worker transport (network boundary): `worker_client.py` (sole network-importing module in `custom_components/effihavex_ai/`), `worker_bridge.py`.
  - Building & discovery runtime: `building_runtime.py`, `building_discovery.py`, `building_ws.py`.
  - Domain controllers & WebSocket handlers: `advisory_{discovery,history,monitoring,panel,runtime,settings,ws}.py`, `forecast_{accuracy,history,runtime,ws}.py`, `tariff_{runtime,ws}.py`, `timeline_{runtime,ws}.py`, `shadow_{metrics,runtime,ws}.py`, `intelligence_{runtime,ws}.py`, `block_studio.py`, `learning.py`, `signatures.py`, `what_if.py`, `local_assistant.py`.
  - Native HA entity platforms: `sensor.py`, `binary_sensor.py`, `button.py`, `number.py`, `select.py`, `switch.py`.
- **Localization & runtime metadata:** `strings.json`, `translations/en.json`, `translations/pl.json`, `module_status.json`, `brand/icon.txt`.

### 1.2 Pure Stdlib Core (`custom_components/effihavex_ai/ehx_core/` — `53` modules)
Zero Home Assistant, worker, network, or accelerator imports (enforced statically by `tools/fast_gate.py`).
- **E-series module mapping (`EHX-201`–`EHX-216`):**
  - `EHX-201` (Optimization): `flexible_plan.py`, `load_schedule.py`, `optimization_wire.py`, `strategy_selector.py`.
  - `EHX-202` / `EHX-214` (Forecasting & accuracy): `forecasts.py`, `forecast_baseline.py`, `forecast_weather.py`, `forecast_wire.py`, `solar.py`.
  - `EHX-203` / `EHX-206` (Digital twin & thermal): `electrical.py`, `spatial.py`, `building_model.py`, `building_learning.py`.
  - `EHX-204` (Tariffs & market): `tariffs.py`, `tariff_calendar.py`, `tariff_forecast.py`, `tariff_profiles.py`, `tariff_rates.py`, `polish_market.py`, `dynamic_prices.py`.
  - `EHX-205` (Battery health): `battery_health.py`.
  - `EHX-207` / `EHX-215` (Meters, telemetry, quality): `meter_intelligence.py`, `counters.py`, `topology.py`, `measurements.py`, `quality_series.py`, `readiness.py`, `engineering.py`, `temporal.py`.
  - `EHX-208` (Signatures/NILM): `signatures.py`.
  - `EHX-209` (Learning): `learning.py`.
  - `EHX-210` (What-If): `what_if.py`.
  - `EHX-213` (Advisory & explainability): `advisory.py`, `explain.py`.
  - `WP7` (Block Studio): `blocks.py`, `block_studio.py`.
  - Shared foundation & device profiles: `contracts.py`, `devices.py`, `device_profiles.py`, `discovery.py`, `events.py`, `compute.py`, `compute_capability.py`, `n100_diagnostics.py`, `worker_wire.py`, `__init__.py`.
- **WP10–WP13 whole-building modules:** `building_discovery_core.py`, `cross_domain.py`, `multi_utility.py`, `multi_utility_analytics.py`, `adaptive_scheduler.py`, `device_intelligence.py`, `optimization_coordinator.py`, `savings_and_diagnostics.py`, `safe_control.py`.

### 1.3 Frontend (`custom_components/effihavex_ai/panel/` — `21` assets)
Zero-build native ESM/CSS (`19` `.js` + `panel.css` + `tokens.css`; `126,408 B` gzipped total, `59,979 B` gzipped across initial 3 assets). No direct `fetch`/`WebSocket`/`XMLHttpRequest`/`EventSource` calls inside `panel/*.js`.
- Core shell & styling: `advisory-panel.js`, `tokens.css`, `panel.css`, `i18n.js`, `charts.js`.
- Lazy views (`16` files): `battery-health.js`, `blocks.js`, `building-overview.js`, `device-compatibility.js`, `health-center.js`, `learning.js`, `meter-intelligence.js`, `predictive-maintenance.js`, `relationships.js`, `resources.js`, `savings-verification.js`, `shadow.js`, `signatures.js`, `thermal-intelligence.js`, `what-if.js`, `wizard.js`.

### 1.4 Tier B Compute Worker & Companion Add-on
- **`ehx_worker/` (`17` files):** `__init__.py`, `__main__.py`, `backtest.py`, `compute_backends.py`, `digital_twin.py`, `forecast.py`, `http.py`, `joint_dispatch.py`, `optimization.py`, `optimization_s2.py`, `portable_inference.py`, `protocol.py`, `pse_client.py`, `scenario_s2.py`, `scheduler.py`, `thermal.py`, `validation_s2.py`.
- **`deploy/home-assistant/effihavex_engine/`:** `Dockerfile`, `config.template.json` (`arch: ["amd64", "aarch64"]`, `apparmor: true`, `homeassistant_api: false`, `hassio_api: false`, `auth_api: false`, `docker_api: false`, `host_network: false`, `map: [{"type": "app_config", "read_only": true}]`), `run.py`, `translations/{en,pl}.yaml`, `DOCS.md`, `README.md`, `CHANGELOG.md`.

### 1.5 Tooling & Tests
- **`tools/` (`20` files):** `fast_gate.py`, `n100_soak_monitor.py`, `backtest_demo.py`, `benchmark_{forecast,hardware,inference,optimization,s2,s2_study,simulation}.py`, `build_checkpoint.py`, `check_app_manifest.py`, `check_packages.py`, `package_dev.py`, `release.json`, `stage_alpha.py`–`stage_alpha6.py`.
- **`tests/` (`64` Python files + `2` frontend suites):**
  - HA-dependent: `test_ha_block_studio.py`, `test_ha_integration.py`, `test_ha_learning.py`, `test_ha_shadow.py`, `test_local_assistant.py`.
  - Core, worker, mTLS, WP suites: `59` Python test files (incl. `test_foundation.py`, `test_module_status.py`, `test_remote_worker.py`, `test_wp8_runtime.py`, `test_wp9_intelligence.py`, `test_wp11_scenarios.py`, `test_wp12_runtime.py`, `test_wp13_acceptance.py`).
  - Frontend: `tests/frontend/advisory-panel.test.mjs`, `tests/frontend/advisory-panel.browser.mjs`.

### 1.6 Storage & Database Engines
| Store | Path / Location | Engine & Mode | Schema / Contents |
|---|---|---|---|
| Operational DB | `<config>/.storage/effihavex_ai-<entry_id>.sqlite3` (`custom_components/effihavex_ai/storage.py`) | Local SQLite, `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=2000`, `STRICT` tables, `open_with_recovery()` quarantine | `PRAGMA user_version = 3`; tables: `measurements`, `forecast_snapshots`, `command_decisions`, `advisory_events`, `building_decisions` (additive WP13 table, 90-day retention) |
| Shadow Journal DB | `<config>/.storage/effihavex_ai-shadow-<entry_id>.sqlite3` (`shadow_runtime.py`) | Local SQLite | Opt-in Shadow Mode proposals and frozen-tariff outcome evaluations |
| Configuration Store | HA `ConfigEntry.data` / `ConfigEntry.options` | HA native storage | Entry settings, `CONF_BUILDING_MODEL`, `CONF_TELEMETRY_MAP`, advisory/tariff/forecast options (plus bounded `decision_history` fallback only when `hass.config.path` is absent) |
| Historical Telemetry | Home Assistant Recorder (`forecast_history.py`, `learning.py`, `what_if.py`) | Read-only HA Recorder statistics queries | Hourly mean statistics; no external DB required |

*Note:* No database-at-rest encryption is implemented or claimed.

---

## 2. Reconciliation Against `docs/DATA_MODEL.md`

| Requirement | Current Implementation | Gap / Finding |
|---|---|---|
| Versioned lifecycle (`draft -> validate -> approve -> publish -> rollback`, `ConfigVersion`) | `building_runtime.py` `save_model()` overwrites `CONF_BUILDING_MODEL` directly | **MISSING** — no draft/approve/publish/rollback state machine or `config_versions` table |
| 12 typed resource ports (`single_phase_ac`, `three_phase_ac`, `dc`, `heating_water`, `potable_water`, `wastewater`, `refrigerant`, `ventilation_air`, `gas_fuel`, `liquid_fuel`, `communication`, `logical_control`) | `building_model.py` uses coarse `RelationshipMedium`; `topology.py` uses `ElectricalBoundary` (`AC`/`DC` only) | **PARTIAL / MISSING** — no potable-water vs. closed-loop heating-water separation validator |
| Core entity coverage | Present: `BuildingProfile`, `FloorRecord`, `RoomRecord`, `ThermalZone`, `BuildingDevice`, `BuildingRelationship`, `SpatialScene` | **MISSING:** `InstallationProfile`, `GeometryAsset`, `BuildingEnvelopeMaterial`, structured `EntityBinding`, structured `DeviceCapability` (`read`, `write`, `supported_commands`, `hardware_qualified`), `ResourceMeter`, `MeasurementBoundary`, `ControlRelationship`, `LearnedRelationship`, `ValidatedCausalRelationship`, `TariffContract`, `AutonomyACL`, `CalibrationVersion`, `ConfigVersion`, `ModelVersion` |
| Epistemic separation (`provenance`, `state`, `capability`, `autonomy`) | `building_model.py` `DataState` mixes operational state (`stale`, `unavailable`) with provenance (`estimated`, `inferred`, `forecast`, `simulated`, `planned`); `measurements.py` lacks `configured`, `calculated`, `inferred`, `predicted` | **DRIFT** — conflation across epistemic axes; event-driven sensor freshness (`unchanged != stale`, `REQ-F04-01`) not explicitly modeled |
| Hydraulic heat transfer (`Q = m_dot * c_p * dT`) | `ehx_worker/thermal.py` implements 1R1C envelope balance (`energy_residual_kwh`) | **MISSING** — no mass-flow / `c_p` / `dT` hydraulic heat calculation separated from electrical input |
| Cash-flow solver (`REQ-FIN-01`) | `ehx_core/what_if.py` line 306 computes simple payback only (`investment / saving`) | **MISSING** — no discounted payback, NPV, IRR, undefined-IRR, or multiple-IRR solver |

---

## 3. Reconciliation Against `docs/SAFETY_AND_AUTONOMY.md`

- **Invariant Drift — Default Autonomy Level (`REQ-F01-01`):**
  - `custom_components/effihavex_ai/building_runtime.py` initializes `self._autonomy = AutonomyLevel.L1_ADVISORY` and `DeviceControlPolicy` defaults to `l1_advisory`.
  - `BuildingDevice` has no per-device `autonomy` field defaulting to `L0`.
  - Newly discovered devices must default to `L0` monitoring only.
- **Missing `L4` Autonomy Level:** `ehx_core/multi_utility.py` defines `AutonomyLevel` for `L0`–`L3` only (`L3` permanently locked); `L4` is absent.
- **Fragmented Safety Implementations (`REQ-SAF-01`):** Three separate modules implement overlapping checks:
  1. `custom_components/effihavex_ai/safety.py` (`SafetyManager`, `ModeStateMachine`, `AuthorizationArtifact`, `CommandLease`, `Rejection` `EHX-S01`–`EHX-S11`, virtual-only `SimulatedActuator`).
  2. `custom_components/effihavex_ai/ehx_core/safe_control.py` (`SafeControlGateway`, simulation-only, software emergency stop).
  3. `custom_components/effihavex_ai/ehx_core/multi_utility.py` (`evaluate_control_proposal_dry_run`).
  - Needs consolidation into one centralized **Safety & Control Gateway** with a unified write-lock across Simulation, Backtest, and Shadow modes.
- **Positive Verification:** `physical_control_supported = False` holds across core, runtime, and panel; zero live HA actuator service calls exist; `ModeStateMachine` refuses transitions to control modes.

---

## 4. Reconciliation Against `docs/UI_MOCKUP_MANIFEST.json` & `docs/UI_DESIGN_SYSTEM.md`

| Dimension | Spec / Manifest | Actual Repository | Status |
|---|---|---|---|
| Mockup image assets | `docs/UI_MOCKUP_MANIFEST.json`: 32 screens (`watermarked_img_*.jpg/.png`, 36 claimed in session, 2 noted missing) | **0 of 32** `watermarked_img_*` files exist in workspace. Original PNGs `Przegląd@2x.png` / `Modele i zasoby@2x.png` also absent. Only 24 headless Chrome screenshots exist under `docs/ui/screenshots/`. | **MISSING ASSETS** |
| Color tokens | `docs/UI_DESIGN_SYSTEM.md` frozen tokens: `#121A33`, `#1E2E5C`, `#FBF8F3`, `#F5EEE2`, `#E5DDD0`, `#D97706`, `#0D9488`, `#15803D`, `#E11D48` | `panel/tokens.css` & `docs/branding/tokens.json`: `#F7F4ED`, `#FFFFFF`, `#EAE3D4`, `#D8D1C4`, `#3B3FD8`, `#1F9D63`, `#C62B3A`, `#A64F00`, `#0B7A84` | **TOKEN DRIFT** (Note: `#D97706` on `#FBF8F3` is ~3.12:1 contrast — valid for UI accents/borders/large text, requires a darker ink token for WCAG AA body text) |
| Navigation hierarchy | **11 collapsible categories / 32 screens** | **5 groups / 33 views** (`28` available, `5` planned: `backtesting`, `simulation-lab`, `notification-center`, `update-manager`, `export-center`) | **TAXONOMY DRIFT** |
| Basic vs. Expert mode | Global mode toggle preserving critical status | Only local `<details id="advanced-settings">` in `panel/advisory-panel.js` | **MISSING** |
| 3D Digital Twin & Floor Plan Studio | Client-side WebGL with adaptive LOD + 2D fallback (`SCR-D01`, `SCR-D02`) | 2D inline SVG relationship graph (`panel/charts.js`, `panel/relationships.js`) + `ehx_core/spatial.py` schema only | **NOT IMPLEMENTED** |
| Known minor UI follow-ups (WP13) | Localized labels & clean graph edges | `panel/health-center.js` comfort `<select>` displays raw enum keys; `panel/charts.js` `renderRelationshipGraphSvg` arrowheads terminate behind rect centers | **OPEN POLISH** |

---

## 5. Global Invariants Check & Technical Debt

- **No hardcoded reference home:** `ehx_core/device_profiles.py` isolates built-in profiles and reference fixtures behind `include_lab_fixtures=False`; contamination detection/repair exists in `ehx_core/building_model.py`.
- **Currency / national tariff technical debt:** `_pln`-suffixed fields remain in `ehx_core/cross_domain.py`, `ehx_core/optimization_coordinator.py`, `ehx_core/savings_and_diagnostics.py`, `ehx_core/multi_utility_analytics.py`, and `polish_net_billing` is hardcoded as an optional enum inside `ehx_core/what_if.py`. These must be generalized to currency-agnostic contracts with `polish_market.py` kept strictly as an optional regional adapter.
- **No silent demo fallback:** Live mode displays explicit `not_configured` / `unavailable` / `stale` / `cold_start` states; demo preview in `building-overview.js` is explicitly opt-in and labeled.
- **No false security / hardware claims:** `hardware_verified = 0` strictly enforced across `device_profiles.py`; no DB encryption claimed; **SW vs. HW watchdog distinction** (`REQ-F05-01`) is not yet explicitly modeled in `n100_diagnostics.py` / `resource.py`.
- **Resource Governor gap (`docs/PERFORMANCE_BUDGET.md`):** `resource.py` `ResourceBudget` models `ram_mb`, `cpu_percent`, `compute_threads`, `horizon_hours`, `step_minutes`, `solver_seconds`, `worker_count`, `scenario_count`, `simulation_parallelism`, `model_memory_mb`, `storage_mb`, and `gpu`, but lacks `max_training_duration_s`, `inference_min_interval_s`, and explicit 4-tier priority queue enforcement.

---

## 6. Duplicate / Conflicting Documents & Registries

| Topic | Newer P00–P10 Handover | Existing E-series / WP8–WP13 Repo Docs | Conflict / Risk |
|---|---|---|---|
| Resume context | `CONTEXT.md` (states implementation not started) | `docs/CONTEXT.md` + `AI_HANDOFF.md` (Post-WP13) | Direct contradiction; must designate one canonical context |
| Module status registry | `MODULE_STATUS.json` (`P00`–`P10` packages) | `docs/MODULE_STATUS.json` == `custom_components/effihavex_ai/module_status.json` (`EHX-201`–`216`, 33 views; enforced by `fast_gate.py` & `test_module_status.py`) | Dual registry; runtime registry must remain synced until unified |
| Requirements traceability | `REQUIREMENTS_TRACEABILITY.json` (8 `REQ-*` IDs) | `docs/REQUIREMENTS_TRACEABILITY.md` (`24 KB`) | Separate formats/IDs |
| Architecture | `docs/SYSTEM_ARCHITECTURE.md` | `docs/ARCHITECTURE.md` + `docs/adr/001`–`006` | Overlapping summaries |
| UI design & tokens | `docs/UI_DESIGN_SYSTEM.md` + `docs/UI_MOCKUP_MANIFEST.json` | `docs/ui/DESIGN_SPEC.md` + `docs/branding/tokens.json` + `panel/tokens.css` | Conflicting hex tokens and nav tree |
| Safety | `docs/SAFETY_AND_AUTONOMY.md` | `docs/safety/CONSTRAINT_CATALOG.md` + `docs/safety/constraints.json` | `L0`–`L4` vs `L0`–`L3` |
| Verification plans | `docs/TEST_AND_QUALIFICATION_PLAN.md` | `docs/TEST_REPORT.md` + `docs/WP10–WP13_STATUS.json` | Different milestone numbering |
| Agent instructions | `AGENTS.md` (updated for P00–P10) | `GEMINI.md` / `CLAUDE.md` | Reference `AGENTS.md` canonically |

---

## 7. Actual Verification Evidence & Environment Blockers

### Verified Evidence (Recorded in Prior WP13 Runs — No Fabricated Claims)
- `tools/fast_gate.py --source-only`: **PASS** (`205` Python files, `21` panel assets `126,408 B` gz, `module-registry-sync: 33 views`, `safety-isolation-and-worker-api: 39 passed, 240 subtests`, `frontend: 21/21 pass`).
- `.venv` `pytest` (pre-fallback fix): `469 passed, 1 failed` (`test_wp12_runtime` reload without SQLite), `16 skipped, 265 subtests` (`62.15 s`).
- `.venv` `pytest` targeted rerun post-fix (`test_wp12_runtime.py` + `test_wp13_acceptance.py`): **`19 passed, 0 failed`** (`0.44 s`). *(Full single-run `.venv` pytest baseline after that fix is pending.)*
- `.venv-ha` `test_local_assistant.py` (`-p no:pytest_homeassistant`): **`1 passed, 0 failed`** (`1.53 s`).
- WSL2 Ubuntu (`Python 3.14.4` + OpenSSL): `tests/test_remote_worker.py` **`10/10 OK`** + `tests/test_wp13_acceptance.py` **`15/15 OK, 0 skipped`** (`0.080 s`).
- `node --test tests/frontend/advisory-panel.test.mjs`: **`21 passed, 0 failed`** (`59,979 B` gz initial 3 assets).
- Chrome Headless E2E (`tests/frontend/advisory-panel.browser.mjs`): **PASS** (desktop + `320 px` mobile + 5 WP13 screenshots).

### Missing Evidence / Environment-Blocked
- **Linux `pytest-homeassistant` harness:** Blocked — Windows lacks POSIX `fcntl`; WSL2 lacks `pytest`/`homeassistant` packages (`test_ha_integration.py`, `test_ha_learning.py`, `test_ha_shadow.py`, `test_ha_block_studio.py` not executed on Linux here).
- **Docker / OCI `amd64` & `aarch64` image build and smoke test:** Blocked — Docker Desktop daemon stopped.
- **Intel N100 12 GB RAM 168-hour coexistence soak:** Not executed (`tools/n100_soak_monitor.py` and `docs/N100_VALIDATION_PROCEDURE.md` prepared).
- **Physical hardware qualification:** Not executed (Deye, Felicity, DTSU666, HVAC, BMS — `hardware_verified = 0`).
- **Design mockups:** 32 `watermarked_img_*` assets absent from workspace.

---

## 8. Unresolved Architectural Decisions (Owner Approval Needed)

- **`ADR-D1` (Tokens & WCAG Contrast):** Adopt frozen `docs/UI_DESIGN_SYSTEM.md` hex tokens (`#121A33`, `#1E2E5C`, `#FBF8F3`, `#F5EEE2`, `#E5DDD0`, `#D97706`, `#0D9488`, `#15803D`, `#E11D48`) with AA-safe darker text ink tokens for Amber body copy, or keep current `panel/tokens.css` palette?
- **`ADR-D2` (Navigation Taxonomy):** Migrate from 5 groups / 33 views to 11 collapsible categories / 32 screens (and update `module_status.json` + `fast_gate.py` + tests atomically), or preserve 5 groups as an alias wrapper?
- **`ADR-D3` (Dual Registry Governance):** Keep root `MODULE_STATUS.json` (P00–P10 roadmap) separate from runtime `docs/MODULE_STATUS.json` (E-series / panel availability), or unify schema?
- **`ADR-D4` (Worker Boundary & Resource Governor):** Keep optional companion add-on (`deploy/home-assistant/effihavex_engine/`) + Tier A executor boundary, and extend `resource.py` `ResourceBudget` with `max_training_duration_s`, `inference_min_interval_s`, and 4-tier priority queue enforcement?
- **`ADR-D5` (Unified Safety & Control Gateway):** Consolidate `safety.py`, `ehx_core/safe_control.py`, and `ehx_core/multi_utility.py` dry-run into one gateway supporting `L0`–`L4` ACLs (defaulting all new devices to `L0`) while keeping `physical_control_supported = False`?
- **`ADR-D6` (Currency-Agnostic Contracts):** Refactor `_pln`-suffixed fields across `ehx_core/` to generic currency-tagged `Decimal` values, isolating `polish_market.py` as an optional regional adapter?
- **`ADR-D7` (Mockup Manifest):** Supply the 32 missing `watermarked_img_*` files referenced by `docs/UI_MOCKUP_MANIFEST.json`, or formally waive missing static mockups in favor of live HTML/SVG prototypes + Chrome E2E screenshots?
