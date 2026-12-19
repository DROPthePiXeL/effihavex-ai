"""Administrator-only commands for opt-in Recorder forecasts."""

from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .forecast_runtime import ForecastController, ForecastUnavailable, StaleForecastSettings

_BASE = f"{DOMAIN}/forecast"
_REGISTERED = HassKey[bool](f"{DOMAIN}.forecast_commands")
_REVISION = probatio.Match(r"^[0-9a-f]{64}$")


def _controller(hass: HomeAssistant) -> ForecastController:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED and entry.runtime_data.forecasts is not None:
            return entry.runtime_data.forecasts
    raise ForecastUnavailable("EffiHavex has no loaded configuration")


def _error(connection: websocket_api.ActiveConnection, message_id: int, error: Exception) -> None:
    if isinstance(error, StaleForecastSettings):
        code = "stale_configuration"
    elif isinstance(error, ForecastUnavailable):
        code = "unavailable"
    else:
        code = "invalid_configuration"
    connection.send_error(message_id, code, str(error))


@websocket_api.websocket_command({"type": f"{_BASE}/dashboard"})
@websocket_api.require_admin
@callback
def _dashboard(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    try:
        result = _controller(hass).dashboard()
    except ForecastUnavailable as error:
        _error(connection, message["id"], error)
    else:
        connection.send_result(message["id"], result)


@websocket_api.websocket_command({
    "type": f"{_BASE}/configure",
    probatio.Required("configuration_revision"): _REVISION,
    probatio.Required("settings"): dict,
})
@websocket_api.require_admin
@callback
def _configure(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    try:
        result = _controller(hass).configure(message["settings"], message["configuration_revision"])
    except (ForecastUnavailable, ValueError) as error:
        _error(connection, message["id"], error)
    else:
        connection.send_result(message["id"], result)


@websocket_api.websocket_command({
    "type": f"{_BASE}/generate",
    probatio.Required("configuration_revision"): _REVISION,
})
@websocket_api.require_admin
@websocket_api.async_response
async def _generate(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    try:
        result = await _controller(hass).async_generate(message["configuration_revision"])
    except (ForecastUnavailable, ValueError) as error:
        _error(connection, message["id"], error)
    else:
        connection.send_result(message["id"], result)


@callback
def async_register_forecast_commands(hass: HomeAssistant) -> None:
    if _REGISTERED in hass.data:
        return
    for command in (_dashboard, _configure, _generate):
        websocket_api.async_register_command(hass, command)
    hass.data[_REGISTERED] = True
