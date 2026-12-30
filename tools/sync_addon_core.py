"""Synchronize stdlib-only ``ehx_core`` into ``effihavex_ai/vendor/ehx_core/``.

Allows HAOS Supervisor to build ``effihavex_ai/Dockerfile`` using strictly the
``effihavex_ai/`` directory as its Docker build context, while excluding
old-vision modules that are not part of the L0 MVP Add-on.

Usage:
    python -B tools/sync_addon_core.py          # copy/sync vendor directory
    python -B tools/sync_addon_core.py --check  # verify exact parity (exit 1 on drift)
"""

from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "custom_components" / "effihavex_ai" / "ehx_core"
DST_DIR = ROOT / "effihavex_ai" / "vendor" / "ehx_core"

# Old-vision modules excluded from the lightweight Add-on vendor bundle.
EXCLUDED_MODULES = frozenset({
    "block_studio.py",
    "digital_twin_geometry.py",
    "visual_automation.py",
})


def _source_files() -> dict[str, Path]:
    if not SRC_DIR.is_dir():
        raise FileNotFoundError(f"Canonical ehx_core directory missing: {SRC_DIR}")
    return {
        p.name: p
        for p in sorted(SRC_DIR.glob("*.py"))
        if p.is_file() and p.name not in EXCLUDED_MODULES
    }


def _sha256(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def check_sync() -> list[str]:
    src = _source_files()
    errors: list[str] = []
    if not DST_DIR.is_dir():
        return [f"Vendor directory missing: {DST_DIR}"]
    dst = {p.name: p for p in sorted(DST_DIR.glob("*.py")) if p.is_file()}
    for name in sorted(set(src) - set(dst)):
        errors.append(f"Missing vendored file: {name}")
    for name in sorted(set(dst) - set(src)):
        errors.append(f"Extra/stale vendored file: {name}")
    for name in sorted(set(src) & set(dst)):
        if _sha256(src[name]) != _sha256(dst[name]):
            errors.append(f"Content mismatch: {name}")
    return errors


def sync_vendor() -> int:
    src = _source_files()
    DST_DIR.mkdir(parents=True, exist_ok=True)
    # Remove stale files no longer in source (or newly excluded).
    for existing in list(DST_DIR.glob("*.py")):
        if existing.name not in src:
            existing.unlink()
    for name, src_path in src.items():
        shutil.copyfile(src_path, DST_DIR / name)
    return len(src)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify parity without modifying files")
    args = parser.parse_args(argv)
    if args.check:
        errors = check_sync()
        if errors:
            for err in errors:
                print(f"[DRIFT] {err}", file=sys.stderr)
            return 1
        print(f"OK: {len(_source_files())} vendored ehx_core modules match source.")
        return 0
    count = sync_vendor()
    print(f"Synced {count} ehx_core modules to {DST_DIR.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
