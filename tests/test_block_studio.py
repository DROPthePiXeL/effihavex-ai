"""Functional dataflow cannot gain commands, parameters or invalid dependencies."""

from copy import deepcopy

import pytest

from custom_components.effihavex_ai.ehx_core.block_studio import (
    GraphProblem, check_document, compile_studio, inspect_graph,
)
from custom_components.effihavex_ai.ehx_core.engineering import Quantity, Unit


def _node(name, kind, **params):
    return {"id": name, "label": name, "type": kind, "version": 1, "x": 20, "y": 20, "parameters": params}


def _link(source, target, port="x"):
    return {"source": source, "output": "value", "target": target, "input": port}


_GRAPH = {
    "schema_version": 1, "blocks": [
        _node("a", "power", entity_id="sensor.one"), _node("b", "power", entity_id="sensor.two"),
        _node("total", "sum"), _node("twice", "scale", factor="2"), _node("check", "power_limit", limit="4.25"),
    ],
    "connections": [_link("a", "total", "a"), _link("b", "total", "b"),
                    _link("total", "twice"), _link("twice", "check")],
}
_SENSORS = {"sensor.one": Unit.W, "sensor.two": Unit.KW}


def test_studio_canonical_power_oldest_evidence_and_unavailable_propagation():
    plan = compile_studio(_GRAPH, _SENSORS)
    readings = {"sensor.one": (Quantity("1250", Unit.W), "t1"), "sensor.two": (Quantity("1", Unit.KW), "t2")}
    values = inspect_graph(_GRAPH, plan, readings)
    assert values["check"] == {"unit": "kW", "value": "4.500", "above_limit": True, "reported_at": "t1"}
    del readings["sensor.one"]
    values = inspect_graph(_GRAPH, plan, readings)
    assert values["check"]["value"] is values["total"]["value"] is None
    assert values["b"]["value"] == "1"


@pytest.mark.parametrize("patch", [
    {"version": True}, {"type": "toggle"}, {"parameters": {"entity_id": "switch.device"}},
    {"parameters": {"entity_id": "sensor.one", "target": "switch.device"}},
    {"x": 4001}, {"parameters": []}, {"label": ""}, {"id": "constructor"},
    {"service": "switch.turn_on"}, {"parameters": {"entity_id": "sensor.one"}, "authorized": True},
])
def test_untrusted_fields_rejected_without_execution(patch):
    graph = deepcopy(_GRAPH)
    graph["blocks"][0].update(patch)
    with pytest.raises(GraphProblem):
        check_document(graph)


def test_connections_are_dimension_checked_and_acyclic():
    graph = deepcopy(_GRAPH)
    with pytest.raises(GraphProblem, match="source"):
        compile_studio(graph, {"sensor.one": Unit.PERCENT})
    for replacement, problem in (
        (_link("unknown", "total", "a"), "port"),
        (_link("twice", "total", "a"), "cycle"),
        (_link("check", "total", "a"), "port"),
        (_link("a", "total", "b"), "occupied"),
    ):
        graph["connections"][0] = replacement
        with pytest.raises(GraphProblem, match=problem):
            compile_studio(graph, _SENSORS)
    graph["connections"][0] = _link("a", "total", "a")
    graph["blocks"][0]["type"] = "percent"
    with pytest.raises(GraphProblem, match="dimension"):
        compile_studio(graph, _SENSORS)
    graph["connections"].pop(0)
    with pytest.raises(GraphProblem, match="missing"):
        compile_studio(graph, _SENSORS)


def test_schema_limits_and_numeric_inputs():
    for malformed in ({"schema_version": 2}, {"blocks": _GRAPH["blocks"] * 8}, {"connections": [{}] * 65}):
        with pytest.raises(GraphProblem):
            check_document({**_GRAPH, **malformed})
    for factor in ("NaN", 1, "1e2", "100.1", "1.0000001", "", False):
        graph = deepcopy(_GRAPH)
        graph["blocks"][3]["parameters"]["factor"] = factor
        with pytest.raises(GraphProblem, match="number"):
            check_document(graph)
