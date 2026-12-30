"""Administrator-only, opt-in Recorder model laboratory. Never changes the planner."""

from asyncio import Lock
from datetime import datetime
from hashlib import sha256
import json
from typing import Any
from zoneinfo import ZoneInfo

import probatio
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .ehx_core import learning
from .ehx_core.contracts import OperatingMode
from .ehx_core.solar import SolarSite
from .forecast_history import async_read_forecast_history
from .runtime import EffiHavexConfigEntry

_BASE = f"{DOMAIN}/learning"
_LOCK = HassKey[Lock](f"{DOMAIN}.learning_lock")
_OPTION = "learning_registry"


class _Unavailable(Exception):
    """A stable machine reason for an unsuccessful laboratory operation."""


def _dashboard(entry: EffiHavexConfigEntry) -> dict:
    runtime = entry.runtime_data
    sources = runtime.forecasts.learning_sources
    key = runtime.forecasts.revision
    stored = entry.options.get(_OPTION, {})
    if stored and (not isinstance(stored, dict) or stored.get("schema_version") != 1):
        raise _Unavailable("unavailable")
    saved = stored.get("registry", {}) if stored.get("mapping") == key else {}
    registry = {role: saved.get(role, learning.new_registry()) for role in sources}
    encoded = json.dumps([key, sources, saved], separators=(",", ":"), sort_keys=True, allow_nan=False)
    if len(encoded) > 48_000:
        raise _Unavailable("unavailable")
    budget = runtime.resources.budget
    eligible = (budget.ram_mb >= 128 and budget.cpu_percent >= 15 and budget.compute_threads >= 1
                and runtime.modes.mode in (OperatingMode.MONITOR, OperatingMode.ADVISORY))
    return {
        "schema_version": 1, "roles": list(sources), "revision": sha256(encoded.encode()).hexdigest(),
        "eligible": eligible, "registry": registry,
    }


def _solar_site_from_hass(hass: HomeAssistant) -> SolarSite | None:
    lat = getattr(hass.config, "latitude", None)
    lon = getattr(hass.config, "longitude", None)
    if type(lat) in (int, float) and type(lon) in (int, float):
        try:
            return SolarSite(lat, lon)
        except ValueError:
            return None
    return None


def _benchmark(
    points, role: str, revision: str, as_of: datetime, time_zone: str,
    solar_site: SolarSite | None = None,
) -> dict:
    return learning.benchmark(points, role, revision, as_of, ZoneInfo(time_zone), solar_site=solar_site)


async def _apply(hass: HomeAssistant, entry: EffiHavexConfigEntry, command: str, msg: dict) -> dict:
    snapshot = _dashboard(entry)
    if command == "dashboard":
        return snapshot
    role = msg["role"]
    if msg["revision"] != snapshot["revision"] or role not in snapshot["roles"]:
        raise _Unavailable("stale_configuration")
    runtime = entry.runtime_data
    key = runtime.forecasts.revision
    state = snapshot["registry"][role]
    if command == "benchmark":
        if not snapshot["eligible"] or state["mode"] == "disabled":
            raise _Unavailable("training_disabled")
        generation = runtime.modes.generation
        history = await async_read_forecast_history(
            hass, {role: runtime.forecasts.learning_sources[role]}, now=dt_util.utcnow(),
        )
        if history.status != "ready" or role not in history.series:
            raise _Unavailable("recorder_unavailable")
        report = await hass.async_add_executor_job(
            _benchmark, history.series[role].points, role, key, dt_util.utcnow(),
            hass.config.time_zone, _solar_site_from_hass(hass),
        )
        if (runtime.closed or entry.state is not ConfigEntryState.LOADED or entry.runtime_data is not runtime
                or generation != runtime.modes.generation or not _dashboard(entry)["eligible"]
                or _dashboard(entry)["revision"] != msg["revision"]):
            raise _Unavailable("stale_configuration")
        state = learning.record(state, report)
    elif command == "select":
        state = learning.select(state, msg["mode"], msg["challenger"])
    elif command == "rollback":
        state = learning.rollback(state, now=dt_util.utcnow())
    elif command == "promote":
        report = state["report"]
        if not report or not datetime.fromisoformat(report["as_of"]) <= dt_util.utcnow() < datetime.fromisoformat(
            report["preview_at"]
        ):
            raise _Unavailable("stale_report")
        state = learning.promote(state, now=dt_util.utcnow())
    else:
        raise ValueError("unknown laboratory command")
    # Preserve the second role's history through a temporary sensor outage.
    old = entry.options.get(_OPTION, {})
    prior = old["registry"] if old.get("mapping") == key else {}
    payload = {"schema_version": 1, "mapping": key, "registry": {**prior, role: state}}
    if len(json.dumps(payload, allow_nan=False)) > 48_000:
        raise _Unavailable("unavailable")
    hass.config_entries.async_update_entry(entry, options={**entry.options, _OPTION: payload})
    return _dashboard(entry)


def _handler(command: str, fields: dict):
    @websocket_api.websocket_command({"type": f"{_BASE}/{command}", **fields})
    @websocket_api.require_admin
    @websocket_api.async_response
    async def handle(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
        lock = hass.data[_LOCK]
        entry = next((e for e in hass.config_entries.async_entries(DOMAIN)
                      if e.state is ConfigEntryState.LOADED and e.runtime_data.forecasts is not None), None)
        if entry is None or lock.locked():
            connection.send_error(msg["id"], "unavailable", "Laboratory is busy or offline")
            return
        try:
            async with lock:
                data = await _apply(hass, entry, command, msg)
        except _Unavailable as error:
            code = str(error)
        except learning.InsufficientHistory:
            code = "insufficient_history"
        except ValueError:
            code = "invalid_configuration"
        except (KeyError, ArithmeticError, TypeError, OSError, RuntimeError):
            code = "unavailable"
        else:
            connection.send_result(msg["id"], data)
            return
        connection.send_error(msg["id"], code, "Unable to update the model laboratory")

    return handle


@callback
def async_register_learning_commands(hass: HomeAssistant) -> None:
    if _LOCK in hass.data:
        return
    hass.data[_LOCK] = Lock()
    common = {probatio.Required("role"): str, probatio.Required("revision"): probatio.Match(r"^[0-9a-f]{64}$")}
    commands = {
        "dashboard": {}, "benchmark": common, "promote": common, "rollback": common,
        "select": {**common, probatio.Required("mode"): str, probatio.Required("challenger"): str},
    }
    for command, fields in commands.items():
        websocket_api.async_register_command(hass, _handler(command, fields))
