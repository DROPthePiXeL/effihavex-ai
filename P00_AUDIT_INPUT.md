# **P00 Audit & Reconciliation Report + P01/P02/P04 Execution Plan**

Non-destructive **P00** reconciliation is complete. **No source code**, `docs/MODULE_STATUS.json`, `custom_components/effihavex_ai/module_status.json`, `CONTEXT.md`, `REQUIREMENTS_TRACEABILITY.json`, `audit/*`, `dist/*`, or `kernel.errors.txt` were modified.

Updated artifacts:

- docs/REPOSITORY_AUDIT.md — full verified inventory, reconciliation against `docs/DATA_MODEL.md`, `docs/SAFETY_AND_AUTONOMY.md`, and `docs/UI_MOCKUP_MANIFEST.json`, global invariants check, duplicate docs register, environment blockers, and `ADR-D1`–`ADR-D7`.
- MODULE_STATUS.json — `phase` set to `"p00_audit_reconciled"`, `P00` marked `"completed"` with verified evidence (`docs/REPOSITORY_AUDIT.md`, `tools/fast_gate.py --source-only PASS`); `P01`–`P10` remain `"pending"`, `production_ready: false`, `source_code_modified: false`.

### **Verification Executed Now**

- Strict JSON validation (`MODULE_STATUS.json`, `REQUIREMENTS_TRACEABILITY.json`): **`JSON strict validation: PASS`**.
- tools/fast_gate.py `--source-only`: **`Fast Gate: PASS`** (`205` Python files, `17` JSON files, `module-registry-sync: 33 views`, `21` panel assets `126,408 B` gz, `safety-isolation-and-worker-api: 39 passed, 240 subtests passed`, `frontend: pass 21, fail 0, skipped 0`).

---

## **1. P00 Audit & Drift Reconciliation Summary**

Root CONTEXT.md stated *"Implementation has not started"*, whereas the workspace actually contains an active E00–E07 + WP8–WP13 codebase (`0.11.0-alpha.6`, `50` HA integration `.py` modules, `53` stdlib-only `ehx_core/` modules, `17` `ehx_worker/` modules, `21` native ESM/CSS panel assets, `64` Python + `2` frontend test files, WAL-mode SQLite operational store with `PRAGMA user_version = 3` and separate Shadow SQLite DB).

### **Key Drift vs. P00–P10 Specifications**

| Area                                             | Spec Contract                                                                                                                                           | Actual Repository                                                                                                                                                                                                                      | Action Needed             |
| ------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------- |
| **Canonical Home Model (`DATA_MODEL.md`)**       | `draft -> validate -> approve -> publish -> rollback` (`ConfigVersion`), 12 typed resource ports, full entity set                                       | `building_runtime.py` `save_model()` overwrites `CONF_BUILDING_MODEL`; `topology.py` only has `AC`/`DC`; `RelationshipMedium` lacks potable-vs-heating loop check                                                                      | **P01 / P02**             |
| **Epistemic Separation**                         | Separate `provenance`, `state`, `capability`, `autonomy` (`L0`–`L4`); `unchanged != stale`                                                              | `building_model.py` `DataState` mixes `stale`/`unavailable` with `estimated`/`inferred`/`forecast`/`simulated`/`planned`; `measurements.py` lacks `configured`/`calculated`/`inferred`/`predicted`                                     | **P01 / P03**             |
| **Safety & Autonomy (`SAFETY_AND_AUTONOMY.md`)** | Newly discovered devices default to `L0`; unified Safety & Control Gateway; `L0`–`L4`                                                                   | `building_runtime.py` defaults to `L1_ADVISORY`; `BuildingDevice` lacks per-device `autonomy`; `AutonomyLevel` has `L0`–`L3` only; 3 overlapping safety modules (`safety.py`, `ehx_core/safe_control.py`, `ehx_core/multi_utility.py`) | **P01 / P08**             |
| **Currency / Tariff Debt**                       | No hardcoded national tariff/currency defaults                                                                                                          | `_pln`-suffixed fields remain in `cross_domain.py`, `optimization_coordinator.py`, `savings_and_diagnostics.py`, `multi_utility_analytics.py`; `polish_net_billing` enum sits in `what_if.py`                                          | **P01 / P05**             |
| **Physics & Cash-Flow**                          | `Q = m_dot * c_p * dT` separated from `P_el`; NPV/IRR/discounted payback (`REQ-FIN-01`)                                                                 | `ehx_worker/thermal.py` has 1R1C envelope balance only; `ehx_core/what_if.py` computes simple payback only                                                                                                                             | **P02 / P09**             |
| **UI Mockups (`UI_MOCKUP_MANIFEST.json`)**       | 32 `watermarked_img_*` assets                                                                                                                           | **0 of 32** exist in workspace (only 24 headless Chrome screenshots exist under `docs/ui/screenshots/`); `Przegląd@2x.png` & `Modele i zasoby@2x.png` also absent                                                                      | **ADR-D7**                |
| **Design Tokens & Nav (`UI_DESIGN_SYSTEM.md`)**  | `#121A33`, `#1E2E5C`, `#FBF8F3`, `#F5EEE2`, `#E5DDD0`, `#D97706`, `#0D9488`, `#15803D`, `#E11D48`; 11 categories / 32 screens; global Basic/Expert mode | `panel/tokens.css` uses `#F7F4ED`, `#EAE3D4`, `#3B3FD8`, etc.; 5 groups / 33 views (`28` available, `5` planned); local `<details id="advanced-settings">` only; no WebGL 3D yet                                                       | **P04 / ADR-D1 / ADR-D2** |
| **Resource Governor (`PERFORMANCE_BUDGET.md`)**  | CPU/RAM/storage/max training duration/concurrent jobs/inference freq + 4 priority tiers + SW vs. HW watchdog                                            | `resource.py` lacks `max_training_duration_s`, `inference_min_interval_s`, and explicit 4-tier priority queue enforcement; SW vs. HW watchdog distinction missing (`REQ-F05-01`)                                                       | **P01 / P07 / P10**       |

