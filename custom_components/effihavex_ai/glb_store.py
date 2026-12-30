"""Private per-entry GLB models, available only over authenticated admin WebSockets."""

from __future__ import annotations

import asyncio
import base64
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import struct
from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback, valid_entity_id
from homeassistant.util.file import WriteError, write_utf8_file_atomic
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN

_MAX_BYTES = 2 * 1024 * 1024
_MAX_FILE = 6 * 1024 * 1024  # two base64 revisions, including their metadata
_LOCK = HassKey[asyncio.Lock](f"{DOMAIN}.glb")
_ROLES = {"temperature", "humidity", "co2", "occupancy", "power_w", "lighting_pct"}


def _require(condition: bool) -> None:
    if not condition:
        raise ValueError("Invalid local model")


def _number(value: object, low: float, high: float) -> None:
    _require(type(value) in (float, int) and low <= value <= high and isfinite(value))


def _uint(value: int) -> int:
    _require(type(value) is int and value >= 0)
    return value


def _check_glb(data: bytes) -> set[str]:
    """Accept self-contained GLB v2 triangle scenes with bounded geometry only."""
    _require(28 <= len(data) <= _MAX_BYTES)
    magic, version, length, size, kind = struct.unpack_from("<4s4I", data)
    _require(magic == b"glTF" and version == 2 and length == len(data))
    _require(kind == 0x4E4F534A and size % 4 == 0 and size + 28 <= length)
    doc = json.loads(data[20:20 + size].decode("utf-8"))
    _require(doc["asset"]["version"] == "2.0" and not doc.get("extensionsRequired"))
    size_bin, kind = struct.unpack_from("<II", data, 20 + size)
    _require(kind == 0x004E4942 and size_bin % 4 == 0 and 28 + size + size_bin == length)
    _require(len(doc["buffers"]) == 1)
    buf_length = _uint(doc["buffers"][0]["byteLength"])
    _require(0 <= size_bin - buf_length <= 3)
    binary = memoryview(data)[28 + size:]
    stack = [doc]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            _require("uri" not in item)
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, float):
            _require(isfinite(item))

    for view in doc["bufferViews"]:
        _require(view["buffer"] == 0 and _uint(view.get("byteOffset", 0))
                 + _uint(view["byteLength"]) <= buf_length)
    images = doc.get("images", [])
    _require(len(images) <= 16)
    for image in images:
        _require(image["mimeType"] in ("image/png", "image/jpeg"))
        _require(_uint(image["bufferView"]) < len(doc["bufferViews"]))

    def accessor(index: int, shape: str, components: dict[int, int]) -> tuple[int, int, int]:
        acc = doc["accessors"][_uint(index)]
        _require(acc["type"] == shape and not acc.get("sparse"))
        width = components[acc["componentType"]]
        view = doc["bufferViews"][_uint(acc["bufferView"])]
        offset, stride = _uint(acc.get("byteOffset", 0)), _uint(view.get("byteStride", width))
        count = _uint(acc["count"])
        _require(count > 0 and width <= stride <= 252)
        _require(offset + stride * (count - 1) + width <= view["byteLength"])
        return count, view.get("byteOffset", 0) + offset, stride

    found: set[str] = set()
    visited: set[int] = set()
    vertices = triangles = 0

    def visit(index: int, depth: int) -> None:
        nonlocal vertices, triangles
        _require(index not in visited and len(visited) < 4096 and depth < 64)
        visited.add(index)
        node = doc["nodes"][_uint(index)]
        if "mesh" in node:
            mesh = doc["meshes"][_uint(node["mesh"])]
            for p, primitive in enumerate(mesh["primitives"]):
                _require(primitive.get("mode", 4) == 4)
                attrs = primitive["attributes"]
                count, offset, stride = accessor(attrs["POSITION"], "VEC3", {5126: 12})
                vertices += count
                _require(3 <= count and vertices <= 750_000 and len(found) < 4096)
                for i in range(count):
                    _require(all(isfinite(v) for v in struct.unpack_from("<fff", binary, offset + i * stride)))
                if "NORMAL" in attrs:
                    _require(accessor(attrs["NORMAL"], "VEC3", {5126: 12})[0] == count)
                if "TEXCOORD_0" in attrs:
                    _require(accessor(attrs["TEXCOORD_0"], "VEC2", {5126: 8, 5123: 4, 5121: 2})[0] == count)
                indices = count
                if "indices" in primitive:
                    key = primitive["indices"]
                    indices, pos, step = accessor(key, "SCALAR", {5121: 1, 5123: 2, 5125: 4})
                    fmt = {5121: "<B", 5123: "<H", 5125: "<I"}[doc["accessors"][key]["componentType"]]
                    _require(indices <= 750_000)
                    for i in range(indices):
                        _require(struct.unpack_from(fmt, binary, pos + i * step)[0] < count)
                triangles += indices // 3
                _require(indices % 3 == 0 and triangles <= 250_000)
                found.add(f"n{index}p{p}")
        for child in node.get("children", []):
            visit(child, depth + 1)

    for root in doc["scenes"][_uint(doc.get("scene", 0))]["nodes"]:
        visit(root, 0)
    _require(bool(found))
    return found


