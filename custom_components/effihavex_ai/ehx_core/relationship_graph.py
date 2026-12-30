"""Global Relationship Graph (P07) — pure Python stdlib only.

Strictly distinguishes physical/configured, control-command, statistical
correlation, learned links, and validated causal relationships.
Never equates correlation with causation.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Sequence


class LinkKind(StrEnum):
    PHYSICAL_CONFIGURED = "physical_configured"
    CONTROL_COMMAND = "control_command"
    STATISTICAL_CORRELATION = "statistical_correlation"
    LEARNED_LINK = "learned_link"
    VALIDATED_CAUSAL = "validated_causal"


@dataclass(frozen=True, slots=True)
class RelationshipEdge:
    edge_id: str
    source: str
    target: str
    kind: LinkKind
    label: str
    domain: str = "general"
    correlation_r: float | None = None
    lag_minutes: float | None = None
    evidence_ref: str = ""
    confidence: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "edge_id": self.edge_id,
            "source": self.source,
            "target": self.target,
            "kind": self.kind.value,
            "is_causal": self.kind is LinkKind.VALIDATED_CAUSAL,
            "dashed": self.kind in (LinkKind.STATISTICAL_CORRELATION, LinkKind.LEARNED_LINK),
            "label": self.label,
            "domain": self.domain,
            "correlation_r": self.correlation_r,
            "lag_minutes": self.lag_minutes,
            "evidence_ref": self.evidence_ref,
            "confidence": self.confidence,
        }


def build_relationship_graph(
    nodes: Sequence[dict[str, Any]],
    edges: Sequence[RelationshipEdge],
) -> dict[str, Any]:
    causal_count = sum(1 for e in edges if e.kind is LinkKind.VALIDATED_CAUSAL)
    corr_count = sum(1 for e in edges if e.kind is LinkKind.STATISTICAL_CORRELATION)
    return {
        "nodes": list(nodes),
        "edges": [e.to_dict() for e in edges],
        "summary": {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "validated_causal_count": causal_count,
            "correlation_only_count": corr_count,
        },
        "invariant_notice": "Correlation does not imply causation. Only validated causal edges assert physical mechanisms.",
    }
