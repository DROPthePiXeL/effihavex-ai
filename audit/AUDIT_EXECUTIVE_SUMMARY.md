# Podsumowanie wykonawcze audytu inżynierskiego — EffiHavex AI

**Data audytu:** 2026-12-24  
**Wersja zweryfikowana:** `0.11.0` (integracja HA i produkt), silnik `ehx_worker` `0.4.6`, API `1`, schemat przewodowy `1`, build `dev-0.11.0`, minimalna wersja Home Assistant w `hacs.json`: `2026.12.0`.  
**Gałąź i commit bazowy (HEAD):** `main` / `85ab7716c78c1c71fe04860900ba7dc16e7b9b28` (*Extend WP6 with multi-load planning, battery dispatch, replay and metered Shadow review*).  
**Zakres zmian niezatwierdzonych (mid-WP7):** W katalogu roboczym znajdują się **8 zmodyfikowanych plików śledzonych** oraz **18 plików nieśledzonych** (17 plików źródłowych/testowych WP7 + zrzut błędu kompilatora Intel Graphics Compiler `kernel.errors.txt`). Pliki te nie zostały jeszcze zatwierdzone w Git, spakowane do `dist/` ani odzwierciedlone w rejestrach statusu.  
**Charakter audytu:** Niezależny, krytyczny audyt wyłącznie do odczytu kodu produkcyjnego. Żadne pliki produkcyjne, testy ani konfiguracje nie zostały zmienione; utworzono wyłącznie raporty w katalogu `audit/`.

---

## 1. Ogólna ocena projektu

EffiHavex AI (domena `effihavex_ai`) ma **bardzo solidne fundamenty architektoniczne i bezpieczeństwa**, wyraźnie lepsze niż typowe amatorskie integracje HEMS: czysta biblioteka domenowa `ehx_core` oparta wyłącznie na bibliotece standardowej Pythona, brak bezpośredniej ścieżki sterowania fizycznym sprzętem w wersji rozwojowej (*fail-closed*), precyzyjna arytmetyka `Decimal` dla rozliczeń taryfowych, poprawne obchodzenie się z czasem lokalnym i zmianą czasu DST (`Europe/Warsaw`, dni 23- i 25-godzinne), minimizacja danych oraz mTLS w zdalnym kliencie/serwerze worker'a, a także spójny, bezpieczny pod kątem XSS interfejs oparty na tokenach *Warm Sand & Indigo*.

Jednocześnie **projekt cierpi na głęboką lukę integracyjną i niedokończone moduły domenowe**:
1. **Warstwa A (Home Assistant) jest całkowicie odłączona od warstwy B (`ehx_worker`)** — `WorkerClient` nie jest nigdzie importowany ani tworzony w runtime, a HTTP API workera nie udostępnia optymalizatorów MILP (S1/S2), modelu termicznego 1R1C ani backtestu MPC.
2. **Istotne moduły algorytmiczne mają realne, odtworzone defekty matematyczne i logiczne**: `SEASONAL_EWMA` prognozuje **2,0551 kW PV w środku nocy** po słonecznym popołudniu; `evaluate_battery` blokuje się w `STANDBY` przy każdej zmianie kierunku pracy (nawet dla **5 W** szumu); `shadow_metrics` odrzuca realne liczniki z odchyleniem **0,1%** z powodu porównania równości `Decimal` bez tolerancji; `learning.py` uniemożliwia awaryjny rollback w trybie `auto` i bezpośrednio po promocji; What-If nie modeluje arbitrażu sieciowego (0 zł oszczędności na G12), zawija przesunięcie obciążenia cyklicznie w UTC i nie ma żadnych testów; NILM czyści cały bufor 1800 próbek po jednym `unavailable`.
3. **Gotowość operacyjna dla docelowego sprzętu (Intel N100, 4 rdzenie, 12 GB RAM, Home Assistant OS) nie została zweryfikowana** — wszystkie wykonane pomiary wydajności pochodzą ze stacji roboczej Windows 11 (Intel Core i9-13980HX, 24C/32T, 34 GB RAM, klasa HC3). Kontener aplikacji HA OS uruchamia się jako `root` (UID 0), nie zawiera `scipy`/`numpy`, ogranicza architekturę do `amd64` i przy domyślnym wyłączeniu TLS binduje się na niedostępnym `127.0.0.1`.

