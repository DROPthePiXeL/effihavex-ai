# Alpha.11 · wynik weryfikacji 31 grudnia 2026

**GO-L0** obejmuje wyłącznie nadzorowaną próbę odczytu. [Start i wycofanie](../../../START_ALPHA11_PL.md) · [Karta próby](KARTA_PROBY_PL.md) · [Skróty, Git i wyniki poleceń](weryfikacja.json).

## Co potwierdzono

Bazą była działająca ścieżka Alpha.10 z odczytem History/Recorder, panelem administratora, zapisem przypisania i raportem L0. Poprzedni ZIP ma nadal SHA-256 `1a6ffda823557ee7ee9659316a4eb9f80a0fec6f993de67cce84e42eab9ec2a7`. W tej iteracji wykryto trzy problemy.

1. Przy 390 px w panelu z danymi testowymi widać było 9 z 30 dni. Nowy układ dzieli dni na rzędy odpowiednio do karty. Nie pomija dni bez danych. [Pomiary i 16 zrzutów PL/EN](../../../dist/evidence/alpha11-ui/chart-geometry.json) pochodzą z etapu poprawki UI. Bieżące archiwum sprawdzono ponownie w Core z 30 dniami.
2. Stałe współrzędne węzłów nie uwzględniały liczby urządzeń. Układ grupuje powiązane elementy w warstwy, rezerwuje przejścia dla linii, dopasowuje nazwy i przelicza rozkład po zmianie szerokości. Przetestowano do 120 węzłów i 446 relacji. Przy powiększeniu 175% wykryto i poprawiono nakładanie się wierszy tekstu. Linie mogą przecinać inne linie. Na wąskim ekranie duży graf przewija się wewnątrz panelu. Nowe rysowanie planu domu odłożono.
3. Uruchomienie procesu testowego nie potwierdzało poprawności ręcznego startu PC na Windows. W pierwszej paczce wywołanie przez `os.execve` błędnie przekazywało argumenty. Do testów należy użyć wersji **r2**. Dodatkowo sprawdzanie zależności HA nie rozpoznawało prawidłowej deklaracji z opcją `[bluetooth]`. Poprawiono odczyt deklaracji i dodano regresję dla niepełnego, zakresowego i powielonego numeru.

## Wyniki

W poleceniach `ZIP` oznacza [sprawdzoną integrację](../../../dist/staging/0.11.0-alpha.11/effihavex-ai-0.11.0-alpha.11-ha-integration.zip), SHA-256 `bc8a3488bf378208c027c33f4f155f02c6005eb40452753cc24ac860db006a90`. `PC` oznacza [worker r2](../../../dist/worker-trial/0.11.0-alpha.11/effihavex-worker-0.4.6-pc-0.11.0-alpha.11-r2.zip), SHA-256 `0bc20bdbf7e923c895a34c42b6119a7c8ebb9d2fc800acaff4ce727a5a73eca0`. Wszystkie pomiary są lokalne. Wyników z różnych warstw testów nie należy sumować.

