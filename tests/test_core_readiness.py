from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from custom_components.effihavex_ai.ehx_core import MeasurementPolicy, RawMeasurement, Unit, normalize_measurement
from custom_components.effihavex_ai.ehx_core.advisory import (
    AdvisoryAction, AdvisoryReason, AdvisoryStatus, evaluate_battery, evaluate_flexible_load,
)
from custom_components.effihavex_ai.ehx_core.readiness import (
    CapabilityEvidence,
    ReadinessCapability,
    ReadinessCode,
    ReadinessDimension,
    ReadinessIssue,
    SignalRole,
    assess_advisory_readiness,
    assess_capability_readiness,
)


NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)
REVISION = "setup-1"
MAX_AGE = timedelta(seconds=30)
POINT = {"configuration_revision": REVISION, "now": NOW}
BATTERY = {
    **POINT, "capacity_kwh": 10, "minimum_soc_percent": 20, "maximum_soc_percent": 90,
    "maximum_charge_kw": 3, "maximum_discharge_kw": 3, "discharge_efficiency": Decimal("0.9"),
}


def _reading(role, value, *, unit="kW", at=NOW, revision=REVISION, expected_unit=Unit.KW):
    return normalize_measurement(
        RawMeasurement(role, "test", value, unit, at, NOW, revision),
        MeasurementPolicy(expected_unit, MAX_AGE), evaluated_at=NOW,
    )


def _soc(value=50, *, at=NOW):
    return _reading("soc", value, unit="%", at=at, expected_unit=Unit.PERCENT)


@pytest.mark.parametrize(
    ("kwargs", "dimension", "code"),
    (
        ({"value": "unavailable"}, ReadinessDimension.SENSOR_AVAILABILITY, ReadinessCode.INVALID_MEASUREMENT),
        ({"value": "NaN"}, ReadinessDimension.MEASUREMENT_VALIDITY, ReadinessCode.INVALID_MEASUREMENT),
        ({"unit": "kWh"}, ReadinessDimension.UNITS, ReadinessCode.INVALID_MEASUREMENT),
        ({"at": NOW - MAX_AGE}, ReadinessDimension.FRESHNESS, ReadinessCode.STALE_MEASUREMENT),
        ({"at": NOW + timedelta(seconds=1)}, ReadinessDimension.FRESHNESS, ReadinessCode.FUTURE_MEASUREMENT),
        ({"revision": "old-setup"}, ReadinessDimension.CONFIGURATION, ReadinessCode.CONFIGURATION_REVISION_MISMATCH),
    ),
)
def test_flexible_load_uses_same_readiness_gate_to_explain_abstention(kwargs, dimension, code):
    grid = _reading("grid", **{"value": -3, **kwargs})
    readiness = assess_advisory_readiness(grid, strategy="flexible_load", max_age=MAX_AGE, **POINT)
    decision = evaluate_flexible_load(grid, flexible_load_kw=2, **POINT)

    assert readiness.issues == (ReadinessIssue(dimension, code, SignalRole.GRID_POWER),)
    assert readiness.as_dict()["status"] == "blocked"
    assert decision.status is AdvisoryStatus.UNAVAILABLE
    assert decision.reason.value == code.value
    assert decision.signal == SignalRole.GRID_POWER
    assert decision.proposed_kw is None


def test_flexible_load_uses_signed_watts_and_expires_at_observation_boundary():
    observed = NOW - timedelta(seconds=4)
    grid = _reading("grid", "-2200", unit="W", at=observed)
    readiness = assess_advisory_readiness(grid, strategy="flexible_load", max_age=MAX_AGE, **POINT)
    decision = evaluate_flexible_load(grid, flexible_load_kw=2, **POINT)

    assert readiness.ready
    assert decision.status is AdvisoryStatus.PROPOSED
    assert decision.action is AdvisoryAction.ENABLE_FLEXIBLE_LOAD
    assert decision.proposed_kw == Decimal(2)
    assert decision.grid_export_kw == Decimal("2.2")
    assert decision.valid_until == observed + MAX_AGE
    assert decision.as_dict()["proposed_kw"] == "2"
    assert evaluate_flexible_load(grid, flexible_load_kw=3, **POINT).reason is AdvisoryReason.INSUFFICIENT_EXPORT
    assert evaluate_flexible_load(None, flexible_load_kw=2, enabled=False, **POINT).status is AdvisoryStatus.DISABLED


def test_battery_reports_all_missing_roles_and_incomplete_configuration_without_raw_values():
    readiness = assess_advisory_readiness(
        None, strategy="battery", configuration_valid=False, max_age=MAX_AGE, **POINT,
    )
    assert readiness.as_dict() == {
        "schema_version": 1,
        "status": "blocked",
        "capability": "battery_advisory",
        "evaluated_at": NOW.isoformat(),
        "configuration_revision": REVISION,
        "issues": [
            {"dimension": "configuration", "code": "configuration_required", "signal": None},
            {"dimension": "sensor_availability", "code": "missing_measurement", "signal": "grid_power"},
            {"dimension": "sensor_availability", "code": "missing_measurement", "signal": "battery_power"},
            {"dimension": "sensor_availability", "code": "missing_measurement", "signal": "soc"},
        ],
    }


@pytest.mark.parametrize(
    "battery",
    (_reading("grid", 0), _reading("battery", 0, at=NOW - timedelta(seconds=11))),
)
def test_battery_requires_distinct_coherent_measurements(battery):
    grid = _reading("grid", 3)
    readiness = assess_advisory_readiness(grid, battery, _soc(), strategy="battery", max_age=MAX_AGE, **POINT)
    decision = evaluate_battery(grid, battery, _soc(), **BATTERY)
    assert readiness.issues == (
        ReadinessIssue(ReadinessDimension.SYNCHRONIZATION, ReadinessCode.INCOHERENT_MEASUREMENTS),
    )
    assert decision.status is AdvisoryStatus.UNAVAILABLE
    assert decision.reason is AdvisoryReason.INCOHERENT_MEASUREMENTS


