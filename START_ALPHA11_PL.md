# EffiHavex AI 0.11.0-alpha.11 · integracja natywna

**GO-L0 do nadzorowanej próby odczytu.** Weryfikacja obejmuje Core **2026.12.2** na Linux z Pythonem **3.14.4**. Paczka jest przeznaczona do ręcznej instalacji przez właściciela. Nie przeprowadzono próby na HAOS, w sieci domowej ani na N100 z Frigate. Sterowanie fizyczne pozostaje zablokowane. Worker jest opcjonalny. Solver S2 pozostaje poza próbą, bo wcześniej nie spełnił progu 1%.

| Plik | SHA-256 |
| --- | --- |
| [Integracja HA · 601 081 B, 162 pliki](dist/staging/0.11.0-alpha.11/effihavex-ai-0.11.0-alpha.11-ha-integration.zip) | `bc8a3488bf378208c027c33f4f155f02c6005eb40452753cc24ac860db006a90` |
| [Opcjonalny worker PC r2 · 285 488 B](dist/worker-trial/0.11.0-alpha.11/effihavex-worker-0.4.6-pc-0.11.0-alpha.11-r2.zip) | `0bc20bdbf7e923c895a34c42b6119a7c8ebb9d2fc800acaff4ce727a5a73eca0` |

[Karta próby i zgłoszenie](docs/haos/alpha11/KARTA_PROBY_PL.md) · [Zakres testów i ograniczenia](docs/haos/alpha11/OCENA_PL.md) · [Schemat na danych testowych](dist/evidence/alpha11-ui/relationships-1440.png) · [Wykres na telefonie](dist/evidence/alpha11-ui/after-observer-quality-390.png)

Wybierz tę ścieżkę, jeśli EffiHavex widnieje w **Ustawienia → Urządzenia i usługi → Integracje**. Samodzielny dodatek z panelem Ingress, dostępny w sekcji aplikacji HAOS, ma [własną instrukcję](effihavex_ai/DOCS.md) i inny mechanizm obliczeń. Tych ZIP-ów nie wgrywa się do katalogu dodatku. Zachowaj jego dane i dotychczasową instalację.

## 1. Przed zmianami

