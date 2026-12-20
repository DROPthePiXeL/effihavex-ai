from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from custom_components.effihavex_ai.ehx_core import Quantity, TimeInterval, Unit
from custom_components.effihavex_ai.ehx_core.forecasts import ForecastPoint, ForecastSnapshot
from custom_components.effihavex_ai.ehx_core.tariffs import PriceWindow, SettlementRule, TariffSchedule
from ehx_worker.backtest import (
    DecisionReason, ForecastVintage, ReplaySettings, Strategy, TariffVintage, backtest_s1, compare_s1,
)
from ehx_worker.digital_twin import BatteryModel, ElectricalInput
from ehx_worker.optimization import OptimizationResult, ScheduledInterval, SolveStatus


START = datetime(2026, 12, 12, tzinfo=UTC)
HOUR = timedelta(hours=1)
BATTERY = BatteryModel(1, 1, 1, 1, 1)
SETTINGS = ReplaySettings("r1", "pv", "load", "PLN", 3, 0, horizon_slots=2)


def _timeline(count=2):
    return tuple(TimeInterval(START + i * HOUR, START + (i + 1) * HOUR) for i in range(count))


def _forecast(signal, intervals, watts, *, issue=START, available=START, revision="r1", label="base"):
    snapshot = ForecastSnapshot(
        f"{signal}-{label}", signal, issue, revision, "synthetic",
        tuple(ForecastPoint(slot, Quantity(watts, Unit.W)) for slot in intervals),
    )
    return ForecastVintage(snapshot, available)


def _tariff(intervals, rates, revision="initial", *, available=START, demand="0", export="0"):
    return TariffVintage(
        TariffSchedule("grid", revision, START, "PLN", tuple(
            PriceWindow(interval, rate, export) for interval, rate in zip(intervals, rates, strict=True)
        ), "synthetic"),
        SettlementRule(
            "billing", "1", TimeInterval(intervals[0].start, intervals[-1].end), "PLN", demand_rate=demand,
        ),
        available,
    )


def _actuals(intervals, *, load=1):
    return tuple(ElectricalInput(slot, 0, load, 3, 0) for slot in intervals)


def _forecasts(intervals):
    return (_forecast("pv", intervals, 0), _forecast("load", intervals, 1000))


def _idle_plan(problem):
    slots = tuple(
        ScheduledInterval(
            row.interval, (row.load_kw - row.pv_kw) * float(row.interval.duration_hours),
            0, 0, 0, 0, problem.initial_kwh,
        )
        for row in problem.intervals
    )
    return OptimizationResult(SolveStatus.OPTIMAL, slots)


def test_rolling_choices_exclude_late_forecasts_tariffs_and_realized_future_values():
    intervals = _timeline()
    initial_tariff = _tariff(intervals, ("0.10", "0.60"), demand="0.5")
    late_tariff = _tariff(intervals, ("0.80", "0.90"), "revision", available=START + HOUR, demand="0.5")
    late_forecast = _forecast("load", intervals, 2000, available=START + HOUR, label="corrected")
    unrelated = _forecast("load", intervals, 3000, revision="r2", label="next-config")
    future = _forecast("load", intervals[1:], 2500, issue=START + HOUR, available=START + 2 * HOUR,
                       label="future")
    profiles = []

    def planner(problem, *, settings):
        profiles.append(problem)
        return _idle_plan(problem)

    control = backtest_s1(
        BATTERY, 0, _actuals(intervals), _forecasts(intervals), (initial_tariff,),
        initial_tariff, SETTINGS, planner=planner,
    )
    changed = backtest_s1(
        BATTERY, 0, _actuals(intervals, load=2), _forecasts(intervals) + (late_forecast, unrelated, future),
        (late_tariff, initial_tariff), late_tariff, SETTINGS, planner=planner,
    )
    assert profiles[0] == profiles[2]
    assert control.steps[0].decision == changed.steps[0].decision
    assert changed.steps[1].decision.forecast_ids == ("pv-base", "load-corrected")
    assert changed.steps[1].decision.tariff_revision == "revision"
    assert changed.steps[0].realized.grid_import_kwh == 2
    assert profiles[3].pricing.peak_floor_kw == Decimal(2)
    assert changed.bill.peak_kw == Decimal(2)
    assert changed.bill.amount_due == Decimal("4.40")


def test_solver_failure_and_invalid_recommendation_leave_battery_idle():
    intervals = _timeline()
    tariff = _tariff(intervals, ("0.10", "0.60"))
    calls = []

    def rejected(problem, *, settings):
        calls.append(problem)
        if len(calls) == 1:
            return OptimizationResult(SolveStatus.LIMIT_REACHED)
        proposed = _idle_plan(problem)
        corrupt = replace(proposed.schedule[0], discharge_kwh=9)
        return replace(proposed, schedule=(corrupt,))

    result = backtest_s1(
        BATTERY, 0.5, _actuals(intervals), _forecasts(intervals), (tariff,), tariff, SETTINGS,
        planner=rejected,
    )
    assert [step.decision.reason for step in result.steps] == [
        DecisionReason.FALLBACK_SOLVER, DecisionReason.FALLBACK_VALIDATION,
    ]
    assert [step.decision.solver_status for step in result.steps] == [SolveStatus.LIMIT_REACHED, SolveStatus.OPTIMAL]
    assert result.battery_throughput_kwh == 0
    assert result.terminal_kwh == 0.5


