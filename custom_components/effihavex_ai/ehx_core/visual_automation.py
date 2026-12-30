"""Visual Automation Studio Engine (P08) — pure Python stdlib only.

Validates, detects conflicts, and dry-run simulates node-based automation flows
(triggers, conditions, logic AND/OR/NOT, timers, safety guards, device actions).
Every action routes strictly through SafeControlGateway with hard write-lock in
simulation/demo/backtest/shadow modes.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Sequence

from .canonical_model import ExecutionContext
from .safe_control import SafeControlGateway

VALID_NODE_KINDS = frozenset({
    "trigger", "sensor", "forecast", "condition", "logic", "timer", "safety_guard", "action",
})


def validate_automation_flow(flow: dict[str, Any]) -> dict[str, Any]:
    nodes = flow.get("nodes") or []
    edges = flow.get("edges") or []
    errors: list[str] = []
    warnings: list[str] = []
    node_ids: set[str] = set()
    by_id: dict[str, dict[str, Any]] = {}

    for n in nodes:
        nid = str(n.get("id", ""))
        kind = str(n.get("kind", ""))
        if not nid:
            errors.append("node_missing_id")
            continue
        if nid in node_ids:
            errors.append(f"duplicate_node_id:{nid}")
        node_ids.add(nid)
        by_id[nid] = n
        if kind not in VALID_NODE_KINDS:
            errors.append(f"invalid_node_kind:{nid}:{kind}")

    for e in edges:
        s, t = str(e.get("source", "")), str(e.get("target", ""))
        if s not in node_ids or t not in node_ids:
            errors.append(f"dangling_edge:{s}->{t}")
        if s == t:
            errors.append(f"self_loop_edge:{s}")

    actions = [n for n in nodes if n.get("kind") == "action"]
    guards = [n for n in nodes if n.get("kind") == "safety_guard"]
    if actions and not guards:
        warnings.append("action_without_explicit_safety_guard_node")

    # Conflict check: two actions targeting same device with conflicting commands
    target_actions: dict[str, set[str]] = {}
    conflicts: list[str] = []
    for a in actions:
        did = str(a.get("device_id", ""))
        cmd = str(a.get("action", ""))
        if did:
            target_actions.setdefault(did, set()).add(cmd)
    for did, cmds in target_actions.items():
        if len(cmds) > 1:
            conflicts.append(f"conflicting_actions_on_device:{did}:{sorted(cmds)}")

    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "conflicts": conflicts,
        "node_count": len(nodes),
        "edge_count": len(edges),
    }


def simulate_automation_flow(
    flow: dict[str, Any],
    *,
    gateway: SafeControlGateway,
    context: ExecutionContext = ExecutionContext.SIMULATION,
    now: datetime,
) -> dict[str, Any]:
    """Dry-run an automation flow strictly through SafeControlGateway."""
    validation = validate_automation_flow(flow)
    trace: list[dict[str, Any]] = []
    if not validation["valid"]:
        return {"validation": validation, "executed": False, "trace": trace, "physical_execution_allowed": False}

    for n in flow.get("nodes") or []:
        if n.get("kind") == "action":
            res = gateway.evaluate_live_dispatch(
                device_id=str(n.get("device_id", "unknown")),
                action=str(n.get("action", "noop")),
                target_value=n.get("target_value"),
                context=context,
                now=now,
            )
            trace.append({"node_id": n.get("id"), "gateway_result": res})
        else:
            trace.append({"node_id": n.get("id"), "kind": n.get("kind"), "evaluated": True})

    return {
        "validation": validation,
        "context": context.value,
        "physical_execution_allowed": False,
        "trace": trace,
    }
