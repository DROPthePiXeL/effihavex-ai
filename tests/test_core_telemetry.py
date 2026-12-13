from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from custom_components.effihavex_ai.ehx_core import (
    CounterPolicy,
    CounterStatus,
    DeviceState,
    EnergyTopology,
    FlowReading,
    MeasurementKind,
    MeasurementPolicy,
    MeasurementQuality,
    MeterBoundary,
    QualityFlag,
    Quantity,
    RawMeasurement,
    TimeInterval,
    Unit,
    analyze_counter,
    assess_hampel,
    historical_coverage,
    node_balance,
    normalize_measurement,
)
from custom_components.effihavex_ai.ehx_core.devices import LimitRange
from custom_components.effihavex_ai.ehx_core.topology import ElectricalBoundary, EnergyEdge, EnergyNode

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
POLICY = MeasurementPolicy(Unit.KWH, max_age=5 * MINUTE)


def _raw(value, *, unit="kWh", at=NOW, meter="meter-a", revision="configuration-1"):
    return RawMeasurement("import_kwh", "meter-feed", value, unit, at, at, revision, meter_id=meter)


def _normalized(value, **kwargs):
    raw = _raw(value, **kwargs)
    return normalize_measurement(raw, POLICY, evaluated_at=raw.received_at)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, QualityFlag.MISSING),
        ("", QualityFlag.MISSING),
        ("  unknown ", QualityFlag.UNKNOWN),
        ("unavailable", QualityFlag.UNAVAILABLE),
        ("broken", QualityFlag.INVALID_VALUE),
        ("NaN", QualityFlag.INVALID_VALUE),
        (Decimal("Infinity"), QualityFlag.INVALID_VALUE),
        (float("-inf"), QualityFlag.INVALID_VALUE),
        (True, QualityFlag.INVALID_VALUE),
    ],
)
def test_normalization_reports_bad_data_and_preserves_input(value, expected):
    raw = _raw(value)
    measurement = normalize_measurement(raw, POLICY, evaluated_at=NOW)
    assert measurement.raw is raw
    assert measurement.quantity is None
    assert measurement.quality.flags == {expected}
    assert not measurement.quality.usable


@pytest.mark.parametrize("unit", [None, "kW", "unknown-units"])
def test_normalization_flags_missing_or_incompatible_units(unit):
    reading = _normalized("52", unit=unit)
    assert reading.quality.flags == {QualityFlag.INCORRECT_UNIT}
    assert reading.quantity is None


@pytest.mark.parametrize("reported", [None, "broken", "2026-12-12T11:58:00", NOW.replace(tzinfo=None)])
def test_normalization_flags_missing_invalid_or_naive_observation_times(reported):
    raw = replace(_raw(25), observed_at=reported)
    suspect = normalize_measurement(raw, POLICY, evaluated_at=NOW)
    assert suspect.observed_at is None
    assert suspect.quality.flags == {QualityFlag.INVALID_TIMESTAMP}


def test_physical_bounds_alignment_and_freshness_have_independent_flags():
    raw = replace(_raw("4200", unit="Wh"), observed_at="2026-12-12T12:53:00+01:00")
    limits = LimitRange(Quantity(0, Unit.KWH), Quantity(3, Unit.KWH))
    policy = MeasurementPolicy(Unit.WH, max_age=5 * MINUTE, physical_limits=limits, alignment_tolerance=MINUTE)
    measurement = normalize_measurement(raw, policy, evaluated_at=NOW, expected_at=NOW - 5 * MINUTE)
    assert measurement.raw.value == "4200"
    assert measurement.observed_at == NOW - 7 * MINUTE
    assert measurement.quality.flags == {QualityFlag.OUT_OF_RANGE, QualityFlag.STALE, QualityFlag.MISALIGNED}
    assert measurement.quantity is None


def test_unchanged_value_with_new_observation_evidence_is_fresh():
    old = _raw("4200", unit="Wh", at=NOW - 8 * MINUTE)
    refreshed = _raw("4200", unit="Wh")
    assert normalize_measurement(old, POLICY, evaluated_at=NOW).quality.flags == {QualityFlag.STALE}
    assert normalize_measurement(refreshed, POLICY, evaluated_at=NOW).quantity == Quantity("4.2", Unit.KWH)


def test_future_clock_and_dispatch_time_protect_measurements():
    raw = replace(_raw(2), observed_at=NOW + MINUTE)
    measurement = normalize_measurement(raw, POLICY, evaluated_at=NOW)
    assert measurement.quality.flags == {QualityFlag.FUTURE}
    with pytest.raises(ValueError, match="at or after receipt"):
        normalize_measurement(_raw(4), POLICY, evaluated_at=NOW - MINUTE)


def test_distinct_observations_in_same_batch_have_distinct_ids():
    same_batch = _raw("4.2")
    delayed = replace(same_batch, observed_at=NOW - MINUTE)
    sample = normalize_measurement(same_batch, POLICY, evaluated_at=NOW)
    assert sample.measurement_id == normalize_measurement(same_batch, POLICY, evaluated_at=NOW).measurement_id
    assert sample.measurement_id != normalize_measurement(delayed, POLICY, evaluated_at=NOW).measurement_id


