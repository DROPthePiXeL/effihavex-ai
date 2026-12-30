"""Regression tests for battery advisory deadband, reversal, efficiency, and bounds."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from custom_components.effihavex_ai.ehx_core.advisory import (
    AdvisoryAction,
    AdvisoryReason,
    AdvisoryStatus,
    evaluate_battery,
)
from custom_components.effihavex_ai.ehx_core.engineering import Unit
from custom_components.effihavex_ai.ehx_core.measurements import (
    MeasurementPolicy,
    RawMeasurement,
    normalize_measurement,
)

NOW = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)
MAX_AGE = timedelta(seconds=60)
REV = "rev-battery-1"


def _kw(signal: str, value: float | str) -> object:
    return normalize_measurement(
        RawMeasurement(signal, "test", Decimal(str(value)), "kW", NOW, NOW, REV),
        MeasurementPolicy(Unit.KW, MAX_AGE),
        evaluated_at=NOW,
    )


def _soc(value: float | str) -> object:
    return normalize_measurement(
        RawMeasurement("soc", "test", Decimal(str(value)), "%", NOW, NOW, REV),
        MeasurementPolicy(Unit.PERCENT, MAX_AGE),
        evaluated_at=NOW,
    )


def _base_kwargs(**overrides) -> dict:
    params = dict(
        capacity_kwh=10,
        minimum_soc_percent=20,
        maximum_soc_percent=100,
        maximum_charge_kw=5,
        maximum_discharge_kw=5,
        discharge_efficiency=Decimal("0.9"),
        charge_efficiency=Decimal("0.9"),
        configuration_revision=REV,
        now=NOW,
        max_age=MAX_AGE,
        guard_margin_kw=Decimal("0.2"),
        horizon=timedelta(minutes=5),
    )
    params.update(overrides)
    return params


def test_5w_measurement_noise_does_not_trigger_direction_change():
    # Grid importing +4.0 kW, battery noise -0.005 kW (5 W charging).
    decision = evaluate_battery(_kw("grid", "4.0"), _kw("bat", "-0.005"), _soc(60), **_base_kwargs())
    assert decision.status is AdvisoryStatus.PROPOSED
    assert decision.action is AdvisoryAction.DISCHARGE_BATTERY
    assert decision.proposed_kw == Decimal("3.795")


def test_significant_opposing_current_proposes_safe_stop_battery():
    # Grid importing +7.5 kW while battery is actively charging -3.0 kW -> net import +4.5 kW.
    decision = evaluate_battery(_kw("grid", "7.5"), _kw("bat", "-3.0"), _soc(60), **_base_kwargs())
    assert decision.status is AdvisoryStatus.PROPOSED
    assert decision.reason is AdvisoryReason.BATTERY_DIRECTION_CHANGE
    assert decision.action is AdvisoryAction.STOP_BATTERY
    assert decision.proposed_kw == Decimal("0")
    assert decision.valid_until is not None and decision.valid_until > NOW


def test_direction_reversal_within_hysteresis_stays_standby():
    # net = 1.24 - 1.0 = +0.24 kW, guard = 0.20, surplus over guard = 0.04 <= hysteresis 0.05.
    decision = evaluate_battery(
        _kw("grid", "1.24"), _kw("bat", "-1.0"), _soc(60),
        **_base_kwargs(reversal_hysteresis_kw=Decimal("0.05")),
    )
    assert decision.status is AdvisoryStatus.STANDBY
    assert decision.reason is AdvisoryReason.BATTERY_DIRECTION_CHANGE
    assert decision.action is None


def test_charge_efficiency_accounts_for_ac_headroom_and_matches_twin():
    # 10 kWh capacity, SOC 99% -> 0.1 kWh stored headroom.
    # At 0.9 charge efficiency, AC input required = 0.1 / 0.9 kWh over 1 h = 0.1111... kW.
    decision = evaluate_battery(
        _kw("grid", "-2.0"), _kw("bat", "0"), _soc(99),
        **_base_kwargs(horizon=timedelta(hours=1), charge_efficiency=Decimal("0.8")),
    )
    assert decision.status is AdvisoryStatus.PROPOSED
    assert decision.action is AdvisoryAction.CHARGE_BATTERY
    assert decision.proposed_kw == Decimal("0.125")


def test_interval_lengths_scale_energy_limit_linearly():
    one_hour = evaluate_battery(
        _kw("grid", "-5.0"), _kw("bat", "0"), _soc(90),
        **_base_kwargs(horizon=timedelta(hours=1), charge_efficiency=Decimal("0.9")),
    )
    half_hour = evaluate_battery(
        _kw("grid", "-5.0"), _kw("bat", "0"), _soc(90),
        **_base_kwargs(horizon=timedelta(minutes=30), charge_efficiency=Decimal("0.9")),
    )
    assert one_hour.proposed_kw == Decimal("1") / Decimal("0.9")
    assert half_hour.proposed_kw == Decimal("2") / Decimal("0.9")


def test_zero_headroom_near_min_and_max_soc_abstains():
    full = evaluate_battery(_kw("grid", "-3.0"), _kw("bat", "0"), _soc(100), **_base_kwargs())
    empty = evaluate_battery(_kw("grid", "3.0"), _kw("bat", "0"), _soc(20), **_base_kwargs())
    assert full.status is AdvisoryStatus.STANDBY and full.reason is AdvisoryReason.SOC_LIMIT_REACHED
    assert empty.status is AdvisoryStatus.STANDBY and empty.reason is AdvisoryReason.SOC_LIMIT_REACHED


@pytest.mark.parametrize("bad", [
    {"charge_efficiency": 0},
    {"charge_efficiency": Decimal("1.1")},
    {"charge_efficiency": float("nan")},
    {"discharge_efficiency": float("inf")},
    {"direction_deadband_kw": -0.01},
    {"reversal_hysteresis_kw": float("nan")},
])
def test_invalid_efficiency_or_deadband_rejected(bad):
    with pytest.raises(ValueError):
        evaluate_battery(_kw("grid", "-2.0"), _kw("bat", "0"), _soc(50), **_base_kwargs(**bad))