**Wniosek główny:** Jest to zaawansowany **prototyp rozwojowy o mocnym szkielecie bezpieczeństwa i jakości kodu**, ale **nie jest jeszcze gotowy ani do samodzielnego użycia produkcyjnego, ani do komercyjnego wdrożenia**. Wymaga przede wszystkim stabilizacji (commit/synchronizacja WP7, CI, kontener), naprawy wykrytych defektów matematycznych i połączenia Tier A ↔ Tier B z realnym silnikiem optymalizacji i pogodą.

---

## 2. Najmocniejsze strony

- **Czystość architektury i separacja domenowa:** `custom_components/effihavex_ai/ehx_core/` nie zależy od Home Assistant i korzysta wyłącznie ze stdlib Pythona. Kontrakty są typowane, wersjonowane i sprawdzają jednostki oraz proweniencję danych.
- **Bezpieczeństwo operacyjne (*fail-closed*):** Fizyczne sterowanie urządzeniami jest trwale zablokowane w buildzie rozwojowym (`physical_control_supported: false`), a każda funkcja doradcza/planująca przechodzi przez walidację rewizji konfiguracji, trybu pracy i blokady `stopped`.
- **Dokładność finansowa i czasowa (kalendarz taryfowy):** Użycie `Decimal` (z wysoką precyzją w `flexible_plan.py`), obsługa cen ujemnych, przeliczanie `PLN/MWh` ↔ `PLN/kWh`, poprawne wykrywanie przerw/powtórzeń DST w `Europe/Warsaw` (`tariff_calendar.py`).
- **Bezpieczeństwo komunikacji zdalnej:** `ehx_worker/http.py` i `worker_client.py` realizują rygorystyczne mTLS, pinowanie odcisku SHA-256 certyfikatu klienta, filtrowanie peer'a RFC1918 oraz minimalizację danych (odrzucanie pól `entity_id`, `credentials`, `coordinates`, `occupancy`).
- **Dobry fundament wizualny i bezpieczeństwa UI:** Lekki frontend natywny (`77,2 KB` gzipped dla wszystkich 8 zasobów), bezpieczne operacje DOM (`textContent`), polska i angielska lokalizacja, responsywność do 320 px, tryby jasny/ciemny/wysokiego kontrastu/HA.

---

## 3. Najważniejsze słabości i krytyczne ryzyka

Stwierdzono **28 udokumentowanych znalezisk**: **0 × P0**, **13 × P1**, **10 × P2**, **4 × P3**, **1 × P4**.

> **Uwaga o P0:** Brak aktywnych defektów P0 wynika wyłącznie z tego, że w bieżącym buildzie rozwojowym fizyczne sterowanie jest całkowicie wyłączone. Znaleziska **`EHX-AUD-001`** (rozłączenie Tier A↔B), **`EHX-AUD-009`** (kontener `root` i uszkodzona konfiguracja sieciowa/env aplikacji HA OS) oraz **`EHX-AUD-012`** (brakujące testy negatywne bramek bezpieczeństwa `EHX-S03/S05/S06/S10`) **awansują do P0**, jeśli przed ich naprawą zostanie odblokowane sterowanie fizyczne lub zdalne wdrożenie produkcyjne.

