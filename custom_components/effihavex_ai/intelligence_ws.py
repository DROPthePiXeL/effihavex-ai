"""Administrator-only WebSocket commands for Battery Health, Meter, Thermal, Profiles, and Worker."""

from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .intelligence_runtime import IntelligenceController

_BASE = f"{DOMAIN}/intelligence"
_REGISTERED = HassKey[bool](f"{DOMAIN}.intelligence_commands")


def _controller(hass: HomeAssistant) -> IntelligenceController | None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED and not entry.runtime_data.closed:
            return getattr(entry.runtime_data, "intelligence", None)
    return None


def _register(hass: HomeAssistant, command: str, method_name: str, extra: dict | None = None) -> None:
    @websocket_api.websocket_command({"type": f"{_BASE}/{command}", **(extra or {})})
    @websocket_api.require_admin
    @websocket_api.async_response
    async def handler(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
        controller = _controller(hass)
        if controller is None:
            connection.send_error(message["id"], "unavailable", "EffiHavex has no loaded configuration")
            return
        try:
            method = getattr(controller, method_name)
            if command == "worker_status":
                result = await method(probe=bool(message.get("probe")))
            elif command == "device_profiles":
                result = await method(include_lab_fixtures=bool(message.get("include_lab_fixtures", False)))
            elif command == "configure_telemetry":
                result = await method(dict(message.get("telemetry_map") or {}))
            else:
                result = await method()
        except (ValueError, RuntimeError, OSError):
            connection.send_error(message["id"], "unavailable", "Intelligence data unavailable")
            return
        connection.send_result(message["id"], result)

    websocket_api.async_register_command(hass, handler)


@callback
def async_register_intelligence_commands(hass: HomeAssistant) -> None:
    if _REGISTERED in hass.data:
        return
    _register(hass, "battery_health", "async_battery_health")
    _register(hass, "meter_intelligence", "async_meter_intelligence")
    _register(hass, "thermal_intelligence", "async_thermal_intelligence")
    _register(hass, "device_profiles", "async_device_profiles", {probatio.Optional("include_lab_fixtures"): bool})
    _register(hass, "worker_status", "async_worker_status")
    _register(hass, "configure_telemetry", "async_configure_telemetry", {"telemetry_map": dict})
    hass.data[_REGISTERED] = True
