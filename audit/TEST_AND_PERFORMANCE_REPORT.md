# Test and Performance Report — EffiHavex AI

**Audit Date:** 2026-12-24  
**Measured Hardware (NOT Intel N100):** Windows 11, **Intel Core i9-13980HX** (24 physical cores / 32 logical threads, 34 GB RAM, `hardware_class: HC3`, `n100_reference: false`), RTX 4060 Laptop GPU.  
**Target Reference Hardware Status:** **Intel N100 (4 cores / 12 GB RAM shared with HA Core, Frigate, MQTT, ESPHome) — UNVERIFIED.**

---

## 1. Executed Test Suites & Verification Commands

*Note:* Default Windows `%TEMP%` denied pytest `tmp_path` creation (`WinError 5`) inside the sandbox; redirecting `TEMP` and `TMP` to the writable audit scratch directory resolved all 17 fixture errors cleanly.

| Suite / Command | Environment | Result | Duration | Notes |
|---|---|---|---:|---|
| `.\.venv\Scripts\python.exe -B tools\fast_gate.py --source-only` | Python `3.12.14` | **13 PASS, 4 NOT RUN, 0 FAIL** | — | 145 `.py` compiled; 11 `.json` parsed; 8 JS/CSS assets (`77,210 B` gz); `safety-isolation-and-worker-api`: 34 pass / 179 subtests (`1.46 s`); `frontend`: 8 pass. Not run: `yaml`, `typescript`, `home-assistant`, `archives`. |
| `.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q -rs --tb=short` | Python `3.12.14`, `pytest 9.2.0` | **366 passed, 0 failed, 13 skipped, 204 subtests passed** | `21.59 s` | Skips: 6 HA integration modules + 7 OpenSSL mTLS tests (`openssl` absent in sandbox PATH). |
| `.\.venv-ha\Scripts\python.exe -B -m pytest -p no:cacheprovider -q --tb=short tests\test_ha_integration.py -k test_user_flow_defaults_validation_uniqueness_and_diagnostics` | Python `3.14.11`, HA `2026.12.2`, `probatio 0.13.0` | **FAILED TO LOAD (EXIT 1)** | `<1 s` | `ModuleNotFoundError: No module named 'fcntl'` in `homeassistant/runner.py:9` (POSIX/Linux required). |
| `node --preserve-symlinks-main --test tests\frontend\advisory-panel.test.mjs` | Node `v20.18.1` | **8 passed, 0 failed, 0 skipped** | `84.8 ms` | Initial 3 core assets = `56,734 B` gz; all 8 assets = `77,210 B` gz (vs `300,000 B` budget). |
| `node tests\frontend\advisory-panel.browser.mjs "<msedge.exe>" ...` | Node `v20.18.1` + Edge headless | **TIMED OUT (`SIGTERM`)** | `36 s` | AppContainer sandbox blocked Edge elevation/component updater; E2E browser run **unverified** in sandbox. |

### Breakdown of the 13 Skipped Pytest Items on Windows
- **6 Home Assistant integration modules** (require Linux `pytest-homeassistant`): `test_advisory_history.py`, `test_forecast_history.py`, `test_ha_block_studio.py`, `test_ha_integration.py`, `test_ha_learning.py`, `test_ha_shadow.py`.
- **7 OpenSSL mTLS tests** (require `openssl` CLI in `PATH`): `tests/test_remote_worker.py`.

---

## 2. Static Analysis & CI Coverage Status

- **Executed static checks:** Python bytecode/syntax compilation (`145` files via Fast Gate), JSON syntax (`11` files via Fast Gate), frontend asset/token/contrast unit test (`advisory-panel.test.mjs`).
- **Missing tools (NOT installed in `.venv`, NOT run in CI):** `ruff`, `mypy`, `bandit` / `pip-audit`, `yamllint`.
- **CI Workflow Blind Spots (`.github/workflows/tests.yml`, `tools/check_packages.py:81-94`):**
  1. `home-assistant` job runs `tools.check_packages --home-assistant`, which copies and executes **only `tests/test_ha_integration.py`** — skipping 5 other HA test suites (`test_advisory_history.py`, `test_forecast_history.py`, `test_ha_block_studio.py`, `test_ha_learning.py`, `test_ha_shadow.py`).
  2. `optimizer` job omits `test_joint_dispatch.py`, `test_validation_s2.py`, and `test_scenario_s2.py`.
  3. Zero Node/frontend unit tests, zero browser E2E tests, zero `tools/fast_gate.py` step, zero linter/type-checker.

