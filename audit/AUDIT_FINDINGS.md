# Audit Findings — EffiHavex AI (`0.11.0` + uncommitted mid-WP7)

**Audit Date:** 2026-12-24  
**HEAD Commit:** `85ab7716c78c1c71fe04860900ba7dc16e7b9b28` (`main`)  
**Total Findings:** **28** (`0 P0`, `13 P1`, `10 P2`, `4 P3`, `1 P4`)

> **P0 Escalation Note:** No active **P0** finding is reported because physical actuation is hard-locked (`physical_control_supported: false`) in this development build. However, **`EHX-AUD-001`**, **`EHX-AUD-009`**, and **`EHX-AUD-012`** **escalate immediately to P0** if physical equipment actuation or remote production deployment is enabled before remediation.

## Summary Table

| ID | Severity | Confidence | Module | Title | Work Package |
|---|---|---|---|---|---|
| `EHX-AUD-001` | P1 | High | Tier A / Tier B | Complete Tier A ↔ Tier B runtime disconnect & unexposed MILP/thermal/MPC HTTP API | `WP-FIX-05` |
| `EHX-AUD-002` | P1 | High | Repo / Registry | Uncommitted mid-WP7 working tree drift & contradictory status registries | `WP-FIX-01` |
| `EHX-AUD-003` | P1 | High | `ehx_core/advisory.py` | Battery advisory direction-change deadlock (>1 W) & missing charging efficiency | `WP-FIX-02` |
| `EHX-AUD-004` | P1 | High | Forecasting | `SEASONAL_EWMA` midnight PV bias (2.0551 kW), 0% P10–P90 coverage & no weather in HA | `WP-FIX-02`, `WP-FIX-06` |
| `EHX-AUD-005` | P1 | High | Thermal / S2 MILP | S2 fails 10s/1% gap (5.39% @ 11.03 s on i9), constant COP, ON/OFF only, 1R1C thermal | `WP-FIX-05` |
| `EHX-AUD-006` | P1 | High | Shadow Mode | Exact Decimal equality (`actual == proposed`) rejects real meters (0.1% variance) | `WP-FIX-02` |
| `EHX-AUD-007` | P1 | High | Adaptive Learning | Emergency rollback blocked; non-diurnal PV challengers; disconnected from planner | `WP-FIX-02` |
| `EHX-AUD-008` | P1 | High | What-If | Zero tests, 1/8760 gap aborts year, 4×4.64s > 20s deadline, no grid arbitrage, UTC wrap | `WP-FIX-04` |
| `EHX-AUD-009` | P1 | High | HA OS App / Docker | Engine container runs as root (UID 0), no `scipy`/`numpy`, `amd64` only, bad loopback/env | `WP-FIX-03` |
| `EHX-AUD-010` | P1 | High | Tariffs / Market | Missing Polish net-billing (RCE/RCEm, 1.23×, deposit, fees, holidays) & dynamic future rates | `WP-FIX-06` |
| `EHX-AUD-011` | P1 | High | NILM / Signatures | Single `unavailable`/flicker wipes all 1,800 RAM samples; lost on restart; zero tests | `WP-FIX-04` |
| `EHX-AUD-012` | P1 | High | Safety / Audit | Missing `EHX-S03/S05/S06/S10` negative tests & `SimulationRuntime` lacks SQLite audit store | `WP-FIX-02` |
| `EHX-AUD-013` | P1 | High | Strategy Studio | DFS hits `_MAX_NODES=30,000` (`fallback`, non-optimal) at only 3 flexible loads | `WP-FIX-05` |
| `EHX-AUD-014` | P2 | High | Local Assistant | Unwired dead module (`local_assistant.py`), zero tests, uncaught `KeyError` & bad unit math | `WP-FIX-01` |
| `EHX-AUD-015` | P2 | High | Storage / SQLite | Per-row connection + fsync in `record_measurement` (4.61 ms/row, 4.61 s / 1 MB per 1,000 rows) | `WP-FIX-03` |
| `EHX-AUD-016` | P2 | High | Resource Manager | `adaptive=False`, `observe_pressure` never called, missing `ADAPTIVE`/`CUSTOM` profiles | `WP-FIX-03` |
| `EHX-AUD-017` | P2 | High | Frontend JS | `PROFILE_CHOICES` omits `extended`; missing `signal.aborted`; `REQUEST_COMMANDS` incomplete | `WP-FIX-08` |
| `EHX-AUD-018` | P2 | High | UI / Onboarding | 18 dead-end routes, missing wizard, weak discovery, no SVG flow, CSS chart, raw UTC offsets | `WP-FIX-08` |
| `EHX-AUD-019` | P2 | High | Benchmarks / CI | Broken `benchmark_optimization.py:59` (`NameError`) & major CI coverage blind spots | `WP-FIX-01` |
| `EHX-AUD-020` | P2 | High | HA Lifecycle | Missing `async_remove_entry` cleanup, `repairs`/`reconfigure`, coordinator, corrupt DB tests | `WP-FIX-03` |
| `EHX-AUD-021` | P2 | High | Battery Health | `EHX-205` unimplemented; no SOH, cycle/DOD/temperature degradation or cost in HA/What-If | `WP-FIX-07` |
| `EHX-AUD-022` | P2 | High | Meter Intelligence | No 3-phase (L1/L2/L3) accounting; `analyze_counter` & `node_balance` unwired in HA runtime | `WP-FIX-07` |
| `EHX-AUD-023` | P2 | High | Hardware Layer | No capability-based vendor adapter layer (Deye/Huawei/Fronius/SMA/GoodWe/Victron/Solis) | `WP-FIX-07` |
| `EHX-AUD-024` | P3 | High | Frontend / Docs | Monolithic 3,611-line `advisory-panel.js` & stale 4-view `NAVIGATION.md` / `DESIGN_SPEC.md` | `WP-FIX-08` |
| `EHX-AUD-025` | P3 | High | AI Workflow | Duplicate `module_status.json`, 30+ overlapping docs, no doc/registry drift gate | `WP-FIX-01` |
| `EHX-AUD-026` | P3 | High | Spatial Twin | Future 2D/3D Floor Plan blockers (no spatial schema, multi-zone thermal, `.glb` serving/CSP) | `WP-FIX-08` |
| `EHX-AUD-027` | P3 | High | Compute / Repo | Windows GPUs labeled `unknown_gpu` with null VRAM/driver; untracked `kernel.errors.txt` | `WP-FIX-01` |
| `EHX-AUD-028` | P4 | High | Explainability | Missing homeowner-friendly structured XAI objects across MILP and battery optimizers | `WP-FIX-08` |

---

## Detailed Findings

### `EHX-AUD-001` — Tier A ↔ Tier B Complete Runtime Disconnect & Unexposed Compute API
- **Severity:** P1 *(escalates to P0 if physical actuation or automated MILP dispatch is enabled)*
- **Confidence:** High
- **Affected Module:** Tier A Runtime / Tier B Worker Protocol
- **Exact File Path:** `custom_components/effihavex_ai/worker_client.py`, `custom_components/effihavex_ai/runtime.py`, `custom_components/effihavex_ai/diagnostics.py`, `custom_components/effihavex_ai/advisory_runtime.py`, `custom_components/effihavex_ai/development.py`, `ehx_worker/protocol.py`
- **Relevant Line Numbers / Symbols:** `WorkerClient`; `diagnostics.py:25`; `advisory_runtime.py:319`; `development.py:96`; `ehx_worker/protocol.py:19-21`
- **Problem Description:** `WorkerClient` is never imported or instantiated anywhere in Tier A (`__init__.py`, `runtime.py`, `config_flow.py`). Status endpoints hardcode `"worker_configured": False` / `{"status": "not_configured"}`. Furthermore, Tier B's HTTP job protocol only exposes `series_summary`, `dataset_summary`, and `baseline_forecast`. None of the MILP optimizers (`optimization.py`, `optimization_s2.py`, `joint_dispatch.py`), the 1R1C thermal model (`thermal.py`), or MPC backtest (`backtest.py`) are callable over HTTP.
- **Supporting Evidence:** Full codebase inspection confirmed zero runtime imports of `worker_client.WorkerClient` outside `tests/test_worker.py` and `tests/test_remote_worker.py`. `ehx_worker/protocol.py:19-21` restricts `CAPABILITIES` to summary/baseline jobs.
- **Reproduction Procedure:** Search for `WorkerClient` across `custom_components/effihavex_ai/` (zero callers outside `worker_client.py`); inspect `diagnostics.py:25`, `advisory_runtime.py:319`, `development.py:96`, and `ehx_worker/protocol.py:19-21`.
- **Potential Consequences:** Home Assistant users cannot benefit from any Tier B MILP optimization, thermal simulation, or MPC planning; Tier A and Tier B evolve independently and diverge.
- **Recommended Solution:** Add optional worker endpoint configuration (with loopback/mTLS enforcement) in Tier A `ConfigFlow`/`OptionsFlow`, instantiate a supervised `WorkerClient` in `runtime.py` with circuit breaker + fallback to Tier A baseline, and expose typed, versioned, minimized Tier B HTTP capabilities (`optimize_s1`, `optimize_s2`, `thermal_calibrate`, `mpc_backtest`).
- **Required Regression Tests:** End-to-end Tier A → Tier B loopback HTTP test for `optimize_s1` and `optimize_s2`; offline worker fallback test verifying Tier A stays healthy and never blocks the event loop; mTLS rejection test for unpinned client certs.
- **Estimated Implementation Complexity:** High (L)
- **Dependencies:** `EHX-AUD-005`, `EHX-AUD-009`

