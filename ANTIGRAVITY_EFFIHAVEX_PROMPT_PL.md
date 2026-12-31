# EffiHavex AI — prompt dla Antigravity do przejęcia projektu

**Punkt odniesienia** · natywna integracja Home Assistant `0.11.0-alpha.11` i opcjonalny worker PC `0.4.6` w paczce r2.
**Proponowany etap** · Alpha.12 — historia poboru, prognozy, koszty, propozycje sterowania i ich weryfikacja.
**Język współpracy** · polski. Zachowaj nazewnictwo i język kodu zgodne z repozytorium oraz lokalizacje PL i EN.

## 1. Twoje zadanie

Przejmujesz rozwój istniejącego EffiHavex AI w otwartym repozytorium. Pracuj jak inżynier odpowiedzialny za wynik widoczny dla mieszkańca, wiarygodność danych i możliwość bezpiecznego wycofania aktualizacji. Masz samodzielnie czytać kod, modyfikować go, uruchamiać testy, poprawiać wykryte problemy, weryfikować działanie w przeglądarce i przygotować lokalne wydanie do prób. Po krótkim rozpoznaniu od razu rozpocznij implementację. Sam plan, audyt, makieta lub lista pomysłów nie kończą zadania.

Chcę programu, który czyta rzeczywiste dane z Home Assistant, wyjaśnia zużycie i koszty, przewiduje kolejne okresy i podpowiada, co konkretnie mogę zrobić. W panelu chcę wybierać źródła, zmieniać ustawienia i taryfy, określać ograniczenia urządzeń, wpisywać własne propozycje, porównywać warianty, poznawać uzasadnienia i widzieć, co faktycznie zostało wykonane. Docelowo interesuje mnie również automatyzacja. W tej sesji rozwijaj analizę i propozycje bez fizycznego sterowania.

**Najważniejszy scenariusz do dostarczenia**

Mieszkaniec ma tylko jeden narastający licznik poboru z sieci w Home Assistant. Po otwarciu panelu widzi bieżący stan, wynik za wczoraj, historię za 7 i 30 dni oraz jakość każdego wyniku. Może wybrać analizę lokalną, a po odrębnej zgodzie także zlecić obsługiwane obliczenie workerowi. Dostaje prognozę poboru na następną dobę wraz z podstawą obliczeń albo dokładne wyjaśnienie braków. Po zatwierdzeniu cen i opisaniu elastycznego cyklu może porównać koszt wybranego startu z innymi dozwolonymi godzinami. Widzi, na czym opiera się propozycja, kiedy traci ważność i czego system nie był w stanie ustalić. Po restarcie ma dostęp do zatwierdzonych ustawień i historii rozstrzygnięć. Samo otwarcie widoku nie wysyła danych do PC ani poleceń do urządzeń.

Traktuj to jako jedną ścieżkę od źródła do wyniku. Każdy etap ma wartość także wtedy, gdy kolejny wymaga dodatkowego źródła. Jeżeli funkcja już istnieje, sprawdź jej rzeczywistą drogę od interfejsu do zapisu i ponownego odczytu. Napraw lukę lub połącz istniejące elementy. Unikaj równoległych implementacji tych samych funkcji.

## 2. Granice uprawnień

- Pracuj lokalnie w bieżącym projekcie. Możesz zmieniać źródła, testy, dokumentację, narzędzia budowania i izolowane środowiska rozwojowe. Do testów twórz jednorazowe konfiguracje HA, tymczasowe bazy, lokalne procesy workera i osobne profile przeglądarki.
- **Nie łącz się z moim działającym Home Assistantem.** Nie wyszukuj hostów w LAN, nie otwieraj moich paneli HA, nie korzystaj z moich tokenów, historii ani kopii. Nie zmieniaj automatyzacji, encji, urządzeń, konfiguracji HAOS, Frigate, ustawień sieci, zapory ani retencji Recordera. Instalację, aktualizację serwera i testy sprzętu wykonuję sam.
- Nie wykonuj zdalnego wdrożenia, publikacji, push, wysyłania plików lub danych do usług zewnętrznych. Nie uruchamiaj usług systemowych. Nie instaluj zależności na HAOS. Testy integracyjne ogranicz do środowisk jednorazowych i adresu zwrotnego. Nie włączaj testów odpytywania zewnętrznych dostawców cen czy pogody.
- Zachowaj zmiany właściciela, pliki nieśledzone, historię Git, audyty i wcześniejsze paczki. Nie używaj resetu, czyszczenia drzewa, automatycznego stash, wymuszonej zmiany gałęzi ani masowego formatowania. Zostaw zmiany lokalne do przeglądu.
- Nie odczytuj sekretów z działających konfiguracji. Nie umieszczaj kluczy, tokenów, szczegółowych danych domowych, ścieżek prywatnych ani pełnych zrzutów stanu w kodzie, raporcie, logach i ZIP. Używaj jednorazowych danych testowych.
- Kontynuuj automatycznie po każdym ukończonym pakiecie. Jeśli jeden obszar jest zablokowany, wykonaj pozostałe niezależne prace. Pytaj tylko o decyzję niezbędną do dalszych działań lub wymagającą nowych uprawnień. Nie uzależniaj lokalnej implementacji od dostępu do domu.

## 3. Rozpoznaj właściwą wersję projektu

