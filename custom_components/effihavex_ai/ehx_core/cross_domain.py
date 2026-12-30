"""Pure stdlib cross-domain building optimization slices & explainable recommendations.

Evaluates hard safety/comfort constraints BEFORE normalized weighted objectives.
Never claims savings without an explicit baseline. Physical actuation remains disabled.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from .multi_utility import (
    BuildingObjectives,
    HardBuildingConstraints,
    RecommendationStatus,
    UnifiedRecommendation,
)


@dataclass(frozen=True, slots=True)
class CandidateObjectiveMetrics:
    cost_pln: float
    comfort_deviation_c_h: float = 0.0
    equipment_cycles: float = 0.0
    water_m3: float = 0.0
    renewable_share: float = 0.0  # 0..1
    indoor_temp_c: float | None = None
    co2_ppm: float | None = None
    humidity_pct: float | None = None
    battery_soc_pct: float | None = None


def normalize_and_score_objectives(
    metrics: CandidateObjectiveMetrics,
    objectives: BuildingObjectives,
    *,
    cost_ref_pln: float = 20.0,
    comfort_ref_c_h: float = 4.0,
    cycle_ref: float = 10.0,
    water_ref_m3: float = 1.0,
) -> dict[str, Any]:
    """Normalize incomparable physical units onto [0, 1] and enforce hard constraints first."""
    hc: HardBuildingConstraints = objectives.hard_constraints
    violations: list[str] = []
    if metrics.indoor_temp_c is not None:
        if metrics.indoor_temp_c < hc.min_indoor_temp_c:
            violations.append("below_min_indoor_temp")
        if metrics.indoor_temp_c > hc.max_indoor_temp_c:
            violations.append("above_max_indoor_temp")
    if metrics.humidity_pct is not None and metrics.humidity_pct > hc.max_humidity_pct:
        violations.append("above_max_humidity")
    if metrics.battery_soc_pct is not None and metrics.battery_soc_pct < hc.min_battery_reserve_pct:
        violations.append("below_min_battery_reserve")

    weights = objectives.normalized_weights()
    # Convert every metric to a dimensionless score in [0, 1] where HIGHER is better.
    scores = {
        "cost": max(0.0, min(1.0, 1.0 - metrics.cost_pln / max(0.01, cost_ref_pln))),
        "comfort": max(0.0, min(1.0, 1.0 - metrics.comfort_deviation_c_h / max(0.01, comfort_ref_c_h))),
        "equipment": max(0.0, min(1.0, 1.0 - metrics.equipment_cycles / max(1.0, cycle_ref))),
        "water": max(0.0, min(1.0, 1.0 - metrics.water_m3 / max(0.01, water_ref_m3))),
        "pv": max(0.0, min(1.0, metrics.renewable_share)),
        "env": max(0.0, min(1.0, 0.5 * metrics.renewable_share + 0.5 * (1.0 - metrics.water_m3 / max(0.01, water_ref_m3)))),
    }
    weighted_score = sum(weights.get(k, 0.0) * scores.get(k, 0.0) for k in weights)
    return {
        "feasible": len(violations) == 0,
        "hard_violations": violations,
        "normalized_scores": {k: round(v, 4) for k, v in scores.items()},
        "weights": weights,
        "composite_score": round(weighted_score, 4) if not violations else 0.0,
    }


def build_explainable_recommendation(
    *,
    rec_id: str,
    now: datetime,
    domain: str,
    affected_devices: tuple[str, ...],
    affected_rooms: tuple[str, ...],
    observation_pl: str,
    observation_en: str,
    proposed_change_pl: str,
    proposed_change_en: str,
    reason_pl: str,
    reason_en: str,
    expected_benefit: str | None = None,
    potential_disadvantage: str | None = None,
    constraints_applied: tuple[str, ...] = ("non_actuating_build",),
    alternatives_rejected: tuple[str, ...] = (),
    do_nothing_outcome: str = "Keep current schedule without change.",
    data_quality_score: int = 80,
) -> dict[str, Any]:
    """Build homeowner summary + expandable engineering explanation (advisory only)."""
    base = UnifiedRecommendation(
        rec_id=rec_id,
        created_at=now,
        expires_at=now + timedelta(hours=6),
        domain=domain,
        affected_devices=affected_devices,
        affected_rooms=affected_rooms,
        observation_pl=observation_pl,
        observation_en=observation_en,
        proposed_change_pl=proposed_change_pl,
        proposed_change_en=proposed_change_en,
        reason_pl=reason_pl,
        reason_en=reason_en,
        expected_benefit=expected_benefit,
        potential_disadvantage=potential_disadvantage,
        data_quality_score=data_quality_score,
        constraints_applied=constraints_applied,
        approval_required=True,
        status=RecommendationStatus.PROPOSED,
    ).to_dict()
    base["engineering_details"] = {
        "alternatives_rejected": list(alternatives_rejected),
        "do_nothing_outcome": do_nothing_outcome,
        "baseline_required_for_savings": True,
        "savings_kind": "estimated_not_verified",
    }
    return base


def evaluate_heating_electricity_shift(
    *,
    now: datetime,
    current_price_pln: float | None,
    upcoming_low_price_pln: float | None,
    indoor_temp_c: float | None,
    max_temp_c: float = 24.0,
    min_spread_pln: float = 0.25,
) -> dict[str, Any] | None:
    """Slice 1: Pre-heating / shift recommendation respecting thermal comfort bounds."""
    if None in (current_price_pln, upcoming_low_price_pln, indoor_temp_c):
        return None
    assert current_price_pln is not None and upcoming_low_price_pln is not None and indoor_temp_c is not None
    spread = current_price_pln - upcoming_low_price_pln
    if spread < min_spread_pln or indoor_temp_c >= max_temp_c - 0.5:
        return None
    return build_explainable_recommendation(
        rec_id="xd_heat_price_shift",
        now=now,
        domain="thermal_electricity",
        affected_devices=("heating_system",),
        affected_rooms=(),
        observation_pl=f"Różnica ceny prądu wynosi {spread:.2f} PLN/kWh.",
        observation_en=f"Electricity price spread is {spread:.2f} PLN/kWh.",
        proposed_change_pl="Rozważ przesunięcie dogrzewania na tańsze okno cenowe.",
        proposed_change_en="Consider shifting heating boost into the lower-price window.",
        reason_pl="Bezwładność cieplna budynku pozwala na przesunięcie obciążenia bez utraty komfortu.",
        reason_en="Building thermal inertia allows load shifting without sacrificing comfort.",
        expected_benefit=f"Estimated ~{spread:.2f} PLN/kWh lower energy cost vs immediate heating.",
        potential_disadvantage="Minor indoor temperature fluctuation within comfort limits.",
        constraints_applied=("non_actuating_build", "comfort_band_guard"),
        alternatives_rejected=("immediate_heating_higher_tariff", "deep_setback_comfort_violation"),
    )


def evaluate_heating_ventilation_balance(
    *,
    now: datetime,
    co2_ppm: float | None,
    humidity_pct: float | None,
    outdoor_temp_c: float | None,
    max_co2_ppm: float = 1000.0,
    max_humidity_pct: float = 65.0,
) -> dict[str, Any] | None:
    """Slice 2: Balance ventilation heat loss against safe air quality (never lowers below safe CO2/RH)."""
    if co2_ppm is None and humidity_pct is None:
        return None
    high_co2 = co2_ppm is not None and co2_ppm > max_co2_ppm
    high_rh = humidity_pct is not None and humidity_pct > max_humidity_pct
    if high_co2 or high_rh:
        return build_explainable_recommendation(
            rec_id="xd_vent_air_quality",
            now=now,
            domain="ventilation_comfort",
            affected_devices=("ventilation",),
            affected_rooms=(),
            observation_pl="Wykryto pogorszenie jakości powietrza (CO₂ lub wilgotność powyżej limitu).",
            observation_en="Indoor air quality exceeded safe CO₂ or humidity limits.",
            proposed_change_pl="Nie obniżaj wentylacji dla oszczędności ciepła — rozważ chwilowe zwiększenie wymiany powietrza.",
            proposed_change_en="Do not reduce ventilation to save heat — consider boosting air exchange.",
            reason_pl="Ograniczenia jakości powietrza i wilgotności mają pierwszeństwo przed kosztem ogrzewania.",
            reason_en="Air quality and humidity safety limits override heating cost savings.",
            constraints_applied=("non_actuating_build", "hard_air_quality_floor"),
            alternatives_rejected=("reduce_ventilation_for_heat_saving",),
        )
    if outdoor_temp_c is not None and outdoor_temp_c < 0.0:
        return None
    return None


def evaluate_pv_dhw_coupling(
    *,
    now: datetime,
    pv_surplus_kw: float | None,
    dhw_temp_c: float | None,
    max_dhw_temp_c: float = 60.0,
    min_surplus_kw: float = 1.0,
) -> dict[str, Any] | None:
    """Slice 3: PV surplus -> Domestic Hot Water tank suggestion."""
    if pv_surplus_kw is None or dhw_temp_c is None:
        return None
    if pv_surplus_kw < min_surplus_kw or dhw_temp_c >= max_dhw_temp_c - 2.0:
        return None
    return build_explainable_recommendation(
        rec_id="xd_pv_dhw_surplus",
        now=now,
        domain="pv_dhw",
        affected_devices=("dhw_tank", "pv_inverter"),
        affected_rooms=(),
        observation_pl=f"Nadwyżka PV wynosi {pv_surplus_kw:.2f} kW przy temp. CWU {dhw_temp_c:.1f} °C.",
        observation_en=f"PV surplus is {pv_surplus_kw:.2f} kW while DHW tank is {dhw_temp_c:.1f} °C.",
        proposed_change_pl="Rozważ wykorzystanie nadwyżki PV do podgrzania zasobnika CWU.",
        proposed_change_en="Consider using PV surplus to pre-heat the DHW tank.",
        reason_pl="Zmagazynowanie energii cieplnej w CWU zwiększa autokonsumpcję.",
        reason_en="Storing surplus energy in DHW improves self-consumption.",
        constraints_applied=("non_actuating_build", "max_dhw_temp_limit"),
    )


def evaluate_occupancy_lighting(
    *,
    now: datetime,
    unnecessary_lights: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Slice 4: Lighting waste while acknowledging occupancy sensor uncertainty."""
    if not unnecessary_lights:
        return None
    names = ", ".join(str(x.get("name") or x.get("device_id")) for x in unnecessary_lights[:3])
    return build_explainable_recommendation(
        rec_id="xd_lighting_waste",
        now=now,
        domain="lighting_occupancy",
        affected_devices=tuple(str(x.get("device_id", "")) for x in unnecessary_lights[:5]),
        affected_rooms=(),
        observation_pl=f"Wykryto aktywne oświetlenie w nieobsadzonym lub jasnym pomieszczeniu ({names}).",
        observation_en=f"Active lighting detected in unoccupied or bright space ({names}).",
        proposed_change_pl="Zweryfikuj i wyłącz zbędne oświetlenie (z uwzględnieniem niepewności czujnika obecności).",
        proposed_change_en="Review and switch off unnecessary lights (accounting for sensor uncertainty).",
        reason_pl="Oszczędność energii bez konieczności posiadania pomiaru mocy lampy.",
        reason_en="Saves electricity even without per-light power telemetry.",
        constraints_applied=("non_actuating_build", "occupancy_uncertainty_notice"),
    )


