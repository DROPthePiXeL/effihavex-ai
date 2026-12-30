"""Global Optimization Coordinator: cross-domain conflict resolution & safe scoring.

Pure Python stdlib only. Receives action candidates from all domain modules,
rejects unsafe/expired/unmeasured/low-confidence candidates BEFORE objective
scoring, resolves cross-domain conflicts, and normalizes objectives without
adding incomparable raw physical units.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from math import isfinite
from typing import Any, Sequence

from .temporal import as_utc


class PriorityPreset(StrEnum):
    BALANCED = "balanced"
    ECONOMY = "economy"
    COMFORT = "comfort"
    ECO = "eco"
    CUSTOM = "custom"


_PRESET_WEIGHTS: dict[PriorityPreset, dict[str, float]] = {
    PriorityPreset.BALANCED: {"cost_savings": 0.30, "comfort": 0.25, "efficiency": 0.20, "environmental": 0.15, "lifetime": 0.10},
    PriorityPreset.ECONOMY: {"cost_savings": 0.55, "comfort": 0.15, "efficiency": 0.15, "environmental": 0.05, "lifetime": 0.10},
    PriorityPreset.COMFORT: {"cost_savings": 0.10, "comfort": 0.55, "efficiency": 0.10, "environmental": 0.10, "lifetime": 0.15},
    PriorityPreset.ECO: {"cost_savings": 0.15, "comfort": 0.15, "efficiency": 0.25, "environmental": 0.35, "lifetime": 0.10},
}


@dataclass(frozen=True, slots=True)
class OptimizationPreferences:
    """User-configurable priority weights (dimensionlessly normalized to sum = 1)."""

    preset: PriorityPreset = PriorityPreset.BALANCED
    cost_savings: float = 0.30
    comfort: float = 0.25
    efficiency: float = 0.20
    environmental: float = 0.15
    lifetime: float = 0.10

    @classmethod
    def from_preset(cls, preset: PriorityPreset | str) -> OptimizationPreferences:
        p = PriorityPreset(preset)
        w = _PRESET_WEIGHTS.get(p, _PRESET_WEIGHTS[PriorityPreset.BALANCED])
        return cls(preset=p, **w)

    def normalized_weights(self) -> dict[str, float]:
        raw = {
            "cost_savings": max(0.0, float(self.cost_savings)),
            "comfort": max(0.0, float(self.comfort)),
            "efficiency": max(0.0, float(self.efficiency)),
            "environmental": max(0.0, float(self.environmental)),
            "lifetime": max(0.0, float(self.lifetime)),
        }
        total = sum(raw.values())
        if total <= 0:
            return dict(_PRESET_WEIGHTS[PriorityPreset.BALANCED])
        return {k: round(v / total, 4) for k, v in raw.items()}

    def to_dict(self) -> dict[str, Any]:
        return {"preset": self.preset.value, "weights": self.normalized_weights()}


@dataclass(frozen=True, slots=True)
class ActionCandidate:
    """One proposed action submitted by a domain module to the coordinator."""

    action_id: str
    domain: str
    device_id: str
    action: str
    expected_cost_delta_pln: float = 0.0  # negative = saving
    expected_power_kw: float = 0.0
    expected_comfort_score: float = 0.5  # [0, 1] higher = better comfort
    expected_efficiency_score: float = 0.5  # [0, 1] higher = better efficiency
    expected_environmental_score: float = 0.5  # [0, 1] higher = lower impact
    expected_lifetime_score: float = 0.5  # [0, 1] higher = gentler on equipment
    confidence: float = 0.8
    measurements_ready: bool = True
    valid_until: datetime | None = None
    hard_constraint_ok: bool = True
    safety_safe: bool = True
    conflict_tags: tuple[str, ...] = ()
    explanation: str = ""
    short_cycle_risk: bool = False
    violates_iaq_floor: bool = False


def _score_candidate(c: ActionCandidate, weights: dict[str, float]) -> float:
    # Dimensionless cost utility: map [-2.0 PLN saving .. +2.0 PLN extra] into [1.0 .. 0.0]
    cost_norm = max(0.0, min(1.0, 0.5 - (c.expected_cost_delta_pln / 4.0)))
    comfort_norm = max(0.0, min(1.0, c.expected_comfort_score))
    eff_norm = max(0.0, min(1.0, c.expected_efficiency_score))
    env_norm = max(0.0, min(1.0, c.expected_environmental_score))
    life_norm = max(0.0, min(1.0, c.expected_lifetime_score))
    return round(
        weights["cost_savings"] * cost_norm
        + weights["comfort"] * comfort_norm
        + weights["efficiency"] * eff_norm
        + weights["environmental"] * env_norm
        + weights["lifetime"] * life_norm,
        4,
    )


def coordinate_actions(
    candidates: Sequence[ActionCandidate],
    preferences: OptimizationPreferences | None = None,
    *,
    now: datetime,
    grid_limit_kw: float | None = None,
    pv_surplus_kw: float | None = None,
    min_confidence: float = 0.35,
) -> dict[str, Any]:
    """Filter unsafe/infeasible candidates, resolve cross-domain conflicts, and rank winners."""
    prefs = preferences or OptimizationPreferences.from_preset(PriorityPreset.BALANCED)
    weights = prefs.normalized_weights()
    ref_now = as_utc(now)

    accepted_pool: list[tuple[ActionCandidate, float]] = []
    rejected: list[dict[str, Any]] = []

    # 1. Hard gate BEFORE objective scoring (user weights NEVER override safety).
    for c in candidates:
        reasons: list[str] = []
        if not c.safety_safe:
            reasons.append("safety_rejected")
        if not c.hard_constraint_ok:
            reasons.append("hard_constraint_violation")
        if c.violates_iaq_floor:
            reasons.append("iaq_floor_violation")
        if not c.measurements_ready:
            reasons.append("missing_required_measurements")
        if c.valid_until is not None and as_utc(c.valid_until) <= ref_now:
            reasons.append("expired_validity_window")
        if not isfinite(c.confidence) or c.confidence < min_confidence:
            reasons.append("insufficient_confidence")
        if c.short_cycle_risk and c.expected_cost_delta_pln >= -0.25:
            reasons.append("short_cycle_wear_exceeds_marginal_saving")

        if reasons:
            rejected.append({
                "action_id": c.action_id,
                "domain": c.domain,
                "device_id": c.device_id,
                "action": c.action,
                "rejection_reasons": reasons,
                "stage": "hard_gate",
            })
            continue
        accepted_pool.append((c, _score_candidate(c, weights)))

    # Sort deterministically by descending normalized score, then action_id.
    accepted_pool.sort(key=lambda pair: (-pair[1], pair[0].action_id))

    selected: list[dict[str, Any]] = []
    conflicts_resolved: list[dict[str, Any]] = []
    seen_domains: set[str] = set()
    used_grid_kw = 0.0
    used_pv_kw = 0.0

    for c, score in accepted_pool:
        conflict_reason: str | None = None

        # Conflict 1: heating vs cooling simultaneously
        if c.domain == "heating" and "cooling" in seen_domains:
            conflict_reason = "conflict_heating_vs_cooling"
        elif c.domain == "cooling" and "heating" in seen_domains:
            conflict_reason = "conflict_cooling_vs_heating"

        # Conflict 2: ventilation reduction vs heat retention / IAQ
        if conflict_reason is None and "reduce_ventilation" in c.action and "ventilation_boost" in seen_domains:
            conflict_reason = "conflict_ventilation_vs_heat_retention"

        # Conflict 3: battery charging vs DHW sharing limited PV surplus
        if (
            conflict_reason is None
            and pv_surplus_kw is not None
            and c.domain in ("battery", "dhw")
            and "pv_share" in c.conflict_tags
        ):
            if used_pv_kw + max(0.0, c.expected_power_kw) > pv_surplus_kw + 1e-6:
                conflict_reason = "conflict_battery_vs_dhw_pv_surplus"

        # Conflict 4: EV charging / heavy loads vs grid import connection limit
        if conflict_reason is None and grid_limit_kw is not None and c.expected_power_kw > 0:
            if used_grid_kw + c.expected_power_kw > grid_limit_kw + 1e-6:
                conflict_reason = "conflict_exceeds_grid_connection_limit"

        if conflict_reason is not None:
            conflicts_resolved.append({
                "dropped_action_id": c.action_id,
                "reason": conflict_reason,
                "score": score,
            })
            rejected.append({
                "action_id": c.action_id,
                "domain": c.domain,
                "device_id": c.device_id,
                "action": c.action,
                "rejection_reasons": [conflict_reason],
                "stage": "conflict_resolution",
                "score": score,
            })
            continue

        selected.append({
            "action_id": c.action_id,
            "domain": c.domain,
            "device_id": c.device_id,
            "action": c.action,
            "normalized_score": score,
            "expected_cost_delta_pln": round(c.expected_cost_delta_pln, 3),
            "expected_power_kw": round(c.expected_power_kw, 3),
            "confidence": round(c.confidence, 3),
            "explanation": c.explanation,
        })
        seen_domains.add(c.domain)
        if "ventilation" in c.domain and "boost" in c.action:
            seen_domains.add("ventilation_boost")
        used_grid_kw += max(0.0, c.expected_power_kw)
        if "pv_share" in c.conflict_tags:
            used_pv_kw += max(0.0, c.expected_power_kw)

    return {
        "preferences": prefs.to_dict(),
        "selected": selected,
        "rejected": rejected,
        "conflicts_resolved": conflicts_resolved,
        "allocated_power_kw": round(used_grid_kw, 3),
        "grid_limit_kw": grid_limit_kw,
        "pv_surplus_kw": pv_surplus_kw,
        "physical_control_supported": False,
    }


def generate_pareto_frontier(
    candidates: Sequence[ActionCandidate],
    *,
    grid_limit_kw: float | None = None,
    pv_surplus_kw: float = 0.0,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Evaluate real candidates across priority presets and classify Pareto status.

    Returns an empty list when no real candidates are provided (never fabricates points).
    """
    if not candidates:
        return []
    from datetime import UTC
    ref_now = now if now is not None else datetime.now(UTC)
    presets = (
        ("economy", PriorityPreset.ECONOMY),
        ("balanced", PriorityPreset.BALANCED),
        ("comfort", PriorityPreset.COMFORT),
        ("eco", PriorityPreset.ECO),
        ("lifetime", PriorityPreset.CUSTOM),
    )
    points: list[dict[str, Any]] = []
    for label, preset in presets:
        prefs = (
            OptimizationPreferences(
                preset=PriorityPreset.CUSTOM,
                cost_savings=0.15, comfort=0.20, efficiency=0.15, environmental=0.10, lifetime=0.40,
            )
            if label == "lifetime"
            else OptimizationPreferences.from_preset(preset)
        )
        res = coordinate_actions(
            candidates, preferences=prefs, grid_limit_kw=grid_limit_kw, pv_surplus_kw=pv_surplus_kw, now=ref_now,
        )
        sel = res["selected"]
        total_cost = round(sum(float(a.get("expected_cost_delta_pln", a.get("expected_cost_delta", 0.0))) for a in sel), 3)
        comfort_score = round(
            max(0.0, min(100.0, sum(float(a.get("expected_comfort_score", 0.7)) * 100.0 for a in sel) / max(1, len(sel)))),
            1,
        ) if sel else 0.0
        points.append({
            "id": f"pareto_{label}",
            "label": label,
            "cost": total_cost,
            "comfort": comfort_score,
            "selected_count": len(sel),
            "rejected_count": len(res["rejected"]),
            "feasible": len(sel) > 0 or len(res["rejected"]) == 0,
            "status": "feasible" if sel else "rejected",
            "selected": label == "balanced",
            "rejected": len(sel) == 0 and len(res["rejected"]) > 0,
            "dominated": False,
        })
    # Identify Pareto-dominated feasible strategies (higher cost & <= comfort)
    for i, a in enumerate(points):
        if not a["feasible"]:
            continue
        for j, b in enumerate(points):
            if i == j or not b["feasible"]:
                continue
            if b["cost"] <= a["cost"] and b["comfort"] >= a["comfort"] and (
                b["cost"] < a["cost"] or b["comfort"] > a["comfort"]
            ):
                a["dominated"] = True
                if a["status"] == "feasible":
                    a["status"] = "dominated"
                break
    return points