---

## 3. Performance Measurements (Windows i9-13980HX — NOT Intel N100)

| Benchmark / Operation | Problem Size | Wall Time (i9-13980HX) | Peak Traced RAM / DB Size | Outcome / Notes |
|---|---|---:|---:|---|
| `tools.benchmark_simulation --days 2` | 192 steps (48h), 20 repeats | p50 `0.695 ms`, p95 `0.760 ms` | `56,336 B` | AC resid `2.22e-16`, bat resid `8.19e-16`, unserved `0.0`, curtailed `4.753 kWh` |
| `tools.benchmark_forecast` | 7 origins, 1,344 preds | p50 `0.191 s`, max `0.194 s` | — | Persistence MAE `0.1780`; Seasonal `0.0876` (cov `0%`); EWMA `0.0272` (cov `72.1%`) |
| `tools.backtest_demo` | 8 × 15m slots | `<50 ms` | — | Idle `0.67`, Self-cons `0.51`, MPC `0.27 PLN` |
| `tools.benchmark_optimization` | 192 steps (48h) | **CRASH (EXIT 1)** | — | `NameError: name 'intervals' is not defined` at line `59` |
| Direct `solve_s1(reference_problem())` | 192 steps (48h) | LP `980.16 ms` / MILP `1,019.40 ms` | — | LP bound `5.7361 PLN`; MILP optimal `5.7646 PLN`, gap `0.6304%` |
| `tools.benchmark_s2 --repeats 1` (default) | 192 steps (48h), 1% gap | **EXIT 1 (`limit_reached`)** | — | Gap **`5.3931%`** (> 1% target), 0 constraint violations |
| `tools.benchmark_s2 --repeats 1 --accepted-gap 0.10` | 192 steps (48h), 10% gap | **`11,027.10 ms` (`11.03 s`)** | — | `feasible_limit`, obj `4.3732 PLN`, 74 space / 25 DHW slots |
| `load_schedule.schedule_loads` (1 load) | 24h / 60m / 2h load | `0.83 ms` | — | `23` states, `ready`, `optimal=True` |
| `load_schedule.schedule_loads` (2 loads) | 24h / 60m / 2h loads | `7.89 ms` | — | `529` states, `ready`, `optimal=True` |
| `load_schedule.schedule_loads` (3 loads) | 24h / 60m / 2h loads | **`132.91 ms`** | — | `9,564` states, **`fallback`, `optimal=False`, `search_limit`** |
| `load_schedule.schedule_loads` (4–6 loads) | 24h / 60m / 2h loads | `138.84–149.24 ms` | — | All hit `search_limit` (`optimal=False`) |
| `ehx_core.what_if.compare` (1 scenario) | 8,760 h (1 full year) | **`4,640.04 ms` (`4.64 s`)** | `10,734,798 B` (`10.2 MiB`) | 4 annual scenarios ≈ **`18.6 s` CPU** before Recorder queries (risks 20 s deadline!) |
| `OperationalStore.record_measurement` | 1,000 single writes | **`4,607.23 ms`** (`4.61 ms/row`) | **`999,424 B`** (`~1.0 KB/row`) | Read 1,000 rows = `11.31 ms`; single-row commits risk N100 I/O amplification |
| Frontend initial 3 / all 8 assets | Native ESM + CSS | — | `56,734 B` / `77,210 B` gz | Well within `300,000 B` budget |

### Estimated Intel N100 (4C / 12 GB shared) Implications *(ESTIMATES, NOT MEASUREMENTS)*
Because an Intel N100 E-core has substantially lower single-thread throughput than an i9-13980HX P-core (~2.5×–4× slower on single-threaded Python/HiGHS) and shares 4 cores & 12 GB RAM with HA Core, Frigate, MQTT, and ESPHome:
- S1 48h MILP (`1.02 s` on i9) is **estimated ~2.5–4.5 s** on N100 (acceptable).
- S2 48h MILP (`11.03 s` @ 5.39% gap on i9) will likely **hit deadline frequently** on N100 unless reformulated to 24h rolling horizon + tighter dwell constraints.
- What-If 4×8,760h (`~18.6 s` CPU on i9) will **almost certainly exceed the 20 s deadline** on N100.
- Single-row SQLite fsyncs (`4.61 ms/row` NVMe) can easily jump to **10–30 ms/row** under concurrent Frigate/Recorder disk I/O.

