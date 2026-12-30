"""Bounded comparison of flexible loads on a shared, measured site.

The native planner enumerates starts in priority order, running each device
as early and continuously as possible first. An interrupted search can only
return an independently checked incumbent. All variants use the same frozen
tariff and forecast issue. No battery dispatch is assumed in this comparison.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from functools import lru_cache
import re
from time import monotonic

from .flexible_plan import (
    _HOUR, _NUMERATOR_PRECISION, _PER_HOUR, _check_prices, _cost_text, _power, _price_hour, _series, _text,
)
from .forecasts import ForecastSnapshot
from .tariff_forecast import TariffForecast
from .temporal import as_utc

_WEIGHTS = ("cost", "pv", "independence", "peak", "comfort")
_OBJECTIVES = (*_WEIGHTS, "balanced", "battery")
_MAX_NODES = 30_000
_MAX_SECONDS = 0.2
_ZERO = Decimal(0)
_MINUTE = timedelta(minutes=1)
Window = tuple[int, int]
Run = tuple[int, ...]  # ordered slots in which one device runs
Assignment = tuple[Run, ...]


@dataclass(frozen=True, slots=True)
class LoadDevice:
    """Validated request for one load, expressed in kW, kWh and slot offsets."""

    id: str
    power: Decimal
    duration: int
    earliest: int
    latest: int
    allowed: tuple[Window, ...]
    forbidden: tuple[Window, ...]
    priority: int
    interruptible: bool
    min_run: int
    min_down: int
    energy: Decimal


@dataclass(frozen=True, slots=True)
class LoadRequest:
    """Bounded horizon in hours and step size in minutes, ordered by priority."""

    horizon: int
    minutes: int
    objective: str
    weights: tuple[int, ...]
    load_limit: Decimal
    import_limit: Decimal
    export_limit: Decimal
    devices: tuple[LoadDevice, ...]


def _fields(raw: object, names: str) -> None:
    keys = names.split()
    if not isinstance(raw, dict) or len(raw) != len(keys) or not all(key in raw for key in keys):
        raise ValueError("unexpected or missing schedule fields")


def _number(value: object, upper: int = 10_000, *, positive: bool = False) -> Decimal:
    if (type(value) not in (str, float, int) or isinstance(value, int) and not 0 <= value <= upper
            or not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,3})?", str(value))):
        raise ValueError("expected an unsigned decimal with up to three decimal places")
    amount = Decimal(str(value))
    if amount > upper or positive and amount <= 0:
        raise ValueError("schedule quantity outside limits")
    return amount


def _integer(value: object, lower: int, upper: int) -> int:
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError("invalid schedule integer")
    return value


def parse_load_settings(settings: dict) -> LoadRequest:
    """Convert the wire schema to immutable slot constraints for native and worker checks."""
    _fields(settings, "horizon_hours step_minutes objective weights max_load_kw import_limit_kw export_limit_kw loads")
    horizon = _integer(settings["horizon_hours"], 1, 24)
    step = _integer(settings["step_minutes"], 15, 60)
    objective = settings["objective"]
    if step not in (15, 30, 60) or not isinstance(objective, str) or objective not in _OBJECTIVES:
        raise ValueError("unknown step or schedule objective")
    _fields(settings["weights"], " ".join(_WEIGHTS))
    weights = tuple(_integer(settings["weights"][key], 0, 100) for key in _WEIGHTS)
    if objective == "balanced" and not any(weights):
        raise ValueError("balanced comparison requires a positive weight")
    loads = settings["loads"]
    if not isinstance(loads, list) or not 1 <= len(loads) <= 8:
        raise ValueError("select one to eight loads")

    def slots(minutes: object, minimum: int = 0) -> int:
        value = _integer(minutes, minimum, horizon * 60)
        if value % step:
            raise ValueError("all offsets and durations must align to the step")
        return value // step

    def windows(items: object) -> tuple[Window, ...]:
        if not isinstance(items, list) or len(items) > 24:
            raise ValueError("expected up to 24 time windows")
        result = []
        for pair in items:
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError("a window requires two offsets")
            start, end = map(slots, pair)
            if start >= end:
                raise ValueError("a window must have positive duration")
            result.append((start, end))
        return tuple(result)

    devices: list[LoadDevice] = []
    for item in loads:
        _fields(item, "id name rated_kw power_kw duration_minutes earliest_minute latest_minute allowed forbidden "
                      "priority interruptible min_run_minutes min_down_minutes daily_kwh")
        key, name = item["id"], item["name"]
        if (not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", key)
                or any(device.id == key for device in devices)
                or not isinstance(name, str) or not 1 <= len(name) <= 80 or not name.strip() or not name.isprintable()):
            raise ValueError("each load requires a distinct ID and a printable name")
        power = _number(item["power_kw"], positive=True)
        earliest = slots(item["earliest_minute"])
        latest = slots(item["latest_minute"])
        if (power > _number(item["rated_kw"], positive=True) or earliest >= latest
                or type(item["interruptible"]) is not bool):
            raise ValueError("invalid rated power, allowed period or interruptibility")
        devices.append(LoadDevice(
            key, power, slots(item["duration_minutes"], 1), earliest, latest,
            windows(item["allowed"]), windows(item["forbidden"]), _integer(item["priority"], 1, 10),
            item["interruptible"], slots(item["min_run_minutes"], 1), slots(item["min_down_minutes"]),
            _number(item["daily_kwh"], 240_000),
        ))
    return LoadRequest(
        horizon, step, objective, weights, _number(settings["max_load_kw"], positive=True),
        _number(settings["import_limit_kw"]), _number(settings["export_limit_kw"]),
        tuple(sorted(devices, key=lambda device: -device.priority)),
    )


def validate_settings(settings: dict) -> None:
    """Validate bounded, authority-free scenario settings before requesting any history."""
    parse_load_settings(settings)


class _LimitReached(Exception):
    """The search budget is exhausted. Published candidates still require validation."""


class _Budget:
    def __init__(self) -> None:
        self.deadline = monotonic() + _MAX_SECONDS
        self.nodes = 0

    def visit(self) -> None:
        self.nodes += 1
        if self.nodes > _MAX_NODES:
            raise _LimitReached("search_limit")
        if monotonic() >= self.deadline:
            raise _LimitReached("deadline")


def _options(device: LoadDevice, room: list[Decimal], budget: _Budget) -> Iterator[Run]:
    """Generate legal occupied slots, lexicographically earliest first."""
    permitted = [False] * len(room)
    for begin, end in device.allowed or ((device.earliest, device.latest),):
        for i in range(max(begin, device.earliest), min(end, device.latest)):
            permitted[i] = device.power <= room[i]
    for begin, end in device.forbidden:
        for i in range(begin, end):
            permitted[i] = False
    contiguous = [0] * (len(room) + 1)
    capacity = contiguous.copy()
    for i in reversed(range(device.latest)):
        contiguous[i] = 1 + contiguous[i + 1] if permitted[i] else 0
        capacity[i] = capacity[i + 1] + int(permitted[i])

    def blocks(after: int, needed: int, prefix: Run) -> Iterator[Run]:
        for start in range(after, device.latest - needed + 1):
            budget.visit()
            if capacity[start] < needed:
                return
            longest = min(needed, contiguous[start])
            shortest = device.min_run if device.interruptible else max(device.min_run, needed)
            for length in range(longest, shortest - 1, -1):
                budget.visit()
                left = needed - length
                stop = start + length
                run = prefix + tuple(range(start, stop))
                if not left:
                    yield run
                elif left >= device.min_run:
                    yield from blocks(stop + max(1, device.min_down), left, run)

    yield from blocks(device.earliest, device.duration, ())


def _segments(run: Run) -> Iterator[Window]:
    start = run[0]
    for previous, current in zip(run, run[1:]):
        if previous + 1 != current:
            yield start, previous + 1
            start = current
    yield start, run[-1] + 1


def validate_assignment(
    request: LoadRequest, assignment: Assignment, solar: tuple[Decimal, ...], base: tuple[Decimal, ...],
) -> bool:
    """Reconstruct site flows independently of the search's residual capacity and window masks."""
    slots = request.horizon * 60 // request.minutes
    if (not isinstance(assignment, tuple) or len(assignment) != len(request.devices)
            or not all(isinstance(series, tuple) and len(series) == slots
                       and all(_power(value, 2_000_000) for value in series) for series in (solar, base))):
        return False
    with localcontext(prec=_NUMERATOR_PRECISION):
        return _check_runs(request, assignment, solar, base)


