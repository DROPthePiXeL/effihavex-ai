"""Compare uninterrupted flexible-load runs using one published forecast pair."""

from __future__ import annotations

from asyncio import Lock
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
import re
import sqlite3
from typing import TYPE_CHECKING

from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .ehx_core.contracts import OperatingMode
from .ehx_core.flexible_plan import StartComparison, _price_hour, compare_starts
from .ehx_core.load_schedule import (
    _cost_text,
    _segments,
    _series,
    _text,
    parse_load_settings,
    schedule_loads,
    validate_assignment,
    validate_settings,
)
from .ehx_core.optimization_wire import (
    JointLoadWireRequest,
    JointLoadWireResult,
    S1BatteryWire,
    S1IntervalWire,
    S1WireRequest,
)
from .ehx_core.tariff_forecast import compile_tariff_forecast
from .ehx_core.tariff_profiles import TariffCatalog
from .ehx_core.temporal import TimeInterval
from .forecast_runtime import ForecastUnavailable, StaleForecastSettings
from .storage import OperationalStore

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .runtime import EffiHavexConfigEntry

_HOUR = timedelta(hours=1)
_POWER = re.compile(r"[0-9]{1,5}(?:\.[0-9]{1,3})?")


@dataclass(frozen=True, slots=True)
class TimelineRequest:
    power_kw: str
    duration_hours: int
    horizon_hours: int

    def __post_init__(self) -> None:
        if (not isinstance(self.power_kw, str) or not _POWER.fullmatch(self.power_kw)
                or not 0 < Decimal(self.power_kw) <= 10_000):
            raise ValueError("enter a positive load up to 10000 kW with up to three decimal places")
        if (type(self.horizon_hours) is not int or type(self.duration_hours) is not int
                or not 1 <= self.horizon_hours <= 24
                or not 1 <= self.duration_hours <= min(12, self.horizon_hours)):
            raise ValueError("expected 1 to 12 whole hours of operation within a 1 to 24 hour horizon")

    def unavailable(self, reason: str) -> dict:
        return {
            "schema_version": 1, "power_kw": self.power_kw, "duration_hours": self.duration_hours,
            "horizon_hours": self.horizon_hours, "status": "unavailable", "reason": reason,
            "candidates": [], "valid_count": 0, "best_index": None, "savings": None,
            "profile_name": None, "currency": None, "as_of": None, "issued_at": None, "expires_at": None,
        }


@dataclass(frozen=True, slots=True)
class ScheduleRequest:
    settings: dict

    def __post_init__(self) -> None:
        validate_settings(self.settings)

    @property
    def horizon_hours(self) -> int:
        return self.settings["horizon_hours"]

    def unavailable(self, reason: str) -> dict:
        return {
            "schema_version": 1, "reason": reason, "plan": None, "profile_name": None,
            "currency": None, "as_of": None, "issued_at": None, "expires_at": None,
        }


@dataclass(frozen=True, slots=True)
class _ComparisonInputs:
    catalog: TariffCatalog
    saved_at: datetime
    forecast_revision: str
    pv_id: str
    base_load_id: str
    as_of: datetime
    start: datetime


def _compare(path: Path, request: TimelineRequest | ScheduleRequest, inputs: _ComparisonInputs) -> StartComparison | dict:
    """Run database reads, calendar expansion and the bounded comparison off the HA loop."""
    if not path.is_file():
        raise ForecastUnavailable("forecast storage is unavailable")
    store = OperationalStore(path)
    pv = store.forecast_at("recorder:pv", as_of=inputs.as_of)
    load = store.forecast_at("recorder:base_load", as_of=inputs.as_of)
    if (pv is None or load is None or pv.snapshot_id != inputs.pv_id
            or load.snapshot_id != inputs.base_load_id):
        raise StaleForecastSettings("the published forecast pair changed")
    interval = TimeInterval(inputs.start, inputs.start + request.horizon_hours * _HOUR)
    prices = compile_tariff_forecast(
        inputs.catalog, interval, published_at=inputs.saved_at, as_of=inputs.as_of,
    )
    if isinstance(request, ScheduleRequest):
        return schedule_loads(
            pv=pv, base_load=load, prices=prices, as_of=inputs.as_of,
            forecast_revision=inputs.forecast_revision, settings=request.settings,
        )
    return compare_starts(
        pv=pv, base_load=load, prices=prices, as_of=inputs.as_of,
        forecast_revision=inputs.forecast_revision, power_kw=Decimal(request.power_kw),
        duration_hours=request.duration_hours,
    )


