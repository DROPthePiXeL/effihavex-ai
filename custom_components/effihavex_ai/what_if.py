"""One administrator-only historical comparison at a time, without commands or writes."""

from __future__ import annotations

from datetime import timedelta
from hashlib import sha256
from time import monotonic
from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .ehx_core import OperatingMode
from .ehx_core.what_if import Comparison, ScenarioUnavailable, compare
from .forecast_history import async_read_forecast_history
from .forecast_runtime import ForecastSettings
from .runtime import Runtime

_REGISTERED = HassKey[bool](f"{DOMAIN}.what_if_commands")
_BUSY = HassKey[bool](f"{DOMAIN}.what_if_busy")
_HOUR = timedelta(hours=1)


def _loaded(hass: HomeAssistant) -> Runtime | None:
    return next((
        entry.runtime_data for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED and not entry.runtime_data.closed
    ), None)


def _revision(runtime: Runtime) -> str:
    catalog, saved_at = runtime.tariffs.planning_inputs
    return sha256(f"{runtime.forecasts.revision}|{catalog.revision}|{saved_at}".encode()).hexdigest()


def _mapping(runtime: Runtime) -> ForecastSettings:
    return ForecastSettings.parse(runtime.forecasts.dashboard()["settings"])


@websocket_api.websocket_command({"type": f"{DOMAIN}/what_if/dashboard"})
@websocket_api.require_admin
@callback
def _dashboard(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    runtime = _loaded(hass)
    if runtime is None:
        connection.send_error(message["id"], "unavailable", "No loaded configuration")
        return
    settings = _mapping(runtime)
    catalog, saved_at = runtime.tariffs.planning_inputs
    connection.send_result(message["id"], {
        "schema_version": 1, "revision": _revision(runtime), "base_load": settings.base_load_entity_id,
        "pv": settings.pv_entity_id, "active_profile": catalog.active_profile_id if saved_at else None,
        "profiles": [{"id": p.id, "name": p.name, "currency": p.currency} for p in catalog.profiles],
    })


async def _run(hass: HomeAssistant, request: Comparison, revision: str) -> dict:
    runtime = _loaded(hass)
    if runtime is None:
        raise ScenarioUnavailable("unavailable")
    settings = _mapping(runtime)
    sources = settings.sources()
    catalog, saved_at = runtime.tariffs.planning_inputs
    now = dt_util.utcnow()
    period = request.period(now)
    deadline = monotonic() + 20

    def check() -> None:
        if _loaded(hass) is not runtime or _revision(runtime) != revision:
            raise ScenarioUnavailable("stale_configuration")
        if runtime.modes.mode not in (OperatingMode.MONITOR, OperatingMode.ADVISORY):
            raise ScenarioUnavailable("mode_unavailable")
        if not saved_at or not catalog.active_profile:
            raise ScenarioUnavailable("tariff_profile")
        if (not settings.base_load_entity_id or request.without_pv == bool(settings.pv_entity_id)
                or runtime.forecasts.learning_sources != sources):
            raise ScenarioUnavailable("forecast_sources")
        if monotonic() > deadline:
            raise ScenarioUnavailable("deadline")

    check()
    chunks = {role: [] for role in sources}
    cursor = period.end
    while cursor > period.start:
        history = await async_read_forecast_history(hass, sources, now=cursor)
        check()
        if history.status != "ready":
            raise ScenarioUnavailable(history.status)
        start = max(period.start, history.start)
        if start >= cursor or history.end != cursor:
            raise ScenarioUnavailable("history_gap")
        for role in sources:
            points = history.series[role].points
            values = {point.interval.start: point.quantity.value for point in points}
            try:
                chunks[role].append(tuple(values[start + i * _HOUR] for i in range((cursor - start) // _HOUR)))
            except KeyError:
                raise ScenarioUnavailable("history_gap") from None
        cursor = start

    def compute() -> dict:
        measurements = {role: tuple(v for group in reversed(groups) for v in group)
                        for role, groups in chunks.items()}
        return compare(request, catalog, saved_at, now, measurements["base_load"], measurements.get("pv", ()), deadline)

    result = await hass.async_add_executor_job(compute)
    check()
    return result


@websocket_api.websocket_command({
    "type": f"{DOMAIN}/what_if/compare",
    probatio.Required("settings"): dict,
    probatio.Required("revision"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def _compare(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    if hass.data.get(_BUSY):
        connection.send_error(message["id"], "busy", "Another comparison is in progress")
        return
    hass.data[_BUSY] = True
    try:
        result = await _run(hass, Comparison.parse(message["settings"]), message["revision"])
    except ScenarioUnavailable as error:
        connection.send_error(message["id"], str(error), "Historical comparison unavailable")
    except (ValueError, ArithmeticError):
        connection.send_error(message["id"], "invalid_configuration", "Check scenario assumptions")
    else:
        connection.send_result(message["id"], result)
    finally:
        hass.data.pop(_BUSY, None)


@callback
def async_register_what_if_commands(hass: HomeAssistant) -> None:
    if _REGISTERED not in hass.data:
        websocket_api.async_register_command(hass, _dashboard)
        websocket_api.async_register_command(hass, _compare)
        hass.data[_REGISTERED] = True
