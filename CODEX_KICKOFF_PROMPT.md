# Codex Implementation Kickoff Prompt

Inspect the EffiHavex AI repository first without rewriting existing valid E-series code or duplicating architecture docs. Read `AGENTS.md`, `CONTEXT.md`, `MODULE_STATUS.json`, and `REQUIREMENTS_TRACEABILITY.json`. Document missing files/evidence in `docs/REPOSITORY_AUDIT.md`.

Execute compatible initial packages in order:
1. **P00 (Consolidation & Repository Audit):** reconcile existing modules, preserve valid functionality, record gaps and technical debt.
2. **P01 (Canonical Home Model):** implement versioned schemas, `draft -> validate -> approve -> publish -> rollback` lifecycle, typed resource ports, and provenance/capability/autonomy separation.
3. **P04 (Shared Frontend Design System, in parallel where independent):** implement Warm Sand & Indigo tokens, Basic/Expert modes, light/dark themes, and reusable SVG/Canvas/WebGL chart/graph primitives (no static dashboard images).

Enforce all global invariants:
- No hardcoded equipment/tariffs or silent demo-data fallbacks in live mode.
- Newly discovered devices default to `L0` monitoring; all actuator commands pass through the centralized Safety & Control Gateway; simulation/backtesting/shadow modes never dispatch live commands.
- Add targeted unit/integration tests (including conservation checks and the EUR 14,500 / EUR 2,180/yr / 15-yr / 5% cash-flow validation fixture), run package regression tests, report actual test evidence, and update `MODULE_STATUS.json` and `REQUIREMENTS_TRACEABILITY.json`.