### **Why `REQUIREMENTS_TRACEABILITY.json` Remains Unchanged**

All 8 entries (`REQ-INV-01`, `REQ-F01-01`, `REQ-F02-01`, `REQ-F03-01`, `REQ-F04-01`, `REQ-F05-01`, `REQ-SAF-01`, `REQ-FIN-01`) belong to `P01`–`P10` and retain concrete gaps documented in docs/REPOSITORY_AUDIT.md; none qualify for promotion beyond `"specified"` yet.

### **Duplicate / Conflicting Documents Flagged**

- `CONTEXT.md` (pre-implementation) vs. `docs/CONTEXT.md` + `AI_HANDOFF.md` (Post-WP13)
- `MODULE_STATUS.json` (`P00`–`P10`) vs. `docs/MODULE_STATUS.json` == `custom_components/effihavex_ai/module_status.json` (`EHX-201`–`216` / 33 views, enforced by `fast_gate.py`)
- `REQUIREMENTS_TRACEABILITY.json` vs. `docs/REQUIREMENTS_TRACEABILITY.md`
- `docs/SYSTEM_ARCHITECTURE.md` vs. `docs/ARCHITECTURE.md`
- `docs/UI_DESIGN_SYSTEM.md` vs. `docs/ui/DESIGN_SPEC.md` + `docs/branding/tokens.json` + `panel/tokens.css`
- `docs/SAFETY_AND_AUTONOMY.md` vs. `docs/safety/CONSTRAINT_CATALOG.md` + `docs/safety/constraints.json`
- `docs/TEST_AND_QUALIFICATION_PLAN.md` vs. `docs/TEST_REPORT.md`

### **Environment-Blocked Evidence (Never Claimed Passed)**

- Linux `pytest-homeassistant` (`4` `test_ha_*.py` modules — Windows lacks POSIX `fcntl`; WSL2 lacks `pytest`/`homeassistant`).
- Docker/OCI `amd64`/`aarch64` builds (Docker Desktop stopped).
- Intel N100 12 GB RAM 168-hour coexistence soak (`tools/n100_soak_monitor.py` prepared, not run).
- Physical hardware qualification (`hardware_verified = 0`).

---

## **2. Dependency-Ordered Implementation Plan (`P00 -> P01 -> P02 / P04`, + P08/P09 Baselines)**

