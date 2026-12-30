"""Read-only runtime bridge exposing Battery Health (BMS), Meter (3-phase), Thermal, Profiles, and Worker."""

from __future__ import annotations

from dataclasses import asdict
from decimal import Decimal
import re
from typing import TYPE_CHECKING, Any

from .const import CONF_TELEMETRY_MAP
from .ehx_core.battery_health import (
    BatteryChemistry,
    BatteryHealthPolicy,
    BmsTelemetry,
    compute_battery_health,
    is_cycle_economical,
)
from .ehx_core.counters import CounterDelta, CounterPolicy, analyze_counter
from .ehx_core.device_profiles import (
    BUILT_IN_PROFILES,
    REFERENCE_INSTALLATION_A,
    REFERENCE_INSTALLATION_B,
    VENDOR_CATALOG,
)
from .ehx_core.forecast_weather import estimate_thermal_demand_kw
from .ehx_core.meter_intelligence import (
    ThreePhasePower,
    ThreePhaseTelemetry,
    compute_data_quality_score,
)
from .ehx_core.topology import EnergyTopology, node_balance

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from .runtime import EffiHavexConfigEntry

_SENSOR_RE = re.compile(r"^sensor\.[a-z0-9_]{1,250}$")
_WEATHER_OR_SENSOR_RE = re.compile(r"^(?:sensor|weather)\.[a-z0-9_]{1,250}$")

BMS_ROLES = (
    "soc_pct", "bms_soh_pct", "voltage_v", "current_a", "power_kw",
    "temperature_c", "cycle_count", "available_capacity_kwh",
    "charge_limit_kw", "discharge_limit_kw",
)
METER_3P_ROLES = (
    "l1_kw", "l2_kw", "l3_kw", "l1_v", "l2_v", "l3_v",
    "l1_a", "l2_a", "l3_a", "total_active_kw", "imported_kwh", "exported_kwh",
)
THERMAL_ROLES = ("outdoor_temp_entity_id",)
ALLOWED_TELEMETRY_ROLES = frozenset((*BMS_ROLES, *METER_3P_ROLES, *THERMAL_ROLES))


def validate_telemetry_map(raw: object) -> dict[str, str]:
    """Allowlist optional sensor mappings for BMS, 3-phase, and thermal telemetry (read-only)."""
    if not isinstance(raw, dict):
        raise ValueError("telemetry_map must be a JSON object")
    cleaned: dict[str, str] = {}
    for key, val in raw.items():
        if key not in ALLOWED_TELEMETRY_ROLES:
            raise ValueError(f"unsupported telemetry role: {key}")
        if not isinstance(val, str):
            raise ValueError(f"telemetry mapping for {key} must be a string")
        eid = val.strip()
        if not eid:
            continue
        pattern = _WEATHER_OR_SENSOR_RE if key in THERMAL_ROLES else _SENSOR_RE
        if not pattern.fullmatch(eid):
            raise ValueError(f"invalid entity_id for {key}")
        cleaned[key] = eid
    return cleaned


def _safe_float(val: Any) -> float | None:
    try:
        parsed = float(val)
    except (TypeError, ValueError):
        return None
    if parsed != parsed or parsed in (float("inf"), float("-inf")):
        return None
    return parsed


def _read_sensor_value(hass: HomeAssistant, entity_id: str, *, target_unit: str) -> float | None:
    state = hass.states.get(entity_id)
    if state is None or state.state in ("unknown", "unavailable", "none", ""):
        return None
    val = _safe_float(state.state)
    if val is None:
        return None
    unit = str(state.attributes.get("unit_of_measurement") or "").strip()
    if target_unit == "kW" and unit == "W":
        return val / 1000.0
    if target_unit == "kWh" and unit == "Wh":
        return val / 1000.0
    return val


