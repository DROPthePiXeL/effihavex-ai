"""Multi-utility intelligence, objectives, recommendations, dry-run policies, and module registry.

Pure Python stdlib only. Physical actuation remains strictly disabled
(``physical_control_supported = False``). Never invents missing telemetry,
conversion factors, leak confirmations, or causal claims.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from math import isfinite
from typing import Any

from .building_model import InstallationCategory, UniversalBuildingModel, UtilityKind
from .engineering import finite_decimal

PHYSICAL_CONTROL_SUPPORTED = False


class FindingCertainty(StrEnum):
    OBSERVATION = "observation"
    HYPOTHESIS = "hypothesis"
    CONFIRMED_DIAGNOSIS = "confirmed_diagnosis"


class ModuleLifecycleState(StrEnum):
    NOT_APPLICABLE = "not_applicable"
    AVAILABLE_UNCONFIGURED = "available_unconfigured"
    CONFIGURED = "configured"
    LEARNING = "learning"
    OPERATIONAL = "operational"
    DEGRADED = "degraded"
    EXPERIMENTAL = "experimental"
    UNAVAILABLE = "unavailable"
    DISABLED = "disabled"
    PLANNED = "planned"


class BuildingObjectivePreset(StrEnum):
    AUTOMATIC_ADAPTIVE = "automatic_adaptive"
    BALANCED = "balanced"
    ECONOMY = "economy"
    COMFORT = "comfort"
    EQUIPMENT_PROTECTION = "equipment_protection"
    ENERGY_INDEPENDENCE = "energy_independence"
    ENVIRONMENTAL = "environmental"
    CUSTOM = "custom"


class AutonomyLevel(StrEnum):
    L0_MONITORING = "l0_monitoring"
    L1_ADVISORY = "l1_advisory"
    L2_APPROVAL_REQUIRED = "l2_approval_required"
    L3_AUTOMATIC_LOCKED = "l3_automatic_locked"


class RecommendationStatus(StrEnum):
    NEW = "new"
    PROPOSED = "proposed"
    SIMULATED = "simulated"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    DISMISSED = "dismissed"
    SCHEDULED = "scheduled"
    EXPIRED = "expired"
    OUTCOME_EVALUATED = "outcome_evaluated"


# --- Water Intelligence ---
@dataclass(frozen=True, slots=True)
class WaterAnalysisResult:
    total_volume_m3: Decimal
    daily_avg_m3: Decimal
    water_cost: Decimal
    wastewater_cost: Decimal
    total_cost: Decimal
    nighttime_flow_l_per_min: float | None
    continuous_flow_hours: float
    leak_status: str  # "none" | "suspected_leak_indicator" | "insufficient_data"
    certainty: FindingCertainty
    note: str


def analyze_water_usage(
    *,
    total_volume_m3: Decimal | float | str,
    days: int,
    water_price_per_m3: Decimal | float | str = Decimal("0"),
    wastewater_price_per_m3: Decimal | float | str = Decimal("0"),
    nighttime_flow_l_per_min: float | None = None,
    continuous_flow_hours: float = 0.0,
    leak_flow_threshold_l_per_min: float = 0.2,
    leak_duration_threshold_hours: float = 2.0,
) -> WaterAnalysisResult:
    """Analyze water/wastewater costs and leak indicators (never confirms a leak automatically)."""
    vol = finite_decimal(total_volume_m3)
    if vol < 0 or type(days) is not int or days < 1:
        raise ValueError("total_volume_m3 must be non-negative and days >= 1")
    w_price = finite_decimal(water_price_per_m3)
    ww_price = finite_decimal(wastewater_price_per_m3)
    if w_price < 0 or ww_price < 0:
        raise ValueError("water and wastewater prices must be non-negative")
    w_cost = (vol * w_price).quantize(Decimal("0.01"))
    ww_cost = (vol * ww_price).quantize(Decimal("0.01"))
    suspected = (
        (nighttime_flow_l_per_min is not None and nighttime_flow_l_per_min >= leak_flow_threshold_l_per_min)
        or continuous_flow_hours >= leak_duration_threshold_hours
    )
    if nighttime_flow_l_per_min is None and continuous_flow_hours == 0.0:
        leak_status = "insufficient_data"
        certainty = FindingCertainty.OBSERVATION
        note = "No instantaneous flow telemetry provided for leak detection."
    elif suspected:
        leak_status = "suspected_leak_indicator"
        certainty = FindingCertainty.HYPOTHESIS
        note = "Elevated nighttime or continuous flow detected. Manual inspection required (valve control disabled)."
    else:
        leak_status = "none"
        certainty = FindingCertainty.OBSERVATION
        note = "Flow within configured normal bounds."
    return WaterAnalysisResult(
        total_volume_m3=vol,
        daily_avg_m3=(vol / Decimal(days)).quantize(Decimal("0.001")),
        water_cost=w_cost,
        wastewater_cost=ww_cost,
        total_cost=w_cost + ww_cost,
        nighttime_flow_l_per_min=nighttime_flow_l_per_min,
        continuous_flow_hours=max(0.0, continuous_flow_hours),
        leak_status=leak_status,
        certainty=certainty,
        note=note,
    )


# --- Gas & Fuel Intelligence ---
@dataclass(frozen=True, slots=True)
class GasFuelAnalysisResult:
    fuel_kind: str
    volume_m3: Decimal | None
    energy_kwh: Decimal | None
    conversion_factor_kwh_per_m3: Decimal | None
    total_cost: Decimal | None
    kwh_per_hdd: float | None
    note: str


def analyze_gas_fuel(
    *,
    fuel_kind: str = "gas",
    volume_m3: Decimal | float | str | None = None,
    conversion_factor_kwh_per_m3: Decimal | float | str | None = None,
    price_per_kwh: Decimal | float | str | None = None,
    heating_degree_days: float | None = None,
) -> GasFuelAnalysisResult:
    """Convert fuel volume to energy only when an explicit conversion factor is configured."""
    vol = finite_decimal(volume_m3) if volume_m3 is not None else None
    factor = finite_decimal(conversion_factor_kwh_per_m3) if conversion_factor_kwh_per_m3 is not None else None
    price = finite_decimal(price_per_kwh) if price_per_kwh is not None else None
    if vol is not None and vol < 0:
        raise ValueError("volume_m3 must be non-negative")
    if factor is not None and factor <= 0:
        raise ValueError("conversion_factor_kwh_per_m3 must be positive")
    if price is not None and price < 0:
        raise ValueError("price_per_kwh must be non-negative")
    if vol is None:
        return GasFuelAnalysisResult(fuel_kind, None, None, factor, None, None, "Fuel volume telemetry unavailable.")
    if factor is None:
        return GasFuelAnalysisResult(
            fuel_kind, vol, None, None, None, None,
            "Configure your supplier's calorific conversion factor (kWh/m³) — EffiHavex does not invent it.",
        )
    energy = (vol * factor).quantize(Decimal("0.01"))
    cost = (energy * price).quantize(Decimal("0.01")) if price is not None else None
    norm = (
        round(float(energy) / heating_degree_days, 3)
        if heating_degree_days is not None and heating_degree_days > 0
        else None
    )
    return GasFuelAnalysisResult(
        fuel_kind, vol, energy, factor, cost, norm,
        "Calculated with user-configured conversion factor and explicit fuel tariff.",
    )


# --- Comfort Intelligence ---
@dataclass(frozen=True, slots=True)
class RoomComfortInput:
    room_id: str
    name: str
    temp_c: float | None = None
    humidity_pct: float | None = None
    co2_ppm: float | None = None
    occupied: bool | None = None
    min_temp_c: float = 18.0
    max_temp_c: float = 25.0
    min_humidity_pct: float = 35.0
    max_humidity_pct: float = 65.0
    max_co2_ppm: float = 1000.0


@dataclass(frozen=True, slots=True)
class BuildingComfortSummary:
    status: str  # "ok" | "attention" | "unavailable"
    rooms_evaluated: int
    rooms_with_issues: tuple[str, ...]
    issues: tuple[dict[str, Any], ...]
    composite_index: float | None
    note: str


def analyze_building_comfort(rooms: Sequence[RoomComfortInput]) -> BuildingComfortSummary:
    """Evaluate room-level comfort against user bounds without fabricating missing sensors."""
    evaluated = 0
    bad_rooms: list[str] = []
    issues: list[dict[str, Any]] = []
    scores: list[float] = []
    for r in rooms:
        room_ok = True
        has_any = False
        subscores: list[float] = []
        if r.temp_c is not None and isfinite(r.temp_c):
            has_any = True
            if r.temp_c < r.min_temp_c:
                room_ok = False
                issues.append({"room_id": r.room_id, "metric": "temperature", "state": "too_cold", "value": r.temp_c})
                subscores.append(max(0.0, 100.0 - (r.min_temp_c - r.temp_c) * 20.0))
            elif r.temp_c > r.max_temp_c:
                room_ok = False
                issues.append({"room_id": r.room_id, "metric": "temperature", "state": "too_warm", "value": r.temp_c})
                subscores.append(max(0.0, 100.0 - (r.temp_c - r.max_temp_c) * 20.0))
            else:
                subscores.append(100.0)
        if r.humidity_pct is not None and isfinite(r.humidity_pct):
            has_any = True
            if r.humidity_pct < r.min_humidity_pct or r.humidity_pct > r.max_humidity_pct:
                room_ok = False
                issues.append({"room_id": r.room_id, "metric": "humidity", "state": "out_of_bounds", "value": r.humidity_pct})
                subscores.append(60.0)
            else:
                subscores.append(100.0)
        if r.co2_ppm is not None and isfinite(r.co2_ppm):
            has_any = True
            if r.co2_ppm > r.max_co2_ppm:
                room_ok = False
                issues.append({"room_id": r.room_id, "metric": "co2", "state": "high_co2", "value": r.co2_ppm})
                subscores.append(max(0.0, 100.0 - (r.co2_ppm - r.max_co2_ppm) / 10.0))
            else:
                subscores.append(100.0)
        if has_any:
            evaluated += 1
            if not room_ok:
                bad_rooms.append(r.room_id)
            if subscores:
                scores.append(sum(subscores) / len(subscores))
    if evaluated == 0:
        return BuildingComfortSummary(
            "unavailable", 0, (), (), None,
            "No room temperature, humidity, or CO2 sensors mapped yet.",
        )
    idx = round(sum(scores) / len(scores), 1) if scores else None
    return BuildingComfortSummary(
        "attention" if bad_rooms else "ok",
        evaluated,
        tuple(bad_rooms),
        tuple(issues),
        idx,
        "Composite index averages only measured room metrics against user-defined limits.",
    )


# --- Lighting & Generic Device Intelligence ---
def analyze_lighting_and_devices(
    lights: Sequence[dict[str, Any]],
    flexible_devices: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Identify unnecessary lighting (without requiring power sensors) and flexible-load capability."""
    unnecessary = []
    for light in lights:
        is_on = light.get("is_on") is True
        occupied = light.get("occupied")
        lux = light.get("illuminance_lx")
        if is_on and (occupied is False or (isinstance(lux, (int, float)) and lux >= 300)):
            unnecessary.append({
                "device_id": str(light.get("device_id", "")),
                "name": str(light.get("name", "")),
                "reason": "unoccupied_room" if occupied is False else "sufficient_daylight",
                "power_telemetry_available": isinstance(light.get("power_kw"), (int, float)),
            })
    return {
        "lights_evaluated": len(lights),
        "unnecessary_lights": unnecessary,
        "flexible_devices_count": len(flexible_devices),
        "flexible_devices_note": "Flexible load is modeled as a per-device capability, not a global strategy.",
    }


