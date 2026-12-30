"""Administrator-only WebSocket API for the Universal Building Model and multi-utility BMS."""

from __future__ import annotations

import asyncio
from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .building_runtime import BuildingController
from .const import DOMAIN

_BASE = f"{DOMAIN}/building"
_REGISTERED = HassKey[bool](f"{DOMAIN}.building_commands")


def _controller(hass: HomeAssistant) -> BuildingController | None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED and not entry.runtime_data.closed:
            return getattr(entry.runtime_data, "building", None)
    return None


def _register_simple(hass: HomeAssistant, name: str, extra: dict | None = None) -> None:
    @websocket_api.websocket_command({"type": f"{_BASE}/{name}", **(extra or {})})
    @websocket_api.require_admin
    @websocket_api.async_response
    async def handler(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
        ctrl = _controller(hass)
        if ctrl is None:
            connection.send_error(message["id"], "unavailable", "EffiHavex has no loaded configuration")
            return
        try:
            if name == "dashboard":
                result = ctrl.dashboard()
            elif name == "discover":
                result = ctrl.discover()
            elif name == "get_model":
                result = ctrl.get_model()
            elif name == "save_model":
                result = ctrl.save_model(dict(message["model"]), message.get("wizard"))
            elif name == "relationships":
                result = ctrl.relationships()
            elif name == "device_detail":
                result = ctrl.device_detail(str(message["device_id"]))
            elif name == "objectives":
                result = ctrl.save_objectives(dict(message["objectives"]))
            elif name == "control_policy":
                result = ctrl.save_control_policy(dict(message))
            elif name == "dry_run":
                result = ctrl.run_dry_run(dict(message["proposal"]))
            elif name == "what_if":
                result = ctrl.run_what_if(dict(message.get("request") or {}))
            elif name == "apply_discovery":
                result = ctrl.apply_discovery(
                    selected_device_ids=message.get("selected_device_ids"),
                    confirm_device_ids=message.get("confirm_device_ids"),
                    include_suggested_relationships=bool(message.get("include_suggested_relationships", True)),
                )
            elif name == "repair_preview":
                result = ctrl.repair_preview()
            elif name == "repair_apply":
                result = ctrl.repair_apply()
            elif name == "decision_history":
                result = ctrl.decision_history(
                    limit=int(message.get("limit", 50)),
                    domain=str(message["domain"]) if message.get("domain") else None,
                )
            elif name == "device_intelligence":
                result = ctrl.device_intelligence(
                    device_id=str(message["device_id"]) if message.get("device_id") else None,
                    samples=message.get("samples"),
                )
            elif name == "coordinate":
                result = ctrl.coordinate(dict(message.get("payload") or {}))
            elif name == "savings_verification":
                result = ctrl.savings_verification(dict(message.get("payload") or {}))
            elif name == "predictive_diagnostics":
                result = ctrl.predictive_diagnostics(dict(message.get("payload") or {}))
            elif name == "simulate_control":
                result = ctrl.simulate_control(dict(message.get("payload") or {}))
            elif name == "config_versions":
                result = ctrl.config_versions(dict(message.get("payload") or {}))
            elif name == "cashflow":
                result = ctrl.cashflow(dict(message.get("payload") or {}))
            elif name == "backtest_faults":
                if message.get("payload") not in (None, {}, {"period_days": 30}):
                    raise ValueError("observer_window_only")
                task = asyncio.current_task()
                connection.subscriptions[message["id"]] = task.cancel
                try:
                    result = await ctrl.async_observer_backtest(connection.user.id)
                except RuntimeError:
                    connection.send_error(message["id"], "unavailable", "Observation unavailable or busy")
                    return
                finally:
                    connection.subscriptions.pop(message["id"], None)
                if not connection.user.is_admin or ctrl is not _controller(hass):
                    connection.send_error(message["id"], "unauthorized", "Access changed")
                    return
            elif name == "automation_simulate":
                result = ctrl.automation_simulate(dict(message.get("payload") or {}))
            elif name == "multi_resource":
                result = ctrl.multi_resource(dict(message.get("payload") or {}))
            elif name == "relationship_graph_full":
                result = ctrl.relationship_graph_full()
            elif name == "fixture_preview":
                result = ctrl.fixture_preview(str(message["fixture_id"]) if message.get("fixture_id") else None)
            elif name == "export_report":
                result = ctrl.export_report()
            elif name == "floor_plan":
                result = ctrl.floor_plan(dict(message.get("payload") or {}))
            elif name == "room_intelligence":
                result = ctrl.room_intelligence(dict(message.get("payload") or {}))
            elif name == "notifications":
                result = ctrl.notifications(dict(message.get("payload") or {}))
            else:
                raise ValueError(f"unknown building command: {name}")
        except (ValueError, KeyError, TypeError) as err:
            connection.send_error(message["id"], "invalid_configuration", str(err)[:160])
            return
        connection.send_result(message["id"], result)

    websocket_api.async_register_command(hass, handler)


@callback
def async_register_building_commands(hass: HomeAssistant) -> None:
    if _REGISTERED in hass.data:
        return
    _register_simple(hass, "dashboard")
    _register_simple(hass, "discover")
    _register_simple(hass, "get_model")
    _register_simple(hass, "save_model", {probatio.Required("model"): dict, probatio.Optional("wizard"): dict})
    _register_simple(hass, "relationships")
    _register_simple(hass, "device_detail", {probatio.Required("device_id"): str})
    _register_simple(hass, "objectives", {probatio.Required("objectives"): dict})
    _register_simple(hass, "control_policy", {probatio.Optional("autonomy"): str, probatio.Optional("policy"): dict})
    _register_simple(hass, "dry_run", {probatio.Required("proposal"): dict})
    _register_simple(hass, "what_if", {probatio.Optional("request"): dict})
    _register_simple(hass, "apply_discovery", {
        probatio.Optional("selected_device_ids"): list,
        probatio.Optional("confirm_device_ids"): list,
        probatio.Optional("include_suggested_relationships"): bool,
    })
    _register_simple(hass, "repair_preview")
    _register_simple(hass, "repair_apply")
    _register_simple(hass, "decision_history", {
        probatio.Optional("limit"): int,
        probatio.Optional("domain"): str,
    })
    _register_simple(hass, "device_intelligence", {
        probatio.Optional("device_id"): str,
        probatio.Optional("samples"): list,
    })
    _register_simple(hass, "coordinate", {probatio.Optional("payload"): dict})
    _register_simple(hass, "savings_verification", {probatio.Optional("payload"): dict})
    _register_simple(hass, "predictive_diagnostics", {probatio.Optional("payload"): dict})
    _register_simple(hass, "simulate_control", {probatio.Optional("payload"): dict})
    _register_simple(hass, "config_versions", {probatio.Optional("payload"): dict})
    _register_simple(hass, "cashflow", {probatio.Optional("payload"): dict})
    _register_simple(hass, "backtest_faults", {probatio.Optional("payload"): dict})
    _register_simple(hass, "automation_simulate", {probatio.Optional("payload"): dict})
    _register_simple(hass, "multi_resource", {probatio.Optional("payload"): dict})
    _register_simple(hass, "relationship_graph_full")
    _register_simple(hass, "fixture_preview", {probatio.Optional("fixture_id"): str})
    _register_simple(hass, "export_report")
    _register_simple(hass, "floor_plan", {probatio.Optional("payload"): dict})
    _register_simple(hass, "room_intelligence", {probatio.Optional("payload"): dict})
    _register_simple(hass, "notifications", {probatio.Optional("payload"): dict})
    hass.data[_REGISTERED] = True
