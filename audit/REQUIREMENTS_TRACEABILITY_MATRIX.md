# Requirements Traceability Matrix — EffiHavex AI

**Audit Date:** 2026-12-24  
**Verified Version:** `0.11.0` (Engine `0.4.6`, HEAD `85ab7716c78c1c71fe04860900ba7dc16e7b9b28` + uncommitted mid-WP7 working tree)

**Status Taxonomy:**
- `Fully implemented and verified`
- `Implemented but insufficiently tested`
- `Partially implemented`
- `Experimental prototype`
- `Placeholder`
- `Mock implementation`
- `Documented but not implemented`
- `Broken`
- `Blocked by missing hardware or external dependencies`

---

## Part A: Current-Release Scope (`v0.11.0` + uncommitted mid-WP7)

### A.1 Core Architecture & Functional Modules

| Req ID | Requirement | Module | Implementation Location | Status | Existing Tests | Verification Evidence | Missing Functionality | Next Action |
|---|---|---|---|---|---|---|---|---|
| `REQ-ARCH-01` | Stdlib-only `ehx_core`, no HA imports | Core | `custom_components/effihavex_ai/ehx_core/*.py` | Fully implemented and verified | `tests/test_architecture.py` | Fast Gate `safety-isolation-and-worker-api`: 34 PASS / 179 subtests | None | Keep guard in CI |
| `REQ-ARCH-02` | Tier A ↔ Tier B runtime bridge & mTLS worker | Tier A / Tier B | `worker_client.py`, `ehx_worker/http.py`, `ehx_worker/protocol.py` | Partially implemented | `test_worker.py`, `test_remote_worker.py` (7 OpenSSL skips on Win) | Zero runtime callers of `WorkerClient`; HTTP lacks S1/S2/thermal/MPC | Runtime wiring, HTTP capabilities (`EHX-AUD-001`) | `WP-FIX-05` |
| `REQ-OPT-01` | S1 battery/grid MILP cost & self-consumption optimization | Tier B | `ehx_worker/optimization.py`, `ehx_worker/scenario_s1.py` | Partially implemented | `test_optimization.py`, `test_joint_dispatch.py` | Direct `solve_s1` 192 steps: LP `980 ms`, MILP `1019 ms`, gap `0.63%` (i9) | Not exposed over HTTP or callable from HA; `benchmark_optimization.py` broken | `WP-FIX-01`, `WP-FIX-05` |
| `REQ-OPT-02` | S2 heat pump + DHW + battery MILP optimization | Tier B | `ehx_worker/optimization_s2.py`, `ehx_worker/scenario_s2.py` | Broken | `test_optimization_s2.py`, `test_validation_s2.py` | `benchmark_s2` EXIT 1: gap `5.39%` > 1% @ `11.03 s` (i9) | Constant COP, ON/OFF only, 1R1C, slow dwell formulation (`EHX-AUD-005`) | `WP-FIX-05` |
| `REQ-OPT-03` | Single-load & multi-load Strategy Studio planner | Tier A | `ehx_core/flexible_plan.py`, `ehx_core/load_schedule.py` | Partially implemented | `test_load_schedule.py`, `test_ha_integration.py` | Rational check strong; DFS hits limit at 3 loads (`132.91 ms`, `optimal=False`) | No battery coupling, DFS cap (`EHX-AUD-013`), UTC offsets in UI | `WP-FIX-05`, `WP-FIX-08` |
| `REQ-OPT-04` | Real-time battery advisory setpoint | Tier A | `ehx_core/advisory.py` | Broken | `test_ha_integration.py` (basic case) | Deadlock on >1 W reverse current; ignores $\eta_{\text{chg}}$ (`EHX-AUD-003`) | Direction-reversal handling, $\eta_{\text{chg}}$, tariff/wear cost | `WP-FIX-02` |
| `REQ-FC-01` | Offline 24h PV & base-load baseline forecasts | Core / Tier B | `ehx_core/forecast_baseline.py`, `ehx_worker/forecast.py` | Broken | `test_forecast.py` | `SEASONAL_EWMA` predicts `2.0551 kW` PV at midnight; `seasonal` P10–P90 = `0%` | Nighttime mask, calibrated quantiles, profile alignment (`EHX-AUD-004`) | `WP-FIX-02` |
| `REQ-FC-02` | Native HA on-demand Recorder forecast | Tier A | `forecast_runtime.py`, `forecast_history.py` | Partially implemented | `test_forecast_history.py`, `test_ha_integration.py` (Win-skipped) | 14-day Recorder medians; no quantiles in HA; manual trigger only | Weather/irradiance, thermal demand, auto schedule, P10–P90 | `WP-FIX-06` |
| `REQ-DT-01` | Electrical bus & battery digital twin simulation | Core / Tier B | `ehx_core/electrical.py`, `ehx_worker/digital_twin.py` | Fully implemented and verified | `test_digital_twin.py` | Simulation resid `2.22e-16 kWh`; Install A/B refs residual `0.0` | Offline only; no HA live twin binding | `WP-FIX-05` |
| `REQ-DT-02` | Building thermal 1R1C model & calibration | Tier B | `ehx_worker/thermal.py` | Fully implemented and verified | `test_thermal.py` | Matches analytic exponential to `1e-12`; Ref Bldg resid `1.11e-16 kWh` | Single-zone 1R1C only (no 2R2C slab inertia); offline only | `WP-FIX-05` |
| `REQ-TAR-01` | Fixed/ToU/manual tariffs, DST `Europe/Warsaw`, negative prices, Decimal | Core / Tier A | `ehx_core/tariffs.py`, `ehx_core/tariff_calendar.py`, `tariff_runtime.py` | Fully implemented and verified | `test_tariffs.py`, `test_tariff_calendar.py` | 23h/25h DST, fold/gap, PLN/MWh ↔ PLN/kWh verified | No Polish net-billing, fees/VAT, holidays, or entity future schedule (`EHX-AUD-010`) | `WP-FIX-06` |
| `REQ-MET-01` | Normalization, units, stale/future/invalid flags | Core / Tier A | `ehx_core/measurements.py`, `runtime.py` | Fully implemented and verified | `test_core_telemetry.py` | Good quality flags & timestamp skew checks | `W`↔`kW` mid-stream unit switch test missing; 3-phase missing | `WP-FIX-03`, `WP-FIX-07` |
| `REQ-MET-02` | Counter reset/rollover & node balance checks | Core | `ehx_core/counters.py`, `ehx_core/topology.py` | Partially implemented | `test_core_telemetry.py` | Works in unit tests; zero runtime callers in HA | Unwired in HA runtime (`EHX-AUD-022`) | `WP-FIX-07` |
| `REQ-SHD-01` | Shadow Mode metered counterfactual review | Tier A | `shadow_runtime.py`, `shadow_metrics.py`, `panel/shadow.js` | Broken | `test_shadow_metrics.py`, `test_ha_shadow.py` (Win-skipped) | `1.998 kWh` vs `2.0 kWh` returns `unequal_energy`, `benefit=None` | Tolerance band, `decompose_base_load` wiring (`EHX-AUD-006`), `signal.aborted` | `WP-FIX-02`, `WP-FIX-08` |
| `REQ-LRN-01` | Adaptive Learning laboratory (uncommitted WP7) | Core / Tier A | `ehx_core/learning.py`, `learning.py`, `panel/learning.js` | Experimental prototype | `test_ha_learning.py` (Win-skipped) | Rollback blocked in `auto`/immediate `challenger`; `linear` predicts `1.01 kW` PV at midnight | Safe emergency rollback, diurnal PV challengers, planner link (`EHX-AUD-007`) | `WP-FIX-02` |
| `REQ-WI-01` | What-If scenario simulator (uncommitted WP7) | Core / Tier A | `ehx_core/what_if.py`, `what_if.py`, `panel/what-if.js` | Implemented but insufficiently tested | **None (0 tests)** | 1-year = `4.64 s` (i9); 0 PLN grid arbitrage; UTC wrap; 81% eff² | Tests, local TZ causal shift, gap tolerance, grid arbitrage (`EHX-AUD-008`) | `WP-FIX-04` |
| `REQ-NILM-01` | Device Signature / NILM step detector (uncommitted WP7) | Core / Tier A | `ehx_core/signatures.py`, `signatures.py`, `panel/signatures.js` | Experimental prototype | **None (0 tests)** | Single `unavailable` calls `self.samples.clear()` wiping 1,800 samples | Gap handling, persistence/warning, tests (`EHX-AUD-011`), `signal.aborted` | `WP-FIX-04`, `WP-FIX-08` |
| `REQ-AST-01` | Local Assistant read-only WS query (uncommitted WP7) | Tier A | `local_assistant.py` | Broken | **None (0 tests)** | Unwired in `__init__.py`; uncaught `KeyError` on line 55 | Registration, safe unit normalization, tests (`EHX-AUD-014`) | `WP-FIX-01` |
| `REQ-BLK-01` | Block Studio read-only dataflow (uncommitted WP7) | Core / Tier A | `ehx_core/block_studio.py`, `block_studio.py`, `panel/blocks.js` | Experimental prototype | `test_block_studio.py`, `test_ha_block_studio.py` (Win-skipped) | Strict schema validation, no actuation, dimension checks | Registry sync (`EHX-AUD-002`); HA test run on Linux | `WP-FIX-01` |
| `REQ-BT-01` | Offline MPC backtest & baseline comparison | Tier B | `ehx_worker/backtest.py`, `tools/backtest_demo.py` | Fully implemented and verified | `test_backtest.py` | Idle `0.67`, Self-cons `0.51`, MPC `0.27 PLN` (8 slots) | Not exposed to HA via Tier B HTTP | `WP-FIX-05` |
| `REQ-STR-01` | Local SQLite operational store | Tier A | `storage.py` | Partially implemented | `test_ha_integration.py` (Win-skipped) | `1,000` single writes = `4,607 ms` / `999 KB` (i9) | Batch writes, WAL tuning, corrupt DB recovery (`EHX-AUD-015`, `020`) | `WP-FIX-03` |
| `REQ-PKG-01` | HA OS Engine container & root Dockerfile | Packaging | `deploy/home-assistant/effihavex_engine/*`, `Dockerfile` | Broken | None | App runs as UID 0, no `scipy`, `amd64` only, `execve` strips env | Non-root user, optimizer layer, `aarch64`, TLS/bind (`EHX-AUD-009`) | `WP-FIX-03` |
| `REQ-SAF-01` | Non-actuating fail-closed lock & virtual gateway | Core / Tier A | `safety.py`, `runtime.py`, `switch.py` | Partially implemented | `test_foundation.py`, `test_architecture.py` | No physical service-call path exists; verified zero live actuation | `EHX-S03/S05/S06/S10` negative tests; `SimulationRuntime` audit store (`EHX-AUD-012`) | `WP-FIX-02` |

