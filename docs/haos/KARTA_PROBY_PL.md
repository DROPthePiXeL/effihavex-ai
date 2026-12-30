# Karta próby L0 · 0.11.0-alpha.10

Właściciel wypełnia kolumnę wyniku. [Instrukcja, warunki zatrzymania i powrotu](../../START_HAOS_PL.md)

| Czynność | Oczekiwany wynik | Sygnał problemu | Wynik / czas | Reakcja |
|---|---|---|---|---|
| Sprawdź wersje, SHA-256, wolne miejsce i kopię poza HA | Core 2026.12.2, zgodna suma, dostęp do klucza | Różnica lub brak kopii | ___ | Odłóż instalację |
| Otwórz panel administratora | Alpha.10, monitorowanie, L0, worker odłączony | Inna wersja, brak panelu | ___ | Zweryfikuj folder i logi |
| Wybierz jeden licznik importu | Zgodne wskazanie i jednostka | Nie ten kierunek lub jednostka | ___ | Nie zapisuj |
| Zapisz i sprawdź wczoraj | Wynik i pokrycie zgodne z Historią HA | Nieuzasadnione zero lub inna doba | ___ | Sprawdź granice i strefę |
| Rozwiń „Jak obliczono wynik?” | Widoczne okno, źródło, braki | Niewyjaśniony spadek | ___ | Sprawdź reset lub wymianę |
| Przeładuj wpis i sprawdź ponownie | To samo źródło i doba, jeden nasłuch | Utrata źródła lub wiele nasłuchów | ___ | Wstrzymaj i wyłącz wpis |
| Wariant bez historii lub z samą temperaturą | Odczyt bieżący, przyczyna luki albo °C | Fałszywy wynik energii | ___ | Zapisz kategorię błędu |
| Pobierz raport L0 | 0 wysłanych, 0 zablokowanych, kolejka po zakończeniu 0 | Próba sterowania albo dane prywatne | ___ | Wyłącz, nie udostępniaj raportu |
| Porównaj stan początkowy, 15 min, 1 h, 24 h i opcjonalnie 168 h | Stabilny Core i Frigate | Zastoje, rosnąca kolejka lub dysk | ___ | Wstrzymaj, wyłącz i sprawdź poprawę |

## Zredagowana informacja zwrotna

```text
Core …    HAOS …    EffiHavex …    profil …
Okno pomiaru i długość obserwacji …
Rodzaj pomiaru i jednostka …    pokrycie …
Zgodność doby z HA …    kategoria objawu …
Wysłane …    zablokowane …    kolejka …    czas odczytu … ms
CPU/RAM całego hosta i wolny dysk lub „niedostępne” …
Stan Frigate w porównywalnym oknie …    efekt wyłączenia …
```

Nie wysyłaj tokenów, adresów, nazw pomieszczeń, identyfikatorów encji lub urządzeń, danych o obecności, konfiguracji, baz, kluczy, kopii, obrazów kamer ani pełnych logów.
