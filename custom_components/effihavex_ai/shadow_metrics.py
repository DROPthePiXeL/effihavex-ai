"""Replay a frozen, non-actuating proposal against an independent hourly device meter."""

from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from typing import TypedDict

from .ehx_core.flexible_plan import _NUMERATOR_PRECISION, _cost_text, _price_hour, _text
from .ehx_core.tariff_forecast import ForecastPriceWindow
from .ehx_core.tariff_rates import PriceSource, PriceSourceMode
from .ehx_core.temporal import TimeInterval, as_utc

_HOUR = timedelta(hours=1)
_ZERO = Decimal(0)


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


def evaluate_shadow(record: dict, observations: list[Observation], now: datetime) -> dict:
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
        equal = actual == proposed
        return {
            "status": "evaluated" if equal else "unequal_energy",
            "reason": None if equal else "unequal_energy",
            "outcome": {
                "actual_kwh": _text(actual), "proposed_kwh": _text(proposed),
                "actual_cost": _cost_text(actual_cost), "proposed_cost": _cost_text(proposed_cost),
                "benefit": _cost_text(actual_cost - proposed_cost) if equal else None,
                "actual_peak_kw": _text(actual_peak), "proposed_peak_kw": _text(proposed_peak),
                "actual_pv_kwh": _text(actual_pv), "proposed_pv_kwh": _text(proposed_pv),
                "forecast_hours": matches, "pv_mae_kw": _text(solar_error / matches) if matches else None,
                "base_mae_kw": _text(base_error / matches) if matches else None,
            },
        }
