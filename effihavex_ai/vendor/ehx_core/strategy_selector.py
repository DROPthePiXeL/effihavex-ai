"""Resource-aware operational optimization strategy selector (pure Python stdlib).

Never classifies time-limited MILP, rolling MPC, reused schedules, or rule-based
fallbacks as proven optimal. Balances economic upside against N100 compute cost.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite


class OptimizationStrategy(StrEnum):
    RULE_BASED_FALLBACK = "rule_based_fallback"
    REUSE_PREVIOUS_VALIDATED = "reuse_previous_validated"
    TIME_LIMITED_MILP = "time_limited_milp"
    ROLLING_HORIZON_MPC = "rolling_horizon_mpc"


@dataclass(frozen=True, slots=True)
class StrategyInputs:
    compute_budget_s: float
    interval_count: int
    device_count: int
    data_quality_score: int
    worker_available: bool
    circuit_open: bool = False
    under_pressure: bool = False
    has_fresh_validated_plan: bool = False
    expected_savings_pln: float | None = None
    min_worthwhile_savings_pln: float = 0.25
    solver_last_status: str | None = None

    def __post_init__(self) -> None:
        if not isfinite(self.compute_budget_s) or self.compute_budget_s < 0:
            raise ValueError("compute_budget_s must be finite and non-negative")
        if self.interval_count < 1 or self.device_count < 0:
            raise ValueError("invalid problem dimensions")
        if not 0 <= self.data_quality_score <= 100:
            raise ValueError("data_quality_score must be within [0, 100]")


@dataclass(frozen=True, slots=True)
class StrategySelection:
    strategy: OptimizationStrategy
    time_limit_s: float
    accepted_mip_gap: float
    mpc_window_intervals: int | None
    expected_gain_per_compute_second: float | None
    reasons: tuple[str, ...]
    proven_optimal_claimed: bool = False

    def __post_init__(self) -> None:
        if self.proven_optimal_claimed:
            raise ValueError("operational selector never claims proven optimality without solver proof")


def select_optimization_strategy(inputs: StrategyInputs) -> StrategySelection:
    """Deterministically select the safest, most cost-effective operational strategy."""
    reasons: list[str] = []

    if inputs.data_quality_score < 50:
        reasons.append("low_data_quality_requires_safe_fallback")
        return StrategySelection(
            OptimizationStrategy.RULE_BASED_FALLBACK, 0.0, 1.0, None, None, tuple(reasons),
        )

    if inputs.under_pressure:
        if inputs.has_fresh_validated_plan:
            reasons.append("host_pressure_reusing_validated_plan")
            return StrategySelection(
                OptimizationStrategy.REUSE_PREVIOUS_VALIDATED, 0.0, 1.0, None, None, tuple(reasons),
            )
        reasons.append("host_pressure_fallback")
        return StrategySelection(
            OptimizationStrategy.RULE_BASED_FALLBACK, 0.0, 1.0, None, None, tuple(reasons),
        )

    if not inputs.worker_available or inputs.circuit_open:
        if inputs.has_fresh_validated_plan:
            reasons.append("worker_unavailable_reusing_validated_plan")
            return StrategySelection(
                OptimizationStrategy.REUSE_PREVIOUS_VALIDATED, 0.0, 1.0, None, None, tuple(reasons),
            )
        reasons.append("worker_unavailable_rule_based_fallback")
        return StrategySelection(
            OptimizationStrategy.RULE_BASED_FALLBACK, 0.0, 1.0, None, None, tuple(reasons),
        )

    if inputs.solver_last_status in {"infeasible", "invalid_solution"}:
        reasons.append(f"previous_solver_status_{inputs.solver_last_status}")
        return StrategySelection(
            OptimizationStrategy.RULE_BASED_FALLBACK, 0.0, 1.0, None, None, tuple(reasons),
        )

    if inputs.compute_budget_s < 2.0:
        if inputs.has_fresh_validated_plan:
            reasons.append("tight_budget_reusing_validated_plan")
            return StrategySelection(
                OptimizationStrategy.REUSE_PREVIOUS_VALIDATED, 0.0, 1.0, None, None, tuple(reasons),
            )
        reasons.append("tight_budget_rule_based_fallback")
        return StrategySelection(
            OptimizationStrategy.RULE_BASED_FALLBACK, 0.0, 1.0, None, None, tuple(reasons),
        )

    if (
        inputs.expected_savings_pln is not None
        and inputs.expected_savings_pln < inputs.min_worthwhile_savings_pln
    ):
        reasons.append("marginal_expected_savings_below_threshold")
        return StrategySelection(
            OptimizationStrategy.RULE_BASED_FALLBACK,
            0.0,
            1.0,
            None,
            inputs.expected_savings_pln / max(1.0, inputs.compute_budget_s),
            tuple(reasons),
        )

    # Large horizons or many coupled devices favor rolling-horizon MPC.
    if inputs.interval_count > 192 or inputs.device_count >= 5:
        budget = min(inputs.compute_budget_s, 6.0)
        gain_rate = (inputs.expected_savings_pln / budget) if inputs.expected_savings_pln is not None else None
        reasons.append("large_problem_rolling_mpc")
        return StrategySelection(
            OptimizationStrategy.ROLLING_HORIZON_MPC,
            budget,
            0.12,
            96,
            gain_rate,
            tuple(reasons),
        )

    budget = min(inputs.compute_budget_s, 5.0)
    gain_rate = (inputs.expected_savings_pln / budget) if inputs.expected_savings_pln is not None else None
    reasons.append("worker_available_time_limited_milp")
    return StrategySelection(
        OptimizationStrategy.TIME_LIMITED_MILP,
        budget,
        0.06,
        None,
        gain_rate,
        tuple(reasons),
    )
