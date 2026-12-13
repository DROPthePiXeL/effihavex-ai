"""Deterministic single-bus electricity twin for synthetic scenarios."""

from dataclasses import dataclass
from math import isclose, isfinite

from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval


def _nonnegative(value: float, name: str) -> None:
    if isinstance(value, bool) or not isfinite(value) or value < 0:
        raise ValueError(f"{name} must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class BatteryModel:
    capacity_kwh: float
    charge_limit_kw: float
    discharge_limit_kw: float
    charge_efficiency: float
    discharge_efficiency: float
    reserve_kwh: float = 0.0

    def __post_init__(self) -> None:
        for field in ("capacity_kwh", "charge_limit_kw", "discharge_limit_kw", "reserve_kwh"):
            _nonnegative(getattr(self, field), field)
        if self.capacity_kwh <= 0 or self.reserve_kwh > self.capacity_kwh:
            raise ValueError("battery requires positive capacity and a valid reserve")
        for value in (self.charge_efficiency, self.discharge_efficiency):
            if isinstance(value, bool) or not isfinite(value) or not 0 < value <= 1:
                raise ValueError("battery efficiency must be in (0, 1]")


@dataclass(frozen=True, slots=True)
class ElectricalInput:
    interval: TimeInterval
    pv_kw: float
    load_kw: float
    grid_import_limit_kw: float
    grid_export_limit_kw: float
    battery_charge_kw: float = 0.0
    battery_discharge_kw: float = 0.0
    pv_curtailment_kw: float = 0.0

    def __post_init__(self) -> None:
        for field in ("pv_kw", "load_kw", "grid_import_limit_kw", "grid_export_limit_kw",
                      "battery_charge_kw", "battery_discharge_kw", "pv_curtailment_kw"):
            _nonnegative(getattr(self, field), field)
        if self.battery_charge_kw > 0 and self.battery_discharge_kw > 0:
            raise ValueError("battery requests must use one direction per interval")


@dataclass(frozen=True, slots=True)
class ElectricalStep:
    interval: TimeInterval
    grid_import_kwh: float
    grid_export_kwh: float
    pv_kwh: float
    curtailed_kwh: float
    load_kwh: float
    unserved_kwh: float
    charge_kwh: float
    discharge_kwh: float
    stored_kwh: float
    battery_loss_kwh: float

    @property
    def bus_residual_kwh(self) -> float:
        return (
            self.pv_kwh - self.curtailed_kwh + self.grid_import_kwh + self.discharge_kwh
            - (self.load_kwh - self.unserved_kwh + self.grid_export_kwh + self.charge_kwh)
        )


def advance_electrical(
    battery: BatteryModel, stored_kwh: float, inputs: ElectricalInput
) -> ElectricalStep:
    """Apply zero-order-held powers and account for shortfall or curtailment."""
    _nonnegative(stored_kwh, "stored_kwh")
    if stored_kwh > battery.capacity_kwh:
        raise ValueError("initial energy is above battery capacity")
    duration = float(inputs.interval.duration_hours)
    gross_pv = inputs.pv_kw * duration
    requested_curtailment = min(gross_pv, inputs.pv_curtailment_kw * duration)
    pv = gross_pv - requested_curtailment
    load = inputs.load_kw * duration
    import_limit = inputs.grid_import_limit_kw * duration
    export_limit = inputs.grid_export_limit_kw * duration
    charge = min(
        inputs.battery_charge_kw * duration,
        battery.charge_limit_kw * duration,
        (battery.capacity_kwh - stored_kwh) / battery.charge_efficiency,
        max(0.0, pv + import_limit - load),
    )
    discharge = min(
        inputs.battery_discharge_kw * duration,
        battery.discharge_limit_kw * duration,
        max(0.0, stored_kwh - battery.reserve_kwh) * battery.discharge_efficiency,
        max(0.0, load + export_limit - pv),
    )
    next_stored = stored_kwh + charge * battery.charge_efficiency - discharge / battery.discharge_efficiency
    next_stored = min(battery.capacity_kwh, max(min(stored_kwh, battery.reserve_kwh), next_stored))
    battery_loss = charge * (1 - battery.charge_efficiency) + discharge * (1 / battery.discharge_efficiency - 1)
    net = load + charge - pv - discharge
    grid_import = min(import_limit, max(0.0, net))
    grid_export = min(export_limit, max(0.0, -net))
    unserved = max(0.0, net - grid_import)
    curtailed = requested_curtailment + max(0.0, -net - grid_export)
    step = ElectricalStep(
        inputs.interval, grid_import, grid_export, gross_pv, curtailed, load, unserved,
        charge, discharge, next_stored, battery_loss,
    )
    scale = max(gross_pv, load, charge, discharge, 1.0)
    if not isclose(step.bus_residual_kwh, 0.0, abs_tol=scale * 1e-12):
        raise ArithmeticError("simulation interval failed AC bus conservation")
    return step


def simulate_electrical(
    battery: BatteryModel, stored_kwh: float, inputs: tuple[ElectricalInput, ...]
) -> tuple[ElectricalStep, ...]:
    """Run a bounded trajectory of consecutive inputs, such as a seven-day replay."""
    if not 1 <= len(inputs) <= 10_080:
        raise ValueError("simulation needs between 1 and 10,080 steps")
    steps = []
    expected_start = inputs[0].interval.start
    for data in inputs:
        if data.interval.start != expected_start:
            raise ValueError("simulation intervals must be consecutive")
        step = advance_electrical(battery, stored_kwh, data)
        steps.append(step)
        stored_kwh = step.stored_kwh
        expected_start = data.interval.end
    return tuple(steps)
