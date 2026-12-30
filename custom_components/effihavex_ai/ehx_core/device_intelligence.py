"""Device Intelligence: learned operating characteristics with strict provenance.

Pure Python stdlib only. Uses lightweight statistical methods over historical
power/environment series to learn standby draw, typical operating power, cycle
durations, energy per cycle, startup surge ratios, time-of-day usage, and drift.
Never overwrites user-confirmed manual or manufacturer specifications.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from math import isfinite, sqrt
import statistics
from typing import Any, Sequence

from .temporal import as_utc


class ParameterProvenance(StrEnum):
    MANUAL_CONFIGURED = "manual_configured"
    MANUFACTURER_SPEC = "manufacturer_spec"
    MEASURED = "measured"
    LEARNED_ESTIMATE = "learned_estimate"
    UNAVAILABLE = "unavailable"


_LOCKED_PROVENANCES = frozenset({
    ParameterProvenance.MANUAL_CONFIGURED,
    ParameterProvenance.MANUFACTURER_SPEC,
})


@dataclass(frozen=True, slots=True)
class ProvenancedParameter:
    """Single device parameter with origin, confidence, timestamp, and validity."""

    name: str
    value: float | str | None
    unit: str
    provenance: ParameterProvenance
    confidence: float
    updated_at: str
    valid: bool = True
    sample_count: int = 0
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "value": self.value,
            "unit": self.unit,
            "provenance": self.provenance.value,
            "confidence": round(max(0.0, min(1.0, self.confidence)), 3),
            "updated_at": self.updated_at,
            "valid": self.valid,
            "sample_count": self.sample_count,
            "note": self.note,
        }


def merge_device_parameter(
    existing: ProvenancedParameter | None,
    candidate: ProvenancedParameter,
) -> ProvenancedParameter:
    """Merge a learned/measured parameter without overwriting confirmed physical specs."""
    if existing is not None and existing.valid and existing.provenance in _LOCKED_PROVENANCES:
        if candidate.provenance not in _LOCKED_PROVENANCES:
            return existing
    if not candidate.valid and existing is not None and existing.valid:
        return existing
    return candidate


@dataclass(frozen=True, slots=True)
class PowerSample:
    """One timestamped device measurement sample."""

    timestamp: datetime
    power_w: float
    outdoor_temp_c: float | None = None
    setting_value: float | None = None
    thermal_output_w: float | None = None


def _finite(val: float | None) -> bool:
    return val is not None and isfinite(val)


def _iqr_filter(values: Sequence[float]) -> tuple[list[float], int]:
    """Remove extreme statistical outliers using Tukey's 1.5*IQR fence."""
    if len(values) < 8:
        return list(values), 0
    sorted_vals = sorted(values)
    q1 = sorted_vals[len(sorted_vals) // 4]
    q3 = sorted_vals[(3 * len(sorted_vals)) // 4]
    iqr = q3 - q1
    if iqr <= 0:
        return list(values), 0
    lo = q1 - 3.0 * iqr  # generous 3*IQR preserves genuine startup peaks while stripping spikes
    hi = q3 + 3.0 * iqr
    kept = [v for v in values if lo <= v <= hi]
    return (kept if len(kept) >= max(4, len(values) // 2) else list(values)), len(values) - len(kept)


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    if len(xs) < 6 or len(xs) != len(ys):
        return None
    mx = statistics.fmean(xs)
    my = statistics.fmean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = sum((x - mx) ** 2 for x in xs)
    dy = sum((y - my) ** 2 for y in ys)
    if dx <= 0 or dy <= 0:
        return None
    return max(-1.0, min(1.0, num / sqrt(dx * dy)))


def _detect_cycles(samples: Sequence[PowerSample], threshold_w: float) -> list[dict[str, float]]:
    cycles: list[dict[str, float]] = []
    in_cycle = False
    start_ts: datetime | None = None
    peak_w = 0.0
    powers: list[float] = []
    energy_wh = 0.0

    for idx, s in enumerate(samples):
        if s.power_w >= threshold_w:
            if not in_cycle:
                in_cycle = True
                start_ts = s.timestamp
                peak_w = s.power_w
                powers = [s.power_w]
                energy_wh = 0.0
            else:
                peak_w = max(peak_w, s.power_w)
                powers.append(s.power_w)
                dt_h = max(0.0, (s.timestamp - samples[idx - 1].timestamp).total_seconds() / 3600.0)
                if dt_h <= 2.0:  # ignore large missing gaps inside a cycle
                    energy_wh += ((samples[idx - 1].power_w + s.power_w) * 0.5) * dt_h
        elif in_cycle and start_ts is not None:
            dur_min = max(1.0, (samples[idx - 1].timestamp - start_ts).total_seconds() / 60.0)
            avg_w = statistics.fmean(powers) if powers else peak_w
            cycles.append({
                "duration_min": dur_min,
                "energy_kwh": energy_wh / 1000.0,
                "peak_w": peak_w,
                "avg_w": avg_w,
            })
            in_cycle = False
            start_ts = None

    if in_cycle and start_ts is not None and len(powers) >= 1:
        dur_min = max(1.0, (samples[-1].timestamp - start_ts).total_seconds() / 60.0)
        cycles.append({
            "duration_min": dur_min,
            "energy_kwh": energy_wh / 1000.0,
            "peak_w": peak_w,
            "avg_w": statistics.fmean(powers),
        })
    return cycles


def learn_device_profile(
    device_id: str,
    samples: Sequence[PowerSample],
    *,
    now: datetime,
    is_aggregate_meter: bool = False,
    existing_params: dict[str, ProvenancedParameter] | None = None,
    previous_baseline_standby_w: float | None = None,
    previous_baseline_cycle_kwh: float | None = None,
) -> dict[str, Any]:
    """Learn device operating characteristics with explicit cold-start and drift handling."""
    stamp = as_utc(now).isoformat()
    valid_samples = sorted(
        (s for s in samples if _finite(s.power_w) and s.power_w >= 0.0),
        key=lambda s: as_utc(s.timestamp),
    )

    nilm_disclaimer = (
        "Aggregate electrical measurements cannot uniquely identify individual appliances without dedicated submetering or validated high-frequency evidence."
        if is_aggregate_meter
        else None
    )

    if len(valid_samples) < 12:
        return {
            "device_id": device_id,
            "status": "cold_start",
            "sample_count": len(valid_samples),
            "min_samples_required": 12,
            "is_aggregate_meter": is_aggregate_meter,
            "nilm_disclaimer": nilm_disclaimer,
            "parameters": {k: v.to_dict() for k, v in (existing_params or {}).items()},
            "anomalies": [],
            "optimization_opportunities": [],
            "missing_information": ["Need at least 12 valid timestamped power samples to learn characteristics."],
            "drift_detected": False,
        }

    raw_powers = [s.power_w for s in valid_samples]
    filtered_powers, outliers_removed = _iqr_filter(raw_powers)
    sorted_p = sorted(filtered_powers)
    n = len(sorted_p)

    # Standby estimated from lower 15th percentile (bounded to <= 200 W if active loads exist).
    standby_idx = max(0, min(n - 1, int(n * 0.15)))
    standby_w = sorted_p[standby_idx]
    active_threshold = max(standby_w * 2.0 + 15.0, 25.0)
    active_powers = [p for p in filtered_powers if p >= active_threshold]

    typical_active_w = statistics.median(active_powers) if active_powers else None
    cycles = _detect_cycles(valid_samples, active_threshold)

    # Simple 2-mode (standby/active) or 3-mode (standby/low/high) classification.
    modes: list[dict[str, Any]] = [{"mode": "standby", "approx_power_w": round(standby_w, 1)}]
    if active_powers:
        if len(active_powers) >= 8:
            med = statistics.median(active_powers)
            low_grp = [p for p in active_powers if p <= med]
            high_grp = [p for p in active_powers if p > med]
            if high_grp and low_grp and statistics.fmean(high_grp) > statistics.fmean(low_grp) * 1.45:
                modes.append({"mode": "low_active", "approx_power_w": round(statistics.fmean(low_grp), 1)})
                modes.append({"mode": "high_active", "approx_power_w": round(statistics.fmean(high_grp), 1)})
            else:
                modes.append({"mode": "active", "approx_power_w": round(typical_active_w or 0.0, 1)})
        else:
            modes.append({"mode": "active", "approx_power_w": round(typical_active_w or 0.0, 1)})

    avg_cycle_dur_min = statistics.fmean(c["duration_min"] for c in cycles) if cycles else None
    avg_cycle_kwh = statistics.fmean(c["energy_kwh"] for c in cycles) if cycles else None
    startup_ratio = (
        statistics.fmean(c["peak_w"] / c["avg_w"] for c in cycles if c["avg_w"] > 1.0)
        if cycles
        else None
    )

    span_days = max(
        1.0 / 24.0,
        (as_utc(valid_samples[-1].timestamp) - as_utc(valid_samples[0].timestamp)).total_seconds() / 86400.0,
    )
    cycles_per_day = len(cycles) / span_days if cycles else 0.0

    # Time-of-day pattern (4 blocks: night 0-6, morning 6-12, afternoon 12-18, evening 18-24)
    buckets: dict[str, list[float]] = {"night": [], "morning": [], "afternoon": [], "evening": []}
    for s in valid_samples:
        h = as_utc(s.timestamp).hour
        if h < 6:
            buckets["night"].append(s.power_w)
        elif h < 12:
            buckets["morning"].append(s.power_w)
        elif h < 18:
            buckets["afternoon"].append(s.power_w)
        else:
            buckets["evening"].append(s.power_w)
    tod_pattern = {k: (round(statistics.fmean(v), 1) if v else None) for k, v in buckets.items()}

    # Environmental & setting correlations (optional inputs)
    temp_pairs = [(s.outdoor_temp_c, s.power_w) for s in valid_samples if _finite(s.outdoor_temp_c)]
    env_corr = _pearson([p[0] for p in temp_pairs], [p[1] for p in temp_pairs]) if temp_pairs else None  # type: ignore[misc]
    set_pairs = [(s.setting_value, s.power_w) for s in valid_samples if _finite(s.setting_value)]
    setting_corr = _pearson([p[0] for p in set_pairs], [p[1] for p in set_pairs]) if set_pairs else None  # type: ignore[misc]

    # Thermal/COP efficiency estimate only if thermal_output_w provided
    eff_samples = [
        s.thermal_output_w / s.power_w
        for s in valid_samples
        if _finite(s.thermal_output_w) and s.power_w > 50.0
    ]
    estimated_cop = statistics.fmean(eff_samples) if len(eff_samples) >= 3 else None

    confidence = min(0.92, 0.35 + min(0.45, len(valid_samples) / 150.0) + (0.12 if len(cycles) >= 3 else 0.0))

    # Build provenanced parameters and merge with locked manual/manufacturer specs.
    learned_candidates: dict[str, ProvenancedParameter] = {
        "standby_power_w": ProvenancedParameter(
            "standby_power_w", round(standby_w, 2), "W",
            ParameterProvenance.LEARNED_ESTIMATE, confidence, stamp, True, len(valid_samples),
        ),
        "typical_power_w": ProvenancedParameter(
            "typical_power_w", round(typical_active_w, 2) if typical_active_w is not None else None, "W",
            ParameterProvenance.LEARNED_ESTIMATE if typical_active_w is not None else ParameterProvenance.UNAVAILABLE,
            confidence if typical_active_w is not None else 0.0, stamp, typical_active_w is not None, len(active_powers),
        ),
        "cycle_duration_min": ProvenancedParameter(
            "cycle_duration_min", round(avg_cycle_dur_min, 2) if avg_cycle_dur_min is not None else None, "min",
            ParameterProvenance.LEARNED_ESTIMATE if avg_cycle_dur_min is not None else ParameterProvenance.UNAVAILABLE,
            confidence if avg_cycle_dur_min is not None else 0.0, stamp, avg_cycle_dur_min is not None, len(cycles),
        ),
        "energy_per_cycle_kwh": ProvenancedParameter(
            "energy_per_cycle_kwh", round(avg_cycle_kwh, 4) if avg_cycle_kwh is not None else None, "kWh",
            ParameterProvenance.LEARNED_ESTIMATE if avg_cycle_kwh is not None else ParameterProvenance.UNAVAILABLE,
            confidence if avg_cycle_kwh is not None else 0.0, stamp, avg_cycle_kwh is not None, len(cycles),
        ),
        "cycles_per_day": ProvenancedParameter(
            "cycles_per_day", round(cycles_per_day, 2), "1/day",
            ParameterProvenance.LEARNED_ESTIMATE, confidence if cycles else 0.3, stamp, True, len(cycles),
        ),
        "startup_surge_ratio": ProvenancedParameter(
            "startup_surge_ratio", round(startup_ratio, 2) if startup_ratio is not None else None, "ratio",
            ParameterProvenance.LEARNED_ESTIMATE if startup_ratio is not None else ParameterProvenance.UNAVAILABLE,
            min(0.85, confidence) if startup_ratio is not None else 0.0, stamp, startup_ratio is not None, len(cycles),
        ),
        "estimated_efficiency": ProvenancedParameter(
            "estimated_efficiency", round(estimated_cop, 2) if estimated_cop is not None else None, "COP",
            ParameterProvenance.LEARNED_ESTIMATE if estimated_cop is not None else ParameterProvenance.UNAVAILABLE,
            min(0.8, confidence) if estimated_cop is not None else 0.0, stamp, estimated_cop is not None, len(eff_samples),
        ),
    }

    existing = existing_params or {}
    merged: dict[str, dict[str, Any]] = {}
    for key in set(existing) | set(learned_candidates):
        if key in learned_candidates:
            m = merge_device_parameter(existing.get(key), learned_candidates[key])
        else:
            m = existing[key]
        merged[key] = m.to_dict()

    # Drift & anomaly detection
    anomalies: list[dict[str, Any]] = []
    drift_detected = False
    if previous_baseline_standby_w is not None and previous_baseline_standby_w > 0:
        if standby_w > previous_baseline_standby_w * 1.4 and (standby_w - previous_baseline_standby_w) >= 10.0:
            drift_detected = True
            anomalies.append({
                "kind": "unexpected_standby_increase",
                "baseline_w": round(previous_baseline_standby_w, 1),
                "current_w": round(standby_w, 1),
                "severity": "warning",
            })
    if previous_baseline_cycle_kwh is not None and previous_baseline_cycle_kwh > 0 and avg_cycle_kwh is not None:
        if avg_cycle_kwh > previous_baseline_cycle_kwh * 1.25:
            drift_detected = True
            anomalies.append({
                "kind": "cycle_energy_drift",
                "baseline_kwh": round(previous_baseline_cycle_kwh, 3),
                "current_kwh": round(avg_cycle_kwh, 3),
                "severity": "warning",
            })
    if cycles and avg_cycle_dur_min is not None and avg_cycle_dur_min < 8.0 and cycles_per_day >= 8.0:
        anomalies.append({
            "kind": "excessive_cycling",
            "cycles_per_day": round(cycles_per_day, 1),
            "avg_duration_min": round(avg_cycle_dur_min, 1),
            "severity": "warning",
        })

    # Also detect concept drift between first and second half of samples.
    if len(valid_samples) >= 24:
        mid = len(valid_samples) // 2
        m1 = statistics.fmean(s.power_w for s in valid_samples[:mid])
        m2 = statistics.fmean(s.power_w for s in valid_samples[mid:])
        if m1 > 20.0 and abs(m2 - m1) / m1 > 0.35:
            drift_detected = True

    opportunities: list[str] = []
    if standby_w >= 25.0 and not is_aggregate_meter:
        opportunities.append("standby_reduction_review")
    if tod_pattern.get("evening") and tod_pattern.get("afternoon") and (tod_pattern["evening"] or 0) > (tod_pattern["afternoon"] or 0) * 1.5:
        opportunities.append("shift_active_cycles_to_solar_or_offpeak")
    if any(a["kind"] == "excessive_cycling" for a in anomalies):
        opportunities.append("increase_hysteresis_or_min_runtime")

    missing: list[str] = []
    if env_corr is None:
        missing.append("outdoor_temperature")
    if setting_corr is None:
        missing.append("device_setting_history")
    if estimated_cop is None:
        missing.append("thermal_output_power")

    return {
        "device_id": device_id,
        "status": "ready" if confidence >= 0.55 else "partial",
        "sample_count": len(valid_samples),
        "outliers_removed": outliers_removed,
        "confidence": round(confidence, 3),
        "is_aggregate_meter": is_aggregate_meter,
        "nilm_disclaimer": nilm_disclaimer,
        "parameters": merged,
        "operating_modes": modes,
        "time_of_day_pattern_w": tod_pattern,
        "outdoor_temp_correlation": round(env_corr, 3) if env_corr is not None else None,
        "setting_correlation": round(setting_corr, 3) if setting_corr is not None else None,
        "anomalies": anomalies,
        "drift_detected": drift_detected,
        "optimization_opportunities": opportunities,
        "missing_information": missing,
    }