def build_battery_health_report(
    *,
    capacity_kwh: float,
    charge_throughput_kwh: float = 0.0,
    discharge_throughput_kwh: float = 0.0,
    bms_soh_pct: float | None = None,
    measured_capacity_kwh: float | None = None,
    round_trip_efficiency: float = 0.85,
    chemistry: str = "lfp",
    charge_price_pln: float = 0.35,
    discharge_value_pln: float = 0.90,
    bms_telemetry: BmsTelemetry | None = None,
) -> dict[str, Any]:
    """Build a serializable battery health snapshot without fabricating missing SOH/BMS."""
    eff_bms_soh = bms_soh_pct if bms_soh_pct is not None else (bms_telemetry.bms_soh_pct if bms_telemetry else None)
    bms_payload = bms_telemetry.as_dict() if bms_telemetry is not None else BmsTelemetry().as_dict()
    cap = Decimal(str(max(capacity_kwh, 0.0)))
    if cap <= 0:
        return {
            "schema_version": 1,
            "status": "not_configured",
            "soh_source": "unavailable",
            "soh_percent": None,
            "equivalent_full_cycles": "0",
            "wear_cost_per_kwh": "0",
            "cycle_economical": None,
            "bms_telemetry": bms_payload,
            "uncertainty_note": "Configure positive battery capacity in Settings to enable wear tracking.",
        }
    chem = BatteryChemistry(chemistry) if chemistry in {c.value for c in BatteryChemistry} else BatteryChemistry.LFP
    policy = BatteryHealthPolicy(nominal_capacity_kwh=cap, chemistry=chem)
    snap = compute_battery_health(
        policy,
        charge_throughput_kwh=charge_throughput_kwh,
        discharge_throughput_kwh=discharge_throughput_kwh,
        bms_soh_pct=eff_bms_soh,
        measured_capacity_kwh=measured_capacity_kwh,
    )
    economical = is_cycle_economical(
        charge_price_per_kwh=charge_price_pln,
        discharge_value_per_kwh=discharge_value_pln,
        round_trip_efficiency=round_trip_efficiency,
        wear_cost_per_kwh_throughput=snap.wear_cost_per_kwh,
    )
    return {
        "schema_version": 1,
        "status": "ready",
        "chemistry": chem.value,
        "nominal_capacity_kwh": str(cap),
        "charge_throughput_kwh": str(snap.charge_throughput_kwh),
        "discharge_throughput_kwh": str(snap.discharge_throughput_kwh),
        "equivalent_full_cycles": str(snap.equivalent_full_cycles),
        "dod_histogram": dict(snap.dod_histogram),
        "temp_exposure_hours": dict(snap.temp_exposure_hours),
        "soh_percent": str(snap.soh_percent) if snap.soh_percent is not None else None,
        "soh_source": snap.soh_source.value,
        "wear_cost_per_kwh": str(round(snap.wear_cost_per_kwh, 4)),
        "estimated_remaining_cycles": (
            str(snap.estimated_remaining_cycles) if snap.estimated_remaining_cycles is not None else None
        ),
        "cycle_economical": economical,
        "bms_telemetry": bms_payload,
        "uncertainty_note": snap.uncertainty_note,
    }


def build_meter_intelligence_report(
    *,
    monitoring: dict[str, Any] | None,
    phase_kw: tuple[float, float, float] | None = None,
    reported_total_kw: float | None = None,
    counter_resets: int = 0,
    three_phase_telemetry: ThreePhaseTelemetry | None = None,
) -> dict[str, Any]:
    """Summarize data quality, 3-phase balance, voltage/current, and counter diagnostics."""
    dq_raw = monitoring.get("data_quality") if isinstance(monitoring, dict) else None
    if isinstance(dq_raw, dict):
        dq_score = int(dq_raw.get("score", 0))
        dq_reasons = list(dq_raw.get("reasons", []))
    else:
        fallback_dq = compute_data_quality_score(
            fresh_ratio=0.0, completeness_ratio=0.0, valid_ratio=0.0, coherence_ok=False,
        )
        dq_score = fallback_dq.score
        dq_reasons = list(fallback_dq.reasons)
    three_phase: dict[str, Any] | None = None
    tp_detail: dict[str, Any] | None = three_phase_telemetry.as_dict() if three_phase_telemetry is not None else None
    if phase_kw is not None:
        tp = ThreePhasePower(phase_kw[0], phase_kw[1], phase_kw[2], reported_total_kw)
        three_phase = {
            "l1_kw": tp.l1_kw,
            "l2_kw": tp.l2_kw,
            "l3_kw": tp.l3_kw,
            "sum_kw": tp.sum_kw,
            "imbalance_percent": round(tp.imbalance_percent, 2),
            "has_mixed_direction": tp.has_mixed_direction,
            "aggregate_discrepancy_kw": tp.aggregate_discrepancy_kw(),
        }
    elif tp_detail is not None and isinstance(tp_detail.get("power"), dict):
        three_phase = tp_detail["power"]
    return {
        "schema_version": 1,
        "status": monitoring.get("status", "unavailable") if isinstance(monitoring, dict) else "unavailable",
        "data_quality_score": dq_score,
        "data_quality_reasons": dq_reasons,
        "grid_source_type": monitoring.get("grid_source_type") if isinstance(monitoring, dict) else None,
        "counter_resets_detected": counter_resets,
        "three_phase": three_phase,
        "three_phase_telemetry": tp_detail,
        "diagnostics_capabilities": [
            "three_phase_imbalance",
            "three_phase_voltage_current",
            "apparent_power_sanity",
            "counter_reset_check",
            "node_balance_contract",
        ],
        "counter_module": analyze_counter.__name__,
        "balance_module": node_balance.__name__,
        "topology_contract": EnergyTopology.__name__,
        "counter_policy_ready": CounterPolicy is not None and CounterDelta is not None,
    }


