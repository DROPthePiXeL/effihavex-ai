"""Battery health tracking, degradation economics, and wear-aware cycling thresholds."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from math import isfinite

from .engineering import finite_decimal


class SohSource(StrEnum):
    BMS_REPORTED = "bms_reported"
    MEASURED_CAPACITY = "measured_capacity"
    MODEL_ESTIMATED = "model_estimated"
    UNAVAILABLE = "unavailable"


class ValueProvenance(StrEnum):
    MEASURED = "measured"
    REPORTED = "reported"
    ESTIMATED = "estimated"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class BmsTelemetry:
    """Optional validated BMS readings with explicit per-field provenance (never fabricated)."""

    soc_pct: float | None = None
    bms_soh_pct: float | None = None
    voltage_v: float | None = None
    current_a: float | None = None
    power_kw: float | None = None
    temperature_c: float | None = None
    cycle_count: int | None = None
    available_capacity_kwh: float | None = None
    charge_limit_kw: float | None = None
    discharge_limit_kw: float | None = None

    def __post_init__(self) -> None:
        if self.soc_pct is not None and (not isfinite(self.soc_pct) or not 0.0 <= self.soc_pct <= 100.0):
            raise ValueError("soc_pct must be within [0, 100]")
        if self.bms_soh_pct is not None and (not isfinite(self.bms_soh_pct) or not 0.0 <= self.bms_soh_pct <= 120.0):
            raise ValueError("bms_soh_pct must be within [0, 120]")
        if self.voltage_v is not None and (not isfinite(self.voltage_v) or not 0.0 < self.voltage_v <= 2000.0):
            raise ValueError("voltage_v out of range")
        if self.current_a is not None and (not isfinite(self.current_a) or abs(self.current_a) > 2000.0):
            raise ValueError("current_a out of range")
        if self.power_kw is not None and (not isfinite(self.power_kw) or abs(self.power_kw) > 5000.0):
            raise ValueError("power_kw out of range")
        if self.temperature_c is not None and (not isfinite(self.temperature_c) or not -40.0 <= self.temperature_c <= 100.0):
            raise ValueError("temperature_c out of range")
        if self.cycle_count is not None and (type(self.cycle_count) is not int or self.cycle_count < 0):
            raise ValueError("cycle_count must be a non-negative integer")
        for key in ("available_capacity_kwh", "charge_limit_kw", "discharge_limit_kw"):
            val = getattr(self, key)
            if val is not None and (not isfinite(val) or val < 0.0):
                raise ValueError(f"{key} must be finite and non-negative")

    def provenance(self) -> dict[str, str]:
        return {
            "soc_pct": ValueProvenance.REPORTED.value if self.soc_pct is not None else ValueProvenance.UNAVAILABLE.value,
            "bms_soh_pct": ValueProvenance.REPORTED.value if self.bms_soh_pct is not None else ValueProvenance.UNAVAILABLE.value,
            "voltage_v": ValueProvenance.MEASURED.value if self.voltage_v is not None else ValueProvenance.UNAVAILABLE.value,
            "current_a": ValueProvenance.MEASURED.value if self.current_a is not None else ValueProvenance.UNAVAILABLE.value,
            "power_kw": ValueProvenance.MEASURED.value if self.power_kw is not None else ValueProvenance.UNAVAILABLE.value,
            "temperature_c": ValueProvenance.MEASURED.value if self.temperature_c is not None else ValueProvenance.UNAVAILABLE.value,
            "cycle_count": ValueProvenance.REPORTED.value if self.cycle_count is not None else ValueProvenance.UNAVAILABLE.value,
            "available_capacity_kwh": ValueProvenance.REPORTED.value if self.available_capacity_kwh is not None else ValueProvenance.UNAVAILABLE.value,
            "charge_limit_kw": ValueProvenance.REPORTED.value if self.charge_limit_kw is not None else ValueProvenance.UNAVAILABLE.value,
            "discharge_limit_kw": ValueProvenance.REPORTED.value if self.discharge_limit_kw is not None else ValueProvenance.UNAVAILABLE.value,
        }

    def as_dict(self) -> dict[str, object]:
        return {
            "values": {
                "soc_pct": self.soc_pct,
                "bms_soh_pct": self.bms_soh_pct,
                "voltage_v": self.voltage_v,
                "current_a": self.current_a,
                "power_kw": self.power_kw,
                "temperature_c": self.temperature_c,
                "cycle_count": self.cycle_count,
                "available_capacity_kwh": self.available_capacity_kwh,
                "charge_limit_kw": self.charge_limit_kw,
                "discharge_limit_kw": self.discharge_limit_kw,
            },
            "provenance": self.provenance(),
        }


class BatteryChemistry(StrEnum):
    LFP = "lfp"
    NMC = "nmc"
    NCA = "nca"
    LEAD_ACID = "lead_acid"
    UNKNOWN = "unknown"


_DEFAULT_CYCLE_LIFE = {
    BatteryChemistry.LFP: 4000,
    BatteryChemistry.NMC: 1500,
    BatteryChemistry.NCA: 1200,
    BatteryChemistry.LEAD_ACID: 600,
    BatteryChemistry.UNKNOWN: 1500,
}


@dataclass(frozen=True, slots=True)
class BatteryHealthPolicy:
    nominal_capacity_kwh: Decimal
    chemistry: BatteryChemistry = BatteryChemistry.LFP
    replacement_cost_per_kwh: Decimal = Decimal("1200")
    end_of_life_soh_pct: Decimal = Decimal("80")
    rated_cycles: int | None = None
    optimal_temp_min_c: float = 15.0
    optimal_temp_max_c: float = 30.0

    def __post_init__(self) -> None:
        cap = finite_decimal(self.nominal_capacity_kwh)
        cost = finite_decimal(self.replacement_cost_per_kwh)
        eol = finite_decimal(self.end_of_life_soh_pct)
        if cap <= 0 or cost < 0 or not 0 < eol < 100:
            raise ValueError("invalid battery health policy capacity, cost or EOL threshold")
        chem = BatteryChemistry(self.chemistry)
        cycles = self.rated_cycles if self.rated_cycles is not None else _DEFAULT_CYCLE_LIFE[chem]
        if type(cycles) is not int or cycles < 1:
            raise ValueError("rated_cycles must be a positive integer")
        if not (isfinite(self.optimal_temp_min_c) and isfinite(self.optimal_temp_max_c)
                and self.optimal_temp_min_c < self.optimal_temp_max_c):
            raise ValueError("invalid optimal temperature range")
        object.__setattr__(self, "nominal_capacity_kwh", cap)
        object.__setattr__(self, "chemistry", chem)
        object.__setattr__(self, "replacement_cost_per_kwh", cost)
        object.__setattr__(self, "end_of_life_soh_pct", eol)
        object.__setattr__(self, "rated_cycles", cycles)

    @property
    def wear_cost_per_kwh_throughput(self) -> Decimal:
        """Amortized replacement cost per kWh of battery throughput to EOL."""
        assert self.rated_cycles is not None
        usable_fraction = (Decimal(100) - self.end_of_life_soh_pct) / Decimal(100)
        # One full cycle equals 2 * capacity_kwh total throughput (charge + discharge).
        lifetime_throughput = Decimal(2) * self.nominal_capacity_kwh * Decimal(self.rated_cycles)
        # Scale by replacement cost of nominal capacity.
        total_cost = self.nominal_capacity_kwh * self.replacement_cost_per_kwh
        return (total_cost / lifetime_throughput) if lifetime_throughput > 0 and usable_fraction > 0 else Decimal(0)


@dataclass(frozen=True, slots=True)
class BatteryHealthSnapshot:
    charge_throughput_kwh: Decimal
    discharge_throughput_kwh: Decimal
    equivalent_full_cycles: Decimal
    dod_histogram: dict[str, int]
    temp_exposure_hours: dict[str, float]
    soh_percent: Decimal | None
    soh_source: SohSource
    wear_cost_per_kwh: Decimal
    estimated_remaining_cycles: Decimal | None
    uncertainty_note: str


def compute_battery_health(
    policy: BatteryHealthPolicy,
    *,
    charge_throughput_kwh: Decimal | float | int,
    discharge_throughput_kwh: Decimal | float | int,
    dod_samples_pct: Sequence[float] = (),
    temp_samples_c: Sequence[tuple[float, float]] = (),  # (temp_c, hours)
    bms_soh_pct: Decimal | float | int | None = None,
    measured_capacity_kwh: Decimal | float | int | None = None,
) -> BatteryHealthSnapshot:
    """Compute EFC, DOD exposure, thermal exposure, and honest SOH provenance."""
    chg = finite_decimal(charge_throughput_kwh)
    dis = finite_decimal(discharge_throughput_kwh)
    if chg < 0 or dis < 0:
        raise ValueError("battery throughput must be non-negative")
    total_throughput = chg + dis
    efc = total_throughput / (Decimal(2) * policy.nominal_capacity_kwh)

    bins = {"0_20": 0, "20_50": 0, "50_80": 0, "80_100": 0}
    for dod in dod_samples_pct:
        if not isfinite(dod) or not 0 <= dod <= 100:
            continue
        if dod < 20:
            bins["0_20"] += 1
        elif dod < 50:
            bins["20_50"] += 1
        elif dod < 80:
            bins["50_80"] += 1
        else:
            bins["80_100"] += 1

    exposure = {"below_optimal": 0.0, "optimal": 0.0, "above_optimal": 0.0}
    for temp_c, hours in temp_samples_c:
        if not isfinite(temp_c) or not isfinite(hours) or hours < 0:
            continue
        if temp_c < policy.optimal_temp_min_c:
            exposure["below_optimal"] += hours
        elif temp_c > policy.optimal_temp_max_c:
            exposure["above_optimal"] += hours
        else:
            exposure["optimal"] += hours

    # Never mislabel estimated SOH as measured or BMS-reported.
    soh_pct: Decimal | None
    source: SohSource
    note: str
    if measured_capacity_kwh is not None:
        m_cap = finite_decimal(measured_capacity_kwh)
        if m_cap <= 0:
            raise ValueError("measured_capacity_kwh must be positive")
        soh_pct = min(Decimal(120), (m_cap / policy.nominal_capacity_kwh) * Decimal(100))
        source = SohSource.MEASURED_CAPACITY
        note = "Derived from full capacity measurement."
    elif bms_soh_pct is not None:
        bms = finite_decimal(bms_soh_pct)
        if not 0 <= bms <= 120:
            raise ValueError("bms_soh_pct must be within [0, 120]")
        soh_pct = bms
        source = SohSource.BMS_REPORTED
        note = "Reported by battery BMS; accuracy depends on cell calibration."
    elif total_throughput > 0 and policy.rated_cycles is not None:
        loss_pct = (Decimal(100) - policy.end_of_life_soh_pct) * (efc / Decimal(policy.rated_cycles))
        soh_pct = max(Decimal(0), Decimal(100) - loss_pct)
        source = SohSource.MODEL_ESTIMATED
        note = "Model estimate from throughput only; excludes calendar aging."
    else:
        soh_pct = None
        source = SohSource.UNAVAILABLE
        note = "Insufficient data to report SOH."

    remaining = max(Decimal(0), Decimal(policy.rated_cycles or 0) - efc) if policy.rated_cycles else None
    return BatteryHealthSnapshot(
        charge_throughput_kwh=chg,
        discharge_throughput_kwh=dis,
        equivalent_full_cycles=efc,
        dod_histogram=bins,
        temp_exposure_hours=exposure,
        soh_percent=soh_pct,
        soh_source=source,
        wear_cost_per_kwh=policy.wear_cost_per_kwh_throughput,
        estimated_remaining_cycles=remaining,
        uncertainty_note=note,
    )


def is_cycle_economical(
    *,
    charge_price_per_kwh: Decimal | float | int,
    discharge_value_per_kwh: Decimal | float | int,
    round_trip_efficiency: Decimal | float | int,
    wear_cost_per_kwh_throughput: Decimal | float | int,
    min_margin_per_kwh: Decimal | float | int = Decimal("0.02"),
) -> bool:
    """Return True only when expected arbitrage/self-consumption gain beats losses and wear."""
    c_price = finite_decimal(charge_price_per_kwh)
    d_val = finite_decimal(discharge_value_per_kwh)
    rt_eff = finite_decimal(round_trip_efficiency)
    wear = finite_decimal(wear_cost_per_kwh_throughput)
    margin = finite_decimal(min_margin_per_kwh)
    if not 0 < rt_eff <= 1 or wear < 0 or margin < 0:
        raise ValueError("invalid economic cycling parameters")
    # 1 kWh discharged requires 1/rt_eff kWh charged and accrues (1 + 1/rt_eff) kWh throughput.
    cost_per_discharged_kwh = (c_price / rt_eff) + wear * (Decimal(1) + Decimal(1) / rt_eff)
    return (d_val - cost_per_discharged_kwh) >= margin
