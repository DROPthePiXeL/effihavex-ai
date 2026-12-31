"""Administrator-only WebSocket API for user proposals and persistent decision journal."""

from __future__ import annotations

from typing import Any

import probatio
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .forecast_runtime import ForecastUnavailable, StaleForecastSettings

_REGISTERED = HassKey[bool](f"{DOMAIN}.proposal_commands")
_BASE = f"{DOMAIN}/proposals"


def _controller(hass: HomeAssistant):
    return next((
        entry.runtime_data.proposals for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED and entry.runtime_data.proposals is not None
    ), None)


@websocket_api.websocket_command({"type": f"{_BASE}/list"})
@websocket_api.require_admin
@websocket_api.async_response
async def _list(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    ctrl = _controller(hass)
    if ctrl is None:
        connection.send_error(msg["id"], "unavailable", "Proposals unavailable")
        return
    connection.send_result(msg["id"], await ctrl.async_list())


@websocket_api.websocket_command({
    "type": f"{_BASE}/save_draft",
    probatio.Optional("proposal_id"): probatio.Any(str, None),
    probatio.Required("title"): str,
    probatio.Optional("note"): str,
    probatio.Required("parameters"): dict,
})
@websocket_api.require_admin
@websocket_api.async_response
async def _save_draft(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    ctrl = _controller(hass)
    if ctrl is None:
        connection.send_error(msg["id"], "unavailable", "Proposals unavailable")
        return
    try:
        record = await ctrl.async_save_draft(
            proposal_id=msg.get("proposal_id"),
            title=msg["title"],
            note=msg.get("note", ""),
            parameters=msg["parameters"],
            actor_id=connection.user.id,
        )
    except ValueError as error:
        connection.send_error(msg["id"], "invalid_configuration", str(error))
        return
    connection.send_result(msg["id"], record)


@websocket_api.websocket_command({
    "type": f"{_BASE}/calculate",
    probatio.Required("proposal_id"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def _calculate(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    ctrl = _controller(hass)
    if ctrl is None:
        connection.send_error(msg["id"], "unavailable", "Proposals unavailable")
        return
    try:
        record = await ctrl.async_calculate(msg["proposal_id"], actor_id=connection.user.id)
    except KeyError:
        connection.send_error(msg["id"], "not_found", "Proposal not found")
        return
    except (StaleForecastSettings, ForecastUnavailable) as error:
        connection.send_error(msg["id"], "unavailable", str(error))
        return
    except ValueError as error:
        connection.send_error(msg["id"], "invalid_configuration", str(error))
        return
    connection.send_result(msg["id"], record)


@websocket_api.websocket_command({
    "type": f"{_BASE}/decide",
    probatio.Required("proposal_id"): str,
    probatio.Required("decision"): str,
    probatio.Required("request_id"): str,
    probatio.Optional("reason_note"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def _decide(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    ctrl = _controller(hass)
    if ctrl is None:
        connection.send_error(msg["id"], "unavailable", "Proposals unavailable")
        return
    try:
        result = await ctrl.async_decide(
            msg["proposal_id"],
            decision=msg["decision"],
            actor_id=connection.user.id,
            request_id=msg["request_id"],
            reason_note=msg.get("reason_note", ""),
        )
    except KeyError:
        connection.send_error(msg["id"], "not_found", "Proposal not found")
        return
    except PermissionError as error:
        connection.send_error(msg["id"], "stale_configuration", str(error))
        return
    except ValueError as error:
        connection.send_error(msg["id"], "invalid_configuration", str(error))
        return
    connection.send_result(msg["id"], result)


@callback
def async_register_proposal_commands(hass: HomeAssistant) -> None:
    if _REGISTERED not in hass.data:
        websocket_api.async_register_command(hass, _list)
        websocket_api.async_register_command(hass, _save_draft)
        websocket_api.async_register_command(hass, _calculate)
        websocket_api.async_register_command(hass, _decide)
        hass.data[_REGISTERED] = True