def build_thermal_intelligence_report(
    *,
    outdoor_temp_c: float | None = None,
    outdoor_source_entity_id: str | None = None,
    outdoor_temp_candidates: list[dict[str, Any]] | None = None,
    indoor_setpoint_c: float = 21.0,
    heat_loss_coeff_kw_per_k: float = 0.2,
    internal_gain_kw: float = 0.3,
) -> dict[str, Any]:
    """Expose 1R1C/2R2C model status, outdoor source candidates, and heat-loss curve."""
    demand_kw = (
        round(
            estimate_thermal_demand_kw(
                outdoor_temp_c,
                indoor_setpoint_c=indoor_setpoint_c,
                heat_loss_coeff_kw_per_k=heat_loss_coeff_kw_per_k,
                internal_gain_kw=internal_gain_kw,
            ),
            3,
        )
        if outdoor_temp_c is not None
        else None
    )
    thermal_curve = [
        {
            "outdoor_c": float(t_out),
            "demand_kw": round(
                estimate_thermal_demand_kw(
                    float(t_out),
                    indoor_setpoint_c=indoor_setpoint_c,
                    heat_loss_coeff_kw_per_k=heat_loss_coeff_kw_per_k,
                    internal_gain_kw=internal_gain_kw,
                ),
                3,
            ),
        }
        for t_out in (-15, -10, -5, 0, 5, 10, 15, 20)
    ]
    return {
        "schema_version": 1,
        "status": "ready" if outdoor_temp_c is not None else "no_outdoor_sensor",
        "outdoor_temp_c": outdoor_temp_c,
        "outdoor_source_entity_id": outdoor_source_entity_id,
        "outdoor_temp_candidates": list(outdoor_temp_candidates or []),
        "indoor_setpoint_c": indoor_setpoint_c,
        "heat_loss_coeff_kw_per_k": heat_loss_coeff_kw_per_k,
        "estimated_heat_demand_kw": demand_kw,
        "thermal_curve": thermal_curve,
        "models_available": [
            {"id": "1r1c", "status": "baseline_validated", "note": "Primary S2 MILP building thermal model."},
            {"id": "2r2c", "status": "optional_experimental", "note": "Air + underfloor slab exact matrix exponential."},
        ],
        "cop_curve_status": "table_driven_requires_manufacturer_data",
        "physical_control_supported": False,
    }


def build_device_profiles_report(
    *,
    profile_hints: list[dict[str, Any]] | None = None,
    include_lab_fixtures: bool = False,
) -> dict[str, Any]:
    """Expose read-only compatibility catalog strictly isolated from actual building config."""
    return {
        "schema_version": 1,
        "scope": "compatibility_catalog_only",
        "installed_in_building_confirmed": False,
        "profiles": [
            {
                "profile_id": p.profile_id,
                "vendor": p.vendor,
                "model": p.model,
                "category": p.category.value,
                "compatibility": p.compatibility.value,
                "scope": "vendor_capability_profile",
                "installed_confirmed": False,
                "capabilities": list(p.capabilities),
                "dc_max_kw": p.dc_max_kw,
                "ac_max_kw": p.ac_max_kw,
                "battery_capacity_kwh": p.battery_capacity_kwh,
                "nominal_voltage_v": p.nominal_voltage_v,
                "notes": p.notes,
            }
            for p in BUILT_IN_PROFILES.values()
        ],
        "vendor_catalog": list(VENDOR_CATALOG),
        "reference_installations": (
            [REFERENCE_INSTALLATION_A.as_fixture_dict(), REFERENCE_INSTALLATION_B.as_fixture_dict()]
            if include_lab_fixtures
            else []
        ),
        "lab_reference_fixtures_count": 2,
        "detected_hints": list(profile_hints or []),
        "hardware_verified_count": 0,
    }