### Proposed Intel N100 Resource Budgets (To Measure on Actual Target)
- **Tier A (in HA Core):** idle CPU `< 0.5%` (1 core), RAM RSS `≤ 128 MB`, event-loop block `≤ 10 ms`, SQLite write latency `< 2 ms/row` batched, DB size cap `≤ 100 MB` with auto-retention.
- **Tier B (engine container, Balanced profile):** idle CPU `< 0.2%`, RAM RSS `≤ 512–768 MB`, S1 24h/48h MILP p95 `≤ 5 s`, S2 24h MPC p95 `≤ 10 s`, thread budget `1` thread/solve (`compute_thread_budget ≤ 2`).

---

## 4. Test Quality Critique & Missing Scenarios

### High-Signal Tests Already Present
- `test_core_telemetry.py`, `test_tariffs.py`, `test_tariff_calendar.py` (Warsaw DST 23h/25h & Lord Howe 30-min jump), `test_forecast.py` (causal late-data isolation), `test_thermal.py` (analytic ODE check), `test_digital_twin.py` (7-day energy conservation), `test_backtest.py` (causal leakage), `test_load_schedule.py` (independent rational arithmetic cross-check), `test_remote_worker.py` (ephemeral mTLS PKI), `test_architecture.py` (no HA import leak in `ehx_core`).

### Critical Missing Tests (Must Be Added)
- **0 tests:** `what_if.py` / `ehx_core/what_if.py`, `signatures.py` / `ehx_core/signatures.py`, `local_assistant.py`.
- **Safety negatives (`constraints.json`):** `EHX-S03` (owner/command class mismatch), `EHX-S05` (future issuance / overlong lease), `EHX-S06` (independent `command_id` vs `idempotency_key` replay), `EHX-S10` (readback mismatch).
- **17 Required Edge-Case Verification Scenarios:** Negative electricity prices (partially covered in tariffs/shadow, missing in What-If/S1-net-billing); Battery SOC at min/max (covered in twin, missing $\eta_{\text{chg}}$ in advisory); Sudden PV drop/spike (missing daylight-masked EWMA test); Unexpected load step (missing battery reversal test); Missing sensor data (missing NILM single-glitch preservation test); Mid-stream `W`↔`kW` unit switch (missing in `runtime.py` acquisition); Meter resets (unwired in HA runtime); DST transitions (covered in calendar, missing in What-If); HA restart (missing NILM persistence notice / simulation audit test); Network failure (partially covered in worker, missing Tier A circuit-breaker test); Invalid config (covered in HA config flow); Optimization infeasibility (covered in S1/S2); Forecast failure (covered in HA tests); Manual override during optimization (missing live MPC override test); Conflicting device constraints (covered in S2); Simultaneous charge/discharge prevention (covered in S1/S2); Excessive HP cycling prevention (needs faster dwell formulation).

---

## 5. Reproduction Instructions

```powershell
# 1. Writable temp dir (required in restricted sandboxes)
$env:TEMP = "$PWD\audit_tmp"; $env:TMP = $env:TEMP; New-Item -ItemType Directory -Force $env:TEMP | Out-Null

# 2. Fast Gate
.\.venv\Scripts\python.exe -B tools\fast_gate.py --source-only

# 3. Windows Pytest Suite
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q -rs --tb=short

# 4. Frontend Unit Tests
node --preserve-symlinks-main --test tests\frontend\advisory-panel.test.mjs

# 5. Offline Benchmarks
.\.venv\Scripts\python.exe -B -m tools.benchmark_simulation --days 2
.\.venv\Scripts\python.exe -B -m tools.benchmark_forecast
.\.venv\Scripts\python.exe -B -m tools.backtest_demo
.\.venv\Scripts\python.exe -B -m tools.benchmark_s2 --repeats 1 --accepted-gap 0.10

# 6. Linux / WSL / Docker HA Suite (runs all 6 HA test modules)
python -m pytest tests/test_ha_integration.py tests/test_advisory_history.py tests/test_forecast_history.py tests/test_ha_shadow.py tests/test_ha_block_studio.py tests/test_ha_learning.py
```