1. Zacznij od `CONTEXT.md` oraz `MODULE_STATUS.json` w katalogu głównym. Przeczytaj `AGENTS.md`, `GEMINI.md` i ewentualne instrukcje w zmienianych podkatalogach. Uwzględnij `AI_HANDOFF.md`, `REQUIREMENTS_TRACEABILITY.json` i dostępne pliki przekazania. Sprawdź daty, ponieważ część opisuje wcześniejsze etapy.
2. Przeczytaj w całości `EffiHavex_Codex_HAOS.md` jako podstawowy opis wymagań dla natywnej integracji. Następnie przeczytaj `START_ALPHA11_PL.md`, `docs/haos/alpha11/OCENA_PL.md` i `docs/haos/alpha11/KARTA_PROBY_PL.md`. Porównaj je z `docs/haos/alpha11/weryfikacja.json`, `native-zip.json` i `core-trial.json` z tego samego katalogu.
3. Sprawdź `git status --short --branch`, `git rev-parse HEAD`, zmodyfikowane i nieśledzone pliki oraz różnice w obszarze zadania. Ustal rzeczywiste wersje Pythona, Node, środowiska Linux, Core i bibliotek testowych. Nie zakładaj, że ścieżki z poprzedniej sesji są wciąż dostępne.
4. Sięgaj do dokumentacji odpowiedniej dla bieżącego zadania. Przydatne są `docs/SYSTEM_ARCHITECTURE.md`, `docs/DATA_MODEL.md`, `docs/SAFETY_AND_AUTONOMY.md`, `docs/UI_DESIGN_SYSTEM.md`, `docs/PERFORMANCE_BUDGET.md`, `docs/ACCEPTANCE_CRITERIA.md` i `docs/TEST_AND_QUALIFICATION_PLAN.md`. Nie wczytuj seryjnie wszystkich makiet i archiwalnych raportów.
5. Opracuj zwięzłe zestawienie „potwierdzone w kodzie / potwierdzone testem / brak dowodu / do naprawy”. Rozbieżności rozstrzygaj na podstawie aktywnego kodu, kontraktu i odtwarzalnego testu. W przypadku konfliktu z zasadami uprawnień zachowaj ograniczenia dostępu.

### Dwie ścieżki wdrożenia w jednym repozytorium

| Obszar | Lokalizacja | Znaczenie w tej sesji |
| --- | --- | --- |
| Integracja natywna | `custom_components/effihavex_ai/` | Główny produkt tego etapu. Panel boczny, konto HA, rejestry, Recorder, WebSocket, konfiguracja i ZIP integracji. |
| Wspólny rdzeń | `custom_components/effihavex_ai/ehx_core/` | Kanoniczna logika domenowa. Główny `ehx_core/__init__.py` udostępnia ją narzędziom. Nie twórz drugiej kopii logiki. |
| Worker PC | `ehx_worker/`, `tools/stage_worker_trial.py`, `tools/observer_worker_tls.py` | Opcjonalny proces do obliczeń. Osobna paczka i osobne uprawnienia. |
| Dodatek HAOS z Ingress | `effihavex_ai/app/`, `effihavex_ai/ui/`, `effihavex_ai/config.yaml` | Osobny produkt w tym samym repozytorium. Zachowaj jego działanie, dane i sposób instalacji. |

W chwili przekazania raport Alpha.11 odnosił się do gałęzi `feat/haos-addon-mvp` ze zmianami roboczymi. Nazwa gałęzi sama nie określa zakresu. W źródłowym manifeście integracji widniało `0.11.0`, a wersję `0.11.0-alpha.11` nadawało narzędzie pakujące. Dodatek miał `0.5.0-mvp.1` w kodzie i konfiguracji, podczas gdy część dokumentacji podawała `0.4.0-mvp.1`. Sprawdź stan aktualny. Nie próbuj ujednolicać numerów odrębnych produktów. `EffiHavex-P0.md` dotyczy dodatku. Wykorzystaj zawarte tam dobre przypadki testowe bez zmieniania celu tej sesji.

Gdy zastaniesz nowsze wydanie, porównaj je z poniższym zakresem. Kontynuuj od najnowszego działającego stanu. Nie cofaj ulepszeń i nie nadpisuj istniejącego wydania numerem Alpha.12.

## 4. Punkt odniesienia i ograniczenia dowodów

Poprzednie paczki, jeśli są dostępne lokalnie, powinny odpowiadać tym skrótom.

| Artefakt | SHA-256 |
| --- | --- |
| `dist/staging/0.11.0-alpha.11/effihavex-ai-0.11.0-alpha.11-ha-integration.zip` | `bc8a3488bf378208c027c33f4f155f02c6005eb40452753cc24ac860db006a90` |
| `dist/worker-trial/0.11.0-alpha.11/effihavex-worker-0.4.6-pc-0.11.0-alpha.11-r2.zip` | `0bc20bdbf7e923c895a34c42b6119a7c8ebb9d2fc800acaff4ce727a5a73eca0` |

Wyniki poniżej są historyczne. Porównaj je z bieżącym drzewem. Nie przypisuj ich nowemu wydaniu.

- W Alpha.11 sprawdzono 71 testów natywnych bez pominięć na wyodrębnionej paczce, Core 2026.12.2, Python 3.14.4, Linux. Testy Windows obejmowały 639 zaliczeń, 320 podtestów i 22 pominięcia. Zestaw Linux obejmował 59 testów, a Node 34. Część zakresów pokrywa się.
- W jednorazowym Core sprawdzono zapis licznika, prawdziwy mechanizm Recorder z testowymi wpisami, 30 dni, wykres, eksport, przeładowania, restart i wyładowanie. Seria 1000 → 1004,25 → 1009 kWh dała przyrost 9 kWh. Wynik potwierdzono z osobnym procesem PC na adresie zwrotnym. Zarejestrowano zero wywołań usług HA w sprawdzanej ścieżce.
- Właściciel potwierdził wcześniej działanie panelu i odczytu encji. Nie ma podstaw do uznania za zaliczone testów Alpha.11 w jego sieci, pełnego wdrożenia HAOS ani długotrwałej próby na N100.
- Poprawiono wykres 30 dni oraz układ urządzeń i połączeń. Testowano do 120 węzłów i 446 relacji. Linie przy dużym zagęszczeniu mogą się krzyżować. Zachowaj regresje. **Projektowanie rzutu domu i dalszy rozwój edytora 3D są odłożone na życzenie właściciela.**
- Worker r2 sprawdza jedną kompletną dobę importu na żądanie administratora. To dowód działania ścieżki danych. Brak dowodu skuteczności optymalizacji, prognoz wielodniowych czy autonomii. Poprzedni solver S2 uzyskał w rozgrzewce lukę około 4,87% przy celu 1%. Nie obniżaj wymagań i nie nazywaj takiego wyniku optimum.

