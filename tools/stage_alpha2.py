"""Build isolated internal Alpha.2 staging bundle under dist/staging/0.11.0-alpha.2/.

Never touches dist/staging/0.11.0-alpha.1/, dist/effihavex-ai-0.11.0*, or dist/manifests/0.11.0/.
"""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
STAGE_VERSION = "0.11.0-alpha.2"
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


_COMPATIBILITY_MATRIX = """# EffiHavex AI 0.11.0-alpha.2 — Compatibility Matrix

| Component / Device | Mode | Status | Notes |
|---|---|---|---|
| Home Assistant Integration (Tier A only) | Advisory / Monitor | **Verified (source + unit + Chrome E2E)** | Operates without optional worker (`physical_control_supported = false`). |
| HA OS Worker (`effihavex_engine`, `amd64`) | Tier B (optional) | **Environment-blocked (Docker stopped)** | Dockerfile hardened (`USER 65532:65532`, `HEALTHCHECK`). Build on Linux/Docker. |
| HA OS Worker (`effihavex_engine`, `aarch64`) | Tier B (optional) | **Environment-blocked (Docker stopped)** | Listed in `arch: ["amd64", "aarch64"]`; not built locally. |
| LAN Worker Source + OpenSSL mTLS | Tier B (optional) | **Verified in WSL2 Ubuntu (10/10 mTLS)** | Ephemeral mTLS pinning, scope isolation, and offline fail-closed verified. |
| Generic HA Inverter / Power Sensor | Read-only | `schema_compatible` | Works with any `W`/`kW` `sensor.*` entity. |
| Deye SUN-8K-SG04LP3-EU | Read-only | `fixture_tested` | Separate DC (10.4 kW) vs AC (8.0 kW) limit. **0 physically verified devices.** |
| Felicity FLA48314-EU | Read-only | `fixture_tested` | 16.07 kWh / 51.2 V LFP template. **0 physically verified devices.** |
| Chint DTSU666 | Read-only | `fixture_tested` | 3-phase power/V/I/energy template. **0 physically verified devices.** |
| Intel N100 (4C / 12 GB RAM, Frigate) | Target host | **Pending target execution** | Follow `docs/N100_VALIDATION_PROCEDURE.md` + `tools/n100_soak_monitor.py`. |
"""

_INSTALL_AND_ROLLBACK = """# EffiHavex AI 0.11.0-alpha.2 — Install, Rollback & Troubleshooting

> **Non-actuating internal Alpha staging build (`physical_control_supported = false`).**
> Do **not** deploy to production equipment or expect live inverter/battery/heat-pump control.

## 1. Tier A-Only Installation (No Worker Required)
1. Back up Home Assistant `.storage/` and verify you have rollback access.
2. Unzip `ha-integration.zip` so `custom_components/effihavex_ai/` lands under `<HA_CONFIG>/custom_components/effihavex_ai/`.
3. Restart Home Assistant Core.
4. Go to **Settings → Devices & Services → Add Integration → EffiHavex AI**.
5. Choose **Operating mode: `monitor`** (or `advisory`), **Resource profile: `adaptive`** (or `balanced`), and save.
6. Open the **EffiHavex AI** sidebar panel (`Setup wizard`) to map grid, optional battery, forecast, and tariff sensors.

## 2. Optional Tier B Worker (LAN or HA OS App)
- `lan-source.zip` can run standalone on a private host with mutual TLS (see `tests/test_remote_worker.py` verified 10/10 in WSL2 Ubuntu).
- Configure optional `worker_url`, `worker_token`, and mTLS paths (`worker_tls_ca`, `worker_tls_cert`, `worker_tls_key`) in **Settings → EffiHavex AI → Configure**.
- If the worker is offline, `WorkerBridge` opens its circuit breaker and falls back safely to Tier A.

## 3. Rollback
1. Remove the EffiHavex AI integration entry (only entry-scoped SQLite files under `.storage/` are removed by `async_remove_entry`).
2. Restore the previous `custom_components/effihavex_ai/` folder (or delete it).
3. Restart Home Assistant Core.

## 4. Troubleshooting
- **Forecasts show gaps or `insufficient_history`**: verify Recorder records hourly mean statistics for both PV and base-load sensors (14 days recommended).
- **Panel does not load after upgrade**: perform a hard browser refresh (`Ctrl+Shift+R`) so the fingerprinted asset URL reloads.
- **Worker shows `circuit_open`**: check mTLS certificate validity, token, and reachability; Tier A monitoring continues uninterrupted.
- **Export diagnostics safely**: download HA diagnostics JSON (`diagnostics.py` redacts tokens, keys, certs, URL credentials, and coordinates automatically).

## 5. Known Limitations & Reproducible Linux CI Commands
- Docker/OCI build (`amd64`/`aarch64`), Linux `pytest-homeassistant`, Intel N100 168-hour soak, and physical hardware qualification remain **pending**.
- Reproducible Linux CI check:
  ```bash
  python3 -B tools/fast_gate.py --source-only --home-assistant
  python3 -B -m pytest -p no:cacheprovider -q
  python3 -B -m unittest -v tests/test_remote_worker.py
  python3 -B -m tools.benchmark_s2_study
  ```
"""

