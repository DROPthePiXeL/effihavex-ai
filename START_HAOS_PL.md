> **Integracja natywna** ma nową [instrukcję Alpha.11 i paczki do testów](START_ALPHA11_PL.md). Zawiera poprawiony wykres 30 dni, schemat urządzeń i opcjonalnego workera PC r2.
>
> **Samodzielny dodatek HAOS z panelem Ingress** ma [osobną instrukcję](effihavex_ai/DOCS.md). Poniższe kroki i plik ZIP dotyczą archiwalnej integracji Alpha.10.

# EffiHavex AI 0.11.0-alpha.10 · pierwsza próba HAOS

**GO-L0 wyłącznie do nadzorowanej próby odczytu.** Zbadano tylko **Home Assistant Core 2026.12.2** na Linux/Python 3.14.4. Nie testowano HAOS na urządzeniu, pracy z Frigate przez 168 h ani sprzętu. Sterowanie jest niedostępne. Worker i S2 poza zakresem próby. S2 nie osiągnął progu 1%.

**[Pobierz lokalny ZIP integracji](dist/staging/0.11.0-alpha.10/effihavex-ai-0.11.0-alpha.10-ha-integration.zip)**  
`dist/staging/0.11.0-alpha.10/effihavex-ai-0.11.0-alpha.10-ha-integration.zip`  
SHA-256 `1a6ffda823557ee7ee9659316a4eb9f80a0fec6f993de67cce84e42eab9ec2a7`  
589733 B · 160 plików · [Karta próby](docs/haos/KARTA_PROBY_PL.md) · [Dowody i ograniczenia](docs/haos/OCENA_PL.md)

## 1. Przed zmianami

