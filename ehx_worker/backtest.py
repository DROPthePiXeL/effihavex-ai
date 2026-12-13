"""Causal rolling simulation of grid, PV and battery planning."""

from bisect import bisect_left
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from math import fsum, isfinite
from typing import Protocol

from custom_components.effihavex_ai.ehx_core.contracts import required_text
from custom_components.effihavex_ai.ehx_core.engineering import Unit, finite_decimal
from custom_components.effihavex_ai.ehx_core.forecasts import ForecastSnapshot
from custom_components.effihavex_ai.ehx_core.tariffs import (
    CostProjection, GridEnergy, Settlement, SettlementRule, TariffSchedule, project_cost, settle,
)
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval, as_utc

from .digital_twin import BatteryModel, ElectricalInput, ElectricalStep, advance_electrical
from .optimization import (
    MAX_INTERVALS, OptimizationResult, PlanningInterval, S1Problem, SolveStatus, SolverSettings,
    solve_s1, validate_schedule,
)


_MAX_VINTAGES = 4_032


class Strategy(StrEnum):
    IDLE = "idle"
    SELF_CONSUMPTION = "self_consumption"
    MPC = "mpc"


class DecisionReason(StrEnum):
    IDLE = "idle"
    SELF_CONSUMPTION = "forecast_surplus"
    OPTIMIZED = "validated_milp"
    FALLBACK_FORECAST = "missing_forecast"
    FALLBACK_TARIFF = "missing_tariff"
    FALLBACK_SOLVER = "solver_failure"
    FALLBACK_VALIDATION = "invalid_proposal"


@dataclass(frozen=True, slots=True)
class ForecastVintage:
    snapshot: ForecastSnapshot
    available_at: datetime

    def __post_init__(self) -> None:
        available = as_utc(self.available_at)
        if available < self.snapshot.issued_at:
            raise ValueError("a forecast cannot be available before its issue")
        object.__setattr__(self, "available_at", available)


@dataclass(frozen=True, slots=True)
class TariffVintage:
    schedule: TariffSchedule
    rule: SettlementRule
    available_at: datetime

    def __post_init__(self) -> None:
        available = as_utc(self.available_at)
        if available < self.schedule.published_at:
            raise ValueError("a tariff cannot be available before publication")
        if self.schedule.currency != self.rule.currency:
            raise ValueError("tariff and rule currencies differ")
        object.__setattr__(self, "available_at", available)


@dataclass(frozen=True, slots=True)
class ReplaySettings:
    configuration_revision: str
    pv_signal: str
    load_signal: str
    currency: str
    grid_import_limit_kw: float
    grid_export_limit_kw: float
    horizon_slots: int = 192
    minimum_terminal_kwh: float | None = None
    throughput_cost_per_kwh: Decimal = Decimal(0)
    solver: SolverSettings = SolverSettings()

    def __post_init__(self) -> None:
        for field in ("configuration_revision", "pv_signal", "load_signal"):
            required_text(getattr(self, field), field)
        if self.pv_signal == self.load_signal:
            raise ValueError("PV and base load must have distinct signals")
        if not isinstance(self.currency, str) or len(self.currency) != 3 or any(
            not "A" <= character <= "Z" for character in self.currency
        ):
            raise ValueError("settlement currency must be a three-letter uppercase code")
        if type(self.horizon_slots) is not int or not 1 <= self.horizon_slots <= MAX_INTERVALS:
            raise ValueError("replay horizon is outside the planning bound")
        for field in ("grid_import_limit_kw", "grid_export_limit_kw", "minimum_terminal_kwh"):
            value = getattr(self, field)
            if value is not None or field != "minimum_terminal_kwh":
                if type(value) not in (int, float) or not isfinite(value) or value < 0:
                    raise ValueError(f"{field} must be finite and non-negative")
        cost = finite_decimal(self.throughput_cost_per_kwh)
        if cost < 0:
            raise ValueError("battery throughput cost must be non-negative")
        object.__setattr__(self, "throughput_cost_per_kwh", cost)


