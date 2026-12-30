"""Build isolated internal Alpha.8 staging bundle (dist/staging/0.11.0-alpha.8/).

Never overwrites alpha.1-alpha.7, dist/effihavex-ai-0.11.0*, or dist/manifests/0.11.0/.
"""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
STAGE_VERSION = "0.11.0-alpha.8"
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
        "sqlite_schema_version": 4,
        "milestone": "Alpha.8 Completion, Visual Fidelity, WebGL 3D Digital Twin & 2D Floor Plan Studio",
        "built_at": datetime.now(UTC).isoformat(),
        "physical_control_supported": False,
        "hardware_qualified": False,
        "artifacts": artifacts,
        "environment_blocked": [
            "Linux pytest-homeassistant harness (Windows lacks POSIX fcntl; WSL2 lacks pytest/HA)",
            "Docker/OCI amd64/aarch64 build & smoke test (Docker Desktop stopped)",
            "Intel N100 12 GB RAM 168-hour coexistence soak",
            "Physical hardware qualification",
        ],
    }
    (OUT_DIR / "STAGING_MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (OUT_DIR / "SHA256SUMS.txt").write_text(
        "\n".join(f"{a['sha256']}  {a['name']}" for a in artifacts) + "\n",
        encoding="utf-8",
    )
    (OUT_DIR / "INSTALL_AND_UPGRADE.md").write_text(
        "# EffiHavex AI 0.11.0-alpha.8 — Install & Upgrade\n\n"
        "1. Extract `effihavex-ai-0.11.0-alpha.8-ha-integration.zip` into `<ha_config>/custom_components/effihavex_ai`.\n"
        "2. Restart Home Assistant and hard-refresh your browser (`Ctrl+Shift+R`).\n"
        "3. SQLite operational DB automatically migrates from v3 to v4 inside a single transaction (`config_versions`, `safety_audit_log`, `automation_rules`, `calibration_versions`, `building_decisions`).\n"
        "4. Rollback: stop HA, restore previous `custom_components/effihavex_ai` and backup `.sqlite3`.\n",
        encoding="utf-8",
    )
    (OUT_DIR / "CHANGELOG_ALPHA8.md").write_text(
        "# Changelog — 0.11.0-alpha.8\n\n"
        "- Global Basic/Expert mode switch, breadcrumbs, quick search, notifications popover, contextual help, collapsible sidebar.\n"
        "- Real lazy client-side WebGL 3D Digital Twin (`twin-3d-engine.js`) with binary GLB/glTF 2.0 parser, exploded floor view, camera presets, overlays, and 2D Canvas fallback.\n"
        "- Interactive 2D Floor Plan Studio (`floor-plan-studio.js`) with rooms, equipment, multi-floor, snap-to-grid, undo/redo, area/volume calculation, and Auto-3D Preview.\n"
        "- Room Intelligence (`room-intelligence.js`) with schematic fallback and zero fabricated sensors.\n"
        "- Interactive Pareto, Scatter, Hydraulic, and Fuel topology SVGs; Global Relationship Graph card.\n"
        "- All 33 route screenshots + Visual Traceability Matrix + measured dev-host benchmark.\n",
        encoding="utf-8",
    )
    (OUT_DIR / "KNOWN_LIMITATIONS.md").write_text(
        "# Known Limitations — 0.11.0-alpha.8\n\n"
        "- `physical_control_supported = false` and `hardware_qualified = false`.\n"
        "- Linux `pytest-homeassistant`, Docker/OCI builds, Intel N100 168 h soak, and physical hardware qualification remain environment-blocked.\n"
        "- WebGL 3D engine uses lightweight prism extrusion & GLB metadata node binding (no external PBR texture/shader downloads).\n",
        encoding="utf-8",
    )
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
