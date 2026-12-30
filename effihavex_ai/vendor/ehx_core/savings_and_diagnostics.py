"""Savings Verification & Predictive Diagnostics (WP13 Batch F).

Pure Python stdlib only. Strictly separates predicted, simulated, estimated
realized, measured, and unverifiable savings — never presenting simulated
savings as realized money saved. Detects 8 lightweight anomaly patterns with
explicit evidence, confidence, alternatives, and suggested diagnostic steps.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Any, Sequence


class SavingCategory(StrEnum):
    PREDICTED_SAVING = "predicted_saving"
    SIMULATED_SAVING = "simulated_saving"
    ESTIMATED_REALIZED_SAVING = "estimated_realized_saving"
    MEASURED_CONSUMPTION = "measured_consumption"
    UNVERIFIABLE = "unverifiable"


def verify_savings_against_baseline(
    *,
    baseline_kwh: float | None,
    actual_kwh: float | None,
    baseline_cost_pln: Decimal | None = None,
    actual_cost_pln: Decimal | None = None,
    baseline_hdd: float | None = None,
    actual_hdd: float | None = None,
    tariff_changed: bool = False,
    data_coverage_ratio: float = 1.0,
    is_simulation: bool = False,
    predicted_saving_pln: Decimal | None = None,
) -> dict[str, Any]:
    """Compare actual consumption/cost against a weather-aware counterfactual baseline."""
    if is_simulation:
        sim_delta = (
            str((baseline_cost_pln - actual_cost_pln).quantize(Decimal("0.01")))
            if (baseline_cost_pln is not None and actual_cost_pln is not None)
            else None
        )
        return {
            "category": SavingCategory.SIMULATED_SAVING.value,
            "verified_realized": False,
            "data_coverage_ratio": round(data_coverage_ratio, 3),
            "simulated_saving_pln": sim_delta,
            "predicted_saving_pln": str(predicted_saving_pln.quantize(Decimal("0.01"))) if predicted_saving_pln is not None else None,
            "realized_saving_pln": None,
            "note": "Simulated savings are strictly separated from realized monetary savings.",
        }

    if data_coverage_ratio < 0.80 or baseline_kwh is None or actual_kwh is None or baseline_kwh <= 0:
        return {
            "category": SavingCategory.UNVERIFIABLE.value,
            "verified_realized": False,
            "data_coverage_ratio": round(data_coverage_ratio, 3),
            "realized_saving_pln": None,
            "predicted_saving_pln": str(predicted_saving_pln.quantize(Decimal("0.01"))) if predicted_saving_pln is not None else None,
            "note": "Insufficient data coverage (<80%) or missing baseline prevents reliable savings verification.",
        }

    # Weather normalization using Heating Degree Days (HDD) when both available.
    adjusted_baseline_kwh = baseline_kwh
    weather_normalized = False
    if baseline_hdd is not None and actual_hdd is not None and baseline_hdd > 0:
        adjusted_baseline_kwh = baseline_kwh * (actual_hdd / baseline_hdd)
        weather_normalized = True

    kwh_saving = adjusted_baseline_kwh - actual_kwh
    pct_saving = (kwh_saving / adjusted_baseline_kwh) * 100.0 if adjusted_baseline_kwh > 0 else 0.0

    cost_saving: str | None = None
    if baseline_cost_pln is not None and actual_cost_pln is not None and not tariff_changed:
        cost_saving = str((baseline_cost_pln - actual_cost_pln).quantize(Decimal("0.01")))

    return {
        "category": SavingCategory.ESTIMATED_REALIZED_SAVING.value,
        "verified_realized": True,
        "data_coverage_ratio": round(data_coverage_ratio, 3),
        "weather_normalized": weather_normalized,
        "tariff_changed_warning": tariff_changed,
        "baseline_kwh_adjusted": round(adjusted_baseline_kwh, 3),
        "actual_kwh": round(actual_kwh, 3),
        "energy_saving_kwh": round(kwh_saving, 3),
        "energy_saving_pct": round(pct_saving, 2),
        "estimated_realized_saving_pln": cost_saving,
        "predicted_saving_pln": str(predicted_saving_pln.quantize(Decimal("0.01"))) if predicted_saving_pln is not None else None,
        "note": (
            "Tariff changed between baseline and actual period; monetary delta withheld to avoid distortion."
            if tariff_changed
            else "Estimated realized saving compared against weather-adjusted counterfactual baseline."
        ),
    }


def detect_predictive_anomalies(metrics: dict[str, Any]) -> list[dict[str, Any]]:
    """Evaluate 8 lightweight diagnostic anomaly rules with evidence & alternatives."""
    findings: list[dict[str, Any]] = []

    def _add(
        anomaly_id: str,
        domain: str,
        severity: str,
        evidence: str,
        confidence: float,
        alternatives: list[str],
        steps: list[str],
    ) -> None:
        findings.append({
            "anomaly_id": anomaly_id,
            "domain": domain,
            "severity": severity,
            "evidence": evidence,
            "confidence": round(max(0.0, min(1.0, confidence)), 2),
            "possible_explanations": alternatives,
            "diagnostic_steps": steps,
        })

    # 1. Unexpected standby consumption
    sb_cur = metrics.get("standby_power_w")
    sb_base = metrics.get("baseline_standby_power_w")
    if sb_cur is not None and sb_base is not None and sb_base > 0 and sb_cur > sb_base * 1.4 and (sb_cur - sb_base) >= 10.0:
        _add(
            "unexpected_standby", "electricity", "warning",
            f"Standby draw {sb_cur:.1f} W vs baseline {sb_base:.1f} W.", 0.78,
            ["Device left in active/idle mode", "New appliance plugged into circuit"],
            ["Inspect connected devices during night hours", "Verify power sensor calibration"],
        )

    # 2. Increased energy per operating cycle
    cyc_cur = metrics.get("energy_per_cycle_kwh")
    cyc_base = metrics.get("baseline_energy_per_cycle_kwh")
    if cyc_cur is not None and cyc_base is not None and cyc_base > 0 and cyc_cur > cyc_base * 1.25:
        _add(
            "increased_cycle_energy", "appliances", "warning",
            f"Energy per cycle {cyc_cur:.3f} kWh vs baseline {cyc_base:.3f} kWh.", 0.74,
            ["Filter or condenser fouling", "Higher inlet water/air load", "Changed program"],
            ["Clean filters/heat exchanger", "Compare recent operating program settings"],
        )

    # 3. Excessive device cycling
    cyc_day = metrics.get("cycles_per_day")
    avg_dur = metrics.get("avg_cycle_duration_min")
    if cyc_day is not None and avg_dur is not None and cyc_day >= 10 and avg_dur <= 8.0:
        _add(
            "excessive_cycling", "hvac", "warning",
            f"{cyc_day:.1f} cycles/day with short {avg_dur:.1f} min average duration.", 0.82,
            ["Hysteresis too narrow", "Oversized equipment", "Low hydraulic buffer flow"],
            ["Review minimum on/off timers", "Inspect buffer tank and flow rate"],
        )

    # 4. Reduced heating or cooling effectiveness
    cop_cur = metrics.get("observed_cop")
    cop_exp = metrics.get("expected_cop")
    if cop_cur is not None and cop_exp is not None and cop_exp > 0 and cop_cur < cop_exp * 0.75:
        _add(
            "reduced_thermal_effectiveness", "thermal", "warning",
            f"Observed COP {cop_cur:.2f} vs expected {cop_exp:.2f}.", 0.76,
            ["Defrost cycles in humid weather", "Blocked outdoor coil", "Low refrigerant"],
            ["Inspect outdoor unit airflow", "Check supply/return delta-T sensors"],
        )

    # 5. Unusual water consumption / potential leak
    night_lpm = metrics.get("water_night_flow_l_per_min")
    if night_lpm is not None and night_lpm >= 0.35:
        _add(
            "unusual_water_flow", "water", "high",
            f"Continuous nighttime water flow {night_lpm:.2f} L/min.", 0.85,
            ["Running toilet cistern or dripping valve", "Scheduled irrigation or softener regen"],
            ["Check cistern valves and shutoff zones", "Inspect meter pulse counter stability"],
        )

    # 6. Unusual battery behavior (temp or rapid SOH drop)
    bat_temp = metrics.get("battery_temp_c")
    soh_drop = metrics.get("battery_soh_drop_pct_per_month")
    if (bat_temp is not None and (bat_temp >= 40.0 or bat_temp <= 5.0)) or (soh_drop is not None and soh_drop >= 1.5):
        _add(
            "unusual_battery_behavior", "battery", "high",
            f"Battery temp={bat_temp} °C, monthly SOH drop={soh_drop}%.", 0.80,
            ["Poor enclosure ventilation", "BMS cell imbalance", "Sensor fault"],
            ["Verify ambient room temperature", "Check BMS cell delta voltage"],
        )

    # 7. Sensor drift or flatline / stale
    stale_s = metrics.get("sensor_age_s")
    if stale_s is not None and stale_s > 900:
        _add(
            "sensor_stale_or_drift", "telemetry", "warning",
            f"Sensor last updated {stale_s:.0f} s ago.", 0.90,
            ["Wireless sensor offline", "Integration polling stalled", "Power loss"],
            ["Check Home Assistant device availability", "Verify battery/Wi-Fi signal"],
        )

    # 8. Unexpected indoor humidity or CO2 trend
    co2_ppm = metrics.get("co2_ppm")
    rh_pct = metrics.get("humidity_pct")
    if (co2_ppm is not None and co2_ppm >= 1400) or (rh_pct is not None and rh_pct >= 72):
        _add(
            "iaq_degradation_trend", "comfort", "warning",
            f"Indoor CO2={co2_ppm} ppm, RH={rh_pct}%.", 0.83,
            ["Ventilation unit off or filter clogged", "Higher than normal occupancy"],
            ["Inspect HRV filters and bypass state", "Consider short ventilation boost"],
        )

    return findings