Najważniejsze problemy:
1. **Brak połączenia Tier A ↔ Tier B (`EHX-AUD-001`, P1):** `ehx_worker` jest martwą wyspą w kontekście Home Assistant; integracja nigdy nie wywołuje solverów MILP (S1/S2) ani modelu termicznego.
2. **Niezatwierdzony dryf WP7 i sprzeczne rejestry statusu (`EHX-AUD-002`, P1):** Kod zawiera aktywne widoki i kontrolery WP7, podczas gdy `MODULE_STATUS.json`, `CONTEXT.md` i `dist/0.11.0` nadal oznaczają je jako `STUB`/`panel_view_pending`.
3. **Blokada doradcy baterii i brak $\eta_{\text{chg}}$ (`EHX-AUD-003`, P1):** Przy ładowaniu baterii nawet szumem 5 W (`-0.005 kW`) i imporcie z sieci 4 kW, `evaluate_battery` zwraca `STANDBY (battery_direction_change)` zamiast polecić zatrzymanie lub rozładowanie.
4. **Nocna produkcja PV w `SEASONAL_EWMA` i słabe prognozowanie w HA (`EHX-AUD-004`, P1):** Stały addytywny bias EWMA produkuje **2,0551 kW** o północy; prognozy w HA nie wykorzystują pogody, nasłonecznienia, przedziałów ufności (P10–P90 ma **0%** pokrycia dla `seasonal` na dryfującym szeregu) ani prognozy zapotrzebowania na ciepło.
5. **Niespełnienie celu S2 MILP, stały COP i model 1R1C (`EHX-AUD-005`, P1):** Benchmark S2 przerywa się z **błędem (gap 5,39% > 1% w 11,03 s na i9-13980HX)**; pompa ciepła ma stały COP niezależny od temperatury zewnętrznej/zasilania i brak modulacji inwerterowej, a 1R1C pomija bezwładność wylewki podłogówki (potrzebny 2R2C).
6. **Zerowa tolerancja w Shadow Mode (`EHX-AUD-006`, P1):** `1.998 kWh` vs `2.000 kWh` daje `unequal_energy` i `benefit = None`.
7. **Zablokowany awaryjny rollback w Adaptive Learning (`EHX-AUD-007`, P1):** Brak możliwości natychmiastowego powrotu do poprzedniego modelu bez wygrania nowego benchmarku w trybie `challenger`.
8. **Nieprzetestowany i ułomny What-If (`EHX-AUD-008`, P1):** Zero testów; 1 brakująca godzina z 8760 unieważnia cały rok; 4 scenariusze roczne przekraczają limit 20 s (`4,64 s` CPU/scenariusz na i9); brak arbitrażu sieciowego z taryfą dynamiczną/G12; cykliczne przesuwanie obciążenia w UTC.
9. **Defekty pakowania aplikacji HA OS (`EHX-AUD-009`, P1):** Brak `USER 65532:65532` (działa jako `root`), brak `scipy`/`numpy`, tylko `amd64`, niedostępny loopback bez TLS, `os.execve` wycina `PATH`/`TZ`/`SSL_CERT_FILE`.
10. **Brak polskiego net-billingu (`EHX-AUD-010`, P1):** Brak depozytu prosumenckiego (12 mies., mnożnik `1.23`, zwrot 20%/30%, podłoga 0 przy ujemnym RCE), brak rozdzielenia opłat dystrybucyjnych/mocowych/VAT oraz brak świąt polskich (G12w/G13); ceny dynamiczne z encji są zablokowane dla przyszłych okien.
11. **Utrata stanu i zero testów NILM (`EHX-AUD-011`, P1):** Pojedynczy odczyt `unavailable`/`unknown`/ujemny/równy timestamp czyści wszystkie 1800 próbek w RAM.
12. **Luki testów bezpieczeństwa (`EHX-AUD-012`, P1)** oraz **eksponencjalny limit DFS w Strategy Studio (`EHX-AUD-013`, P1)** — już dla **3 odbiorników** DFS przekracza 30 000 węzłów (`132,91 ms`, `status="fallback"`, `optimal=False`).

---

## 4. Punktacja projektu (0–100, oparta na dowodach)

