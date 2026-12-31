# EffiHavex AI · przekazanie Alpha.12 (`0.11.0-alpha.12`)

[Instrukcja próby L0](START_ALPHA12_PL.md) · [Karta próby](docs/haos/alpha12/KARTA_PROBY_PL.md) · [Ocena i granice](docs/haos/alpha12/OCENA_PL.md) · [Macierz 34 widoków](docs/haos/alpha12/MACIERZ_FUNKCJI_PL.md) · [Osobny dodatek Ingress](effihavex_ai/DOCS.md).

Canonical rules: [AGENTS.md](AGENTS.md) | Roadmap: [MODULE_STATUS.json](MODULE_STATUS.json) | Traceability: [REQUIREMENTS_TRACEABILITY.json](REQUIREMENTS_TRACEABILITY.json).

## Current State
- **Native integration staging**: **`0.11.0-alpha.12`** (`dist/staging/0.11.0-alpha.12/effihavex-ai-0.11.0-alpha.12-ha-integration.zip`, SHA-256 `3d830eab5b0c3db08c1f0b9dd7b633ab3c638b5823fc36e9208d4fda71d8092e`, `638 283 B`, `169` files, `38` panel assets).
- **Optional PC worker**: **`0.4.6-pc-0.11.0-alpha.12-r3`** (`dist/worker-trial/0.11.0-alpha.12/effihavex-worker-0.4.6-pc-0.11.0-alpha.12-r3.zip`, SHA-256 `22635e10f7128ab19668ddaa9d6592fb6355bba21345998ce3da2b0274a304bf`, `87` files). Backward-compatible with `0.4.6-pc-0.11.0-alpha.11-r2`.
- **Standalone HAOS Add-on**: `effihavex_ai/` (`0.5.0-mvp.1`) — separate product, preserved intact; `vendor/ehx_core/` synced (`65` modules, `sync_addon_core.py --check` OK, `tests/test_haos_addon_mvp.py` `13/13` PASS).
- **Safety invariants**: `physical_control_supported = false`, `hardware_qualified = false`, SQLite `PRAGMA user_version = 4` (additive `import_forecasts`, `user_proposals`, `decision_journal` tables), zero live HA actuator calls.
- **Historical archives preserved**: `0.11.0-alpha.11` (`bc8a3488...`) and worker `r2` (`0bc20bdb...`) untouched.

## Key Alpha.12 Changes
1. `observer_series.py`, `advisory_history.py`, `observer.py`, `panel/observer.js`: `days in (1, 7, 30)` with explicit `period_summary` (partial/complete/unavailable) matched across chart, details, and redacted export.
2. `ehx_core/import_forecast.py`, `import_forecast_runtime.py`, `import_forecast_ws.py`, `panel/import-forecast.js`: single-meter next-day `grid_import` forecast, immutable SQLite as-issued archival, hourly gating, zero-denominator WAPE guard, separate retrospective scoring.
3. `ehx_worker/{protocol,http,scheduler}.py`, `worker_client.py`, `worker_trial.py`, `panel/resources.js`: multi-day `dataset_summary` (r2/r3), versioned `remote_import_forecast` (r3 only, pre-send refusal on r2), separate consents, pre-send preview, race-free lock release after durable SQLite journal write.
4. `ehx_core/flexible_plan.py`, `timeline_runtime.py`, `timeline_ws.py`: `compare_tariff_only_starts` (works without PV/base-load sensors, `grid_import_only`, fixed fee excluded, flat-rate tie detection, Decimal exact arithmetic).
5. `proposals_runtime.py`, `proposals_ws.py`, `panel/cycle-proposals.js`, `panel/decision-inspector.js`: user proposals with descriptive note, 7-question explanation, staleness invalidation, idempotent human decisions (`request_id`), persistent SQLite `decision_journal`, redacted exports stripping private notes.

## Next Step (Next Session)
- Owner runs supervised L0 trial of `0.11.0-alpha.12` on Home Assistant Core `2026.12.2` and reports redacted L0 JSON + Recorder comparison (and optional LAN PC worker r3 test).
- Engineering backlog: verify S2 MILP solver gap (`~4.87%` vs `1%` strict target), Docker/OCI amd64/aarch64 builds, and Intel N100 168 h soak with Frigate.
