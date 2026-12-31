"""One mapped source, one local day. No resampling before physical aggregation."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from math import ceil, isclose
from typing import Any

from .engineering import Quantity, Unit, finite_decimal
from .temporal import TimeInterval, as_utc

COUNTERS = frozenset({"import", "export", "net"})
AC_BRANCHES = ("generation", "export", "load", "charge", "discharge", "losses")
MAX_GAP = timedelta(minutes=15)
_HOUR = timedelta(hours=1)
_MAX_POINTS = 96
_ALLOWED = {
    **{kind: ("Wh", "kWh") for kind in COUNTERS},
    "temperature": ("°C", "°F", "K"),
    "power": ("W", "kW"),
}


def supported(metric: str, unit: str) -> bool:
    return unit in _ALLOWED.get(metric, ())


@dataclass(frozen=True, slots=True)
class Sample:
    """A real update, including unknown markers. No implicit reset on a decrease."""

    stamp: datetime
    value: object
    unit: str
    event: str | None = None  # confirmed_reset, replacement or metadata conflict
    modulus: Decimal | None = None  # only from an explicitly qualified register


@dataclass(frozen=True, slots=True)
class _Interval:
    start: datetime
    end: datetime
    value: Decimal


def _normalized(sample: Sample, metric: str) -> Decimal | None:
    if not supported(metric, sample.unit):
        return None
    try:
        # Keep malformed exponents and non-finite states away from calculations/JSON.
        value = finite_decimal(sample.value)
        if abs(value.adjusted()) > 100:
            return None
        result = Quantity(value, Unit(sample.unit)).canonical().value
    except (ValueError, ArithmeticError):
        return None
    if metric in {"import", "export"} and result < 0:
        return None
    if metric == "temperature" and result < Decimal("-273.15"):
        return None
    return result


def _display(intervals: list[_Interval], flags: set[str]) -> list[dict]:
    """Merge contiguous deltas, preserving energy and gaps, never spreading a delta."""
    width = max(1, ceil(len(intervals) / _MAX_POINTS))
    points: list[dict] = []
    pos = 0
    while pos < len(intervals):
        first = previous = intervals[pos]
        subtotal = first.value
        pos += 1
        for _ in range(width - 1):
            if pos == len(intervals) or previous.end != intervals[pos].start:
                break
            previous = intervals[pos]
            subtotal += previous.value
            pos += 1
        points.append({"start": first.start.isoformat(), "end": previous.end.isoformat(),
                       "value": float(subtotal)})
        if len(points) > _MAX_POINTS * 2:
            flags.add("fragmented_distribution")
            return []
    return points


def empty_day(window: TimeInterval, date: str, metric: str, reason: str) -> dict[str, Any]:
    """Keep unknown days in the response even during retention gaps or outages."""
    return {
        "date": date, "start": window.start.isoformat(), "end": window.end.isoformat(),
        "value": None, "unit": "°C" if metric == "temperature" else "kWh",
        "coverage": 0.0, "raw_coverage": None, "sample_count": 0, "quality_flags": [],
        "reason": reason, "source_type": "none", "provenance": None,
        "estimation_method": None, "uncertainty": None, "points": [],
    }


def _temperature(
    report: dict, window: TimeInterval, samples: list[tuple[datetime, Decimal]],
) -> None:
    """Use sample means, never an implied time-weighted average across gaps."""
    buckets: dict[int, list[Decimal]] = {}
    for stamp, value in samples:
        buckets.setdefault((stamp - window.start) // _HOUR, []).append(value)
    report["points"] = [
        {"start": (window.start + i * _HOUR).isoformat(),
         "end": min(window.end, window.start + (i + 1) * _HOUR).isoformat(),
         "value": float(sum(values) / len(values)), "samples": len(values)}
        for i, values in sorted(buckets.items())
    ]
    report["coverage"] = len(buckets) / ceil(window.duration / _HOUR)
    report["value"] = float(sum(value for _, value in samples) / len(samples))
    report["estimation_method"] = "sample_mean"


def _counter_delta(
    left: Decimal, right: Decimal, current: Sample, metric: str, flags: set[str],
) -> Decimal | None:
    if current.event == "confirmed_reset" and right == 0:
        flags.add("reset")
        return Decimal(0)
    if current.event:
        flags.add(current.event)
        return None
    if metric == "net" or right >= left:
        return right - left
    if current.modulus is not None:
        modulus = finite_decimal(current.modulus)
        if 0 <= right <= modulus / 10 and modulus * 9 / 10 <= left < modulus:
            flags.add("rollover")
            return modulus - left + right
    flags.add("ambiguous_reset")
    return None


def _raw(
    window: TimeInterval, date: str, metric: str, samples: Sequence[Sample],
) -> dict[str, Any]:
    report = empty_day(window, date, metric, "no_history")
    flags: set[str] = set()
    observations: dict[datetime, tuple[Sample, Decimal | None]] = {}
    for item in samples:
        stamp = as_utc(item.stamp)
        if not window.start <= stamp <= window.end or (
            metric == "temperature" and stamp == window.end
        ):
            continue
        value = _normalized(item, metric)
        if item.event == "incompatible_metadata" or not supported(metric, item.unit):
            return empty_day(window, date, metric, "incompatible_metadata")
        if stamp in observations and observations[stamp] != (item, value):
            return empty_day(window, date, metric, "invalid_sample")
        if (metric in COUNTERS and value is None
                and item.value not in (None, "unknown", "unavailable")):
            return empty_day(window, date, metric, "invalid_sample")
        observations[stamp] = item, value
        if value is None:
            flags.add("invalid_sample")
    if not observations or (len(observations) == 1 and window.end in observations):
        return report
    if len({s.unit for s, _ in observations.values()}) > 1:
        flags.add("unit_changed")
    valid = [(stamp, observations[stamp][1]) for stamp in sorted(observations)
             if observations[stamp][1] is not None]
    report.update(source_type="history", provenance="calculated", sample_count=len(valid))
    if metric == "temperature":
        if valid:
            _temperature(report, window, valid)
    else:
        if not valid or valid[0][0] != window.start:
            flags.add("missing_start")
        if not valid or valid[-1][0] != window.end:
            flags.add("missing_end")
        intervals: list[_Interval] = []
        if metric == "power":
            report.update(provenance="estimated", estimation_method="left_hold_900s")
            # An invalid marker splits the series. Do not reconnect its neighbours.
            pairs = [(stamp, observations[stamp][1]) for stamp in sorted(observations)]
        else:
            report["estimation_method"] = "counter_delta"
            pairs = valid
            if len(observations) > len(valid):
                flags.add("sparse_distribution")
        for (start, left), (end, right) in pairwise(pairs):
            seconds = (end - start) // timedelta(microseconds=1)
            if metric == "power":
                if left is None or right is None or end - start > MAX_GAP:
                    flags.add("sample_gap")
                    continue
                delta = left * seconds / 3_600_000_000
            else:
                if end - start > _HOUR:
                    flags.add("sparse_distribution")
                delta = _counter_delta(left, right, observations[end][0], metric, flags)
                if delta is None:
                    continue
            intervals.append(_Interval(start, end, delta))
        if intervals:
            report["value"] = float(sum(t.value for t in intervals))
            report["coverage"] = sum((t.end - t.start for t in intervals), timedelta()) / window.duration
            report["points"] = _display(intervals, flags)
    report["raw_coverage"] = report["coverage"]
    report["quality_flags"] = sorted(flags)
    reason = next((name for name in (
        "replacement", "ambiguous_reset", "invalid_sample", "sample_gap", "missing_start", "missing_end",
    ) if name in flags), "partial_coverage")
    report["reason"] = None if report["coverage"] == 1 else reason
    return report


def _hourly(
    window: TimeInterval, date: str, metric: str, rows: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Canonical-unit Recorder rows. Require adjacent stored totals, never add sums."""
    report = empty_day(window, date, metric, "no_history")
    indexed: dict[datetime, Mapping[str, Any]] = {}
    seen: set[datetime] = set()
    for row in rows:
        try:
            stamp = datetime.fromtimestamp(row["start"], UTC)
            if row["end"] != stamp.timestamp() + 3600 or stamp.minute or stamp.second or stamp.microsecond:
                continue
        except (KeyError, ValueError, OSError, TypeError, OverflowError):
            continue
        if stamp in seen:
            indexed.pop(stamp, None)
        else:
            seen.add(stamp)
            indexed[stamp] = row
    flags = {"aggregate_only"}
    if metric == "power" and any(window.contains(stamp) for stamp in indexed):
        # A stored mean says nothing about maximum gaps within the hour.
        report.update(reason="sample_gap", quality_flags=["aggregate_only"])
        return report
    intervals = []
    for stamp, row in sorted(indexed.items()):
        if stamp < window.start or stamp + _HOUR > window.end:
            continue
        try:
            if metric in COUNTERS:
                previous = indexed[stamp - _HOUR]
                delta = finite_decimal(row["sum"]) - finite_decimal(previous["sum"])
                state = finite_decimal(row["state"])
                old = finite_decimal(previous["state"])
                if ((metric != "net" and min(state, old, delta) < 0)
                        or not isclose(state - old, delta, rel_tol=1e-8, abs_tol=1e-8)):
                    flags.add("ambiguous_reset")
                    continue
            else:
                delta = finite_decimal(row["mean"])
                if not finite_decimal(row["min"]) <= delta <= finite_decimal(row["max"]):
                    continue
            if abs(delta.adjusted()) > 100:
                continue
        except (KeyError, ValueError, ArithmeticError):
            continue
        intervals.append(_Interval(stamp, stamp + _HOUR, delta))
    if not intervals:
        if "ambiguous_reset" in flags:
            report["reason"] = "ambiguous_reset"
        return report
    total = sum(i.value for i in intervals)
    report.update(
        value=float(total / len(intervals) if metric == "temperature" else total),
        coverage=len(intervals) * _HOUR / window.duration, source_type="statistics",
        provenance="calculated",
        estimation_method="hourly_counter_delta" if metric in COUNTERS else "hourly_mean",
        quality_flags=sorted(flags), points=_display(intervals, flags),
    )
    report["reason"] = None if report["coverage"] == 1 else "partial_coverage"
    return report