class IntelligenceController:
    """Thin Home Assistant adapter over pure stdlib intelligence builders."""

    def __init__(self, hass: HomeAssistant, entry: EffiHavexConfigEntry) -> None:
        self._hass = hass
        self._entry = entry
        self._runtime = entry.runtime_data

    def _telemetry_map(self) -> dict[str, str]:
        raw = self._entry.options.get(CONF_TELEMETRY_MAP)
        try:
            return validate_telemetry_map(raw) if isinstance(raw, dict) else {}
        except ValueError:
            return {}

    def _read_bms_telemetry(self) -> BmsTelemetry:
        tmap = self._telemetry_map()
        raw_cycles = _read_sensor_value(self._hass, tmap["cycle_count"], target_unit="") if "cycle_count" in tmap else None
        cycles = int(raw_cycles) if raw_cycles is not None and raw_cycles >= 0 else None
        kwargs: dict[str, Any] = {
            "soc_pct": _read_sensor_value(self._hass, tmap["soc_pct"], target_unit="%") if "soc_pct" in tmap else None,
            "bms_soh_pct": _read_sensor_value(self._hass, tmap["bms_soh_pct"], target_unit="%") if "bms_soh_pct" in tmap else None,
            "voltage_v": _read_sensor_value(self._hass, tmap["voltage_v"], target_unit="V") if "voltage_v" in tmap else None,
            "current_a": _read_sensor_value(self._hass, tmap["current_a"], target_unit="A") if "current_a" in tmap else None,
            "power_kw": _read_sensor_value(self._hass, tmap["power_kw"], target_unit="kW") if "power_kw" in tmap else None,
            "temperature_c": _read_sensor_value(self._hass, tmap["temperature_c"], target_unit="°C") if "temperature_c" in tmap else None,
            "cycle_count": cycles,
            "available_capacity_kwh": _read_sensor_value(self._hass, tmap["available_capacity_kwh"], target_unit="kWh") if "available_capacity_kwh" in tmap else None,
            "charge_limit_kw": _read_sensor_value(self._hass, tmap["charge_limit_kw"], target_unit="kW") if "charge_limit_kw" in tmap else None,
            "discharge_limit_kw": _read_sensor_value(self._hass, tmap["discharge_limit_kw"], target_unit="kW") if "discharge_limit_kw" in tmap else None,
        }
        try:
            return BmsTelemetry(**kwargs)
        except ValueError:
            return BmsTelemetry()

    def _read_three_phase_telemetry(self) -> ThreePhaseTelemetry:
        tmap = self._telemetry_map()
        def _rd(role: str, unit: str) -> float | None:
            return _read_sensor_value(self._hass, tmap[role], target_unit=unit) if role in tmap else None
        try:
            return ThreePhaseTelemetry(
                l1_kw=_rd("l1_kw", "kW"), l2_kw=_rd("l2_kw", "kW"), l3_kw=_rd("l3_kw", "kW"),
                l1_v=_rd("l1_v", "V"), l2_v=_rd("l2_v", "V"), l3_v=_rd("l3_v", "V"),
                l1_a=_rd("l1_a", "A"), l2_a=_rd("l2_a", "A"), l3_a=_rd("l3_a", "A"),
                total_active_kw=_rd("total_active_kw", "kW"),
                imported_kwh=_rd("imported_kwh", "kWh"),
                exported_kwh=_rd("exported_kwh", "kWh"),
            )
        except ValueError:
            return ThreePhaseTelemetry()

    async def async_configure_telemetry(self, mapping: dict[str, Any]) -> dict[str, Any]:
        validated = validate_telemetry_map(mapping)
        merged = {**self._telemetry_map(), **validated}
        for key, val in mapping.items():
            if key in ALLOWED_TELEMETRY_ROLES and isinstance(val, str) and not val.strip():
                merged.pop(key, None)
        self._hass.config_entries.async_update_entry(
            self._entry, options={**self._entry.options, CONF_TELEMETRY_MAP: merged},
        )
        return {"schema_version": 1, "telemetry_map": merged}

    async def async_battery_health(self) -> dict[str, Any]:
        advisory = self._runtime.advisory
        dash = await advisory.async_dashboard() if advisory is not None else {}
        settings = dash.get("settings", {}) if isinstance(dash, dict) else {}
        cap = _safe_float(settings.get("battery_capacity_kwh")) or 0.0
        chg_eff = _safe_float(settings.get("charge_efficiency")) or 0.9
        dis_eff = _safe_float(settings.get("discharge_efficiency")) or 0.9
        report = build_battery_health_report(
            capacity_kwh=cap,
            round_trip_efficiency=max(0.01, min(1.0, chg_eff * dis_eff)),
            bms_telemetry=self._read_bms_telemetry(),
        )
        report["telemetry_map"] = {k: v for k, v in self._telemetry_map().items() if k in BMS_ROLES}
        return report

    async def async_meter_intelligence(self) -> dict[str, Any]:
        advisory = self._runtime.advisory
        dash = await advisory.async_dashboard() if advisory is not None else {}
        monitoring = dash.get("monitoring") if isinstance(dash, dict) else None
        report = build_meter_intelligence_report(
            monitoring=monitoring,
            three_phase_telemetry=self._read_three_phase_telemetry(),
        )
        report["telemetry_map"] = {k: v for k, v in self._telemetry_map().items() if k in METER_3P_ROLES}
        return report

    def _discover_outdoor_temp_candidates(self) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        outdoor_hints = ("outdoor", "outside", "exterior", "zewn", "ogrod", "garden", "balkon", "pogoda", "weather", "ambient")
        for state in self._hass.states.async_all():
            eid = state.entity_id
            if eid.startswith("weather."):
                temp = _safe_float(state.attributes.get("temperature"))
                candidates.append({
                    "entity_id": eid,
                    "name": str(state.name)[:100],
                    "value": temp,
                    "unit": str(state.attributes.get("temperature_unit") or "°C"),
                    "confidence": "high" if temp is not None else "medium",
                    "reason": "weather_entity_temperature",
                })
            elif eid.startswith("sensor."):
                dclass = str(state.attributes.get("device_class") or "").lower()
                unit = str(state.attributes.get("unit_of_measurement") or "")
                haystack = f"{eid} {state.name}".casefold()
                if dclass == "temperature" and unit in ("°C", "C") and any(h in haystack for h in outdoor_hints):
                    temp = _safe_float(state.state)
                    candidates.append({
                        "entity_id": eid,
                        "name": str(state.name)[:100],
                        "value": temp,
                        "unit": unit,
                        "confidence": "medium" if temp is not None else "low",
                        "reason": "outdoor_temperature_sensor",
                    })
        candidates.sort(key=lambda c: (c["confidence"] != "high", c["confidence"] != "medium", c["entity_id"]))
        return candidates[:20]

    async def async_thermal_intelligence(self) -> dict[str, Any]:
        outdoor: float | None = None
        source_eid: str | None = None
        tmap = self._telemetry_map()
        candidates = self._discover_outdoor_temp_candidates()
        if "outdoor_temp_entity_id" in tmap:
            source_eid = tmap["outdoor_temp_entity_id"]
            st = self._hass.states.get(source_eid)
            if st is not None:
                outdoor = _safe_float(st.attributes.get("temperature") if source_eid.startswith("weather.") else st.state)
        if outdoor is None and self._runtime.forecasts is not None:
            weather_id = self._runtime.forecasts.dashboard().get("settings", {}).get("weather_entity_id", "")
            if weather_id:
                source_eid = weather_id
                state = self._hass.states.get(weather_id)
                if state is not None:
                    outdoor = _safe_float(state.attributes.get("temperature"))
        if outdoor is None:
            for cand in candidates:
                if cand["value"] is not None:
                    outdoor = cand["value"]
                    source_eid = cand["entity_id"]
                    break
        return build_thermal_intelligence_report(
            outdoor_temp_c=outdoor,
            outdoor_source_entity_id=source_eid,
            outdoor_temp_candidates=candidates,
        )

    async def async_device_profiles(self, *, include_lab_fixtures: bool = False) -> dict[str, Any]:
        advisory = self._runtime.advisory
        hints = advisory.discovery().get("profile_hints", []) if advisory is not None else []
        return build_device_profiles_report(profile_hints=hints, include_lab_fixtures=include_lab_fixtures)

    async def async_worker_status(self, *, probe: bool = False) -> dict[str, Any]:
        bridge = self._runtime.worker_bridge
        if bridge is None:
            return {"status": "not_configured", "circuit_open": False, "capabilities": []}
        if probe and bridge.configured:
            await bridge.async_health()
        return bridge.status()
