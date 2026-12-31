"""Verify that the developer gate fails closed on required checks."""

import pytest

from tools import fast_gate


def test_ha_pin_allows_bluetooth_fixture_and_still_requires_exact_version():
    for spec in ("pytest-homeassistant", "pytest-homeassistant[bluetooth]"):
        pin = f"{spec}==2026.12.2"
        assert fast_gate._ha_pin(f"-r requirements-dev.txt\n{pin}\n") == "2026.12.2"
        assert fast_gate._ha_pin(f"{spec}>=2026.12.2") is None
        assert fast_gate._ha_pin(f"{spec}==2026.12.*") is None
        assert fast_gate._ha_pin(f"{pin}\n{spec}==2026.11.1") is None


def test_optional_check_may_be_not_run_but_required_check_must_pass():
    optional = fast_gate.Check("optional", "NOT RUN", False, "Missing test interpreter")
    required = fast_gate.Check("required", "PASS", True, "Checked")
    document = fast_gate._status_document((optional, required))
    assert document["status"] == "PASS"
    assert document["checks"][0] == {
        "id": "optional", "status": "NOT RUN", "required": False, "detail": "Missing test interpreter",
    }

    for status in ("FAIL", "NOT RUN"):
        required = fast_gate.Check("required", status, True, "Unable to verify")
        assert fast_gate._status_document((optional, required))["status"] == "FAIL"
    executed_failure = fast_gate.Check("optional", "FAIL", False, "Invalid syntax")
    assert fast_gate._status_document((executed_failure,))["status"] == "FAIL"


def test_supplemental_report_identifies_its_scope(monkeypatch):
    def fast_check(*args, **kwargs):
        return fast_gate.Check("test", "PASS", True, "Checked")

    monkeypatch.setattr(fast_gate, "_yaml_check", fast_check)
    monkeypatch.setattr(fast_gate, "_home_assistant_check", fast_check)
    supplemental = fast_gate.run_gate(source_only=False, require_home_assistant=True, ha_only=True)
    assert supplemental["scope"] == "ha"
    assert supplemental["status"] == "PASS"
    assert len(supplemental["checks"]) == 2


@pytest.mark.parametrize(("contents", "message"), [
    ('{"version": "1", "version": "2"}', "duplicate keys"),
    ('{"scalar": Infinity}', "outside the JSON number format"),
])
def test_configuration_document_validation_rejects_ambiguous_json(tmp_path, monkeypatch, contents, message):
    monkeypatch.setattr(fast_gate, "ROOT", tmp_path)
    sample = tmp_path / "manifest.json"
    sample.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        fast_gate._read_json(sample)


def test_runtime_network_validation_allows_documentation_links(tmp_path, monkeypatch):
    integration = tmp_path / "custom_components/effihavex_ai"
    panel = integration / "panel"
    panel.mkdir(parents=True)
    monkeypatch.setattr(fast_gate, "ROOT", tmp_path)
    monkeypatch.setattr(fast_gate, "INTEGRATION", integration)
    monkeypatch.setattr(fast_gate, "PANEL", panel)
    module = panel / "advisory-panel.js"
    module.write_text('const docs = `<a href="https://example.test/guide">Documentation</a>`;', encoding="utf-8")
    assert fast_gate._verify_runtime_network_boundaries()

    module.write_text('import widget from "https://example.test/widget.js";', encoding="utf-8")
    with pytest.raises(ValueError, match="external module"):
        fast_gate._verify_runtime_network_boundaries()

    module.write_text('const resource = `<script src="https://example.test/widget.js"></script>`;', encoding="utf-8")
    with pytest.raises(ValueError, match="external module or asset"):
        fast_gate._verify_runtime_network_boundaries()


def test_module_registry_sync_detects_drift(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    integration = tmp_path / "custom_components/effihavex_ai"
    docs.mkdir(parents=True)
    integration.mkdir(parents=True)
    monkeypatch.setattr(fast_gate, "ROOT", tmp_path)
    monkeypatch.setattr(fast_gate, "INTEGRATION", integration)
    payload = '{"views": [{"id": "overview", "available": true}]}'
    (docs / "MODULE_STATUS.json").write_text(payload, encoding="utf-8")
    (integration / "module_status.json").write_text(payload, encoding="utf-8")
    assert "1 views" in fast_gate._validate_module_registry_sync()
    (integration / "module_status.json").write_text('{"views": []}', encoding="utf-8")
    with pytest.raises(ValueError, match="differ"):
        fast_gate._validate_module_registry_sync()
