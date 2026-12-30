# OpenAI Codex Implementation Prompt — EffiHavex AI Audit Remediation

You are implementing verified engineering audit fixes in the **EffiHavex AI (`effihavex_ai`)** repository. Work strictly in the order specified below, preserve the existing architecture and working features, and **never bypass safety locks or enable physical equipment actuation**.

## 1. Mandatory Project Context & Constraints

- **Product & Platform:** Local Building / Home Energy Management System (HEMS) for Home Assistant (`effihavex_ai`), currently at `0.11.0` (Engine `0.4.6`, HEAD `85ab7716c78c1c71fe04860900ba7dc16e7b9b28`, plus uncommitted mid-WP7 working tree files).
- **Target Hardware:** Shared **Intel N100 (4 cores, 12 GB RAM)** running Home Assistant OS alongside Frigate, MQTT, and ESPHome. Keep CPU/RAM/disk I/O bounded. Do **not** claim Intel N100 or physical hardware verification unless actually executed on that hardware.
- **Hard Architectural Rules (read `AGENTS.md` first):**
  1. `custom_components/effihavex_ai/ehx_core/` MUST remain **Python stdlib-only** with **zero Home Assistant imports**.
  2. Physical control MUST stay disabled (`physical_control_supported: false`). Never add live HA `service.call` actuation paths.
  3. Keep Tier A event loop free of blocking I/O or heavy compute (use `async_add_executor_job`).
  4. Use canonical `kW`, `kWh`, `°C`, UTC half-open intervals, nonnegative directed flows, and `Decimal` for financial settlement.
  5. Keep frontend native zero-build ESM with **Warm Sand & Indigo** tokens (`tokens.css`) and XSS-safe DOM APIs (`textContent`).
- **Scope Discipline:**
  - Do **NOT** rewrite the project or replace working modules (`ehx_core/tariffs.py`, `tariff_calendar.py`, `digital_twin.py`, `thermal.py`, `test_remote_worker.py`).
  - Do **NOT** delete failing tests or weaken assertions to hide bugs.
  - Preserve existing uncommitted WP7 files while stabilizing them — do not discard user work.

---

## 2. MANDATORY FIXES (Execute Batches 1–5 in Exact Order)

### Batch 1 — Stabilization, Dead Code, CI & Drift Gate (`EHX-AUD-002`, `014`, `019`, `025`, `027`)
1. Inspect the 8 modified + 18 untracked mid-WP7 files against `HEAD`; keep WP7 features clearly marked experimental/shadow-only until Batch 4 passes. Remove `kernel.errors.txt` only if confirmed untracked crash output (do not lose source files).
2. Consolidate to a single authoritative `docs/MODULE_STATUS.json` synced to `custom_components/effihavex_ai/module_status.json`; align statuses with active `LAZY_VIEWS` in `panel/advisory-panel.js`. Trim `docs/CONTEXT.md` to <200 lines.
3. Fix `tools/benchmark_optimization.py:59` (`NameError: name 'intervals' is not defined` → `len(model.intervals)`).
4. Fix `custom_components/effihavex_ai/local_assistant.py:55`: use `ehx_core` power normalization (no uncaught `KeyError` on missing `unit_of_measurement`; do not treat `MW`/`kWh` as `kW`). Either keep it explicitly unwired & unit-tested or register it cleanly in `__init__.py` with tests covering all 8 topics and non-admin denial.
5. Fix CI blind spots in `tools/check_packages.py:81-94` and `.github/workflows/tests.yml`: run **all 6** HA test suites (`test_ha_integration.py`, `test_advisory_history.py`, `test_forecast_history.py`, `test_ha_shadow.py`, `test_ha_block_studio.py`, `test_ha_learning.py`), all optimizer suites (`test_joint_dispatch.py`, `test_validation_s2.py`, `test_scenario_s2.py`), `node --test`, and `tools/fast_gate.py`. Add a `module_status.json` ↔ `LAZY_VIEWS` parity check in `tools/fast_gate.py`.
6. Classify known Windows GPU vendors in `ehx_core/compute_capability.py` (no blocking subprocess calls in Tier A) with mocked unit tests.

**Verify Batch 1:** `fast_gate.py --source-only`, `benchmark_optimization.py` (exit 0), `pytest`, `node --test`.