def evaluate_water_dhw_energy(
    *,
    dhw_volume_m3: float | None,
    cold_water_temp_c: float = 10.0,
    hot_water_temp_c: float = 50.0,
    water_price_pln_per_m3: float = 12.0,
    heat_price_pln_per_kwh: float = 0.45,
) -> dict[str, Any]:
    """Slice 5: Couple hot water volume with thermal heating energy (1.163 kWh / m³ / K)."""
    if dhw_volume_m3 is None or dhw_volume_m3 < 0:
        return {"status": "unavailable", "thermal_kwh": None, "combined_cost_pln": None}
    delta_t = max(0.0, hot_water_temp_c - cold_water_temp_c)
    thermal_kwh = round(dhw_volume_m3 * delta_t * 1.163, 2)
    water_cost = dhw_volume_m3 * water_price_pln_per_m3
    heat_cost = thermal_kwh * heat_price_pln_per_kwh
    return {
        "status": "estimated",
        "dhw_volume_m3": round(dhw_volume_m3, 3),
        "thermal_kwh": thermal_kwh,
        "water_cost_pln": round(water_cost, 2),
        "heat_cost_pln": round(heat_cost, 2),
        "combined_cost_pln": round(water_cost + heat_cost, 2),
    }


def evaluate_equipment_lifetime_guard(
    *,
    expected_saving_pln: float,
    wear_cost_pln: float,
    starts_per_hour: float = 0.0,
    max_starts_per_hour: float = 4.0,
) -> dict[str, Any]:
    """Slice 6: Block recommendations causing excessive cycling or wear > savings."""
    if starts_per_hour > max_starts_per_hour:
        return {"allowed": False, "reason": "excessive_cycling_rate"}
    if wear_cost_pln >= expected_saving_pln:
        return {"allowed": False, "reason": "wear_exceeds_or_equals_savings"}
    return {"allowed": True, "net_benefit_pln": round(expected_saving_pln - wear_cost_pln, 4)}