### `EHX-AUD-002` — Uncommitted Mid-WP7 Working Tree Drift & Contradictory Status Registries
- **Severity:** P1
- **Confidence:** High
- **Affected Module:** Repository Hygiene / Release Status / Packaging
- **Exact File Path:** `docs/MODULE_STATUS.json`, `custom_components/effihavex_ai/module_status.json`, `docs/CONTEXT.md`, `dist/0.11.0`, plus 8 modified tracked and 18 untracked files
- **Relevant Line Numbers / Symbols:** `LAZY_VIEWS` in `custom_components/effihavex_ai/panel/advisory-panel.js`; `block-studio`, `ai-learning`, `model-selection`, `model-benchmark`, `device-signatures`, `what-if`
- **Problem Description:** Working tree contains substantial uncommitted mid-WP7 work (8 modified tracked files: `__init__.py`, `advisory_panel.py`, `forecast_runtime.py`, `panel/advisory-panel.js`, `runtime.py`, `ehx_worker/digital_twin.py`, `tests/frontend/advisory-panel.browser.mjs`, `tests/test_ha_integration.py`; 17 untracked WP7 source/test files across `block_studio`, `learning`, `local_assistant`, `signatures`, `what_if`, `ehx_core/electrical.py`; plus `kernel.errors.txt`). Meanwhile both `module_status.json` files, `docs/CONTEXT.md`, and `dist/0.11.0` still declare WP7 as `STUB` and 6 active views as `available: false, reason: "panel_view_pending"`.
- **Supporting Evidence:** Binary `.git/index` (DIRC v2) comparison against `HEAD` (`85ab7716c78c1c71fe04860900ba7dc16e7b9b28`) confirmed all 8 modified and 18 untracked files.
- **Reproduction Procedure:** Inspect repository status against `HEAD` and compare `LAZY_VIEWS` against `docs/MODULE_STATUS.json` and `custom_components/effihavex_ai/module_status.json`.
- **Potential Consequences:** Reproducibility loss, conflicting diagnostics reports inside HA UI, stale packaged builds, and AI coding agents repeatedly misunderstanding what is already implemented.
- **Recommended Solution:** Review, test, and commit or branch the mid-WP7 work cleanly; consolidate to a single authoritative `module_status.json` (synced by packaging); update `docs/CONTEXT.md` and rebuild `dist/` after Fast Gate passes; remove `kernel.errors.txt`.
- **Required Regression Tests:** Fast Gate check asserting `module_status.json`, `manifest.json`, `LAZY_VIEWS`, and `docs/MODULE_STATUS.json` agree on view availability and version.
- **Estimated Implementation Complexity:** Low (S)
- **Dependencies:** `EHX-AUD-014`

### `EHX-AUD-003` — Battery Advisory Direction-Change Deadlock & Missing Charging Efficiency
- **Severity:** P1
- **Confidence:** High
- **Affected Module:** `ehx_core/advisory.py`
- **Exact File Path:** `custom_components/effihavex_ai/ehx_core/advisory.py`
- **Relevant Line Numbers / Symbols:** `evaluate_battery` lines `251-271`
- **Problem Description:** Two verified engineering defects exist in `evaluate_battery`: (1) Line 268 returns `STANDBY` with `BATTERY_DIRECTION_CHANGE` whenever `signed_target * battery_kw < 0 and abs(battery_kw) > 0.001` (>1 W!). Thus if the battery is charging at 3 kW when a heavy load triggers 7.5 kW grid import — or even showing 5 W idle charging trickle noise (`-0.005 kW`) while importing 4.0 kW — the advisor permanently abstains and never suggests stopping (`0 kW`) or reversing. (2) Line 253 computes charging headroom assuming unity efficiency (`available_energy = capacity * (maximum - soc_percent) / 100`) instead of dividing by $\eta_{\text{chg}}$ (unlike `ehx_core/electrical.py`), and `evaluate_battery` accepts no `charge_efficiency`, battery degradation cost, or tariff awareness.
- **Supporting Evidence:** Executed verification script output (Windows `.venv`, Python `3.12.14`):
  - `grid=+7.5 kW, bat=-3.0 kW, soc=60%` → `status="standby", action=None, reason="battery_direction_change"`.
  - `grid=+4.0 kW, bat=-0.005 kW, soc=60%` → `status="standby", action=None, reason="battery_direction_change"`.
  - `grid=-5.0 kW, bat=0.0 kW, soc=99%, cap=16 kWh, η=0.92, horizon=15m` → `evaluate_battery` returns `0.64 kW` (storing `15.9872 kWh` after $\eta_{\text{chg}}$) vs `electrical.advance_battery` `0.695652 kW` AC (storing `16.0000 kWh`).
- **Reproduction Procedure:** Call `evaluate_battery` with `grid_power=+4.0 kW`, `battery_power=-0.005 kW`, `soc=60%`, `capacity_kwh=16`, `max_charge_kw=8`, `max_discharge_kw=8`, `discharge_efficiency=0.92`.
- **Potential Consequences:** Real hybrid inverters with normal standby current flicker (>1 W) get stuck indefinitely in `STANDBY`; during sudden loads or PV spikes the advisor fails to advise stopping or reversing the battery; charge headroom ignores inverter/battery conversion losses.
- **Recommended Solution:** Add a configurable direction deadband (e.g., `50–100 W`) and a two-step/stop-first advisory action (`STOP_BATTERY` / `0 kW`) when opposing flow exceeds deadband; add optional `charge_efficiency` parameter dividing charging headroom by $\eta_{\text{chg}}$; plan future integration of tariff + degradation cost thresholds.
- **Required Regression Tests:** Unit tests for heavy import while charging, 5 W / 50 W idle noise across deadband, sudden PV export while discharging, and near-100% SOC charging headroom matching `ehx_core/electrical.py` within `1e-6`.
- **Estimated Implementation Complexity:** Low–Medium (S–M)
- **Dependencies:** None

### `EHX-AUD-004` — `SEASONAL_EWMA` Nighttime PV Generation Bug, Uncalibrated Intervals & Forecast Gaps
- **Severity:** P1
- **Confidence:** High
- **Affected Module:** Forecast Engine (`ehx_core/forecast_baseline.py`, `forecast_runtime.py`)
- **Exact File Path:** `custom_components/effihavex_ai/ehx_core/forecast_baseline.py`, `custom_components/effihavex_ai/forecast_runtime.py`
- **Relevant Line Numbers / Symbols:** `_recent_bias` (`forecast_baseline.py:211-225`), `issue_forecast` (`forecast_baseline.py:260-277`)
- **Problem Description:** `_recent_bias` computes one additive scalar EWMA residual across the last 16 observations and adds it uniformly to every future forecast interval, including **nighttime solar hours**. Additionally: (1) `_recent_bias` computes residuals against `daily` medians even when `issue_forecast` selects `weekly_profile`; (2) `benchmark_forecast` shows `SEASONAL` achieves **0.0% P10–P90 coverage** on drifting series (uncalibrated empirical quantiles); (3) HA `ForecastController` runs only `BaselineModel.SEASONAL` on-demand from 14-day Recorder history with no weather/irradiance integration, no temperature/heat-demand forecast, no automated schedule, and strips P10–P90 quantiles to `None`.
- **Supporting Evidence:**
  - Defect reproduction on 10-day bell-curve PV (0 kW at 20:00–04:00 UTC) with sunny day-10 afternoon (`+2.5 kW`): `SEASONAL` predicts `0.00 kW` for 22:00–03:00 UTC, whereas **`SEASONAL_EWMA` predicts `2.0551 kW` for every nighttime hour 22:00–03:00 UTC**.
  - `tools.benchmark_forecast` (7 origins, 1,344 predictions): Persistence MAE `0.1780 kW` (WAPE `23.42%`); Seasonal MAE `0.0876 kW` (WAPE `11.52%`, **P10–P90 coverage `0.0%`**); Seasonal EWMA MAE `0.0272 kW` (WAPE `3.58%`, P10–P90 coverage `72.10%`).
- **Reproduction Procedure:** Run `issue_forecast` with `model=BaselineModel.SEASONAL_EWMA`, `target=ForecastTarget.PV` after a sunny afternoon spike; run `python -m tools.benchmark_forecast`.
- **Potential Consequences:** False nighttime PV surplus corrupts battery/load/tariff optimization schedules; missing weather/irradiance makes solar & heat-pump forecasting inaccurate across cloud fronts and cold snaps; uncalibrated intervals hide risk.
- **Recommended Solution:** Apply multiplicative or solar-elevation/daylight-masked residual adjustment for PV (`bias = 0` when historical/solar baseline is zero); align `_recent_bias` profile granularity with selected profile (`weekly` vs `daily`); implement conformal/residual quantile calibration and expose P10/P50/P90 in HA; add optional local/API weather & irradiance adapter and scheduled forecasting in `WP-FIX-06`.
- **Required Regression Tests:** PV nighttime zero-generation invariant test for `SEASONAL_EWMA`; weekly vs daily residual consistency test; rolling-origin P10–P90 coverage regression check; weather-missing graceful fallback test.
- **Estimated Implementation Complexity:** Medium (M) for bugfix; High (L) for weather/thermal forecasting
- **Dependencies:** None (bugfix); `EHX-AUD-001` (for Tier B weather/ML models)

