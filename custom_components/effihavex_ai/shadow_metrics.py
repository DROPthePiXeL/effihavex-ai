"""Replay a frozen, non-actuating proposal against an independent hourly device meter."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from typing import TypedDict

from .ehx_core.flexible_plan import _NUMERATOR_PRECISION, _cost_text, _price_hour, _text
from .ehx_core.tariff_forecast import ForecastPriceWindow
from .ehx_core.tariff_rates import PriceSource, PriceSourceMode
from .ehx_core.temporal import TimeInterval, as_utc

_HOUR = timedelta(hours=1)
_ZERO = Decimal(0)


@dataclass(frozen=True, slots=True)
class EnergyEquivalencePolicy:
    """Explicit tolerance for comparing actual vs. proposed device energy."""

    abs_tolerance_kwh: Decimal = _ZERO
    rel_tolerance: Decimal = _ZERO
    meter_accuracy_class: str = "exact"

    def __post_init__(self) -> None:
        abs_tol = Decimal(self.abs_tolerance_kwh)
        rel_tol = Decimal(self.rel_tolerance)
        if (
            not abs_tol.is_finite() or not rel_tol.is_finite()
            or abs_tol < 0 or rel_tol < 0 or rel_tol > Decimal("0.05")
        ):
            raise ValueError("invalid energy equivalence tolerance")
        object.__setattr__(self, "abs_tolerance_kwh", abs_tol)
        object.__setattr__(self, "rel_tolerance", rel_tol)

    @classmethod
    def exact(cls) -> "EnergyEquivalencePolicy":
        return cls(_ZERO, _ZERO, "exact")

    @classmethod
    def for_meter_class(cls, meter_class: str) -> "EnergyEquivalencePolicy":
        presets = {
            "exact": (_ZERO, _ZERO),
            "class_0_5": (Decimal("0.002"), Decimal("0.005")),
            "class_1": (Decimal("0.005"), Decimal("0.01")),
            "class_2": (Decimal("0.01"), Decimal("0.02")),
        }
        if meter_class not in presets:
            raise ValueError(f"unsupported meter accuracy class: {meter_class}")
        abs_tol, rel_tol = presets[meter_class]
        return cls(abs_tol, rel_tol, meter_class)

    def tolerance_kwh(self, proposed_kwh: Decimal) -> Decimal:
        return max(self.abs_tolerance_kwh, self.rel_tolerance * abs(proposed_kwh))


_DEFAULT_POLICY = EnergyEquivalencePolicy.exact()


class Observation(TypedDict):
    start: str
    pv: str
    base_load: str
    device: str


def _rate(value: str | None) -> Decimal | None:
    if value is None:
        return None
    return PriceSource(PriceSourceMode.MANUAL, Decimal(value)).value


def _power(value: str) -> Decimal:
    power = Decimal(value)
    if not power.is_finite() or not 0 <= power <= 1_000_000 or power.as_tuple().exponent < -400:
        raise ValueError("invalid hourly power")
    return power


def _windows(record: dict, horizon: TimeInterval) -> tuple[ForecastPriceWindow, ...]:
    windows = []
    end = horizon.start
    if not 1 <= len(record["rates"]) <= 256:
        raise ValueError("invalid tariff window count")
    for start, stop, buy, sell in record["rates"]:
        interval = TimeInterval(datetime.fromisoformat(start), datetime.fromisoformat(stop))
        if interval.start != end or interval.end > horizon.end:
            raise ValueError("price windows are not consecutive")
        end = interval.end
        windows.append(ForecastPriceWindow(interval, _rate(buy), _rate(sell), None, None, None, None))
    if end != horizon.end:
        raise ValueError("incomplete price coverage")
    return tuple(windows)


def evaluate_shadow(
    record: dict,
    observations: list[Observation],
    now: datetime,
    *,
    policy: EnergyEquivalencePolicy = _DEFAULT_POLICY,
) -> dict:
    """Keep actual meter energy, indicative costs and estimated benefits distinct."""
    stamp = lambda key: as_utc(datetime.fromisoformat(record[key]))
    horizon = TimeInterval(stamp("window_start"), stamp("window_end"))
    run = TimeInterval(stamp("start"), stamp("end"))
    if (not 1 <= record["horizon_hours"] <= 24 or horizon.duration != record["horizon_hours"] * _HOUR
            or not 1 <= record["duration_hours"] <= 12 or run.duration != record["duration_hours"] * _HOUR
            or (run.start - horizon.start) % _HOUR or not horizon.start <= run.start < run.end <= horizon.end
            or not stamp("issued_at") <= stamp("as_of") <= stamp("recorded_at") < horizon.start
            or stamp("tariff_published_at") > stamp("as_of") or horizon.end > as_utc(now)):
        raise ValueError("invalid shadow decision chronology")
    prices = _windows(record, horizon)
    power = _power(record["power_kw"])
    if not 0 < power <= 10000:
        raise ValueError("invalid proposal power")
    if len(observations) != record["horizon_hours"]:
        return {"status": "gap", "reason": "measurement_gap", "outcome": None}

    with localcontext(prec=_NUMERATOR_PRECISION):
        actual = actual_pv = actual_cost = actual_peak = _ZERO
        proposed = proposed_pv = proposed_cost = proposed_peak = _ZERO
        solar_error = base_error = _ZERO
        matches = 0
        for index, row in enumerate(observations):
            start = horizon.start + index * _HOUR
            if as_utc(datetime.fromisoformat(row["start"])) != start:
                return {"status": "gap", "reason": "measurement_gap", "outcome": None}
            pv, base, device = (_power(row[role]) for role in ("pv", "base_load", "device"))
            target = power if run.contains(start) else _ZERO
            measured = _price_hour(start, pv, base, device, prices)
            alternative = _price_hour(start, pv, base, target, prices)
            if isinstance(measured, str) or isinstance(alternative, str):
                return {"status": "gap", "reason": "price_gap", "outcome": None}
            actual += device
            proposed += target
            actual_pv += measured.pv_kwh
            proposed_pv += alternative.pv_kwh
            actual_cost += measured.cost_numerator
            proposed_cost += alternative.cost_numerator
            actual_peak = max(actual_peak, base + device - pv)
            proposed_peak = max(proposed_peak, base + target - pv)
            key = start.isoformat()
            if key in record["forecasts"]["pv"] and key in record["forecasts"]["base_load"]:
                matches += 1
                solar_error += abs(_power(record["forecasts"]["pv"][key]) - pv)
                base_error += abs(_power(record["forecasts"]["base_load"][key]) - base)
        if record.get("base_load_includes_device") is True:
            return {"status": "gap", "reason": "base_load_double_counting", "outcome": None}
        delta = actual - proposed
        tolerance = policy.tolerance_kwh(proposed)
        equal = abs(delta) <= tolerance
        rel_error = abs(delta) / proposed if proposed > 0 else _ZERO
        # Detect potential base-load contamination when base_load is zero while device runs
        # or explicitly flagged by caller metadata.
        base_overlap = any(
            _power(row["device"]) > 0 and _power(row["base_load"]) == 0
            for row in observations
        )
        quality = (
            "exact" if delta == _ZERO
            else "within_meter_tolerance" if equal
            else "insufficient_equivalence"
        )
        return {
            "status": "evaluated" if equal else "unequal_energy",
            "reason": None if equal else "unequal_energy",
            "outcome": {
                "actual_kwh": _text(actual), "proposed_kwh": _text(proposed),
                "energy_delta_kwh": _text(delta),
                "energy_rel_error": _text(rel_error),
                "equivalence_tolerance_kwh": _text(tolerance),
                "meter_accuracy_class": policy.meter_accuracy_class,
                "benefit_reliable": equal and not base_overlap,
                "data_quality": quality,
                "base_load_overlap_warning": base_overlap,
                "actual_cost": _cost_text(actual_cost), "proposed_cost": _cost_text(proposed_cost),
                "benefit": _cost_text(actual_cost - proposed_cost) if equal else None,
                "actual_peak_kw": _text(actual_peak), "proposed_peak_kw": _text(proposed_peak),
                "actual_pv_kwh": _text(actual_pv), "proposed_pv_kwh": _text(proposed_pv),
                "forecast_hours": matches, "pv_mae_kw": _text(solar_error / matches) if matches else None,
                "base_mae_kw": _text(base_error / matches) if matches else None,
            },
        }