def test_estimated_measurement_retains_provenance_and_is_not_counter_evidence():
    actual = _normalized(4, at=NOW - MINUTE)
    second = _normalized(5)
    with pytest.raises(ValueError, match="requires provenance"):
        replace(second, quality=MeasurementQuality(MeasurementKind.ESTIMATED))
    derived = replace(
        second,
        measurement_id="estimate",
        source="interpolator",
        quality=MeasurementQuality(MeasurementKind.INTERPOLATED),
        derived_from=(actual.measurement_id, second.measurement_id),
    )
    assert analyze_counter(actual, derived).status is CounterStatus.UNUSABLE_MEASUREMENT


def test_device_snapshot_cannot_mix_revisions_or_read_from_future():
    measurement = _normalized(5)
    snapshot = DeviceState("meter-a", NOW, "test", "configuration-1", True, (measurement,))
    assert snapshot.measurements == (measurement,)
    with pytest.raises(ValueError, match="configuration"):
        replace(snapshot, configuration_revision="configuration-2")
    with pytest.raises(ValueError, match="future"):
        replace(snapshot, observed_at=NOW - MINUTE)


def test_counter_uses_canonical_energy_and_declared_time_window():
    previous = _normalized(2350, unit="Wh", at=NOW - MINUTE)
    current = _normalized("2.375", unit="kWh")
    result = analyze_counter(previous, current, policy=CounterPolicy(maximum_rate=Quantity(2, Unit.KW)))
    assert result.status is CounterStatus.VALID
    assert result.interval == TimeInterval(NOW - MINUTE, NOW)
    assert result.delta == Quantity("0.025", Unit.KWH)
    assert analyze_counter(current, previous).status is CounterStatus.INVALID_INTERVAL


@pytest.mark.parametrize(
    ("old", "new", "policy", "boundary", "status", "expected"),
    [
        (999, 3, CounterPolicy(Quantity(1000, Unit.KWH)), None, CounterStatus.ROLLOVER, 4),
        (999, 3, CounterPolicy(Quantity(1000, Unit.KWH)), MeterBoundary.RESET, CounterStatus.RESET, None),
        (150, 3, CounterPolicy(Quantity(1000, Unit.KWH)), None, CounterStatus.RESET, None),
        (999, 3, CounterPolicy(), None, CounterStatus.RESET, None),
        (1000, 3, CounterPolicy(Quantity(1000, Unit.KWH)), None, CounterStatus.OUT_OF_RANGE, None),
        (999, 3, CounterPolicy(Quantity(1000, Unit.KWH), maximum_rate=Quantity(2, Unit.KW)), None, CounterStatus.EXCESSIVE_DELTA, None),
        (50, 50, CounterPolicy(), None, CounterStatus.VALID, 0),
        (50, 70, CounterPolicy(), MeterBoundary.REPLACEMENT, CounterStatus.METER_REPLACED, None),
    ],
)
def test_counter_distinguishes_rollover_reset_and_invalid_values(old, new, policy, boundary, status, expected):
    first = _normalized(old, at=NOW - MINUTE)
    second = _normalized(new)
    result = analyze_counter(first, second, policy=policy, boundary=boundary)
    assert result.status is status
    assert result.delta == (Quantity(expected, Unit.KWH) if expected is not None else None)


def test_counter_does_not_count_energy_across_replacement_or_revision():
    first = _normalized(22, at=NOW - MINUTE)
    replaced = _normalized(300, meter="replacement")
    configured = _normalized(300, revision="configuration-2")
    assert analyze_counter(first, replaced).status is CounterStatus.METER_REPLACED
    assert analyze_counter(first, replaced).delta is None
    assert analyze_counter(first, configured).status is CounterStatus.CONFIGURATION_CHANGED


def test_counter_reports_ambiguity_when_the_interval_can_hide_another_wrap():
    first = _normalized(4, at=NOW - timedelta(hours=5))
    unchanged = _normalized(4)
    policy = CounterPolicy(Quantity(10, Unit.KWH), maximum_rate=Quantity(3, Unit.KW))
    result = analyze_counter(first, unchanged, policy=policy)
    assert result.status is CounterStatus.AMBIGUOUS_ROLLOVER
    assert result.delta is None


def _topology():
    ac = ElectricalBoundary.AC
    dc = ElectricalBoundary.DC
    nodes = (EnergyNode("grid", ac), EnergyNode("bus", ac), EnergyNode("inverter", None), EnergyNode("pv", dc))
    edges = (EnergyEdge("from_grid", "grid", "bus", ac), EnergyEdge("to_grid", "bus", "grid", ac),
             EnergyEdge("from_inverter", "inverter", "bus", ac), EnergyEdge("from_pv", "pv", "inverter", dc))
    return EnergyTopology("building", nodes, edges, NOW, "manual", "revision-1")


