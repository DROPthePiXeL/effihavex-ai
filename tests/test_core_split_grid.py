from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from custom_components.effihavex_ai.ehx_core import (
    MeasurementPolicy, Polarity, RawMeasurement, Unit, normalize_measurement,
)
from custom_components.effihavex_ai.ehx_core.advisory import (
    AdvisoryAction, AdvisoryReason, AdvisoryStatus, evaluate_battery, evaluate_flexible_load,
)
from custom_components.effihavex_ai.ehx_core.measurements import MeasurementKind, MeasurementQuality
from custom_components.effihavex_ai.ehx_core.readiness import (
    ReadinessCode, ReadinessDimension, ReadinessIssue, SignalRole, SplitGridPower,
    assess_advisory_readiness, assess_split_grid_power,
)


NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)
MAX_AGE = timedelta(seconds=30)
REVISION = "split-grid-test"
POINT = {"configuration_revision": REVISION, "now": NOW, "max_age": MAX_AGE}
BATTERY = {
    **POINT, "capacity_kwh": 10, "minimum_soc_percent": 20, "maximum_soc_percent": 90,
    "maximum_charge_kw": 3, "maximum_discharge_kw": 3, "discharge_efficiency": Decimal("0.9"),
}
UNALIGNED = ReadinessIssue(ReadinessDimension.SYNCHRONIZATION, ReadinessCode.INCOHERENT_MEASUREMENTS)


def _reading(
    signal, value, *, unit="kW", at=NOW, revision=REVISION, expected_unit=Unit.KW, measurement_id=None,
):
    return normalize_measurement(
        RawMeasurement(signal, "test", value, unit, at, NOW, revision, measurement_id=measurement_id),
        MeasurementPolicy(expected_unit, MAX_AGE), evaluated_at=NOW,
    )


def test_split_grid_uses_canonical_values_and_keeps_inputs_and_oldest_time():
    inbound_at = NOW - timedelta(seconds=5)
    inbound = _reading("meter_import", 500, unit="W", at=inbound_at)
    outbound = _reading("meter_export", "3.2")
    grid = SplitGridPower(inbound, outbound)

    composed = assess_split_grid_power(grid, **POINT)
    assert composed.issues == ()
    assert composed.net.unit is Unit.KW
    assert composed.net.value == Decimal("-2.7")
    assert composed.observed_at == inbound_at
    assert composed.derived_from == (inbound.measurement_id, outbound.measurement_id)

    decision = evaluate_flexible_load(
        grid, flexible_load_kw=2, grid_polarity=Polarity.POSITIVE_OUTBOUND, **POINT,
    )
    assert decision.status is AdvisoryStatus.PROPOSED
    assert decision.action is AdvisoryAction.ENABLE_FLEXIBLE_LOAD
    assert decision.grid_export_kw == Decimal("2.7")
    assert decision.grid_import_kw == 0
    assert decision.valid_until == inbound_at + MAX_AGE


def test_flexible_load_uses_net_headroom_when_both_directions_are_positive():
    grid = SplitGridPower(_reading("meter_import", 3), _reading("meter_export", 4))

    composed = assess_split_grid_power(grid, **POINT)
    decision = evaluate_flexible_load(grid, flexible_load_kw=2, **POINT)

    assert composed.net.value == Decimal("-1")
    assert decision.grid_export_kw == Decimal("1")
    assert decision.reason is AdvisoryReason.INSUFFICIENT_EXPORT
    assert decision.proposed_kw is None


