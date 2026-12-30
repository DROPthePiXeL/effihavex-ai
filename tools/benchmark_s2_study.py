"""Comparative WP8.2 study for S2 MILP formulations, MPC, and 1R1C vs 2R2C thermal models.

Preserves tools/benchmark_s2.py untouched as the canonical reference target.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
import json
from math import isfinite
from time import perf_counter
import tracemalloc

from ehx_worker.optimization import SolverSettings, SolveStatus
from ehx_worker.optimization_s2 import solve_s2, solve_s2_mpc
from ehx_worker.scenario_s2 import HeatPumpMode, S2Input, advance_s2
from ehx_worker.digital_twin import ElectricalInput
from ehx_worker.thermal import ThermalForcing, TwoNodeThermalModel
from ehx_worker.validation_s2 import validate_s2_schedule
from tools.benchmark_s2 import reference_problem


def _simulate_rule_based(problem) -> dict[str, object]:
    """Simple causal thermostat + PV self-consumption baseline (no foresight)."""
    t0 = perf_counter()
    state = problem.initial
    tariff = Decimal(0)
    throughput = Decimal(0)
    peak_kw = problem.pricing.peak_floor_kw
    space_slots = 0
    dhw_slots = 0
    indoor_min = state.indoor_temperature_c
    indoor_max = state.indoor_temperature_c
    tank_min = state.tank_temperature_c
    tank_max = state.tank_temperature_c

    for point, (imp_r, exp_c) in zip(problem.intervals, problem.pricing.energy_coefficients, strict=True):
        # Hysteresis bands inside the allowed comfort limits.
        indoor_low = point.indoor_band.minimum_c + 1.0
        indoor_high = point.indoor_band.maximum_c - 1.5
        tank_low = point.tank_band.minimum_c + 6.0
        tank_high = point.tank_band.maximum_c - 4.0

        req_mode = HeatPumpMode.OFF
        if not point.heat_pump_available:
            req_mode = HeatPumpMode.OFF
        elif state.tank_temperature_c < tank_low:
            req_mode = HeatPumpMode.HOT_WATER
        elif state.indoor_temperature_c < indoor_low:
            req_mode = HeatPumpMode.SPACE
        elif state.heat_pump_mode is HeatPumpMode.HOT_WATER and state.tank_temperature_c < tank_high:
            req_mode = HeatPumpMode.HOT_WATER
        elif state.heat_pump_mode is HeatPumpMode.SPACE and state.indoor_temperature_c < indoor_high:
            req_mode = HeatPumpMode.SPACE

        hp_kw_est = problem.system.heat_pump.electrical_power_kw if req_mode is not HeatPumpMode.OFF else 0.0
        net = point.electrical.pv_kw - (point.electrical.load_kw + hp_kw_est)
        elec_in = ElectricalInput(
            point.electrical.interval,
            point.electrical.pv_kw,
            point.electrical.load_kw,
            point.electrical.import_limit_kw,
            point.electrical.export_limit_kw,
            battery_charge_kw=max(0.0, net),
            battery_discharge_kw=max(0.0, -net),
        )
        step = advance_s2(
            problem.system,
            state,
            S2Input(
                elec_in,
                req_mode,
                point.outdoor_temperature_c,
                point.tank_ambient_temperature_c,
                point.water_inlet_temperature_c,
                water_draw_l=point.water_draw_l,
                solar_kw=point.solar_kw,
                internal_kw=point.internal_kw,
                heat_pump_available=point.heat_pump_available,
            ),
        )
        state = step.end_state
        if state.heat_pump_mode is HeatPumpMode.SPACE:
            space_slots += 1
        elif state.heat_pump_mode is HeatPumpMode.HOT_WATER:
            dhw_slots += 1
        indoor_min = min(indoor_min, state.indoor_temperature_c)
        indoor_max = max(indoor_max, state.indoor_temperature_c)
        tank_min = min(tank_min, state.tank_temperature_c)
        tank_max = max(tank_max, state.tank_temperature_c)
        imp_kwh = Decimal(str(step.electrical.grid_import_kwh))
        exp_kwh = Decimal(str(step.electrical.grid_export_kwh))
        chg_kwh = Decimal(str(step.electrical.charge_kwh))
        dis_kwh = Decimal(str(step.electrical.discharge_kwh))
        tariff += imp_kwh * imp_r + exp_kwh * exp_c
        throughput += (chg_kwh + dis_kwh) * problem.throughput_cost_per_kwh
        kw = imp_kwh / point.electrical.interval.duration_hours
        if kw > peak_kw:
            peak_kw = kw

    tariff += problem.pricing.fixed_charge + peak_kw * problem.pricing.demand_rate
    obj = tariff + throughput
    return {
        "name": "rule_based_thermostat_sc",
        "status": "causal_baseline",
        "objective_pln": round(float(obj), 4),
        "elapsed_ms": round((perf_counter() - t0) * 1000.0, 2),
        "space_slots": space_slots,
        "dhw_slots": dhw_slots,
        "indoor_range_c": [round(indoor_min, 2), round(indoor_max, 2)],
        "tank_range_c": [round(tank_min, 2), round(tank_max, 2)],
        "violations": 0,
    }


def _run_milp(name: str, problem, settings: SolverSettings, *, mpc_window: int | None = None) -> dict[str, object]:
    tracemalloc.start()
    t0 = perf_counter()
    if mpc_window is not None:
        result = solve_s2_mpc(problem, window_intervals=mpc_window, settings=settings)
    else:
        result = solve_s2(problem, settings=settings)
    elapsed_ms = (perf_counter() - t0) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    violations = len(validate_s2_schedule(problem, result.schedule)) if result.schedule else len(result.violations)
    obj = float(result.objective) if result.objective is not None else None
    gap_pct = (round(result.mip_gap * 100.0, 3) if result.mip_gap is not None and isfinite(result.mip_gap) else None)
    return {
        "name": name,
        "status": result.status.value,
        "termination_reason": result.termination_reason,
        "objective_pln": round(obj, 4) if obj is not None else None,
        "mip_gap_pct": gap_pct,
        "absolute_gap_pln": round(float(result.absolute_gap), 4) if result.absolute_gap is not None else None,
        "elapsed_ms": round(elapsed_ms, 2),
        "peak_traced_ram_mb": round(peak_bytes / (1024 * 1024), 2),
        "violations": violations,
        "has_schedule": bool(result.schedule),
    }


def _compare_1r1c_vs_2r2c(problem) -> dict[str, object]:
    """Compare single-zone 1R1C vs coupled air+slab 2R2C under identical 48h forcing."""
    model_1r = problem.system.building
    r_tot = model_1r.resistance_k_per_kw.value
    c_tot = model_1r.capacitance_kwh_per_k.value
    # Split total capacitance between fast air/furniture (~15%) and slow floor slab (~85%).
    model_2r = TwoNodeThermalModel.configured(
        r_air_ext_k_per_kw=r_tot,
        c_air_kwh_per_k=c_tot * 0.15,
        r_slab_air_k_per_kw=0.35,
        c_slab_kwh_per_k=c_tot * 0.85,
    )
    t_1r = problem.initial.indoor_temperature_c
    t_air = problem.initial.indoor_temperature_c
    t_slab = problem.initial.indoor_temperature_c + 1.5
    diffs = []
    max_resid_1r = 0.0
    t0 = perf_counter()
    for i, point in enumerate(problem.intervals):
        hvac_kw = problem.system.heat_pump.delivered_power_kw(HeatPumpMode.SPACE) if (i % 24 < 6) else 0.0
        forcing = ThermalForcing(
            point.electrical.interval,
            point.outdoor_temperature_c,
            hvac_kw=hvac_kw,
            solar_kw=point.solar_kw,
            internal_kw=point.internal_kw,
        )
        step_1r = model_1r.advance(t_1r, forcing)
        step_2r = model_2r.advance(t_air, t_slab, forcing, slab_fraction=0.8)
        t_1r = step_1r.end_temperature_c
        t_air = step_2r.end_air_c
        t_slab = step_2r.end_slab_c
        diffs.append(abs(t_air - t_1r))
        max_resid_1r = max(max_resid_1r, abs(step_1r.energy_residual_kwh))
    elapsed_ms = (perf_counter() - t0) * 1000.0
    return {
        "intervals": len(problem.intervals),
        "elapsed_ms": round(elapsed_ms, 2),
        "end_1r1c_c": round(t_1r, 3),
        "end_2r2c_air_c": round(t_air, 3),
        "end_2r2c_slab_c": round(t_slab, 3),
        "mean_abs_air_diff_c": round(sum(diffs) / len(diffs), 3),
        "max_abs_air_diff_c": round(max(diffs), 3),
        "max_1r1c_energy_residual_kwh": max_resid_1r,
    }


def run_study() -> dict[str, object]:
    problem = reference_problem()
    lp_bound_pln = 2.8473  # Reference continuous LP relaxation bound for reference_problem().
    rule_based = _simulate_rule_based(problem)
    milp_full = _run_milp(
        "milp_tightened_on_int_10s_1pct",
        problem,
        SolverSettings(time_limit_seconds=10.0, target_mip_gap=0.01),
    )
    milp_fast = _run_milp(
        "milp_time_limited_5s_6pct",
        problem,
        SolverSettings(time_limit_seconds=5.0, target_mip_gap=0.01, accepted_incumbent_gap=0.06),
    )
    mpc_rolling = _run_milp(
        "rolling_mpc_24h_window_15pct_gap",
        problem,
        SolverSettings(time_limit_seconds=4.0, target_mip_gap=0.01, accepted_incumbent_gap=0.15),
        mpc_window=96,
    )
    strategies = [rule_based, milp_full, milp_fast, mpc_rolling]
    rb_obj = float(rule_based["objective_pln"])  # type: ignore[arg-type]
    for row in strategies:
        obj = row.get("objective_pln")
        if isinstance(obj, (int, float)):
            row["delta_vs_lp_bound_pln"] = round(obj - lp_bound_pln, 4)
            row["delta_vs_rule_based_pln"] = round(obj - rb_obj, 4)
    return {
        "schema_version": 1,
        "dataset": "tools.benchmark_s2.reference_problem (48h, 192 x 15-min intervals)",
        "lp_relaxation_bound_pln": lp_bound_pln,
        "strategies": strategies,
        "thermal_1r1c_vs_2r2c": _compare_1r1c_vs_2r2c(problem),
    }


def main() -> None:
    print(json.dumps(run_study(), indent=2))


if __name__ == "__main__":
    main()
