"""Minimized wire contracts and independent Tier A feasibility verification for Tier B optimization."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite

from .temporal import TimeInterval, as_utc

S1_CAPABILITY = "s1_optimization"
S2_CAPABILITY = "s2_optimization"
THERMAL_CAL_CAPABILITY = "thermal_calibration"
MPC_BACKTEST_CAPABILITY = "mpc_backtest"
JOINT_LOAD_CAPABILITY = "joint_load_schedule"
S1_MAX_RESPONSE_BYTES = 128 * 1024
S2_MAX_RESPONSE_BYTES = 256 * 1024
_MAX_INTERVALS = 336
_BALANCE_TOL = 1e-4


@dataclass(frozen=True, slots=True)
class S1BatteryWire:
    capacity_kwh: float
    min_soc_kwh: float
    max_soc_kwh: float
    charge_efficiency: float
    discharge_efficiency: float
    max_power_kw: float

    def __post_init__(self) -> None:
        vals = (
            self.capacity_kwh, self.min_soc_kwh, self.max_soc_kwh,
            self.charge_efficiency, self.discharge_efficiency, self.max_power_kw,
        )
        if not all(type(v) in (int, float) and isfinite(v) for v in vals):
            raise ValueError("battery wire parameters must be finite numbers")
        if self.capacity_kwh <= 0 or not 0 <= self.min_soc_kwh <= self.max_soc_kwh <= self.capacity_kwh:
            raise ValueError("invalid battery capacity or SOC bounds")
        if not (0 < self.charge_efficiency <= 1 and 0 < self.discharge_efficiency <= 1):
            raise ValueError("battery efficiencies must be within (0, 1]")
        if self.max_power_kw < 0:
            raise ValueError("battery max power must be non-negative")

    def to_wire(self) -> dict[str, float]:
        return {
            "capacity_kwh": float(self.capacity_kwh),
            "min_soc_kwh": float(self.min_soc_kwh),
            "max_soc_kwh": float(self.max_soc_kwh),
            "charge_efficiency": float(self.charge_efficiency),
            "discharge_efficiency": float(self.discharge_efficiency),
            "max_power_kw": float(self.max_power_kw),
        }

    @classmethod
    def from_wire(cls, raw: object) -> S1BatteryWire:
        keys = {
            "capacity_kwh", "min_soc_kwh", "max_soc_kwh",
            "charge_efficiency", "discharge_efficiency", "max_power_kw",
        }
        if not isinstance(raw, dict) or set(raw) != keys:
            raise ValueError("invalid battery wire object")
        return cls(**{k: float(raw[k]) for k in keys})


@dataclass(frozen=True, slots=True)
class S1IntervalWire:
    interval: TimeInterval
    pv_kw: float
    load_kw: float
    max_import_kw: float
    max_export_kw: float
    import_rate: float
    export_rate: float

    def __post_init__(self) -> None:
        nums = (self.pv_kw, self.load_kw, self.max_import_kw, self.max_export_kw, self.import_rate, self.export_rate)
        if not all(type(v) in (int, float) and isfinite(v) for v in nums):
            raise ValueError("interval wire values must be finite numbers")
        if min(self.pv_kw, self.load_kw, self.max_import_kw, self.max_export_kw) < 0:
            raise ValueError("interval power and limit magnitudes must be non-negative")

    def to_wire(self) -> list[object]:
        return [
            self.interval.start.isoformat().replace("+00:00", "Z"),
            self.interval.end.isoformat().replace("+00:00", "Z"),
            float(self.pv_kw), float(self.load_kw),
            float(self.max_import_kw), float(self.max_export_kw),
            float(self.import_rate), float(self.export_rate),
        ]

    @classmethod
    def from_wire(cls, raw: object) -> S1IntervalWire:
        if not isinstance(raw, list) or len(raw) != 8:
            raise ValueError("invalid interval wire row")
        start = as_utc(datetime.fromisoformat(str(raw[0])))
        end = as_utc(datetime.fromisoformat(str(raw[1])))
        return cls(
            TimeInterval(start, end),
            float(raw[2]), float(raw[3]), float(raw[4]), float(raw[5]), float(raw[6]), float(raw[7]),
        )


@dataclass(frozen=True, slots=True)
class S1WireRequest:
    """Minimized S1 optimization input containing no entity IDs or personal location."""

    battery: S1BatteryWire
    initial_soc_kwh: float
    throughput_cost_per_kwh: float
    intervals: tuple[S1IntervalWire, ...]

    def __post_init__(self) -> None:
        if not 1 <= len(self.intervals) <= _MAX_INTERVALS:
            raise ValueError("S1 wire request requires 1 to 336 intervals")
        if type(self.initial_soc_kwh) not in (int, float) or not isfinite(self.initial_soc_kwh):
            raise ValueError("initial_soc_kwh must be finite")
        if not self.battery.min_soc_kwh <= self.initial_soc_kwh <= self.battery.max_soc_kwh:
            raise ValueError("initial_soc_kwh must be within battery SOC bounds")
        if type(self.throughput_cost_per_kwh) not in (int, float) or not isfinite(self.throughput_cost_per_kwh) or self.throughput_cost_per_kwh < 0:
            raise ValueError("throughput_cost_per_kwh must be finite and non-negative")
        for prev, curr in zip(self.intervals, self.intervals[1:]):
            if prev.interval.end != curr.interval.start:
                raise ValueError("S1 wire intervals must be contiguous")

    def to_wire(self) -> dict[str, object]:
        return {
            "battery": self.battery.to_wire(),
            "initial_soc_kwh": float(self.initial_soc_kwh),
            "throughput_cost_per_kwh": float(self.throughput_cost_per_kwh),
            "intervals": [row.to_wire() for row in self.intervals],
        }

    @classmethod
    def from_wire(cls, raw: object) -> S1WireRequest:
        keys = {"battery", "initial_soc_kwh", "throughput_cost_per_kwh", "intervals"}
        if not isinstance(raw, dict) or set(raw) != keys:
            raise ValueError("invalid S1 wire request")
        rows = raw["intervals"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= _MAX_INTERVALS:
            raise ValueError("invalid S1 wire intervals")
        return cls(
            S1BatteryWire.from_wire(raw["battery"]),
            float(raw["initial_soc_kwh"]),
            float(raw["throughput_cost_per_kwh"]),
            tuple(S1IntervalWire.from_wire(item) for item in rows),
        )


@dataclass(frozen=True, slots=True)
class S1WireResult:
    status: str
    objective: float | None
    relaxed_bound: float | None
    mip_gap: float | None
    termination_reason: str
    charge_kw: tuple[float, ...]
    discharge_kw: tuple[float, ...]
    grid_import_kw: tuple[float, ...]
    grid_export_kw: tuple[float, ...]
    curtailed_kw: tuple[float, ...]
    soc_kwh: tuple[float, ...]
    duration_ms: float

    def to_wire(self) -> dict[str, object]:
        return {
            "status": self.status,
            "objective": self.objective,
            "relaxed_bound": self.relaxed_bound,
            "mip_gap": self.mip_gap,
            "termination_reason": self.termination_reason,
            "charge_kw": list(self.charge_kw),
            "discharge_kw": list(self.discharge_kw),
            "grid_import_kw": list(self.grid_import_kw),
            "grid_export_kw": list(self.grid_export_kw),
            "curtailed_kw": list(self.curtailed_kw),
            "soc_kwh": list(self.soc_kwh),
            "duration_ms": self.duration_ms,
        }


def _check_float_series(raw: object, expected_len: int, field: str) -> tuple[float, ...]:
    if not isinstance(raw, list) or len(raw) != expected_len:
        raise ValueError(f"{field} has unexpected length")
    values = []
    for item in raw:
        if type(item) not in (int, float) or not isfinite(item):
            raise ValueError(f"{field} contains non-finite value")
        values.append(float(item))
    return tuple(values)


def verify_s1_wire_result(raw: object, request: S1WireRequest) -> S1WireResult:
    """Independently verify physical bounds, energy balance, and non-simultaneity."""
    keys = {
        "status", "objective", "relaxed_bound", "mip_gap", "termination_reason",
        "charge_kw", "discharge_kw", "grid_import_kw", "grid_export_kw", "curtailed_kw", "soc_kwh", "duration_ms",
    }
    if not isinstance(raw, dict) or set(raw) != keys:
        raise ValueError("invalid S1 wire result envelope")
    n = len(request.intervals)
    status = str(raw["status"])
    if status not in {"optimal", "feasible", "feasible_limit", "limit_reached", "infeasible", "relaxation_only"}:
        raise ValueError("unsupported S1 solver status")
    charge = _check_float_series(raw["charge_kw"], n, "charge_kw")
    discharge = _check_float_series(raw["discharge_kw"], n, "discharge_kw")
    grid_in = _check_float_series(raw["grid_import_kw"], n, "grid_import_kw")
    grid_out = _check_float_series(raw["grid_export_kw"], n, "grid_export_kw")
    curtailed = _check_float_series(raw["curtailed_kw"], n, "curtailed_kw")
    soc = _check_float_series(raw["soc_kwh"], n, "soc_kwh")
    bat = request.battery
    prev_soc = request.initial_soc_kwh

    if status != "infeasible":
        for i, row in enumerate(request.intervals):
            dt = float(row.interval.duration_hours)
            if (
                charge[i] < -_BALANCE_TOL or discharge[i] < -_BALANCE_TOL
                or grid_in[i] < -_BALANCE_TOL or grid_out[i] < -_BALANCE_TOL
                or curtailed[i] < -_BALANCE_TOL
            ):
                raise ValueError("negative directed power flow in worker S1 result")
            if curtailed[i] > row.pv_kw + _BALANCE_TOL:
                raise ValueError("curtailed power exceeds available PV in worker S1 result")
            if charge[i] > bat.max_power_kw + _BALANCE_TOL or discharge[i] > bat.max_power_kw + _BALANCE_TOL:
                raise ValueError("battery power limit violated in worker S1 result")
            if charge[i] > _BALANCE_TOL and discharge[i] > _BALANCE_TOL:
                raise ValueError("simultaneous charge and discharge in worker S1 result")
            if grid_in[i] > row.max_import_kw + _BALANCE_TOL or grid_out[i] > row.max_export_kw + _BALANCE_TOL:
                raise ValueError("grid power limit violated in worker S1 result")
            expected_soc = prev_soc + dt * (
                charge[i] * bat.charge_efficiency - discharge[i] / bat.discharge_efficiency
            )
            if abs(soc[i] - expected_soc) > _BALANCE_TOL:
                raise ValueError("battery SOC conservation violated in worker S1 result")
            if soc[i] < bat.min_soc_kwh - _BALANCE_TOL or soc[i] > bat.max_soc_kwh + _BALANCE_TOL:
                raise ValueError("battery SOC bounds violated in worker S1 result")
            supply = row.pv_kw + discharge[i] + grid_in[i]
            demand = row.load_kw + charge[i] + grid_out[i] + curtailed[i]
            if abs(supply - demand) > _BALANCE_TOL:
                raise ValueError("bus power balance violated in worker S1 result")
            prev_soc = soc[i]

    def _opt_float(key: str) -> float | None:
        val = raw[key]
        if val is None:
            return None
        if type(val) not in (int, float) or not isfinite(val):
            raise ValueError(f"{key} must be finite or null")
        return float(val)

    duration_ms = float(raw["duration_ms"])
    if not isfinite(duration_ms) or duration_ms < 0:
        raise ValueError("invalid worker duration_ms")
    return S1WireResult(
        status=status,
        objective=_opt_float("objective"),
        relaxed_bound=_opt_float("relaxed_bound"),
        mip_gap=_opt_float("mip_gap"),
        termination_reason=str(raw["termination_reason"])[:64],
        charge_kw=charge,
        discharge_kw=discharge,
        grid_import_kw=grid_in,
        grid_export_kw=grid_out,
        curtailed_kw=curtailed,
        soc_kwh=soc,
        duration_ms=duration_ms,
    )


def decode_thermal_calibration_input(raw: object) -> list[tuple[float, float, float, float]]:
    """Decode minimized [indoor_c, outdoor_c, heat_kw, dt_hours] samples."""
    if not isinstance(raw, dict) or set(raw) != {"samples"}:
        raise ValueError("thermal calibration requires a samples field")
    samples = raw["samples"]
    if not isinstance(samples, list) or not 3 <= len(samples) <= 2016:
        raise ValueError("thermal calibration requires 3 to 2016 samples")
    parsed: list[tuple[float, float, float, float]] = []
    for row in samples:
        if not isinstance(row, list) or len(row) != 4:
            raise ValueError("thermal sample must be [indoor_c, outdoor_c, heat_kw, dt_hours]")
        vals = tuple(float(v) for v in row)
        if not all(isfinite(v) for v in vals) or vals[3] <= 0 or vals[2] < 0:
            raise ValueError("invalid thermal sample values")
        parsed.append(vals)  # type: ignore[arg-type]
    return parsed


@dataclass(frozen=True, slots=True)
class ThermalCalibrationResult:
    resistance_c_per_kw: float
    capacitance_kwh_per_c: float
    samples: int

    @classmethod
    def from_wire(cls, raw: object) -> ThermalCalibrationResult:
        if not isinstance(raw, dict) or set(raw) != {"resistance_c_per_kw", "capacitance_kwh_per_c", "samples"}:
            raise ValueError("invalid thermal calibration result")
        r_val = float(raw["resistance_c_per_kw"])
        c_val = float(raw["capacitance_kwh_per_c"])
        samples = int(raw["samples"])
        if not (isfinite(r_val) and r_val > 0 and isfinite(c_val) and c_val > 0 and samples >= 3):
            raise ValueError("thermal calibration values out of physical range")
        return cls(r_val, c_val, samples)


@dataclass(frozen=True, slots=True)
class S2WireInterval:
    electrical: S1IntervalWire
    outdoor_c: float
    indoor_min_c: float
    indoor_max_c: float
    tank_min_c: float
    tank_max_c: float
    water_draw_l: float = 0.0
    solar_kw: float = 0.0
    internal_kw: float = 0.0
    heat_pump_available: bool = True

    def __post_init__(self) -> None:
        nums = (
            self.outdoor_c, self.indoor_min_c, self.indoor_max_c,
            self.tank_min_c, self.tank_max_c, self.water_draw_l, self.solar_kw, self.internal_kw,
        )
        if not all(type(v) in (int, float) and isfinite(v) for v in nums):
            raise ValueError("S2 interval values must be finite numbers")
        if self.indoor_min_c > self.indoor_max_c or self.tank_min_c > self.tank_max_c:
            raise ValueError("S2 temperature bounds inverted")
        if min(self.water_draw_l, self.solar_kw, self.internal_kw) < 0:
            raise ValueError("S2 draw and heat gains must be non-negative")

    def to_wire(self) -> dict[str, object]:
        return {
            "electrical": self.electrical.to_wire(),
            "outdoor_c": float(self.outdoor_c),
            "indoor_min_c": float(self.indoor_min_c),
            "indoor_max_c": float(self.indoor_max_c),
            "tank_min_c": float(self.tank_min_c),
            "tank_max_c": float(self.tank_max_c),
            "water_draw_l": float(self.water_draw_l),
            "solar_kw": float(self.solar_kw),
            "internal_kw": float(self.internal_kw),
            "heat_pump_available": bool(self.heat_pump_available),
        }

    @classmethod
    def from_wire(cls, raw: object) -> S2WireInterval:
        keys = {
            "electrical", "outdoor_c", "indoor_min_c", "indoor_max_c",
            "tank_min_c", "tank_max_c", "water_draw_l", "solar_kw", "internal_kw", "heat_pump_available",
        }
        if not isinstance(raw, dict) or set(raw) != keys:
            raise ValueError("invalid S2 wire interval")
        return cls(
            S1IntervalWire.from_wire(raw["electrical"]),
            float(raw["outdoor_c"]), float(raw["indoor_min_c"]), float(raw["indoor_max_c"]),
            float(raw["tank_min_c"]), float(raw["tank_max_c"]),
            float(raw["water_draw_l"]), float(raw["solar_kw"]), float(raw["internal_kw"]),
            bool(raw["heat_pump_available"]),
        )


@dataclass(frozen=True, slots=True)
class S2WireRequest:
    battery: S1BatteryWire
    building_r_k_per_kw: float
    building_c_kwh_per_k: float
    tank_volume_l: float
    tank_r_k_per_kw: float
    tank_c_kwh_per_k: float
    tank_ambient_c: float
    water_inlet_c: float
    hp_electrical_kw: float
    hp_space_cop: float
    hp_water_cop: float
    hp_min_runtime_min: int
    hp_min_downtime_min: int
    initial_soc_kwh: float
    initial_indoor_c: float
    initial_tank_c: float
    initial_hp_mode: str
    throughput_cost_per_kwh: float
    intervals: tuple[S2WireInterval, ...]
    rolling_mpc_window: int | None = None

    def __post_init__(self) -> None:
        if not 1 <= len(self.intervals) <= _MAX_INTERVALS:
            raise ValueError("S2 wire request requires 1 to 336 intervals")
        if self.initial_hp_mode not in {"off", "space", "hot_water"}:
            raise ValueError("invalid initial_hp_mode")
        positives = (
            self.building_r_k_per_kw, self.building_c_kwh_per_k, self.tank_volume_l,
            self.tank_r_k_per_kw, self.tank_c_kwh_per_k, self.hp_electrical_kw,
            self.hp_space_cop, self.hp_water_cop,
        )
        if not all(type(v) in (int, float) and isfinite(v) and v > 0 for v in positives):
            raise ValueError("S2 physical parameters must be finite positive numbers")
        if self.hp_min_runtime_min < 0 or self.hp_min_downtime_min < 0:
            raise ValueError("S2 dwell times must be non-negative")
        if self.rolling_mpc_window is not None and (type(self.rolling_mpc_window) is not int or self.rolling_mpc_window < 1):
            raise ValueError("rolling_mpc_window must be a positive integer")
        if not self.battery.min_soc_kwh <= self.initial_soc_kwh <= self.battery.max_soc_kwh:
            raise ValueError("initial_soc_kwh must be within battery bounds")

    def to_wire(self) -> dict[str, object]:
        return {
            "battery": self.battery.to_wire(),
            "building_r_k_per_kw": float(self.building_r_k_per_kw),
            "building_c_kwh_per_k": float(self.building_c_kwh_per_k),
            "tank_volume_l": float(self.tank_volume_l),
            "tank_r_k_per_kw": float(self.tank_r_k_per_kw),
            "tank_c_kwh_per_k": float(self.tank_c_kwh_per_k),
            "tank_ambient_c": float(self.tank_ambient_c),
            "water_inlet_c": float(self.water_inlet_c),
            "hp_electrical_kw": float(self.hp_electrical_kw),
            "hp_space_cop": float(self.hp_space_cop),
            "hp_water_cop": float(self.hp_water_cop),
            "hp_min_runtime_min": int(self.hp_min_runtime_min),
            "hp_min_downtime_min": int(self.hp_min_downtime_min),
            "initial_soc_kwh": float(self.initial_soc_kwh),
            "initial_indoor_c": float(self.initial_indoor_c),
            "initial_tank_c": float(self.initial_tank_c),
            "initial_hp_mode": self.initial_hp_mode,
            "throughput_cost_per_kwh": float(self.throughput_cost_per_kwh),
            "intervals": [item.to_wire() for item in self.intervals],
            "rolling_mpc_window": self.rolling_mpc_window,
        }

    @classmethod
    def from_wire(cls, raw: object) -> S2WireRequest:
        keys = {
            "battery", "building_r_k_per_kw", "building_c_kwh_per_k", "tank_volume_l",
            "tank_r_k_per_kw", "tank_c_kwh_per_k", "tank_ambient_c", "water_inlet_c",
            "hp_electrical_kw", "hp_space_cop", "hp_water_cop", "hp_min_runtime_min",
            "hp_min_downtime_min", "initial_soc_kwh", "initial_indoor_c", "initial_tank_c",
            "initial_hp_mode", "throughput_cost_per_kwh", "intervals", "rolling_mpc_window",
        }
        if not isinstance(raw, dict) or set(raw) != keys:
            raise ValueError("invalid S2 wire request envelope")
        rows = raw["intervals"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= _MAX_INTERVALS:
            raise ValueError("invalid S2 wire intervals")
        window = raw["rolling_mpc_window"]
        return cls(
            battery=S1BatteryWire.from_wire(raw["battery"]),
            building_r_k_per_kw=float(raw["building_r_k_per_kw"]),
            building_c_kwh_per_k=float(raw["building_c_kwh_per_k"]),
            tank_volume_l=float(raw["tank_volume_l"]),
            tank_r_k_per_kw=float(raw["tank_r_k_per_kw"]),
            tank_c_kwh_per_k=float(raw["tank_c_kwh_per_k"]),
            tank_ambient_c=float(raw["tank_ambient_c"]),
            water_inlet_c=float(raw["water_inlet_c"]),
            hp_electrical_kw=float(raw["hp_electrical_kw"]),
            hp_space_cop=float(raw["hp_space_cop"]),
            hp_water_cop=float(raw["hp_water_cop"]),
            hp_min_runtime_min=int(raw["hp_min_runtime_min"]),
            hp_min_downtime_min=int(raw["hp_min_downtime_min"]),
            initial_soc_kwh=float(raw["initial_soc_kwh"]),
            initial_indoor_c=float(raw["initial_indoor_c"]),
            initial_tank_c=float(raw["initial_tank_c"]),
            initial_hp_mode=str(raw["initial_hp_mode"]),
            throughput_cost_per_kwh=float(raw["throughput_cost_per_kwh"]),
            intervals=tuple(S2WireInterval.from_wire(item) for item in rows),
            rolling_mpc_window=int(window) if window is not None else None,
        )


@dataclass(frozen=True, slots=True)
class S2WireResult:
    status: str
    objective: float | None
    absolute_gap: float | None
    mip_gap: float | None
    termination_reason: str
    modes: tuple[str, ...]
    indoor_c: tuple[float, ...]
    tank_c: tuple[float, ...]
    soc_kwh: tuple[float, ...]
    duration_ms: float

    def to_wire(self) -> dict[str, object]:
        return {
            "status": self.status,
            "objective": self.objective,
            "absolute_gap": self.absolute_gap,
            "mip_gap": self.mip_gap,
            "termination_reason": self.termination_reason,
            "modes": list(self.modes),
            "indoor_c": list(self.indoor_c),
            "tank_c": list(self.tank_c),
            "soc_kwh": list(self.soc_kwh),
            "duration_ms": self.duration_ms,
        }


def verify_s2_wire_result(raw: object, request: S2WireRequest) -> S2WireResult:
    keys = {
        "status", "objective", "absolute_gap", "mip_gap", "termination_reason",
        "modes", "indoor_c", "tank_c", "soc_kwh", "duration_ms",
    }
    if not isinstance(raw, dict) or set(raw) != keys:
        raise ValueError("invalid S2 wire result envelope")
    n = len(request.intervals)
    status = str(raw["status"])
    if status not in {"optimal", "feasible", "feasible_limit", "limit_reached", "infeasible", "invalid_solution"}:
        raise ValueError("unsupported S2 solver status")
    modes_raw = raw["modes"]
    if not isinstance(modes_raw, list) or len(modes_raw) != n or any(m not in {"off", "space", "hot_water"} for m in modes_raw):
        raise ValueError("invalid S2 mode schedule")
    indoor = _check_float_series(raw["indoor_c"], n, "indoor_c")
    tank = _check_float_series(raw["tank_c"], n, "tank_c")
    soc = _check_float_series(raw["soc_kwh"], n, "soc_kwh")
    if status in {"optimal", "feasible", "feasible_limit"}:
        for i, item in enumerate(request.intervals):
            if not (item.indoor_min_c - 1e-3 <= indoor[i] <= item.indoor_max_c + 1e-3):
                raise ValueError("S2 indoor temperature band violated")
            if not (item.tank_min_c - 1e-3 <= tank[i] <= item.tank_max_c + 1e-3):
                raise ValueError("S2 tank temperature band violated")
            if not (request.battery.min_soc_kwh - _BALANCE_TOL <= soc[i] <= request.battery.max_soc_kwh + _BALANCE_TOL):
                raise ValueError("S2 battery SOC bounds violated")

    def _opt_float(key: str) -> float | None:
        val = raw[key]
        if val is None:
            return None
        if type(val) not in (int, float) or not isfinite(val):
            raise ValueError(f"{key} must be finite or null")
        return float(val)

    duration_ms = float(raw["duration_ms"])
    if not isfinite(duration_ms) or duration_ms < 0:
        raise ValueError("invalid S2 duration_ms")
    return S2WireResult(
        status=status,
        objective=_opt_float("objective"),
        absolute_gap=_opt_float("absolute_gap"),
        mip_gap=_opt_float("mip_gap"),
        termination_reason=str(raw["termination_reason"])[:64],
        modes=tuple(str(m) for m in modes_raw),
        indoor_c=indoor,
        tank_c=tank,
        soc_kwh=soc,
        duration_ms=duration_ms,
    )


@dataclass(frozen=True, slots=True)
class MpcBacktestResult:
    steps: int
    idle_cost: float
    self_consumption_cost: float
    mpc_cost: float
    savings_vs_idle: float
    savings_vs_self_consumption: float
    duration_ms: float

    def to_wire(self) -> dict[str, float | int]:
        return {
            "steps": self.steps,
            "idle_cost": self.idle_cost,
            "self_consumption_cost": self.self_consumption_cost,
            "mpc_cost": self.mpc_cost,
            "savings_vs_idle": self.savings_vs_idle,
            "savings_vs_self_consumption": self.savings_vs_self_consumption,
            "duration_ms": self.duration_ms,
        }

    @classmethod
    def from_wire(cls, raw: object) -> MpcBacktestResult:
        keys = {
            "steps", "idle_cost", "self_consumption_cost", "mpc_cost",
            "savings_vs_idle", "savings_vs_self_consumption", "duration_ms",
        }
        if not isinstance(raw, dict) or set(raw) != keys:
            raise ValueError("invalid MPC backtest result")
        steps = int(raw["steps"])
        vals = [float(raw[k]) for k in keys if k != "steps"]
        if steps < 1 or not all(isfinite(v) for v in vals):
            raise ValueError("invalid MPC backtest numeric values")
        return cls(
            steps=steps,
            idle_cost=float(raw["idle_cost"]),
            self_consumption_cost=float(raw["self_consumption_cost"]),
            mpc_cost=float(raw["mpc_cost"]),
            savings_vs_idle=float(raw["savings_vs_idle"]),
            savings_vs_self_consumption=float(raw["savings_vs_self_consumption"]),
            duration_ms=float(raw["duration_ms"]),
        )


@dataclass(frozen=True, slots=True)
class JointLoadWireRequest:
    s1_request: S1WireRequest
    load_settings: dict[str, object]

    def to_wire(self) -> dict[str, object]:
        return {"s1_request": self.s1_request.to_wire(), "load_settings": self.load_settings}

    @classmethod
    def from_wire(cls, raw: object) -> JointLoadWireRequest:
        if not isinstance(raw, dict) or set(raw) != {"s1_request", "load_settings"}:
            raise ValueError("invalid joint load wire request")
        if not isinstance(raw["load_settings"], dict):
            raise ValueError("load_settings must be an object")
        return cls(S1WireRequest.from_wire(raw["s1_request"]), dict(raw["load_settings"]))


@dataclass(frozen=True, slots=True)
class JointLoadWireResult:
    status: str
    objective: float | None
    mip_gap: float | None
    runs: tuple[tuple[str, tuple[int, ...]], ...]
    duration_ms: float

    def to_wire(self) -> dict[str, object]:
        return {
            "status": self.status,
            "objective": self.objective,
            "mip_gap": self.mip_gap,
            "runs": [[dev_id, list(slots)] for dev_id, slots in self.runs],
            "duration_ms": self.duration_ms,
        }

    @classmethod
    def from_wire(cls, raw: object) -> JointLoadWireResult:
        keys = {"status", "objective", "mip_gap", "runs", "duration_ms"}
        if not isinstance(raw, dict) or set(raw) != keys:
            raise ValueError("invalid joint load wire result")
        runs_raw = raw["runs"]
        if not isinstance(runs_raw, list):
            raise ValueError("runs must be a list")
        runs = tuple((str(pair[0]), tuple(int(s) for s in pair[1])) for pair in runs_raw)
        obj = raw["objective"]
        gap = raw["mip_gap"]
        return cls(
            status=str(raw["status"]),
            objective=float(obj) if obj is not None else None,
            mip_gap=float(gap) if gap is not None else None,
            runs=runs,
            duration_ms=float(raw["duration_ms"]),
        )