# --- Maintenance / Anomaly Intelligence ---
@dataclass(frozen=True, slots=True)
class BuildingAnomaly:
    anomaly_id: str
    domain: str
    certainty: FindingCertainty
    title_en: str
    title_pl: str
    evidence: str


def detect_building_anomalies(
    *,
    water: WaterAnalysisResult | None = None,
    stale_sensor_count: int = 0,
    pv_expected_kw: float | None = None,
    pv_measured_kw: float | None = None,
    hp_cycles_per_hour: float | None = None,
) -> tuple[BuildingAnomaly, ...]:
    """Emit transparent evidence-based anomalies (observation vs hypothesis)."""
    anomalies: list[BuildingAnomaly] = []
    if water is not None and water.leak_status == "suspected_leak_indicator":
        anomalies.append(BuildingAnomaly(
            "water_continuous_flow", "water", FindingCertainty.HYPOTHESIS,
            "Possible water leak indicator", "Możliwy wskaźnik wycieku wody",
            water.note,
        ))
    if stale_sensor_count > 0:
        anomalies.append(BuildingAnomaly(
            "stale_sensors", "data_quality", FindingCertainty.OBSERVATION,
            f"{stale_sensor_count} stale sensor(s)", f"Przeterminowane czujniki: {stale_sensor_count}",
            "Readings exceeded their freshness limit.",
        ))
    if (
        pv_expected_kw is not None and pv_measured_kw is not None
        and pv_expected_kw >= 1.5 and pv_measured_kw < pv_expected_kw * 0.5
    ):
        anomalies.append(BuildingAnomaly(
            "pv_underperformance", "photovoltaics", FindingCertainty.HYPOTHESIS,
            "PV output below modeled expectation", "Produkcja PV poniżej oczekiwania",
            f"Measured {pv_measured_kw:.2f} kW vs expected {pv_expected_kw:.2f} kW (shading/soiling/outage possible).",
        ))
    if hp_cycles_per_hour is not None and hp_cycles_per_hour > 4.0:
        anomalies.append(BuildingAnomaly(
            "hp_short_cycling", "hvac", FindingCertainty.HYPOTHESIS,
            "Elevated heat pump cycling rate", "Podwyższona częstotliwość cykli pompy ciepła",
            f"Observed {hp_cycles_per_hour:.1f} starts/h; review hysteresis and minimum dwell settings.",
        ))
    return tuple(anomalies)


