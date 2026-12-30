"""Build isolated internal Alpha.3 (WP10 Universal Building Management) staging bundle.

Outputs strictly to dist/staging/0.11.0-alpha.3/. Never touches alpha.1, alpha.2,
dist/effihavex-ai-0.11.0*, or dist/manifests/0.11.0/.
"""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
STAGE_VERSION = "0.11.0-alpha.3"
OUT_DIR = ROOT / "dist" / "staging" / STAGE_VERSION

_EXCLUDE_PARTS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
_EXCLUDE_SUFFIXES = {".pyc", ".pyo"}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _zip_tree(archive_path: Path, sources: list[tuple[Path, str]]) -> int:
    count = 0
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for src, arc_prefix in sources:
            if src.is_file():
                zf.write(src, arc_prefix)
                count += 1
                continue
            for item in sorted(src.rglob("*")):
                if not item.is_file():
                    continue
                if any(part in _EXCLUDE_PARTS for part in item.parts) or item.suffix in _EXCLUDE_SUFFIXES:
                    continue
                rel = item.relative_to(src).as_posix()
                zf.write(item, f"{arc_prefix}/{rel}" if arc_prefix else rel)
                count += 1
    return count


_COMPATIBILITY_MATRIX = """# EffiHavex AI 0.11.0-alpha.3 — Compatibility Matrix

| Component / Domain | Mode | Status | Notes |
|---|---|---|---|
| Home Assistant Integration (Tier A only) | Multi-utility BMS (advisory) | **Verified (Fast Gate + pytest + Chrome E2E)** | Works without PV, battery, heat pump, EV, or worker (`physical_control_supported = false`). |
| Universal Building Model & Multi-Utility Core | `ehx_core` stdlib-only | **Verified (unit tests)** | Building/Floor/Room/Device/14 typed relations, Water, Gas/Fuel, Comfort, Lighting, Anomalies, L0–L3 Dry-Run. |
| Panel Frontend (18 native ESM assets) | Zero-build Warm Sand & Indigo | **Verified (16+ Node tests + Chrome E2E + screenshots)** | Dynamic `_discover_asset_files()` eliminates lazy-asset HTTP 404 in real Home Assistant. |
| HA OS Worker (`effihavex_engine`, `amd64`) | Tier B (optional) | **Environment-blocked (Docker stopped)** | Hardened non-root Dockerfile (`USER 65532:65532`, `HEALTHCHECK`). Build on Linux/Docker. |
| HA OS Worker (`effihavex_engine`, `aarch64`) | Tier B (optional) | **Environment-blocked (Docker stopped)** | Listed in `arch: ["amd64", "aarch64"]`; not built locally. |
| LAN Worker Source + OpenSSL mTLS | Tier B (optional) | **Verified in WSL2 Ubuntu (10/10 mTLS)** | Ephemeral mTLS pinning, scope isolation, and offline fail-closed verified. |
| Non-PV / Gas / Water Residential Building | Read-only | **Supported (Tier A only)** | Battery/PV/EV modules automatically report `not_applicable`. |
| Generic HA Inverter / Power Sensor | Read-only | `schema_compatible` | Works with any `W`/`kW` `sensor.*` entity. |
| Deye SUN-8K-SG04LP3-EU | Read-only | `fixture_tested` | DC (10.4 kW) vs AC (8.0 kW) limit. **0 physically verified devices.** |
| Felicity FLA48314-EU | Read-only | `fixture_tested` | 16.07 kWh / 51.2 V LFP template. **0 physically verified devices.** |
| Chint DTSU666 | Read-only | `fixture_tested` | 3-phase power/V/I/energy template. **0 physically verified devices.** |
| Intel N100 (4C / 12 GB RAM, Frigate) | Target host | **Pending target execution** | Follow `docs/N100_VALIDATION_PROCEDURE.md` + `tools/n100_soak_monitor.py`. |
"""

