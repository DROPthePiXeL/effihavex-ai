"""Block Studio authorized load, validate, save and monitor through HA."""

from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant", reason="requires the Home Assistant test environment")

from pytest_homeassistant.common import MockConfigEntry

from custom_components.effihavex_ai.const import (
    CONFIG_MINOR_VERSION, CONF_OPERATING_MODE, CONF_RESOURCE_PROFILE, CONF_SIMULATION_STEP, DOMAIN,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir):
    return hass_tmp_config_dir


async def _call(client, command, **args):
    await client.send_json_auto_id({"type": f"{DOMAIN}/blocks/{command}", **args})
    return await client.receive_json()


async def test_block_studio_checks_mapping_privileges_stale_edits_and_reloads(
    hass, hass_ws_client, hass_read_only_access_token,
):
    entry = MockConfigEntry(
        domain=DOMAIN, minor_version=CONFIG_MINOR_VERSION,
        data={CONF_OPERATING_MODE: "monitor", CONF_RESOURCE_PROFILE: "balanced", CONF_SIMULATION_STEP: 15},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("sensor.ac", "1234", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.soc", "45", {"unit_of_measurement": "%"})
    admin = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    dashboard = (await _call(admin, "dashboard"))["result"]
    assert not dashboard["graph"]["blocks"]
    graph = {"schema_version": 1, "blocks": [{
        "id": "load", "type": "power", "version": 1, "label": "Load", "x": 20, "y": 50,
        "parameters": {"entity_id": "sensor.ac"},
    }], "connections": []}
    args = {"graph": graph, "configuration_revision": dashboard["configuration_revision"]}
    for command in ("dashboard", "validate", "save"):
        response = await _call(viewer, command, **({} if command == "dashboard" else args))
        assert response["error"]["code"] == "unauthorized"
    for bad in ({"command": "turn_on"}, {"parameters": {"entity_id": "sensor.soc"}}):
        invalid = {**args, "graph": {**graph, "blocks": [{**graph["blocks"][0], **bad}]}}
        assert (await _call(admin, "validate", **invalid))["result"]["issue"]
        assert (await _call(admin, "save", **invalid))["error"]["code"] == "invalid_configuration"
    assert "block_studio" not in entry.options
    checked = (await _call(admin, "validate", **args))["result"]
    assert checked["readings"] == {} and checked["order"] == ["load"] and checked["issue"] is None
    with patch.object(type(hass.services), "async_call", autospec=True) as calls:
        saved = (await _call(admin, "save", **args))["result"]
        calls.assert_not_called()
    assert saved["readings"]["load"]["value"] == "1.234"
    assert saved["generation"] == 1 and saved["configuration_revision"] != args["configuration_revision"]
    assert (await _call(admin, "save", **args))["error"]["code"] == "stale_configuration"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("sensor.ac", "unavailable", {"unit_of_measurement": "W"})
    loaded = (await _call(admin, "dashboard"))["result"]
    assert loaded["graph"] == graph and loaded["readings"]["load"]["value"] is None
    hass.states.async_remove("sensor.ac")
    assert (await _call(admin, "dashboard"))["result"]["issue"]["code"] == "source"
