# EffiHavex AI · integracja Alpha.12 · 31.12.2026

**GO-L0** tylko do nadzorowanej próby odczytu. [Start i wycofanie](START_ALPHA12_PL.md) · [Karta próby](docs/haos/alpha12/KARTA_PROBY_PL.md) · [Ocena](docs/haos/alpha12/OCENA_PL.md) · [Macierz 34 widoków](docs/haos/alpha12/MACIERZ_FUNKCJI_PL.md) · [Wyniki ZIP](docs/haos/alpha12/native-zip.json) · [Osobny dodatek Ingress](effihavex_ai/DOCS.md).

- **Alpha.12 (`0.11.0-alpha.12`)** domyka ścieżkę mieszkańca z jednym narastającym licznikiem importu: historia `1/7/30` dni z jawnymi sumami częściowymi, lokalna prognoza `grid_import` na kolejną dobę (niezmienna archiwizacja `as-issued` w SQLite vs rekonstrukcja wsteczna), opcjonalny worker PC **r3** (statystyka wielodniowa zgodna też z r2 oraz wersjonowana `remote_import_forecast` z odmową przed wysyłką dla starszego r2), porównanie godzin pracy wyłącznie na podstawie taryfy (`grid_import_only`, bez PV/obciążenia bazowego) oraz własne propozycje użytkownika z trwałym dziennikiem decyzji w SQLite.
- **Nie zmieniano** edytora 2D/3D (odłożony na prośbę właściciela) ani archiwów `0.11.0-alpha.11`.
- **Osobny produkt**: dodatek HAOS z Ingress (`effihavex_ai/`, `0.5.0-mvp.1`) zachowuje własne wersjonowanie; zsynchronizowano wspólny rdzeń `vendor/ehx_core/` (65 modułów, `sync_addon_core.py --check` OK).

- **Phase:** Native read-only observer & single-meter advisory planning foundation verified locally on Core `2026.12.2`, awaiting owner HAOS trial. Not production-ready.
- **Target platform:** Universal, modular, local-first Home Assistant intelligent home management platform (Intel N100-class edge target, zero mandatory cloud AI).
- **Visual design system:** Warm Sand & Indigo (`#121A33`, `#1E2E5C`, `#FBF8F3`, `#F5EEE2`, `#E5DDD0`, `#D97706`, `#0D9488`, `#15803D`, `#E11D48`), Basic & Expert modes, Light & Dark themes.
- **Core architecture:** Canonical Home Model (`draft -> validate -> approve -> publish -> rollback`) + centralized Safety & Control Gateway (`physical_control_supported = false`) + stdlib-only `ehx_core` + optional private mTLS worker.

## Authoritative Document Map
- `START_ALPHA12_PL.md` — Alpha.12 installation, rollback, PC worker r3 & owner checklist
- `docs/haos/alpha12/OCENA_PL.md` — Engineering verdict (`GO-L0`) & separate area statuses
- `docs/haos/alpha12/MACIERZ_FUNKCJI_PL.md` — 34-view verification matrix
- `MODULE_STATUS.json` & `REQUIREMENTS_TRACEABILITY.json` — Live module/requirement evidence
- `docs/SYSTEM_ARCHITECTURE.md`, `docs/DATA_MODEL.md`, `docs/SAFETY_AND_AUTONOMY.md`, `docs/PERFORMANCE_BUDGET.md`
