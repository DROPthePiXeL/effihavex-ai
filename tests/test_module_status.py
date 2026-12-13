"""Verify that the runtime capability registry cites evidence available in source."""

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_module_registry_has_unique_assessments_and_existing_evidence():
    path = ROOT / "custom_components" / "effihavex_ai" / "module_status.json"
    registry = json.loads(path.read_bytes())
    modules = registry["modules"]
    module_ids = {module["id"] for module in modules}
    assert len(module_ids) == len(modules)
    assert {f"EHX-{number}" for number in range(201, 217)} <= module_ids
    for module in modules:
        if evidence := module["last_validation"]:
            assert (ROOT / "tests" / evidence).is_file()
    views = registry["views"]
    assert len({view["id"] for view in views}) == len(views) == 33
    assert {view["module_id"] for view in views} <= module_ids
