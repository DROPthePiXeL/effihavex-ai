"""Hourly data quality classification using ``ehx_core.solar`` for PV night sleep.

Distinguishes natural PV inverter shutdown after sunset (inferred 0.0 kWh when
the sun is below the horizon) from genuine daytime telemetry gaps and negative
cumulative counter drops. Never fabricates missing non-PV readings as zero.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import isfinite
from typing import Any

from ehx_core.solar import SolarSite, interval_has_daylight
from ehx_core.temporal import TimeInterval

_HOUR = timedelta(hours=1)
_STATUS_TO_CODE = {"healthy": "ok", "degraded": "warning", "fault": "error"}


@dataclass(frozen=True, slots=True)
class SourceQualityReport:
    entity_id: str
    role: str
    total_hours: int
    measured_hours: int
    natural_night_sleep_hours: int
    real_gap_hours: int
    counter_drop_count: int
    raw_completeness_pct: float
    effective_completeness_pct: float
    daylight_hours: int
    daylight_measured_hours: int
    daylight_completeness_pct: float | None
    status: str  # "healthy" | "degraded" | "fault"
    status_code: str  # "ok" | "warning" | "error"
    note: str
    note_code: str
    note_params: dict[str, int]
    cleaned_deltas: dict[int, float | None]
    classifications: dict[int, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "role": self.role,
            "total_hours": self.total_hours,
            "measured_hours": self.measured_hours,
            "natural_night_sleep_hours": self.natural_night_sleep_hours,
            "real_gap_hours": self.real_gap_hours,
            "counter_drop_count": self.counter_drop_count,
            "raw_completeness_pct": self.raw_completeness_pct,
            "effective_completeness_pct": self.effective_completeness_pct,
            "daylight_hours": self.daylight_hours,
            "daylight_measured_hours": self.daylight_measured_hours,
            "daylight_completeness_pct": self.daylight_completeness_pct,
            "status": self.status,
            "status_code": self.status_code,
            "note": self.note,
            "note_code": self.note_code,
            "note_params": dict(self.note_params),
        }


def extract_hourly_deltas(
    stat_rows: Sequence[Mapping[str, Any]],
    *,
    expected_starts: Sequence[datetime],
    role: str | None = None,
    solar_site: SolarSite | None = None,
) -> tuple[dict[int, float | None], dict[int, float | None], int]:
    """Extract hourly energy deltas and cumulative sums from Recorder statistics.

    For PV counters (``role="pv"``) with a configured ``solar_site``, when the
    immediately preceding hour is missing solely because the inverter slept
    overnight (every skipped intermediate hour has the sun below the horizon),
    the last valid pre-sunset cumulative ``sum``/``state`` is carried over as
    the base for the first sunrise hour.

    Returns ``(deltas_by_epoch, sums_by_epoch, counter_drop_count)``.
    """
    indexed: dict[int, tuple[float | None, float | None]] = {}
    for row in stat_rows:
        if not isinstance(row, Mapping) or "start" not in row:
            continue
        try:
            raw_ts = float(row["start"])
            if raw_ts > 1e12:
                raw_ts /= 1000.0
            ts = int(round(raw_ts))
        except (TypeError, ValueError, OverflowError):
            continue
        raw_sum = row.get("sum")
        raw_state = row.get("state")
        sum_val = float(raw_sum) if isinstance(raw_sum, (int, float)) and isfinite(raw_sum) else None
        state_val = float(raw_state) if isinstance(raw_state, (int, float)) and isfinite(raw_state) else None
        indexed[ts] = (sum_val, state_val)

    def _all_intermediate_night(from_ts: int, to_ts: int) -> bool:
        if solar_site is None or to_ts <= from_ts + 3600:
            return False
        for m_ts in range(from_ts + 3600, to_ts, 3600):
            m_start = datetime.fromtimestamp(m_ts, UTC)
            if interval_has_daylight(solar_site, TimeInterval(m_start, m_start + _HOUR)):
                return False
        return True

    deltas: dict[int, float | None] = {}
    sums: dict[int, float | None] = {}
    counter_drops = 0
    is_pv_solar = role == "pv" and solar_site is not None

    # Seed last_valid_pair from the latest valid row at or before expected_starts[0] - 3600.
    last_valid_ts: int | None = None
    last_valid_pair: tuple[float | None, float | None] | None = None
    if expected_starts:
        first_limit = int(expected_starts[0].timestamp()) - 3600
        for row_ts in sorted(indexed):
            if row_ts > first_limit:
                break
            pair = indexed[row_ts]
            if pair[0] is not None or pair[1] is not None:
                last_valid_ts = row_ts
                last_valid_pair = pair

    for slot_start in expected_starts:
        ts = int(slot_start.timestamp())
        cur_pair = indexed.get(ts)
        if cur_pair is None:
            deltas[ts] = None
            sums[ts] = None
            continue
        cur_sum, cur_state = cur_pair
        if cur_sum is None and cur_state is None:
            deltas[ts] = None
            sums[ts] = None
            continue

        prev_pair = indexed.get(ts - 3600)
        if prev_pair is not None and prev_pair[0] is None and prev_pair[1] is None:
            prev_pair = None
        if (
            prev_pair is None
            and is_pv_solar
            and last_valid_pair is not None
            and last_valid_ts is not None
            and _all_intermediate_night(last_valid_ts, ts)
        ):
            prev_pair = last_valid_pair

        cur_marker = cur_sum if cur_sum is not None else cur_state
        if prev_pair is None:
            # Preceding daytime hour missing: never lump multi-hour energy into 1h.
            deltas[ts] = None
            sums[ts] = cur_marker
        else:
            prev_sum, prev_state = prev_pair
            if cur_sum is not None and prev_sum is not None:
                diff = cur_sum - prev_sum
                if diff < -1e-6:
                    counter_drops += 1
                    deltas[ts] = None
                    sums[ts] = None
                else:
                    deltas[ts] = round(max(0.0, diff), 6)
                    sums[ts] = cur_sum
            elif cur_state is not None and prev_state is not None:
                diff = cur_state - prev_state
                if diff < -1e-6:
                    counter_drops += 1
                    deltas[ts] = None
                    sums[ts] = None
                else:
                    deltas[ts] = round(max(0.0, diff), 6)
                    sums[ts] = cur_state
            else:
                deltas[ts] = None
                sums[ts] = cur_marker

        last_valid_ts = ts
        last_valid_pair = cur_pair
    return deltas, sums, counter_drops


def assess_hourly_series_quality(
    entity_id: str,
    role: str,
    expected_starts: Sequence[datetime],
    hourly_deltas: Mapping[int, float | None],
    *,
    counter_drop_count: int = 0,
    solar_site: SolarSite | None = None,
    observed_sums: Mapping[int, float | None] | None = None,
) -> SourceQualityReport:
    """Classify each hour as measured, post-gap recovery, natural PV night sleep, or real gap."""
    total = len(expected_starts)
    measured = 0
    night_sleep = 0
    real_gaps = 0
    daylight_hours = 0
    daylight_measured = 0
    cleaned: dict[int, float | None] = {}
    classifications: dict[int, str] = {}

    is_pv = role == "pv"
    for slot_start in expected_starts:
        ts = int(slot_start.timestamp())
        val = hourly_deltas.get(ts)
        interval = TimeInterval(slot_start.astimezone(UTC), slot_start.astimezone(UTC) + _HOUR)
        daylight = interval_has_daylight(solar_site, interval) if (is_pv and solar_site is not None) else True
        if is_pv and daylight:
            daylight_hours += 1

        if val is not None and isfinite(val):
            measured += 1
            if is_pv and daylight:
                daylight_measured += 1
            cleaned[ts] = float(val)
            classifications[ts] = "measured"
        elif observed_sums is not None and observed_sums.get(ts) is not None:
            # Sensor reported cleanly at this hour; prior daytime hour was missing so 1h diff is unisolated.
            measured += 1
            if is_pv and daylight:
                daylight_measured += 1
            cleaned[ts] = None
            classifications[ts] = "post_gap_recovery"
        elif is_pv and solar_site is not None and not daylight:
            night_sleep += 1
            cleaned[ts] = 0.0
            classifications[ts] = "natural_pv_night_sleep"
        else:
            real_gaps += 1
            cleaned[ts] = None
            classifications[ts] = "daytime_telemetry_gap" if is_pv else "telemetry_gap"

    raw_pct = round((measured / total) * 100.0, 2) if total else 0.0
    eff_pct = round(((measured + night_sleep) / total) * 100.0, 2) if total else 0.0
    dl_pct = round((daylight_measured / daylight_hours) * 100.0, 2) if (is_pv and daylight_hours > 0) else None

    note_params = {
        "counter_drops": counter_drop_count,
        "real_gaps": real_gaps,
        "night_sleep": night_sleep,
        "total": total,
    }
    if counter_drop_count > 0:
        status = "fault"
        note_code = "counter_drops"
        note = f"Wykryto {counter_drop_count} spadków sumy licznika."
    elif real_gaps == 0:
        status = "healthy"
        if is_pv and night_sleep > 0:
            note_code = "full_continuity_pv"
            note = f"Pełna ciągłość PV ({night_sleep} h zaklasyfikowane jako naturalne uśpienie nocne wg słońca)."
        else:
            note_code = "full_continuity"
            note = "Pełna ciągłość odczytów godzinowych."
    elif eff_pct >= 95.0:
        status = "healthy"
        note_code = "minor_gaps_pv" if night_sleep else "minor_gaps"
        note = f"Drobne luki telemetrii: {real_gaps} h" + (f" (uśpienie nocne PV: {night_sleep} h)" if night_sleep else "") + "."
    elif eff_pct >= 80.0:
        status = "degraded"
        note_code = "partial_gaps_pv" if night_sleep else "partial_gaps"
        note = f"Częściowe braki danych: {real_gaps} realnych luk" + (f", uśpienie nocne PV: {night_sleep} h" if night_sleep else "") + "."
    else:
        status = "fault"
        note_code = "critical_gaps"
        note = f"Krytyczne luki telemetrii: {real_gaps}/{total} h."

    return SourceQualityReport(
        entity_id=entity_id,
        role=role,
        total_hours=total,
        measured_hours=measured,
        natural_night_sleep_hours=night_sleep,
        real_gap_hours=real_gaps,
        counter_drop_count=counter_drop_count,
        raw_completeness_pct=raw_pct,
        effective_completeness_pct=eff_pct,
        daylight_hours=daylight_hours,
        daylight_measured_hours=daylight_measured,
        daylight_completeness_pct=dl_pct,
        status=status,
        status_code=_STATUS_TO_CODE[status],
        note=note,
        note_code=note_code,
        note_params=note_params,
        cleaned_deltas=cleaned,
        classifications=classifications,
    )
