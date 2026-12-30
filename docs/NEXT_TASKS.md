# Kolejne prace po Alpha.10

1. Porównaj wersję Core przed próbą L0 według [instrukcji](../START_HAOS_PL.md). Inną wersję najpierw sprawdź w izolacji. Żadne zadanie nie daje dostępu do serwera właściciela.
2. Po otrzymaniu zredagowanych wyników właściciela oceń ciągłość historii, koszty zapytań i wpływ na Frigate. [Bieżące ograniczenia i dane testów](haos/OCENA_PL.md).
3. Rozszerzenie testów historycznych o kolejne archiwalne wydania prognoz, budowy OCI i S2 prowadź niezależnie od L0. Testy Linux są odblokowane.

## Archiwum kolejki Alpha.9

Handoff: [AI_HANDOFF.md](../AI_HANDOFF.md) | Checkpoint: [P01_P10_CHECKPOINT.json](P01_P10_CHECKPOINT.json) | Roadmap: [../MODULE_STATUS.json](../MODULE_STATUS.json) | Visual Matrix: [ui/VISUAL_TRACEABILITY_MATRIX.json](ui/VISUAL_TRACEABILITY_MATRIX.json).

## Completed in Alpha.9 (`0.11.0-alpha.9` — Honest Partial Milestone)
- Separated `notification-center` (SQLite v4 `notifications` table + `ehx_core/notifications.py` + `notification-center.js`) from `topology-studio` (`34/34` views synced).
- Upgraded `backtesting.js` (interactive period/strategy/scenario, Run/Cancel, confidence ribbon, strategy comparison, JSON export) and `system-versions.js` (installed metadata, compatibility checks, DB backup/integrity check, confirmation-guarded lifecycle, rollback guide).
- Replaced box-only 3D renderer with zero-`fetch`, zero-CDN WebGL2/WebGL1 PBR triangle-mesh engine (`twin-glb-loader.js`, `twin-geometry-mesh.js`, `twin-3d-engine.js`) with real GLB 2.0 binary meshes/materials/textures, ear-clipped concave polygons, door/window cutouts, roof, ortho/perspective, section cut, transparent walls, Möller–Trumbore raycast picking, 13 overlays, concave 2D fallback, and full 2D `floor-plan-studio.js`.
- Added `data-quality-panel.js`, `decision-inspector.js`, `renderConfidenceRibbonSvg`, `renderThreePhaseSvg`, `renderInteractiveGraphSvg`, `generate_pareto_frontier`, `learn_cross_domain_relationships`, and `tests/test_alpha9_suite.py` (13 universal fixtures).
- Built `dist/staging/0.11.0-alpha.9/` and `EffiHavex_AI_Alpha9_Review_Package.zip` (`53` screenshots, `36` references, `39` comparisons, `73.7/100`, `0` critical, `25` major).

## Next Executable Tasks
1. **Linux HA CI Harness**: With owner approval, run `sudo apt update && sudo apt install -y python3-venv python3-pip` in WSL2 Ubuntu, install `requirements-ha.txt`, and run all 6 skipped `test_ha_*.py` suites.
2. **Docker Worker Builds**: Start Docker Desktop and build/smoke-test `amd64` & `aarch64` worker OCI images.
3. **S2 MILP Solver**: Close `4.78%–4.87% → ≤1.0%` gap on the unweakened 192-interval benchmark.
4. **GLB Persistence & Live Recorder Wiring**: Persist uploaded GLB assets in HA storage; wire real Recorder series into `backtesting.js`, `data-quality-panel.js`, `decision-inspector.js`, and `export-center.js` Sankey.
5. **Visual Parity Toward 90/100**: Wire `renderConfidenceRibbonSvg` into `forecasts.js`, polish minor `Salon (L)` corner label touch and GLB toolbar fold placement, split consolidated views where justified.
6. **Target Hardware Qualification**: Deploy `0.11.0-alpha.9` on an isolated staging HA OS host and run 168-hour Intel N100 soak via `tools/n100_soak_monitor.py`.
