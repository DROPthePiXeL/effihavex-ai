"""Build isolated internal Alpha.4 (WP11 Universal Discovery, Isolation & UI Redesign) staging bundle.

Outputs strictly to dist/staging/0.11.0-alpha.4/. Never touches alpha.1, alpha.2, alpha.3,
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
STAGE_VERSION = "0.11.0-alpha.4"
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


_RELEASE_NOTES = """# EffiHavex AI 0.11.0-alpha.4 — WP11 Release Notes

> **Non-actuating internal Alpha staging build (`physical_control_supported = false`, `L3` locked).**

## Key Fixes & Capabilities (WP11)
- **Strict Reference Installation Isolation**: Live `device_profiles` excludes lab reference scenarios by default (`include_lab_fixtures=False`). Non-destructive contamination detection, repair preview, and quarantine endpoints added (`building/repair_preview`, `building/repair_apply`).
- **Unified Discovery Engine (`building_discovery_core.py`)**: Groups Device Registry entities, supports virtual/template/YAML entities not in Device Registry, discovers `weather.*` and outdoor temperature sensors, infers typed relationships (`confirmed=False`), prevents duplicates, and preserves manually confirmed overrides across rescans.
- **7-Stage Guided Configuration Wizard**: Discovery -> Installations -> Entity Mapping -> Equipment Parameters -> Costs & Tariffs -> Goals -> Per-Module Readiness (with repair preview).
- **Missing-Data Semantics & Dark-Mode Contrast**: Fixed Energy Flow (`renderEnergyFlowSvg`) so absent PV/battery are hidden instead of displaying `0.00 kW`, removed broken `--ehx-surface` token in favor of `--ehx-card-background` / `--ehx-text-primary`, fixed `#building-overview-slot` repetition outside `overview`.
- **Shared Localization (`panel/i18n.js`)**: Eliminates raw backend enum names and mixed PL/EN labels across WP10/WP11 views.
- **Cross-Domain Engine (`cross_domain.py`)**: Normalized multi-objective scoring with hard constraints first + 6 vertical slices (heat/price shift, heat/ventilation CO₂ floor, PV/DHW, occupancy/lighting, water/DHW energy, equipment lifetime guard).
- **Worker Probe & Thermal Curve**: Interactive Tier B probe button (`resources-compute`) and SVG heat-loss curve + outdoor sensor selector (`thermal-intelligence`).
"""


def main() -> None:
    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    ha_zip = OUT_DIR / f"effihavex-ai-{STAGE_VERSION}-ha-integration.zip"
    app_zip = OUT_DIR / f"effihavex-ai-{STAGE_VERSION}-haos-worker-app.zip"
    lan_zip = OUT_DIR / f"effihavex-ai-{STAGE_VERSION}-lan-worker-source.zip"

    ha_files = _zip_tree(ha_zip, [(ROOT / "custom_components" / "effihavex_ai", "custom_components/effihavex_ai")])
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
    (OUT_DIR / "RELEASE_NOTES.md").write_text(_RELEASE_NOTES, encoding="utf-8")

    artifacts = [
        {"name": ha_zip.name, "files": ha_files, "bytes": ha_zip.stat().st_size, "sha256": _sha256(ha_zip)},
        {"name": app_zip.name, "files": app_files, "bytes": app_zip.stat().st_size, "sha256": _sha256(app_zip)},
        {"name": lan_zip.name, "files": lan_files, "bytes": lan_zip.stat().st_size, "sha256": _sha256(lan_zip)},
    ]
    manifest = {
        "schema_version": 1,
        "staging_version": STAGE_VERSION,
        "product_version": "0.11.0",
        "worker_version": "0.4.6",
        "milestone": "WP11 Universal Discovery, Reference Isolation & UI Redesign",
        "built_at": datetime.now(UTC).isoformat(),
        "physical_control_supported": False,
        "artifacts": artifacts,
        "environment_blocked": [
            "Linux pytest-homeassistant harness (Windows lacks POSIX fcntl)",
            "Docker/OCI image build & smoke test (Docker Desktop stopped)",
            "Intel N100 12 GB RAM 168-hour coexistence soak",
            "Physical hardware qualification",
        ],
    }
    (OUT_DIR / "STAGING_MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (OUT_DIR / "SHA256SUMS.txt").write_text(
        "\n".join(f"{a['sha256']}  {a['name']}" for a in artifacts) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