# --- Multi-Objective Optimization Goals ---
_PRESET_WEIGHTS: dict[BuildingObjectivePreset, dict[str, int]] = {
    BuildingObjectivePreset.AUTOMATIC_ADAPTIVE: {"cost": 30, "comfort": 25, "equipment": 15, "pv": 15, "water": 10, "env": 5},
    BuildingObjectivePreset.BALANCED: {"cost": 25, "comfort": 25, "equipment": 15, "pv": 15, "water": 10, "env": 10},
    BuildingObjectivePreset.ECONOMY: {"cost": 60, "comfort": 10, "equipment": 10, "pv": 10, "water": 5, "env": 5},
    BuildingObjectivePreset.COMFORT: {"cost": 10, "comfort": 60, "equipment": 10, "pv": 5, "water": 5, "env": 10},
    BuildingObjectivePreset.EQUIPMENT_PROTECTION: {"cost": 10, "comfort": 20, "equipment": 50, "pv": 5, "water": 5, "env": 10},
    BuildingObjectivePreset.ENERGY_INDEPENDENCE: {"cost": 20, "comfort": 15, "equipment": 10, "pv": 45, "water": 5, "env": 5},
    BuildingObjectivePreset.ENVIRONMENTAL: {"cost": 10, "comfort": 15, "equipment": 10, "pv": 30, "water": 15, "env": 20},
}


