"""Versioned declarative block registry and typed acyclic graph compiler."""

from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from types import MappingProxyType
from typing import Mapping

from .contracts import required_text, validate_schema
from .engineering import Unit


@dataclass(frozen=True, slots=True)
class Port:
    name: str
    unit: Unit
    required: bool = True

    def __post_init__(self) -> None:
        required_text(self.name, "port name")
        object.__setattr__(self, "unit", Unit(self.unit))


@dataclass(frozen=True, slots=True)
class BlockDefinition:
    type_id: str
    version: int
    description: str
    inputs: tuple[Port, ...] = ()
    outputs: tuple[Port, ...] = ()
    proposal_only: bool = False

    def __post_init__(self) -> None:
        required_text(self.type_id, "block type")
        required_text(self.description, "block description")
        if type(self.version) is not int or self.version < 1:
            raise ValueError("block version must be a positive integer")
        for field in ("inputs", "outputs"):
            ports = tuple(getattr(self, field))
            if len(ports) > 32 or len({port.name for port in ports}) != len(ports):
                raise ValueError("block ports must have unique names with at most 32 per direction")
            object.__setattr__(self, field, ports)
        if self.proposal_only and self.outputs:
            raise ValueError("proposal-only blocks cannot connect to data outputs")


class BlockRegistry:
    def __init__(self) -> None:
        self._definitions: dict[tuple[str, int], BlockDefinition] = {}

    def register(self, definition: BlockDefinition) -> None:
        key = (definition.type_id, definition.version)
        if key in self._definitions:
            raise ValueError(f"block type and version are already registered: {key}")
        self._definitions[key] = definition

    def resolve(self, type_id: str, version: int) -> BlockDefinition:
        try:
            return self._definitions[(type_id, version)]
        except KeyError as error:
            raise ValueError(f"unknown block type and version: {(type_id, version)}") from error


@dataclass(frozen=True, slots=True)
class BlockInstance:
    instance_id: str
    type_id: str
    version: int

    def __post_init__(self) -> None:
        required_text(self.instance_id, "block instance")
        required_text(self.type_id, "block type")
        if type(self.version) is not int or self.version < 1:
            raise ValueError("block version must be a positive integer")


@dataclass(frozen=True, slots=True)
class BlockConnection:
    source: str
    output: str
    target: str
    input: str


@dataclass(frozen=True, slots=True)
class CompiledGraph:
    order: tuple[str, ...]
    definitions: Mapping[str, BlockDefinition]
    connections: tuple[BlockConnection, ...]


BLOCK_GRAPH_SCHEMA_VERSION = 1


def compile_graph(
    registry: BlockRegistry,
    blocks: tuple[BlockInstance, ...],
    connections: tuple[BlockConnection, ...],
    *,
    schema_version: int = BLOCK_GRAPH_SCHEMA_VERSION,
) -> CompiledGraph:
    """Validate metadata and topology; the compiler never loads or runs code."""
    validate_schema(schema_version, BLOCK_GRAPH_SCHEMA_VERSION)
    if len(blocks) > 256 or len(connections) > 1024:
        raise ValueError("graph exceeds supported complexity")
    definitions = {
        block.instance_id: registry.resolve(block.type_id, block.version) for block in blocks
    }
    if len(definitions) != len(blocks):
        raise ValueError("block instance IDs must be unique")
    inputs = {
        (key, port.name): port for key, block in definitions.items() for port in block.inputs
    }
    outputs = {
        (key, port.name): port for key, block in definitions.items() for port in block.outputs
    }
    dependencies: dict[str, set[str]] = {block: set() for block in definitions}
    connected: set[tuple[str, str]] = set()
    for connection in connections:
        input_key = (connection.target, connection.input)
        output = outputs.get((connection.source, connection.output))
        target = inputs.get(input_key)
        if output is None or target is None:
            raise ValueError("block connection refers to a missing port")
        if input_key in connected:
            raise ValueError("an input cannot have more than one producer")
        if output.unit.dimension is not target.unit.dimension:
            raise ValueError("connection has incompatible engineering dimensions")
        connected.add(input_key)
        dependencies[connection.target].add(connection.source)
    missing = sorted(key for key, port in inputs.items() if port.required and key not in connected)
    if missing:
        raise ValueError(f"unconnected required inputs: {missing}")
    try:
        order = tuple(TopologicalSorter({
            key: sorted(dependencies[key]) for key in sorted(dependencies)
        }).static_order())
    except CycleError as error:
        raise ValueError("graph contains an unsupported cycle") from error
    return CompiledGraph(order, MappingProxyType(definitions), tuple(connections))