| # | Kategoria | Ocena | Krótkie uzasadnienie |
|---|---|---:|---|
| 1 | Architektura oprogramowania | **72 / 100** | Świetne rozdzielenie `ehx_core` / Tier A / Tier B, ale Tier A i Tier B nie są połączone w runtime; brak warstwy adapterów sprzętowych. |
| 2 | Jakość kodu | **74 / 100** | Czysty, typowany Python i bezpieczny JS; punkty odjęte za monolityczny `advisory-panel.js` (3611 linii), martwy `local_assistant.py` z `KeyError` i brak `ruff`/`mypy`. |
| 3 | Integracja z Home Assistant | **66 / 100** | Poprawne `ConfigFlow`, `OptionsFlow`, migracja, panel, Recorder, WS i uprawnienia admina; brak `async_remove_entry`, `repairs`, `reconfigure`, `DataUpdateCoordinator` i testów na Windows. |
| 4 | Prognozowanie | **42 / 100** | Poprawna kauzalna walidacja offline, ale brak pogody/irradiancji, brak kwantyli w HA, błąd nocny PV w `SEASONAL_EWMA` (2,0551 kW) i 0% pokrycia P10–P90 w `seasonal`. |
| 5 | Optymalizacja | **56 / 100** | Dobry S1 MILP (~1,02 s na i9), jednak S2 przekracza limit (gap 5,39% > 1%), DFS w Strategy Studio pada przy 3 odbiornikach, brak S3 i połączenia z HA. |
| 6 | Poprawność matematyczna | **68 / 100** | Bilans AC/baterii (~1e-16 kWh), DST i Decimal są bardzo dobre; obniżone przez `SEASONAL_EWMA`, brak $\eta_{\text{chg}}$ w `advisory.py`, `what_if.py` (cykliczny shift UTC, $0.9^2$) i `shadow_metrics.py` (`==`). |
| 7 | Zarządzanie baterią | **35 / 100** | Podstawowa symulacja i doradca działają, ale występuje deadlock zmiany kierunku, brak degradowania/SOH/EFC/DOD/temperatury (`EHX-205`), brak arbitrażu w What-If. |
| 8 | Inteligencja termiczna | **34 / 100** | Analityczny model 1R1C jest dokładny, ale pompa ciepła w S2 ma stały COP, jest wyłącznie ON/OFF (bez modulacji), brak 2R2C dla podłogówki i brak integracji w HA. |
| 9 | Digital Twin | **45 / 100** | Dobre równania elektryczne i 1R1C offline, ale brak modelu wielostrefowego, brak integracji live z HA, brak kalibracji na rzeczywistych danych i brak schematu 2D/3D. |
| 10 | Cyberbezpieczeństwo | **71 / 100** | Bardzo dobre mTLS, walidacja wejść, brak XSS i minimalizacja danych; obniżone przez kontener aplikacji HA OS działający jako `root` oraz brak skanowania podatności zależności w CI. |
| 11 | Bezpieczeństwo operacyjne | **78 / 100** | Fizyczne sterowanie zablokowane, fail-closed, walidacja rewizji i stop; obniżone przez 4 brakujące testy negatywne (`EHX-S03/S05/S06/S10`) i brak zapisu decyzji symulacji do SQLite. |
| 12 | Jakość testów | **62 / 100** | Wysoka jakość istniejących testów domenowych (366 PASS), ale 0 testów dla What-If, NILM i `local_assistant.py`, duże luki w CI (pominięte 5/6 suit HA, brak JS/browser w CI). |
| 13 | Wydajność | **48 / 100** *(N100: NIEZWERYFIKOWANE)* | Na i9-13980HX S1=1,02 s, S2=11,03 s (gap 5,39%), SQLite=4,61 ms/wiersz, What-If 1 rok=4,64 s; brak pomiarów na docelowym Intel N100 (4C/12GB). |
| 14 | Interfejs użytkownika | **58 / 100** | Ładne tokeny *Warm Sand & Indigo*, i18n PL/EN, WCAG AA i 320 px; jednak ~18 martwych widoków w menu, brak kreatora wdrożenia, brak wykresu przepływu energii SVG, słaby wykres prognoz i bug `PROFILE_CHOICES`. |
| 15 | Dokumentacja | **64 / 100** | Obszerna i szczegółowa, ale rozdrobniona (30+ plików), zduplikowany `module_status.json`, nieaktualne `NAVIGATION.md`/`DESIGN_SPEC.md`/`CONTEXT.md` względem WP7. |
| 16 | Łatwość utrzymania | **63 / 100** | Dobra modularność `ehx_core`, ale `advisory-panel.js` ma 3611 linii, brak lintera/typecheckera, zduplikowany rejestr statusu i niezatwierdzone zmiany WP7. |
| 17 | Kompatybilność sprzętowa | **30 / 100** *(fizyczny sprzęt: NIEZWERYFIKOWANE)* | Wyłącznie ogólne encje HA i symulacja; brak profili/adapterów Deye/Huawei/Fronius/SMA/GoodWe/Victron/Solis, brak Modbus/MQTT/ESPHome i brak danych 3-fazowych DTSU666. |
| 18 | Gotowość komercyjna | **24 / 100** | Brak licencji produktu w repo, brak kreatora instalacji, brak polskiego net-billingu, brak połączenia z optymalizatorem MILP w HA, brak walidacji na N100 i fizycznym sprzęcie. |

---

## 5. Dojrzałość projektu według etapów

| Etap | Status | Uzasadnienie |
|---|---|---|
| Prototyp rozwojowy | **OSIĄGNIĘTY (z długiem WP7)** | Rdzeń, symulacja, taryfy i panel działają i przechodzą 366 testów Windows + Fast Gate. |
| Osobista instalacja domowa (tylko monitoring/doradztwo) | **CZĘŚCIOWO / WARUNKOWO** | Możliwy ostrożny monitoring/doradztwo bez sterowania po naprawieniu `WP-FIX-01..03` i uruchomieniu suity HA na Linuxie. |
| Publiczna alfa | **NIEGOTOWE** | Wymaga zamknięcia WP7, usunięcia martwych widoków z nawigacji, poprawy błędów matematycznych, testów What-If/NILM oraz naprawy kontenera HA OS. |
| Publiczna beta | **NIEGOTOWE** | Wymaga połączenia Tier A ↔ Tier B, prognozowania z pogodą, S2 ze zmiennym COP, polskiego net-billingu, kreatora wdrożenia i pomiarów na Intel N100. |
| Produkcja | **NIEGOTOWE** | Wymaga walidacji sprzętowej (Deye/DTSU666/pompa ciepła), trwałości 24/7 na N100, `EHX-S03/S05/S06/S10`, `async_remove_entry`, pełnego CI i bezpieczeństwa kontenera. |
| Produkt komercyjny | **NIEGOTOWE** | Wymaga decyzji licencyjnej (`LICENSE`), modeli wsparcia, wieloproducentowych profili urządzeń, XAI, stabilnego upgrade'u i dokumentacji certyfikacyjnej. |

