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


def thermal_power_kw(
    mass_flow_kg_s: Decimal | float | str,
    specific_heat_kj_kg_k: Decimal | float | str,
    delta_t_k: Decimal | float | str,
) -> Decimal:
    """Compute hydraulic thermal power Q = m_dot * c_p * dT (kW).

    Mass flow is in kg/s, specific heat in kJ/(kg·K) (water ≈ 4.186),
    and delta_t_k = T_supply - T_return in K (or °C).
    """
    m_dot = finite_decimal(mass_flow_kg_s)
    c_p = finite_decimal(specific_heat_kj_kg_k)
    d_t = finite_decimal(delta_t_k)
    if m_dot < 0:
        raise ValueError("mass_flow_kg_s must be non-negative")
    if c_p <= 0:
        raise ValueError("specific_heat_kj_kg_k must be positive")
    return (m_dot * c_p * d_t).quantize(Decimal("0.0001"))


def compute_cop(
    thermal_output_kw: Decimal | float | str | None,
    electrical_input_kw: Decimal | float | str | None,
) -> Decimal | None:
    """Return COP = Q_th / P_el only when both inputs are valid and P_el > 0."""
    if thermal_output_kw is None or electrical_input_kw is None:
        return None
    q_th = finite_decimal(thermal_output_kw)
    p_el = finite_decimal(electrical_input_kw)
    if p_el <= 0 or q_th < 0:
        return None
    return (q_th / p_el).quantize(Decimal("0.01"))


def multi_resource_balance(
    *,
    domain: str,
    inputs: Decimal | float | str,
    outputs: Decimal | float | str,
    storage_delta: Decimal | float | str = Decimal(0),
    losses: Decimal | float | str = Decimal(0),
    exports: Decimal | float | str = Decimal(0),
    battery_counted_as_primary_generation: bool = False,
    tolerance_abs: Decimal = Decimal("0.001"),
    tolerance_rel: Decimal = Decimal("0.01"),
) -> dict[str, object]:
    """Validate physical conservation: inputs - outputs - storage_delta - losses - exports == 0.

    Storage discharge is a storage delta, never primary generation.
    """
    if battery_counted_as_primary_generation:
        raise ValueError("battery/buffer discharge cannot be counted as primary generation")
    inp = finite_decimal(inputs)
    out = finite_decimal(outputs)
    stor = finite_decimal(storage_delta)
    loss = finite_decimal(losses)
    exp = finite_decimal(exports)
    if min(inp, out, loss, exp) < 0:
        raise ValueError("balance flow magnitudes must be non-negative")
    residual = inp - out - stor - loss - exp
    scale = max(inp, out + abs(stor) + loss + exp)
    tol = max(tolerance_abs, tolerance_rel * scale)
    return {
        "domain": domain,
        "balanced": abs(residual) <= tol,
        "residual": str(residual.quantize(Decimal("0.0001"))),
        "tolerance": str(tol.quantize(Decimal("0.0001"))),
        "inputs": str(inp),
        "outputs": str(out),
        "storage_delta": str(stor),
        "losses": str(loss),
        "exports": str(exp),
    }
