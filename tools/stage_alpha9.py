"""Build isolated internal Alpha.9 staging bundle (dist/staging/0.11.0-alpha.9/).

Never overwrites alpha.1-alpha.8, dist/effihavex-ai-0.11.0*, or dist/manifests/0.11.0/.
"""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
STAGE_VERSION = "0.11.0-alpha.9"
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
    app_files = _zip_tree(app_zip, [
        (ROOT / "deploy" / "home-assistant" / "effihavex_engine", "effihavex_engine"),
        (ROOT / "ehx_worker", "effihavex_engine/ehx_worker"),
        (ROOT / "custom_components" / "effihavex_ai" / "ehx_core", "effihavex_engine/ehx_core"),
    ])
    lan_files = _zip_tree(lan_zip, [
        (ROOT / "ehx_worker", "ehx_worker"),
        (ROOT / "custom_components" / "effihavex_ai" / "ehx_core", "custom_components/effihavex_ai/ehx_core"),
        (ROOT / "deploy" / "home-assistant" / "effihavex_engine" / "Dockerfile", "Dockerfile"),
        (ROOT / "deploy" / "home-assistant" / "effihavex_engine" / "config.template.json", "config.template.json"),
    ])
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
        "views_available": 34,
        "milestone": "Alpha.9 Partial Engineering Milestone — Real WebGL2 GLB/Concave 3D, Full 2D Floor Plan Studio, Notifications, Backtesting, Update Manager, Decision Inspector, Pareto & 13 Universal Fixtures",
        "built_at": datetime.now(UTC).isoformat(),
        "physical_control_supported": False,
        "hardware_qualified": False,
        "artifacts": artifacts,
        "environment_blocked": [
            "Linux pytest-homeassistant harness (Windows lacks POSIX fcntl; WSL2 lacks python3-pip/python3-venv)",
            "Docker/OCI amd64/aarch64 build & smoke test (Docker Desktop stopped)",
            "Intel N100 12 GB RAM 168-hour coexistence soak",
            "Physical hardware qualification",
        ],
    }
    (OUT_DIR / "STAGING_MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (OUT_DIR / "SHA256SUMS.txt").write_text("\n".join(f"{a['sha256']}  {a['name']}" for a in artifacts) + "\n", encoding="utf-8")
    (OUT_DIR / "INSTALL_AND_UPGRADE.md").write_text(
        "# EffiHavex AI 0.11.0-alpha.9 — Install & Upgrade\n\n"
        "1. Backup Home Assistant before installing.\n"
        "2. Extract `effihavex-ai-0.11.0-alpha.9-ha-integration.zip` into `<ha_config>/custom_components/effihavex_ai`.\n"
        "3. Restart Home Assistant and hard-refresh your browser (`Ctrl+Shift+R`).\n"
        "4. SQLite remains schema v4 with additive `notifications` table created via `CREATE TABLE IF NOT EXISTS`.\n"
        "5. Rollback: stop HA, restore previous `custom_components/effihavex_ai` and backup `.sqlite3`.\n",
        encoding="utf-8",
    )
    (OUT_DIR / "CHANGELOG_ALPHA9.md").write_text(
        "# Changelog — 0.11.0-alpha.9\n\n"
        "- Separated `notification-center` from `topology-studio` (34/34 views synced).\n"
        "- Added persistent SQLite `notifications` table, `ehx_core/notifications.py`, and full Notification Center UI.\n"
        "- Upgraded `backtesting.js` (period/strategy/scenario selectors, run/cancel, actual-vs-predicted ribbon, comparison table, JSON export) and `system-versions.js` (installed metadata, compatibility checks, DB backup check, guarded lifecycle buttons, rollback guide).\n"
        "- Replaced box-only 3D renderer with zero-fetch, zero-CDN WebGL2/WebGL1 PBR triangle-mesh engine (`twin-glb-loader.js`, `twin-geometry-mesh.js`, `twin-3d-engine.js`) with real GLB 2.0 binary meshes/materials/textures, ear-clipped concave polygon extrusion, geometric door/window cutouts, configurable roof, section cut plane, transparent walls, perspective/ortho cameras, Möller–Trumbore raycast picking, 13 visualization layers, and concave 2D Canvas fallback.\n"
        "- Upgraded `floor-plan-studio.js` with arbitrary concave polygon drawing, vertex drag/insert/delete, room split, door/window placement, 2-point scale calibration, ortho lock, multi-floor create/rename/duplicate/delete, local background image, inline HA entity picker, JSON import/export, draft/publish/rollback.\n"
        "- Added `data-quality-panel.js`, `decision-inspector.js`, `renderConfidenceRibbonSvg`, `renderThreePhaseSvg`, `renderInteractiveGraphSvg`, `generate_pareto_frontier`, `learn_cross_domain_relationships`, and `tests/test_alpha9_suite.py` (13 universal fixtures).\n",
        encoding="utf-8",
    )
    (OUT_DIR / "KNOWN_LIMITATIONS.md").write_text(
        "# Known Limitations — 0.11.0-alpha.9 (Honest Partial Milestone)\n\n"
        "- `physical_control_supported = false`, `hardware_qualified = false`, `L0` default, non-live write-lock.\n"
        "- Native Linux `pytest-homeassistant` suite blocked (Windows lacks `fcntl`; WSL2 lacks `python3-pip`/`python3-venv`).\n"
        "- S2 MILP optimality gap remains `4.78%–4.87%` at 10 s deadline (latest warmup `0.048741`, `0` violations) vs strict `1.0%` target (documented valid-cut experiments lifted LP `2.847 -> 2.892` without closing wall-clock gap).\n"
        "- Docker `amd64`/`aarch64` worker builds blocked (daemon stopped); Intel N100 168 h soak not executed.\n"
        "- Uploaded GLB binary assets stay in browser memory across reloads (2D floor plan & entity bindings persist via HA).\n",
        encoding="utf-8",
    )
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
