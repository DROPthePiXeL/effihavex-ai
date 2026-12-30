# EffiHavex AI · Alpha.10 · 26.12.2026

**GO-L0** tylko do nadzorowanej próby odczytu. [Start i wycofanie](START_HAOS_PL.md) · [Niezależna weryfikacja](docs/haos/OCENA_PL.md) · [Wyniki ZIP](docs/haos/native-zip.json). Stan historyczny projektu opisano poniżej. Najnowszy brief to `EffiHavex_Codex_HAOS.md`.

- **Phase:** Native read-only observer verified locally on Core 2026.12.2, awaiting owner HAOS trial. Not production-ready.
- **Target platform:** Universal, modular, local-first Home Assistant intelligent home management platform (Intel N100-class edge target, zero mandatory cloud AI).
- **Visual design system:** Warm Sand & Indigo (`#121A33`, `#1E2E5C`, `#FBF8F3`, `#F5EEE2`, `#E5DDD0`, `#D97706`, `#0D9488`, `#15803D`, `#E11D48`), Basic & Expert modes, Light & Dark themes.
- **Core architecture:** Canonical Home Model (`draft -> validate -> approve -> publish -> rollback`) + centralized Safety & Control Gateway + Unified Capability Model + off-event-loop compute for heavy workloads.

## Authoritative Document Map
- `docs/MASTER_SPECIFICATION.md` — Product vision, module scope, global invariants
- `docs/SYSTEM_ARCHITECTURE.md` — Integration boundaries, companion worker, gateway
- `docs/DATA_MODEL.md` — Canonical Home Model schema & typed resource ports
- `docs/UI_DESIGN_SYSTEM.md` — Tokens, navigation hierarchy, component rules
- `docs/UI_MOCKUP_MANIFEST.json` — Verified graphical mockup assets & known issues
- `docs/MODULE_DEPENDENCIES.md` — Inter-module dependency graph
- `docs/IMPLEMENTATION_ROADMAP.md` — `P00`–`P10` packages & parallel tracks
- `docs/ACCEPTANCE_CRITERIA.md` — Package gates & financial validation fixture
- `docs/SAFETY_AND_AUTONOMY.md` — `L0`–`L4` permissions & Safety Gateway
- `docs/TEST_AND_QUALIFICATION_PLAN.md` — Staged qualification & fault injection
- `docs/PERFORMANCE_BUDGET.md` — Intel N100 resource governor limits
- `docs/REPOSITORY_AUDIT.md` — Audit template & missing evidence notes