def _asset(encoded: str, scale: float, yaw: float, objects: dict) -> dict:
    _require(isinstance(encoded, str) and len(encoded) <= 4 * ((_MAX_BYTES + 2) // 3))
    raw = base64.b64decode(encoded, validate=True)
    ids = _check_glb(raw)
    _number(scale, 0.1, 10)
    _number(yaw, -360, 360)
    _require(isinstance(objects, dict) and len(objects) <= 256 and set(objects) <= ids)
    for props in objects.values():
        _require(set(props) == {"floor_index", "entity_bindings"} and _uint(props["floor_index"]) <= 255)
        bindings = props["entity_bindings"]
        _require(isinstance(bindings, dict) and set(bindings) <= _ROLES)
        for entity in bindings.values():
            _require(isinstance(entity, str) and len(entity) <= 255 and valid_entity_id(entity)
                     and entity.startswith(("sensor.", "binary_sensor.")))
    _require(len(json.dumps(objects)) <= 65536)
    return {"data": encoded, "asset_id": sha256(raw).hexdigest(), "scale": scale,
            "yaw": yaw, "objects": objects, "bytes": len(raw)}


def _path(hass: HomeAssistant, entry_id: str) -> Path:
    return Path(hass.config.path(".storage", DOMAIN, f"{sha256(entry_id.encode()).hexdigest()}.glb.json"))


def _operate(path: Path, payload: dict) -> dict:
    """Serialize disk access, base64 parsing and digest verification off the HA loop."""
    op = payload["op"]
    _require(op in ("get", "save", "rollback", "delete"))
    revision, current, previous = "", None, None
    if path.exists():
        _require(not path.is_symlink() and path.stat().st_size <= _MAX_FILE)
        raw = path.read_bytes()
        revision = sha256(raw).hexdigest()
        record = json.loads(raw)
        _require(record["version"] == 1)
        current, previous = record["current"], record["previous"]
        for item in (current, previous):
            if item is not None:
                _require(item == _asset(item["data"], item["scale"], item["yaw"], item["objects"]))
    if op != "get":
        _require(payload["revision"] == revision)
        if op == "delete":
            _require(payload.get("confirm") is True)
            path.unlink(missing_ok=True)
            return {"revision": "", "asset": None, "rollback": False}
        if op == "rollback":
            _require(previous is not None)
            current, previous = previous, current
        else:
            encoded = payload.get("data", current and current["data"])
            updated = _asset(encoded, payload["scale"], payload["yaw"], payload["objects"])
            if updated != current:
                previous, current = current, updated
        raw = json.dumps({"version": 1, "current": current, "previous": previous},
                         sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        _require(len(raw) <= _MAX_FILE)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_utf8_file_atomic(str(path), raw, private=True, mode="wb")
        revision = sha256(raw).hexdigest()
    if current and op == "save":
        current = {k: v for k, v in current.items() if k != "data"}
    return {"revision": revision, "asset": current, "rollback": previous is not None}


@websocket_api.websocket_command({
    "type": f"{DOMAIN}/glb", probatio.Required("payload"): dict,
    probatio.Optional("entry_id"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def _glb(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    if hass.data[_LOCK].locked():
        connection.send_error(message["id"], "busy", "Another model request is pending")
        return
    async with hass.data[_LOCK]:
        entries = [e for e in hass.config_entries.async_entries(DOMAIN)
                   if e.state is ConfigEntryState.LOADED and not e.runtime_data.closed
                   and e.entry_id == message.get("entry_id", e.entry_id)]
        if len(entries) != 1:
            connection.send_error(message["id"], "unavailable", "Select one loaded configuration")
            return
        entry = entries[0]
        try:
            result = await hass.async_add_executor_job(_operate, _path(hass, entry.entry_id), message["payload"])
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError, struct.error,
                OverflowError, OSError, WriteError):
            connection.send_error(message["id"], "invalid_model", "Check the GLB and refresh the view")
            return
        if entry.state is not ConfigEntryState.LOADED or not connection.user.is_admin:
            connection.send_error(message["id"], "unavailable", "Configuration unavailable")
            return
        connection.send_result(message["id"], result)


@callback
def async_register_glb(hass: HomeAssistant) -> None:
    if _LOCK not in hass.data:
        hass.data[_LOCK] = asyncio.Lock()
        websocket_api.async_register_command(hass, _glb)


async def async_remove_glb(hass: HomeAssistant, entry_id: str) -> None:
    async with hass.data.get(_LOCK, asyncio.Lock()):
        await hass.async_add_executor_job(_path(hass, entry_id).unlink, True)