_CONFIG_PV_ONLY = """# Minimal Configuration Example — Installation A (PV Only, No Battery)

Reference fixture: **6.05 kWp PV**, **6.0 kW inverter**, no battery, **Tier A only** (no worker required).

1. **Integration setup**:
   - Operating mode: `monitor` (read-only) or `advisory` (recommendations only)
   - Resource profile: `low` or `balanced`
   - Leave optional worker URL/token/TLS fields empty.
2. **Settings (Advisor)**:
   - Grid source type: `signed` (or `split` if separate import/export meters exist)
   - Strategy: `flexible_load`
   - Flexible load power: e.g., `2.0 kW`, margin: `0.2 kW`, max age: `90 s`
3. **Forecasts**:
   - PV sensor: your inverter AC power sensor (`W` or `kW`)
   - Base load sensor: separate house consumption sensor (excluding controlled load)
   - Optional weather entity: `weather.home` (local `cloud_coverage` only)
4. **Tariffs**:
   - Create a PLN profile using manual rates or verified HA price entities.
   - Polish net-billing reference: `rce_2025` (from 2025-02-01, 1.23×, 30% cap, 12m FIFO) or `rcem_2025` (installations ≤ 2024-06-30, 1.23×, 20% cap). Verify against supplier contract.
"""

_CONFIG_DEYE = """# Configuration Example — Installation B (Deye + Felicity + DTSU666, Read-Only)

Reference fixture: **10.8 kWp DC PV**, **Deye SUN-8K-SG04LP3-EU** (AC clip **8.0 kW**), **Felicity FLA48314-EU** (16.07 kWh / 51.2 V LFP), **Chint DTSU666** (3-phase), 16 kW grid limit.

> **Read-only mapping only.** Zero Modbus register addresses are hardcoded; zero device commands are issued.

1. **Integration setup**:
   - Operating mode: `advisory` (recommendations only)
   - Resource profile: `adaptive` (safe for shared Intel N100 + Frigate)
2. **Settings (Advisor)**:
   - Strategy: `battery`
   - Grid source type: `split` (preferred when DTSU666 exposes separate import/export power sensors) or `signed`
   - Battery capacity: `16.07 kWh`, min SOC: `20%`, max SOC: `90%`
   - Max charge / discharge: `8.0 kW` / `8.0 kW`, charge efficiency: `0.92`, discharge efficiency: `0.92`
3. **Battery Health (optional BMS mapping in `Battery health` view)**:
   - Map your integration's actual `sensor.*` entities for `soc_pct`, `bms_soh_pct`, `voltage_v`, `current_a`, `temperature_c`, `cycle_count`.
4. **Meter Intelligence (optional 3-phase mapping in `Meter intelligence` view)**:
   - Map your DTSU666 `sensor.*` entities for `l1_kw`, `l2_kw`, `l3_kw`, `l1_v`, `l2_v`, `l3_v`, `total_active_kw`, `imported_kwh`, `exported_kwh`.
5. **DC vs AC reminder**:
   - Peak DC array (10.8 kWp) is automatically clipped at the Deye AC inverter rating (8.0 kW) inside the reference profile.
"""


def main() -> None:
    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    ha_zip = OUT_DIR / "ha-integration.zip"
    app_zip = OUT_DIR / "haos-app.zip"
    lan_zip = OUT_DIR / "lan-source.zip"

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
        "built_at": datetime.now(UTC).isoformat(),
        "physical_control_supported": False,
        "release_channel": "internal-alpha-staging",
        "artifacts": artifacts,
        "docs": sorted(docs.keys()),
        "verified_checks": [
            "Fast Gate --source-only",
            "Python unit/worker/optimizer suite (.venv)",
            "test_local_assistant.py (.venv-ha HA 2026.12.2)",
            "Live OpenSSL mTLS tests/test_remote_worker.py (WSL2 Ubuntu, 10/10)",
            "Frontend Node unit tests (14 tests)",
            "Chrome Headless E2E (desktop + 320px mobile)",
        ],
        "environment_blocked": [
            "Linux pytest-homeassistant harness (6 test_ha_*.py modules; Windows lacks fcntl)",
            "Docker/OCI image build & smoke test (amd64 & aarch64; Docker Desktop stopped)",
            "Intel N100 12 GB RAM 168-hour coexistence soak",
            "Physical hardware validation (Deye/Felicity/DTSU666)",
        ],
    }
    (OUT_DIR / "STAGING_MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    sums = "\n".join(f"{a['sha256']}  {a['name']}" for a in artifacts) + "\n"
    (OUT_DIR / "SHA256SUMS.txt").write_text(sums, encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