| Polecenie i środowisko | Wynik i granice | Dowód |
| --- | --- | --- |
| Windows Python 3.12.14, `python -B -m pytest -q -rs -p no:cacheprovider --tb=short` | 639 zaliczonych, 320 podtestów, 22 pominięcia. 13 modułów wymagających HA, 7 przypadków OpenSSL i 1 test linuksowego workera sprawdzono w Linuksie. Jedyny test zewnętrzny PSE wyłączony. | [Wynik i pominięcia](weryfikacja.json) |
| WSL Ubuntu, `python3 -B -m unittest -q` z listą modułów w raporcie | 59/59 bez pominięć, w tym mTLS i osobny test workera dodatku Ingress | [Polecenie](weryfikacja.json) |
| Windows, `tools/fast_gate.py --source-only` oraz Linux `--ha-only` | Obie kontrole zaliczone. W źródłach 40 testów i 272 podtesty. W HA 15 wybranych, 15 poza filtrem, 22 ostrzeżenia. Sprawdzono YAML w Linuksie. | [Źródła](fast-gate-source.json) · [HA](fast-gate-ha.json) |
| Node 20.18.1, `node --preserve-symlinks-main --test tests/frontend/advisory-panel.test.mjs tests/frontend/relationship-layout.test.mjs` | 34/34, geometria kart i ścieżek, tłumaczenia, zasoby i logika panelu | [Raport](fast-gate-source.json) |
| Chrome 159, `tests/frontend/advisory-panel.browser.mjs` i `relationship-layout.browser.mjs`, testowe dane i WS | Panel 1440/320/390 px. Test grafu 28 prób przy 320, 390, 960 i 1440 px, 16 sprawdzeń filtrowania, zoom od 60 do 250%. Zbadano klawiaturę, wybór relacji, wyszukiwanie i blokadę wysyłania bez zgody. | [Graf](../../../dist/evidence/alpha11-ui/relationship-layout.json) · [Przebieg](weryfikacja.json) |
| WSL Linux, Python 3.14.4, Core i pytest-homeassistant 2026.12.2, `tools/observer_native_gate.py --individual` | 7 modułów osobno, następnie 71/71 w 13 modułach, 0 pominięć. Transport w testach kontraktu workera przechwycono. | [Źródła](native.json) |
| `tools/stage_observer.py --check` oraz `tools/observer_native_gate.py --archive ZIP` | Zgodność zawartości 162 plików, w tym 36 zasobów panelu. Po rozpakowaniu poza repozytorium 71/71, 0 pominięć. | [ZIP](native-zip.json) |
| `tools/observer_core_trial.py ZIP --browser-wsl` osobno bez oraz z `--worker` | Dwa tymczasowe środowiska, każde z ponownym startem. Rzeczywisty Core, lokalny Recorder, wejście testowe, prawdziwy WS i panel w Chrome z adapterem obiektu hass. 1440 PL i 390 EN. Po trzech przeładowaniach i restarcie po jednym nasłuchu. Zero wywołań usług i prób sterowania, poprawne wyładowanie. | [Przebieg obu wariantów](core-trial.json) |
| `tools/observer_worker_trial.py --mtls --serve` z PC r2, na Windows dodatkowo `--pair-wsl` | Odrzucono błędny token, brak certyfikatu, niewłaściwy zakres i brak kluczy. Windows zakończony przez TerminateProcess, Ctrl+C niesprawdzone. Linux sprawdzony z SIGTERM. | [Windows](../../../dist/worker-trial/0.11.0-alpha.11/worker-win-r2.json) · [Linux](../../../dist/worker-trial/0.11.0-alpha.11/worker-linux-r2.json) |

## Granice próby i kolejny punkt kontrolny

- Testowa seria 1000 → 1004,25 → 1009 kWh dała **9 kWh**. Sprawdzono wykres, eksport, zachowanie przypisania i odczyt zapisanego obiektu GLB. Wynik nie mówi nic o zużyciu użytkownika. Próba przeglądarkowa z Core obejmuje wskazane ścieżki. Nie weryfikuje pełnego interfejsu Supervisora ani każdej funkcji wszystkich 34 widoków.
- Opcja workera w monitorowaniu jest domyślnie wyłączona i oddzielona od mostu planowania. Po zgodzie administratora weryfikuje jeden kompletny przyrost poboru za wczoraj. Potwierdzono 9 kWh przez mTLS, zgodność z lokalnym obliczeniem, reset zgody i dwa zdarzenia w dzienniku. Nie uruchomiono automatycznego planowania ani sterowania. Porty, zapora i realna sieć domowa pozostają do weryfikacji przez właściciela.
- Projekt zawiera również oddzielny dodatek Ingress. Wersja jego kodu roboczego i starszych instrukcji może się różnić. Wydanie Alpha.11 dotyczy tylko ścieżki natywnej. Nie zmieniano wersji dodatku.
- S2 nie został ponownie zakwalifikowany. [Poprzedni wynik](../optional-s2.json) przekraczał docelową lukę 1%. Modele sprzętu, niezawodność przez 168 h z Frigate, Docker/OCI i HAOS pozostają poza weryfikacją. Sterowanie jest niedostępne.
- Kolejny krok to sprawdzenie wersji Core u właściciela, kopii, jednej doby oraz pracy bez workera. Po zgodnym porównaniu można osobno sprawdzić PC r2 przez LAN, odłączenie i obciążenie po 15 min, 1 h i 24 h. Przy innej wersji Core najpierw powtórzyć testy na tej wersji w izolacji.
