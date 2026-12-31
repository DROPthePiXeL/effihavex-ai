"""Administrator-only WebSocket API for single-meter grid import forecasts."""

from __future__ import annotations

from typing import Any

import probatio
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN

_REGISTERED = HassKey[bool](f"{DOMAIN}.import_forecast_commands")


@websocket_api.websocket_command({
    "type": f"{DOMAIN}/observer/forecast_dashboard",
})
@websocket_api.require_admin
@websocket_api.async_response
async def _dashboard(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    controller = next((
        entry.runtime_data.import_forecasts for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED and entry.runtime_data.import_forecasts is not None
    ), None)
    if controller is None:
        connection.send_error(msg["id"], "unavailable", "Import forecast unavailable")
        return
    try:
        data = await controller.async_dashboard(connection.user.id)
    except (ValueError, RuntimeError) as error:
        connection.send_error(msg["id"], "unavailable", str(error))
        return
    connection.send_result(msg["id"], data)


@websocket_api.websocket_command({
    "type": f"{DOMAIN}/observer/forecast_generate",
    probatio.Optional("revision"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def _generate(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    controller = next((
        entry.runtime_data.import_forecasts for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED and entry.runtime_data.import_forecasts is not None
    ), None)
    if controller is None:
        connection.send_error(msg["id"], "unavailable", "Import forecast unavailable")
        return
    try:
        data = await controller.async_generate(connection.user.id, revision=msg.get("revision"))
    except ValueError as error:
        connection.send_error(msg["id"], "stale_configuration", str(error))
        return
    except RuntimeError as error:
        connection.send_error(msg["id"], "unavailable", str(error))
        return
    connection.send_result(msg["id"], data)


@callback
def async_register_import_forecast_commands(hass: HomeAssistant) -> None:
    if _REGISTERED not in hass.data:
        websocket_api.async_register_command(hass, _dashboard)
        websocket_api.async_register_command(hass, _generate)
        hass.data[_REGISTERED] = True
