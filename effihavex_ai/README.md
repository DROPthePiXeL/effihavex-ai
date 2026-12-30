# EffiHavex AI — HAOS Add-on MVP (`L0_read_only`)

Samodzielna aplikacja Home Assistant OS (Add-on + Ingress) oparta na bezstanowym, czysto-stdlibowym pakiecie `ehx_core`.

- **Tryb pracy:** wyłącznie `L0_read_only` (zero wywołań sterujących w Home Assistant, fail-closed).
- **Wykrywanie źródeł:** automatyczne z Panelu Energia HA (`energy/get_prefs`) oraz etykiet HA (`EffiHavex import`, `EffiHavex eksport`, `EffiHavex PV`).
- **Ochrona przed podwójnym zliczaniem:** detekcja duplikatów profili godzinowych i klasyfikacja nocnego uśpienia PV wg geometrii słońca (`ehx_core/solar.py`).
- **Budżet N100:** `python:3.12-slim`, brak ciężkich zależności ML, 1 wątek obliczeniowy domyślnie, lekki SQLite w `/data/effihavex_mvp.sqlite3`.
