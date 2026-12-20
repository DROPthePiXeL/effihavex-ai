"""Administrator-only commands for local shadow observations."""

import sqlite3
from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .forecast_runtime import StaleForecastSettings
from .shadow_runtime import ShadowUnavailable

_REGISTERED = HassKey[bool](f"{DOMAIN}.shadow_commands")
_BASE = f"{DOMAIN}/shadow"


async def _dispatch(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    controller = next((
        entry.runtime_data.shadow for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    ), None)
    if controller is None:
        connection.send_error(message["id"], "unavailable", "Shadow history unavailable")
        return
    try:
        result = await controller.async_request(message["type"].rsplit("/", 1)[1], message)
    except StaleForecastSettings:
        code = "stale_configuration"
    except ShadowUnavailable as error:
        code = str(error)
    except ValueError:
        code = "invalid_configuration"
    except (OSError, sqlite3.Error, ArithmeticError, HomeAssistantError, RuntimeError, KeyError, TypeError):
        code = "unavailable"
    else:
        connection.send_result(message["id"], result)
        return
    connection.send_error(message["id"], code, "Unable to process the shadow request")


@websocket_api.websocket_command({"type": f"{_BASE}/dashboard"})
@websocket_api.require_admin
@websocket_api.async_response
async def _dashboard(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    await _dispatch(hass, connection, message)


@websocket_api.websocket_command({
    "type": f"{_BASE}/record",
    probatio.Required("device_entity_id"): probatio.Match(r"^sensor\.[a-z0-9_]{1,248}$"),
    probatio.Required("power_kw"): str,
    probatio.Required("duration_hours"): int,
    probatio.Required("horizon_hours"): int,
})
@websocket_api.require_admin
@websocket_api.async_response
async def _record(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    await _dispatch(hass, connection, message)


@websocket_api.websocket_command({
    "type": f"{_BASE}/evaluate",
    probatio.Required("record_id"): probatio.Match(r"^[0-9a-f]{32}$"),
})
@websocket_api.require_admin
@websocket_api.async_response
async def _evaluate(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    await _dispatch(hass, connection, message)


@callback
def async_register_shadow_commands(hass: HomeAssistant) -> None:
    if _REGISTERED not in hass.data:
        for command in (_dashboard, _record, _evaluate):
            websocket_api.async_register_command(hass, command)
        hass.data[_REGISTERED] = True
