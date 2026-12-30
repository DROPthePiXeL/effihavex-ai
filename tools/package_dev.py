"""Generate private development archives and checksums from source."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import sys
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
DOMAIN = Path("custom_components/effihavex_ai")
APP_SLUG = "effihavex_engine"
APP = Path("deploy/home-assistant") / APP_SLUG
RELEASE = Path("tools/release.json")

if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from custom_components.effihavex_ai.const import CONFIG_MINOR_VERSION, CONFIG_VERSION
from custom_components.effihavex_ai.ehx_core.blocks import BLOCK_GRAPH_SCHEMA_VERSION
from custom_components.effihavex_ai.ehx_core.compute import MODEL_ARTIFACT_SCHEMA_VERSION
from custom_components.effihavex_ai.ehx_core.tariffs import TARIFF_RULE_SCHEMA_VERSION
from custom_components.effihavex_ai.ehx_core.worker_wire import API_VERSION, SCHEMA_VERSION as WIRE_SCHEMA_VERSION
from custom_components.effihavex_ai.storage import _SCHEMA_VERSION as DATABASE_SCHEMA_VERSION
from ehx_worker import ENGINE_VERSION

_PANEL_SUFFIXES = {".json", ".js", ".css", ".png", ".svg", ".webp", ".woff2"}
_APP_FILES = ("Dockerfile", "README.md", "CHANGELOG.md", "DOCS.md", "run.py", "translations/en.yaml", "translations/pl.yaml")


def encoded_json(value: object) -> bytes:
    return (json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


def include(root: Path, pattern: str, suffixes: set[str]) -> dict[str, bytes]:
    """Include regular source files and exclude hidden paths and caches."""
    base = ROOT / root
    entries = {}
    for file in sorted(base.glob(pattern)):
        parts = file.relative_to(base).parts
        if file.suffix in suffixes and file.is_file() and all(
            not part.startswith(".") and part != "__pycache__" for part in parts
        ):
            if file.is_symlink() or base.resolve() != base or base not in file.resolve().parents:
                raise ValueError(f"Unexpected linked source path: {file.relative_to(ROOT)}")
            entries[file.relative_to(ROOT).as_posix()] = file.read_bytes()
    return entries


def app_manifest() -> dict[str, object]:
    """Render the official Supervisor manifest with the engine's version."""
    def unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicated keys in the app manifest")
        return result

    template = json.loads((ROOT / APP / "config.template.json").read_bytes(), object_pairs_hook=unique_keys)
    if "version" in template or template["slug"] != APP_SLUG:
        raise ValueError("The app version and slug must match the engine packaging layout.")
    return {**template, "version": ENGINE_VERSION}


