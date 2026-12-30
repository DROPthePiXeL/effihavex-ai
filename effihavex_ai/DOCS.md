# EffiHavex AI — Konfiguracja Add-ona HAOS (`0.2.0-mvp.2`)

## Pierwsze uruchomienie

1. W **Źródłach** sprawdź kandydatów z Energii i etykiet HA. Aplikacja używa metadanych statystyki. Przelicza Wh na kWh przed obliczaniem różnic. Nieznana jednostka, sprzeczne role i duplikat wykluczają kandydata.
2. Przy jednym liczniku wystarczy automatyczne wykrywanie. Gdy liczników jest więcej, wskaż jeden import i ewentualnie inny licznik eksportu. Zapisz wybór lokalnie. Dodatek nie łączy niezależnych przyłączy ani nie oblicza zużycia całego domu z samego importu.
3. W **Kosztach** sprawdź walutę, plan, stawki za kWh oraz opłatę miesięczną. Potwierdź kwoty odpowiednie dla wybranego punktu. Wartości z opcji dodatku jedynie wypełniają formularz. Stawki mogą mieć do 6 miejsc po przecinku.
4. **Przegląd** pokazuje ostatni udany odczyt i czas pomiaru. Jeśli po restarcie lub błędzie widzisz dane historyczne, użyj „Odśwież”. Wycofaj wybór w Źródłach lub usuń potwierdzenie w Kosztach. Zmiana licznika lub cen unieważnia poprzedni wynik, zachowując ustawiony język.

### Skąd wynik

- Prognoza dotyczy poboru z sieci. Wymaga 7 pełnych lokalnych dób z ostatnich 28 oraz aktualnych danych. Przerwa co najmniej 24 h zatrzymuje prognozę. Pasma P10–P90 opisują godziny. Nie ma skalibrowanego przedziału dobowego.
- Szacunek miesiąca uwzględnia zamknięte godziny do bieżącej pełnej godziny UTC, także dzisiejsze. Luki w pomiarach blokują sumę. W przyszłości powtarzany jest profil importu z jutra według godziny lokalnej. Dostępny eksport obniża koszt raz, tylko za zamknięte godziny. Opłata stała jest doliczana raz. Korekta zaokrąglenia uzgadnia wyświetlane składniki z wynikiem zaokrąglonym na końcu.
- **Prognozy i trafność** rozdzielają symulację historyczną i wydane prognozy. Symulacja korzysta z 56 dni, w tym 14 dni rozgrzewki. Odcina dane o 12.00 lokalnie w dniu poprzedzającym cel. Model i punkt odniesienia używają tych samych godzin. Uwzględniane są pełne czterogodzinne bloki zegarowe i pełne doby lokalne (23, 24 lub 25 godzin). Przy zerowej sumie pomiarów procentowy błąd jest niedostępny.
- SQLite v4 zachowuje pierwszą zapisaną kompletną prognozę z aktualnych danych wydaną w poprzedniej dobie lokalnej dla danego dnia, trybu i wersji modelu. Odświeżenie jej nie zastępuje. Do oceny wchodzą tylko pełne zakończone doby ze zgodnym źródłem i konfiguracją. Limit 120 prognoz na tryb jest niezależny od 500 wpisów diagnostycznych. Starsze wpisy v3 nie stanowią dowodu wydania prognozy.
- L0 pozostaje zablokowane dla sterowania niezależnie od wskaźników gotowości. Licznik odmów zapisuje wyłącznie sumę. DEMO i odczyt HA mają oddzielne wybory, wyniki i oceny.

### Wycofanie

Przed pierwszym uruchomieniem zachowaj kopię danych zatrzymanego dodatku, w tym SQLite wraz z ewentualnymi plikami WAL. Migracja z v3 jest automatyczna. Aby wrócić do wcześniejszego kodu, przywróć razem jego wersję i kopię danych sprzed migracji. Starszy kod nie obsłuży bazy v4.

## Opcje (`options.json`)

| Opcja | Domyślnie | Zakres / Opis |
| --- | --- | --- |
| `operating_mode` | `L0_read_only` | Zablokowane na tryb tylko do odczytu (brak sterowania). |
| `language` | `pl` | Domyślny język interfejsu (`pl` \| `en`); może zostać nadpisany w widoku Ustawienia (SQLite). |
| `compute_threads` | `1` | `1–2` — limit wątków obliczeniowych (zalecane `1` dla Intel N100 + Frigate). |
| `forecast_interval_minutes` | `30` | `15–60` — interwał automatycznego odświeżania prognozy. |
| `tariff_currency` | brak | Trzyliterowy kod waluty ISO-4217. |
| `tariff_plan` | `flat` | Plan taryfowy (`flat` \| `G11` \| `G12` \| `G12w`). |
| `flat_import_rate` | brak | Stawka poboru za 1 kWh (jednolita dla `flat`/`G11` lub szczytowa dla `G12`/`G12w`). |
| `off_peak_import_rate` | brak | Stawka pozaszczytowa za 1 kWh (używana dla `G12`/`G12w`). |
| `flat_export_rate` | brak | Stawka/kredyt za 1 kWh eksportu. |
| `monthly_fixed_charge` | brak | Stała opłata miesięczna. |
| `median_blend_weight` | `0.625` | Waga mediany w lokalnym estymatorze (`0–1`). |
| `duplicate_diff_threshold_pct` | `1.5` | Próg różnicy profili dla wykrywania duplikatów liczników (`%`). |
| `latitude_deg`, `longitude_deg` | z HA | Współrzędne geograficzne do klasyfikacji nocnego uśpienia falownika PV (`ehx_core/solar.py`). |
| `log_level` | `INFO` | Poziom logowania (`DEBUG` \| `INFO` \| `WARNING` \| `ERROR`). |

Po aktualizacji sprawdź wcześniejsze sugestie cen i ewentualne ręcznie ustawione współrzędne. Usuń nieaktualne nadpisania lokalizacji, aby korzystać z konfiguracji HA.

## Etykiety Home Assistant

Aby jawnie oznaczyć źródła poza Panelem Energia, nadaj encjom w HA etykiety:
- `EffiHavex import`
- `EffiHavex eksport`
- `EffiHavex PV`

## Budowa obrazu Docker (samodzielny kontekst `effihavex_ai/`)

Przed budową upewnij się, że zsynchronizowany katalog `effihavex_ai/vendor/ehx_core/` odpowiada źródłu:

```bash
python -B tools/sync_addon_core.py --check
docker build -t effihavex-ai-addon effihavex_ai
```

W razie aktualizacji `custom_components/effihavex_ai/ehx_core/` uruchom `python -B tools/sync_addon_core.py`.

## Publikacja multi-arch do GHCR (CI)

Workflow `.github/workflows/addon-image.yml` sprawdza zgodność `vendor/ehx_core/`, uruchamia testy `tests/test_haos_addon_mvp.py` oraz buduje obrazy `linux/amd64` i `linux/aarch64` z kontekstu `effihavex_ai/`:
- automatycznie na tagach `addon-v*`,
- ręcznie przez `workflow_dispatch` (opcja `push_image` domyślnie `false`).