### Batch 2 — Safety Gates & Core Math/Logic Fixes (`EHX-AUD-003`, `004` bug, `006`, `007`, `012`)
1. **`ehx_core/advisory.py` (`evaluate_battery`, lines 251–271):** Add a configurable opposing-current deadband (default `50–100 W`) and handle direction reversal cleanly (e.g., propose stop/0 kW or reverse when exceeding deadband instead of permanent `STANDBY` deadlock on 5 W noise or 3 kW charge vs 7.5 kW import). Accept optional `charge_efficiency` (default backward-compatible) and divide charging energy headroom by `charge_efficiency` to match `ehx_core/electrical.py`.
2. **`ehx_core/forecast_baseline.py` (`_recent_bias`, `issue_forecast`, lines 211–277):** Fix `SEASONAL_EWMA` nighttime PV bug — mask/zero residual adjustment when baseline/solar slot is zero so PV never predicts `2.0551 kW` at midnight. Align `_recent_bias` profile granularity with selected profile (`weekly` vs `daily`).
3. **`shadow_metrics.py:96`:** Replace zero-tolerance `actual == proposed` with an explicit configurable energy equivalence tolerance (e.g., `max(0.01 kWh, 2%)`), surfacing exact delta in the result. Add a double-count warning when `base_load` is not decomposed.
4. **`ehx_core/learning.py:150-157` & `learning.py:88-94`:** Allow immediate admin-triggered rollback (`rollback=True`) to a recorded `previous` validated model regardless of `mode` or current-hour MAE, pinning `mode="pinned"` to avoid immediate re-promotion and writing an audit event. Mask/exclude non-diurnal `ewma`/`linear` PV predictions at night. Update `tests/test_ha_learning.py:83` accordingly with a clear comment.
5. **Safety & Audit (`docs/safety/constraints.json`, `runtime.py:105`):** Add negative fail-closed tests for `EHX-S03` (owner/command class mismatch), `EHX-S05` (future issuance / overlong lease), `EHX-S06` (independent `command_id` vs `idempotency_key` replay), and `EHX-S10` (readback mismatch). Pass `OperationalStore` into `SimulationRuntime` cleanly so simulation decisions are persisted with bounded retention.

**Verify Batch 2:** Regression tests for every defect above + `pytest` + `fast_gate.py`.

### Batch 3 — Container Security, SQLite Batching, Resource Adaptation & HA Lifecycle (`EHX-AUD-009`, `015`, `016`, `020`)
1. **`deploy/home-assistant/effihavex_engine/{Dockerfile,config.template.json,run.py}` & root `Dockerfile`:** Add `USER 65532:65532` (non-root) with owned writable dirs; add optimizer image layer installing `requirements-optimizer.txt` (`scipy`/`numpy`); add `aarch64` alongside `amd64`; fix default bind/TLS reachability documentation and networking; preserve minimal safe env (`PATH`, `TZ`, `SSL_CERT_FILE`, `LANG`) in `run.py:21`.
2. **`storage.py`:** Implement transactional batched `record_measurements(...)` (`executemany`, single commit, WAL + `busy_timeout`). Add benchmark asserting ≥10× write speedup over per-row commits (`4.61 s` baseline for 1,000 rows). Add corrupt SQLite startup quarantine (renaming corrupt file safely without data deletion) + HA Repair issue.
3. **`const.py`, `runtime.py:148`:** Wire periodic non-blocking host pressure updates into `ResourceManager.observe_pressure(...)`; reconcile `RESOURCE_PROFILES` (`adaptive`, `extended`, `custom`); gate optional background tasks on pressure state.
4. **`__init__.py`, `config_flow.py`:** Implement `async_remove_entry` cleaning up entry-scoped SQLite/WAL/SHM files; add `async_step_reconfigure` and `repairs` integration; add tests for mid-stream `W`↔`kW`↔`kWh` unit switches in acquisition/forecast history.

**Verify Batch 3:** Container security/import checks (if Docker available), SQLite batch/corrupt tests, `pytest`, `fast_gate.py`, Linux HA tests (when on Linux/WSL/CI).

### Batch 4 — What-If & NILM Stabilization + Automated Test Suites (`EHX-AUD-008`, `011`)
1. **`signatures.py:57-76` & `ehx_core/signatures.py`:** Stop calling `self.samples.clear()` on single `unavailable`/`unknown`/negative/equal-timestamp flickers — insert a gap marker instead (clear only on source change or disable). Defensively validate both `W` and `kW` units. Add `tests/test_signatures.py` and `tests/test_ha_signatures.py`.
2. **`ehx_core/what_if.py` & `what_if.py`:** Switch `ev_start`, `shift_hours`, and `reference_pv` to local timezone with **causal (non-wrapping)** load shifting (no backward intra-day wrap from 21:00 to 01:00). Clarify/default round-trip efficiency option. Add bounded gap tolerance (e.g., ≥98% coverage with disclosed missing hours instead of aborting on 1/8,760 missing hour). Add optional simple tariff-aware battery dispatch for G12/dynamic grid arbitrage. Optimize 8,760h loop so 4 scenarios finish well within deadline. Add `tests/test_what_if.py` and `tests/test_ha_what_if.py`.

