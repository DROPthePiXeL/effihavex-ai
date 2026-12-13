"""Directed electrical topology and interval-aligned energy reconciliation."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from .contracts import SCHEMA_VERSION, required_text, validate_schema
from .engineering import Quantity, Unit, finite_decimal
from .temporal import TimeInterval, as_utc


class ElectricalBoundary(StrEnum):
    AC = "AC"
    DC = "DC"


@dataclass(frozen=True, slots=True)
class EnergyNode:
    node_id: str
    boundary: ElectricalBoundary | None

    def __post_init__(self) -> None:
        required_text(self.node_id, "node_id")
        if self.boundary is not None:
            object.__setattr__(self, "boundary", ElectricalBoundary(self.boundary))


@dataclass(frozen=True, slots=True)
class EnergyEdge:
    edge_id: str
    from_node: str
    to_node: str
    boundary: ElectricalBoundary

    def __post_init__(self) -> None:
        required_text(self.edge_id, "edge_id")
        required_text(self.from_node, "from_node")
        required_text(self.to_node, "to_node")
        if self.from_node == self.to_node:
            raise ValueError("an energy edge needs distinct endpoints")
        object.__setattr__(self, "boundary", ElectricalBoundary(self.boundary))


@dataclass(frozen=True, slots=True)
class EnergyTopology:
    topology_id: str
    nodes: tuple[EnergyNode, ...]
    edges: tuple[EnergyEdge, ...]
    observed_at: datetime
    source: str
    configuration_revision: str
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        for field in ("topology_id", "source", "configuration_revision"):
            required_text(getattr(self, field), field)
        nodes, edges = tuple(self.nodes), tuple(self.edges)
        by_id = {node.node_id: node for node in nodes}
        edge_ids = {edge.edge_id for edge in edges}
        if not nodes or len(by_id) != len(nodes) or len(edge_ids) != len(edges):
            raise ValueError("a topology requires nodes and distinct node and edge IDs")
        for edge in edges:
            if edge.from_node not in by_id or edge.to_node not in by_id:
                raise ValueError(f"unknown endpoint for energy edge {edge.edge_id}")
            for node_id in (edge.from_node, edge.to_node):
                declared = by_id[node_id].boundary
                if declared is not None and edge.boundary is not declared:
                    raise ValueError(f"mismatched electrical boundary for energy edge {edge.edge_id}")
        object.__setattr__(self, "nodes", nodes)
        object.__setattr__(self, "edges", edges)
        object.__setattr__(self, "observed_at", as_utc(self.observed_at))


@dataclass(frozen=True, slots=True)
class FlowReading:
    interval: TimeInterval
    energy: Quantity

    def __post_init__(self) -> None:
        energy = self.energy.to(Unit.KWH)
        if energy.value < 0:
            raise ValueError("directed flow magnitudes must be non-negative")
        object.__setattr__(self, "energy", energy)


@dataclass(frozen=True, slots=True)
class EnergyBalance:
    interval: TimeInterval
    balanced: bool | None
    net: Quantity | None
    missing_edges: tuple[str, ...] = ()
    misaligned_edges: tuple[str, ...] = ()


def node_balance(
    topology: EnergyTopology,
    node_id: str,
    measurements: Mapping[str, FlowReading],
    *,
    interval: TimeInterval,
    absolute_tolerance: Quantity = Quantity("0.000001", Unit.KWH),
    relative_tolerance: Decimal = Decimal("0.000001"),
) -> EnergyBalance:
    """Reconcile a junction over one fully measured interval."""
    if node_id not in {node.node_id for node in topology.nodes}:
        raise ValueError(f"unknown energy node {node_id}")
    absolute = absolute_tolerance.to(Unit.KWH).value
    relative = finite_decimal(relative_tolerance)
    if absolute < 0 or relative < 0:
        raise ValueError("balance tolerances must be non-negative")
    unknown_edges = measurements.keys() - {edge.edge_id for edge in topology.edges}
    if unknown_edges:
        raise ValueError(f"unknown energy edges: {sorted(unknown_edges)}")
    inbound = outbound = Decimal(0)
    missing: list[str] = []
    misaligned: list[str] = []
    found_edge = False
    for edge in topology.edges:
        if node_id not in (edge.from_node, edge.to_node):
            continue
        found_edge = True
        sample = measurements.get(edge.edge_id)
        if sample is None:
            missing.append(edge.edge_id)
        elif sample.interval != interval:
            misaligned.append(edge.edge_id)
        elif edge.to_node == node_id:
            inbound += sample.energy.value
        else:
            outbound += sample.energy.value
    if not found_edge or missing or misaligned:
        return EnergyBalance(interval, None, None, tuple(missing), tuple(misaligned))
    net = inbound - outbound
    tolerance = max(absolute, relative * max(inbound, outbound))
    return EnergyBalance(interval, abs(net) <= tolerance, Quantity(net, Unit.KWH))