def test_topology_requires_existing_endpoints_and_correct_boundaries():
    topology = _topology()
    with pytest.raises(ValueError, match="unknown endpoint"):
        replace(topology, edges=topology.edges + (EnergyEdge("invalid", "grid", "load", ElectricalBoundary.AC),))
    with pytest.raises(ValueError, match="mismatched electrical boundary"):
        replace(topology, edges=(replace(topology.edges[2], boundary=ElectricalBoundary.DC),))
    with pytest.raises(ValueError, match="distinct node and edge IDs"):
        replace(topology, nodes=topology.nodes + (topology.nodes[0],))
    with pytest.raises(ValueError, match="non-negative"):
        FlowReading(TimeInterval(NOW - MINUTE, NOW), Quantity(-1, Unit.KWH))


def test_node_balance_does_not_double_count_dc_upstream_or_infer_zero():
    topology = _topology()
    interval = TimeInterval(NOW - MINUTE, NOW)
    values = {
        "from_grid": FlowReading(interval, Quantity(0, Unit.KWH)),
        "to_grid": FlowReading(interval, Quantity(250, Unit.WH)),
        "from_inverter": FlowReading(interval, Quantity("0.25", Unit.KWH)),
        "from_pv": FlowReading(interval, Quantity("0.26", Unit.KWH)),
    }
    result = node_balance(topology, "bus", values, interval=interval)
    assert result.balanced is True
    assert result.net == Quantity(0, Unit.KWH)
    assert node_balance(topology, "inverter", values, interval=interval).balanced is False
    mismatched = FlowReading(TimeInterval(NOW - 2 * MINUTE, NOW), Quantity(0, Unit.KWH))
    partial = node_balance(topology, "bus", {"from_grid": mismatched}, interval=interval)
    assert partial.balanced is None and partial.net is None
    assert partial.missing_edges == ("to_grid", "from_inverter")
    assert partial.misaligned_edges == ("from_grid",)


def test_coverage_counts_measured_derived_invalid_and_gaps_separately():
    first = _normalized("4", at=NOW)
    second = _normalized("5", at=NOW + MINUTE)
    second = replace(second, quality=MeasurementQuality(MeasurementKind.ESTIMATED), derived_from=(first.measurement_id,))
    third = _normalized("unknown", at=NOW + 2 * MINUTE)
    fourth = _normalized("7", at=NOW + 3 * MINUTE + timedelta(seconds=2))
    late_raw = replace(_raw("6", at=NOW + 4 * MINUTE), received_at=NOW + 6 * MINUTE)
    late = normalize_measurement(late_raw, POLICY, evaluated_at=NOW + 6 * MINUTE)
    interval = TimeInterval(NOW, NOW + 5 * MINUTE)
    readings = (first, first, second, third, fourth, late)
    report = historical_coverage(readings, interval, cadence=MINUTE, as_of=interval.end)
    assert report.expected_slots == 5
    assert report.measured_slots == 1
    assert report.measured_fraction == Decimal("0.2")
    assert report.derived_only_slots == 1 and report.invalid_only_slots == 1
    assert report.missing_slots == 2 and report.unaligned_readings == 1
    full_report = historical_coverage(readings, interval, cadence=MINUTE, tolerance=timedelta(seconds=2))
    assert full_report.measured_slots == 3
    assert full_report.missing_slots == 0


def test_hampel_reports_outliers_with_original_values_and_filters_future_observations():
    history = [_normalized(value, at=NOW - index * MINUTE) for index, value in enumerate((9, 10, 11, 12, 10), start=1)]
    sample = _normalized(100)
    late_observation = replace(_raw(5, at=NOW - 6 * MINUTE), received_at=NOW + MINUTE)
    late = normalize_measurement(late_observation, POLICY, evaluated_at=NOW + MINUTE)
    future = _normalized(120, at=NOW + MINUTE)
    assessment = assess_hampel(sample, (future, *history, late), minimum_samples=5)
    assert assessment is not None
    assert assessment.reference_count == 5
    assert assessment.center == Quantity(10, Unit.KWH)
    assert assessment.median_absolute_deviation == Quantity(1, Unit.KWH)
    assert assessment.suspected_outlier is True
    assert sample.quality.kind is MeasurementKind.MEASURED
    assert sample.quantity == Quantity(100, Unit.KWH)


def test_hampel_zero_variance_requires_noise_evidence_and_rejects_conflicting_history():
    sample = _normalized(6)
    history = [_normalized(5, at=NOW - index * MINUTE) for index in range(1, 6)]
    assessment = assess_hampel(sample, history)
    assert assessment is not None and assessment.suspected_outlier is None
    quiet = assess_hampel(sample, history, noise_floor=Quantity("0.5", Unit.KWH))
    sensitive = assess_hampel(sample, history, noise_floor=Quantity("0.1", Unit.KWH))
    assert quiet is not None and quiet.suspected_outlier is False
    assert sensitive is not None and sensitive.suspected_outlier is True
    assert assess_hampel(sample, (*history, _normalized(4, at=NOW - MINUTE))) is None