_INSTALL_AND_ROLLBACK = """# EffiHavex AI 0.11.0-alpha.3 — Install, Rollback & Troubleshooting

> **Non-actuating internal Alpha staging build (`physical_control_supported = false`).**
> Physical control (`L3`) is permanently locked in development builds. Do **not** deploy directly to unattended production equipment.

## 1. Tier A-Only Installation (No Worker, No PV/Battery Required)
1. Back up Home Assistant `.storage/` and verify rollback access.
2. Unzip `effihavex-ai-0.11.0-alpha.3-ha-integration.zip` so `custom_components/effihavex_ai/` lands at `<HA_CONFIG>/custom_components/effihavex_ai/`.
3. Restart Home Assistant Core.
4. Go to **Settings → Devices & Services → Add Integration → EffiHavex AI**.
5. Choose **Operating mode: `monitor`** (or `advisory`), **Resource profile: `adaptive`** (or `balanced`), and save.
6. Hard-refresh your browser (`Ctrl+Shift+R`) and open **EffiHavex AI → Setup wizard** (6-stage resumable Building Onboarding).

## 2. Optional Tier B Worker (LAN or HA OS App)
- `effihavex-ai-0.11.0-alpha.3-lan-worker-source.zip` can run standalone on an isolated host with mutual TLS (verified 10/10 in WSL2 Ubuntu).
- Configure optional `worker_url`, `worker_token`, and mTLS paths (`worker_tls_ca`, `worker_tls_cert`, `worker_tls_key`) in **Settings → EffiHavex AI → Configure**.
- If the worker is absent or offline, core building monitoring and advisory continue in Tier A.

## 3. Rollback
1. Remove the EffiHavex AI integration entry (only entry-scoped SQLite files under `.storage/` are removed by `async_remove_entry`).
2. Restore the previous `custom_components/effihavex_ai/` folder (or delete it).
3. Restart Home Assistant Core.

## 4. Troubleshooting
- **Lazy views fail to load after upgrade**: perform a hard refresh (`Ctrl+Shift+R`). Alpha.3 dynamically serves every `.js`/`.css` file in `panel/` with content-hashed URLs.
- **Discovery returns few candidates**: verify entities have valid Home Assistant `unit_of_measurement` (`W`, `kW`, `%`, `m³`, `L/min`, `ppm`, `°C`, `lx`) and `device_class`. Ambiguous meters are never silently auto-assigned.
- **Advanced settings**: low-level parameters (`margin_kw`, `max_age_seconds`) are tucked inside **Advanced settings (expert)** in the System view; defaults work safely for most homes.
- **Missing visual mockups disclosure**: reference mockups `Przegląd@2x.png` and `Modele i zasoby@2x.png` were absent from the workspace; UI follows `docs/branding/tokens.json` and `SPECIFICATION_UPDATE_003.md` Section 8.

## 5. Reproducible Linux CI Commands
```bash
python3 -B tools/fast_gate.py --source-only --home-assistant
python3 -B -m pytest -p no:cacheprovider -q
python3 -B -m unittest -v tests/test_remote_worker.py
node --preserve-symlinks-main --test tests/frontend/advisory-panel.test.mjs
```
"""

_CONFIG_NON_PV = """# Configuration Example 1 — Non-PV Building (Gas / Water / Comfort, Tier A Only)

For apartments or homes **without** photovoltaic panels, battery storage, heat pump, or worker.

1. **Integration setup**:
   - Operating mode: `monitor` (read-only)
   - Resource profile: `ultra_low` or `low`
   - Leave optional Tier B worker fields empty.
2. **6-Stage Setup Wizard**:
   - **Stage 1 (Building)**: Type `apartment` or `detached_house`, heating `gas_boiler` or `district_heat`, active utilities: `electricity`, `water`, `gas`. Import Home Assistant floors and areas.
   - **Stage 2 (Installations)**: Add `electricity_meter`, `water_meter`, `gas_meter`, and `comfort_room` devices (PV/Battery/EV stay omitted and resolve as `not_applicable`).
   - **Stage 3 (Mapping)**: Bind `sensor.*` entities for water volume (`m³`), optional flow (`L/min`), gas volume (`m³`), room temp/humidity/CO₂.
   - **Stage 4 (Utility costs)**: Enter water/wastewater prices and optional gas conversion factor (`kWh/m³` from supplier bill — never invented by the software).
   - **Stage 5 (Goals & comfort)**: Preset `balanced` or `comfort`, indoor temperature bounds e.g. `19–24 °C`.
   - **Stage 6 (Readiness)**: Save configuration. Open **Building overview** and **Health center**.
"""