def aggregate_day(
    window: TimeInterval, date: str, metric: str, samples: Sequence[Sample],
    statistics: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Choose one resolution per day. Never let a summary conceal bad raw data."""
    if metric not in _ALLOWED:
        raise ValueError("unsupported observer metric")
    raw = _raw(window, date, metric, samples)
    if raw["source_type"] == "none" and raw["reason"] == "no_history":
        return _hourly(window, date, metric, statistics)
    return raw


def summarize_period(
    days: Sequence[Mapping[str, Any]], metric: str, unit: str,
) -> dict[str, Any]:
    """Summarize completed local days without ever disguising a partial window as complete."""
    total_days = len(days)
    is_mean = metric == "temperature"
    values: list[Decimal] = []
    complete_days = 0
    partial_days = 0
    for day in days:
        raw_value = day.get("value")
        reason = day.get("reason")
        coverage = day.get("coverage", 0.0)
        if raw_value is None:
            continue
        try:
            amount = finite_decimal(raw_value)
        except (ValueError, ArithmeticError):
            continue
        values.append(amount)
        if reason is None and coverage == 1:
            complete_days += 1
        else:
            partial_days += 1
    measured_days = len(values)
    missing_days = total_days - measured_days
    if measured_days == 0:
        aggregate: float | None = None
        label_kind = "unavailable"
    else:
        total = sum(values, Decimal(0))
        aggregate = float(total / measured_days if is_mean else total)
        label_kind = "complete" if complete_days == total_days else "partial"
    return {
        "total_days": total_days,
        "measured_days": measured_days,
        "complete_days": complete_days,
        "partial_days": partial_days,
        "missing_days": missing_days,
        "partial": label_kind == "partial",
        "aggregation": "mean" if is_mean else "sum",
        "value": aggregate,
        "unit": unit,
        "label_kind": label_kind,
    }


def import_balance(parent: dict, children: Mapping[str, dict]) -> dict[str, float | None]:
    """Only call with confirmed disjoint child boundaries within the import meter."""
    if any(day["unit"] != "kWh" or day["coverage"] != 1
           or day["start"] != parent["start"] or day["end"] != parent["end"]
           or day["value"] is None or day["value"] < 0 for day in (parent, *children.values())):
        return {"total": None, "unallocated": None}
    total = finite_decimal(parent["value"])
    residual = total - sum(finite_decimal(day["value"]) for day in children.values())
    return {"total": float(total), "unallocated": float(residual)}


def ac_balance(parent: dict, branches: Mapping[str, dict | str]) -> dict:
    """Reconcile disjoint meters on one AC bus. Storage is a transfer, not generation."""
    residual = Decimal(0)
    complete = True
    rows = []
    for role in ("import", *AC_BRANCHES):
        day = parent if role == "import" else branches.get(role, "")
        if not isinstance(day, dict):
            absent = day == "absent" and role != "load"
            complete &= absent
            rows.append({"role": role, "value": None, "coverage": None,
                         "reason": "absent" if absent else "unmapped"})
            continue
        if day["unit"] != "kWh" or any(day[key] != parent[key] for key in ("start", "end")):
            raise ValueError("unmatched balance window")
        rows.append({"role": role, **{k: day.get(k) for k in (
            "value", "coverage", "source_type", "reason", "provenance", "quality_flags",
        )}})
        if day["value"] is None or day["value"] < 0 or day["coverage"] != 1 or day["reason"]:
            complete = False
            continue
        amount = finite_decimal(day["value"])
        residual += amount if role in ("import", "generation", "discharge") else -amount
    return {"date": parent["date"], "unit": "kWh", "boundary": "ac_bus", "rows": rows,
            "residual": float(residual) if complete else None, "tolerance_kwh": 0.001,
            "status": "incomplete" if not complete else (
                "complete" if abs(residual) <= Decimal("0.001") else "inconsistent")}