@dataclass(frozen=True, slots=True)
class ReplayDecision:
    interval: TimeInterval
    reason: DecisionReason
    charge_kw: float = 0.0
    discharge_kw: float = 0.0
    curtailment_kw: float = 0.0
    forecast_ids: tuple[str, ...] = ()
    tariff_revision: str | None = None
    rule_revision: str | None = None
    solver_status: SolveStatus | None = None


@dataclass(frozen=True, slots=True)
class ReplayStep:
    decision: ReplayDecision
    realized: ElectricalStep


@dataclass(frozen=True, slots=True)
class ReplayResult:
    strategy: Strategy
    steps: tuple[ReplayStep, ...]
    bill: Settlement
    battery_throughput_kwh: float
    battery_throughput_cost: Decimal
    unserved_kwh: float
    terminal_kwh: float
    terminal_shortfall_kwh: float


class Planner(Protocol):
    def __call__(self, problem: S1Problem, *, settings: SolverSettings) -> OptimizationResult: ...


def _forecast_powers(
    vintages: tuple[ForecastVintage, ...], signal: str, revision: str,
    intervals: tuple[TimeInterval, ...],
) -> tuple[str, tuple[float, ...]] | None:
    as_of = intervals[0].start
    for vintage in vintages:
        snapshot = vintage.snapshot
        if vintage.available_at > as_of or snapshot.signal_id != signal:
            continue
        if snapshot.configuration_revision != revision:
            continue
        begin = bisect_left(snapshot.points, as_of, key=lambda point: point.interval.start)
        selected = snapshot.points[begin:begin + len(intervals)]
        if tuple(point.interval for point in selected) != intervals:
            continue
        if any(point.p50.unit is not Unit.KW or point.p50.value < 0 for point in selected):
            continue
        values = tuple(float(point.p50.value) for point in selected)
        if all(map(isfinite, values)):
            return snapshot.snapshot_id, values
    return None


def _decision_prices(
    vintages: tuple[TariffVintage, ...], currency: str,
    intervals: tuple[TimeInterval, ...], peak: Decimal,
) -> tuple[TariffVintage, CostProjection] | None:
    horizon = TimeInterval(intervals[0].start, intervals[-1].end)
    for vintage in vintages:
        if vintage.available_at > horizon.start or vintage.schedule.currency != currency:
            continue
        try:
            projection = project_cost(
                vintage.schedule, vintage.rule, horizon, intervals,
                as_of=horizon.start, peak_floor_kw=peak,
            )
        except ValueError:
            continue
        return vintage, projection
    return None


