# Macierz weryfikacji wszystkich 34 widoków · EffiHavex AI `0.11.0-alpha.12`

Legenda rodzaju dowodu:
- **Core + Chrome**: przetestowano na świeżo rozpakowanym ZIP w jednorazowym HA Core `2026.12.2` z prawdziwym Recorderem i Chrome (`observer_core_trial.py`).
- **HA harness**: przetestowano w natywnym środowisku `pytest-homeassistant==2026.12.2` (`75/75`, `native-zip.json`).
- **Mock Chrome**: przetestowano w przeglądarce Chrome na mockowanych odpowiedziach WebSocket (`advisory-panel.browser.mjs`, `relationship-layout.browser.mjs`).
- **Worker PC (loopback)**: przetestowano z osobnym procesem PC na mTLS loopback (`worker-r2-compat.json`, `worker.json`, `worker-win.json`).
- **Nie sprawdzone na HAOS / N100**: żaden z widoków nie posiada jeszcze kwalifikacji długotrwałej na docelowym HAOS z Frigate ani fizycznym sprzęcie.

| # | Widok (`id`) | Funkcja | Wymagane dane | Akcja | Oczekiwany wynik | Faktyczne zachowanie | Rodzaj testu | Dowód |
|---|---|---|---|---|---|---|---|---|
| 1 | `overview` | Monitorowanie L0 | 1 licznik lub temperatura | Wybór źródła, 1/7/30 dni | Wynik, pokrycie, suma częściowa/pełna | Zgodne z Recorderem i eksportem | Core + Chrome / HA harness | `core-trial.json`, `native-zip.json` |
| 2 | `energy-flow` | Bilans AC / granica pomiaru | Licznik importu (+ opcj. gałęzie) | Oblicz bilans za wczoraj | Uzgodniony lub jawnie niepełny | Brak zmyślonych gałęzi | HA harness / Mock Chrome | `native-zip.json`, `advisory-panel.test.mjs` |
| 3 | `forecasts` | Prognoza `grid_import` + PV/baza | >=3 pełne doby importu (lub PV/load) | `Oblicz prognozę na jutro` | Niezmienny rekord SQLite, `as-issued` vs `retro` | Przetrwa restart, zero wymyślonego profilu | HA harness / Unit | `test_ha_import_forecast.py`, `test_import_forecast.py` |
| 4 | `data-quality` | Jakość danych i luki | Wybrane źródło w `observer` | `7 dni` / `30 dni` | 30 pozycji, jawne powody braków | Zgodne z `period_summary` | HA harness / Mock Chrome | `test_ha_observer_history.py`, `advisory-panel.browser.mjs` |
| 5 | `meter-intelligence` | Analiza liczników | Opcj. liczniki 3-fazowe | Odczyt diagnozy | Metryki lub brak danych | Ładuje leniwie bez błędów | Mock Chrome / Node abort | `advisory-panel.test.mjs` |
| 6 | `optimize` | Rekomendacje doradcze | Konfiguracja L1 | `Oceń teraz` | Propozycja L1 bez sterowania | Brak wywołań usług HA | HA harness / Mock Chrome | `test_ha_integration.py` |
| 7 | `strategy-studio` | Porównanie godzin (tylko taryfa) + propozycje | Aktywna taryfa (+ opcj. PV/load) | Porównaj / zapisz / przelicz / przyjmij | 7-pkt wyjaśnienie, `stale`, idempotencja | Zapis w SQLite, zero akcji live | HA harness / Unit | `test_ha_proposals.py`, `test_flexible_plan.py` |
| 8 | `tariffs` | Profile taryf ręcznych i z encji | Waluta + stawki | Podgląd i zapis | Rewizja + harmonogram 24h | Chroni przed przyszłą ceną z encji | HA harness / Mock Chrome | `test_ha_proposals.py`, `test_ha_integration.py` |
| 9 | `battery-health` | Stan akumulatora | Opcj. telemetria BMS | Odczyt widoku | SOH/EFC lub brak danych | Ładuje leniwie, bezpieczny abort | Node abort / Unit | `advisory-panel.test.mjs` |
| 10 | `thermal-intelligence` | Analiza cieplna | Opcj. czujniki temp. | Odczyt widoku | Krzywa lub brak danych | Ładuje leniwie, bezpieczny abort | Node abort | `advisory-panel.test.mjs` |
| 11 | `decision-history` | Historia i inspektor decyzji | Trwały `decision_journal` | Przegląd wpisów | Rozdział `proposal`/`human_decision`/`worker`/`refusal` | Przetrwa restart, `effect_unverified` | HA harness / Mock Chrome | `test_ha_proposals.py`, `decision-inspector.js` |
| 12 | `digital-twin` | Cyfrowy bliźniak 3D (odłożony) | Opcj. GLB / rzut | Zapis/odczyt GLB | Persystencja GLB | Prace rozwojowe odłożone na prośbę właściciela | Core + Chrome / HA harness | `core-trial.json`, `test_ha_glb_store.py` |
| 13 | `ai-learning` | AI i uczenie | Model i dane | Odczyt widoku | Podgląd zmian modelu | Ładuje leniwie, bez sieci | HA harness / Node abort | `test_ha_learning.py` |
| 14 | `model-selection` | Wybór modelu | Model i dane | Przełączenie | Podgląd przed zmianą | Ładuje leniwie, bez sieci | HA harness / Node abort | `test_ha_learning.py` |
| 15 | `model-benchmark` | Ocena modeli | Model i dane | Benchmark | Wynik z metrykami | Ładuje leniwie, bez sieci | HA harness / Node abort | `test_ha_learning.py` |
| 16 | `device-signatures` | Profile poboru urządzeń | Opcj. czujnik mocy | Konfiguracja | Tylko read-only | Ładuje leniwie, bez sieci | Node abort | `advisory-panel.test.mjs` |
| 17 | `predictive-maintenance` | Prognozowanie usterek | Dane urządzeń | Odczyt | Alerty / brak danych | Ładuje leniwie, bez sieci | Node abort | `advisory-panel.test.mjs` |
| 18 | `what-if` | Analiza wariantów | Scenariusze | Porównanie | Wynik symulacji | Bez wywołań live | Node abort | `advisory-panel.test.mjs` |
| 19 | `backtesting` | Testy historyczne | Historia / scenariusze | Uruchom / eksport | Wynik rekonstrukcji | Oddzielony od `as-issued` | Node abort | `advisory-panel.test.mjs` |
| 20 | `simulation-lab` | Laboratorium symulacji (ROI) | Parametry finansowe | Kalkulacja | Przepływy pieniężne | Brak akcji live | Node abort | `advisory-panel.test.mjs` |
| 21 | `block-studio` | Edytor bloków | Konfiguracja | Zapis / walidacja | Walidacja reguł | Bez wykonania na sprzęcie | HA harness / Node abort | `test_ha_block_studio.py` |
| 22 | `energy-savings-verification` | Weryfikacja oszczędności | Dane i baza | Odczyt | Status weryfikacji | Brak fałszywych oszczędności | Node abort | `advisory-panel.test.mjs` |
| 23 | `device-management` | Graf urządzeń i relacji | Rejestr / model | Powiększenie / filtry | Brak nakładania kart, 120 węzłów | 7/7 testów układu na 4 szerokościach | Mock Chrome / Node | `relationship-layout.browser.mjs` |
| 24 | `setup-wizard` | Konfigurator krok po kroku | Konto admina | Przejście kroków | Zapis przypisania | Zgodne z `observer` | HA harness / Mock Chrome | `test_ha_commissioning.py` |
| 25 | `device-compatibility` | Zgodność urządzeń | Opcj. katalog | Przegląd | Izolacja fixture'ów lab | `include_lab_fixtures: false` domyślnie | Node abort | `advisory-panel.test.mjs` |
| 26 | `safety-shadow` | Bezpieczeństwo i shadow | Tryb obserwacji | Dry-run | `L3 locked`, 0 akcji live | `physical_control_supported=false` | HA harness / Node abort | `test_ha_shadow.py` |
| 27 | `resources-compute` | Zasoby i worker PC r2/r3 | Opcj. worker mTLS | Podgląd, zgoda, próba | `probe`, 1-d, multi-day, `remote_forecast` | r2 odmawia przed wysyłką, r3 archiwizuje, trwały dziennik | Core + Chrome / Worker PC / HA harness | `core-trial.json`, `worker.json`, `worker-r2-compat.json` |
| 28 | `health-center` | Stan systemu | Diagnostyka | Odczyt | Podsumowanie mediów | Ładuje leniwie, bez sieci | Node abort | `advisory-panel.test.mjs` |
| 29 | `notification-center` | Powiadomienia | Baza SQLite v4 | Filtr / ack | Oddzielony od topologii | Ładuje leniwie, bez sieci | Node abort | `advisory-panel.test.mjs` |
| 30 | `topology-studio` | Topologia instalacji | Model budynku | Odczyt / edycja | Oddzielony od powiadomień | Ładuje leniwie, bez sieci | Node abort | `advisory-panel.test.mjs` |
| 31 | `update-manager` | Aktualizacje i backup | Status wersji | Kontrola kopii | Wersja i instrukcja wycofania | Ładuje leniwie, bez sieci | Node abort | `advisory-panel.test.mjs` |
| 32 | `export-center` | Eksport raportów | Aktywny raport L0 | Pobierz zredagowany JSON | Bez `sensor.*`, bez notatek prywatnych | Pozwala pobrać tylko allowlistę | Core + Chrome / HA harness | `core-trial.json`, `native-zip.json` |
| 33 | `diagnostics` | Diagnostyka techniczna | Konto admina | Kopiuj / eksport | Wersja, metryki API, `non_actuating: true` | Brak sekretów i tokenów | HA harness / Mock Chrome | `test_ha_integration.py` |
| 34 | `system` | Ustawienia źródeł i motywu | Konto admina | Podgląd i zapis | `Basic`/`Expert`, `PL`/`EN`, 4 motywy | Zapis wymaga podglądu | HA harness / Mock Chrome | `advisory-panel.browser.mjs` |
