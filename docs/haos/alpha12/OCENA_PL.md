# Ocena inżynierska · EffiHavex AI `0.11.0-alpha.12`

## Werdykt

- **Nadzorowana próba odczytu L0 na zgodnym Core `2026.12.2`**: **`GO-L0`**
- **Opcjonalny worker PC r3 (mTLS loopback)**: **`PASS`** (oraz potwierdzona kompatybilność wsteczna z `r2`)
- **Doradztwo L1, taryfy i własne propozycje**: **`PRZETESTOWANE PROGRAMOWO`** (zero wywołań usług sterujących HA)
- **Pełny HAOS u właściciela**: **`DO PRÓBY WŁAŚCICIELA`** (nie łączono się z domowym serwerem)
- **Solver S2 MILP**: **`NIE SPEŁNIA ŚCISŁEGO PROGU 1%`** (historyczna luka ~4,87% bez zmian)
- **Wydajność N100 + Frigate (168 h)**: **`NIE PRZETESTOWANO`**
- **Kwalifikacja sprzętowa / wykonanie fizyczne**: **`BRAK`** (`physical_control_supported = false`, `hardware_qualified = false`)

## Najważniejsze potwierdzone poprawki wykryte podczas testów

1. **`worker_trial.py` — wyścig blokady (race condition)**: pierwsza próba `native-zip.json` złapała błąd `busy` przy szybkim kolejnym żądaniu WS, ponieważ odpowiedź była wysyłana przed zwolnieniem `lock` i zapisem dziennika SQLite. Poprawiono kolejność (odpowiedź dopiero po trwałym zapisie dziennika i wyjściu z `async with lock:`), przebudowano ZIP (`3d830eab...`) i ponowiono pełny `native-zip.json` (**`75/75 PASS`**).
2. **`observer-core.browser.mjs` — trwałość dziennika po restarcie**: stary test oczekiwał dokładnie `2` wpisów w dzienniku po restarcie (ponieważ w Alpha.11 dziennik był w pamięci `deque`). Po wdrożeniu trwałego dziennika SQLite po restarcie widoczne są również wpisy sprzed restartu (`>= 4`), co potwierdzono na żywo w jednorazowym Core `2026.12.2`.
3. **Zgodność dodatku HAOS (`0.5.0-mvp.1`)**: 65 modułów `ehx_core` zsynchronizowano w `effihavex_ai/vendor/ehx_core/`; `sync_addon_core.py --check` OK oraz `tests/test_haos_addon_mvp.py` `13/13 PASS`.

## Zestawienie dowodów

- `docs/haos/alpha12/fast-gate-source.json`: `PASS` (`273` pliki Python, `43` JSON, `38` zasobów / `212 899 B` gz, `40/40` + `282` podtestów, `34/34` Node).
- `docs/haos/alpha12/fast-gate-ha.json`: `PASS` (`15 passed`, `4 YAML`, Core `2026.12.2`).
- `docs/haos/alpha12/native.json`: `PASS` (`75 collected, 0 skipped, 0 failed` across 15 modules).
- `docs/haos/alpha12/native-zip.json`: `PASS` (`75 collected, 0 skipped, 0 failed` on unpacked ZIP `3d830eab...`).
- `docs/haos/alpha12/worker-r2-compat.json`: `PASS` (r2 `0bc20bdb...`, `remote_import_forecast.refused_before_send = true`).
- `docs/haos/alpha12/worker.json` & `worker-win.json`: `PASS` (r3 `22635e10...`, `remote_import_forecast.supported = true`).
- `docs/haos/alpha12/core-trial.json`: `PASS` (Core `2026.12.2` + Recorder + Chrome + r3, `service_calls: 0`, `unloaded: true`).
- Windows `pytest`: `646 passed, 0 failed, 25 skipped, 330 subtests passed`.
- WSL `unittest tests.test_remote_worker`: `11/11 OK` (prawdziwy OpenSSL mTLS).
- Chrome mock: `advisory-panel.browser.mjs` PASS (`1440`, `320`, `390` px) oraz `relationship-layout.browser.mjs` PASS (`320 pl`, `390 en`, `960 en`, `1440 pl`).