def test_battery_soc_above_physical_range_is_grouped_as_invalid():
    grid, battery, soc = _reading("grid", -2), _reading("battery", 0), _soc(101)
    readiness = assess_advisory_readiness(grid, battery, soc, strategy="battery", max_age=MAX_AGE, **POINT)
    decision = evaluate_battery(grid, battery, soc, **BATTERY)
    assert readiness.issues == (
        ReadinessIssue(ReadinessDimension.MEASUREMENT_VALIDITY, ReadinessCode.INVALID_MEASUREMENT, SignalRole.SOC),
    )
    assert decision.reason is AdvisoryReason.INVALID_MEASUREMENT


def test_battery_proposal_accounts_for_existing_output_and_respects_reserve():
    charge = evaluate_battery(_reading("grid", -2), _reading("battery", -1), _soc(), **BATTERY)
    discharge = evaluate_battery(_reading("grid", 2), _reading("battery", 1), _soc(21), **BATTERY)
    saturated = evaluate_battery(_reading("grid", -2), _reading("battery", 0), _soc(90), **BATTERY)
    reversal = evaluate_battery(_reading("grid", -3), _reading("battery", 1), _soc(), **BATTERY)

    assert charge.action is AdvisoryAction.CHARGE_BATTERY
    assert charge.proposed_kw == Decimal("2.8")
    assert discharge.action is AdvisoryAction.DISCHARGE_BATTERY
    assert discharge.proposed_kw == Decimal("1.08")
    assert saturated.reason is AdvisoryReason.SOC_LIMIT_REACHED
    assert saturated.action is None
    assert reversal.status is AdvisoryStatus.PROPOSED
    assert reversal.reason is AdvisoryReason.BATTERY_DIRECTION_CHANGE
    assert reversal.action is AdvisoryAction.STOP_BATTERY
    assert reversal.proposed_kw == Decimal("0")


def _evidence(capability, dimension, **changes):
    return CapabilityEvidence(**{
        "capability": capability, "dimension": dimension,
        "reference": "test-report", "configuration_revision": REVISION,
        "evaluated_at": NOW, "sufficient": True, **changes,
    })


def test_non_advisory_capabilities_have_independent_mandatory_dimensions():
    forecast = assess_capability_readiness(ReadinessCapability.PV_FORECASTING, {}, **POINT)
    battery = assess_capability_readiness(ReadinessCapability.BATTERY_OPTIMIZATION, {}, **POINT)
    forecast_checks = {issue.dimension for issue in forecast.issues}
    battery_checks = {issue.dimension for issue in battery.issues}

    assert ReadinessDimension.HISTORICAL_COVERAGE in forecast_checks
    assert ReadinessDimension.FORECAST_ACCURACY in forecast_checks
    assert ReadinessDimension.FORECAST_ACCURACY not in battery_checks
    assert ReadinessDimension.DEVICE_PROFILE in battery_checks
    assert all(issue.code is ReadinessCode.EVIDENCE_MISSING for issue in (*forecast.issues, *battery.issues))


def test_unqualified_evidence_blocks_a_capability_despite_other_dimensions_passed():
    capability = ReadinessCapability.PV_FORECASTING
    required = assess_capability_readiness(capability, {}, **POINT)
    evidence = {issue.dimension: _evidence(capability, issue.dimension) for issue in required.issues}
    assert assess_capability_readiness(capability, evidence, **POINT).ready

    for dimension, change in {
        ReadinessDimension.SENSOR_AVAILABILITY: {"configuration_revision": "previous"},
        ReadinessDimension.HISTORICAL_COVERAGE: {"sufficient": False},
        ReadinessDimension.MODEL_IDENTIFICATION: {"evaluated_at": NOW + MAX_AGE},
        ReadinessDimension.FORECAST_ACCURACY: {"evaluated_at": NOW - MAX_AGE, "valid_until": NOW},
    }.items():
        evidence[dimension] = _evidence(capability, dimension, **change)
    evidence[ReadinessDimension.COMPUTE] = _evidence(
        ReadinessCapability.CONSUMPTION_FORECASTING, ReadinessDimension.COMPUTE,
    )
    issues = assess_capability_readiness(capability, evidence, **POINT).issues
    assert {issue.dimension: issue.code for issue in issues} == {
        ReadinessDimension.SENSOR_AVAILABILITY: ReadinessCode.CONFIGURATION_REVISION_MISMATCH,
        ReadinessDimension.HISTORICAL_COVERAGE: ReadinessCode.EVIDENCE_INSUFFICIENT,
        ReadinessDimension.MODEL_IDENTIFICATION: ReadinessCode.EVIDENCE_FUTURE,
        ReadinessDimension.FORECAST_ACCURACY: ReadinessCode.EVIDENCE_EXPIRED,
        ReadinessDimension.COMPUTE: ReadinessCode.EVIDENCE_SCOPE_MISMATCH,
    }


@pytest.mark.parametrize("mode", [ReadinessCapability.ASSISTED_CONTROL, ReadinessCapability.AUTONOMOUS_CONTROL])
def test_qualification_cannot_bypass_current_control_gate(mode):
    evidence = {dimension: _evidence(mode, dimension) for dimension in ReadinessDimension}
    readiness = assess_capability_readiness(mode, evidence, **POINT)
    assert not readiness.ready
    assert readiness.issues == (ReadinessIssue(ReadinessDimension.SAFETY, ReadinessCode.CONTROL_UNAVAILABLE),)