@dataclass(frozen=True, slots=True)
class HardBuildingConstraints:
    min_indoor_temp_c: float = 18.0
    max_indoor_temp_c: float = 26.0
    max_humidity_pct: float = 70.0
    min_battery_reserve_pct: float = 15.0
    max_grid_import_kw: float | None = None
    min_hp_dwell_minutes: int = 15
    ev_departure_min_soc_pct: float | None = None


@dataclass(frozen=True, slots=True)
class BuildingObjectives:
    preset: BuildingObjectivePreset = BuildingObjectivePreset.AUTOMATIC_ADAPTIVE
    weights: dict[str, int] = field(default_factory=lambda: dict(_PRESET_WEIGHTS[BuildingObjectivePreset.AUTOMATIC_ADAPTIVE]))
    hard_constraints: HardBuildingConstraints = field(default_factory=HardBuildingConstraints)

    def normalized_weights(self) -> dict[str, float]:
        raw = self.weights if self.preset is BuildingObjectivePreset.CUSTOM else _PRESET_WEIGHTS[self.preset]
        total = sum(max(0, int(v)) for v in raw.values())
        if total <= 0:
            raise ValueError("at least one objective weight must be positive")
        return {k: round(max(0, int(v)) / total, 4) for k, v in raw.items()}

    def to_dict(self) -> dict[str, Any]:
        return {
            "preset": self.preset.value,
            "weights": dict(self.weights),
            "normalized_weights": self.normalized_weights(),
            "hard_constraints": asdict(self.hard_constraints),
        }