### **Phase `P01` — Canonical Home Model, Storage Migration, Off-Event-Loop Governor & Safety Gateway Write-Lock**

*Preserves existing `UniversalBuildingModel` API and `ehx_core` stdlib-only invariant.*

1. **Canonical Model & Epistemic Separation**     &#x20;
   - **New:** `custom_components/effihavex_ai/ehx_core/canonical_model.py` (or additive extension to building_model.py — re-exported from `building_model.py` for zero breakage):     &#x20;
     - Separate enums: `EpistemicProvenance` (`measured | configured | calculated | inferred | estimated | predicted`), `OperationalState` (`fresh | stale | unavailable | invalid`), `DeviceCapability` (`read: bool`, `write: bool`, `supported_commands: tuple[str, ...]`, `hardware_qualified: bool = False`), `AutonomyLevel` (`L0..L4`, default `L0`).
     - `TypedResourcePort` enum with all 12 ports from `docs/DATA_MODEL.md`: `single_phase_ac`, `three_phase_ac`, `dc`, `heating_water`, `potable_water`, `wastewater`, `refrigerant`, `ventilation_air`, `gas_fuel`, `liquid_fuel`, `communication`, `logical_control`.
     - `Connection` validator rejecting incompatible port pairs (specifically blocking `potable_water <-> heating_water` cross-connection and `single_phase_ac`/`dc` mismatches without an inverter/converter node).
     - Missing entities: `InstallationProfile`, `GeometryAsset`, `BuildingEnvelopeMaterial`, `EntityBinding`, `ResourceMeter`, `MeasurementBoundary`, `ControlRelationship`, `LearnedRelationship`, `ValidatedCausalRelationship`, `TariffContract` (currency-agnostic), `AutonomyACL`, `CalibrationVersion`, `ConfigVersion`, `ModelVersion`.
     - `ConfigLifecycle` state machine enforcing `draft -> validate -> approve -> publish -> rollback` with immutable version hashes and audit timestamps.
2. **SQLite Schema & Migration Contract**     &#x20;
   - **Edit:** storage.py
   - **Preferred non-breaking migration:** Add `CREATE TABLE IF NOT EXISTS config_versions (version_id TEXT PRIMARY KEY, parent_version_id TEXT, lifecycle_state TEXT NOT NULL CHECK (lifecycle_state IN ('draft','validated','approved','published','rolled_back')), created_at TEXT NOT NULL, actor_id TEXT, payload TEXT NOT NULL) STRICT` and `CREATE INDEX IF NOT EXISTS config_versions_state ON config_versions(lifecycle_state, created_at DESC)`, keeping `PRAGMA user_version = 3` so existing `test_advisory_storage.py` assertions remain valid *(alternative: bump to `user_version = 4` alongside coordinated test updates — requires explicit approval)*.
   - **Edit:** building_runtime.py & building_ws.py:     &#x20;
     - Change default autonomy from `L1_ADVISORY` to `L0` for controller and newly discovered devices.
     - Add `building/config_{draft,validate,approve,publish,rollback}` WS commands backed by `config_versions`.
     - Keep legacy `save_model()` routing through draft+validate internally without breaking existing callers.
3. **Off-Event-Loop Worker & Intel N100 Resource Governor**     &#x20;
   - **Edit:** resource.py, worker_bridge.py, ehx_core/n100_diagnostics.py:     &#x20;
     - Extend `ResourceBudget` with `max_training_duration_s: int`, `inference_min_interval_s: int`, and explicit 4-tier priority enum (`SAFETY_TELEMETRY = 1`, `LIVE_UI = 2`, `SCHEDULED_OPT_FORECAST = 3`, `LEARNING_BACKTEST_WHATIF = 4`).
     - Ensure `worker_bridge.py` enforces job timeout/cancellation and refuses Tier 3/4 jobs when CPU/RAM pressure thresholds are breached.
     - Add explicit `WatchdogStatus` distinguishing `software_watchdog` from `hardware_watchdog` (`available=False` unless verified).
