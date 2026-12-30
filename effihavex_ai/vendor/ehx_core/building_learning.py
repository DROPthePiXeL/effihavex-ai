"""Building Learning & Comfort Intelligence: thermal response, 1R1C vs 2R2C, profiles.

Pure Python stdlib only. Preserves 1R1C and experimental 2R2C thermal comparison
using historical MAE/RMSE validation. Never invents occupancy measurements.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from math import isfinite, sqrt
import statistics
from typing import Any, Sequence


class ComfortProfileMode(StrEnum):
    OCCUPIED = "occupied"
    UNOCCUPIED = "unoccupied"
    NIGHT = "night"
    AWAY = "away"
    HOLIDAY = "holiday"
    CUSTOM = "custom"


@dataclass(frozen=True, slots=True)
class ComfortProfile:
    """Configurable comfort envelope for a building or thermal zone."""

    mode: ComfortProfileMode = ComfortProfileMode.OCCUPIED
    min_temp_c: float = 20.0
    max_temp_c: float = 23.0
    min_humidity_pct: float = 35.0
    max_humidity_pct: float = 60.0
    max_co2_ppm: float = 1000.0
    schedule_hours: tuple[int, ...] = ()

    @classmethod
    def preset(cls, mode: ComfortProfileMode | str) -> ComfortProfile:
        resolved = ComfortProfileMode(mode)
        if resolved is ComfortProfileMode.OCCUPIED:
            return cls(resolved, 20.5, 23.5, 40.0, 60.0, 1000.0, tuple(range(7, 22)))
        if resolved is ComfortProfileMode.UNOCCUPIED:
            return cls(resolved, 18.0, 25.0, 30.0, 65.0, 1200.0)
        if resolved is ComfortProfileMode.NIGHT:
            return cls(resolved, 18.0, 21.0, 40.0, 60.0, 900.0, (22, 23, 0, 1, 2, 3, 4, 5, 6))
        if resolved is ComfortProfileMode.AWAY:
            return cls(resolved, 16.0, 27.0, 25.0, 70.0, 1500.0)
        if resolved is ComfortProfileMode.HOLIDAY:
            return cls(resolved, 14.0, 28.0, 25.0, 70.0, 1500.0)
        return cls(resolved, 19.5, 23.5, 35.0, 65.0, 1000.0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode.value,
            "min_temp_c": self.min_temp_c,
            "max_temp_c": self.max_temp_c,
            "min_humidity_pct": self.min_humidity_pct,
            "max_humidity_pct": self.max_humidity_pct,
            "max_co2_ppm": self.max_co2_ppm,
            "schedule_hours": list(self.schedule_hours),
        }


@dataclass(frozen=True, slots=True)
class ThermalObservation:
    """One synchronized building/zone thermal observation."""

    dt_hours: float
    indoor_temp_c: float
    next_indoor_temp_c: float
    outdoor_temp_c: float
    heating_kw: float = 0.0
    cooling_kw: float = 0.0
    solar_wm2: float | None = None
    humidity_pct: float | None = None
    co2_ppm: float | None = None
    ventilation_active: bool | None = None
    occupancy_observed: bool | None = None


def _fit_linear_rc(obs: Sequence[ThermalObservation]) -> tuple[float, float, float]:
    """Estimate heat loss UA (kW/K), effective thermal mass C (kWh/K), and solar gain coeff."""
    # Lightweight ridge-stabilized physical regression over ΔT_in = dt/C * (Q_net - UA*(T_in - T_out) + k_s*G)
    # Use cooling/heating steps with valid finite numbers.
    valid = [
        o for o in obs
        if o.dt_hours > 0 and isfinite(o.indoor_temp_c) and isfinite(o.next_indoor_temp_c) and isfinite(o.outdoor_temp_c)
    ]
    if len(valid) < 6:
        return 0.0, 0.0, 0.0

    # Passive heat-loss slope on low-heating steps: dT/dt ≈ - (UA/C) * (T_in - T_out)
    passive = [o for o in valid if (o.heating_kw + o.cooling_kw) <= 0.1 and (o.indoor_temp_c - o.outdoor_temp_c) > 2.0]
    if len(passive) >= 4:
        ratios = [
            -(o.next_indoor_temp_c - o.indoor_temp_c) / (o.dt_hours * (o.indoor_temp_c - o.outdoor_temp_c))
            for o in passive
        ]
        inv_tau = max(0.002, min(0.25, statistics.median(ratios)))
    else:
        inv_tau = 0.025  # conservative 40 h time constant fallback

    # Estimate thermal capacitance C from active heating/cooling steps.
    active = [o for o in valid if o.heating_kw > 0.3 or o.cooling_kw > 0.3]
    if len(active) >= 4:
        c_ests = []
        for o in active:
            q_net = o.heating_kw - o.cooling_kw
            dtemp = (o.next_indoor_temp_c - o.indoor_temp_c) / o.dt_hours
            denom = dtemp + inv_tau * (o.indoor_temp_c - o.outdoor_temp_c)
            if abs(denom) > 0.05 and (q_net / denom) > 0.5:
                c_ests.append(q_net / denom)
        cap_kwh_per_k = max(1.0, min(80.0, statistics.median(c_ests))) if c_ests else 10.0
    else:
        cap_kwh_per_k = 10.0

    ua_kw_per_k = round(max(0.02, min(2.5, inv_tau * cap_kwh_per_k)), 4)

    solar_obs = [o for o in valid if o.solar_wm2 is not None and o.solar_wm2 > 50.0]
    if len(solar_obs) >= 4:
        gains = []
        for o in solar_obs:
            q_net = o.heating_kw - o.cooling_kw
            residual_kw = cap_kwh_per_k * ((o.next_indoor_temp_c - o.indoor_temp_c) / o.dt_hours) + ua_kw_per_k * (o.indoor_temp_c - o.outdoor_temp_c) - q_net
            if residual_kw > 0:
                gains.append(residual_kw / (o.solar_wm2 or 1.0))
        solar_coeff = max(0.0, min(0.02, statistics.median(gains))) if gains else 0.0
    else:
        solar_coeff = 0.0

    return ua_kw_per_k, round(cap_kwh_per_k, 3), round(solar_coeff, 5)


def compare_1r1c_vs_2r2c_historical(
    observations: Sequence[ThermalObservation],
    *,
    min_improvement_ratio: float = 0.05,
) -> dict[str, Any]:
    """Chronologically validate 1R1C vs experimental 2R2C thermal models.

    Prefers the simpler 1R1C model unless 2R2C improves MAE by at least
    ``min_improvement_ratio`` without regressing RMSE.
    """
    valid = [
        o for o in observations
        if o.dt_hours > 0 and isfinite(o.indoor_temp_c) and isfinite(o.next_indoor_temp_c) and isfinite(o.outdoor_temp_c)
    ]
    if len(valid) < 12:
        return {
            "status": "insufficient_history",
            "selected_model": "1R1C",
            "reason": "Need at least 12 chronological observations to compare 1R1C and 2R2C.",
            "sample_count": len(valid),
        }

    split = max(6, int(len(valid) * 0.65))
    train = valid[:split]
    test = valid[split:]
    ua, cap, solar_k = _fit_linear_rc(train)

    # 1R1C one-step predictions on holdout window
    err_1r1c: list[float] = []
    for o in test:
        q_net = o.heating_kw - o.cooling_kw + (solar_k * (o.solar_wm2 or 0.0))
        dtemp = (o.dt_hours / max(cap, 0.5)) * (q_net - ua * (o.indoor_temp_c - o.outdoor_temp_c))
        pred = o.indoor_temp_c + dtemp
        err_1r1c.append(pred - o.next_indoor_temp_c)

    # Experimental 2R2C simulation (air node + thermal envelope mass node initialized to train mean)
    t_mass = statistics.fmean(o.indoor_temp_c for o in train)
    c_air = max(0.3, cap * 0.25)
    c_mass = max(1.0, cap * 0.75)
    r_am = max(0.5, 1.0 / max(ua * 2.5, 0.05))
    err_2r2c: list[float] = []
    for o in test:
        q_net = o.heating_kw - o.cooling_kw + (solar_k * (o.solar_wm2 or 0.0))
        d_air = (o.dt_hours / c_air) * (q_net - ua * (o.indoor_temp_c - o.outdoor_temp_c) - (o.indoor_temp_c - t_mass) / r_am)
        d_mass = (o.dt_hours / c_mass) * ((o.indoor_temp_c - t_mass) / r_am)
        pred_air = o.indoor_temp_c + d_air
        t_mass += d_mass
        err_2r2c.append(pred_air - o.next_indoor_temp_c)

    mae_1 = statistics.fmean(abs(e) for e in err_1r1c)
    rmse_1 = sqrt(statistics.fmean(e * e for e in err_1r1c))
    mae_2 = statistics.fmean(abs(e) for e in err_2r2c)
    rmse_2 = sqrt(statistics.fmean(e * e for e in err_2r2c))

    improvement = (mae_1 - mae_2) / mae_1 if mae_1 > 1e-6 else 0.0
    select_2r2c = improvement >= min_improvement_ratio and rmse_2 <= rmse_1 * 1.02

    return {
        "status": "validated",
        "selected_model": "2R2C_experimental" if select_2r2c else "1R1C",
        "mae_improvement_ratio": round(improvement, 4),
        "models": {
            "1R1C": {"mae_c": round(mae_1, 4), "rmse_c": round(rmse_1, 4), "ua_kw_per_k": ua, "cap_kwh_per_k": cap},
            "2R2C_experimental": {"mae_c": round(mae_2, 4), "rmse_c": round(rmse_2, 4), "c_air": round(c_air, 3), "c_mass": round(c_mass, 3)},
        },
        "train_samples": len(train),
        "test_samples": len(test),
        "reason": (
            f"2R2C reduced MAE by {improvement * 100:.1f}% without RMSE regression."
            if select_2r2c
            else f"Keeping simpler 1R1C (2R2C MAE gain {improvement * 100:.1f}% < {min_improvement_ratio * 100:.0f}% threshold)."
        ),
    }


def learn_building_thermal_behavior(
    observations: Sequence[ThermalObservation],
    *,
    zone_id: str = "whole_building",
) -> dict[str, Any]:
    """Learn zone/building heating & cooling response, inertia, recovery, IAQ & humidity."""
    valid = [
        o for o in observations
        if o.dt_hours > 0 and isfinite(o.indoor_temp_c) and isfinite(o.next_indoor_temp_c) and isfinite(o.outdoor_temp_c)
    ]
    if len(valid) < 6:
        return {
            "zone_id": zone_id,
            "status": "insufficient_history",
            "sample_count": len(valid),
            "occupancy_inferred": False,
            "missing_data": ["Need at least 6 synchronized indoor/outdoor thermal samples."],
        }

    ua, cap, solar_k = _fit_linear_rc(valid)
    tau_hours = round(cap / ua, 1) if ua > 0 else None

    heat_rates = [(o.next_indoor_temp_c - o.indoor_temp_c) / o.dt_hours for o in valid if o.heating_kw > 0.3]
    cool_rates = [(o.indoor_temp_c - o.next_indoor_temp_c) / o.dt_hours for o in valid if o.cooling_kw > 0.3]
    heating_rate = statistics.fmean(heat_rates) if heat_rates else None
    cooling_rate = statistics.fmean(cool_rates) if cool_rates else None
    recovery_1c_min = round((1.0 / heating_rate) * 60.0, 1) if (heating_rate and heating_rate > 0.05) else None

    # Ventilation / IAQ impact (only when observed)
    co2_vent_on = [o.co2_ppm for o in valid if o.ventilation_active is True and o.co2_ppm is not None]
    co2_vent_off = [o.co2_ppm for o in valid if o.ventilation_active is False and o.co2_ppm is not None]
    rh_vals = [o.humidity_pct for o in valid if o.humidity_pct is not None]
    occ_vals = [o.occupancy_observed for o in valid if o.occupancy_observed is not None]

    model_cmp = compare_1r1c_vs_2r2c_historical(valid)

    return {
        "zone_id": zone_id,
        "status": "ready" if len(valid) >= 24 else "estimated",
        "sample_count": len(valid),
        "heat_loss_ua_kw_per_k": ua,
        "thermal_mass_kwh_per_k": cap,
        "thermal_time_constant_h": tau_hours,
        "heating_response_c_per_h": round(heating_rate, 3) if heating_rate is not None else None,
        "cooling_response_c_per_h": round(cooling_rate, 3) if cooling_rate is not None else None,
        "recovery_time_1c_min": recovery_1c_min,
        "solar_gain_kw_per_wm2": solar_k,
        "humidity_mean_pct": round(statistics.fmean(rh_vals), 1) if rh_vals else None,
        "ventilation_co2_delta_ppm": (
            round(statistics.fmean(co2_vent_off) - statistics.fmean(co2_vent_on), 1)
            if (co2_vent_on and co2_vent_off)
            else None
        ),
        "occupancy_status": (
            "measured" if occ_vals else "unavailable_never_invented"
        ),
        "model_comparison": model_cmp,
    }


def evaluate_profiled_comfort(
    rooms: Sequence[dict[str, Any]],
    profile: ComfortProfile,
) -> dict[str, Any]:
    """Evaluate rooms against an active comfort profile without inventing occupancy."""
    results: list[dict[str, Any]] = []
    issues: list[str] = []
    recs: list[dict[str, Any]] = []

    for r in rooms:
        rid = str(r.get("room_id", "unknown"))
        name = str(r.get("name", rid))
        temp = r.get("temp_c")
        rh = r.get("humidity_pct")
        co2 = r.get("co2_ppm")
        occ = r.get("occupied")
        room_issues: list[str] = []

        if temp is not None:
            if temp < profile.min_temp_c:
                room_issues.append("too_cold")
                recs.append({"room_id": rid, "domain": "heating", "action": "raise_setpoint", "reason": f"{temp:.1f} °C < {profile.min_temp_c:.1f} °C ({profile.mode.value})"})
            elif temp > profile.max_temp_c:
                room_issues.append("too_warm")
                recs.append({"room_id": rid, "domain": "cooling", "action": "reduce_heating_or_cool", "reason": f"{temp:.1f} °C > {profile.max_temp_c:.1f} °C ({profile.mode.value})"})
        if rh is not None:
            if rh < profile.min_humidity_pct:
                room_issues.append("too_dry")
            elif rh > profile.max_humidity_pct:
                room_issues.append("too_humid")
        if co2 is not None and co2 > profile.max_co2_ppm:
            room_issues.append("high_co2")
            recs.append({"room_id": rid, "domain": "ventilation", "action": "boost_ventilation", "reason": f"{co2:.0f} ppm > {profile.max_co2_ppm:.0f} ppm"})

        issues.extend(f"{name}: {code}" for code in room_issues)
        results.append({
            "room_id": rid,
            "name": name,
            "temp_c": temp,
            "humidity_pct": rh,
            "co2_ppm": co2,
            "occupancy_indicator": "measured" if isinstance(occ, bool) else "unavailable",
            "occupied": occ if isinstance(occ, bool) else None,
            "status": "issue" if room_issues else ("ok" if any(v is not None for v in (temp, rh, co2)) else "no_data"),
            "issues": room_issues,
        })

    return {
        "profile": profile.to_dict(),
        "rooms": results,
        "issue_count": len(issues),
        "issues": issues,
        "recommendations": recs,
    }


def learn_cross_domain_relationships(
    series_by_domain: dict[str, Sequence[float]],
    *,
    min_samples: int = 24,
    max_lag: int = 4,
) -> dict[str, Any]:
    """Compute bounded lagged correlations across building domains (never promotes to control)."""
    domains = sorted(series_by_domain.keys())
    discovered: list[dict[str, Any]] = []
    insufficient: list[str] = []

    for d in domains:
        if len(series_by_domain[d]) < min_samples:
            insufficient.append(d)

    def pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
        n = min(len(xs), len(ys))
        if n < min_samples:
            return None
        mx = statistics.fmean(xs[:n])
        my = statistics.fmean(ys[:n])
        num = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
        dx = sqrt(sum((xs[i] - mx) ** 2 for i in range(n)))
        dy = sqrt(sum((ys[i] - my) ** 2 for i in range(n)))
        if dx <= 1e-12 or dy <= 1e-12:
            return None
        return num / (dx * dy)

    for i, a in enumerate(domains):
        sa = [float(x) for x in series_by_domain[a]]
        if len(sa) < min_samples:
            continue
        for b in domains[i + 1:]:
            sb = [float(x) for x in series_by_domain[b]]
            if len(sb) < min_samples:
                continue
            best_r = None
            best_lag = 0
            best_n = 0
            for lag in range(-max_lag, max_lag + 1):
                if lag >= 0:
                    xs, ys = sa[: len(sa) - lag] if lag else sa, sb[lag:]
                else:
                    k = -lag
                    xs, ys = sa[k:], sb[: len(sb) - k]
                r = pearson(xs, ys)
                if r is not None and (best_r is None or abs(r) > abs(best_r)):
                    best_r = r
                    best_lag = lag
                    best_n = min(len(xs), len(ys))
            if best_r is not None and abs(best_r) >= 0.25:
                # Approximate Fisher 95% margin proxy without claiming causality
                se = round(1.96 / sqrt(max(4, best_n - 3)), 3)
                discovered.append({
                    "source_domain": a,
                    "target_domain": b,
                    "correlation_r": round(best_r, 3),
                    "lag_steps": best_lag,
                    "sample_count": best_n,
                    "uncertainty_margin": se,
                    "operating_range": {
                        a: [round(min(sa), 2), round(max(sa), 2)],
                        b: [round(min(sb), 2), round(max(sb), 2)],
                    },
                    "provenance": "statistically_observed",
                    "causal_verified": False,
                    "autonomous_control_promotion_allowed": False,
                })

    return {
        "schema_version": 1,
        "relationships": discovered,
        "insufficient_domains": insufficient,
        "causal_claim_allowed": False,
        "autonomous_control_promotion_allowed": False,
        "note": "Observed correlations carry uncertainty and are never promoted to safety-critical control.",
    }