def release_plan() -> tuple[dict[str, dict[str, bytes]], dict[str, object]]:
    shared = include(DOMAIN, "ehx_core/*.py", {".py"})
    native = (
        include(DOMAIN, "*.py", {".py"})
        | include(DOMAIN, "manifest.json", {".json"})
        | include(DOMAIN, "module_status.json", {".json"})
        | include(DOMAIN, "strings.json", {".json"})
        | include(DOMAIN, "translations/*.json", {".json"})
        | include(DOMAIN, "panel/**/*", _PANEL_SUFFIXES)
        | include(DOMAIN, "brand/*", {".png", ".svg"})
        | include(DOMAIN, "brand/icon.txt", {".txt"})
        | shared
    )
    integration = json.loads(native[(DOMAIN / "manifest.json").as_posix()])
    marketplace = (ROOT / "hacs.json").read_bytes()
    engine_sources = include(Path("ehx_worker"), "*.py", {".py"}) | shared
    app = {name: (ROOT / APP / name).read_bytes() for name in _APP_FILES}
    app.update(engine_sources)
    app["config.json"] = encoded_json(app_manifest())
    files = {
        f"effihavex-ai-{integration['version']}-ha-integration.zip": native,
        f"effihavex-engine-{ENGINE_VERSION}-haos-app.zip": {
            f"{APP_SLUG}/{name}": content for name, content in app.items()
        },
        f"effihavex-worker-{ENGINE_VERSION}-standalone-lan-source.zip": {
            "Dockerfile": (ROOT / "Dockerfile").read_bytes(),
            "DEPLOYMENT.md": (ROOT / "docs/DEPLOYMENT.md").read_bytes(),
            **engine_sources,
        },
        f"effihavex-ai-{integration['version']}-private-marketplace-layout.zip": {
            "hacs.json": marketplace,
            "README.md": (ROOT / "deploy/home-assistant/marketplace/README.md").read_bytes(),
            **native,
        },
    }
    frontend = {
        name: sha256(data).hexdigest() for name, data in native.items() if name.startswith(f"{DOMAIN.as_posix()}/panel/")
    }
    catalog = (ROOT / "docs/safety/constraints.json").read_bytes()
    release = json.loads((ROOT / RELEASE).read_bytes())
    status = json.loads(native[(DOMAIN / "module_status.json").as_posix()])
    authoritative_status = (ROOT / "docs" / "MODULE_STATUS.json").read_bytes()
    if native[(DOMAIN / "module_status.json").as_posix()] != authoritative_status:
        raise ValueError("docs/MODULE_STATUS.json and the bundled module_status.json differ")
    build = status["build"]
    if (build["id"] != release["build_id"] or build["product"] != release["product_version"]
            or build["engine"] != ENGINE_VERSION or build["api"] != API_VERSION):
        raise ValueError("The bundled capability registry and release build metadata disagree")
    release.update(
        components={
            "integration": integration["version"],
            "engine": ENGINE_VERSION,
            "home_assistant_config_entry": {"major": CONFIG_VERSION, "minor": CONFIG_MINOR_VERSION},
            "database_schema": DATABASE_SCHEMA_VERSION,
            "block_graph_schema": BLOCK_GRAPH_SCHEMA_VERSION,
            "model_artifact_envelope_schema": MODEL_ARTIFACT_SCHEMA_VERSION,
            "tariff_rule_schema": TARIFF_RULE_SCHEMA_VERSION,
            "device_profile_schema": None,
            "safety_constraint_catalog_schema": json.loads(catalog)["schema_version"],
            "safety_constraint_catalog_sha256": sha256(catalog).hexdigest(),
            "frontend_assets_sha256": sha256(encoded_json(frontend)).hexdigest() if frontend else None,
        },
        compatibility={
            "home_assistant_minimum": json.loads(marketplace)["homeassistant"],
            "compute_protocol_pairs": [{"api_version": API_VERSION, "wire_schema_version": WIRE_SCHEMA_VERSION}],
        },
    )
    return files, release


def archive(path: Path, entries: dict[str, bytes]) -> None:
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as output:
        for name, content in sorted(entries.items()):
            entry = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            entry.create_system = 3  # Store Unix mode bits on every build host.
            entry.compress_type = ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            output.writestr(entry, content)


def checksums(directory: Path, filenames: list[str]) -> str:
    return "".join(f"{sha256((directory / name).read_bytes()).hexdigest()}  {name}\n" for name in sorted(filenames))


def version_file_names(product_version: str) -> tuple[str, str]:
    return (
        f"effihavex-{product_version}-release-manifest.json",
        f"effihavex-{product_version}-SHA256SUMS.txt",
    )


def checkpoint_directory(product_version: str) -> Path:
    """Keep local release validation evidence scoped to its product version."""
    return ROOT / "dist" / "manifests" / product_version


def build() -> None:
    files, release = release_plan()
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    metadata, checksum_name = version_file_names(release["product_version"])
    names = (*files, metadata, checksum_name)
    staged = dist / f".effihavex-build-{uuid4().hex}"
    # Windows moves keep the inherited ACL of the staged file.
    staged.mkdir()
    try:
        for name, entries in files.items():
            archive(staged / name, entries)
        (staged / metadata).write_bytes(encoded_json({**release, "archives": sorted(files)}))
        (staged / checksum_name).write_bytes(checksums(staged, [*files, metadata]).encode("ascii"))
        checkpoint = checkpoint_directory(release["product_version"]) / "BUILD_MANIFEST.json"
        if checkpoint.is_file() and any(
            not (dist / name).is_file() or (staged / name).read_bytes() != (dist / name).read_bytes()
            for name in names
        ):
            raise ValueError("A verified build already uses this identity. Increment the changed component versions.")
        for name in files:
            if name.startswith(("effihavex-engine-", "effihavex-worker-")) and (dist / name).is_file():
                if (staged / name).read_bytes() != (dist / name).read_bytes():
                    raise ValueError(f"{name} already contains different bytes. Increment the engine version.")
        for name in names:
            if not (dist / name).is_file() or (staged / name).read_bytes() != (dist / name).read_bytes():
                (staged / name).replace(dist / name)
            print((dist / name).relative_to(ROOT))
    finally:
        for name in names:
            (staged / name).unlink(missing_ok=True)
        staged.rmdir()


if __name__ == "__main__":
    build()