# --- Unified Recommendation Contract ---
@dataclass(frozen=True, slots=True)
class UnifiedRecommendation:
    rec_id: str
    created_at: datetime
    expires_at: datetime
    domain: str
    affected_devices: tuple[str, ...]
    affected_rooms: tuple[str, ...]
    observation_pl: str
    observation_en: str
    proposed_change_pl: str
    proposed_change_en: str
    reason_pl: str
    reason_en: str
    related_edges: tuple[str, ...] = ()
    expected_benefit: str | None = None
    potential_disadvantage: str | None = None
    data_quality_score: int = 0
    uncertainty_note: str = "Advisory only; no calibrated confidence percentage is claimed."
    constraints_applied: tuple[str, ...] = ("non_actuating_build",)
    approval_required: bool = True
    status: RecommendationStatus = RecommendationStatus.PROPOSED

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
            "affected_devices": list(self.affected_devices),
            "affected_rooms": list(self.affected_rooms),
            "related_edges": list(self.related_edges),
            "constraints_applied": list(self.constraints_applied),
            "status": self.status.value,
        }


# --- Safe Device Control Policy & Dry-Run Validation ---
@dataclass(frozen=True, slots=True)
class DeviceControlPolicy:
    device_id: str
    allowed_actions: tuple[str, ...] = ()
    min_value: float | None = None
    max_value: float | None = None
    max_change_rate: float | None = None
    min_on_minutes: int = 0
    min_off_minutes: int = 0
    max_data_age_s: int = 120
    manual_override_active: bool = False
    require_approval: bool = True
    autonomy_level: AutonomyLevel = AutonomyLevel.L1_ADVISORY


@dataclass(frozen=True, slots=True)
class ControlProposal:
    device_id: str
    action: str
    target_value: float | None
    previous_value: float | None
    data_age_s: float
    autonomy_requested: AutonomyLevel = AutonomyLevel.L1_ADVISORY


@dataclass(frozen=True, slots=True)
class DryRunOutcome:
    accepted_for_simulation: bool
    physical_execution_allowed: bool
    rejection_reasons: tuple[str, ...]
    explanation: str


def evaluate_control_proposal_dry_run(
    policy: DeviceControlPolicy,
    proposal: ControlProposal,
) -> DryRunOutcome:
    """Validate a proposed device action strictly in dry-run (never executes hardware calls)."""
    reasons: list[str] = []
    if proposal.device_id != policy.device_id:
        reasons.append("device_id_mismatch")
    if policy.manual_override_active:
        reasons.append("manual_override_active")
    if proposal.action not in policy.allowed_actions:
        reasons.append("action_not_allowed_by_policy")
    if proposal.data_age_s > policy.max_data_age_s:
        reasons.append("measurement_too_stale")
    if proposal.target_value is not None:
        if policy.min_value is not None and proposal.target_value < policy.min_value:
            reasons.append("below_policy_minimum")
        if policy.max_value is not None and proposal.target_value > policy.max_value:
            reasons.append("above_policy_maximum")
        if (
            policy.max_change_rate is not None
            and proposal.previous_value is not None
            and abs(proposal.target_value - proposal.previous_value) > policy.max_change_rate
        ):
            reasons.append("exceeds_max_change_rate")
    if proposal.autonomy_requested is AutonomyLevel.L3_AUTOMATIC_LOCKED:
        reasons.append("automatic_physical_control_disabled_in_dev_build")
    accepted = len(reasons) == 0
    return DryRunOutcome(
        accepted_for_simulation=accepted,
        physical_execution_allowed=False,
        rejection_reasons=tuple(reasons),
        explanation=(
            "Dry-run policy checks passed. Physical execution remains disabled in development builds."
            if accepted
            else f"Rejected by safety/control policy: {', '.join(reasons)}."
        ),
    )


