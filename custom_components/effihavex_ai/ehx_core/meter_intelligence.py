"""Three-phase meter validation, imbalance checks, and deterministic DataQualityScore."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True, slots=True)
class ThreePhasePower:
    """Signed active power per phase in kW (positive = import)."""

    l1_kw: float
    l2_kw: float
    l3_kw: float
    reported_total_kw: float | None = None

    def __post_init__(self) -> None:
        for name in ("l1_kw", "l2_kw", "l3_kw"):
            val = getattr(self, name)
            if type(val) not in (int, float) or not isfinite(val):
                raise ValueError(f"{name} must be finite kW")
        if self.reported_total_kw is not None and (
            type(self.reported_total_kw) not in (int, float) or not isfinite(self.reported_total_kw)
        ):
            raise ValueError("reported_total_kw must be finite kW or None")

    @property
    def sum_kw(self) -> float:
        return self.l1_kw + self.l2_kw + self.l3_kw

    @property
    def imbalance_percent(self) -> float:
        mags = (abs(self.l1_kw), abs(self.l2_kw), abs(self.l3_kw))
        mean = sum(mags) / 3.0
        if mean < 1e-6:
            return 0.0
        return max(abs(x - mean) for x in mags) / mean * 100.0

    @property
    def has_mixed_direction(self) -> bool:
        signs = {1 if x > 1e-3 else -1 if x < -1e-3 else 0 for x in (self.l1_kw, self.l2_kw, self.l3_kw)}
        return (1 in signs) and (-1 in signs)

    def aggregate_discrepancy_kw(self) -> float | None:
        if self.reported_total_kw is None:
            return None
        return abs(self.sum_kw - self.reported_total_kw)


@dataclass(frozen=True, slots=True)
class ThreePhaseTelemetry:
    """Optional L1/L2/L3 power, voltage, current, and cumulative energy diagnostics.

    Distinguishes instantaneous physical phase measurements from supplier billing
    aggregation rules (algebraic/vector netting vs arithmetic phase summing).
    """

    l1_kw: float | None = None
    l2_kw: float | None = None
    l3_kw: float | None = None
    l1_v: float | None = None
    l2_v: float | None = None
    l3_v: float | None = None
    l1_a: float | None = None
    l2_a: float | None = None
    l3_a: float | None = None
    total_active_kw: float | None = None
    imported_kwh: float | None = None
    exported_kwh: float | None = None
    billing_aggregation_mode: str = "unknown"

    def __post_init__(self) -> None:
        for key in ("l1_kw", "l2_kw", "l3_kw", "total_active_kw"):
            val = getattr(self, key)
            if val is not None and not isfinite(val):
                raise ValueError(f"{key} must be finite")
        for key in ("l1_v", "l2_v", "l3_v"):
            val = getattr(self, key)
            if val is not None and (not isfinite(val) or not 0.0 <= val <= 1000.0):
                raise ValueError(f"{key} must be within [0, 1000] V")
        for key in ("l1_a", "l2_a", "l3_a"):
            val = getattr(self, key)
            if val is not None and (not isfinite(val) or abs(val) > 2000.0):
                raise ValueError(f"{key} out of range")
        for key in ("imported_kwh", "exported_kwh"):
            val = getattr(self, key)
            if val is not None and (not isfinite(val) or val < 0.0):
                raise ValueError(f"{key} must be finite and non-negative")

    def apparent_power_warnings(self) -> tuple[str, ...]:
        warnings: list[str] = []
        for idx, (p, v, a) in enumerate(
            ((self.l1_kw, self.l1_v, self.l1_a), (self.l2_kw, self.l2_v, self.l2_a), (self.l3_kw, self.l3_v, self.l3_a)),
            start=1,
        ):
            if p is not None and v is not None and a is not None and v > 0 and abs(a) > 0:
                s_kw = (v * abs(a)) / 1000.0
                if abs(p) > s_kw * 1.15 + 0.05:
                    warnings.append(f"l{idx}_active_exceeds_apparent_power")
        return tuple(warnings)

    def as_dict(self) -> dict[str, object]:
        power_obj: dict[str, object] | None = None
        if self.l1_kw is not None and self.l2_kw is not None and self.l3_kw is not None:
            tp = ThreePhasePower(self.l1_kw, self.l2_kw, self.l3_kw, self.total_active_kw)
            power_obj = {
                "l1_kw": tp.l1_kw,
                "l2_kw": tp.l2_kw,
                "l3_kw": tp.l3_kw,
                "sum_kw": tp.sum_kw,
                "imbalance_percent": round(tp.imbalance_percent, 2),
                "has_mixed_direction": tp.has_mixed_direction,
                "aggregate_discrepancy_kw": tp.aggregate_discrepancy_kw(),
            }
        return {
            "power": power_obj,
            "l1_kw": self.l1_kw,
            "l2_kw": self.l2_kw,
            "l3_kw": self.l3_kw,
            "l1_v": self.l1_v,
            "l2_v": self.l2_v,
            "l3_v": self.l3_v,
            "l1_a": self.l1_a,
            "l2_a": self.l2_a,
            "l3_a": self.l3_a,
            "total_active_kw": self.total_active_kw,
            "imported_kwh": self.imported_kwh,
            "exported_kwh": self.exported_kwh,
            "apparent_power_warnings": list(self.apparent_power_warnings()),
            "billing_aggregation_mode": self.billing_aggregation_mode,
            "billing_aggregation_note": (
                "Instantaneous L1/L2/L3 phase readings are physical telemetry. "
                "Supplier billing may use algebraic (vector) or arithmetic phase aggregation per OSD rules."
            ),
        }


@dataclass(frozen=True, slots=True)
class DataQualityScore:
    """Deterministic, auditable 0-100 score built from measurable signal checks."""

    score: int
    freshness_points: int
    completeness_points: int
    validity_points: int
    coherence_points: int
    reasons: tuple[str, ...]


def compute_data_quality_score(
    *,
    fresh_ratio: float,
    completeness_ratio: float,
    valid_ratio: float,
    coherence_ok: bool,
    unit_mismatch: bool = False,
    counter_resets: int = 0,
) -> DataQualityScore:
    """Score signal quality (25 points per pillar) with explicit penalty reasons."""
    for name, val in (
        ("fresh_ratio", fresh_ratio),
        ("completeness_ratio", completeness_ratio),
        ("valid_ratio", valid_ratio),
    ):
        if not isfinite(val) or not 0.0 <= val <= 1.0:
            raise ValueError(f"{name} must be within [0, 1]")
    reasons: list[str] = []
    fresh_pts = round(25.0 * fresh_ratio)
    comp_pts = round(25.0 * completeness_ratio)
    valid_pts = round(25.0 * valid_ratio)
    coh_pts = 25 if coherence_ok else 0

    if fresh_ratio < 0.9:
        reasons.append("stale_samples")
    if completeness_ratio < 0.95:
        reasons.append("missing_samples")
    if valid_ratio < 1.0:
        reasons.append("invalid_samples")
    if not coherence_ok:
        reasons.append("incoherent_balance")
    if unit_mismatch:
        valid_pts = 0
        reasons.append("unit_mismatch")
    if counter_resets > 0:
        coh_pts = max(0, coh_pts - min(10, counter_resets * 5))
        reasons.append("counter_reset_detected")

    total = max(0, min(100, fresh_pts + comp_pts + valid_pts + coh_pts))
    return DataQualityScore(total, fresh_pts, comp_pts, valid_pts, coh_pts, tuple(reasons))
