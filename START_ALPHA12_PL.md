# EffiHavex AI · Alpha.12 (`0.11.0-alpha.12`) — Instrukcja uruchomienia i wycofania

**Werdykt: `GO-L0`** wyłącznie dla nadzorowanej próby odczytu (`L0`, `physical_control_supported = false`) na zgodnym Home Assistant Core.

## 1. Paczki i integralność

| Artefakt | Ścieżka | Rozmiar / pliki | SHA-256 |
| --- | --- | --- | --- |
| Integracja natywna HA | `dist/staging/0.11.0-alpha.12/effihavex-ai-0.11.0-alpha.12-ha-integration.zip` | `638 283 B` / `169` plików (`38` zasobów panelu) | `3d830eab5b0c3db08c1f0b9dd7b633ab3c638b5823fc36e9208d4fda71d8092e` |
| Opcjonalny worker PC r3 | `dist/worker-trial/0.11.0-alpha.12/effihavex-worker-0.4.6-pc-0.11.0-alpha.12-r3.zip` | `87` plików | `22635e10f7128ab19668ddaa9d6592fb6355bba21345998ce3da2b0274a304bf` |

Poprzednie archiwa Alpha.11 pozostają nienaruszone:
- Integracja Alpha.11: `bc8a3488bf378208c027c33f4f155f02c6005eb40452753cc24ac860db006a90`
- Worker PC r2: `0bc20bdbf7e923c895a34c42b6119a7c8ebb9d2fc800acaff4ce727a5a73eca0`

Dodatek HAOS z Ingress (`effihavex_ai/`, `0.5.0-mvp.1`) jest **osobnym produktem** i nie jest pakowany do ZIP integracji.

## 2. Zweryfikowana wersja Core i wymagania

- Zweryfikowana wersja Home Assistant Core: **`2026.12.2`** (Python `3.14.4`, Linux, izolowany harness i jednorazowy Core z Recorder + Chrome).
- Testy bez HA przeprowadzono również na Windows (Python `3.12.14`, Node `20.18.1`, Chrome).
- **Nie testowano**: fizycznego HAOS właściciela, docelowego N100 z Frigate w pętli 168 h, połączeń LAN poza adresem zwrotnym ani sprzętu fizycznego.

## 3. Instalacja czysta i aktualizacja (bez usuwania wpisu)

1. **Kopia zapasowa poza hostem**: przed zmianą wykonaj kopię konfiguracji HA (w tym `.storage/effihavex_ai-*.sqlite3*` i obecnego katalogu `custom_components/effihavex_ai/`).
2. **Rozpakowanie**: rozpakuj archiwum `effihavex-ai-0.11.0-alpha.12-ha-integration.zip` do katalogu konfiguracji HA, tak aby końcowa ścieżka pliku manifestu była dokładnie:
   `config/custom_components/effihavex_ai/manifest.json`
3. **Aktualizacja istniejącej instalacji Alpha.11**: zastąp pliki w `custom_components/effihavex_ai/` **bez usuwania wpisu integracji** w HA — dzięki temu zachowane zostaną zatwierdzone powiązania liczników, taryfy oraz lokalna baza SQLite.
4. **Restart Home Assistant**: uruchom ponownie HA Core.
5. **Potwierdzenie wersji i pamięć podręczna przeglądarki**: po otwarciu panelu bocznego EffiHavex wykonaj twarde odświeżenie (`Ctrl+F5` / `Cmd+Shift+R`) i w sekcji **Gotowość i diagnostyka** potwierdź wersję `0.11.0-alpha.12` oraz `Core 2026.12.2`.

## 4. Co nowego w Alpha.12 (ścieżka dla domu z jednym licznikiem)

1. **Historia 1 / 7 / 30 dni (`Monitorowanie`)**: nowy przycisk `7 dni` oraz jawny baner sumy częściowej (`Suma częściowa (8/30 dni)...`), który nigdy nie udaje pełnego miesiąca przy brakach. Spójność wykres ↔ szczegóły ↔ eksport `effihavex-l0.json`.
2. **Prognoza poboru z sieci (`Prognozy`)**: lokalny, odtwarzalny model na kolejną pełną dobę (`grid_import`, `kWh`) wyłącznie dla pojedynczego licznika poboru (nie udaje zużycia całego domu). Archiwizacja niezmienialnych prognoz (`as-issued`) w lokalnym SQLite, osobna rekonstrukcja wsteczna (`retrospective`), porównanie na identycznych dniach z bazą (`Ostatnia pełna doba`, `Ten sam dzień tygodnia`), ochrona przed dzieleniem przez zero w WAPE oraz blokada profilu godzinowego przy braku danych godzinowych.
3. **Porównanie godzin pracy tylko wg taryfy (`Edytor strategii`)**: działa bez PV i obciążenia bazowego! Jawne założenie `pobór z sieci (bez opłaty stałej)`, wykrywanie remisu przy stałej stawce, obsługa okien przez północ oraz wykluczanie niekompletnych/niezweryfikowanych okien cenowych.
4. **Własne propozycje i trwały dziennik (`Edytor strategii` i `Historia decyzji`)**: zapis szkicu z opisem tekstowym (wyłącznie jako dane opisowe — nigdy nie wykonywany) + jawne parametry cyklu; 7-punktowe wyjaśnienie (`Co`, `Kiedy`, `Dlaczego`, `Względem czego`, `Szacowana różnica`, `Ograniczenia`, `Ważne do`); automatyczne oznaczanie nieaktualności (`stale`) po zmianie taryfy, źródła lub czasu; idempotencja podwójnego kliknięcia (`request_id`); trwały zapis decyzji w SQLite z oznaczeniem `efekt niezweryfikowany`.
5. **Opcjonalny worker PC r3 (`Zasoby i obliczenia`)**: statystyka wielodniowa (`dataset_summary`, działa także ze starszym workerem r2) oraz nowa, wersjonowana prognoza importu (`remote_import_forecast`, tylko r3; przy starszym r2 dane nie są wysyłane i pojawia się komunikat o obliczeniu lokalnym lub aktualizacji). Osobne zgody administratora i podgląd danych przed wysyłką.

