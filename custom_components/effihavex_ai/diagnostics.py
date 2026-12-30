"""Export only the runtime's approved diagnostic fields."""

from dataclasses import asdict
from pathlib import Path

from homeassistant.core import HomeAssistant

from .advisory_panel import async_advisory_panel_status
from .const import DOMAIN
from .development import async_build_info
from .ehx_core.n100_diagnostics import sanitize_diagnostic_report
from .resource import requires_worker
from .runtime import EffiHavexConfigEntry


def _db_sizes(path: Path) -> dict[str, int]:
    sizes = {}
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{path}{suffix}")
        sizes[f"sqlite{suffix or '_main'}_bytes"] = candidate.stat().st_size if candidate.is_file() else 0
    return sizes


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: EffiHavexConfigEntry) -> dict:
    """Report safe configuration, capability and virtual device state."""
    runtime = entry.runtime_data
    acquisition = runtime.acquisition
    advisory = runtime.advisory
    db_path = Path(hass.config.path(".storage", f"{DOMAIN}-{entry.entry_id}.sqlite3"))
    db_sizes = await hass.async_add_executor_job(_db_sizes, db_path)
    # Neither worker-supplied strings nor OS hardware identifiers belong
    # in the default file. Keep only the resource classes and counters.
    capabilities = runtime.capabilities.as_dict()
    worker = runtime.worker_bridge.status() if runtime.worker_bridge is not None else {
        "status": "not_configured", "circuit_open": False,
    }
    report = {
        "build": async_build_info(hass),
        "settings": runtime.settings.as_dict(),
        "resource_targets": asdict(runtime.resources.budget),
        "effective_resource_budget": asdict(runtime.effective_budget),
        "resource_pressure": dict(runtime.last_pressure),
        "resource_reduced": runtime.effective_budget != runtime.resources.budget,
        "telemetry_counters": runtime.telemetry.as_dict(),
        "storage_sizes": db_sizes,
        "compute_capabilities": {
            key: capabilities[key] for key in (
                "schema_version", "hardware_class", "hardware_classes", "n100_reference",
                "effective_cpu_cores", "effective_memory_bytes", "compute_thread_budget",
            )
        },
        "recommended_resource_profile": runtime.recommended_profile.value,
        "effective_resource_profile": runtime.effective_profile.value,
        "tier_b_required_for_profile": requires_worker(runtime.effective_profile),
        **runtime.building.observer_status(),
        "simulation_active": runtime.simulation_active,
        "worker_configured": bool(runtime.worker_bridge is not None and runtime.worker_bridge.configured),
        "worker": {key: worker[key] for key in (
            "status", "circuit_open", "consecutive_failures", "requests_ok", "requests_failed",
        ) if key in worker},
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
    return sanitize_diagnostic_report(report)