def _build_joint_request(
    path: Path, request: ScheduleRequest, inputs: _ComparisonInputs,
) -> tuple[JointLoadWireRequest, tuple[Decimal, ...], tuple[Decimal, ...], object] | None:
    """Build a minimized idle-battery JointLoadWireRequest off the HA event loop."""
    parsed = parse_load_settings(request.settings)
    if parsed.objective != "cost" or not path.is_file():
        return None
    store = OperationalStore(path)
    pv = store.forecast_at("recorder:pv", as_of=inputs.as_of)
    load = store.forecast_at("recorder:base_load", as_of=inputs.as_of)
    if (pv is None or load is None or pv.snapshot_id != inputs.pv_id
            or load.snapshot_id != inputs.base_load_id):
        return None
    interval = TimeInterval(inputs.start, inputs.start + request.horizon_hours * _HOUR)
    prices = compile_tariff_forecast(
        inputs.catalog, interval, published_at=inputs.saved_at, as_of=inputs.as_of,
    )
    production = _series(pv, "recorder:pv", inputs.forecast_revision, inputs.start, inputs.as_of)
    demand = _series(load, "recorder:base_load", inputs.forecast_revision, inputs.start, inputs.as_of)
    step = timedelta(minutes=parsed.minutes)
    slots = parsed.horizon * 60 // parsed.minutes
    times = tuple(inputs.start + i * step for i in range(slots))
    hour_times = tuple(inputs.start + (i * parsed.minutes // 60) * _HOUR for i in range(slots))
    if any(t not in production or t not in demand for t in hour_times):
        return None
    solar = tuple(production[t] for t in hour_times)
    base = tuple(demand[t] for t in hour_times)
    wire_intervals: list[S1IntervalWire] = []
    for i, slot_start in enumerate(times):
        matched = next(
            (w for w in prices.windows if w.interval.start <= slot_start < w.interval.end),
            None,
        )
        if matched is None or matched.import_rate is None or matched.export_rate is None:
            return None
        wire_intervals.append(S1IntervalWire(
            interval=TimeInterval(slot_start, slot_start + step),
            pv_kw=float(solar[i]),
            load_kw=float(base[i]),
            max_import_kw=float(parsed.import_limit),
            max_export_kw=float(parsed.export_limit),
            import_rate=float(matched.import_rate),
            export_rate=float(matched.export_rate),
        ))
    idle_battery = S1BatteryWire(
        capacity_kwh=1.0,
        min_soc_kwh=0.0,
        max_soc_kwh=1.0,
        charge_efficiency=0.9,
        discharge_efficiency=0.9,
        max_power_kw=0.0,
    )
    s1_req = S1WireRequest(
        battery=idle_battery,
        initial_soc_kwh=0.0,
        throughput_cost_per_kwh=0.0,
        intervals=tuple(wire_intervals),
    )
    return JointLoadWireRequest(s1_req, dict(request.settings)), solar, base, prices


def _apply_joint_result(
    request: ScheduleRequest,
    tier_a: dict,
    wire_result: JointLoadWireResult,
    solar: tuple[Decimal, ...],
    base: tuple[Decimal, ...],
    prices: object,
) -> dict | None:
    """Independently validate a Tier B joint load schedule before accepting it."""
    if wire_result.status not in {"optimal", "feasible", "feasible_limit"}:
        return None
    parsed = parse_load_settings(request.settings)
    by_id = {dev_id: slots for dev_id, slots in wire_result.runs}
    try:
        assignment = tuple(by_id[device.id] for device in parsed.devices)
    except KeyError:
        return None
    if not validate_assignment(parsed, assignment, solar, base):
        return None
    step = timedelta(minutes=parsed.minutes)
    origin = prices.interval.start  # type: ignore[attr-defined]
    windows = prices.windows  # type: ignore[attr-defined]
    combined = [Decimal(0)] * len(base)
    for device, run in zip(parsed.devices, assignment, strict=True):
        for idx in run:
            combined[idx] += device.power
    numerator = Decimal(0)
    used_pv = Decimal(0)
    peak_kw = Decimal(0)
    total_energy = sum(
        (device.power * device.duration for device in parsed.devices), Decimal(0),
    ) * Decimal(parsed.minutes) / Decimal(60)
    for i, power in enumerate(combined):
        peak_kw = max(peak_kw, base[i] + power - solar[i])
        if power:
            quote = _price_hour(origin + i * step, solar[i], base[i], power, windows, interval_duration=step)
            if isinstance(quote, str):
                return None
            numerator += quote.cost_numerator
            used_pv += quote.pv_kwh
    cost_str = _cost_text(numerator)
    if tier_a.get("status") == "ready" and tier_a.get("cost") is not None:
        if Decimal(cost_str) >= Decimal(tier_a["cost"]):
            return None
    runs = [
        {
            "id": device.id,
            "start": (origin + start * step).isoformat(),
            "end": (origin + end * step).isoformat(),
            "power_kw": _text(device.power),
        }
        for device, run in zip(parsed.devices, assignment, strict=True)
        for start, end in _segments(run)
    ]
    is_optimal = wire_result.status == "optimal"
    grid_kwh = total_energy - used_pv
    cost_entry = {
        "objective": "cost",
        "cost": cost_str,
        "grid_kwh": _text(grid_kwh),
        "pv_kwh": _text(used_pv),
        "peak_kw": _text(peak_kw),
    }
    alternatives = [item for item in (tier_a.get("alternatives") or []) if item.get("objective") != "cost"]
    alternatives.insert(0, cost_entry)
    return {
        **tier_a,
        "status": "ready" if is_optimal else "fallback",
        "reason": None if is_optimal else "search_limit",
        "validated": True,
        "optimal": is_optimal,
        "cost": cost_str,
        "grid_kwh": _text(grid_kwh),
        "pv_kwh": _text(used_pv),
        "peak_kw": _text(peak_kw),
        "runs": runs,
        "alternatives": alternatives[:8],
    }


class TimelineController:
    """One explicit cost comparison at a time, independent of live device recommendations."""

    def __init__(self, hass: HomeAssistant, entry: EffiHavexConfigEntry) -> None:
        self._hass = hass
        self._runtime = entry.runtime_data
        self._path = Path(hass.config.path(".storage", f"{DOMAIN}-{entry.entry_id}.sqlite3"))
        self._lock = Lock()

    async def async_compare(self, request: TimelineRequest | ScheduleRequest) -> dict:
        if self._lock.locked():
            raise ForecastUnavailable("another comparison is in progress")
        async with self._lock:
            return await self._calculate(request)

    async def _calculate(self, request: TimelineRequest | ScheduleRequest) -> dict:
        runtime = self._runtime
        advisory, forecasts, tariffs = runtime.advisory, runtime.forecasts, runtime.tariffs
        if runtime.closed or advisory is None or forecasts is None or tariffs is None:
            raise ForecastUnavailable("the timeline is unavailable")
        if advisory.stopped:
            return request.unavailable("stopped")
        if runtime.modes.mode not in (OperatingMode.MONITOR, OperatingMode.ADVISORY):
            return request.unavailable("mode_unavailable")
        if not forecasts.planning_sources_ready:
            return request.unavailable("forecast_sources")
        catalog, saved_at = tariffs.planning_inputs
        profile = catalog.active_profile
        started = dt_util.utcnow()
        if profile is None or saved_at is None or saved_at > started:
            return request.unavailable("tariff_profile")
        revision = forecasts.revision
        generation, stop_generation = runtime.modes.generation, advisory.stop_generation
        start = started.replace(minute=0, second=0, microsecond=0) + _HOUR

        def recheck() -> datetime:
            now = dt_util.utcnow()
            current, published = tariffs.planning_inputs
            if (runtime.closed or runtime.modes.generation != generation
                    or advisory.stopped or advisory.stop_generation != stop_generation
                    or current is not catalog or published != saved_at
                    or forecasts.revision != revision or not forecasts.planning_sources_ready
                    or not started <= now < start):
                raise StaleForecastSettings("comparison inputs or validity changed")
            return now

        report = await forecasts.async_generate(revision)
        as_of = recheck()
        ids = {target["role"]: target["snapshot_id"] for target in report["targets"]}
        pv_id, load_id = ids.get("pv"), ids.get("base_load")
        if not pv_id or not load_id:
            return request.unavailable("forecast_history")
        inputs = _ComparisonInputs(catalog, saved_at, revision, pv_id, load_id, as_of, start)
        try:
            result = await self._hass.async_add_executor_job(_compare, self._path, request, inputs)
        except StaleForecastSettings:
            raise
        except (OSError, sqlite3.Error, ValueError, ArithmeticError) as error:
            raise ForecastUnavailable("unable to validate the stored forecasts and tariff") from error
        if recheck() < as_of:
            raise StaleForecastSettings("the comparison clock moved backwards")
        if isinstance(request, ScheduleRequest):
            bridge = runtime.worker_bridge
            should_offload = (
                bridge is not None
                and bridge.configured
                and not bridge.circuit_open
                and request.settings.get("objective") == "cost"
                and (
                    len(request.settings.get("loads", ())) >= 4
                    or result.get("status") == "fallback"
                )
            )
            if should_offload and bridge is not None:
                try:
                    built = await self._hass.async_add_executor_job(_build_joint_request, self._path, request, inputs)
                    if built is not None:
                        joint_req, solar, base, prices = built
                        outcome = await bridge.async_solve_joint_loads(
                            joint_req, current_revision=lambda: forecasts.revision, deadline_s=5.0,
                        )
                        if outcome.source == "tier_b" and outcome.result is not None:
                            promoted = _apply_joint_result(request, result, outcome.result, solar, base, prices)
                            if promoted is not None:
                                result = promoted
                except (OSError, sqlite3.Error, ValueError, ArithmeticError):
                    pass
            body = {"schema_version": 1, "plan": result, "reason": None}
        else:
            body = {**request.unavailable("no_valid_start"), **result,
                    "reason": None if result["valid_count"] else "no_valid_start"}
        return {
            **body,
            "as_of": as_of.isoformat(), "issued_at": report["issued_at"], "expires_at": start.isoformat(),
            "profile_name": profile.name, "currency": profile.currency,
            "forecast_revision": revision, "tariff_revision": catalog.revision,
            "tariff_published_at": saved_at.isoformat(), "snapshot_ids": ids,
        }
