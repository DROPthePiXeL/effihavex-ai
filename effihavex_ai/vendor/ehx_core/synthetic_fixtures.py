"""12 Isolated Synthetic Installation Fixtures — pure Python stdlib only.

NEVER loaded automatically into live installations. Every fixture explicitly
declares ``execution_context = "demo"``, ``is_synthetic_fixture = True``,
all devices at ``autonomy = "l0"``, and ``hardware_qualified = False``.
"""

from __future__ import annotations

from typing import Any

FIXTURE_IDS: tuple[str, ...] = (
    "minimal_electricity_meter",
    "gas_without_pv",
    "pv_without_battery",
    "multi_inverter_multi_battery",
    "heat_pump_ufh_buffer_dhw",
    "mixed_heating_water_ev",
    "missing_sensors",
    "multi_building_boundaries",
    "no_geometry",
    "conflicting_mappings",
    "intl_eur_germany_dynamic",
    "no_actuators_readonly",
)


def _dev(did: str, name: str, category: str, **extra: Any) -> dict[str, Any]:
    return {
        "device_id": did,
        "name": name,
        "category": category,
        "autonomy": "l0",
        "hardware_qualified": False,
        "enabled": True,
        "confirmed": False,
        "capability": {"read": True, "write": False, "supported_commands": [], "hardware_qualified": False},
        **extra,
    }


def _conn(cid: str, s: str, t: str, port_type: str) -> dict[str, Any]:
    return {
        "connection_id": cid,
        "source_node": s,
        "source_port": f"{s}_out",
        "target_node": t,
        "target_port": f"{t}_in",
        "source_port_type": port_type,
        "target_port_type": port_type,
        "relation_kind": "physical",
    }


def build_synthetic_fixture(fixture_id: str) -> dict[str, Any]:
    """Return a deep isolated synthetic home snapshot for testing/demo preview only."""
    if fixture_id not in FIXTURE_IDS:
        raise ValueError(f"unknown fixture_id: {fixture_id}")
    base: dict[str, Any] = {
        "fixture_id": fixture_id,
        "execution_context": "demo",
        "is_synthetic_fixture": True,
        "country": "XX",
        "currency": "EUR",
        "timezone": "UTC",
        "geometry": None,
        "buildings": [{"building_id": "bld_1", "name": f"Fixture {fixture_id}"}],
        "devices": [],
        "connections": [],
        "tariffs": [],
        "warnings": [],
    }
    if fixture_id == "minimal_electricity_meter":
        base["devices"] = [_dev("meter_1", "Main Meter", "electricity_meter")]
    elif fixture_id == "gas_without_pv":
        base["devices"] = [
            _dev("gas_m", "Gas Meter", "gas_meter"),
            _dev("boiler_1", "Condensing Boiler", "gas_boiler"),
        ]
        base["connections"] = [_conn("c1", "gas_m", "boiler_1", "gas_fuel")]
    elif fixture_id == "pv_without_battery":
        base["devices"] = [
            _dev("grid_m", "Grid Meter", "electricity_meter"),
            _dev("pv_1", "PV Array 5 kWp", "pv_inverter", dc_capacity_kwp=5.0, ac_limit_kw=5.0),
        ]
        base["connections"] = [_conn("c1", "pv_1", "grid_m", "three_phase_ac")]
    elif fixture_id == "multi_inverter_multi_battery":
        base["devices"] = [
            _dev("grid_m", "Grid Meter", "electricity_meter"),
            _dev("inv_1", "Inverter East", "pv_inverter", dc_capacity_kwp=6.0, ac_limit_kw=5.0),
            _dev("inv_2", "Inverter West", "pv_inverter", dc_capacity_kwp=6.0, ac_limit_kw=5.0),
            _dev("bat_1", "Battery A", "battery_storage", capacity_rated=10.0),
            _dev("bat_2", "Battery B", "battery_storage", capacity_rated=10.0),
        ]
        base["connections"] = [
            _conn("c1", "inv_1", "grid_m", "three_phase_ac"),
            _conn("c2", "inv_2", "grid_m", "three_phase_ac"),
            _conn("c3", "bat_1", "inv_1", "dc"),
            _conn("c4", "bat_2", "inv_2", "dc"),
        ]
    elif fixture_id == "heat_pump_ufh_buffer_dhw":
        base["devices"] = [
            _dev("hp_1", "Air-to-Water HP", "heat_pump_hvac"),
            _dev("buf_1", "Buffer Tank 200L", "generic_device"),
            _dev("ufh_1", "Underfloor Manifold", "generic_device"),
            _dev("dhw_1", "DHW Cylinder 180L", "water_meter"),
        ]
        base["connections"] = [
            _conn("c1", "hp_1", "buf_1", "heating_water"),
            _conn("c2", "buf_1", "ufh_1", "heating_water"),
            _conn("c3", "hp_1", "dhw_1", "heating_water"),
        ]
    elif fixture_id == "mixed_heating_water_ev":
        base["devices"] = [
            _dev("hp_1", "Heat Pump", "heat_pump_hvac"),
            _dev("gas_1", "Backup Gas Boiler", "gas_boiler"),
            _dev("wm_1", "Potable Water Meter", "water_meter"),
            _dev("ev_1", "Wallbox 11 kW", "ev_charger"),
        ]
    elif fixture_id == "missing_sensors":
        base["devices"] = [_dev("room_1", "Living Room", "comfort_room", missing_roles=["pm25", "voc", "occupancy"])]
        base["warnings"] = ["missing_pm25", "missing_voc", "missing_occupancy"]
    elif fixture_id == "multi_building_boundaries":
        base["buildings"] = [
            {"building_id": "bld_main", "name": "Main House"},
            {"building_id": "bld_garage", "name": "Detached Garage"},
        ]
        base["devices"] = [
            _dev("m_main", "Main House Meter", "electricity_meter", boundary_id="bld_main"),
            _dev("m_gar", "Garage Submeter", "electricity_meter", boundary_id="bld_garage"),
        ]
    elif fixture_id == "no_geometry":
        base["geometry"] = None
        base["devices"] = [_dev("grid_m", "Grid Meter", "electricity_meter")]
    elif fixture_id == "conflicting_mappings":
        base["devices"] = [
            _dev("m1", "Meter A", "electricity_meter", entity_bindings={"grid_power": "sensor.shared_pwr"}),
            _dev("m2", "Meter B", "electricity_meter", entity_bindings={"grid_power": "sensor.shared_pwr"}),
        ]
        base["warnings"] = ["duplicate_entity_binding:sensor.shared_pwr"]
    elif fixture_id == "intl_eur_germany_dynamic":
        base["country"] = "DE"
        base["currency"] = "EUR"
        base["timezone"] = "Europe/Berlin"
        base["tariffs"] = [{"contract_id": "de_dyn", "currency": "EUR", "pricing_mode": "dynamic", "tax_rate": 0.19}]
        base["devices"] = [_dev("grid_de", "DE Smart Meter", "electricity_meter")]
    elif fixture_id == "no_actuators_readonly":
        base["devices"] = [
            _dev("m_ro", "Read-Only Meter", "electricity_meter"),
            _dev("t_ro", "Read-Only Temp Sensor", "comfort_room"),
        ]
    return base
