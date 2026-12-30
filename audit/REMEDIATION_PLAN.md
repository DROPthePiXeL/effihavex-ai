# Remediation Plan, External Benchmarking & Commercial Roadmap — EffiHavex AI

**Audit Date:** 2026-12-24  
**Strategy:** Group related fixes into **8 cohesive work packages** prioritized strictly by **Safety & Correctness → Hygiene & CI → Container Security & Performance → Runtime Integration → Domain Capabilities → UX & Extensibility** to minimize duplicate work and AI coding-agent token consumption.

---

## Work Packages

### `WP-FIX-01` — Working Tree Stabilization, Registry Sync, CI Coverage & Broken Benchmark Fix
- **Objective:** Eliminate mid-WP7 drift, remove dead crash artifacts, fix `benchmark_optimization.py` and `local_assistant.py`, and close CI blind spots.
- **Related Findings:** `EHX-AUD-002`, `EHX-AUD-014`, `EHX-AUD-019`, `EHX-AUD-025`, `EHX-AUD-027`
- **Files / Modules:** `docs/MODULE_STATUS.json`, `custom_components/effihavex_ai/module_status.json`, `docs/CONTEXT.md`, `kernel.errors.txt`, `local_assistant.py`, `tools/benchmark_optimization.py`, `tools/check_packages.py`, `tools/fast_gate.py`, `.github/workflows/tests.yml`, `ehx_core/compute_capability.py`.
- **Required Changes:** Commit/branch mid-WP7 changes cleanly; designate single source-of-truth `module_status.json`; remove `kernel.errors.txt`; fix `tools/benchmark_optimization.py:59` (`len(model.intervals)`); fix `local_assistant.py:55` missing `unit_of_measurement` `KeyError` & unsafe unit division (either remove until wired or register + test); update `check_packages.py` to run **all 6** HA test suites; expand CI to run all optimizer suites, `node --test`, `fast_gate.py`, `ruff`, and dependency audit; add registry-vs-`LAZY_VIEWS` parity check to `fast_gate.py`; classify Windows GPUs cleanly in `compute_capability.py`.
- **Dependencies:** None (first batch).
- **Acceptance Criteria:** Clean committed working tree; `benchmark_optimization.py` exits `0` with valid JSON; `fast_gate.py` enforces status/view parity; CI covers 100% of test suites.
- **Required Tests:** `fast_gate.py`, `pytest`, `node --test`, `benchmark_optimization.py`, unit tests for `local_assistant.py` and `compute_capability.py`.
- **Estimated Complexity:** Low–Medium (S–M)
- **Risks:** Committing unreviewed WP7 code prematurely — keep WP7 features explicitly labeled experimental/shadow-only until `WP-FIX-04` completes.
- **Expected Benefits:** Eliminates silent CI blind spots, removes stale diagnostics contradictions, cuts AI context overhead.

### `WP-FIX-02` — Safety Gates, Core Mathematical & Logic Fixes
- **Objective:** Fix every verified mathematical/logic defect in active safety, advisory, forecasting, Shadow Mode, and learning modules.
- **Related Findings:** `EHX-AUD-003`, `EHX-AUD-004` (EWMA bug), `EHX-AUD-006`, `EHX-AUD-007`, `EHX-AUD-012`
- **Files / Modules:** `ehx_core/advisory.py`, `ehx_core/forecast_baseline.py`, `shadow_metrics.py`, `ehx_core/learning.py`, `learning.py`, `runtime.py`, `docs/safety/constraints.json`, `tests/test_foundation.py`, `tests/test_ha_learning.py`.
- **Required Changes:**
  - `evaluate_battery`: add configurable deadband (`50–100 W`) and stop/reverse handling; accept `charge_efficiency` and divide charging headroom by $\eta_{\text{chg}}$.
  - `SEASONAL_EWMA`: mask residual bias to daylight/nonzero baseline hours for PV (`0.0 kW` at night); align residual profile granularity (`weekly` vs `daily`).
  - `shadow_metrics`: replace exact `actual == proposed` with configurable tolerance (e.g., `max(0.01 kWh, 2%)`), reporting exact delta transparently; warn on possible `base_load` double-counting.
  - `learning.py`: allow immediate admin emergency rollback to `previous` regardless of mode or current-hour MAE (pinning to `pinned`); mask non-diurnal PV challengers.
  - Safety: add negative unit tests for `EHX-S03`, `EHX-S05`, `EHX-S06`, `EHX-S10`; wire `OperationalStore` into `SimulationRuntime`.
