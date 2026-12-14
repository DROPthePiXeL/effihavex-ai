"""Export only the runtime's approved diagnostic fields."""

from dataclasses import asdict

from homeassistant.core import HomeAssistant

from .advisory_panel import async_advisory_panel_status
from .development import async_build_info
from .resource import requires_worker
from .runtime import EffiHavexConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: EffiHavexConfigEntry) -> dict:
    """Report safe configuration, capability and virtual device state."""
    runtime = entry.runtime_data
    acquisition = runtime.acquisition
    advisory = runtime.advisory
    return {
        "build": async_build_info(hass),
        "settings": runtime.settings.as_dict(),
        "resource_targets": asdict(runtime.resources.budget),
        "compute_capabilities": runtime.capabilities.as_dict(),
        "recommended_resource_profile": runtime.recommended_profile.value,
        "effective_resource_profile": runtime.effective_profile.value,
        "tier_b_required_for_profile": requires_worker(runtime.effective_profile),
        "physical_control_supported": False,
        "simulation_active": runtime.simulation_active,
        "worker_configured": False,
        "panel": async_advisory_panel_status(hass),
        "advisory": {"enabled": advisory.enabled, "stopped": advisory.stopped} if advisory else None,
        "acquisition": {
            "configured_sources": len(runtime.settings.sources),
            "status": acquisition.status if acquisition else "disabled",
            "samples": acquisition.count if acquisition else 0,
            "usable_samples": acquisition.valid if acquisition else 0,
            "retention_error": acquisition.retention_error if acquisition else False,
        },
        "virtual_load": {
            "time_utc": runtime.clock.now().isoformat(),
            "enabled": runtime.simulation.load_on,
            "power_kw": runtime.simulation.power_kw,
            "energy_kwh": runtime.simulation.energy_kwh,
        } if runtime.simulation_active else None,
    }
