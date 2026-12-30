"""Strict, versioned dataflow documents for read-only graph diagnostics."""

from dataclasses import dataclass
from decimal import Decimal
import re
from typing import Mapping

from .blocks import (
    BLOCK_GRAPH_SCHEMA_VERSION, BlockConnection, BlockDefinition, BlockInstance, BlockRegistry,
    CompiledGraph, Port, compile_graph,
)
from .engineering import Quantity, Unit

MAX_BLOCKS = 32
MAX_EDGES = 64
_ID = re.compile(r"[a-z][a-z0-9_]{0,31}")
_SENSOR = re.compile(r"sensor\.[a-z0-9_]{1,248}")
_VALUE = re.compile(r"(?:0|[1-9][0-9]{0,6})(?:\.[0-9]{1,6})?")


@dataclass(frozen=True, slots=True)
class DiagnosticBlock:
    definition: BlockDefinition
    unit: Unit
    parameter: str | None = None


def _kind(name: str, unit: Unit, ports: tuple[str, ...], param: str | None = None) -> DiagnosticBlock:
    return DiagnosticBlock(BlockDefinition(
        name, 1, name.replace("_", " "), inputs=tuple(Port(label, unit) for label in ports),
        outputs=() if param == "limit" else (Port("value", unit),),
    ), unit, param)


TYPES = {kind.definition.type_id: kind for kind in (
    _kind("power", Unit.KW, (), "entity_id"), _kind("percent", Unit.PERCENT, (), "entity_id"),
    _kind("sum", Unit.KW, ("a", "b")), _kind("difference", Unit.KW, ("a", "b")),
    _kind("scale", Unit.KW, ("x",), "factor"), _kind("power_limit", Unit.KW, ("x",), "limit"),
    _kind("percent_limit", Unit.PERCENT, ("x",), "limit"),
)}
_REGISTRY = BlockRegistry()
for _item in TYPES.values():
    _REGISTRY.register(_item.definition)


class GraphProblem(ValueError):
    """Translate these stable codes at the panel boundary."""

    def __init__(self, code: str, block: str = "", port: str = "") -> None:
        super().__init__(code)
        self.issue = {"code": code, "block": block, "port": port}


def _shape(obj: object, fields: set[str]) -> None:
    if not isinstance(obj, dict) or len(obj) != len(fields) or obj.keys() != fields:
        raise GraphProblem("schema")


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value) or value in {"constructor", "prototype"}:
        raise GraphProblem("schema")
    return value


def _version(value: object) -> None:
    if type(value) is not int or value != BLOCK_GRAPH_SCHEMA_VERSION:
        raise GraphProblem("version")


def check_document(graph: dict) -> None:
    """Reject unknown fields and capabilities even on partial imports."""
    _shape(graph, {"schema_version", "blocks", "connections"})
    _version(graph["schema_version"])
    if any(not isinstance(graph[key], list) or len(graph[key]) > limit
           for key, limit in (("blocks", MAX_BLOCKS), ("connections", MAX_EDGES))):
        raise GraphProblem("complexity")
    seen = set()
    for block in graph["blocks"]:
        _shape(block, {"id", "type", "version", "label", "parameters", "x", "y"})
        name = _identifier(block["id"])
        if name in seen:
            raise GraphProblem("duplicate", name)
        seen.add(name)
        _version(block["version"])
        kind = TYPES.get(_identifier(block["type"]))
        if kind is None:
            raise GraphProblem("unknown", name)
        label = block["label"]
        if not isinstance(label, str) or not 1 <= len(label) <= 64 or not label.strip() or not label.isprintable():
            raise GraphProblem("label", name)
        if any(type(block[k]) is not int or not 0 <= block[k] <= 4000 for k in ("x", "y")):
            raise GraphProblem("position", name)
        param = kind.parameter
        _shape(block["parameters"], {param} if param else set())
        if not param:
            continue
        value = block["parameters"][param]
        if param == "entity_id":
            if not isinstance(value, str) or value and not _SENSOR.fullmatch(value):
                raise GraphProblem("source", name)
        else:
            maximum = 100 if kind.unit is Unit.PERCENT or param == "factor" else 1_000_000
            if not isinstance(value, str) or not _VALUE.fullmatch(value) or Decimal(value) > maximum:
                raise GraphProblem("number", name)
    for edge in graph["connections"]:
        _shape(edge, {"source", "output", "target", "input"})
        for value in edge.values():
            _identifier(value)