### A.2 Home Assistant Integration Checklist (Section 6)

| Item | Status | Evidence / Gap |
|---|---|---|
| Integration manifest (`manifest.json`) | Fully implemented and verified | Version `0.11.0`, domain `effihavex_ai`, `config_flow: true` |
| Config Flow | Fully implemented and verified | `config_flow.py` (`SOURCE_USER`), validated in `test_ha_integration.py` (Linux required) |
| Options Flow | Fully implemented and verified | Supports mode/profile/step/sources |
| Reconfigure Flow | Documented but not implemented | Missing `async_step_reconfigure` (`EHX-AUD-020`) |
| Configuration migration | Fully implemented and verified | `CONFIG_MINOR_VERSION` migration tested in `test_ha_integration.py` |
| `DataUpdateCoordinator` | Documented but not implemented | Uses manual/event/WS patterns (`EHX-AUD-020`) |
| Entity Registry & Device Registry | Fully implemented and verified | Hub + virtual load `via_device_id`, unique IDs `{entry_id}:{key}` |
| Area Registry | Documented but not implemented | Not correlated in discovery (`EHX-AUD-018`) |
| Entity availability / Unique IDs / Naming / Device & State classes / Units | Fully implemented and verified | Verified in `test_ha_integration.py` (`simulated_energy` omits `state_class` properly) |
| Sensor / Binary sensor / Number / Select / Switch / Button | Fully implemented and verified | Virtual load & lock entities only |
| Services and actions | Placeholder | No custom HA services registered (WS-only API) |
| Translations (`strings.json`, `en.json`, `pl.json`) | Fully implemented and verified | Both English & Polish present |
| Diagnostics | Fully implemented and verified | Redacts entity IDs/values; `worker_configured: False` hardcoded |
| Repairs | Documented but not implemented | No `issue_registry` usage (`EHX-AUD-020`) |
| Logging / Reload / Unload / Startup | Partially implemented | Reload/unload tested in Linux HA suite; SQLite corruption recovery untested |
| Integration removal (`async_remove_entry`) | Documented but not implemented | Leaves `.storage/*.sqlite3` orphans (`EHX-AUD-020`) |
| Backup and restore | Implemented but insufficiently tested | Standard HA `.storage` path; no backup/restore test |
| HACS compatibility (`hacs.json`) | Partially implemented | Valid `hacs.json` (min HA `2026.12.0`); no HACS CI validation |
| Event-loop safety (no blocking I/O / asyncio / cleanup) | Fully implemented and verified | SQLite & heavy work dispatched via `async_add_executor_job`; `entry.async_on_unload(close)` used |
| Unmanaged tasks / listeners / memory | Partially implemented | `SignatureController` unbounded restart loss; `signatures.js`/`shadow.js` missing `signal.aborted` |