def _decide(
    strategy: Strategy, settings: ReplaySettings, battery: BatteryModel, stored_kwh: float,
    peak: Decimal, intervals: tuple[TimeInterval, ...], forecasts: tuple[ForecastVintage, ...],
    prices: tuple[TariffVintage, ...], planner: Planner,
) -> ReplayDecision:
    interval = intervals[0]
    if strategy is Strategy.IDLE:
        return ReplayDecision(interval, DecisionReason.IDLE)
    if strategy is Strategy.SELF_CONSUMPTION:
        intervals = intervals[:1]
    pv = _forecast_powers(forecasts, settings.pv_signal, settings.configuration_revision, intervals)
    load = _forecast_powers(forecasts, settings.load_signal, settings.configuration_revision, intervals)
    if pv is None or load is None:
        return ReplayDecision(interval, DecisionReason.FALLBACK_FORECAST)
    forecast_ids = (pv[0], load[0])
    if strategy is Strategy.SELF_CONSUMPTION:
        surplus = pv[1][0] - load[1][0]
        # Set a direction from information known at the boundary. The twin enforces capacity.
        return ReplayDecision(
            interval, DecisionReason.SELF_CONSUMPTION,
            charge_kw=min(battery.charge_limit_kw, max(0.0, surplus)),
            discharge_kw=min(battery.discharge_limit_kw, max(0.0, -surplus)),
            forecast_ids=forecast_ids,
        )
    selected = _decision_prices(prices, settings.currency, intervals, peak)
    if selected is None:
        return ReplayDecision(interval, DecisionReason.FALLBACK_TARIFF, forecast_ids=forecast_ids)
    vintage, projection = selected
    audit = ReplayDecision(
        interval, DecisionReason.FALLBACK_SOLVER, forecast_ids=forecast_ids,
        tariff_revision=vintage.schedule.revision, rule_revision=vintage.rule.revision,
    )
    try:
        points = tuple(
            PlanningInterval(slot, pv_kw, demand_kw, settings.grid_import_limit_kw, settings.grid_export_limit_kw)
            for slot, pv_kw, demand_kw in zip(intervals, pv[1], load[1], strict=True)
        )
        plan = S1Problem(
            battery, stored_kwh, points, projection, settings.minimum_terminal_kwh,
            settings.throughput_cost_per_kwh,
        )
        result = planner(plan, settings=settings.solver)
    except (ArithmeticError, OSError, RuntimeError, ValueError):
        return replace(audit, solver_status=SolveStatus.SOLVER_ERROR)
    if not isinstance(result, OptimizationResult):
        return replace(audit, reason=DecisionReason.FALLBACK_VALIDATION, solver_status=SolveStatus.INVALID_SOLUTION)
    audit = replace(audit, solver_status=result.status)
    if result.status is SolveStatus.FEASIBLE_LIMIT:
        limit = settings.solver.accepted_incumbent_gap
        if limit is None or type(result.mip_gap) not in (int, float) or not 0 <= result.mip_gap <= limit:
            return audit
    elif result.status is not SolveStatus.OPTIMAL:
        return audit
    try:
        violations = validate_schedule(plan, result.schedule)
    except (AttributeError, ArithmeticError, TypeError, ValueError):
        return replace(audit, reason=DecisionReason.FALLBACK_VALIDATION, solver_status=SolveStatus.INVALID_SOLUTION)
    if violations:
        return replace(audit, reason=DecisionReason.FALLBACK_VALIDATION)
    first = result.schedule[0]
    hours = float(interval.duration_hours)
    charge = first.charge_kwh / hours if first.charge_kwh > first.discharge_kwh else 0.0
    discharge = first.discharge_kwh / hours if first.discharge_kwh > first.charge_kwh else 0.0
    return replace(
        audit, reason=DecisionReason.OPTIMIZED,
        charge_kw=max(0.0, charge), discharge_kw=max(0.0, discharge),
        curtailment_kw=max(0.0, first.curtailed_kwh / hours),
    )