1. W **Ustawienia → Informacje** sprawdź wersję **Core**, osobno zanotuj wersję systemu **HAOS**. Jeśli Core różni się od 2026.12.2, wstrzymaj instalację do sprawdzenia paczki na tej wersji w odizolowanym środowisku. Nie zmieniaj wersji Core tylko dla tej próby.
2. W **Ustawienia → Urządzenia i usługi → Integracje** sprawdź, czy EffiHavex już istnieje i w jakim działa trybie. Sprawdź też katalog `custom_components/effihavex_ai`. Zapisz dotychczasową wersję, tryb, zajętość dysku i stan Frigate. Zarezerwuj okno na restart Core. Upewnij się, że masz miejsce na kopię i pracę rejestratora.
3. Zrób aktualną kopię w **Ustawienia → System → Kopie zapasowe**. Pobierz ją poza urządzenie i potwierdź dostęp do klucza odzyskiwania, jeśli kopia jest szyfrowana. Przygotuj niezależny dostęp do katalogu konfiguracji na wypadek problemu z panelem. Przejrzyj automatyzacje reagujące na nowe stany, w tym zbiorcze reguły dla czujników binarnych.
4. Sprawdź pobraną paczkę na komputerze. W PowerShell w katalogu ZIP uruchom poniższe polecenie i porównaj wszystkie 64 znaki. Przy różnicy przerwij próbę.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\effihavex-ai-0.11.0-alpha.10-ha-integration.zip
```

## 2. Czysta instalacja

1. Rozpakuj ZIP na komputerze. Przez wcześniej skonfigurowany udział **Samba share → config** skopiuj z archiwum **tylko katalog** `custom_components/effihavex_ai` do folderu `custom_components` w konfiguracji HA. Utwórz folder nadrzędny, jeśli potrzebujesz. W HA ma istnieć dokładnie `/config/custom_components/effihavex_ai/manifest.json`. Nie umieszczaj ZIP w `www`. Nie dodawaj drugiego poziomu `custom_components`.
2. Uruchom ponownie **Home Assistant Core** z menu zasilania w **Ustawienia → System**. Nie trzeba restartować hosta ani instalować Pythona, workera, HACS czy dodatków obliczeniowych.
3. Jako administrator wybierz **Ustawienia → Urządzenia i usługi → Dodaj integrację → EffiHavex AI**. Wybierz **Monitorowanie**, profil **Niski**. Zostaw krok symulacji bez zmian. Nie dodawaj opcjonalnych źródeł próbkowania. Do działania wystarcza konto HA.
4. Otwórz EffiHavex AI z paska bocznego. Jeśli panelu nie widać, odśwież stronę bez pamięci podręcznej, sprawdź uprawnienia administratora, ścieżkę i dziennik Core. W **Gotowość i diagnostyka** musi być `0.11.0-alpha.10`. Inna wersja oznacza przerwanie próby i weryfikację plików.

## 3. Aktualizacja istniejącej instalacji

1. Przed wyłączeniem ustaw **Monitorowanie** w opcjach wcześniejszej wersji, jeżeli jest dostępne. Wstrzymaj wcześniejsze zadania. Zachowaj kopię folderu poprzedniego kodu **poza** `custom_components` oraz spójną kopię danych sprzed próby.
2. Ta wersja obsługuje własną bazę operacyjną do **v4**. Pełny numer wydania nie przesądza o schemacie. Jeśli poprzednia wersja używała nowszego schematu lub nie możesz potwierdzić zgodności danych, pozostaw dotychczasowy kod i najpierw sprawdź kopię w izolacji. Nigdy nie obniżaj `user_version`, nie edytuj `.storage` ręcznie i nie dotykaj bazy Recorder.
3. W **Ustawienia → Urządzenia i usługi → Integracje → EffiHavex AI** przy wpisie wybierz **⋮ → Wyłącz**. Nie usuwaj wpisu. Zastąp cały folder integracji, aby usunąć ryzyko mieszania starych i nowych modułów. Uruchom ponownie Core i włącz zachowany wpis. Sprawdź **Monitorowanie**, profil oraz wersję. Nie dodawaj integracji po raz drugi.
4. Stare powiązania modelu są zachowane. Pierwsze przypisanie licznika w sekcji obserwacji wymaga osobnego potwierdzenia. Dawne żądanie sterowania pozostaje zapisane bez skutecznych uprawnień powyżej L0.

## 4. Próba jednego licznika

1. W panelu **Obserwacja · tylko odczyt** wybierz istniejący zarejestrowany czujnik narastającego **poboru** energii w Wh lub kWh z klasą stanu `total_increasing` albo `total`. Porównaj stan i jednostkę z HA. Nie wybieraj chwilowej mocy, sumy dwukierunkowej ani licznika oddawania dla tego testu. Wybierz **Pobór z sieci → Zapisz przypisanie**.
2. Oczekuj bieżącego odczytu i czasu ostatniej poprawnej próbki. Wybierz **Sprawdź wczoraj → Jak obliczono wynik?**. W Historii HA porównaj tę samą encję i zakończoną dobę od północy do następnej północy w strefie HA. Dla niezresetowanego licznika odejmij odczyt początkowy od końcowego. Wh podziel przez 1000. Końcowa próbka zamyka przedział. Doba zmiany czasu może mieć 23 albo 25 godzin.
3. Bez obu próbek granicznych traktuj wynik częściowy jako niepełny. Dwa poprawne końce pozwalają wyliczyć sumę nawet bez rozkładu godzinowego. Niewyjaśniony spadek, niezgodność jednostki, brak historii lub wykluczenie z Recorder wymagają sprawdzenia źródła. Nie interpretuj luki jako zera. Po odzyskaniu historii ponów test po 60 s lub po przeładowaniu. **Jakość · 30 dni** uruchamia się ręcznie.
4. Z menu **⋮** wpisu integracji wybierz **Przeładuj**, otwórz panel ponownie i powtórz odczyt tej samej doby. Wybór źródła musi pozostać. Zmiana nazwy encji z zachowaniem wpisu rejestru jest obsługiwana. Po wymianie czujnika użyj **Zmień źródło**, sprawdź tożsamość i jawnie zatwierdź zmianę. Dla nowego urządzenia oceniaj pełne doby po wymianie.
5. Wybierz **Pobierz raport L0 bez identyfikatorów**. Sprawdź `effihavex-l0.json` lokalnie. Oczekuj trybu `monitor`, L0, braku obsługi fizycznej, `physical_dispatches = 0`, jednego nasłuchu źródła po przypisaniu i zerowej kolejki po zakończeniu. Liczniki dotyczą bieżącego uruchomienia integracji. Raport zachowuje daty i wartości dobowe, więc przed udostępnieniem sprawdź jego treść.

**Wariant tylko z temperaturą** działa z czujnikiem °C, °F lub K. Wybierz temperaturę, sprawdź odczyt na żywo i średnią próbek w °C. Brak wykresu energii jest prawidłowy. Bez historii nadal widać stan bieżący. Brak baterii, PV, modelu 3D i workera nie blokuje tej próby. Opcjonalny bilans AC wymaga potwierdzenia rozłącznych gałęzi. Nie sumuj licznika nadrzędnego z podlicznikami. Nie włączaj trybu doradczego, optymalizacji, symulacji ani shadow w trakcie tej próby.

## 5. Co zapisuje integracja

HA przechowuje swój wpis, opcje, zatwierdzone powiązania, pauzę i stany diagnostyczne. Monitor rejestruje dwa diagnostyczne czujniki binarne. Właścicielskie automatyzacje mogą reagować na ich pojawienie się i zmianę dostępności. Integracja nie zmienia źródeł, retencji Recorder ani automatyzacji. Historia obserwatora jest pobierana na żądanie, wynik chwilowo pozostaje w pamięci. Raport pobiera przeglądarka. Opcjonalne wcześniejsze źródła próbkowania i funkcje analityczne mogą korzystać z własnej bazy SQLite. Ręczne **Zapisz GLB** zapisuje model i poprzednią rewizję w prywatnym katalogu integracji w `.storage`. Limit pliku wynosi 2 MiB. To nie jest deklaracja szyfrowania.

## 6. Obserwacja N100 i Frigate

Zapisz wartości przed instalacją oraz po **15 min, 1 h, 24 h** i opcjonalnie **168 h**. W każdym punkcie porównaj podobną porę i obciążenie kamer. Korzystaj z ekranu systemowego HA, dzienników Core, statystyk już dostępnych w Frigate i raportu L0. Sprawdź zajętość dysku, płynność panelu, kolejkę, czas odczytu i błędy. Zanotuj obciążenie CPU i RAM tylko jeśli już jest dostępne, np. z **System Monitor**. Wskaźniki hosta nie mierzą samej integracji. Nie zapisuj obrazów ani logów kamer. Brak pomiaru oznacz jako „niedostępny”.

Plik `tools/n100_soak_monitor.py` mierzy komputer, na którym działa. Nie uruchamiaj go na HAOS. Najmniejszy zakres dostępu zapewnia ręczne porównanie eksportów. Opcjonalnie na własnym PC, z katalogu projektu i z Pythonem, użyj `python tools/observer_readouts.py pomiar15m.json pomiar1h.json pomiar24h.json`. Narzędzie nie łączy się z HA. Po przeładowaniu licznik czasu i liczniki bramki zaczynają się od nowa.

## 7. Kiedy przerwać i jak wrócić

**Przerwij natychmiast** przy próbie sterowania, narastającej kolejce, powtarzających się wyjątkach Core, zawieszeniach, niekontrolowanym przyroście danych albo pogorszeniu pracy Frigate. Również przy niezgodności poprawnie porównanych odczytów nie kontynuuj rozszerzania próby.

1. Kliknij **Wstrzymaj obserwację**. Zachowaj czas, raport oraz zredagowany fragment błędu. Pauza nie zatrzymuje samego Recorder ani cudzych automatyzacji.
2. W **Ustawienia → Urządzenia i usługi → Integracje → EffiHavex AI → ⋮ przy wpisie → Wyłącz**. Potwierdź ustąpienie problemu. Nie wybieraj **Usuń**, ponieważ usuwa również dane integracji.
3. Przy świeżej instalacji pozostaw wpis wyłączony. Przy aktualizacji przywracaj poprzedni **kompletny folder** tylko wtedy, gdy poprzedni kod obsługuje obecny schemat i opcje. Po zmianie schematu sprawdź parę poprzedniego kodu i zgodnej kopii danych w izolacji. Do czasu potwierdzenia pozostaw wpis wyłączony. Po bezpiecznej wymianie folderu restartuj Core i sprawdź wersję przed ponownym włączeniem.
4. Gdy interfejs nie działa, użyj dostępnej lokalnej konsoli HAOS i komendy `ha core restart --safe-mode`. Po odzyskaniu interfejsu wyłącz wpis, zachowaj zredagowane logi i dopiero potem wróć do zwykłego uruchomienia. To oficjalna ścieżka awaryjna, **niesprawdzona na urządzeniu właściciela**. Jeśli nie masz konsoli, użyj przygotowanego dostępu do plików lub wsparcia administratora. Nie kasuj bazy i nie przywracaj automatycznie całego systemu.

Dokumentacja HA obejmuje [transfer Samba i tryb bezpieczny](https://www.home-assistant.io/common-tasks/os/), [kopie zapasowe](https://www.home-assistant.io/integrations/backup/) oraz [zasady historii Recorder](https://www.home-assistant.io/integrations/recorder/).