### A.3 Safety & Fail-Safe Matrix (Section 10)

| Failure Scenario | Current Handling | Verified Live Command Path? |
|---|---|---|
| Home Assistant restart | Reloads options & persisted `stopped`; RAM NILM samples & simulation energy reset | **NO physical command path** |
| Integration restart | Clean `close()` on unload; re-registers panel | None |
| Communication / inverter / battery / HP unavailability | Readiness blocks recommendations (`status="unavailable"`) | None |
| Internet outage | Core is 100% local (no cloud dependency) | None |
| Missing weather / price data | Price gaps block affected slots (`export_price_gap`/`import_price_gap`); weather not used yet | None |
| Invalid / stale / future sensor values | `normalize_measurement` flags & blocks (`STALE`, `FUTURE`, `INVALID_VALUE`, `INCORRECT_UNIT`) | None |
| Incorrect forecasts / solver failure | Solver returns `limit_reached`/`infeasible`; Strategy Studio hides unvalidated schedules | None |
| Database corruption | Untested startup recovery (`EHX-AUD-020`) | None |
| Configuration errors / invalid mode | Fails closed (`ConfigEntryState.SETUP_ERROR`) | None |
| Manual override / Emergency stop | Global software `stop`/`resume` persists across reload; suspends advisory/timeline/shadow | None |
| Read-only / Simulation / Dry-run modes | `monitor`, `simulation`, `advisory` enforced; physical mode rejected | None |
| Actuator validation / rate limit / ack / readback | Virtual gateway only (`safety.py`); 4 negative tests missing (`EHX-AUD-012`) | Virtual only |

