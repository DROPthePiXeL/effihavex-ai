import ast
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = ROOT / "custom_components/effihavex_ai"


def imports(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (name.name for name in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                yield node.module


class DependencyBoundaries(unittest.TestCase):
    def test_worker_and_shared_core_have_no_ha_or_control_imports(self):
        for directory in (INTEGRATION / "ehx_core", ROOT / "ehx_worker"):
            for file in directory.glob("*.py"):
                with self.subTest(file=file.name):
                    dependencies = tuple(imports(ast.parse(file.read_text(encoding="utf-8"))))
                    self.assertTrue(all(not name.startswith("homeassistant") for name in dependencies))
                    self.assertTrue(all(not name.endswith((".safety", ".simulation", ".runtime"))
                                        for name in dependencies))

    def test_integration_has_no_worker_imports_or_ha_service_dispatch(self):
        for file in INTEGRATION.glob("*.py"):
            with self.subTest(file=file.name):
                tree = ast.parse(file.read_text(encoding="utf-8"))
                self.assertFalse(any(name.startswith("ehx_worker") for name in imports(tree)))
                attribute_paths = (
                    (node.value.attr, node.attr) for node in ast.walk(tree)
                    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute)
                )
                self.assertNotIn(("services", "async_call"), attribute_paths)

    def test_tier_a_and_shared_domain_have_no_accelerator_imports(self):
        accelerator_libraries = {"onnxruntime", "onnx", "openvino", "cuda", "cupy", "torch", "tensorflow"}
        for file in INTEGRATION.rglob("*.py"):
            with self.subTest(file=file.name):
                dependencies = imports(ast.parse(file.read_text(encoding="utf-8")))
                self.assertFalse(any(name.split(".")[0] in accelerator_libraries for name in dependencies))
