# EffiHavex AI — HAOS Add-on `0.4.0-mvp.1` (`L0_read_only`)

Samodzielna aplikacja Home Assistant OS (Add-on + Ingress) oparta na bezstanowym, czysto-stdlibowym pakiecie `ehx_core` (64 moduły w `vendor/ehx_core/`).

[Instrukcja uruchomienia, interpretacja wyników i wycofanie](DOCS.md)

Najpierw sprawdź w Źródłach licznik poboru z sieci i ewentualny eksport. W Kosztach potwierdź własne stawki. Zapis jest lokalny. Bez potwierdzenia dostępna jest prognoza energii, jeśli historia wystarcza do jej wyznaczenia.

- **Tryb pracy** — wyłącznie `L0_read_only` (zero wywołań sterujących w Home Assistant, fail-closed `ReadOnlyViolationError`).
- **Interfejs** — osiem widoków Ingress w językach PL i EN. Przegląd pokazuje przepływy energii w pięciu okresach. Kreator „Mój dom” łączy liczniki z pomieszczeniami i urządzeniami. Kalkulator w Kosztach porównuje godziny startu. Motyw jasny lub ciemny oraz tryb podstawowy lub ekspercki są lokalne dla przeglądarki.
- **Bilans i wskazówki** — bilans wczorajszych przepływów, bezpośrednia autokonsumpcja PV lub jej zakres, odchylenia poboru i tańsze godziny na jutro.
- **Pogoda** — wybór encji HA w prognozach. Odrębne prognozy produkcji PV, zużycia domu i importu korzystają z odpowiednich liczników.
- **Ceny i porównanie** — każda stawka może pochodzić z encji HA albo z formularza. Zapisz co najmniej dwa profile, aby porównać koszty za poprzedni miesiąc.
- **Taryfy i rozliczenia** — `flat`, `G11`, `G12`, `G12w` (z polskimi świętami ustawowymi z `ehx_core.polish_market`) oraz precyzyjnym rozliczeniem `Decimal` (`ehx_core.tariffs.settle`).
- **Wykrywanie źródeł i topologia:** automatyczne z Panelu Energia HA (`energy/get_prefs`, w tym opcjonalne `battery` i `device_consumption`) oraz etykiet HA (`EffiHavex import`, `EffiHavex eksport`, `EffiHavex PV`). Wykluczanie duplikatów i klasyfikacja nocnego uśpienia PV (`ehx_core/solar.py`).
- **Budżet N100:** `python:3.12-slim`, brak ciężkich zależności ML, 1 wątek obliczeniowy domyślnie, cel RAM `< 256 MB`, SQLite WAL w `/data/effihavex_mvp.sqlite3`.
- **Mapa migracji z `0.11.0-alpha.10`:** zobacz [ALPHA10_TO_ADDON_MIGRATION_MAP.md](../docs/pilot/ALPHA10_TO_ADDON_MIGRATION_MAP.md).
