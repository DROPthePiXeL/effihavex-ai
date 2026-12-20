"""Administrator-only comparison of future flexible-load costs."""

from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .forecast_runtime import ForecastUnavailable, StaleForecastSettings
from .timeline_runtime import ScheduleRequest, TimelineRequest

_REGISTERED = HassKey[bool](f"{DOMAIN}.timeline_commands")


@websocket_api.websocket_command({
    "type": f"{DOMAIN}/timeline/compare",
    probatio.Required("power_kw"): str,
    probatio.Required("duration_hours"): int,
    probatio.Required("horizon_hours"): int,
})
@websocket_api.require_admin
@websocket_api.async_response
async def _compare(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    await _dispatch(hass, connection, message, multi=False)


@websocket_api.websocket_command({
    "type": f"{DOMAIN}/timeline/plan",
    probatio.Required("settings"): dict,
})
@websocket_api.require_admin
@websocket_api.async_response
async def _plan(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    await _dispatch(hass, connection, message, multi=True)


async def _dispatch(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any], *, multi: bool,
) -> None:
    timeline = next((
        entry.runtime_data.timeline for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    ), None)
    if timeline is None:
        connection.send_error(message["id"], "unavailable", "EffiHavex has no loaded configuration")
        return
    try:
        request = ScheduleRequest(message["settings"]) if multi else TimelineRequest(
            message["power_kw"], message["duration_hours"], message["horizon_hours"],
        )
        result = await timeline.async_compare(request)
    except StaleForecastSettings as error:
        connection.send_error(message["id"], "stale_configuration", str(error))
    except ForecastUnavailable as error:
        connection.send_error(message["id"], "unavailable", str(error))
    except ValueError as error:
        connection.send_error(message["id"], "invalid_configuration", str(error))
    else:
        connection.send_result(message["id"], result)


@callback
def async_register_timeline_commands(hass: HomeAssistant) -> None:
    if _REGISTERED not in hass.data:
        websocket_api.async_register_command(hass, _compare)
        websocket_api.async_register_command(hass, _plan)
        hass.data[_REGISTERED] = True
