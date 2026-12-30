"""Multi-Resource Intelligence Engines (P05) — pure Python stdlib only.

Covers arbitrary installations without assuming PV, battery, EV, heat pump,
or any national currency/tariff:
- Thermal & HVAC (Q = m_dot * c_p * dT, valid-only COP, weather curve, cycling)
- Water (fresh/hot/wastewater/rainwater balance, leak hypothesis)
- Gas & Fuels (configurable calorific value, tank depletion, combustion safety note)
- EV Charging (departure deadline, 3-phase fuse limit, V2G HW-qualification lock)
- Building Envelope (U-value, infiltration ACH, heat loss breakdown)
- Lighting (daylight harvesting, circadian color temp)
- Universal Tariffs (currency-agnostic contract comparison & safe formulas)
- User-defined custom resource domains
"""

from __future__ import annotations

import ast
from decimal import Decimal
import operator
from typing import Any, Sequence

from .topology import compute_cop, multi_resource_balance, thermal_power_kw

_SAFE_OPS: dict[type[ast.AST], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def eval_safe_tariff_formula(formula: str, variables: dict[str, float]) -> float:
    """Safely evaluate basic arithmetic tariff formulas (no eval/exec/attributes)."""
    tree = ast.parse(formula, mode="eval")

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.Name) and node.id in variables:
            return float(variables[node.id])
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
            return float(_SAFE_OPS[type(node.op)](_eval(node.left), _eval(node.right)))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
            return float(_SAFE_OPS[type(node.op)](_eval(node.operand)))
        raise ValueError(f"unsupported expression in tariff formula: {ast.dump(node)}")

    return round(_eval(tree), 6)


def analyze_hvac_thermal(
    *,
    mass_flow_kg_s: float,
    supply_temp_c: float,
    return_temp_c: float,
    electrical_input_kw: float | None,
    outdoor_temp_c: float,
    specific_heat_kj_kg_k: float = 4.186,
    heating_curve_slope: float = 0.45,
    cycles_today: int = 0,
    max_cycles_per_day: int = 24,
) -> dict[str, Any]:
    delta_t = supply_temp_c - return_temp_c
    q_th = thermal_power_kw(mass_flow_kg_s, specific_heat_kj_kg_k, delta_t)
    cop = compute_cop(q_th, electrical_input_kw)
    curve_target_c = round(20.0 + heating_curve_slope * max(0.0, 20.0 - outdoor_temp_c) * 1.1, 1)
    return {
        "thermal_output_kw": str(q_th),
        "electrical_input_kw": electrical_input_kw,
        "cop": str(cop) if cop is not None else None,
        "delta_t_k": round(delta_t, 2),
        "heating_curve_target_supply_c": curve_target_c,
        "cycling_status": "warning_high" if cycles_today > max_cycles_per_day else "normal",
        "separated_thermal_vs_electrical": True,
    }


def analyze_water_network(
    *,
    mains_in_l: float,
    hot_water_l: float,
    cold_water_l: float,
    rainwater_l: float = 0.0,
    wastewater_l: float | None = None,
    night_flow_l_per_min: float = 0.0,
) -> dict[str, Any]:
    out_total = hot_water_l + cold_water_l
    bal = multi_resource_balance(
        domain="potable_water",
        inputs=mains_in_l + rainwater_l,
        outputs=out_total,
        tolerance_abs=Decimal("0.5"),
    )
    return {
        "balance": bal,
        "wastewater_l": wastewater_l,
        "leak_hypothesis": night_flow_l_per_min >= 0.3,
        "potable_isolated_from_heating": True,
    }


def analyze_fuel_system(
    *,
    fuel_type: str,
    consumed_units: float,
    unit: str,
    calorific_kwh_per_unit: float | None,
    price_per_kwh: float | None,
    currency: str,
    tank_level_units: float | None = None,
    daily_avg_units: float | None = None,
    boiler_efficiency: float | None = None,
) -> dict[str, Any]:
    energy_kwh = (
        round(consumed_units * calorific_kwh_per_unit, 3)
        if (calorific_kwh_per_unit is not None and calorific_kwh_per_unit > 0)
        else None
    )
    useful_heat_kwh = (
        round(energy_kwh * boiler_efficiency, 3)
        if (energy_kwh is not None and boiler_efficiency is not None and 0 < boiler_efficiency <= 1.1)
        else None
    )
    cost = (
        round(energy_kwh * price_per_kwh, 2)
        if (energy_kwh is not None and price_per_kwh is not None and price_per_kwh >= 0)
        else None
    )
    days_remaining = (
        round(tank_level_units / daily_avg_units, 1)
        if (tank_level_units is not None and daily_avg_units is not None and daily_avg_units > 0)
        else None
    )
    return {
        "fuel_type": fuel_type,
        "consumed_units": consumed_units,
        "unit": unit,
        "calorific_kwh_per_unit": calorific_kwh_per_unit,
        "energy_kwh": energy_kwh,
        "useful_heat_kwh": useful_heat_kwh,
        "cost": cost,
        "currency": currency,
        "days_remaining_estimate": days_remaining,
        "combustion_safety_note": "EffiHavex never bypasses physical burner, flue, or leak safety interlocks.",
    }


