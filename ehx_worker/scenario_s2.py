"""Synthetic S2 electrical, single-zone and mixed hot-water tank trajectory."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from math import fsum, isfinite

from custom_components.effihavex_ai.ehx_core.temporal import as_utc

from .digital_twin import BatteryModel, ElectricalInput, ElectricalStep, advance_electrical
from .thermal import ThermalForcing, ThermalModel, ThermalStep


class HeatPumpMode(StrEnum):
    OFF = "off"
    SPACE = "space"
    HOT_WATER = "hot_water"


class HeatPumpConstraint(StrEnum):
    NONE = "none"
    MINIMUM_RUNTIME = "minimum_runtime"
    MINIMUM_DOWNTIME = "minimum_downtime"
    UNAVAILABLE = "unavailable"
    INSUFFICIENT_ELECTRICITY = "insufficient_electricity"


@dataclass(frozen=True, slots=True)
class HeatPumpModel:
    electrical_power_kw: float
    space_cop: float
    water_cop: float
    minimum_runtime: timedelta
    minimum_downtime: timedelta

    def __post_init__(self) -> None:
        for value in (self.electrical_power_kw, self.space_cop, self.water_cop):
            if isinstance(value, bool) or not isfinite(value) or value <= 0:
                raise ValueError("heat pump power and COP must be finite and positive")
        if min(self.minimum_runtime, self.minimum_downtime) < timedelta():
            raise ValueError("minimum operating times must be non-negative")

    def delivered_power_kw(self, mode: HeatPumpMode) -> float:
        if mode is HeatPumpMode.OFF:
            return 0.0
        return self.electrical_power_kw * (self.space_cop if mode is HeatPumpMode.SPACE else self.water_cop)


@dataclass(frozen=True, slots=True)
class HotWaterTank:
    volume_l: float
    thermal_model: ThermalModel

    def __post_init__(self) -> None:
        if isinstance(self.volume_l, bool) or not isfinite(self.volume_l) or self.volume_l <= 0:
            raise ValueError("tank volume must be finite and positive")


@dataclass(frozen=True, slots=True)
class S2System:
    battery: BatteryModel
    building: ThermalModel
    tank: HotWaterTank
    heat_pump: HeatPumpModel


@dataclass(frozen=True, slots=True)
class S2State:
    at: datetime
    stored_kwh: float
    indoor_temperature_c: float
    tank_temperature_c: float
    heat_pump_mode: HeatPumpMode
    compressor_state_duration: timedelta

    def __post_init__(self) -> None:
        object.__setattr__(self, "at", as_utc(self.at))
        object.__setattr__(self, "heat_pump_mode", HeatPumpMode(self.heat_pump_mode))
        if self.compressor_state_duration < timedelta():
            raise ValueError("compressor history must be non-negative")


@dataclass(frozen=True, slots=True)
class S2Input:
    electrical: ElectricalInput
    requested_mode: HeatPumpMode
    outdoor_temperature_c: float
    tank_ambient_temperature_c: float
    water_inlet_temperature_c: float
    water_draw_l: float = 0.0
    solar_kw: float = 0.0
    internal_kw: float = 0.0
    heat_pump_available: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "requested_mode", HeatPumpMode(self.requested_mode))
        inlet, volume = self.water_inlet_temperature_c, self.water_draw_l
        if isinstance(inlet, bool) or not isfinite(inlet) or inlet < -273.15:
            raise ValueError("water inlet temperature must be physically valid")
        if isinstance(volume, bool) or not isfinite(volume) or volume < 0:
            raise ValueError("water draw must be finite and non-negative")
        if type(self.heat_pump_available) is not bool:
            raise ValueError("heat pump availability must be Boolean")


@dataclass(frozen=True, slots=True)
class S2Step:
    end_state: S2State
    electrical: ElectricalStep
    building: ThermalStep
    tank: ThermalStep
    constraint: HeatPumpConstraint
    heat_pump_electrical_kwh: float
    heat_pump_source_kwh: float
    hot_water_draw_kwh: float
    tank_stored_delta_kwh: float

    @property
    def tank_residual_kwh(self) -> float:
        return fsum((self.tank_stored_delta_kwh, self.hot_water_draw_kwh,
                     -self.tank.hvac_kwh, -self.tank.envelope_exchange_kwh))

    @property
    def heat_pump_residual_kwh(self) -> float:
        return fsum((self.heat_pump_electrical_kwh, self.heat_pump_source_kwh,
                     -self.building.hvac_kwh, -self.tank.hvac_kwh))


def _permitted_mode(
    model: HeatPumpModel, state: S2State, inputs: S2Input,
) -> tuple[HeatPumpMode, HeatPumpConstraint]:
    current, requested = state.heat_pump_mode, inputs.requested_mode
    elapsed = state.compressor_state_duration
    if not inputs.heat_pump_available and (current is not HeatPumpMode.OFF or requested is not HeatPumpMode.OFF):
        return HeatPumpMode.OFF, HeatPumpConstraint.UNAVAILABLE
    if current is HeatPumpMode.OFF and requested is not HeatPumpMode.OFF and elapsed < model.minimum_downtime:
        return HeatPumpMode.OFF, HeatPumpConstraint.MINIMUM_DOWNTIME
    if current is not HeatPumpMode.OFF and requested is HeatPumpMode.OFF and elapsed < model.minimum_runtime:
        return current, HeatPumpConstraint.MINIMUM_RUNTIME
    return requested, HeatPumpConstraint.NONE


def advance_s2(system: S2System, state: S2State, inputs: S2Input) -> S2Step:
    """Advance a virtual compressor and two thermal destinations over one slot.

    Draw and compressor transitions occur at the slot start. Changing destinations
    keeps the compressor running. Device or supply loss may force an early stop.
    The off timer starts at the forced stop and includes the outage duration.
    A power shortfall sheds the entire compressor request before serving base loads.
    """
    interval = inputs.electrical.interval
    if state.at != interval.start:
        raise ValueError("S2 input must begin at the state timestamp")
    if inputs.water_draw_l > system.tank.volume_l:
        raise ValueError("a slot draw cannot replace more than one tank volume")

    mode, constraint = _permitted_mode(system.heat_pump, state, inputs)
    compressor_kw = system.heat_pump.electrical_power_kw if mode is not HeatPumpMode.OFF else 0.0
    electrical = advance_electrical(system.battery, state.stored_kwh, replace(
        inputs.electrical, load_kw=inputs.electrical.load_kw + compressor_kw,
    ))
    if compressor_kw and electrical.unserved_kwh > 1e-12:
        mode, constraint = HeatPumpMode.OFF, HeatPumpConstraint.INSUFFICIENT_ELECTRICITY
        compressor_kw = 0.0
        electrical = advance_electrical(system.battery, state.stored_kwh, inputs.electrical)

    delivered_kw = system.heat_pump.delivered_power_kw(mode)
    space_kw = delivered_kw if mode is HeatPumpMode.SPACE else 0.0
    water_kw = delivered_kw if mode is HeatPumpMode.HOT_WATER else 0.0
    building = system.building.advance(state.indoor_temperature_c, ThermalForcing(
        interval, inputs.outdoor_temperature_c, space_kw, inputs.solar_kw, inputs.internal_kw,
    ))

    tank_model = system.tank.thermal_model
    tank_start = state.tank_temperature_c
    if isinstance(tank_start, bool) or not isfinite(tank_start) or tank_start < -273.15:
        raise ValueError("tank temperature must be physically valid")
    tank_change_c = (inputs.water_inlet_temperature_c - tank_start) * (inputs.water_draw_l / system.tank.volume_l)
    tank = tank_model.advance(tank_start + tank_change_c, ThermalForcing(
        interval, inputs.tank_ambient_temperature_c, water_kw,
    ))
    draw_kwh = -tank_change_c * tank_model.capacitance_kwh_per_k.value
    stored_delta_kwh = tank.stored_heat_delta_kwh - draw_kwh
    hours = float(interval.duration_hours)
    electricity_kwh = compressor_kw * hours
    source_kwh = delivered_kw * hours - electricity_kwh
    same_power_state = (mode is HeatPumpMode.OFF) == (state.heat_pump_mode is HeatPumpMode.OFF)
    compressor_duration = interval.duration
    if same_power_state:
        compressor_duration += state.compressor_state_duration
    end_state = S2State(
        interval.end, electrical.stored_kwh, building.end_temperature_c, tank.end_temperature_c,
        mode, compressor_duration,
    )
    return S2Step(end_state, electrical, building, tank, constraint,
                  electricity_kwh, source_kwh, draw_kwh, stored_delta_kwh)


def simulate_s2(system: S2System, initial: S2State, inputs: Sequence[S2Input]) -> tuple[S2Step, ...]:
    """Run a bounded trajectory of consecutive simulated inputs."""
    if not 1 <= len(inputs) <= 10_080:
        raise ValueError("S2 simulation needs between 1 and 10,080 steps")
    steps = []
    state = initial
    for data in inputs:
        result = advance_s2(system, state, data)
        steps.append(result)
        state = result.end_state
    return tuple(steps)
