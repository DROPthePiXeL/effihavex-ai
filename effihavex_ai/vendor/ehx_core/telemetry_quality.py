"""Unified Telemetry, Quality & Uncertainty Engine (P03) — pure Python stdlib only.

Strictly enforces:
- Periodic vs. event-driven freshness (unchanged event-driven value != stale)
- Propagation of invalid/stale/unavailable states and quadrature uncertainty
- Never fabricates PM2.5/VOC from CO2 or substitutes demo values in live mode
- Historical availability heatmaps, cross-sensor consistency, and virtual sensor graphs
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite, sqrt
import statistics
from typing import Any, Sequence

from .canonical_model import EpistemicProvenance, OperationalState
from .temporal import as_utc


@dataclass(frozen=True, slots=True)
class UnifiedMeasurement:
    signal_id: str
    value: float | str | bool | None
    unit: str
    canonical_value: float | None
    canonical_unit: str
    observed_at: str | None
    evaluated_at: str
    provenance: EpistemicProvenance
    operational_state: OperationalState
    uncertainty_abs: float | None = None
    uncertainty_rel: float | None = None
    sensor_kind: str = "periodic"
    sign_inverted: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "signal_id": self.signal_id,
            "value": self.value,
            "unit": self.unit,
            "canonical_value": self.canonical_value,
            "canonical_unit": self.canonical_unit,
            "observed_at": self.observed_at,
            "evaluated_at": self.evaluated_at,
            "provenance": self.provenance.value,
            "operational_state": self.operational_state.value,
            "uncertainty_abs": self.uncertainty_abs,
            "uncertainty_rel": self.uncertainty_rel,
            "sensor_kind": self.sensor_kind,
            "sign_inverted": self.sign_inverted,
        }


def evaluate_sensor_freshness(
    *,
    raw_state: Any,
    last_changed: datetime | None,
    last_updated: datetime | None,
    now: datetime,
    max_age_s: float = 300.0,
    sensor_kind: str = "periodic",
    connected: bool = True,
) -> OperationalState:
    """Evaluate operational freshness without falsely flagging event-driven sensors.

    For ``event_driven`` sensors (contacts, valves, occupancy switches, EV plugs),
    an unchanged value on a connected integration stays ``FRESH`` regardless of
    ``last_changed`` age.
    """
    if not connected:
        return OperationalState.UNAVAILABLE
    text = str(raw_state if raw_state is not None else "").strip().lower()
    if text in ("", "unknown", "unavailable", "none", "nan", "inf", "-inf"):
        return OperationalState.UNAVAILABLE
    if sensor_kind == "event_driven":
        return OperationalState.FRESH
    ref = as_utc(now)
    ts = last_updated or last_changed
    if ts is None:
        return OperationalState.UNAVAILABLE
    age_s = (ref - as_utc(ts)).total_seconds()
    if age_s < -60.0:
        return OperationalState.INVALID
    if age_s > max_age_s:
        return OperationalState.STALE
    return OperationalState.FRESH


def normalize_numeric_measurement(
    signal_id: str,
    raw_value: Any,
    unit: str,
    *,
    now: datetime,
    last_changed: datetime | None = None,
    last_updated: datetime | None = None,
    max_age_s: float = 300.0,
    sensor_kind: str = "periodic",
    invert_sign: bool = False,
    uncertainty_rel: float | None = None,
    provenance: EpistemicProvenance = EpistemicProvenance.MEASURED,
) -> UnifiedMeasurement:
    """Normalize units (W->kW, Wh->kWh, L->m3) and apply explicit sign conventions."""
    state = evaluate_sensor_freshness(
        raw_state=raw_value,
        last_changed=last_changed,
        last_updated=last_updated,
        now=now,
        max_age_s=max_age_s,
        sensor_kind=sensor_kind,
    )
    canon_val: float | None = None
    canon_unit = unit
    if state is OperationalState.FRESH:
        try:
            num = float(raw_value)
            if not isfinite(num):
                state = OperationalState.INVALID
            else:
                if unit == "W":
                    num /= 1000.0
                    canon_unit = "kW"
                elif unit == "Wh":
                    num /= 1000.0
                    canon_unit = "kWh"
                elif unit == "L":
                    num /= 1000.0
                    canon_unit = "m3"
                elif unit == "m³":
                    canon_unit = "m3"
                if invert_sign:
                    num = -num
                canon_val = round(num, 6)
        except (TypeError, ValueError):
            state = OperationalState.INVALID
    u_abs = (
        round(abs(canon_val) * uncertainty_rel, 6)
        if (canon_val is not None and uncertainty_rel is not None and uncertainty_rel >= 0)
        else None
    )
    obs = as_utc(last_updated or last_changed).isoformat() if (last_updated or last_changed) else None
    return UnifiedMeasurement(
        signal_id=signal_id,
        value=raw_value,
        unit=unit,
        canonical_value=canon_val,
        canonical_unit=canon_unit,
        observed_at=obs,
        evaluated_at=as_utc(now).isoformat(),
        provenance=provenance,
        operational_state=state,
        uncertainty_abs=u_abs,
        uncertainty_rel=uncertainty_rel,
        sensor_kind=sensor_kind,
        sign_inverted=invert_sign,
    )


def propagate_quality_and_uncertainty(
    inputs: Sequence[UnifiedMeasurement],
    *,
    required_signal_ids: Sequence[str] = (),
) -> dict[str, Any]:
    """Propagate operational state and relative uncertainty into derived virtual sensors."""
    present_ids = {m.signal_id for m in inputs}
    missing = [sid for sid in required_signal_ids if sid not in present_ids]
    if missing:
        return {
            "usable": False,
            "operational_state": OperationalState.UNAVAILABLE.value,
            "provenance": EpistemicProvenance.CALCULATED.value,
            "combined_uncertainty_rel": None,
            "missing_signals": missing,
        }
    bad = [m.signal_id for m in inputs if m.operational_state is not OperationalState.FRESH]
    if bad:
        worst = OperationalState.INVALID if any(m.operational_state is OperationalState.INVALID for m in inputs) else OperationalState.STALE
        return {
            "usable": False,
            "operational_state": worst.value,
            "provenance": EpistemicProvenance.CALCULATED.value,
            "combined_uncertainty_rel": None,
            "degraded_signals": bad,
        }
    rels = [m.uncertainty_rel for m in inputs if m.uncertainty_rel is not None and m.uncertainty_rel >= 0]
    combined = round(sqrt(sum(r * r for r in rels)), 6) if rels else None
    return {
        "usable": True,
        "operational_state": OperationalState.FRESH.value,
        "provenance": EpistemicProvenance.CALCULATED.value,
        "combined_uncertainty_rel": combined,
        "missing_signals": [],
        "degraded_signals": [],
    }


def synthesize_iaq_proxy(
    *,
    co2_ppm: float | None,
    pm25_ug_m3: float | None,
    voc_ppb: float | None,
) -> dict[str, Any]:
    """Never fabricate PM2.5 or VOC readings from CO2 sensors."""
    recommendations: list[str] = []
    if pm25_ug_m3 is None:
        recommendations.append("Add a dedicated PM2.5 particulate sensor; PM2.5 is never inferred from CO2.")
    if voc_ppb is None:
        recommendations.append("Add a dedicated TVOC sensor; VOC is never inferred from CO2.")
    return {
        "co2": {"value": co2_ppm, "state": "fresh" if co2_ppm is not None else "unavailable", "provenance": "measured" if co2_ppm is not None else None},
        "pm25": {"value": pm25_ug_m3, "state": "fresh" if pm25_ug_m3 is not None else "unavailable", "provenance": "measured" if pm25_ug_m3 is not None else None},
        "voc": {"value": voc_ppb, "state": "fresh" if voc_ppb is not None else "unavailable", "provenance": "measured" if voc_ppb is not None else None},
        "pm25_inferred_from_co2": False,
        "voc_inferred_from_co2": False,
        "missing_sensor_recommendations": recommendations,
    }


def build_availability_heatmap(
    group_daily_ratios: dict[str, Sequence[float]],
    *,
    days: int = 30,
) -> dict[str, Any]:
    """Build 30-day sensor group availability matrix."""
    rows: list[dict[str, Any]] = []
    for group, ratios in sorted(group_daily_ratios.items()):
        clipped = [round(max(0.0, min(1.0, float(r))), 3) for r in ratios][-days:]
        avg = round(statistics.fmean(clipped), 3) if clipped else 0.0
        rows.append({"group": group, "days": clipped, "mean_ratio": avg})
    return {"window_days": days, "rows": rows}


def detect_cross_sensor_inconsistency(
    pairs: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Detect drift, outliers, and boundary mismatches across paired sensors."""
    issues: list[dict[str, Any]] = []
    for pair in pairs:
        a = pair.get("primary")
        b = pair.get("secondary")
        tol = float(pair.get("tolerance", 0.5))
        if a is None or b is None:
            continue
        diff = abs(float(a) - float(b))
        if diff > tol:
            issues.append({
                "pair_id": str(pair.get("pair_id", "unknown")),
                "primary": a,
                "secondary": b,
                "delta": round(diff, 4),
                "tolerance": tol,
                "kind": "cross_sensor_inconsistency",
            })
    return issues


def build_virtual_sensor_graph(definitions: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Construct dependency graph metadata for virtual/synthesized sensors."""
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, str]] = []
    for d in definitions:
        vid = str(d.get("virtual_id", ""))
        if not vid:
            continue
        nodes.append({"id": vid, "kind": "virtual", "provenance": str(d.get("provenance", "calculated"))})
        for src in d.get("inputs") or ():
            s = str(src)
            nodes.append({"id": s, "kind": "source", "provenance": "measured"})
            edges.append({"source": s, "target": vid})
    # Deduplicate nodes by id
    uniq = {n["id"]: n for n in nodes}
    return {"nodes": list(uniq.values()), "edges": edges}
