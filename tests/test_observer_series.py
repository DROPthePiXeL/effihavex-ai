"""Independent arithmetic checks for the native L0 series contract."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from custom_components.effihavex_ai.ehx_core.observer_series import (
    Sample, aggregate_day, import_balance,
)
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval, local_day

DAY = local_day(date(2025, 1, 1), UTC)
HOUR = timedelta(hours=1)


def report(samples, metric="import", window=DAY, rows=()):
    return aggregate_day(window, str(window.start.date()), metric, samples, rows)


def counter(readings):
    return [Sample(DAY.start + n * HOUR, value, "kWh") for n, value in readings]


def test_daily_counter_shared_midnight_only_closes_interval():
    first = report(counter([(0, 1000), (12, 1004.25), (24, 1009), (25, 1100)]))
    assert first["value"] == 9
    assert [point["value"] for point in first["points"]] == [4.25, 4.75]
    assert first["coverage"] == 1 and first["quality_flags"] == ["sparse_distribution"]
    assert report(counter([(0, 1000), (12, None), (24, 1009)]))["value"] == 9
    second = report(counter([(0, 1000), (24, 1009), (48, 1018)]),
                    window=local_day(date(2025, 1, 2), UTC))
    assert second["value"] == 9


def test_power_integration_requires_two_valid_endpoints_never_bridge_unknown():
    span = TimeInterval(DAY.start, DAY.start + timedelta(minutes=90))
    samples = [Sample(span.start + i * timedelta(minutes=15), 2000, "W") for i in range(7)]
    full = report(samples, "power", span)
    assert (full["value"], full["coverage"], full["provenance"]) == (3, 1, "estimated")
    samples[3] = Sample(samples[3].stamp, "unknown", "kW")
    for rows in (samples, samples[:3] + samples[4:]):
        partial = report(rows, "power", span)
        assert partial["coverage"] == pytest.approx(2 / 3)
        assert partial["value"] == 2 and "sample_gap" in partial["quality_flags"]


@pytest.mark.parametrize(("day", "expected"), [("2025-03-30", 23), ("2025-10-26", 25)])
def test_dst_local_day(day, expected):
    span = local_day(date.fromisoformat(day), ZoneInfo("Europe/Warsaw"))
    samples = [Sample(span.start + i * timedelta(minutes=5), 1, "kW")
               for i in range(expected * 12 + 1)]
    day = report(samples, "power", span)
    assert day["value"] == expected and day["coverage"] == 1
    assert len(day["points"]) <= 96 and sum(t["value"] for t in day["points"]) == pytest.approx(expected)


def test_parent_and_submeters_are_not_additive():
    def usage(delta):
        return report(counter([(0, 10), (24, 10 + delta)]))
    parent = usage(12)
    assert import_balance(parent, {"a": usage(5), "b": usage(4)}) == {"total": 12, "unallocated": 3}
    assert import_balance(parent, {"c": report([])})["unallocated"] is None


def test_counter_reset_requires_exact_evidence_and_net_can_be_negative():
    samples = counter([(0, 100), (8, 104), (16, 0), (24, 2)])
    partial = report(samples)
    assert partial["reason"] == "ambiguous_reset" and partial["coverage"] < 1
    assert report(samples, "net")["value"] == -98
    samples[2] = Sample(samples[2].stamp, 0, "kWh", event="confirmed_reset")
    full = report(samples)
    assert full["coverage"] == 1 and full["value"] == 6 and "reset" in full["quality_flags"]
    samples[2] = Sample(samples[2].stamp, 0, "kWh", event="replacement")
    assert report(samples)["reason"] == "replacement"
    roll = report([Sample(DAY.start, 998, "kWh"), Sample(DAY.end, 1, "kWh", modulus=Decimal(1000))])
    assert roll["value"] == 3 and "rollover" in roll["quality_flags"]


def test_counter_predecessor_and_unit_change():
    assert report(counter([(1, 8), (24, 10)]))["reason"] == "missing_start"
    assert report(counter([(0, 8), (23, 10)]))["reason"] == "missing_end"
    readings = [Sample(DAY.start, 12000, "Wh"), Sample(DAY.end, 14, "kWh")]
    daily = report(readings)
    assert daily["value"] == 2 and "unit_changed" in daily["quality_flags"]
    readings.append(Sample(DAY.start + HOUR, 0, "W"))
    assert report(readings)["reason"] == "incompatible_metadata"
    assert report(counter([(0, 8), (24, 8)]))["value"] == 0
    assert report([])["value"] is None


def test_long_term_deltas_without_overlap_or_false_raw_coverage():
    rows = [{"start": (DAY.start + h * HOUR).timestamp(), "end": (DAY.start + (h + 1) * HOUR).timestamp(),
             "sum": 100 + h, "state": 2000 + h} for h in range(-1, 24)]
    raw = report(counter([(0, 0), (24, 9)]), rows=rows)
    assert raw["source_type"] == "history" and raw["value"] == 9
    fallback = report([], rows=rows)
    assert fallback["source_type"] == "statistics" and fallback["value"] == 24
    assert fallback["coverage"] == 1 and fallback["raw_coverage"] is None
    incomplete = report([], rows=rows[1:])
    assert incomplete["value"] == 23 and incomplete["coverage"] == 23 / 24
    # A missing hourly row invalidates its own delta and the following one.
    assert report([], rows=rows[:10] + rows[11:])["value"] == 22
    power = [{**row, "min": 1, "mean": 1, "max": 1} for row in rows]
    assert report([], metric="power", rows=power)["value"] is None
    assert report(counter([(0, 100), (12, -1), (24, 120)]))["value"] is None


def test_temperature_only_without_energy_or_zero_fill():
    day = report([Sample(DAY.start, 68, "°F"), Sample(DAY.start + HOUR, 22, "°C"),
                  Sample(DAY.end, 100, "°C")], "temperature")
    assert day["value"] == 21 and day["unit"] == "°C" and day["coverage"] == 2 / 24
    assert day["reason"] == "partial_coverage" and day["sample_count"] == 2
    assert report([])["reason"] == "no_history"