### `EHX-AUD-005` — S2 Heat Pump MILP Fails 10s/1% Gap, Uses Constant COP & Binary 1R1C Model
- **Severity:** P1
- **Confidence:** High
- **Affected Module:** Thermal & S2 Optimization (`ehx_worker/scenario_s2.py`, `ehx_worker/optimization_s2.py`, `ehx_worker/thermal.py`, `tools/benchmark_s2.py`)
- **Exact File Path:** `ehx_worker/scenario_s2.py`, `ehx_worker/optimization_s2.py`, `ehx_worker/thermal.py`, `tools/benchmark_s2.py`
- **Relevant Line Numbers / Symbols:** `HeatPumpModel` (`scenario_s2.py:32-48`); `_rolling_dwell` (`optimization_s2.py`)
- **Problem Description:** (1) `tools.benchmark_s2` fails its default 1% MIP gap target within the 10 s deadline (`5.39%` gap at `11.03 s` even on an i9-13980HX). Prefix cumulative variables in `_rolling_dwell` couple all 192 intervals when dwell > 8 slots, hurting LP relaxation tightness. (2) `HeatPumpModel` uses constant `space_cop` and `water_cop` independent of outdoor temperature, heating curve flow temperature, and DHW tank temperature — producing 2×–3× real-world efficiency errors for air-source heat pumps and incentivizing night heating in freezing weather instead of warmer high-COP daytime windows. (3) Binary ON/OFF only (no inverter modulation `[P_min, P_max]`). (4) 1R1C single-zone thermal model cannot represent high-inertia underfloor heating slab vs indoor air temperature lag (needed for the 139 m² Building Reference).
- **Supporting Evidence:**
  - `python -m tools.benchmark_s2 --repeats 1`: **EXIT 1**, `S2 returned limit_reached, MIP gap 0.053931042811377575, violations ()`.
  - With `--accepted-gap 0.10`: **EXIT 0**, `wall_p50_ms=11027.0969 ms` (`11.03 s` on i9-13980HX), `feasible_limit`, objective `4.3732 PLN`, 74 space slots, 25 DHW slots, terminal indoor `19.35 °C`, terminal tank `45.13 °C`.
- **Reproduction Procedure:** Run `.\.venv\Scripts\python.exe -B -m tools.benchmark_s2 --repeats 1`.
- **Potential Consequences:** On Intel N100 (significantly slower single-thread IPC than i9-13980HX), S2 will routinely time out returning empty schedules; constant COP can raise electricity bills and worsen cold-weather compressor stress; 1R1C causes overheating/comfort overshoot with underfloor heating slabs.
- **Recommended Solution:** Replace prefix cumulative dwell variables with tighter standard start-up/shut-down indicator formulations (`u[t] - u[t-1] <= y_start[t]`), add warm-start heuristics and 24h rolling-horizon MPC defaults (96 steps instead of 192 where appropriate); parameterize time-varying $\text{COP}(T_{\text{out}}, T_{\text{flow}})$ per interval; add continuous inverter modulation `[P_min, P_max]` binary-gated mode; implement optional 2R2C slab+air thermal model.
- **Required Regression Tests:** S2 default benchmark passing ≤1% gap (or documented tighter MPC horizon) within N100-scaled budget; test verifying daytime warm-COP preference over freezing nighttime heating at equal prices; 2R2C analytical step-response & energy conservation test; compressor min-on/min-off dwell enforcement test.
- **Estimated Implementation Complexity:** High (L)
- **Dependencies:** None

### `EHX-AUD-006` — Shadow Mode Zero-Tolerance Exact Equality Rejects Real Smart Meters
- **Severity:** P1
- **Confidence:** High
- **Affected Module:** Shadow Mode (`shadow_metrics.py`, `shadow_runtime.py`)
- **Exact File Path:** `custom_components/effihavex_ai/shadow_metrics.py`, `custom_components/effihavex_ai/shadow_runtime.py`
- **Relevant Line Numbers / Symbols:** `evaluate_shadow` (`shadow_metrics.py:78-103`, specifically line `96`)
- **Problem Description:** Line 96 checks `equal = actual == proposed` using exact Decimal equality with zero tolerance. Real Home Assistant Recorder hourly float means never equal `power_kw * duration_hours` to the last digit due to standby watts, voltage drift, inverter metering error, and IEEE-754 conversion. Additionally, `decompose_base_load` (`ehx_core/forecast_baseline.py`) is unwired in HA, so unless a user manually creates a subtracted template sensor, the shadowed device is double-counted inside `base_load`.
- **Supporting Evidence:** Verification script output:
  - Measured `2.000 kWh` vs planned `2.0 kWh` → `status="evaluated", benefit="1.6" PLN`.
  - Measured `1.998 kWh` (0.1% meter deviation) vs planned `2.0 kWh` → **`status="unequal_energy", reason="unequal_energy", benefit=None`**.
- **Reproduction Procedure:** Call `evaluate_shadow` with `power_kw="2.0"`, 1-hour slot, and observed `device="1.998"`.
- **Potential Consequences:** Shadow Mode fails to report comparable savings on virtually every real installation; double-counted base load biases counterfactual costs when users map a whole-house meter directly.
- **Recommended Solution:** Add an explicit configurable energy equivalence tolerance (e.g., `max(0.01 kWh, 2%)`, surfaced transparently in UI and stored record), report exact energy delta alongside benefit, and optionally integrate automated base-load subtraction warning/helper (`decompose_base_load`).
- **Required Regression Tests:** Shadow evaluation test accepting 0.1%–1.5% realistic meter jitter with disclosed delta; rejecting large mismatch (e.g. >5% aborted cycle); base-load double-count warning test.
- **Estimated Implementation Complexity:** Low (S)
- **Dependencies:** None

### `EHX-AUD-007` — Adaptive Learning Blocks Emergency Rollback, Uses Non-Diurnal PV Models & Never Affects Planner
- **Severity:** P1
- **Confidence:** High
- **Affected Module:** Adaptive Learning (`ehx_core/learning.py`, `learning.py`)
- **Exact File Path:** `custom_components/effihavex_ai/ehx_core/learning.py`, `custom_components/effihavex_ai/learning.py`
- **Relevant Line Numbers / Symbols:** `_fit` / `_estimate` (`ehx_core/learning.py:34-64`), `promote` (`ehx_core/learning.py:150-157`), `learning.py:1, 88-94`
- **Problem Description:** (1) `promote(..., rollback=True)` and `learning.py:88-94` reject rollback unless `mode == "challenger"`, a fresh benchmark exists in the current hour, AND `previous` beats `champion` by ≥1% MAE with ≤RMSE. An operator cannot execute an immediate emergency rollback after an `auto` promotion or a bad manual promotion (even `tests/test_ha_learning.py:83` asserts immediate rollback fails). (2) `linear` (plain OLS over UTC time) and `ewma` (flat exponential smoother) are evaluated on PV, predicting non-zero solar generation at midnight. (3) The module header explicitly states `"Never changes the planner"` — promoted champions never feed `ForecastController`, and `flexible_plan.py:66` rejects methods outside `daily_profile`/`weekly_profile`/`persistence`.
- **Supporting Evidence:**
  - Defect reproduction on noiseless 10-day PV bell curve (0 kW at night): midnight `preview_kw`: `profile=0.0`, `persistence=0.0` (MAE `1.0`), `ewma=0.321 kW` (MAE `1.0268`), **`linear=1.0127 kW` (MAE `1.1427`)**.
  - `promote(auto_state, rollback=True)` → `ValueError: the candidate must beat the current model on the same validation window`.
  - `promote(challenger_state, rollback=True)` → `ValueError: the candidate must beat the current model on the same validation window`.
- **Reproduction Procedure:** Call `promote` with `rollback=True` in `auto` mode or when `previous` does not strictly beat `champion` on the latest 24h holdout; inspect `ehx_core/learning.py:34-64` and `tests/test_ha_learning.py:83`.
- **Potential Consequences:** Operators lose safe emergency rollback capability; users mistakenly believe AI Learning improves active forecasts/schedules when it is actually a disconnected sandbox.
- **Recommended Solution:** Permit explicit admin-triggered rollback to any recorded `previous` validated model regardless of mode or current-hour MAE (logging reason and pinning mode to `pinned` to prevent immediate re-promotion); replace/mask non-diurnal PV challengers with seasonal/daylight-aware candidates; clearly mark Laboratory status as shadow-only until wired into `ForecastController` with explicit contract versioning.
- **Required Regression Tests:** Immediate admin rollback in `auto`, `pinned`, and `challenger` modes verifying audit entry and anti-flap pinning; PV challenger nighttime-zero invariant test; forecast-controller integration test once wired.
- **Estimated Implementation Complexity:** Medium (M)
- **Dependencies:** `EHX-AUD-004`

### `EHX-AUD-008` — What-If Engine Has Zero Tests, Fragile Annual Queries, No Grid Arbitrage & Circular UTC Shift
- **Severity:** P1
- **Confidence:** High
- **Affected Module:** What-If Analysis (`ehx_core/what_if.py`, `what_if.py`)
- **Exact File Path:** `custom_components/effihavex_ai/ehx_core/what_if.py`, `custom_components/effihavex_ai/what_if.py`
- **Relevant Line Numbers / Symbols:** `_replay` (`ehx_core/what_if.py:137-189`), `compare` (`ehx_core/what_if.py:192-229`), `_run` (`what_if.py:63-112`)
- **Problem Description:** Neither `ehx_core/what_if.py` nor `what_if.py` has any automated test coverage. Verified defects: (1) Annual comparison (`days=0`) performs 27 sequential 14-day Recorder queries under a 20 s total deadline and aborts with `history_gap` if **even 1 hour out of 8,760** is missing. (2) Single-scenario 8,760h replay took `4.64 s` pure CPU on i9-13980HX → 4 annual scenarios ≈ `18.6 s` CPU *before* Recorder queries, exceeding the 20 s deadline. (3) `_replay` allows battery charging only from PV surplus (`max(0, pv - load)`), yielding **0 PLN savings** for dynamic/G12 tariff grid arbitrage. (4) `shift_hours` rotates load circularly inside each UTC day (`i - i % 24 + (i - shift) % 24`), moving 21:00 UTC **backwards** to 01:00 UTC the same day; `ev_start` and `reference_pv` also use UTC instead of `Europe/Warsaw`. (5) `efficiency_pct` is applied to both charge and discharge (`0.90^2 = 0.81` round-trip, labeled "One-way efficiency" in UI — easy to misread as round-trip). (6) Heating is modeled as flat constant `heat_delta_kw`, ignoring weather/COP/thermal inertia. (7) Excludes discounting, battery degradation, fixed/demand fees, and net-billing deposit.
- **Supporting Evidence:**
  - G12 tariff (`0.40`/`1.20 PLN`), 0 PV, 16 kWh / 8 kW battery → `baseline_cost=22.4 PLN, scenario_cost=22.4 PLN, savings=0 PLN`.
  - `efficiency_pct=90`, 10 kWh PV surplus h=0 → 10 kWh load h=1 → `scenario_import=1.90 kWh, loss=1.90 kWh` (**81% round-trip**).
  - 10 kWh load at 21:00 UTC shifted `+4h` → wraps backwards to 01:00 UTC same day (`12 PLN → 4 PLN`, artificial `8 PLN` saving).
  - 8,760h single-scenario benchmark (i9-13980HX): **`4,640.04 ms`**, peak traced memory **`10,734,798 B` (~10.2 MiB)**.
