"""Administrator-only capability and minimized development diagnostics."""

from dataclasses import dataclass
import json
import logging
from pathlib import Path
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .advisory_panel import _asset_version, async_advisory_panel_status
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
_REGISTRY = Path(__file__).with_name("module_status.json")


@dataclass(frozen=True, slots=True)
class _Development:
    registry: dict
    integration_version: str
    frontend_version: str | None
    registry_available: bool


_STATE = HassKey[_Development](f"{DOMAIN}.development")


def _read_development(version: str) -> _Development:
    try:
        registry = json.loads(_REGISTRY.read_bytes())
        if (registry["schema_version"] != 1 or not isinstance(registry["build"], dict)
                or not isinstance(registry["modules"], list) or not isinstance(registry["views"], list)):
            raise ValueError("unexpected capability registry schema")
        available = True
    except (OSError, KeyError, TypeError, ValueError):
        _LOGGER.warning("Bundled EffiHavex capability registry is unavailable")
        registry, available = {}, False
    try:
        frontend = _asset_version()
    except OSError:
        frontend = None
    return _Development(registry, version, frontend, available)


async def async_setup_development(hass: HomeAssistant, version: str) -> None:
    """Load release metadata without blocking HA and register one WS handler."""
    if _STATE in hass.data:
        return
    hass.data[_STATE] = await hass.async_add_executor_job(_read_development, version)
    websocket_api.async_register_command(hass, _diagnostics)


@callback
def async_build_info(hass: HomeAssistant) -> dict[str, str | int | None]:
    """Expose the loaded build and packaged frontend fingerprint."""
    metadata = hass.data[_STATE]
    build = metadata.registry.get("build", {})
    return {
        "id": build.get("id"), "product": build.get("product"),
        "integration": metadata.integration_version, "engine": build.get("engine"),
        "api": build.get("api"), "frontend": metadata.frontend_version,
        "git_revision": build.get("git_revision"),
    }


@websocket_api.websocket_command({"type": f"{DOMAIN}/development/diagnostics"})
@websocket_api.require_admin
@callback
def _diagnostics(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    """Report packaged capabilities and actual, allowlisted health indicators."""
    runtime = next(
        (entry.runtime_data for entry in hass.config_entries.async_entries(DOMAIN)
         if entry.state is ConfigEntryState.LOADED),
        None,
    )
    if runtime is None:
        connection.send_error(message["id"], "unavailable", "EffiHavex has no loaded configuration")
        return
    metadata = hass.data[_STATE]
    registry = metadata.registry
    errors = []
    if not metadata.registry_available:
        errors.append({"code": "capability_registry_unavailable"})
    if async_advisory_panel_status(hass)["status"] == "registration_failed":
        errors.append({"code": "panel_registration_failed"})
    if runtime.acquisition is not None and runtime.acquisition.retention_error:
        errors.append({"code": "storage_retention_error"})

    budget = runtime.effective_budget
    connection.send_result(message["id"], {
        "schema_version": 1,
        "build": async_build_info(hass),
        "modules": registry.get("modules", []), "views": registry.get("views", []),
        "fast_gate": registry.get("fast_gate", {"status": "NOT RUN", "checks": []}),
        "worker": (
            runtime.worker_bridge.status()
            if getattr(runtime, "worker_bridge", None) is not None
            else {"status": "not_configured"}
        ),
        "resources": {
            "profile": runtime.effective_profile.value, "ram_target_mb": budget.ram_mb,
            "compute_threads": budget.compute_threads, "worker_limit": budget.worker_count,
            "adaptive": runtime.resources.adaptive,
            "reduced": budget != runtime.resources.budget,
            "pressure": dict(runtime.last_pressure),
        },
        "backend_errors": errors,
        "non_actuating": True,
    })
