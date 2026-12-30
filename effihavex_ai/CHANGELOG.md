# 0.3.0-mvp.1

- Przegląd pokazuje przepływy w kWh, wykres godzinowy lub dzienny, koszty zmienne, pokrycie pomiarów i urządzenia. Dostępnych jest pięć okresów.
- W „Mój dom” można zapisać lokalny profil, pokoje i przypisania liczników. Dodatkowe propozycje pochodzą z rejestru HA. Zużycie całego domu wymaga własnego licznika.
- Kalkulator w „Koszty i taryfy” porównuje koszt cyklu w różnych godzinach jutra przy potwierdzonych stawkach.
- Nowy układ ma tryby podstawowy i ekspercki, motywy jasny i ciemny oraz siedem widoków PL i EN.
- Aktualizacja z 0.2.0-mvp.2 zachowuje SQLite v4, język, liczniki i taryfę. Dodatek pozostaje w L0 bez sterowania. Przed aktualizacją wykonaj kopię danych dodatku.

# 0.2.0-mvp.2

- W Źródłach można wybrać licznik poboru z sieci i opcjonalny licznik eksportu. W Kosztach można potwierdzić własne stawki. Ustawienia są zapisywane lokalnie.
- Wyliczenia uwzględniają jednostki Wh i kWh, duplikaty oraz luki w historii. Brak danych lub niepotwierdzone ceny wstrzymują zależne wyniki.
- Ocena trafności odróżnia symulację historyczną od zapisanych prognoz na kolejny dzień. Uwzględnia zmiany czasu i pełne doby.
- Tryb L0 pozostaje tylko do odczytu. Przed aktualizacją wykonaj kopię danych dodatku. Pierwsze uruchomienie migruje bazę SQLite z wersji 3 do 4.