def backtest_s1(
    battery: BatteryModel, initial_kwh: float, actuals: tuple[ElectricalInput, ...],
    forecasts: tuple[ForecastVintage, ...], tariffs: tuple[TariffVintage, ...],
    final_tariff: TariffVintage, settings: ReplaySettings, *,
    strategy: Strategy = Strategy.MPC, planner: Planner = solve_s1,
) -> ReplayResult:
    """Replan at each boundary, then apply one request to the realized virtual system."""
    strategy = Strategy(strategy)
    if not 1 <= len(actuals) <= MAX_INTERVALS:
        raise ValueError("replay length is outside the supported bound")
    initial_kwh = float(finite_decimal(initial_kwh))
    for target in (initial_kwh, settings.minimum_terminal_kwh):
        if target is not None and not battery.reserve_kwh <= target <= battery.capacity_kwh:
            raise ValueError("initial and terminal energy must be within battery limits")
    terminal = initial_kwh if settings.minimum_terminal_kwh is None else settings.minimum_terminal_kwh
    settings = replace(settings, minimum_terminal_kwh=terminal)
    if len(forecasts) > _MAX_VINTAGES or len(tariffs) > _MAX_VINTAGES:
        raise ValueError("replay vintage count exceeds the supported bound")
    timeline = tuple(value.interval for value in actuals)
    if any(a.end != b.start for a, b in zip(timeline, timeline[1:])):
        raise ValueError("replay must cover consecutive intervals")
    if any(value.battery_charge_kw or value.battery_discharge_kw or value.pv_curtailment_kw for value in actuals):
        raise ValueError("realized inputs must not embed another strategy's requests")
    billing = TimeInterval(timeline[0].start, timeline[-1].end)
    if final_tariff.schedule.currency != settings.currency:
        raise ValueError("final bill must use the configured currency")
    project_cost(
        final_tariff.schedule, final_tariff.rule, billing, timeline, as_of=final_tariff.available_at,
    )
    forecast_by_id: dict[str, ForecastVintage] = {}
    for vintage in forecasts:
        identity = vintage.snapshot.snapshot_id
        if forecast_by_id.setdefault(identity, vintage) != vintage:
            raise ValueError("conflicting forecast vintages have the same ID")
    tariff_by_id: dict[tuple[str, str, str, str], TariffVintage] = {}
    for vintage in tariffs:
        identity = (vintage.schedule.tariff_id, vintage.schedule.revision,
                    vintage.rule.rule_id, vintage.rule.revision)
        if tariff_by_id.setdefault(identity, vintage) != vintage:
            raise ValueError("conflicting tariff vintages have the same ID")
    forecasts = tuple(sorted(forecast_by_id.values(), key=lambda item: (
        item.snapshot.issued_at, item.available_at, item.snapshot.snapshot_id,
    ), reverse=True))
    tariffs = tuple(sorted(tariff_by_id.values(), key=lambda item: (
        item.schedule.published_at, item.available_at, item.schedule.tariff_id,
        item.schedule.revision, item.rule.rule_id, item.rule.revision,
    ), reverse=True))
    stored_kwh = initial_kwh
    peak = Decimal(0)
    steps = []
    energy = []
    for index, observed in enumerate(actuals):
        horizon = timeline[index:index + settings.horizon_slots]
        decision = _decide(strategy, settings, battery, stored_kwh, peak, horizon, forecasts, tariffs, planner)
        charge, discharge = decision.charge_kw, decision.discharge_kw
        surplus = observed.pv_kw - observed.load_kw
        if strategy is Strategy.SELF_CONSUMPTION:
            # The rule only exchanges energy with realized local surplus or demand.
            charge = min(charge, max(0.0, surplus))
            discharge = min(discharge, max(0.0, -surplus))
        realized = advance_electrical(battery, stored_kwh, replace(
            observed, battery_charge_kw=charge, battery_discharge_kw=discharge,
            pv_curtailment_kw=min(decision.curtailment_kw, max(0.0, surplus)),
            grid_import_limit_kw=min(settings.grid_import_limit_kw, observed.grid_import_limit_kw),
            grid_export_limit_kw=min(settings.grid_export_limit_kw, observed.grid_export_limit_kw),
        ))
        steps.append(ReplayStep(decision, realized))
        stored_kwh = realized.stored_kwh
        sample = GridEnergy(realized.interval, Decimal(str(realized.grid_import_kwh)),
                            Decimal(str(realized.grid_export_kwh)))
        energy.append(sample)
        peak = max(peak, sample.import_kwh / sample.interval.duration_hours)
    bill = settle(
        final_tariff.schedule, final_tariff.rule, billing, tuple(energy), as_of=final_tariff.available_at,
    )
    throughput = fsum(step.realized.charge_kwh + step.realized.discharge_kwh for step in steps)
    return ReplayResult(
        strategy, tuple(steps), bill, throughput, Decimal(str(throughput)) * settings.throughput_cost_per_kwh,
        fsum(step.realized.unserved_kwh for step in steps), stored_kwh, max(0.0, terminal - stored_kwh),
    )
