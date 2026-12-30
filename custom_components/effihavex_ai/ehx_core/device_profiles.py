"""Declarative read-only capability profiles and reference installation fixtures.

None of the built-in profiles claim physical hardware verification. Separate DC
array capacity from inverter AC output limit to prevent physically impossible
power projections.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class CompatibilityLevel(StrEnum):
    SCHEMA_COMPATIBLE = "schema_compatible"
    FIXTURE_TESTED = "fixture_tested"
    SIMULATED = "simulated"
    HARDWARE_VERIFIED = "hardware_verified"


class DeviceCategory(StrEnum):
    INVERTER = "inverter"
    BATTERY = "battery"
    ENERGY_METER = "energy_meter"
    HEAT_PUMP = "heat_pump"
    EV_CHARGER = "ev_charger"


@dataclass(frozen=True, slots=True)
class DeviceProfile:
    profile_id: str
    vendor: str
    model: str
    category: DeviceCategory
    compatibility: CompatibilityLevel
    capabilities: tuple[str, ...]
    dc_max_kw: float | None = None
    ac_max_kw: float | None = None
    battery_capacity_kwh: float | None = None
    nominal_voltage_v: float | None = None
    max_charge_kw: float | None = None
    max_discharge_kw: float | None = None
    notes: str = ""

    def __post_init__(self) -> None:
        if self.compatibility is CompatibilityLevel.HARDWARE_VERIFIED:
            raise ValueError("built-in profiles require explicit external hardware qualification record")

    def clip_pv_ac_kw(self, dc_power_kw: float) -> float:
        """Apply inverter AC clipping separately from DC PV array capacity."""
        if dc_power_kw < 0:
            raise ValueError("dc_power_kw must be non-negative")
        if self.ac_max_kw is not None and self.ac_max_kw >= 0:
            return min(dc_power_kw, self.ac_max_kw)
        return dc_power_kw


GENERIC_HA_INVERTER = DeviceProfile(
    profile_id="generic_ha_inverter",
    vendor="Generic",
    model="Generic PV Inverter (Power Sensor)",
    category=DeviceCategory.INVERTER,
    compatibility=CompatibilityLevel.SCHEMA_COMPATIBLE,
    capabilities=("pv_power_read",),
    notes="Read-only PV generation sensor template; do not map generic house/grid load sensors here.",
)

GENERIC_POWER_SENSOR = DeviceProfile(
    profile_id="generic_power_sensor",
    vendor="Generic",
    model="Generic Home Assistant Power Meter",
    category=DeviceCategory.ENERGY_METER,
    compatibility=CompatibilityLevel.SCHEMA_COMPATIBLE,
    capabilities=("grid_power_read",),
    notes="Read-only generic power meter template (load, circuit, or grid).",
)

DEYE_SUN_8K_SG04LP3_EU = DeviceProfile(
    profile_id="deye_sun_8k_sg04lp3_eu",
    vendor="Deye",
    model="SUN-8K-SG04LP3-EU",
    category=DeviceCategory.INVERTER,
    compatibility=CompatibilityLevel.FIXTURE_TESTED,
    capabilities=("pv_power_read", "grid_power_read", "battery_power_read", "three_phase_read"),
    dc_max_kw=10.4,
    ac_max_kw=8.0,
    max_charge_kw=8.0,
    max_discharge_kw=8.0,
    notes="Hybrid 3-phase inverter template; AC output clips at 8.0 kW regardless of higher DC array.",
)

FELICITY_FLA48314_EU = DeviceProfile(
    profile_id="felicity_fla48314_eu",
    vendor="Felicity Solar",
    model="FLA48314-EU",
    category=DeviceCategory.BATTERY,
    compatibility=CompatibilityLevel.FIXTURE_TESTED,
    capabilities=("soc_read", "battery_power_read", "temperature_read"),
    battery_capacity_kwh=16.07,
    nominal_voltage_v=51.2,
    max_charge_kw=8.0,
    max_discharge_kw=8.0,
    notes="48V-class LFP pack template; verify BMS continuous limits per firmware.",
)

CHINT_DTSU666 = DeviceProfile(
    profile_id="chint_dtsu666",
    vendor="Chint",
    model="DTSU666",
    category=DeviceCategory.ENERGY_METER,
    compatibility=CompatibilityLevel.FIXTURE_TESTED,
    capabilities=("grid_power_read", "grid_import_export_read", "three_phase_read"),
    notes="3-phase RS485/Modbus energy meter template (read-only mapping).",
)

VENDOR_CATALOG: tuple[dict[str, str], ...] = (
    {"vendor": "Huawei", "category": "inverter", "status": "planned", "transport": "modbus_ha"},
    {"vendor": "Fronius", "category": "inverter", "status": "planned", "transport": "ha_generic"},
    {"vendor": "SMA", "category": "inverter", "status": "planned", "transport": "modbus_ha"},
    {"vendor": "GoodWe", "category": "inverter", "status": "planned", "transport": "ha_generic"},
    {"vendor": "Victron", "category": "inverter", "status": "planned", "transport": "mqtt_modbus"},
    {"vendor": "Solis", "category": "inverter", "status": "planned", "transport": "modbus_ha"},
    {"vendor": "Generic", "category": "heat_pump", "status": "planned", "transport": "ha_generic"},
    {"vendor": "Generic", "category": "ev_charger", "status": "planned", "transport": "ha_generic"},
    {"vendor": "MQTT", "category": "transport", "status": "planned", "transport": "mqtt"},
    {"vendor": "ESPHome", "category": "transport", "status": "planned", "transport": "esphome"},
    {"vendor": "Modbus", "category": "transport", "status": "planned", "transport": "modbus"},
)

BUILT_IN_PROFILES: dict[str, DeviceProfile] = {
    p.profile_id: p
    for p in (GENERIC_HA_INVERTER, GENERIC_POWER_SENSOR, DEYE_SUN_8K_SG04LP3_EU, FELICITY_FLA48314_EU, CHINT_DTSU666)
}


@dataclass(frozen=True, slots=True)
class ReferenceInstallation:
    id: str
    pv_dc_kwp: float
    inverter_ac_kw: float
    battery_kwh: float | None
    battery_max_kw: float | None
    grid_limit_kw: float
    profiles: tuple[str, ...]
    future_battery_kwh: float | None = None
    name: str = ""
    is_reference_fixture: bool = True

    def available_ac_pv_kw(self, dc_output_kw: float) -> float:
        return min(max(0.0, dc_output_kw), self.inverter_ac_kw)

    def as_fixture_dict(self) -> dict[str, object]:
        """Serialize strictly as an isolated lab reference fixture (no undefined keys)."""
        return {
            "id": self.id,
            "name": self.name or self.id,
            "scope": "lab_reference",
            "is_reference_fixture": True,
            "installed_in_building": False,
            "pv_dc_kwp": self.pv_dc_kwp,
            "inverter_ac_kw": self.inverter_ac_kw,
            "battery_kwh": self.battery_kwh,
            "battery_capacity_kwh": self.battery_kwh,
            "battery_max_kw": self.battery_max_kw,
            "future_battery_kwh": self.future_battery_kwh,
            "grid_limit_kw": self.grid_limit_kw,
            "profiles": list(self.profiles),
        }


REFERENCE_INSTALLATION_A = ReferenceInstallation(
    id="installation_a",
    name="Reference Scenario A (PV 6.05 kWp, No Battery)",
    pv_dc_kwp=6.05,
    inverter_ac_kw=6.0,
    battery_kwh=None,
    battery_max_kw=None,
    grid_limit_kw=12.0,
    profiles=("generic_ha_inverter",),
    future_battery_kwh=45.0,
)

REFERENCE_INSTALLATION_B = ReferenceInstallation(
    id="installation_b",
    name="Reference Scenario B (PV 10.8 kWp + Deye + Felicity 16 kWh + DTSU666)",
    pv_dc_kwp=10.8,
    inverter_ac_kw=8.0,
    battery_kwh=16.07,
    battery_max_kw=8.0,
    grid_limit_kw=16.0,
    profiles=("deye_sun_8k_sg04lp3_eu", "felicity_fla48314_eu", "chint_dtsu666"),
)

_ROLE_RULES: tuple[tuple[str, tuple[str, ...], tuple[str, ...], tuple[str, ...]], ...] = (
    # (role, required_device_classes_or_empty, allowed_units, keywords)
    ("soc_pct", ("battery",), ("%",), ("soc", "state_of_charge", "battery_percent")),
    ("bms_soh_pct", (), ("%",), ("soh", "health", "state_of_health")),
    ("voltage_v", ("voltage",), ("V",), ("battery", "bms", "pack", "felicity")),
    ("current_a", ("current",), ("A",), ("battery", "bms", "pack", "felicity")),
    ("power_kw", ("power",), ("W", "kW"), ("battery_power", "bms_power", "felicity")),
    ("temperature_c", ("temperature",), ("°C", "C"), ("battery", "bms", "cell", "felicity")),
    ("cycle_count", (), ("cycles", ""), ("cycle", "cycles")),
    ("available_capacity_kwh", ("energy", "energy_storage"), ("kWh", "Wh"), ("capacity", "remaining", "battery")),
    ("charge_limit_kw", ("power",), ("W", "kW", "A"), ("charge_limit", "max_charge")),
    ("discharge_limit_kw", ("power",), ("W", "kW", "A"), ("discharge_limit", "max_discharge")),
    ("l1_kw", ("power",), ("W", "kW"), ("l1", "phase_a", "phase_1", "dtsu666")),
    ("l2_kw", ("power",), ("W", "kW"), ("l2", "phase_b", "phase_2", "dtsu666")),
    ("l3_kw", ("power",), ("W", "kW"), ("l3", "phase_c", "phase_3", "dtsu666")),
    ("l1_v", ("voltage",), ("V",), ("l1", "phase_a", "phase_1", "voltage")),
    ("l2_v", ("voltage",), ("V",), ("l2", "phase_b", "phase_2", "voltage")),
    ("l3_v", ("voltage",), ("V",), ("l3", "phase_c", "phase_3", "voltage")),
    ("l1_a", ("current",), ("A",), ("l1", "phase_a", "phase_1", "current")),
    ("l2_a", ("current",), ("A",), ("l2", "phase_b", "phase_2", "current")),
    ("l3_a", ("current",), ("A",), ("l3", "phase_c", "phase_3", "current")),
    ("total_active_kw", ("power",), ("W", "kW"), ("total_power", "active_power", "grid_power", "dtsu666")),
    ("imported_kwh", ("energy",), ("kWh", "Wh"), ("import", "bought", "grid_in", "energy_in")),
    ("exported_kwh", ("energy",), ("kWh", "Wh"), ("export", "sold", "grid_out", "energy_out")),
)


def suggest_telemetry_mappings(candidates: list[dict[str, object]]) -> dict[str, list[dict[str, str]]]:
    """Suggest optional BMS and 3-phase mappings from HA entity metadata (no hardcoded IDs or Modbus)."""
    result: dict[str, list[dict[str, str]]] = {}
    for role, classes, units, keywords in _ROLE_RULES:
        matches: list[dict[str, str]] = []
        for item in candidates:
            entity_id = str(item.get("entity_id", ""))
            if not entity_id.startswith("sensor."):
                continue
            unit = str(item.get("unit") or "")
            dclass = str(item.get("device_class") or "").lower()
            name = str(item.get("name") or "").casefold()
            haystack = f"{entity_id.casefold()} {name}"
            if unit not in units:
                continue
            if classes and dclass and dclass not in classes:
                continue
            if not any(kw in haystack for kw in keywords):
                continue
            # Avoid matching L2/L3 for L1 role and vice versa.
            if role.startswith(("l1_", "l2_", "l3_")):
                phase = role[:2]
                other_phases = {"l1", "l2", "l3"} - {phase}
                if phase not in haystack and any(op in haystack for op in other_phases):
                    continue
                if phase not in haystack:
                    continue
            confidence = "medium" if (classes and dclass in classes) else "low"
            matches.append({"entity_id": entity_id, "unit": unit, "confidence": confidence})
        if matches:
            matches.sort(key=lambda m: (m["confidence"] != "medium", m["entity_id"]))
            result[role] = matches[:5]
    return result