## 5. Zasady architektury i bezpieczeństwa

- Rdzeń domenowy ma działać na bibliotece standardowej Pythona. Nie dodawaj tam zależności od HA, sieci, procesu workera, sterowników GPU ani ciężkich pakietów. Integracja odczytuje HA i waliduje uprawnienia. Worker oblicza. Panel przedstawia wyniki i zbiera decyzje użytkownika.
- W adapterze integracji transport do PC prowadź przez `worker_client.py`. Panel pozostaje natywnym ESM bez obowiązkowego procesu budowania. Używaj istniejących mechanizmów komunikacji HA. Bez bezpośrednich połączeń z workerem z przeglądarki, CDN i przesyłania tokenów do interfejsu diagnostycznego.
- Operacje na plikach, SQLite, kosztowne zapytania i obliczenia nie mogą blokować pętli zdarzeń HA. Stosuj mechanizmy executora, ograniczone kolejki, limity czasu, anulowanie, współdzielenie identycznych odczytów i unieważnianie pamięci podręcznej. Nie rozpoczynaj skanowania całej historii podczas konfiguracji.
- Zachowaj rozdzielenie pochodzenia danych (`provenance`), stanu (`state`), możliwości sprzętu (`capability`) i autonomii (`L0–L4`). Pokaż różnicę między pomiarem, ustawieniem, obliczeniem, wnioskiem, oszacowaniem i prognozą. Oddziel prawdziwe zero od braku, nieaktualności i błędu.
- Nowe urządzenia dostają L0. L0 oznacza monitoring. L1 dotyczy porad. L2–L4 obejmują wykonanie i pozostają poza zakresem. W L0 pokazuj obserwacje, wyniki analiz oraz porównania parametrów podanych przez użytkownika. Aktywne rekomendacje udostępnij wyłącznie w jawnie wybranym trybie doradczym i zgodnie z istniejącymi uprawnieniami. Nie zmieniaj trybu, poziomu ani możliwości urządzenia w tle.
- Utrzymaj `physical_control_supported = false`. Każda przyszła ścieżka wykonania podlega scentralizowanemu Safety & Control Gateway. W tym wydaniu nie twórz obejścia, przycisku fizycznego wykonania ani wywołań usług do sterowania urządzeniami. Akceptacja propozycji oznacza zapis decyzji wewnątrz EffiHavex. Symulacja, replay, shadow i testy nigdy nie wysyłają poleceń live.
- Utrzymaj lokalne działanie bez chmury, PC i dodatkowego sprzętu. Intel N100 z 12 GB RAM oraz Frigate jest scenariuszem docelowym. Wykrywaj realne możliwości hosta. Nie przedstawiaj testu stacji deweloperskiej jako kwalifikacji N100.
- Nie zakładaj z góry PV, baterii, pompy ciepła, gazu, EV, marki, taryfy, waluty, lokalizacji ani identyfikatorów encji. Brak opcjonalnego elementu nie powinien blokować niezależnej funkcji. W trybie live nigdy nie podstawiaj wartości demonstracyjnych.
- Zachowaj bilanse energii i mediów. Rozdziel pobór z sieci, zużycie domu, eksport, generację, ładowanie, rozładowanie i straty. Magazyn jest zasobnikiem. Oddziel moc elektryczną od cieplnej. Nie dodawaj licznika nadrzędnego i jego podliczników do tego samego bilansu. Nie sumuj dwóch wariantów tej samej oszczędności.

## 6. Mapa istniejących elementów

Poniższe ścieżki są względne wobec `custom_components/effihavex_ai/`, chyba że podano inaczej. Najpierw odtwórz przepływ wywołań.

| Obszar | Pliki do sprawdzenia | Czego szukać |
| --- | --- | --- |
| Cykl życia | `__init__.py`, `config_flow.py`, `runtime.py`, `const.py` | Tryb pracy, przeładowanie, źródła, zgody, inicjalizacja i zamykanie zadań. |
| Historia | `observer.py`, `ehx_core/observer_series.py`, `advisory_history.py`, `forecast_history.py` | Rejestr encji, jednostki, próbki graniczne, statystyki, pokrycie, rewizje i cache. |
| Prognozy | `forecast_runtime.py`, `forecast_ws.py`, `forecast_accuracy.py`, `ehx_core/forecast_baseline.py`, `ehx_core/forecasts.py` | Jakie wielkości są prognozowane, czas wydania, ocena i okres ważności. |
| Taryfy | `tariff_runtime.py`, `tariff_ws.py`, `ehx_core/tariff_profiles.py`, `ehx_core/tariff_rates.py`, `ehx_core/tariff_calendar.py`, `ehx_core/tariff_forecast.py` | Źródło ceny, okres obowiązywania, efektywna rewizja, kompletność kosztów. |
| Planowanie i porady | `timeline_runtime.py`, `timeline_ws.py`, `ehx_core/flexible_plan.py`, `ehx_core/load_schedule.py`, `advisory_runtime.py`, `advisory_ws.py`, `advisory_settings.py` | Ograniczenia, koszt przyrostowy, dostępność danych i istniejące decyzje użytkownika. |
| Worker | `worker_settings.py`, `worker_trial.py`, `worker_client.py`, `worker_bridge.py`, `ehx_core/compute.py`, `ehx_core/worker_wire.py` | Rozdzielenie ręcznej próby od mostu planowania, minimalizacja danych i zgodność wersji. |
| Proces PC, od katalogu głównego | `ehx_worker/http.py`, `ehx_worker/protocol.py`, `ehx_worker/forecast.py`, `ehx_worker/scheduler.py`, `ehx_worker/optimization.py` | Negocjowane zadania, zakres zdalny i lokalny, ograniczenia i anulowanie. |
| Ochrona i zapis | `safety.py`, `ehx_core/safe_control.py`, `storage.py`, `diagnostics.py`, `shadow_runtime.py` | Blokady, role, redakcja raportów, idempotencja zmian i zgodność schematu. |
| Panel | `panel/advisory-panel.js`, `panel/observer.js`, `panel/resources.js`, `panel/decision-inspector.js`, `panel/charts.js`, `panel/relationships.js`, `panel/topology-studio.js`, `panel/i18n.js`, `panel/panel.css`, `panel/tokens.css` | Faktycznie dostępne trasy, formularze i wywołania, komunikaty, przewijanie, tryby i języki. |

