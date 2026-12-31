"""Verify an EffiHavex development build without connecting to an installed Home Assistant."""

from __future__ import annotations

import argparse
import ast
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from gzip import compress
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re
from shutil import which
import subprocess
import sys
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
DOMAIN = "effihavex_ai"
INTEGRATION = ROOT / "custom_components" / DOMAIN
PANEL = INTEGRATION / "panel"
APP = ROOT / "deploy/home-assistant/effihavex_engine"

Status = Literal["PASS", "FAIL", "NOT RUN"]


@dataclass(frozen=True)
class Check:
    id: str
    status: Status
    required: bool
    detail: str


def _paths(roots: Iterable[Path], pattern: str) -> list[Path]:
    return sorted(
        path for root in roots for path in root.rglob(pattern)
        if "__pycache__" not in path.relative_to(root).parts
    )


def _without_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("JSON object contains duplicate keys")
    return data


def _invalid_constant(value: str) -> None:
    raise ValueError(f"{value} is outside the JSON number format")


def _read_json(path: Path) -> object:
    try:
        return json.loads(
            path.read_bytes(), object_pairs_hook=_without_duplicate_keys, parse_constant=_invalid_constant,
        )
    except ValueError as exc:
        raise ValueError(f"{path.relative_to(ROOT)}: {exc}") from exc


def _compile_python() -> str:
    files = _paths((ROOT / "custom_components", ROOT / "ehx_worker", ROOT / "deploy", ROOT / "tools", ROOT / "tests"), "*.py")
    for path in files:
        compile(path.read_bytes(), path.relative_to(ROOT).as_posix(), "exec", dont_inherit=True)
    return f"{len(files)} Python files compiled without writing bytecode"


def _validate_json() -> str:
    files = [ROOT / "hacs.json"]
    files += _paths((INTEGRATION, ROOT / "deploy", ROOT / "docs", ROOT / "tools"), "*.json")
    for path in files:
        _read_json(path)
    return f"{len(files)} JSON files parsed with strict object keys and numbers"


def _validate_integration_manifest() -> str:
    manifest = _read_json(INTEGRATION / "manifest.json")
    if (
        not isinstance(manifest, dict)
        or manifest.get("domain") != DOMAIN
        or not isinstance(manifest.get("name"), str)
        or not manifest["name"].strip()
        or not isinstance(manifest.get("version"), str)
        or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[.-][A-Za-z0-9.]+)?", manifest["version"])
        or manifest.get("config_flow") is not True
        or not (INTEGRATION / "config_flow.py").is_file()
        or type(manifest.get("requirements")) is not list
        or not all(isinstance(item, str) for item in manifest["requirements"])
    ):
        raise ValueError("integration manifest has an invalid domain, name, version, config flow, or requirements")
    dependencies = manifest.get("dependencies")
    if type(dependencies) is not list or "websocket_api" not in dependencies:
        raise ValueError("integration manifest must declare its WebSocket dependency")
    return f"{DOMAIN} {manifest['version']} with native configuration and WebSocket dependency"


def _validate_development_flag() -> str:
    release = _read_json(ROOT / "tools/release.json")
    if not isinstance(release, dict) or release.get("non_actuating") is not True:
        raise ValueError("the development release must declare its non-actuating status")
    if release.get("publication_authorized") is not False:
        raise ValueError("development release metadata must keep publication disabled")
    return "Build metadata declares non-actuating operation and local-only publication policy"


def _same_translation_structure(reference: object, translated: object, label: str) -> None:
    if isinstance(reference, dict) and isinstance(translated, dict) and reference.keys() == translated.keys():
        for key in reference:
            _same_translation_structure(reference[key], translated[key], f"{label}.{key}")
        return
    if not isinstance(reference, str) or not isinstance(translated, str) or not translated.strip():
        raise ValueError(f"missing or incompatible translation at {label}")


def _validate_translation_files() -> str:
    reference = _read_json(INTEGRATION / "strings.json")
    for language in ("en", "pl"):
        language_path = INTEGRATION / "translations" / f"{language}.json"
        _same_translation_structure(reference, _read_json(language_path), language)
    return "Integration strings, English, and Polish use the same keys"