def plan_ev_charging(
    *,
    battery_kwh: float,
    current_soc_pct: float,
    target_soc_pct: float,
    max_charger_kw: float,
    grid_fuse_limit_kw: float,
    household_load_kw: float,
    hours_until_departure: float,
    v2g_requested: bool = False,
    v2g_hardware_qualified: bool = False,
) -> dict[str, Any]:
    needed_kwh = max(0.0, battery_kwh * (target_soc_pct - current_soc_pct) / 100.0)
    available_kw = max(0.0, min(max_charger_kw, grid_fuse_limit_kw - household_load_kw))
    required_hours = round(needed_kwh / available_kw, 2) if available_kw > 0 else None
    achievable = required_hours is not None and required_hours <= hours_until_departure
    return {
        "needed_kwh": round(needed_kwh, 2),
        "available_power_kw": round(available_kw, 2),
        "required_hours": required_hours,
        "hours_until_departure": hours_until_departure,
        "achievable_before_departure": achievable,
        "v2g_allowed": bool(v2g_requested and v2g_hardware_qualified),
        "v2g_lock_reason": None if (not v2g_requested or v2g_hardware_qualified) else "hardware_not_qualified",
    }


def analyze_building_envelope(
    layers: Sequence[dict[str, float | str]],
    *,
    volume_m3: float,
    infiltration_ach: float,
    delta_t_k: float,
    solar_gain_kw: float = 0.0,
    internal_gain_kw: float = 0.0,
) -> dict[str, Any]:
    breakdown: list[dict[str, Any]] = []
    cond_loss_kw = 0.0
    total_area = 0.0
    for layer in layers:
        u = float(layer.get("u_value_w_m2k", 0.0))
        a = float(layer.get("area_m2", 0.0))
        loss_kw = (u * a * delta_t_k) / 1000.0
        cond_loss_kw += loss_kw
        total_area += a
        breakdown.append({"element": str(layer.get("name", "element")), "loss_kw": round(loss_kw, 3)})
    # Air volumetric heat capacity ≈ 0.34 Wh/(m³·K)
    vent_loss_kw = (0.34 * volume_m3 * infiltration_ach * delta_t_k) / 1000.0
    gross_loss_kw = cond_loss_kw + vent_loss_kw
    net_demand_kw = max(0.0, gross_loss_kw - solar_gain_kw - internal_gain_kw)
    avg_u = (sum(float(l.get("u_value_w_m2k", 0.0)) * float(l.get("area_m2", 0.0)) for l in layers) / total_area) if total_area > 0 else None
    return {
        "weighted_u_value_w_m2k": round(avg_u, 3) if avg_u is not None else None,
        "conduction_loss_kw": round(cond_loss_kw, 3),
        "infiltration_loss_kw": round(vent_loss_kw, 3),
        "gross_loss_kw": round(gross_loss_kw, 3),
        "solar_gain_kw": solar_gain_kw,
        "internal_gain_kw": internal_gain_kw,
        "net_heating_demand_kw": round(net_demand_kw, 3),
        "breakdown": breakdown,
    }


def circadian_lighting_target(hour_of_day: float, *, occupied: bool, daylight_lux: float | None = None) -> dict[str, Any]:
    if not occupied:
        return {"target_brightness_pct": 0, "target_kelvin": 2700, "reason": "unoccupied"}
    if daylight_lux is not None and daylight_lux >= 450:
        return {"target_brightness_pct": 0, "target_kelvin": 5000, "reason": "sufficient_daylight"}
    if 6 <= hour_of_day < 10:
        k, b = 4000, 75
    elif 10 <= hour_of_day < 16:
        k, b = 5000, 85
    elif 16 <= hour_of_day < 20:
        k, b = 3200, 60
    else:
        k, b = 2200, 20
    return {"target_brightness_pct": b, "target_kelvin": k, "reason": "circadian_schedule"}


def compare_tariff_contracts(
    *,
    hourly_import_kwh: Sequence[float],
    hourly_export_kwh: Sequence[float],
    contracts: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Currency-agnostic historical tariff comparison (no hardcoded national rules)."""
    results: list[dict[str, Any]] = []
    tot_imp = sum(hourly_import_kwh)
    tot_exp = sum(hourly_export_kwh)
    for c in contracts:
        cur = str(c.get("currency", "EUR"))
        imp_rate = float(c.get("import_rate", 0.0))
        exp_rate = float(c.get("export_rate", 0.0))
        tax = float(c.get("tax_rate", 0.0))
        fixed = float(c.get("fixed_fee", 0.0))
        formula = c.get("formula")
        if formula:
            imp_unit = eval_safe_tariff_formula(str(formula), {"base": imp_rate, "tax": tax, "export": exp_rate})
        else:
            imp_unit = imp_rate * (1.0 + tax)
        cost = tot_imp * imp_unit - tot_exp * exp_rate + fixed
        results.append({
            "contract_id": str(c.get("contract_id", "contract")),
            "name": str(c.get("name", c.get("contract_id", "Contract"))),
            "currency": cur,
            "total_cost": round(cost, 2),
            "import_kwh": round(tot_imp, 3),
            "export_kwh": round(tot_exp, 3),
            "regional_adapter": c.get("regional_adapter"),
        })
    results.sort(key=lambda r: r["total_cost"])
    return results


def register_custom_resource_domain(domain_id: str, name: str, unit: str, *, currency: str = "EUR") -> dict[str, Any]:
    if not domain_id or not unit:
        raise ValueError("custom resource domain requires domain_id and unit")
    return {
        "domain_id": str(domain_id),
        "name": str(name),
        "unit": str(unit),
        "currency": str(currency),
        "custom": True,
        "provenance": "configured",
    }