---

## 6. Najważniejsze rekomendacje (kolejność wdrożenia)

1. **`WP-FIX-01` (Natychmiast):** Uporządkowanie/commit WP7, synchronizacja obu `module_status.json` i `CONTEXT.md`, usunięcie `kernel.errors.txt`, naprawa `tools/benchmark_optimization.py:59` i `local_assistant.py:55`, domknięcie luk w CI (`.github/workflows/tests.yml`).
2. **`WP-FIX-02` (Bezpieczeństwo i poprawność):** Naprawa `evaluate_battery` (odwrócenie kierunku i $\eta_{\text{chg}}$), usunięcie nocnego biasu w `SEASONAL_EWMA`, tolerancja energetyczna w `shadow_metrics.py`, odblokowanie awaryjnego rollbacku w `learning.py`, dodanie testów `EHX-S03/S05/S06/S10` oraz logowania decyzji symulacji.
3. **`WP-FIX-03` (Bezpieczeństwo kontenera, N100, HA):** `USER 65532:65532` + `scipy`/`numpy` + `aarch64` + poprawny env/bind w aplikacji HA OS, grupowe transakcje SQLite w `OperationalStore`, podłączenie `ResourceManager.observe_pressure`, `async_remove_entry` i testy odzyskiwania uszkodzonego SQLite.
4. **`WP-FIX-04` (Testy i poprawki What-If / NILM):** Odporność bufora `SignatureController` na pojedynczy `unavailable`, pełne testy jednostkowe i HA dla What-If oraz NILM, poprawa logiki przesunięcia strefowego i braków godzinowych w What-If.
5. **`WP-FIX-05` (Serce HEMS):** Połączenie Tier A ↔ Tier B, ekspozycja S1/S2/thermal/MPC w `ehx_worker/protocol.py`, zastąpienie DFS (limit 3 odbiorników) przez branch-and-bound lub MILP, przebudowa S2 (zmienny COP, modulacja, 2R2C, lepsze ograniczenia dwell).
6. **`WP-FIX-06..08` (Produkt i UX):** Polski net-billing (RCE/RCEm, 1.23, depozyt 12 mies., święta) + prognozy pogodowe, Battery Health (`EHX-205`) + 3-fazowy licznik + warstwa adapterów urządzeń, poprawki UI (`PROFILE_CHOICES`, `signal.aborted`, kreator wdrożenia, ukrycie martwych tras, schemat 2D/3D).

---

## 7. Ograniczenia walidacji

- **Brak uruchomienia testów HA na Windows:** `.venv-ha` kończy się błędem `ModuleNotFoundError: No module named 'fcntl'` (`homeassistant/runner.py:9`) — 6 modułów testów integracyjnych HA wymaga Linux/WSL/Docker.
- **Brak `openssl` w środowisku sandbox:** 7 testów mTLS w `tests/test_remote_worker.py` zostało pominiętych.
- **Timeout przeglądarki Edge w sandboxie:** `tests/frontend/advisory-panel.browser.mjs` zakończył się `SIGTERM` po 36 s w AppContainer (błędy elewacji/updatera Edge); inspekcję wizualną oparto na istniejących zrzutach ekranu (`docs/ui/screenshots/advisory-panel-pl.png`, `dist/wp6-ui-check.png`) oraz pełnej analizie źródeł frontendu.
- **Brak sprzętu docelowego Intel N100:** Wszystkie czasy wykonania zmierzono na Intel Core i9-13980HX (Windows 11, HC3). Zachowanie na współdzielonym N100 (4C/12GB z Frigate, MQTT, ESPHome) jest **niezweryfikowane**.
- **Brak testów na fizycznym sprzęcie:** Kompatybilność z falownikiem Deye SUN-8K-SG04LP3-EU, baterią Felicity FLA48314-EU, licznikiem DTSU666 (RS485) i pompą ciepła 8 kW pozostaje **niezweryfikowana**.
- **Narzędzia `ruff` / `mypy` niedostępne:** Brak ich zarówno w `.venv`, jak i w CI.