4. **Unified Safety & Control Gateway Write-Lock (P01 Prep / P08 Core)**     &#x20;
   - **Edit:** safety.py, ehx_core/safe_control.py, ehx_core/multi_utility.py:     &#x20;
     - Consolidate `evaluate_control_proposal_dry_run` and `SafeControlGateway` behind one gateway contract enforcing: (1) `AutonomyACL` (`L0` default, user exclusion), (2) capability + manufacturer limits, (3) freshness/validity (`stale` rejected), (4) conflict arbitration + rate limit, (5) timeout/ACK/audit/safe fallback, (6) global emergency pause + hard **write-lock** whenever runtime mode is `SIMULATION`, `BACKTEST`, or `SHADOW`.
     - Keep `physical_control_supported = False` (`L3`/`L4` physically locked until hardware qualification).

### **Phase `P02` — Discovery, Onboarding, Mapping & Multi-Resource Topology (depends on `P01`)**

- **Edit:** ehx_core/building_discovery_core.py, building_discovery.py, config_flow\.py:     &#x20;
  - Stamp every newly discovered `BuildingDevice` with `autonomy = L0`, `hardware_qualified = False`, and separated `mapping_confidence`, `operational_state`, `capability`, and `provenance`.
  - Keep native HA auth first and geometry/3D strictly optional.
- **Edit:** ehx_core/topology.py:     &#x20;
  - Generalize `node_balance()` beyond `AC`/`DC` to typed multi-resource conservation (electrical, hydraulic, thermal, gas, potable water, storage delta) with potable-vs-heating loop separation.
  - Add pure hydraulic heat transfer helper: `thermal_power_kw(mass_flow_kg_s, specific_heat_kj_kg_k, delta_t_k) -> Q = m_dot * c_p * dT`, strictly separated from electrical input `P_el` (deriving `COP = Q / P_el` only when both are measured/valid).

### **Phase `P04` — Shared Frontend Design System (parallel with `P01`/`P02`)**

- **Edit:** panel/tokens.css & docs/branding/tokens.json *(pending `ADR-D1`)*: align to frozen Warm Sand & Indigo tokens with AA-safe darker text ink tokens for Amber `#D97706` body text.
- **Edit:** panel/advisory-panel.js & panel/panel.css: add global **Basic vs. Expert** toggle (preserving critical alerts in Basic mode) and separate **Provenance** pill from **Operational Status** chip. *(11-category / 32-screen nav migration gated on `ADR-D2`.)*
- **Edit:** panel/charts.js & panel/health-center.js: fix `renderRelationshipGraphSvg` arrowhead perimeter offset; localize comfort profile `<select>` option labels; add reusable Sankey/conservation SVG primitive.

### **Phase `P09` Baseline Contract — Versioned Financial Cash-Flow Solver**

- **New (stdlib-only):** `custom_components/effihavex_ai/ehx_core/cashflow.py` (integrated later with `what_if.py`, keeping currency generic instead of hardcoded PLN):     &#x20;
  - Inputs: `initial_capex: Decimal`, `annual_net_cashflows: tuple[Decimal, ...]`, `discount_rate: Decimal`, `currency: str`.
  - Outputs: `simple_payback_years`, `discounted_payback_years`, `npv`, `irr`, `irr_status` (`unique | undefined_no_sign_change | multiple_sign_changes | no_convergence`), `payback_status` (`achieved | not_achieved`).

---

## **3. Drafted Targeted Test Cases (Ready to Implement After Approval)**

1. **`tests/test_canonical_model_p01.py`**     &#x20;
   - Lifecycle transitions: valid `draft -> validate -> approve -> publish -> rollback`; reject `draft -> publish` skipping validation/approval; reject mutation of published immutable version.
   - Schema: all 12 `TypedResourcePort` values round-trip; reject `potable_water <-> heating_water` connection; verify zero hardcoded reference equipment or tariffs.
   - Epistemic separation: `provenance`, `state`, `capability`, `autonomy` stored independently; `unchanged != stale` for event-driven sensors.
   - SQLite `config_versions` migration preserves `PRAGMA user_version = 3` and existing rows.
2. **`tests/test_safety_gateway_p01.py`**     &#x20;
   - Newly discovered device defaults to `L0` and `hardware_qualified = False`.
   - Direct bypass attempt rejected; 100% of commands pass through unified gateway.
   - `SIMULATION`, `BACKTEST`, and `SHADOW` write-lock rejects 100% of live dispatch attempts.
   - Stale telemetry rejected; emergency pause overrides `L0`–`L4`; `physical_control_supported` remains `False`.
   - Resource governor rejects Tier 3/4 jobs under pressure and reports `software_watchdog` vs. `hardware_watchdog` accurately.
