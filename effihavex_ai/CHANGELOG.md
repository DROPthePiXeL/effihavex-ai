# 0.2.0-mvp.2

- W Źródłach można wybrać licznik poboru z sieci i opcjonalny licznik eksportu. W Kosztach można potwierdzić własne stawki. Ustawienia są zapisywane lokalnie.
- Wyliczenia uwzględniają jednostki Wh i kWh, duplikaty oraz luki w historii. Brak danych lub niepotwierdzone ceny wstrzymują zależne wyniki.
- Ocena trafności odróżnia symulację historyczną od zapisanych prognoz na kolejny dzień. Uwzględnia zmiany czasu i pełne doby.
- Tryb L0 pozostaje tylko do odczytu. Przed aktualizacją wykonaj kopię danych dodatku. Pierwsze uruchomienie migruje bazę SQLite z wersji 3 do 4.