- **Dependencies:** `WP-FIX-01`
- **Acceptance Criteria:** Zero nighttime PV generation in `SEASONAL_EWMA`; battery advisory exits deadlock on >50 W noise & matches `electrical.py` charging limit; Shadow accepts 0.1% meter jitter with explicit delta; immediate rollback succeeds in `auto` and `challenger`; all 4 safety negative tests pass.
- **Required Tests:** Targeted regression tests for every fixed defect + full `pytest` + `fast_gate.py`.
- **Estimated Complexity:** Medium (M)
- **Risks:** Updating `tests/test_ha_learning.py:83` which previously asserted rollback failure — document behavioral change clearly.
- **Expected Benefits:** Eliminates physically wrong recommendations, false Shadow rejections, and blocked emergency rollbacks.

### `WP-FIX-03` — Container Security, SQLite Batching, Resource Pressure & HA Lifecycle Hardening
- **Objective:** Make deployment safe, multi-arch, optimizer-ready, N100 I/O-friendly, and compliant with HA lifecycle best practices.
- **Related Findings:** `EHX-AUD-009`, `EHX-AUD-015`, `EHX-AUD-016`, `EHX-AUD-020`
- **Files / Modules:** `deploy/home-assistant/effihavex_engine/{Dockerfile, config.template.json, run.py}`, `Dockerfile`, `storage.py`, `const.py`, `runtime.py`, `__init__.py`, `config_flow.py`.
- **Required Changes:** Add `USER 65532:65532`, optional/layered `scipy`/`numpy` install, `aarch64` arch support, valid bind/TLS default & preserved safe env (`PATH`, `TZ`, `SSL_CERT_FILE`) in `run.py`; implement batched transactional `record_measurements` + WAL tuning in `OperationalStore`; wire `ResourceManager.observe_pressure` and align `RESOURCE_PROFILES` (`adaptive`, `extended`, `custom`); add `async_remove_entry` SQLite cleanup, corrupt DB quarantine + HA Repair issue, and `async_step_reconfigure`.
- **Dependencies:** `WP-FIX-01`
- **Acceptance Criteria:** Container runs non-root UID `65532` and imports `scipy.optimize.milp`; 1,000-row batched SQLite write ≥10× faster than `4.61 s`; pressure test defers optional tasks; `async_remove_entry` deletes entry-scoped DB files.
- **Required Tests:** Container build/smoke test; SQLite batch + corruption recovery test; pressure-adaptation test; Linux HA tests for removal, reconfigure, and mid-stream `W`↔`kW` unit switch.
- **Estimated Complexity:** Medium–High (M–L)
- **Risks:** Multi-arch wheel availability for `scipy` on `aarch64` — verify pinned wheel/build time in CI.
- **Expected Benefits:** Closes container root security flaw, prevents N100 SSD/eMMC wear, unlocks HA OS MILP runtime.

### `WP-FIX-04` — What-If & NILM Stabilization + Automated Test Suites
- **Objective:** Bring uncommitted WP7 `what_if` and `signatures` modules to verified quality with real test coverage.
- **Related Findings:** `EHX-AUD-008`, `EHX-AUD-011`
- **Files / Modules:** `ehx_core/what_if.py`, `what_if.py`, `ehx_core/signatures.py`, `signatures.py`, `tests/test_what_if.py` *(new)*, `tests/test_signatures.py` *(new)*, `tests/test_ha_what_if.py` *(new)*, `tests/test_ha_signatures.py` *(new)*.
- **Required Changes:**
  - `signatures.py`: replace `self.samples.clear()` on single transient glitches with gap markers; strictly validate `W`/`kW`; document sampling-frequency limits in UI/docs; optionally persist compact state across restarts.
  - `what_if.py`: switch `ev_start`, `shift_hours`, `reference_pv` to local timezone with causal (non-wrapping) shift; clarify/default round-trip efficiency; add bounded gap tolerance (e.g., ≥98% coverage with disclosed missing hours); add tariff-aware battery dispatch option (grid arbitrage); optimize 8,760h replay loop for N100 deadline budget.
