"""Administrator-only Home Assistant commands for live recommendations."""

from collections.abc import Awaitable, Mapping
from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .advisory_runtime import AdvisoryController, AdvisoryUnavailable
from .const import DOMAIN

_BASE = f"{DOMAIN}/advisory"
_REGISTERED = HassKey[bool](f"{DOMAIN}.advisory_commands")


def _controller(hass: HomeAssistant) -> AdvisoryController:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED and entry.runtime_data.advisory is not None:
            return entry.runtime_data.advisory
    raise AdvisoryUnavailable("EffiHavex has no loaded configuration")


async def _reply(
    connection: websocket_api.ActiveConnection, message_id: int, operation: Awaitable[Mapping[str, object]],
) -> None:
    try:
        result = await operation
    except ValueError as error:
        connection.send_error(message_id, "invalid_configuration", str(error))
    except AdvisoryUnavailable as error:
        connection.send_error(message_id, "unavailable", str(error))
    else:
        connection.send_result(message_id, result)


@websocket_api.websocket_command({"type": f"{_BASE}/dashboard"})
@websocket_api.require_admin
@websocket_api.async_response
async def _dashboard(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    async def operation() -> dict:
        return await _controller(hass).async_dashboard()

    await _reply(connection, message["id"], operation())


@websocket_api.websocket_command({"type": f"{_BASE}/history"})
@websocket_api.require_admin
@websocket_api.async_response
async def _history(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    async def operation() -> Mapping[str, object]:
        return await _controller(hass).async_history()

    await _reply(connection, message["id"], operation())


@websocket_api.websocket_command({"type": f"{_BASE}/discovery"})
@websocket_api.require_admin
@websocket_api.async_response
async def _discovery(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    async def operation() -> Mapping[str, object]:
        return _controller(hass).discovery()

    await _reply(connection, message["id"], operation())


@websocket_api.websocket_command({"type": f"{_BASE}/preview", probatio.Required("settings"): dict})
@websocket_api.require_admin
@websocket_api.async_response
async def _preview(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    async def operation() -> dict:
        return _controller(hass).preview(message["settings"], connection.user.id)

    await _reply(connection, message["id"], operation())


@websocket_api.websocket_command({
    "type": f"{_BASE}/configure",
    probatio.Required("preview_id"): probatio.Match(r"^[0-9a-f]{32}$"),
})
@websocket_api.require_admin
@websocket_api.async_response
async def _configure(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    async def operation() -> dict:
        controller = _controller(hass)
        await controller.async_configure(message["preview_id"], connection.user.id)
        return await controller.async_dashboard()

    await _reply(connection, message["id"], operation())


@websocket_api.websocket_command({"type": f"{_BASE}/evaluate"})
@websocket_api.require_admin
@websocket_api.async_response
async def _evaluate(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    async def operation() -> dict:
        controller = _controller(hass)
        await controller.async_evaluate(force=True)
        return await controller.async_dashboard()

    await _reply(connection, message["id"], operation())


@websocket_api.websocket_command({
    "type": f"{_BASE}/record",
    probatio.Required("recommendation_id"): probatio.Match(r"^[0-9a-f]{32}$"),
    probatio.Required("disposition"): probatio.In(("manual_applied", "dismissed")),
})
@websocket_api.require_admin
@websocket_api.async_response
async def _record(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    async def operation() -> dict:
        controller = _controller(hass)
        await controller.async_record(message["recommendation_id"], message["disposition"], connection.user.id)
        return await controller.async_dashboard()

    await _reply(connection, message["id"], operation())


@websocket_api.websocket_command({"type": f"{_BASE}/stop"})
@websocket_api.require_admin
@websocket_api.async_response
async def _stop(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    async def operation() -> dict:
        controller = _controller(hass)
        await controller.async_stop(connection.user.id)
        return await controller.async_dashboard()

    await _reply(connection, message["id"], operation())


@websocket_api.websocket_command({"type": f"{_BASE}/resume"})
@websocket_api.require_admin
@websocket_api.async_response
async def _resume(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    async def operation() -> dict:
        controller = _controller(hass)
        await controller.async_resume(connection.user.id)
        return await controller.async_dashboard()

    await _reply(connection, message["id"], operation())


@callback
def async_register_advisory_commands(hass: HomeAssistant) -> None:
    """Keep one set of websocket commands across config entry reloads."""
    if _REGISTERED in hass.data:
        return
    for command in (_dashboard, _history, _discovery, _preview, _configure, _evaluate, _record, _stop, _resume):
        websocket_api.async_register_command(hass, command)
    hass.data[_REGISTERED] = True