## 5. Opcjonalny worker PC r3 — parowanie, zgoda i odłączenie

- Worker jest **całkowicie opcjonalny**. Wszystkie funkcje lokalne działają bez niego.
- Szczegółowe polecenia parowania mTLS (`worker_private.py pair`) i uruchamiania (`worker_private.py serve`) znajdują się w `START_PC_PL.md` wewnątrz `effihavex-worker-0.4.6-pc-0.11.0-alpha.12-r3.zip`.
- W panelu **Zasoby i obliczenia** zawsze rozróżnione są: stan konfiguracji, ostatni potwierdzony kontakt, faktyczny wykonawca (`Worker PC` vs `Lokalny Core`) oraz ostatni wynik.
- **Jakie dane zostają w Core**: nazwy encji, nazwy domowe, tokeny HA, pełna historia Recordera, prywatne notatki z propozycji użytkownika i certyfikaty.
- **Jakie dane mogą opuścić Core (tylko po jawnej, osobnej zgodzie administratora)**:
  - próba 1-dniowa: jedna liczba (`kWh` za wczoraj),
  - statystyka wielodniowa: zminimalizowana lista liczb dobowych (`kWh`) bez nazw encji,
  - prognoza zdalna r3: wyłącznie krotki `(day_offset, weekday, kWh)` + `target_weekday` + pseudonimowy `dataset_snapshot_id`.
- **Odłączenie i powrót do pracy lokalnej**: zatrzymaj proces PC (`Ctrl+C`) lub wyłącz opcję workera w konfiguracji integracji HA. Lokalna obserwacja, prognozy lokalne i porównania taryf działają dalej bez zmian.

## 6. Zgodność schematu SQLite i bezpieczne wycofanie

- Wersja schematu SQLite pozostaje **`PRAGMA user_version = 4`**.
- Tabele Alpha.12 (`import_forecasts`, `user_proposals`, `decision_journal`) są **wyłącznie addytywne** (`CREATE TABLE IF NOT EXISTS`) i nie zmieniają istniejących tabel z Alpha.11 (`measurements`, `forecast_snapshots`, `advisory_events`, `config_versions`, `notifications`, `building_decisions`).
- Dzięki temu wycofanie do **`0.11.0-alpha.11`** jest zgodne ze schematem bazy (przy zalecanym zachowaniu kopii zapasowej sprzed aktualizacji).
- Nigdy nie uruchamiaj starszego kodu na bazie z wyższym `user_version` niż 4 (test `test_newer_schema_is_untouched_even_by_existing_store` potwierdza bezpieczną odmowę).

## 7. Lista prób kontrolnych dla właściciela

| Czynność | Oczekiwany wynik | Objaw problemu | Wynik własny | Reakcja |
| --- | --- | --- | --- | --- |
| Sprawdź wersję w panelu (`Gotowość i diagnostyka`) | `0.11.0-alpha.12` i `Core 2026.12.2` | Stara wersja `alpha.11` | | `Ctrl+F5`, sprawdź rozpakowanie |
| Kliknij `7 dni` i `Jakość · 30 dni` | Widoczne 7 / 30 pozycji oraz baner sumy (pełnej lub częściowej) | Brak sumy lub ukryte dni z brakami | | Sprawdź Recorder i logi |
| Otwórz `Prognozy` → `Oblicz prognozę na jutro` | Wynik `grid_import` w `kWh` albo komunikat o brakujących dniach (`X/3`) | Zmyślone zera lub profil godzinowy przy braku danych | | Sprawdź jakość 30 dni |
| Otwórz `Taryfy`, zapisz testowy profil i uruchom `Porównaj godziny pracy` | Koszt i różnica w walucie profilu, jawne założenie `pobór z sieci` | Ukryte założenia lub błędna waluta | | Sprawdź ważność i aktywację profilu |
| Zapisz propozycję, kliknij `Przyjmij do własnego planu`, zrestartuj HA | 1 wpis w trwałym dzienniku, zero uruchomionych urządzeń | Podwójny wpis lub utrata po restarcie | | Zapisz zredagowany raport i wstrzymaj próbę |
| Wyślij zredagowany raport L0 (`Pobierz raport L0 bez identyfikatorów`) | JSON bez `sensor.*`, bez notatek prywatnych i tokenów | Obecność prywatnych identyfikatorów | | **Nie udostępniaj**, zgłoś problem |

**Warunki przerwania próby**: nieoczekiwane wywołanie usługi sterującej HA, błędy pętli zdarzeń lub brak zgodności kwoty/energii z Recorderem. W takim wypadku kliknij **Wstrzymaj obserwację** lub wyłącz wpis integracji w HA i zgłaszaj wyłącznie zredagowany raport bez kluczy, tokenów i nazw encji.
