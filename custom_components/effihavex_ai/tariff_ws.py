"""Administrator-only Home Assistant commands for live price profiles."""

from collections.abc import Callable
from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .tariff_runtime import StaleTariffConfiguration, TariffController

_BASE = f"{DOMAIN}/tariff"
_REGISTERED = HassKey[bool](f"{DOMAIN}.tariff_commands")


def _controller(hass: HomeAssistant) -> TariffController | None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED and (tariffs := entry.runtime_data.tariffs) is not None:
            return tariffs
    return None


def _send_configuration_error(connection: websocket_api.ActiveConnection, message_id: int, error: ValueError) -> None:
    code = "stale_configuration" if isinstance(error, StaleTariffConfiguration) else "invalid_configuration"
    connection.send_error(message_id, code, str(error))


def _reply(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, message_id: int,
    operation: Callable[[TariffController], dict],
) -> None:
    tariffs = _controller(hass)
    if tariffs is None:
        connection.send_error(message_id, "unavailable", "EffiHavex has no loaded configuration")
        return
    try:
        result = operation(tariffs)
    except ValueError as error:
        _send_configuration_error(connection, message_id, error)
    else:
        connection.send_result(message_id, result)


@websocket_api.websocket_command({"type": f"{_BASE}/dashboard"})
@websocket_api.require_admin
@callback
def _dashboard(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    _reply(hass, connection, message["id"], TariffController.dashboard)


@websocket_api.websocket_command({
    "type": f"{_BASE}/forecast",
    probatio.Optional("hours", default=24): int,
})
@websocket_api.require_admin
@websocket_api.async_response
async def _forecast(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    tariffs = _controller(hass)
    if tariffs is None:
        connection.send_error(message["id"], "unavailable", "EffiHavex has no loaded configuration")
        return
    try:
        result = await tariffs.async_forecast(message["hours"])
    except ValueError as error:
        _send_configuration_error(connection, message["id"], error)
    else:
        connection.send_result(message["id"], result)


@websocket_api.websocket_command({
    "type": f"{_BASE}/preview",
    probatio.Required("settings"): dict,
    probatio.Required("configuration_revision"): probatio.Match(r"^[0-9a-f]{64}$"),
})
@websocket_api.require_admin
@websocket_api.async_response
async def _preview(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    tariffs = _controller(hass)
    if tariffs is None:
        connection.send_error(message["id"], "unavailable", "EffiHavex has no loaded configuration")
        return
    try:
        result = await tariffs.async_preview(message["settings"], message["configuration_revision"], connection.user.id)
    except ValueError as error:
        _send_configuration_error(connection, message["id"], error)
    else:
        connection.send_result(message["id"], result)


@websocket_api.websocket_command({
    "type": f"{_BASE}/configure",
    probatio.Required("preview_id"): probatio.Match(r"^[0-9a-f]{32}$"),
})
@websocket_api.require_admin
@callback
def _configure(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    _reply(hass, connection, message["id"], lambda tariffs: tariffs.configure(
        message["preview_id"], connection.user.id,
    ))


@callback
def async_register_tariff_commands(hass: HomeAssistant) -> None:
    """Keep the Home Assistant WebSocket schemas across entry reloads."""
    if _REGISTERED in hass.data:
        return
    for command in (_dashboard, _forecast, _preview, _configure):
        websocket_api.async_register_command(hass, command)
    hass.data[_REGISTERED] = True