def _check_runs(
    request: LoadRequest, assignment: Assignment, solar: tuple[Decimal, ...], base: tuple[Decimal, ...],
) -> bool:
    demand = list(base)
    for run, device in zip(assignment, request.devices, strict=True):
        if (not isinstance(run, tuple) or len(run) != device.duration or any(type(i) is not int for i in run)
                or run != tuple(sorted(set(run)))
                or device.power * len(run) * request.minutes < device.energy * 60):
            return False
        prior = None
        for start, end in _segments(run):
            if (start < device.earliest or end > device.latest or end - start < device.min_run
                    or prior is not None and (not device.interruptible or start - prior < device.min_down)):
                return False
            if any(start < b and a < end for a, b in device.forbidden):
                return False
            for index in range(start, end):
                if device.allowed and not any(a <= index < b for a, b in device.allowed):
                    return False
                demand[index] += device.power
            prior = end
    return all(
        load <= request.load_limit and -request.export_limit <= load - produced <= request.import_limit
        for load, produced in zip(demand, solar, strict=True)
    )


@dataclass(frozen=True, slots=True)
class _Candidate:
    assignment: Assignment
    numerator: Decimal
    grid: Decimal
    pv: Decimal
    peak: Decimal
    comfort: Decimal

    def metrics(self) -> dict[str, str]:
        return {"cost": _cost_text(self.numerator), "grid_kwh": _text(self.grid), "pv_kwh": _text(self.pv),
                "peak_kw": _text(self.peak), "comfort": _text(self.comfort)}