Istnieją trzy szczególnie ważne ograniczenia do potwierdzenia na początku.

1. `TimelineController` i `compare_starts` korzystają z pary prognoz PV oraz obciążenia bazowego. Nie podawaj im sztucznych zer, żeby odblokować dom z jednym licznikiem. Zaprojektuj jawny wariant porównania taryfowego, który wymaga tylko zatwierdzonego profilu cyklu i cen.
2. W `tariff_forecast.py` bieżący odczyt ceny bez potwierdzonego przyszłego okresu dostawy nie wystarcza do wyznaczenia jutrzejszego kosztu. Utrzymaj tę ochronę.
3. Zdalny tryb PC r2 dopuszcza `dataset_summary`. Fakt, że w kodzie istnieje `submit_baseline_forecast`, nie daje prawa do wysłania takiego zadania przez mTLS. W monitorowaniu zwykły `worker_bridge` pozostaje odłączony. Nie uruchamiaj go w tle dla wygody.

## 7. Kolejność pakietów wykonawczych

Wykonuj pakiety w kolejności wynikającej z zależności. Po każdym uruchom testy zakresowe, zapisz rzeczywiste wyniki i uaktualnij `MODULE_STATUS.json` oraz `REQUIREMENTS_TRACEABILITY.json` zgodnie z konwencją projektu. Zachowaj stare dowody. Statusy dotyczące oprogramowania, testów na HAOS i sprzętu muszą być rozróżnialne.

### A. Najpierw odtwórz działającą ścieżkę Alpha.11

- Sprawdź instalowalność bieżącej integracji, zgodność manifestu, rejestrację panelu, widoczność dla administratora, obsługę utraty uprawnień, ładowanie plików po aktualizacji i działanie bez PC.
- Odtwórz wybór źródła, zapis, zmianę nazwy, utratę encji, powrót danych, pauzę, wznowienie, przeładowanie i restart. Sprawdź wykres, eksport i sprzątanie nasłuchów. Wykonaj również wariant z samą temperaturą.
- Przejdź istniejącą próbę procesu workera i zapisz, które elementy działają naprawdę. Odróżnij test z przechwyconym transportem od testu osobnego procesu.
- Najpierw napraw błędy uniemożliwiające poprawną obserwację. Każdą naprawę poprzedź testem odtwarzającym problem, gdy jest to wykonalne.

**Warunek odbioru** — bez workera i bez dodatkowych instalacji użytkownik uzyskuje wiarygodny odczyt, rozumie braki danych i po restarcie nie traci konfiguracji.

### B. Historia i jakość danych dla jednego licznika

- Udostępnij z panelu okresy wczoraj, 7 i 30 zakończonych dób. Rozszerzenie horyzontu uzależnij od sprawdzonej retencji i kosztu zapytań. Nie pobieraj całej historii automatycznie.
- Przechowuj momenty w UTC, wyznaczaj doby i kalendarz według strefy HA. Pracuj na jednoznacznych przedziałach `[start, end)`. Obsłuż 23 i 25 godzin, powtórzoną godzinę i brakujące przedziały. Pokaż użytkownikowi zakres oraz strefę.
- Zweryfikuj klasę stanu, rolę, jednostkę i tożsamość sensora. Normalizuj Wh/kWh i W/kW dokładnie raz. Dla licznika wykorzystuj poprawne różnice stanów, dla mocy całkowanie po rzeczywistym czasie z ograniczeniem luk. Uwzględnij próbkę sprzed granicy, jeśli wymaga jej udokumentowana metoda.
- Oddziel historię surową od statystyk długoterminowych. Zapobiegaj sumowaniu nakładających się zakresów. Spadek licznika nie jest automatycznie potwierdzonym resetem. Nie przedstawiaj interpolacji jako pomiaru.
- Przy każdym wyniku udostępnij źródło, czas, pokrycie, metodę, flagi, przyczynę braku i bezpieczną czynność naprawczą. Rozróżnij pełny przyrost dobowy od dostępności rozkładu godzinowego. Nie wyprowadzaj godzin szczytu z samej sumy dobowej.
- Użytkownik może zmienić przypisanie. Unieważnij powiązane wyniki po zmianie źródła, kierunku, jednostki lub strefy. Zablokuj opóźnioną odpowiedź, jeśli pochodzi z poprzedniej konfiguracji.

**Warunek odbioru** — wykres, szczegóły i eksport opisują tę samą serię. Jeżeli wiarygodnych jest tylko 8 z 30 dni, widocznych jest 30 pozycji, 8 wyników i 22 wyraźne braki. Pokazuj opisane sumy częściowe, nigdy pozornie kompletny miesiąc.

### C. Prognoza poboru i sprawdzanie jej jakości

- Dodaj albo domknij prognozowanie **poboru z sieci** dla jednego licznika energii. Utrzymaj oddzielne cele dla produkcji PV i obciążenia bazowego. Nie wyprowadzaj zużycia całego domu z samego importu przy nieznanych pozostałych przepływach.
- Rozpocznij od prostego, odtwarzalnego modelu lokalnego. Porównaj go z naiwnym punktem odniesienia, np. ostatnią kwalifikowaną dobą i analogicznym dniem tygodnia, gdy są dostępne. Wybór metody, progu danych i minimalnego pokrycia uzasadnij testami. Nie zastępuj braków zerami, sztucznym profilem ani domyślną mocą domu.
- Prognozuj kolejną pełną dobę. Profil godzinowy pokazuj wyłącznie przy wystarczających danych godzinowych. Stosuj informacje dostępne w chwili wydania. Sprawdź, czy zmiana późniejszych obserwacji nie zmienia wcześniejszej prognozy.
- Zapisuj czas wystawienia, odcięcie danych, okres docelowy, cel, jednostkę, wersję metody, rewizje źródła i ustawień, jakość wejścia oraz pochodzenie obliczenia. Nie nadpisuj historycznej prognozy po poznaniu wyniku. Oddziel wydaną prognozę od późniejszej rekonstrukcji.
- Porównuj model z bazą na identycznych zakończonych okresach. Pokazuj liczbę porównań, MAE w kWh oraz kierunek błędu. Dla wskaźników względnych obsłuż zerowy mianownik. Nie pokazuj fikcyjnej pewności procentowej. Nie sumuj kwantyli godzinowych jako skalibrowanego przedziału dobowego.
- Zachowaj ograniczoną retencję i możliwość późniejszego rozliczenia prognoz. Jeżeli schemat danych wymaga migracji, przetestuj zachowanie starej bazy, drugie uruchomienie migracji i odmowę otwarcia nowszego, nieobsługiwanego schematu.

