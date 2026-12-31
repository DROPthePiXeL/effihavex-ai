"""Build the native-only L0 archive. Source product version and prior releases stay intact."""
from __future__ import annotations

import argparse
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "custom_components/effihavex_ai/"
SOURCE = ROOT / PREFIX
VERSION = "0.11.0-alpha.12"
OUT = ROOT / "dist/staging" / VERSION


def contents(version, gate_report=None):
    files = {}
    gate_path = Path(gate_report) if gate_report else (ROOT / "docs/haos/alpha12/fast-gate-source.json")
    for pattern in ("*.py", "ehx_core/*.py", "panel/*.js", "panel/*.css", "translations/*.json",
                    "strings.json", "manifest.json", "module_status.json", "brand/icon.txt"):
        for path in sorted(SOURCE.glob(pattern)):
            assert path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(SOURCE.resolve())
            name = path.relative_to(SOURCE).as_posix()
            assert not name.startswith((".", "test_"))
            content = path.read_bytes()
            if name in ("manifest.json", "module_status.json"):
                doc = json.loads(content)
                if name == "manifest.json":
                    assert doc["domain"] == "effihavex_ai" and doc["config_flow"] and not doc["requirements"]
                    doc["version"] = version
                else:
                    doc["build"].update(product=version, id=version)
                    for module in doc["modules"]:
                        module["build_id"] = version
                    gate = json.loads(gate_path.read_bytes())
                    assert gate["status"] == "PASS" and gate["scope"] == "source"
                    doc["fast_gate"] = {"status": "PASS", "scope": "source", "checks": [
                        {k: check[k] for k in ("id", "status", "required")} for check in gate["checks"]
                    ]}
                content = (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode()
            files[PREFIX + name] = content
    return files


def verify(archive, files):
    with zipfile.ZipFile(archive) as z:
        assert not z.testzip() and sorted(z.namelist()) == sorted(files)
        assert all(z.read(path) == body for path, body in files.items())
        required = {"__init__.py", "config_flow.py", "observer.py", "translations/en.json", "translations/pl.json",
                    "panel/observer.js", "panel/advisory-panel.js", "ehx_core/observer_series.py",
                    "worker_settings.py", "worker_trial.py", "panel/charts.js", "panel/resources.js"}
        for path, body in files.items():
            if path.endswith(".py"):
                compile(body, path, "exec")
            elif path.endswith(".json"):
                json.loads(body)
            elif path.endswith(".js"):
                for asset in re.findall(r"""["'](?:\./)?([\w-]+\.(?:js|css))["']""", body.decode()):
                    required.add("panel/" + asset)
        assert all(PREFIX + name in files for name in required), sorted(
            name for name in required if PREFIX + name not in files
        )


def main():
    if not __debug__:
        raise SystemExit("Package validation requires assertions enabled")
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--version", default=VERSION)
    parser.add_argument("--gate-report", type=Path, default=None)
    args = parser.parse_args()
    version = args.version
    out = ROOT / "dist/staging" / version
    files = contents(version, args.gate_report)
    archive = out / f"effihavex-ai-{version}-ha-integration.zip"
    if not args.check:
        out.mkdir(exist_ok=False, parents=True)
        with zipfile.ZipFile(archive, "x") as z:
            for name, body in sorted(files.items()):
                z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), body, compress_type=zipfile.ZIP_DEFLATED)
    verify(archive, files)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    report = {"version": version, "path": archive.relative_to(ROOT).as_posix(), "sha256": digest,
              "bytes": archive.stat().st_size, "files": len(files), "panel_assets": sum("/panel/" in n for n in files)}
    if not args.check:
        with (out / "artifact.json").open("x", encoding="utf-8") as stream:
            json.dump(dict(report, built_at=datetime.now(UTC).isoformat()), stream, indent=2)
        (out / "SHA256SUMS").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
    else:
        saved = json.loads((out / "artifact.json").read_bytes())
        assert all(saved[k] == v for k, v in report.items())
    print(json.dumps(report))


if __name__ == "__main__":
    main()
