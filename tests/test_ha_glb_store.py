"""Private GLB revision integrity, entry scope, administrative access and recovery."""

import base64
import hashlib
import json
from pathlib import Path
import struct
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant", reason="requires the Home Assistant test environment")

from pytest_homeassistant.common import MockConfigEntry

from custom_components.effihavex_ai.const import (
    CONFIG_MINOR_VERSION, CONF_OPERATING_MODE, CONF_RESOURCE_PROFILE, CONF_SIMULATION_STEP, DOMAIN,
)
from custom_components.effihavex_ai import glb_store


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir):
    return hass_tmp_config_dir


def _model(**changes):
    binary = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    doc = {"asset": {"version": "2.0"}, "scenes": [{"nodes": [0]}],
           "nodes": [{"mesh": 0}], "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
           "accessors": [{"type": "VEC3", "componentType": 5126, "count": 3, "bufferView": 0}],
           "bufferViews": [{"buffer": 0, "byteLength": 36}], "buffers": [{"byteLength": 36}], **changes}
    blob = json.dumps(doc).encode()
    blob += b" " * (-len(blob) % 4)
    header = struct.pack("<4s4I", b"glTF", 2, 28 + len(blob) + len(binary), len(blob), 0x4E4F534A)
    return base64.b64encode(header + blob + struct.pack("<II", 36, 0x004E4942) + binary).decode()


def _save():
    return {"op": "save", "revision": "", "data": _model(), "scale": 1.5, "yaw": 45,
            "objects": {"n0p0": {"floor_index": 2, "entity_bindings": {"temperature": "sensor.room"}}}}


def test_glb_atomic_rollback_backup_failure_and_integrity(tmp_path: Path):
    path = tmp_path / "asset"
    get = {"op": "get"}
    save = _save()
    first = glb_store._operate(path, save)
    backup = path.read_bytes()
    for data in ("", "AAAA", "A" * 3_000_000, _model(nodes=[{"children": [0]}]),
                 _model(images=[{"uri": "relative.png"}]), _model(buffers=[{"uri": "https://invalid", "byteLength": 36}]),
                 _model(bufferViews=[{"buffer": 0, "byteLength": 1}])):
        with pytest.raises(ValueError):
            glb_store._operate(path, {**save, "data": data, "revision": first["revision"]})
        assert path.read_bytes() == backup
    update = {**save, "yaw": 90, "revision": first["revision"]}
    with patch.object(glb_store, "write_utf8_file_atomic", side_effect=OSError):
        with pytest.raises(OSError):
            glb_store._operate(path, update)
    assert path.read_bytes() == backup
    second = glb_store._operate(path, update)
    assert second["rollback"] and second["asset"]["yaw"] == 90
    with pytest.raises(ValueError):
        glb_store._operate(path, update)
    restored = glb_store._operate(path, {"op": "rollback", "revision": second["revision"]})
    assert restored["asset"]["yaw"] == 45
    tampered = json.loads(backup)
    tampered["current"]["asset_id"] = "0" * 64
    path.write_text(json.dumps(tampered))
    with pytest.raises(ValueError):
        glb_store._operate(path, get)
    path.write_bytes(backup)
    assert glb_store._operate(path, get)["asset"]["objects"] == save["objects"]
    other = tmp_path / "other"
    assert glb_store._operate(other, get)["asset"] is None
    glb_store._operate(other, save)
    glb_store._operate(path, {"op": "delete", "revision": first["revision"], "confirm": True})
    assert not path.exists() and other.exists()


@pytest.mark.asyncio
async def test_glb_ws_permission_reload_and_owner_deletion(hass, hass_ws_client, hass_read_only_access_token):
    entry = MockConfigEntry(domain=DOMAIN, minor_version=CONFIG_MINOR_VERSION,
                            data={CONF_OPERATING_MODE: "monitor", CONF_RESOURCE_PROFILE: "balanced",
                                  CONF_SIMULATION_STEP: 15})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    admin = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)

    async def request(client, payload, **kw):
        await client.send_json_auto_id({"type": f"{DOMAIN}/glb", "payload": payload, **kw})
        return await client.receive_json()

    for payload in ({"op": "get"}, _save(), {"op": "delete"}, {"op": "rollback"}):
        assert (await request(viewer, payload))["error"]["code"] == "unauthorized"
    assert (await request(admin, {"op": "get"}, entry_id="other"))["error"]["code"] == "unavailable"
    saved = (await request(admin, _save()))["result"]
    assert saved["asset"]["asset_id"] == hashlib.sha256(base64.b64decode(_model())).hexdigest()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    loaded = (await request(admin, {"op": "get"}))["result"]
    assert loaded["asset"]["data"] == _model() and loaded["asset"]["objects"] == _save()["objects"]
    assert (loaded["asset"]["scale"], loaded["asset"]["yaw"]) == (1.5, 45)
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert not await hass.async_add_executor_job(glb_store._path(hass, entry.entry_id).exists)