@pytest.mark.parametrize(
    ("bad_export", "dimension", "code"),
    (
        (None, ReadinessDimension.SENSOR_AVAILABILITY, ReadinessCode.MISSING_MEASUREMENT),
        (_reading("export", "unknown"), ReadinessDimension.SENSOR_AVAILABILITY, ReadinessCode.INVALID_MEASUREMENT),
        (_reading("export", -1, unit="W"), ReadinessDimension.MEASUREMENT_VALIDITY, ReadinessCode.INVALID_MEASUREMENT),
        (_reading("export", 3, unit="kWh"), ReadinessDimension.UNITS, ReadinessCode.INVALID_MEASUREMENT),
        (_reading("export", 3, at=NOW - MAX_AGE), ReadinessDimension.FRESHNESS, ReadinessCode.STALE_MEASUREMENT),
        (_reading("export", 3, at=NOW + timedelta(seconds=1)),
         ReadinessDimension.FRESHNESS, ReadinessCode.FUTURE_MEASUREMENT),
        (_reading("export", 3, revision="old"),
         ReadinessDimension.CONFIGURATION, ReadinessCode.CONFIGURATION_REVISION_MISMATCH),
    ),
)
def test_invalid_export_cannot_be_cancelled_by_a_valid_import(bad_export, dimension, code):
    grid = SplitGridPower(_reading("import", 3), bad_export)
    expected = ReadinessIssue(dimension, code, SignalRole.GRID_EXPORT)

    composed = assess_split_grid_power(grid, **POINT)
    readiness = assess_advisory_readiness(grid, strategy="flexible_load", **POINT)
    decision = evaluate_flexible_load(grid, flexible_load_kw=2, **POINT)

    assert composed.issues == readiness.issues == (expected,)
    assert composed.net is None
    assert composed.observed_at is None
    assert composed.derived_from == ()
    assert decision.status is AdvisoryStatus.UNAVAILABLE
    assert decision.reason.value == code.value
    assert decision.signal is SignalRole.GRID_EXPORT
    assert decision.proposed_kw is None


def test_split_grid_requires_observed_magnitudes_in_both_roles():
    estimated = replace(
        _reading("import", 0), quality=MeasurementQuality(MeasurementKind.ESTIMATED),
        derived_from=("reference",),
    )
    grid = SplitGridPower(estimated, _reading("export", 3))

    assert assess_split_grid_power(grid, **POINT).issues == (
        ReadinessIssue(ReadinessDimension.MEASUREMENT_VALIDITY, ReadinessCode.INVALID_MEASUREMENT,
                       SignalRole.GRID_IMPORT),
    )


@pytest.mark.parametrize(
    "grid",
    (
        SplitGridPower(_reading("same", 0), _reading("same", 3)),
        SplitGridPower(_reading("import", 0, measurement_id="same"), _reading("export", 3, measurement_id="same")),
        SplitGridPower(_reading("import", 0, at=NOW - timedelta(seconds=10, microseconds=1)), _reading("export", 3)),
    ),
)
def test_split_grid_blocks_duplicate_channels_and_excess_skew(grid):
    assert assess_split_grid_power(grid, **POINT).issues == (UNALIGNED,)
    assert evaluate_flexible_load(grid, flexible_load_kw=2, **POINT).reason is AdvisoryReason.INCOHERENT_MEASUREMENTS


def test_battery_validates_every_clock_and_uses_earliest_grid_measurement_for_expiry():
    inbound_at = NOW - timedelta(seconds=8)
    grid = SplitGridPower(_reading("import", "2.7", at=inbound_at), _reading("export", 500, unit="W"))
    power = _reading("battery_power", 0)
    soc = _reading("soc", 45, unit="%", expected_unit=Unit.PERCENT)

    decision = evaluate_battery(grid, power, soc, **BATTERY)
    assert decision.action is AdvisoryAction.DISCHARGE_BATTERY
    assert decision.grid_import_kw == Decimal("2.2")
    assert decision.proposed_kw == Decimal("2")
    assert decision.valid_until == inbound_at + MAX_AGE

    early = _reading("battery_power", 0, at=NOW - timedelta(seconds=11))
    assert assess_advisory_readiness(grid, early, soc, strategy="battery", **POINT).issues == (UNALIGNED,)
    assert evaluate_battery(grid, early, soc, **BATTERY).reason is AdvisoryReason.INCOHERENT_MEASUREMENTS


def test_split_grid_accepts_exact_alignment_limit_and_zero_net():
    grid = SplitGridPower(_reading("import", 1, at=NOW - timedelta(seconds=10)), _reading("export", 1000, unit="W"))

    composed = assess_split_grid_power(grid, **POINT)
    assert composed.issues == ()
    assert composed.net.value == 0