def test_malformed_proposal_and_unexpected_type_fail_closed():
    intervals = _timeline()
    tariff = _tariff(intervals, ("0.10", "0.60"))

    def malformed(problem, *, settings):
        if len(problem.intervals) == 1:
            return None
        proposal = _idle_plan(problem)
        first = replace(proposal.schedule[0], charge_kwh="unusable")
        return replace(proposal, schedule=(first, proposal.schedule[1]))

    result = backtest_s1(
        BATTERY, 0, _actuals(intervals), _forecasts(intervals), (tariff,), tariff, SETTINGS, planner=malformed,
    )
    assert all(step.decision.reason is DecisionReason.FALLBACK_VALIDATION for step in result.steps)
    assert result.battery_throughput_kwh == 0


def test_replay_enforces_configured_grid_limits_and_reports_terminal_shortfall():
    intervals = _timeline(1)
    tariff = _tariff(intervals, ("0.10",))
    result = backtest_s1(
        BATTERY, 0, _actuals(intervals, load=3), (), (), tariff,
        replace(SETTINGS, grid_import_limit_kw=1, minimum_terminal_kwh=1), strategy=Strategy.IDLE,
    )
    assert result.steps[0].realized.grid_import_kwh == 1
    assert result.unserved_kwh == 2
    assert result.terminal_shortfall_kwh == 1


def test_negative_export_price_curtailment_is_replayed_with_local_load_priority():
    pytest.importorskip("scipy.optimize")
    intervals = _timeline(1)
    slot = intervals[0]
    tariff = _tariff(intervals, ("0.10",), export="-0.50")
    forecasts = (_forecast("pv", intervals, 2000), _forecast("load", intervals, 500))
    settings = replace(SETTINGS, grid_export_limit_kw=2)
    expected = backtest_s1(
        BATTERY, 1, (ElectricalInput(slot, 2, 0.5, 3, 2),), forecasts, (tariff,), tariff, settings,
    )
    mismatch = backtest_s1(
        BATTERY, 1, (ElectricalInput(slot, 0.5, 0.5, 3, 2),), forecasts, (tariff,), tariff, settings,
    )
    assert expected.steps[0].decision == mismatch.steps[0].decision
    assert expected.steps[0].decision.curtailment_kw == pytest.approx(1.5)
    assert expected.steps[0].realized.curtailed_kwh == pytest.approx(1.5)
    assert expected.steps[0].realized.pv_kwh == pytest.approx(2)
    assert expected.steps[0].realized.grid_export_kwh == 0
    assert mismatch.steps[0].realized.curtailed_kwh == 0
    assert mismatch.unserved_kwh == 0


def test_missing_forecast_or_tariff_does_not_read_settlement_feed_for_planning():
    intervals = _timeline()
    tariff = _tariff(intervals, ("0.10", "0.60"))
    only_second = _forecast("load", intervals[1:], 1000)

    def planner(problem, *, settings):
        pytest.fail("the planner was called with incomplete information")

    result = backtest_s1(
        BATTERY, 0, _actuals(intervals), (_forecasts(intervals)[0], only_second), (),
        tariff, SETTINGS, planner=planner,
    )
    assert [step.decision.reason for step in result.steps] == [
        DecisionReason.FALLBACK_FORECAST, DecisionReason.FALLBACK_TARIFF,
    ]
    assert result.bill.amount_due == Decimal("0.70")


def test_self_consumption_baseline_never_charges_from_unseen_pv_or_ignores_outages():
    intervals = _timeline()
    tariff = _tariff(intervals, ("0.10", "0.60"))
    forecasts = (_forecast("pv", intervals, 2000), _forecast("load", intervals, 1000))
    inputs = (ElectricalInput(intervals[0], 0, 1, 3, 0), ElectricalInput(intervals[1], 0, 1, 0, 0))
    result = backtest_s1(
        BATTERY, 0, inputs, forecasts, (tariff,), tariff, SETTINGS, strategy=Strategy.SELF_CONSUMPTION,
    )
    assert all(step.decision.charge_kw == 1 for step in result.steps)
    assert result.battery_throughput_kwh == 0
    assert result.unserved_kwh == 1