- **Reproduction Procedure:** Search `tests/` for `what_if` (0 tests); run `ehx_core.what_if.compare` with the G12/no-PV, 90%-efficiency, and `+4h`-shift fixtures above.
- **Potential Consequences:** Users evaluating €5k–€15k battery/PV/heat-pump investments receive misleading payback estimates (0 PLN arbitrage, fake UTC-wrap savings) or opaque `history_gap`/`deadline` failures.
- **Recommended Solution:** Create comprehensive unit + HA tests first; use local timezone (`zone`) and causal (non-wrapping) load shifting; support configurable round-trip efficiency input; add optional tariff-aware battery dispatch (using S1/LP or simple price-threshold rule) for grid arbitrage; allow bounded gap tolerance (e.g., ≥98% coverage with disclosed missing hours) and raise/stream annual compute budget or pre-aggregate floats/arrays for performance.
- **Required Regression Tests:** Unit tests for PV+battery, G12 arbitrage, round-trip vs one-way efficiency, causal local-time EV/shift across Warsaw DST days, partial-gap reporting, annual 4-scenario deadline test, and HA WS auth/revision test.
- **Estimated Implementation Complexity:** High (L)
- **Dependencies:** `EHX-AUD-010` (for accurate Polish net-billing economics)

### `EHX-AUD-009` — HA OS Engine Container Runs as Root, Omits `scipy`/`numpy`, `amd64` Only & Breaks Networking/Env
- **Severity:** P1 *(escalates to P0 on production deployment)*
- **Confidence:** High
- **Affected Module:** Packaging / HA OS App Container
- **Exact File Path:** `deploy/home-assistant/effihavex_engine/Dockerfile`, `deploy/home-assistant/effihavex_engine/config.template.json`, `deploy/home-assistant/effihavex_engine/run.py`, `Dockerfile`
- **Relevant Line Numbers / Symbols:** `deploy/home-assistant/effihavex_engine/Dockerfile` (missing `USER 65532:65532`); `config.template.json` (`"arch": ["amd64"]`, `enable_private_tls: false`, `host_network: false`); `run.py:21` (`os.execve`)
- **Problem Description:** (1) The HA OS app Dockerfile omits `USER 65532:65532` (unlike the root `Dockerfile`), running the engine process as **root (UID 0)** — violating least privilege (`AC-003-03`). (2) Neither Dockerfile installs `scipy`/`numpy`, so HiGHS MILP optimization (`optimization.py`, `optimization_s2.py`) cannot run inside containerized Tier B. (3) `config.template.json` declares `"arch": ["amd64"]` only (blocking ARM64 hosts). (4) With default `enable_private_tls: false` and `host_network: false`, binding `127.0.0.1` inside an isolated Docker container makes the engine unreachable from HA Core. (5) `run.py:21` calls `os.execve` with a 2-key environment dict, stripping `PATH`, `TZ`, and `SSL_CERT_FILE`.
- **Supporting Evidence:** Direct inspection of all three files in `deploy/home-assistant/effihavex_engine/` and root `Dockerfile`.
- **Reproduction Procedure:** Inspect `deploy/home-assistant/effihavex_engine/{Dockerfile,config.template.json,run.py}` and `Dockerfile`.
- **Potential Consequences:** Unnecessary container privilege escalation surface, broken out-of-the-box connectivity for HA OS users, inability to run MILP optimization inside the official add-on/app container, and broken timezone/TLS cert resolution under `execve`.
- **Recommended Solution:** Add non-root `USER 65532:65532` with owned writable dirs; add optional/layered optimizer image stage installing `requirements-optimizer.txt` (`scipy`/`numpy`); support `aarch64` alongside `amd64` (multi-arch CI check); fix default container binding/TLS guidance and preserve minimal safe env (`PATH`, `TZ`, `SSL_CERT_FILE`, `LANG`) in `run.py`.
- **Required Regression Tests:** Container smoke test verifying `id -u == 65532`, `import scipy.optimize.milp` succeeds in optimizer image, `run.py` preserves `TZ`/`SSL_CERT_FILE`, and `/v1/health` is reachable across configured network mode.
- **Estimated Implementation Complexity:** Medium (M)
- **Dependencies:** None

