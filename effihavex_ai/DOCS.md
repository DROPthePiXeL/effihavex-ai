# EffiHavex AI — Konfiguracja Add-ona HAOS (`0.4.0-mvp.1`)

## Pierwsze uruchomienie

1. W **Źródłach** sprawdź kandydatów z Energii, etykiet i rejestru encji HA. Dodatek sprawdza metadane maksymalnie 128 dodatkowych czujników, najpierw liczników energii. Ich historię pobiera po przypisaniu. Aplikacja używa metadanych statystyki. Przelicza Wh na kWh przed obliczaniem różnic. Nieznana jednostka, sprzeczne role i duplikat wykluczają kandydata.
2. Przy jednym liczniku wystarczy automatyczne wykrywanie. Gdy liczników jest więcej, wskaż jeden import i ewentualnie inny licznik eksportu. Zapisz wybór lokalnie. Dodatek nie łączy niezależnych przyłączy ani nie oblicza zużycia całego domu z samego importu.
3. W **Kosztach** sprawdź walutę, plan, stawki za kWh oraz opłatę miesięczną. Potwierdź kwoty odpowiednie dla wybranego punktu. Wartości z opcji dodatku jedynie wypełniają formularz. Stawki mogą mieć do 6 miejsc po przecinku.
4. W **Mój dom** nadaj nazwę, dodaj pokoje i przypisz liczniki. Najpierw dodaj przypisanie, potem przejdź do podsumowania i zapisz profil. Możesz powiązać do 64 pomiarów i 32 pokoje. Wyczyszczenie profilu zachowuje taryfę oraz wybór licznika sieciowego.
5. Otwórz **Przegląd** i wybierz okres oraz przepływ. Sprawdź czas ostatniego pomiaru, pokrycie i wykres. Jeśli po restarcie lub błędzie widzisz historyczne dane, użyj „Odśwież”. Zmiana licznika, profilu lub cen unieważnia zależne wyniki.

## Ceny i porównanie taryf

1. W **Kosztach i taryfach** wybierz profil i walutę. Profil stały i G11 mają jedną cenę poboru. G12 i G12w mają dwie stawki. Model stosuje niższą strefę od 22.00 do 6.00 oraz od 13.00 do 15.00, a w G12w także przez weekendy i polskie święta. Porównaj te godziny z umową. Harmonogramu nie można jeszcze zmienić.
2. Przy każdej stawce wybierz **Ręcznie** lub **Encja HA**. Można mieszać oba źródła. Przy liczniku eksportu pojawi się osobna cena oddawanej energii. Wpisz opłatę stałą za miesiąc. Dla porównywalności uwzględnij te same składniki ceny w każdym profilu.
3. Dla encji użyj liczby z jednostką zgodną z wybraną walutą, np. `PLN/kWh`, `zł/kWh`, `gr/kWh` lub `PLN/MWh`. Opłata może pochodzić np. z `input_number` w PLN lub czujnika w `PLN/mies.`. Uwzględniamy `sensor`, `number` i `input_number`. Brak odczytu, błędna jednostka lub odczyt czujnika sprzed co najmniej 24 h blokuje daną wycenę. Dla stałych wartości w pomocnikach czas ostatniej zmiany nie wyznacza ważności.
4. Pierwszy zapisany profil zostaje aktywny. Zapisz drugi i kolejne w tej samej walucie. Pozostaw zmianę aktywnego profilu odznaczoną, aby dodać wariant tylko do porównania. Aktywny profil obsługuje rachunek, kalkulator i wskazówki. Zmiana dotyczy tylko dodatku.
5. Otwórz **Porównanie taryf**. Dodatek stosuje dzisiejsze ceny poszczególnych stref do godzin poprzedniego pełnego miesiąca. Do kosztu poboru dodaje opłatę stałą i jeden raz odejmuje wycenę zmierzonego eksportu. Każdy profil korzysta z tych samych pomiarów. Przy lukach lub niepełnej konfiguracji program nie wskazuje zwycięzcy. Profil niezapisany nie uczestniczy w rankingu. To symulacja bez historii cen dynamicznych.