_CONFIG_PV_ONLY = """# Configuration Example 2 — Installation A (PV Only, No Battery)

Reference fixture: **6.05 kWp PV**, **6.0 kW inverter**, no battery, **Tier A only** (no worker required).

1. **Integration setup**:
   - Operating mode: `monitor` or `advisory`
   - Resource profile: `low` or `balanced`
   - Leave optional worker URL/token/TLS fields empty.
2. **6-Stage Setup Wizard**:
   - Utilities: `electricity`, `solar_pv` (plus `water`/`gas` if metered).
   - Installations: `electricity_meter`, `pv_inverter`, optional `flexible_appliance` (`capabilities: ["flexible_load"]`).
3. **Tariffs & Forecasts**:
   - Create a PLN profile using manual rates or verified HA price entities.
   - Polish net-billing reference: `rce_2025` (from 2025-02-01, 1.23×, 30% cap, 12m FIFO) or `rcem_2025` (≤ 2024-06-30, 1.23×, 20% cap). Verify against supplier contract.
   - Map PV AC power (`W`/`kW`), separate base load, and optional `weather.home`.
"""

_CONFIG_DEYE = """# Configuration Example 3 — Installation B (Deye + Felicity + DTSU666, Read-Only)

Reference fixture: **10.8 kWp DC PV**, **Deye SUN-8K-SG04LP3-EU** (AC clip **8.0 kW**), **Felicity FLA48314-EU** (16.07 kWh / 51.2 V LFP), **Chint DTSU666** (3-phase), 16 kW grid limit.

> **Read-only mapping only.** Zero Modbus register addresses are hardcoded; zero device commands are issued (`physical_control_supported = false`).

1. **Integration setup**:
   - Operating mode: `advisory` (recommendations only)
   - Resource profile: `adaptive` (safe for shared Intel N100 + Frigate)
2. **Advisor & Building Model**:
   - Legacy advisor strategy: `battery` (grid source `split` preferred with DTSU666, capacity `16.07 kWh`, SOC `20–90%`, charge/discharge `8.0 kW`, efficiency `0.92`).
   - In the 6-stage wizard, link `electricity_meter` (DTSU666), `pv_inverter` (Deye), and `battery_storage` (Felicity) to the building node and verify edges in **Digital Twin**.
3. **Optional Telemetry Maps**:
   - **Battery Health**: `soc_pct`, `bms_soh_pct`, `voltage_v`, `current_a`, `temperature_c`, `cycle_count`.
   - **Meter Intelligence**: `l1_kw`, `l2_kw`, `l3_kw`, `l1_v`, `l2_v`, `l3_v`, `total_active_kw`, `imported_kwh`, `exported_kwh`.
"""