# --- Modular Capability Registry ---
def resolve_building_modules(
    model: UniversalBuildingModel,
    *,
    worker_connected: bool = False,
    history_hours: int = 0,
) -> list[dict[str, Any]]:
    """Derive active module lifecycle states strictly from configured building capabilities."""
    has_elec = model.has_category(InstallationCategory.ELECTRICITY_METER) or UtilityKind.ELECTRICITY in model.profile.utilities
    has_pv = model.has_category(InstallationCategory.PV_INVERTER) or UtilityKind.SOLAR_PV in model.profile.utilities
    has_bat = model.has_category(InstallationCategory.BATTERY_STORAGE)
    has_hvac = model.has_category(InstallationCategory.HEAT_PUMP_HVAC) or model.has_category(InstallationCategory.GAS_BOILER)
    has_water = model.has_category(InstallationCategory.WATER_METER) or UtilityKind.WATER in model.profile.utilities
    has_gas = model.has_category(InstallationCategory.GAS_METER) or UtilityKind.GAS in model.profile.utilities
    has_comfort = model.has_category(InstallationCategory.COMFORT_ROOM) or len(model.rooms) > 0
    has_light = model.has_category(InstallationCategory.LIGHTING_ZONE)
    has_ev = model.has_category(InstallationCategory.EV_CHARGER)
    has_flex = model.has_capability("flexible_load")

    def _entry(mod_id: str, name: str, present: bool, *, needs_worker: bool = False, route: str | None = None, experimental: bool = False) -> dict[str, Any]:
        if not present:
            state = ModuleLifecycleState.NOT_APPLICABLE if mod_id in {"pv", "battery", "ev", "gas"} else ModuleLifecycleState.AVAILABLE_UNCONFIGURED
        elif experimental:
            state = ModuleLifecycleState.EXPERIMENTAL
        elif needs_worker and not worker_connected:
            state = ModuleLifecycleState.DEGRADED
        elif history_hours >= 24:
            state = ModuleLifecycleState.OPERATIONAL
        else:
            state = ModuleLifecycleState.CONFIGURED
        return {
            "id": mod_id,
            "name": name,
            "state": state.value,
            "route": route,
            "worker_required": needs_worker,
            "physical_control_supported": False,
        }

    return [
        _entry("electricity", "Electrical Energy Intelligence", has_elec, route="energy-flow"),
        _entry("pv", "Photovoltaic Intelligence", has_pv, route="forecasts"),
        _entry("battery", "Battery Intelligence", has_bat, route="battery-health"),
        _entry("thermal_hvac", "Thermal & HVAC Intelligence", has_hvac, route="thermal-intelligence"),
        _entry("water", "Water Intelligence", has_water, route="health-center"),
        _entry("gas_fuel", "Gas & Fuel Intelligence", has_gas, route="health-center"),
        _entry("comfort", "Comfort Intelligence", has_comfort, route="health-center"),
        _entry("lighting", "Lighting Intelligence", has_light, route="device-management"),
        _entry("ev", "EV Charging Intelligence", has_ev, route="device-management"),
        _entry("devices", "Device & Flexible Load Intelligence", has_flex or len(model.devices) > 0, route="device-management"),
        _entry("optimization", "Multi-Objective Optimization", True, needs_worker=True, route="strategy-studio"),
        _entry("digital_twin", "Digital Twin & Relationships", True, route="digital-twin"),
        _entry("learning", "Adaptive Learning", True, experimental=True, route="ai-learning"),
    ]


# --- Multi-Domain What-If ---
@dataclass(frozen=True, slots=True)
class BuildingWhatIfRequest:
    annual_elec_kwh: float = 4000.0
    annual_heat_kwh: float = 8000.0
    annual_water_m3: float = 120.0
    elec_price_pln: float = 0.90
    heat_price_pln_per_kwh: float = 0.40
    water_price_pln_per_m3: float = 12.0
    heating_setpoint_delta_c: float = 0.0
    insulation_improvement_pct: float = 0.0
    water_saving_pct: float = 0.0
    dhw_temp_delta_c: float = 0.0
    ventilation_reduction_pct: float = 0.0


