"""Fail if an expected HA module is absent, skipped, empty or has a failed test."""
from __future__ import annotations

import argparse
from hashlib import sha256
from datetime import UTC, datetime
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile
from xml.etree import ElementTree

REQUIRED = (
    "test_advisory_history", "test_forecast_history", "test_ha_block_studio", "test_ha_integration",
    "test_ha_learning", "test_ha_shadow", "test_local_assistant", "test_ha_commissioning",
    "test_ha_observer_history", "test_observer_isolation_ha", "test_ha_glb_store",
    "test_ha_worker_trial", "test_ha_trial_options",
    "test_ha_import_forecast", "test_ha_proposals",
)
ARGS = ["-m", "pytest", "-p", "no:cacheprovider", "-p", "no:respx", "-o", "asyncio_mode=auto",
        "-o", "asyncio_default_fixture_loop_scope=function", "-q", "--tb=short", "--show-capture=no",
        "--disable-warnings", "-rs"]


def run(modules, directory=None):
    paths = [f"tests/{m}.py" for m in modules]
    with tempfile.TemporaryDirectory() as temp:
        report = Path(temp, "result.xml")
        proc = subprocess.run([sys.executable, "-B", *ARGS, *paths, "--junitxml", str(report)],
                              cwd=directory, env={**os.environ, "PYTHONPATH": "", "PYTHONNOUSERSITE": "1"},
                              capture_output=True, text=True, timeout=360)
        cases = ElementTree.parse(report).findall(".//testcase") if report.exists() else []
        counts = {m: sum(c.get("classname", "").split(".")[-1] == m for c in cases) for m in modules}
        skipped = sum(c.find("skipped") is not None for c in cases)
        failed = sum(c.find("error") is not None or c.find("failure") is not None for c in cases)
        passed = proc.returncode == 0 and not skipped and not failed and all(counts.values())
        if not passed:
            print(proc.stdout[-2400:], proc.stderr[-1000:], file=sys.stderr)
        return {"cases": counts, "collected": len(cases), "skipped": skipped, "failed": failed,
                "exit": proc.returncode, "gate": "PASS" if passed else "FAIL"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--individual", action="store_true", help="Also run each original module on its own")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--archive", type=Path, help="Trusted local ZIP to exercise outside the checkout")
    args = parser.parse_args()
    versions = {k: importlib.metadata.version(k) for k in ("homeassistant", "pytest-homeassistant", "pytest", "SQLAlchemy")}
    results = {"at": datetime.now(UTC).isoformat(), "platform": platform.system(),
               "python": platform.python_version(), "versions": versions, "pytest_args": ARGS, "runs": []}
    if sys.platform != "linux" or any(versions[k] != "2026.12.2" for k in ("homeassistant", "pytest-homeassistant")):
        raise SystemExit("Require the pinned Linux Home Assistant environment")
    with tempfile.TemporaryDirectory() as temp:
        work = None
        if args.archive:
            results["sha256"] = sha256(args.archive.read_bytes()).hexdigest()
            work = Path(temp)
            with zipfile.ZipFile(args.archive) as z:
                if z.testzip() or any(not n.startswith("custom_components/effihavex_ai/")
                                      or ".." in Path(n).parts for n in z.namelist()):
                    raise SystemExit("Invalid archive")
                z.extractall(work)
            (work / "tests").mkdir()
            for name in REQUIRED:
                shutil.copyfile(f"tests/{name}.py", work / "tests" / f"{name}.py")
            (work / "tests/conftest.py").write_text(
                "from pathlib import Path\nimport custom_components.effihavex_ai as c\n"
                "assert Path(c.__file__).resolve().is_relative_to(Path.cwd() / 'custom_components')\n")
        for group in ([*[(m,) for m in REQUIRED[:7]], REQUIRED] if args.individual else [REQUIRED]):
            result = run(group, work)
            results["runs"].append(result)
            print(json.dumps(result), flush=True)
    if args.report:
        args.report.parent.mkdir(exist_ok=True, parents=True)
        args.report.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return int(any(r["gate"] != "PASS" for r in results["runs"]))


if __name__ == "__main__":
    sys.exit(main())