**Warunek odbioru** — mieszkaniec rozumie, co prognozujemy, na jaki okres, na jakiej podstawie i jak dokładne były poprzednie prognozy. Przy zbyt krótkiej historii widzi, czego brakuje.

### D. Rzeczywista analiza przez workera PC

- Zachowaj w niezmienionym zakresie ręczny test Alpha.11. Dotychczasowa zgoda na jeden przyrost nie obejmuje danych wielodniowych, prognoz, ciągłej synchronizacji ani planowania.
- Dostarcz co najmniej jedno użyteczne obliczenie wielodniowe obsługiwane przez prawdziwy proces PC. Najpierw rozważ statystyki kwalifikowanych, zamkniętych dób z jednoznaczną liczbą wykorzystanych i pominiętych dni. Jeśli istniejący kontrakt na to pozwala, wykorzystaj go z osobnym zakresem zgody. Zachowaj różnicę między szeregiem ciągłym a zbiorem obserwacji z lukami.
- Następnie przygotuj odrębną, wersjonowaną funkcję prognozy importu, o ile zależności są gotowe. Zdefiniuj dozwolone pola, jednostki, ułożenie w czasie, limity, cel, ważność, odpowiedź, weryfikację oraz negocjację możliwości. Zaktualizuj klienta, serwer, protokół, pakowanie i testy razem. Nie przesyłaj danych pod fałszywą nazwą istniejącej cechy. Nie poszerzaj starego zakresu w sposób niewidoczny dla użytkownika.
- Przed wysyłką pokaż zakres czasu, rodzaj danych, liczbę punktów i cel. Wymagaj jawnej zgody administratora dla nowej operacji. Po wykonaniu, błędzie, zmianie konfiguracji lub rezygnacji wyzeruj zgodę. Wyślij tylko minimalny zestaw, bez nazw domowych, surowych identyfikatorów encji, tokenów HA, pełnej historii czy danych rejestru.
- Zachowaj wzajemne uwierzytelnianie TLS dla PC w sieci prywatnej. Sprawdź, czy stary worker r2 nadal obsługuje dotychczasowe zadanie. Gdy nie ogłasza nowej funkcji, nie przesyłaj nowego zestawu danych. Pokaż możliwość aktualizacji lub jawnego obliczenia lokalnego.
- Obsłuż przerwane połączenie, błędny token, brak certyfikatu, niezgodną wersję, przeciążenie, timeout, anulowanie, pauzę, zmianę źródła w trakcie pracy, restart i spóźnione odpowiedzi. Nie akceptuj wyników z innego zadania, niepoprawnych liczb, zbędnych poleceń ani przeterminowanej rewizji. Worker nie otrzymuje możliwości wykonania komendy w HA.
- Pokaż oddzielnie konfigurację, ostatni potwierdzony kontakt, proces wykonujący obliczenie, czas i wynik ostatniego zadania. Nie oznaczaj lokalnego wyniku jako odpowiedzi PC. Dla prognoz używaj wektorów testowych i walidacji kontraktu, nie wymagaj zgodności różnych modeli co do jednej liczby.

**Warunek odbioru** — działają warianty bez PC, z PC r2 i z nowym workerem, jeśli powstał. Samo otwarcie widoku i zapis konfiguracji nie powodują transferu. Awaria PC pozostawia lokalną obserwację sprawną.

### E. Taryfy i porównanie kosztu cyklu

- Zachowaj profile taryf z ręcznym wpisywaniem kosztów i z pobieraniem ich z encji HA. Pozwól mieszać źródła dla różnych składników. Uwzględnij jednostkę, walutę, strefę czasową, reguły godzinowe, opłaty stałe i zmienne, zakup i sprzedaż. Nie narzucaj polskich przykładów jako domyślnych ustawień.
- Pokaż użytkownikowi efektywną stawkę, pochodzenie, czas odczytu i zakres ważności. Przed aktywacją przeprowadź podgląd i potwierdzenie. Przy braku ceny z encji nie przechodź potajemnie na starą wartość ręczną. Użytkownik ma wiedzieć, który składnik blokuje porównanie.
- Rozróżnij cenę bieżącą od cen opublikowanych na przyszłe okresy. Stawka odczytana teraz bez udokumentowanej ważności nie stanowi jutrzejszej taryfy. Pokaż luki i konflikty okresów. Odróżniaj odtworzenie historycznego kosztu od zastosowania dzisiejszych stawek do historii.
- Dodaj prostą ścieżkę użytkownika „Porównaj godziny pracy”. Formularz przyjmuje nazwę cyklu, moc i czas albo jawny profil energii, najwcześniejszy start, termin zakończenia, punkt odniesienia oraz ograniczenia użytkownika. Przyjmij ograniczenia mocy tylko wtedy, gdy są skonfigurowane i mają wystarczające dane do sprawdzenia.
- Porównuj pełne wykonalne okna o tej samej usłudze i energii. Pokazuj rozbicie ceny, czas początku i końca, walutę, alternatywy, różnicę kosztów, zastosowane założenia i przyczyny wykluczenia. Przy stałej stawce i równym koszcie powiedz, że przesunięcie nie przynosi korzyści taryfowej.
- Porównanie wyłącznie taryfowe może bazować na założeniu zakupu całej energii cyklu z sieci. Nazwij to wprost. Dla istniejącego planisty z prognozą PV i obciążenia uwzględniaj oddzielnie koszt przyrostowy i ewentualny utracony przychód z eksportu, o ile dane na to pozwalają. Nie licz całej opłaty abonamentowej przy każdym cyklu.
- Używaj dokładnej arytmetyki pieniężnej. Rozdziel przewidywaną różnicę kosztów od potwierdzonego efektu. W przypadku nieznanego kosztu bazowego nie publikuj kwoty oszczędności.

