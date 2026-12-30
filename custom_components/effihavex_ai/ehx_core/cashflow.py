"""Versioned Financial & Cash-Flow Engine (P09 — REQ-FIN-01) — pure Python stdlib only.

Supports CapEx, OpEx, maintenance, scheduled replacements, degradation,
energy-price escalation, discount rate, residual value, simple & discounted
payback, NPV, IRR (with Descartes sign-change root diagnostics), sensitivity
tornado, and deterministic-seed Monte Carlo (labeled modeled_simulation).

Refuses to annualize short (<90 day) runs without an explicit seasonal model.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
import random
from typing import Any, Sequence


@dataclass(frozen=True, slots=True)
class CashFlowSpec:
    initial_capex: float
    horizon_years: int
    annual_gross_savings: float
    discount_rate: float = 0.05
    annual_opex: float = 0.0
    annual_maintenance: float = 0.0
    degradation_rate: float = 0.0
    escalation_rate: float = 0.0
    replacements: tuple[tuple[int, float], ...] = ()  # (year, cost)
    residual_value: float = 0.0
    currency: str = "EUR"
    custom_cashflows: tuple[float, ...] | None = None


def build_cashflow_series(spec: CashFlowSpec) -> list[float]:
    if spec.custom_cashflows is not None:
        return [float(x) for x in spec.custom_cashflows]
    flows: list[float] = [-abs(float(spec.initial_capex))]
    repl_map: dict[int, float] = {}
    for yr, cost in spec.replacements:
        repl_map[int(yr)] = repl_map.get(int(yr), 0.0) + float(cost)
    for t in range(1, spec.horizon_years + 1):
        sav = spec.annual_gross_savings * ((1.0 + spec.escalation_rate) ** (t - 1)) * ((1.0 - spec.degradation_rate) ** (t - 1))
        out = spec.annual_opex + spec.annual_maintenance + repl_map.get(t, 0.0)
        res = spec.residual_value if t == spec.horizon_years else 0.0
        flows.append(sav - out + res)
    return flows


def _npv(flows: Sequence[float], rate: float) -> float:
    return sum(cf / ((1.0 + rate) ** t) for t, cf in enumerate(flows))


def _count_sign_changes(flows: Sequence[float]) -> int:
    nz = [cf for cf in flows if abs(cf) > 1e-12]
    changes = 0
    for i in range(1, len(nz)):
        if (nz[i - 1] > 0) != (nz[i] > 0):
            changes += 1
    return changes


def _solve_irr(flows: Sequence[float]) -> tuple[float | None, str]:
    changes = _count_sign_changes(flows)
    if changes == 0:
        return None, "undefined_no_sign_change"
    if changes > 1:
        return None, "multiple_sign_changes"
    # Conventional single-sign-change cash flow: bracketed bisection over [-0.95, 5.0].
    lo, hi = -0.95, 5.0
    f_lo = _npv(flows, lo)
    f_hi = _npv(flows, hi)
    if f_lo * f_hi > 0:
        return None, "no_root_in_bounds"
    for _ in range(120):
        mid = (lo + hi) * 0.5
        f_mid = _npv(flows, mid)
        if abs(f_mid) < 1e-9 or (hi - lo) < 1e-14:
            return mid, "unique"
        if f_lo * f_mid <= 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) * 0.5, "unique"


def evaluate_cashflow(spec: CashFlowSpec) -> dict[str, Any]:
    flows = build_cashflow_series(spec)
    npv_val = _npv(flows, spec.discount_rate)
    irr_val, irr_status = _solve_irr(flows)

    # Simple payback (linear interpolation inside crossover year)
    cum = flows[0]
    simple_pb: float | None = None
    for t in range(1, len(flows)):
        prev = cum
        cum += flows[t]
        if prev < 0 <= cum and flows[t] > 0:
            simple_pb = (t - 1) + (-prev / flows[t])
            break

    # Discounted payback (linear interpolation inside crossover year)
    dcum = flows[0]
    disc_pb: float | None = None
    for t in range(1, len(flows)):
        prev = dcum
        dcf = flows[t] / ((1.0 + spec.discount_rate) ** t)
        dcum += dcf
        if prev < 0 <= dcum and dcf > 0:
            disc_pb = (t - 1) + (-prev / dcf)
            break

    cum_series: list[float] = []
    dcum_series: list[float] = []
    c_run = 0.0
    d_run = 0.0
    simple_whole = discounted_whole = None
    for t, cf in enumerate(flows):
        c_run += cf
        d_run += cf / ((1.0 + spec.discount_rate) ** t)
        if c_run >= 0 and simple_whole is None:
            simple_whole = t
        if d_run >= 0 and discounted_whole is None:
            discounted_whole = t
        cum_series.append(round(c_run, 2))
        dcum_series.append(round(d_run, 2))

    # Tornado sensitivity (+/-15% on savings, CapEx, discount rate +/-2pp)
    tornado = []
    base_npv = npv_val
    for label, lo_spec, hi_spec in [
        ("annual_savings_15pct", replace(spec, annual_gross_savings=spec.annual_gross_savings * 0.85),
         replace(spec, annual_gross_savings=spec.annual_gross_savings * 1.15)),
        ("capex_15pct", replace(spec, initial_capex=spec.initial_capex * 1.15),
         replace(spec, initial_capex=spec.initial_capex * 0.85)),
        ("discount_rate_2pp", replace(spec, discount_rate=spec.discount_rate + 0.02),
         replace(spec, discount_rate=max(0.0, spec.discount_rate - 0.02))),
    ]:
        tornado.append({
            "parameter": label,
            "low_delta_npv": round(_npv(build_cashflow_series(lo_spec), lo_spec.discount_rate) - base_npv, 2),
            "high_delta_npv": round(_npv(build_cashflow_series(hi_spec), hi_spec.discount_rate) - base_npv, 2),
        })

    return {
        "currency": spec.currency,
        "initial_capex": round(spec.initial_capex, 2),
        "horizon_years": spec.horizon_years,
        "discount_rate": spec.discount_rate,
        "npv": round(npv_val, 2),
        "npv_unrounded": npv_val,
        "irr_unrounded": irr_val,
        "simple_payback_whole_year": simple_whole,
        "discounted_payback_whole_year": discounted_whole,
        "irr": round(irr_val, 6) if irr_val is not None else None,
        "irr_pct": round(irr_val * 100.0, 2) if irr_val is not None else None,
        "irr_status": irr_status,
        "simple_payback_years": round(simple_pb, 2) if simple_pb is not None else None,
        "discounted_payback_years": round(disc_pb, 2) if disc_pb is not None else None,
        "payback_status": "achieved" if disc_pb is not None else "not_achieved",
        "cashflows": [round(x, 2) for x in flows],
        "cumulative_cashflow": cum_series,
        "cumulative_discounted_cashflow": dcum_series,
        "tornado": tornado,
        "provenance": "calculated",
    }


def monte_carlo_npv(spec: CashFlowSpec, *, iterations: int = 250, seed: int = 42, savings_sigma_pct: float = 0.12) -> dict[str, Any]:
    """Deterministic-seed Monte Carlo NPV distribution (modeled simulation)."""
    rng = random.Random(seed)
    samples: list[float] = []
    for _ in range(max(10, min(2000, iterations))):
        mult = max(0.2, rng.gauss(1.0, savings_sigma_pct))
        s = replace(spec, annual_gross_savings=spec.annual_gross_savings * mult)
        samples.append(_npv(build_cashflow_series(s), s.discount_rate))
    samples.sort()
    n = len(samples)
    return {
        "iterations": n,
        "seed": seed,
        "p10_npv": round(samples[int(n * 0.10)], 2),
        "p50_npv": round(samples[n // 2], 2),
        "p90_npv": round(samples[min(n - 1, int(n * 0.90))], 2),
        "positive_probability": round(sum(1 for x in samples if x > 0) / n, 3),
        "provenance": "simulated",
    }


def guard_annualization(days_observed: int, *, has_seasonal_model: bool = False) -> dict[str, Any]:
    """Refuse to extrapolate short (<90-day) winter runs without a seasonal model."""
    if days_observed < 90 and not has_seasonal_model:
        return {
            "annualization_allowed": False,
            "reason": "short_observation_window_without_seasonal_model",
            "days_observed": days_observed,
        }
    return {"annualization_allowed": True, "days_observed": days_observed}