def run_building_what_if(req: BuildingWhatIfRequest) -> dict[str, Any]:
    """Illustrative cross-domain What-If comparison (strictly isolated from device control)."""
    # Approximate ~6% heating demand change per 1°C indoor setpoint delta.
    heat_mult = max(0.2, 1.0 + 0.06 * req.heating_setpoint_delta_c)
    heat_mult *= max(0.3, 1.0 - max(0.0, min(60.0, req.insulation_improvement_pct)) / 100.0)
    heat_mult *= max(0.75, 1.0 - max(0.0, min(40.0, req.ventilation_reduction_pct)) * 0.0025)
    dhw_mult = max(0.7, 1.0 + 0.015 * req.dhw_temp_delta_c)
    water_mult = max(0.4, 1.0 - max(0.0, min(50.0, req.water_saving_pct)) / 100.0)

    base_heat_cost = req.annual_heat_kwh * req.heat_price_pln_per_kwh
    base_elec_cost = req.annual_elec_kwh * req.elec_price_pln
    base_water_cost = req.annual_water_m3 * req.water_price_pln_per_m3
    base_total = base_heat_cost + base_elec_cost + base_water_cost

    sim_heat_kwh = req.annual_heat_kwh * heat_mult * (0.85 + 0.15 * dhw_mult)
    sim_water_m3 = req.annual_water_m3 * water_mult
    sim_heat_cost = sim_heat_kwh * req.heat_price_pln_per_kwh
    sim_water_cost = sim_water_m3 * req.water_price_pln_per_m3
    sim_total = sim_heat_cost + base_elec_cost + sim_water_cost

    return {
        "schema_version": 1,
        "provenance": "illustrative_modeled",
        "disclaimer": "Illustrative sensitivity estimate only — not calibrated to your building or guaranteed savings.",
        "baseline": {
            "electricity_pln": round(base_elec_cost, 2),
            "heating_pln": round(base_heat_cost, 2),
            "water_pln": round(base_water_cost, 2),
            "total_pln": round(base_total, 2),
            "heat_kwh": round(req.annual_heat_kwh, 1),
            "water_m3": round(req.annual_water_m3, 1),
        },
        "simulated": {
            "electricity_pln": round(base_elec_cost, 2),
            "heating_pln": round(sim_heat_cost, 2),
            "water_pln": round(sim_water_cost, 2),
            "total_pln": round(sim_total, 2),
            "heat_kwh": round(sim_heat_kwh, 1),
            "water_m3": round(sim_water_m3, 1),
        },
        "estimated_annual_delta_pln": round(sim_total - base_total, 2),
    }


