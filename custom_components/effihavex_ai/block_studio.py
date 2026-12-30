"""Administrator-only versioned functional graphs. These have no execution authority."""

from datetime import timedelta
from hashlib import sha256
import json
from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import HomeAssistant, callback, valid_entity_id
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .ehx_core.block_studio import (
    MAX_BLOCKS, MAX_EDGES, TYPES, GraphProblem, check_document, compile_studio, inspect_graph,
)
from .ehx_core.engineering import Quantity, Unit
from .sources import STALE_AFTER, sensor_choices, sensor_dimension, sensor_options

_KEY = "block_studio"
_REGISTERED = HassKey[bool](f"{DOMAIN}.block_commands")
_BASE = f"{DOMAIN}/blocks"
_EDIT = {probatio.Required("graph"): dict, probatio.Required("configuration_revision"): str}


def _revision(document: dict) -> str:
    return sha256(json.dumps(document, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _snapshot(hass: HomeAssistant, graph: dict, *, read: bool) -> tuple[dict, dict]:
    sensors, readings = {}, {}
    now = dt_util.utcnow()
    for block in graph["blocks"]:
        entity_id = block["parameters"].get("entity_id")
        if not entity_id or not valid_entity_id(entity_id) or entity_id in sensors:
            continue
        state = hass.states.get(entity_id)
        if state is None or sensor_dimension(hass, state) is None:
            continue
        unit = Unit(state.attributes[ATTR_UNIT_OF_MEASUREMENT])
        if unit not in (Unit.KW, Unit.W, Unit.PERCENT):
            continue
        sensors[entity_id] = unit
        if (not read or len(state.state) > 64
                or not timedelta() <= now - state.last_reported < STALE_AFTER):
            continue
        try:
            value = Quantity(state.state, unit)
        except ValueError:
            continue
        if -40 <= value.value.as_tuple().exponent <= 12:
            readings[entity_id] = value, state.last_reported.isoformat(timespec="microseconds")
    return sensors, readings


@callback
def _dispatch(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    entry = next((e for e in hass.config_entries.async_entries(DOMAIN)
                  if e.state is ConfigEntryState.LOADED and not e.runtime_data.closed), None)
    if entry is None:
        connection.send_error(message["id"], "unavailable", "No loaded configuration")
        return
    command = message["type"].rsplit("/", 1)[1]
    saved = entry.options.get(_KEY, {
        "generation": 0, "graph": {"schema_version": 1, "blocks": [], "connections": []},
    })
    try:
        if (not isinstance(saved, dict) or saved.keys() != {"generation", "graph"}
                or type(saved["generation"]) is not int or saved["generation"] < 0):
            raise GraphProblem("schema")
        check_document(saved["graph"])
    except GraphProblem:
        connection.send_error(message["id"], "invalid_configuration", "Unsupported saved graph")
        return
    revision = _revision(saved)
    if command != "dashboard" and message["configuration_revision"] != revision:
        connection.send_error(message["id"], "stale_configuration", "The graph changed. Refresh first.")
        return
    graph = message.get("graph", saved["graph"])
    result = {"schema_version": 1, "configuration_revision": revision, "generation": saved["generation"],
              "issue": None, "order": [], "readings": {}}
    try:
        check_document(graph)
        result["graph"] = graph
        sensors, readings = _snapshot(hass, graph, read=command != "validate")
        compiled = compile_studio(graph, sensors)
        result["order"] = list(compiled.order)
        if command != "validate":
            result["readings"] = inspect_graph(graph, compiled, readings)
    except GraphProblem as error:
        result["issue"] = error.issue
        if command == "save":
            connection.send_error(message["id"], "invalid_configuration", error.issue["code"])
            return
    else:
        if command == "save" and graph != saved["graph"]:
            saved = {"generation": saved["generation"] + 1, "graph": graph}
            hass.config_entries.async_update_entry(entry, options={**entry.options, _KEY: saved})
            result.update(configuration_revision=_revision(saved), generation=saved["generation"])
    if command == "dashboard":
        active = tuple(b["parameters"]["entity_id"] for b in graph["blocks"] if "entity_id" in b["parameters"])
        available = sensor_choices(hass, active)
        result["sources"] = sensor_options([
            s for s in (*available["power"], *available["percent"])
            if s.attributes.get(ATTR_UNIT_OF_MEASUREMENT) in (Unit.W, Unit.KW, Unit.PERCENT)
        ])
        result["types"] = [{
            "type": name, "inputs": [p.name for p in kind.definition.inputs], "unit": kind.unit.value,
            "parameter": kind.parameter, "output": bool(kind.definition.outputs),
        } for name, kind in TYPES.items()]
        result.update(max_blocks=MAX_BLOCKS, max_edges=MAX_EDGES)
    connection.send_result(message["id"], result)


@websocket_api.websocket_command({"type": f"{_BASE}/dashboard"})
@websocket_api.require_admin
@callback
def _dashboard(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    _dispatch(hass, connection, message)


@websocket_api.websocket_command({"type": f"{_BASE}/validate", **_EDIT})
@websocket_api.require_admin
@callback
def _validate(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    _dispatch(hass, connection, message)


@websocket_api.websocket_command({"type": f"{_BASE}/save", **_EDIT})
@websocket_api.require_admin
@callback
def _save(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    _dispatch(hass, connection, message)


@callback
def async_register_block_commands(hass: HomeAssistant) -> None:
    if _REGISTERED not in hass.data:
        for command in (_dashboard, _validate, _save):
            websocket_api.async_register_command(hass, command)
        hass.data[_REGISTERED] = True