### A.4 Hardware Compatibility & Reference Installations (Sections 8–9)

| Target / Scenario | Architectural Compatibility | Simulated Compatibility | Physically Verified | Notes |
|---|---|---|---|---|
| Generic HA `sensor.*` power / SOC | Yes | Yes (unit/HA fixtures) | **UNVERIFIED** | Baseline interface |
| Deye (incl. `SUN-8K-SG04LP3-EU`) | Partial (generic sensors) | Generic battery model | **UNVERIFIED** | No vendor profile (`EHX-AUD-023`) |
| Huawei / Fronius / SMA / GoodWe / Victron / Solis | Partial (generic sensors) | No vendor simulation | **UNVERIFIED** | No vendor adapters |
| Modbus / MQTT / ESPHome | Via HA entities only | No direct transport | **UNVERIFIED** | No direct drivers |
| **Installation A** (6.05 kWp, 6 kW inv., 0→45 kWh bat) | Yes | Verified (`resid=0.0` in `ENGINEERING_VALIDATION.md`) | **UNVERIFIED** | Single-phase/3-phase agnostic |
| **Installation B** (10.8 kWp, Deye 8 kW, Felicity 16 kWh/8 kW, 16 kW grid, DTSU666 RS485) | Partial (no 3-phase DTSU666 L1–L3) | Verified 4-slot bus balance (`resid=0.0`) | **UNVERIFIED** | Needs `EHX-AUD-022`, `023` |
| **Building Reference** (139 m², underfloor, 8 kW HP, DHW) | Partial (1R1C only, constant COP) | Verified 1R1C analytic match (`1.11e-16 kWh`) | **UNVERIFIED** | Needs 2R2C & variable COP (`EHX-AUD-005`) |