- **Dependencies:** `WP-FIX-01`
- **Acceptance Criteria:** Zero `clear()` wipes on single `unavailable`; causal shift & G12 battery arbitrage produce exact hand-checked savings; 4-scenario 8,760h run completes well within deadline; full unit + HA tests passing.
- **Required Tests:** Comprehensive unit & HA suites covering DST, gaps, arbitrage, efficiency, noise preservation, auth, and stale-revision rejection.
- **Estimated Complexity:** High (L)
- **Risks:** Annual Recorder query latency on HA OS — consider async progress/caching.
- **Expected Benefits:** Reliable investment estimates and resilient NILM step detection.

### `WP-FIX-05` — Tier A ↔ Tier B Runtime Bridge, Strategy Studio Pruning/MILP & S2 Reformulation
- **Objective:** Connect Home Assistant to `ehx_worker`, fix S2 MILP convergence & heat pump physics, and break past the 3-load DFS ceiling.
- **Related Findings:** `EHX-AUD-001`, `EHX-AUD-005`, `EHX-AUD-013`
- **Files / Modules:** `ehx_worker/protocol.py`, `ehx_worker/http.py`, `ehx_worker/optimization_s2.py`, `ehx_worker/scenario_s2.py`, `ehx_worker/thermal.py`, `worker_client.py`, `runtime.py`, `config_flow.py`, `diagnostics.py`, `ehx_core/load_schedule.py`.
- **Required Changes:** Expose `optimize_s1`, `optimize_s2`, `thermal_calibrate`, `mpc_backtest` via typed minimized Tier B HTTP API; wire supervised `WorkerClient` into `runtime.py` with circuit breaker + Tier A fallback; reformulate S2 `_rolling_dwell` with tighter start-up/shut-down indicators + warm-start + 24h MPC default; add outdoor/flow-dependent $\text{COP}(T_{\text{out}}, T_{\text{flow}})$, inverter modulation `[P_min, P_max]`, and optional 2R2C slab+air thermal model; add branch-and-bound pruning/symmetry breaking to `load_schedule.py` + optional Tier B MILP offload for >2 loads.
- **Dependencies:** `WP-FIX-02`, `WP-FIX-03`
- **Acceptance Criteria:** Tier A executes real S1/S2 jobs via loopback/mTLS Tier B and survives worker outage cleanly; `benchmark_s2` achieves ≤1% gap within target budget (and clearly documented N100 budget); 3–6 flexible loads solve optimally without hitting `search_limit`.
- **Required Tests:** Tier A→B loopback & mTLS integration tests; worker-outage fallback test; S2 variable-COP warm-daytime preference test; 2R2C analytic step-response test; 3–6 load optimality test.
- **Estimated Complexity:** High (L)
- **Risks:** Largest architectural step — keep S1 live first, then S2, preserving backward-compatible API v1 envelopes.
- **Expected Benefits:** Turns EffiHavex AI from isolated local rules into a true MPC-based HEMS.

### `WP-FIX-06` — Polish Market Intelligence (Net-Billing, Holidays, Dynamic Schedules) & Weather-Aware Forecasting
- **Objective:** Deliver accurate Polish household economics and weather-driven PV/thermal forecasts with calibrated uncertainty.
- **Related Findings:** `EHX-AUD-004` (weather/quantiles), `EHX-AUD-010`
- **Files / Modules:** `ehx_core/tariffs.py`, `ehx_core/tariff_calendar.py`, `ehx_core/tariff_forecast.py`, `ehx_core/forecast_baseline.py`, `forecast_runtime.py`, new `ehx_core/net_billing.py`, `ehx_core/polish_holidays.py`, optional weather/irradiance adapter.
- **Required Changes:** Implement Polish net-billing ledger (`RCE`/`RCEm`, `1.23×` credit multiplier per Dz.U. 2024 poz. 1847, 12-month FIFO deposit expiry, 20%/30% refund caps, negative RCE zero floor); separate energy commodity vs distribution/capacity/fixed fees & gross/net VAT; add Polish public holiday table (G12w/G13); support versioned future price-schedule ingestion from explicit HA dynamic-price sensors (PSE/ENTSO-E/TGE formats); add optional weather/irradiance integration, calibrated P10–P90 conformal intervals, and scheduled forecast refresh.
- **Dependencies:** `WP-FIX-02`, `WP-FIX-05`
- **Acceptance Criteria:** Hand-checked net-billing ledger matches Polish legal rules across positive/negative RCE & 12-month expiry; calibrated P10–P90 coverage reaches ~75–85% on rolling-origin benchmarks; weather-aware PV improves MAE over seasonal baseline.
- **Required Tests:** Net-billing invoice tests, Polish holiday DST tests, future entity schedule validation, rolling-origin weather forecast benchmark (offline fixtures).
- **Estimated Complexity:** High (L)
- **Risks:** External weather/price API outages — strict local caching and graceful fallback to seasonal baseline required.
- **Expected Benefits:** Essential commercial differentiator for Polish residential prosumers.