def _unavailable(request: LoadRequest, reason: str, evaluated: int = 0) -> dict:
    return {
        "schema_version": 1, "status": "unavailable", "reason": reason, "objective": request.objective,
        "validated": False, "optimal": False, "evaluated": evaluated, "cost": None, "grid_kwh": None,
        "pv_kwh": None, "peak_kw": None, "savings": None, "runs": [], "alternatives": [],
    }


def _search(
    request: LoadRequest, prices: TariffForecast, solar: tuple[Decimal, ...], base: tuple[Decimal, ...],
) -> dict:
    step = request.minutes * _MINUTE
    origin = prices.interval.start
    count = len(base)
    step_hours = Decimal(request.minutes) / 60
    devices = request.devices
    room = [min(request.load_limit, request.import_limit + solar[i]) - base[i] for i in range(count)]
    required = [max(_ZERO, solar[i] - request.export_limit - base[i]) for i in range(count)]
    if (any(need > available for need, available in zip(required, room, strict=True))
            or any(d.duration * step_hours * d.power < d.energy for d in devices)):
        return _unavailable(request, "infeasible")

    @lru_cache(maxsize=1024)
    def price(index: int, power: Decimal):
        return _price_hour(origin + index * step, solar[index], base[index], power,
                           prices.windows, interval_duration=step)

    # Normalize balanced preferences by fixed physical scales, independent of search order.
    energy = sum(device.power * device.duration for device in devices) * step_hours
    max_rate = max((abs(rate) for w in prices.windows for rate in (w.import_rate, w.export_rate)
                    if rate is not None), default=_ZERO)
    cost_scale = (max_rate or Decimal(1)) * energy * _PER_HOUR
    peak_scale = min(request.load_limit, request.import_limit) or Decimal(1)
    priority_sum = sum(device.priority for device in devices)
    best: dict[str, tuple[tuple, _Candidate]] = {}
    evaluated = 0
    gap = None
    combined = [_ZERO] * count
    budget = _Budget()

    def score(assignment: Assignment) -> None:
        nonlocal evaluated, gap
        numerator = used = peak = _ZERO
        for i, power in enumerate(combined):
            peak = max(peak, base[i] + power - solar[i])
            if power:
                quote = price(i, power)
                if isinstance(quote, str):
                    gap = gap or quote
                    return
                numerator += quote.cost_numerator
                used += quote.pv_kwh
        evaluated += 1
        delay = sum(
            device.priority * (run[-1] + 1 - device.earliest - device.duration)
            for device, run in zip(devices, assignment, strict=True)
        )
        comfort = 1 - Decimal(delay) / (priority_sum * count)
        grid = energy - used
        candidate = _Candidate(assignment, numerator, grid, used, peak, comfort)
        penalties = (numerator / cost_scale, -used / energy, grid / energy, peak / peak_scale, 1 - comfort)
        weighted = sum(weight * penalty for weight, penalty in zip(request.weights, penalties, strict=True))
        # With fixed delivered energy, maximizing surplus PV and minimizing grid kWh are equivalent.
        # The idle-storage preset admits no cycling, then minimizes cost.
        keys = {
            "cost": (numerator, delay), "pv": (-used, numerator, delay),
            "independence": (grid, numerator, delay), "peak": (peak, numerator, delay),
            "comfort": (delay, numerator), "balanced": (weighted, numerator, delay),
            "battery": (numerator, delay),
        }
        # A later priced start cannot replace an unpriced feasible reference.
        if evaluated == 1 and gap is None:
            keys["earliest"] = (assignment,)
        for objective, key in keys.items():
            if objective not in best or key < best[objective][0]:
                best[objective] = (key, candidate)

    def visit(assignment: Assignment) -> None:
        budget.visit()
        depth = len(assignment)
        if depth == len(devices):
            if all(provided >= need for provided, need in zip(combined, required, strict=True)):
                score(assignment)
            return
        # Admissible remaining-slot feasibility pruning before branching further.
        for rem_device in devices[depth:]:
            rem_ok = 0
            for begin, end in rem_device.allowed or ((rem_device.earliest, rem_device.latest),):
                for idx in range(max(begin, rem_device.earliest), min(end, rem_device.latest)):
                    if rem_device.power <= room[idx] and not any(a <= idx < b for a, b in rem_device.forbidden):
                        rem_ok += 1
            if rem_ok < rem_device.duration:
                return
        # Admissible cost lower-bound pruning when optimizing cost with a known incumbent.
        if request.objective == "cost" and "cost" in best and gap is None:
            incumbent_num = best["cost"][0][0]
            min_add = _ZERO
            if all(need == 0 for need in required):
                # Only prune when no negative prices remain in the horizon.
                if all((w.import_rate or _ZERO) >= 0 and (w.export_rate or _ZERO) >= 0 for w in prices.windows):
                    current_num = _ZERO
                    for i, power in enumerate(combined):
                        if power:
                            q = price(i, power)
                            if not isinstance(q, str):
                                current_num += q.cost_numerator
                    if current_num >= incumbent_num:
                        return
        device = devices[depth]
        # Symmetry breaking for identical consecutive loads (same constraints & priority).
        prev_run = None
        if depth > 0:
            prev_dev = devices[depth - 1]
            if (
                prev_dev.power == device.power and prev_dev.duration == device.duration
                and prev_dev.earliest == device.earliest and prev_dev.latest == device.latest
                and prev_dev.allowed == device.allowed and prev_dev.forbidden == device.forbidden
                and prev_dev.priority == device.priority and prev_dev.interruptible == device.interruptible
                and prev_dev.min_run == device.min_run and prev_dev.min_down == device.min_down
            ):
                prev_run = assignment[-1]
        for run in _options(device, room, budget):
            if prev_run is not None and run < prev_run:
                continue
            for index in run:
                room[index] -= device.power
                combined[index] += device.power
            visit((*assignment, run))
            for index in run:
                room[index] += device.power
                combined[index] -= device.power

    limit = None
    try:
        visit(())
    except _LimitReached as error:
        limit = str(error)
    if not best:
        return _unavailable(request, limit or gap or "infeasible")
    for assignment in {item.assignment for _, item in best.values()}:
        if not validate_assignment(request, assignment, solar, base):
            return _unavailable(request, "validation_failed", evaluated)
    selected = best[request.objective][1]
    runs = [
        {"id": device.id, "start": (origin + start * step).isoformat(),
         "end": (origin + end * step).isoformat(), "power_kw": _text(device.power)}
        for device, run in zip(devices, selected.assignment, strict=True) for start, end in _segments(run)
    ]
    return {
        "schema_version": 1, "status": "fallback" if limit or gap else "ready",
        "reason": limit or gap, "objective": request.objective, "validated": True,
        "optimal": not (limit or gap), "evaluated": evaluated, **selected.metrics(),
        "savings": _cost_text(best["earliest"][1].numerator - selected.numerator) if "earliest" in best else None,
        "runs": runs, "alternatives": [{"objective": name, **item.metrics()} for name, (_, item) in best.items()],
    }