def assess_building_module_readiness(
    model: UniversalBuildingModel,
    *,
    has_tariff: bool = False,
    has_pv_history: bool = False,
    has_outdoor_temp: bool = False,
    worker_connected: bool = False,
    has_live_measurements: bool = False,
) -> dict[str, Any]:
    """Compute independent per-capability readiness (never reports global 'ready' with 0 confirmed devices)."""
    enabled = [d for d in model.devices if d.enabled]
    confirmed = [d for d in enabled if d.confirmed]

    def _has_cat(*cats: InstallationCategory) -> bool:
        return any(d.category in cats for d in enabled)

    def _cap(
        status: str,
        missing: list[str],
        target_view: str,
        count: int = 0,
        *,
        runtime_integrated: bool = True,
    ) -> dict[str, Any]:
        return {
            "status": status,  # ready | partial | missing_data | unconfigured | not_applicable | degraded
            "missing_items": missing,
            "target_view": target_view,
            "devices_count": count,
            "runtime_integrated": runtime_integrated,
            "implementation_level": "runtime_integrated" if runtime_integrated else "core_only_or_partial",
        }

    elec_cnt = sum(1 for d in enabled if d.category is InstallationCategory.ELECTRICITY_METER)
    pv_cnt = sum(1 for d in enabled if d.category is InstallationCategory.PV_INVERTER)
    bat_cnt = sum(1 for d in enabled if d.category is InstallationCategory.BATTERY_STORAGE)
    heat_cnt = sum(1 for d in enabled if d.category in (InstallationCategory.HEAT_PUMP_HVAC, InstallationCategory.GAS_BOILER))
    vent_cnt = sum(1 for d in enabled if d.category is InstallationCategory.VENTILATION)
    water_cnt = sum(1 for d in enabled if d.category is InstallationCategory.WATER_METER)
    gas_cnt = sum(1 for d in enabled if d.category is InstallationCategory.GAS_METER)
    comfort_cnt = sum(1 for d in enabled if d.category is InstallationCategory.COMFORT_ROOM)
    light_cnt = sum(1 for d in enabled if d.category is InstallationCategory.LIGHTING_ZONE)
    ev_cnt = sum(1 for d in enabled if d.category is InstallationCategory.EV_CHARGER)

    modules: dict[str, dict[str, Any]] = {
        "basic_monitoring": _cap(
            "ready" if (confirmed and has_live_measurements) else ("partial" if enabled else "unconfigured"),
            ([] if (confirmed and has_live_measurements) else ["confirmed_devices" if not confirmed else "live_measurements"]),
            "setup-wizard",
            len(confirmed),
        ),
        "electricity_monitoring": _cap(
            "ready" if elec_cnt and has_live_measurements else ("missing_data" if elec_cnt else "unconfigured"),
            [] if (elec_cnt and has_live_measurements) else ["electricity_meter" if not elec_cnt else "live_meter_readings"],
            "meter-intelligence",
            elec_cnt,
        ),
        "pv_forecasting": _cap(
            "not_applicable" if (not pv_cnt and UtilityKind.SOLAR_PV not in model.profile.utilities)
            else ("ready" if (pv_cnt and has_pv_history) else ("missing_data" if pv_cnt else "unconfigured")),
            [] if (pv_cnt and has_pv_history) else (["pv_production_history"] if pv_cnt else []),
            "forecasts",
            pv_cnt,
        ),
        "battery_optimization": _cap(
            "not_applicable" if not bat_cnt else ("ready" if has_tariff else "missing_data"),
            [] if (not bat_cnt or has_tariff) else ["tariff_profile"],
            "battery-health",
            bat_cnt,
        ),
        "thermal_analysis": _cap(
            "unconfigured" if not heat_cnt else ("ready" if has_outdoor_temp else "missing_data"),
            [] if (heat_cnt and has_outdoor_temp) else (["outdoor_temperature"] if heat_cnt else ["heating_device"]),
            "thermal-intelligence",
            heat_cnt,
        ),
        "comfort_analysis": _cap(
            "ready" if (comfort_cnt and len(model.rooms) > 0) else ("partial" if len(model.rooms) > 0 else "unconfigured"),
            [] if (comfort_cnt and model.rooms) else ["room_comfort_sensors"],
            "health-center",
            comfort_cnt,
        ),
        "air_quality_ventilation": _cap(
            "ready" if vent_cnt else "not_applicable",
            [] if vent_cnt else [],
            "device-management",
            vent_cnt,
        ),
        "water_dhw_monitoring": _cap(
            "ready" if water_cnt else ("unconfigured" if UtilityKind.WATER in model.profile.utilities else "not_applicable"),
            [] if (water_cnt or UtilityKind.WATER not in model.profile.utilities) else ["water_meter"],
            "health-center",
            water_cnt,
        ),
        "gas_fuel_monitoring": _cap(
            "ready" if gas_cnt else ("unconfigured" if UtilityKind.GAS in model.profile.utilities else "not_applicable"),
            [] if (gas_cnt or UtilityKind.GAS not in model.profile.utilities) else ["gas_meter"],
            "health-center",
            gas_cnt,
        ),
        "electricity_cost": _cap(
            "ready" if has_tariff else "missing_data",
            [] if has_tariff else ["tariff_profile"],
            "tariffs",
            elec_cnt,
        ),
        "lighting_occupancy": _cap(
            "ready" if light_cnt else "not_applicable",
            [],
            "device-management",
            light_cnt,
        ),
        "ev_charging": _cap(
            "ready" if ev_cnt else "not_applicable",
            [],
            "device-management",
            ev_cnt,
        ),
        "joint_optimization": _cap(
            "unconfigured" if not confirmed else ("ready" if (worker_connected and has_tariff) else "degraded"),
            [] if (confirmed and worker_connected and has_tariff) else [
                *(["confirmed_devices"] if not confirmed else []),
                *(["optional_worker_disconnected"] if not worker_connected else []),
                *(["tariff_profile"] if not has_tariff else []),
            ],
            "resources-compute" if not worker_connected else "strategy-studio",
            len(confirmed),
        ),
    }

    ready_count = sum(1 for m in modules.values() if m["status"] == "ready")
    applicable_count = sum(1 for m in modules.values() if m["status"] != "not_applicable")
    if not confirmed:
        overall = "setup_required"
    elif ready_count == 0:
        overall = "partial"
    elif ready_count == applicable_count:
        overall = "ready"
    else:
        overall = "partial"
    return {
        "overall_status": overall,
        "confirmed_devices_count": len(confirmed),
        "enabled_devices_count": len(enabled),
        "ready_count": ready_count,
        "applicable_count": applicable_count,
        "modules": modules,
    }