### `EHX-AUD-010` — Missing Polish Net-Billing Accounting, Fees, Holidays & Entity Dynamic Horizon
- **Severity:** P1
- **Confidence:** High
- **Affected Module:** Market & Tariff Intelligence (`ehx_core/tariffs.py`, `ehx_core/tariff_forecast.py`, `ehx_core/tariff_calendar.py`)
- **Exact File Path:** `custom_components/effihavex_ai/ehx_core/tariffs.py`, `custom_components/effihavex_ai/ehx_core/tariff_forecast.py`, `custom_components/effihavex_ai/ehx_core/tariff_calendar.py`
- **Relevant Line Numbers / Symbols:** `_future_rate` (`tariff_forecast.py:114-120`); `SettlementRule` (`tariffs.py`); `TariffCalendar` (`tariff_calendar.py`)
- **Problem Description:** Core tariff math handles Decimal precision, Warsaw DST 23h/25h days, negative prices, and `PLN/MWh` ↔ `PLN/kWh` accurately. However, it lacks essential Polish electricity market mechanics: (1) No net-billing prosumer deposit ledger (12-month rolling expiry, `1.23` export value multiplier per Dz.U. 2024 poz. 1847, 20% RCEm / 30% RCE refund caps, zero-floor for negative RCE exports). (2) No separation of active energy commodity cost (offsettable by deposit) from distribution fees, capacity fee (*opłata mocowa*), fixed/subscription fees, excise, and gross vs net VAT. (3) No Polish public holiday calendar (required for G12w/G13 weekend/holiday off-peak rates). (4) `_future_rate` returns `None` (`ENTITY_VALIDITY_UNVERIFIED`) for all entity-sourced prices, preventing HA dynamic day-ahead price sensors (e.g., PSE/TGE/Nord Pool schedule attributes) from feeding Strategy Studio or What-If.
- **Supporting Evidence:** Code review of `tariffs.py`, `tariff_forecast.py:114-120`, and `tariff_calendar.py`; no PSE/ENTSO-E/TGE provider adapters exist in repository.
- **Reproduction Procedure:** Configure an active profile with `export_price.mode = "entity"` and invoke `compile_tariff_forecast`; all future export rates return `None` with `entity_validity_unverified`.
- **Potential Consequences:** Treating wholesale or manual active-energy rates as total household cost materially misleads self-consumption vs export vs battery arbitrage optimization for Polish prosumers.
- **Recommended Solution:** Add separate tariff components (`energy_rate`, `distribution_variable_rate`, `capacity_fee`, `fixed_monthly`, `vat_rate`, `is_gross`); add a Polish net-billing deposit settlement model (`RCE` / `RCEm`, `1.23` multiplier, 12-month FIFO expiry, 20%/30% refund cap, `max(0, rce)` floor); add a Polish statutory holiday table (including Easter/Corpus Christi via Butcher's algorithm in stdlib); add a versioned schedule-provider interface accepting structured future timestamped price arrays from explicit HA sensors or local adapters (with provenance & freshness checks).
- **Required Regression Tests:** Hand-calculated Polish net-billing ledger test (positive & negative RCE, 1.23× credit, deposit offset only against active energy not distribution, 12-month expiry + 30% cap); G12w Polish holiday boundary test; entity schedule attribute ingestion test rejecting stale/past-only attributes.
- **Estimated Implementation Complexity:** High (L)
- **Dependencies:** None

### `EHX-AUD-011` — NILM `SignatureController` Wipes All 1,800 Samples on Single Flicker & Has Zero Tests
- **Severity:** P1
- **Confidence:** High
- **Affected Module:** Device Signatures / NILM (`signatures.py`, `ehx_core/signatures.py`)
- **Exact File Path:** `custom_components/effihavex_ai/signatures.py`, `custom_components/effihavex_ai/ehx_core/signatures.py`
- **Relevant Line Numbers / Symbols:** `changed` callback (`signatures.py:57-76`); `self.samples` (`deque(maxlen=MAX_SAMPLES)`)
- **Problem Description:** (1) On any single `unavailable`, `unknown`, non-finite, negative flicker, unit glitch, or equal/non-monotonic timestamp event on the monitored power sensor, lines 62, 67, 70, and 74 execute `self.samples.clear()` — instantly wiping up to 1,800 valid samples! (2) All samples live purely in RAM and vanish on every HA restart. (3) Neither `signatures.py` nor `ehx_core/signatures.py` has any automated test coverage. (4) Unit conversion on line 65 only checks `== "W"`, treating `MW` or invalid units unexpectedly if `_eligible` ever lags behind attribute changes.
- **Supporting Evidence:** Direct inspection of `signatures.py:57-76`; zero matches for `signatures` inside `tests/`.
- **Reproduction Procedure:** Populate `SignatureController.samples` with 1,000 valid readings and fire a single `sensor` state event with state `"unavailable"`; `len(controller.samples)` drops to `0`.
- **Potential Consequences:** Real meters experiencing routine Wi-Fi/RS485/inverter hiccups never accumulate enough samples to detect repeated cycles; restart resets learning completely.
- **Recommended Solution:** Record a gap marker instead of calling `self.samples.clear()` on transient glitches (clearing only on source change or explicit user disable); defensively check both `W` and `kW` explicitly; document sampling-frequency limitations clearly (hourly/15m data cannot identify appliances); add unit and HA integration tests.
- **Required Regression Tests:** Unit tests for step detection, cadence check, gap handling, low-confidence suppression; HA test verifying transient `unavailable`/`unknown`/negative reading preserves prior samples while marking a gap; source-change clears samples/labels.
- **Estimated Implementation Complexity:** Low–Medium (S–M)
- **Dependencies:** None

### `EHX-AUD-012` — Four Missing Safety-Gate Negative Tests & Unaudited Simulation Decisions
- **Severity:** P1 *(escalates to P0 before any physical control is enabled)*
- **Confidence:** High
- **Affected Module:** Safety Layer & Audit Store (`docs/safety/constraints.json`, `safety.py`, `runtime.py`)
- **Exact File Path:** `docs/safety/constraints.json`, `custom_components/effihavex_ai/safety.py`, `custom_components/effihavex_ai/runtime.py`
- **Relevant Line Numbers / Symbols:** `EHX-S03`, `EHX-S05`, `EHX-S06`, `EHX-S10`; `SimulationRuntime` instantiation in `runtime.py:105`
- **Problem Description:** The repository's own safety constraint register (`docs/safety/constraints.json`) acknowledges missing negative verification tests for four critical actuator gate checks: `EHX-S03` (owner/command class mismatch), `EHX-S05` (future-dated issuance / overlong lease), `EHX-S06` (independent `command_id` vs `idempotency_key` replay), and `EHX-S10` (readback mismatch negative test). Separately, `runtime.py:105` constructs `SimulationRuntime` without passing `store`, so simulation decisions are never persisted into SQLite `command_decisions`.
- **Supporting Evidence:** Read of `docs/safety/constraints.json`, `docs/safety/CONSTRAINT_CATALOG.md`, and `custom_components/effihavex_ai/runtime.py:103`.
- **Reproduction Procedure:** Inspect `docs/safety/constraints.json` for pending test coverage notes and inspect `SimulationRuntime(...)` call in `runtime.py:105`.
- **Potential Consequences:** Gaps in negative safety-gate tests leave subtle bypass regressions undetected; missing simulation audit trail reduces traceability during simulation validation before hardware testing.
- **Recommended Solution:** Add focused negative unit tests for `EHX-S03`, `EHX-S05`, `EHX-S06`, and `EHX-S10` inside `tests/test_foundation.py` (or `tests/test_safety_gates.py`); wire `OperationalStore` into `SimulationRuntime` (bounded, non-blocking via executor) so simulation decisions are logged cleanly.
- **Required Regression Tests:** Dedicated negative tests asserting fail-closed rejection and explicit reason codes for `EHX-S03`, `EHX-S05`, `EHX-S06`, `EHX-S10`; test confirming simulation decisions write to `command_decisions` and respect retention bounds.
- **Estimated Implementation Complexity:** Low (S)
- **Dependencies:** None

### `EHX-AUD-013` — Strategy Studio DFS Hits Search Limit at Only 3 Flexible Loads
- **Severity:** P1
- **Confidence:** High
- **Affected Module:** Multi-Load Planner (`ehx_core/load_schedule.py`)
- **Exact File Path:** `custom_components/effihavex_ai/ehx_core/load_schedule.py`
- **Relevant Line Numbers / Symbols:** `_MAX_NODES = 30_000`, `_MAX_SECONDS = 0.2`, `_search` (`load_schedule.py:29-30, 315-375`)
- **Problem Description:** `schedule_loads` enumerates combinations of flexible-load start slots via depth-first search without strong lower-bound pruning or decomposition. Even with a coarse 24-hour / 60-minute step and simple 2-hour non-interruptible loads, the search hits `_MAX_NODES` (`search_limit`, `optimal=False`, `status="fallback"`) at just **3 loads**. With 15-minute steps or interruptible loads (e.g., dishwasher + washing machine + dryer + EV + DHW), optimality degrades rapidly.
- **Supporting Evidence:** Measured scaling benchmark (Windows i9-13980HX, 24h, 60m step, 2h loads):
  - 1 load: `0.83 ms`, `23` states, `ready`, `optimal=True`
  - 2 loads: `7.89 ms`, `529` states, `ready`, `optimal=True`
  - **3 loads: `132.91 ms`, `9,564` states, `fallback`, `optimal=False`, `reason="search_limit"`**
  - 4 loads: `138.84 ms`, `9,563` states, `fallback`, `optimal=False`
  - 5 loads: `143.53 ms`, `9,562` states, `fallback`, `optimal=False`
  - 6 loads: `149.24 ms`, `9,561` states, `fallback`, `optimal=False`
- **Reproduction Procedure:** Call `schedule_loads` with 3 identical 2-hour loads over a 24h / 60m horizon and inspect `status`, `optimal`, and `reason`.
- **Potential Consequences:** Typical households have 4–6 flexible loads (HP, DHW, EV, washer, dryer, dishwasher); the planner silently returns suboptimal fallback plans for almost every multi-device house and cannot jointly optimize loads with battery storage.
- **Recommended Solution:** Short-term: add admissible lower-bound branch-and-bound pruning + symmetry breaking for identical loads + greedy warm-start incumbent. Medium-term: offload multi-load scheduling (>2 loads or 15-min steps) to Tier B HiGHS MILP (jointly with battery dispatch) via `EHX-AUD-001`.
- **Required Regression Tests:** Benchmark/correctness test verifying optimal solution for 3–6 loads (against independent brute-force or MILP reference on small instances) and deterministic fallback when wall limit is intentionally forced.
- **Estimated Implementation Complexity:** Medium–High (M–L)
- **Dependencies:** `EHX-AUD-001` (for MILP offload)

### `EHX-AUD-014` — Unwired Dead `local_assistant.py` Module With Uncaught `KeyError` & Unit Bug
- **Severity:** P2
- **Confidence:** High
- **Affected Module:** Local Assistant (`local_assistant.py`)
- **Exact File Path:** `custom_components/effihavex_ai/local_assistant.py`
- **Relevant Line Numbers / Symbols:** `async_register_assistant_commands`; `LocalEvidence.answer` line `55`
- **Problem Description:** `local_assistant.py` defines the WebSocket command `effihavex_ai/assistant/query`, but `__init__.py` never imports or registers it, no frontend calls it, and it has zero tests. Line 55 reads `state.attributes["unit_of_measurement"]` without `.get()`, raising an uncaught `KeyError` (not caught by lines 57 or 125) whenever the PV sensor lacks that attribute. Furthermore, any unit other than `"W"` (e.g., `"MW"`, `"Wh"`, `"kWh"`) is silently treated as `"kW"`.
- **Supporting Evidence:** Direct inspection of `local_assistant.py:55-62, 125` and `__init__.py` (no import/call); zero references in `tests/` and `panel/`.
- **Reproduction Procedure:** Call `LocalEvidence(hass, runtime).answer(Topic.SOLAR)` when the configured PV sensor state has `{}` attributes → raises unhandled `KeyError: 'unit_of_measurement'`.
- **Potential Consequences:** Once wired, missing sensor attributes crash the WS handler and wrong units report 1,000× erroneous solar power.
- **Recommended Solution:** Either keep it clearly isolated/removed until scheduled or wire registration in `__init__.py`, reuse `normalize_measurement` / `MeasurementPolicy(Unit.KW)` (handling `W`/`kW`/`MW` and rejecting energy units), catch missing attributes cleanly, and add unit/HA tests.
- **Required Regression Tests:** Tests for all 8 `Topic` values, missing `unit_of_measurement`, incompatible units (`kWh`), stale solar reading (>15 min), non-admin rejection.
- **Estimated Implementation Complexity:** Low (S)
- **Dependencies:** None

### `EHX-AUD-015` — Per-Row SQLite Connection & Commit in `OperationalStore.record_measurement`
- **Severity:** P2
- **Confidence:** High
- **Affected Module:** Storage (`storage.py`)
- **Exact File Path:** `custom_components/effihavex_ai/storage.py`
- **Relevant Line Numbers / Symbols:** `OperationalStore.record_measurement` (`storage.py:92-125`)
- **Problem Description:** Writing measurements one at a time opens a SQLite connection and commits synchronously per row. Even on a fast Windows NVMe dev host (i9-13980HX), 1,000 sequential calls took **`4,607.23 ms` (4.61 ms/row)** and grew the DB file to **`999,424 bytes` (~1.0 KB/row)**. On an Intel N100 eMMC/SSD running HA Core + Recorder + Frigate concurrently, write amplification and fsync latency can degrade both EffiHavex and host I/O responsiveness.
- **Supporting Evidence:** Measured benchmark (`OperationalStore`, 1,000 measurements, i9-13980HX): `write_ms=4607.23`, `read_ms=11.31`, `bytes=999424`.
- **Reproduction Procedure:** Loop 1,000 `OperationalStore.record_measurement(m)` calls inside a temporary directory and measure elapsed wall time and file size.
- **Potential Consequences:** Excessive SSD/eMMC wear and executor thread contention when sampling multiple sensors frequently (e.g., 10 sensors every 10 s ≈ 86,400 rows/day ≈ 86 MB/day raw before retention!).
- **Recommended Solution:** Add batched transactional `record_measurements(iterable)` (single connection + `executemany` + single commit per flush interval), enable WAL mode with bounded `busy_timeout`, document/enforce default retention + row-cap compaction, and avoid storing redundant raw JSON fields.
- **Required Regression Tests:** Batch-write atomicity/rollback test; benchmark confirming ≥10× write throughput improvement; retention pruning & VACUUM/incremental_vacuum bound test.
- **Estimated Implementation Complexity:** Low–Medium (S–M)
- **Dependencies:** None

### `EHX-AUD-016` — `ResourceManager` Pressure Adaptation Never Wired; Missing `ADAPTIVE`/`CUSTOM` Profiles
- **Severity:** P2
- **Confidence:** High
- **Affected Module:** Resource Management (`const.py`, `runtime.py`, `resource.py`)
- **Exact File Path:** `custom_components/effihavex_ai/const.py`, `custom_components/effihavex_ai/runtime.py`, `custom_components/effihavex_ai/resource.py`
- **Relevant Line Numbers / Symbols:** `RESOURCE_PROFILES` (`const.py:22-28`); `ResourceManager` (`runtime.py:148`)
- **Problem Description:** `const.py:22-28` omits `ADAPTIVE` and `CUSTOM` from `RESOURCE_PROFILES`. `runtime.py:148` instantiates `ResourceManager(budget)` with `adaptive=False` and never calls `observe_pressure(...)`. Consequently, the advertised adaptive host scaling (e.g., throttling gracefully when Frigate spikes RAM/CPU on an Intel N100) is not active at runtime.
- **Supporting Evidence:** Code inspection of `const.py:22-28` and `runtime.py:148`.
- **Reproduction Procedure:** Search for `observe_pressure` across `custom_components/effihavex_ai/` (no callers).
- **Potential Consequences:** Under real host contention (Frigate/backups/updates on 12 GB N100), EffiHavex does not dynamically shed optional background tasks based on measured pressure.
- **Recommended Solution:** Wire periodic non-blocking host memory/load sampling (via executor, bounded cadence) into `ResourceManager.observe_pressure`, gate optional jobs (e.g., annual What-If, learning benchmarks) on pressure state, and align `RESOURCE_PROFILES` with documented modes (`adaptive`, `extended`, `custom`).
- **Required Regression Tests:** Unit test simulating high RAM/CPU pressure verifying optional jobs defer while core monitoring/safety stay active; config-flow option test for all exposed profiles.
- **Estimated Implementation Complexity:** Medium (M)
- **Dependencies:** None

### `EHX-AUD-017` — Frontend Bugs: Missing `"extended"` Profile, Missing `signal.aborted` Guards & Incomplete Diagnostics Tracking
- **Severity:** P2
- **Confidence:** High
- **Affected Module:** Frontend Panel (`panel/advisory-panel.js`, `panel/signatures.js`, `panel/shadow.js`)
- **Exact File Path:** `custom_components/effihavex_ai/panel/advisory-panel.js`, `custom_components/effihavex_ai/panel/signatures.js`, `custom_components/effihavex_ai/panel/shadow.js`
- **Relevant Line Numbers / Symbols:** `REQUEST_COMMANDS` (`advisory-panel.js:71-78`), `PROFILE_CHOICES` (`advisory-panel.js:94`), `signatures.js:24,67`, `shadow.js:15,59`
- **Problem Description:** (1) `PROFILE_CHOICES` (`advisory-panel.js:94`) omits `"extended"` (plus `"adaptive"`/`"custom"`), causing Diagnostics to render `—` / empty on HC2/HC3 hosts where `"extended"` is the default recommendation. (2) `signatures.js` and `shadow.js` do not check `if (signal.aborted) return;` after `await call(...)`, risking stale DOM overwrites or errors if the user switches sidebar views mid-request. (3) `REQUEST_COMMANDS` omits WP6 Shadow and WP7 WS commands (`shadow/*`, `blocks/*`, `learning/*`, `signatures/*`, `what_if/*`), so API latencies and error codes for those views are invisible in Diagnostics.
- **Supporting Evidence:** Verified directly by reading `advisory-panel.js:71-94`, `signatures.js`, and `shadow.js`.
- **Reproduction Procedure:** Open Diagnostics on an HC2/HC3 host recommending `"extended"`; switch away quickly during a `signatures/dashboard` or `shadow/dashboard` call; inspect tracked requests after navigating Shadow/What-If.
- **Potential Consequences:** Misleading Diagnostics output on capable workstations/mini-PCs and race-condition DOM corruption during rapid view navigation.
- **Recommended Solution:** Add `"extended"`, `"adaptive"`, `"custom"` to `PROFILE_CHOICES`; add `if (signal.aborted) return;` after every `await` in `signatures.js` and `shadow.js`; register all WP6/WP7 WS commands in `REQUEST_COMMANDS` (with unit tests).
- **Required Regression Tests:** Node unit tests covering `PROFILE_CHOICES` matching backend enum, `REQUEST_COMMANDS` coverage, and abort-signal race test in lazy-view mounts.
- **Estimated Implementation Complexity:** Low (S)
- **Dependencies:** None

### `EHX-AUD-018` — 18 Dead-End Navigation Routes, Missing Setup Wizard & Major UX/Visualization Gaps
- **Severity:** P2
- **Confidence:** High
- **Affected Module:** UI / UX / Onboarding (`panel/advisory-panel.js`, `sources.py`, `advisory_runtime.py`)
- **Exact File Path:** `custom_components/effihavex_ai/panel/advisory-panel.js`, `custom_components/effihavex_ai/sources.py`, `custom_components/effihavex_ai/advisory_runtime.py`
- **Relevant Line Numbers / Symbols:** Sidebar route map in `advisory-panel.js`; `discover_sources` (`sources.py`)
- **Problem Description:** (1) Out of 33 sidebar routes, ~16–18 unimplemented placeholder views appear indistinguishable in navigation from working views, forcing users to click dead ends. (2) No guided first-run Setup Wizard (`setup-wizard` is pending). (3) Discovery relies solely on keyword matching over power/`%` sensors — it does not discover or correlate PV inverters, heat pumps, temperature sensors, weather integrations, DHW tanks, EV chargers, or HA Areas/Devices. (4) No graphical Energy Flow diagram (only numeric metric cards). (5) Forecasts chart is built from CSS `border-block-start` divs without axes, hover tooltips, or uncertainty bands. (6) Strategy Studio forces homeowners to type raw UTC minute offsets (`0-120, 300-480`) instead of local clock times.
- **Supporting Evidence:** Full review of `panel/advisory-panel.js`, `panel/panel.css`, `sources.py`, and screenshots `docs/ui/screenshots/advisory-panel-pl.png` and `dist/wp6-ui-check.png`.
- **Reproduction Procedure:** Inspect the sidebar menu, open Forecasts, Strategy Studio, and pending routes such as Setup Wizard or Battery Health.
- **Potential Consequences:** Confusing homeowner onboarding, high abandonment rate, and low perceived polish compared to commercial HEMS or Home Assistant's native Energy Dashboard.
- **Recommended Solution:** Visually group/badge or hide unimplemented routes behind a "Roadmap / Lab" toggle; build a guided Setup Wizard with multi-domain HA Device/Area/Integration correlation (PV, battery, meter, HP, DHW, weather, price); add a lightweight inline SVG Energy Flow diagram; replace CSS-border forecast bars with a proper lightweight SVG chart (axes, hover tooltip, local time, P10–P90 band); accept local `HH:MM` windows in Strategy Studio and convert to UTC offsets internally.
- **Required Regression Tests:** Frontend unit & browser E2E tests verifying zero dead links in primary navigation, wizard happy-path & invalid-unit errors, local `HH:MM` window conversion across DST, and accessible SVG labels.
- **Estimated Implementation Complexity:** High (L)
- **Dependencies:** `EHX-AUD-017`, `EHX-AUD-024`

### `EHX-AUD-019` — Broken `benchmark_optimization.py` & Major CI Blind Spots
- **Severity:** P2
- **Confidence:** High
- **Affected Module:** Developer Tooling / CI (`.github/workflows/tests.yml`, `tools/check_packages.py`, `tools/benchmark_optimization.py`)
- **Exact File Path:** `tools/benchmark_optimization.py`, `.github/workflows/tests.yml`, `tools/check_packages.py`
- **Relevant Line Numbers / Symbols:** `tools/benchmark_optimization.py:59`; `tools/check_packages.py:81-94`
- **Problem Description:** (1) `tools/benchmark_optimization.py:59` crashes with `NameError: name 'intervals' is not defined` (should be `len(model.intervals)`). (2) `.github/workflows/tests.yml` `home-assistant` job calls `tools.check_packages --home-assistant`, which copies and runs **only `tests/test_ha_integration.py`** — skipping `test_advisory_history.py`, `test_forecast_history.py`, `test_ha_shadow.py`, `test_ha_block_studio.py`, and `test_ha_learning.py`! (3) The `optimizer` CI job omits `test_joint_dispatch.py`, `test_validation_s2.py`, and `test_scenario_s2.py`. (4) CI runs NO Node/frontend unit tests, NO browser E2E tests, NO `tools/fast_gate.py`, and NO `ruff`/`mypy`/security scanner.
- **Supporting Evidence:** Executed `python -B -m tools.benchmark_optimization` failed with `NameError: name 'intervals' is not defined` at line 59; direct reads of `.github/workflows/tests.yml` and `tools/check_packages.py:81-94`.
- **Reproduction Procedure:** Run `.\.venv\Scripts\python.exe -B -m tools.benchmark_optimization`.
- **Potential Consequences:** Regressions in 5 of 6 HA test suites, 3 S2/dispatch suites, and the entire JS frontend can merge silently with green CI.
- **Recommended Solution:** Fix line 59 of `tools/benchmark_optimization.py` (`len(model.intervals)`); expand `check_packages.py` & CI workflow to run **all** HA test modules, **all** optimizer suites, `node --test`, `tools/fast_gate.py`, plus `ruff` and `pip-audit` / license checks.
- **Required Regression Tests:** Running updated `benchmark_optimization.py` exits `0` with valid JSON; CI config syntax verified and executes every test file in `tests/`.
- **Estimated Implementation Complexity:** Low (S)
- **Dependencies:** `EHX-AUD-002`

### `EHX-AUD-020` — Incomplete Home Assistant Lifecycle & Error-Recovery Coverage
- **Severity:** P2
- **Confidence:** High
- **Affected Module:** Home Assistant Integration (`__init__.py`, `config_flow.py`, `storage.py`, `runtime.py`)
- **Exact File Path:** `custom_components/effihavex_ai/__init__.py`, `custom_components/effihavex_ai/config_flow.py`, `custom_components/effihavex_ai/storage.py`, `custom_components/effihavex_ai/runtime.py`
- **Relevant Line Numbers / Symbols:** `async_remove_entry` (missing); `ConfigFlow` (no `async_step_reconfigure`); no `repairs` integration; no `DataUpdateCoordinator`
- **Problem Description:** The integration lacks `async_remove_entry` (leaving `.storage/*.sqlite3` orphan files after removal), has no `reconfigure` flow or Home Assistant `repairs` issues (for stale sensors, corrupt DB, or broken worker config), does not use `DataUpdateCoordinator` for batched state/entity refreshes, and lacks automated tests for corrupt SQLite recovery on startup or mid-stream sensor unit switching (`W` ↔ `kW`).
- **Supporting Evidence:** Code inspection of `__init__.py`, `config_flow.py`, `storage.py`, `runtime.py`; zero tests for `async_remove_entry`, SQLite corruption, or mid-stream unit changes.
- **Reproduction Procedure:** Search `custom_components/effihavex_ai/` for `async_remove_entry`, `async_step_reconfigure`, `issue_registry`, and `DataUpdateCoordinator` (0 matches).
- **Potential Consequences:** Orphan storage files persist across reinstalls; users receive no native HA Repair notifications for broken sensors/DBs; corrupt SQLite could block setup unless quarantined cleanly.
- **Recommended Solution:** Implement `async_remove_entry` (deleting/archiving entry-scoped SQLite & WAL/SHM files cleanly), add safe SQLite corruption quarantine + HA Repair issue creation, add `async_step_reconfigure`, and evaluate `DataUpdateCoordinator` for periodic non-blocking polling metrics.
- **Required Regression Tests:** Linux HA harness tests for `async_remove_entry` cleanup, corrupt SQLite startup recovery + repair issue, `reconfigure` flow, and mid-stream `W`→`kW`→`kWh` sensor unit change handling.
- **Estimated Implementation Complexity:** Medium (M)
- **Dependencies:** None

### `EHX-AUD-021` — Battery Health (`EHX-205`) Unimplemented & Degradation Absent From HA Economics
- **Severity:** P2
- **Confidence:** High
- **Affected Module:** Battery Management (`ehx_core/advisory.py`, `ehx_core/what_if.py`, `docs/MODULE_STATUS.json`)
- **Exact File Path:** `custom_components/effihavex_ai/ehx_core/advisory.py`, `custom_components/effihavex_ai/ehx_core/what_if.py`, `ehx_worker/backtest.py`
- **Relevant Line Numbers / Symbols:** `EHX-205` (`UNAVAILABLE`); `throughput_cost_per_kwh` only in offline `ehx_worker/optimization.py` & `backtest.py`
- **Problem Description:** Only offline S1/S2/backtest accept a flat scalar `throughput_cost_per_kwh`. There is no SOH tracking, cycle counting / equivalent full cycles (EFC) exposed in HA, depth-of-discharge (DOD) stress weighting, cell temperature derating/effects, capacity estimation, or dynamic battery operating cost in `evaluate_battery`, Strategy Studio, or What-If.
- **Supporting Evidence:** `MODULE_STATUS.json` lists `EHX-205` unavailable; codebase search confirms no SOH/DOD/rainflow/temperature degradation module in `ehx_core` or HA runtime.
- **Reproduction Procedure:** Check `ehx_core/` and `custom_components/effihavex_ai/` for SOH/EFC/cycle counting modules.
- **Potential Consequences:** Optimization/advisory can cycle batteries aggressively for tiny tariff spreads smaller than actual cell wear cost (e.g., 0.15–0.35 PLN/kWh throughput), shortening lifetime of expensive LFP packs like Felicity FLA48314-EU (16 kWh) or 45 kWh banks.
- **Recommended Solution:** Create `ehx_core/battery_health.py` (stdlib) implementing EFC accumulation, DOD-band histogram, configurable LFP/NMC throughput wear cost (PLN/kWh), temperature-adjusted power/SOH warnings, and pass wear cost consistently into `evaluate_battery`, Strategy Studio, What-If, and S1/S2.
- **Required Regression Tests:** Synthetic LFP cycling test verifying EFC calculation, wear-cost break-even suppression (skip charge/discharge if spread < round-trip loss + wear cost), and cold-temperature (<5 °C) charge-rate derating warning.
- **Estimated Implementation Complexity:** Medium–High (M–L)
- **Dependencies:** `EHX-AUD-003`

### `EHX-AUD-022` — No 3-Phase Accounting (DTSU666) & Unwired Counter-Reset / Node-Balance Core Modules
- **Severity:** P2
- **Confidence:** High
- **Affected Module:** Meter Intelligence (`runtime.py`, `advisory_runtime.py`, `ehx_core/counters.py`, `ehx_core/topology.py`)
- **Exact File Path:** `custom_components/effihavex_ai/runtime.py`, `custom_components/effihavex_ai/advisory_runtime.py`, `custom_components/effihavex_ai/ehx_core/counters.py`, `custom_components/effihavex_ai/ehx_core/topology.py`
- **Relevant Line Numbers / Symbols:** `analyze_counter` (`counters.py`); `node_balance` (`topology.py`)
- **Problem Description:** `ehx_core` contains strong stdlib implementations of `analyze_counter` (handling meter rollover, resets, replacements, configuration changes) and `node_balance` (AC/DC boundary balance checking without double-counting). However, neither is wired into Home Assistant runtime monitoring/acquisition, and there is no L1/L2/L3 per-phase power/current/voltage model (important for 3-phase Polish installations such as Reference Installation B with DTSU666 and asymmetric loads/inverters).
- **Supporting Evidence:** Code inspection confirming `analyze_counter` and `node_balance` are exercised only in `tests/test_core_telemetry.py`, not invoked by `runtime.py` or `advisory_runtime.py`.
- **Reproduction Procedure:** Search `custom_components/effihavex_ai/*.py` for `analyze_counter` and `node_balance` (0 runtime callers).
- **Potential Consequences:** Cumulative energy meter resets on HA/inverter restart are not surfaced in live UI; phase imbalance / per-phase overload limits cannot be detected on 3-phase residential connections.
- **Recommended Solution:** Wire `analyze_counter` for mapped cumulative `kWh` sensors and `node_balance` for whole-building reconciliation in Energy Flow / Data Quality; add optional L1/L2/L3 phase power roles and per-phase limit warnings.
- **Required Regression Tests:** HA integration tests for cumulative meter reset detection, rollover, and 3-phase sum vs total mismatch warning.
- **Estimated Implementation Complexity:** Medium (M)
- **Dependencies:** `EHX-AUD-020`

### `EHX-AUD-023` — Missing Vendor-Neutral Capability-Based Device Adapter Layer
- **Severity:** P2
- **Confidence:** High
- **Affected Module:** Hardware Compatibility (`ehx_core/devices.py`, `sources.py`, `advisory_runtime.py`)
- **Exact File Path:** `custom_components/effihavex_ai/ehx_core/devices.py`, `custom_components/effihavex_ai/sources.py`, `custom_components/effihavex_ai/advisory_runtime.py`
- **Relevant Line Numbers / Symbols:** `LimitRange` (`ehx_core/devices.py`); keyword discovery in `sources.py`
- **Problem Description:** Only generic Home Assistant `sensor.*` power/`%` mappings exist. There is no capability-based device abstraction or declarative vendor mapping profile layer supporting Deye (e.g., SUN-8K-SG04LP3-EU), Huawei, Fronius, SMA, GoodWe, Victron, Solis, Modbus/MQTT/ESPHome, heat pumps, or EVSE — including polarity conventions, read/write capabilities, step limits, and BMS protections.
- **Supporting Evidence:** Repository inspection confirms zero vendor profile descriptors, Modbus/MQTT/ESPHome adapters, or capability-negotiation contracts beyond `grid_positive_import` / `battery_positive_discharge`.
- **Reproduction Procedure:** Search repository for `Deye`, `Huawei`, `Fronius`, `Modbus`, `Victron`, `Solis`, `GoodWe`, `SMA` (only in specs/docs, zero adapter code).
- **Potential Consequences:** Scaling beyond DIY sensor mapping requires users to manually know entity IDs, sign conventions, and limits — a major barrier for ordinary homeowners and commercial distribution.
- **Recommended Solution:** Define declarative, versioned JSON/dataclass capability profiles in `ehx_core/device_profiles.py` mapping generic capabilities (`meter.grid_signed`, `meter.grid_3ph`, `inverter.hybrid`, `battery.lfp`, `heat_pump.sg_ready`, `evse.adjustable`) onto HA entities, Modbus/MQTT/ESPHome integrations without hardcoding vendor logic into optimizers. Start with verified read-only templates (explicitly labeled *unverified on hardware* until field-tested).
- **Required Regression Tests:** Schema validation tests for profiles; synthetic mapping tests for Installation A (6.05 kWp/6 kW) and Installation B (Deye 8 kW + Felicity 16 kWh + DTSU666).
- **Estimated Implementation Complexity:** High (L)
- **Dependencies:** `EHX-AUD-018`

### `EHX-AUD-024` — Monolithic 3,611-Line `advisory-panel.js` & Stale UI Documentation
- **Severity:** P3
- **Confidence:** High
- **Affected Module:** Frontend / Documentation (`panel/advisory-panel.js`, `docs/ui/NAVIGATION.md`, `docs/ui/DESIGN_SPEC.md`)
- **Exact File Path:** `custom_components/effihavex_ai/panel/advisory-panel.js`, `docs/ui/NAVIGATION.md`, `docs/ui/DESIGN_SPEC.md`
- **Relevant Line Numbers / Symbols:** Entire `advisory-panel.js` (3,611 lines); `NAVIGATION.md:1-12` (lists only 4 views)
- **Problem Description:** `advisory-panel.js` has grown to 3,611 lines mixing translations, schema validators, DOM templates, WS API orchestration, charts, and 5+ views in a single module (increasing cognitive load and AI context cost). Meanwhile `docs/ui/NAVIGATION.md` and `docs/ui/DESIGN_SPEC.md` still document only the original 4 views (Monitor, Optimize, Tariffs, Settings).
- **Supporting Evidence:** File line counts (`advisory-panel.js`: 3,611 lines) and direct reads of `docs/ui/NAVIGATION.md` and `docs/ui/DESIGN_SPEC.md`.
- **Reproduction Procedure:** Check line count of `panel/advisory-panel.js` and read `docs/ui/NAVIGATION.md`.
- **Potential Consequences:** Higher regression risk during UI edits, slower reviews, and unnecessary token consumption for AI coding agents editing the frontend.
- **Recommended Solution:** Incrementally extract `i18n.js`, `validators.js`, `views/forecasts.js`, `views/tariffs.js`, `views/strategy.js`, and `views/diagnostics.js` (preserving zero-build native ESM & content-fingerprint asset versioning); update `NAVIGATION.md` and `DESIGN_SPEC.md`.
- **Required Regression Tests:** Existing Node unit tests + Fast Gate frontend asset check + browser E2E suite passing after split.
- **Estimated Implementation Complexity:** Medium (M)
- **Dependencies:** `EHX-AUD-017`

### `EHX-AUD-025` — AI Context Fragmentation & Duplicate Status Registries
- **Severity:** P3
- **Confidence:** High
- **Affected Module:** Developer Workflow / Docs
- **Exact File Path:** `AGENTS.md`, `docs/CONTEXT.md`, `docs/MODULE_STATUS.json`, `custom_components/effihavex_ai/module_status.json`, `tools/fast_gate.py`
- **Relevant Line Numbers / Symbols:** Two separate `module_status.json` files; 30+ overlapping docs
- **Problem Description:** Project state is spread across 30+ overlapping markdown/JSON files and two separate `module_status.json` files that can drift silently (`fast_gate.py` does not enforce parity between registries, active `LAZY_VIEWS`, and `CONTEXT.md`). AI agents (Codex/Gemini) waste context re-reading historical documents and risk duplicating or misreporting capabilities.
- **Supporting Evidence:** Verified mismatch between `docs/MODULE_STATUS.json`, `custom_components/effihavex_ai/module_status.json`, `docs/CONTEXT.md`, and uncommitted WP7 code.
- **Reproduction Procedure:** Compare both `module_status.json` files and `LAZY_VIEWS` in `advisory-panel.js`.
- **Potential Consequences:** Wasted tokens, contradictory status reporting, and inconsistent architectural decisions across coding sessions.
- **Recommended Solution:** Designate a single authoritative `module_status.json` (copied during packaging), trim `docs/CONTEXT.md` to <200 lines of current verified state + exact pointers, archive obsolete WP logs under `docs/archive/`, and add a registry/view parity check to `tools/fast_gate.py`.
- **Required Regression Tests:** Fast Gate fails deliberately when `module_status.json` diverges from `custom_components/effihavex_ai/module_status.json` or active `LAZY_VIEWS`.
- **Estimated Implementation Complexity:** Low (S)
- **Dependencies:** `EHX-AUD-002`

### `EHX-AUD-026` — Future 2D/3D Floor Plan & Digital Twin Extensibility Gaps *(Roadmap, NOT Release Blocker)*
- **Severity:** P3
- **Confidence:** High
- **Affected Module:** Future Spatial Twin Architecture (`ehx_core/topology.py`, `ehx_worker/thermal.py`, `advisory_panel.py`)
- **Exact File Path:** `custom_components/effihavex_ai/ehx_core/topology.py`, `ehx_worker/thermal.py`, `custom_components/effihavex_ai/advisory_panel.py`
- **Relevant Line Numbers / Symbols:** `EnergyTopology` (`topology.py`); `ThermalModel` (`thermal.py`); static asset allowlist (`advisory_panel.py`)
- **Problem Description:** This is **not** a missing requirement of v0.11.0, but current architectural choices would make a future 2D/3D Floor Plan & Digital Twin module harder to integrate if unaddressed: (1) `EnergyTopology` models only electrical nodes/edges with no spatial geometry, floor/room hierarchy, or Home Assistant Floor/Area Registry IDs. (2) `ThermalModel` is single-zone 1R1C with no room-level linkage. (3) `advisory_panel.py` serves only a fixed JS/CSS allowlist with no scoped binary `.glb`/`.gltf` / room-scan storage route or strict CSP/size limit for 3D assets.
- **Supporting Evidence:** Code inspection of `topology.py`, `thermal.py`, and `advisory_panel.py`.
- **Reproduction Procedure:** Inspect `EnergyTopology` fields and `advisory_panel.py` route registration.
- **Potential Consequences:** Bolting 3D floor plans directly onto electrical topology or loading Three.js inside the main bundle would bloat core UI load times on Intel N100/mobile devices.
- **Recommended Solution:** Define a separate, versioned `spatial_scene` JSON schema (floors → rooms → HA `area_id` → anchors/objects → capability/entity refs → optional `.glb` asset ref with size/MIME check), keep electrical/thermal simulation graphs decoupled via explicit mapping IDs, and ensure any future 3D viewer is strictly lazy-loaded as an isolated module.
- **Required Regression Tests:** Schema validation test for spatial JSON (rejecting path traversal, oversized `.glb` metadata, dangling refs) when introduced.
- **Estimated Implementation Complexity:** Low (schema design) / High (full 3D viewer)
- **Dependencies:** None

### `EHX-AUD-027` — Windows GPU Classification Gap & Untracked `kernel.errors.txt` in Repo Root
- **Severity:** P3
- **Confidence:** High
- **Affected Module:** Compute Capability Probe / Repo Root
- **Exact File Path:** `custom_components/effihavex_ai/ehx_core/compute_capability.py`, `kernel.errors.txt`
- **Relevant Line Numbers / Symbols:** `detect_compute_capabilities` (`compute_capability.py`); root `kernel.errors.txt`
- **Problem Description:** On the Windows 11 audit host, `detect_compute_capabilities().as_dict()` classified both `Intel(R) UHD Graphics` and `NVIDIA GeForce RTX 4060 Laptop GPU` as `kind: "unknown_gpu"` with `memory_bytes: null` and `driver_version: null` because `windows_display_inventory` omits PCI/vendor classification and does not query `nvidia-smi` by default (unlike `tools/benchmark_hardware.py`). Additionally, an untracked Intel Graphics Compiler (`igc_check` CISA) crash log `kernel.errors.txt` sits in the repository root (likely left over from an OpenVINO probe).
- **Supporting Evidence:** Audit script output (`audit_host_capabilities.accelerators`: both GPUs `kind: "unknown_gpu"`, `memory_bytes: null`, `driver_version: null`); `kernel.errors.txt` present in repo root.
- **Reproduction Procedure:** Run `detect_compute_capabilities().as_dict()` on Windows with Intel + NVIDIA GPUs; inspect repo root for `kernel.errors.txt`.
- **Potential Consequences:** Misleading hardware inventory on HC3 Windows developer/workstation hosts; noisy untracked crash artifact in repo root.
- **Recommended Solution:** Classify known integrated/discrete GPU vendors cleanly (or keep `unknown_gpu` explicitly documented with optional `nvidia-smi` enrichment in CLI only), and delete/ignore `kernel.errors.txt` (moving any diagnostic note to scratch/logs).
- **Required Regression Tests:** Unit tests with mocked Windows display inventory rows verifying GPU kind classification and no blocking subprocess calls inside Tier A.
- **Estimated Implementation Complexity:** Low (S)
- **Dependencies:** None

### `EHX-AUD-028` — Missing Homeowner-Friendly Structured Explainability (XAI) Objects
- **Severity:** P4
- **Confidence:** High
- **Affected Module:** Explainable Decision Engine (`ehx_core/advisory.py`, `ehx_core/load_schedule.py`, `ehx_worker/optimization.py`, `ehx_worker/optimization_s2.py`)
- **Exact File Path:** `custom_components/effihavex_ai/ehx_core/advisory.py`, `custom_components/effihavex_ai/ehx_core/load_schedule.py`, `ehx_worker/optimization.py`, `ehx_worker/optimization_s2.py`
- **Relevant Line Numbers / Symbols:** `AdvisoryDecision` (`advisory.py`); `solve_s1` (`optimization.py`); `solve_s2` (`optimization_s2.py`)
- **Problem Description:** Current outputs provide brief machine reason codes (e.g., `export_surplus`, `battery_direction_change`) and Strategy Studio alternative summary rows, but lack a unified structured explanation contract detailing: what action was selected, why (plain-language homeowner summary + expandable technical details), data inputs used, binding constraints (e.g., SOC floor, export limit, min compressor dwell), expected financial & energy delta, prediction confidence, and explicit reasons why alternative actions were rejected.
- **Supporting Evidence:** Inspection of `AdvisoryDecision`, `schedule_loads` return dict, and S1/S2 solution objects.
- **Reproduction Procedure:** Compare decision payloads against Section 5 ("Explainable Decision Engine") criteria.
- **Potential Consequences:** Lower homeowner trust and harder troubleshooting when automated/recommended schedules make non-obvious choices (e.g., skipping battery discharge due to degradation or waiting for warm COP).
- **Recommended Solution:** Define a versioned `DecisionExplanation` schema in `ehx_core` (plain localized summary + structured evidence, binding constraints, confidence, rejected alternatives) emitted by advisory, load planner, and S1/S2 solvers.
- **Required Regression Tests:** Schema validation and deterministic template-rendering tests in Polish and English verifying no raw `entity_id` leaks in minimized payloads.
- **Estimated Implementation Complexity:** Medium (M)
- **Dependencies:** `EHX-AUD-001`, `EHX-AUD-003`