### `WP-FIX-07` — Battery Health (`EHX-205`), 3-Phase/Counter Wiring & Capability Device Layer
- **Objective:** Add battery wear economics, 3-phase DTSU666 / cumulative reset handling, and vendor-neutral device profiles.
- **Related Findings:** `EHX-AUD-021`, `EHX-AUD-022`, `EHX-AUD-023`
- **Files / Modules:** new `ehx_core/battery_health.py`, new `ehx_core/device_profiles.py`, `runtime.py`, `advisory_runtime.py`, `ehx_core/advisory.py`, `ehx_core/what_if.py`.
- **Required Changes:** Implement EFC counter, DOD-band histogram, LFP/NMC throughput wear cost (PLN/kWh), temperature derating warnings; wire `analyze_counter` & `node_balance` into HA runtime; add L1/L2/L3 3-phase power roles; create declarative read-only capability profiles (starting with generic + Deye/DTSU666 templates clearly labeled *unverified on hardware*).
- **Dependencies:** `WP-FIX-02`, `WP-FIX-03`
- **Acceptance Criteria:** Wear-cost break-even suppresses unprofitable micro-cycling; meter reset detected in HA runtime; 3-phase sum mismatch flagged; Installation A & B map cleanly via capability profiles.
- **Required Tests:** EFC/DOD synthetic tests, counter reset HA test, 3-phase imbalance test, profile schema validation.
- **Estimated Complexity:** High (L)
- **Risks:** Never claim hardware verification without testing physical inverter/meter registers.
- **Expected Benefits:** Protects battery lifetime and prepares multi-vendor onboarding.

### `WP-FIX-08` — Frontend Bug Fixes, Onboarding Wizard, Panel Split, XAI & Spatial Twin Schema
- **Objective:** Polish UX, remove dead ends, split monolithic JS, introduce homeowner XAI, and prepare clean 2D/3D Floor Plan extensibility.
- **Related Findings:** `EHX-AUD-017`, `EHX-AUD-018`, `EHX-AUD-024`, `EHX-AUD-026`, `EHX-AUD-028`
- **Files / Modules:** `panel/advisory-panel.js`, `panel/signatures.js`, `panel/shadow.js`, `sources.py`, `docs/ui/NAVIGATION.md`, `docs/ui/DESIGN_SPEC.md`, new `ehx_core/spatial.py`, new `ehx_core/explain.py`.
- **Required Changes:** Fix `PROFILE_CHOICES` (`"extended"`), `signal.aborted` guards, and `REQUEST_COMMANDS`; visually group/hide unimplemented sidebar routes; replace UTC minute offsets with local `HH:MM` pickers; add inline SVG Energy Flow & SVG Forecast chart with P10–P90 bands; build 4-step Setup Wizard with HA Device/Area discovery; incrementally split `advisory-panel.js`; add `DecisionExplanation` XAI schema (PL/EN); add decoupled `spatial_scene` JSON schema for future lazy-loaded 2D/3D viewer.
- **Dependencies:** `WP-FIX-01`, `WP-FIX-05` (for full XAI)
- **Acceptance Criteria:** Zero dead links in primary nav; Diagnostics shows `"extended"` cleanly; no DOM race on tab switches; Strategy Studio uses local clock; bundle remains well within 300 KB gz; `advisory-panel.browser.mjs` green on Linux/desktop CI.
- **Required Tests:** Node unit tests, browser E2E suite (desktop + 320 px mobile), PL/EN XAI template tests, `spatial_scene` security/traversal tests.
- **Estimated Complexity:** Medium–High (M–L)
- **Risks:** Scope creep — split into sub-PRs (bugfixes → nav/charts → wizard → module split → XAI/spatial schema).
- **Expected Benefits:** Homeowner-ready polish, faster maintenance, clean path to 2D/3D Digital Twin.

---

## External Benchmarking & Citations (Section 17)