def compile_studio(graph: dict, sensors: Mapping[str, Unit]) -> CompiledGraph:
    """Use the shared typed compiler with additional entity and per-port diagnostics."""
    check_document(graph)
    instances = tuple(BlockInstance(b["id"], b["type"], b["version"]) for b in graph["blocks"])
    wires = tuple(BlockConnection(**item) for item in graph["connections"])
    nodes = {b.instance_id: _REGISTRY.resolve(b.type_id, b.version) for b in instances}
    assigned = set()
    for wire in wires:
        dest, src = nodes.get(wire.target), nodes.get(wire.source)
        target = next((p for p in dest.inputs if p.name == wire.input), None) if dest else None
        output = next((p for p in src.outputs if p.name == wire.output), None) if src else None
        if not target or not output:
            raise GraphProblem("port", wire.target, wire.input)
        key = (wire.target, wire.input)
        if key in assigned:
            raise GraphProblem("occupied", *key)
        if output.unit.dimension is not target.unit.dimension:
            raise GraphProblem("dimension", *key)
        assigned.add(key)
    for name, node in nodes.items():
        for port in node.inputs:
            if port.required and (name, port.name) not in assigned:
                raise GraphProblem("missing", name, port.name)
    try:
        compiled = compile_graph(_REGISTRY, instances, wires, schema_version=graph["schema_version"])
    except ValueError as error:
        raise GraphProblem("cycle") from error
    for block in graph["blocks"]:
        if "entity_id" in block["parameters"]:
            unit = sensors.get(block["parameters"]["entity_id"])
            if unit is None or unit.dimension is not TYPES[block["type"]].unit.dimension:
                raise GraphProblem("source", block["id"])
    return compiled


def inspect_graph(graph: dict, compiled: CompiledGraph, readings: Mapping[str, tuple[Quantity, str]]) -> dict:
    """Propagate unavailable values and the oldest input time through the acyclic graph."""
    parents = {(wire.target, wire.input): wire.source for wire in compiled.connections}
    by_id = {b["id"]: b for b in graph["blocks"]}
    values: dict[str, tuple[Quantity, str]] = {}
    result = {}
    for name in compiled.order:
        node = by_id[name]
        kind = TYPES[node["type"]]
        params = node["parameters"]
        result[name] = {"value": None, "unit": kind.unit.value, "reported_at": None, "above_limit": None}
        if kind.parameter == "entity_id":
            if (sample := readings.get(params["entity_id"])) is None:
                continue
            quantity, stamp = sample
            value = quantity.to(kind.unit).value
        else:
            inputs = [parents[name, port.name] for port in kind.definition.inputs]
            if any(parent not in values for parent in inputs):
                continue
            stamp = min(values[parent][1] for parent in inputs)
            numbers = [values[parent][0].value for parent in inputs]
            value = numbers[0]
            if node["type"] == "sum":
                value += numbers[1]
            elif node["type"] == "difference":
                value -= numbers[1]
            elif node["type"] == "scale":
                value *= Decimal(params["factor"])
        if abs(value) > 1_000_000 or kind.unit is Unit.PERCENT and not 0 <= value <= 100:
            continue
        values[name] = Quantity(value, kind.unit), stamp
        result[name].update(value=str(value), reported_at=stamp)
        if kind.parameter == "limit":
            result[name]["above_limit"] = value > Decimal(params["limit"])
    return result
