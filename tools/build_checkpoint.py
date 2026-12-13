"""Publish local-only build evidence and mirror the authoritative module registry."""

import argparse
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path

from tools.package_dev import DOMAIN, ROOT, checkpoint_directory, encoded_json, release_plan, version_file_names

_REGISTRY = ROOT / DOMAIN / "module_status.json"
_STATUSES = {"PASS", "FAIL", "NOT RUN"}


def read_gate(path: Path) -> dict:
    report = json.loads(path.read_bytes())
    if (report.get("schema_version") != 1 or report.get("status") != "PASS"
            or report.get("scope") not in {"source", "release", "ha"}):
        raise ValueError(f"{path.name} is not a passing Fast Gate report")
    checks = [
        {"id": item["id"], "status": item["status"], "required": item["required"]}
        for item in report["checks"]
    ]
    if not checks or any(
        item["status"] not in _STATUSES or item["status"] == "FAIL"
        or item["required"] and item["status"] != "PASS" for item in checks
    ):
        raise ValueError(f"{path.name} is missing applicable evidence")
    return {"scope": report["scope"], "status": report["status"], "checks": checks}


def mirror_status(registry: dict) -> None:
    (ROOT / "docs" / "MODULE_STATUS.json").write_bytes(encoded_json(registry))


def write_manifest(registry: dict, reports: list[dict]) -> Path:
    if "release" not in {report["scope"] for report in reports}:
        raise ValueError("the final checkpoint requires the release Fast Gate")
    archives, release = release_plan()
    dist = ROOT / "dist"
    metadata, sums = version_file_names(release["product_version"])
    integration = next(name for name in archives if name.endswith("-ha-integration.zip"))
    artifacts = [
        {"path": f"dist/{name}", "sha256": sha256((dist / name).read_bytes()).hexdigest()}
        for name in (*archives, metadata, sums)
    ]
    manifest = {
        **release,
        "schema_version": 1,
        "build_timestamp_utc": datetime.fromtimestamp((dist / integration).stat().st_mtime, UTC).isoformat(),
        "git_revision": registry["build"]["git_revision"],
        "artifacts": artifacts,
        "fast_gate": reports,
        "home_assistant_target": release["compatibility"]["home_assistant_minimum"],
        "capabilities": {
            "modules": {module["id"]: module["implementation_status"] for module in registry["modules"]},
            "functional_views": [view["id"] for view in registry["views"] if view["available"]],
        },
        "validation_limits": ["Owner installation unverified", "Shared N100 qualification pending",
                              "Container image build and 168-hour endurance pending"],
        "restart_required": True,
    }
    destination = checkpoint_directory(release["product_version"]) / "BUILD_MANIFEST.json"
    data = encoded_json(manifest)
    if destination.exists() and destination.read_bytes() != data:
        raise ValueError("Cannot replace the verified build manifest with different evidence")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--embed-source-gate", type=Path, help="Record a pre-build source check in the native ZIP")
    group.add_argument("--record-gates", nargs="+", type=Path, help="Record verified archive evidence")
    group.add_argument("--mirror-status", action="store_true", help="Regenerate docs/MODULE_STATUS.json")
    args = parser.parse_args()
    registry = json.loads(_REGISTRY.read_bytes())
    if args.embed_source_gate:
        gate = read_gate(args.embed_source_gate)
        if gate["scope"] != "source":
            raise ValueError("only a source Fast Gate can be embedded before packaging")
        registry["fast_gate"] = gate
        _REGISTRY.write_bytes(encoded_json(registry))
    if args.record_gates:
        print(write_manifest(registry, [read_gate(path) for path in args.record_gates]).relative_to(ROOT))
    mirror_status(registry)


if __name__ == "__main__":
    main()
