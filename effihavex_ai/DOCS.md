# EffiHavex AI — Konfiguracja Add-ona HAOS (`0.2.0-mvp.1`)

## Widoki Ingress UI (6 widoków, PL / EN)

1. **Przegląd / Overview** — prognoza zużycia na jutro (`P50` + pasmo `P10–P90`), prognozowany rachunek miesięczny z ostrzeżeniem o dryfcie (`|Bias %| >= 5%`), `WAPE 1 h` / `WAPE 24 h`, wczorajszy odczyt oraz wykres godzinowy z cieniowaniem stref taryfowych.
2. **Koszty i taryfy / Costs & tariffs** — obsługa `flat`, `G11`, `G12`, `G12w` (weekend + święta ustawowe w Polsce wg `ehx_core.polish_market`), rozbicie na strefy, koszt zmienny/stały/kredyt eksportowy, najtańsze i najdroższe godziny jutra (wyłącznie informacyjnie — L0).
3. **Prognozy i trafność / Forecasts & accuracy** — walk-forward `1 h`, `4 h`, `24 h` (`WAPE`, `MAE`, `RMSE`, `MBE`, `Bias %`), diagnostyka korekty dryftu i fallbacku laga `i-168` oraz historia trafności z SQLite (`GET ./api/history`).
4. **Źródła i powiązania / Sources & topology** — lekki schemat przepływów 2D SVG (bez silnika 3D), jawne oznaczanie nieskonfigurowanych zasobów (bateria/urządzenia), wykluczone duplikaty oraz pełna tabela jakości i nocnego uśpienia PV.
5. **Autonomia i system / Autonomy & system** — mapa poziomów `L0–L4` zablokowana na `L0`, automatycznie wyliczane bramki gotowości oraz bieżące zużycie zasobów hosta (RSS RAM vs budżet `256 MB`, wątki, rozmiar SQLite, czas cyklu).
6. **Ustawienia / Settings** — przełącznik języka `Polski (PL)` / `English (EN)` zapisywany wyłącznie lokalnie w bazie SQLite dodatku (`POST ./api/settings`) oraz podgląd konfiguracji systemowej (`/data/options.json`, tylko do odczytu).

## Opcje (`options.json`)

| Opcja | Domyślnie | Zakres / Opis |
| --- | --- | --- |
| `operating_mode` | `L0_read_only` | Zablokowane na tryb tylko do odczytu (brak sterowania). |
| `language` | `pl` | Domyślny język interfejsu (`pl` \| `en`); może zostać nadpisany w widoku Ustawienia (SQLite). |
| `compute_threads` | `1` | `1–2` — limit wątków obliczeniowych (zalecane `1` dla Intel N100 + Frigate). |
| `forecast_interval_minutes` | `30` | `15–60` — interwał automatycznego odświeżania prognozy. |
| `tariff_currency` | `PLN` | Trzyliterowy kod waluty ISO-4217. |
| `tariff_plan` | `flat` | Plan taryfowy (`flat` \| `G11` \| `G12` \| `G12w`). |
| `flat_import_rate` | `1.15` | Stawka poboru za 1 kWh (jednolita dla `flat`/`G11` lub szczytowa dla `G12`/`G12w`). |
| `off_peak_import_rate` | `0.75` | Stawka pozaszczytowa za 1 kWh (używana dla `G12`/`G12w`). |
| `flat_export_rate` | `0.35` | Stawka/kredyt za 1 kWh eksportu. |
| `monthly_fixed_charge` | `0.0` | Stała opłata miesięczna. |
| `median_blend_weight` | `0.625` | Waga mediany w lokalnym estymatorze (`0–1`). |
| `duplicate_diff_threshold_pct` | `1.5` | Próg różnicy profili dla wykrywania duplikatów liczników (`%`). |
| `latitude_deg`, `longitude_deg` | `52.23`, `21.01` | Współrzędne geograficzne do klasyfikacji nocnego uśpienia falownika PV (`ehx_core/solar.py`). |
| `log_level` | `INFO` | Poziom logowania (`DEBUG` \| `INFO` \| `WARNING` \| `ERROR`). |

Instalacje z poprzedniej wersji `0.1.0-mvp.2` (bez pól `language`, `tariff_plan`, `off_peak_import_rate`) są w pełni kompatybilne wstecz.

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