| Reference | URL | What It Does Better | How EffiHavex AI Can Differentiate |
|---|---|---|---|
| **Home Assistant Developer Docs & Integration Quality Scale** | https://developers.home-assistant.io/ | Formal Bronze/Silver/Gold/Platinum checklist (`quality_scale.yaml`), `reconfigure`, `repairs`, `has_entity_name`, `hassfest` CI checks. | Deep building-energy optimization + local MPC beyond basic sensor dashboards. |
| **EMHASS** | https://github.com/davidusb-geek/emhass | Mature day-ahead & naive-MPC MILP optimization via HiGHS/CVXPY, flexible loads, PV/load forecasting, well-adopted HA community add-on. | Native HA config UX, strict non-actuating safety gates, Polish net-billing, built-in 1R1C/2R2C thermal twin, and hardware-adaptive N100 governance. |
| **evcc** | https://github.com/evcc-io/evcc | Best-in-class plug-and-play device/inverter/meter/EVSE catalog (Modbus/SunSpec/EEBus/OCPP) and clean real-time flow UI. | Holistic building thermal + battery + multi-load MPC + forecasting (evcc focuses mainly on EV/surplus control). |
| **OpenEMS** | https://github.com/OpenEMS/openems | Industrial-grade modular Edge architecture and real-time hardware controller abstractions for commercial storage/grid sites. | Lightweight Python/HA-OS footprint tailored to Intel N100 residential homes without Java/OSGi overhead. |
| **Polish Net-Billing (RCE / RCEm, Dz.U. 2024 poz. 1847 / PSE)** | https://www.gov.pl/ (Act amendments; PSE RCE/RCEm publications) | Legal standard: 1.23× export credit multiplier, 12-month deposit expiry, 20%/30% refund cap, negative RCE zero-floor, non-offsettable distribution fees. | First-class native Polish market accounting rather than generic single-price formulas. |
| **Residential RC Thermal Modeling & Weather-Dependent COP MPC** | Literature standard (1R1C vs 2R2C slab+air + Carnot/LTV COP) | Accurate modeling of concrete underfloor slab phase lag and cold-weather heat pump COP drop (2×–3×). | Right-sized 2R2C + $\text{COP}(T_{\text{out}}, T_{\text{flow}})$ inside HiGHS MILP fits N100 cleanly. |
| **NILM Sampling-Frequency Limits** | Smart-meter disaggregation literature (1 Hz vs 1 min vs 15 min) | Clearly establishes that 15-min/hourly data cannot separate household appliances; only ≥1–60 s polling detects large step loads. | Honest confidence scoring + zero false claims on low-frequency meters. |

---

## Compact AI Collaboration Context System (Section 18)

To reduce token waste and prevent Codex/Gemini drift across sessions:
1. **Single Source of Truth:** Remove the duplicate registry conflict — edit only `docs/MODULE_STATUS.json` and auto-sync `custom_components/effihavex_ai/module_status.json` during packaging/Fast Gate (failing if out of sync).
2. **Compact `docs/CONTEXT.md` (<200 lines):** Hold only current verified version, HEAD commit, working tree status, active WP, top 5 known blockers, and canonical test commands.
3. **Archive Historical WP Logs:** Move superseded WP0–WP5 narrative notes into `docs/archive/` so agents stop reading stale specs every session.
4. **Automated Drift Gate in `tools/fast_gate.py`:** Enforce parity between `manifest.json`, `docs/MODULE_STATUS.json`, `custom_components/effihavex_ai/module_status.json`, and `LAZY_VIEWS` in `advisory-panel.js`.
5. **Structured Task Queue (`docs/NEXT_TASKS.md`):** Reference stable finding IDs (`EHX-AUD-xxx`) and explicit acceptance commands so every AI turn stays small and verifiable.

---

## Commercial Readiness Roadmap (Section 19)

| Stage | Current Status | Gate Criteria Required |
|---|---|---|
| Development Prototype | **Reached** *(dirty WP7)* | Clean WP7 commit & `WP-FIX-01` |
| Personal Home (read-only/advisory) | **Conditional** | `WP-FIX-01..03` + Linux HA suite green |
| Public Alpha | **Not Ready** | `WP-FIX-01..04` + nav dead-end cleanup + `LICENSE` decision |
| Public Beta | **Not Ready** | `WP-FIX-05..06` + Setup Wizard + verified Intel N100 7-day soak test |
| Production | **Not Ready** | `WP-FIX-07..08` + physical hardware verification (Deye/DTSU666/HP) + full CI + mTLS pen-test |
| Commercial Product | **Not Ready** | Licensing/IP decision (no GPL/AGPL blockers in current runtime deps: Apache-2.0, BSD-3, MIT), support runbooks, HACS/store signing, upgrade rollback, SLA docs |