def _validate_module_registry_sync() -> str:
    docs_path = ROOT / "docs" / "MODULE_STATUS.json"
    runtime_path = INTEGRATION / "module_status.json"
    docs_bytes = docs_path.read_bytes()
    runtime_bytes = runtime_path.read_bytes()
    if docs_bytes != runtime_bytes:
        raise ValueError(
            "docs/MODULE_STATUS.json and custom_components/effihavex_ai/module_status.json differ"
        )
    data = _read_json(runtime_path)
    if not isinstance(data, dict) or not isinstance(data.get("views"), list):
        raise ValueError("module_status.json has invalid structure")
    return f"Authoritative and runtime module registries match ({len(data['views'])} views)"


def _validate_yaml() -> str:
    import yaml

    files = _paths((ROOT / ".github", ROOT / "deploy"), "*.yaml")
    files += _paths((ROOT / ".github", ROOT / "deploy"), "*.yml")
    documents = {}
    for path in files:
        try:
            documents[path] = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ValueError(f"{path.relative_to(ROOT)}: {exc}") from exc
    _same_translation_structure(
        documents[APP / "translations/en.yaml"], documents[APP / "translations/pl.yaml"], "app.pl",
    )
    return f"{len(files)} YAML files parsed, with matching app translation keys"


def _python_imports(tree: ast.AST) -> Iterable[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (name.name for name in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module
            yield from (f"{node.module}.{name.name}" for name in node.names)


def _verify_runtime_network_boundaries() -> str:
    forbidden_imports = {
        "aiohttp", "ftplib", "http.client", "httpx", "requests", "socket", "socketserver",
        "urllib.request", "urllib3", "websocket", "websockets", "asyncio.open_connection",
        "homeassistant.helpers.aiohttp_client",
    }
    for path in _paths((INTEGRATION,), "*.py"):
        if path == INTEGRATION / "worker_client.py":
            # The authenticated local and private LAN worker transport has its own tests.
            continue
        tree = ast.parse(path.read_bytes())
        for name in _python_imports(tree):
            if any(name == prefix or name.startswith(f"{prefix}.") for prefix in forbidden_imports):
                raise ValueError(f"{path.relative_to(ROOT)} uses network dependency {name}")
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "asyncio"
                and node.attr == "open_connection"
            ):
                raise ValueError(f"{path.relative_to(ROOT)} opens its own network connection")

    external_styles = re.compile(r"""(?:@import\s+|url\(\s*)["']?(?:https?:)?//""", re.IGNORECASE)
    external_modules = re.compile(r"""(?:\bimport\s*\(\s*|\bimport\s+|\bfrom\s*)["'](?:https?:)?//""")
    external_resources = re.compile(
        r"""<(?:script|link|iframe|img|object|embed|source|video|audio|track)\b[^>]*"""
        r"""\b(?:src|href|data|poster|srcset)\s*=\s*["']?(?:https?:)?//""",
        re.IGNORECASE,
    )
    browser_transports = re.compile(r"\b(?:fetch|WebSocket|XMLHttpRequest|EventSource|sendBeacon|importScripts)\s*\(")
    for path in _paths((PANEL,), "*.js"):
        source = path.read_text(encoding="utf-8")
        if external_modules.search(source) or external_resources.search(source) or browser_transports.search(source):
            raise ValueError(f"{path.relative_to(ROOT)} contains a direct browser transport or external module or asset")
    for path in _paths((PANEL,), "*.css"):
        if external_styles.search(path.read_text(encoding="utf-8")):
            raise ValueError(f"{path.relative_to(ROOT)} contains an external stylesheet URL")
    return "Static direct-network API and external-resource scan, with the private worker client checked separately"


def _optional_runtime_inventory() -> str:
    packages = ("numpy", "scipy", "onnx", "onnxruntime", "openvino")
    entries = [f"{item}={'present' if find_spec(item) is not None else 'absent'}" for item in packages]
    return f"{', '.join(entries)}. Module discovery only, without accelerator or hardware validation."


def _frontend_assets() -> str:
    from tools.package_dev import release_plan

    archives, _ = release_plan()
    native = next(entries for name, entries in archives.items() if name.endswith("-ha-integration.zip"))
    prefix = PANEL.relative_to(ROOT).as_posix() + "/"
    assets = {name.removeprefix(prefix): body for name, body in native.items() if name.startswith(prefix)}
    if not {"advisory-panel.js", "tokens.css", "panel.css"} <= assets.keys():
        raise ValueError("integration archive plan omits required frontend assets")
    size = sum(len(compress(body, mtime=0)) for body in assets.values())
    return f"{len(assets)} local native assets selected for packaging, {size:,} bytes gzipped"


def _local_check(check_id: str, action: Callable[[], str], *, required: bool = True) -> Check:
    try:
        detail = action()
    except (OSError, ValueError, ImportError, SyntaxError) as exc:
        return Check(check_id, "FAIL", required, str(exc))
    return Check(check_id, "PASS", required, detail)


def _run(
    check_id: str, command: list[str], description: str, *, timeout: int = 45,
    required: bool = True, home_assistant: bool = False,
) -> Check:
    environment = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
    environment["PYTHONNOUSERSITE"] = "1"
    if home_assistant:
        environment.pop("PYTEST_DISABLE_PLUGIN_AUTOLOAD", None)
    else:
        environment["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    try:
        result = subprocess.run(
            command, cwd=ROOT, env=environment, timeout=timeout, capture_output=True,
            encoding="utf-8", errors="replace", check=False,
        )
    except subprocess.TimeoutExpired:
        return Check(check_id, "FAIL", required, f"{description} timed out after {timeout} seconds")
    except OSError as exc:
        return Check(check_id, "NOT RUN", required, str(exc))
    if result.returncode:
        output = f"{result.stdout}\n{result.stderr}".strip()
        print(f"{check_id} exited {result.returncode}\n{output[-4000:]}", file=sys.stderr)
        return Check(check_id, "FAIL", required, f"{description} returned exit code {result.returncode}")
    output = result.stdout.splitlines()
    reported = next((line.strip() for line in reversed(output) if re.search(r"\b\d+ passed\b", line)), "")
    if check_id == "frontend" and not reported:
        reported = ", ".join(line.removeprefix("# ") for line in output if re.match(r"# (?:pass|fail|skipped) \d", line))
    return Check(check_id, "PASS", required, f"{description}. {reported}".rstrip())


def _status_document(checks: Iterable[Check], *, scope: str = "release") -> dict[str, object]:
    checks = list(checks)
    passed = all(check.status == "PASS" or (check.status == "NOT RUN" and not check.required) for check in checks)
    return {"schema_version": 1, "scope": scope, "status": "PASS" if passed else "FAIL",
            "checks": [asdict(check) for check in checks]}


def _yaml_check(*, required: bool = False) -> Check:
    if find_spec("yaml") is None:
        return Check("yaml", "NOT RUN", required, "PyYAML is absent. Use the pinned Home Assistant test environment.")
    return _local_check("yaml", _validate_yaml, required=required)


def _ha_pin(requirements: str) -> str | None:
    """Read exactly one pinned version, allowing fixture extras such as [bluetooth]."""
    pins = re.findall(r"^pytest-homeassistant(?:\[[\w.-]+(?:,[\w.-]+)*\])?==(\d+\.\d+\.\d+)$",
                      requirements, re.MULTILINE)
    return pins[0] if len(pins) == 1 else None


def _home_assistant_check(tests: list[str], *, required: bool) -> Check:
    if not sys.platform.startswith("linux") or find_spec("pytest_homeassistant") is None:
        return Check(
            "home-assistant", "NOT RUN", required,
            "The pinned Linux pytest-homeassistant harness is unavailable in this interpreter.",
        )
    pin = _ha_pin((ROOT / "requirements-ha.txt").read_text(encoding="utf-8"))
    if pin is None:
        return Check("home-assistant", "FAIL", required, "requirements-ha.txt does not declare the pinned harness version")
    try:
        installed = version("pytest-homeassistant")
    except PackageNotFoundError:
        return Check("home-assistant", "NOT RUN", required, "Home Assistant test harness distribution metadata is missing")
    if pin != installed:
        return Check("home-assistant", "NOT RUN", required, f"HA test harness is {installed}, expected {pin}")
    return _run(
        "home-assistant",
        tests + [
            "-p", "no:respx", "-o", "asyncio_mode=auto", "-o", "asyncio_default_fixture_loop_scope=function",
            "tests/test_ha_integration.py", "-k",
            "defaults_validation or native_entities or permissions_preview or requires_admin or serves_bundled_assets"
            " or development_diagnostics or tariff_forecast or advisory_discovery_role_hints or live_monitoring_is_bounded"
            " or power_forecast or flexible_timeline",
        ],
        f"Native HA {installed} setup/unload, asset serving and administrator authorization",
        timeout=60, home_assistant=True,
    )


def run_gate(*, source_only: bool, require_home_assistant: bool, ha_only: bool = False) -> dict[str, object]:
    python = [sys.executable, "-B"]
    tests = python + ["-m", "pytest", "-p", "no:cacheprovider", "-q", "--tb=short"]
    if ha_only:
        return _status_document((_yaml_check(required=True), _home_assistant_check(tests, required=True)), scope="ha")
    checks = [
        _local_check("python-syntax", _compile_python),
        _local_check("json", _validate_json),
        _local_check("integration-manifest", _validate_integration_manifest),
        _local_check("non-actuating-build", _validate_development_flag),
        _local_check("translations", _validate_translation_files),
        _local_check("module-registry-sync", _validate_module_registry_sync),
        _local_check("runtime-network-boundaries", _verify_runtime_network_boundaries),
        _local_check("optional-runtime-inventory", _optional_runtime_inventory),
        _local_check("frontend-assets", _frontend_assets),
        _run(
            "core-imports",
            python + ["-c", (
                "import importlib, pkgutil; "
                "import custom_components.effihavex_ai.ehx_core as core; "
                "[importlib.import_module(module.name) "
                "for module in pkgutil.iter_modules(core.__path__, core.__name__ + '.')]"
            )],
            "Shared domain modules import in the isolated Python environment",
        ),
        _run("worker-imports", python + ["-m", "ehx_worker", "--version"], "Local worker entry point and imports"),
        _run("app-manifest", python + ["-m", "tools.check_app_manifest"], "HA OS app manifest and denied privileges"),
    ]
    checks.append(_yaml_check())
    checks.append(
        _run(
            "safety-isolation-and-worker-api",
            tests + [
                "tests/test_architecture.py", "tests/test_foundation.py", "tests/test_release_layout.py",
                "tests/test_worker.py", "tests/test_fast_gate.py", "tests/test_module_status.py",
            ],
            "Static dependency boundaries, virtual-only safety, packaging consistency and authenticated worker API",
        )
        if find_spec("pytest") is not None
        else Check("safety-isolation-and-worker-api", "NOT RUN", True, "pytest is absent")
    )
    node = which("node")
    checks.append(
        _run(
            "frontend",
            [node, "--preserve-symlinks-main", "--test", "tests/frontend/advisory-panel.test.mjs",
             "tests/frontend/relationship-layout.test.mjs"],
            "Native panel JavaScript, localized keys, design tokens and bundle budget",
        )
        if node is not None
        else Check("frontend", "NOT RUN", True, "Node.js is absent")
    )
    checks.append(Check("typescript", "NOT RUN", False, "The current native panel ships JavaScript and CSS. No TypeScript build is configured."))

    checks.append(_home_assistant_check(tests, required=require_home_assistant))

    checks.append(
        Check("archives", "NOT RUN", False, "Source-only mode omits final archives and checksums.")
        if source_only else _run(
            "archives", python + ["-m", "tools.check_packages"],
            "Reproducible archive contents, extracted engine layouts and SHA-256 checksums", timeout=60,
        )
    )
    return _status_document(checks, scope="source" if source_only else "release")


def main(argv: list[str] | None = None) -> int:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--source-only", action="store_true", help="Check source before producing archives")
    mode.add_argument("--ha-only", action="store_true", help="Collect supplemental pinned HA and YAML checks")
    parser.add_argument("--home-assistant", action="store_true", help="Require the pinned Linux Home Assistant harness")
    parser.add_argument("--report", type=Path, help="Write a structured JSON report to this path")
    args = parser.parse_args(argv)
    result = run_gate(source_only=args.source_only, require_home_assistant=args.home_assistant, ha_only=args.ha_only)
    for check in result["checks"]:
        print(f"[{check['status']}] {check['id']}: {check['detail']}")
    print(f"Fast Gate: {result['status']}")
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return int(result["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