3. **`tests/test_conservation_p02.py`**     &#x20;
   - Electrical bus conservation: `PV + grid_import + bat_discharge == load + grid_export + bat_charge + losses` within tolerance; battery treated as storage delta, never primary source.
   - Hydraulic heat calculation: `m_dot = 0.2 kg/s`, `c_p = 4.186 kJ/(kg·K)`, `dT = 5 K` → `Q = 4.186 kW`, kept distinct from electrical input `P_el` (`COP = Q / P_el`).
   - Reject unisolated potable/heating loop link and flag duplicate main/submeter accounting.
4. **`tests/test_cashflow_p09.py` (`REQ-FIN-01` fixture)**     &#x20;
   - **Reference fixture:** CapEx `EUR 14,500`, net savings `EUR 2,180/yr`, horizon `15` yrs, discount rate `5%`:     &#x20;
     - Simple payback: `14500 / 2180 = 6.6514` yrs (**\~6.65 yrs**)
     - Discounted payback: **\~8.29 yrs** (\~8.3 yrs)
     - NPV: `2180 * (1 - 1.05^-15) / 0.05 - 14500 = 8,127.65` (**\~EUR 8,128**)
     - IRR: **\~12.44%** (\~12.4%)
   - **Edge cases:** all-positive / all-negative flows (`undefined_no_sign_change`), multiple sign changes (`multiple_sign_changes` detected explicitly), negative NPV, and non-payback within horizon (`payback_status = "not_achieved"`).

---

## **4. Risks, Affected Files & Owner Decisions Required Before Code Edits**

### **Risks**

- **Dual-registry breakage:** Modifying `module_status.json` taxonomy before updating `tools/fast_gate.py`, `tests/test_module_status.py`, and `tests/frontend/advisory-panel.browser.mjs` will fail CI.
- **SQLite version bump:** Changing `PRAGMA user_version` away from `3` breaks `tests/test_advisory_storage.py:193` unless coordinated atomically.
- **WCAG AA contrast:** Applying `#D97706` as body text on `#FBF8F3` drops contrast below `4.5:1` (\~`3.12:1`); needs a dedicated darker ink token for body copy.
- **Currency refactoring:** Renaming `_pln` fields without a transitional compatibility shim will break `test_wp12_runtime.py`, `test_wp13_acceptance.py`, and `panel/what-if.js`.

### **Decisions Needed (`ADR-D1`–`ADR-D7`)**

1. **`ADR-D1`:** Adopt frozen `docs/UI_DESIGN_SYSTEM.md` tokens (with AA-safe Amber text ink) or keep current `panel/tokens.css`?
2. **`ADR-D2`:** Migrate navigation to 11 categories / 32 screens atomically or keep 5 groups / 33 views as aliases?
3. **`ADR-D3`:** Keep root `MODULE_STATUS.json` (`P00`–`P10`) separate from runtime `docs/MODULE_STATUS.json` or unify them?
4. **`ADR-D4`:** Approve extending `resource.py` `ResourceBudget` with `max_training_duration_s`, `inference_min_interval_s`, and 4-tier priority queue enforcement (preserving optional companion add-on boundary)?
5. **`ADR-D5`:** Approve consolidating `safety.py`, `ehx_core/safe_control.py`, and `ehx_core/multi_utility.py` into one Safety & Control Gateway with `L0`–`L4` ACLs (`L0` default, `physical_control_supported = False`)?
6. **`ADR-D6`:** Approve currency-agnostic refactoring of `_pln` fields (keeping `polish_market.py` as optional regional adapter)?
7. **`ADR-D7`:** Supply the 32 missing `watermarked_img_*` assets from `docs/UI_MOCKUP_MANIFEST.json` or formally waive them in favor of live HTML/SVG prototypes + Chrome E2E screenshots?

Once you confirm these decisions (or approve starting `P01` with the recommended non-breaking defaults: additive `config_versions` keeping `user_version = 3`, `L0` default, unified gateway write-lock, and `cashflow.py` fixture), I can execute `P01` immediately.