Dodatek przelicza porównanie przy odświeżeniu i po zmianie miesiąca pokazuje kolejny okres. Informacja pojawia się w Przeglądzie. W archiwum zobaczysz do 12 wcześniejszych miesięcy z pierwszym kompletnym porównaniem zapisanym w danym miesiącu. Późniejsze zmiany stawek i profili zmieniają bieżącą symulację. Zamrożony raport zachowuje pierwotny zestaw profili.

## Bilans, pogoda i wskazówki

- W **Mój dom → Podsumowanie** potwierdź zakres pomiarów tylko wtedy, gdy obejmują całą instalację po stronie AC. Pomiar domu powinien wyłączać ładowanie magazynu. Po zmianie licznika sprawdź to ponownie.
- **Bilans i wskazówki** sprawdza każdą godzinę poprzedniej doby. Porównuje import, produkcję PV i rozładowanie z eksportem, zużyciem domu i ładowaniem. Wymaga liczników obu kierunków sieci, osobnego licznika domu oraz odpowiednich pomiarów urządzeń występujących w instalacji. Przy magazynie pokazuje zakres bezpośredniej autokonsumpcji, jeśli źródła energii nie można rozstrzygnąć.
- Odchylenia z ostatnich 24 godzin są liczone względem mediany tej samej godziny i dnia tygodnia z maksymalnie siedmiu tygodni. Potrzebne są co najmniej trzy pomiary porównawcze. Wskazówki dotyczą sprawdzenia nietypowych godzin i możliwej zmiany pory poboru. Nie wysyłają poleceń do urządzeń.
- W **Prognozach i trafności** wybierz encję `weather.*`. Dodatek wyświetli pogodę i dostępną prognozę godzinową lub dzienną z HA. Pogoda pomaga interpretować wyniki. Prognozy PV i zapotrzebowania opierają się na historii osobnych liczników z ostatnich 28 dni. Uzupełnienia nocne są oznaczane. Bez kompletu godzin nie powstaje suma dobowa.
- W trybie HA dodatek odczytuje listę stanów do wyszukania cen i pogody. Nie utrwala pełnej listy. Po wyborze źródła pogody pobiera pierwszą prognozę przez [interfejs WebSocket HA](https://github.com/home-assistant/core/blob/dev/homeassistant/components/weather/websocket_api.py) i zamyka połączenie.

### Co sprawdzić w wersji 0.4.0-mvp.1

- Porównaj „Wczoraj” z tym samym licznikiem i dobą w Energii HA. „7 dni” oznacza siedem poprzednich pełnych dni. „Dzisiaj” i „Ten miesiąc” kończą się na ostatniej zamkniętej godzinie. Pomiar w kWh dotyczy okresu. Kreskowane słupki wskazują luki. Niekompletna suma pozostaje pusta.
- Wybierz godzinę na wykresie, aby sprawdzić wartość i dostępne ceny. Koszt zmienny dotyczy poboru z sieci i uwzględnia wyceniony eksport, jeśli został wybrany. Opłata stała wchodzi do szacunku całego miesiąca.
- Licznik zużycia całego domu musi mierzyć tę wielkość bezpośrednio. Przy kilku pomiarach PV wskaż w profilu jeden licznik do wyświetlenia. Dodatek prezentuje ładowanie i rozładowanie osobno. Podliczników z Energii HA i własnych przypisań nie sumujemy.
- W **Kosztach i taryfach** podaj energię cyklu i czas pracy. Gdy dostępna jest pełna jutrzejsza prognoza z cenami, kalkulator porówna starty przy równomiernym poborze z sieci. To symulacja bez sterowania i bez wpływu na rachunek.
- W **Ustawieniach** możesz zmienić motyw oraz włączyć tryb ekspercki z diagnostyką i topologią. Te dwie preferencje są lokalne dla przeglądarki. Język i profil domu przechowuje dodatek.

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
