# Karta próby · EffiHavex AI `0.11.0-alpha.12` (L0 · tylko odczyt)

- **Identyfikator wydania**: `0.11.0-alpha.12` (integracja natywna HA) + opcjonalnie `0.4.6-pc-0.11.0-alpha.12-r3` (worker PC).
- **Tryb dozwolony**: `L0` monitoring / tylko odczyt (`physical_control_supported = false`, `hardware_qualified = false`).
- **Zweryfikowany Core**: `2026.12.2` (Linux, Python `3.14.4`).
- **Baza SQLite**: `PRAGMA user_version = 4` (tabele Alpha.12 wyłącznie addytywne, bezpieczny rollback do Alpha.11).
- **Wyłączenie odpowiedzialności**: nie jest to kwalifikacja pełnego HAOS, N100/Frigate 168 h ani fizycznego sprzętu. Żadne polecenia sterujące nie są wysyłane do urządzeń.

## Suma kontrolna i lokalizacja

- `dist/staging/0.11.0-alpha.12/effihavex-ai-0.11.0-alpha.12-ha-integration.zip`
  - SHA-256: `3d830eab5b0c3db08c1f0b9dd7b633ab3c638b5823fc36e9208d4fda71d8092e`
  - Rozmiar: `638 283 B` (`169` plików, `38` zasobów panelu)
- `dist/worker-trial/0.11.0-alpha.12/effihavex-worker-0.4.6-pc-0.11.0-alpha.12-r3.zip`
  - SHA-256: `22635e10f7128ab19668ddaa9d6592fb6355bba21345998ce3da2b0274a304bf`
  - Plików: `87`

## Zakres dopuszczony w próbie

1. Odczyt jednego licznika energii (lub temperatury) za `1`, `7` i `30` zakończonych dób z jawnymi sumami częściowymi.
2. Lokalna prognoza poboru z sieci (`grid_import`) na następną dobę z archiwizacją `as-issued` i osobną oceną wsteczną.
3. Porównanie godzin pracy wyłącznie na podstawie zatwierdzonych taryf (bez PV/obciążenia bazowego).
4. Zapis własnych propozycji użytkownika i decyzji planowych w trwałym dzienniku SQLite (zero akcji fizycznych).
5. Opcjonalna, ręcznie potwierdzona próba mTLS na workerze PC (`r2` lub `r3`) z podglądem przed wysyłką.