**Warunek odbioru** — testowy cykl 2 kW przez 2 godziny zużywa 4 kWh. Przy stawkach 1,00 i 0,50 jednostki waluty/kWh obowiązujących przez całe porównywane okna daje koszty 4,00 i 2,00, z różnicą 2,00. To wyłącznie przykład testowy. Przy braku niezbędnej ceny wyklucz niepełne okno, zachowując poprawne odczyty energii.

### F. Propozycje użytkownika, wyjaśnienia i dziennik

- Wykorzystaj istniejące widoki konfiguracji, optymalizacji, inspektora decyzji oraz historii. Dodaj możliwość zapisania własnego pomysłu, np. „Chcę zakończyć wybrany cykl do 7 rano i uniknąć drogich godzin”. Udostępnij pole tekstowe na opis oraz jawne pola parametrów potrzebnych do obliczeń. Tekst traktuj jako opis. Nie wykonuj wprowadzonego kodu ani automatycznie wygenerowanych poleceń.
- W trybie doradczym każda propozycja ma odpowiadać na pytania „co”, „kiedy”, „dlaczego”, „względem czego”, „ile może to dać”, „jakie są ograniczenia” i „do kiedy wynik jest ważny”. Pokaż też sensowną możliwość pozostawienia obecnego planu bez zmian.
- Pozwól zapisać szkic, przeliczyć propozycję, oznaczyć ją jako przyjętą do własnego planu, odrzucić z opcjonalnym powodem lub odłożyć. Po zmianie danych, cen, rewizji, warunków lub czasu oznacz ją jako nieaktualną i wymagaj ponownego przeliczenia przed decyzją. Ponowienie tego samego żądania nie powinno generować wielokrotnych zapisów.
- Użyj trwałego lokalnego dziennika decyzji z ograniczoną retencją. Rozdziel propozycję, decyzję człowieka, obliczenie workera, odmowę i potwierdzoną obserwację. Obecny rejestr dziesięciu prób PC jest przechowywany w pamięci. Nie obiecuj, że przetrwa restart, dopóki sam tego nie wdrożysz i nie przetestujesz.
- Pokaż czas, pochodzenie, wynik, przyczynę i powiązanie z wersją danych. W dzienniku i eksporcie technicznym nie zapisuj sekretów ani pełnego tekstu prywatnych notatek. Zadbaj o bezpieczne wyświetlanie danych użytkownika oraz kontrolę dostępu na serwerze.
- Późniejszy spadek poboru nie dowodzi wykonania planu i nie potwierdza uzyskania oszczędności. Przy braku wiarygodnej telemetrii lub porównywalnego punktu odniesienia pokaż „efekt niezweryfikowany”.

**Warunek odbioru** — użytkownik zapisuje własny scenariusz, porównuje wynik, podejmuje decyzję w dozwolonym trybie i po restarcie znajduje ją w dzienniku. Potwierdź testem zero wywołań sterujących i brak zapisu do urządzeń.

### G. Panel, ergonomia i test każdej funkcji

- Zachowaj istniejący styl Warm Sand & Indigo, tokeny, tryb podstawowy i ekspercki, jasny i ciemny motyw oraz języki PL/EN. Pierwszy ekran powinien odpowiadać, co jest mierzone, jaki jest stan danych, jaki wniosek jest uzasadniony i co można zrobić dalej.
- Ogranicz liczbę kroków do wyboru źródła, sprawdzenia historii, ustawienia ceny i porównania cyklu. Przy braku danych pokaż przyczynę oraz ścieżkę do właściwego ustawienia. W trybie podstawowym ukrywaj złożoność, zachowując widoczność ograniczeń i ostrzeżeń.
- Sprawdź każdy dostępny widok na podstawie bieżącego rejestru tras. Utwórz macierz z nazwą widoku, funkcją, wymaganymi danymi, akcją, oczekiwanym wynikiem, faktycznym zachowaniem, rodzajem testu i dowodem. Samo otwarcie karty nie oznacza zaliczenia funkcji. Oznacz oddzielnie widoki sprawdzone z mockiem, lokalnym Core, procesem workera i dotąd niesprawdzone.
- Dla zmienionych ścieżek sprawdź zapis, anulowanie, edycję, ponowne otwarcie, brak uprawnień, utratę danych i błąd serwera. Nie dodawaj pustych przycisków ani komunikatów sukcesu przed potwierdzeniem zapisu.
- Sprawdź co najmniej szerokości 320, 390, 960 i 1440 px, powiększenie, klawiaturę, fokus po odświeżeniu i długie nazwy. Wykres 30 dni musi zachować każdy dzień z możliwością wyboru. W schemacie urządzeń sprawdź brak nakładania kart, czytelność linii, zmianę rozmiaru, filtrowanie, usunięcie zaznaczenia ukrytej relacji i możliwość powrotu do widoku wyjściowego.
- Jeżeli wykryjesz regresję, zachowaj porównywalny dowód przed i po. Nie poświęcaj tej sesji na nowe makiety domu ani przebudowę całego panelu.

## 8. Obowiązkowe przypadki testowe

Dla każdego przypadku określ kontrolowane wejście, oczekiwany wynik i to, czego systemowi nie wolno zrobić. Używaj danych syntetycznych wyłącznie w odizolowanych testach.