1. Sprawdź wersję **Core** w informacjach o systemie, osobno zapisz HAOS, wersję integracji i tryb. Przy innym Core najpierw powtórz test archiwum w izolacji dla tej wersji. Nie cofaj Core w działającym domu. Zanotuj zapas dysku, użycie CPU i RAM, stan Frigate i ewentualne opóźnienia Recordera.
2. Przygotuj okno na restart Core. W **Ustawienia → System → Kopie zapasowe** wykonaj kopię, zachowaj ją poza urządzeniem, sprawdź dostęp do klucza odzyskiwania i do plików konfiguracji niezależnie od panelu. Sprawdź własne automatyzacje reagujące na nowe czujniki. Zabezpiecz kopie, zwłaszcza jeśli zawierają dane workera.
3. W PowerShell sprawdź pobraną paczkę z katalogu, w którym ją zapisano. Porównaj wszystkie 64 znaki z tabelą. Przy niezgodności zatrzymaj próbę.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\effihavex-ai-0.11.0-alpha.11-ha-integration.zip
```

## 2. Aktualizacja istniejącej integracji

1. Zachowaj wpis integracji, ustaw **Monitorowanie**, wstrzymaj zadania. Zachowaj kopię poprzedniego folderu poza `custom_components`. Własna baza operacyjna jest obsługiwana do schematu **v4**. Przy nowszym lub nieznanym schemacie pozostaw dotychczasowy kod i sprawdź zgodność na kopii w izolacji. Nie edytuj `.storage`, wersji schematu ani bazy Recordera.
2. W **Ustawienia → Urządzenia i usługi → Integracje → EffiHavex AI** wybierz **⋮ przy wpisie → Wyłącz**. Nie usuwaj wpisu. Rozpakuj ZIP integracji na komputerze. Przez skonfigurowany udział Samba `config` zastąp cały katalog integracji folderem `custom_components/effihavex_ai` z ZIP. Usuń ryzyko zmieszania wersji przez wymianę całego folderu kodu. Końcowa ścieżka to **/config/custom_components/effihavex_ai/manifest.json**.
3. Uruchom ponownie **Core** i włącz zachowany wpis. Otwórz panel jako administrator i odśwież stronę z pominięciem pamięci podręcznej. Sprawdź **Gotowość i diagnostyka → 0.11.0-alpha.11** i zachowane źródło. Jeśli widzisz poprzednią wersję, sprawdź ścieżkę, dziennik i wersję w manifeście. Nie dodawaj ponownie integracji.

## 3. Czysta instalacja

1. Rozpakuj tylko paczkę integracji na komputerze. Przez Samba `config` skopiuj katalog `effihavex_ai` z jej `custom_components` do folderu `/config/custom_components/`. W razie potrzeby utwórz folder nadrzędny. Sprawdź końcową ścieżkę z punktu 2. Unikaj podwójnego zagnieżdżenia. Nie publikuj plików w `www`.
2. Zrestartuj Core i wybierz **Ustawienia → Urządzenia i usługi → Dodaj integrację → EffiHavex AI**. Wybierz **Monitorowanie** oraz profil **Niski**. Zostaw krok symulacji bez zmian. Pomiń dodatkowe źródła i workera. Sprawdź wersję w panelu bocznym.

## 4. Pierwszy test bez workera

- W **Obserwacja · tylko odczyt** sprawdź lub przypisz jeden zarejestrowany licznik narastającego poboru w Wh albo kWh, z klasą stanu `total_increasing` lub `total`. Porównaj podgląd z HA. Dla nowego źródła wybierz **Pobór z sieci → Zapisz przypisanie**. Chwilowa moc lub licznik eksportu nie zastąpią poboru.
- Wybierz **Sprawdź wczoraj → Jak obliczono wynik?**. W Historii HA porównaj ten sam licznik i lokalną dobę od północy do kolejnej północy w strefie HA. Dla licznika bez resetu odejmij stan początkowy od końcowego, Wh podziel przez 1000. Doba może trwać 23 lub 25 godzin. Sprawdź źródło, pokrycie i flagi. Nie uzupełniaj luk zerami.
- **Jakość · 30 dni** dopasowuje liczbę kolumn do miejsca. Sprawdź pierwszy, środkowy i ostatni dzień również na telefonie. Kreska oznacza brak wyniku. Na krótkim ekranie przewiń pionowo. Sprawdź **⋮ przy wpisie → Przeładuj**, przypisanie i odczyt. W **Gotowość i diagnostyka** pobierz raport L0. Powinien pokazywać `physical_dispatches = 0`. Zawiera daty i wartości, więc zostaw go lokalnie.
- W trybie **Ekspert → System → Zarządzanie urządzeniami** wybierz węzeł, linię i filtr. Wyszukiwanie zachowuje najbliższych sąsiadów. **Dopasuj** przywraca domyślną szerokość i początek schematu. Przy powiększeniu przewijaj wewnątrz schematu. Pełne nazwy odczytasz po wyborze lub najechaniu. Diagram pokazuje węzły i relacje zapisane w modelu. Sam wybór jednego licznika nie tworzy instalacji. Sprawdź również **Topologia instalacji**. Plan pomieszczeń nie jest wymagany.
- Przy samym czujniku temperatury sprawdź średnią próbek w °C. Brak danych historycznych pozostawia bieżący odczyt i wyjaśnienie. Dostępny będzie test łączności z workerem po konfiguracji. Przesłanie doby wymaga licznika poboru.

## 5. Opcjonalny worker PC r2

Wykonaj po udanym odczycie lokalnym. Potrzebujesz osobnego procesu na PC, Pythona 3.12+ i OpenSSL przy generowaniu pary. Nie instaluj ich na HAOS. Sprawdź SHA-256 paczki r2 jak w punkcie 1, używając jej nazwy. Wybierz **r2** ze względu na poprawkę uruchamiania w Windows.

1. Rozpakuj ZIP workera, otwórz terminal w katalogu z `worker_private.py` i przeczytaj `START_PC_PL.md`. Poniżej podstaw prywatny IPv4 komputera i nowy katalog dostępny tylko dla swojego konta, poza udziałami i synchronizacją. Adres `127.0.0.1` w Core nie prowadzi do osobnego PC.

```powershell
python -B worker_private.py pair --worker-ip ADRES_PC --output "KATALOG"
python -I -S -B worker_private.py serve --pc "KATALOG/pc"
```

2. Bez OpenSSL na Windows pierwsze polecenie można wykonać z zainstalowanego Ubuntu w WSL, jak opisano w instrukcji paczki. Dla drugiego polecenia w PowerShell użyj ścieżki Windows. Proces działa na pierwszym planie. Ogranicz dostęp do TCP 8765 w zaporze do adresu HA. Nie przekierowuj portu na routerze.
3. Zostaw `pc` na komputerze. Przenieś poufnym kanałem z `core` tylko `ca.pem`, `client.pem` i `client.key` np. do prywatnego `/config/effihavex-worker/` poza `www`. Wartość z `core/worker.token` wklej w pole tokenu workera. Nigdy nie używaj tokenu Home Assistant ani nie przesyłaj plików pary w zgłoszeniach. Opcje integracji i ich kopie zawierają sekret. Certyfikaty końcowe są ważne 90 dni.
4. W **Integracje → EffiHavex AI → Konfiguruj** pozostaw **Monitorowanie** i zaznacz **Skonfiguruj jednorazowe próby workera w monitorowaniu**. Dalej wpisz `https://ADRES_PC:8765`, token i trzy pełne ścieżki widoczne w Core, kolejno do `ca.pem`, `client.pem`, `client.key`. Zapis przeładuje integrację. Przy zmianie adresu lub ścieżek wpisz token ponownie.
5. Otwórz **Ekspert → System → Zasoby i obliczenia → Jednorazowa próba workera · L0**. Użyj **Sprawdź połączenie**. Oczekuj wersji 0.4.6. Ten krok nie wysyła pomiarów.
6. Zatwierdź jednorazową zgodę i wybierz **Wyślij i zweryfikuj wynik**. Do workera trafia pojedyncza suma wczorajszego poboru w kWh z metadanymi zadania, bez nazwy encji i próbek źródłowych. Integracja przyjmuje wynik tylko przy zgodnej liczbie, minimum, maksimum i średniej. Dla jednej wartości wszystkie trzy miary mają być równe wynikowi z Recordera, `n = 1`. Zgoda powinna się wyzerować. Rozwiń **Ostatnie próby od uruchomienia integracji**. Dziennik w pamięci przechowuje do 10 zdarzeń bez odczytów i identyfikatorów, znika przy przeładowaniu.
7. Brak pełnego przyrostu z surowej historii, dane tylko ze statystyk, pauza, blokada lub ograniczone zasoby wstrzymują analizę. Sprawdź lokalną historię i status. Przy błędzie łączności sprawdź adres, czas systemowy, parę i ścieżki. Nie wyłączaj weryfikacji TLS. Zatrzymaj worker przez Ctrl+C i potwierdź, że odczyt lokalny nadal działa. Aby odłączyć go trwale, odznacz opcję z punktu 4 i zapisz. Usuń z użycia nieaktualną parę. Próba nie włącza automatycznego planowania ani sterowania.

## 6. Zatrzymanie i wycofanie

Przerwij przy sprzeczności z historią, zmianie źródła, śladzie sterowania, trwałym wzroście obciążenia, problemach Frigate lub błędach Core. Kliknij **Wstrzymaj obserwację**, zatrzymaj PC worker i zapisz czas, wersje oraz zredagowany fragment dziennika. Pauza nie zatrzymuje Recordera. Przy problemie wyłącznie z workerem usuń jego konfigurację prób w opcjach.

W **Integracje → EffiHavex AI → ⋮ przy wpisie → Wyłącz** wyłącz wpis, zachowując dane. Przy czystej instalacji pozostaw go wyłączonego. Przy aktualizacji dopiero po potwierdzeniu zgodności opcji i bazy przywróć poprzedni kompletny katalog, zrestartuj Core i sprawdź wersję. Przy niezgodności najpierw sprawdź w izolacji wcześniejszy kod razem z odpowiadającą mu kopią danych. Nie nakładaj starego kodu na nowszy schemat. Jeśli panel jest niedostępny, użyj przygotowanego dostępu do plików i [procedury awaryjnej](START_HAOS_PL.md#7-kiedy-przerwać-i-jak-wrócić).