def main() -> None:
    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    ha_zip = OUT_DIR / f"effihavex-ai-{STAGE_VERSION}-ha-integration.zip"
    app_zip = OUT_DIR / f"effihavex-ai-{STAGE_VERSION}-haos-worker-app.zip"
    lan_zip = OUT_DIR / f"effihavex-ai-{STAGE_VERSION}-lan-worker-source.zip"

    ha_files = _zip_tree(
        ha_zip,
        [(ROOT / "custom_components" / "effihavex_ai", "custom_components/effihavex_ai")],
    )
    app_files = _zip_tree(
        app_zip,
        [
            (ROOT / "deploy" / "home-assistant" / "effihavex_engine", "effihavex_engine"),
            (ROOT / "ehx_worker", "effihavex_engine/ehx_worker"),
            (ROOT / "custom_components" / "effihavex_ai" / "ehx_core", "effihavex_engine/ehx_core"),
        ],
    )
    lan_files = _zip_tree(
        lan_zip,
        [
            (ROOT / "ehx_worker", "ehx_worker"),
            (ROOT / "custom_components" / "effihavex_ai" / "ehx_core", "custom_components/effihavex_ai/ehx_core"),
            (ROOT / "deploy" / "home-assistant" / "effihavex_engine" / "Dockerfile", "Dockerfile"),
            (ROOT / "deploy" / "home-assistant" / "effihavex_engine" / "config.template.json", "config.template.json"),
        ],
    )

    docs = {
        "COMPATIBILITY_MATRIX.md": _COMPATIBILITY_MATRIX,
        "INSTALL_AND_ROLLBACK.md": _INSTALL_AND_ROLLBACK,
        "CONFIG_EXAMPLE_NON_PV_BUILDING.md": _CONFIG_NON_PV,
        "CONFIG_EXAMPLE_PV_ONLY.md": _CONFIG_PV_ONLY,
        "CONFIG_EXAMPLE_DEYE_FELICITY_DTSU666.md": _CONFIG_DEYE,
    }
    for name, body in docs.items():
        (OUT_DIR / name).write_text(body, encoding="utf-8")

    artifacts = [
        {"name": ha_zip.name, "files": ha_files, "bytes": ha_zip.stat().st_size, "sha256": _sha256(ha_zip), "status": "source_and_e2e_verified"},
        {"name": app_zip.name, "files": app_files, "bytes": app_zip.stat().st_size, "sha256": _sha256(app_zip), "status": "environment_blocked_docker"},
        {"name": lan_zip.name, "files": lan_files, "bytes": lan_zip.stat().st_size, "sha256": _sha256(lan_zip), "status": "wsl_mtls_verified"},
    ]
    manifest = {
        "schema_version": 1,
        "staging_version": STAGE_VERSION,
        "product_version": "0.11.0",
        "worker_version": "0.4.6",
        "milestone": "WP10 Universal Building Management Platform",
        "built_at": datetime.now(UTC).isoformat(),
        "physical_control_supported": False,
        "release_channel": "internal-alpha-staging",
        "artifacts": artifacts,
        "docs": sorted(docs.keys()),
        "missing_visual_references": ["Przegląd@2x.png", "Modele i zasoby@2x.png"],
        "verified_checks": [
            "Fast Gate --source-only (189 Python files, 18 panel assets)",
            "Full pytest suite (.venv)",
            "WP10 building model & multi-utility tests (9 passed)",
            "test_local_assistant.py (.venv-ha HA 2026.12.2)",
            "Live OpenSSL mTLS tests/test_remote_worker.py (WSL2 Ubuntu, 10/10)",
            "Frontend Node unit tests (16 tests)",
            "Chrome Headless E2E (desktop + 320px mobile) + 6 WP10 screenshots",
        ],
        "environment_blocked": [
            "Linux pytest-homeassistant harness (Windows lacks fcntl)",
            "Docker/OCI image build & smoke test (amd64 & aarch64; Docker Desktop stopped)",
            "Intel N100 12 GB RAM 168-hour coexistence soak",
            "Physical hardware validation (Deye/Felicity/DTSU666/water/gas/comfort sensors)",
        ],
    }
    (OUT_DIR / "STAGING_MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    sums = "\n".join(f"{a['sha256']}  {a['name']}" for a in artifacts) + "\n"
    (OUT_DIR / "SHA256SUMS.txt").write_text(sums, encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