| Przypadek | Oczekiwany rezultat |
| --- | --- |
| 24 000 Wh oraz 24 kWh tego samego przyrostu | Ten sam wynik 24 kWh, bez podwójnego przeliczenia. |
| 2 kW przez 90 minut przy kompletnych danych | 3 kWh. Wynik zmienia status przy nieudokumentowanej luce. |
| Brak próbki, prawdziwe zero i nieznany stan | Trzy rozróżnialne przypadki w API, wykresie i raporcie. |
| Reset licznika i niezidentyfikowany spadek | Przeliczenie tylko przy udokumentowanej podstawie, w pozostałych przypadkach przyczyna braku. |
| Czas letni i zimowy, równomierne 1 kW | Odpowiednio 23 i 25 kWh dla pełnych lokalnych dób w strefie objętej zmianą czasu. |
| Surowa historia i statystyki za ten sam okres | Brak podwójnego zliczenia. Widoczna metoda i pokrycie. |
| Jeden licznik, bez PV i magazynu | Import dostępny, pozostałe przepływy nie są wymyślane. |
| Tylko temperatura lub Recorder wyłączony | Funkcje niezależne działają. Ekran wyjaśnia ograniczenia. |
| Ręczna cena, encja, brak encji, zmiana jednostki i przyszła cena bez daty | Poprawna normalizacja, jawny stan i blokada jedynie zależnych obliczeń. |
| Stawki stałe, dynamiczne, remis, luka, okno przekraczające północ | Porównanie tylko kompletnych okresów, poprawne daty i wspólna baza kosztowa. |
| Dane przyszłe zmienione po wystawieniu prognozy | Wcześniejsza prognoza i jej zestaw wejściowy pozostają niezmienione. |
| PC odłączony, stary r2, brak zgody, ról lub certyfikatu | Żadnego nieuprawnionego transferu danych, jednoznaczny komunikat, lokalna obserwacja działa. |
| Zmiana licznika, pauza lub przeładowanie podczas obliczeń | Spóźniony wynik nie trafia do nowej konfiguracji, zadanie zostaje zwolnione. |
| Odpowiedź workera z obcym ID, niedozwolonym polem lub poleceniem | Odmowa i zredagowany ślad diagnostyczny, brak wykonania. |
| Dwukrotne kliknięcie „Przyjmij do planu” i restart | Jedna decyzja, bez uruchomienia urządzenia, widoczna po ponownym otwarciu. |
| Trzy przeładowania, pełny restart i wyładowanie integracji | Zachowane przypisanie, brak dodatkowych słuchaczy, niedomkniętych uchwytów i zadań w tle. |

## 9. Jak uruchamiać i dokumentować weryfikację

Najpierw odczytaj konfigurację testową i sprawdź dostępne interpretery. Użyj istniejącego środowiska projektu, jeżeli jest zgodne. Na Windows zapewnij zapisywalny, prywatny katalog tymczasowy procesu. Linux/WSL jest wymagany dla natywnych testów HA w dotychczasowym zestawie. Nie wpisuj do kodu ścieżek poprzedniego agenta. Wersję harnessu odczytaj z `requirements-ha.txt`, także gdy pakiet ma dodatek `[bluetooth]`.

Poniższe polecenia są punktem startowym z katalogu repozytorium. Dostosuj interpreter i ścieżki do bieżącego środowiska. Utwórz nowy katalog raportów dla bieżącej próby, jeśli proponowana nazwa jest już zajęta. Zacznij od testów zmienianego modułu.

```text
python -B -m pytest -q -rs -p no:cacheprovider --tb=short
python -B tools/fast_gate.py --source-only --report docs/haos/alpha12/fast-gate-source.json
node --preserve-symlinks-main --test tests/frontend/advisory-panel.test.mjs tests/frontend/relationship-layout.test.mjs
node --preserve-symlinks-main tests/frontend/advisory-panel.browser.mjs "<CHROME_EXE>"
node --preserve-symlinks-main tests/frontend/relationship-layout.browser.mjs "<CHROME_EXE>" dist/evidence/alpha12-ui
```

W izolowanym interpreterze Linux z właściwym HA uruchom również poniższe kontrole.

```text
python -B tools/fast_gate.py --ha-only --report docs/haos/alpha12/fast-gate-ha.json
python -B tools/observer_native_gate.py --individual --report docs/haos/alpha12/native.json
```

Rozszerz testy stosownie do zmian. Sprawdź m.in. `tests/test_ha_observer_history.py`, `tests/test_observer_isolation_ha.py`, `tests/test_ha_trial_options.py`, `tests/test_ha_worker_trial.py`, `tests/test_remote_worker.py`, `tests/test_forecast_accuracy.py`, `tests/test_tariff_forecast.py` i `tests/test_flexible_plan.py`. Dodaj nowe wymagane moduły do zestawu sprawdzającego wydanie. Jeśli zmiana dotyczy wspólnego rdzenia, uwzględnij testy zgodności dodatku i sprawdź działanie `tools/sync_addon_core.py --check`. Nie aktualizuj mechanicznie kopii rdzenia bez oceny różnic.

Dla paczek po zbudowaniu zastąp znaczniki rzeczywistymi lokalnymi ścieżkami. Sprawdź, który ZIP workera rzeczywiście otwiera każda komenda. Flaga `--browser-wsl` dotyczy środowiska WSL z dostępnym Node i Chrome po stronie Windows. W innym środowisku zastosuj równoważny izolowany test przeglądarkowy albo wskaż brak dowodu.

```text
python -B tools/observer_native_gate.py --archive "<ZIP_HA>" --report docs/haos/alpha12/native-zip.json
python -B tools/observer_worker_trial.py --archive "<ZIP_PC>" --mtls --serve --report docs/haos/alpha12/worker.json
python -B tools/observer_core_trial.py "<ZIP_HA>" --browser-wsl
python -B tools/observer_core_trial.py "<ZIP_HA>" --browser-wsl --worker
```

Testy z prawdziwym procesem wykonuj tylko na adresie zwrotnym i z tymczasowymi certyfikatami. Jeżeli narzędzie ma wpisaną na stałe paczkę r2, dodaj jawny wybór archiwum nowego workera wraz z zapisem skrótu. Utrzymaj osobny test zgodności r2. Przechwytuj diagnostykę w zredagowanej postaci. Nie zapisuj danych uwierzytelniających w linii poleceń ani w raportach.