def test_actual_solver_replans_and_outperforms_battery_idle_with_same_terminal_state():
    pytest.importorskip("scipy.optimize")
    intervals = _timeline()
    tariff = _tariff(intervals, ("0.10", "0.60"))
    replay_args = (BATTERY, 0, _actuals(intervals), _forecasts(intervals), (tariff,), tariff, SETTINGS)
    controlled = backtest_s1(*replay_args)
    idle = backtest_s1(*replay_args, strategy=Strategy.IDLE)
    assert controlled.bill.amount_due == Decimal("0.20")
    assert idle.bill.amount_due == Decimal("0.70")
    assert controlled.terminal_kwh == idle.terminal_kwh == 0
    assert [step.decision.reason for step in controlled.steps] == [DecisionReason.OPTIMIZED] * 2
    assert controlled.steps[0].realized.stored_kwh == 1
    assert controlled.steps[1].realized.grid_import_kwh == 0


def test_comparison_settles_identical_prices_and_scores_selected_forecasts_only():
    intervals = _timeline()
    tariff = _tariff(intervals, ("0.10", "0.60"), export="0.10", available=START + 3 * HOUR)
    observed = (ElectricalInput(intervals[0], 2, 1, 3, 2), ElectricalInput(intervals[1], 0, 1, 3, 2))
    forecasts = (
        _forecast("load", intervals, 1000),
        _forecast("pv", intervals, 3000),
        _forecast("pv", intervals[1:], 0, issue=START + HOUR, available=START + HOUR, label="updated"),
        _forecast("pv", intervals[1:], 5000, issue=START + HOUR, available=START + 2 * HOUR, label="late"),
    )
    settings = replace(SETTINGS, grid_export_limit_kw=2, throughput_cost_per_kwh=Decimal("0.02"))

    def forbidden(*args, **kwargs):
        pytest.fail("the final settlement schedule leaked to the planning feed")

    report = compare_s1(BATTERY, 0, observed, forecasts, (), tariff, settings, reference=Strategy.IDLE,
                        planner=forbidden)
    assert report.reference is Strategy.IDLE and report.evidence == "simulated"
    idle, pv, mpc = report.results
    assert idle.metrics.total_cost == Decimal("0.50") and idle.savings == 0
    assert idle.metrics.pv_mae_kw is None and idle.metrics.forecast_samples == 0
    assert pv.metrics.total_cost == Decimal("0.04") and pv.savings == Decimal("0.46")
    assert pv.peak_difference_kw == -1 and pv.pv_difference_kwh == 1
    assert pv.cycle_difference == 1 and pv.metrics.battery_loss_kwh == 0
    assert pv.metrics.forecast_samples == 2 and pv.metrics.pv_mae_kw == 0.5 and pv.metrics.load_mae_kw == 0
    assert pv.metrics.comfort_violations is None
    assert mpc.metrics.fallback_steps == 2 and mpc.savings == 0
    assert all(step.decision.reason is DecisionReason.FALLBACK_TARIFF for step in mpc.metrics.replay.steps)
    reverse = compare_s1(
        BATTERY, 0, observed, forecasts, (), tariff, settings, reference=Strategy.SELF_CONSUMPTION,
        strategies=(Strategy.IDLE, Strategy.SELF_CONSUMPTION),
    )
    assert reverse.results[0].savings == -pv.savings


def test_comparison_never_credits_missing_service_or_unequal_terminal_energy():
    intervals = _timeline(1)
    tariff = _tariff(intervals, ("0.50",))
    strategies = (Strategy.IDLE, Strategy.SELF_CONSUMPTION)

    def compare(observed, pv, initial):
        forecasts = (_forecast("pv", intervals, pv), _forecast("load", intervals, 1000))
        return compare_s1(
            BATTERY, initial, (observed,), forecasts, (tariff,), tariff, SETTINGS,
            strategies=strategies, reference=Strategy.IDLE,
        ).results[1]

    deficit = compare(ElectricalInput(intervals[0], 0, 1, 0, 0), 0, 0)
    assert deficit.metrics.unserved_steps == 1 and deficit.excluded_reason == "unserved_load"
    drawdown = compare(ElectricalInput(intervals[0], 0, 1, 1, 0), 0, 1)
    assert drawdown.excluded_reason == "terminal_shortfall"
    surplus = compare(ElectricalInput(intervals[0], 2, 1, 1, 0), 2000, 0)
    assert surplus.excluded_reason == "unequal_terminal_energy"
    assert all(item.savings is None for item in (deficit, drawdown, surplus))


def test_comparison_requires_distinct_strategies_including_reference():
    intervals = _timeline()
    tariff = _tariff(intervals, ("1", "1"))
    for selected in ((Strategy.IDLE,), (Strategy.IDLE, Strategy.IDLE), (Strategy.SELF_CONSUMPTION, Strategy.MPC)):
        with pytest.raises(ValueError):
            compare_s1(BATTERY, 0, _actuals(intervals), (), (), tariff, SETTINGS,
                       reference=Strategy.IDLE, strategies=selected)