def schedule_loads(
    *, pv: ForecastSnapshot, base_load: ForecastSnapshot, prices: TariffForecast,
    as_of: datetime, forecast_revision: str, settings: dict,
) -> dict:
    """Use only the published pair and catalog captured by the native timeline controller."""
    request = parse_load_settings(settings)
    now = as_utc(as_of)
    if (not isinstance(pv, ForecastSnapshot) or not isinstance(base_load, ForecastSnapshot)
            or pv.issued_at != base_load.issued_at or not isinstance(prices, TariffForecast)):
        raise ValueError("expected one paired power forecast and published tariff")
    start = prices.interval.start
    if (start - _HOUR != now.replace(minute=0, second=0, microsecond=0)
            or prices.interval.duration != request.horizon * _HOUR):
        raise ValueError("the planning horizon must start at the next UTC hour")
    _check_prices(prices, now)
    production = _series(pv, "recorder:pv", forecast_revision, start, now)
    demand = _series(base_load, "recorder:base_load", forecast_revision, start, now)
    times = tuple(start + i * _HOUR for i in range(request.horizon) for _ in range(60 // request.minutes))
    if any(t not in production or t not in demand for t in times):
        return _unavailable(request, "forecast_gap")
    with localcontext(prec=_NUMERATOR_PRECISION):
        return _search(request, prices, tuple(production[t] for t in times), tuple(demand[t] for t in times))