Zawsze rozróżniaj test jednostkowy, mock przeglądarkowy, natywny harness HA, tymczasowy Core ze świeżo rozpakowaną integracją, rzeczywisty proces PC i docelowy HAOS. Pomiń tylko test, którego nie można bezpiecznie wykonać. Zapisz konkretną przyczynę oraz wpływ na werdykt. Nie licz ponownie tego samego testu jako niezależnego pokrycia.

## 10. Wydanie, dokumentacja i przekazanie

1. Ustal następny wolny identyfikator. Jeżeli nadal aktualna jest Alpha.11, użyj proponowanego `0.11.0-alpha.12`. Narzędzie `tools/stage_observer.py` w punkcie wyjścia było związane z Alpha.11 i jej raportem. Przystosuj je do nowego wydania i właściwego raportu przed budową. Sprawdź również `tools/stage_worker_trial.py` i `tools/observer_worker_trial.py`. Nie nadpisuj starszych artefaktów i nie kopiuj ich wyników jako dowodów nowej wersji.
2. Przygotuj osobny ZIP integracji z poprawną ścieżką `custom_components/effihavex_ai/manifest.json`. Jeżeli zmieniono proces albo kontrakt PC, przygotuj odrębną wersję paczki PC z własną instrukcją. Nie pakuj do integracji dodatku Ingress ani całego repozytorium. Wyklucz sekrety, certyfikaty, bazy, cache, środowiska, testy i zagnieżdżone wydania.
3. Potwierdź integralność ZIP, rzeczywistą wersję, kompletność importów, lokalizacje PL/EN, style, zasoby ładowane dynamicznie oraz zgodność wersji backendu i panelu. Oblicz SHA-256, rozmiar i liczbę plików. Rozpakuj wydanie do świeżego katalogu. Udowodnij, że Core importuje kod z rozpakowanej paczki, bez odwołań do źródeł repozytorium.
4. Przeprowadź pełny scenariusz na gotowych archiwach. Zbadaj wariant bez workera, nieobsługiwaną funkcję starszego workera i nowy proces, jeśli powstał. Po zmianie kodu lub zasobów przygotuj świeży artefakt i powtórz zależne próby. Sama zmiana numeru wersji albo masy ZIP niczego nie dowodzi.
5. Przygotuj polską instrukcję, np. `START_ALPHA12_PL.md`, kartę próby, raport testów, macierz funkcji i krótką notatkę przekazania. Wskaż zweryfikowaną wersję Core, wariant instalacji czystej oraz aktualizacji bez usuwania wpisu, kopię poza hostem, poprzedni zgodny kod, zgodność schematu, końcową ścieżkę katalogu i sposób potwierdzenia aktualnej wersji w panelu. Uwzględnij przypadek nieaktualnej pamięci przeglądarki.
6. Opisz osobno uruchomienie PC, prywatne parowanie, zakres zgody, rozpoznanie faktycznego wykonawcy obliczenia, odłączenie i powrót do pracy lokalnej. Wyjaśnij, co EffiHavex zapisuje u siebie i jakie dane mogą opuścić Core. Przy wycofaniu uwzględnij zgodność starszego kodu z bazą. Nie zalecaj cofania samego kodu po niezgodnej migracji.
7. Dodaj krótką listę testów dla właściciela z kolumnami „czynność”, „oczekiwany wynik”, „objaw problemu”, „wynik własny” oraz „reakcja”. Opisz warunki przerwania próby, wyłączenie wpisu i zgłoszenie wyłącznie zredagowanych wyników. Zaktualizuj właściwy punkt startowy dokumentacji. Zachowaj wyraźny podział między integracją i dodatkiem.
8. W końcowej kontroli porównaj zmienione pliki, rewizję Git, skróty, raporty i odnośniki. Zapisz, które zadania są naprawdę ukończone, co wymaga danych użytkownika i co będzie pierwszym krokiem przy kolejnym poleceniu „kontynuuj”.

## 11. Kryterium zakończenia i odpowiedź dla właściciela

**GO-L0** wolno przyznać wyłącznie nadzorowanej próbie odczytu na zgodnym Core, gdy na właściwym archiwum przeszły wymagane kontrole, dane są wiarygodne, konfiguracja przeżywa restart, sprzątanie działa, a liczba prób sterowania wynosi zero. Przy braku wymaganego dowodu lub krytycznej regresji oznacz właściwą ścieżkę jako **HOLD**, opisz konkretną przyczynę i wykonaj wszystkie dostępne bezpieczne poprawki. Dla opcjonalnego workera, porad L1, pełnego HAOS, solvera, testów wydajności i kwalifikacji sprzętowej podaj oddzielne wyniki. Nie używaj domu właściciela jako pierwszego środowiska integracyjnego.

Odpowiedz po polsku, w kolejności przydatnej dla użytkownika.

1. Co już działa i dla jakiego zakresu wydałeś GO-L0 lub HOLD.
2. Co użytkownik zobaczy w panelu, dokąd ma wejść i jak odróżni pomiar, prognozę, porównanie i podjętą decyzję.
3. Którą paczkę zastosować, gdzie jest instrukcja, jaki jest SHA-256 i na jakich wersjach przeprowadzono próby.
4. Tabela testów z zakresem, liczbą zaliczeń, pominięciami, środowiskiem i odnośnikami do dowodów.
5. Co rzeczywiście policzył worker, jakie dane otrzymał i jak zachował się system bez niego.
6. Jakie ograniczenia pozostały, czego nie sprawdzono i jak bezpiecznie wycofać aktualizację.
7. Pierwsze trzy czynności właściciela oraz jedno konkretne zadanie na kolejną sesję rozwojową.

**Zacznij teraz.** Przeczytaj pliki startowe, potwierdź stan bieżącego drzewa i uruchom pierwszy test odtwarzający ścieżkę użytkownika. Następnie przechodź przez zależne pakiety bez oczekiwania na kolejne polecenia. Jeśli zabraknie czasu lub środowiska do części prac, zapisz sprawdzalny punkt wznowienia i nie deklaruj nieprzetestowanego zakresu jako gotowego.