**Verify Batch 4:** Full `what_if` + `signatures` unit and HA tests, 8,760h timing check, `pytest`, `fast_gate.py`.

### Batch 5 — Immediate Frontend Bug Fixes (`EHX-AUD-017`)
1. Add `"extended"`, `"adaptive"`, `"custom"` to `PROFILE_CHOICES` in `custom_components/effihavex_ai/panel/advisory-panel.js:94`.
2. Add `if (signal.aborted) return;` after every `await call(...)` in `panel/signatures.js` and `panel/shadow.js`.
3. Register WP6/WP7 WS commands (`shadow/*`, `blocks/*`, `learning/*`, `signatures/*`, `what_if/*`) in `REQUEST_COMMANDS` (`advisory-panel.js:71-78`).
4. Add Node unit tests covering profile list parity, command tracking, and abort-signal races.

**Verify Batch 5:** `node --test tests/frontend/advisory-panel.test.mjs`, browser E2E test (when outside sandbox / on CI), `fast_gate.py --source-only`.

---

## 3. OPTIONAL / PHASE-2 UPGRADES (Implement Only When Explicitly Authorized)

Do **not** bundle these into Batches 1–5 without approval; execute as separate reviewed PRs:

- **Batch 6 — Tier A ↔ Tier B MILP Bridge, Strategy Studio Pruning & S2 Reformulation (`EHX-AUD-001`, `005`, `013`):**
  - Expose `optimize_s1`, `optimize_s2`, `thermal_calibrate`, `mpc_backtest` in `ehx_worker/protocol.py` (minimized payloads, no `entity_id`s).
  - Wire supervised `WorkerClient` into `runtime.py` with circuit breaker + Tier A rule fallback + config/options fields + real Diagnostics status.
  - Reformulate S2 `_rolling_dwell` indicators + 24h rolling MPC default so `benchmark_s2` meets ≤1% gap within target budget; add outdoor/flow-temperature-dependent $\text{COP}(T_{\text{out}}, T_{\text{flow}})$, inverter modulation `[P_min, P_max]`, and optional 2R2C slab+air thermal model.
  - Add branch-and-bound pruning + symmetry breaking to `ehx_core/load_schedule.py` (and optional Tier B MILP offload for >2 loads).
- **Batch 7 — Polish Net-Billing, Dynamic Schedules, Weather Forecasting & Hardware Layer (`EHX-AUD-004` weather, `010`, `021`, `022`, `023`):**
  - Polish net-billing ledger (`RCE`/`RCEm`, `1.23×`, 12-month FIFO deposit, 20%/30% refund cap, negative RCE floor, non-offsettable distribution/capacity fees, VAT gross/net) + Polish public holidays (G12w/G13) + future price-schedule ingestion from HA sensors.
  - Optional weather/irradiance adapter + calibrated P10–P90 conformal intervals + scheduled forecasts.
  - `ehx_core/battery_health.py` (EFC, DOD, wear cost, temp warnings), HA runtime wiring for `analyze_counter`/`node_balance`/3-phase L1–L3, declarative capability profiles (Deye/DTSU666 marked *hardware unverified*).
- **Batch 8 — UX Polish, Panel Modularization, XAI & Spatial Twin Schema (`EHX-AUD-018`, `024`, `026`, `028`):**
  - Hide/group unimplemented sidebar routes; build 4-step Setup Wizard with HA Device/Area discovery; inline SVG Energy Flow diagram; SVG Forecast chart with axes/tooltips/P10–P90 bands; local `HH:MM` Strategy Studio inputs.
  - Incrementally split `advisory-panel.js` into native zero-build ESM modules; update `docs/ui/NAVIGATION.md` and `docs/ui/DESIGN_SPEC.md`.
  - Add versioned `DecisionExplanation` XAI schema (PL/EN) and decoupled `spatial_scene` JSON contract for future lazy-loaded 2D/3D Floor Plan viewer.

---

## 4. Required Final Report Format

After executing any batch(es), report accurately:
1. Batches and Finding IDs completed vs deferred.
2. Exact files created/modified/deleted.
3. Exact verification commands executed, with exact pass / fail / skip / subtest counts (explicitly state any unrun Linux HA, OpenSSL, Docker, browser, Intel N100, or physical hardware checks).
4. Updated status/benchmark deltas (before vs after).
5. Remaining known debt or owner decisions needed.
