# EffiHavex AI — Konfiguracja Add-ona HAOS (MVP)

## Opcje

| Opcja | Domyślnie | Zakres / Opis |
| --- | --- | --- |
| `operating_mode` | `L0_read_only` | Zablokowane na tryb tylko do odczytu (brak sterowania). |
| `compute_threads` | `1` | `1–2` — limit wątków obliczeniowych (zalecane `1` dla Intel N100 + Frigate). |
| `forecast_interval_minutes` | `30` | `15–60` — interwał automatycznego odświeżania prognozy. |
| `tariff_currency` | `PLN` | Trzyliterowy kod waluty ISO-4217. |
| `flat_import_rate` | `1.15` | Stawka za 1 kWh poboru (do estymacji rachunku miesięcznego). |
| `flat_export_rate` | `0.35` | Stawka/kredyt za 1 kWh eksportu. |
| `monthly_fixed_charge` | `0.0` | Stała opłata miesięczna. |
| `median_blend_weight` | `0.625` | Waga mediany w lokalnym estymatorze (`0–1`). |
| `duplicate_diff_threshold_pct` | `1.5` | Próg różnicy profili dla wykrywania duplikatów liczników (`%`). |
| `latitude_deg`, `longitude_deg` | `null` | Opcjonalne współrzędne (jeśli brak, pobierane z `/api/config` HA) do klasyfikacji nocnego uśpienia falownika PV. |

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