---

## Part B: Future Roadmap Scope (Post-WP7 / WP8–WP9 / Commercial)

| Req ID | Requirement | Module | Status | Notes / Next Action |
|---|---|---|---|---|
| `REQ-BAT-01` | `EHX-205` Battery Health (SOH, EFC, DOD, temp, wear cost) | Battery Health | Documented but not implemented | Tracked as `EHX-AUD-021` (`WP-FIX-07`) |
| `REQ-MKT-01` | Polish Net-Billing deposit (`RCE`/`RCEm`, `1.23×`, 12m FIFO, 20/30% cap), fees, VAT, holidays | Market Intelligence | Documented but not implemented | Tracked as `EHX-AUD-010` (`WP-FIX-06`) |
| `REQ-MKT-02` | PSE / ENTSO-E / day-ahead schedule provider adapters | Market Intelligence | Documented but not implemented | `WP-FIX-06` |
| `REQ-FC-03` | Weather & irradiance-aware PV + thermal demand forecasting | Forecasting | Documented but not implemented | `WP-FIX-06` |
| `REQ-OPT-05` | S3 two-zone + EV + peak-demand MILP scenario | Optimization | Documented but not implemented | Post-S2 reformulation |
| `REQ-UX-01` | Guided onboarding Setup Wizard & rich SVG Energy Flow / Forecast charts | Frontend | Placeholder / Pending | `EHX-AUD-018` (`WP-FIX-08`) |
| `REQ-HW-01` | Intel N100 (4C/12GB shared) continuous 24/7 qualification & thermal/RAM budget proof | Performance | Blocked by missing hardware or external dependencies | Requires real N100 target |
| `REQ-ACT-01` | Owner-authorized physical actuation & hardware protection validation | Safety / Control | Blocked by missing hardware or external dependencies | Explicitly disabled in dev builds |
| `REQ-XAI-01` | Unified homeowner + technical XAI decision explanations | Explainability | Documented but not implemented | `EHX-AUD-028` (`WP-FIX-08`) |
| `REQ-3D-01` | 2D/3D Floor Plan & Digital Twin (`.glb`/glTF, multi-floor, room scan, entity overlays) | Future Spatial Twin | Documented but not implemented | Future module — schema readiness noted in `EHX-AUD-026` |
| `REQ-COM-01` | Root `LICENSE`, commercial packaging, support tooling, HACS release | Commercial | Documented but not implemented | Pending owner decision (`docs/OWNER_DECISIONS_NEEDED.md`) |
